"""Tests for 1.2: folders, the eye (visibility), scan marks, importing many files, file descriptions."""
import base64
import json
import os
import sqlite3
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import describe  # noqa: E402
from backend.api import Api  # noqa: E402
from backend.documents import LibraryIndex  # noqa: E402
from backend.errors import AppError  # noqa: E402
from backend.storage import Storage  # noqa: E402

TEXT_C = ("Витамины\n\nВитамин C\n\nВитамин C (аскорбиновая кислота) участвует в синтезе коллагена.\n\n"
          "Витамин D\n\nВитамин D способствует усвоению кальция в кишечнике.")
TEXT_FE = "Минералы\n\nЖелезо\n\nЖелезо входит в состав гемоглобина и переносит кислород по организму."
TEXT_OTHER = "Кулинария\n\nБорщ\n\nБорщ варят из свёклы, капусты и картофеля на мясном бульоне."


def b64(text):
    return base64.b64encode(text.encode("utf-8")).decode()


def chunks_of(text):
    parts = [p.strip() for p in text.split("\n\n") if p.strip()]
    return [{"label": parts[i], "text": parts[i + 1]} for i in range(1, len(parts) - 1, 2)] or [{"label": "A", "text": text}]


class ScanTests(unittest.TestCase):
    def index(self):
        docs = [{"id": 1, "name": "vit.txt"}, {"id": 2, "name": "min.txt"}, {"id": 3, "name": "food.txt"}]
        lists = [chunks_of(TEXT_C), chunks_of(TEXT_FE), chunks_of(TEXT_OTHER)]
        return LibraryIndex(docs, lists)

    def test_marks_hit_weak_none(self):
        idx = self.index()
        marks = idx.scan("Витамин D усваивает кальций в кишечнике", full_limit=10, retrieval_limit=5000)
        self.assertEqual(marks[1], "hit")
        self.assertEqual(marks[3], "none")
        self.assertIn(marks[2], ("none", "weak"))

    def test_weak_when_words_match_but_little(self):
        idx = self.index()
        marks = idx.scan("кислота в организме", full_limit=10, retrieval_limit=5000)
        self.assertNotEqual(marks[3], "hit")
        self.assertTrue(any(m != "none" for m in marks.values()))

    def test_single_file_keeps_plain_labels_and_many_get_file_names(self):
        one = LibraryIndex([{"id": 1, "name": "vit.txt"}], [chunks_of(TEXT_C)])
        self.assertEqual(one.chunks[0]["label"], "Витамин C")
        many = self.index()
        self.assertTrue(many.chunks[0]["label"].startswith("vit.txt · "))
        quote = "Железо входит в состав гемоглобина и переносит кислород"
        self.assertEqual(many.doc_for_quote(quote), 2)
        self.assertTrue(many.verify_quote(quote).startswith("min.txt · "))
        self.assertIsNone(many.doc_for_quote("такой цитаты нигде нет вообще"))


class FolderApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.api = Api(self.tmp)
        self.api._settings.update({"api_key": "sk-test-1234567890"})
        self.sid = self.api.bootstrap()["data"]["sessions"][0]["id"]

    def wait(self, fn, job, tries=200):
        for _ in range(tries):
            st = fn(job, self.sid)["data"]
            if st["state"] != "running":
                return st
            time.sleep(0.02)
        self.fail("job did not finish")

    def write(self, folder, name, text):
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, name)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        return path

    def test_import_many_files_reports_failures_and_goes_on(self):
        fid = self.api.create_folder("Лекции")["data"]["folder"]["id"]
        src = os.path.join(self.tmp, "src")
        paths = [self.write(src, "a.txt", TEXT_C), self.write(src, "b.txt", TEXT_FE),
                 self.write(src, "empty.txt", "   \n  "), self.write(src, "bad.xyz", "x")]
        self.api._dialog = lambda kind, **kw: paths
        res = self.api.pick_files(fid, self.sid)["data"]
        st = self.wait(self.api.import_status, res["job_id"])
        self.assertEqual((st["total"], st["done"], st["added"]), (4, 4, 2))
        self.assertEqual(sorted(f["name"] for f in st["failed"]), ["bad.xyz", "empty.txt"])
        self.assertTrue(all(f["error"] for f in st["failed"]))
        self.assertEqual([d["name"] for d in st["folders"][0]["documents"]], ["a.txt", "b.txt"])

    def test_cancelled_dialogs(self):
        self.api._dialog = lambda kind, **kw: None
        self.assertTrue(self.api.pick_files(None)["data"]["cancelled"])
        self.assertTrue(self.api.pick_disk_folder(None)["data"]["cancelled"])

    def test_disk_folder_becomes_a_library_folder_with_subfolders_flattened(self):
        root = os.path.join(self.tmp, "Витамины курс")
        self.write(root, "a.txt", TEXT_C)
        self.write(os.path.join(root, "часть 2"), "b.txt", TEXT_FE)
        self.write(root, "~$temp.docx", "lock file")
        self.write(root, "notes.md", "ignored")
        self.api._dialog = lambda kind, **kw: [root]
        res = self.api.pick_disk_folder(None, self.sid)["data"]
        st = self.wait(self.api.import_status, res["job_id"])
        folder = next(f for f in st["folders"] if f["id"] == res["folder_id"])
        self.assertEqual(folder["name"], "Витамины курс")
        self.assertEqual(sorted(d["name"] for d in folder["documents"]), ["a.txt", "b.txt"])

    def test_empty_disk_folder_is_reported(self):
        root = os.path.join(self.tmp, "пусто")
        os.makedirs(root)
        self.api._dialog = lambda kind, **kw: [root]
        self.assertEqual(self.api.pick_disk_folder(None)["code"], "parse_failed")

    def test_only_one_import_at_a_time(self):
        fid = self.api.create_folder("Лекции")["data"]["folder"]["id"]
        src = os.path.join(self.tmp, "src")
        paths = [self.write(src, f"f{i}.txt", TEXT_C + f"\n\nДополнение номер {i}: витамин B{i} нужен организму.") for i in range(30)]
        self.api._dialog = lambda kind, **kw: paths
        first = self.api.pick_files(fid)["data"]
        second = self.api.pick_files(fid)
        if not second["ok"]:
            self.assertEqual(second["code"], "import_busy")
        self.wait(self.api.import_status, first["job_id"])

    def test_descriptions_are_written_edited_and_never_overwritten(self):
        self.api._settings._data["name_files"] = False      # this test is about descriptions only
        fid = self.api.create_folder("Лекции")["data"]["folder"]["id"]
        for name, text in (("a.txt", TEXT_C), ("b.txt", TEXT_FE)):
            self.api.load_document_bytes(name, b64(text), fid)
        calls = []

        def chat(messages, max_tokens=0, **kw):
            calls.append(messages[1]["content"])
            word = "витамины" if "Витамин" in messages[1]["content"] else "железо"
            return json.dumps({"description": f"Файл про {word}", "keywords": [word, "Питание", word]}, ensure_ascii=False)

        self.api._ai.chat = chat
        job = self.api.describe_folder(fid, self.sid)["data"]
        self.assertEqual(job["total"], 2)
        st = self.wait(self.api.describe_status, job["job_id"])
        self.assertEqual((st["state"], st["added"], st["failed"]), ("done", 2, 0))
        docs = {d["name"]: d for d in st["folders"][0]["documents"]}
        self.assertEqual(docs["a.txt"]["description"], "Файл про витамины")
        self.assertEqual(docs["a.txt"]["keywords"], "витамины, питание")
        self.assertEqual(docs["a.txt"]["described"], 1)
        self.assertIn("FILE NAME: a.txt", calls[0] if "a.txt" in calls[0] else calls[1])

        edited = self.api.set_document_meta(docs["a.txt"]["id"], "Моё описание", "мои, слова", self.sid)["data"]
        self.assertEqual(next(d for d in edited["folders"][0]["documents"] if d["name"] == "a.txt")["described"], 2)
        again = self.api.describe_folder(fid, self.sid)["data"]
        self.assertEqual(again["total"], 0)                      # both files already have descriptions
        final = self.wait(self.api.describe_status, again["job_id"])
        self.assertEqual(final["added"], 0)
        a = next(d for d in final["folders"][0]["documents"] if d["name"] == "a.txt")
        self.assertEqual(a["description"], "Моё описание")

    def test_description_errors_do_not_stop_other_files_and_bad_key_stops_all(self):
        fid = self.api.create_folder("Лекции")["data"]["folder"]["id"]
        for i in range(4):
            self.api.load_document_bytes(f"f{i}.txt", b64(TEXT_C + f"\n\nДополнение номер {i}: витамин B{i} нужен организму."), fid)

        def junk(messages, max_tokens=0, **kw):
            return "not json at all"

        self.api._ai.chat = junk
        st = self.wait(self.api.describe_status, self.api.describe_folder(fid, self.sid)["data"]["job_id"])
        self.assertEqual((st["added"], st["failed"]), (0, 4))
        self.assertEqual(st["state"], "done")

        def refused(messages, max_tokens=0, **kw):
            from backend.errors import err
            raise err("invalid_key")

        self.api._ai.chat = refused
        st = self.wait(self.api.describe_status, self.api.describe_folder(fid, self.sid)["data"]["job_id"])
        self.assertEqual(st["state"], "cancelled")
        self.assertTrue(st["stopped"])

    def test_describe_needs_a_key_and_a_folder(self):
        self.assertEqual(self.api.describe_folder(9999)["code"], "no_folder")
        fid = self.api.create_folder("Лекции")["data"]["folder"]["id"]
        self.api._settings._data["api_key"] = ""
        self.assertEqual(self.api.describe_folder(fid)["code"], "no_key")

    def test_ask_event_carries_scan_marks_and_answer_stores_them(self):
        events = []
        self.api._emit = lambda event, **p: events.append((event, p))
        fid = self.api.create_folder("Все")["data"]["folder"]["id"]
        for name, text in (("vit.txt", TEXT_C), ("min.txt", TEXT_FE), ("food.txt", TEXT_OTHER)):
            self.api.load_document_bytes(name, b64(text), fid)
        quote = "Витамин D способствует усвоению кальция в кишечнике."
        self.api._ai.chat = lambda messages, max_tokens=0, **kw: json.dumps(
            {"status": "answer", "verdict": "yes", "quote": quote}, ensure_ascii=False)
        res = self.api.ask(self.sid, "Витамин D усваивает кальций?")["data"]
        scans = [p for e, p in events if e == "scan"]
        self.assertEqual(len(scans), 1)
        self.assertEqual(scans[0]["session_id"], self.sid)
        vit = next(d["id"] for d in self.api.list_documents()["data"] if d["name"] == "vit.txt")
        self.assertIn(vit, scans[0]["hit"])
        self.assertEqual(res["scan"]["hit"], scans[0]["hit"])
        self.assertEqual(res["document_id"], vit)
        stored = self.api.get_messages(self.sid)["data"][1]
        self.assertEqual(stored["scan"]["seen"], res["scan"]["seen"])
        self.api._ai.chat = lambda messages, max_tokens=0, **kw: json.dumps(
            {"status": "answer", "text": "Витамин D помогает усваивать кальций.", "citations": [{"quote": quote}]},
            ensure_ascii=False)
        explained = self.api.explain_question(self.sid, "Расскажи про витамин D")["data"]
        self.assertEqual(explained["document_id"], vit)
        self.assertEqual(explained["citations"][0]["document_id"], vit)
        self.assertIn(vit, explained["scan"]["hit"])

    def test_batch_items_know_their_file(self):
        fid = self.api.create_folder("Все")["data"]["folder"]["id"]
        for name, text in (("vit.txt", TEXT_C), ("min.txt", TEXT_FE)):
            self.api.load_document_bytes(name, b64(text), fid)
        q_fe = "Железо входит в состав гемоглобина и переносит кислород по организму."
        self.api._ai.chat = lambda messages, max_tokens=0, **kw: json.dumps(
            {"results": [{"id": 1, "verdict": "yes", "quote": q_fe}]}, ensure_ascii=False)
        job = self.api.start_batch(self.sid, "Железо в гемоглобине")["data"]["job_id"]
        for _ in range(100):
            st = self.api.batch_status(job)["data"]
            if st["state"] != "running":
                break
            time.sleep(0.03)
        item = st["items"][0]
        mins = next(d["id"] for d in self.api.list_documents()["data"] if d["name"] == "min.txt")
        self.assertEqual(item["document_id"], mins)
        self.assertTrue(item["source_location"].startswith("min.txt · "))


