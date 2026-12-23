#!/usr/bin/env python3
"""Deterministic URG coverage report and `.el` exclusion summarizer.

Parses Synopsys URG text report directories (`dashboard.txt`, `modlist.txt`,
`hierarchy.txt`, `groups.txt`, `asserts.txt`, and optional `summary.json`)
and/or `.el` exclusion directories (`*.el` + `coverage_top_exclude.f`) into
compact JSON suitable for coverage closure triage.

Pure Python 3 standard library only. Never invokes `urg` or any EDA tool.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

NUM_OR_DASH = r"(?:\d+(?:\.\d+)?|--)"

# 7 numeric/-- columns + name (modlist.txt, hierarchy.txt, dashboard top-level instances)
SEVEN_COL_ROW_RE = re.compile(
    rf"^\s*({NUM_OR_DASH})\s+({NUM_OR_DASH})\s+({NUM_OR_DASH})\s+"
    rf"({NUM_OR_DASH})\s+({NUM_OR_DASH})\s+({NUM_OR_DASH})\s+"
    rf"({NUM_OR_DASH})\s+(\S.*)$"
)
# 8 numeric/-- columns (dashboard Total Coverage Summary: SCORE..GROUP)
EIGHT_COL_NUM_RE = re.compile(
    rf"^\s*({NUM_OR_DASH})\s+({NUM_OR_DASH})\s+({NUM_OR_DASH})\s+"
    rf"({NUM_OR_DASH})\s+({NUM_OR_DASH})\s+({NUM_OR_DASH})\s+"
    rf"({NUM_OR_DASH})\s+({NUM_OR_DASH})\s*$"
)
SEVEN_COL_NUM_RE = re.compile(
    rf"^\s*({NUM_OR_DASH})\s+({NUM_OR_DASH})\s+({NUM_OR_DASH})\s+"
    rf"({NUM_OR_DASH})\s+({NUM_OR_DASH})\s+({NUM_OR_DASH})\s+"
    rf"({NUM_OR_DASH})\s*$"
)
GROUP_ROW_RE = re.compile(
    rf"^\s*({NUM_OR_DASH})\s+({NUM_OR_DASH})\s+\d+\s+\d+\s+\d+\s+\d+\s+\d+\s+\d+\b.*?(\S+)\s*$"
)
ASSERT_SUMMARY_ROW_RE = re.compile(
    r"^\s*(Total Number|Uncovered|Success|Failure|Incomplete|Without Attempts|Excluded|Matches)\s+(\d+)\s+(\d+(?:\.\d+)?)\s*$"
)
ASSERT_DETAIL_ROW_RE = re.compile(
    r"^\s*(\S+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s*$"
)

TB_NOISE_PATTERNS = (
    re.compile(r"(?:^|_)(?:uvm|uvmf|svlib|svt|cl|cmn|vip|tb)_pkg$", re.I),
    re.compile(r"^svt_", re.I),
    re.compile(r"^uvm_", re.I),
    re.compile(r"^uvmf_", re.I),
    re.compile(r"^svlib_", re.I),
)


def _to_float(tok: str) -> float | None:
    if tok == "--":
        return None
    try:
        return float(tok)
    except ValueError:
        return None


def _is_tb_noise(name: str) -> bool:
    clean = name.strip()
    return any(p.search(clean) for p in TB_NOISE_PATTERNS)


def parse_dashboard(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    out: dict[str, Any] = {
        "date": None,
        "version": None,
        "num_tests": None,
        "command_line": None,
        "total_summary": {},
        "module_summary": {},
        "group_summary": {},
        "top_instances": [],
    }
    section = ""
    for line in lines:
        s = line.strip()
        if s.startswith("Date:"):
            out["date"] = s.split(":", 1)[1].strip()
        elif s.startswith("Version:"):
            out["version"] = s.split(":", 1)[1].strip()
        elif s.startswith("Number of tests:"):
            try:
                out["num_tests"] = int(s.split(":", 1)[1].strip())
            except ValueError:
                pass
        elif s.startswith("Command line:"):
            out["command_line"] = s.split(":", 1)[1].strip()
        elif s.startswith("Total Coverage Summary"):
            section = "total"
        elif s.startswith("Hierarchical coverage data for top-level instances"):
            section = "top_inst"
        elif s.startswith("Total Module Definition Coverage Summary"):
            section = "mod_total"
        elif s.startswith("Total Groups Coverage Summary"):
            section = "grp_total"
        elif s.startswith("---"):
            section = ""
            continue

        if section == "total":
            m8 = EIGHT_COL_NUM_RE.match(line)
            if m8:
                keys = ("score", "line", "cond", "toggle", "fsm", "branch", "assert", "group")
                out["total_summary"] = {k: _to_float(m8.group(i + 1)) for i, k in enumerate(keys)}
                section = ""
            else:
                m7 = SEVEN_COL_NUM_RE.match(line)
                if m7:
                    keys = ("score", "line", "cond", "toggle", "fsm", "branch", "assert")
                    out["total_summary"] = {k: _to_float(m7.group(i + 1)) for i, k in enumerate(keys)}
                    section = ""
        elif section == "mod_total":
            m7 = SEVEN_COL_NUM_RE.match(line)
            if m7:
                keys = ("score", "line", "cond", "toggle", "fsm", "branch", "assert")
                out["module_summary"] = {k: _to_float(m7.group(i + 1)) for i, k in enumerate(keys)}
                section = ""
        elif section == "grp_total":
            m = re.match(rf"^\s*({NUM_OR_DASH})\s+({NUM_OR_DASH})\s+(\d+)\s*$", line)
            if m:
                out["group_summary"] = {
                    "score": _to_float(m.group(1)),
                    "inst_score": _to_float(m.group(2)),
                    "weight": int(m.group(3)),
                }
                section = ""
        elif section == "top_inst":
            m = SEVEN_COL_ROW_RE.match(line)
            if m:
                out["top_instances"].append(
                    {
                        "name": m.group(8).strip(),
                        "score": _to_float(m.group(1)),
                        "line": _to_float(m.group(2)),
                        "cond": _to_float(m.group(3)),
                        "toggle": _to_float(m.group(4)),
                        "fsm": _to_float(m.group(5)),
                        "branch": _to_float(m.group(6)),
                        "assert": _to_float(m.group(7)),
                    }
                )
    return out


def parse_seven_col_list(
    path: Path,
    metric: str,
    top_n: int,
    name_filter: str | None,
    include_tb: bool,
) -> dict[str, Any]:
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    rows: list[dict[str, Any]] = []
    total_reported: int | None = None
    in_table = False
    in_param_subtable = False
    for line in lines:
        s = line.strip()
        m_tot = re.match(r"^Total\s+\w+\s+in\s+report:\s*(\d+)", s)
        if m_tot:
            total_reported = int(m_tot.group(1))
        if s.startswith("SCORE") and "LINE" in s and "TOGGLE" in s:
            if line.startswith("  SCORE"):
                in_param_subtable = True
            else:
                in_table = True
                in_param_subtable = False
            continue
        if not s:
            if in_param_subtable:
                in_param_subtable = False
            continue
        if not in_table or in_param_subtable:
            continue
        m = SEVEN_COL_ROW_RE.match(line)
        if not m:
            continue
        name = m.group(8).strip()
        if not include_tb and _is_tb_noise(name):
            continue
        if name_filter and name_filter.lower() not in name.lower():
            continue
        row = {
            "name": name,
            "score": _to_float(m.group(1)),
            "line": _to_float(m.group(2)),
            "cond": _to_float(m.group(3)),
            "toggle": _to_float(m.group(4)),
            "fsm": _to_float(m.group(5)),
            "branch": _to_float(m.group(6)),
            "assert": _to_float(m.group(7)),
        }
        rows.append(row)

    # Keep only rows that have a numeric value for the requested metric and < 100.0
    scored = [r for r in rows if r.get(metric) is not None]
    incomplete = [r for r in scored if (r[metric] or 0.0) < 100.0]
    incomplete.sort(key=lambda r: (r[metric], r["name"]))
    return {
        "total_reported": total_reported if total_reported is not None else len(rows),
        "matched_entries": len(rows),
        "below_100_count": len(incomplete),
        "sort_metric": metric,
        "worst": incomplete[:top_n],
    }


def parse_groups(path: Path, top_n: int, name_filter: str | None) -> dict[str, Any]:
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    total_reported: int | None = None
    in_table = False
    unscored = 0
    scored_rows: list[dict[str, Any]] = []
    for line in lines:
        s = line.strip()
        m_tot = re.match(r"^Total groups in report:\s*(\d+)", s)
        if m_tot:
            total_reported = int(m_tot.group(1))
        if s.startswith("SCORE") and "INSTANCES" in s and "NAME" in s:
            in_table = True
            continue
        if not in_table:
            continue
        m = GROUP_ROW_RE.match(line)
        if not m:
            continue
        score = _to_float(m.group(1))
        inst_score = _to_float(m.group(2))
        name = m.group(3).strip()
        if name_filter and name_filter.lower() not in name.lower():
            continue
        if score is None:
            unscored += 1
            continue
        scored_rows.append({"name": name, "score": score, "inst_score": inst_score})

    incomplete = [r for r in scored_rows if r["score"] < 100.0]
    incomplete.sort(key=lambda r: (r["score"], r["name"]))
    return {
        "total_reported": total_reported if total_reported is not None else len(scored_rows) + unscored,
        "scored_count": len(scored_rows),
        "unscored_dash_count": unscored,
        "below_100_count": len(incomplete),
        "worst": incomplete[:top_n],
    }


def parse_asserts(path: Path, top_n: int, name_filter: str | None) -> dict[str, Any]:
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    assert_summary: dict[str, dict[str, Any]] = {}
    cover_summary: dict[str, dict[str, Any]] = {}
    uncovered: list[dict[str, Any]] = []
    failed: list[dict[str, Any]] = []

    section = ""
    for line in lines:
        s = line.strip()
        if s == "Summary for Assertions":
            section = "assert_sum"
            continue
        if s == "Summary for Cover Properties":
            section = "cover_sum"
            continue
        if s.startswith("Assertions Uncovered:"):
            section = "assert_uncov"
            continue
        if s.startswith("Assertions Failure:") or s.startswith("Assertions Failed:"):
            section = "assert_fail"
            continue
        if s.startswith("Assertions Success:") or s.startswith("Assertions Incomplete:") or s.startswith("Assertions Excluded:") or s.startswith("Detail Report for Cover Properties"):
            section = ""
            continue
        if s.startswith("---"):
            if section in {"assert_sum", "cover_sum"}:
                section = ""
            continue

        if section in {"assert_sum", "cover_sum"}:
            m = ASSERT_SUMMARY_ROW_RE.match(line)
            if m:
                key = m.group(1).lower().replace(" ", "_")
                val = {"count": int(m.group(2)), "percent": float(m.group(3))}
                if section == "assert_sum":
                    assert_summary[key] = val
                else:
                    cover_summary[key] = val
        elif section in {"assert_uncov", "assert_fail"}:
            m = ASSERT_DETAIL_ROW_RE.match(line)
            if m:
                name = m.group(1)
                if name_filter and name_filter.lower() not in name.lower():
                    continue
                entry = {
                    "name": name,
                    "attempts": int(m.group(4)),
                    "real_successes": int(m.group(5)),
                    "failures": int(m.group(6)),
                    "incomplete": int(m.group(7)),
                }
                if section == "assert_uncov":
                    uncovered.append(entry)
                else:
                    failed.append(entry)

    return {
        "assertion_summary": assert_summary,
        "cover_property_summary": cover_summary,
        "failed_count": len(failed),
        "failed": failed[:top_n],
        "uncovered_count": len(uncovered),
        "uncovered": uncovered[:top_n],
    }


def audit_el_dir(el_dir: Path) -> dict[str, Any]:
    el_files = sorted(el_dir.glob("*.el"))
    manifest_path = el_dir / "coverage_top_exclude.f"
    manifest_entries: list[str] = []
    manifest_missing: list[str] = []

    if manifest_path.is_file():
        for raw in manifest_path.read_text(encoding="utf-8", errors="replace").splitlines():
            s = raw.strip()
            if not s or s.startswith("#") or s.startswith("//"):
                continue
            rel = s[2:] if s.startswith("./") else s
            manifest_entries.append(rel)
            if not (el_dir / rel).is_file():
                manifest_missing.append(rel)

    manifest_set = set(manifest_entries)
    vc_formal_syntax_risks: list[dict[str, Any]] = []
    files_summary: list[dict[str, Any]] = []
    unlisted_files: list[str] = []

    for ef in el_files:
        raw_lines = ef.read_text(encoding="utf-8", errors="replace").splitlines()
        # Ignore comment lines (// or #) so header documentation explaining VC_COV_UNR is not flagged
        code_text = "\n".join(
            ln for ln in raw_lines if not ln.lstrip().startswith(("//", "#"))
        )
        checksum_cnt = len(re.findall(r"^\s*CHECKSUM:", code_text, re.M))
        instance_cnt = len(re.findall(r"^\s*INSTANCE:", code_text, re.M))
        module_cnt = len(re.findall(r"^\s*MODULE:", code_text, re.M))
        vc_unr_hits = len(re.findall(r'^\s*ANNOTATION:\s*"VC_COV_UNR"', code_text, re.M))
        in_manifest = ef.name in manifest_set if manifest_path.is_file() else None
        if manifest_path.is_file() and ef.name not in manifest_set:
            unlisted_files.append(ef.name)
        if vc_unr_hits > 0:
            vc_formal_syntax_risks.append(
                {
                    "file": ef.name,
                    "vc_cov_unr_annotations": vc_unr_hits,
                    "has_instance_or_module_header": (instance_cnt + module_cnt) > 0,
                    "warning": "VC Formal ANNOTATION: \"VC_COV_UNR\" without URG INSTANCE/MODULE headers causes URG syntax errors.",
                }
            )
        files_summary.append(
            {
                "file": ef.name,
                "checksum_blocks": checksum_cnt,
                "instances": instance_cnt,
                "modules": module_cnt,
                "in_exclude_manifest": in_manifest,
            }
        )

    return {
        "el_dir": str(el_dir),
        "manifest_found": manifest_path.is_file(),
        "manifest_entry_count": len(manifest_entries),
        "manifest_missing_files": manifest_missing,
        "el_file_count": len(el_files),
        "unlisted_el_files": unlisted_files,
        "vc_formal_syntax_risks": vc_formal_syntax_risks,
        "total_checksum_blocks": sum(f["checksum_blocks"] for f in files_summary),
        "files": files_summary,
    }


def summarize_coverage(
    report_dir: Path | None,
    el_dir: Path | None,
    metric: str,
    top_n: int,
    name_filter: str | None,
    include_tb: bool,
) -> dict[str, Any]:
    result: dict[str, Any] = {}

    if report_dir is not None:
        cov_out: dict[str, Any] = {
            "report_dir": str(report_dir),
            "files_present": sorted(p.name for p in report_dir.iterdir() if p.is_file()),
        }
        summary_json = report_dir / "summary.json"
        if summary_json.is_file():
            try:
                sj = json.loads(summary_json.read_text(encoding="utf-8", errors="replace"))
                cov_out["summary_json"] = {
                    "bench": sj.get("bench"),
                    "metrics": sj.get("metrics"),
                    "input_vdb": sj.get("input_vdb"),
                    "merged_vdb": sj.get("merged_vdb"),
                    "input_test_count": sj.get("input_test_count"),
                }
            except json.JSONDecodeError:
                cov_out["summary_json_error"] = "Invalid JSON"

        dash = report_dir / "dashboard.txt"
        if dash.is_file():
            cov_out["dashboard"] = parse_dashboard(dash)

        modlist = report_dir / "modlist.txt"
        if modlist.is_file():
            cov_out["modules"] = parse_seven_col_list(
                modlist, metric=metric, top_n=top_n, name_filter=name_filter, include_tb=include_tb
            )

        hier = report_dir / "hierarchy.txt"
        if hier.is_file():
            cov_out["hierarchy"] = parse_seven_col_list(
                hier, metric=metric, top_n=top_n, name_filter=name_filter, include_tb=include_tb
            )

        groups = report_dir / "groups.txt"
        if groups.is_file():
            cov_out["groups"] = parse_groups(groups, top_n=top_n, name_filter=name_filter)

        asserts = report_dir / "asserts.txt"
        if asserts.is_file():
            cov_out["assertions"] = parse_asserts(asserts, top_n=top_n, name_filter=name_filter)

        result["coverage"] = cov_out

    if el_dir is not None:
        result["el_audit"] = audit_el_dir(el_dir)

    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Summarize URG coverage text reports and audit `.el` exclusion directories into compact JSON."
    )
    ap.add_argument("--report-dir", help="Path to URG text report directory (containing dashboard.txt, etc.)")
    ap.add_argument("--el-dir", help="Optional path to `.el` exclusion directory (e.g. sys/tb/coverage)")
    ap.add_argument(
        "--metric",
        default="score",
        choices=("score", "line", "cond", "toggle", "fsm", "branch", "assert"),
        help="Metric used to rank worst modules/hierarchy entries (default: score)",
    )
    ap.add_argument("--top", type=int, default=15, help="Max worst entries per section (default: 15)")
    ap.add_argument("--filter", dest="name_filter", help="Case-insensitive substring filter for module/group/assertion names")
    ap.add_argument(
        "--include-tb",
        action="store_true",
        help="Include UVM/VIP/TB package entries in worst module rankings (filtered out by default)",
    )
    args = ap.parse_args(argv)

    if not args.report_dir and not args.el_dir:
        ap.error("Provide at least one of --report-dir or --el-dir.")

    report_dir = Path(args.report_dir) if args.report_dir else None
    if report_dir is not None and not report_dir.is_dir():
        print(json.dumps({"error": f"Report directory not found: {report_dir}"}), file=sys.stderr)
        return 2

    el_dir = Path(args.el_dir) if args.el_dir else None
    if el_dir is not None and not el_dir.is_dir():
        print(json.dumps({"error": f"Exclusion directory not found: {el_dir}"}), file=sys.stderr)
        return 2

    out = summarize_coverage(
        report_dir=report_dir,
        el_dir=el_dir,
        metric=args.metric,
        top_n=max(1, args.top),
        name_filter=args.name_filter,
        include_tb=args.include_tb,
    )
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
