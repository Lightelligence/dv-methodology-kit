#!/usr/bin/env python3
"""Deterministic VCS log analyzer for reset-release timing, settle gaps, and RTL-vs-GLS diffs.

Inspects single VCS simulation logs (`--log`) or paired RTL vs GLS logs
(`--rtl-log` + `--gls-log`) for:
- Acceleration / reset-compression plusargs (`+SKIP_*`, `+FAST_*`, `+SHORT_RST*`,
  `+BYPASS_PLL*`, `+NO_LOCK*`) and dangerous GLS bypass flags (`+notimingcheck`,
  `+nospecify`, `+no_tchk_msg`, `+delay_mode_zero`)
- Key reset timeline anchors (`reset_assert`, `reset_release`, `pll_lock`,
  `settle_done`, `first_tx`, `first_error`) normalized to nanoseconds
- Reset pulse width and `reset_release -> first_tx` gap (ns and domain clock
  cycles when `--clk-period-ns` is provided), flagging zero-timestamp collisions
  and insufficient settle windows
- GLS SDF timing violations (`$recovery`, `$removal`, `$recrem`, `$setuphold`,
  `$setup`, `$hold`, `$width`), correlating violations occurring near the
  reset-release window
- `uvm_hdl_force` / `force` occurrences

Pure Python 3 standard library only. Read-only, zero temporary files.
"""

from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys
from typing import Any

UNIT_TO_NS = {
    "fs": 1e-6,
    "ps": 1e-3,
    "ns": 1.0,
    "us": 1e3,
    "ms": 1e6,
    "s": 1e9,
}

# Common VCS / UVM / UVMF timestamp formats
TIME_PATTERNS = (
    re.compile(r"@\s*(\d+(?:\.\d+)?)\s*(fs|ps|ns|us|ms|s)\b", re.I),
    re.compile(r"\bTime:\s*(\d+(?:\.\d+)?)\s*(fs|ps|ns|us|ms|s)\b", re.I),
    re.compile(r"\bt\s*=\s*(\d+(?:\.\d+)?)\s*(fs|ps|ns|us|ms|s)\b", re.I),
    re.compile(r"\{\s*(\d+(?:\.\d+)?)\s*\}"),  # custom UVMF `{ 5420.125}`
    re.compile(r"@\s*(\d+(?:\.\d+)?)\b"),
)

PLUSARG_RE = re.compile(r"(?:^|\s)(\+[A-Za-z0-9_./=:-]+)")
CMD_LINE_RE = re.compile(r"(?:^\s*(?:Command|Cmd|Invocation)\s*:|\bsimv\b)", re.I)

ACCEL_PLUSARG_RE = re.compile(
    r"^\+(?:SKIP_|FAST_|SHORT_RST|BYPASS_PLL|NO_LOCK|NO_PLL|QUICK_INIT|MIN_RST)",
    re.I,
)
DANGEROUS_GLS_PLUSARG_RE = re.compile(
    r"^\+(?:notimingcheck|nospecify|no_tchk_msg|delay_mode_zero)\b",
    re.I,
)

DEFAULT_ASSERT_RE = re.compile(
    r"\b(?:apply_reset|reset[_\s-]*assert(?:ed)?|rstn?[_\s-]*assert(?:ed)?|assert(?:ing)?\s+reset)\b",
    re.I,
)
DEFAULT_RELEASE_RE = re.compile(
    r"\b(?:reset[_\s-]*(?:de-?assert(?:ed)?|release[d]?)|rstn?[_\s-]*(?:de-?assert(?:ed)?|release[d]?)|de-?assert(?:ing)?\s+reset|release[d]?\s+reset)\b",
    re.I,
)
DEFAULT_PLL_LOCK_RE = re.compile(
    r"\b(?:d?pll[_\s-]*lock(?:ed)?|clock[_\s-]*lock(?:ed)?)\b",
    re.I,
)
DEFAULT_SETTLE_RE = re.compile(
    r"\b(?:reset[_\s-]*settle[d]?|settle[_\s-]*(?:done|complete|finished)|post[_\s-]*reset[_\s-]*wait[_\s-]*done)\b",
    re.I,
)
DEFAULT_FIRST_TX_RE = re.compile(
    r"\b(?:first[_\s-]*(?:tx|txn|trans|access|stim)|(?:q?spi|apb|axi|ahb|i2c|uart|csr|reg)[_\s-]*(?:read|write|tx|txn|access|start)|cs_n\s*(?:low|assert|fall))\b",
    re.I,
)
FIRST_ERROR_RE = re.compile(
    r"(?:^\s*UVM_(?:ERROR|FATAL)\b|^\s*%[EF]-\(|^\s*Error-\[|\bAssertion\b.*\bfailed\b)",
    re.I,
)
TIMING_VIOL_RE = re.compile(
    r"(?:Timing\s+violation|\$(recovery|removal|recrem|setuphold|setup|hold|width|period)\b)",
    re.I,
)
FORCE_RE = re.compile(r"\b(?:uvm_hdl_force|hdl_force|force\s+[A-Za-z0-9_.\[\]]+)\b", re.I)


