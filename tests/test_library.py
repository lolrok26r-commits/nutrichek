"""Reasoning/usage, explanation mode, document library, parallel sessions, Word export. Offline."""
import base64
import io
import json
import os
import sqlite3
import sys
import tempfile
import threading
import time
import types
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.ai_client import AiClient, Usage  # noqa: E402
from backend.api import Api  # noqa: E402
from backend.batch import items_to_docx  # noqa: E402
from backend.documents import DocumentIndex, build_chunks, parse_document  # noqa: E402
from backend.engine import answer_open, validate_open  # noqa: E402
from backend.errors import AppError  # noqa: E402
from backend.settings import Settings  # noqa: E402
from backend.storage import Storage  # noqa: E402

TEXT_A = (
    "Витамины\n\nВитамин D\n\nВитамин D способствует усвоению кальция в кишечнике. "
    "Недостаток витамина D приводит к размягчению костей."
)
TEXT_B = "Минералы\n\nЖелезо\n\nЖелезо входит в состав гемоглобина и переносит кислород по организму."
QUOTE_A = "Витамин D способствует усвоению кальция в кишечнике."
QUOTE_B = "Железо входит в состав гемоглобина и переносит кислород по организму."


def b64(text):
    return base64.b64encode(text.encode()).decode()


def index_of(text):
    return DocumentIndex(build_chunks(parse_document("a.txt", text.encode()).segments))


# --------------------------------------------------------------- fake SDK
class FakeCompletions:
    def __init__(self, handler):
        self.handler = handler
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return self.handler(kwargs)


def fake_response(text, finish="stop", prompt=100, completion=40, reasoning=25):
    usage = types.SimpleNamespace(
        prompt_tokens=prompt, completion_tokens=completion,
        completion_tokens_details=types.SimpleNamespace(reasoning_tokens=reasoning),
    )
    choice = types.SimpleNamespace(message=types.SimpleNamespace(content=text), finish_reason=finish)
    return types.SimpleNamespace(choices=[choice], usage=usage)


class BadRequest(Exception):
    status_code = 400


def make_ai(handler):
    settings = Settings(os.path.join(tempfile.mkdtemp(), "c.json"))
    settings.update({"api_key": "sk-secret-1234567890"})
    ai = AiClient(settings)
    completions = FakeCompletions(handler)
    ai._client = lambda *a, **k: types.SimpleNamespace(chat=types.SimpleNamespace(completions=completions))
    return ai, completions


class AiClientTests(unittest.TestCase):
    def test_reasoning_effort_and_usage(self):
        ai, comp = make_ai(lambda kw: fake_response("{}"))
        usage = Usage()
        ai.chat([{"role": "user", "content": "x"}], reasoning=False, usage=usage)
        ai.chat([{"role": "user", "content": "x"}], reasoning=True, usage=usage)
        self.assertEqual(comp.calls[0]["extra_body"], {"reasoning_effort": "low"})
        self.assertEqual(comp.calls[1]["extra_body"], {"reasoning_effort": "high"})
        self.assertEqual(usage.as_dict(), {"prompt": 200, "completion": 80, "reasoning": 50, "total": 280})

    def test_falls_back_when_service_rejects_the_parameter(self):
        def handler(kw):
            if "extra_body" in kw:
                raise BadRequest("Unknown parameter: reasoning_effort")
            return fake_response("ok")

        ai, comp = make_ai(handler)
        self.assertEqual(ai.chat([{"role": "user", "content": "x"}]), "ok")
        self.assertEqual(len(comp.calls), 2)
        ai.chat([{"role": "user", "content": "x"}])          # remembered: no extra_body any more
        self.assertNotIn("extra_body", comp.calls[-1])
        self.assertEqual(len(comp.calls), 3)

    def test_empty_answer_after_thinking_is_reported(self):
        ai, _ = make_ai(lambda kw: fake_response("", finish="length"))
        with self.assertRaises(AppError) as ctx:
            ai.chat([{"role": "user", "content": "x"}])
        self.assertEqual(ctx.exception.code, "truncated")

    def test_bound_triples_the_budget_for_thinking(self):
        ai, comp = make_ai(lambda kw: fake_response("{}"))
        ai.bound(reasoning=False)([{"role": "user", "content": "x"}])
        ai.bound(reasoning=True)([{"role": "user", "content": "x"}], max_tokens=4000)
        self.assertEqual(comp.calls[0]["max_tokens"], 3000)
        self.assertEqual(comp.calls[1]["max_tokens"], 12000)


