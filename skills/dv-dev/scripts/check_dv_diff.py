#!/usr/bin/env python3
"""Zero-license deterministic static pre-flight checker for SystemVerilog DV/UVM/SVA.

Inspects explicit `.sv`/`.svh` files or a git repository diff for high-signal
UVM, SVA, scoreboard, and anti-false-pass defects BEFORE burning EDA compile
licenses. Pure Python 3.9+ standard library only. Emits compact JSON.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
from typing import Any

SV_EXTENSIONS = {".sv", ".svh"}

X_EQ_RE = re.compile(r"(?<![=!])(?:==|!=)(?!=)\s*(?:\d*'[bBhHoOdD][0-9a-fA-F_]*[xXzZ?]|'[xXzZ])")
X_EQ_LEFT_RE = re.compile(r"(?:\d*'[bBhHoOdD][0-9a-fA-F_]*[xXzZ?]|'[xXzZ])\s*(?<![=!])(?:==|!=)(?!=)")
RANDOMIZE_RE = re.compile(r"\.randomize\s*\(")
VOID_RANDOMIZE_RE = re.compile(r"\bvoid\s*'\s*\([^;]*\.randomize\s*\(")
CONFIG_DB_GET_RE = re.compile(r"\buvm_config_db\s*#\s*\([^;]*\)\s*::\s*get\s*\(")
VOID_CONFIG_DB_GET_RE = re.compile(r"\bvoid\s*'\s*\([^;]*\buvm_config_db\b[^;]*::\s*get\s*\(")
UNBOUNDED_DELAY_RE = re.compile(r"##\s*\[\s*\d+\s*:\s*\$\s*\]")
ASSERT_PROP_RE = re.compile(r"\bassert\s+property\b")
COVER_PROP_RE = re.compile(r"\bcover\s+property\b")
IMPLICATION_RE = re.compile(r"\|->|\|=>")
DEFAULT_DISABLE_RE = re.compile(r"\bdefault\s+disable\s+iff\b")
DISABLE_IFF_RE = re.compile(r"\bdisable\s+iff\b")
CLASS_DECL_RE = re.compile(
    r"^\s*(virtual\s+)?class\s+([A-Za-z_][A-Za-z0-9_]*)\s*(?:#\s*\([^)]*\)\s*)?extends\s+([A-Za-z_][A-Za-z0-9_:]*)?"
)
UVM_BASE_RE = re.compile(
    r"\b(?:uvm_(?:test|sequence|component|scoreboard|monitor|driver|agent|env|subscriber|reg_block)|"
    r"[A-Za-z0-9_]+_(?:base_test|test|seq|sequence|scb|scoreboard|mon|monitor|drv|driver|agt|agent|env))\b"
)
UVM_UTILS_RE = re.compile(r"`uvm_(?:component|object)(?:_param)?_utils(?:_begin)?\b")
URANDOM_RE = re.compile(r"\$(?:urandom(?:_range)?|random)\b")
HARDCODED_DELAY_RE = re.compile(r"#\s*\d+(?:\.\d+)?\s*(?:fs|ps|ns|us|ms)\b")
DISABLE_FORK_RE = re.compile(r"\bdisable\s+fork\s*;")
FOR_LOOP_RE = re.compile(r"\bfor\s*\(\s*(?:int|integer|bit|logic)\s+([A-Za-z_][A-Za-z0-9_]*)")
CHECKER_REMOVED_RE = re.compile(
    r"(?:`uvm_(?:error|fatal)\b|\bassert\s+property\b|\$(?:error|fatal)\b)"
)
FORCE_OR_CATCHER_ADDED_RE = re.compile(
    r"(?:\bforce\s+[A-Za-z_][A-Za-z0-9_.]*\s*=|\buvm_report_catcher\b|"
    r"\bset_report_severity_override\b|\bset_report_id_action\b.*\bUVM_NO_ACTION\b|"
    r"\bset_max_quit_count\b)"
)


def strip_sv_comments_preserve_lines(text: str) -> list[str]:
    """Strip /* ... */ and // comments while keeping exact 1-to-1 line numbering."""
    out: list[str] = []
    i = 0
    n = len(text)
    in_block = False
    in_str = False
    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if in_block:
            if ch == "*" and nxt == "/":
                in_block = False
                out.append("  ")
                i += 2
            elif ch == "\n":
                out.append("\n")
                i += 1
            else:
                out.append(" ")
                i += 1
        elif in_str:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(nxt)
                i += 2
                continue
            if ch == '"':
                in_str = False
            i += 1
        else:
            if ch == '"':
                in_str = True
                out.append(ch)
                i += 1
            elif ch == "/" and nxt == "*":
                in_block = True
                out.append("  ")
                i += 2
            elif ch == "/" and nxt == "/":
                while i < n and text[i] != "\n":
                    out.append(" ")
                    i += 1
            else:
                out.append(ch)
                i += 1
    return "".join(out).splitlines()


