"""Answer pipeline: retrieval -> model -> strict contract validation -> one repair retry."""
from __future__ import annotations

import json
import logging
import re
from typing import Any, Callable

from . import prompts
from .documents import DocumentIndex
from .errors import AppError, err
from .settings import Settings

log = logging.getLogger("nutrichek")

ChatFn = Callable[[list[dict[str, str]]], str]


def extract_json(raw: str) -> dict[str, Any]:
    raw = re.sub(r"<think>.*?</think>", "", raw or "", flags=re.S).strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", raw, re.S)
    if fence:
        raw = fence.group(1).strip()
    start = raw.find("{")
    if start < 0:
        raise ValueError("no JSON object")
    obj, _ = json.JSONDecoder().raw_decode(raw[start:])
    if not isinstance(obj, dict):
        raise ValueError("not an object")
    return obj


def _clean_str(value: Any) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def validate(obj: dict[str, Any], index: DocumentIndex, forced: bool, explain: bool) -> tuple[dict[str, Any] | None, str]:
    """Return (clean_result, '') or (None, reason). Enforces the answer contract."""
    status = str(obj.get("status", "")).strip().lower()
    verdict = obj.get("verdict")
    verdict = verdict.strip().lower() if isinstance(verdict, str) else None

    if status == "clarify":
        if forced:
            return None, 'the user already clarified; status must be "answer"'
        options: list[str] = []
        for item in obj.get("clarification_options") or []:
            text = _clean_str(item)
            if text and text not in options:
                options.append(text)
        question = _clean_str(obj.get("clarification_question"))
        if len(options) < 2 or not question:
            return None, "clarify needs a clarification_question and 2-5 clarification_options"
        return {
            "status": "clarify",
            "verdict": None,
            "quote": None,
            "source_location": None,
            "clarification_options": options[:5],
            "clarification_question": question,
            "title": None,
        }, ""

    if status != "answer":
        return None, 'status must be "answer" or "clarify"'
    if verdict not in ("yes", "no"):
        return None, 'verdict must be "yes" or "no" when status is "answer"'

    result: dict[str, Any] = {
        "status": "answer",
        "verdict": verdict,
        "quote": None,
        "source_location": None,
        "clarification_options": [],
        "clarification_question": None,
        "title": _clean_str(obj.get("title")),   # only when the user asked to rename the conversation
    }
    if verdict == "yes":
        quote = _clean_str(obj.get("quote"))
        if not quote:
            return None, 'verdict "yes" requires an exact quote'
        label = index.verify_quote(quote)
        if label is None:
            return None, "the quote was not found verbatim in the document"
        result["quote"] = quote.strip(' "«»“”')
        result["source_location"] = label  # real label of the chunk, not the model's claim
        result["document_id"] = index.doc_for_quote(quote)
    if explain:
        explanation = _clean_str(obj.get("explanation"))
        result["explanation"] = explanation[:300] if explanation else None
    return result, ""


SHORT_FOLLOWUP_WORDS = 8


def retrieval_query(question: str, history: list[dict[str, Any]] | None, clarification: str | None = None) -> str:
    """Words used to look the question up in the files.

    A short follow-up («сложи», «а для детей?») says nothing by itself, so the previous question and the
    excerpts it quoted are added: the same files and passages are found again.
    """
    query = question if not clarification else f"{question} {clarification}"
    if not history or len(re.findall(r"\w+", question)) > SHORT_FOLLOWUP_WORDS:
        return query
    last = next((h for h in reversed(history) if h.get("quotes")), history[-1])   # the latest answer that quoted something
    extra = " ".join([last.get("q", ""), *last.get("quotes", [])])[:1200]
    return f"{extra} {query}".strip()


