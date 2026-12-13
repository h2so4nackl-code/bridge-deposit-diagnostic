import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import deposit_diagnostic as d

ROOT = Path(__file__).resolve().parents[1]
TX = "0x" + "e1"*32
BLOCK = "0x" + "e2"*32
SENDER = "0x" + "e3"*20
RECIPIENT = "0x" + "e4"*32
MSG = "0x" + "e5"*32
AMOUNT = 5000
NUMBER = d.DEPLOY + 123
TIME = 1797000000


def word(value):
    return f"{value:064x}" if isinstance(value, int) else value[2:].zfill(64)


def fixture(asset="USDC"):
    token,(_,to) = next((k,v) for k,v in d.TOKENS.items() if v[0] == asset)
    base = dict(transactionHash=TX, blockHash=BLOCK, blockNumber=hex(NUMBER), removed=False)
    log = dict(base, address=d.BRIDGE, topics=[d.DEPOSIT,"0x"+word(14),"0x"+word(SENDER)],
               data="0x"+word(AMOUNT)+word(RECIPIENT)+word(TIME)+word(token),logIndex="0x16")
    transfer = dict(base, address=token, topics=[d.TRANSFER,"0x"+word(SENDER),"0x"+word(to)],
                    data="0x"+word(AMOUNT), logIndex="0x14")
    r = dict(transactionHash=TX, blockHash=BLOCK, blockNumber=hex(NUMBER),
             status="0x1", transactionIndex="0x0", logs=[transfer, log])
    t = dict(hash=TX, blockHash=BLOCK, blockNumber=hex(NUMBER), transactionIndex="0x0", to=d.BRIDGE,
             input=d.SELECTOR+word(token)+word(AMOUNT)+word(RECIPIENT), **{"from":SENDER})
    b = dict(number=hex(NUMBER),hash=BLOCK,timestamp=hex(TIME),transactions=[TX])
    return dict(chain_id=hex(d.CHAIN), transaction=t, receipt=r, block=b,
                finalized=dict(number=hex(NUMBER+1),hash="0x"+"e6"*32))


def shell_event(event="DepositFinalized"):
    result = dict(emitter=d.SHELL_BRIDGE,chain_id=d.CHAIN,source_bridge=d.BRIDGE,dapp_id="0",
                  deposit_id="14",recipient="0:"+RECIPIENT[2:],amount_base_units=str(AMOUNT),
                  event=event,message_id=MSG)
    if event=="DepositRefused":
        result["reason"]=224
    return result


def both(v=None):
    v = fixture() if v is None else v
    return dict(arbitrum=v,publicnode=copy.deepcopy(v))


