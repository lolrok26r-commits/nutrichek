"""The Windows vault (DPAPI): the key is encrypted for this Windows user, and broken tokens mean «no key»."""
import sys
import unittest
from unittest import mock

import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import vault  # noqa: E402


class DefaultVaultTest(unittest.TestCase):
    def test_no_vault_outside_windows(self):
        with mock.patch.object(sys, "platform", "linux"):
            self.assertIsNone(vault.default_vault())

    def test_broken_token_is_none_not_an_exception(self):
        if sys.platform != "win32":
            self.skipTest("DPAPI exists on Windows only")
        v = vault.WindowsVault()
        self.assertIsNone(v.unprotect("!!!not base64!!!"))
        self.assertIsNone(v.unprotect("YWJjZGVmZ2hpamtsbW5vcA=="))   # valid base64, not DPAPI data


@unittest.skipUnless(sys.platform == "win32", "DPAPI exists on Windows only")
class WindowsVaultTest(unittest.TestCase):
    def test_round_trip_and_no_plain_text(self):
        v = vault.default_vault()
        self.assertIsNotNone(v, "the system store must be reachable on Windows")
        token = v.protect("sk-secret-1234567890")
        self.assertNotIn("sk-secret", token)
        self.assertEqual(v.unprotect(token), "sk-secret-1234567890")

    def test_unicode_survives(self):
        v = vault.WindowsVault()
        self.assertEqual(v.unprotect(v.protect("ключ-с-кириллицей")), "ключ-с-кириллицей")


if __name__ == "__main__":
    unittest.main()
