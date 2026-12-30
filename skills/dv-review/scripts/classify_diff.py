#!/usr/bin/env python3
"""Deterministic git diff classifier and risk scanner for dv-review.

Inspects changed files and unified diff hunks in a repository, automatically
selects the required Layer 4 checklists (uvm, sva, scoreboard, dpi, rtl), routes
specialist skills (dv-perf-review, ral-csr-selfcheck, dv-spec-to-testplan, GLS),
and flags boundary violations (vendor/VIP/generated/waivers/perf governance)
plus checker-weakening removals, downgrades, forces, and report catchers.

Pure Python 3 standard library only.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
from typing import Any

SV_EXTS = {".sv", ".svh", ".v", ".vh"}
DPI_EXTS = {".c", ".cc", ".cpp", ".cxx", ".h", ".hh", ".hpp"}
BAZEL_NAMES = {"BUILD", "BUILD.bazel", "WORKSPACE", "WORKSPACE.bazel"}

PROTECTED_PATTERNS = [
    ("pinned_kit", re.compile(r"(?:^|/)third_party/claude_kit(?:/|$)")),
    ("vendor_or_vip", re.compile(r"(?:^|/)(?:vendor|ip_vendor|vip|external|synopsys|cadence|mentor|siemens)/|(?:^|/)[^/]+_vip/", re.I)),
    ("generated_output", re.compile(r"(?:^|/)(?:bazel-bin|bazel-out|bazel-testlogs|out)/")),
]
WAIVER_RE = re.compile(r"\.el$|(?:waiv|excl|suppress)", re.I)

PERF_EVIDENCE_RE = re.compile(
    r"(?:^|/)evidence/index\.json$|(?:^|/)(?:perf|performance)/(?:[^/]+/)*evidence/[^/]+\.json$",
    re.I,
)
PERF_GOVERNANCE_RE = re.compile(
    r"(?:^|/)(?:perf|performance)/(?:[^/]+/)*(?:(?:plan|release|qualification|waivers|correlation|tiers)\.json|measurement\.md)$|"
    r"(?:^|/)dv-perf-closure/scripts/(?:gate|verify_samples|check_correlation|select_tier)\.py$",
    re.I,
)
PERF_EXEMPT_RE = re.compile(r"(?:^|/)(?:examples|templates)/perf/", re.I)

CHECKER_REMOVAL_PATTERNS = [
    ("uvm_error_or_fatal", re.compile(r"`uvm_(?:error|fatal)\b")),
    ("sva_assert", re.compile(r"\bassert\s+property\b|\bassert\s*\(")),
    ("sv_error_task", re.compile(r"\$(?:error|fatal)\b")),
    ("scoreboard_check", re.compile(r"\b(?:mismatch|check_phase|compare|expect_)\b", re.I)),
]
UVM_DOWNGRADE_ADDED_RE = re.compile(r"`uvm_(?:warning|info)\b")
REPORT_CATCHER_ADDED_RE = re.compile(
    r"\buvm_report_catcher\b|\bset_report_severity_override\b|"
    r"\bset_report_id_action\b.*\bUVM_NO_ACTION\b|\bset_max_quit_count\b"
)

SVA_CONTENT_RE = re.compile(r"\b(?:assert|assume|cover)\s+property\b|\bproperty\s+\w+|\bsequence\s+\w+|\bbind\s+\w+")
UVM_CONTENT_RE = re.compile(r"`uvm_|extends\s+uvm_|uvm_config_db|uvm_phase|uvm_sequencer")
SCB_CONTENT_RE = re.compile(r"\b(?:scoreboard|predictor|uvm_scoreboard|uvm_analysis_imp|check_phase)\b", re.I)
DPI_CONTENT_RE = re.compile(r'\b(?:import|export)\s+"DPI-C"')


def _strip_line_comment(body: str) -> str:
    """Strip trailing // comment (outside double quotes) to prevent comment false positives."""
    in_str = False
    i = 0
    n = len(body)
    while i < n:
        ch = body[i]
        if in_str:
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == '"':
                in_str = False
            i += 1
        else:
            if ch == '"':
                in_str = True
                i += 1
            elif ch == "/" and i + 1 < n and body[i + 1] == "/":
                return body[:i]
            else:
                i += 1
    return body


def _git(repo: Path, args: list[str]) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or f"git {' '.join(args)} failed (rc={proc.returncode})")
    return proc.stdout


