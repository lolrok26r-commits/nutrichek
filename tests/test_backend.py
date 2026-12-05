"""Offline tests: no network, no pywebview. Run: python -m unittest discover -s tests -v"""
import base64
import io
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.api import Api  # noqa: E402
from backend.documents import DocumentIndex, build_chunks, parse_document  # noqa: E402
from backend.engine import answer_question, extract_json  # noqa: E402
from backend.errors import AppError  # noqa: E402
from backend.settings import Settings  # noqa: E402

TEXT = (
    "Витамины\n\n"
    "Витамин C\n\nВитамин C (аскорбиновая кислота) участвует в синтезе коллагена. "
    "Суточная потребность взрослого составляет 90 мг.\n\n"
    "Витамин D\n\nВитамин D способствует усвоению кальция в кишечнике.\n\n"
    "Минералы\n\nЖелезо входит в состав гемоглобина и переносит кислород."
)


def minimal_pdf(text: str) -> bytes:
    """A tiny valid text PDF (Latin text is enough to test extraction)."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = b"%PDF-1.4\n", []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    for off in offsets:
        out += b"%010d 00000 n \n" % off
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % (len(objs) + 1, xref)
    return out


class ParsingTests(unittest.TestCase):
    def test_txt_cp1251(self):
        parsed = parse_document("a.txt", TEXT.encode("cp1251"))
        self.assertIn("аскорбиновая", " ".join(s.text for s in parsed.segments))

    def test_txt_sections_become_labels(self):
        chunks = build_chunks(parse_document("a.txt", TEXT.encode("utf-8")).segments)
        self.assertTrue(any("Витамин D" in c["label"] for c in chunks))

    def test_docx(self):
        from docx import Document

        doc = Document()
        doc.add_heading("Витамин B12", level=1)
        doc.add_paragraph("Витамин B12 необходим для кроветворения.")
        table = doc.add_table(rows=1, cols=2)
        table.rows[0].cells[0].text = "Магний"
        table.rows[0].cells[1].text = "400 мг"
        buf = io.BytesIO()
        doc.save(buf)
        parsed = parse_document("a.docx", buf.getvalue())
        joined = " ".join(s.text for s in parsed.segments)
        self.assertIn("кроветворения", joined)
        self.assertIn("Магний | 400 мг", joined)
        self.assertEqual(parsed.segments[0].heading, "Витамин B12")

    def test_text_pdf(self):
        parsed = parse_document("a.pdf", minimal_pdf("Vitamin C supports collagen synthesis in the body."))
        self.assertIn("collagen", parsed.segments[0].text)
        self.assertEqual(parsed.segments[0].page, 1)

    def test_scanned_pdf_warns(self):
        from PIL import Image

        buf = io.BytesIO()
        Image.new("RGB", (300, 300), "white").save(buf, "PDF")
        with self.assertRaises(AppError) as ctx:
            parse_document("scan.pdf", buf.getvalue())
        self.assertEqual(ctx.exception.code, "scanned_pdf")
        self.assertIn("скан", ctx.exception.message)

    def test_unsupported_and_empty(self):
        with self.assertRaises(AppError) as c1:
            parse_document("a.doc", b"x")
        self.assertEqual(c1.exception.code, "unsupported")
        with self.assertRaises(AppError) as c2:
            parse_document("a.txt", b"  ")
        self.assertEqual(c2.exception.code, "empty_document")
        with self.assertRaises(AppError) as c3:
            parse_document("a.txt", b"")
        self.assertEqual(c3.exception.code, "empty_file")
        self.assertIn("пустой", c3.exception.message)


class RetrievalTests(unittest.TestCase):
    def setUp(self):
        words = "альфа бета гамма дельта эпсилон дзета".split()
        chunks = [{"label": f"Фрагмент {i}", "text": " ".join(words[i % 6] for _ in range(5)) + f" номер {i} " * 40}
                  for i in range(40)]
        chunks[17]["text"] += " Кальциферол регулирует обмен кальция."
        self.index = DocumentIndex(chunks)

    def test_full_vs_partial(self):
        full = self.index.build_context("что угодно", 10**9, 5000)
        self.assertFalse(full.partial)
        self.assertEqual(len(full.indices), 40)
        part = self.index.build_context("кальциферола обмен", 1000, 3000)
        self.assertTrue(part.partial)
        self.assertIn(17, part.indices)
        self.assertLess(len(part.text), 3500)

    def test_russian_inflection_matches(self):
        self.assertIn(17, self.index.select("кальциферолом", 2000))


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.settings = Settings(os.path.join(self.tmp, "c.json"))
        self.index = DocumentIndex(build_chunks(parse_document("a.txt", TEXT.encode()).segments))

    def run_with(self, replies, question="Витамин C нужен для коллагена?", clarification=None):
        calls = []

        def chat(messages):
            calls.append(messages)
            return replies[min(len(calls) - 1, len(replies) - 1)]

        return answer_question(question, clarification, self.index, self.settings, chat), calls

    def test_yes_with_real_quote_and_location_override(self):
        reply = json.dumps({"status": "answer", "verdict": "yes", "quote": "«Витамин C (аскорбиновая кислота) участвует в синтезе коллагена.»",
                            "source_location": "выдумано", "clarification_options": [], "clarification_question": None}, ensure_ascii=False)
        result, calls = self.run_with(["```json\n" + reply + "\n```"])
        self.assertEqual(result["verdict"], "yes")
        self.assertEqual(result["source_location"], self.index.chunks[0]["label"])
        self.assertEqual(len(calls), 1)

    def test_invented_quote_is_retried_then_rejected(self):
        bad = json.dumps({"status": "answer", "verdict": "yes", "quote": "Витамин C лечит все болезни навсегда."})
        with self.assertRaises(AppError) as ctx:
            self.run_with([bad, bad])
        self.assertEqual(ctx.exception.code, "quote_unverified")

    def test_repair_succeeds_on_second_try(self):
        good = json.dumps({"status": "answer", "verdict": "no", "quote": None})
        result, calls = self.run_with(["не json вообще", good])
        self.assertEqual(result["verdict"], "no")
        self.assertEqual(len(calls), 2)
        self.assertIn("rejected", calls[1][-1]["content"])

    def test_invalid_twice_is_error_not_fabrication(self):
        with self.assertRaises(AppError) as ctx:
            self.run_with(["мусор", "ещё мусор"])
        self.assertEqual(ctx.exception.code, "bad_json")

    def test_clarify_and_forced_mode(self):
        clarify = json.dumps({"status": "clarify", "verdict": None, "clarification_question": "Какой витамин?",
                              "clarification_options": ["Витамин C", "Витамин D"]}, ensure_ascii=False)
        result, _ = self.run_with([clarify], question="Для чего витамин?")
        self.assertEqual(result["status"], "clarify")
        self.assertEqual(len(result["clarification_options"]), 2)
        with self.assertRaises(AppError):  # after clarification the model may not clarify again
            self.run_with([clarify], question="Для чего витамин?", clarification="Витамин C")

    def test_context_too_large_falls_back_to_retrieval(self):
        from backend.errors import err

        seen = []

        def chat(messages):
            seen.append(messages[1]["content"])
            if len(seen) == 1:
                raise err("context_too_large")
            return json.dumps({"status": "answer", "verdict": "no"})

        result = answer_question("железо", None, self.index, self.settings, chat)
        self.assertTrue(result["partial"])
        self.assertIn("PARTIAL", seen[1])

    def test_extract_json_tolerates_think_and_noise(self):
        self.assertEqual(extract_json('<think>x</think> ответ: {"a": 1} конец')["a"], 1)


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.api = Api(self.tmp)

    def test_full_flow(self):
        boot = self.api.bootstrap()["data"]
        sid = boot["sessions"][0]["id"]
        self.assertEqual(boot["documents"], [])

        self.assertEqual(self.api.ask(sid, "Витамин C нужен?")["code"], "no_document")
        b64 = base64.b64encode(TEXT.encode()).decode()
        doc = self.api.load_document_bytes("v.txt", b64, session_id=sid)["data"]["document"]
        self.assertEqual(doc["name"], "v.txt")
        self.assertEqual(self.api.ask(sid, "Витамин C нужен?")["code"], "no_key")

        self.api.save_settings({"api_key": "sk-secret-1234567890", "base_url": "https://api.zveno.ai/v1/"})
        pub = self.api.get_settings()["data"]
        self.assertTrue(pub["has_key"])
        self.assertNotIn("secret", json.dumps(pub))
        self.assertTrue(pub["key_mask"].endswith("7890"))
        self.assertEqual(pub["base_url"], "https://api.zveno.ai/v1")

        reply = json.dumps({"status": "answer", "verdict": "yes", "quote": "Витамин D способствует усвоению кальция в кишечнике."}, ensure_ascii=False)
        self.api._ai.chat = lambda messages, max_tokens=1500, **kw: reply
        res = self.api.ask(sid, "Витамин D помогает усваивать кальций?")["data"]
        self.assertEqual(res["verdict"], "yes")
        self.assertEqual(res["session"]["title"], "Витамин D помогает усваивать кальций?")

        history = self.api.get_messages(sid)["data"]
        self.assertEqual([m["role"] for m in history], ["user", "assistant"])

        self.api.rename_session(sid, "Мои проверки")
        sessions = self.api.delete_session(sid)["data"]
        self.assertEqual(len(sessions), 1)  # a fresh session replaces the last one
        self.assertEqual(self.api.get_messages(sid)["data"], [])

    def test_scanned_pdf_through_api(self):
        from PIL import Image

        buf = io.BytesIO()
        Image.new("RGB", (200, 200), "white").save(buf, "PDF")
        res = self.api.load_document_bytes("scan.pdf", base64.b64encode(buf.getvalue()).decode(), None)
        self.assertFalse(res["ok"])
        self.assertEqual(res["code"], "scanned_pdf")

    def test_api_error_mapping(self):
        from backend.ai_client import map_api_error

        class E(Exception):
            def __init__(self, status):
                self.status_code = status

        self.assertEqual(map_api_error(E(401)).code, "invalid_key")
        self.assertEqual(map_api_error(E(429)).code, "rate_limit")
        self.assertEqual(map_api_error(E(402)).code, "insufficient_funds")
        self.assertEqual(map_api_error(E(503)).code, "server")
        self.assertEqual(map_api_error(type("APIConnectionError", (Exception,), {})()).code, "network")


if __name__ == "__main__":
    unittest.main()
