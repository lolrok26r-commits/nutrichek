"""Local accounts: registration, login, password change and the personal data folder (offline)."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.accounts import (  # noqa: E402
    DEFAULT_ID, AccountError, Accounts,
    ERR_BAD_CREDENTIALS, ERR_DELETE_DEFAULT, ERR_EMAIL_TAKEN, ERR_INVALID_EMAIL, ERR_UNKNOWN_ACCOUNT,
    ERR_WEAK_PASSWORD,
)


class AccountsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.store = Accounts(self.base)

    def tearDown(self):
        self.tmp.cleanup()

    def test_register_login_and_persist(self):
        acc = self.store.register("User@Example.COM ", "secret123", "Анна")
        self.assertEqual(acc["email"], "user@example.com")
        self.assertEqual(acc["name"], "Анна")
        self.assertTrue(acc["id"])
        self.assertEqual(self.store.current, acc["id"])

        again = Accounts(self.base)
        self.assertEqual([a["email"] for a in again.list()], ["user@example.com"])
        self.assertEqual(again.login("user@example.com", "secret123")["id"], acc["id"])

    def test_password_is_not_stored_in_clear(self):
        self.store.register("a@b.co", "secret123")
        raw = (self.base / "accounts.json").read_text(encoding="utf-8")
        self.assertNotIn("secret123", raw)
        data = json.loads(raw)
        self.assertNotIn("password", data["accounts"][0])
        self.assertTrue(data["accounts"][0]["salt"])
        self.assertTrue(data["accounts"][0]["hash"])

    def test_errors_have_codes(self):
        cases = [
            (lambda: self.store.register("nope", "secret123"), ERR_INVALID_EMAIL),
            (lambda: self.store.register("a@b.co", "short"), ERR_WEAK_PASSWORD),
            (lambda: self.store.login("a@b.co", "secret123"), ERR_BAD_CREDENTIALS),
        ]
        for call, code in cases:
            with self.assertRaises(AccountError) as ctx:
                call()
            self.assertEqual(ctx.exception.code, code)

        self.store.register("a@b.co", "secret123")
        with self.assertRaises(AccountError) as ctx:
            self.store.register("A@B.CO", "secret123")
        self.assertEqual(ctx.exception.code, ERR_EMAIL_TAKEN)

    def test_wrong_password_does_not_switch_account(self):
        first = self.store.register("first@b.co", "secret123")
        self.store.register("second@b.co", "secret123")
        self.assertEqual(self.store.current, second_id := self.store.list()[1]["id"])
        with self.assertRaises(AccountError):
            self.store.login("first@b.co", "wrongpass")
        self.assertEqual(self.store.current, second_id)
        self.assertEqual(self.store.login("first@b.co", "secret123")["id"], first["id"])

    def test_change_password(self):
        acc = self.store.register("a@b.co", "secret123")
        with self.assertRaises(AccountError):
            self.store.change_password(acc["id"], "wrongpass", "newsecret1")
        self.store.change_password(acc["id"], "secret123", "newsecret1")
        self.assertFalse(self.store.verify(acc["id"], "secret123"))
        self.assertTrue(self.store.verify(acc["id"], "newsecret1"))

    def test_profile_dirs(self):
        self.store.register("a@b.co", "secret123")
        # No old data in the folder: a brand new account gets its own folder.
        acc = self.store.list()[0]
        self.assertEqual(self.store.profile_dir(acc["id"]), self.base / "users" / acc["id"])

    def test_first_account_keeps_legacy_folder(self):
        (self.base / "nutrichek.db").write_bytes(b"old data")
        (self.base / "config.json").write_text("{}", encoding="utf-8")
        acc = self.store.register("a@b.co", "secret123")
        self.assertEqual(acc["id"], DEFAULT_ID)
        self.assertEqual(self.store.profile_dir(acc["id"]), self.base)

    def test_remove_needs_password_and_keeps_default(self):
        (self.base / "nutrichek.db").write_bytes(b"old data")
        first = self.store.register("keep@b.co", "secret123")
        second = self.store.register("gone@b.co", "secret123")
        folder = self.store.profile_dir(second["id"])
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "nutrichek.db").write_bytes(b"x")

        with self.assertRaises(AccountError) as ctx:
            self.store.remove(second["id"], "wrongpass")
        self.assertEqual(ctx.exception.code, ERR_BAD_CREDENTIALS)

        self.store.remove(second["id"], "secret123")
        self.assertFalse(folder.exists())
        self.assertEqual([a["id"] for a in self.store.list()], [first["id"]])

        with self.assertRaises(AccountError) as ctx:
            self.store.remove(first["id"], "secret123")
        self.assertEqual(ctx.exception.code, ERR_DELETE_DEFAULT)

    def test_set_current_checks_account(self):
        with self.assertRaises(AccountError) as ctx:
            self.store.set_current("missing")
        self.assertEqual(ctx.exception.code, ERR_UNKNOWN_ACCOUNT)


if __name__ == "__main__":
    unittest.main()
