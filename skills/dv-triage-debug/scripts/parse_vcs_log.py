#!/usr/bin/env python3
"""Deterministic VCS / UVM / UVMF / SVA / LSF simulation log parser.

Extracts first causal error, stage classification, simulation timestamp, seed,
UVM/UVMF/SVA hierarchy, FSDB/compile/rerun hints, sibling .pass/.err markers,
and cascading error counts into compact JSON (<2 KB typical) so the agent never
dumps huge raw logs into context.

Pure Python 3 standard library only (RHEL 7/8 compatible).
"""

from __future__ import annotations

import argparse
from collections import Counter
import json
import os
import re
import sys
from typing import Any

# Stage / error patterns ordered by priority
ENV_PATTERNS = [
    (re.compile(r"No license key|Unable to checkout license|FLEXlm|SNPSLMD", re.I), "license_error"),
    (
        re.compile(
            r"Host load exceeded threshold|TERM_MEMLIMIT|TERM_RUNLIMIT|Exited with exit code 137"
            r"|^\s*(?:Killed|Segmentation fault|Bus error)\b"
        ),
        "lsf_resource_kill",
    ),
    (re.compile(r"command not found|No such file or directory.*(vcs|simv|verdi|simmer)", re.I), "env_missing_tool"),
]

COMPILE_PATTERNS = [
    re.compile(r"^Error-\[([^\]]+)\]\s*(.*)"),
    re.compile(r"^\*\* Error(?:\s*\([^)]+\))?:\s*(.*)"),
    re.compile(r"^Syntax error\b(.*)", re.I),
]

UVM_ERROR_RE = re.compile(
    r"^(UVM_ERROR|UVM_FATAL)\s+(?:([^\s@]+)\((\d+)\)\s+)?@\s*([0-9eE.+_-]+(?:\s*[fpnum]?s)?)\s*:\s*([^\s\[]+)\s*\[([^\]]+)\]\s*(.*)"
)
UVM_SIMPLE_RE = re.compile(
    r"^(UVM_ERROR|UVM_FATAL)\s+@\s*([0-9eE.+_-]+(?:\s*[fpnum]?s)?)\s*:\s*(.*)"
)
# XinAnRiver / UVMF custom report server format:
#   %E-(file.svh: 123)[hier.path]{ 823456.789} message
#   %E-(+file.svh:_708)[top_level_sequence____]{_887001.304} message
#   %F-(+file.svh:*708)[top_level_sequence****]{*887001.304} message
#   %E- VCS timeout wave flush failed: ...
CUSTOM_UVM_STRUCTURED_RE = re.compile(
    r"^%([EFW])-\([\s_*]*([^:)]*?)[\s_*]*:[\s_*]*(\d+)[\s_*]*\)\[([^\]]*)\]\{[\s_*]*([^}]+?)[\s_*]*\}\s*(.*)"
)
CUSTOM_UVM_SIMPLE_RE = re.compile(r"^%([EF])-\s*(.*)")

