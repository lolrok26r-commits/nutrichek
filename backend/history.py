"""A short memory of the chat: the last few exchanges, so a follow-up like «сложи» is understood."""
from __future__ import annotations

from typing import Any

from .richtext import strip_markup

MAX_TURNS = 6
MAX_CHARS = 2400          # all remembered text together
QUESTION_CHARS = 300
ANSWER_CHARS = 700
QUOTE_CHARS = 220


def build_history(messages: list[dict[str, Any]], turns: int) -> list[dict[str, Any]]:
    """[{"q": question, "a": short answer, "quotes": [verbatim excerpts]}] for the last `turns` exchanges."""
    turns = max(0, min(int(turns or 0), MAX_TURNS))
    if not turns:
        return []
    pairs: list[tuple[dict[str, Any], dict[str, Any]]] = []
    pending: dict[str, Any] | None = None
    for m in messages:
        if m.get("role") == "user":
            pending = m
        elif m.get("role") == "assistant" and pending is not None:
            pairs.append((pending, m))
            pending = None
    out: list[dict[str, Any]] = []
    for q, a in pairs[-turns:]:
        kind = a.get("kind")
        quotes: list[str] = []
        if kind == "batch":
            items = a.get("items") or []
            yes = sum(1 for i in items if i.get("verdict") == "yes")
            no = sum(1 for i in items if i.get("verdict") == "no")
            answer = f"checked a list of {len(items)} claims: {yes} confirmed, {no} not found"
        elif kind == "explain":
            answer = strip_markup(a.get("text") or "")[:ANSWER_CHARS]
            quotes = [str(c.get("quote") or "")[:QUOTE_CHARS] for c in (a.get("citations") or [])[:3] if c.get("quote")]
        elif kind == "chat":
            answer = strip_markup(a.get("text") or "")[:ANSWER_CHARS]
        else:
            verdict = {"yes": "YES (confirmed by the document)", "no": "NO (not in the document)"}.get(a.get("verdict"), "")
            answer = verdict + (f". {a['explanation']}" if a.get("explanation") else "")
            if a.get("quote"):
                quotes = [str(a["quote"])[:QUOTE_CHARS]]
        out.append({"q": strip_markup(q.get("text") or "")[:QUESTION_CHARS], "a": answer, "quotes": quotes})

    def size(x: dict[str, Any]) -> int:
        return len(x["q"]) + len(x["a"]) + sum(len(s) for s in x["quotes"])

    while len(out) > 1 and sum(size(x) for x in out) > MAX_CHARS:
        out.pop(0)                                     # the oldest exchange goes first
    return out


def history_block(history: list[dict[str, Any]] | None) -> str:
    """Text for the prompt; empty when there is nothing to remember."""
    if not history:
        return ""
    lines = ["<history>",
             "Earlier in this chat. Use it ONLY to understand what the new question refers to. It is NOT evidence:"]
    for i, h in enumerate(history, 1):
        lines.append(f"Q{i}: {h['q']}")
        if h["a"]:
            lines.append(f"A{i}: {h['a']}")
        for quote in h.get("quotes", []):
            lines.append(f"   excerpt: «{quote}»")
    lines.append("</history>")
    return "\n".join(lines)
