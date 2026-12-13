#!/usr/bin/env python3
"""Read-only deposit diagnosis for the pinned Acki Nacki testnet bridge."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import subprocess
import sys

CHAIN = 421614
BRIDGE = "0xbd444f65e30a85bcd13cc4f6331efe3bd242cd55"
DEPLOY = 334946818
SHELL_BRIDGE = "0:" + "1a"*32
ZERO = "0x" + "0"*40
DEPOSIT = "0x935bca73ba823197b8e5564da08c2c294de3811fc4a4cb482e6af4fd08623c0e"
TRANSFER = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
SELECTOR = "0x26b3293f"
TOKENS = {"0x75faf114eafb1bdbe2f0316df893fd58ce46aa4d": ("USDC", BRIDGE),
          "0x7d99f653f7fbe63d685ab4dfdc935efa2da8a318": ("NACKL", ZERO)}
RPCS = {"arbitrum": "https://sepolia-rollup.arbitrum.io/rpc",
        "publicnode": "https://arbitrum-sepolia-rpc.publicnode.com"}
METHODS = {"eth_chainId", "eth_getTransactionByHash", "eth_getTransactionReceipt", "eth_getBlockByNumber", "eth_getBlockReceipts", "eth_getRawTransactionByHash"}
MAX = 1024*1024


class Invalid(ValueError):
    pass


class Unavailable(Exception):
    pass


def require(ok, message):
    if not ok:
        raise Invalid(message)


def hx(v, n, label):
    require(isinstance(v, str) and re.fullmatch(r"0x[0-9a-fA-F]{%d}" % n, v),
            "invalid " + label)
    return v.lower()


def number(v, label):
    require(isinstance(v, str) and re.fullmatch(r"0x(?:0|[1-9a-fA-F][0-9a-fA-F]{0,63})", v),
            "invalid " + label)
    return int(v, 16)


def addr_word(v):
    v = hx(v, 64, "address word")
    require(v[2:26] == "0"*24, "address word has nonzero high bits")
    return "0x" + v[26:]


def words(v, count):
    s = hx(v, 64*count, "event or call data")[2:]
    return ["0x" + s[i:i+64] for i in range(0, len(s), 64)]


def read_json(path):
    with path.open("rb") as f:
        data = f.read(MAX+1)
    require(len(data) <= MAX, "input exceeds 1 MiB")
    return decode(data)


def decode(payload):
    def unique(pairs):
        obj = {}
        for k, v in pairs:
            require(k not in obj, "duplicate JSON key")
            obj[k] = v
        return obj
    return json.loads(payload, object_pairs_hook=unique)


def rpc(provider, method, params):
    require(provider in RPCS and method in METHODS, "unsupported RPC operation")
    payload = json.dumps(dict(jsonrpc="2.0", id=1, method=method, params=params)).encode()
    try:
        completed = subprocess.run(["curl", "-q", "--fail", "--silent", "--show-error",
                                    "--proto", "=https", "--max-time", "12", "--max-filesize", str(MAX),
                                    "-H", "Content-Type: application/json", "--data-binary", "@-", RPCS[provider]],
                                   input=payload, capture_output=True, timeout=14)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise Unavailable("RPC request unavailable") from e
    if completed.returncode or len(completed.stdout) > MAX:
        raise Unavailable("RPC request unavailable")
    try:
        reply = decode(completed.stdout)
        require(type(reply) is dict and reply.get("jsonrpc") == "2.0"
                and type(reply.get("id")) is int and reply["id"] == 1
                and "result" in reply and "error" not in reply, "invalid RPC envelope")
        return reply["result"]
    except (ValueError, RecursionError) as e:
        raise Unavailable("RPC response unavailable") from e


def capture(provider, h, read=rpc):
    chain_id = read(provider, "eth_chainId", [])
    require(number(chain_id, "chain ID") == CHAIN, "wrong source network")
    tx = read(provider, "eth_getTransactionByHash", [h])
    receipt = read(provider, "eth_getTransactionReceipt", [h])
    block = None
    final = None
    if receipt is not None:
        block = read(provider, "eth_getBlockByNumber", [receipt["blockNumber"], False])
        try:
            final = read(provider, "eth_getBlockByNumber", ["finalized", False])
        except Unavailable:
            pass
    return dict(chain_id=chain_id, transaction=tx, receipt=receipt, block=block, finalized=final)


def observation(h, data):
    require(number(data["chain_id"], "chain ID") == CHAIN, "wrong source network")
    tx, r = data["transaction"], data["receipt"]
    if tx is not None:
        require(hx(tx["hash"], 64, "transaction hash") == h, "RPC returned a different transaction")
    if tx is None or r is None or data["block"] is None:
        return {"stage": "not_observed"}
    height = number(r["blockNumber"], "receipt block number")
    block_hash = hx(r["blockHash"], 64, "receipt block hash")
    index = number(r["transactionIndex"], "receipt position")
    block = data["block"]
    txs = block["transactions"]
    require(type(txs) is list and index < len(txs) and hx(txs[index], 64, "block transaction hash") == h
            and number(block["number"], "block height") == height
            and hx(block["hash"], 64, "block hash") == block_hash, "RPC block does not match receipt")
    require(hx(r["transactionHash"], 64, "receipt transaction hash") == h
            and hx(tx["blockHash"], 64, "transaction block hash") == block_hash
            and number(tx["blockNumber"], "transaction block number") == height
            and number(tx["transactionIndex"], "transaction position") == index, "transaction and receipt differ")
    require(height >= DEPLOY, "block predates supported deployment")
    final = data.get("finalized")
    finalized = False
    if isinstance(final, dict):
        fh = number(final["number"], "finalized block number")
        fhash = hx(final["hash"], 64, "finalized block hash")
        finalized = fh > height or (fh == height and fhash == block_hash)
    base = dict(block=height, block_hash=block_hash, transaction_index=index, finalized=finalized)
    if not isinstance(tx.get("to"), str) or tx["to"].lower() != BRIDGE:
        return dict(base, stage="not_direct_bridge_call")
    inp = tx["input"]
    if not isinstance(inp, str) or inp[:10].lower() != SELECTOR:
        return dict(base, stage="not_deposit_call")
    token_word, call_amount, call_recipient = words("0x"+inp[10:], 3)
    actor = hx(tx["from"], 40, "transaction sender")
    status = number(r["status"], "receipt status")
    require(status in (0, 1), "invalid receipt status")
    if status == 0:
        return dict(base, stage="source_reverted")
    rows = r["logs"]
    require(isinstance(rows, list) and len(rows) <= 4096 and all(type(x) is dict for x in rows),
            "invalid receipt logs")
    targets = [(i, log) for i, log in enumerate(rows)
               if isinstance(log.get("address"), str) and log["address"].lower() == BRIDGE
               and isinstance(log.get("topics"), list) and log["topics"]
               and str(log["topics"][0]).lower() == DEPOSIT]
    if not targets:
        return dict(base, stage="deposit_event_not_observed")
    require(len(targets) == 1, "ambiguous Deposit events in direct call")
    pos, log = targets[0]
    require(log.get("removed") is False
            and hx(log["transactionHash"], 64, "log transaction hash") == h
            and hx(log["blockHash"], 64, "log block hash") == block_hash
            and number(log["blockNumber"], "log block number") == height, "Deposit event is not tied to this receipt")
    topics = log["topics"]
    require(len(topics) == 3 and addr_word(topics[2]) == actor, "Deposit event sender mismatch")
    deposit_id = int(hx(topics[1], 64, "deposit ID"), 16)
    raw_amount, recipient, time, event_token_word = words(log["data"], 4)
    amount, token = int(raw_amount, 16), addr_word(event_token_word)
    timestamp = number(block["timestamp"], "block timestamp")
    require(0 < amount < 2**64 and int(recipient, 16) != 0
            and int(time, 16) == timestamp and token in TOKENS, "unsupported Deposit event values")
    require(token == addr_word(token_word) and call_amount == raw_amount
            and recipient == call_recipient, "deposit call and event disagree")
    asset, expected_to = TOKENS[token]
    expected_topics = [TRANSFER, "0x"+"0"*24+actor[2:], "0x"+"0"*24+expected_to[2:]]
    matches = [row for i,row in enumerate(rows) if i < pos
               and str(row.get("address")).lower() == token
               and isinstance(row.get("topics"),list)
               and [str(t).lower() for t in row["topics"]] == expected_topics
               and str(row.get("data")).lower() == raw_amount
               and row.get("removed") is False
               and str(row.get("transactionHash")).lower() == h
               and str(row.get("blockHash")).lower() == block_hash]
    require(len(matches) == 1, "exact token debit not observed before the Deposit event")
    return dict(base, stage="deposit_observed", asset=asset, token=token, deposit_id=str(deposit_id),
                amount_base_units=str(amount), evm_sender=actor, shellnet_recipient="0:"+recipient[2:],
                receipt_log_position=pos, block_log_index=number(log["logIndex"], "block log index"),
                token_action="burn" if expected_to == ZERO else "custody_transfer",
                block_timestamp=timestamp)


def match_shellnet(deposit, records):
    require(type(records) is list and len(records) <= 256, "Shellnet import must contain at most 256 records")
    matched = []
    for row in records:
        require(type(row) is dict, "malformed Shellnet event observation")
        if (row.get("emitter") != SHELL_BRIDGE or row.get("chain_id") != CHAIN
                or row.get("source_bridge") != BRIDGE or row.get("dapp_id") != "0"
                or row.get("deposit_id") != deposit["deposit_id"]
                or row.get("recipient") != deposit["shellnet_recipient"]
                or row.get("amount_base_units") != deposit["amount_base_units"]):
            continue
        kind = row.get("event")
        require(kind in ("DepositFinalized", "DepositRefused"), "unknown matched Shellnet event")
        entry = {"event": kind, "message_id": hx(row["message_id"],64,"Shellnet message ID")}
        if kind == "DepositRefused":
            reason = row.get("reason")
            require(type(reason) is int and 0 <= reason < 65536,"invalid refusal code")
            entry["reason"] = reason
        if entry not in matched:
            matched.append(entry)
    kinds = {m["event"] for m in matched}
    if not matched:
        status = "matching_shellnet_event_not_observed"
    elif len(kinds)>1:
        status = "mixed_imported_events_review_attempts"
    elif kinds == {"DepositFinalized"}:
        status = "imported_finalization_event_matches"
    else:
        status = "imported_refusal_event_matches"
    return dict(status=status, matched_events=matched, authenticated=False)


def diagnose(h, views, shellnet=None, fixture=False):
    h = hx(h, 64, "EVM transaction hash")
    require(type(views) is dict and views.keys() == RPCS.keys(), "two named provider views are required")
    accepted, errors = {}, {}
    for provider, data in views.items():
        try:
            if data is None:
                raise Unavailable("no response")
            accepted[provider] = observation(h, data)
        except (ValueError, KeyError, TypeError, RecursionError, Unavailable) as e:
            errors[provider] = str(e)
    out = dict(schema="bridge-deposit-diagnostic-v1", source_chain_id=CHAIN,
               source_bridge=BRIDGE, transaction=h, network="Arbitrum Sepolia -> Shellnet",
               evidence="offline_input_replay" if fixture else "public_rpc",
               transaction_submitted=False, independent_receipt_proof_verified=False,
               independent_consensus_verified=False, independently_verified_shellnet_credit=False,
               shellnet={"status":"not_checked", "authenticated":False},
               provider_errors=errors)
    if len(accepted) != 2:
        return dict(out, status="source_inconclusive", provider_views=accepted)
    a, b = [v.copy() for v in accepted.values()]
    flags = [x.pop("finalized",False) for x in (a,b)]
    if a != b:
        return dict(out, status="source_views_disagree", provider_views=accepted)
    if a["stage"] != "deposit_observed":
        return dict(out, status=a["stage"], source=a)
    if shellnet is not None:
        out["shellnet"] = match_shellnet(a,shellnet)
    return dict(out, status="source_deposit_corroborated", source=a,
                finality="reported_finalized_by_both" if all(flags) else "not_corroborated")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("hash", help="existing Arbitrum Sepolia deposit transaction hash")
    p.add_argument("--offline", type=Path, help="replay a saved pair of EVM views (no internet)")
    p.add_argument("--shellnet-events", type=Path, help="compare separately supplied decoded events; never authenticates them")
    p.add_argument("--save-evidence", type=Path, help="save raw EVM views in a new file")
    a = p.parse_args(argv)
    try:
        h = hx(a.hash,64,"EVM transaction hash")
        events = read_json(a.shellnet_events) if a.shellnet_events else None
        if a.offline:
            views = read_json(a.offline)
        else:
            def worker(provider):
                try:
                    return capture(provider,h),None
                except (Invalid, Unavailable, KeyError, TypeError) as e:
                    return None,str(e)
            with ThreadPoolExecutor(max_workers=2) as pool:
                results = dict(zip(RPCS,pool.map(worker,RPCS)))
            views = {name:data for name,(data,err) in results.items()}
        result = diagnose(h,views,events,fixture=bool(a.offline))
        if not a.offline:
            for name,(_,err) in results.items():
                if err:
                    result["provider_errors"][name]=err
        if a.save_evidence:
            payload = (json.dumps(views,separators=(",",":"))+"\n").encode()
            require(len(payload)<=MAX,"combined evidence too large for portable replay")
            with a.save_evidence.open("xb") as f:
                f.write(payload)
        print(json.dumps(result,indent=2,sort_keys=True))
        return 0 if result["status"] == "source_deposit_corroborated" else 2
    except (OSError, ValueError, TypeError, KeyError, RecursionError) as e:
        print(json.dumps({"status":"not_verified","reason":str(e),"transaction_submitted":False}))
        return 2


if __name__ == "__main__":
    sys.exit(main())
