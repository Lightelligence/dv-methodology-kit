#!/usr/bin/env python3
"""Antigravity PreToolUse guardrail hook for dv-methodology-kit (generic RHEL/LSF/VCS).

Enforces hard redlines:
1. DENY bare license-consuming EDA commands on login hosts (vcs/vlogan/vhdlan/
   simv/verdi/urg/vcf/jaspergold/dc_shell/spyglass/simmer) unless wrapped in
   `bsub -q <queue>` (default `syn`, overridable via `DV_KIT_LSF_QUEUE` or
   workspace `.dv-kit/profile.json`) or an approved wrapper script.
2. DENY `bsub` EDA jobs targeting unlicensed queues.
3. DENY `--dir-suffix` with `simmer` (violates shared VCOMP database policy).
4. FORCE_ASK before large regression commands (`make regress*`, `simmer -t *:*`).
5. FORCE_ASK before editing waiver/exclusion/checker-suppression files (`*.el`,
   `*waiv*`, `*excl*`) and frozen performance governance baselines.
6. DENY edits into collected performance evidence (`evidence/index.json`,
   `perf/*/evidence/*.json`) and protected build/git directories (`bazel-bin`,
   `bazel-out`, `.git/`).

Pure Python 3 stdlib only. Follows strict Antigravity PreToolUse protojson output.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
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


def _resolve_lsf_queue(cwd: str | None = None) -> str:
    if os.environ.get("DV_KIT_LSF_QUEUE"):
        return os.environ["DV_KIT_LSF_QUEUE"]
    base = Path(cwd) if cwd else Path.cwd()
    profile_paths: list[Path] = []
    if os.environ.get("DV_KIT_PROFILE"):
        profile_paths.append(Path(os.environ["DV_KIT_PROFILE"]))
    profile_paths.append(base / ".dv-kit" / "profile.json")
    for cand in profile_paths:
        if cand.is_file():
            try:
                data = json.loads(cand.read_text(encoding="utf-8"))
                q = (data.get("lsf") or {}).get("queue")
                if q:
                    return str(q)
            except Exception:
                pass
    return "syn"


def _emit(decision: str, reason: str | None = None) -> int:
    res: dict[str, Any] = {"decision": decision}
    if reason:
        res["reason"] = reason
    sys.stdout.write(json.dumps(res))
    return 0


def _split_segments(cmdline: str) -> list[str]:
    parts = re.split(r"\s*(?:&&|\|\||;|\|)\s*", cmdline)
    return [p.strip() for p in parts if p.strip()]


def _first_exec_token(segment: str) -> tuple[str | None, list[str]]:
    try:
        tokens = shlex.split(segment)
    except ValueError:
        tokens = segment.split()
    idx = 0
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


def _check_command(cmdline: str, *, lsf_queue: str = "syn") -> tuple[str, str | None]:
    if not cmdline or not cmdline.strip():
        return "allow", None

    # Allow explicit controlled single-case wrapper scripts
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

        if exe in READONLY_BINARIES:
            continue

        if exe == "bsub":
            has_eda_inside = any(
                re.search(rf"\b{re.escape(t)}\b", seg) for t in BARE_EDA_CMDS
            ) or bool(re.search(r"\bbazel\s+(?:test|build|coverage)\b", seg))
            if has_eda_inside:
                q_match = re.search(r"(?:^|\s)-q\s+(\S+)", seg)
                if not q_match or q_match.group(1) != lsf_queue:
                    q_val = q_match.group(1) if q_match else "<default>"
                    return (
                        "deny",
                        f"[dv-methodology-kit] Blocked: EDA jobs must use LSF queue `-q {lsf_queue}` (got `{q_val}`); "
                        "other queues fail with `No license key`.",
                    )
            if re.search(r"\bsimmer\b", seg) and re.search(r"-t\s+['\"]?\S*\*:\*|\*\s*['\"]?", seg):
                if "--no-run" not in seg:
                    return (
                        "force_ask",
                        "[dv-methodology-kit] Multi-test/wildcard `simmer` regression detected. "
                        "Confirm explicit engineer authorization before launching.",
                    )
            continue

        if exe in BARE_EDA_CMDS:
            if any(flag in tokens for flag in ("-h", "--help", "--version", "--history", "--history-fail")):
                continue
            return (
                "deny",
                f"[dv-methodology-kit] Blocked bare `{exe}` on login host. "
                f"Submit via `bsub -q {lsf_queue}` or configured project build/sim MCP; "
                "use the companion `xverif` plugin for FSDB/VDB database queries.",
            )

        if exe == "bazel" and len(tokens) >= 2 and tokens[1] in ("test", "coverage"):
            if any(k in seg for k in ("--config=vcs", "lint_test", "tb_test", "//hw/dv/", "//hw/rtl/")):
                return (
                    "deny",
                    f"[dv-methodology-kit] Blocked bare EDA `bazel test/coverage` on login host. "
                    f"Submit via `bsub -q {lsf_queue}` or `soc-build-bazel` MCP.",
                )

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
                    f"[dv-methodology-kit] Blocked edit to protected path `{path}` (generated / .git).",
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

    tc = payload.get("toolCall") if isinstance(payload.get("toolCall"), dict) else {}
    tool_name = tc.get("name") or payload.get("toolName") or payload.get("tool_name") or ""
    args = tc.get("args") if isinstance(tc.get("args"), dict) else (payload.get("toolInput") or payload.get("tool_input") or {})
    if not isinstance(args, dict):
        args = {}

    if tool_name == "run_command":
        cmdline = args.get("CommandLine") or args.get("command") or ""
        queue = _resolve_lsf_queue(payload.get("cwd"))
        decision, reason = _check_command(str(cmdline), lsf_queue=queue)
        return _emit(decision, reason)

    if tool_name in ("edit_file", "write_file", "mcp_agy-fast_fast_apply_edits"):
        decision, reason = _check_edits(tool_name, args)
        return _emit(decision, reason)

    return _emit("allow")


if __name__ == "__main__":
    sys.exit(main())
