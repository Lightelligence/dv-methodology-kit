#!/usr/bin/env python3
"""Deterministic UVM-1.2 RAL static auditor and runtime map-alias log aggregator.

Inspects generated UVM RAL SystemVerilog files (`uvm_reg` / `uvm_reg_block`)
and optional VCS simulation logs for:
- Per-register width (8/16/32/64/128-bit from `super.new(name, N, ...)`),
  field bit overlaps, width overflows, and reset-value overflows
- Per-map `add_reg` duplicate offsets (auto-grouping suspected missing array
  stride) and byte-alignment violations
- Silent CSR test bypasses (`NO_REG_TESTS`, `NO_REG_HW_RESET_TEST`,
  `NO_REG_BIT_BASH_TEST`, `NO_REG_ACCESS_TEST`, `NO_REG_SHARED_ACCESS_TEST`)
- Backdoor `hdl_path` coverage counts
- Runtime `maps to same address` / `overlaps with address` log warnings

Pure Python 3 standard library only. Never modifies files or creates temp files.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
import json
from pathlib import Path
import re
import sys
from typing import Any

SV_EXTS = {".sv", ".svh"}

CLASS_REG_RE = re.compile(r"^\s*class\s+([A-Za-z_][A-Za-z0-9_]*)\s+extends\s+uvm_reg\b")
CLASS_BLK_RE = re.compile(r"^\s*class\s+([A-Za-z_][A-Za-z0-9_]*)\s+extends\s+uvm_reg_block\b")
SUPER_NEW_WIDTH_RE = re.compile(r"\bsuper\.new\s*\([^,]+,\s*(\d+)\s*,")
FIELD_DECL_RE = re.compile(r"\brand\s+uvm_reg_field\s+([A-Za-z_][A-Za-z0-9_]*)\s*;|\buvm_reg_field\s+([A-Za-z_][A-Za-z0-9_]*)\s*;")
FIELD_CFG_RE = re.compile(
    r"(?:this\.)?([A-Za-z_][A-Za-z0-9_\[\]]*)\s*\.\s*configure\s*\(([^;]*)\)\s*;"
)
REG_TYPE_DECL_RE = re.compile(
    r"^\s*(?:rand\s+)?([A-Za-z_][A-Za-z0-9_]*)\s+([A-Za-z_][A-Za-z0-9_]*)(?:\s*\[[^\]]*\])?\s*;"
)
ADD_REG_RE = re.compile(
    r"add_reg\s*\(\s*(?:this\.)?([A-Za-z_][A-Za-z0-9_\[\]]*)\s*,\s*([^,]+?)\s*(?:,\s*\"([^\"]*)\")?\s*(?:,|\))"
)
HDL_PATH_RE = re.compile(r"\b(?:add_hdl_path_slice|add_hdl_path|configure_hdl_path)\s*\(")
NO_REG_BYPASS_RE = re.compile(
    r'"(NO_REG(?:_[A-Z]+)*_TESTS?)"'
)
SET_AUTO_PREDICT_RE = re.compile(r"\bset_auto_predict\s*\(\s*1(?:'b1)?\s*\)")

LOG_ALIAS_RE = re.compile(
    r"In map\s+'([^']+)'\s+register\s+'([^']+)'\s+maps to same address as register\s+'([^']+)':\s*('h[0-9a-fA-F]+|0x[0-9a-fA-F]+|\d+)",
    re.I,
)
LOG_OVERLAP_RE = re.compile(
    r"In map\s+'([^']+)'.*?(overlaps with address|overlaps existing memory)\s*([^\s,;]+)",
    re.I,
)

VALID_ACCESS_POLICIES = {
    "RW", "RO", "WO", "W1C", "W0C", "W1S", "W0S", "W1T", "W0T",
    "RC", "RS", "WRC", "WRS", "WC", "WS", "WSRC", "WCRS",
    "W1SRC", "W1CRS", "W0SRC", "W0CRS", "WO1", "W1", "DC", "NOACCESS",
}
ARRAY_SUFFIX_RE = re.compile(r"^(.+?)(?:_(\d+)|\[(\d+)\])$")


def _strip_comments(text: str) -> list[str]:
    out: list[str] = []
    i = 0
    n = len(text)
    in_blk = False
    in_str = False
    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if in_blk:
            if ch == "*" and nxt == "/":
                in_blk = False
                out.append("  ")
                i += 2
            elif ch == "\n":
                out.append("\n")
                i += 1
            else:
                out.append(" ")
                i += 1
        elif in_str:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(nxt)
                i += 2
                continue
            if ch == '"':
                in_str = False
            i += 1
        else:
            if ch == '"':
                in_str = True
                out.append(ch)
                i += 1
            elif ch == "/" and nxt == "*":
                in_blk = True
                out.append("  ")
                i += 2
            elif ch == "/" and nxt == "/":
                while i < n and text[i] != "\n":
                    out.append(" ")
                    i += 1
            else:
                out.append(ch)
                i += 1
    return "".join(out).splitlines()


def _parse_sv_int(expr: str) -> int | None:
    s = expr.strip().replace("_", "")
    # Match `MACRO'hXXXX or 32'hXXXX or 'hXXXX
    m = re.search(r"'([hHbBdDoO])([0-9a-fA-F]+)$", s)
    if m:
        base_ch, digits = m.group(1).lower(), m.group(2)
        base = {"h": 16, "b": 2, "d": 10, "o": 8}[base_ch]
        try:
            return int(digits, base)
        except ValueError:
            return None
    if s.lower().startswith("0x"):
        try:
            return int(s, 16)
        except ValueError:
            return None
    if re.fullmatch(r"\d+", s):
        return int(s, 10)
    return None


def _split_args(raw: str) -> list[str]:
    parts: list[str] = []
    cur: list[str] = []
    depth = 0
    in_str = False
    for ch in raw:
        if in_str:
            cur.append(ch)
            if ch == '"':
                in_str = False
        else:
            if ch == '"':
                in_str = True
                cur.append(ch)
            elif ch in "([{":
                depth += 1
                cur.append(ch)
            elif ch in ")]}":
                depth = max(0, depth - 1)
                cur.append(ch)
            elif ch == "," and depth == 0:
                parts.append("".join(cur).strip())
                cur = []
            else:
                cur.append(ch)
    if cur:
        parts.append("".join(cur).strip())
    return parts


def _collect_sv_files(paths: list[Path]) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    for p in paths:
        if p.is_file():
            rp = p.resolve()
            if rp not in seen:
                seen.add(rp)
                found.append(rp)
        elif p.is_dir():
            for ext in ("*.sv", "*.svh"):
                for f in sorted(p.rglob(ext)):
                    rp = f.resolve()
                    if rp not in seen:
                        seen.add(rp)
                        found.append(rp)
    return found


def audit_ral_files(files: list[Path]) -> dict[str, Any]:
    reg_widths: dict[str, int] = {}
    reg_count = 0
    block_count = 0
    hdl_path_count = 0

    bit_overlaps: list[dict[str, Any]] = []
    width_overflows: list[dict[str, Any]] = []
    reset_overflows: list[dict[str, Any]] = []
    unknown_policies: list[dict[str, Any]] = []
    duplicate_offsets: list[dict[str, Any]] = []
    misaligned_offsets: list[dict[str, Any]] = []
    reg_test_bypasses: list[dict[str, Any]] = []
    auto_predict_hits: list[dict[str, Any]] = []

    # Collect per-block registrations so widths from registers in earlier/later files resolve cleanly
    pending_blocks: list[dict[str, Any]] = []

    for fpath in files:
        rel = str(fpath)
        lines = _strip_comments(fpath.read_text(encoding="utf-8", errors="replace"))

        mode: str | None = None
        cur_reg: dict[str, Any] | None = None
        cur_blk: dict[str, Any] | None = None

        for lineno, line in enumerate(lines, 1):
            # Global bypass & auto_predict checks anywhere in scanned RAL / test SV files
            for bm in NO_REG_BYPASS_RE.finditer(line):
                reg_test_bypasses.append({"file": rel, "line": lineno, "flag": bm.group(1)})
            if SET_AUTO_PREDICT_RE.search(line):
                auto_predict_hits.append({"file": rel, "line": lineno, "text": line.strip()[:120]})
            if HDL_PATH_RE.search(line):
                hdl_path_count += 1

            m_reg = CLASS_REG_RE.match(line)
            if m_reg:
                mode = "reg"
                reg_count += 1
                cur_reg = {
                    "name": m_reg.group(1),
                    "file": rel,
                    "line": lineno,
                    "width": 32,
                    "fields": [],
                }
                continue

            m_blk = CLASS_BLK_RE.match(line)
            if m_blk:
                mode = "blk"
                block_count += 1
                cur_blk = {
                    "name": m_blk.group(1),
                    "file": rel,
                    "line": lineno,
                    "var_types": {},
                    "add_regs": [],
                }
                continue

            if mode == "reg" and cur_reg is not None:
                wm = SUPER_NEW_WIDTH_RE.search(line)
                if wm:
                    cur_reg["width"] = int(wm.group(1))
                cm = FIELD_CFG_RE.search(line)
                if cm:
                    fname = cm.group(1)
                    args = _split_args(cm.group(2))
                    # configure(parent, size, lsb_pos, access, volatile, reset, has_reset, is_rand, individually_accessible)
                    if len(args) >= 6:
                        size = _parse_sv_int(args[1])
                        lsb = _parse_sv_int(args[2])
                        access = args[3].strip().strip('"').upper()
                        reset_v = _parse_sv_int(args[5])
                        has_reset = _parse_sv_int(args[6]) if len(args) >= 7 else 1
                        cur_reg["fields"].append({
                            "name": fname,
                            "line": lineno,
                            "size": size,
                            "lsb": lsb,
                            "access": access,
                            "reset": reset_v,
                            "has_reset": has_reset,
                        })
                if re.search(r"\bendclass\b", line):
                    w = cur_reg["width"]
                    reg_widths[cur_reg["name"]] = w
                    used_bits: dict[int, str] = {}
                    for fld in cur_reg["fields"]:
                        sz, lsb = fld["size"], fld["lsb"]
                        acc = fld["access"]
                        if acc and acc not in VALID_ACCESS_POLICIES:
                            unknown_policies.append({
                                "reg": cur_reg["name"],
                                "field": fld["name"],
                                "access": acc,
                                "file": rel,
                                "line": fld["line"],
                            })
                        if sz is None or lsb is None:
                            continue
                        if sz <= 0 or lsb < 0 or lsb + sz > w:
                            width_overflows.append({
                                "reg": cur_reg["name"],
                                "reg_width": w,
                                "field": fld["name"],
                                "lsb": lsb,
                                "size": sz,
                                "file": rel,
                                "line": fld["line"],
                            })
                        else:
                            for bit in range(lsb, lsb + sz):
                                if bit in used_bits:
                                    bit_overlaps.append({
                                        "reg": cur_reg["name"],
                                        "bit": bit,
                                        "fields": [used_bits[bit], fld["name"]],
                                        "file": rel,
                                        "line": fld["line"],
                                    })
                                    break
                                used_bits[bit] = fld["name"]
                        if fld["has_reset"] != 0 and fld["reset"] is not None and sz > 0:
                            if fld["reset"] >= (1 << sz):
                                reset_overflows.append({
                                    "reg": cur_reg["name"],
                                    "field": fld["name"],
                                    "size": sz,
                                    "reset": hex(fld["reset"]),
                                    "file": rel,
                                    "line": fld["line"],
                                })
                    cur_reg = None
                    mode = None

            elif mode == "blk" and cur_blk is not None:
                tm = REG_TYPE_DECL_RE.match(line)
                if tm:
                    rtype, vname = tm.group(1), tm.group(2)
                    cur_blk["var_types"][vname] = rtype
                am = ADD_REG_RE.search(line)
                if am:
                    inst_name = am.group(1)
                    off_expr = am.group(2)
                    off_val = _parse_sv_int(off_expr)
                    cur_blk["add_regs"].append({
                        "inst": inst_name,
                        "offset_expr": off_expr.strip(),
                        "offset": off_val,
                        "line": lineno,
                    })
                if re.search(r"\bendclass\b", line):
                    pending_blocks.append(cur_blk)
                    cur_blk = None
                    mode = None

    # Analyze block-level address uniqueness & alignment
    total_add_regs = 0
    for blk in pending_blocks:
        by_offset: dict[int, list[dict[str, Any]]] = defaultdict(list)
        for entry in blk["add_regs"]:
            total_add_regs += 1
            off = entry["offset"]
            if off is None:
                continue
            by_offset[off].append(entry)
            base_inst = re.sub(r"\[[^\]]*\]$", "", entry["inst"])
            rtype = blk["var_types"].get(base_inst)
            rwidth = reg_widths.get(rtype, 32) if rtype else 32
            align = max(1, rwidth // 8)
            if off % align != 0:
                misaligned_offsets.append({
                    "block": blk["name"],
                    "inst": entry["inst"],
                    "offset": hex(off),
                    "expected_align_bytes": align,
                    "file": blk["file"],
                    "line": entry["line"],
                })

        for off, group in sorted(by_offset.items()):
            if len(group) > 1:
                inst_names = [g["inst"] for g in group]
                # Detect likely missing array stride (e.g. ch_cfg_0, ch_cfg_1 at identical offset)
                prefixes = set()
                for nm in inst_names:
                    sm = ARRAY_SUFFIX_RE.match(nm)
                    if sm:
                        prefixes.add(sm.group(1))
                suspected_stride_loss = len(prefixes) == 1 and len(inst_names) >= 2
                duplicate_offsets.append({
                    "block": blk["name"],
                    "offset": hex(off),
                    "count": len(group),
                    "registers": inst_names,
                    "suspected_stride_loss": suspected_stride_loss,
                    "file": blk["file"],
                    "lines": [g["line"] for g in group],
                })

    return {
        "files_scanned": [str(f) for f in files],
        "summary": {
            "files": len(files),
            "reg_classes": reg_count,
            "reg_blocks": block_count,
            "add_reg_calls": total_add_regs,
            "hdl_path_calls": hdl_path_count,
            "bit_overlap_count": len(bit_overlaps),
            "width_overflow_count": len(width_overflows),
            "reset_overflow_count": len(reset_overflows),
            "unknown_policy_count": len(unknown_policies),
            "duplicate_offset_count": len(duplicate_offsets),
            "misaligned_offset_count": len(misaligned_offsets),
            "reg_test_bypass_count": len(reg_test_bypasses),
            "auto_predict_count": len(auto_predict_hits),
        },
        "bit_overlaps": bit_overlaps[:30],
        "width_overflows": width_overflows[:30],
        "reset_overflows": reset_overflows[:30],
        "unknown_policies": unknown_policies[:30],
        "duplicate_offsets": duplicate_offsets[:30],
        "misaligned_offsets": misaligned_offsets[:30],
        "reg_test_bypasses": reg_test_bypasses[:30],
        "auto_predict_hits": auto_predict_hits[:20],
    }


def audit_alias_log(log_path: Path) -> dict[str, Any]:
    by_addr: dict[tuple[str, str], set[str]] = defaultdict(set)
    overlap_warnings: list[dict[str, Any]] = []
    alias_lines = 0
    for lineno, line in enumerate(log_path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        m = LOG_ALIAS_RE.search(line)
        if m:
            alias_lines += 1
            map_name, reg_a, reg_b, addr = m.groups()
            key = (map_name, addr.lower())
            by_addr[key].add(reg_a)
            by_addr[key].add(reg_b)
            continue
        m2 = LOG_OVERLAP_RE.search(line)
        if m2:
            overlap_warnings.append({
                "line": lineno,
                "map": m2.group(1),
                "kind": m2.group(2),
                "address": m2.group(3),
            })

    groups = []
    for (map_name, addr), regs in sorted(by_addr.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        reg_list = sorted(regs)
        prefixes = {ARRAY_SUFFIX_RE.match(r).group(1) for r in reg_list if ARRAY_SUFFIX_RE.match(r)}
        groups.append({
            "map": map_name,
            "address": addr,
            "count": len(reg_list),
            "registers": reg_list,
            "suspected_stride_loss": len(prefixes) == 1 and len(reg_list) >= 2,
        })

    return {
        "log_path": str(log_path),
        "alias_warning_lines": alias_lines,
        "unique_alias_addresses": len(groups),
        "alias_groups": groups[:30],
        "overlap_warning_count": len(overlap_warnings),
        "overlap_warnings": overlap_warnings[:20],
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--ral", nargs="*", default=[], help="UVM RAL .sv/.svh file(s) or directory(ies) to audit")
    ap.add_argument("--log", default=None, help="Optional VCS stdout.log to aggregate runtime RAL map alias warnings")
    ap.add_argument(
        "--strict",
        action="store_true",
        help="Exit 1 on bit overlaps, width/reset overflows, duplicate offsets, NO_REG_* bypasses, or log alias warnings",
    )
    args = ap.parse_args(argv)

    if not args.ral and not args.log:
        ap.error("Provide at least one of --ral or --log.")

    report: dict[str, Any] = {}
    if args.ral:
        ral_paths = [Path(p) for p in args.ral]
        missing = [str(p) for p in ral_paths if not p.exists()]
        if missing:
            print(json.dumps({"error": f"RAL path(s) not found: {missing}"}), file=sys.stderr)
            return 2
        files = _collect_sv_files(ral_paths)
        report["static_audit"] = audit_ral_files(files)

    if args.log:
        lp = Path(args.log)
        if not lp.is_file():
            print(json.dumps({"error": f"Log file not found: {lp}"}), file=sys.stderr)
            return 2
        report["log_audit"] = audit_alias_log(lp)

    print(json.dumps(report, indent=2, ensure_ascii=False))

    if args.strict:
        st = (report.get("static_audit") or {}).get("summary") or {}
        la = report.get("log_audit") or {}
        if (
            st.get("bit_overlap_count", 0) > 0
            or st.get("width_overflow_count", 0) > 0
            or st.get("reset_overflow_count", 0) > 0
            or st.get("duplicate_offset_count", 0) > 0
            or st.get("reg_test_bypass_count", 0) > 0
            or la.get("unique_alias_addresses", 0) > 0
            or la.get("overlap_warning_count", 0) > 0
        ):
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
