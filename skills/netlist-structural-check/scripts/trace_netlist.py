#!/usr/bin/env python3
"""Targeted read-only Gate-Level Netlist debug helper for VCS GLS triage.

NOT a replacement for Conformal/Formality LEC. Use on-demand when RTL passes
but VCS GLS fails on a specific flop/module to investigate LEC blind spots:
- Cross-hierarchy driver tracing (`trace`) with accurate cell classification
  (distinguishing pure INV/BUF from complex gates, DFT MUXes, ICGs, flops,
  assigns, tie cells, and hierarchy ports — never guessing from `.Z`/`.ZN`).
- Targeted module flop inspection (`scan-flops`) for unreset flops (X-prop
  candidates), split/empty async reset pins, and untied scan-enable (`SE`/`TE`)
  pins (Conformal pin-constraint vs GLS TB mismatches).
- Standard-cell Verilog/UDP ground-truth lookup (`lib-check`) quoting exact
  module and primitive source lines from the compiled `stdcell.v`.

Supports `.v` and `.v.gz` transparently in pure Python 3 stdlib with zero
temporary files. Supports multi-foundry pin naming (`.CDN`/`.CD`/`.CN`/`.RN`/
`.SDN`/`.SD`/`.SN`/`.SE`/`.TE`...) with CLI overrides.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from dataclasses import dataclass, field
import gzip
import json
from pathlib import Path
import re
import sys
from typing import Any

DEFAULT_CLEAR_PINS = (
    "CDN", "CD", "CN", "RN", "R", "CLRN", "CLR", "RSTN", "RST", "RDN",
)
DEFAULT_SET_PINS = (
    "SDN", "SD", "SN", "SETN", "SET", "PREN", "PRE",
)
DEFAULT_CLK_PINS = (
    "CP", "CK", "CLK", "CPN", "CKN",
)
DEFAULT_SE_PINS = (
    "SE", "TE", "SM",
)
POWER_PINS = frozenset({
    "VDD", "VSS", "VPWR", "VGND", "VPB", "VNB", "VDDG", "VDDC",
    "VNW", "VPW", "TVDD", "VDDCE", "VDDPE", "VSSE",
})
COMMON_OUT_PINS = frozenset({
    "Z", "ZN", "Y", "YN", "Q", "QN", "O", "ON", "X", "CO", "ECK", "GCLK",
})
COMMON_SEQ_OUT_PINS = frozenset({"Q", "QN", "ECK", "GCLK"})

# Cell-type classification patterns (matched case-insensitively on cell name)
INV_CELL_RE = re.compile(r"^(?:[A-Z0-9]+_)?(?:CK)?INV(?:[A-Z0-9_]*)$", re.I)
BUF_CELL_RE = re.compile(r"^(?:[A-Z0-9]+_)?(?:CK)?(?:BUF|BD|DEL|DLY)(?:[A-Z0-9_]*)$", re.I)
TIE_CELL_RE = re.compile(r"^(?:[A-Z0-9]+_)?TIE(?:H|L|HI|LO|1|0)(?:[A-Z0-9_]*)$", re.I)
SEQ_CELL_RE = re.compile(
    r"^(?:[A-Z0-9]+_)?(?:S?DFF|DF|SDFF|EDFF|RDFF|LNQ|LHQ|LAT|CKLNQ|CKLHQ|ICG)(?:[A-Z0-9_]*)$",
    re.I,
)
COMPLEX_CELL_RE = re.compile(
    r"^(?:[A-Z0-9]+_)?(?:CK)?(?:ND|NR|AN|OR|AOI|OAI|AO|OA|MUX|XOR|XNR|XNOR|NAND|NOR|AND|ISO|LVL|MAOI|MOAI|HA|FA)(?:[A-Z0-9_]*)$",
    re.I,
)
CONST_EXPR_RE = re.compile(r"^(?:\d+'[bBhHdDoO][01xXzZ_]+|'0|'1|0|1)$")

# Verilog identifier: either escaped (\foo/bar[0] ) or normal (foo_bar)
IDENT_PAT = r"(?:\\[^\s]+|[A-Za-z_][A-Za-z0-9_$]*)"
MODULE_START_RE = re.compile(rf"^\s*module\s+({IDENT_PAT})\b")
ENDMODULE_RE = re.compile(r"^\s*endmodule\b")
PORT_DECL_RE = re.compile(r"\b(input|output|inout)\b")
ASSIGN_RE = re.compile(r"^\s*assign\s+(.+?)\s*=\s*(.+?)\s*;")
INST_HEAD_RE = re.compile(
    rf"^\s*({IDENT_PAT})\s*(?:#\s*\([^;]*?\)\s*)?({IDENT_PAT})\s*\(",
    re.S,
)
PIN_CONN_RE = re.compile(rf"\.\s*({IDENT_PAT})\s*\(([^()]*)\)")

VERILOG_KEYWORDS = frozenset({
    "module", "endmodule", "input", "output", "inout", "wire", "reg", "logic",
    "tri", "supply0", "supply1", "assign", "parameter", "localparam", "defparam",
    "specify", "endspecify", "always", "initial", "generate", "endgenerate",
    "if", "else", "for", "begin", "end", "function", "endfunction", "primitive",
    "endprimitive", "tran", "buf", "not", "and", "nand", "or", "nor", "xor", "xnor",
})


@dataclass
class Instance:
    module: str
    cell_type: str
    inst_name: str
    line: int
    conns: dict[str, str]


@dataclass
class ModuleInfo:
    name: str
    file: str
    start_line: int
    end_line: int = 0
    ports: dict[str, str] = field(default_factory=dict)  # port_name -> input/output/inout/unknown
    assigns: list[tuple[str, str, int]] = field(default_factory=list)  # (lhs, rhs, line)
    instances: list[Instance] = field(default_factory=list)


def _open_text(path: Path):
    if path.suffix == ".gz":
        return gzip.open(path, "rt", encoding="utf-8", errors="replace")
    return path.open("r", encoding="utf-8", errors="replace")


def _strip_comments_preserve_lines(text: str) -> str:
    """Strip // and /* */ comments while preserving newline count."""
    out: list[str] = []
    i = 0
    n = len(text)
    in_blk = False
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
    return "".join(out)


