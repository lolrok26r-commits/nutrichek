"""Runs the interface smoke test (tests/ui/voice_smoke.js) when node and jsdom are available; skipped otherwise."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UI = os.path.join(ROOT, "tests", "ui")
sys.path.insert(0, ROOT)


def _jsdom_ready() -> bool:
    node = shutil.which("node")
    if not node:
        return False
    return subprocess.run([node, "-e", "require('jsdom')"], cwd=UI, capture_output=True).returncode == 0


@unittest.skipUnless(_jsdom_ready(), "node + jsdom are not installed (cd tests/ui && npm install)")
class VoiceInterfaceSmoke(unittest.TestCase):
    def test_qa_regressions(self):
        for script in ("batch_qa.js", "layout_smoke.js", "flow_smoke.js", "effects_smoke.js", "downloads_smoke.js"):
            with self.subTest(script=script):
                run = subprocess.run([shutil.which("node"), script], cwd=UI, capture_output=True,
                                     text=True, encoding="utf-8", timeout=60)
                self.assertEqual(run.returncode, 0, run.stdout[-1500:] + run.stderr[-1500:])

    def test_interactions(self):
        run = subprocess.run([shutil.which("node"), "detail_smoke.js"], cwd=UI, capture_output=True, text=True,
                             encoding="utf-8", timeout=120)
        self.assertEqual(run.returncode, 0, run.stdout[-3000:] + run.stderr[-1500:])
        self.assertNotIn("FAIL", run.stdout)
        self.assertGreaterEqual(run.stdout.count("PASS"), 23)

    def test_source_scan(self):
        run = subprocess.run([shutil.which("node"), "scan_smoke.js"], cwd=UI, capture_output=True, text=True,
                             encoding="utf-8", timeout=180)
        self.assertEqual(run.returncode, 0, run.stdout[-3000:] + run.stderr[-1500:])
        self.assertNotIn("FAIL", run.stdout)
        # Both motion modes must exercise all 18 source-mark and cleanup checks.
        for mode in ("normal", "reduced"):
            self.assertGreaterEqual(run.stdout.count(f"PASS {mode} "), 18)

    def test_viewer_and_messages(self):
        run = subprocess.run([shutil.which("node"), "viewer_smoke.js"], cwd=UI, capture_output=True, text=True,
                             encoding="utf-8", timeout=120)
        self.assertEqual(run.returncode, 0, run.stdout[-3000:] + run.stderr[-1500:])
        self.assertNotIn("FAIL", run.stdout)
        self.assertGreaterEqual(run.stdout.count("PASS"), 35)

    def test_update_arrival(self):
        run = subprocess.run([shutil.which("node"), "update_smoke.js"], cwd=UI, capture_output=True, text=True,
                             encoding="utf-8", timeout=120)
        self.assertEqual(run.returncode, 0, run.stdout[-3000:] + run.stderr[-1500:])
        self.assertNotIn("FAIL", run.stdout)
        self.assertGreaterEqual(run.stdout.count("PASS"), 18)

    def test_voice_interface(self):
        from backend import voices
        with tempfile.TemporaryDirectory() as tmp:
            catalog = os.path.join(tmp, "catalog.json")
            with open(catalog, "w", encoding="utf-8") as f:
                json.dump(voices.catalog(), f, ensure_ascii=False)
            run = subprocess.run([shutil.which("node"), "voice_smoke.js"], cwd=UI, capture_output=True, text=True,
                                 encoding="utf-8", env={**os.environ, "NC_CATALOG": catalog}, timeout=120)
        self.assertEqual(run.returncode, 0, run.stdout[-3000:] + run.stderr[-1500:])
        self.assertNotIn("FAIL", run.stdout)
        self.assertGreaterEqual(run.stdout.count("PASS"), 40)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class HyphenationRules(unittest.TestCase):
    def test_hyphenation(self):
        run = subprocess.run([shutil.which("node"), "hyphen_test.js"], cwd=UI, capture_output=True, text=True,
                             encoding="utf-8", timeout=60)
        self.assertEqual(run.returncode, 0, run.stdout[-2000:] + run.stderr[-1000:])
        self.assertNotIn("FAIL", run.stdout)


@unittest.skipUnless(_jsdom_ready(), "node + jsdom are not installed (cd tests/ui && npm install)")
class TagsAndCollections(unittest.TestCase):
    def test_filter_and_edit_tags(self):
        run = subprocess.run([shutil.which("node"), "tags_smoke.js"], cwd=UI, capture_output=True, text=True,
                             encoding="utf-8", timeout=120)
        self.assertEqual(run.returncode, 0, run.stdout[-2000:] + run.stderr[-1000:])
        self.assertNotIn("FAIL", run.stdout)
        self.assertGreaterEqual(run.stdout.count("PASS"), 10)


if __name__ == "__main__":
    unittest.main()
