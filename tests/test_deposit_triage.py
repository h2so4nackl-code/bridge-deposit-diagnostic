import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import deposit_capsule as cap
from deposit_demo import HASH
from deposit_diagnostic import read_json
import deposit_triage as triage

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


class SupportTriageTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "local-only-filename.json"

    def capsule(self, complete):
        cap.pack(HASH, read_json(EXAMPLES/"public-usdc-1283.rpc.json"),
                 read_json(EXAMPLES/"public-usdc-1283.inclusion.json"),
                 read_json(EXAMPLES/"public-usdc-1283.shellnet.json") if complete else None, self.path)

    def test_complete_replay_and_privacy_by_default(self):
        self.capsule(True)
        out = triage.support_triage(self.path)
        self.assertEqual(out["status"], "reviewable_evidence")
        self.assertEqual(out["observations"]["shellnet_messages"], "shellnet_finalization_message_matched")
        self.assertNotIn(HASH, json.dumps(out))
        self.assertNotIn(self.path.name, json.dumps(out))
        self.assertFalse(out["scope"]["independent_shellnet_credit_verified"])
        self.assertEqual(triage.support_triage(self.path, True)["public_ids"]["transaction"], HASH)

    def test_source_only_is_incomplete_not_a_transfer_result(self):
        self.capsule(False)
        out = triage.support_triage(self.path)
        self.assertEqual(out["status"], "incomplete_evidence")
        self.assertIn("Provide saved Shellnet", out["evidence_gaps"][0])

    def test_missing_and_invalid_are_not_reviewable(self):
        self.assertEqual(triage.support_triage(self.path)["observations"]["capsule"], "missing")
        self.path.write_text("local-only-content", encoding="utf-8")
        out = triage.support_triage(self.path, True)
        self.assertEqual(out["observations"]["capsule"], "invalid")
        self.assertNotIn("local-only-content", json.dumps(out))
        self.assertNotIn("public_ids", out)
