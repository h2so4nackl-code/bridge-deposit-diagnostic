import json
from pathlib import Path
import tempfile
import unittest

import deposit_capsule as cap
import deposit_diagnostic as d

ROOT = Path(__file__).resolve().parents[1] / "examples"
H = "0xf3db940aab7288334d7e2c311041f146aa482a3d2e98862657e4ddfd35c6aa5a"


class CapsuleTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "capsule.json"
        self.views = d.read_json(ROOT / "public-usdc-1283.rpc.json")
        self.proof = d.read_json(ROOT / "public-usdc-1283.inclusion.json")
        self.shell = d.read_json(ROOT / "public-usdc-1283.shellnet.json")

    def pack(self, shell=True):
        return cap.pack(H, self.views, self.proof, self.shell if shell else None, self.path)

    def test_roundtrip_pinned_digest_and_external_block(self):
        pack = self.pack()
        result = cap.replay(self.path, pack["sepolia_commitments"]["block_hash"], pack["capsule_sha256"])
        self.assertTrue(result["capsule_digest_matched_external"])
        self.assertTrue(result["sepolia_commitments"]["caller_checkpoint_matched"])
        self.assertTrue(result["sepolia_commitments"]["deposit_calldata_committed"])
        self.assertEqual(result["shellnet_message_evidence"]["status"], "shellnet_finalization_message_matched")
        self.assertFalse(result["shellnet_consensus_or_credit_verified"])
        self.assertFalse(result["network_accessed"])

    def test_source_only_is_explicit(self):
        result = self.pack(False)
        self.assertEqual(result["shellnet_message_evidence"]["status"], "not_provided")
        self.assertFalse(result["capsule_digest_matched_external"])

    def test_digest_and_checkpoint_mismatch(self):
        self.pack()
        with self.assertRaisesRegex(ValueError, "digest differs"):
            cap.replay(self.path, expected_digest="0x" + "00"*32)
        with self.assertRaises(ValueError):
            cap.replay(self.path, checkpoint="0x" + "00"*32)

    def test_existing_file_is_not_overwritten(self):
        self.path.write_bytes(b"keep")
        with self.assertRaises(FileExistsError):
            self.pack()
        self.assertEqual(self.path.read_bytes(), b"keep")

    def test_canonical_json_and_strict_schema(self):
        self.pack()
        original = self.path.read_bytes()
        self.path.write_bytes(b" " + original)
        with self.assertRaisesRegex(ValueError, "noncanonical"):
            cap.replay(self.path)
        doc = json.loads(original)
        doc["trusted"] = True
        self.path.write_bytes(cap.encode(doc))
        with self.assertRaisesRegex(ValueError, "schema"):
            cap.replay(self.path)

    def test_unrelated_observations_do_not_create_output(self):
        self.shell["events"][0]["decoded_event"]["deposit_id"] = "999999"
        with self.assertRaisesRegex(ValueError, "does not match"):
            self.pack()
        self.assertFalse(self.path.exists())
