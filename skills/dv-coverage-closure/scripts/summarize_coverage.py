#!/usr/bin/env python3
"""Deterministic URG coverage report, anti-fake-coverage, and `.el` exclusion auditor.

Parses Synopsys URG text report directories (`dashboard.txt`, `modlist.txt`,
`hierarchy.txt`, `groups.txt`, `asserts.txt`, and optional `summary.json`)
and/or `.el` exclusion directories (`*.el` + exclusion manifest) into compact
JSON, checking waiver inflation (`--unwaived-report-dir`), baseline coverage
regressions (`--baseline`), anti-fake-coverage flags, `.el` justification
hygiene, and optional minimum thresholds (`--min-*` + `--strict`).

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

SEVEN_COL_ROW_RE = re.compile(
    rf"^\s*({NUM_OR_DASH})\s+({NUM_OR_DASH})\s+({NUM_OR_DASH})\s+"
    rf"({NUM_OR_DASH})\s+({NUM_OR_DASH})\s+({NUM_OR_DASH})\s+"
    rf"({NUM_OR_DASH})\s+(\S.*)$"
)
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

EL_DIRECTIVE_RE = re.compile(
    r"^\s*(Block|Branch|Condition|Toggle|Fsm|Assert|Line)\b(.*)$",
    re.IGNORECASE,
)
EL_ANNOTATION_RE = re.compile(r'^\s*ANNOTATION:\s*"([^"]*)"')
WEAK_ANNOTATION_RE = re.compile(
    r"^(?:$|tbd|todo|none|n/?a|waive|waived|exclude|excluded|ok|yes|dead|\?+|-+)$",
    re.IGNORECASE,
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
    unscored_names: list[str] = []
    zero_score_names: list[str] = []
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
            unscored_names.append(name)
            continue
        if score == 0.0:
            zero_score_names.append(name)
        scored_rows.append({"name": name, "score": score, "inst_score": inst_score})

    incomplete = [r for r in scored_rows if r["score"] < 100.0]
    incomplete.sort(key=lambda r: (r["score"], r["name"]))
    return {
        "total_reported": total_reported if total_reported is not None else len(scored_rows) + len(unscored_names),
        "scored_count": len(scored_rows),
        "unscored_dash_count": len(unscored_names),
        "unscored_names": unscored_names[:top_n],
        "zero_score_count": len(zero_score_names),
        "zero_score_names": zero_score_names[:top_n],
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
        if s.startswith(("Assertions Success:", "Assertions Incomplete:", "Assertions Excluded:", "Detail Report for Cover Properties")):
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


def _resolve_manifest(el_dir: Path, manifest_override: Path | None) -> Path | None:
    if manifest_override is not None:
        return manifest_override
    default = el_dir / "coverage_top_exclude.f"
    if default.is_file():
        return default
    f_files = sorted(el_dir.glob("*.f"))
    if len(f_files) == 1:
        return f_files[0]
    return None


def audit_el_dir(el_dir: Path, manifest_override: Path | None = None) -> dict[str, Any]:
    el_files = sorted(el_dir.glob("*.el"))
    manifest_path = _resolve_manifest(el_dir, manifest_override)
    manifest_entries: list[str] = []
    manifest_missing: list[str] = []

    if manifest_path is not None and manifest_path.is_file():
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
    unjustified_exclusions: list[dict[str, Any]] = []
    assertion_exclusions: list[dict[str, Any]] = []
    files_summary: list[dict[str, Any]] = []
    unlisted_files: list[str] = []

    for ef in el_files:
        raw_lines = ef.read_text(encoding="utf-8", errors="replace").splitlines()
        code_lines = [
            (lineno, ln)
            for lineno, ln in enumerate(raw_lines, 1)
            if not ln.lstrip().startswith(("//", "#"))
        ]
        code_text = "\n".join(ln for _, ln in code_lines)
        checksum_cnt = len(re.findall(r"^\s*CHECKSUM:", code_text, re.M))
        instance_cnt = len(re.findall(r"^\s*INSTANCE:", code_text, re.M))
        module_cnt = len(re.findall(r"^\s*MODULE:", code_text, re.M))
        vc_unr_hits = len(re.findall(r'^\s*ANNOTATION:\s*"VC_COV_UNR"', code_text, re.M))
        in_manifest = ef.name in manifest_set if (manifest_path and manifest_path.is_file()) else None
        if manifest_path and manifest_path.is_file() and ef.name not in manifest_set:
            unlisted_files.append(ef.name)
        if vc_unr_hits > 0:
            vc_formal_syntax_risks.append(
                {
                    "file": ef.name,
                    "vc_cov_unr_annotations": vc_unr_hits,
                    "has_instance_or_module_header": (instance_cnt + module_cnt) > 0,
                    "warning": 'VC Formal ANNOTATION: "VC_COV_UNR" without URG INSTANCE/MODULE headers causes URG syntax errors.',
                }
            )

        # Audit individual exclusion directives for missing/placeholder ANNOTATION and Assert exclusions
        pending_annotation: str | None = None
        for lineno, ln in code_lines:
            s = ln.strip()
            if not s:
                continue
            if s.startswith(("CHECKSUM:", "INSTANCE:", "MODULE:")):
                pending_annotation = None
                continue
            am = EL_ANNOTATION_RE.match(ln)
            if am:
                pending_annotation = am.group(1).strip()
                continue
            dm = EL_DIRECTIVE_RE.match(ln)
            if dm:
                kind = dm.group(1)
                rest = dm.group(2).strip()
                if kind.lower() == "assert":
                    assertion_exclusions.append(
                        {"file": ef.name, "line": lineno, "directive": f"{kind} {rest}"[:120]}
                    )
                # Check inline quoted reason or preceding ANNOTATION
                inline_q = re.search(r'"([^"]*)"', rest)
                reason = pending_annotation if pending_annotation is not None else (inline_q.group(1).strip() if inline_q else "")
                if not reason or WEAK_ANNOTATION_RE.match(reason):
                    unjustified_exclusions.append(
                        {
                            "file": ef.name,
                            "line": lineno,
                            "kind": kind,
                            "reason_found": reason or "<missing>",
                        }
                    )
                pending_annotation = None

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
        "manifest_found": bool(manifest_path and manifest_path.is_file()),
        "manifest_file": str(manifest_path) if manifest_path else None,
        "manifest_entry_count": len(manifest_entries),
        "manifest_missing_files": manifest_missing,
        "el_file_count": len(el_files),
        "unlisted_el_files": unlisted_files,
        "vc_formal_syntax_risks": vc_formal_syntax_risks,
        "unjustified_exclusion_count": len(unjustified_exclusions),
        "unjustified_exclusions": unjustified_exclusions[:30],
        "assertion_exclusion_count": len(assertion_exclusions),
        "assertion_exclusions": assertion_exclusions[:30],
        "total_checksum_blocks": sum(f["checksum_blocks"] for f in files_summary),
        "files": files_summary,
    }


def _compute_waiver_inflation(
    waived_summary: dict[str, float | None],
    unwaived_dir: Path,
    max_inflation: float | None = None,
) -> dict[str, Any]:
    raw_dash = parse_dashboard(unwaived_dir / "dashboard.txt")
    raw_sum = raw_dash.get("total_summary") or {}
    metrics: dict[str, dict[str, float]] = {}
    exceeded: list[dict[str, Any]] = []
    for k, wv in waived_summary.items():
        rv = raw_sum.get(k)
        if wv is None or rv is None:
            continue
        delta = round(wv - rv, 4)
        metrics[k] = {"unwaived": rv, "waived": wv, "inflation_pct": delta}
        if max_inflation is not None and delta > max_inflation:
            exceeded.append({"metric": k, "inflation_pct": delta, "limit_pct": max_inflation})
    return {
        "unwaived_report_dir": str(unwaived_dir),
        "metrics": metrics,
        "max_inflation_limit_pct": max_inflation,
        "exceeded": exceeded,
    }


def _compute_baseline_diff(
    current_summary: dict[str, float | None],
    baseline_path: Path,
) -> dict[str, Any]:
    base = json.loads(baseline_path.read_text(encoding="utf-8"))
    base_sum = (base.get("coverage") or {}).get("dashboard", {}).get("total_summary") or base.get("total_summary") or {}
    deltas: dict[str, dict[str, float]] = {}
    regressions: list[dict[str, Any]] = []
    for k, cv in current_summary.items():
        bv = base_sum.get(k)
        if cv is None or bv is None:
            continue
        d = round(cv - float(bv), 4)
        deltas[k] = {"baseline": float(bv), "current": cv, "delta": d}
        if d < 0.0:
            regressions.append({"metric": k, "baseline": float(bv), "current": cv, "delta": d})
    return {
        "baseline_file": str(baseline_path),
        "metrics": deltas,
        "regression_count": len(regressions),
        "regressions": regressions,
    }


def _evaluate_fake_coverage_flags(cov_out: dict[str, Any]) -> list[str]:
    flags: list[str] = []
    asserts = cov_out.get("assertions") or {}
    asum = asserts.get("assertion_summary") or {}
    csum = asserts.get("cover_property_summary") or {}
    fail_n = max(asserts.get("failed_count", 0), (asum.get("failure") or {}).get("count", 0))
    if fail_n > 0:
        flags.append(f"assertion_failures: {fail_n} assertion(s) failed")
    no_att = (asum.get("without_attempts") or {}).get("count", 0)
    if no_att > 0:
        flags.append(f"unattempted_assertions: {no_att} assertion(s) had zero attempts (vacuous pass risk)")
    cov_uncov = (csum.get("uncovered") or {}).get("count", 0)
    if cov_uncov > 0:
        flags.append(f"uncovered_cover_properties: {cov_uncov} cover property(ies) uncovered")

    groups = cov_out.get("groups") or {}
    if groups.get("unscored_dash_count", 0) > 0:
        flags.append(
            f"unsampled_or_uninstantiated_groups: {groups['unscored_dash_count']} group(s) scored '--'"
        )
    if groups.get("zero_score_count", 0) > 0:
        flags.append(f"zero_score_groups: {groups['zero_score_count']} group(s) scored 0.00%")
    return flags


def summarize_coverage(
    report_dir: Path | None,
    el_dir: Path | None,
    metric: str,
    top_n: int,
    name_filter: str | None,
    include_tb: bool,
    *,
    manifest_override: Path | None = None,
    unwaived_report_dir: Path | None = None,
    max_waiver_inflation: float | None = None,
    baseline_path: Path | None = None,
    min_thresholds: dict[str, float] | None = None,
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

        cov_out["fake_coverage_flags"] = _evaluate_fake_coverage_flags(cov_out)

        tot_sum = (cov_out.get("dashboard") or {}).get("total_summary") or {}
        if unwaived_report_dir is not None and (unwaived_report_dir / "dashboard.txt").is_file():
            cov_out["waiver_inflation"] = _compute_waiver_inflation(
                tot_sum, unwaived_report_dir, max_inflation=max_waiver_inflation
            )
        if baseline_path is not None:
            cov_out["baseline_diff"] = _compute_baseline_diff(tot_sum, baseline_path)

        if min_thresholds:
            tfails: list[dict[str, Any]] = []
            for mk, mval in sorted(min_thresholds.items()):
                cur = tot_sum.get(mk)
                if cur is None or cur < mval:
                    tfails.append({"metric": mk, "actual": cur, "min_required": mval})
            cov_out["threshold_failures"] = tfails

        result["coverage"] = cov_out

    if el_dir is not None:
        result["el_audit"] = audit_el_dir(el_dir, manifest_override=manifest_override)

    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Summarize URG coverage text reports, check anti-fake-coverage flags, and audit `.el` exclusion directories."
    )
    ap.add_argument("--report-dir", help="Path to URG text report directory (containing dashboard.txt, etc.)")
    ap.add_argument("--unwaived-report-dir", help="Optional raw unwaived URG report directory to compute waiver inflation")
    ap.add_argument("--max-waiver-inflation", type=float, default=None, help="Max allowed waiver score inflation (percentage points)")
    ap.add_argument("--baseline", help="Optional previous summarize_coverage.py JSON to detect coverage regressions")
    ap.add_argument("--el-dir", help="Optional path to `.el` exclusion directory")
    ap.add_argument("--exclude-manifest", help="Optional explicit exclusion manifest file (defaults to coverage_top_exclude.f)")
    ap.add_argument(
        "--metric",
        default="score",
        choices=("score", "line", "cond", "toggle", "fsm", "branch", "assert"),
        help="Metric used to rank worst modules/hierarchy entries (default: score)",
    )
    ap.add_argument("--top", type=int, default=15, help="Max worst entries per section (default: 15)")
    ap.add_argument("--filter", dest="name_filter", help="Case-insensitive substring filter for module/group/assertion names")
    ap.add_argument("--include-tb", action="store_true", help="Include UVM/VIP/TB package entries in worst module rankings")
    for m_name in ("score", "line", "cond", "toggle", "fsm", "branch", "assert", "group"):
        ap.add_argument(f"--min-{m_name}", type=float, default=None, help=f"Minimum required {m_name} coverage percent")
    ap.add_argument(
        "--strict",
        action="store_true",
        help="Exit 1 on threshold failures, assertion failures, baseline regressions, waiver inflation breach, or .el hygiene errors",
    )
    args = ap.parse_args(argv)

    if not args.report_dir and not args.el_dir:
        ap.error("Provide at least one of --report-dir or --el-dir.")

    report_dir = Path(args.report_dir) if args.report_dir else None
    if report_dir is not None and not report_dir.is_dir():
        print(json.dumps({"error": f"Report directory not found: {report_dir}"}), file=sys.stderr)
        return 2

    unwaived_dir = Path(args.unwaived_report_dir) if args.unwaived_report_dir else None
    if unwaived_dir is not None and not (unwaived_dir / "dashboard.txt").is_file():
        print(json.dumps({"error": f"Unwaived dashboard.txt not found under: {unwaived_dir}"}), file=sys.stderr)
        return 2

    baseline_path = Path(args.baseline) if args.baseline else None
    if baseline_path is not None and not baseline_path.is_file():
        print(json.dumps({"error": f"Baseline summary file not found: {baseline_path}"}), file=sys.stderr)
        return 2

    el_dir = Path(args.el_dir) if args.el_dir else None
    if el_dir is not None and not el_dir.is_dir():
        print(json.dumps({"error": f"Exclusion directory not found: {el_dir}"}), file=sys.stderr)
        return 2

    manifest_override = Path(args.exclude_manifest) if args.exclude_manifest else None
    if manifest_override is not None and not manifest_override.is_file():
        print(json.dumps({"error": f"Exclude manifest not found: {manifest_override}"}), file=sys.stderr)
        return 2

    min_thresholds: dict[str, float] = {}
    for m_name in ("score", "line", "cond", "toggle", "fsm", "branch", "assert", "group"):
        v = getattr(args, f"min_{m_name}")
        if v is not None:
            min_thresholds[m_name] = v

    out = summarize_coverage(
        report_dir=report_dir,
        el_dir=el_dir,
        metric=args.metric,
        top_n=max(1, args.top),
        name_filter=args.name_filter,
        include_tb=args.include_tb,
        manifest_override=manifest_override,
        unwaived_report_dir=unwaived_dir,
        max_waiver_inflation=args.max_waiver_inflation,
        baseline_path=baseline_path,
        min_thresholds=min_thresholds or None,
    )
    print(json.dumps(out, indent=2, ensure_ascii=False))

    if args.strict:
        cov = out.get("coverage") or {}
        el = out.get("el_audit") or {}
        assert_fail = any(f.startswith("assertion_failures:") for f in cov.get("fake_coverage_flags") or [])
        if (
            assert_fail
            or bool(cov.get("threshold_failures"))
            or bool((cov.get("baseline_diff") or {}).get("regressions"))
            or bool((cov.get("waiver_inflation") or {}).get("exceeded"))
            or bool(el.get("vc_formal_syntax_risks"))
            or bool(el.get("manifest_missing_files"))
            or bool(el.get("unjustified_exclusions"))
            or bool(el.get("assertion_exclusions"))
        ):
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
