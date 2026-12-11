"""The service key, custom naming prompts and bilingual file names (offline)."""
import json
import os
import sys
import tempfile
import time
import types
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import prompts  # noqa: E402
from backend.api import Api  # noqa: E402
from backend.settings import Settings  # noqa: E402


class _Msg:
    def __init__(self, content):
        self.content = content


class _Choice:
    def __init__(self, content):
        self.message = _Msg(content)
        self.finish_reason = "stop"


class _Usage:
    prompt_tokens = 1000
    completion_tokens = 500
    completion_tokens_details = None


class _Resp:
    def __init__(self, content):
        self.choices = [_Choice(content)]
        self.usage = _Usage()


class _Completions:
    def __init__(self, key, base, calls):
        self.key, self.base, self.calls = key, base, calls

    def create(self, **kw):
        system = next((m["content"] for m in kw["messages"] if m["role"] == "system"), "")
        user = next((m["content"] for m in kw["messages"] if m["role"] == "user"), "")
        self.calls.append({"key": self.key, "base": self.base, "model": kw["model"], "system": system,
                           "user": user, "extra_body": kw.get("extra_body")})
        if "catalog card" in system:
            return _Resp(json.dumps({"description": "Кратко о файле", "keywords": ["витамины"]}, ensure_ascii=False))
        if "Name this file twice" in system:
            return _Resp(json.dumps({"ru": "Модуль 3. Урок 11", "en": "Module 3 lesson 11"}, ensure_ascii=False))
        return _Resp("Заголовок сессии")


class ServiceKeyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.api = Api(self.tmp)
        self.addCleanup(self.api._storage.close)
        self.api._settings.update({
            "api_key": "main-key-0001", "base_url": "https://main.example/v1",
            "model_id": "main/model", "price_in": 20, "price_out": 80,
        })
        self.calls = []

        def client(api_key=None, base_url=None):
            key = api_key if api_key is not None else self.api._settings.api_key
            base = base_url or self.api._settings.get("base_url")
            return types.SimpleNamespace(chat=types.SimpleNamespace(completions=_Completions(key, base, self.calls)))

        self.api._ai._client = client

    def slot(self, **extra):
        values = {"id": "service", "enabled": True, "api_key": "svc-key-0002",
                  "base_url": "https://svc.example/v1/", "model_id": "svc/model",
                  "price_in": 5, "price_out": 10}
        values.update(extra)
        return values

    def test_slot_is_saved_masked_and_survives_a_restart(self):
        r = self.api.save_settings({"extra_keys": [self.slot()]})
        self.assertTrue(r["ok"], r)
        pub = r["data"]
        slot = pub["extra_keys"][0]
        self.assertTrue(slot["has_key"])
        self.assertNotIn("svc-key-0002", json.dumps(pub))
        self.assertTrue(slot["key_mask"].endswith("0002"))
        self.assertEqual(slot["base_url"], "https://svc.example/v1")
        self.assertEqual(slot["price_out"], 10.0)
        self.assertIn("short title", pub["prompt_defaults"]["session_title"])
        self.assertIn("Russian", pub["prompt_defaults"]["file_name"])
        again = Settings(os.path.join(self.tmp, "config.json"))
        self.assertEqual(again.slot("service")["api_key"], "svc-key-0002")
        self.assertEqual(again.service_profile()["source"], "service")
        self.assertFalse(self.api.save_settings({"extra_keys": [{"id": "service", "base_url": "ftp://bad"}]})["ok"])

    def test_session_title_uses_the_service_key_and_its_prices(self):
        self.api.save_settings({"extra_keys": [self.slot()]})
        sid = self.api._storage.create_session()["id"]
        self.calls.clear()
        before = self.api.usage_stats()["data"]
        r = self.api.name_session(sid, "Что такое витамин D?")
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["data"]["title"], "Заголовок сессии")
        call = self.calls[-1]
        self.assertEqual((call["key"], call["base"], call["model"]),
                         ("svc-key-0002", "https://svc.example/v1", "svc/model"))
        self.assertIsNone(call["extra_body"])          # a tiny service job must not ask for reasoning
        after = self.api.usage_stats()["data"]
        delta = sum(day["rub"] for day in after.values()) - sum(day["rub"] for day in before.values())
        self.assertAlmostEqual(delta, (1000 * 5 + 500 * 10) / 1e6, places=9)

    def test_service_calls_turn_thinking_off_on_polza(self):
        self.api.save_settings({"extra_keys": [self.slot(base_url="https://polza.ai/api/v1", model_id="x/y")]})
        sid = self.api._storage.create_session()["id"]
        self.calls.clear()
        self.assertTrue(self.api.name_session(sid, "Что такое витамин D?")["ok"])
        self.assertEqual(self.calls[-1]["extra_body"], {"reasoning": {"effort": "none"}})

    def test_a_vague_rename_uses_the_last_question(self):
        self.api.save_settings({"extra_keys": [self.slot()]})
        sid = self.api._storage.create_session()["id"]
        self.api._storage.add_exchange(
            sid, {"text": "Что такое витамин D?"}, {"kind": "chat", "status": "answer", "text": "Ответ"}
        )
        self.calls.clear()
        r = self.api.name_session(sid)
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["data"]["title"], "Заголовок сессии")
        self.assertIn("витамин D", self.calls[-1]["user"])
        self.assertIsNone(self.calls[-1]["extra_body"])

    def test_custom_requests_reach_the_prompts(self):
        self.api.save_settings({"prompt_session_title": "Custom naming: one word only.",
                                "prompt_file_name": "Custom file naming."})
        self.assertIn("Custom naming", prompts.title_request("x", "Custom naming: one word only."))
        self.assertIn("Custom file naming", prompts.file_name_messages("a.txt", "text", "Custom file naming.")[0]["content"])

    def test_describe_gives_a_russian_name_to_the_person_and_an_english_one_to_the_model(self):
        self.api.save_settings({"extra_keys": [self.slot()]})
        folder = self.api._storage.create_folder("Тест")
        chunks = [{"label": "Урок 1", "text": "Витамин D важен для костей."}]
        doc_id = self.api._storage.save_document("М3 урок 11.txt", "txt", chunks, [], folder["id"])
        self.api._storage.save_document(
            "Питание.txt", "txt", [{"label": "Урок 2", "text": "Белки нужны мышцам."}], [], folder["id"]
        )
        self.calls.clear()
        r = self.api.describe_folder(folder["id"], None, {})
        self.assertTrue(r["ok"], r)
        job = r["data"]["job_id"]
        for _ in range(200):
            st = self.api.describe_status(job)["data"]
            if st["state"] != "running":
                break
            time.sleep(0.02)
        self.assertEqual((st["state"], st["failed"]), ("done", 0), st)
        self.assertTrue(self.calls)
        self.assertTrue(all(c["key"] == "svc-key-0002" for c in self.calls))
        self.assertTrue(all(c["extra_body"] is None for c in self.calls))
        info = self.api._storage.document_info(doc_id)
        self.assertEqual(info["name"], "Модуль 3. Урок 11")
        self.assertEqual(info["orig_name"], "М3 урок 11.txt")
        self.assertEqual(info["ai_name"], "Module 3 lesson 11")
        self.assertEqual(info["names_src"], 1)

        sid = self.api._storage.create_session()["id"]
        index = self.api._index_for_session(sid)
        ctx = index.build_context("витамин", 100000, 36000, False)
        self.assertIn("[Module 3 lesson 11 · Урок 1]", ctx.text)
        self.assertNotIn("М3 урок 11", ctx.text)
        self.assertEqual(index.verify_quote("Витамин D важен для костей."), "Модуль 3. Урок 11 · Урок 1")

        self.api._storage.set_document_names(doc_id, "Своё название", "My title", 2)
        index2 = self.api._index_for_session(sid)
        self.assertIsNot(index2, index)
        self.assertIn("My title", index2.build_context("витамин", 100000, 36000, False).text)

    def test_helpers_of_the_slot_card(self):
        self.api.save_settings({"extra_keys": [self.slot()]})
        r = self.api.test_connection({"slot": "service"})
        self.assertTrue(r["ok"], r)
        self.assertEqual(self.calls[-1]["key"], "svc-key-0002")
        self.assertEqual(self.calls[-1]["base"], "https://svc.example/v1")
        self.assertEqual(self.api.extra_key_reveal("service")["data"], "svc-key-0002")
        self.assertFalse(self.api.extra_key_reveal("zzz")["ok"])
        self.api.save_settings({"extra_keys": [{"id": "service", "clear_key": True}]})
        again = Settings(os.path.join(self.tmp, "config.json"))
        self.assertFalse(again.slot("service")["api_key"])
        self.assertFalse(again.slot("service")["enabled"])
        self.assertEqual(self.api.model_prices({"slot": "service"})["code"], "no_key")
        self.assertEqual(self.api.detect_provider({"slot": "service"})["code"], "no_key")


if __name__ == "__main__":
    unittest.main()
