"""Read-only helper to extract an unbiased testpoint brief from Excel or a Markdown mirror.

By default, this script intentionally omits the '补充信息' column so post-hoc
verification notes are not leaked to an independent wave-inspector agent.
When reading a '.md' mirror (e.g. on intranet ETX), only Python stdlib is used.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys

DEFAULT_WORKBOOK = Path.cwd() / "docs" / "ucie" / "ucie_core_testpoints.xlsx"
TP_SHEET = "UCIe核心测试点"


def _unescape_md_cell(text: str) -> str:
    text = text.strip()
    if text in ("-", "—"):
        return ""
    text = text.replace("<br>", "\n").replace("\\|", "|")
    # Strip surrounding backticks on single-token cells if present.
    return text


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
    for line in raw.replace("<br>", "\n").splitlines():
        token = line.strip().strip("`").strip()
        if token and token not in ("-", "—"):
            tokens.append(token)
    return tokens


def load_testpoints_from_xlsx(workbook_path: Path) -> list[dict]:
    import openpyxl

    wb = openpyxl.load_workbook(workbook_path, data_only=True, read_only=True)
    try:
        if TP_SHEET not in wb.sheetnames:
            raise ValueError(f"Missing expected sheet '{TP_SHEET}' in {workbook_path}")
        ws = wb[TP_SHEET]
        rows = list(ws.iter_rows(values_only=True))
    finally:
        wb.close()

    if not rows:
        return []

    headers = [str(h).strip() if h is not None else "" for h in rows[0]]
    col = {name: idx for idx, name in enumerate(headers)}

    def cell(row: tuple, key: str) -> str:
        idx = col.get(key)
        if idx is None or idx >= len(row) or row[idx] is None:
            return ""
        return str(row[idx]).strip()

    category = ""
    records: list[dict] = []
    for row_num, row in enumerate(rows[1:], start=2):
        name = cell(row, "name")
        detail = cell(row, "detail")
        if not name and not detail:
            continue
        if name and not detail:
            category = name
            continue
        records.append({
            "row": row_num,
            "category": category,
            "name": name,
            "detail": detail,
            "milestone": cell(row, "Milestone"),
            "randomness": cell(row, "随机度"),
            "testcases": _clean_testcase_tokens(cell(row, "testcase反标")),
            "status": cell(row, "status"),
            "wave_review": cell(row, "wave_review"),
            "review_ref": cell(row, "review_ref"),
            "notes": cell(row, "补充信息"),
        })
    return records


def load_testpoints_from_markdown(md_path: Path) -> list[dict]:
    lines = md_path.read_text(encoding="utf-8").splitlines()
    category = ""
    headers: list[str] | None = None
    in_table = False
    records: list[dict] = []

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("## "):
            heading = stripped[3:].strip()
            # Stop before Testcase summary section if present.
            if heading.lower().startswith("testcase"):
                break
            category = re.sub(r"\s*\(\d+\)\s*$", "", heading).strip()
            headers = None
            in_table = False
            continue
        if not stripped.startswith("|"):
            headers = None
            in_table = False
            continue
        cells = _split_md_row(stripped)
        if headers is None:
            headers = [c.strip() for c in cells]
            in_table = False
            continue
        if not in_table and all(re.fullmatch(r":?-{3,}:?", c.replace(" ", "")) for c in cells):
            in_table = True
            continue
        if not in_table:
            continue

        col = {name: idx for idx, name in enumerate(headers)}

        def cell(key: str) -> str:
            idx = col.get(key)
            if idx is None or idx >= len(cells):
                return ""
            return _unescape_md_cell(cells[idx])

        name = cell("name")
        detail = cell("detail")
        if not name and not detail:
            continue
        row_str = cell("行号")
        row_num = int(row_str) if row_str.isdigit() else 0
        records.append({
            "row": row_num,
            "category": category,
            "name": name,
            "detail": detail,
            "milestone": cell("Milestone"),
            "randomness": cell("随机度"),
            "testcases": _clean_testcase_tokens(cell("testcase反标")),
            "status": cell("status").strip("`"),
            "wave_review": cell("wave_review").strip("`"),
            "review_ref": cell("波形实证链接"),
            "notes": cell("补充信息"),
        })
    return records


def load_testpoints(source_path: Path) -> list[dict]:
    if not source_path.is_file():
        raise FileNotFoundError(str(source_path))
    suffix = source_path.suffix.lower()
    if suffix == ".md":
        return load_testpoints_from_markdown(source_path)
    if suffix in (".xlsx", ".xlsm"):
        return load_testpoints_from_xlsx(source_path)
    raise ValueError(f"Unsupported testpoint source format: {source_path.suffix}")


def match_records(records: list[dict], *, case: str | None, name: str | None) -> list[dict]:
    matched = []
    for rec in records:
        if case:
            if case in rec["testcases"] or any(case.lower() == tc.lower() for tc in rec["testcases"]):
                matched.append(rec)
                continue
        if name:
            if name.lower() in rec["name"].lower():
                matched.append(rec)
                continue
    return matched


def format_markdown(records: list[dict], *, include_notes: bool) -> str:
    blocks = []
    for rec in records:
        row_info = f"（第 {rec['row']} 行）" if rec.get("row") else ""
        lines = [
            f"### 测试点：{rec['name']}",
            f"- **分组**：{rec['category'] or '未分组'}{row_info}",
            f"- **Milestone / 随机度**：{rec['milestone'] or '-'} / {rec['randomness'] or '-'}",
            f"- **反标 Testcase**：{', '.join(rec['testcases']) if rec['testcases'] else '无'}",
            f"- **测试意图（detail）**：{rec['detail']}",
        ]
        if include_notes and rec["notes"]:
            lines.append(f"- **补充信息**：{rec['notes']}")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Extract unbiased testpoint intent from an Excel workbook (.xlsx) or exported Markdown mirror (.md).")
    parser.add_argument(
        "--source",
        "--workbook",
        "--mirror",
        dest="source",
        type=Path,
        default=DEFAULT_WORKBOOK,
        help="Path to testpoints Excel (.xlsx) or exported Markdown mirror (.md).",
    )
    parser.add_argument("--case", help="Exact testcase name to match in 'testcase反标'.")
    parser.add_argument("--name", help="Substring to match in testpoint 'name'.")
    parser.add_argument(
        "--include-notes",
        action="store_true",
        help="Include '补充信息' (omitted by default to avoid leaking hints).",
    )
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON instead of Markdown.")
    args = parser.parse_args(argv)

    if not args.case and not args.name:
        parser.error("Provide at least one of --case or --name")

    try:
        records = load_testpoints(args.source)
    except FileNotFoundError:
        sys.stderr.write(f"TESTPOINT_SOURCE_NOT_FOUND: {args.source}\n")
        return 2

    matched = match_records(records, case=args.case, name=args.name)
    if not matched:
        sys.stderr.write("NO_MATCHING_TESTPOINT\n")
        return 1

    if args.as_json:
        output = []
        for rec in matched:
            item = dict(rec)
            if not args.include_notes:
                item.pop("notes", None)
            output.append(item)
        print(json.dumps(output, ensure_ascii=False, indent=2))
    else:
        print(format_markdown(matched, include_notes=args.include_notes))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
