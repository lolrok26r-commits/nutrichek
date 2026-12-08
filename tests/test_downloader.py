# -*- coding: utf-8 -*-
"""Tests for the edpro course downloader (parsing and the «конспекты» filter)."""
import os
import sys
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import downloader  # noqa: E402


LESSON_1 = """
<html><body>
<h2>3. Белки</h2>
<div class="main-article">
  <p>Текст урока.</p>
  <p><a class="btn btn-primary" href="/uploads/userfiles/files/%D0%9A%D0%BE%D0%BD%D1%81%D0%BF%D0%B5%D0%BA%D1%82_%D0%91%D0%B5%D0%BB%D0%BA%D0%B8.pdf" target="_blank"><span class="text">Конспект</span></a></p>
  <p><a href="/uploads/userfiles/files/%D0%9F%D1%80%D0%B5%D0%B7%D0%B5%D0%BD%D1%82%D0%B0%D1%86%D0%B8%D1%8F.pdf">Слайды</a></p>
  <iframe src="/video/playback?id=abc"></iframe>
</div>
</body></html>
"""

# The summary file is named «М3 урок 11.pdf», only the link text says «Конспект».
LESSON_2 = """
<html><body>
<h2>10. Витамин В3</h2>
<div class="main-article">
  <p><a class="btn" href="/uploads/userfiles/files/%D0%9C3%20%D1%83%D1%80%D0%BE%D0%BA%2011.pdf">Конспект</a></p>
  <p><a href="/uploads/userfiles/files/shpargalka.pdf">Скачать шпаргалку</a></p>
</div>
</body></html>
"""

COURSE = """
<html><body>
<a href="/lesson/view/101">3. Белки</a>
<a href="/lesson/view/102">10. Витамин В3</a>
</body></html>
"""


class FakeResponse:
    def __init__(self, html: str):
        self._body = html.encode("utf-8")
        self.headers = SimpleNamespace(get_content_charset=lambda: "utf-8")

    def read(self) -> bytes:
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeOpener:
    def __init__(self, pages):
        self.pages = pages

    def open(self, url, timeout=0):  # noqa: ARG002
        return FakeResponse(self.pages[str(url)])


L3 = """
<html><body>
<h2>Вложенные блоки</h2>
<div class="main-article">
  <div class="callout"><p>Важное</p></div>
  <p><a href="/uploads/userfiles/files/nested.pdf">Конспект</a></p>
</div>
<div class="footer"><a href="/uploads/userfiles/files/footer.pdf">Подвал</a></div>
</body></html>
"""


class ParseTests(unittest.TestCase):
    def test_parse_file_links_keeps_text(self):
        links = downloader.parse_file_links(LESSON_1)
        self.assertEqual(len(links), 2)
        self.assertEqual(links[0]["text"], "Конспект")
        self.assertTrue(links[0]["url"].endswith(".pdf"))

    def test_nested_divs_do_not_cut_the_article(self):
        links = downloader.parse_file_links(L3)
        self.assertEqual([x["text"] for x in links], ["Конспект"])
        self.assertFalse(any(x["url"].endswith("footer.pdf") for x in links))

    def test_is_konspekt_by_text_even_with_a_plain_file_name(self):
        url = downloader.BASE + "/uploads/userfiles/files/%D0%9C3%20%D1%83%D1%80%D0%BE%D0%BA%2011.pdf"
        self.assertTrue(downloader.is_konspekt(url, "Конспект"))
        self.assertFalse(downloader.is_konspekt(url, "Скачать шпаргалку"))

    def test_is_konspekt_by_file_name(self):
        url = downloader.BASE + "/uploads/userfiles/files/Конспект_Белки.pdf"
        self.assertTrue(downloader.is_konspekt(url, ""))