# ------------------------------------------------------------ open question
class OpenModeTests(unittest.TestCase):
    def setUp(self):
        self.index = index_of(TEXT_A)
        self.settings = Settings(os.path.join(tempfile.mkdtemp(), "c.json"))

    def test_unverifiable_quotes_are_dropped(self):
        obj = {"status": "answer", "text": "Витамин D помогает усваивать кальций.",
               "citations": [{"quote": QUOTE_A}, {"quote": "Придуманная цитата, которой нет."}, QUOTE_A]}
        clean, _ = validate_open(obj, self.index)
        self.assertEqual(len(clean["citations"]), 1)
        self.assertTrue(clean["cited"])
        self.assertIn("Витамин D", clean["citations"][0]["source_location"])

    def test_answer_without_any_verified_quote_is_marked(self):
        clean, _ = validate_open({"status": "answer", "text": "Рассказ.", "citations": [{"quote": "нет такого текста вообще"}]}, self.index)
        self.assertFalse(clean["cited"])
        self.assertEqual(clean["citations"], [])

    def test_not_found_and_bad_input(self):
        clean, _ = validate_open({"status": "not_found", "text": "В документе этого нет.", "citations": [{"quote": QUOTE_A}]}, self.index)
        self.assertEqual(clean["citations"], [])
        self.assertIsNone(validate_open({"status": "maybe", "text": "x"}, self.index)[0])
        self.assertIsNone(validate_open({"status": "answer", "text": " "}, self.index)[0])

    def test_one_repair_then_error(self):
        replies = ["не json", json.dumps({"status": "answer", "text": "Кальций.", "citations": [{"quote": QUOTE_A}]}, ensure_ascii=False)]
        calls = []

        def chat(messages, max_tokens=0):
            calls.append(len(messages))
            return replies[min(len(calls) - 1, 1)]

        self.assertEqual(answer_open("Для чего витамин D?", self.index, self.settings, chat)["status"], "answer")
        self.assertEqual(calls, [2, 4])
        with self.assertRaises(AppError):
            answer_open("?", self.index, self.settings, lambda m, max_tokens=0: "мусор")

    def test_general_question_on_a_large_document_gets_the_beginning(self):
        chunks = [{"label": f"Фрагмент {i}", "text": f"Раздел {i}. " + "слово " * 300} for i in range(60)]
        index = DocumentIndex(chunks)
        ctx = index.build_context("о чём этот документ", 1000, 20000, head_fallback=True)
        self.assertTrue(ctx.partial)
        self.assertEqual(ctx.indices[0], 0)
        self.assertGreater(len(ctx.indices), 3)
        self.assertEqual(index.build_context("о чём этот документ", 1000, 20000).indices, [])


