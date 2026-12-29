#!/usr/bin/env python3
"""Antigravity PreToolUse guardrail hook for dv-methodology-kit (RHEL / LSF).

Enforces hard redlines:
1. DENY bare license-consuming EDA commands on login hosts (vcs/vlogan/vhdlan/
   simv/verdi/urg/vcf/jaspergold/dc_shell/spyglass/simmer) unless wrapped in
   `bsub -q syn` (or controlled wrapper `run_dv_single.sh`).
2. DENY `bsub` EDA jobs targeting non-`syn` queues (missing license key trap).
3. DENY `--dir-suffix` with `simmer` (violates shared VCOMP database policy).
4. FORCE_ASK before large regression commands (`make regress*`, `simmer -t *:*`).
5. FORCE_ASK before editing waiver/exclusion/checker-suppression files (`*.el`,
   `*waiv*`, `*excl*`) to prevent silent checker weakening.
6. DENY edits into read-only vendor/kit/generated directories (`third_party/claude_kit`,
   `bazel-bin`, `bazel-out`, `.git/`).

Pure Python 3 stdlib only. Follows strict Antigravity PreToolUse protojson output.
"""

from __future__ import annotations

import json
import re
import shlex
import sys
from typing import Any

BARE_EDA_CMDS = (
    "vcs",
    "vlogan",
    "vhdlan",
    "simv",
    "verdi",
    "urg",
    "vcf",
    "vc_static_shell",
    "jaspergold",
    "jg",
    "dc_shell",
    "pt_shell",
    "spyglass",
    "xrun",
    "simmer",
)

# Read-only inspection commands that are always safe even if they mention EDA words
READONLY_BINARIES = {
    "ls", "cat", "head", "tail", "rg", "grep", "find", "which", "echo", "printf",
    "git", "stat", "wc", "diff", "file", "readlink", "realpath", "pwd", "env",
    "bjobs", "bqueues", "bhosts", "lshosts", "python", "python3",
}

FORBIDDEN_EDIT_PATTERNS = [
    re.compile(r"(?:^|/)third_party/claude_kit(?:/|$)"),
    re.compile(r"(?:^|/)(?:bazel-bin|bazel-out|bazel-testlogs)(?:/|$)"),
    re.compile(r"(?:^|/)\.git(?:/|$)"),
]

PERF_EVIDENCE_FORBIDDEN_PATTERNS = [
    re.compile(r"(?:^|/)evidence/index\.json$", re.I),
    re.compile(r"(?:^|/)(?:perf|performance)/(?:[^/]+/)*evidence/[^/]+\.json$", re.I),
]

PERF_BASELINE_ASK_PATTERNS = [
    re.compile(r"(?:^|/)(?:perf|performance)/(?:[^/]+/)*(?:plan|release|qualification|waivers|correlation|tiers)\.json$", re.I),
    re.compile(r"(?:^|/)(?:perf|performance)/(?:[^/]+/)*measurement\.md$", re.I),
    re.compile(r"(?:^|/)dv-perf-closure/scripts/(?:gate|verify_samples|check_correlation|select_tier)\.py$", re.I),
]

PERF_EXEMPT_PREFIXES = (
    re.compile(r"(?:^|/)examples/perf/"),
    re.compile(r"(?:^|/)templates/perf/"),
)

WAIVER_EDIT_PATTERNS = [
    re.compile(r"\.el$", re.I),
    re.compile(r"(?:waiv|excl|suppress)", re.I),
]


def _emit(decision: str, reason: str | None = None) -> int:
    res: dict[str, Any] = {"decision": decision}
    if reason:
        res["reason"] = reason
    sys.stdout.write(json.dumps(res))
    return 0


def _split_segments(cmdline: str) -> list[str]:
    # Split shell command chains on &&, ||, ;, | (respecting simple quotes via regex fallback)
    parts = re.split(r"\s*(?:&&|\|\||;|\|)\s*", cmdline)
    return [p.strip() for p in parts if p.strip()]


def _first_exec_token(segment: str) -> tuple[str | None, list[str]]:
    try:
        tokens = shlex.split(segment)
    except ValueError:
        tokens = segment.split()
    idx = 0
    # Skip leading env assignments like FOO=bar or `env`
    while idx < len(tokens):
        tok = tokens[idx]
        if tok == "env" or re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", tok):
            idx += 1
            continue
        break
    if idx >= len(tokens):
        return None, tokens
    exe = tokens[idx].rsplit("/", 1)[-1]
    return exe, tokens[idx:]