def _extract_time_ns(line: str, default_unit: str) -> float | None:
    for pat in TIME_PATTERNS:
        m = pat.search(line)
        if m:
            val = float(m.group(1))
            unit = m.group(2).lower() if m.lastindex and m.lastindex >= 2 else default_unit.lower()
            scale = UNIT_TO_NS.get(unit, 1.0)
            return round(val * scale, 6)
    return None


def analyze_log(
    log_path: Path,
    *,
    clk_period_ns: float | None,
    min_settle_cycles: float,
    min_reset_cycles: float,
    near_window_ns: float,
    default_unit: str,
    assert_re: re.Pattern[str],
    release_re: re.Pattern[str],
    settle_re: re.Pattern[str],
    first_tx_re: re.Pattern[str],
) -> dict[str, Any]:
    plusargs: set[str] = set()
    accel_plusargs: list[str] = []
    dangerous_flags: list[str] = []

    anchors: dict[str, dict[str, Any] | None] = {
        "reset_assert": None,
        "reset_release": None,
        "pll_lock": None,
        "settle_done": None,
        "first_tx": None,
        "first_error": None,
    }
    timing_violations: list[dict[str, Any]] = []
    timing_by_kind: Counter[str] = Counter()
    force_hits: list[dict[str, Any]] = []

    lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
    for lineno, line in enumerate(lines, 1):
        if CMD_LINE_RE.search(line):
            for pm in PLUSARG_RE.finditer(line):
                plusargs.add(pm.group(1))

        t_ns = _extract_time_ns(line, default_unit)

        if anchors["reset_assert"] is None and assert_re.search(line):
            anchors["reset_assert"] = {"line": lineno, "time_ns": t_ns, "text": line.strip()[:160]}
        if anchors["reset_release"] is None and release_re.search(line):
            anchors["reset_release"] = {"line": lineno, "time_ns": t_ns, "text": line.strip()[:160]}
        if anchors["pll_lock"] is None and DEFAULT_PLL_LOCK_RE.search(line):
            anchors["pll_lock"] = {"line": lineno, "time_ns": t_ns, "text": line.strip()[:160]}
        if anchors["settle_done"] is None and settle_re.search(line):
            anchors["settle_done"] = {"line": lineno, "time_ns": t_ns, "text": line.strip()[:160]}

        # Only record first_tx on lines that are not obviously the reset assert/release line itself
        if (
            anchors["first_tx"] is None
            and first_tx_re.search(line)
            and not CMD_LINE_RE.search(line)
        ):
            anchors["first_tx"] = {"line": lineno, "time_ns": t_ns, "text": line.strip()[:160]}

        if anchors["first_error"] is None and FIRST_ERROR_RE.search(line):
            # Skip UVM summary count lines like "UVM_ERROR :    0"
            if not re.match(r"^\s*UVM_(?:ERROR|FATAL)\s*:\s*\d+\s*$", line):
                anchors["first_error"] = {"line": lineno, "time_ns": t_ns, "text": line.strip()[:160]}

        tm = TIMING_VIOL_RE.search(line)
        if tm:
            kind = f"${tm.group(1).lower()}" if tm.group(1) else "timing_violation"
            timing_by_kind[kind] += 1
            timing_violations.append({"line": lineno, "time_ns": t_ns, "kind": kind, "text": line.strip()[:160]})

        if FORCE_RE.search(line) and not CMD_LINE_RE.search(line):
            force_hits.append({"line": lineno, "time_ns": t_ns, "text": line.strip()[:160]})

    for p in sorted(plusargs):
        if ACCEL_PLUSARG_RE.match(p):
            accel_plusargs.append(p)
        if DANGEROUS_GLS_PLUSARG_RE.match(p):
            dangerous_flags.append(p)

    t_assert = (anchors["reset_assert"] or {}).get("time_ns")
    t_rel = (anchors["reset_release"] or {}).get("time_ns")
    t_tx = (anchors["first_tx"] or {}).get("time_ns")
    t_err = (anchors["first_error"] or {}).get("time_ns")

    reset_pulse_ns = round(t_rel - t_assert, 6) if (t_assert is not None and t_rel is not None) else None
    rel_to_tx_ns = round(t_tx - t_rel, 6) if (t_rel is not None and t_tx is not None) else None
    rel_to_err_ns = round(t_err - t_rel, 6) if (t_rel is not None and t_err is not None) else None

    reset_pulse_cycles = (
        round(reset_pulse_ns / clk_period_ns, 3)
        if (reset_pulse_ns is not None and clk_period_ns and clk_period_ns > 0)
        else None
    )
    rel_to_tx_cycles = (
        round(rel_to_tx_ns / clk_period_ns, 3)
        if (rel_to_tx_ns is not None and clk_period_ns and clk_period_ns > 0)
        else None
    )

    near_rel_violations: list[dict[str, Any]] = []
    if t_rel is not None:
        for v in timing_violations:
            if v["time_ns"] is not None and abs(v["time_ns"] - t_rel) <= near_window_ns:
                near_rel_violations.append(v)

    flags: list[str] = []
    if rel_to_tx_ns is not None and rel_to_tx_ns <= 0:
        flags.append(f"zero_timestamp_collision: release_to_first_tx_ns={rel_to_tx_ns}")
    if rel_to_tx_cycles is not None and 0 < rel_to_tx_cycles < min_settle_cycles:
        flags.append(
            f"insufficient_settle_cycles: {rel_to_tx_cycles} < min_settle_cycles({min_settle_cycles})"
        )
    if reset_pulse_cycles is not None and reset_pulse_cycles < min_reset_cycles:
        flags.append(
            f"short_reset_pulse: {reset_pulse_cycles} < min_reset_cycles({min_reset_cycles})"
        )
    if dangerous_flags:
        flags.append(f"dangerous_gls_bypass: {','.join(dangerous_flags)}")
    if near_rel_violations:
        flags.append(
            f"timing_violations_near_reset_release: {len(near_rel_violations)} within +/-{near_window_ns}ns"
        )
    if force_hits:
        flags.append(f"hdl_force_detected: {len(force_hits)} occurrence(s)")

    return {
        "log_path": str(log_path),
        "plusargs": {
            "all_count": len(plusargs),
            "acceleration": accel_plusargs,
            "dangerous_gls_bypass": dangerous_flags,
            "all_sorted": sorted(plusargs),
        },
        "anchors": anchors,
        "timing_gaps": {
            "clk_period_ns": clk_period_ns,
            "reset_pulse_ns": reset_pulse_ns,
            "reset_pulse_cycles": reset_pulse_cycles,
            "release_to_first_tx_ns": rel_to_tx_ns,
            "release_to_first_tx_cycles": rel_to_tx_cycles,
            "release_to_first_error_ns": rel_to_err_ns,
        },
        "timing_violations": {
            "total": len(timing_violations),
            "by_kind": dict(sorted(timing_by_kind.items())),
            "near_reset_release_count": len(near_rel_violations),
            "near_reset_release_samples": near_rel_violations[:10],
            "first_samples": timing_violations[:10],
        },
        "force_hits": force_hits[:10],
        "flags": flags,
    }


