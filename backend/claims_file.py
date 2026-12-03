"""Read a list of claims from a file: .txt, .csv, .docx or .xlsx. Returns text, one claim per line."""
from __future__ import annotations

import csv
import io
import re

from .documents import _decode_text
from .errors import err

MAX_BYTES = 10 * 1024 * 1024
HEADERS = {"утверждение", "утверждения", "claim", "claims", "statement", "statements", "текст"}


def _pick(rows: list[list[str]]) -> list[str]:
    """One claim per row: the column titled «Утверждение», else the longest non-numeric cell."""
    col = None
    start = 0
    if rows:
        for i, cell in enumerate(rows[0]):
            if cell.strip().casefold() in HEADERS:
                col, start = i, 1
                break
    out: list[str] = []
    for row in rows[start:]:
        cells = [c.strip() for c in row if c and c.strip()]
        if col is not None:
            text = row[col].strip() if col < len(row) and row[col] else ""
        else:
            texts = [c for c in cells if not re.fullmatch(r"[\d\s.,;:()№#-]+", c)]
            text = max(texts, key=len) if texts else ""
        if text:
            out.append(text)
    return out


def _csv_rows(data: bytes) -> list[list[str]]:
    text = _decode_text(data)
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=";,\t")
    except csv.Error:
        dialect = csv.excel
        dialect.delimiter = ";" if text.count(";") > text.count(",") else ","
    return [list(r) for r in csv.reader(io.StringIO(text), dialect)]


def _xlsx_rows(data: bytes) -> list[list[str]]:
    try:
        from openpyxl import load_workbook
    except ImportError as exc:  # pragma: no cover
        raise err("claims_file_unsupported") from exc
    try:
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:
        raise err("parse_failed") from exc
    rows: list[list[str]] = []
    sheet = wb.worksheets[0] if wb.worksheets else None
    if sheet is not None:
        for row in sheet.iter_rows(values_only=True):
            rows.append(["" if v is None else str(v) for v in row])
    wb.close()
    return rows


def _docx_lines(data: bytes) -> list[str]:
    try:
        from docx import Document
    except ImportError as exc:  # pragma: no cover
        raise err("claims_file_unsupported") from exc
    try:
        doc = Document(io.BytesIO(data))
    except Exception as exc:
        raise err("parse_failed") from exc
    lines = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
    for table in doc.tables:
        rows = [[c.text for c in row.cells] for row in table.rows]
        lines += _pick(rows)
    return lines


def read_claims_file(name: str, data: bytes) -> str:
    lower = (name or "").lower()
    if not lower.endswith((".txt", ".csv", ".docx", ".xlsx")):
        raise err("claims_file_unsupported")
    if not data:
        raise err("empty_file")
    if len(data) > MAX_BYTES:
        raise err("parse_failed", "Файл слишком большой (больше 10 МБ).")
    if lower.endswith(".txt"):
        lines = [ln for ln in _decode_text(data).replace("\r\n", "\n").split("\n")]
    elif lower.endswith(".csv"):
        lines = _pick(_csv_rows(data))
    elif lower.endswith(".xlsx"):
        lines = _pick(_xlsx_rows(data))
    else:
        lines = _docx_lines(data)
    lines = [" ".join(ln.split()) for ln in lines if ln and ln.strip()]
    if not lines:
        raise err("claims_file_empty")
    return "\n".join(lines)