def _norm_net(expr: str) -> str:
    """Normalize whitespace around a net expression while preserving escaped names."""
    s = expr.strip()
    if not s:
        return ""
    if s.startswith("\\"):
        # Escaped identifier followed optionally by bit-select
        parts = s.split()
        if len(parts) == 1:
            return parts[0]
        return parts[0] + " " + "".join(parts[1:])
    return re.sub(r"\s+", "", s)


def _base_net(net: str) -> str:
    """Strip trailing bit/part select `[...]` from a net name for port matching."""
    n = net.strip()
    if n.startswith("\\"):
        return n.split()[0]
    return re.sub(r"\[[^\]]+\]$", "", n)


def _extract_port_names_from_decl(stmt: str) -> list[str]:
    """Extract declared port names from an `input`/`output`/`inout` statement."""
    # Remove direction, wire/reg/logic/signed, and range brackets [msb:lsb]
    body = re.sub(r"\b(?:input|output|inout|wire|reg|logic|tri|signed|unsigned)\b", " ", stmt)
    body = re.sub(r"\[[^\]]*\]", " ", body)
    body = body.rstrip(";").strip()
    names: list[str] = []
    for tok in body.split(","):
        t = tok.strip()
        if not t:
            continue
        m = re.match(rf"({IDENT_PAT})", t)
        if m:
            names.append(m.group(1))
    return names


def _parse_module_header_ports(header_stmt: str, mod: ModuleInfo) -> None:
    """Parse ANSI or non-ANSI module header port list."""
    m = re.search(r"\((.*)\)\s*;", header_stmt, re.S)
    if not m:
        return
    inner = m.group(1).strip()
    if not inner:
        return
    cur_dir = "unknown"
    for item in inner.split(","):
        chunk = item.strip()
        if not chunk:
            continue
        dm = PORT_DECL_RE.search(chunk)
        if dm:
            cur_dir = dm.group(1)
            for nm in _extract_port_names_from_decl(chunk):
                mod.ports[nm] = cur_dir
        else:
            # Non-ANSI port name or continuation of previous ANSI direction
            clean = re.sub(r"\[[^\]]*\]", " ", chunk).strip()
            nm_m = re.match(rf"({IDENT_PAT})$", clean)
            if nm_m:
                mod.ports[nm_m.group(1)] = cur_dir


