#!/usr/bin/env python3
"""Deterministic Markdown DV Verification Testplan traceability auditor.

Parses Verification Point (VP) and Spec Ambiguity Markdown tables, validates
3-way mapping, DV method taxonomy (Sim/Emu/GLS/Formal), anti-fake-traceability
rules (no manual-wave-only P0 checkers, no unanchored Spec Refs, no silent
Waived entries), optional baseline diff (detecting deleted VPs, priority
downgrades, or weakened checkers), and cross-checks DV testcases against Bazel
`.bzl` registries, UVM SV test directories, or plain test lists.

Pure Python 3 standard library only. Emits compact JSON.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

PLACEHOLDER_RE = re.compile(
    r"^(?:$|tbd|todo|none|n/?a|-+|\?+|<[^>]+>)$",
    re.IGNORECASE,
)
JUSTIFIED_NA_RE = re.compile(r"^n/?a\s*\(.+\)$", re.IGNORECASE)
JUSTIFIED_WAIVED_RE = re.compile(
    r"^waived\s*(?:\([^)]*[:\-][^)]*\)|\(\s*\S+\s+\S+[^)]*\)|\s*[:\-]\s*\S+\s+\S+.*)$",
    re.IGNORECASE,
)
WEAK_CHECKER_RE = re.compile(
    r"\b(?:manual(?:\s+wave(?:form)?)?|visual(?:\s+check|\s+inspect(?:ion)?)?|"
    r"wave(?:form)?\s*(?:inspection|review|check)\s*(?:only)?|"
    r"eye[\s-]*ball|human\s+(?:check|review)|log\s+(?:review|inspect(?:ion)?)\s*only)\b",
    re.IGNORECASE,
)
PERF_QUANT_RE = re.compile(
    r"\b(?:\d+(?:\.\d+)?\s*(?:ns|us|ms|gbps|mbps|gt/s|mpps|kpps|pps|iops|cycles)|"
    r"p99(?:\.9)?|p95|latency|throughput|goodput|bandwidth)\b",
    re.IGNORECASE,
)
PERF_ID_RE = re.compile(r"\bPERF-\d+\b", re.IGNORECASE)

ALLOWED_METHODS = {
    "sim": "Sim",
    "simulation": "Sim",
    "emu": "Emu",
    "emulation": "Emu",
    "fpga": "Emu",
    "gls": "GLS",
    "formal": "Formal",
    "fpv": "Formal",
}
PRIORITY_RANK = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}
RECOMMENDED_CORE_CATEGORIES = ("boundary", "negative", "reset")

BZL_NAME_RE = re.compile(r"""\bname\s*=\s*["']([^"']+)["']""")
SV_CLASS_RE = re.compile(r"\bclass\s+([A-Za-z][A-Za-z0-9_]*)\s+extends\b")
TEST_TOKEN_RE = re.compile(r"\b([A-Za-z][A-Za-z0-9_]*_test(?:_[A-Za-z0-9_]+)?)\b")
BACKTICK_TOKEN_RE = re.compile(r"`([A-Za-z][A-Za-z0-9_.-]+)`")


def _clean_cell(text: str) -> str:
    val = text.strip()
    if len(val) >= 2 and val.startswith("`") and val.endswith("`"):
        val = val[1:-1].strip()
    return val


def _is_separator_row(cells: list[str]) -> bool:
    if not cells:
        return False
    return all(re.fullmatch(r":?-{2,}:?", c.strip()) is not None for c in cells)


def _split_md_row(line: str) -> list[str]:
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    return [c.strip() for c in stripped.split("|")]


def parse_markdown_tables(text: str) -> list[tuple[list[str], list[dict[str, str]]]]:
    lines = text.splitlines()
    tables: list[tuple[list[str], list[dict[str, str]]]] = []
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if "|" in line and i + 1 < len(lines) and "|" in lines[i + 1]:
            header = _split_md_row(lines[i])
            sep = _split_md_row(lines[i + 1])
            if len(header) >= 2 and len(sep) == len(header) and _is_separator_row(sep):
                rows: list[dict[str, str]] = []
                j = i + 2
                while j < len(lines) and "|" in lines[j] and lines[j].strip():
                    raw_cells = _split_md_row(lines[j])
                    if len(raw_cells) < len(header):
                        raw_cells.extend([""] * (len(header) - len(raw_cells)))
                    row = {
                        header[k].strip(): raw_cells[k].strip()
                        for k in range(len(header))
                    }
                    rows.append(row)
                    j += 1
                tables.append((header, rows))
                i = j
                continue
        i += 1
    return tables


def _find_col(header: list[str], candidates: tuple[str, ...]) -> str | None:
    norm = {h.strip().lower(): h.strip() for h in header}
    for cand in candidates:
        if cand in norm:
            return norm[cand]
    for h_low, h_orig in norm.items():
        for cand in candidates:
            if cand in h_low:
                return h_orig
    return None


def _is_placeholder(val: str, allow_justified_na: bool = False) -> bool:
    cleaned = _clean_cell(val)
    if allow_justified_na and JUSTIFIED_NA_RE.match(cleaned):
        return False
    return PLACEHOLDER_RE.match(cleaned) is not None


def _is_weak_checker(val: str) -> bool:
    cleaned = _clean_cell(val)
    return bool(cleaned) and WEAK_CHECKER_RE.search(cleaned) is not None


def _normalize_status_kind(status: str) -> str:
    cleaned = _clean_cell(status).lower()
    if cleaned.startswith("waived"):
        return "waived"
    return cleaned


def load_bzl_test_names(bzl_paths: list[Path]) -> dict[str, list[str]]:
    registry: dict[str, list[str]] = {}
    for p in bzl_paths:
        if not p.is_file():
            continue
        names = sorted(set(BZL_NAME_RE.findall(p.read_text(encoding="utf-8", errors="replace"))))
        registry[str(p)] = names
    return registry


def load_sv_test_names(sv_dirs: list[Path]) -> dict[str, list[str]]:
    registry: dict[str, list[str]] = {}
    for d in sv_dirs:
        if not d.is_dir():
            continue
        found: set[str] = set()
        for ext in ("*.sv", "*.svh"):
            for f in d.rglob(ext):
                if f.is_file():
                    found.update(SV_CLASS_RE.findall(f.read_text(encoding="utf-8", errors="replace")))
        registry[str(d)] = sorted(found)
    return registry


def load_list_test_names(list_paths: list[Path]) -> dict[str, list[str]]:
    registry: dict[str, list[str]] = {}
    for p in list_paths:
        if not p.is_file():
            continue
        names = []
        for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
            tok = line.split("#", 1)[0].strip()
            if tok:
                names.append(tok)
        registry[str(p)] = sorted(set(names))
    return registry


def _extract_test_targets(cell: str) -> list[str]:
    cleaned = cell.strip()
    if _is_placeholder(cleaned):
        return []
    without_parens = re.sub(r"\([^)]*\)", " ", cleaned)
    found: list[str] = []
    for m in TEST_TOKEN_RE.finditer(without_parens):
        tok = m.group(1)
        if tok not in found:
            found.append(tok)
    if not found:
        for m in BACKTICK_TOKEN_RE.finditer(without_parens):
            tok = m.group(1)
            if "::" not in tok and not tok.endswith("_seq_c") and tok not in found:
                found.append(tok)
    if not found:
        for part in re.split(r"[,;/\s]+", _clean_cell(without_parens)):
            part = part.strip("` ")
            if (
                part
                and "::" not in part
                and not part.endswith("_seq_c")
                and re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]+", part)
                and not _is_placeholder(part)
            ):
                if part not in found:
                    found.append(part)
    return found


def _extract_plan_rows(text: str) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    tables = parse_markdown_tables(text)
    vp_rows: list[dict[str, str]] = []
    amb_rows: list[dict[str, str]] = []

    for header, rows in tables:
        vp_id_col = _find_col(header, ("vp id", "vp_id", "vpid"))
        if vp_id_col:
            vp_cols = {
                "vp_id": vp_id_col,
                "spec_ref": _find_col(header, ("spec ref", "spec_ref", "requirement", "req")),
                "priority": _find_col(header, ("priority", "prio")),
                "method": _find_col(header, ("method", "platform", "dv method")),
                "category": _find_col(header, ("category", "scenario type", "type")),
                "objective": _find_col(header, ("verification objective", "objective", "description")),
                "test": _find_col(header, ("test target / seq", "test target", "test", "sequence")),
                "checker": _find_col(header, ("checker / sva", "checker", "sva", "assertion")),
                "coverpoint": _find_col(header, ("coverpoint", "coverage", "cg")),
                "status": _find_col(header, ("status", "state")),
            }
            for r in rows:
                vp_rows.append(
                    {k: (r.get(col, "") if col else "") for k, col in vp_cols.items()}
                )
            continue

        amb_id_col = _find_col(header, ("amb id", "amb_id", "ambiguity id", "question id"))
        if amb_id_col:
            amb_cols = {
                "amb_id": amb_id_col,
                "spec_ref": _find_col(header, ("spec ref", "spec_ref")),
                "severity": _find_col(header, ("severity", "impact")),
                "status": _find_col(header, ("status", "state")),
                "owner": _find_col(header, ("resolution / owner", "owner", "resolution", "assignee")),
            }
            for r in rows:
                amb_rows.append(
                    {k: (r.get(col, "") if col else "") for k, col in amb_cols.items()}
                )

    return vp_rows, amb_rows


def _compare_baseline(
    baseline_rows: list[dict[str, str]],
    current_rows: list[dict[str, str]],
) -> dict[str, Any]:
    base_by_id: dict[str, dict[str, str]] = {}
    for r in baseline_rows:
        vid = _clean_cell(r.get("vp_id", ""))
        if vid and not _is_placeholder(vid) and vid not in base_by_id:
            base_by_id[vid] = r

    cur_by_id: dict[str, dict[str, str]] = {}
    for r in current_rows:
        vid = _clean_cell(r.get("vp_id", ""))
        if vid and not _is_placeholder(vid) and vid not in cur_by_id:
            cur_by_id[vid] = r

    deleted_vps: list[str] = []
    added_vps: list[str] = []
    downgraded_priorities: list[dict[str, str]] = []
    weakened_checkers: list[dict[str, str]] = []
    newly_waived_p0_vps: list[str] = []

    for vid, brow in base_by_id.items():
        if vid not in cur_by_id:
            deleted_vps.append(vid)
            continue
        crow = cur_by_id[vid]
        bp = _clean_cell(brow.get("priority", "")).upper()
        cp = _clean_cell(crow.get("priority", "")).upper()
        if bp in PRIORITY_RANK and cp in PRIORITY_RANK and PRIORITY_RANK[cp] > PRIORITY_RANK[bp]:
            downgraded_priorities.append({"vp_id": vid, "baseline": bp, "current": cp})

        b_chk = brow.get("checker", "")
        c_chk = crow.get("checker", "")
        b_strong = not _is_placeholder(b_chk) and not _is_weak_checker(b_chk)
        c_weak_or_missing = _is_placeholder(c_chk) or _is_weak_checker(c_chk)
        if b_strong and c_weak_or_missing:
            weakened_checkers.append(
                {"vp_id": vid, "baseline": _clean_cell(b_chk), "current": _clean_cell(c_chk)}
            )

        b_waived = _normalize_status_kind(brow.get("status", "")) == "waived"
        c_waived = _normalize_status_kind(crow.get("status", "")) == "waived"
        if bp == "P0" and not b_waived and c_waived:
            newly_waived_p0_vps.append(vid)

    for vid in cur_by_id:
        if vid not in base_by_id:
            added_vps.append(vid)

    return {
        "baseline_vp_count": len(base_by_id),
        "current_vp_count": len(cur_by_id),
        "added_vps": sorted(added_vps),
        "deleted_vps": sorted(deleted_vps),
        "downgraded_priorities": downgraded_priorities,
        "weakened_checkers": weakened_checkers,
        "newly_waived_p0_vps": sorted(newly_waived_p0_vps),
    }


def audit_testplan(
    plan_path: Path,
    bzl_paths: list[Path],
    *,
    sv_dirs: list[Path] | None = None,
    list_paths: list[Path] | None = None,
    baseline_path: Path | None = None,
) -> dict[str, Any]:
    text = plan_path.read_text(encoding="utf-8", errors="replace")
    vp_rows, amb_rows = _extract_plan_rows(text)

    bzl_registry = load_bzl_test_names(bzl_paths)
    sv_registry = load_sv_test_names(sv_dirs or [])
    list_registry = load_list_test_names(list_paths or [])

    known_tests: set[str] = set()
    for reg in (bzl_registry, sv_registry, list_registry):
        for names in reg.values():
            known_tests.update(names)

    seen_ids: Counter[str] = Counter()
    priority_counts: Counter[str] = Counter()
    method_counts: Counter[str] = Counter()
    category_counts: Counter[str] = Counter()
    status_counts: Counter[str] = Counter()

    missing_vp_id_rows = 0
    unmapped_spec_refs: list[str] = []
    invalid_methods: list[dict[str, str]] = []
    unmapped_tests: list[str] = []
    unmapped_checkers: list[str] = []
    unmapped_coverpoints: list[str] = []
    p0_gaps: list[dict[str, Any]] = []
    p0_weak_checkers: list[dict[str, str]] = []
    unjustified_waivers: list[dict[str, str]] = []
    unlinked_perf_vps: list[str] = []
    referenced_tests: set[str] = set()
    unregistered_tests: list[dict[str, str]] = []
    matched_tests: set[str] = set()

    for idx, row in enumerate(vp_rows, start=1):
        vp_id = _clean_cell(row.get("vp_id", ""))
        if not vp_id or _is_placeholder(vp_id):
            missing_vp_id_rows += 1
            vp_id = f"<row_{idx}>"
        else:
            seen_ids[vp_id] += 1

        prio = _clean_cell(row.get("priority", "")) or "Unspecified"
        cat = _clean_cell(row.get("category", "")) or "Unspecified"
        status_raw = _clean_cell(row.get("status", "")) or "Unspecified"
        status_kind = _normalize_status_kind(status_raw)

        raw_method = _clean_cell(row.get("method", ""))
        if not raw_method:
            method = "Sim"
        else:
            canonical = ALLOWED_METHODS.get(raw_method.lower())
            if canonical is None:
                method = raw_method
                invalid_methods.append({"vp_id": vp_id, "method": raw_method})
            else:
                method = canonical

        priority_counts[prio] += 1
        method_counts[method] += 1
        category_counts[cat] += 1
        status_counts["Waived" if status_kind == "waived" else status_raw] += 1

        if status_kind == "waived" and not JUSTIFIED_WAIVED_RE.match(status_raw):
            unjustified_waivers.append({"vp_id": vp_id, "priority": prio, "status": status_raw})

        spec_ref_missing = _is_placeholder(row.get("spec_ref", ""))
        test_missing = _is_placeholder(row.get("test", ""))
        checker_missing = _is_placeholder(row.get("checker", ""))
        cov_missing = _is_placeholder(row.get("coverpoint", ""), allow_justified_na=True)

        if spec_ref_missing:
            unmapped_spec_refs.append(vp_id)
        if test_missing:
            unmapped_tests.append(vp_id)
        if checker_missing:
            unmapped_checkers.append(vp_id)
        if cov_missing:
            unmapped_coverpoints.append(vp_id)

        if prio.upper() == "P0":
            if not checker_missing and _is_weak_checker(row.get("checker", "")):
                p0_weak_checkers.append(
                    {"vp_id": vp_id, "checker": _clean_cell(row.get("checker", ""))}
                )
            if status_kind != "waived" and (test_missing or checker_missing or cov_missing):
                missing_fields = []
                if test_missing:
                    missing_fields.append("test")
                if checker_missing:
                    missing_fields.append("checker")
                if cov_missing:
                    missing_fields.append("coverpoint")
                p0_gaps.append({"vp_id": vp_id, "status": status_raw, "missing": missing_fields})

        # Flag Concurrency/Perf VPs with quantitative budgets lacking a PERF-xxx link
        if "perf" in cat.lower():
            row_blob = " ".join(
                row.get(k, "") for k in ("spec_ref", "objective", "test", "checker", "coverpoint")
            )
            if PERF_QUANT_RE.search(row_blob) and not PERF_ID_RE.search(row_blob):
                unlinked_perf_vps.append(vp_id)

        # Cross-check dynamic DV testcase registrations (Formal targets exempted from sim registries)
        if method != "Formal":
            targets = _extract_test_targets(row.get("test", ""))
            for tgt in targets:
                referenced_tests.add(tgt)
                if known_tests:
                    if tgt in known_tests:
                        matched_tests.add(tgt)
                    else:
                        unregistered_tests.append(
                            {"vp_id": vp_id, "test": tgt, "method": method, "status": status_raw}
                        )

    duplicate_vp_ids = sorted(k for k, v in seen_ids.items() if v > 1)

    # Category balance advisory (only when plan has >= 4 VPs)
    missing_recommended_categories: list[str] = []
    if len(vp_rows) >= 4:
        lower_cats = " ".join(c.lower() for c in category_counts)
        for req_cat in RECOMMENDED_CORE_CATEGORIES:
            if req_cat not in lower_cats:
                missing_recommended_categories.append(req_cat)

    # Ambiguity table checks
    seen_amb_ids: Counter[str] = Counter()
    open_ambiguities: list[str] = []
    blocking_open_ambiguities: list[str] = []
    unowned_open_ambiguities: list[str] = []
    for idx, a in enumerate(amb_rows, start=1):
        aid = _clean_cell(a.get("amb_id", ""))
        if not aid or _is_placeholder(aid):
            aid = f"<amb_{idx}>"
        else:
            seen_amb_ids[aid] += 1
        st = _clean_cell(a.get("status", "")).lower()
        sev = _clean_cell(a.get("severity", "")).lower()
        owner = a.get("owner", "")
        if st not in {"resolved", "closed", "waived"}:
            open_ambiguities.append(aid)
            if _is_placeholder(owner):
                unowned_open_ambiguities.append(aid)
            if "blocking" in sev and "non-blocking" not in sev:
                blocking_open_ambiguities.append(aid)

    duplicate_amb_ids = sorted(k for k, v in seen_amb_ids.items() if v > 1)

    # Compute strict unregistered count on the FULL list (never after display truncation!)
    unregistered_implemented = [
        u
        for u in unregistered_tests
        if _normalize_status_kind(u.get("status", "")) in {"implemented", "verified"}
    ]

    baseline_diff: dict[str, Any] | None = None
    if baseline_path is not None:
        base_vp_rows, _ = _extract_plan_rows(
            baseline_path.read_text(encoding="utf-8", errors="replace")
        )
        baseline_diff = _compare_baseline(base_vp_rows, vp_rows)

    report: dict[str, Any] = {
        "plan": str(plan_path),
        "summary": {
            "total_vps": len(vp_rows),
            "missing_vp_id_rows": missing_vp_id_rows,
            "duplicate_vp_id_count": len(duplicate_vp_ids),
            "unmapped_spec_ref_count": len(unmapped_spec_refs),
            "invalid_method_count": len(invalid_methods),
            "unmapped_test_count": len(unmapped_tests),
            "unmapped_checker_count": len(unmapped_checkers),
            "unmapped_coverpoint_count": len(unmapped_coverpoints),
            "p0_gap_count": len(p0_gaps),
            "p0_weak_checker_count": len(p0_weak_checkers),
            "unjustified_waiver_count": len(unjustified_waivers),
            "unlinked_perf_vp_count": len(unlinked_perf_vps),
            "total_ambiguities": len(amb_rows),
            "duplicate_amb_id_count": len(duplicate_amb_ids),
            "open_ambiguity_count": len(open_ambiguities),
            "blocking_open_ambiguity_count": len(blocking_open_ambiguities),
            "unowned_open_ambiguity_count": len(unowned_open_ambiguities),
            "bzl_files_loaded": len(bzl_registry),
            "sv_dirs_loaded": len(sv_registry),
            "list_files_loaded": len(list_registry),
            "bzl_registered_test_count": len(known_tests),
            "referenced_test_count": len(referenced_tests),
            "matched_bzl_test_count": len(matched_tests),
            "unregistered_test_count": len(unregistered_tests),
            "unregistered_implemented_test_count": len(unregistered_implemented),
        },
        "by_priority": dict(sorted(priority_counts.items())),
        "by_method": dict(sorted(method_counts.items())),
        "by_category": dict(sorted(category_counts.items())),
        "by_status": dict(sorted(status_counts.items())),
        "duplicate_vp_ids": duplicate_vp_ids,
        "unmapped_spec_refs": unmapped_spec_refs[:30],
        "invalid_methods": invalid_methods[:30],
        "unmapped_tests": unmapped_tests[:30],
        "unmapped_checkers": unmapped_checkers[:30],
        "unmapped_coverpoints": unmapped_coverpoints[:30],
        "p0_gaps": p0_gaps[:20],
        "p0_weak_checkers": p0_weak_checkers[:20],
        "unjustified_waivers": unjustified_waivers[:20],
        "unlinked_perf_vps": unlinked_perf_vps[:20],
        "missing_recommended_categories": missing_recommended_categories,
        "duplicate_amb_ids": duplicate_amb_ids,
        "open_ambiguities": open_ambiguities[:20],
        "blocking_open_ambiguities": blocking_open_ambiguities[:20],
        "unowned_open_ambiguities": unowned_open_ambiguities[:20],
        "unregistered_tests": unregistered_tests[:30],
        "unregistered_implemented_tests": unregistered_implemented[:30],
    }
    if baseline_diff is not None:
        report["baseline_diff"] = baseline_diff
    return report


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Audit a Markdown DV testplan for VP traceability, DV method taxonomy, baseline integrity, and testcase registration."
    )
    ap.add_argument("--plan", required=True, help="Path to Markdown testplan file")
    ap.add_argument(
        "--tests-bzl",
        action="append",
        default=[],
        help="Optional Bazel .bzl DV testcase registry (repeatable)",
    )
    ap.add_argument(
        "--sv-dir",
        action="append",
        default=[],
        help="Optional SystemVerilog/UVM DV testcase directory to scan for `class <name> extends` (repeatable)",
    )
    ap.add_argument(
        "--tests-list",
        action="append",
        default=[],
        help="Optional newline-separated DV testcase name list (repeatable)",
    )
    ap.add_argument(
        "--baseline",
        default=None,
        help="Optional frozen baseline Markdown testplan to detect deleted VPs, downgraded priorities, or weakened checkers",
    )
    ap.add_argument(
        "--strict",
        action="store_true",
        help="Exit non-zero on duplicate/missing IDs, invalid methods, unmapped Spec Refs, weak P0 checkers, unjustified waivers, blocking open ambiguities, P0 gaps, unregistered Implemented/Verified DV testcases, or baseline regressions.",
    )
    args = ap.parse_args(argv)

    plan_path = Path(args.plan)
    if not plan_path.is_file():
        print(json.dumps({"error": f"Testplan file not found: {plan_path}"}), file=sys.stderr)
        return 2

    bzl_paths = [Path(p) for p in args.tests_bzl]
    missing_bzl = [str(p) for p in bzl_paths if not p.is_file()]
    if missing_bzl:
        print(json.dumps({"error": f"Bazel test file(s) not found: {missing_bzl}"}), file=sys.stderr)
        return 2

    sv_dirs = [Path(p) for p in args.sv_dir]
    missing_sv = [str(p) for p in sv_dirs if not p.is_dir()]
    if missing_sv:
        print(json.dumps({"error": f"SV directory(ies) not found: {missing_sv}"}), file=sys.stderr)
        return 2

    list_paths = [Path(p) for p in args.tests_list]
    missing_lists = [str(p) for p in list_paths if not p.is_file()]
    if missing_lists:
        print(json.dumps({"error": f"Test list file(s) not found: {missing_lists}"}), file=sys.stderr)
        return 2

    baseline_path: Path | None = None
    if args.baseline:
        baseline_path = Path(args.baseline)
        if not baseline_path.is_file():
            print(json.dumps({"error": f"Baseline testplan not found: {baseline_path}"}), file=sys.stderr)
            return 2

    report = audit_testplan(
        plan_path,
        bzl_paths,
        sv_dirs=sv_dirs,
        list_paths=list_paths,
        baseline_path=baseline_path,
    )
    print(json.dumps(report, indent=2, ensure_ascii=False))

    if args.strict:
        s = report["summary"]
        bdiff = report.get("baseline_diff") or {}
        baseline_regressed = bool(
            bdiff.get("deleted_vps")
            or bdiff.get("downgraded_priorities")
            or bdiff.get("weakened_checkers")
        )
        if (
            s["duplicate_vp_id_count"] > 0
            or s["missing_vp_id_rows"] > 0
            or s["unmapped_spec_ref_count"] > 0
            or s["invalid_method_count"] > 0
            or s["blocking_open_ambiguity_count"] > 0
            or s["duplicate_amb_id_count"] > 0
            or s["p0_gap_count"] > 0
            or s["p0_weak_checker_count"] > 0
            or s["unjustified_waiver_count"] > 0
            or s["unregistered_implemented_test_count"] > 0
            or baseline_regressed
        ):
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