def _compile_opt_re(pattern: str | None, default: re.Pattern[str]) -> re.Pattern[str]:
    return re.compile(pattern, re.I) if pattern else default


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--log", default=None, help="Single VCS simulation log to analyze")
    ap.add_argument("--rtl-log", default=None, help="RTL VCS log for RTL-vs-GLS diff")
    ap.add_argument("--gls-log", default=None, help="GLS/gatesim VCS log for RTL-vs-GLS diff")
    ap.add_argument("--clk-period-ns", type=float, default=None, help="Target domain clock period in ns for cycle conversion")
    ap.add_argument("--min-settle-cycles", type=float, default=16.0, help="Minimum required settle cycles after reset release (default: 16)")
    ap.add_argument("--min-reset-cycles", type=float, default=4.0, help="Minimum required reset pulse width in cycles (default: 4)")
    ap.add_argument("--near-window-ns", type=float, default=500.0, help="Window (+/- ns) around reset release to flag timing violations (default: 500)")
    ap.add_argument("--default-unit", default="ns", choices=sorted(UNIT_TO_NS.keys()), help="Unit for unitless timestamps (default: ns)")
    ap.add_argument("--assert-re", default=None, help="Custom regex for reset assert log line")
    ap.add_argument("--release-re", default=None, help="Custom regex for reset release log line")
    ap.add_argument("--settle-re", default=None, help="Custom regex for settle done log line")
    ap.add_argument("--first-tx-re", default=None, help="Custom regex for first stimulus/transaction log line")
    ap.add_argument(
        "--strict",
        action="store_true",
        help="Exit 1 on zero-timestamp collision, insufficient settle, short reset pulse, dangerous GLS flags, or timing violations near reset release",
    )
    args = ap.parse_args(argv)

    if not args.log and not (args.rtl_log and args.gls_log):
        ap.error("Provide either --log or both --rtl-log and --gls-log.")

    kwargs = {
        "clk_period_ns": args.clk_period_ns,
        "min_settle_cycles": args.min_settle_cycles,
        "min_reset_cycles": args.min_reset_cycles,
        "near_window_ns": args.near_window_ns,
        "default_unit": args.default_unit,
        "assert_re": _compile_opt_re(args.assert_re, DEFAULT_ASSERT_RE),
        "release_re": _compile_opt_re(args.release_re, DEFAULT_RELEASE_RE),
        "settle_re": _compile_opt_re(args.settle_re, DEFAULT_SETTLE_RE),
        "first_tx_re": _compile_opt_re(args.first_tx_re, DEFAULT_FIRST_TX_RE),
    }

    report: dict[str, Any] = {}
    strict_fail = False

    if args.log:
        lp = Path(args.log)
        if not lp.is_file():
            print(json.dumps({"error": f"Log file not found: {lp}"}), file=sys.stderr)
            return 2
        res = analyze_log(lp, **kwargs)
        report["single"] = res
        if any(
            f.startswith((
                "zero_timestamp_collision",
                "insufficient_settle_cycles",
                "short_reset_pulse",
                "dangerous_gls_bypass",
                "timing_violations_near_reset_release",
            ))
            for f in res["flags"]
        ):
            strict_fail = True

    if args.rtl_log and args.gls_log:
        rp, gp = Path(args.rtl_log), Path(args.gls_log)
        for p in (rp, gp):
            if not p.is_file():
                print(json.dumps({"error": f"Log file not found: {p}"}), file=sys.stderr)
                return 2
        rtl_res = analyze_log(rp, **kwargs)
        gls_res = analyze_log(gp, **kwargs)

        rtl_set = set(rtl_res["plusargs"]["all_sorted"])
        gls_set = set(gls_res["plusargs"]["all_sorted"])
        gls_only = sorted(gls_set - rtl_set)
        rtl_only = sorted(rtl_set - gls_set)
        gls_only_accel = [p for p in gls_only if ACCEL_PLUSARG_RE.match(p)]

        report["rtl"] = rtl_res
        report["gls"] = gls_res
        report["rtl_vs_gls_diff"] = {
            "gls_only_plusargs": gls_only,
            "rtl_only_plusargs": rtl_only,
            "gls_only_acceleration_plusargs": gls_only_accel,
            "rtl_release_to_tx_ns": rtl_res["timing_gaps"]["release_to_first_tx_ns"],
            "gls_release_to_tx_ns": gls_res["timing_gaps"]["release_to_first_tx_ns"],
            "rtl_timing_violations": rtl_res["timing_violations"]["total"],
            "gls_timing_violations": gls_res["timing_violations"]["total"],
        }
        if any(
            f.startswith((
                "zero_timestamp_collision",
                "insufficient_settle_cycles",
                "short_reset_pulse",
                "dangerous_gls_bypass",
                "timing_violations_near_reset_release",
            ))
            for f in gls_res["flags"]
        ):
            strict_fail = True

    print(json.dumps(report, indent=2, ensure_ascii=False))
    if args.strict and strict_fail:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