def _is_return_checked(line: str, prev_line: str, match_start: int) -> bool:
    prefix = line[:match_start].strip()
    if re.search(r"(?:\bif\s*\(|\bassert\s*\(|\bwhile\s*\(|\breturn\b|(?<![=!<>])=(?!=)|!|&&|\|\|)$", prefix):
        return True
    if re.search(r"\b(?:if|assert|while)\s*\([^;]*$", prefix):
        return True
    if not prefix and re.search(r"(?:\bif\s*\(|\bassert\s*\(|(?<![=!<>])=(?!=)|!|&&|\|\|)\s*$", prev_line.strip()):
        return True
    return False


def _add(findings: list[dict[str, Any]], severity: str, rule: str, path: str, line: int, message: str) -> None:
    findings.append(
        {
            "severity": severity,
            "rule": rule,
            "file": path,
            "line": line,
            "message": message,
        }
    )


def analyze_sv_file(path: Path, display_path: str | None = None, repo_root: Path | None = None) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    rel = display_path or str(path)
    raw = path.read_text(encoding="utf-8", errors="replace")
    lines = strip_sv_comments_preserve_lines(raw)
    joined = "\n".join(lines)

    # 1. .svh include guard check
    if path.suffix.lower() == ".svh":
        non_empty = [ln.strip() for ln in lines if ln.strip()]
        head = non_empty[:5]
        if not any(h.startswith("`ifndef") for h in head):
            _add(findings, "WARN", "missing_include_guard", rel, 1, "Header .svh lacks top-level `ifndef include guard.")

        # Check if included by any sibling/parent .sv file when repo_root or parent exists
        search_root = repo_root if (repo_root and repo_root.is_dir()) else path.parent
        inc_pat = re.compile(rf'`include\s+"[^"]*\b{re.escape(path.name)}"')
        found_inc = False
        for candidate in search_root.rglob("*.sv"):
            if candidate == path:
                continue
            try:
                if inc_pat.search(candidate.read_text(encoding="utf-8", errors="replace")):
                    found_inc = True
                    break
            except OSError:
                continue
        if not found_inc and any(search_root.rglob("*.sv")):
            _add(
                findings,
                "WARN",
                "unincluded_svh",
                rel,
                1,
                f"Header `{path.name}` is not `include`d by any `.sv` file under `{search_root.name}`.",
            )

    has_default_disable = DEFAULT_DISABLE_RE.search(joined) is not None
    has_cover_prop = COVER_PROP_RE.search(joined) is not None
    saw_implication_assert = False
    first_implication_line = 0

    # Track named property bodies so `assert property (p_name)` can check disable iff / unbounded delay
    prop_bodies: dict[str, str] = {}
    for m in re.finditer(r"\bproperty\s+([A-Za-z_][A-Za-z0-9_]*)\b(.*?)\bendproperty\b", joined, re.S):
        prop_bodies[m.group(1)] = m.group(2)

    # Track UVM class blocks for factory macro registration
    in_class: dict[str, Any] | None = None
    for idx, line in enumerate(lines, start=1):
        prev_line = lines[idx - 2] if idx >= 2 else ""

        # Class factory macro check
        cm = CLASS_DECL_RE.match(line)
        if cm:
            is_virtual = bool(cm.group(1))
            cname = cm.group(2)
            base = cm.group(3) or ""
            if not is_virtual and UVM_BASE_RE.search(base):
                in_class = {"name": cname, "line": idx, "has_utils": False}
        if in_class is not None:
            if UVM_UTILS_RE.search(line):
                in_class["has_utils"] = True
            if re.search(r"\bendclass\b", line):
                if not in_class["has_utils"]:
                    _add(
                        findings,
                        "ERROR",
                        "missing_uvm_factory_macro",
                        rel,
                        in_class["line"],
                        f"Non-virtual UVM class `{in_class['name']}` is missing `uvm_*_utils` factory registration.",
                    )
                in_class = None

        # Unchecked randomize()
        if VOID_RANDOMIZE_RE.search(line):
            _add(
                findings,
                "ERROR",
                "unchecked_randomize",
                rel,
                idx,
                "`void'(...randomize())` silently ignores randomization failure; check return value and raise `uvm_fatal`.",
            )
        else:
            rm = RANDOMIZE_RE.search(line)
            if rm and not _is_return_checked(line, prev_line, rm.start()):
                _add(
                    findings,
                    "ERROR",
                    "unchecked_randomize",
                    rel,
                    idx,
                    "`.randomize()` return value is unchecked; guard with `if (!obj.randomize()) `uvm_fatal(...)`.",
                )

        # Unchecked uvm_config_db::get()
        if VOID_CONFIG_DB_GET_RE.search(line):
            _add(
                findings,
                "ERROR",
                "unchecked_config_db_get",
                rel,
                idx,
                "`void'(uvm_config_db::get(...))` silently ignores missing config; check return value.",
            )
        else:
            gm = CONFIG_DB_GET_RE.search(line)
            if gm and not _is_return_checked(line, prev_line, gm.start()):
                _add(
                    findings,
                    "ERROR",
                    "unchecked_config_db_get",
                    rel,
                    idx,
                    "`uvm_config_db::get()` return value is unchecked; raise `uvm_fatal` on missing mandatory config.",
                )

        # 2-state equality against X/Z literal
        if X_EQ_RE.search(line) or X_EQ_LEFT_RE.search(line):
            _add(
                findings,
                "ERROR",
                "x_equality_hazard",
                rel,
                idx,
                "2-state `==`/`!=` comparison against X/Z literal evaluates to X; use `===`/`!==` or `$isunknown(...)`.",
            )

        # SVA assert property checks
        if ASSERT_PROP_RE.search(line):
            # Gather statement up to `;` (bounded lookahead 12 lines)
            stmt_lines = [line]
            k = idx
            while ";" not in stmt_lines[-1] and k < min(len(lines), idx + 12):
                stmt_lines.append(lines[k])
                k += 1
            stmt = " ".join(stmt_lines)
            # Check referenced named property body if any
            ref_body = ""
            ref_m = re.search(r"\bassert\s+property\s*\(\s*([A-Za-z_][A-Za-z0-9_]*)\s*(?:\([^)]*\))?\s*\)", stmt)
            if ref_m and ref_m.group(1) in prop_bodies:
                ref_body = prop_bodies[ref_m.group(1)]
            combined = stmt + " " + ref_body

            if UNBOUNDED_DELAY_RE.search(combined):
                _add(
                    findings,
                    "ERROR",
                    "unbounded_sva_delay",
                    rel,
                    idx,
                    "Unbounded SVA delay (`##[N:$]`) can silently pass at `$finish`; bound the latency window.",
                )
            if not has_default_disable and not DISABLE_IFF_RE.search(combined):
                _add(
                    findings,
                    "ERROR",
                    "sva_missing_disable_iff",
                    rel,
                    idx,
                    "`assert property` lacks `disable iff (...)` (and no `default disable iff` in file).",
                )
            if IMPLICATION_RE.search(combined):
                if not saw_implication_assert:
                    first_implication_line = idx
                saw_implication_assert = True

        # RNG stability warning
        if URANDOM_RE.search(line):
            _add(
                findings,
                "WARN",
                "urandom_rng_stability",
                rel,
                idx,
                "Direct `$urandom`/`$random` bypasses UVM object RNG seeding; prefer `randomize()` for seed stability.",
            )

        # Hardcoded wall-time delay warning
        if HARDCODED_DELAY_RE.search(line):
            _add(
                findings,
                "WARN",
                "hardcoded_time_delay",
                rel,
                idx,
                "Hardcoded time delay (`#Nns`) is fragile across clock corners/GLS; prefer clock-edge or event sync.",
            )

        # Unguarded disable fork warning
        if DISABLE_FORK_RE.search(line):
            window_before = "\n".join(lines[max(0, idx - 12):idx - 1])
            if window_before.count("fork") < 2:
                _add(
                    findings,
                    "WARN",
                    "unguarded_disable_fork",
                    rel,
                    idx,
                    "`disable fork;` without an outer isolating `fork ... join` wrapper may kill sibling UVM threads.",
                )

        # fork ... join_none inside for loop without automatic capture
        fm = FOR_LOOP_RE.search(line)
        if fm:
            loop_var = fm.group(1)
            body_slice = "\n".join(lines[idx - 1:min(len(lines), idx + 10)])
            if "fork" in body_slice and "join_none" in body_slice:
                if not re.search(rf"\bautomatic\s+\w+\s+\w+\s*=\s*{re.escape(loop_var)}\b", body_slice):
                    _add(
                        findings,
                        "WARN",
                        "fork_join_none_loop_capture",
                        rel,
                        idx,
                        f"`for` loop spawning `fork...join_none` should capture `{loop_var}` into an `automatic` local variable.",
                    )

    if saw_implication_assert and not has_cover_prop:
        _add(
            findings,
            "WARN",
            "sva_missing_companion_cover",
            rel,
            first_implication_line,
            "File has implication `assert property` (`|->`/`|=>`) with no companion `cover property` to guard against vacuous pass.",
        )

    return findings


