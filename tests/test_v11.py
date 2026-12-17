"""Tests for the 1.1 features: pins, bookmarks, search, stats, exports, claims files, OCR, key vault, updates."""
import io
import json
import os
import shutil
import ssl
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import exporters, updater  # noqa: E402
from backend.api import Api  # noqa: E402
from backend.claims_file import read_claims_file  # noqa: E402
from backend.documents import locate_quote, parse_document  # noqa: E402
from backend.errors import AppError  # noqa: E402
from backend.settings import Settings  # noqa: E402
from backend.storage import Storage  # noqa: E402


class FakeVault:
    def protect(self, text):
        return "enc:" + text[::-1]

    def unprotect(self, token):
        return token[4:][::-1] if token.startswith("enc:") else None


def make_storage():
    return Storage(os.path.join(tempfile.mkdtemp(), "t.db"))


def add_answer(st, sid, question, answer):
    st.add_exchange(sid, {"text": question}, answer)


class StorageFeatureTests(unittest.TestCase):
    def setUp(self):
        self.st = make_storage()
        self.a = self.st.create_session()["id"]
        self.b = self.st.create_session()["id"]

    def test_pinned_sessions_go_first_and_survive(self):
        self.assertEqual([s["id"] for s in self.st.list_sessions()], [self.b, self.a])
        self.st.set_pinned(self.a, True)
        listed = self.st.list_sessions()
        self.assertEqual(listed[0]["id"], self.a)
        self.assertTrue(listed[0]["pinned"])
        self.st.set_pinned(self.a, False)
        self.assertEqual(self.st.list_sessions()[0]["id"], self.b)

    def test_bookmarks_and_notes(self):
        add_answer(self.st, self.a, "Вопрос про железо", {"status": "answer", "verdict": "yes", "quote": "Железо входит"})
        msgs = self.st.get_messages(self.a)
        mid = msgs[1]["id"]
        self.assertFalse(msgs[1]["bookmarked"])
        self.st.set_mark(mid, bookmarked=True)
        self.st.set_mark(mid, note="  повторить к зачёту  ")
        m = self.st.get_messages(self.a)[1]
        self.assertTrue(m["bookmarked"])
        self.assertEqual(m["note"], "повторить к зачёту")
        marks = self.st.list_bookmarks()
        self.assertEqual(len(marks), 1)
        self.assertEqual(marks[0]["question"], "Вопрос про железо")
        self.st.set_mark(mid, bookmarked=False)
        self.assertEqual(self.st.list_bookmarks(), [])           # a note alone is not a bookmark
        self.assertEqual(self.st.get_messages(self.a)[1]["note"], "повторить к зачёту")
        self.st.set_mark(mid, note="")
        self.assertEqual(self.st.get_messages(self.a)[1]["note"], "")
        with self.assertRaises(KeyError):
            self.st.set_mark(msgs[0]["id"], bookmarked=True)     # only answers can be marked

    def test_marks_are_removed_with_the_session(self):
        add_answer(self.st, self.a, "q", {"verdict": "no"})
        self.st.set_mark(self.st.get_messages(self.a)[1]["id"], bookmarked=True)
        self.st.delete_session(self.a)
        self.assertEqual(self.st.list_bookmarks(), [])

    def test_search_finds_questions_quotes_items_and_notes_case_insensitively(self):
        add_answer(self.st, self.a, "Сколько витамина C нужно?", {"verdict": "yes", "quote": "Суточная потребность 90 мг"})
        self.st.add_exchange(self.b, {"text": "Проверка списка: 1", "kind": "batch", "claims": ["Железо в гемоглобине"]},
                             {"kind": "batch", "items": [{"n": 1, "claim": "Железо в гемоглобине", "verdict": "yes",
                                                          "quote": "Железо входит в состав гемоглобина"}]})
        self.st.set_mark(self.st.get_messages(self.a)[1]["id"], note="Главное — ВИТАМИН")
        self.assertEqual({h["session_id"] for h in self.st.search("СУТОЧНАЯ потребность")}, {self.a})
        self.assertTrue(any(h["session_id"] == self.b for h in self.st.search("гемоглобина железо")))
        self.assertTrue(self.st.search("витамин"))               # note
        self.assertEqual(self.st.search("нет такого слова"), [])
        self.assertEqual(self.st.search("   "), [])

    def test_stats(self):
        add_answer(self.st, self.a, "Витамин C нужен для коллагена", {"verdict": "yes", "source_location": "Витамин C"})
        add_answer(self.st, self.a, "Железо нужно для зрения", {"verdict": "no", "document": "Д"})
        add_answer(self.st, self.a, "Железо нужно для зрения", {"verdict": "no", "document": "Д"})
        add_answer(self.st, self.a, "Кальций и кости", {"verdict": "no"})
        add_answer(self.st, self.a, "Кальций и кости", {"verdict": "yes", "source_location": "Минералы"})  # learned
        self.st.add_exchange(self.b, {"text": "Проверка списка: 2", "kind": "batch"},
                             {"kind": "batch", "items": [{"n": 1, "claim": "А", "verdict": "yes", "source_location": "Витамин C"},
                                                         {"n": 2, "claim": "Б", "verdict": "unclear"}]})
        add_answer(self.st, self.b, "Что это?", {"kind": "explain", "text": "x"})
        s = self.st.stats()
        self.assertEqual((s["yes"], s["no"], s["unclear"]), (3, 3, 1))
        self.assertEqual(s["yes_share"], 50)
        self.assertEqual(s["explain"], 1)
        self.assertEqual(s["places"][0], {"place": "Витамин C", "count": 2})
        texts = [r["text"] for r in s["review"]]
        self.assertEqual(texts[0], "Железо нужно для зрения")     # asked twice
        self.assertNotIn("Кальций и кости", texts)                 # later answered «Да»: not a weak spot any more
        self.assertIn("Б", texts)
        self.assertEqual(len(s["timeline"]), 14)
        self.assertEqual(s["timeline"][-1]["count"], 7)

    def test_old_database_gets_pinned_column(self):
        import sqlite3
        path = os.path.join(tempfile.mkdtemp(), "old.db")
        db = sqlite3.connect(path)
        db.executescript("""CREATE TABLE documents (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, kind TEXT, chars INTEGER,
            chunks_json TEXT, warnings TEXT DEFAULT '[]', digest TEXT DEFAULT '', loaded_at REAL);
            CREATE TABLE sessions (id TEXT PRIMARY KEY, title TEXT, created_at REAL, updated_at REAL, document_id INTEGER);
            CREATE TABLE messages (id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT, role TEXT, payload TEXT, created_at REAL);
            INSERT INTO sessions VALUES ('s1','Старая',1,1,NULL);""")
        db.commit()
        db.close()
        st = Storage(path)
        self.assertFalse(st.get_session("s1")["pinned"])


