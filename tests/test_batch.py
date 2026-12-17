"""Batch check and explanation tests. Offline, with a fake model."""
import base64
import json
import os
import re
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import batch  # noqa: E402
from backend.api import Api  # noqa: E402
from backend.batch import answer_many, items_to_csv, parse_claims, summarize  # noqa: E402
from backend.documents import DocumentIndex, build_chunks, parse_document  # noqa: E402
from backend.engine import answer_question  # noqa: E402
from backend.errors import err  # noqa: E402
from backend.settings import Settings  # noqa: E402

TEXT = (
    "Витамины\n\n"
    "Витамин C\n\nВитамин C (аскорбиновая кислота) участвует в синтезе коллагена. "
    "Суточная потребность взрослого составляет 90 мг.\n\n"
    "Витамин D\n\nВитамин D способствует усвоению кальция в кишечнике.\n\n"
    "Минералы\n\nЖелезо входит в состав гемоглобина и переносит кислород."
)
QUOTE_D = "Витамин D способствует усвоению кальция в кишечнике."


def make_index():
    return DocumentIndex(build_chunks(parse_document("a.txt", TEXT.encode()).segments))


def fake_model(decide, calls):
    """decide(claim, attempt) -> result dict (without id). attempt is 0 for the first call, 1 for the retry."""

    def chat(messages, max_tokens=0, **kw):
        attempt = 1 if len(messages) > 2 else 0
        calls.append((len(messages), max_tokens))
        listed = messages[1]["content"].split("CLAIMS")[1]
        asked = [(int(n), c) for n, c in re.findall(r"^(\d+)\. (.+)$", listed, re.M)]
        return json.dumps({"results": [{"id": n, **decide(c, attempt)} for n, c in asked]}, ensure_ascii=False)

    return chat


class ParseClaimsTests(unittest.TestCase):
    def test_bullets_numbers_and_blank_lines(self):
        text = "1. Витамин C нужен для коллагена\n\n- Железо в гемоглобине\n  3) Магний лечит всё\n• Кальций\n"
        self.assertEqual(
            parse_claims(text),
            ["Витамин C нужен для коллагена", "Железо в гемоглобине", "Магний лечит всё", "Кальций"],
        )

    def test_decimal_numbers_are_not_numbering(self):
        self.assertEqual(parse_claims("1.5 мг витамина B6 в день"), ["1.5 мг витамина B6 в день"])

    def test_long_line_is_rejected(self):
        from backend.errors import AppError
        with self.assertRaises(AppError):
            parse_claims("а" * 900)


class BatchEngineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.settings = Settings(os.path.join(self.tmp, "c.json"))
        self.index = make_index()
        self.calls = []

    def decide(self, claim, attempt):
        if "кальц" in claim:
            return {"verdict": "yes", "quote": QUOTE_D, "explanation": "Витамин D помогает усваивать кальций."}
        if "неясно" in claim:
            return {"verdict": "unclear", "quote": None, "explanation": "Какой витамин имеется в виду?"}
        return {"verdict": "no", "quote": None, "explanation": "В документе об этом нет."}

    def test_groups_and_order(self):
        claims = [f"утверждение {i}" for i in range(12)]
        items = answer_many(claims, self.index, self.settings, fake_model(self.decide, self.calls))
        self.assertEqual([it["n"] for it in items], list(range(1, 13)))
        self.assertEqual(len(self.calls), 3)  # 12 claims, groups of 5
        self.assertEqual(self.calls[0][1], batch.BATCH_MAX_TOKENS)
        self.assertEqual(summarize(items)["no"], 12)

    def test_yes_gets_real_location_and_explanation(self):
        items = answer_many(["витамин D и кальций"], self.index, self.settings, fake_model(self.decide, self.calls))
        self.assertEqual(items[0]["verdict"], "yes")
        self.assertIn("Витамин D", items[0]["source_location"])
        self.assertTrue(items[0]["explanation"])

    def test_explanation_off(self):
        self.settings.update({"explain": False})
        items = answer_many(["витамин D и кальций", "ерунда"], self.index, self.settings,
                            fake_model(self.decide, self.calls))
        self.assertIsNone(items[0]["explanation"])
        self.assertIsNone(items[1]["explanation"])

    def test_only_bad_items_are_retried_and_repaired(self):
        def decide(claim, attempt):
            if "кальц" in claim and attempt == 0:
                return {"verdict": "yes", "quote": "Придуманная цитата, которой нет в документе."}
            return self.decide(claim, attempt)

        items = answer_many(["кальций", "ерунда"], self.index, self.settings, fake_model(decide, self.calls))
        self.assertEqual(len(self.calls), 2)  # one group, one retry
        self.assertEqual(items[0]["verdict"], "yes")
        self.assertEqual(items[1]["verdict"], "no")

    def test_invented_quote_never_becomes_yes(self):
        def decide(claim, attempt):
            return {"verdict": "yes", "quote": "Этого предложения нет в документе вообще."}

        items = answer_many(["кальций", "магний"], self.index, self.settings, fake_model(decide, self.calls))
        self.assertTrue(all(it["verdict"] == "error" for it in items))
        self.assertIn("цитату", items[0]["error"])

    def test_garbage_reply_is_error_not_fabrication(self):
        items = answer_many(["кальций"], self.index, self.settings, lambda m, max_tokens=0, **kw: "мусор")
        self.assertEqual(items[0]["verdict"], "error")

    def test_unclear_is_kept(self):
        items = answer_many(["что-то неясно"], self.index, self.settings, fake_model(self.decide, self.calls))
        self.assertEqual(items[0]["verdict"], "unclear")
        self.assertIn("?", items[0]["explanation"])

    def test_cancel_between_groups(self):
        seen = []
        model = fake_model(self.decide, self.calls)

        def on_items(updates):
            seen.extend(updates)

        claims = [f"утверждение {i}" for i in range(12)]
        items = answer_many(claims, self.index, self.settings, model, on_items, cancelled=lambda: len(self.calls) >= 1)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(len(seen), 5)
        self.assertEqual(sum(1 for it in items if it is None), 7)

    def test_fatal_error_stops_but_keeps_finished_groups(self):
        model = fake_model(self.decide, self.calls)
        state = {"n": 0}

        def chat(messages, max_tokens=0, **kw):
            state["n"] += 1
            if state["n"] == 2:
                raise err("invalid_key")
            return model(messages, max_tokens)

        done = []
        with self.assertRaises(Exception) as ctx:
            answer_many([f"утверждение {i}" for i in range(12)], self.index, self.settings, chat,
                        on_items=lambda u: done.extend(u))
        self.assertEqual(ctx.exception.code, "invalid_key")
        self.assertEqual(len(done), 5)

    def test_non_fatal_error_marks_only_that_group(self):
        model = fake_model(self.decide, self.calls)
        state = {"n": 0}

        def chat(messages, max_tokens=0, **kw):
            state["n"] += 1
            if state["n"] == 1:
                raise err("truncated")
            return model(messages, max_tokens)

        items = answer_many([f"утверждение {i}" for i in range(7)], self.index, self.settings, chat)
        self.assertEqual([it["verdict"] for it in items[:5]], ["error"] * 5)
        self.assertEqual([it["verdict"] for it in items[5:]], ["no", "no"])

    def test_rate_limit_waits_once_then_continues(self):
        model = fake_model(self.decide, self.calls)
        state = {"n": 0}
        sleeps = []
        original = batch._sleep
        batch._sleep = sleeps.append
        self.addCleanup(setattr, batch, "_sleep", original)

        def chat(messages, max_tokens=0, **kw):
            state["n"] += 1
            if state["n"] == 1:
                raise err("rate_limit")
            return model(messages, max_tokens)

        items = answer_many(["ерунда"], self.index, self.settings, chat)
        self.assertEqual(sleeps, [8])
        self.assertEqual(items[0]["verdict"], "no")

    def test_csv_is_excel_friendly_and_formula_safe(self):
        items = [
            {"n": 1, "claim": "=1+1", "verdict": "yes", "quote": "Цитата; с точкой с запятой", "source_location": "Стр. 3", "explanation": "ok"},
            {"n": 2, "claim": "Магний", "verdict": "error", "error": "Ошибка текста"},
        ]
        text = items_to_csv(items)
        self.assertTrue(text.startswith("№;Утверждение;Результат"))
        self.assertIn("'=1+1", text)
        self.assertIn('"Цитата; с точкой с запятой"', text)
        self.assertIn("Да", text)
        self.assertIn("Ошибка текста", text)


class ExplanationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.settings = Settings(os.path.join(self.tmp, "c.json"))
        self.index = make_index()

    def test_explanation_is_requested_and_returned(self):
        seen = []

        def chat(messages, max_tokens=0, **kw):
            seen.append(messages[0]["content"])
            return json.dumps({"status": "answer", "verdict": "yes", "quote": QUOTE_D,
                               "explanation": "Витамин D помогает организму усваивать кальций."}, ensure_ascii=False)

        result = answer_question("Витамин D и кальций?", None, self.index, self.settings, chat)
        self.assertIn("EXPLANATION", seen[0])
        self.assertEqual(result["explanation"], "Витамин D помогает организму усваивать кальций.")

    def test_switch_off_removes_the_rule_and_field(self):
        self.settings.update({"explain": False})
        seen = []

        def chat(messages, max_tokens=0, **kw):
            seen.append(messages[0]["content"])
            return json.dumps({"status": "answer", "verdict": "no", "explanation": "не должно попасть"})

        result = answer_question("Магний?", None, self.index, self.settings, chat)
        self.assertNotIn("EXPLANATION", seen[0])
        self.assertNotIn("explanation", result)


class ApiBatchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.api = Api(self.tmp)
        self.sid = self.api.bootstrap()["data"]["sessions"][0]["id"]
        self.api.load_document_bytes("v.txt", base64.b64encode(TEXT.encode()).decode(), session_id=self.sid)
        self.api.save_settings({"api_key": "sk-secret-1234567890"})

    def wait(self, job_id, timeout=5):
        end = time.time() + timeout
        while time.time() < end:
            st = self.api.batch_status(job_id)["data"]
            if st["state"] != "running":
                return st
            time.sleep(0.02)
        self.fail("batch did not finish")

    def model(self, delay=0.0):
        calls = []
        base = fake_model(lambda c, a: ({"verdict": "yes", "quote": QUOTE_D, "explanation": "Кальций усваивается."}
                                        if "кальц" in c else {"verdict": "no", "quote": None, "explanation": "Нет."}), calls)

        def chat(messages, max_tokens=0, **kw):
            if delay:
                time.sleep(delay)
            return base(messages, max_tokens)

        return chat

    def test_full_flow_and_history(self):
        self.api._ai.chat = self.model()
        started = self.api.start_batch(self.sid, "1. Витамин D и кальций\n2. Магний лечит бессонницу\n")["data"]
        self.assertEqual(started["total"], 2)
        st = self.wait(started["job_id"])
        self.assertEqual(st["state"], "done")
        self.assertEqual([it["verdict"] for it in st["items"]], ["yes", "no"])
        self.assertEqual(st["summary"]["yes"], 1)
        self.assertTrue(st["session"]["title"].startswith("Список: "))

        history = self.api.get_messages(self.sid)["data"]
        self.assertEqual([m["role"] for m in history], ["user", "assistant"])
        self.assertEqual(history[1]["kind"], "batch")
        self.assertEqual(len(history[1]["items"]), 2)
        self.assertEqual(history[0]["claims"][0], "Витамин D и кальций")

    def test_validation_errors(self):
        self.assertEqual(self.api.start_batch(self.sid, "  \n ")["code"], "batch_empty")
        many = "\n".join(f"утверждение {i}" for i in range(501))
        self.assertEqual(self.api.start_batch(self.sid, many)["code"], "batch_too_many")
        fifty = "\n".join(f"утверждение {i}" for i in range(50))   # the old limit of 30 is gone
        self.api._ai.chat = self.model()
        res = self.api.start_batch(self.sid, fifty)
        self.assertTrue(res["ok"])
        self.assertEqual(self.wait(res["data"]["job_id"])["done"], 50)

    def test_only_one_batch_at_a_time_and_cancel(self):
        self.api._ai.chat = self.model(delay=0.15)
        text = "\n".join(f"утверждение {i}" for i in range(12))
        first = self.api.start_batch(self.sid, text)["data"]
        self.assertEqual(self.api.start_batch(self.sid, text)["code"], "batch_busy")
        time.sleep(0.05)
        self.api.cancel_batch(first["job_id"])
        st = self.wait(first["job_id"])
        self.assertEqual(st["state"], "cancelled")
        verdicts = [it["verdict"] for it in st["items"]]
        self.assertIn("skipped", verdicts)
        self.assertIn("no", verdicts)
        history = self.api.get_messages(self.sid)["data"]
        self.assertTrue(history[1]["cancelled"])

    def test_fatal_error_keeps_partial_result_and_message(self):
        good = self.model()
        state = {"n": 0}

        def chat(messages, max_tokens=0, **kw):
            state["n"] += 1
            if state["n"] == 2:
                raise err("invalid_key")
            return good(messages, max_tokens)

        self.api._ai.chat = chat
        job = self.api.start_batch(self.sid, "\n".join(f"утверждение {i}" for i in range(8)))["data"]
        st = self.wait(job["job_id"])
        self.assertEqual(st["state"], "failed")
        self.assertIn("Ключ API", st["error"])
        self.assertEqual(st["summary"]["no"], 5)
        self.assertEqual(st["summary"]["skipped"], 3)

    def test_nothing_checked_means_nothing_saved(self):
        def chat(messages, max_tokens=0, **kw):
            raise err("invalid_key")

        self.api._ai.chat = chat
        job = self.api.start_batch(self.sid, "утверждение")["data"]
        st = self.wait(job["job_id"])
        self.assertEqual(st["state"], "failed")
        self.assertEqual(self.api.get_messages(self.sid)["data"], [])

    def test_single_answer_stores_explanation(self):
        reply = json.dumps({"status": "answer", "verdict": "yes", "quote": QUOTE_D,
                            "explanation": "Витамин D помогает усваивать кальций."}, ensure_ascii=False)
        self.api._ai.chat = lambda messages, max_tokens=0, **kw: reply
        res = self.api.ask(self.sid, "Витамин D и кальций?")["data"]
        self.assertEqual(res["explanation"], "Витамин D помогает усваивать кальций.")
        stored = self.api.get_messages(self.sid)["data"][1]
        self.assertEqual(stored["explanation"], "Витамин D помогает усваивать кальций.")

    def test_settings_switch(self):
        self.assertTrue(self.api.get_settings()["data"]["explain"])
        self.api.save_settings({"explain": False})
        self.assertFalse(self.api.get_settings()["data"]["explain"])


if __name__ == "__main__":
    unittest.main()