def parse_netlists(paths: list[Path]) -> dict[str, ModuleInfo]:
    """Parse one or more Verilog netlists (.v or .v.gz) into ModuleInfo map."""
    modules: dict[str, ModuleInfo] = {}

    for path in paths:
        with _open_text(path) as fh:
            raw = fh.read()
        cleaned = _strip_comments_preserve_lines(raw)
        lines = cleaned.splitlines()

        cur_mod: ModuleInfo | None = None
        buf: list[str] = []
        stmt_start_line = 0
        in_specify = False
        in_header = False

        def flush_statement(stmt: str, lineno: int) -> None:
            nonlocal in_header
            if cur_mod is None:
                return
            s = stmt.strip()
            if not s:
                return
            if in_header:
                _parse_module_header_ports(s, cur_mod)
                in_header = False
                return
            # Port declaration inside module body (non-ANSI Verilog)
            dm = re.match(r"^\s*(input|output|inout)\b", s)
            if dm:
                direction = dm.group(1)
                for nm in _extract_port_names_from_decl(s):
                    cur_mod.ports[nm] = direction
                return
            # Continuous assignment
            am = ASSIGN_RE.match(s)
            if am:
                cur_mod.assigns.append((_norm_net(am.group(1)), _norm_net(am.group(2)), lineno))
                return
            # Ignore declarations & primitives we do not treat as cell instances
            first_word_m = re.match(rf"^\s*({IDENT_PAT})\b", s)
            if not first_word_m:
                return
            first_word = first_word_m.group(1)
            if first_word in VERILOG_KEYWORDS:
                return
            # Cell / submodule instantiation
            im = INST_HEAD_RE.match(s)
            if im:
                cell_type, inst_name = im.group(1), im.group(2)
                if cell_type in VERILOG_KEYWORDS:
                    return
                conns: dict[str, str] = {}
                for pm in PIN_CONN_RE.finditer(s[im.end() - 1:]):
                    pin_name = pm.group(1).strip()
                    net_expr = _norm_net(pm.group(2))
                    conns[pin_name] = net_expr
                cur_mod.instances.append(
                    Instance(
                        module=cur_mod.name,
                        cell_type=cell_type,
                        inst_name=inst_name,
                        line=lineno,
                        conns=conns,
                    )
                )

        for lineno, line in enumerate(lines, 1):
            stripped = line.strip()
            if not stripped:
                continue
            if stripped.startswith("specify"):
                in_specify = True
                continue
            if stripped.startswith("endspecify"):
                in_specify = False
                continue
            if in_specify:
                continue

            if cur_mod is None:
                mm = MODULE_START_RE.match(line)
                if mm:
                    mod_name = mm.group(1)
                    cur_mod = ModuleInfo(name=mod_name, file=str(path), start_line=lineno)
                    modules[mod_name] = cur_mod
                    in_header = True
                    buf = [line]
                    stmt_start_line = lineno
                    if ";" in line:
                        flush_statement("\n".join(buf), stmt_start_line)
                        buf = []
                continue

            if ENDMODULE_RE.match(line):
                if buf:
                    flush_statement("\n".join(buf), stmt_start_line)
                    buf = []
                cur_mod.end_line = lineno
                cur_mod = None
                in_header = False
                continue

            if not buf:
                stmt_start_line = lineno
            buf.append(line)
            if ";" in line:
                # Handle possible multiple statements on one line safely
                joined = "\n".join(buf)
                parts = joined.split(";")
                for idx, part in enumerate(parts[:-1]):
                    flush_statement(part + ";", stmt_start_line if idx == 0 else lineno)
                rem = parts[-1].strip()
                if rem:
                    buf = [rem]
                    stmt_start_line = lineno
                else:
                    buf = []

    return modules


def _classify_instance(
    inst: Instance,
    modules: dict[str, ModuleInfo],
    clk_pins: set[str],
    out_pins: set[str],
) -> tuple[str, list[tuple[str, str]], list[tuple[str, str]]]:
    """Return (role, input_pins, output_pins) for a cell or submodule instance."""
    if inst.cell_type in modules:
        sub = modules[inst.cell_type]
        in_p: list[tuple[str, str]] = []
        out_p: list[tuple[str, str]] = []
        for pin, net in inst.conns.items():
            pdir = sub.ports.get(pin, "unknown")
            if pdir == "output":
                out_p.append((pin, net))
            elif pdir in ("input", "inout"):
                in_p.append((pin, net))
            elif pin in out_pins:
                out_p.append((pin, net))
            else:
                in_p.append((pin, net))
        return "SUBMODULE", in_p, out_p

    logic_conns = [(p, n) for p, n in inst.conns.items() if p.upper() not in POWER_PINS]
    out_p = [(p, n) for p, n in logic_conns if p in out_pins]
    in_p = [(p, n) for p, n in logic_conns if p not in out_pins]

    if TIE_CELL_RE.match(inst.cell_type):
        return "TIE", in_p, out_p
    if SEQ_CELL_RE.match(inst.cell_type) or any(p in clk_pins for p, _ in logic_conns):
        return "SEQ", in_p, out_p
    if COMPLEX_CELL_RE.match(inst.cell_type):
        return "COMPLEX_COMB", in_p, out_p
    if INV_CELL_RE.match(inst.cell_type) and len(in_p) == 1:
        return "INV", in_p, out_p
    if BUF_CELL_RE.match(inst.cell_type) and len(in_p) == 1:
        return "BUF", in_p, out_p
    if len(in_p) > 1:
        return "COMPLEX_COMB", in_p, out_p
    return "UNKNOWN_CELL", in_p, out_p


def _build_parent_index(modules: dict[str, ModuleInfo]) -> dict[str, list[Instance]]:
    """Map child_module_name -> list of parent Instance objects instantiating it."""
    parents: dict[str, list[Instance]] = defaultdict(list)
    for mod in modules.values():
        for inst in mod.instances:
            if inst.cell_type in modules:
                parents[inst.cell_type].append(inst)
    return parents