class StorageFolderTests(unittest.TestCase):
    def test_old_documents_land_in_the_default_folder(self):
        path = os.path.join(tempfile.mkdtemp(), "old.db")
        db = sqlite3.connect(path)
        db.executescript("""CREATE TABLE documents (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, kind TEXT, chars INTEGER,
            chunks_json TEXT, warnings TEXT DEFAULT '[]', digest TEXT DEFAULT '', loaded_at REAL);
            CREATE TABLE sessions (id TEXT PRIMARY KEY, title TEXT, created_at REAL, updated_at REAL, document_id INTEGER);
            CREATE TABLE messages (id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT, role TEXT, payload TEXT, created_at REAL);
            INSERT INTO documents (name, kind, chars, chunks_json, loaded_at) VALUES ('v.txt','txt',5,'[{"label":"A","text":"Первый фрагмент документа"}]',1);
            INSERT INTO sessions VALUES ('s1','Старая',1,1,1);""")
        db.commit()
        db.close()
        st = Storage(path)
        lib = st.list_library("s1")
        self.assertEqual([f["name"] for f in lib], ["Без папки"])
        doc = lib[0]["documents"][0]
        self.assertEqual(doc["name"], "v.txt")
        self.assertTrue(doc["lead"].startswith("Первый"))
        self.assertTrue(lib[0]["visible"])
        self.assertEqual([d["id"] for d in st.visible_documents("s1")], [doc["id"]])
        Storage(path)                                            # opening twice does not duplicate anything
        self.assertEqual(len(st.list_library("s1")), 1)

    def test_deleting_folder_or_session_cleans_the_eye_table(self):
        st = Storage(os.path.join(tempfile.mkdtemp(), "t.db"))
        s1 = st.create_session()["id"]
        f = st.create_folder("A")["id"]
        st.set_folder_visible(s1, f, False)
        self.assertEqual(st.closed_folders(s1), {f})
        st.set_folder_visible(s1, f, False)                      # closing twice is harmless
        st.set_folder_visible(s1, f, True)
        self.assertEqual(st.closed_folders(s1), set())
        st.set_folder_visible(s1, f, False)
        st.delete_folder(f)
        self.assertEqual(st.closed_folders(s1), set())

    def test_lead_is_the_first_real_text(self):
        st = Storage(os.path.join(tempfile.mkdtemp(), "t.db"))
        f = st.create_folder("A")["id"]
        did = st.save_document("x.txt", "txt", [{"label": "Заголовок", "text": "кр"},
                                               {"label": "Раздел", "text": "Здесь начинается настоящий текст файла."}], [], f)
        self.assertEqual(st.document_info(did)["lead"], "Здесь начинается настоящий текст файла.")