SVA_FAIL_RE = re.compile(
    r'^(?:Error:\s+)?"([^"]+)",\s*(\d+):\s*([^\s:]+).*?(?:at time|started at|failed at)\s*([0-9eE.+_-]+(?:\s*[fpnum]?s)?)(.*)',
    re.I,
)
SVA_ALT_RE = re.compile(
    r"^(?:\*\*\s*)?(?:Error|Fatal):\s*(?:Assertion|SVA)\s+(.*)|SVA_CHECKER_ERROR\b(.*)|Assertion FAILURE\b(.*)|: Assertion .* failed\.|\*W,ASRTST .*has failed",
    re.I,
)
RAL_ALIAS_RE = re.compile(
    r"UVM_WARNING .*uvm_reg_map.*RegModel.*In map .*(?:overlaps with address|overlaps existing memory|maps to same address)",
    re.I,
)
SOLVER_OR_MEM_ERR_RE = re.compile(r"\b(?:Solver failed|VIRL_MEM_ERR|ERROR\.\.FAILURE|FATAL\.\.FAILURE)\b")
TIMEOUT_RE = re.compile(
    r"(PH_TIMEOUT|TEST_TIMEOUT|watchdog.*timeout|simulation timed out|reached max.*time|timeout after|SIMMER_VCS_TIMEOUT)",
    re.I,
)
UVM_REPORT_COUNT_RE = re.compile(r"^(UVM_INFO|UVM_WARNING|UVM_ERROR|UVM_FATAL)\s*:\s*(\d+)\s*$")
TEST_NAME_RE = re.compile(r"\+UVM_TESTNAME=([^\s'\"+]+)")
UVMF_SEQ_RE = re.compile(r"\+UVMF_TOP_LEVEL_SEQUENCE=([^\s'\"+]+)")
SEED_RE = re.compile(
    r"(?:\+ntb_random_seed=|SVSEED\s*=\s*|random seed(?:\s+used)?\s*[:=]\s*|Automatic random seed used:\s*)(\d+)",
    re.I,
)
FSDB_RE = re.compile(r"(?:FSDB|fsdbDumpfile)[^\n]*?([/\w.\-]+\.fsdb)", re.I)
TIME_FALLBACK_RE = re.compile(r"@\s*([0-9]+(?:\.[0-9]+)?\s*(?:fs|ps|ns|us|ms|s)?)")
FINISH_TIME_RE = re.compile(r"\$finish at simulation time\s+([0-9eE.+_-]+(?:\s*[fpnum]?s)?)", re.I)
PASS_RE = re.compile(r"\b(?:TEST\s+PASSED|UVM_TEST_PASSED|\*\*\s*TEST\s+PASSED\s*\*\*)\b", re.I)
FINISH_RE = re.compile(
    r"(?:#I Final Report|\$finish at simulation time|Simulation complete via|--- UVM Report Summary ---|V C S\s+S i m u l a t i o n\s+R e p o r t)"
)
FAIL_RE = re.compile(r"\b(?:TEST\s+FAILED|UVM_TEST_FAILED|\*\*\s*TEST\s+FAILED\s*\*\*)\b", re.I)
FILE_LINE_RE = re.compile(r"([/\w.\-]+\.(?:svh?|v|vh|c|cc|cpp))[:\(](\d+)\)?")
RERUN_TARGET_RE = re.compile(r"(?:-t|--test)\s+['\"]?([^\s'\"]+)['\"]?")
RERUN_CMD_RE = re.compile(r'^\s*(?:["\']?\$\{?SIMMER_BIN\}?["\']?|(?:/\S*/)?simmer)\b')


def _truncate(text: str, limit: int = 240) -> str:
    text = " ".join(text.strip().split())
    if len(text) <= limit:
        return text
    return text[: limit - 3] + "..."


def _normalize_sig(kind: str, tag: str, msg: str) -> str:
    cleaned = re.sub(r"0x[0-9a-fA-F]+", "<HEX>", msg)
    cleaned = re.sub(r"\b\d+\b", "<N>", cleaned)
    return f"{kind}[{tag}] {_truncate(cleaned, 100)}"


def _inspect_siblings(log_path: str) -> dict[str, Any]:
    """Inspect sibling .pass/.err and rerun.sh files written by simmer/check_test.py."""
    info: dict[str, Any] = {
        "sibling_status": None,
        "sibling_file": None,
        "sibling_first_error": None,
        "rerun_selector": None,
    }
    pass_file = log_path + ".pass"
    err_file = log_path + ".err"
    if os.path.isfile(err_file):
        info["sibling_status"] = "err"
        info["sibling_file"] = os.path.abspath(err_file)
        try:
            with open(err_file, "r", encoding="utf-8", errors="replace") as fh:
                for raw in fh:
                    s = raw.strip()
                    if not s:
                        continue
                    if s.startswith(("Seed", "seed", "Time", "sh-")) or re.match(r"^[a-zA-Z0-9._-]+\.rd\.", s):
                        continue
                    info["sibling_first_error"] = _truncate(s, 240)
                    break
        except OSError:
            pass
    elif os.path.isfile(pass_file):
        info["sibling_status"] = "pass"
        info["sibling_file"] = os.path.abspath(pass_file)

    rerun_sh = os.path.join(os.path.dirname(os.path.abspath(log_path)), "rerun.sh")
    if os.path.isfile(rerun_sh):
        try:
            with open(rerun_sh, "r", encoding="utf-8", errors="replace") as fh:
                for raw in fh:
                    if RERUN_CMD_RE.search(raw):
                        m = RERUN_TARGET_RE.search(raw)
                        if m:
                            info["rerun_selector"] = m.group(1)
                            break
        except OSError:
            pass
    return info


