#!/usr/bin/env python3
"""Bridge Deposit Diagnostic, Arbitrum Sepolia -> Shellnet only."""
import argparse
import csv
from html import escape
import json
from pathlib import Path
import sys

import deposit_capsule as capsule
import deposit_diagnostic as d
import deposit_demo as demo
import deposit_triage as triage
import deposit_inclusion as proof
import deposit_review as review
import deposit_review_batch as review_group
import deposit_shellnet as shell

VERSION="5.0.0"
DEMO="0x107f0705aa76d7d29fb167c31aefc1ab298fe1249ceae6d0802c2d80a85fd706"
ROOT=Path(__file__).resolve().parent
LIMIT=20
CSV_FIELDS=("transaction","status","asset","amount_base_units","finality","receipt_proof","shellnet")


def check_case(h,views,inclusion=None,checkpoint=None,events=None):
    if checkpoint is not None:
        d.require(inclusion is not None,"a checkpoint needs receipt-inclusion evidence")
    out=d.diagnose(h,views,events,fixture=True)
    if inclusion is not None:
        out["inclusion"]=proof.validate(inclusion,views,h,checkpoint)
        out["independent_receipt_proof_verified"]=True
    return out


def render_report(rows):
    trs=[]
    for row in rows:
        trs.append("<tr>"+"".join("<td>"+escape(str(row[k]))+"</td>" for k in CSV_FIELDS)+"</tr>")
    return ("<!doctype html><html lang='en'><meta charset='utf-8'>"
            "<title>Bridge Deposit Diagnostic</title>"
            "<style>body{font:16px sans-serif;margin:2em}table{border-collapse:collapse}"
            "td,th{border:1px solid #bbb;padding:8px;overflow-wrap:anywhere}th{background:#eee}"
            "</style><h1>Bridge Deposit Diagnostic: testnet only</h1>"
            "<p>Source receipt and finality are separate from Shellnet credit. "
            "Missing evidence is not a failed transfer. No transaction was sent.</p>"
            "<table><thead><tr>"+"".join("<th>"+escape(x)+"</th>" for x in CSV_FIELDS)
            +"</tr></thead><tbody>"+"".join(trs)+"</tbody></table></html>\n")