class CollectTests(unittest.TestCase):
    def _opener(self):
        return FakeOpener({
            "https://my.edprodpo.ru/course/view/257301": COURSE,
            "https://my.edprodpo.ru/lesson/view/101": LESSON_1,
            "https://my.edprodpo.ru/lesson/view/102": LESSON_2,
        })

    def test_only_konspekty_by_default(self):
        tasks = downloader.collect_course(self._opener(), "https://my.edprodpo.ru/course/view/257301")
        names = [t.name for t in tasks]
        self.assertEqual(len(tasks), 2)
        self.assertTrue(all(t.kind == "file" for t in tasks))
        self.assertTrue(all(t.konspekt for t in tasks))
        self.assertTrue(any(n.endswith("Конспект_Белки.pdf") for n in names))
        self.assertTrue(any(n.endswith("М3 урок 11.pdf") for n in names))

    def test_all_files_and_videos_when_asked(self):
        tasks = downloader.collect_course(self._opener(), "https://my.edprodpo.ru/course/view/257301",
                                          only_konspekt=False)
        kinds = [t.kind for t in tasks]
        self.assertIn("video", kinds)
        self.assertGreaterEqual(len([t for t in tasks if t.kind == "file"]), 4)
        self.assertTrue(any(not t.konspekt for t in tasks if t.kind == "file"))

    def test_scan_stops_when_asked(self):
        tasks = downloader.collect_course(self._opener(), "https://my.edprodpo.ru/course/view/257301",
                                          should_stop=lambda: True)
        self.assertEqual(tasks, [])


class BinResponse:
    def __init__(self, data, headers):
        self.data, self.pos, self.headers = data, 0, headers

    def read(self, n=262144):
        if self.pos >= len(self.data):
            return b""
        block = self.data[self.pos:self.pos + n]
        self.pos += len(block)
        return block

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class BinOpener:
    def __init__(self, headers, data=b"x" * 1000):
        self.headers, self.data = headers, data

    def open(self, req, timeout=0):  # noqa: ARG002
        return BinResponse(self.data, self.headers)


class StreamTests(unittest.TestCase):
    U = "https://my.edprodpo.ru/uploads/x.pdf"

    def test_content_length_from_length_and_range(self):
        self.assertEqual(downloader.content_length(BinOpener({"Content-Length": "1000"}), self.U), 1000)
        self.assertEqual(downloader.content_length(BinOpener({"Content-Range": "bytes 0-0/5000"}), self.U), 5000)
        # A real 206 answer also has Content-Length: 1; the total is only in Content-Range.
        self.assertEqual(downloader.content_length(
            BinOpener({"Content-Length": "1", "Content-Range": "bytes 0-0/5000"}), self.U), 5000)
        self.assertEqual(downloader.content_length(BinOpener({}), self.U), 0)

    def test_fetch_bytes_stream_reports_progress(self):
        seen = []
        data = downloader.fetch_bytes_stream(BinOpener({"Content-Length": "1000"}), self.U,
                                             lambda done, total: seen.append((done, total)))
        self.assertEqual(len(data), 1000)
        self.assertEqual(seen[-1], (1000, 1000))
        self.assertTrue(all(total == 1000 for _, total in seen))

    def test_fetch_bytes_stream_can_be_cancelled(self):
        with self.assertRaises(downloader.DownloadCancelled):
            downloader.fetch_bytes_stream(BinOpener({"Content-Length": "1000"}), self.U,
                                          should_stop=lambda: True)


class LoginWindow:
    def __init__(self, cookies):
        self.cookies = list(cookies)

    def get_cookies(self):
        return list(self.cookies)


class CookieRefreshTests(unittest.TestCase):
    def test_guest_cookies_are_replaced_after_sign_in(self):
        import tempfile
        from backend.api import Api

        api = Api(tempfile.mkdtemp())
        self.addCleanup(api._storage.close)
        guest = {"name": "guest", "value": "1", "domain": "my.edprodpo.ru"}
        signed = {"name": "auth", "value": "2", "domain": "my.edprodpo.ru"}
        api.attach_login_window(LoginWindow([guest]))
        self.assertTrue(api._grab_cookies())
        api._login_window.cookies = [signed]
        self.assertTrue(api._grab_cookies())                 # the cached copy is kept on purpose
        self.assertEqual(api._dl_cookies, [guest])
        self.assertTrue(api._grab_cookies(refresh=True))     # the watcher asks for a fresh copy
        self.assertEqual(api._dl_cookies, [signed])


if __name__ == "__main__":
    unittest.main()