def parse_log(log_path: str, max_context: int = 3, max_signatures: int = 8) -> dict[str, Any]:
    if not os.path.isfile(log_path):
        return {"error": f"log file not found: {log_path}", "log_path": log_path}

    stat = os.stat(log_path)
    siblings = _inspect_siblings(log_path)

    total_lines = 0
    uvm_testname: str | None = None
    uvmf_sequence: str | None = None
    seed: str | None = None
    finish_time: str | None = None
    fsdb_files: list[str] = []
    uvm_summary: dict[str, int] = {}
    pass_markers: list[int] = []
    finish_markers: list[int] = []
    fail_markers: list[int] = []
    custom_warning_count = 0
    first_custom_warning: dict[str, Any] | None = None

    env_hits: list[dict[str, Any]] = []
    compile_hits: list[dict[str, Any]] = []
    runtime_hits: list[dict[str, Any]] = []
    timeout_hits: list[dict[str, Any]] = []
    sig_counts: Counter[str] = Counter()

    # Rolling window to attach +/- context lines for the very first error
    ring: list[tuple[int, str]] = []
    first_error: dict[str, Any] | None = None
    first_error_context: list[str] = []
    trailing_capture = 0

    with open(log_path, "r", encoding="utf-8", errors="replace") as fh:
        for lineno, raw_line in enumerate(fh, 1):
            total_lines = lineno
            line = raw_line.rstrip("\r\n")

            if trailing_capture > 0:
                first_error_context.append(f"L{lineno}: {_truncate(line, 200)}")
                trailing_capture -= 1

            # Metadata extraction
            if uvm_testname is None and "+UVM_TESTNAME=" in line:
                m = TEST_NAME_RE.search(line)
                if m:
                    uvm_testname = m.group(1)
            if uvmf_sequence is None and "+UVMF_TOP_LEVEL_SEQUENCE=" in line:
                m = UVMF_SEQ_RE.search(line)
                if m:
                    uvmf_sequence = m.group(1)
            if seed is None:
                m = SEED_RE.search(line)
                if m:
                    seed = m.group(1)
            if ".fsdb" in line.lower() and len(fsdb_files) < 5:
                m = FSDB_RE.search(line)
                if m and m.group(1) not in fsdb_files:
                    fsdb_files.append(m.group(1))
            if finish_time is None and "$finish at simulation time" in line:
                m = FINISH_TIME_RE.search(line)
                if m:
                    finish_time = m.group(1).strip()

            m_sum = UVM_REPORT_COUNT_RE.match(line.strip())
            if m_sum:
                uvm_summary[m_sum.group(1)] = int(m_sum.group(2))

            if PASS_RE.search(line):
                pass_markers.append(lineno)
            if FINISH_RE.search(line):
                finish_markers.append(lineno)
            if FAIL_RE.search(line):
                fail_markers.append(lineno)

            event: dict[str, Any] | None = None

            # 1. Environment / license / LSF kill (skip benign UVM info lines)
            if not line.startswith(("%I-", "UVM_INFO")):
                for pat, env_tag in ENV_PATTERNS:
                    if pat.search(line):
                        event = {
                            "stage": "env_license",
                            "kind": env_tag,
                            "line": lineno,
                            "time": None,
                            "id": env_tag,
                            "hierarchy": None,
                            "source": None,
                            "message": _truncate(line),
                        }
                        env_hits.append(event)
                        sig_counts[_normalize_sig("ENV", env_tag, line)] += 1
                        break

            # 2a. XinAnRiver / UVMF custom report server (%E- / %F- / %W-)
            if event is None and line.startswith(("%E-", "%F-", "%W-")):
                m_cust = CUSTOM_UVM_STRUCTURED_RE.match(line)
                if m_cust:
                    sev_ch, src_file, src_line, hier, sim_time, msg = m_cust.groups()
                    src_clean = src_file.strip(" _*")
                    src = f"{src_clean}:{src_line}" if src_clean else None
                    hier_clean = hier.strip(" _*") or None
                    time_clean = sim_time.strip(" _*")
                    if sev_ch == "W":
                        custom_warning_count += 1
                        if first_custom_warning is None:
                            first_custom_warning = {
                                "stage": "runtime_uvm",
                                "kind": "CUSTOM_UVM_WARNING",
                                "line": lineno,
                                "time": time_clean,
                                "id": "%W-",
                                "hierarchy": hier_clean,
                                "source": src,
                                "message": _truncate(msg),
                            }
                    else:
                        sev = "UVM_FATAL" if sev_ch == "F" else "UVM_ERROR"
                        event = {
                            "stage": "timeout" if TIMEOUT_RE.search(line) else "runtime_uvm",
                            "kind": sev,
                            "line": lineno,
                            "time": time_clean,
                            "id": f"%{sev_ch}-",
                            "hierarchy": hier_clean,
                            "source": src,
                            "message": _truncate(msg),
                        }
                        if event["stage"] == "timeout":
                            timeout_hits.append(event)
                        else:
                            runtime_hits.append(event)
                        sig_counts[_normalize_sig(sev, hier_clean or f"%{sev_ch}-", msg)] += 1
                elif line.startswith(("%E-", "%F-")):
                    m_s = CUSTOM_UVM_SIMPLE_RE.match(line)
                    if m_s:
                        sev_ch, msg = m_s.groups()
                        sev = "UVM_FATAL" if sev_ch == "F" else "UVM_ERROR"
                        event = {
                            "stage": "timeout" if TIMEOUT_RE.search(line) else "runtime_uvm",
                            "kind": sev,
                            "line": lineno,
                            "time": None,
                            "id": f"%{sev_ch}-",
                            "hierarchy": None,
                            "source": None,
                            "message": _truncate(msg),
                        }
                        if event["stage"] == "timeout":
                            timeout_hits.append(event)
                        else:
                            runtime_hits.append(event)
                        sig_counts[_normalize_sig(sev, f"%{sev_ch}-", msg)] += 1
                elif line.startswith("%W-"):
                    custom_warning_count += 1

            # 2b. Standard UVM_ERROR / UVM_FATAL / RAL alias warning
            if event is None and (line.startswith("UVM_ERROR") or line.startswith("UVM_FATAL")):
                if not m_sum:
                    m = UVM_ERROR_RE.match(line)
                    if m:
                        sev, src_file, src_line, sim_time, hier, tag, msg = m.groups()
                        src = f"{src_file}:{src_line}" if src_file else None
                        event = {
                            "stage": "timeout" if TIMEOUT_RE.search(line) else "runtime_uvm",
                            "kind": sev,
                            "line": lineno,
                            "time": sim_time.strip(),
                            "id": tag,
                            "hierarchy": hier,
                            "source": src,
                            "message": _truncate(msg),
                        }
                        if event["stage"] == "timeout":
                            timeout_hits.append(event)
                        else:
                            runtime_hits.append(event)
                        sig_counts[_normalize_sig(sev, tag, msg)] += 1
                    else:
                        m2 = UVM_SIMPLE_RE.match(line)
                        if m2:
                            sev, sim_time, msg = m2.groups()
                            event = {
                                "stage": "timeout" if TIMEOUT_RE.search(line) else "runtime_uvm",
                                "kind": sev,
                                "line": lineno,
                                "time": sim_time.strip(),
                                "id": sev,
                                "hierarchy": None,
                                "source": None,
                                "message": _truncate(msg),
                            }
                            runtime_hits.append(event)
                            sig_counts[_normalize_sig(sev, sev, msg)] += 1
            elif event is None and "uvm_reg_map" in line and RAL_ALIAS_RE.search(line):
                t_m = TIME_FALLBACK_RE.search(line)
                event = {
                    "stage": "runtime_uvm",
                    "kind": "RAL_MAP_ALIAS",
                    "line": lineno,
                    "time": t_m.group(1) if t_m else None,
                    "id": "RAL_MAP_ALIAS",
                    "hierarchy": None,
                    "source": None,
                    "message": _truncate(line),
                }
                runtime_hits.append(event)
                sig_counts[_normalize_sig("RAL", "MAP_ALIAS", line)] += 1

            # 3. VCS Compile / Elab errors
            if event is None:
                for pat in COMPILE_PATTERNS:
                    m = pat.match(line)
                    if m:
                        if pat is COMPILE_PATTERNS[0]:
                            err_id, msg = m.group(1), m.group(2)
                        else:
                            err_id, msg = "COMPILE_ERROR", m.group(1)
                        stage = "elab" if any(k in err_id.upper() for k in ("ELAB", "UNR", "LINK", "DPI", "HIER")) else "compile"
                        src_m = FILE_LINE_RE.search(line)
                        event = {
                            "stage": stage,
                            "kind": "VCS_ERROR",
                            "line": lineno,
                            "time": None,
                            "id": err_id,
                            "hierarchy": None,
                            "source": f"{src_m.group(1)}:{src_m.group(2)}" if src_m else None,
                            "message": _truncate(msg or line),
                        }
                        compile_hits.append(event)
                        sig_counts[_normalize_sig(stage.upper(), err_id, msg or line)] += 1
                        break

            # 4. SVA assertion failure
            if event is None and ("Assertion" in line or "Offending" in line or "SVA_CHECKER_ERROR" in line or "ASRTST" in line or line.startswith('Error: "')):
                m = SVA_FAIL_RE.match(line)
                if m:
                    src_file, src_line, hier, sim_time, rest = m.groups()
                    event = {
                        "stage": "runtime_sva",
                        "kind": "SVA_FAIL",
                        "line": lineno,
                        "time": sim_time.strip(),
                        "id": "SVA",
                        "hierarchy": hier,
                        "source": f"{src_file}:{src_line}",
                        "message": _truncate(rest or line),
                    }
                    runtime_hits.append(event)
                    sig_counts[_normalize_sig("SVA", hier, rest or line)] += 1
                else:
                    m2 = SVA_ALT_RE.search(line)
                    if m2:
                        t_m = TIME_FALLBACK_RE.search(line)
                        msg_text = next((g for g in m2.groups() if g), line)
                        event = {
                            "stage": "runtime_sva",
                            "kind": "SVA_FAIL",
                            "line": lineno,
                            "time": t_m.group(1) if t_m else None,
                            "id": "SVA",
                            "hierarchy": None,
                            "source": None,
                            "message": _truncate(msg_text),
                        }
                        runtime_hits.append(event)
                        sig_counts[_normalize_sig("SVA", "SVA", msg_text)] += 1

            # 5. Solver / memory / generic timeout line
            if event is None and SOLVER_OR_MEM_ERR_RE.search(line):
                t_m = TIME_FALLBACK_RE.search(line)
                event = {
                    "stage": "runtime_uvm",
                    "kind": "SIM_ERROR",
                    "line": lineno,
                    "time": t_m.group(1) if t_m else None,
                    "id": "SIM_ERROR",
                    "hierarchy": None,
                    "source": None,
                    "message": _truncate(line),
                }
                runtime_hits.append(event)
                sig_counts[_normalize_sig("SIM", "SIM_ERROR", line)] += 1

            if event is None and TIMEOUT_RE.search(line) and any(w in line.lower() for w in ("error", "fatal", "fail", "kill", "abort", "simmer_vcs_timeout")):
                t_m = TIME_FALLBACK_RE.search(line)
                event = {
                    "stage": "timeout",
                    "kind": "TIMEOUT",
                    "line": lineno,
                    "time": t_m.group(1) if t_m else None,
                    "id": "TIMEOUT",
                    "hierarchy": None,
                    "source": None,
                    "message": _truncate(line),
                }
                timeout_hits.append(event)
                sig_counts[_normalize_sig("TIMEOUT", "TIMEOUT", line)] += 1

            # Record first causal error with bounded surrounding context
            if event is not None and first_error is None:
                first_error = event
                for prev_no, prev_line in ring[-max_context:]:
                    first_error_context.append(f"L{prev_no}: {_truncate(prev_line, 200)}")
                first_error_context.append(f"L{lineno}: {_truncate(line, 200)}  <-- FIRST_ERROR")
                trailing_capture = max_context

            ring.append((lineno, line))
            if len(ring) > max_context:
                ring.pop(0)

    # If check_test.py wrote .err on %W- warning with no other error, surface it
    if first_error is None and siblings["sibling_status"] == "err" and first_custom_warning is not None:
        first_error = first_custom_warning

    # Determine overall stage/verdict
    uvm_errs = uvm_summary.get("UVM_ERROR", 0) + uvm_summary.get("UVM_FATAL", 0)
    if first_error is not None:
        stage = first_error["stage"]
        verdict = "FAIL"
    elif siblings["sibling_status"] == "err" or fail_markers or uvm_errs > 0:
        stage = "timeout" if (siblings["sibling_first_error"] and "finish" in siblings["sibling_first_error"].lower()) else "runtime_uvm"
        verdict = "FAIL"
    elif (siblings["sibling_status"] == "pass" or pass_markers or finish_markers) and uvm_errs == 0:
        stage = "pass"
        verdict = "PASS"
    else:
        stage = "unknown"
        verdict = "INCOMPLETE_OR_UNKNOWN"

    total_error_events = len(env_hits) + len(compile_hits) + len(runtime_hits) + len(timeout_hits)

    return {
        "log_path": os.path.abspath(log_path),
        "size_bytes": stat.st_size,
        "total_lines": total_lines,
        "verdict": verdict,
        "stage": stage,
        "metadata": {
            "uvm_testname": uvm_testname,
            "uvmf_sequence": uvmf_sequence,
            "rerun_selector": siblings["rerun_selector"],
            "seed": seed,
            "finish_time": finish_time,
            "fsdb_files": fsdb_files,
            "uvm_report_summary": uvm_summary,
            "custom_warning_count": custom_warning_count,
            "sibling_status": siblings["sibling_status"],
            "sibling_file": siblings["sibling_file"],
            "sibling_first_error": siblings["sibling_first_error"],
            "pass_marker_lines": pass_markers[-3:],
            "finish_marker_lines": finish_markers[-3:],
            "fail_marker_lines": fail_markers[:3],
        },
        "first_error": first_error,
        "first_error_context": first_error_context,
        "cascade_summary": {
            "total_error_events": total_error_events,
            "env_hits": len(env_hits),
            "compile_elab_hits": len(compile_hits),
            "runtime_hits": len(runtime_hits),
            "timeout_hits": len(timeout_hits),
            "top_signatures": [
                {"count": cnt, "signature": sig}
                for sig, cnt in sig_counts.most_common(max_signatures)
            ],
        },
    }


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Parse VCS/UVM/SVA simulation log into compact first-error JSON.")
    parser.add_argument("log_path", help="Path to VCS/UVM simulation or compile log")
    parser.add_argument("--context", type=int, default=3, help="Lines of context before/after first error (default: 3)")
    parser.add_argument("--max-signatures", type=int, default=8, help="Max unique error signatures (default: 8)")
    parser.add_argument("--compact", action="store_true", help="Emit single-line compact JSON")
    args = parser.parse_args(argv)

    result = parse_log(args.log_path, max_context=args.context, max_signatures=args.max_signatures)
    if args.compact:
        print(json.dumps(result, ensure_ascii=False))
    else:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    return 2 if "error" in result else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
