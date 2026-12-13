import copy
import csv
import json
from pathlib import Path
import tempfile
import unittest

import bridge_deposit as cli
import deposit_diagnostic as d
import deposit_inclusion as proof

EX=cli.ROOT/"examples"


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.views=d.read_json(EX/"public-usdc-1007.rpc.json")
        self.proof=d.read_json(EX/"public-usdc-1007.inclusion.json")
        self.h=cli.DEMO

    def test_real_receipt_and_transaction(self):
        r=cli.check_case(self.h,self.views,self.proof, self.proof["block"]["hash"])
        self.assertTrue(r["independent_receipt_proof_verified"])
        self.assertTrue(r["inclusion"]["deposit_calldata_committed"])
        self.assertTrue(r["inclusion"]["caller_checkpoint_matched"])
        self.assertFalse(r["inclusion"]["independent_consensus_verified"])
        self.assertFalse(r["independently_verified_shellnet_credit"])

    def test_wrong_checkpoint(self):
        with self.assertRaisesRegex(d.Invalid,"checkpoint"):
            proof.validate(self.proof,self.views,self.h,"0x"+"01"*32)

    def test_checkpoint_without_receipt_rejected(self):
        with self.assertRaisesRegex(d.Invalid,"checkpoint"):
            cli.check_case(self.h,self.views,checkpoint=self.proof["block"]["hash"])

    def test_receipt_only_does_not_bind_call(self):
        self.proof["raw_transactions"]=None
        r=proof.validate(self.proof,self.views,self.h)
        self.assertEqual(r["status"],"receipt_root_rebuilt")
        self.assertFalse(r["transaction_hash_committed"])

    def test_tampered_receipt_root(self):
        r=self.proof["receipts"][1]
        r["logs"][1]["data"]=r["logs"][1]["data"][:-2]+"ff"
        with self.assertRaisesRegex(d.Invalid,"trie root"):
            proof.validate(self.proof,self.views,self.h)

    def test_tampered_raw_tx(self):
        r=self.proof["raw_transactions"][1]
        self.proof["raw_transactions"][1]=r[:-2]+("FF" if r[-2:]!="ff" else "00")
        with self.assertRaisesRegex(d.Invalid,"transaction trie"):
            proof.validate(self.proof,self.views,self.h)

    def test_wrong_header(self):
        self.proof["block"]["stateRoot"]="0x"+"12"*32
        with self.assertRaisesRegex(d.Invalid,"header"):
            proof.validate(self.proof,self.views,self.h)

    def test_wrong_receipt_order(self):
        self.proof["receipts"].reverse()
        with self.assertRaisesRegex(d.Invalid,"block order"):
            proof.validate(self.proof,self.views,self.h)

    def test_noncommitted_rpc_receipt_rejected(self):
        for v in self.views.values():
            v["receipt"]["cumulativeGasUsed"]="0x1"
        with self.assertRaisesRegex(d.Invalid,"differs from"):
            proof.validate(self.proof,self.views,self.h)

    def test_block_capture_fallback_to_receipt_only(self):
        def read(p,m,args):
            if m=="eth_getBlockReceipts":
                return self.proof["receipts"]
            self.assertEqual(m,"eth_getRawTransactionByHash")
            raise d.Unavailable("pruned")
        r=proof.capture(self.views,self.h,read)
        self.assertIsNone(r["raw_transactions"])
        self.assertEqual(proof.validate(r,self.views,self.h)["status"],"receipt_root_rebuilt")

    def test_batch_outputs_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as t:
            out=Path(t)/"batch"
            r=cli.batch(EX/"batch-demo.json",out)
            self.assertEqual(r["cases"],3)
            self.assertEqual(r["corroborated"],3)
            with (out/"results.csv").open(newline="",encoding="utf-8") as f:
                rows=list(csv.DictReader(f))
            self.assertEqual(rows[0]["receipt_proof"],"receipt_and_transaction_roots_rebuilt")
            self.assertEqual(rows[0]["shellnet"],"shellnet_finalization_message_matched")
            self.assertEqual(rows[2]["receipt_proof"],"not_checked")
            self.assertIn("testnet only",(out/"report.html").read_text())
            with self.assertRaises(FileExistsError):
                cli.batch(EX/"batch-demo.json",out)

    def test_batch_escapes_text(self):
        row={k:"<script>alert(1)</script>" for k in cli.CSV_FIELDS}
        html=cli.render_report([row])
        self.assertNotIn("<script>",html)
        self.assertIn("&lt;script&gt;",html)

    def test_batch_conflicting_duplicates(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"cases.json"
            p.write_text(json.dumps([{"transaction":self.h,"views":x}
                                     for x in ("a.json","b.json")]))
            with self.assertRaisesRegex(d.Invalid,"duplicate transaction"):
                cli.batch(p,Path(t)/"output")

    def test_batch_rejects_path_escape(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            sub=root/"case"
            sub.mkdir()
            (root/"outside.json").write_text("{}")
            p=sub/"cases.json"
            p.write_text(json.dumps([{"transaction":self.h,"views":"../outside.json"}]))
            out=root/"output"
            self.assertEqual(cli.batch(p,out)["corroborated"],0)
            r=d.read_json(out/"results.json")
            self.assertIn("within the manifest directory",r[0]["reason"])


if __name__=="__main__":
    unittest.main()
