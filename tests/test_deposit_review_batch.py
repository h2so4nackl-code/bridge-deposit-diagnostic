import csv
from io import StringIO
from pathlib import Path
import tempfile
import unittest

import deposit_capsule as cap
import deposit_diagnostic as d
import deposit_review_batch as group

ROOT = Path(__file__).resolve().parents[1] / "examples"
H = "0xf3db940aab7288334d7e2c311041f146aa482a3d2e98862657e4ddfd35c6aa5a"


class BatchReviewTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def case(self, name, full):
        path = self.root / name
        cap.pack(H, d.read_json(ROOT / "public-usdc-1283.rpc.json"),
                 d.read_json(ROOT / "public-usdc-1283.inclusion.json"),
                 d.read_json(ROOT / "public-usdc-1283.shellnet.json") if full else None, path)
        return path

    def test_isolation_order_and_duplicate(self):
        full, partial = self.case("full.json", True), self.case("partial.json", False)
        duplicate = self.root / "copied.json"
        duplicate.write_bytes(full.read_bytes())
        corrupt = self.root / "invalid.json"
        corrupt.write_text('{"do_not_echo":"private-value"}')
        paths = [corrupt, full, self.root / "missing", duplicate, partial, self.root]
        result = group.review_batch(paths)
        self.assertEqual(result, group.review_batch(paths))
        self.assertTrue(result["needs_review"])
        self.assertEqual([x["status"] for x in result["entries"]],
                         ["invalid","replayed","missing","duplicate","incomplete","unreadable"])
        self.assertEqual(result["entries"][3]["duplicate_of"], 2)
        self.assertEqual(result["summary"]["incomplete"], 1)
        self.assertNotIn("private-value", str(result))
        self.assertNotIn(str(self.root), str(result))
        self.assertFalse(result["independent_credit_or_finality_verified"])

    def test_successful_duplicate_and_csv(self):
        full = self.case("full.json", True)
        result = group.review_batch([full, full])
        self.assertFalse(result["needs_review"])
        rows = list(csv.DictReader(StringIO(group.render_csv(result))))
        self.assertEqual(rows[1]["duplicate_of"], "1")
        self.assertEqual(rows[0]["transaction"], H)

    def test_bound(self):
        for inputs in ([], [self.root]*21):
            with self.assertRaisesRegex(ValueError, "capsule paths"):
                group.review_batch(inputs)
