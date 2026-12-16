"""Profiles through the Python API: login gate, separate data, one shared API key (offline)."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.api import Api  # noqa: E402


class ProfilesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.api = Api(self.tmp.name)

    def tearDown(self):
        self.api._close_profile()
        self.tmp.cleanup()

    def test_existing_install_opens_without_login_and_survives_registration(self):
        boot = self.api.bootstrap()
        self.assertTrue(boot["ok"])
        self.assertTrue(boot["data"]["accounts"]["implicit"])
        self.assertTrue(boot["data"]["accounts"]["signed_in"])
        title = boot["data"]["sessions"][0]["title"]

        made = self.api.register("anna@example.com", "secret123", "Анна")
        self.assertTrue(made["ok"], made)
        self.assertFalse(made["data"]["state"]["accounts"]["implicit"])
        self.assertEqual(made["data"]["state"]["sessions"][0]["title"], title)   # same folder, same chats

    def test_second_profile_has_its_own_folder_and_chats(self):
        first = self.api.register("first@example.com", "secret123")
        self.assertTrue(first["ok"], first)
        made = self.api.create_session()
        self.assertTrue(made["ok"], made)
        self.api.rename_session(made["data"]["id"], "Только у первого")

        second = self.api.register("second@example.com", "secret123")
        self.assertTrue(second["ok"], second)
        titles = [s["title"] for s in self.api.bootstrap()["data"]["sessions"]]
        self.assertNotIn("Только у первого", titles)

        self.api.logout()
        self.assertFalse(self.api.bootstrap()["data"]["accounts"]["signed_in"])
        self.assertEqual(self.api.get_messages("x")["code"], "auth_required")

        back = self.api.login("first@example.com", "secret123")
        self.assertTrue(back["ok"], back)
        titles = [s["title"] for s in self.api.bootstrap()["data"]["sessions"]]
        self.assertIn("Только у первого", titles)

    def test_api_key_is_shared_between_profiles(self):
        self.api.register("first@example.com", "secret123")
        self.api.save_settings({"api_key": "sk-shared-key", "model_id": "vendor/model-a"})
        self.api.register("second@example.com", "secret123")
        self.assertEqual(self.api._settings.api_key, "sk-shared-key")
        self.assertEqual(self.api.get_settings()["data"]["model_id"], "vendor/model-a")

    def test_theme_is_shared_but_personal_settings_are_not(self):
        self.api.register("first@example.com", "secret123")
        self.api.save_settings({"tts_voice": "anna", "theme": "dark"})
        self.api.register("second@example.com", "secret123")
        self.assertEqual(self.api.get_settings()["data"]["theme"], "dark")
        self.assertEqual(self.api.get_settings()["data"]["tts_voice"], "")

    def test_wrong_password_keeps_previous_profile_closed(self):
        self.api.register("first@example.com", "secret123")
        self.api.logout()
        bad = self.api.login("first@example.com", "wrongpass")
        self.assertFalse(bad["ok"])
        self.assertEqual(bad["code"], "bad_credentials")
        self.assertFalse(self.api.bootstrap()["data"]["accounts"]["signed_in"])

    def test_change_password_and_delete(self):
        self.api.register("first@example.com", "secret123")
        self.api.logout()
        self.api.register("second@example.com", "secret123")
        self.assertTrue(self.api.change_password("secret123", "newsecret1")["ok"])
        self.assertTrue(self.api.delete_account("newsecret1")["ok"])
        emails = [p["email"] for p in self.api.bootstrap()["data"]["accounts"]["profiles"]]
        self.assertEqual(emails, ["first@example.com"])

    def test_default_profile_cannot_be_deleted(self):
        self.api.register("first@example.com", "secret123")
        res = self.api.delete_account("secret123")
        self.assertFalse(res["ok"])
        self.assertEqual(res["code"], "cannot_delete_default")


if __name__ == "__main__":
    unittest.main()
