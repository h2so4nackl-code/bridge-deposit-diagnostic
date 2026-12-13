import copy
import unittest

import bridge_deposit as cli
import deposit_diagnostic as d
import deposit_shellnet as s


class ShellnetTests(unittest.TestCase):
    def setUp(self):
        e=cli.ROOT/"examples"
        self.tx="0xf3db940aab7288334d7e2c311041f146aa482a3d2e98862657e4ddfd35c6aa5a"
        self.views=d.read_json(e/"public-usdc-1283.rpc.json")
        self.dep=d.diagnose(self.tx,self.views,fixture=True)["source"]
        self.capture=d.read_json(e/"public-usdc-1283.shellnet.json")
        self.item=self.capture["events"][0]

    def test_existing_finalization_message_replays(self):
        r=s.replay(self.dep,self.capture)
        self.assertEqual(r["status"],"shellnet_finalization_message_matched")
        self.assertTrue(r["events"][0]["boc_hash_matched"])
        self.assertFalse(r["canonical_block_inclusion_verified"])
        self.assertFalse(r["recipient_balance_independently_verified"])
        self.assertNotIn("delivery",r["events"][0])

    def test_other_deposit_not_accepted(self):
        self.dep["deposit_id"]="999"
        with self.assertRaisesRegex(d.Invalid,"does not match"):
            s.replay(self.dep,self.capture)

    def test_altered_message_boc_invalid(self):
        value=self.item["boc"]
        self.item["boc"]=value[:-8]+("AAAA" if value[-8:-4]!="AAAA" else "BBBB")+value[-4:]
        with self.assertRaises(ValueError):
            s.replay(self.dep,self.capture)

    def test_wrong_message_hash(self):
        self.item["decoded_event"]["message_id"]="0x"+"01"*32
        with self.assertRaisesRegex(d.Invalid,"hash mismatch"):
            s.replay(self.dep,self.capture)

    def test_forged_decoded_event_cannot_override_boc(self):
        self.item["decoded_event"]["event"]="DepositRefused"
        with self.assertRaisesRegex(d.Invalid,"external destination"):
            s.replay(self.dep,self.capture)

    def test_duplicate_messages_are_deduplicated(self):
        self.capture["events"].append(copy.deepcopy(self.item))
        r=s.replay(self.dep,self.capture)
        self.assertEqual(len(r["events"]),1)

    def test_absence_from_bounded_scan_is_not_failure(self):
        def read(_):
            return {"account":{"events":{"edges":[],"pageInfo":{"hasPreviousPage":False}}}}
        r=s.scan(self.dep,1,read)
        self.assertEqual(r["status"],"not_observed_in_bounded_shellnet_scan")

    def test_graph_error_is_inconclusive(self):
        def read(_):
            raise d.Unavailable("provider unavailable")
        self.assertEqual(s.scan(self.dep,1,read)["status"],"shellnet_inconclusive")

    def test_delivery_amount_comparison(self):
        ev=self.item["decoded_event"]
        delivery={"id":"ab"*32,"dst":self.dep["shellnet_recipient"],"msg_type":0,
                  "dst_transaction":{"id":"cd"*32,"aborted":False},
                  "value_other":[{"currency":3.0,"value":hex(int(self.dep["amount_base_units"]))}]}
        obj={"src_transaction":{"id":"ef"*32,"aborted":False,"out_messages":[
            {"id":ev["message_id"][2:],"msg_type":2},delivery]}}
        self.assertEqual(s.trace_delivery(obj,self.dep,ev)["asset_transfer_status"],
                         "indexer_reports_exact_asset_transfer")
        delivery["value_other"][0]["value"]="0x2"
        self.assertEqual(s.trace_delivery(obj,self.dep,ev)["asset_transfer_status"],
                         "indexer_asset_amount_mismatch")
        delivery["value_other"].append({"currency":3.0,"value":"0x2"})
        self.assertEqual(s.trace_delivery(obj,self.dep,ev)["asset_transfer_status"],"ambiguous_currency_entries")

    def test_recipient_execution_must_be_successful(self):
        ev=self.item["decoded_event"]
        obj={"src_transaction":{"id":"ef"*32,"aborted":False,"out_messages":[
            {"id":ev["message_id"][2:],"msg_type":2},
            {"id":"ab"*32,"dst":self.dep["shellnet_recipient"],"msg_type":0,
             "dst_transaction":{"id":"cd"*32,"aborted":True}}]}}
        r=s.trace_delivery(obj,self.dep,ev)
        self.assertEqual(r["status"],"recipient_transaction_not_observed_successful")


if __name__=="__main__":
    unittest.main()
