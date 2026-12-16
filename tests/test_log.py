"""The log must never contain the API key (offline)."""
import logging
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import log as applog  # noqa: E402


def _record(msg, *args):
    return logging.LogRecord("nutrichek", logging.INFO, __file__, 1, msg, args, None)


class RedactTest(unittest.TestCase):
    def test_the_current_key_is_removed(self):
        rec = _record("request with key %s failed", "sk-live-1234567890")
        applog._Redact(lambda: "sk-live-1234567890").filter(rec)
        self.assertNotIn("sk-live-1234567890", rec.getMessage())
        self.assertIn("***", rec.getMessage())

    def test_key_shaped_text_is_removed_even_without_the_current_key(self):
        rec = _record("Authorization: Bearer abcdefghijklmnop and sk-another-key-99")
        applog._Redact(lambda: "").filter(rec)
        msg = rec.getMessage()
        self.assertNotIn("abcdefghijklmnop", msg)
        self.assertNotIn("sk-another-key-99", msg)

    def test_ordinary_text_is_kept(self):
        rec = _record("Сессия %s сохранена", "о продуктах")
        applog._Redact(lambda: "sk-live-1234567890").filter(rec)
        self.assertEqual(rec.getMessage(), "Сессия о продуктах сохранена")

    def test_a_failing_secret_getter_never_breaks_logging(self):
        def broken():
            raise RuntimeError("no settings yet")

        rec = _record("hello")
        self.assertTrue(applog._Redact(broken).filter(rec))
        self.assertEqual(rec.getMessage(), "hello")


class FileLoggingTest(unittest.TestCase):
    def test_the_key_does_not_reach_the_log_file(self):
        logger = logging.getLogger("nutrichek")
        saved = logger.handlers[:]
        logger.handlers.clear()
        tmp = tempfile.TemporaryDirectory()
        old_home = os.environ.get("NUTRICHEK_HOME")
        os.environ["NUTRICHEK_HOME"] = tmp.name
        try:
            applog.setup_logging(lambda: "sk-file-secret-123456")
            logger.info("call with %s", "sk-file-secret-123456")
            for handler in logger.handlers:
                handler.flush()
            with open(os.path.join(tmp.name, "nutrichek.log"), encoding="utf-8") as fh:
                text = fh.read()
            self.assertIn("call with", text)
            self.assertNotIn("sk-file-secret-123456", text)
            self.assertIn("***", text)
        finally:
            for handler in logger.handlers:
                handler.close()
            logger.handlers[:] = saved
            if old_home is None:
                os.environ.pop("NUTRICHEK_HOME", None)
            else:
                os.environ["NUTRICHEK_HOME"] = old_home
            tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
