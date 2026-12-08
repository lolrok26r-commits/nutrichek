"""The small formatting language the model may use in explanations.

  **bold**  *italic*  {green:text} {red:text} {orange:text} {blue:text} {gray:text}
  - bullet   1. numbered   ## heading   | table | rows |  with a  |---|---|  separator line

The page turns it into elements (never into raw HTML). Everything else (copy, export, search, the model's
memory of earlier answers) wants plain text: `strip_markup` removes the marks and keeps the words.
"""
from __future__ import annotations

import re

COLORS = ("green", "red", "orange", "blue", "gray")

_COLOR = re.compile(r"\{(?:%s):([^{}]*)\}" % "|".join(COLORS), re.S)
# The model sometimes answers in the BBCode-like {red}text{/red} form instead of {red:text}. The page
# accepts both; here both are cleaned too, for copy, export, search and the model's memory of answers.
_COLOR_PAIR = re.compile(r"\{(%s)\}(.*?)\{\/\1\}" % "|".join(COLORS), re.S)
_COLOR_STRAY = re.compile(r"\{\/?(?:%s)\}" % "|".join(COLORS))
_BOLD = re.compile(r"\*\*(.+?)\*\*", re.S)
_ITALIC = re.compile(r"\*([^*\s][^*\n]*?)\*")
_TABLE_SEP = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")
_BULLET = re.compile(r"^\s*(?:[-•]\s+)")
_HEADING = re.compile(r"^\s*#{1,3}\s+")


def strip_markup(text: object) -> str:
    """Plain text of a formatted answer."""
    out: list[str] = []
    for line in str(text or "").replace("\r\n", "\n").split("\n"):
        if _TABLE_SEP.match(line) and "-" in line:
            continue                                   # the |---|---| line of a table
        stripped = line.strip()
        if stripped.startswith("|") and stripped.endswith("|") and len(stripped) > 1:
            line = " | ".join(c.strip() for c in stripped.strip("|").split("|"))
        line = _HEADING.sub("", line)
        line = _BULLET.sub("• ", line)
        out.append(line)
    text = "\n".join(out)
    for _ in range(3):                                 # a colour may wrap bold text and the other way round
        new = _COLOR_PAIR.sub(r"\2", text)             # {red:текст} and {red}текст{/red} both become текст
        new = _COLOR.sub(r"\1", new)
        new = _COLOR_STRAY.sub("", new)                # an unbalanced {red} or {/red} would otherwise stay visible
        new = _BOLD.sub(r"\1", new)
        if new == text:
            break
        text = new
    return _ITALIC.sub(r"\1", text).strip()
