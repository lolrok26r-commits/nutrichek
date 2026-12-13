"""Shortening texts by sentences and words, never by letters."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.api import Api  # noqa: E402
from backend.textutil import shorten  # noqa: E402


class ShortenTests(unittest.TestCase):
    def test_short_text_is_untouched_apart_from_spaces(self):
        self.assertEqual(shorten("  Привет,   мир  ", 40), "Привет, мир")
        self.assertEqual(shorten("", 10), "")
        self.assertEqual(shorten(None, 10), "")

    def test_cut_at_a_word_not_in_the_middle_of_one(self):
        text = "подготовь меня к мониторинговой по всей биохимии витаминов"
        out = shorten(text, 37)
        self.assertEqual(out, "подготовь меня к мониторинговой по…")
        self.assertTrue(text.startswith(out[:-1]))
        self.assertNotIn("все…", out)                 # the old result: «по все…»

    def test_whole_sentences_are_preferred_and_need_no_dots(self):
        text = "Витамин C нужен для коллагена. Железо входит в состав гемоглобина и переносит кислород."
        self.assertEqual(shorten(text, 45), "Витамин C нужен для коллагена.")

    def test_a_sentence_that_leaves_too_little_is_not_used(self):
        text = "Да. Железо входит в состав гемоглобина и переносит кислород по всему организму."
        out = shorten(text, 50)
        self.assertTrue(out.endswith("…"))
        self.assertNotEqual(out, "Да.")

    def test_exact_word_boundary(self):
        self.assertEqual(shorten("один два три четыре", 12), "один два три…")   # "один два три" is exactly 12

    def test_no_ellipsis_for_file_names(self):
        self.assertEqual(shorten("один два три четыре пять шесть", 14, ellipsis=False), "один два три")

    def test_one_endless_word_is_the_only_case_cut_by_letters(self):
        out = shorten("а" * 100, 20)
        self.assertEqual(out, "а" * 20 + "…")

    def test_trailing_punctuation_never_precedes_the_dots(self):
        self.assertEqual(shorten("первое, второе, третье, четвёртое слово", 16), "первое, второе…")

    def test_result_never_exceeds_the_limit_by_more_than_the_dots(self):
        text = " ".join(["слово"] * 60)
        for limit in (10, 23, 47, 80):
            self.assertLessEqual(len(shorten(text, limit)), limit + 1)


def at_word_boundary(original: str, piece: str) -> bool:
    """`piece` is the beginning of `original`, ended where a word ends (not in the middle of one)."""
    return original.startswith(piece) and (len(original) == len(piece) or original[len(piece)] == " ")


class TitlesTests(unittest.TestCase):
    def setUp(self):
        self.api = Api(tempfile.mkdtemp())
        self.addCleanup(self.api._storage.close)

    def test_model_title_is_cut_at_a_word(self):
        raw = "Подготовка к мониторинговой по всей биохимии витаминов и минералов для студентов"
        title = self.api._clean_title(raw)
        self.assertLessEqual(len(title), 60)
        self.assertTrue(at_word_boundary(raw, title), title)

    def test_title_keeps_a_whole_short_sentence(self):
        self.assertEqual(self.api._clean_title("Витамин C участвует в синтезе коллагена. Подробный разбор строения, функций и источников в питании"), "Витамин C участвует в синтезе коллагена")

    def test_a_session_name_is_not_cut_inside_a_word(self):
        s = self.api._storage.create_session()
        long = "подготовь меня к мониторинговой по всей биохимии витаминов и минералов за первый курс обучения " * 2
        renamed = self.api._storage.rename_session(s["id"], long)
        self.assertLessEqual(len(renamed["title"]), 81)
        self.assertTrue(renamed["title"].endswith("…"))
        self.assertTrue(at_word_boundary(" ".join(long.split()), renamed["title"][:-1]), renamed["title"])


if __name__ == "__main__":
    unittest.main()