class DescribeModuleTests(unittest.TestCase):
    def test_keywords_are_cleaned_and_limited(self):
        chat = lambda m, max_tokens=0: json.dumps({"description": "  Коротко   о важном ", "keywords": ["A", "a", " B ", "", "x" * 50] + list("cdefghij")})
        desc, kw = describe.describe_document("f.txt", chunks_of(TEXT_C), chat)
        self.assertEqual(desc, "Коротко о важном")
        self.assertEqual(kw.split(", ")[:3], ["a", "b", "c"])
        self.assertEqual(len(kw.split(", ")), describe.MAX_KEYWORDS)

    def test_unusable_reply_raises(self):
        with self.assertRaises(AppError):
            describe.describe_document("f.txt", chunks_of(TEXT_C), lambda m, max_tokens=0: "no")
        with self.assertRaises(AppError):
            describe.describe_document("f.txt", chunks_of(TEXT_C), lambda m, max_tokens=0: '{"description": "", "keywords": []}')

    def test_keyword_match_helper(self):
        doc = {"name": "урок7.docx", "description": "Витамины группы B", "keywords": "тиамин, рибофлавин", "lead": ""}
        self.assertTrue(describe.matches_keywords(doc, ["тиамин", "витамины"]))
        self.assertFalse(describe.matches_keywords(doc, ["железо"]))


if __name__ == "__main__":
    unittest.main()
