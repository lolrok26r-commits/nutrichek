"""Offline cancellation tests using the real local history and a blocked fake model."""
import base64
import os
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from backend.api import Api  # noqa: E402


class CancelTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.api = Api(tmp.name)
        self.addCleanup(self.api._storage.close)
        self.sid = self.api.bootstrap()["data"]["sessions"][0]["id"]
        self.api.save_settings({"api_key": "test-key-not-real"})
        doc = base64.b64encode(b"Vitamin D supports calcium absorption. " * 12).decode()
        self.assertTrue(self.api.load_document_bytes("doc.txt", doc, session_id=self.sid)["ok"])
        self.opts = {"request_id": "first"}

    def check_cancel(self, method, model, reply, *extra):
        entered, release = threading.Event(), threading.Event()

        def fake(*args, **kwargs):
            entered.set()
            release.wait(5)
            if isinstance(reply, Exception):
                raise reply
            return reply

        with patch("backend.api." + model, fake), ThreadPoolExecutor(1) as pool:
            fut = pool.submit(method, self.sid, "Vitamin D?", *extra, self.opts)
            try:
                self.assertTrue(entered.wait(3))
                self.assertFalse(self.api.cancel_question("other", "first")["data"]["cancelled"])
                self.assertFalse(self.api.cancel_question(self.sid, "other")["data"]["cancelled"])
                self.assertEqual(self.api.cancel_question(self.sid, "first"),
                                 {"ok": True, "data": {"cancelled": True}})
            finally:
                release.set()
            self.assertEqual(fut.result(5), {"ok": True, "data": {"status": "cancelled"}})
        self.assertEqual(self.api.get_messages(self.sid)["data"], [])
        self.assertFalse(self.api.cancel_question(self.sid, "first")["data"]["cancelled"])

    def test_chat(self):
        self.check_cancel(self.api.chat_question, "answer_chat", {"text": "Late [[TITLE: Late]]"})

    def test_provider_error(self):
        self.check_cancel(self.api.chat_question, "answer_chat", RuntimeError("offline"))

    def test_check(self):
        self.check_cancel(self.api.ask, "answer_question",
                          {"status": "answer", "verdict": "yes", "quote": "", "source_location": ""})

    def test_clarified(self):
        self.check_cancel(self.api.ask_clarified, "answer_question",
                          {"status": "answer", "verdict": "yes", "quote": "", "source_location": ""}, "D")

    def test_explain(self):
        self.check_cancel(self.api.explain_question, "answer_open",
                          {"status": "answer", "text": "Late", "citations": [], "cited": False})

    def test_completed(self):
        with patch("backend.api.answer_chat", return_value={"text": "Done"}):
            reply = self.api.chat_question(self.sid, "Hello", self.opts)
        self.assertTrue(reply["ok"], reply)
        self.assertEqual(self.api.cancel_question(self.sid, "first"), {"ok": True, "data": {"cancelled": False}})
        self.assertEqual(len(self.api.get_messages(self.sid)["data"]), 2)


if __name__ == "__main__":
    unittest.main()
