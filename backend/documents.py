"""Document parsing (.txt, .docx, text .pdf), chunking and local retrieval (BM25)."""
from __future__ import annotations

import io
import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from typing import Callable

from .errors import err

MAX_FILE_BYTES = 60 * 1024 * 1024
CHUNK_CHARS = 2800
CHUNK_MAX = 4200
HEADING_BREAK_MIN = 60  # a new section starts a new chunk, so citations point to the right section

Progress = Callable[[float], None]


# ---------------------------------------------------------------- parsing
@dataclass
class Segment:
    text: str
    page: int | None = None
    heading: str | None = None


@dataclass
class Parsed:
    kind: str
    segments: list[Segment]
    warnings: list[str] = field(default_factory=list)


def _decode_text(data: bytes) -> str:
    if data.startswith(b"\xff\xfe") or data.startswith(b"\xfe\xff"):
        return data.decode("utf-16")
    for enc in ("utf-8-sig", "cp1251"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _looks_like_heading(line: str) -> bool:
    line = line.strip()
    if not line or len(line) > 70:
        return False
    if line[-1] in ".,;:!?":
        return False
    return len(line.split()) <= 9


def _parse_txt(data: bytes, progress: Progress | None) -> Parsed:
    text = _decode_text(data).replace("\r\n", "\n").replace("\r", "\n")
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    segments: list[Segment] = []
    heading: str | None = None
    total = max(len(paragraphs), 1)
    for i, para in enumerate(paragraphs):
        if "\n" not in para and _looks_like_heading(para):
            heading = para
            continue
        segments.append(Segment(para, heading=heading))
        if progress and i % 200 == 0:
            progress(0.9 * i / total)
    return Parsed("txt", segments)


def _parse_docx(data: bytes, progress: Progress | None) -> Parsed:
    try:
        from docx import Document
        from docx.table import Table
        from docx.text.paragraph import Paragraph
    except ImportError as exc:  # pragma: no cover
        raise err("parse_failed") from exc
    try:
        doc = Document(io.BytesIO(data))
    except Exception as exc:
        raise err("parse_failed") from exc

    segments: list[Segment] = []
    heading: str | None = None
    body = list(doc.element.body.iterchildren())
    total = max(len(body), 1)
    for i, child in enumerate(body):
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            para = Paragraph(child, doc)
            text = para.text.strip()
            if not text:
                continue
            style = (para.style.name if para.style is not None else "") or ""
            if re.match(r"(?i)^(heading|заголовок|title)", style):
                heading = text[:80]
                continue
            segments.append(Segment(text, heading=heading))
        elif tag == "tbl":
            table = Table(child, doc)
            rows = []
            for row in table.rows:
                cells: list[str] = []
                for cell in row.cells:
                    value = " ".join(cell.text.split())
                    if value and (not cells or cells[-1] != value):  # skip merged duplicates
                        cells.append(value)
                if cells:
                    rows.append(" | ".join(cells))
            if rows:
                segments.append(Segment("\n".join(rows), heading=heading))
        if progress and i % 100 == 0:
            progress(0.9 * i / total)
    return Parsed("docx", segments)


def _parse_pdf(data: bytes, progress: Progress | None) -> Parsed:
    try:
        from pypdf import PdfReader
    except ImportError as exc:  # pragma: no cover
        raise err("parse_failed") from exc
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            try:
                ok = reader.decrypt("")
            except Exception:
                ok = 0
            if not ok:
                raise err("parse_failed", "Файл защищён паролем. Снимите защиту и загрузите его снова.")
        pages = list(reader.pages)
    except Exception as exc:
        if hasattr(exc, "code"):
            raise
        raise err("parse_failed") from exc

    segments: list[Segment] = []
    with_text = 0
    empty_pages: list[int] = []
    total = max(len(pages), 1)
    for i, page in enumerate(pages):
        try:
            text = page.extract_text() or ""
        except Exception:
            text = ""
        text = re.sub(r"(?<=\w)-\n(?=[a-zа-яё])", "", text)  # undo hyphenation at line breaks
        text = re.sub(r"[ \t]+", " ", text)
        text = re.sub(r"\n{3,}", "\n\n", text).strip()
        if len(text) >= 40:
            with_text += 1
        else:
            empty_pages.append(i + 1)
        if text:
            segments.append(Segment(text, page=i + 1))
        if progress:
            progress(0.9 * (i + 1) / total)

    n_pages = len(pages)
    if n_pages == 0 or with_text == 0 or with_text / n_pages < 0.5:
        raise err("scanned_pdf")
    warnings: list[str] = []
    if empty_pages:
        shown = ", ".join(str(p) for p in empty_pages[:8]) + (" и др." if len(empty_pages) > 8 else "")
        warnings.append(
            f"Страницы без текста пропущены ({len(empty_pages)}): {shown}. "
            "Возможно, это сканы или картинки."
        )
    return Parsed("pdf", segments, warnings)


def parse_document(name: str, data: bytes, progress: Progress | None = None) -> Parsed:
    if len(data) > MAX_FILE_BYTES:
        raise err("parse_failed", "Файл слишком большой (больше 60 МБ).")
    lower = name.lower()
    if not lower.endswith((".txt", ".docx", ".pdf")):
        raise err("unsupported")
    if not data:
        raise err("empty_file")
    if lower.endswith(".txt"):
        parsed = _parse_txt(data, progress)
    elif lower.endswith(".docx"):
        parsed = _parse_docx(data, progress)
    else:
        parsed = _parse_pdf(data, progress)
    if sum(len(s.text) for s in parsed.segments) < 20:
        raise err("empty_document")
    return parsed


# --------------------------------------------------------------- chunking
def _split_long(text: str) -> list[str]:
    if len(text) <= CHUNK_MAX:
        return [text]
    parts: list[str] = []
    current = ""
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        while len(sentence) > CHUNK_MAX:  # pathological: no punctuation at all
            if current:
                parts.append(current)
                current = ""
            parts.append(sentence[:CHUNK_MAX])
            sentence = sentence[CHUNK_MAX:]
        if len(current) + len(sentence) + 1 > CHUNK_CHARS and current:
            parts.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}".strip()
    if current:
        parts.append(current)
    return parts


