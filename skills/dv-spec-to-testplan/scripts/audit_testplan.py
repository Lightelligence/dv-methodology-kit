#!/usr/bin/env python3
"""Deterministic Markdown Verification Testplan traceability auditor.

Parses Verification Point (VP) and Spec Ambiguity Markdown tables and optionally
cross-checks referenced test target names against Bazel `.bzl` test registries
(e.g. `hw/dv/project_benches/sys/tb/tests/iod_top_tests.bzl`).

Pure Python 3 standard library only. Emits compact JSON.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

PLACEHOLDER_RE = re.compile(
    r"^(?:$|tbd|todo|none|n/?a|-+|\?+|<[^>]+>)$",
    re.IGNORECASE,
)
JUSTIFIED_NA_RE = re.compile(r"^n/?a\s*\(.+\)$", re.IGNORECASE)
BZL_NAME_RE = re.compile(r"""\bname\s*=\s*["']([^"']+)["']""")
# Extract candidate test names (e.g. `sys_iod_foo_test`, `route4_bar_test`, etc.)
TEST_TOKEN_RE = re.compile(r"\b([A-Za-z][A-Za-z0-9_]*_test(?:_[A-Za-z0-9_]+)?)\b")
BACKTICK_TOKEN_RE = re.compile(r"`([A-Za-z][A-Za-z0-9_.-]+)`")


def _clean_cell(text: str) -> str:
    val = text.strip()
    if len(val) >= 2 and val.startswith("`") and val.endswith("`"):
        val = val[1:-1].strip()
    return val


def _is_separator_row(cells: list[str]) -> bool:
    if not cells:
        return False
    return all(re.fullmatch(r":?-{2,}:?", c.strip()) is not None for c in cells)


def _split_md_row(line: str) -> list[str]:
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    return [c.strip() for c in stripped.split("|")]


def parse_markdown_tables(text: str) -> list[tuple[list[str], list[dict[str, str]]]]:
    lines = text.splitlines()
    tables: list[tuple[list[str], list[dict[str, str]]]] = []
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if "|" in line and i + 1 < len(lines) and "|" in lines[i + 1]:
            header = _split_md_row(lines[i])
            sep = _split_md_row(lines[i + 1])
            if len(header) >= 2 and len(sep) == len(header) and _is_separator_row(sep):
                rows: list[dict[str, str]] = []
                j = i + 2
                while j < len(lines) and "|" in lines[j] and lines[j].strip():
                    raw_cells = _split_md_row(lines[j])
                    if len(raw_cells) < len(header):
                        raw_cells.extend([""] * (len(header) - len(raw_cells)))
                    row = {
                        header[k].strip(): raw_cells[k].strip()
                        for k in range(len(header))
                    }
                    rows.append(row)
                    j += 1
                tables.append((header, rows))
                i = j
                continue
        i += 1
    return tables


def _find_col(header: list[str], candidates: tuple[str, ...]) -> str | None:
    norm = {h.strip().lower(): h.strip() for h in header}
    for cand in candidates:
        if cand in norm:
            return norm[cand]
    for h_low, h_orig in norm.items():
        for cand in candidates:
            if cand in h_low:
                return h_orig
    return None


def _is_placeholder(val: str, allow_justified_na: bool = False) -> bool:
    cleaned = _clean_cell(val)
    if allow_justified_na and JUSTIFIED_NA_RE.match(cleaned):
        return False
    return PLACEHOLDER_RE.match(cleaned) is not None


def load_bzl_test_names(bzl_paths: list[Path]) -> dict[str, list[str]]:
    registry: dict[str, list[str]] = {}
    for p in bzl_paths:
        if not p.is_file():
            continue
        names = sorted(set(BZL_NAME_RE.findall(p.read_text(encoding="utf-8", errors="replace"))))
        registry[str(p)] = names
    return registry


def _extract_test_targets(cell: str) -> list[str]:
    cleaned = cell.strip()
    if _is_placeholder(cleaned):
        return []
    # Strip parenthetical sequence annotations like "sys_iod_foo_test (foo_seq_c)"
    without_parens = re.sub(r"\([^)]*\)", " ", cleaned)
    found: list[str] = []
    for m in TEST_TOKEN_RE.finditer(without_parens):
        tok = m.group(1)
        if tok not in found:
            found.append(tok)
    if not found:
        # Fallback: backticked identifiers or comma/space-separated tokens that look like targets
        for m in BACKTICK_TOKEN_RE.finditer(without_parens):
            tok = m.group(1)
            if "::" not in tok and not tok.endswith("_seq_c") and tok not in found:
                found.append(tok)
    if not found:
        for part in re.split(r"[,;/\s]+", _clean_cell(without_parens)):
            part = part.strip("` ")
            if (
                part
                and "::" not in part
                and not part.endswith("_seq_c")
                and re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]+", part)
                and not _is_placeholder(part)
            ):
                if part not in found:
                    found.append(part)
    return found


def audit_testplan(plan_path: Path, bzl_paths: list[Path]) -> dict[str, Any]:
    text = plan_path.read_text(encoding="utf-8", errors="replace")
    tables = parse_markdown_tables(text)

    bzl_registry = load_bzl_test_names(bzl_paths)
    known_tests: set[str] = set()
    for names in bzl_registry.values():
        known_tests.update(names)

    vp_rows: list[dict[str, str]] = []
    amb_rows: list[dict[str, str]] = []

    vp_cols: dict[str, str | None] = {}
    amb_cols: dict[str, str | None] = {}

    for header, rows in tables:
        vp_id_col = _find_col(header, ("vp id", "vp_id", "vpid"))
        if vp_id_col:
            vp_cols = {
                "vp_id": vp_id_col,
                "spec_ref": _find_col(header, ("spec ref", "spec_ref", "requirement", "req")),
                "priority": _find_col(header, ("priority", "prio")),
                "category": _find_col(header, ("category", "scenario type", "type")),
                "test": _find_col(header, ("test target / seq", "test target", "test", "sequence")),
                "checker": _find_col(header, ("checker / sva", "checker", "sva", "assertion")),
                "coverpoint": _find_col(header, ("coverpoint", "coverage", "cg")),
                "status": _find_col(header, ("status", "state")),
            }
            for r in rows:
                vp_rows.append(
                    {k: (r.get(col, "") if col else "") for k, col in vp_cols.items()}
                )
            continue

        amb_id_col = _find_col(header, ("amb id", "amb_id", "ambiguity id", "question id"))
        if amb_id_col:
            amb_cols = {
                "amb_id": amb_id_col,
                "spec_ref": _find_col(header, ("spec ref", "spec_ref")),
                "severity": _find_col(header, ("severity", "impact")),
                "status": _find_col(header, ("status", "state")),
            }
            for r in rows:
                amb_rows.append(
                    {k: (r.get(col, "") if col else "") for k, col in amb_cols.items()}
                )

    seen_ids: Counter[str] = Counter()
    priority_counts: Counter[str] = Counter()
    category_counts: Counter[str] = Counter()
    status_counts: Counter[str] = Counter()

    missing_vp_id_rows = 0
    unmapped_tests: list[str] = []
    unmapped_checkers: list[str] = []
    unmapped_coverpoints: list[str] = []
    p0_gaps: list[dict[str, Any]] = []
    referenced_tests: set[str] = set()
    unregistered_tests: list[dict[str, str]] = []
    matched_tests: set[str] = set()

    for idx, row in enumerate(vp_rows, start=1):
        vp_id = _clean_cell(row.get("vp_id", ""))
        if not vp_id or _is_placeholder(vp_id):
            missing_vp_id_rows += 1
            vp_id = f"<row_{idx}>"
        else:
            seen_ids[vp_id] += 1

        prio = _clean_cell(row.get("priority", "")) or "Unspecified"
        cat = _clean_cell(row.get("category", "")) or "Unspecified"
        status = _clean_cell(row.get("status", "")) or "Unspecified"
        priority_counts[prio] += 1
        category_counts[cat] += 1
        status_counts[status] += 1

        test_missing = _is_placeholder(row.get("test", ""))
        checker_missing = _is_placeholder(row.get("checker", ""))
        cov_missing = _is_placeholder(row.get("coverpoint", ""), allow_justified_na=True)

        if test_missing:
            unmapped_tests.append(vp_id)
        if checker_missing:
            unmapped_checkers.append(vp_id)
        if cov_missing:
            unmapped_coverpoints.append(vp_id)

        if prio.upper() == "P0" and (test_missing or checker_missing or cov_missing):
            missing_fields = []
            if test_missing:
                missing_fields.append("test")
            if checker_missing:
                missing_fields.append("checker")
            if cov_missing:
                missing_fields.append("coverpoint")
            p0_gaps.append({"vp_id": vp_id, "status": status, "missing": missing_fields})

        targets = _extract_test_targets(row.get("test", ""))
        for tgt in targets:
            referenced_tests.add(tgt)
            if known_tests:
                if tgt in known_tests:
                    matched_tests.add(tgt)
                else:
                    unregistered_tests.append(
                        {"vp_id": vp_id, "test": tgt, "status": status}
                    )

    duplicate_vp_ids = sorted(k for k, v in seen_ids.items() if v > 1)

    open_ambiguities: list[str] = []
    blocking_open_ambiguities: list[str] = []
    for idx, a in enumerate(amb_rows, start=1):
        aid = _clean_cell(a.get("amb_id", "")) or f"<amb_{idx}>"
        st = _clean_cell(a.get("status", "")).lower()
        sev = _clean_cell(a.get("severity", "")).lower()
        if st not in {"resolved", "closed", "waived"}:
            open_ambiguities.append(aid)
            if "blocking" in sev and "non-blocking" not in sev:
                blocking_open_ambiguities.append(aid)

    return {
        "plan": str(plan_path),
        "summary": {
            "total_vps": len(vp_rows),
            "missing_vp_id_rows": missing_vp_id_rows,
            "duplicate_vp_id_count": len(duplicate_vp_ids),
            "unmapped_test_count": len(unmapped_tests),
            "unmapped_checker_count": len(unmapped_checkers),
            "unmapped_coverpoint_count": len(unmapped_coverpoints),
            "p0_gap_count": len(p0_gaps),
            "total_ambiguities": len(amb_rows),
            "open_ambiguity_count": len(open_ambiguities),
            "blocking_open_ambiguity_count": len(blocking_open_ambiguities),
            "bzl_files_loaded": len(bzl_registry),
            "bzl_registered_test_count": len(known_tests),
            "referenced_test_count": len(referenced_tests),
            "matched_bzl_test_count": len(matched_tests),
            "unregistered_test_count": len(unregistered_tests),
        },
        "by_priority": dict(sorted(priority_counts.items())),
        "by_category": dict(sorted(category_counts.items())),
        "by_status": dict(sorted(status_counts.items())),
        "duplicate_vp_ids": duplicate_vp_ids,
        "unmapped_tests": unmapped_tests[:30],
        "unmapped_checkers": unmapped_checkers[:30],
        "unmapped_coverpoints": unmapped_coverpoints[:30],
        "p0_gaps": p0_gaps[:20],
        "open_ambiguities": open_ambiguities[:20],
        "blocking_open_ambiguities": blocking_open_ambiguities[:20],
        "unregistered_tests": unregistered_tests[:30],
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Audit a Markdown DV testplan for VP traceability and Bazel test registration."
    )
    ap.add_argument("--plan", required=True, help="Path to Markdown testplan file")
    ap.add_argument(
        "--tests-bzl",
        action="append",
        default=[],
        help="Optional Bazel .bzl test registry (repeatable, e.g. iod_top_tests.bzl)",
    )
    ap.add_argument(
        "--strict",
        action="store_true",
        help="Exit non-zero if duplicate VPs, blocking open ambiguities, P0 gaps, or unregistered Implemented/Verified tests exist.",
    )
    args = ap.parse_args(argv)

    plan_path = Path(args.plan)
    if not plan_path.is_file():
        print(json.dumps({"error": f"Testplan file not found: {plan_path}"}), file=sys.stderr)
        return 2

    bzl_paths = [Path(p) for p in args.tests_bzl]
    missing_bzl = [str(p) for p in bzl_paths if not p.is_file()]
    if missing_bzl:
        print(json.dumps({"error": f"Bazel test file(s) not found: {missing_bzl}"}), file=sys.stderr)
        return 2

    report = audit_testplan(plan_path, bzl_paths)
    print(json.dumps(report, indent=2, ensure_ascii=False))

    if args.strict:
        s = report["summary"]
        bad_unreg = [
            u for u in report["unregistered_tests"]
            if u.get("status", "").lower() in {"implemented", "verified"}
        ]
        if (
            s["duplicate_vp_id_count"] > 0
            or s["missing_vp_id_rows"] > 0
            or s["blocking_open_ambiguity_count"] > 0
            or s["p0_gap_count"] > 0
            or len(bad_unreg) > 0
        ):
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
