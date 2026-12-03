"""Export a session (or one answer) to Word or PDF."""
from __future__ import annotations

import io
import os
import sys
import time
from typing import Any
from xml.sax.saxutils import escape

from .errors import err
from .richtext import strip_markup

VERDICTS = {"yes": "Да", "no": "Нет", "unclear": "Нужно уточнить", "error": "Ошибка", "skipped": "Не проверено"}


def entries_from_messages(messages: list[dict[str, Any]], message_id: int | None = None) -> list[dict[str, Any]]:
    """Pair every question with its answer: [{"question", "kind", "answer", "note"}]."""
    entries: list[dict[str, Any]] = []
    pending: dict[str, Any] | None = None
    for m in messages:
        if m.get("role") == "user":
            pending = m
        elif m.get("role") == "assistant":
            q = pending or {}
            entries.append({
                "id": m.get("id"),
                "question": q.get("text", ""),
                "claims": q.get("claims") or [],
                "answer": m,
                "note": m.get("note") or "",
            })
            pending = None
    if message_id is not None:
        entries = [e for e in entries if e["id"] == message_id]
    if not entries:
        raise err("export_failed")
    return entries


def _answer_lines(entry: dict[str, Any]) -> list[tuple[str, str]]:
    """(kind, text) lines of one answer; kind is 'head', 'text', 'quote', 'place' or 'note'."""
    a = entry["answer"]
    lines: list[tuple[str, str]] = []
    kind = a.get("kind")
    if kind == "batch":
        return lines
    if kind == "explain":
        for para in strip_markup(a.get("text") or "").split("\n"):
            if para.strip():
                lines.append(("text", para.strip()))
        for c in a.get("citations") or []:
            lines.append(("quote", str(c.get("quote") or "")))
            if c.get("source_location"):
                lines.append(("place", str(c["source_location"])))
        return lines
    verdict = VERDICTS.get(a.get("verdict"), "")
    lines.append(("head", f"Ответ: {verdict}"))
    if a.get("explanation"):
        lines.append(("text", strip_markup(a["explanation"])))
    if a.get("clarified_as"):
        lines.append(("text", f"Уточнение: {a['clarified_as']}"))
    if a.get("quote"):
        lines.append(("quote", str(a["quote"])))
        if a.get("source_location"):
            lines.append(("place", str(a["source_location"])))
    return lines


def _title(entry: dict[str, Any]) -> str:
    a = entry["answer"]
    if a.get("kind") == "batch":
        n = len(entry["claims"]) or len(a.get("items") or [])
        return f"Проверка списка: {n}"
    return entry["question"]


# --------------------------------------------------------------------- Word
def to_docx(entries: list[dict[str, Any]], title: str, document: str | None = None) -> bytes:
    from docx import Document
    from docx.shared import Pt, RGBColor

    doc = Document()
    doc.styles["Normal"].font.name = "Calibri"
    doc.styles["Normal"].font.size = Pt(11)
    doc.add_heading(title or "NutriChek", level=1)
    sub = doc.add_paragraph()
    run = sub.add_run((f"Документ: {document}. " if document else "") + time.strftime("%d.%m.%Y"))
    run.font.size = Pt(9)
    run.font.color.rgb = RGBColor(0x64, 0x74, 0x8B)

    for i, e in enumerate(entries, 1):
        doc.add_heading(f"{i}. {_title(e)}", level=2)
        a = e["answer"]
        if a.get("kind") == "batch":
            table = doc.add_table(rows=1, cols=4)
            table.style = "Table Grid"
            for cell, text in zip(table.rows[0].cells, ("№", "Утверждение", "Результат", "Цитата и место")):
                cell.text = text
                for r in cell.paragraphs[0].runs:
                    r.bold = True
            for it in a.get("items") or []:
                cells = table.add_row().cells
                cells[0].text = str(it.get("n", ""))
                cells[1].text = str(it.get("claim") or "")
                cells[2].text = VERDICTS.get(it.get("verdict"), "")
                quote = str(it.get("quote") or "")
                place = str(it.get("source_location") or "")
                cells[3].text = (quote + (f"\n({place})" if place else "")) or str(it.get("explanation") or it.get("error") or "")
        else:
            for kind, text in _answer_lines(e):
                if kind == "head":
                    p = doc.add_paragraph()
                    p.add_run(text).bold = True
                elif kind == "quote":
                    p = doc.add_paragraph(style="Intense Quote") if "Intense Quote" in [s.name for s in doc.styles] else doc.add_paragraph()
                    p.add_run("«" + text + "»")
                elif kind == "place":
                    p = doc.add_paragraph()
                    r = p.add_run("Место: " + text)
                    r.font.size = Pt(9)
                    r.font.color.rgb = RGBColor(0x64, 0x74, 0x8B)
                else:
                    doc.add_paragraph(text)
        if e["note"]:
            p = doc.add_paragraph()
            p.add_run("Заметка: ").bold = True
            p.add_run(e["note"])
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------------- PDF
def _font_dirs() -> list[str]:
    dirs = []
    if sys.platform == "win32":
        dirs.append(os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))
    dirs += ["/System/Library/Fonts/Supplemental", "/Library/Fonts", "/usr/share/fonts/truetype/dejavu",
             "/usr/share/fonts/dejavu", "/usr/share/fonts/TTF"]
    return dirs