# ------------------------------------------------------------------ library
class LibraryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.api = Api(self.tmp)
        self.api._settings.update({"api_key": "sk-secret-1234567890"})
        self.s1 = self.api.bootstrap()["data"]["sessions"][0]["id"]

    def echo_model(self, record):
        """Answers 'yes' with a quote from whichever document the context holds."""
        def chat(messages, max_tokens=0, **kw):
            context = messages[1]["content"]
            record.append(context)
            quote = QUOTE_A if "Витамин D" in context else QUOTE_B
            if kw.get("usage") is not None:
                kw["usage"].add(120, 30, 10)
            return json.dumps({"status": "answer", "verdict": "yes", "quote": quote}, ensure_ascii=False)
        return chat

    def test_each_session_uses_its_own_document(self):
        first_id = self.api.load_document_bytes("a.txt", b64(TEXT_A), self.s1)["data"]["document"]["id"]
        s2 = self.api.create_session(self.s1)["data"]
        self.assertEqual(s2["document_id"], first_id)  # a new session inherits the document
        docs = self.api.load_document_bytes("b.txt", b64(TEXT_B), s2["id"])["data"]["documents"]
        self.assertEqual(len(docs), 2)
        seen = []
        self.api._ai.chat = self.echo_model(seen)
        self.assertTrue(self.api.ask(self.s1, "Витамин D и кальций?")["ok"])
        self.assertTrue(self.api.ask(s2["id"], "Железо и кислород?")["ok"])
        self.assertIn("Витамин D", seen[0])
        self.assertNotIn("Железо", seen[0])
        self.assertIn("Железо", seen[1])
        self.assertNotIn("Витамин D", seen[1])

    def test_same_file_is_stored_once_and_new_session_inherits(self):
        first = self.api.load_document_bytes("a.txt", b64(TEXT_A), self.s1)["data"]
        again = self.api.load_document_bytes("a-copy.txt", b64(TEXT_A), self.s1)["data"]
        self.assertEqual(first["document"]["id"], again["document"]["id"])
        self.assertEqual(len(again["documents"]), 1)
        self.assertEqual(again["documents"][0]["name"], "a-copy.txt")
        s2 = self.api.create_session(self.s1)["data"]
        self.assertEqual(s2["document_id"], first["document"]["id"])

    def test_select_and_remove(self):
        a = self.api.load_document_bytes("a.txt", b64(TEXT_A), self.s1)["data"]["document"]["id"]
        b = self.api.load_document_bytes("b.txt", b64(TEXT_B), None)["data"]["document"]["id"]
        self.assertEqual(self.api.select_document(self.s1, b)["data"]["document_id"], b)
        self.assertEqual(self.api.select_document(self.s1, 9999)["code"], "no_document")
        res = self.api.remove_document(b)["data"]
        self.assertEqual([d["id"] for d in res["documents"]], [a])
        self.assertIsNone(res["sessions"][0]["document_id"])
        self.assertEqual(self.api.ask(self.s1, "Железо?")["code"], "no_document")

    def test_answer_carries_document_name_usage_and_reasoning_flag(self):
        self.api.load_document_bytes("a.txt", b64(TEXT_A), self.s1)
        seen = []
        self.api._ai.chat = self.echo_model(seen)
        res = self.api.ask(self.s1, "Витамин D и кальций?", {"reasoning": True})["data"]
        self.assertEqual(res["document"], "a.txt")
        self.assertTrue(res["reasoning"])
        self.assertEqual(res["usage"], {"prompt": 120, "completion": 30, "reasoning": 10, "total": 150})
        stored = self.api.get_messages(self.s1)["data"][1]
        self.assertEqual(stored["usage"]["total"], 150)

    def test_explain_question_is_stored_with_citations(self):
        self.api.load_document_bytes("a.txt", b64(TEXT_A), self.s1)
        reply = json.dumps({"status": "answer", "text": "Витамин D помогает усваивать кальций.",
                            "citations": [{"quote": QUOTE_A}, {"quote": "выдумано выдумано"}]}, ensure_ascii=False)
        self.api._ai.chat = lambda messages, max_tokens=0, **kw: reply
        res = self.api.explain_question(self.s1, "Объясни про витамин D")["data"]
        self.assertEqual(res["kind"], "explain")
        self.assertEqual(len(res["citations"]), 1)
        self.assertEqual(res["session"]["title"], "Объясни про витамин D")
        history = self.api.get_messages(self.s1)["data"]
        self.assertEqual(history[0]["kind"], "explain")
        self.assertEqual(history[1]["citations"][0]["quote"], QUOTE_A)

    def test_two_sessions_can_wait_for_the_model_at_the_same_time(self):
        self.api.load_document_bytes("a.txt", b64(TEXT_A), self.s1)
        s2 = self.api.create_session(self.s1)["data"]["id"]
        active, peak, lock = [0], [0], threading.Lock()

        def chat(messages, max_tokens=0, **kw):
            with lock:
                active[0] += 1
                peak[0] = max(peak[0], active[0])
            time.sleep(0.25)
            with lock:
                active[0] -= 1
            return json.dumps({"status": "answer", "verdict": "yes", "quote": QUOTE_A}, ensure_ascii=False)

        self.api._ai.chat = chat
        results = []
        threads = [threading.Thread(target=lambda sid=sid: results.append(self.api.ask(sid, "Витамин D и кальций?")))
                   for sid in (self.s1, s2)]
        started = time.time()
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertTrue(all(r["ok"] for r in results))
        self.assertEqual(peak[0], 2)
        self.assertLess(time.time() - started, 0.45)
        for sid in (self.s1, s2):
            self.assertEqual(len(self.api.get_messages(sid)["data"]), 2)

    def test_deleting_a_session_during_a_question_is_harmless(self):
        self.api.load_document_bytes("a.txt", b64(TEXT_A), self.s1)
        s2 = self.api.create_session(self.s1)["data"]["id"]

        def chat(messages, max_tokens=0, **kw):
            self.api.delete_session(s2)
            return json.dumps({"status": "answer", "verdict": "no"})

        self.api._ai.chat = chat
        res = self.api.ask(s2, "Что-то?")
        self.assertEqual(res["code"], "session_gone")

    def test_batch_saves_document_usage_and_survives_session_delete(self):
        self.api.load_document_bytes("a.txt", b64(TEXT_A), self.s1)
        gate = threading.Event()

        def chat(messages, max_tokens=0, **kw):
            gate.wait(2)
            kw["usage"].add(50, 10, 0)
            return json.dumps({"results": [{"id": 1, "verdict": "no", "quote": None}]})

        self.api._ai.chat = chat
        job = self.api.start_batch(self.s1, "Что-то")["data"]["job_id"]
        running = self.api.running_batch(self.s1)["data"]
        self.assertEqual(running["job_id"], job)
        self.assertEqual(running["claims"], ["Что-то"])
        gate.set()
        for _ in range(100):
            st = self.api.batch_status(job)["data"]
            if st["state"] != "running":
                break
            time.sleep(0.02)
        self.assertEqual(st["state"], "done")
        self.assertEqual(st["usage"]["total"], 60)
        self.assertIsNone(self.api.running_batch(self.s1)["data"])
        self.assertEqual(self.api.get_messages(self.s1)["data"][1]["document"], "a.txt")

        gate.clear()
        job2 = self.api.start_batch(self.s1, "Ещё")["data"]["job_id"]
        self.api.delete_session(self.s1)       # cancels the job and removes the session
        gate.set()
        for _ in range(100):
            st = self.api.batch_status(job2)["data"]
            if st["state"] != "running":
                break
            time.sleep(0.02)
        self.assertNotEqual(st["state"], "running")