def answer_question(
    question: str,
    clarification: str | None,
    index: DocumentIndex,
    settings: Settings,
    chat: ChatFn,
    history: list[dict[str, Any]] | None = None,
    ask_title: bool = False,
) -> dict[str, Any]:
    explain = bool(settings.get("explain"))
    full_limit = int(settings.get("context_chars"))
    retrieval_limit = int(settings.get("retrieval_chars"))
    query = retrieval_query(question, history, clarification)
    forced = bool(clarification)
    effective_question = question

    force_retrieval = False
    for attempt in range(2):  # second pass only after a "context too large" error
        context = index.build_context(query, full_limit, retrieval_limit, force_retrieval)
        messages = [
            {"role": "system", "content": prompts.system_prompt(explain)},
            {"role": "user", "content": prompts.user_message(effective_question, context.text, context.partial, clarification, history, ask_title)},
        ]
        try:
            result = _run(messages, index, forced, explain, chat)
        except AppError as exc:
            if exc.code == "context_too_large" and attempt == 0:
                force_retrieval = True
                retrieval_limit = max(8_000, min(retrieval_limit, full_limit) // 2)
                continue
            raise
        result["partial"] = context.partial
        return result
    raise err("context_too_large")


def _run(messages: list[dict[str, str]], index: DocumentIndex, forced: bool, explain: bool, chat: ChatFn) -> dict[str, Any]:
    raw = chat(messages)
    reason = ""
    try:
        clean, reason = validate(extract_json(raw), index, forced, explain)
        if clean:
            return clean
    except ValueError:
        reason = "the reply was not a valid JSON object"
    log.info("Model reply rejected (%s); retrying once", reason)

    retry = messages + [
        {"role": "assistant", "content": raw[:4000]},
        {"role": "user", "content": prompts.repair_message(reason)},
    ]
    raw2 = chat(retry)
    try:
        clean, reason2 = validate(extract_json(raw2), index, forced, explain)
    except ValueError:
        raise err("bad_json")
    if clean:
        return clean
    raise err("quote_unverified" if "quote" in reason2 else "bad_json")


# ------------------------------------------------------------ open question
OPEN_MAX_TOKENS = 8192
MAX_OPEN_TEXT = 30000


def validate_open(obj: dict[str, Any], index: DocumentIndex) -> tuple[dict[str, Any] | None, str]:
    status = str(obj.get("status", "")).strip().lower()
    if status not in ("answer", "not_found"):
        return None, 'status must be "answer" or "not_found"'
    text = _clean_str(obj.get("text"))
    if not text:
        return None, "text is required"
    citations: list[dict[str, str]] = []
    if status == "answer":
        seen: set[str] = set()
        for item in obj.get("citations") or []:
            quote = _clean_str(item.get("quote") if isinstance(item, dict) else item)
            if not quote:
                continue
            label = index.verify_quote(quote)
            if label is None:
                continue  # an unverifiable quote is dropped, never shown
            quote = quote.strip(' "«»“”')
            if quote in seen:
                continue
            seen.add(quote)
            citations.append({"quote": quote, "source_location": label, "document_id": index.doc_for_quote(quote)})
            if len(citations) == 5:
                break
    return {
        "status": status,
        "text": text[:MAX_OPEN_TEXT],
        "citations": citations,
        "cited": bool(citations),  # False: a retelling without a verbatim quote (the UI says so)
        "title": _clean_str(obj.get("title")),   # only when the user asked to rename the conversation
    }, ""


def _run_open(messages: list[dict[str, str]], index: DocumentIndex, chat: ChatFn) -> dict[str, Any]:
    raw = chat(messages, max_tokens=OPEN_MAX_TOKENS)
    reason = ""
    try:
        clean, reason = validate_open(extract_json(raw), index)
        if clean:
            return clean
    except ValueError:
        reason = "the reply was not a valid JSON object"
    retry = messages + [
        {"role": "assistant", "content": raw[:4000]},
        {"role": "user", "content": prompts.repair_message(reason)},
    ]
    raw2 = chat(retry, max_tokens=OPEN_MAX_TOKENS)
    try:
        clean, _ = validate_open(extract_json(raw2), index)
    except ValueError:
        raise err("bad_json")
    if clean:
        return clean
    raise err("bad_json")


def answer_open(question: str, index: DocumentIndex, settings: Settings, chat: ChatFn,
                history: list[dict[str, Any]] | None = None, ask_title: bool = False) -> dict[str, Any]:
    """Free-form explanation grounded in the document, with verified citations."""
    full_limit = int(settings.get("context_chars"))
    retrieval_limit = int(settings.get("retrieval_chars"))
    query = retrieval_query(question, history)
    force = False
    for attempt in range(2):
        context = index.build_context(query, full_limit, retrieval_limit, force, head_fallback=True)
        messages = [
            {"role": "system", "content": prompts.open_system_prompt()},
            {"role": "user", "content": prompts.open_user_message(question, context.text, context.partial, history, ask_title)},
        ]
        try:
            result = _run_open(messages, index, chat)
        except AppError as exc:
            if exc.code == "context_too_large" and attempt == 0:
                force = True
                retrieval_limit = max(8_000, min(retrieval_limit, full_limit) // 2)
                continue
            raise
        result["partial"] = context.partial
        return result
    raise err("context_too_large")


def answer_chat(question: str, settings: Settings, chat: ChatFn,
                history: list[dict[str, Any]] | None = None, ask_title: bool = False) -> dict[str, Any]:
    """Free-form reply with no document: a normal assistant answer, no retrieval, no quotes."""
    messages = [
        {"role": "system", "content": prompts.chat_system_prompt()},
        {"role": "user", "content": prompts.chat_user_message(question, history, ask_title)},
    ]
    raw = chat(messages, max_tokens=OPEN_MAX_TOKENS)
    text = (raw or "").strip()
    if not text:
        raise err("bad_json")
    status, title = "answer", None
    try:
        obj = extract_json(text)
    except ValueError:
        obj = None
    if isinstance(obj, dict) and _clean_str(obj.get("text")):
        text = _clean_str(obj.get("text")) or ""
        title = _clean_str(obj.get("title"))
        status = str(obj.get("status") or "answer").strip().lower()
        if status not in ("answer", "not_found"):
            status = "answer"
    return {"status": status, "text": text[:MAX_OPEN_TEXT], "title": title}