def _find_local_drivers(
    mod: ModuleInfo,
    target_net: str,
    modules: dict[str, ModuleInfo],
    clk_pins: set[str],
) -> list[dict[str, Any]]:
    """Find all assign or cell/submodule output drivers of target_net in mod."""
    drivers: list[dict[str, Any]] = []
    t_base = _base_net(target_net)

    for lhs, rhs, lineno in mod.assigns:
        if lhs == target_net or _base_net(lhs) == t_base:
            drivers.append({"kind": "ASSIGN", "lhs": lhs, "rhs": rhs, "line": lineno})

    for inst in mod.instances:
        role, in_p, out_p = _classify_instance(inst, modules, clk_pins, set(COMMON_OUT_PINS))
        for pin, net in out_p:
            if net == target_net or (net and _base_net(net) == t_base):
                drivers.append({
                    "kind": "INSTANCE",
                    "role": role,
                    "inst": inst,
                    "driven_pin": pin,
                    "input_pins": in_p,
                    "output_pins": out_p,
                })
    return drivers


def cmd_trace(args: argparse.Namespace) -> int:
    paths = [Path(p) for p in args.netlist]
    missing = [str(p) for p in paths if not p.is_file()]
    if missing:
        print(json.dumps({"error": f"Netlist file(s) not found: {missing}"}), file=sys.stderr)
        return 2

    modules = parse_netlists(paths)
    if args.module not in modules:
        print(
            json.dumps({
                "error": f"Module '{args.module}' not found",
                "available_modules": sorted(modules.keys())[:30],
            }),
            file=sys.stderr,
        )
        return 2

    clk_pins = set(args.clk_pins.split(",")) if args.clk_pins else set(DEFAULT_CLK_PINS)
    parents = _build_parent_index(modules)
    cur_mod_name = args.module
    cur_mod = modules[cur_mod_name]
    hops: list[dict[str, Any]] = []

    if args.inst:
        matches = [i for i in cur_mod.instances if i.inst_name == args.inst]
        if not matches:
            print(
                json.dumps({"error": f"Instance '{args.inst}' not found in module '{args.module}'"}),
                file=sys.stderr,
            )
            return 2
        start_inst = matches[0]
        if not args.pin:
            print(json.dumps({"error": "--pin is required when --inst is specified"}), file=sys.stderr)
            return 2
        if args.pin not in start_inst.conns:
            print(
                json.dumps({
                    "error": f"Pin '{args.pin}' not connected on '{args.inst}' ({start_inst.cell_type})",
                    "connected_pins": start_inst.conns,
                }),
                file=sys.stderr,
            )
            return 2
        cur_net = start_inst.conns[args.pin]
        hops.append({
            "step": 0,
            "kind": "START_PIN",
            "module": cur_mod_name,
            "inst": start_inst.inst_name,
            "cell_type": start_inst.cell_type,
            "pin": args.pin,
            "net": cur_net,
            "file": cur_mod.file,
            "line": start_inst.line,
            "inversion_delta": 0,
            "cumulative_inversions": 0,
        })
        if not cur_net:
            result = {
                "status": "terminated",
                "termination": "unconnected_empty_pin",
                "total_inversions": 0,
                "parity": "indeterminate",
                "hops": hops,
                "evidence_note": "structural_inference_only: empty pin connection detected; verify in stdcell.v and GLS waveform",
            }
            print(json.dumps(result, indent=2, ensure_ascii=False))
            return 1 if args.strict else 0
    else:
        cur_net = _norm_net(args.net)
        hops.append({
            "step": 0,
            "kind": "START_NET",
            "module": cur_mod_name,
            "net": cur_net,
            "file": cur_mod.file,
            "line": cur_mod.start_line,
            "inversion_delta": 0,
            "cumulative_inversions": 0,
        })

    inversions = 0
    parity_reliable = True
    termination = "max_hops_reached"
    visited: set[tuple[str, str]] = set()
    step = 0

    while step < args.max_hops:
        step += 1
        if CONST_EXPR_RE.match(cur_net):
            hops.append({
                "step": step,
                "kind": "CONSTANT_LITERAL",
                "module": cur_mod_name,
                "net": cur_net,
                "inversion_delta": 0,
                "cumulative_inversions": inversions,
            })
            termination = "constant_tie"
            break

        state = (cur_mod_name, cur_net)
        if state in visited:
            termination = "cycle_detected"
            break
        visited.add(state)

        cur_mod = modules[cur_mod_name]
        drivers = _find_local_drivers(cur_mod, cur_net, modules, clk_pins)

        if len(drivers) > 1:
            hops.append({
                "step": step,
                "kind": "MULTI_DRIVER",
                "module": cur_mod_name,
                "net": cur_net,
                "driver_count": len(drivers),
                "drivers": [
                    (
                        {"kind": "ASSIGN", "rhs": d["rhs"], "line": d["line"]}
                        if d["kind"] == "ASSIGN"
                        else {
                            "kind": d["role"],
                            "inst": d["inst"].inst_name,
                            "cell_type": d["inst"].cell_type,
                            "pin": d["driven_pin"],
                            "line": d["inst"].line,
                        }
                    )
                    for d in drivers
                ],
                "inversion_delta": 0,
                "cumulative_inversions": inversions,
            })
            parity_reliable = False
            termination = "multi_driver_conflict"
            break

        if len(drivers) == 1:
            drv = drivers[0]
            if drv["kind"] == "ASSIGN":
                hops.append({
                    "step": step,
                    "kind": "ASSIGN",
                    "module": cur_mod_name,
                    "lhs": drv["lhs"],
                    "rhs": drv["rhs"],
                    "file": cur_mod.file,
                    "line": drv["line"],
                    "inversion_delta": 0,
                    "cumulative_inversions": inversions,
                })
                cur_net = drv["rhs"]
                continue

            inst: Instance = drv["inst"]
            role: str = drv["role"]
            in_p: list[tuple[str, str]] = drv["input_pins"]

            if role == "SUBMODULE":
                sub_mod = modules[inst.cell_type]
                hops.append({
                    "step": step,
                    "kind": "HIER_PORT_DOWN",
                    "module": cur_mod_name,
                    "inst": inst.inst_name,
                    "child_module": sub_mod.name,
                    "port": drv["driven_pin"],
                    "net": cur_net,
                    "file": cur_mod.file,
                    "line": inst.line,
                    "inversion_delta": 0,
                    "cumulative_inversions": inversions,
                })
                cur_mod_name = sub_mod.name
                cur_net = drv["driven_pin"]
                continue

            if role == "INV":
                inversions += 1
                src_pin, src_net = in_p[0]
                hops.append({
                    "step": step,
                    "kind": "INV",
                    "module": cur_mod_name,
                    "inst": inst.inst_name,
                    "cell_type": inst.cell_type,
                    "out_pin": drv["driven_pin"],
                    "in_pin": src_pin,
                    "in_net": src_net,
                    "file": cur_mod.file,
                    "line": inst.line,
                    "inversion_delta": 1,
                    "cumulative_inversions": inversions,
                })
                cur_net = src_net
                continue

            if role == "BUF":
                src_pin, src_net = in_p[0]
                hops.append({
                    "step": step,
                    "kind": "BUF",
                    "module": cur_mod_name,
                    "inst": inst.inst_name,
                    "cell_type": inst.cell_type,
                    "out_pin": drv["driven_pin"],
                    "in_pin": src_pin,
                    "in_net": src_net,
                    "file": cur_mod.file,
                    "line": inst.line,
                    "inversion_delta": 0,
                    "cumulative_inversions": inversions,
                })
                cur_net = src_net
                continue

            if role == "TIE":
                hops.append({
                    "step": step,
                    "kind": "TIE_CELL",
                    "module": cur_mod_name,
                    "inst": inst.inst_name,
                    "cell_type": inst.cell_type,
                    "out_pin": drv["driven_pin"],
                    "net": cur_net,
                    "file": cur_mod.file,
                    "line": inst.line,
                    "inversion_delta": 0,
                    "cumulative_inversions": inversions,
                })
                termination = "constant_tie"
                break

            if role == "COMPLEX_COMB":
                hops.append({
                    "step": step,
                    "kind": "COMPLEX_COMB",
                    "module": cur_mod_name,
                    "inst": inst.inst_name,
                    "cell_type": inst.cell_type,
                    "out_pin": drv["driven_pin"],
                    "inputs": dict(in_p),
                    "file": cur_mod.file,
                    "line": inst.line,
                    "inversion_delta": None,
                    "cumulative_inversions": inversions,
                    "note": "Complex/multi-input gate (e.g. NAND/NOR/MUX/ISO); inspect side inputs & control pins before judging polarity.",
                })
                parity_reliable = False
                termination = "complex_comb_gate"
                break

            if role == "SEQ":
                hops.append({
                    "step": step,
                    "kind": "SEQ_BOUNDARY",
                    "module": cur_mod_name,
                    "inst": inst.inst_name,
                    "cell_type": inst.cell_type,
                    "out_pin": drv["driven_pin"],
                    "inputs": dict(in_p),
                    "file": cur_mod.file,
                    "line": inst.line,
                    "inversion_delta": 1 if drv["driven_pin"].upper() == "QN" else 0,
                    "cumulative_inversions": inversions + (1 if drv["driven_pin"].upper() == "QN" else 0),
                    "note": "Sequential cell boundary (e.g. reset synchronizer flop or ICG).",
                })
                if drv["driven_pin"].upper() == "QN":
                    inversions += 1
                if args.through_seq and "D" in dict(in_p) and dict(in_p)["D"]:
                    cur_net = dict(in_p)["D"]
                    continue
                termination = "sequential_boundary"
                break

            # UNKNOWN_CELL
            hops.append({
                "step": step,
                "kind": "UNKNOWN_CELL",
                "module": cur_mod_name,
                "inst": inst.inst_name,
                "cell_type": inst.cell_type,
                "out_pin": drv["driven_pin"],
                "inputs": dict(in_p),
                "file": cur_mod.file,
                "line": inst.line,
                "inversion_delta": None,
                "cumulative_inversions": inversions,
                "note": "Unknown cell type; run `lib-check --lib <stdcell.v> --cell <cell_type>` to verify polarity.",
            })
            parity_reliable = False
            termination = "unknown_cell_check_lib"
            break

        # No local driver: check if cur_net is an input/inout port of cur_mod
        port_key = _base_net(cur_net)
        port_dir = cur_mod.ports.get(port_key)
        if port_dir in ("input", "inout", "unknown"):
            parent_insts = parents.get(cur_mod_name, [])
            if not parent_insts:
                hops.append({
                    "step": step,
                    "kind": "TOP_PORT",
                    "module": cur_mod_name,
                    "port": port_key,
                    "direction": port_dir,
                    "file": cur_mod.file,
                    "line": cur_mod.start_line,
                    "inversion_delta": 0,
                    "cumulative_inversions": inversions,
                })
                termination = "top_level_port"
                break
            if len(parent_insts) > 1:
                hops.append({
                    "step": step,
                    "kind": "MULTI_PARENT_PORT",
                    "module": cur_mod_name,
                    "port": port_key,
                    "parents": [
                        {
                            "parent_module": pi.module,
                            "inst": pi.inst_name,
                            "parent_net": pi.conns.get(port_key, ""),
                            "line": pi.line,
                        }
                        for pi in parent_insts
                    ],
                    "inversion_delta": 0,
                    "cumulative_inversions": inversions,
                })
                termination = "multi_parent_instantiation"
                break
            pi = parent_insts[0]
            parent_net = pi.conns.get(port_key, "")
            hops.append({
                "step": step,
                "kind": "HIER_PORT_UP",
                "from_module": cur_mod_name,
                "port": port_key,
                "parent_module": pi.module,
                "parent_inst": pi.inst_name,
                "parent_net": parent_net,
                "file": modules[pi.module].file,
                "line": pi.line,
                "inversion_delta": 0,
                "cumulative_inversions": inversions,
            })
            if not parent_net:
                parity_reliable = False
                termination = "unconnected_parent_port"
                break
            cur_mod_name = pi.module
            cur_net = parent_net
            continue

        # Not driven locally and not a module input port
        hops.append({
            "step": step,
            "kind": "NO_LOCAL_DRIVER",
            "module": cur_mod_name,
            "net": cur_net,
            "file": cur_mod.file,
            "line": cur_mod.start_line,
            "inversion_delta": 0,
            "cumulative_inversions": inversions,
        })
        parity_reliable = False
        termination = "no_local_driver_found"
        break

    parity = ("odd" if inversions % 2 == 1 else "even") if parity_reliable else "indeterminate"
    result = {
        "status": "ok",
        "termination": termination,
        "total_inversions": inversions,
        "parity": parity,
        "hop_count": len(hops),
        "hops": hops,
        "evidence_note": (
            "structural_inference_only: cross-check cell UDP polarity via `lib-check` "
            "and confirm active phase via GLS waveform before filing RTL/PD defect."
        ),
    }
    print(json.dumps(result, indent=2, ensure_ascii=False))
    if args.strict and termination in (
        "unconnected_empty_pin",
        "unconnected_parent_port",
        "no_local_driver_found",
        "multi_driver_conflict",
    ):
        return 1
    return 0