class DepositTests(unittest.TestCase):
    def test_usdc(self):
        r=d.diagnose(TX,both(),fixture=True)
        self.assertEqual(r["status"],"source_deposit_corroborated")
        self.assertEqual(r["source"]["token_action"],"custody_transfer")
        self.assertEqual(r["source"]["receipt_log_position"],1)
        self.assertEqual(r["source"]["block_log_index"],22)
        self.assertEqual(r["source"]["deposit_id"],"14")
        self.assertEqual(r["finality"],"reported_finalized_by_both")
        self.assertFalse(r["transaction_submitted"])
        self.assertFalse(r["independent_receipt_proof_verified"])
        self.assertEqual(r["evidence"],"offline_input_replay")
        self.assertEqual(r["shellnet"]["status"],"not_checked")

    def test_nackl(self):
        r=d.diagnose(TX,both(fixture("NACKL")))
        self.assertEqual(r["source"]["token_action"],"burn")
        self.assertEqual(r["source"]["asset"],"NACKL")

    def test_incomplete(self):
        v=fixture()
        v["receipt"]=None
        self.assertEqual(d.diagnose(TX,both(v))["status"],"not_observed")

    def test_single_provider(self):
        v=both()
        v["publicnode"]=None
        self.assertEqual(d.diagnose(TX,v)["status"],"source_inconclusive")

    def test_disagree(self):
        v=both()
        v["publicnode"]["receipt"]["status"]="0x0"
        self.assertEqual(d.diagnose(TX,v)["status"],"source_views_disagree")

    def test_reverted(self):
        v=fixture()
        v["receipt"]["status"]="0x0"
        self.assertEqual(d.diagnose(TX,both(v))["status"],"source_reverted")

    def test_other_network(self):
        v=fixture()
        v["chain_id"]="0x1"
        self.assertEqual(d.diagnose(TX,both(v))["status"],"source_inconclusive")

    def test_not_a_bridge_call(self):
        v=fixture()
        v["transaction"]["to"]=SENDER
        self.assertEqual(d.diagnose(TX,both(v))["status"],"not_direct_bridge_call")

    def test_wrong_selector(self):
        v=fixture()
        v["transaction"]["input"]="0x12345678"
        self.assertEqual(d.diagnose(TX,both(v))["status"],"not_deposit_call")

    def test_no_deposit_log(self):
        v=fixture()
        v["receipt"]["logs"].pop()
        self.assertEqual(d.diagnose(TX,both(v))["status"],"deposit_event_not_observed")

    def test_no_debit(self):
        v=fixture()
        v["receipt"]["logs"].pop(0)
        self.assertEqual(d.diagnose(TX,both(v))["status"],"source_inconclusive")

    def test_duplicate_deposit_event(self):
        v=fixture()
        v["receipt"]["logs"].append(v["receipt"]["logs"][-1])
        self.assertEqual(d.diagnose(TX,both(v))["status"],"source_inconclusive")

    def test_log_hash_must_match(self):
        v=fixture()
        v["receipt"]["logs"][-1]["transactionHash"]=BLOCK
        self.assertEqual(d.diagnose(TX,both(v))["status"],"source_inconclusive")

    def test_removed_log_must_not_pass(self):
        v=fixture()
        v["receipt"]["logs"][-1]["removed"]=True
        self.assertEqual(d.diagnose(TX,both(v))["status"],"source_inconclusive")

    def test_bad_calldata(self):
        v=fixture()
        v["transaction"]["input"]=v["transaction"]["input"][:-64]+word(NUMBER)
        self.assertEqual(d.diagnose(TX,both(v))["status"],"source_inconclusive")

    def test_bad_address_padding(self):
        v=fixture()
        v["receipt"]["logs"][-1]["topics"][2]="0x01"+word(SENDER)[2:]
        self.assertEqual(d.diagnose(TX,both(v))["status"],"source_inconclusive")

    def test_incorrect_block_index(self):
        v=fixture()
        v["block"]["transactions"]=[BLOCK]
        self.assertEqual(d.diagnose(TX,both(v))["status"],"source_inconclusive")

    def test_finality_missing_or_hash_conflicting(self):
        for final in (None,dict(number=hex(NUMBER),hash=MSG)):
            with self.subTest(final=final):
                v=both()
                v["publicnode"]["finalized"]=final
                self.assertEqual(d.diagnose(TX,v)["finality"],"not_corroborated")

    def test_shellnet_finalized(self):
        r=d.diagnose(TX,both(),[shell_event(),shell_event()])
        self.assertEqual(r["shellnet"]["status"],"imported_finalization_event_matches")
        self.assertFalse(r["independently_verified_shellnet_credit"])
        self.assertEqual(len(r["shellnet"]["matched_events"]),1)

    def test_shellnet_refused_and_mixed(self):
        refusal=shell_event("DepositRefused")
        self.assertEqual(d.diagnose(TX,both(),[refusal])["shellnet"]["status"],"imported_refusal_event_matches")
        self.assertEqual(d.diagnose(TX,both(),[refusal,shell_event()])["shellnet"]["status"],
                         "mixed_imported_events_review_attempts")

    def test_shellnet_wrong_identity(self):
        for field in ("emitter","source_bridge","amount_base_units","dapp_id","deposit_id","recipient","chain_id"):
            with self.subTest(field=field):
                e=shell_event()
                e[field]="different"
                self.assertEqual(d.diagnose(TX,both(),[e])["shellnet"]["status"],
                                 "matching_shellnet_event_not_observed")

    def test_json_duplicate_keys(self):
        with self.assertRaises(d.Invalid):
            d.decode(b'{"x":1,"x":2}')

    def test_public_usdc_capture_replays_exactly(self):
        base = ROOT / "examples"
        saved = d.read_json(base / "public-usdc-1007.rpc.json")
        recorded = d.read_json(base / "public-usdc-1007.report.json")
        replay = d.diagnose(recorded["transaction"], saved, fixture=True)
        self.assertEqual(replay.pop("evidence"), "offline_input_replay")
        self.assertEqual(recorded.pop("evidence"), "public_rpc")
        self.assertEqual(replay, recorded)

    def test_write_methods_stay_blocked(self):
        with self.assertRaises(d.Invalid):
            d.rpc("arbitrum","eth_sendRawTransaction",[])

    def test_cli_replays_and_never_overwrites(self):
        with tempfile.TemporaryDirectory() as t:
            out=Path(t)/"evidence.json"
            cmd=[sys.executable,str(ROOT/"deposit_diagnostic.py"),TX,"--offline",
                 str(ROOT/"examples"/"synthetic-usdc.json"),"--save-evidence",str(out)]
            first=subprocess.run(cmd,capture_output=True,text=True,timeout=5)
            self.assertEqual(first.returncode,0,first.stdout)
            self.assertEqual(json.loads(first.stdout)["evidence"],"offline_input_replay")
            old=out.read_bytes()
            second=subprocess.run(cmd,capture_output=True,text=True,timeout=5)
            self.assertEqual(second.returncode,2)
            self.assertEqual(old,out.read_bytes())


if __name__=="__main__":
    unittest.main()