class MigrationTests(unittest.TestCase):
    def test_single_document_database_is_migrated(self):
        path = os.path.join(tempfile.mkdtemp(), "old.db")
        db = sqlite3.connect(path)
        db.executescript("""
            CREATE TABLE sessions (id TEXT PRIMARY KEY, title TEXT NOT NULL, created_at REAL NOT NULL, updated_at REAL NOT NULL);
            CREATE TABLE messages (id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE, role TEXT NOT NULL, payload TEXT NOT NULL, created_at REAL NOT NULL);
            CREATE TABLE document (id INTEGER PRIMARY KEY CHECK (id = 1), name TEXT NOT NULL, kind TEXT NOT NULL, chars INTEGER NOT NULL, chunks_json TEXT NOT NULL, warnings TEXT NOT NULL DEFAULT '[]', loaded_at REAL NOT NULL);
        """)
        chunks = [{"label": "Фрагмент 1", "text": TEXT_A}]
        db.execute("INSERT INTO sessions VALUES ('s1','Старая сессия',1,1)")
        db.execute("INSERT INTO messages (session_id, role, payload, created_at) VALUES ('s1','user','{\"text\":\"вопрос\"}',1)")
        db.execute("INSERT INTO document VALUES (1,'старый.txt','txt',?,?, '[]', 5)", (len(TEXT_A), json.dumps(chunks, ensure_ascii=False)))
        db.commit()
        db.close()

        st = Storage(path)
        docs = st.list_documents()
        self.assertEqual([d["name"] for d in docs], ["старый.txt"])
        self.assertEqual(st.get_session("s1")["document_id"], docs[0]["id"])
        self.assertEqual(st.get_messages("s1")[0]["text"], "вопрос")
        self.assertIsNotNone(st.load_chunks(docs[0]["id"]))
        st.close()
        Storage(path).close()   # opening again is a no-op


class WordExportTests(unittest.TestCase):
    def test_docx_table(self):
        from docx import Document

        items = [
            {"n": 1, "claim": "Витамин D и кальций", "verdict": "yes", "quote": QUOTE_A, "source_location": "Стр. 3", "explanation": "Помогает."},
            {"n": 2, "claim": "Магний", "verdict": "no", "explanation": "Нет в документе."},
            {"n": 3, "claim": "Цинк", "verdict": "error", "error": "Ошибка текста"},
        ]
        doc = Document(io.BytesIO(items_to_docx(items, "a.txt")))
        table = doc.tables[0]
        self.assertEqual(len(table.rows), 4)
        self.assertEqual(table.rows[1].cells[2].text, "Да")
        self.assertIn("Стр. 3", table.rows[1].cells[3].text)
        self.assertEqual(table.rows[3].cells[4].text, "Ошибка текста")
        self.assertIn("a.txt", "\n".join(p.text for p in doc.paragraphs))


if __name__ == "__main__":
    unittest.main()