def _is_tied_zero(net: str, mod: ModuleInfo) -> bool:
    n = net.strip()
    if n in ("1'b0", "1'h0", "1'd0", "'0", "0"):
        return True
    # Check if driven by TIEL / TIE0 / assign = 1'b0
    for lhs, rhs, _ in mod.assigns:
        if lhs == n and rhs in ("1'b0", "1'h0", "1'd0", "'0", "0"):
            return True
    for inst in mod.instances:
        if re.match(r"^(?:[A-Z0-9]+_)?TIE(?:L|LO|0)", inst.cell_type, re.I):
            for pin, conn in inst.conns.items():
                if pin in COMMON_OUT_PINS and conn == n:
                    return True
    return False


def cmd_scan_flops(args: argparse.Namespace) -> int:
    paths = [Path(p) for p in args.netlist]
    missing = [str(p) for p in paths if not p.is_file()]
    if missing:
        print(json.dumps({"error": f"Netlist file(s) not found: {missing}"}), file=sys.stderr)
        return 2

    modules = parse_netlists(paths)
    if args.module not in modules:
        print(
            json.dumps({
                "error": f"Module '{args.module}' not found",
                "available_modules": sorted(modules.keys())[:30],
            }),
            file=sys.stderr,
        )
        return 2

    clear_pins = set(args.clear_pins.split(",")) if args.clear_pins else set(DEFAULT_CLEAR_PINS)
    set_pins = set(args.set_pins.split(",")) if args.set_pins else set(DEFAULT_SET_PINS)
    clk_pins = set(args.clk_pins.split(",")) if args.clk_pins else set(DEFAULT_CLK_PINS)
    se_pins = set(args.se_pins.split(",")) if args.se_pins else set(DEFAULT_SE_PINS)

    mod = modules[args.module]
    flops: list[Instance] = []
    for inst in mod.instances:
        if inst.cell_type in modules:
            continue
        has_clk = any(p in clk_pins for p in inst.conns)
        is_dff = bool(re.match(r"^(?:[A-Z0-9]+_)?(?:S?DFF|DF|SDFF|EDFF|RDFF)", inst.cell_type, re.I))
        if has_clk and (is_dff or any(p in inst.conns for p in ("D", "Q", "QN"))):
            flops.append(inst)

    unreset_flops: list[dict[str, Any]] = []
    empty_pin_connections: list[dict[str, Any]] = []
    scan_enable_issues: list[dict[str, Any]] = []
    clear_groups: dict[tuple[str, str], list[str]] = defaultdict(list)
    set_groups: dict[tuple[str, str], list[str]] = defaultdict(list)

    for fl in flops:
        found_clear = [(p, fl.conns[p]) for p in fl.conns if p in clear_pins]
        found_set = [(p, fl.conns[p]) for p in fl.conns if p in set_pins]
        found_se = [(p, fl.conns[p]) for p in fl.conns if p in se_pins]

        if not found_clear and not found_set:
            unreset_flops.append({
                "inst": fl.inst_name,
                "cell_type": fl.cell_type,
                "line": fl.line,
            })

        for pin, net in found_clear:
            if not net:
                empty_pin_connections.append({
                    "inst": fl.inst_name, "cell_type": fl.cell_type, "pin": pin, "line": fl.line
                })
            else:
                clear_groups[(pin, net)].append(fl.inst_name)

        for pin, net in found_set:
            if not net:
                empty_pin_connections.append({
                    "inst": fl.inst_name, "cell_type": fl.cell_type, "pin": pin, "line": fl.line
                })
            else:
                set_groups[(pin, net)].append(fl.inst_name)

        for pin, net in found_se:
            if not net:
                empty_pin_connections.append({
                    "inst": fl.inst_name, "cell_type": fl.cell_type, "pin": pin, "line": fl.line
                })
                scan_enable_issues.append({
                    "inst": fl.inst_name, "cell_type": fl.cell_type, "pin": pin, "net": "<EMPTY>",
                    "reason": "empty_scan_enable_pin", "line": fl.line,
                })
            elif not _is_tied_zero(net, mod):
                scan_enable_issues.append({
                    "inst": fl.inst_name, "cell_type": fl.cell_type, "pin": pin, "net": net,
                    "reason": "scan_enable_not_tied_0_verify_gls_tb_constraint", "line": fl.line,
                })

    report = {
        "module": mod.name,
        "file": mod.file,
        "summary": {
            "total_flops": len(flops),
            "unreset_flop_count": len(unreset_flops),
            "empty_pin_connection_count": len(empty_pin_connections),
            "distinct_clear_pin_net_pairs": len(clear_groups),
            "distinct_set_pin_net_pairs": len(set_groups),
            "scan_enable_non_zero_count": len(scan_enable_issues),
        },
        "clear_pin_net_groups": [
            {"pin": p, "net": n, "count": len(insts), "sample_insts": insts[:5]}
            for (p, n), insts in sorted(clear_groups.items(), key=lambda kv: -len(kv[1]))
        ],
        "set_pin_net_groups": [
            {"pin": p, "net": n, "count": len(insts), "sample_insts": insts[:5]}
            for (p, n), insts in sorted(set_groups.items(), key=lambda kv: -len(kv[1]))
        ],
        "unreset_flops": unreset_flops[:30],
        "empty_pin_connections": empty_pin_connections[:30],
        "scan_enable_issues": scan_enable_issues[:30],
        "note": (
            "Pin classification uses configured aliases; for unfamiliar foundry cells "
            "run `lib-check` on the compiled stdcell.v as ground truth."
        ),
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))
    if args.strict and (empty_pin_connections or scan_enable_issues):
        return 1
    return 0