def _label(segs: list[Segment], index: int) -> str:
    pages = [s.page for s in segs if s.page]
    heading = next((s.heading for s in segs if s.heading), None)
    parts: list[str] = []
    if pages:
        lo, hi = min(pages), max(pages)
        parts.append(f"Стр. {lo}" if lo == hi else f"Стр. {lo}–{hi}")
    if heading:
        parts.append(heading[:70])
    return ", ".join(parts) if parts else f"Фрагмент {index}"


def build_chunks(segments: list[Segment]) -> list[dict[str, str]]:
    expanded: list[Segment] = []
    for seg in segments:
        for piece in _split_long(seg.text):
            expanded.append(Segment(piece, seg.page, seg.heading))

    chunks: list[dict[str, str]] = []
    current: list[Segment] = []
    size = 0

    def flush() -> None:
        nonlocal current, size
        if current:
            chunks.append(
                {"label": _label(current, len(chunks) + 1), "text": "\n\n".join(s.text for s in current)}
            )
        current, size = [], 0

    for seg in expanded:
        heading_changed = bool(current) and seg.heading != current[-1].heading
        if current and (size + len(seg.text) > CHUNK_CHARS or (heading_changed and size >= HEADING_BREAK_MIN)):
            flush()
        current.append(seg)
        size += len(seg.text) + 2
    flush()
    return chunks


# --------------------------------------------------------- normalisation
_QUOTES = dict.fromkeys(map(ord, "«»“”„‟‹›\"'`´’‘"), '"')
_DASHES = dict.fromkeys(map(ord, "–—−‑‒―"), "-")


def normalize(text: str) -> str:
    """Lenient form used to verify quotes: case, whitespace, quote and dash styles ignored."""
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("­", "").replace("​", "")
    text = text.replace("ё", "е").replace("Ё", "Е")
    text = text.translate(_QUOTES).translate(_DASHES)
    return re.sub(r"\s+", " ", text).strip().casefold()


# -------------------------------------------------------------- retrieval
_STOP = set(
    """и в во не что он на я с со как а то все она так его но да ты к у же вы за бы по только ее мне было вот от
    меня еще нет о из ему теперь когда даже ну вдруг ли если уже или ни быть был него до вас нибудь опять уж
    вам ведь там потом себя ничего ей может они тут где есть надо ней для мы тебя их чем была сам чтоб без
    будто чего раз тоже себе под будет ж тогда кто этот того потому этого какой совсем ним здесь этом один
    почти мой тем чтобы нее сейчас были куда зачем всех никогда можно при наконец два об другой хоть после
    над больше тот через эти нас про всего них какая много разве три эту моя впрочем хорошо свою этой перед
    иногда лучше чуть том нельзя такой им более всегда конечно всю между это правда верно ли
    the a an and or of to in on for is are was were be been it its this that with as by at from""".split()
)


def _stem(word: str) -> str:
    n = len(word)
    if n <= 3 or word.isdigit():
        return word
    if n <= 5:
        return word[:4]
    if n == 6:
        return word[:5]
    return word[:6]


def tokenize(text: str) -> list[str]:
    words = re.findall(r"[\w]+", text.casefold().replace("ё", "е"))
    return [_stem(w) for w in words if w not in _STOP and (len(w) > 1 or w.isdigit())]


