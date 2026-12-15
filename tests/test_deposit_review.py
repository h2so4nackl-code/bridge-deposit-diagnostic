from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

import deposit_capsule as cap
import deposit_diagnostic as d
import deposit_review as review

ROOT = Path(__file__).resolve().parents[1] / "examples"
H = "0xf3db940aab7288334d7e2c311041f146aa482a3d2e98862657e4ddfd35c6aa5a"


def observation(shell):
    return cap.verify({
        "schema": cap.SCHEMA, "transaction": H,
        "views": d.read_json(ROOT / "public-usdc-1283.rpc.json"),
        "inclusion": d.read_json(ROOT / "public-usdc-1283.inclusion.json"),
        "shellnet": d.read_json(ROOT / "public-usdc-1283.shellnet.json") if shell else None,
    })


def changes(a, b):
    return {r["component"]: r["change"] for r in review.compare(a, b)["changes"]}


class ReviewTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.full, cls.partial = observation(True), observation(False)

    def test_compare_shellnet_evidence_added_missing_and_absent(self):
        self.assertEqual(changes(self.partial, self.full)["shellnet_messages"], "added")
        self.assertEqual(changes(self.full, self.partial)["shellnet_messages"], "missing_after")
        self.assertEqual(changes(self.partial, self.partial)["shellnet_messages"], "not_provided_in_both")

    def test_source_scope_conflict_and_regression(self):
        weakened = deepcopy(self.full)
        weakened["sepolia_commitments"]["deposit_calldata_committed"] = False
        self.assertEqual(changes(self.full, weakened)["sepolia_transaction_binding"], "regressed")
        weakened["sepolia_commitments"]["block_hash"] = "0x" + "0"*64
        self.assertEqual(changes(self.full, weakened)["shellnet_messages"], "not_comparable")
        weakened["transaction"] = "0x" + "0"*64
        with self.assertRaisesRegex(ValueError, "different transactions"):
            review.compare(self.full, weakened)

    def test_report_is_stable_and_not_raw(self):
        obj = dict(self.full, capsule_sha256="0x"+"0"*64, capsule_digest_matched_external=False)
        report = review.render(obj)
        self.assertEqual(report, review.render(obj))
        self.assertIn("finalization message matched", report)
        self.assertIn("No independent Shellnet credit", report)
        self.assertNotIn('"events"', report)

    def test_missing_and_invalid_are_distinct(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "capsule.json"
            with self.assertRaisesRegex(ValueError, "before: capsule file missing"):
                review.read(path, "before")
            path.write_text('{"unexpected":"secret placeholder"}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "after: capsule could not be validated"):
                review.read(path, "after")

    def test_mixed_and_reduced_messages(self):
        mixed = deepcopy(self.full)
        evidence = mixed["shellnet_message_evidence"]
        evidence["status"] = "mixed_shellnet_observations"
        evidence["events"].append({"message_id":"0x"+"0"*64, "event":"DepositRefused"})
        self.assertEqual(changes(self.full, mixed)["shellnet_messages"], "mixed_after")
        self.assertEqual(changes(mixed, self.full)["shellnet_messages"], "regressed")
