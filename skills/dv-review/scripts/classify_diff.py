#!/usr/bin/env python3
"""Deterministic git diff classifier and risk scanner for dv-review.

Inspects changed files and unified diff hunks in a repository, automatically
selects the required Layer 4 checklists (uvm, sva, scoreboard, dpi, rtl), and
flags boundary violations (vendor/generated/claude_kit/waivers) plus potential
checker-weakening removals.

Pure Python 3 standard library only (RHEL 7/8 compatible).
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
    ("claude_kit", re.compile(r"(?:^|/)third_party/claude_kit(?:/|$)")),
    ("vendor_or_vip", re.compile(r"(?:^|/)(?:vendor|vip|external)/", re.I)),
    ("generated_output", re.compile(r"(?:^|/)(?:bazel-bin|bazel-out|bazel-testlogs|out)/")),
]
WAIVER_RE = re.compile(r"\.el$|(?:waiv|excl|suppress)", re.I)

CHECKER_REMOVAL_PATTERNS = [
    ("uvm_error_or_fatal", re.compile(r"`uvm_(?:error|fatal)\b")),
    ("sva_assert", re.compile(r"\bassert\s+property\b|\bassert\s*\(")),
    ("sv_error_task", re.compile(r"\$(?:error|fatal)\b")),
    ("scoreboard_check", re.compile(r"\b(?:mismatch|check_phase|compare|expect_)\b", re.I)),
    ("force_dut", re.compile(r"\bforce\s+")),
]

SVA_CONTENT_RE = re.compile(r"\b(?:assert|assume|cover)\s+property\b|\bproperty\s+\w+|\bsequence\s+\w+|\bbind\s+\w+")
UVM_CONTENT_RE = re.compile(r"`uvm_|extends\s+uvm_|uvm_config_db|uvm_phase|uvm_sequencer")
SCB_CONTENT_RE = re.compile(r"\b(?:scoreboard|predictor|uvm_scoreboard|uvm_analysis_imp|check_phase)\b", re.I)
DPI_CONTENT_RE = re.compile(r'\b(?:import|export)\s+"DPI-C"')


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

    # Also include untracked files when reviewing working tree against HEAD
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
    iod_dv_files: list[str] = []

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

        if name in BAZEL_NAMES or ext == ".bzl":
            bazel_files.append(p)
        if ext == ".rdl" or "ral" in low:
            rdl_files.append(p)
        if "sys_env_pkg/src/iod/" in p or "iod_top_tests.bzl" in p:
            iod_dv_files.append(p)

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

    for line in patch_out.splitlines():
        if line.startswith("+++ b/"):
            current_file = line[6:]
            continue
        hm = hunk_re.match(line)
        if hm:
            current_old_line = int(hm.group(1))
            current_new_line = int(hm.group(2))
            continue

        if line.startswith("+") and not line.startswith("+++"):
            body = line[1:]
            ext = Path(current_file).suffix.lower()
            if ext in SV_EXTS:
                if SVA_CONTENT_RE.search(body):
                    checklists.add("sva")
                if UVM_CONTENT_RE.search(body):
                    checklists.add("uvm")
                if SCB_CONTENT_RE.search(body):
                    checklists.add("scoreboard")
                if DPI_CONTENT_RE.search(body):
                    checklists.add("dpi")
                # Flag newly added force statements in DV/RTL
                if re.search(r"\bforce\s+", body) and len(checker_risk_hits) < max_risk_hits:
                    checker_risk_hits.append({
                        "kind": "added_force",
                        "file": current_file,
                        "line": current_new_line,
                        "text": body.strip()[:160],
                    })
            current_new_line += 1
        elif line.startswith("-") and not line.startswith("---"):
            body = line[1:]
            ext = Path(current_file).suffix.lower()
            if ext in SV_EXTS and len(checker_risk_hits) < max_risk_hits:
                for kind, pat in CHECKER_REMOVAL_PATTERNS:
                    if kind == "force_dut":
                        continue
                    if pat.search(body):
                        checker_risk_hits.append({
                            "kind": f"removed_{kind}",
                            "file": current_file,
                            "line": current_old_line,
                            "text": body.strip()[:160],
                        })
                        break
            current_old_line += 1

    checklist_paths = [f"checklists/{c}.md" for c in sorted(checklists)]
    specialists: list[str] = []
    if iod_dv_files:
        specialists.append("iod-test-rules")
    if rdl_files:
        specialists.append("ral-csr-selfcheck")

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
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
