"""Batch check: many claims against one document, validated item by item.

Claims are sent in small groups (5 when the whole document fits, 3 for a large document). Every result is
validated on its own: a "yes" needs a quote found verbatim in the document. Only the items that fail are
asked again (once); an item that still fails is shown as an error, never as a made-up answer.
"""
from __future__ import annotations

import csv
import io
import logging
import re
import time
from typing import Any, Callable

from . import prompts
from .documents import Context, DocumentIndex
from .engine import _clean_str, extract_json
from .errors import AppError, MESSAGES, err
from .settings import Settings

log = logging.getLogger("nutrichek")

MAX_CLAIMS = 500   # safety ceiling, not a working limit: the old limit of 30 is gone
MAX_CLAIM_CHARS = 500
GROUP_FULL = 5
GROUP_PARTIAL = 3
BATCH_MAX_TOKENS = 6000
FATAL = {"no_key", "invalid_key", "model_not_found", "network"}  # no point in continuing

VERDICT_LABELS = {
    "yes": "Да",
    "no": "Нет",
    "unclear": "Нужно уточнить",
    "error": "Ошибка",
    "skipped": "Не проверено",
}

_sleep = time.sleep  # replaced in tests

ChatFn = Callable[..., str]


# ----------------------------------------------------------------- input
def parse_claims(text: str) -> list[str]:
    """One claim per line. Bullets and numbering ("1.", "2)", "-") are removed; "1.5 мг" is kept."""
    claims: list[str] = []
    for number, line in enumerate((text or "").splitlines(), 1):
        line = re.sub(r"^\s*(?:[-•*–]|\d+[.)])\s+", "", line)
        line = " ".join(line.split())
        if line:
            if len(line) > MAX_CLAIM_CHARS:
                raise err("batch_too_long", f"Строка {number}: {len(line)} символов. "
                          f"Сократите до {MAX_CLAIM_CHARS} или разбейте на несколько строк.")
            claims.append(line)
    return claims


# ------------------------------------------------------------ validation
def _parse_results(raw: str, ids: list[int], index: DocumentIndex, explain: bool):
    """Return ({id: clean}, {id: reason}) for the given ids."""
    try:
        obj = extract_json(raw)
    except ValueError:
        return {}, {i: "the reply was not a valid JSON object" for i in ids}
    results = obj.get("results")
    if not isinstance(results, list):
        return {}, {i: 'the JSON has no "results" array' for i in ids}

    by_id: dict[int, dict[str, Any]] = {}
    for r in results:
        if isinstance(r, dict):
            try:
                by_id[int(r.get("id"))] = r
            except (TypeError, ValueError):
                continue

    good: dict[int, dict[str, Any]] = {}
    reasons: dict[int, str] = {}
    for i in ids:
        r = by_id.get(i)
        if r is None:
            reasons[i] = "there is no result for this id"
            continue
        verdict = r.get("verdict")
        verdict = verdict.strip().lower() if isinstance(verdict, str) else None
        explanation = _clean_str(r.get("explanation"))
        explanation = explanation[:300] if explanation else None
        if verdict == "yes":
            quote = _clean_str(r.get("quote"))
            if not quote:
                reasons[i] = 'verdict "yes" requires an exact quote'
                continue
            label = index.verify_quote(quote)
            if label is None:
                reasons[i] = "the quote was not found verbatim in the document"
                continue
            good[i] = {
                "verdict": "yes",
                "quote": quote.strip(' "«»“”'),
                "source_location": label,  # the real chunk label, not the model's claim
                "document_id": index.doc_for_quote(quote),
                "explanation": explanation if explain else None,
            }
        elif verdict == "no":
            good[i] = {"verdict": "no", "quote": None, "source_location": None,
                       "explanation": explanation if explain else None}
        elif verdict == "unclear":
            good[i] = {"verdict": "unclear", "quote": None, "source_location": None, "explanation": explanation}
        else:
            reasons[i] = 'verdict must be "yes", "no" or "unclear"'
    return good, reasons


def _check_group(group: list[tuple[int, str]], context: Context, index: DocumentIndex, explain: bool, chat: ChatFn):
    ids = [n for n, _ in group]
    messages = [
        {"role": "system", "content": prompts.batch_system_prompt(explain)},
        {"role": "user", "content": prompts.batch_user_message(group, context.text, context.partial)},
    ]
    raw = chat(messages, max_tokens=BATCH_MAX_TOKENS)
    good, reasons = _parse_results(raw, ids, index, explain)
    bad = [i for i in ids if i not in good]
    if bad:
        log.info("Batch group: %d of %d results rejected; retrying those once", len(bad), len(ids))
        detail = "; ".join(f"id {i}: {reasons[i]}" for i in bad)
        retry = messages + [
            {"role": "assistant", "content": raw[:6000]},
            {"role": "user", "content": prompts.batch_repair_message(detail)},
        ]
        raw2 = chat(retry, max_tokens=BATCH_MAX_TOKENS)
        good2, reasons2 = _parse_results(raw2, bad, index, explain)
        good.update(good2)
        for i in bad:
            if i in good2:
                reasons.pop(i, None)
            else:
                reasons[i] = reasons2[i]
    return good, reasons


def _error_item(n: int, claim: str, message: str) -> dict[str, Any]:
    return {"n": n, "claim": claim, "verdict": "error", "quote": None, "source_location": None,
            "explanation": None, "error": message, "partial": False}


def _make_item(n: int, claim: str, clean: dict[str, Any] | None, reason: str, partial: bool) -> dict[str, Any]:
    if clean:
        return {"n": n, "claim": claim, **clean, "error": None, "partial": partial}
    message = MESSAGES["quote_unverified"] if "quote" in reason else MESSAGES["bad_json"]
    return _error_item(n, claim, message)