class SettingsVaultTests(unittest.TestCase):
    def test_key_is_encrypted_on_disk_and_read_back(self):
        path = os.path.join(tempfile.mkdtemp(), "c.json")
        s = Settings(path, vault=FakeVault())
        s.update({"api_key": "sk-secret-1234567890"})
        with open(path, encoding="utf-8") as fh:
            raw = fh.read()
        self.assertNotIn("sk-secret", raw)
        self.assertIn("api_key_enc", raw)
        self.assertEqual(Settings(path, vault=FakeVault()).api_key, "sk-secret-1234567890")
        self.assertTrue(s.public()["key_protected"])

    def test_plain_key_is_migrated(self):
        path = os.path.join(tempfile.mkdtemp(), "c.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"api_key": "sk-old-plain-key-123456"}, fh)
        s = Settings(path, vault=FakeVault())
        self.assertEqual(s.api_key, "sk-old-plain-key-123456")
        with open(path, encoding="utf-8") as fh:
            self.assertNotIn("sk-old-plain", fh.read())

    def test_undecryptable_key_means_no_key(self):
        path = os.path.join(tempfile.mkdtemp(), "c.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"api_key_enc": "garbage"}, fh)
        self.assertEqual(Settings(path, vault=FakeVault()).api_key, "")

    def test_without_vault_nothing_changes(self):
        path = os.path.join(tempfile.mkdtemp(), "c.json")
        s = Settings(path, vault=None)
        s.update({"api_key": "sk-secret-1234567890"})
        with open(path, encoding="utf-8") as fh:
            self.assertIn("sk-secret-1234567890", fh.read())
        self.assertFalse(s.public()["key_protected"])

    def test_scale_is_clamped(self):
        s = Settings(os.path.join(tempfile.mkdtemp(), "c.json"), vault=None)
        s.update({"scale": 3})
        self.assertEqual(s.public()["scale"], 1.5)
        s.update({"scale": 0.1})
        self.assertEqual(s.public()["scale"], 0.85)
        with self.assertRaises(AppError):
            s.update({"scale": "big"})

    def test_model_label_follows_a_new_model_id(self):
        s = Settings(os.path.join(tempfile.mkdtemp(), "c.json"), vault=None)
        s.update({"model_id": "openai/gpt-4o"})
        self.assertEqual(s.public()["model_label"], "gpt-4o")
        self.assertEqual(s.public()["model_id"], "openai/gpt-4o")


class ClaimsFileTests(unittest.TestCase):
    def test_txt_csv_and_header_column(self):
        self.assertEqual(read_claims_file("a.txt", "Один\r\n\r\nДва\n".encode("utf-8")), "Один\nДва")
        csv_data = "№;Утверждение;Результат\n1;Железо в гемоглобине;Да\n2;Кальций и кости;Нет\n".encode("utf-8-sig")
        self.assertEqual(read_claims_file("a.csv", csv_data), "Железо в гемоглобине\nКальций и кости")
        no_header = "1;Витамин C важен для коллагена\n2;Витамин D и кальций".encode("utf-8")
        self.assertEqual(read_claims_file("b.csv", no_header), "Витамин C важен для коллагена\nВитамин D и кальций")

    def test_xlsx_and_docx(self):
        from docx import Document
        from openpyxl import Workbook
        wb = Workbook()
        ws = wb.active
        ws.append(["Утверждение", "Комментарий"])
        ws.append(["Железо в гемоглобине", "x"])
        ws.append(["Кальций и кости", None])
        buf = io.BytesIO()
        wb.save(buf)
        self.assertEqual(read_claims_file("l.xlsx", buf.getvalue()), "Железо в гемоглобине\nКальций и кости")
        doc = Document()
        doc.add_paragraph("Первое утверждение")
        doc.add_paragraph("")
        doc.add_paragraph("Второе утверждение")
        buf = io.BytesIO()
        doc.save(buf)
        self.assertEqual(read_claims_file("l.docx", buf.getvalue()), "Первое утверждение\nВторое утверждение")

    def test_errors(self):
        with self.assertRaises(AppError) as c:
            read_claims_file("a.pdf", b"x")
        self.assertEqual(c.exception.code, "claims_file_unsupported")
        with self.assertRaises(AppError) as c:
            read_claims_file("a.txt", b"  \n \n")
        self.assertEqual(c.exception.code, "claims_file_empty")
        with self.assertRaises(AppError) as c:
            read_claims_file("a.txt", b"")
        self.assertEqual(c.exception.code, "empty_file")


class ExportTests(unittest.TestCase):
    MSGS = [
        {"id": 1, "role": "user", "text": "Витамин C участвует в синтезе коллагена"},
        {"id": 2, "role": "assistant", "verdict": "yes", "quote": "Витамин C участвует в синтезе коллагена.",
         "source_location": "Витамин C", "explanation": "Так сказано.", "note": "повторить"},
        {"id": 3, "role": "user", "kind": "batch", "text": "Проверка списка: 2", "claims": ["a", "b"]},
        {"id": 4, "role": "assistant", "kind": "batch", "items": [
            {"n": 1, "claim": "a", "verdict": "yes", "quote": "q", "source_location": "s"}, {"n": 2, "claim": "b", "verdict": "no"}]},
        {"id": 5, "role": "user", "kind": "explain", "text": "Что такое?"},
        {"id": 6, "role": "assistant", "kind": "explain", "text": "Объяснение\nвторой абзац",
         "citations": [{"quote": "цитата", "source_location": "стр. 1"}]},
    ]

    def test_pairing_and_single_answer(self):
        entries = exporters.entries_from_messages(self.MSGS)
        self.assertEqual(len(entries), 3)
        self.assertEqual(entries[0]["note"], "повторить")
        one = exporters.entries_from_messages(self.MSGS, message_id=4)
        self.assertEqual([e["id"] for e in one], [4])
        with self.assertRaises(AppError):
            exporters.entries_from_messages(self.MSGS, message_id=999)

    def test_docx_has_the_content(self):
        from docx import Document
        data = exporters.to_docx(exporters.entries_from_messages(self.MSGS), "Сессия", "Д.docx")
        doc = Document(io.BytesIO(data))
        text = "\n".join(p.text for p in doc.paragraphs)
        self.assertIn("Ответ: Да", text)
        self.assertIn("повторить", text)
        self.assertEqual(len(doc.tables), 1)
        self.assertEqual(doc.tables[0].rows[2].cells[2].text, "Нет")

    def test_pdf_is_valid_and_has_russian_text(self):
        if not exporters.find_fonts():
            self.skipTest("no Cyrillic font on this machine")
        import pypdfium2
        data = exporters.to_pdf(exporters.entries_from_messages(self.MSGS), "Сессия", "Д.docx")
        self.assertTrue(data.startswith(b"%PDF"))
        text = pypdfium2.PdfDocument(data)[0].get_textpage().get_text_range()
        self.assertIn("Витамин C участвует", text)

    def test_api_export_writes_file(self):
        tmp = tempfile.mkdtemp()
        api = Api(tmp)
        sid = api.bootstrap()["data"]["sessions"][0]["id"]
        api._storage.add_exchange(sid, {"text": "Вопрос"}, {"status": "answer", "verdict": "no"})
        target = os.path.join(tmp, "out.docx")
        api._save_path = lambda name, label, ext: target
        res = api.export_session(sid, "docx")
        self.assertTrue(res["ok"], res)
        self.assertTrue(os.path.getsize(target) > 1000)
        self.assertEqual(api.export_session(sid, "txt")["code"], "export_failed")
        self.assertEqual(api.export_session("nope", "docx")["code"], "session_gone")


class OcrTests(unittest.TestCase):
    def _blank_pdf(self, pages=2):
        from PIL import Image
        buf = io.BytesIO()
        imgs = [Image.new("RGB", (300, 300), "white") for _ in range(pages)]
        imgs[0].save(buf, "PDF", save_all=True, append_images=imgs[1:])
        return buf.getvalue()

    def test_scanned_pdf_is_recognised_when_ocr_works(self):
        calls = []

        def fake(data, pages, progress):
            calls.append(pages)
            return {0: "Витамин C участвует в синтезе коллагена в организме человека.",
                    1: "Железо входит в состав гемоглобина и переносит кислород."}

        parsed = parse_document("scan.pdf", self._blank_pdf(), None, ocr=fake)
        self.assertEqual(calls, [[0, 1]])
        self.assertEqual([s.page for s in parsed.segments], [1, 2])
        self.assertTrue(any("распознан автоматически" in w for w in parsed.warnings))

    def test_scanned_pdf_without_ocr_keeps_the_old_error(self):
        def broken(data, pages, progress):
            raise RuntimeError("no OCR here")

        with self.assertRaises(AppError) as c:
            parse_document("scan.pdf", self._blank_pdf(), None, ocr=broken)
        self.assertEqual(c.exception.code, "scanned_pdf")
        with self.assertRaises(AppError) as c:
            parse_document("scan.pdf", self._blank_pdf(), None, ocr=lambda d, p, pr: {0: "ab", 1: ""})
        self.assertEqual(c.exception.code, "scanned_pdf")


class LocateQuoteAndViewTests(unittest.TestCase):
    CHUNKS = [{"label": "Введение", "text": "Первый абзац."},
              {"label": "Витамины", "text": "Витамин C (аскорбиновая кислота) участвует в синтезе  коллагена. Дальше текст."}]

    def test_locate(self):
        hit = locate_quote(self.CHUNKS, "«Витамин C (аскорбиновая кислота) участвует в синтезе коллагена»")
        self.assertEqual(hit["chunk"], 1)
        a, b = hit["ranges"][0]
        self.assertTrue(self.CHUNKS[1]["text"][a:b].startswith("Витамин C"))
        self.assertTrue(self.CHUNKS[1]["text"][a:b].endswith("коллагена"))
        self.assertIsNone(locate_quote(self.CHUNKS, "этого нет в документе совсем"))
        self.assertIsNone(locate_quote(self.CHUNKS, "коротко"))

    def test_api_document_view(self):
        api = Api(tempfile.mkdtemp())
        chunks = [{"label": f"Часть {i}", "text": f"Раздел {i}. " + "слово " * 40} for i in range(30)]
        chunks[20]["text"] += " Железо входит в состав гемоглобина и переносит кислород."
        doc_id = api._storage.save_document("d.txt", "txt", chunks, [])
        res = api.document_view(doc_id, "Железо входит в состав гемоглобина")
        self.assertTrue(res["ok"])
        d = res["data"]
        self.assertEqual(d["total"], 30)
        self.assertEqual(d["highlight"]["chunk"], 20)
        self.assertIn(20, [c["i"] for c in d["chunks"]])
        self.assertLess(len(d["chunks"]), 30)
        nxt = api.document_view(doc_id, None, start=d["end"])["data"]
        self.assertEqual(nxt["chunks"][0]["i"], d["end"])
        self.assertEqual(api.document_view(9999)["code"], "no_document")


class UpdaterTests(unittest.TestCase):
    RELEASE = {"tag_name": "v1.2.0", "html_url": "https://github.com/x/y/releases/tag/v1.2.0", "body": "Новое",
               "assets": [{"name": "NutriChek.exe", "browser_download_url": "https://github.com/x/y/releases/download/v1.2.0/NutriChek.exe"},
                          {"name": "NutriChek-Setup.exe", "browser_download_url": "https://github.com/x/y/releases/download/v1.2.0/NutriChek-Setup.exe"}]}

    def test_versions(self):
        self.assertGreater(updater.parse_version("v1.10.0"), updater.parse_version("1.9.9"))
        self.assertEqual(updater.parse_version("v1.1"), (1, 1))
        self.assertEqual(updater.parse_version("garbage"), (0,))

    def test_available_and_asset_choice(self):
        info = updater.check("1.1.0", lambda url: self.RELEASE)
        self.assertTrue(info["available"])
        self.assertEqual(info["latest"], "1.2.0")
        # the app replaces its own exe, so the plain build is preferred over the installer
        self.assertTrue(info["asset_url"].endswith("NutriChek.exe"))
        self.assertFalse(info["asset_url"].endswith("NutriChek-Setup.exe"))
        self.assertTrue(info["setup_url"].endswith("NutriChek-Setup.exe"))

    def test_dmg_asset_is_found(self):
        release = dict(self.RELEASE, assets=[
            {"name": "NutriChek.dmg",
             "browser_download_url": "https://github.com/x/y/releases/download/v1.2.0/NutriChek.dmg"}])
        info = updater.check("1.1.0", lambda url: release)
        self.assertTrue(info["dmg_url"].endswith("NutriChek.dmg"))
        self.assertIsNone(info["asset_url"])      # no .exe in this release

    def test_up_to_date_and_untrusted_links(self):
        self.assertFalse(updater.check("1.2.0", lambda url: self.RELEASE)["available"])
        evil = dict(self.RELEASE, assets=[{"name": "NutriChek-Setup.exe", "browser_download_url": "https://evil.example/a.exe"}],
                    html_url="http://github.com/insecure")
        info = updater.check("1.0.0", lambda url: evil)
        self.assertIsNone(info["asset_url"])
        self.assertIsNone(info["page"])
        with self.assertRaises(AppError):
            updater.download("https://evil.example/a.exe")

    def test_no_release_and_network_errors(self):
        def not_found(url):
            raise urllib.error.HTTPError(url, 404, "nf", {}, None)

        self.assertFalse(updater.check("1.1.0", not_found)["available"])

        def down(url):
            raise OSError("offline")

        with self.assertRaises(AppError) as c:
            updater.check("1.1.0", down)
        self.assertEqual(c.exception.code, "update_failed")

    def test_download_falls_back_to_the_plain_link(self):
        api_url = "https://api.github.com/repos/x/y/releases/assets/1"
        plain = "https://github.com/x/y/releases/download/v1.2.0/NutriChek.exe"
        calls = []

        def fake(url, progress=None):
            calls.append(url)
            if url == api_url:
                raise OSError("TLS handshake failed")     # the asset endpoint is flaky now and then
            return os.path.join(tempfile.gettempdir(), "NutriChek.exe")

        with mock.patch.object(updater, "_download_one", fake):
            path = updater.download(api_url, alternatives=(plain,))
        self.assertTrue(path.endswith("NutriChek.exe"))
        self.assertEqual(calls, [api_url, plain])         # the API endpoint first, then the plain link

    def test_download_rejects_untrusted_links(self):
        with self.assertRaises(AppError):
            updater.download("https://evil.example/a.exe", alternatives=("http://github.com/x/y/a.exe",))

    def test_the_latest_tag_can_be_read_from_the_website_without_the_api(self):
        class Resp:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def geturl(self):
                return "https://github.com/lolrok26r-commits/nutrichek/releases/tag/v1.4.2"

        with mock.patch.object(updater, "urlopen", lambda *a, **k: Resp()):
            data = updater._latest_from_web()
        self.assertEqual(data["tag_name"], "v1.4.2")
        names = [a["name"] for a in data["assets"]]
        self.assertIn("NutriChek.exe", names)
        self.assertIn("NutriChek.dmg", names)
        self.assertTrue(all(a["browser_download_url"].startswith("https://github.com/") for a in data["assets"]))

    def test_a_rate_limited_api_falls_back_to_the_website(self):
        class Resp:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def geturl(self):
                return "https://github.com/lolrok26r-commits/nutrichek/releases/tag/v1.4.2"

        def limited(url):
            raise urllib.error.HTTPError(url, 403, "rate limit exceeded", None, None)

        with mock.patch.object(updater, "_fetch_json", limited), \
                mock.patch.object(updater, "urlopen", lambda *a, **k: Resp()):
            info = updater.check("1.3.91")
        self.assertEqual(info["latest"], "1.4.2")
        self.assertTrue(info["available"])
        self.assertTrue(info["asset_url"].startswith("https://github.com/"))

    def test_an_injected_failure_is_not_retried_on_the_web(self):
        def down(url):
            raise OSError("no network")

        with self.assertRaises(AppError):
            updater.check("1.1.0", down)

    def test_download_uses_a_hash_pinned_fallback_when_tls_fails(self):
        import hashlib
        api_url = "https://api.github.com/repos/x/y/releases/assets/1"
        payload = b"payload-bytes"
        sha = hashlib.sha256(payload).hexdigest()

        def fake(url, progress=None, insecure=False):
            if not insecure:
                raise OSError("TLS handshake failed")
            # a real download always lands in its own folder with this prefix (never in the temp dir itself)
            path = os.path.join(tempfile.mkdtemp(prefix=updater.UPDATE_DIR_PREFIX), "NutriChek.exe")
            with open(path, "wb") as fh:
                fh.write(payload)
            return path

        with mock.patch.object(updater, "_download_one", fake):
            path = updater.download(api_url, sha256=sha)
        self.assertEqual(updater._file_sha256(path), sha)

    def test_download_rejects_a_wrong_checksum(self):
        api_url = "https://api.github.com/repos/x/y/releases/assets/1"

        def fake(url, progress=None, insecure=False):  # noqa: ARG001
            path = os.path.join(tempfile.mkdtemp(prefix=updater.UPDATE_DIR_PREFIX), "NutriChek.exe")
            with open(path, "wb") as fh:
                fh.write(b"tampered")
            return path

        with mock.patch.object(updater, "_download_one", fake):
            with self.assertRaises(AppError):
                updater.download(api_url, sha256="0" * 64)

    def test_cleanup_never_touches_a_foreign_folder(self):
        """A bare file in the temp directory must not take the whole temp directory with it."""
        keep_dir = tempfile.mkdtemp()
        keep = os.path.join(keep_dir, "important.txt")
        with open(keep, "w", encoding="utf-8") as fh:
            fh.write("do not delete")
        updater._drop_folder(keep)
        self.assertTrue(os.path.exists(keep), "чужой каталог не должен удаляться")

        updater._drop_folder(os.path.join(tempfile.gettempdir(), "nc-some-file.bin"))
        self.assertTrue(os.path.isdir(tempfile.gettempdir()), "системный временный каталог должен остаться")
        shutil.rmtree(keep_dir, ignore_errors=True)

    def test_cleanup_removes_its_own_folder(self):
        path = os.path.join(tempfile.mkdtemp(prefix=updater.UPDATE_DIR_PREFIX), "NutriChek.exe")
        with open(path, "wb") as fh:
            fh.write(b"x")
        updater._drop_folder(path)
        self.assertFalse(os.path.exists(os.path.dirname(path)), "своя папка загрузки должна убираться")


class NetRetryTests(unittest.TestCase):
    def test_urlopen_retries_after_a_certificate_error(self):
        from backend import net

        class Resp:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        calls = {"n": 0}

        def fake(req, timeout=None, context=None):  # noqa: ARG001
            calls["n"] += 1
            if calls["n"] == 1:
                raise ssl.SSLCertVerificationError("unable to get local issuer certificate")
            return Resp()

        req = urllib.request.Request("https://api.github.com/repos/x/y/releases/assets/1")
        with mock.patch.object(net.urllib.request, "urlopen", fake), \
                mock.patch.object(net.time, "sleep", lambda *_: None):
            with net.urlopen(req, attempts=2) as got:
                self.assertIsInstance(got, Resp)
        self.assertGreaterEqual(calls["n"], 2)


class PinApiTests(unittest.TestCase):
    def test_pin_and_marks_through_api(self):
        api = Api(tempfile.mkdtemp())
        boot = api.bootstrap()["data"]
        sid = boot["sessions"][0]["id"]
        second = api.create_session()["data"]["id"]
        pinned = api.pin_session(sid, True)["data"]
        self.assertEqual(pinned[0]["id"], sid)
        api._storage.add_exchange(second, {"text": "Железо?"}, {"verdict": "yes", "quote": "Железо входит в состав гемоглобина"})
        mid = api.get_messages(second)["data"][1]["id"]
        self.assertTrue(api.set_mark(mid, True, "заметка")["ok"])
        self.assertEqual(api.list_bookmarks()["data"][0]["note"], "заметка")
        self.assertEqual(api.set_mark(99999, True)["code"], "internal")
        self.assertTrue(api.search_history("гемоглобина")["data"])
        self.assertEqual(api.get_stats()["data"]["yes"], 1)
        self.assertEqual(api.set_scale(1.2)["data"], 1.2)
        self.assertIn("ocr", boot["features"])


if __name__ == "__main__":
    unittest.main()
