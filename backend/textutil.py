"""Small text helpers."""
from __future__ import annotations

import re

_SENTENCE_END = re.compile(r"[.!?…](?=\s)")


def shorten(text: str, limit: int, *, ellipsis: bool = True) -> str:
    """Make a text at most `limit` characters long without cutting it in the middle of a word.

    The cut is made, in this order of preference, at the end of the last whole sentence that fits (when it keeps
    more than half of the room), at the last whole word, and only as the very last resort (one endless word)
    by characters. A cut at a word gets «…» (unless `ellipsis` is False, e.g. for file names); a cut at the end
    of a sentence needs none. Spaces are collapsed.
    """
    t = " ".join(str(text or "").split())
    if len(t) <= limit:
        return t
    limit = max(1, limit)
    head = t[:limit]
    ends = [m.end() for m in _SENTENCE_END.finditer(head)]
    if ends and ends[-1] >= limit * 0.55:
        return head[: ends[-1]].rstrip()
    whole_words = t[limit].isspace()                 # the cut falls exactly between two words
    at = head.rfind(" ")
    cut = head if whole_words else (head[:at] if at >= limit * 0.4 else head)
    cut = cut.rstrip(" ,;:–—-")
    return cut + ("…" if ellipsis else "")
