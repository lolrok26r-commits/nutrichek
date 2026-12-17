import unittest

from backend.batch import parse_claims
from backend.claims_file import read_claims_file
from backend.errors import AppError
from backend.storage import Storage


class BatchQA(unittest.TestCase):
    def test_limit(self):
        claim = "😀" * 500
        self.assertEqual(parse_claims("1. " + claim), [claim])
        with self.assertRaises(AppError) as caught:
            parse_claims("ok\n\n- " + claim + "12")
        self.assertIn("Строка 3: 502", caught.exception.message)

    def test_import_preserves_tail_until_validation(self):
        claim = 'a' * 508 + 'TAIL'
        for name, content in [('test.txt', claim), ('test.csv', 'claim,number\n' + claim + ',1')]:
            with self.subTest(name=name):
                imported = read_claims_file(name, content.encode())
                self.assertEqual(imported, claim)
                with self.assertRaises(AppError) as caught:
                    parse_claims(imported)
                self.assertIn("Строка 1: 512", caught.exception.message)

    def test_exclusions(self):
        db = Storage(":memory:")
        self.addCleanup(db.close)
        sid = db.create_session()["id"]
        db.add_exchange(sid, {"text": "a"}, {"verdict": "yes"})
        items = [{"verdict": v} for v in ("yes", "error", "error", "unclear", "skipped")]
        db.add_exchange(sid, {"text": "b"}, {"kind": "batch", "items": items})
        d = db.stats()
        self.assertEqual((d["checks"], d["yes_share"], d["errors"], d["skipped"]), (3, 100, 2, 1))