def _parse_numstat(output: str) -> list[dict[str, Any]]:
    files: list[dict[str, Any]] = []
    for line in output.splitlines():
        parts = line.split("\t")
        if len(parts) < 3:
            continue
        add_s, del_s, path = parts[0], parts[1], parts[-1]
        files.append({
            "path": path,
            "added": 0 if add_s == "-" else int(add_s),
            "deleted": 0 if del_s == "-" else int(del_s),
        })
    return files


def classify_diff(
    repo: Path,
    base: str | None = None,
    head: str | None = None,
    staged: bool = False,
    max_risk_hits: int = 25,
) -> dict[str, Any]:
    diff_range: list[str]
    if base and head:
        diff_range = [f"{base}...{head}"]
    elif base:
        diff_range = [base]
    elif staged:
        diff_range = ["--cached"]
    else:
        diff_range = ["HEAD"]

    numstat_out = _git(repo, ["diff", "--numstat", *diff_range])
    files = _parse_numstat(numstat_out)

    untracked: list[str] = []
    if not base and not head and not staged:
        ut_out = _git(repo, ["ls-files", "--others", "--exclude-standard"])
        untracked = [ln.strip() for ln in ut_out.splitlines() if ln.strip()]
        for p in untracked:
            files.append({"path": p, "added": 0, "deleted": 0, "untracked": True})

    patch_out = _git(repo, ["diff", "--unified=0", "--no-color", *diff_range])

    checklists: set[str] = set()
    boundary_flags: list[dict[str, str]] = []
    bazel_files: list[str] = []
    rdl_files: list[str] = []
    perf_files: list[str] = []
    testplan_files: list[str] = []
    gls_files: list[str] = []

    for item in files:
        p = item["path"].replace("\\", "/")
        low = p.lower()
        name = Path(p).name
        ext = Path(p).suffix.lower()

        for kind, pat in PROTECTED_PATTERNS:
            if pat.search(p):
                boundary_flags.append({"kind": kind, "path": p})
        if WAIVER_RE.search(p):
            boundary_flags.append({"kind": "waiver_or_exclusion", "path": p})

        is_perf_exempt = PERF_EXEMPT_RE.search(p) is not None
        if not is_perf_exempt and PERF_EVIDENCE_RE.search(p):
            boundary_flags.append({"kind": "perf_evidence", "path": p})
            perf_files.append(p)
        elif not is_perf_exempt and PERF_GOVERNANCE_RE.search(p):
            boundary_flags.append({"kind": "perf_governance", "path": p})
            perf_files.append(p)
        elif "/perf/" in f"/{low}" or "/performance/" in f"/{low}":
            perf_files.append(p)

        if name in BAZEL_NAMES or ext == ".bzl":
            bazel_files.append(p)
        if ext == ".rdl" or "ral" in low:
            rdl_files.append(p)
        if ext == ".md" and "testplan" in low:
            testplan_files.append(p)
        if any(k in low for k in ("gatesim", "gls", "netlist")):
            gls_files.append(p)

        if ext in DPI_EXTS:
            checklists.add("dpi")
        if ext in SV_EXTS:
            if p.startswith("hw/rtl/") or "/rtl/" in p:
                checklists.add("rtl")
            if p.startswith("hw/dv/") or "/dv/" in p or "/tb/" in p:
                checklists.add("uvm")
            if any(k in low for k in ("sva", "assert", "bind", "chk_")):
                checklists.add("sva")
            if any(k in low for k in ("scb", "scoreboard", "predictor", "checker", "chk_")):
                checklists.add("scoreboard")

    # Scan diff hunks for content-based routing and checker-weakening signals
    current_file = ""
    current_old_line = 0
    current_new_line = 0
    checker_risk_hits: list[dict[str, Any]] = []
    hunk_re = re.compile(r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@")

    hunk_removed_uvm_err = False
    hunk_added_uvm_warn_lines: list[tuple[int, str]] = []

    def _flush_hunk() -> None:
        nonlocal hunk_removed_uvm_err, hunk_added_uvm_warn_lines
        if hunk_removed_uvm_err and hunk_added_uvm_warn_lines:
            for ln, txt in hunk_added_uvm_warn_lines:
                if len(checker_risk_hits) < max_risk_hits:
                    checker_risk_hits.append({
                        "kind": "downgraded_uvm_error",
                        "file": current_file,
                        "line": ln,
                        "text": txt[:160],
                    })
        hunk_removed_uvm_err = False
        hunk_added_uvm_warn_lines = []

    for line in patch_out.splitlines():
        if line.startswith("+++ b/"):
            _flush_hunk()
            current_file = line[6:]
            continue
        hm = hunk_re.match(line)
        if hm:
            _flush_hunk()
            current_old_line = int(hm.group(1))
            current_new_line = int(hm.group(2))
            continue

        if line.startswith("+") and not line.startswith("+++"):
            code = _strip_line_comment(line[1:])
            ext = Path(current_file).suffix.lower()
            if ext in SV_EXTS and code.strip():
                if SVA_CONTENT_RE.search(code):
                    checklists.add("sva")
                if UVM_CONTENT_RE.search(code):
                    checklists.add("uvm")
                if SCB_CONTENT_RE.search(code):
                    checklists.add("scoreboard")
                if DPI_CONTENT_RE.search(code):
                    checklists.add("dpi")
                if re.search(r"\bforce\s+", code) and len(checker_risk_hits) < max_risk_hits:
                    checker_risk_hits.append({
                        "kind": "added_force",
                        "file": current_file,
                        "line": current_new_line,
                        "text": code.strip()[:160],
                    })
                if REPORT_CATCHER_ADDED_RE.search(code) and len(checker_risk_hits) < max_risk_hits:
                    checker_risk_hits.append({
                        "kind": "added_report_catcher_or_override",
                        "file": current_file,
                        "line": current_new_line,
                        "text": code.strip()[:160],
                    })
                if UVM_DOWNGRADE_ADDED_RE.search(code):
                    hunk_added_uvm_warn_lines.append((current_new_line, code.strip()))
            current_new_line += 1
        elif line.startswith("-") and not line.startswith("---"):
            code = _strip_line_comment(line[1:])
            ext = Path(current_file).suffix.lower()
            if ext in SV_EXTS and code.strip():
                if re.search(r"`uvm_(?:error|fatal)\b", code):
                    hunk_removed_uvm_err = True
                if len(checker_risk_hits) < max_risk_hits:
                    for kind, pat in CHECKER_REMOVAL_PATTERNS:
                        if pat.search(code):
                            checker_risk_hits.append({
                                "kind": f"removed_{kind}",
                                "file": current_file,
                                "line": current_old_line,
                                "text": code.strip()[:160],
                            })
                            break
            current_old_line += 1
    _flush_hunk()

    checklist_paths = [f"checklists/{c}.md" for c in sorted(checklists)]
    specialists: list[str] = []
    if rdl_files:
        specialists.append("ral-csr-selfcheck")
    if perf_files:
        specialists.append("dv-perf-review")
    if testplan_files:
        specialists.append("dv-spec-to-testplan")
    if gls_files:
        specialists.extend(["netlist-structural-check", "reset-release-settle-check"])

    return {
        "repo": str(repo.resolve()),
        "diff_spec": " ".join(diff_range),
        "summary": {
            "changed_files": len(files),
            "untracked_files": len(untracked),
            "total_added": sum(f["added"] for f in files),
            "total_deleted": sum(f["deleted"] for f in files),
            "bazel_changed": bool(bazel_files),
            "boundary_flag_count": len(boundary_flags),
            "checker_risk_hit_count": len(checker_risk_hits),
        },
        "checklists": checklist_paths,
        "recommended_specialists": specialists,
        "bazel_files": bazel_files,
        "boundary_flags": boundary_flags,
        "checker_risk_hits": checker_risk_hits,
        "files": files[:60],
        "truncated_files": max(0, len(files) - 60),
    }


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Classify a git diff and select dv-review Layer 4 checklists.")
    parser.add_argument("--repo", default=".", help="Path to git repository (default: .)")
    parser.add_argument("--base", help="Base ref/commit (e.g., origin/main)")
    parser.add_argument("--head", help="Head ref/commit (e.g., HEAD)")
    parser.add_argument("--staged", action="store_true", help="Inspect staged diff (--cached)")
    parser.add_argument("--strict", action="store_true", help="Exit 1 if any boundary_flags or checker_risk_hits exist")
    parser.add_argument("--compact", action="store_true", help="Emit single-line compact JSON")
    args = parser.parse_args(argv)

    try:
        res = classify_diff(Path(args.repo), base=args.base, head=args.head, staged=args.staged)
    except Exception as exc:
        print(json.dumps({"error": str(exc)}))
        return 2

    if args.compact:
        print(json.dumps(res, ensure_ascii=False))
    else:
        print(json.dumps(res, indent=2, ensure_ascii=False))

    if args.strict and (
        res["summary"]["boundary_flag_count"] > 0 or res["summary"]["checker_risk_hit_count"] > 0
    ):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