def analyze_git_diff(repo: Path, base: str | None = None, head: str | None = None) -> tuple[list[Path], list[dict[str, Any]]]:
    cmd = ["git", "-C", str(repo), "diff", "--unified=0"]
    if base:
        cmd.append(f"{base}...{head or 'HEAD'}")
    else:
        cmd.append("HEAD")
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    diff_text = proc.stdout if proc.returncode == 0 else ""

    # Also collect untracked .sv/.svh files when inspecting working tree
    changed_files: list[Path] = []
    seen_rel: set[str] = set()
    if not base:
        untracked = subprocess.run(
            ["git", "-C", str(repo), "ls-files", "--others", "--exclude-standard"],
            capture_output=True,
            text=True,
            check=False,
        )
        for line in untracked.stdout.splitlines():
            rel = line.strip()
            p = repo / rel
            if p.suffix.lower() in SV_EXTENSIONS and p.is_file() and rel not in seen_rel:
                seen_rel.add(rel)
                changed_files.append(p)

    findings: list[dict[str, Any]] = []
    cur_file = ""
    hunk_line = 0
    removed_checkers: list[tuple[int, str]] = []
    added_checkers = 0

    def _flush_hunk() -> None:
        nonlocal removed_checkers, added_checkers
        if cur_file and removed_checkers and added_checkers == 0:
            for ln, txt in removed_checkers:
                _add(
                    findings,
                    "ERROR",
                    "removed_checker_in_diff",
                    cur_file,
                    ln,
                    f"Removed checker/assertion without replacement in hunk: `{txt[:80]}`",
                )
        removed_checkers = []
        added_checkers = 0

    for line in diff_text.splitlines():
        if line.startswith("+++ b/"):
            _flush_hunk()
            cur_file = line[6:].strip()
            p = repo / cur_file
            if p.suffix.lower() in SV_EXTENSIONS and p.is_file() and cur_file not in seen_rel:
                seen_rel.add(cur_file)
                changed_files.append(p)
        elif line.startswith("@@"):
            _flush_hunk()
            m = re.search(r"\+(\d+)", line)
            hunk_line = int(m.group(1)) if m else 1
        elif cur_file and Path(cur_file).suffix.lower() in SV_EXTENSIONS:
            if line.startswith("-") and not line.startswith("---"):
                body = line[1:].split("//", 1)[0]
                if CHECKER_REMOVED_RE.search(body):
                    removed_checkers.append((hunk_line, body.strip()))
            elif line.startswith("+") and not line.startswith("+++"):
                body = line[1:].split("//", 1)[0]
                if CHECKER_REMOVED_RE.search(body):
                    added_checkers += 1
                if FORCE_OR_CATCHER_ADDED_RE.search(body):
                    _add(
                        findings,
                        "ERROR",
                        "added_force_or_catcher_in_diff",
                        cur_file,
                        hunk_line,
                        f"Added `force` or report-catcher/severity override requires explicit approval: `{body.strip()[:80]}`",
                    )
                hunk_line += 1
    _flush_hunk()
    return changed_files, findings


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--files", nargs="*", default=[], help="Explicit .sv/.svh files to inspect")
    ap.add_argument("--repo", type=Path, default=None, help="Git repository root to inspect diff & changed .sv/.svh files")
    ap.add_argument("--base", default=None, help="Optional git base ref (default: working tree vs HEAD)")
    ap.add_argument("--head", default=None, help="Optional git head ref (used with --base)")
    ap.add_argument("--strict", action="store_true", help="Exit 1 if any ERROR finding is reported")
    ap.add_argument("--strict-warnings", action="store_true", help="Exit 1 if any ERROR or WARN finding is reported")
    args = ap.parse_args(argv)

    if not args.files and args.repo is None:
        ap.error("provide --files <path...> or --repo <git_dir>")

    findings: list[dict[str, Any]] = []
    files_checked: list[str] = []

    if args.repo is not None:
        repo = args.repo.resolve()
        changed, diff_findings = analyze_git_diff(repo, base=args.base, head=args.head)
        findings.extend(diff_findings)
        for f in changed:
            rel = str(f.relative_to(repo)).replace("\\", "/")
            files_checked.append(rel)
            findings.extend(analyze_sv_file(f, display_path=rel, repo_root=repo))

    for raw_f in args.files:
        p = Path(raw_f).resolve()
        if not p.is_file():
            print(json.dumps({"error": f"file not found: {raw_f}"}), file=sys.stderr)
            return 2
        files_checked.append(raw_f)
        findings.extend(analyze_sv_file(p, display_path=raw_f))

    err_count = sum(1 for f in findings if f["severity"] == "ERROR")
    warn_count = sum(1 for f in findings if f["severity"] == "WARN")
    report = {
        "files_checked": files_checked,
        "summary": {
            "files": len(files_checked),
            "errors": err_count,
            "warnings": warn_count,
            "ok": err_count == 0 and (not args.strict_warnings or warn_count == 0),
        },
        "findings": findings,
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))

    if args.strict_warnings and (err_count > 0 or warn_count > 0):
        return 1
    if args.strict and err_count > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
