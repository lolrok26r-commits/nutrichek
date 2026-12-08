"""Tests for 1.3: formatting language, memory of earlier exchanges, follow-up retrieval, dark start."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import prompts  # noqa: E402
from backend.api import Api  # noqa: E402
from backend.engine import retrieval_query  # noqa: E402
from backend.errors import AppError  # noqa: E402
from backend.history import build_history, history_block  # noqa: E402
from backend.richtext import strip_markup  # noqa: E402
from backend.settings import Settings  # noqa: E402
from backend.themeboot import boot_script, write_boot_script  # noqa: E402

PRICES = ("Апгрейд\n\nПроцессор\n\nПроцессор i9-9900K цена= ~15-19к ₽ по рынку.\n\n"
          "Видеокарта\n\nВидеокарта RTX 4060 б/у цена= ~24-27к ₽ в магазинах.\n\n"
          "Блок питания\n\nБлок питания Cougar STX 650 цена- ~3к ₽ недорого.")
Q1 = "Процессор i9-9900K цена= ~15-19к ₽ по рынку."
Q2 = "Видеокарта RTX 4060 б/у цена= ~24-27к ₽ в магазинах."
Q3 = "Блок питания Cougar STX 650 цена- ~3к ₽ недорого."


class RichTextTests(unittest.TestCase):
    def test_strip_keeps_the_words(self):
        text = "## Итог\n- **Процессор** {blue:~15–19к ₽}\n1. *важно* {green:ok}\n| a | b |\n|---|---|\n| 1 | 2 |\n{blue:**≈ 42–49к ₽**}"
        self.assertEqual(strip_markup(text), "Итог\n• Процессор ~15–19к ₽\n1. важно ok\na | b\n1 | 2\n≈ 42–49к ₽")

    def test_plain_text_and_odd_input_are_left_alone(self):
        self.assertEqual(strip_markup("Обычный текст: 2 * 3 = 6 и 5*4"), "Обычный текст: 2 * 3 = 6 и 5*4")
        self.assertEqual(strip_markup(None), "")
        self.assertEqual(strip_markup("{purple:не цвет} и {red:открыто"), "{purple:не цвет} и {red:открыто")

    def test_bbcode_style_colours_are_cleaned(self):
        # The model sometimes writes {red}text{/red} instead of {red:text}: both must lose the braces.
        self.assertEqual(strip_markup("{red}бери-бери{/red} и {orange}не описано{/orange}"),
                         "бери-бери и не описано")
        self.assertEqual(strip_markup("{green}Итог: {blue:В1} → пеллагра{/green}"), "Итог: В1 → пеллагра")
        self.assertEqual(strip_markup("{red}обрыв и {/green}лишнее{/green}"), "обрыв и лишнее")

    def test_prompt_teaches_the_language_calculations_and_history(self):
        p = prompts.open_system_prompt()
        for word in ("{green:", "{red:", "{orange:", "{blue:", "**bold**", "add up", "<history>", "NOT evidence"):
            self.assertIn(word, p)


class HistoryTests(unittest.TestCase):
    MSGS = [
        {"role": "user", "text": "Сколько стоит процессор?"},
        {"role": "assistant", "verdict": "yes", "quote": Q1, "explanation": "Цена указана."},
        {"role": "user", "text": "Видеокарта?", "kind": "explain"},
        {"role": "assistant", "kind": "explain", "text": "{blue:**~24–27к ₽**} за RTX 4060.", "citations": [{"quote": Q2}]},
        {"role": "user", "text": "Проверка списка: 2", "kind": "batch"},
        {"role": "assistant", "kind": "batch", "items": [{"verdict": "yes"}, {"verdict": "no"}]},
    ]

    def test_last_turns_only_and_plain_text(self):
        h = build_history(self.MSGS, 2)
        self.assertEqual([x["q"] for x in h], ["Видеокарта?", "Проверка списка: 2"])
        self.assertEqual(h[0]["a"], "~24–27к ₽ за RTX 4060.")
        self.assertEqual(h[0]["quotes"], [Q2])
        self.assertIn("1 confirmed", h[1]["a"])
        self.assertEqual(len(build_history(self.MSGS, 9)), 3)             # never more than exist
        self.assertEqual(build_history(self.MSGS, 0), [])

    def test_check_answer_summary_and_trimming(self):
        h = build_history(self.MSGS, 1)
        self.assertEqual(len(h), 1)
        long = [{"role": "user", "text": "в" * 900}, {"role": "assistant", "kind": "explain", "text": "о" * 3000, "citations": []}] * 4
        trimmed = build_history(long, 4)
        self.assertLess(len(trimmed), 4)
        self.assertTrue(all(len(x["q"]) <= 300 and len(x["a"]) <= 700 for x in trimmed))
        first = build_history(self.MSGS, 3)[0]
        self.assertIn("YES", first["a"])
        self.assertEqual(first["quotes"], [Q1])

    def test_block_text(self):
        self.assertEqual(history_block([]), "")
        block = history_block(build_history(self.MSGS, 1))
        self.assertTrue(block.startswith("<history>") and block.endswith("</history>"))
        self.assertIn("Q1: Проверка списка: 2", block)

    def test_followup_query_borrows_the_previous_question_and_quotes(self):
        h = build_history(self.MSGS, 2)
        self.assertIn("RTX 4060", retrieval_query("сложи", h))             # the last answer WITH quotes, not the list check
        self.assertTrue(retrieval_query("сложи", h).endswith("сложи"))
        long_q = "Сколько вместе будут стоить процессор видеокарта и блок питания если брать подешевле"
        self.assertEqual(retrieval_query(long_q, h), long_q)              # a full question stands on its own
        self.assertEqual(retrieval_query("сложи", []), "сложи")
        self.assertEqual(retrieval_query("а для детей?", h, "младше семи"), retrieval_query("а для детей?", h, "младше семи"))


class FollowUpApiTests(unittest.TestCase):
    def setUp(self):
        self.api = Api(tempfile.mkdtemp())
        self.api._settings.update({"api_key": "sk-test-1234567890"})
        self.sid = self.api.bootstrap()["data"]["sessions"][0]["id"]
        import base64
        self.api.load_document_bytes("апгрейд пк.txt", base64.b64encode(PRICES.encode()).decode(), session_id=self.sid)
        self.sent = []

        def chat(messages, max_tokens=0, **kw):
            self.sent.append(messages)
            user = messages[1]["content"]
            if "QUESTION:\nсложи" in user:
                text = "Итого: {blue:**15 + 24 + 3 = 42**} тыс. ₽, то есть {green:~42–49к ₽}."
                cites = [{"quote": Q1}, {"quote": Q2}, {"quote": Q3}]
            else:
                text = "Процессор стоит {blue:~15–19к ₽}."
                cites = [{"quote": Q1}]
            return json.dumps({"status": "answer", "text": text, "citations": cites}, ensure_ascii=False)

        self.api._ai.chat = chat

    def test_second_question_sees_the_first_and_formatting_is_stored(self):
        self.assertTrue(self.api.explain_question(self.sid, "Сколько стоит процессор?")["ok"])
        self.assertNotIn("<history>", self.sent[0][1]["content"])         # nothing to remember yet
        res = self.api.explain_question(self.sid, "сложи")["data"]
        user = self.sent[1][1]["content"]
        self.assertIn("<history>", user)
        self.assertIn("Q1: Сколько стоит процессор?", user)
        self.assertIn("A1: Процессор стоит ~15–19к ₽.", user)             # remembered without colour marks
        self.assertIn("excerpt: «" + Q1, user)
        self.assertIn("Блок питания Cougar", user)                         # the retrieval found the other prices too
        self.assertIn("{blue:**15 + 24 + 3 = 42**}", res["text"])         # the page gets the marks and renders them
        self.assertEqual(len(res["citations"]), 3)

    def test_memory_can_be_switched_off(self):
        self.api._settings.update({"memory_turns": 0})
        self.api.explain_question(self.sid, "Сколько стоит процессор?")
        self.api.explain_question(self.sid, "сложи")
        self.assertNotIn("<history>", self.sent[1][1]["content"])

    def test_check_mode_also_gets_the_history(self):
        self.api.explain_question(self.sid, "Сколько стоит процессор?")
        self.api._ai.chat = lambda m, max_tokens=0, **kw: (self.sent.append(m) or json.dumps(
            {"status": "answer", "verdict": "yes", "quote": Q2}, ensure_ascii=False))
        self.assertTrue(self.api.ask(self.sid, "а видеокарта?")["ok"])
        self.assertIn("Q1: Сколько стоит процессор?", self.sent[-1][1]["content"])

    def test_history_from_search_and_export_is_plain(self):
        self.api.explain_question(self.sid, "Сколько стоит процессор?")
        hits = self.api.search_history("blue")["data"]
        self.assertEqual(hits, [])                                        # the colour names are not searchable text
        self.assertTrue(self.api.search_history("15–19к")["data"])

    def test_memory_setting_is_clamped(self):
        s = Settings(os.path.join(tempfile.mkdtemp(), "c.json"), vault=None)
        self.assertEqual(s.public()["memory_turns"], 3)
        s.update({"memory_turns": 99})
        self.assertEqual(s.public()["memory_turns"], 6)
        s.update({"memory_turns": -4})
        self.assertEqual(s.public()["memory_turns"], 0)
        with self.assertRaises(AppError):
            s.update({"memory_turns": "много"})


class DarkStartTests(unittest.TestCase):
    def test_boot_script_sets_the_theme_before_anything_is_drawn(self):
        self.assertIn("setAttribute('data-theme', 'dark')", boot_script("dark"))
        self.assertIn("setAttribute('data-theme', 'light')", boot_script("light"))
        self.assertIn("'light'", boot_script("anything else"))

    def test_write_and_read_only_folder(self):
        path = os.path.join(tempfile.mkdtemp(), "boot.js")
        self.assertTrue(write_boot_script(path, "dark"))
        with open(path, encoding="utf-8") as fh:
            self.assertIn("dark", fh.read())
        self.assertFalse(write_boot_script(os.path.join(tempfile.mkdtemp(), "no", "such", "boot.js"), "dark"))

    def test_the_page_loads_the_boot_script_first(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "web", "index.html"), encoding="utf-8") as fh:
            html = fh.read()
        self.assertLess(html.index('src="boot.js'), html.index('href="style.css'))
        self.assertIn('html[data-theme="dark"] { background: #0E1117', html)
        self.assertTrue(os.path.isfile(os.path.join(root, "web", "boot.js")))


if __name__ == "__main__":
    unittest.main()
