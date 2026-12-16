"""The trash and «closed folders»: a deleted chat must come back whole (offline).

This is the data-loss path of the app: a session disappears from the list and can be restored
with its messages, marks and closed folders until the app closes.
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.storage import Storage  # noqa: E402


class TrashTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Storage(os.path.join(self.tmp.name, "nutrichek.db"))

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def test_a_deleted_session_comes_back_with_its_messages(self):
        session = self.db.create_session("Удалить меня")
        self.db.add_exchange(session["id"], {"text": "Вопрос"}, {"text": "Ответ", "verdict": "yes"})
        self.assertEqual(len(self.db.get_messages(session["id"])), 2)

        self.db.delete_session(session["id"])
        self.assertNotIn(session["id"], [s["id"] for s in self.db.list_sessions()])
        trash = self.db.list_trash()
        self.assertEqual([t["id"] for t in trash], [session["id"]])
        self.assertEqual(trash[0]["title"], "Удалить меня")

        restored = self.db.restore_session(session["id"])
        self.assertIsNotNone(restored)
        self.assertIn(session["id"], [s["id"] for s in self.db.list_sessions()])
        messages = self.db.get_messages(session["id"])
        self.assertEqual([m["text"] for m in messages], ["Вопрос", "Ответ"])
        self.assertEqual(messages[1]["verdict"], "yes")
        self.assertEqual(self.db.list_trash(), [])          # not restorable twice

    def test_restoring_something_that_is_not_in_the_trash_is_none(self):
        self.assertIsNone(self.db.restore_session("no-such-session"))

    def test_closed_folders_are_copied_to_a_new_session(self):
        first = self.db.create_session("Первый")
        second = self.db.create_session("Второй")
        folder = self.db.create_folder("Лекции")
        self.db.set_folder_visible(first["id"], folder["id"], False)     # the eye is closed
        self.assertIn(folder["id"], self.db.closed_folders(first["id"]))

        self.db.copy_closed_folders(first["id"], second["id"])
        self.assertIn(folder["id"], self.db.closed_folders(second["id"]))
        self.assertNotIn(folder["id"], self.db.closed_folders("third"))

    def test_a_deleted_folder_closes_the_eye_everywhere(self):
        session = self.db.create_session("Сессия")
        folder = self.db.create_folder("Временная")
        self.assertTrue(self.db.folder_exists(folder["id"]))
        self.db.delete_folder(folder["id"])
        self.assertFalse(self.db.folder_exists(folder["id"]))
        self.assertNotIn(folder["id"], self.db.closed_folders(session["id"]))


if __name__ == "__main__":
    unittest.main()
