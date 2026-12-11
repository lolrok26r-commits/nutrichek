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


def fake_response(text, finish="stop", prompt=100, completion=40, reasoning=25, cost=None):
    usage = types.SimpleNamespace(
        prompt_tokens=prompt, completion_tokens=completion,
        completion_tokens_details=types.SimpleNamespace(reasoning_tokens=reasoning),
    )
    if cost is not None:
        usage.cost_rub = cost                       # polza.ai reports the real rouble price of the call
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
        self.assertEqual(usage.as_dict(), {"prompt": 200, "completion": 80, "reasoning": 50, "total": 280, "cost": 0.0})

    def test_reported_price_beats_the_token_math(self):
        ai, _comp = make_ai(lambda kw: fake_response("{}", cost=0.00346844))
        seen = []
        ai.on_usage = lambda *args: seen.append(args)
        usage = Usage()
        ai.chat([{"role": "user", "content": "x"}], usage=usage)
        self.assertAlmostEqual(usage.as_dict()["cost"], 0.00346844, places=6)
        self.assertAlmostEqual(seen[0][3], 0.00346844, places=6)     # (prompt, completion, reasoning, cost)

    def test_ledger_prefers_the_reported_price(self):
        from backend.usage import UsageLedger, _day
        led = UsageLedger(os.path.join(tempfile.mkdtemp(), "usage.json"))
        led.add(1000, 500, price_in=100.0, price_out=100.0, cost=0.7)
        self.assertAlmostEqual(led.data()[_day()]["rub"], 0.7, places=6)
        led.add(1000, 500, price_in=100.0, price_out=100.0)          # no exact price: the token math is used
        self.assertAlmostEqual(led.data()[_day()]["rub"], 0.7 + 0.15, places=6)

    def test_polza_uses_native_reasoning_object(self):
        ai, comp = make_ai(lambda kw: fake_response("{}"))
        ai.settings.update({"base_url": "https://polza.ai/api/v1"})
        ai.chat([{"role": "user", "content": "x"}], reasoning=False)
        ai.chat([{"role": "user", "content": "x"}], reasoning=True)
        self.assertEqual(comp.calls[0]["extra_body"], {"reasoning": {"effort": "low"}})
        self.assertEqual(comp.calls[1]["extra_body"], {"reasoning": {"effort": "high"}})

    def test_balance_is_read_when_the_service_exposes_it(self):
        from unittest import mock
        settings = Settings(os.path.join(tempfile.mkdtemp(), "c.json"))
        settings.update({"api_key": "k", "base_url": "https://polza.ai/api/v1"})
        ai = AiClient(settings)
        payloads = {
            "https://polza.ai/api/v1/balance": {"amount": "223.68", "available": "223.68", "spentAmount": "16.31"},
            "https://polza.ai/api/v1/key": {"limit": 1000, "limit_remaining": 984.48, "limit_reset": "monthly"},
        }

        class Resp:
            def __init__(self, body): self._b = body
            def read(self): return self._b
            def __enter__(self): return self
            def __exit__(self, *a): return False

        with mock.patch("backend.ai_client.urllib.request.urlopen",
                        lambda req, **k: Resp(json.dumps(payloads[req.full_url]).encode("utf-8"))):
            b = ai.balance()
        self.assertAlmostEqual(b["available"], 223.68, places=2)
        self.assertEqual(b["currency"], "RUB")
        self.assertAlmostEqual(b["limit_remaining"], 984.48, places=2)

    def test_balance_is_none_for_other_services(self):
        settings = Settings(os.path.join(tempfile.mkdtemp(), "c.json"))
        settings.update({"api_key": "k", "base_url": "https://api.example.com/v1"})
        self.assertIsNone(AiClient(settings).balance())

    def test_model_prices_from_the_catalogue(self):
        import backend.ai_client as ac

        ai, _ = make_ai(lambda kw: fake_response("{}"))
        ai.settings.update({"base_url": "https://polza.ai/api/v1", "model_id": "openai/gpt-4o-mini"})
        payload = {"data": [
            {"id": "other/model"},
            {"id": "openai/gpt-4o-mini", "top_provider": {"pricing": {
                "prompt_per_million": "18.35662500",
                "completion_per_million": "73.42650000",
                "currency": "RUB"}}},
        ]}

        class Resp:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self):
                return json.dumps(payload).encode("utf-8")

        original = ac.urllib.request.urlopen
        ac.urllib.request.urlopen = lambda *a, **k: Resp()
        try:
            r = ai.model_prices()
        finally:
            ac.urllib.request.urlopen = original
        self.assertAlmostEqual(r["in"], 18.3566, places=3)
        self.assertAlmostEqual(r["out"], 73.4265, places=3)
        self.assertEqual(r["currency"], "RUB")

    def test_model_prices_understand_per_token_and_per_1k(self):
        import backend.ai_client as ac

        ai, _ = make_ai(lambda kw: fake_response("{}"))
        ai.settings.update({"base_url": "https://api.zveno.ai/v1", "model_id": "deepseek/deepseek-v4.1-flash"})
        payload = {"data": [{"id": "deepseek/deepseek-v4.1-flash",
                             "pricing": {"prompt": "0.0000097238596", "completion": "0.0000637947054"},
                             "price_in_per_1k": "0.0097238596", "price_out_per_1k": "0.0637947054"}]}

        class Resp:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self):
                return json.dumps(payload).encode("utf-8")

        original = ac.urllib.request.urlopen
        ac.urllib.request.urlopen = lambda *a, **k: Resp()
        try:
            r = ai.model_prices()
        finally:
            ac.urllib.request.urlopen = original
        self.assertAlmostEqual(r["in"], 9.7238596, places=4)
        self.assertAlmostEqual(r["out"], 63.7947054, places=4)

    def test_detect_provider_by_key_prefix(self):
        ai, _ = make_ai(lambda kw: fake_response("{}"))
        self.assertEqual(ai.detect_base_url("pza_abc")["base_url"], "https://polza.ai/api/v1")
        self.assertEqual(ai.detect_base_url("sk-or-abc")["base_url"], "https://openrouter.ai/api/v1")
        self.assertEqual(ai.detect_base_url("gsk_abc")["base_url"], "https://api.groq.com/openai/v1")
        self.assertEqual(ai.detect_base_url("xai-abc")["base_url"], "https://api.x.ai/v1")
        with self.assertRaises(AppError):
            ai.detect_base_url("   ")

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

    def folder(self, name, *texts):
        """A library folder holding the given (file name, text) pairs."""
        fid = self.api.create_folder(name, self.s1)["data"]["folder"]["id"]
        for fname, text in texts:
            self.assertTrue(self.api.load_document_bytes(fname, b64(text), fid)["ok"])
        return fid

    def test_each_session_sees_only_its_open_folders(self):
        fa = self.folder("Витамины", ("a.txt", TEXT_A))
        fb = self.folder("Минералы", ("b.txt", TEXT_B))
        s2 = self.api.create_session(self.s1)["data"]
        self.api.set_folder_visible(self.s1, fb, False)      # session 1 closes the eye on «Минералы»
        self.api.set_folder_visible(s2["id"], fa, False)     # session 2 closes «Витамины»
        seen = []
        self.api._ai.chat = self.echo_model(seen)
        self.assertTrue(self.api.ask(self.s1, "Витамин D и кальций?")["ok"])
        self.assertTrue(self.api.ask(s2["id"], "Железо и кислород?")["ok"])
        self.assertIn("Витамин D", seen[0])
        self.assertNotIn("Железо", seen[0])
        self.assertIn("Железо", seen[1])
        self.assertNotIn("Витамин D", seen[1])

    def test_new_session_inherits_closed_folders(self):
        fa = self.folder("Витамины", ("a.txt", TEXT_A))
        self.folder("Минералы", ("b.txt", TEXT_B))
        self.api.set_folder_visible(self.s1, fa, False)
        s2 = self.api.create_session(self.s1)["data"]["id"]
        lib = {f["id"]: f["visible"] for f in self.api.get_library(s2)["data"]["folders"]}
        self.assertFalse(lib[fa])
        self.assertEqual(sum(lib.values()), 1)
        fresh = {f["id"]: f["visible"] for f in self.api.get_library(None)["data"]["folders"]}
        self.assertTrue(all(fresh.values()))                  # without a session every folder counts as open

    def test_same_file_is_stored_once_per_folder(self):
        fa = self.folder("Витамины")
        fb = self.folder("Копия")
        first = self.api.load_document_bytes("a.txt", b64(TEXT_A), fa)["data"]
        again = self.api.load_document_bytes("a-copy.txt", b64(TEXT_A), fa)["data"]
        self.assertEqual(first["document"]["id"], again["document"]["id"])
        self.assertEqual(len(again["documents"]), 1)
        self.assertEqual(again["documents"][0]["name"], "a-copy.txt")
        other = self.api.load_document_bytes("a.txt", b64(TEXT_A), fb)["data"]
        self.assertNotEqual(other["document"]["id"], first["document"]["id"])   # another folder: its own entry
        self.assertEqual(len(other["documents"]), 2)

    def test_closed_or_missing_folders_have_clear_errors(self):
        self.assertEqual(self.api.ask(self.s1, "Что-то?")["code"], "no_document")      # nothing loaded at all
        fa = self.folder("Витамины", ("a.txt", TEXT_A))
        self.api.set_folder_visible(self.s1, fa, False)
        self.assertEqual(self.api.ask(self.s1, "Что-то?")["code"], "no_open_folder")
        self.assertEqual(self.api.set_folder_visible(self.s1, 9999, True)["code"], "no_folder")
        self.assertEqual(self.api.load_document_bytes("a.txt", b64(TEXT_A), 9999)["code"], "no_folder")

    def test_folder_names_and_deleting(self):
        self.assertEqual(self.api.create_folder("   ")["code"], "folder_name")
        fa = self.folder("Витамины", ("a.txt", TEXT_A))
        self.assertTrue(self.api.rename_folder(fa, "  Витамины   и минералы ")["ok"])
        self.assertEqual(self.api.get_library()["data"]["folders"][0]["name"], "Витамины и минералы")
        self.assertEqual(self.api.rename_folder(9999, "x")["code"], "no_folder")
        res = self.api.delete_folder(fa)["data"]
        self.assertEqual(res["folders"], [])
        self.assertEqual(res["documents"], [])               # the files go with the folder
        self.assertEqual(self.api.ask(self.s1, "Железо?")["code"], "no_document")

    def test_files_without_a_folder_go_to_the_default_one(self):
        res = self.api.load_document_bytes("a.txt", b64(TEXT_A), None)["data"]
        folders = res["folders"]
        self.assertEqual([f["name"] for f in folders], ["Без папки"])
        self.assertEqual(folders[0]["documents"][0]["id"], res["document"]["id"])

    def test_several_files_are_searched_together_and_quotes_name_the_file(self):
        self.folder("Всё", ("a.txt", TEXT_A), ("b.txt", TEXT_B))
        seen = []
        self.api._ai.chat = self.echo_model(seen)
        res = self.api.ask(self.s1, "Витамин D и кальций?")["data"]
        self.assertIn("Витамин D", seen[0])
        self.assertIn("Железо", seen[0])                        # both files are in the context
        self.assertIn("a.txt", seen[0])                         # labels start with the file name
        self.assertEqual(res["document"], "a.txt")              # the file the quote really comes from
        a_id = next(d["id"] for d in self.api.list_documents()["data"] if d["name"] == "a.txt")
        self.assertEqual(res["document_id"], a_id)
        self.assertTrue(res["source_location"].startswith("a.txt · "))
        self.assertEqual(sorted(res["scan"]["seen"]), sorted(d["id"] for d in self.api.list_documents()["data"]))

    def test_remove_document(self):
        self.folder("Витамины", ("a.txt", TEXT_A), ("b.txt", TEXT_B))
        docs = self.api.list_documents()["data"]
        res = self.api.remove_document(docs[0]["id"])["data"]
        self.assertEqual(len(res["documents"]), 1)
        self.assertEqual(len(res["folders"][0]["documents"]), 1)

    def test_answer_carries_document_name_usage_and_reasoning_flag(self):
        self.api.load_document_bytes("a.txt", b64(TEXT_A), session_id=self.s1)
        seen = []
        self.api._ai.chat = self.echo_model(seen)
        res = self.api.ask(self.s1, "Витамин D и кальций?", {"reasoning": True})["data"]
        self.assertEqual(res["document"], "a.txt")
        self.assertTrue(res["reasoning"])
        self.assertEqual(res["usage"], {"prompt": 120, "completion": 30, "reasoning": 10, "total": 150, "cost": 0.0})
        stored = self.api.get_messages(self.s1)["data"][1]
        self.assertEqual(stored["usage"]["total"], 150)

    def test_ask_renames_the_session_when_the_model_returns_a_title(self):
        self.api.load_document_bytes("a.txt", b64(TEXT_A), session_id=self.s1)
        reply = json.dumps({"status": "answer", "verdict": "no", "title": "Витамины"},
                           ensure_ascii=False)
        seen = []

        def chat(messages, max_tokens=0, **kw):
            seen.append(messages[1]["content"])
            return reply

        self.api._ai.chat = chat
        res = self.api.ask(self.s1, "Пусть эта сессия называется Витамины")["data"]
        self.assertEqual(res["session"]["title"], "Витамины")
        self.assertTrue(res["title_applied"])
        self.assertIn("FIRST MESSAGE", seen[0])             # the model invents the name itself
        self.assertEqual(self.api._storage.get_session(self.s1)["title"], "Витамины")

    def test_explain_renames_the_session_when_the_model_returns_a_title(self):
        self.api.load_document_bytes("a.txt", b64(TEXT_A), session_id=self.s1)
        reply = json.dumps({"status": "answer", "text": "Короткий ответ без цитат.",
                            "title": "Витамины и кальций", "citations": []}, ensure_ascii=False)
        seen = []

        def chat(messages, max_tokens=0, **kw):
            seen.append(messages[1]["content"])
            return reply

        self.api._ai.chat = chat
        res = self.api.explain_question(self.s1, "Пусть эта сессия называется Витамины и кальций")["data"]
        self.assertEqual(res["session"]["title"], "Витамины и кальций")
        self.assertTrue(res["title_applied"])
        self.assertIn("FIRST MESSAGE", seen[0])
        self.assertEqual(self.api._storage.get_session(self.s1)["title"], "Витамины и кальций")

    def test_only_the_first_answer_asks_the_model_for_a_title(self):
        self.api.load_document_bytes("a.txt", b64(TEXT_A), session_id=self.s1)
        seen = []

        def chat(messages, max_tokens=0, **kw):
            seen.append(messages[1]["content"])
            return json.dumps({"status": "answer", "verdict": "no"}, ensure_ascii=False)

        self.api._ai.chat = chat
        self.api.ask(self.s1, "Первый вопрос")
        self.api.ask(self.s1, "Второй вопрос")
        self.assertIn("FIRST MESSAGE", seen[0])
        self.assertNotIn("FIRST MESSAGE", seen[1])

    def test_explain_question_is_stored_with_citations(self):
        self.api.load_document_bytes("a.txt", b64(TEXT_A), session_id=self.s1)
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
        self.api.load_document_bytes("a.txt", b64(TEXT_A), session_id=self.s1)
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
        self.api.load_document_bytes("a.txt", b64(TEXT_A), session_id=self.s1)
        s2 = self.api.create_session(self.s1)["data"]["id"]

        def chat(messages, max_tokens=0, **kw):
            self.api.delete_session(s2)
            return json.dumps({"status": "answer", "verdict": "no"})

        self.api._ai.chat = chat
        res = self.api.ask(s2, "Что-то?")
        self.assertEqual(res["code"], "session_gone")

    def test_batch_saves_document_usage_and_survives_session_delete(self):
        self.api.load_document_bytes("a.txt", b64(TEXT_A), session_id=self.s1)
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


class UsageLedgerTests(unittest.TestCase):
    def test_rubles_are_recorded_and_stamped_once(self):
        from backend.usage import UsageLedger, _day

        path = os.path.join(tempfile.mkdtemp(), "usage.json")
        with open(path, "w", encoding="utf-8") as fh:      # a legacy day: tokens but no money
            json.dump({"2026-12-01": {"inn": 1000000, "out": 500000, "unsplit": 0, "total": 1500000}}, fh)
        led = UsageLedger(path)
        led.add(1000000, 0, 0, 10.0, 20.0)                 # 1M input at 10 ₽/M = 10 ₽
        led.stamp(10.0, 20.0)                              # the legacy day gets 1M*10 + 0.5M*20 = 20 ₽
        data = led.data()
        self.assertAlmostEqual(data[_day()]["rub"], 10.0, places=4)
        self.assertAlmostEqual(data["2026-12-01"]["rub"], 20.0, places=4)
        led.stamp(100.0, 200.0)                            # already priced: stamping again changes nothing
        self.assertAlmostEqual(led.data()["2026-12-01"]["rub"], 20.0, places=4)


if __name__ == "__main__":
    unittest.main()