def batch(manifest,output):
    items=d.read_json(manifest)
    d.require(type(items) is list and 1<=len(items)<=LIMIT,"use 1–20 batch cases")
    root=manifest.resolve().parent
    def resolve(name):
        d.require(type(name) is str and name and not Path(name).is_absolute(),"case paths must be relative")
        p=(root/name).resolve(strict=True)
        d.require(p.is_relative_to(root) and p.is_file(),"case paths must be files within the manifest directory")
        return d.read_json(p)
    results,seen=[],{}
    for item in items:
        d.require(type(item) is dict and {"transaction","views"}<=item.keys()
                  and item.keys()<={"transaction","views","inclusion","checkpoint","shellnet","shellnet_boc"},
                  "unexpected batch case fields")
        h=d.hx(item["transaction"],64,"EVM transaction hash")
        identity={k:v for k,v in item.items() if k!="transaction"}
        if h in seen:
            d.require(seen[h]==identity,"duplicate transaction has conflicting evidence paths")
            continue
        seen[h]=identity
        try:
            result=check_case(h,resolve(item["views"]),
                              resolve(item["inclusion"]) if item.get("inclusion") else None,
                              item.get("checkpoint"),resolve(item["shellnet"]) if item.get("shellnet") else None)
            if item.get("shellnet_boc"):
                d.require(result["status"]=="source_deposit_corroborated","unconfirmed deposit")
                result["shellnet"]=shell.replay(result["source"],resolve(item["shellnet_boc"]))
        except (OSError,ValueError,TypeError,KeyError,RecursionError,d.Unavailable) as e:
            result={"transaction":h,"status":"not_verified","reason":str(e),"transaction_submitted":False}
        results.append(result)
    rows=[]
    for r in results:
        s=r.get("source",{})
        rows.append(dict(transaction=r["transaction"],status=r["status"],asset=s.get("asset",""),
                         amount_base_units=s.get("amount_base_units",""),finality=r.get("finality","not_checked"),
                         receipt_proof=r.get("inclusion",{}).get("status","not_checked"),
                         shellnet=r.get("shellnet",{}).get("status","not_checked")))
    # All processing is complete before creating a new output directory.
    output.mkdir()
    with (output/"results.csv").open("x",encoding="utf-8",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=CSV_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    (output/"report.html").write_text(render_report(rows),encoding="utf-8")
    (output/"results.json").write_text(json.dumps(results,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    return {"cases":len(rows),"corroborated":sum(x["status"]=="source_deposit_corroborated" for x in rows),
            "transaction_submitted":False}


def cli(argv=None):
    args=list(sys.argv[1:] if argv is None else argv)
    if args and args[0]=="diagnose":
        return d.main(args[1:])
    if args and args[0]=="mainnet-preflight":
        import mainnet_preflight
        # The offline comparator does not activate a production route.
        saved=sys.argv
        try:
            sys.argv=[saved[0]]+args[1:]
            return mainnet_preflight.main()
        finally:
            sys.argv=saved
    p=argparse.ArgumentParser(description=__doc__,
        epilog="Also available: diagnose (live or offline) and mainnet-preflight (offline, disabled).")
    p.add_argument("--version",action="version",version=VERSION)
    sub=p.add_subparsers(dest="command",required=True)
    sub.add_parser("doctor",help="offline self-test using the public USDC proof")
    pr=sub.add_parser("prove",help="validate captured evidence, or retrieve it with read-only RPC calls")
    pr.add_argument("hash")
    pr.add_argument("--views",type=Path,required=True,help="two RPC views saved by diagnose")
    mode=pr.add_mutually_exclusive_group(required=True)
    mode.add_argument("--inclusion",type=Path,help="offline evidence file")
    mode.add_argument("--capture",type=Path,help="capture and write a new proof file using public RPCs")
    pr.add_argument("--checkpoint",help="caller-trusted exact block hash, optional")
    pr.add_argument("--shellnet-events",type=Path,help="optional imported event observations, not authenticated")
    sh=sub.add_parser("shellnet",help="look up or replay Shellnet deposit event BOCs")
    sh.add_argument("hash")
    sh.add_argument("--views",type=Path,required=True,help="two source observations")
    shmode=sh.add_mutually_exclusive_group(required=True)
    shmode.add_argument("--replay",type=Path,help="offline previously captured message BOCs")
    shmode.add_argument("--scan",action="store_true",help="read public Shellnet graph events")
    sh.add_argument("--pages",type=int,default=2,help="bounded pages per finalized/refused event type")
    sh.add_argument("--save",type=Path,help="save a new Shellnet evidence file (live scan only)")
    br=sub.add_parser("batch",help="replay a manifest to a new report directory")
    br.add_argument("manifest",type=Path)
    br.add_argument("output",type=Path)
    cp=sub.add_parser("pack-evidence", help="package and replay one deposit offline")
    cp.add_argument("hash")
    cp.add_argument("--views",type=Path,required=True)
    cp.add_argument("--inclusion",type=Path,required=True)
    cp.add_argument("--shellnet",type=Path)
    cp.add_argument("--checkpoint",help="caller-trusted exact block hash, optional")
    cp.add_argument("--output",type=Path,required=True)
    cr=sub.add_parser("replay-evidence", help="recompute an offline evidence capsule")
    cr.add_argument("capsule",type=Path)
    cr.add_argument("--checkpoint",help="caller-trusted exact block hash, optional")
    cr.add_argument("--expected-sha256",help="independently obtained 0x-prefixed SHA-256")
    report=sub.add_parser("report-evidence", help="print a plain-text report from an offline capsule")
    report.add_argument("capsule",type=Path)
    report.add_argument("--checkpoint",help="caller-trusted exact block hash, optional")
    report.add_argument("--expected-sha256",help="independently obtained 0x-prefixed SHA-256")
    compare=sub.add_parser("compare-evidence", help="compare two offline capsules for the same deposit")
    compare.add_argument("before",type=Path)
    compare.add_argument("after",type=Path)
    groups=sub.add_parser("review-batch", help="replay 1–20 prepared evidence capsules offline")
    groups.add_argument("capsules",nargs="+",type=Path)
    groups.add_argument("--format",choices=("json","csv","html"),default="json")
    public_demo=sub.add_parser("demo", help="replay the included public USDC case offline")
    public_demo.add_argument("--format",choices=("json","csv","html"),default="json")
    support=sub.add_parser("support-triage", help="summarize one saved capsule for support, offline")
    support.add_argument("capsule",type=Path)
    support.add_argument("--include-public-ids",action="store_true",help="include transaction hash and capsule digest")
    parsed=p.parse_args(args)
    try:
        if parsed.command=="doctor":
            examples=ROOT/"examples"
            out=check_case(DEMO,d.read_json(examples/"public-usdc-1007.rpc.json"),
                           d.read_json(examples/"public-usdc-1007.inclusion.json"))
            d.require(out["inclusion"]["deposit_calldata_committed"],"demonstration transaction binding missing")
            result={"version":VERSION,"offline_self_test":"passed","network_accessed":False,
                    "mainnet_enabled":False,"transaction_submitted":False}
        elif parsed.command=="prove":
            h=d.hx(parsed.hash,64,"transaction hash")
            views=d.read_json(parsed.views)
            events=d.read_json(parsed.shellnet_events) if parsed.shellnet_events else None
            if parsed.inclusion:
                inclusion=d.read_json(parsed.inclusion)
            else:
                d.require(not (parsed.capture.exists() or parsed.capture.is_symlink()),"output already exists")
                inclusion=proof.capture(views,h)
            result=check_case(h,views,inclusion,parsed.checkpoint,events)
            if parsed.capture:
                wire=(json.dumps(inclusion,separators=(",",":"))+"\n").encode()
                d.require(len(wire)<=d.MAX,"captured evidence exceeds replay limit")
                with parsed.capture.open("xb") as f:
                    f.write(wire)
            result["proof_evidence"]="live_public_capture" if parsed.capture else "offline_replay"
        elif parsed.command=="shellnet":
            h=d.hx(parsed.hash,64,"transaction hash")
            out=check_case(h,d.read_json(parsed.views))
            d.require(out["status"]=="source_deposit_corroborated","source deposit not corroborated")
            d.require(not parsed.save or parsed.scan,"--save requires --scan")
            if parsed.save:
                d.require(not (parsed.save.exists() or parsed.save.is_symlink()),"output already exists")
            result=(shell.scan(out["source"],parsed.pages) if parsed.scan else
                    shell.replay(out["source"],d.read_json(parsed.replay)))
            result["evm_transaction"]=h
            if parsed.save:
                wire=(json.dumps(result,indent=2,sort_keys=True)+"\n").encode()
                d.require(len(wire)<=d.MAX,"Shellnet evidence exceeds replay limit")
                with parsed.save.open("xb") as f:
                    f.write(wire)
            print(json.dumps(result,indent=2,sort_keys=True))
            return 0 if result["status"] in {"shellnet_finalization_message_matched","shellnet_refusal_message_matched"} else 2
        elif parsed.command=="pack-evidence":
            result=capsule.pack(d.hx(parsed.hash,64,"transaction hash"),d.read_json(parsed.views),
                                d.read_json(parsed.inclusion),
                                d.read_json(parsed.shellnet) if parsed.shellnet else None,
                                parsed.output,parsed.checkpoint)
        elif parsed.command=="replay-evidence":
            result=capsule.replay(parsed.capsule,parsed.checkpoint,parsed.expected_sha256)
        elif parsed.command=="report-evidence":
            print(review.render(review.read(parsed.capsule,"report",parsed.checkpoint,parsed.expected_sha256)),end="")
            return 0
        elif parsed.command=="compare-evidence":
            result=review.compare(review.read(parsed.before,"before"),review.read(parsed.after,"after"))
        elif parsed.command=="support-triage":
            result=triage.support_triage(parsed.capsule,parsed.include_public_ids)
            print(json.dumps(result,indent=2,sort_keys=True))
            return 0 if result["status"]=="reviewable_evidence" else 2
        elif parsed.command in ("review-batch","demo"):
            result=(review_group.review_batch(parsed.capsules) if parsed.command=="review-batch"
                    else demo.run(ROOT/"examples"))
            if parsed.format=="csv":
                print(review_group.render_csv(result),end="")
            elif parsed.format=="html":
                print(review_group.render_html(result),end="")
            else:
                print(json.dumps(result,indent=2,sort_keys=True))
            return 2 if result["needs_review"] else 0
        else:
            result=batch(parsed.manifest,parsed.output)
        print(json.dumps(result,indent=2,sort_keys=True))
        return 2 if parsed.command=="batch" and result["cases"]!=result["corroborated"] else 0
    except (OSError,ValueError,KeyError,TypeError,RecursionError,d.Unavailable) as e:
        print(json.dumps({"status":"not_verified","reason":str(e),"transaction_submitted":False}))
        return 2


if __name__=="__main__":
    sys.exit(cli())
