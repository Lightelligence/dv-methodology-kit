#!/usr/bin/env python3
"""Read-only helper to extract an unbiased testpoint brief from Markdown, CSV, or Excel.

Supports both:
- Standard `dv-spec-to-testplan` testplan.md tables (`VP ID`, `Verification Objective`,
  `Test Target / Seq`, `Checker / SVA`, `Coverpoint`, `Priority`, `Method`, `Category`)
- Legacy Chinese testpoint mirrors / workbooks (`name`, `detail`, `testcase反标`,
  `Milestone`, `随机度`, `wave_review`, `波形实证链接`, `补充信息`)

Anti-spoiler blind mode (default):
Intentionally strips post-hoc review spoiler fields (`notes`, `wave_review`,
`review_ref`, `status`) so an independent `wave-inspector` agent cannot be biased
by prior verification notes or review verdicts. Pass `--include-notes` and/or
`--include-review-history` only when explicitly auditing history.

Pure Python 3 standard library for `.md` and `.csv`; `.xlsx`/`.xlsm` uses optional
`openpyxl`. Never modifies files.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
import re
import sys
from typing import Any

SPOILER_REVIEW_KEYS = ("wave_review", "review_ref", "status")


def _unescape_md_cell(text: str) -> str:
    text = text.strip()
    if text in ("-", "—", "N/A", "n/a"):
        return ""
    return text.replace("<br>", "\n").replace("<br/>", "\n").replace("\\|", "|").strip()


def _split_md_row(line: str) -> list[str]:
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    cells: list[str] = []
    buf: list[str] = []
    escaped = False
    for ch in stripped:
        if escaped:
            buf.append(ch)
            escaped = False
        elif ch == "\\":
            escaped = True
            buf.append(ch)
        elif ch == "|":
            cells.append("".join(buf).strip())
            buf = []
        else:
            buf.append(ch)
    cells.append("".join(buf).strip())
    return cells


def _clean_testcase_tokens(raw: str) -> list[str]:
    tokens: list[str] = []
    normalized = raw.replace("<br>", "\n").replace("<br/>", "\n")
    for part in re.split(r"[\n,;]+", normalized):
        token = part.strip().strip("`").strip()
        if not token or token in ("-", "—", "TBD", "N/A"):
            continue
        # Strip inline annotations like "test_foo (P0)" while keeping main identifier
        tok_head = token.split()[0].strip("`")
        if tok_head and tok_head not in tokens:
            tokens.append(tok_head)
    return tokens


def _header_lookup(headers: list[str]) -> dict[str, int]:
    return {h.strip().lower(): idx for idx, h in enumerate(headers) if h is not None and str(h).strip()}


def _detect_schema(hmap: dict[str, int]) -> str | None:
    if "vp id" in hmap and ("verification objective" in hmap or "test target / seq" in hmap):
        return "testplan_vp"
    if "name" in hmap and "detail" in hmap:
        return "legacy_cn"
    return None


def _row_to_record(
    schema: str,
    hmap: dict[str, int],
    values: list[str],
    *,
    row_num: int,
    fallback_category: str,
) -> dict[str, Any] | None:
    def get(*keys: str) -> str:
        for k in keys:
            idx = hmap.get(k.lower())
            if idx is not None and idx < len(values):
                v = values[idx]
                if v:
                    return v
        return ""

    if schema == "testplan_vp":
        vp_id = get("VP ID").strip("`")
        detail = get("Verification Objective", "Objective", "Description")
        if not vp_id and not detail:
            return None
        return {
            "schema": "testplan_vp",
            "row": row_num,
            "vp_id": vp_id,
            "category": get("Category") or fallback_category,
            "name": vp_id or detail[:60],
            "detail": detail,
            "spec_ref": get("Spec Ref"),
            "priority": get("Priority"),
            "method": get("Method"),
            "milestone": get("Milestone", "Priority"),
            "randomness": get("Randomness", "随机度"),
            "testcases": _clean_testcase_tokens(get("Test Target / Seq", "Test Target", "Testcase")),
            "checker": get("Checker / SVA", "Checker"),
            "coverpoint": get("Coverpoint", "Coverage"),
            "status": get("Status").strip("`"),
            "wave_review": get("Wave Review", "wave_review").strip("`"),
            "review_ref": get("Review Ref", "波形实证链接", "review_ref"),
            "notes": get("Notes", "补充信息"),
        }

    # legacy_cn schema
    name = get("name")
    detail = get("detail")
    if not name and not detail:
        return None
    row_str = get("行号")
    parsed_row = int(row_str) if row_str.isdigit() else row_num
    return {
        "schema": "legacy_cn",
        "row": parsed_row,
        "vp_id": get("VP ID").strip("`"),
        "category": fallback_category or get("Category"),
        "name": name,
        "detail": detail,
        "spec_ref": get("Spec Ref"),
        "priority": get("Priority"),
        "method": get("Method"),
        "milestone": get("Milestone"),
        "randomness": get("随机度"),
        "testcases": _clean_testcase_tokens(get("testcase反标", "Test Target / Seq", "Testcase")),
        "checker": get("Checker / SVA", "Checker"),
        "coverpoint": get("Coverpoint"),
        "status": get("status").strip("`"),
        "wave_review": get("wave_review").strip("`"),
        "review_ref": get("波形实证链接", "review_ref"),
        "notes": get("补充信息", "Notes"),
    }


def load_testpoints_from_xlsx(workbook_path: Path, sheet_name: str | None = None) -> list[dict[str, Any]]:
    import openpyxl

    wb = openpyxl.load_workbook(workbook_path, data_only=True, read_only=True)
    try:
        target_ws = None
        detected_schema = None
        candidate_sheets = [sheet_name] if sheet_name else list(wb.sheetnames)
        for sname in candidate_sheets:
            if sname not in wb.sheetnames:
                raise ValueError(f"Sheet '{sname}' not found in {workbook_path} (available: {wb.sheetnames})")
            ws = wb[sname]
            first_row = next(ws.iter_rows(min_row=1, max_row=1, values_only=True), None)
            if not first_row:
                continue
            headers = [str(h).strip() if h is not None else "" for h in first_row]
            schema = _detect_schema(_header_lookup(headers))
            if schema:
                target_ws = ws
                detected_schema = schema
                break
        if target_ws is None or detected_schema is None:
            raise ValueError(
                f"No supported testpoint sheet found in {workbook_path}. "
                f"Available sheets: {wb.sheetnames}. Pass --sheet explicitly if needed."
            )
        rows = list(target_ws.iter_rows(values_only=True))
    finally:
        wb.close()

    if not rows:
        return []

    headers = [str(h).strip() if h is not None else "" for h in rows[0]]
    hmap = _header_lookup(headers)
    category = ""
    records: list[dict[str, Any]] = []
    for row_num, raw_row in enumerate(rows[1:], start=2):
        values = [str(v).strip() if v is not None else "" for v in raw_row]
        if detected_schema == "legacy_cn":
            n_idx, d_idx = hmap.get("name", -1), hmap.get("detail", -1)
            n_val = values[n_idx] if 0 <= n_idx < len(values) else ""
            d_val = values[d_idx] if 0 <= d_idx < len(values) else ""
            if n_val and not d_val:
                category = n_val
                continue
        rec = _row_to_record(detected_schema, hmap, values, row_num=row_num, fallback_category=category)
        if rec:
            records.append(rec)
    return records


def load_testpoints_from_csv(csv_path: Path) -> list[dict[str, Any]]:
    with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = list(csv.reader(fh))
    if not reader:
        return []
    headers = [h.strip() for h in reader[0]]
    hmap = _header_lookup(headers)
    schema = _detect_schema(hmap)
    if not schema:
        raise ValueError(f"Unsupported CSV headers in {csv_path}: {headers}")
    records: list[dict[str, Any]] = []
    for row_num, row in enumerate(reader[1:], start=2):
        values = [v.strip() for v in row]
        rec = _row_to_record(schema, hmap, values, row_num=row_num, fallback_category="")
        if rec:
            records.append(rec)
    return records


def load_testpoints_from_markdown(md_path: Path) -> list[dict[str, Any]]:
    lines = md_path.read_text(encoding="utf-8").splitlines()
    category = ""
    headers: list[str] | None = None
    hmap: dict[str, int] = {}
    schema: str | None = None
    in_table = False
    records: list[dict[str, Any]] = []

    for lineno, line in enumerate(lines, 1):
        stripped = line.strip()
        if stripped.startswith("## "):
            heading = stripped[3:].strip()
            if heading.lower().startswith("testcase"):
                break
            category = re.sub(r"\s*\(\d+\)\s*$", "", heading).strip()
            headers = None
            schema = None
            in_table = False
            continue
        if not stripped.startswith("|"):
            headers = None
            schema = None
            in_table = False
            continue

        cells = _split_md_row(stripped)
        if headers is None:
            headers = [c.strip() for c in cells]
            hmap = _header_lookup(headers)
            schema = _detect_schema(hmap)
            in_table = False
            continue
        if not in_table and all(re.fullmatch(r":?-{3,}:?", c.replace(" ", "")) for c in cells if c.strip()):
            in_table = True
            continue
        if not in_table or not schema:
            continue

        values = [_unescape_md_cell(c) for c in cells]
        rec = _row_to_record(schema, hmap, values, row_num=lineno, fallback_category=category)
        if rec:
            records.append(rec)
    return records


def load_testpoints(source_path: Path, *, sheet_name: str | None = None) -> list[dict[str, Any]]:
    if not source_path.is_file():
        raise FileNotFoundError(str(source_path))
    suffix = source_path.suffix.lower()
    if suffix == ".md":
        return load_testpoints_from_markdown(source_path)
    if suffix == ".csv":
        return load_testpoints_from_csv(source_path)
    if suffix in (".xlsx", ".xlsm"):
        return load_testpoints_from_xlsx(source_path, sheet_name=sheet_name)
    raise ValueError(f"Unsupported testpoint source format: {source_path.suffix}")


def match_records(
    records: list[dict[str, Any]],
    *,
    case: str | None,
    name: str | None,
    vp_id: str | None,
) -> list[dict[str, Any]]:
    matched: list[dict[str, Any]] = []
    for rec in records:
        if vp_id:
            if rec.get("vp_id", "").lower() == vp_id.lower():
                matched.append(rec)
                continue
        if case:
            case_l = case.lower()
            if any(case_l == tc.lower() or tc.lower().endswith(f"::{case_l}") for tc in rec["testcases"]):
                matched.append(rec)
                continue
        if name:
            if name.lower() in rec["name"].lower() or name.lower() in rec.get("vp_id", "").lower():
                matched.append(rec)
                continue
    return matched


def sanitize_record(
    rec: dict[str, Any],
    *,
    include_notes: bool,
    include_review_history: bool,
) -> dict[str, Any]:
    item = dict(rec)
    if not include_notes:
        item.pop("notes", None)
    if not include_review_history:
        for key in SPOILER_REVIEW_KEYS:
            item.pop(key, None)
    return item


def format_markdown(
    records: list[dict[str, Any]],
    *,
    include_notes: bool,
    include_review_history: bool,
) -> str:
    blocks = []
    for raw in records:
        rec = sanitize_record(
            raw, include_notes=include_notes, include_review_history=include_review_history
        )
        row_info = f"（第 {rec['row']} 行）" if rec.get("row") else ""
        lines = [
            f"### 测试点：{rec['name']}",
            f"- **分组**：{rec['category'] or '未分组'}{row_info}",
        ]
        if rec.get("spec_ref"):
            lines.append(f"- **Spec Ref / Method / Priority**：{rec['spec_ref']} / {rec.get('method') or '-'} / {rec.get('priority') or '-'}")
        else:
            lines.append(f"- **Milestone / 随机度**：{rec.get('milestone') or '-'} / {rec.get('randomness') or '-'}")
        lines.append(f"- **关联 Testcase / Seq**：{', '.join(rec['testcases']) if rec['testcases'] else '无'}")
        lines.append(f"- **测试意图（Objective / detail）**：{rec['detail']}")
        if rec.get("checker"):
            lines.append(f"- **预期 Checker / SVA**：{rec['checker']}")
        if rec.get("coverpoint"):
            lines.append(f"- **预期 Coverpoint**：{rec['coverpoint']}")
        if include_review_history:
            if rec.get("status"):
                lines.append(f"- **历史状态**：{rec['status']}")
            if rec.get("wave_review"):
                lines.append(f"- **历史波形裁决**：{rec['wave_review']}")
            if rec.get("review_ref"):
                lines.append(f"- **历史实证链接**：{rec['review_ref']}")
        if include_notes and rec.get("notes"):
            lines.append(f"- **补充信息**：{rec['notes']}")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Extract unbiased testpoint intent from Markdown (.md), CSV (.csv), or Excel (.xlsx)."
    )
    parser.add_argument(
        "--source",
        "--workbook",
        "--mirror",
        dest="source",
        type=Path,
        required=True,
        help="Path to testplan Markdown (.md), CSV (.csv), or Excel workbook (.xlsx).",
    )
    parser.add_argument("--sheet", default=None, help="Optional Excel sheet name (auto-detected if omitted).")
    parser.add_argument("--case", help="Testcase / sequence name to match.")
    parser.add_argument("--vp-id", help="Exact VP ID (e.g. VP-001) to match.")
    parser.add_argument("--name", help="Substring to match in testpoint 'name' or 'VP ID'.")
    parser.add_argument(
        "--include-notes",
        action="store_true",
        help="Include '补充信息' / 'Notes' (omitted by default in blind mode).",
    )
    parser.add_argument(
        "--include-review-history",
        action="store_true",
        help="Include prior 'wave_review', 'review_ref', and 'status' (omitted by default in blind mode).",
    )
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON instead of Markdown.")
    args = parser.parse_args(argv)

    if not args.case and not args.name and not args.vp_id:
        parser.error("Provide at least one of --case, --vp-id, or --name")

    try:
        records = load_testpoints(args.source, sheet_name=args.sheet)
    except FileNotFoundError:
        sys.stderr.write(f"TESTPOINT_SOURCE_NOT_FOUND: {args.source}\n")
        return 2
    except ValueError as exc:
        sys.stderr.write(f"TESTPOINT_SCHEMA_ERROR: {exc}\n")
        return 2

    matched = match_records(records, case=args.case, name=args.name, vp_id=args.vp_id)
    if not matched:
        sys.stderr.write("NO_MATCHING_TESTPOINT\n")
        return 1

    if args.as_json:
        output = [
            sanitize_record(
                rec,
                include_notes=args.include_notes,
                include_review_history=args.include_review_history,
            )
            for rec in matched
        ]
        print(json.dumps(output, ensure_ascii=False, indent=2))
    else:
        print(
            format_markdown(
                matched,
                include_notes=args.include_notes,
                include_review_history=args.include_review_history,
            )
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
