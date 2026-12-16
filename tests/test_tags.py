"""Tags on chats and the collections built from them (offline)."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.storage import Storage  # noqa: E402


class TagsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Storage(os.path.join(self.tmp.name, "nutrichek.db"))
        self.first = self.db.create_session("Заявка про магний")
        self.second = self.db.create_session("Добавки для клиента")

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def test_set_and_read_tags(self):
        self.assertEqual(self.db.set_session_tags(self.first["id"], ["Заявки", "Клиенты"]), ["Заявки", "Клиенты"])
        self.assertEqual(self.db.session_tags(self.first["id"]), ["Заявки", "Клиенты"])
        self.assertEqual(self.db.all_session_tags(), {self.first["id"]: ["Заявки", "Клиенты"]})
        self.assertEqual(self.db.list_tags(), [{"name": "Заявки", "count": 1}, {"name": "Клиенты", "count": 1}])

    def test_names_are_tidy_and_unique_by_case(self):
        tags = self.db.set_session_tags(self.first["id"], ["  заявки ", "Заявки", "", "   ", "добавки"])
        self.assertEqual(tags, ["добавки", "заявки"])          # case-insensitive duplicates collapse, sorted

    def test_at_most_eight_tags_and_short_names(self):
        tags = self.db.set_session_tags(self.first["id"], [f"тег {i}" for i in range(12)] + ["x" * 100])
        self.assertEqual(len(tags), 8)
        self.assertTrue(all(len(t) <= 24 for t in tags))

    def test_replacing_tags_removes_the_old_collection_when_nobody_uses_it(self):
        self.db.set_session_tags(self.first["id"], ["Временный"])
        self.second_id = self.second["id"]
        self.db.set_session_tags(self.first["id"], ["Постоянный"])
        self.assertEqual([t["name"] for t in self.db.list_tags()], ["Постоянный"])

    def test_a_collection_counts_every_chat(self):
        self.db.set_session_tags(self.first["id"], ["Заявки"])
        self.db.set_session_tags(self.second["id"], ["заявки"])
        counts = {t["name"].casefold(): t["count"] for t in self.db.list_tags()}
        self.assertEqual(counts, {"заявки": 2})
        self.assertEqual(len(self.db.all_session_tags()), 2)

    def test_rename_and_merge_collections(self):
        self.db.set_session_tags(self.first["id"], ["Заявки"])
        self.db.set_session_tags(self.second["id"], ["Заявки клиентов"])
        self.db.rename_tag("Заявки клиентов", "Заявки")
        self.assertEqual([t["name"] for t in self.db.list_tags()], ["Заявки"])
        self.assertEqual(self.db.list_tags()[0]["count"], 2)
        self.assertEqual(self.db.session_tags(self.second["id"]), ["Заявки"])

    def test_delete_collection_keeps_the_chats(self):
        self.db.set_session_tags(self.first["id"], ["Заявки"])
        self.db.delete_tag("Заявки")
        self.assertEqual(self.db.session_tags(self.first["id"]), [])
        self.assertEqual(len(self.db.list_sessions()), 2)

    def test_a_deleted_chat_comes_back_with_its_tags(self):
        self.db.set_session_tags(self.first["id"], ["Заявки", "Важно"])
        self.db.delete_session(self.first["id"])
        self.assertEqual(self.db.list_tags(), [])
        self.db.restore_session(self.first["id"])
        self.assertEqual(self.db.session_tags(self.first["id"]), ["Важно", "Заявки"])

    def test_unknown_chat_gets_no_tags(self):
        self.assertEqual(self.db.session_tags("no-such"), [])
        self.assertEqual(self.db.set_session_tags("no-such", ["x"]), [])


if __name__ == "__main__":
    unittest.main()