def _check_command(cmdline: str) -> tuple[str, str | None]:
    if not cmdline or not cmdline.strip():
        return "allow", None

    # Allow dry-run / controlled wrapper script explicitly
    if "run_dv_single.sh" in cmdline:
        return "allow", None

    # 1. Shared VCOMP violation: never pass --dir-suffix to simmer
    if re.search(r"\bsimmer\b", cmdline) and re.search(r"--dir[-_]suffix\b", cmdline):
        return (
            "deny",
            "[dv-methodology-kit] Blocked: `--dir-suffix` forks the shared `<bench>__VCS_VCOMP` database. "
            "Reuse shared VCOMP per project policy.",
        )

    # 2. Check each command segment
    for seg in _split_segments(cmdline):
        exe, tokens = _first_exec_token(seg)
        if not exe:
            continue

        # Read-only commands inspecting logs/files/processes are safe
        if exe in READONLY_BINARIES:
            continue

        # Check bsub invocations
        if exe == "bsub":
            # Verify queue is syn whenever running EDA tools under bsub
            has_eda_inside = any(
                re.search(rf"\b{re.escape(t)}\b", seg) for t in BARE_EDA_CMDS
            ) or bool(re.search(r"\bbazel\s+(?:test|build|coverage)\b", seg))
            if has_eda_inside:
                q_match = re.search(r"(?:^|\s)-q\s+(\S+)", seg)
                if not q_match or q_match.group(1) != "syn":
                    q_val = q_match.group(1) if q_match else "<default>"
                    return (
                        "deny",
                        f"[dv-methodology-kit] Blocked: EDA jobs must use LSF queue `-q syn` (got `{q_val}`); "
                        "other queues fail with `No license key`.",
                    )
            # Gate wildcard regressions under bsub
            if re.search(r"\bsimmer\b", seg) and re.search(r"-t\s+['\"]?\S*\*:\*|\*\s*['\"]?", seg):
                if "--no-run" not in seg:
                    return (
                        "force_ask",
                        "[dv-methodology-kit] Multi-test/wildcard `simmer` regression detected. Confirm explicit engineer authorization before launching.",
                    )
            continue

        # Check bare EDA commands not prefixed with bsub
        if exe in BARE_EDA_CMDS:
            # Allow harmless `--help` / `--history-fail` / `--version`
            if any(flag in tokens for flag in ("-h", "--help", "--version", "--history", "--history-fail")):
                continue
            return (
                "deny",
                f"[dv-methodology-kit] Blocked bare `{exe}` on login host. "
                "Use soc-build-bazel or run_dv_single.sh for builds and simulations. "
                "Use the xverif plugin for database queries with LSF queue syn.",
            )

        # Check bare Bazel EDA targets (lint_test, tb_test, coverage, --config=vcs)
        if exe == "bazel" and len(tokens) >= 2 and tokens[1] in ("test", "coverage"):
            if any(k in seg for k in ("--config=vcs", "lint_test", "tb_test", "//hw/dv/", "//hw/rtl/")):
                return (
                    "deny",
                    "[dv-methodology-kit] Blocked bare EDA `bazel test/coverage` on login host. "
                    "Submit via `bsub -q syn`, `soc-build-bazel` MCP, or `adapters/xinanriver/run_dv_single.sh`.",
                )

        # Gate Makefile regressions / simulations
        if exe == "make":
            if re.search(r"\b(regress|regress-cov|regress-lsf|sanity|gatesim-sim|gatesim-corners|sim)\b", seg):
                return (
                    "force_ask",
                    "[dv-methodology-kit] Makefile simulation/regression target requires explicit engineer confirmation.",
                )

    return "allow", None


def _extract_edit_paths(tool_name: str, args: dict[str, Any]) -> list[str]:
    paths: list[str] = []
    if tool_name in ("edit_file", "write_file"):
        p = args.get("Path") or args.get("path")
        if isinstance(p, str):
            paths.append(p)
    elif tool_name == "mcp_agy-fast_fast_apply_edits":
        edits = args.get("edits")
        if isinstance(edits, list):
            for item in edits:
                if isinstance(item, dict) and isinstance(item.get("path"), str):
                    paths.append(item["path"])
    return paths


def _check_edits(tool_name: str, args: dict[str, Any]) -> tuple[str, str | None]:
    for path in _extract_edit_paths(tool_name, args):
        norm = path.replace("\\", "/")
        for pat in FORBIDDEN_EDIT_PATTERNS:
            if pat.search(norm):
                return (
                    "deny",
                    f"[dv-methodology-kit] Blocked edit to protected path `{path}` (pinned kit / generated / .git).",
                )
        is_perf_exempt = any(pat.search(norm) for pat in PERF_EXEMPT_PREFIXES)
        if not is_perf_exempt:
            for pat in PERF_EVIDENCE_FORBIDDEN_PATTERNS:
                if pat.search(norm):
                    return (
                        "deny",
                        f"[dv-methodology-kit] Blocked edit to collected performance evidence `{path}`. "
                        "Performance run records and index.json must be produced only by a trusted regression collector.",
                    )
            for pat in PERF_BASELINE_ASK_PATTERNS:
                if pat.search(norm):
                    return (
                        "force_ask",
                        f"[dv-methodology-kit] Editing frozen performance governance file `{path}` requires "
                        "explicit DV Lead / Architecture / Methodology Owner approval.",
                    )
        for pat in WAIVER_EDIT_PATTERNS:
            if pat.search(norm):
                return (
                    "force_ask",
                    f"[dv-methodology-kit] Editing waiver/exclusion file `{path}` requires explicit engineer confirmation and root-cause evidence.",
                )
    return "allow", None


def main() -> int:
    try:
        raw = sys.stdin.read()
        payload = json.loads(raw) if raw.strip() else {}
    except Exception:
        return _emit("allow")

    tool_call = payload.get("toolCall") or {}
    tool_name = str(tool_call.get("name") or "")
    args = tool_call.get("args") or {}
    if not isinstance(args, dict):
        args = {}

    if tool_name == "run_command":
        cmdline = str(args.get("CommandLine") or args.get("command") or "")
        decision, reason = _check_command(cmdline)
        return _emit(decision, reason)

    if tool_name in ("edit_file", "write_file", "mcp_agy-fast_fast_apply_edits"):
        decision, reason = _check_edits(tool_name, args)
        return _emit(decision, reason)

    return _emit("allow")


if __name__ == "__main__":
    sys.exit(main())