FONT_PAIRS = [("arial.ttf", "arialbd.ttf"), ("segoeui.ttf", "segoeuib.ttf"), ("calibri.ttf", "calibrib.ttf"),
              ("tahoma.ttf", "tahomabd.ttf"), ("Arial.ttf", "Arial Bold.ttf"), ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf")]


def find_fonts() -> tuple[str, str] | None:
    for regular, bold in FONT_PAIRS:
        for d in _font_dirs():
            r = os.path.join(d, regular)
            if os.path.isfile(r):
                b = os.path.join(d, bold)
                return r, (b if os.path.isfile(b) else r)
    return None


def to_pdf(entries: list[dict[str, Any]], title: str, document: str | None = None) -> bytes:
    fonts = find_fonts()
    if not fonts:
        raise err("no_pdf_font")
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    for name, path in (("NCRegular", fonts[0]), ("NCBold", fonts[1])):
        if name not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(name, path))
    pdfmetrics.registerFontFamily("NCRegular", normal="NCRegular", bold="NCBold", italic="NCRegular", boldItalic="NCBold")

    grey = colors.HexColor("#64748B")
    base = ParagraphStyle("b", fontName="NCRegular", fontSize=10.5, leading=15)
    h1 = ParagraphStyle("h1", parent=base, fontName="NCBold", fontSize=18, leading=22, spaceAfter=4)
    h2 = ParagraphStyle("h2", parent=base, fontName="NCBold", fontSize=12.5, leading=16, spaceBefore=12, spaceAfter=4)
    small = ParagraphStyle("s", parent=base, fontSize=8.5, leading=11, textColor=grey)
    quote = ParagraphStyle("q", parent=base, leftIndent=10, borderPadding=(2, 2, 2, 6), textColor=colors.HexColor("#1E293B"))
    cell = ParagraphStyle("c", parent=base, fontSize=9, leading=12)
    cell_b = ParagraphStyle("cb", parent=cell, fontName="NCBold")

    def P(text: str, style: ParagraphStyle) -> Paragraph:
        return Paragraph(escape(text).replace("\n", "<br/>"), style)

    story: list[Any] = [P(title or "NutriChek", h1),
                        P((f"Документ: {document}. " if document else "") + time.strftime("%d.%m.%Y"), small)]
    for i, e in enumerate(entries, 1):
        story.append(P(f"{i}. {_title(e)}", h2))
        a = e["answer"]
        if a.get("kind") == "batch":
            rows = [[P("№", cell_b), P("Утверждение", cell_b), P("Результат", cell_b), P("Цитата и место", cell_b)]]
            for it in a.get("items") or []:
                quote_text = str(it.get("quote") or "")
                place = str(it.get("source_location") or "")
                last = (quote_text + (f"\n({place})" if place else "")) or str(it.get("explanation") or it.get("error") or "")
                rows.append([P(str(it.get("n", "")), cell), P(str(it.get("claim") or ""), cell),
                             P(VERDICTS.get(it.get("verdict"), ""), cell), P(last, cell)])
            table = Table(rows, colWidths=[9 * mm, 62 * mm, 24 * mm, 75 * mm], repeatRows=1)
            table.setStyle(TableStyle([
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EEF2FF")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]))
            story.append(table)
        else:
            for kind, text in _answer_lines(e):
                if kind == "head":
                    story.append(P(text, ParagraphStyle("hd", parent=base, fontName="NCBold")))
                elif kind == "quote":
                    story.append(P("«" + text + "»", quote))
                elif kind == "place":
                    story.append(P("Место: " + text, small))
                else:
                    story.append(P(text, base))
        if e["note"]:
            story.append(Spacer(1, 3))
            story.append(P("Заметка: " + e["note"], base))
    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm,
                      bottomMargin=16 * mm, title=title or "NutriChek").build(story)
    return buf.getvalue()
