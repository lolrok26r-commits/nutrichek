"""Short text layers, mixed PDFs and per-folder duplicate reporting."""
import base64
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pypdf import PdfReader, PdfWriter

from backend.api import Api, _ImportJob
from backend.documents import parse_document
from backend.errors import AppError
from test_backend import minimal_pdf


def mixed_pdf():
    out = io.BytesIO()
    writer = PdfWriter()
    writer.add_page(PdfReader(io.BytesIO(minimal_pdf("a" * 61))).pages[0])
    for _ in range(2):
        writer.add_blank_page(612, 792)
    writer.write(out)
    return out.getvalue()


class ImportRegression(unittest.TestCase):
    def test_short_text_is_preserved_and_ocr_skipped(self):
        for size in (38, 61):
            with patch("backend.documents._default_ocr") as recognize:
                parsed = parse_document("short.pdf", minimal_pdf("a" * size))
                recognize.assert_not_called()
            self.assertEqual(parsed.segments[0].text, "a" * size)
            self.assertFalse(parsed.warnings)

    def test_blank_pages_are_reported_instead_of_rejecting_text(self):
        with patch("backend.documents._default_ocr", return_value={}) as recognize:
            parsed = parse_document("mixed.pdf", mixed_pdf())
            self.assertEqual(recognize.call_args.args[1], [1, 2])
        self.assertEqual([(s.page, s.text) for s in parsed.segments], [(1, "a" * 61)])
        self.assertIn("2, 3", parsed.warnings[0])

    def test_scan_distinguishes_unavailable_and_empty_ocr(self):
        for result, reason in [(RuntimeError(), "недоступно"), ({}, "не нашло")]:
            with patch("backend.documents._default_ocr", side_effect=[result]):
                with self.assertRaises(AppError) as caught:
                    parse_document("scan.pdf", minimal_pdf(""))
                self.assertEqual(caught.exception.code, "scanned_pdf")
                self.assertIn(reason, caught.exception.message)

    def test_duplicate_and_page_warnings_in_background_import(self):
        with tempfile.TemporaryDirectory() as tmp, patch("backend.api.setup_logging"):
            api = Api(tmp)
            try:
                fid = api.create_folder("Тест")["data"]["folder"]["id"]
                src = Path(tmp) / "короткий.pdf"
                src.write_bytes(mixed_pdf())
                job = _ImportJob([(str(src), fid)] * 2)
                api._imports[job.id] = job
                with patch("backend.documents._default_ocr", return_value={}):
                    api._run_import(job, None)
                    direct = api.load_document_bytes(src.name, base64.b64encode(src.read_bytes()).decode(), fid)
                status = api.import_status(job.id)["data"]
                self.assertEqual(status["added"], 1)
                self.assertEqual(status["duplicates"], [src.name])
                self.assertIn("2, 3", status["warnings"][0]["warning"])
                self.assertTrue(direct["data"]["duplicate"])
            finally:
                api._storage.close()
