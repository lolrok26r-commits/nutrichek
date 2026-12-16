"""Update download and self-replacement on Windows and macOS (no network, no real app launch)."""
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import updater  # noqa: E402


RELEASE = {
    "tag_name": "v1.3.64",
    "html_url": "https://github.com/lolrok26r-commits/nutrichek/releases/tag/v1.3.64",
    "body": "notes",
    "assets": [
        {"name": "NutriChek.exe",
         "browser_download_url": "https://github.com/x/y/releases/download/v1.3.64/NutriChek.exe"},
        {"name": "NutriChek.dmg",
         "browser_download_url": "https://github.com/x/y/releases/download/v1.3.64/NutriChek.dmg"},
    ],
}


class AssetChoiceTests(unittest.TestCase):
    def info_for(self, platform):
        with mock.patch.object(updater.sys, "platform", platform), \
             mock.patch.object(updater.sys, "frozen", True, create=True):
            return updater.check("1.3.63", lambda url: RELEASE)

    def test_windows_takes_the_exe_and_macos_takes_the_dmg(self):
        win = self.info_for("win32")
        mac = self.info_for("darwin")
        self.assertTrue(win["available"])
        self.assertTrue(win["install_url"].endswith("NutriChek.exe"))
        self.assertTrue(mac["install_url"].endswith("NutriChek.dmg"))

    def test_running_from_source_offers_no_install(self):
        with mock.patch.object(updater.sys, "platform", "win32"), \
             mock.patch.object(updater.sys, "frozen", False, create=True):
            info = updater.check("1.3.63", lambda url: RELEASE)
        self.assertIsNone(info["install_url"])


class SelfReplaceTests(unittest.TestCase):
    def test_windows_helper_waits_moves_and_restarts(self):
        tmp = tempfile.mkdtemp()
        new_exe = os.path.join(tmp, "NutriChek-new.exe")
        target = os.path.join(tmp, "NutriChek.exe")
        with open(new_exe, "wb") as fh:
            fh.write(b"new")
        captured = {}

        def popen(args, **kw):
            captured["args"], captured["kw"] = args, kw
            return object()

        with mock.patch.dict(os.environ, {"_MEIPASS": "old", "_PYI_APPLICATION_HOME_DIR": "old"}), \
             mock.patch.object(updater.subprocess, "Popen", popen):
            updater.self_replace(new_exe, target)

        script = os.path.join(tmp, "nutrichek-update.cmd")
        self.assertTrue(os.path.isfile(script))
        with open(script, encoding="utf-8") as fh:
            body = fh.read()
        self.assertIn("move /Y", body)
        self.assertIn(":retry", body)
        self.assertIn('start ""', body)
        self.assertIn(new_exe, body)
        self.assertIn(target, body)
        self.assertEqual(captured["args"][0], "cmd")
        self.assertEqual(captured["args"][2], script)
        self.assertNotIn("_MEIPASS", captured["kw"]["env"])
        self.assertNotIn("_PYI_APPLICATION_HOME_DIR", captured["kw"]["env"])

    def test_macos_helper_attaches_copies_and_reopens_the_bundle(self):
        tmp = tempfile.mkdtemp()
        dmg = os.path.join(tmp, "NutriChek.dmg")
        open(dmg, "wb").close()
        bundle = os.path.join(tmp, "Applications", "NutriChek.app")
        os.makedirs(bundle)
        mount = "/Volumes/NutriChek"              # the function only accepts a /Volumes mountpoint
        new_app = os.path.join(tmp, "NutriChek.app")
        real_isdir = os.path.isdir

        def isdir(path):
            if path == new_app or str(path).startswith("/Volumes"):
                return True
            return real_isdir(path)

        def run(cmd, **kw):
            if cmd[0] == "hdiutil" and cmd[1] == "attach":
                out = f"/dev/disk4s1\tApple_HFS\t{mount}\n"
                return subprocess.CompletedProcess(cmd, 0, stdout=out, stderr="")
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

        captured = {}

        def popen(args, **kw):
            captured["args"], captured["kw"] = args, kw
            return object()

        lines = []
        with mock.patch.object(updater.subprocess, "run", run), \
             mock.patch.object(updater.subprocess, "Popen", popen), \
             mock.patch.object(updater.os.path, "isdir", isdir), \
             mock.patch.object(updater.os, "getpid", lambda: 4242):
            updater.self_replace_mac(dmg, bundle, log=lines.append)

        script = os.path.join(tmp, "nutrichek-update.sh")
        self.assertTrue(os.path.isfile(script))
        with open(script, encoding="utf-8") as fh:
            body = fh.read()
        self.assertIn("PID=4242", body)
        self.assertIn("ditto", body)
        self.assertIn("codesign --force --deep --sign -", body)
        self.assertIn('open "$BUNDLE"', body)
        self.assertIn(bundle, body)
        self.assertIn(dmg, body)
        self.assertEqual(captured["args"], ["/bin/bash", script])
        self.assertTrue(captured["kw"]["start_new_session"])
        self.assertTrue(any("hdiutil attach rc=0" in line for line in lines))
        self.assertTrue(any("ditto rc=0" in line for line in lines))


if __name__ == "__main__":
    unittest.main()
