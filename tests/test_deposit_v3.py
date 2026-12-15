from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import deposit_demo as demo
import deposit_review_batch as batch

ROOT = Path(__file__).resolve().parents[1] / "examples"


class ReleaseTest(unittest.TestCase):
    def test_public_demo_is_deterministic_and_does_not_call_providers(self):
        with patch("deposit_diagnostic.rpc", side_effect=AssertionError("RPC called")), \
             patch("deposit_shellnet.scan", side_effect=AssertionError("scan called")):
            first, second = demo.run(ROOT), demo.run(ROOT)
        self.assertEqual(first, second)
        self.assertEqual(first["entries"][0]["transaction"], demo.HASH)
        self.assertIn("shellnet_finalization_message_matched", batch.render_html(first))
        self.assertFalse(first["network_accessed"])

    def test_html_escapes_selected_columns_and_drops_other_fields(self):
        sample = demo.run(ROOT)
        sample["entries"][0]["review_flags"] = ["<example>&"]
        sample["entries"][0]["raw_evidence"] = "excluded-marker"
        html = batch.render_html(sample)
        self.assertNotIn("<example>", html)
        self.assertIn("&lt;example&gt;&amp;", html)
        self.assertNotIn("excluded-marker", html)
        self.assertNotIn("<script", html)
        self.assertIn("default-src 'none'", html)
        self.assertIn("not independent inclusion or balance proofs", html)

    def test_missing_paths_are_not_in_html(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = batch.render_html(batch.review_batch([Path(tmp) / "hidden-name.json"]))
        self.assertIn("capsule_file_missing", report)
        self.assertNotIn("hidden-name.json", report)