def _group_with_fallback(group, index: DocumentIndex, settings: Settings, explain: bool, chat: ChatFn):
    full_limit = int(settings.get("context_chars"))
    retrieval_limit = int(settings.get("retrieval_chars"))
    query = " ".join(claim for _, claim in group)
    force, waited = False, False
    for _ in range(3):
        context = index.build_context(query, full_limit, retrieval_limit, force)
        try:
            good, reasons = _check_group(group, context, index, explain, chat)
            return context, good, reasons
        except AppError as exc:
            if exc.code == "context_too_large" and not force:
                force = True
                retrieval_limit = max(8_000, min(retrieval_limit, full_limit) // 2)
                continue
            if exc.code == "rate_limit" and not waited:
                waited = True
                _sleep(8)
                continue
            raise
    raise err("context_too_large")


# ----------------------------------------------------------------- runner
def answer_many(
    claims: list[str],
    index: DocumentIndex,
    settings: Settings,
    chat: ChatFn,
    on_items: Callable[[list[tuple[int, dict[str, Any]]]], None] | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> list[dict[str, Any] | None]:
    """Check all claims. Returns one item per claim (None for claims never reached).

    A fatal error (bad key, no network, unknown model) is raised to the caller; items finished before it
    were already reported through on_items.
    """
    explain = bool(settings.get("explain"))
    size = GROUP_FULL if index.total_chars <= int(settings.get("context_chars")) else GROUP_PARTIAL
    items: list[dict[str, Any] | None] = [None] * len(claims)
    for start in range(0, len(claims), size):
        if cancelled and cancelled():
            break
        group = [(k + 1, claims[k]) for k in range(start, min(len(claims), start + size))]
        try:
            context, good, reasons = _group_with_fallback(group, index, settings, explain, chat)
        except AppError as exc:
            if exc.code in FATAL:
                raise
            for n, claim in group:
                items[n - 1] = _error_item(n, claim, exc.message)
        else:
            for n, claim in group:
                items[n - 1] = _make_item(n, claim, good.get(n), reasons.get(n, ""), context.partial)
        if on_items:
            on_items([(n - 1, items[n - 1]) for n, _ in group])  # type: ignore[misc]
    return items


def summarize(items: list[dict[str, Any]]) -> dict[str, int]:
    counts = {"total": len(items), "yes": 0, "no": 0, "unclear": 0, "error": 0, "skipped": 0}
    for it in items:
        key = it.get("verdict")
        if key in counts:
            counts[key] += 1
    return counts


# ------------------------------------------------------------------- CSV
def _cell(value: Any) -> str:
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text  # no spreadsheet formulas


def items_to_csv(items: list[dict[str, Any]]) -> str:
    """Semicolon-separated: opens correctly in Russian Excel (save with a UTF-8 BOM)."""
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    writer.writerow(["№", "Утверждение", "Результат", "Цитата", "Место в документе", "Пояснение"])
    for it in items:
        writer.writerow([
            it.get("n", ""),
            _cell(it.get("claim")),
            VERDICT_LABELS.get(it.get("verdict"), ""),
            _cell(it.get("quote")),
            _cell(it.get("source_location")),
            _cell(it.get("explanation") or it.get("error")),
        ])
    return buf.getvalue()


# ------------------------------------------------------------------ Word
def items_to_docx(items: list[dict[str, Any]], document_name: str | None = None) -> bytes:
    """The result table as a Word document (landscape, one row per claim)."""
    from docx import Document
    from docx.enum.section import WD_ORIENT
    from docx.shared import Cm, Pt

    doc = Document()
    section = doc.sections[0]
    section.orientation = WD_ORIENT.LANDSCAPE
    section.page_width, section.page_height = section.page_height, section.page_width
    for side in ("left_margin", "right_margin", "top_margin", "bottom_margin"):
        setattr(section, side, Cm(1.8))

    doc.add_heading("Проверка утверждений", level=1)
    counts = summarize(items)
    line = f"Всего: {counts['total']} · Да: {counts['yes']} · Нет: {counts['no']} · Уточнить: {counts['unclear']}"
    if counts["error"]:
        line += f" · Ошибок: {counts['error']}"
    if counts["skipped"]:
        line += f" · Не проверено: {counts['skipped']}"
    if document_name:
        line = f"Документ: {document_name}\n{line}"
    doc.add_paragraph(line)

    headers = ["№", "Утверждение", "Результат", "Цитата и место в документе", "Пояснение"]
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    for cell, text in zip(table.rows[0].cells, headers):
        cell.text = ""
        run = cell.paragraphs[0].add_run(text)
        run.bold = True
    for it in items:
        quote = it.get("quote") or ""
        place = it.get("source_location") or ""
        cite = f"«{quote}»" + (f" ({place})" if place else "") if quote else ""
        values = [
            str(it.get("n", "")),
            str(it.get("claim") or ""),
            VERDICT_LABELS.get(it.get("verdict"), ""),
            cite,
            str(it.get("explanation") or it.get("error") or ""),
        ]
        cells = table.add_row().cells
        for cell, text in zip(cells, values):
            cell.text = text
    widths = [Cm(1.1), Cm(7.0), Cm(2.8), Cm(9.0), Cm(6.0)]
    for row in table.rows:
        for cell, w in zip(row.cells, widths):
            cell.width = w
            for p in cell.paragraphs:
                for r in p.runs:
                    r.font.size = Pt(10)

    import io as _io

    buf = _io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