@dataclass
class Context:
    text: str
    partial: bool
    indices: list[int]


class DocumentIndex:
    def __init__(self, chunks: list[dict[str, str]]):
        self.chunks = chunks
        self.total_chars = sum(len(c["text"]) for c in chunks)
        self._tf: list[Counter] | None = None
        self._df: Counter = Counter()
        self._len: list[int] = []
        self._avg = 1.0
        self._norm_chunks: list[str] | None = None
        self._norm_all: str | None = None

    # -- BM25 ---------------------------------------------------------
    def _prepare(self) -> None:
        if self._tf is not None:
            return
        tf: list[Counter] = []
        for chunk in self.chunks:
            counts = Counter(tokenize(chunk["label"] + " " + chunk["text"]))
            tf.append(counts)
            self._len.append(sum(counts.values()) or 1)
            self._df.update(counts.keys())
        self._tf = tf
        self._avg = sum(self._len) / max(len(self._len), 1)

    def _scores(self, query: str) -> list[float]:
        self._prepare()
        assert self._tf is not None
        terms = set(tokenize(query))
        n = len(self.chunks)
        k1, b = 1.5, 0.75
        scores = [0.0] * n
        for term in terms:
            df = self._df.get(term, 0)
            if not df:
                continue
            idf = math.log(1 + (n - df + 0.5) / (df + 0.5))
            for i, counts in enumerate(self._tf):
                f = counts.get(term, 0)
                if f:
                    denom = f + k1 * (1 - b + b * self._len[i] / self._avg)
                    scores[i] += idf * f * (k1 + 1) / denom
        return scores

    def select(self, query: str, budget_chars: int) -> list[int]:
        scores = self._scores(query)
        ranked = [i for i in sorted(range(len(scores)), key=lambda i: -scores[i]) if scores[i] > 0]
        chosen: list[int] = []
        used = 0

        def take(i: int) -> bool:
            nonlocal used
            if i in chosen or i < 0 or i >= len(self.chunks):
                return False
            size = len(self.chunks[i]["text"]) + len(self.chunks[i]["label"]) + 6
            if used + size > budget_chars:
                return False
            chosen.append(i)
            used += size
            return True

        for i in ranked:
            if not take(i) and used >= budget_chars * 0.95:
                break
        for i in list(chosen[:3]):  # neighbours of the best hits keep sections together
            take(i - 1)
            take(i + 1)
        return sorted(chosen)

    # -- context ------------------------------------------------------
    def build_context(
        self,
        query: str,
        full_limit: int,
        retrieval_limit: int,
        force_retrieval: bool = False,
        head_fallback: bool = False,
    ) -> Context:
        if not force_retrieval and self.total_chars <= full_limit:
            indices = list(range(len(self.chunks)))
            partial = False
        else:
            indices = self.select(query, retrieval_limit)
            partial = True
            if not indices and head_fallback:
                # A general question ("what is this document about?") has no keyword hits:
                # take the beginning of the document (contents, introduction).
                used = 0
                for i, chunk in enumerate(self.chunks):
                    used += len(chunk["text"]) + len(chunk["label"]) + 6
                    if used > retrieval_limit * 0.6:
                        break
                    indices.append(i)
        text = "\n\n".join(f"[{self.chunks[i]['label']}]\n{self.chunks[i]['text']}" for i in indices)
        return Context(text=text, partial=partial, indices=indices)

    # -- quote verification --------------------------------------------
    def _normalized(self) -> tuple[list[str], str]:
        if self._norm_chunks is None:
            self._norm_chunks = [normalize(c["text"]) for c in self.chunks]
            self._norm_all = " ".join(self._norm_chunks)
        return self._norm_chunks, self._norm_all or ""

    def verify_quote(self, quote: str) -> str | None:
        """Return the real label of the chunk that holds the quote, or None if it is not verbatim."""
        norm_chunks, norm_all = self._normalized()
        segments = [normalize(s) for s in re.split(r"…|\.{3}|\[\.\.\.\]", quote)]
        segments = [s.strip(' "') for s in segments if s.strip(' "')]
        if not segments or sum(len(s) for s in segments) < 8:
            return None
        position = 0
        for seg in segments:
            found = norm_all.find(seg, position)
            if found < 0:
                return None
            position = found + len(seg)
        first = segments[0]
        for i, chunk in enumerate(norm_chunks):
            if first in chunk:
                return self.chunks[i]["label"]
        # quote begins in one chunk and runs into the next
        offset = 0
        target = norm_all.find(first)
        for i, chunk in enumerate(norm_chunks):
            if offset <= target < offset + len(chunk) + 1:
                return self.chunks[i]["label"]
            offset += len(chunk) + 1
        return self.chunks[0]["label"]