def cmd_lib_check(args: argparse.Namespace) -> int:
    lib_path = Path(args.lib)
    if not lib_path.is_file():
        print(json.dumps({"error": f"Library file not found: {lib_path}"}), file=sys.stderr)
        return 2

    with _open_text(lib_path) as fh:
        lines = fh.read().splitlines()

    def extract_blocks(keyword: str) -> dict[str, tuple[int, int, list[str]]]:
        blocks: dict[str, tuple[int, int, list[str]]] = {}
        start_re = re.compile(rf"^\s*{keyword}\s+({IDENT_PAT})\b")
        end_re = re.compile(rf"^\s*end{keyword}\b")
        cur_name: str | None = None
        cur_start = 0
        cur_lines: list[str] = []
        for lineno, line in enumerate(lines, 1):
            if cur_name is None:
                m = start_re.match(line)
                if m:
                    cur_name = m.group(1)
                    cur_start = lineno
                    cur_lines = [f"{lineno}: {line}"]
            else:
                cur_lines.append(f"{lineno}: {line}")
                if end_re.match(line):
                    blocks[cur_name] = (cur_start, lineno, cur_lines)
                    cur_name = None
                    cur_lines = []
        return blocks

    mods = extract_blocks("module")
    prims = extract_blocks("primitive")

    results: list[dict[str, Any]] = []
    missing_cells: list[str] = []
    for cell in args.cell:
        if cell not in mods:
            missing_cells.append(cell)
            continue
        s_line, e_line, body_lines = mods[cell]
        body_text = "\n".join(body_lines)

        # Detect internal `not(inner, pin)` polarity inversions common in stdcell UDP wrappers
        inverted_pins: list[dict[str, str]] = []
        for nm in re.finditer(r"\bnot\s*(?:#\s*\([^)]*\))?\s*(?:[A-Za-z0-9_]+\s*)?\(\s*([A-Za-z0-9_]+)\s*,\s*([A-Za-z0-9_]+)\s*\)", body_text):
            inverted_pins.append({"internal_net": nm.group(1), "from_pin": nm.group(2)})

        # Find any referenced primitives defined in the same library file
        referenced_prims: list[dict[str, Any]] = []
        for pname, (ps, pe, plines) in prims.items():
            if re.search(rf"\b{re.escape(pname)}\b", body_text):
                referenced_prims.append({
                    "primitive": pname,
                    "start_line": ps,
                    "end_line": pe,
                    "snippet": plines[:40],
                })

        results.append({
            "cell": cell,
            "file": str(lib_path),
            "start_line": s_line,
            "end_line": e_line,
            "internal_inversions": inverted_pins,
            "module_snippet": body_lines[:60],
            "referenced_primitives": referenced_prims,
        })

    out = {
        "lib_file": str(lib_path),
        "found_count": len(results),
        "missing_cells": missing_cells,
        "cells": results,
    }
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 1 if missing_cells else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_tr = sub.add_parser("trace", help="Trace upstream driver chain across hierarchy from a flop pin or net")
    p_tr.add_argument("--netlist", nargs="+", required=True, help="Compiled netlist .v / .v.gz file(s)")
    p_tr.add_argument("--module", required=True, help="Module containing target instance/net")
    grp = p_tr.add_mutually_exclusive_group(required=True)
    grp.add_argument("--inst", help="Target instance name inside --module")
    grp.add_argument("--net", help="Target net name inside --module")
    p_tr.add_argument("--pin", help="Pin name on --inst (e.g. CDN, CD, CN, RN, SDN, SN, SE, CP)")
    p_tr.add_argument("--clk-pins", default="", help="Comma-separated clock pin overrides")
    p_tr.add_argument("--max-hops", type=int, default=40, help="Maximum upstream hops (default: 40)")
    p_tr.add_argument("--through-seq", action="store_true", help="Continue tracing through sequential .D pin")
    p_tr.add_argument("--strict", action="store_true", help="Exit 1 on empty/unconnected/missing/multi-driver")

    p_sc = sub.add_parser("scan-flops", help="Inspect flops in a target failing module (unreset, empty pins, SE tie-offs)")
    p_sc.add_argument("--netlist", nargs="+", required=True, help="Compiled netlist .v / .v.gz file(s)")
    p_sc.add_argument("--module", required=True, help="Target failing module name")
    p_sc.add_argument("--clear-pins", default="", help="Comma-separated async clear pin names (default includes CDN,CD,CN,RN,R,CLRN,CLR,RSTN,RST,RDN)")
    p_sc.add_argument("--set-pins", default="", help="Comma-separated async set pin names (default includes SDN,SD,SN,SETN,SET,PREN,PRE)")
    p_sc.add_argument("--clk-pins", default="", help="Comma-separated clock pin names (default includes CP,CK,CLK,CPN,CKN)")
    p_sc.add_argument("--se-pins", default="", help="Comma-separated scan-enable pin names (default includes SE,TE,SM)")
    p_sc.add_argument("--strict", action="store_true", help="Exit 1 if empty pins or non-zero SE pins exist")

    p_lb = sub.add_parser("lib-check", help="Quote exact stdcell module & UDP primitive lines from compiled stdcell.v")
    p_lb.add_argument("--lib", required=True, help="Compiled standard-cell Verilog library (.v or .v.gz)")
    p_lb.add_argument("--cell", nargs="+", required=True, help="Standard cell name(s) to inspect")

    args = ap.parse_args(argv)
    if args.cmd == "trace":
        return cmd_trace(args)
    if args.cmd == "scan-flops":
        return cmd_scan_flops(args)
    return cmd_lib_check(args)


if __name__ == "__main__":
    raise SystemExit(main())
