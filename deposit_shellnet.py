"""Public Shellnet observations and bounded offline TVM event replay."""
import base64
import json
import re
import subprocess

from deposit_cell import parse_cells, representation_hash
from deposit_diagnostic import CHAIN, BRIDGE, MAX, SHELL_BRIDGE, Unavailable, decode, hx, require

ENDPOINT="https://shellnet.ackinacki.org/graphql"
DEST={"DepositFinalized":619,"DepositRefused":621}
IDS={bytes.fromhex("1ef35777"):"DepositFinalized",
     bytes.fromhex("6ebcae33"):"DepositRefused"}


def unpack_body(entries):
    require(len(entries)==2 and entries[0][2]==[1] and not entries[1][2]
            and entries[0][0][1]%2==entries[1][0][1]%2==0,"unsupported ABI event cell layout")
    a,b=entries[0][1],entries[1][1]
    require(len(a)==100 and a[:4] in IDS,"unsupported deposit event selector")
    name=IDS[a[:4]]
    require(len(b)==(82 if name=="DepositRefused" else 80),"unexpected event body width")
    require(a[36:48]==b"\0"*12,"event emitter exceeds address width")
    num=lambda s: int.from_bytes(s,"big")
    out={"event":name,"deposit_id":str(num(a[4:36])),"source_bridge":"0x"+a[48:68].hex(),
         "dapp_id":str(num(a[68:100])),"chain_id":num(b[:32]),"amount_base_units":str(num(b[32:48])),
         "recipient":"0:"+b[48:80].hex()}
    if name=="DepositRefused":
        out["reason"]=num(b[80:])
    return out


def unb64(value):
    require(isinstance(value,str) and len(value)<=8192,"event BOC too large or malformed")
    return base64.b64decode(value,validate=True)


def decode_event(record):
    fields=unpack_body(parse_cells(unb64(record["body"])))
    require(record["src"]==SHELL_BRIDGE and record.get("src_dapp_id") in (None,"0"*64),
            "event does not have the expected Shellnet emitter")
    require(record["dst"]==":"+f'{DEST[fields["event"]]:064x}',"event destination and selector disagree")
    return dict(fields,emitter=SHELL_BRIDGE,message_id=hx("0x"+record["msg_id"],64,"event ID"))


def verify_message(boc, row):
    """Tie canonical event fields to a public message ID; not block inclusion."""
    raw=unb64(boc)
    require("0x"+representation_hash(raw)==row["message_id"],"Shellnet message hash mismatch")
    entries=parse_cells(raw)
    require(len(entries)==3 and entries[0][2]==[1] and entries[1][2]==[2]
            and not entries[2][2],"unsupported external message body placement")
    descriptors,data,_=entries[0]
    bits="".join(f"{b:08b}" for b in data)
    if descriptors[1]&1:
        bits=bits[:bits.rfind("1")]
    pos=0
    def take(n):
        nonlocal pos
        require(pos+n<=len(bits),"truncated external message")
        result=int(bits[pos:pos+n],2)
        pos+=n
        return result
    require(take(2)==3 and take(2)==2 and take(1)==0 and take(8)==0,
            "unsupported Shellnet external-out/source address layout")
    require(take(256)==int(SHELL_BRIDGE[2:],16),"different source in message BOC")
    require(take(2)==1 and take(9)==256 and take(256)==DEST[row["event"]],
            "different external destination in message BOC")
    logical_time,timestamp=take(64),take(32)
    require(take(1)==0 and take(1)==1 and pos==len(bits),"unsupported message state/body flags")
    cells=[(entries[1][0],entries[1][1],[1]),(entries[2][0],entries[2][1],[])]
    fields=unpack_body(cells)
    require(all(row.get(k)==v for k,v in fields.items()),"message body conflicts with indexed event")
    return {"message_id":row["message_id"],"boc_hash_matched":True,"event":row["event"],
            "created_at":timestamp,"created_lt":str(logical_time),
            "canonical_block_inclusion_verified":False}


def request(query):
    payload=json.dumps({"query":query}).encode()
    try:
        r=subprocess.run(["curl","-q","--fail","--silent","--show-error","--proto","=https",
                          "--max-time","12","--max-filesize",str(MAX),"-H","Content-Type: application/json",
                          "--data-binary","@-",ENDPOINT],input=payload,capture_output=True,timeout=14)
    except (OSError,subprocess.TimeoutExpired) as e:
        raise Unavailable("Shellnet request unavailable") from e
    if r.returncode or len(r.stdout)>MAX:
        raise Unavailable("Shellnet request unavailable")
    try:
        obj=decode(r.stdout)
        require(type(obj) is dict and not obj.get("errors"),"Shellnet rejected the read")
        return obj["data"]["blockchain"]
    except (ValueError,TypeError,KeyError,RecursionError) as e:
        raise Unavailable("Shellnet read unavailable") from e



def trace_delivery(obj, source, event):
    """Correlate the recipient-side message; graph observations are not state proofs."""
    if event["event"]!="DepositFinalized":
        return {"status":"not_applicable"}
    t=obj.get("src_transaction")
    if type(t) is not dict or t.get("aborted") is not False:
        return {"status":"source_transaction_not_observed_successful"}
    expected_event=event["message_id"][2:]
    msgs=t.get("out_messages")
    if (type(msgs) is not list or len(msgs)>64
            or not any(isinstance(m,dict) and m.get("id")==expected_event for m in msgs)):
        return {"status":"finalization_not_linked_to_transaction"}
    targeted=[m for m in msgs if isinstance(m,dict)
              and m.get("msg_type")==0 and m.get("dst")==source["shellnet_recipient"]]
    if len(targeted)!=1:
        return {"status":"recipient_delivery_not_unambiguous"}
    msg=targeted[0]
    receipt=msg.get("dst_transaction")
    if type(receipt) is not dict or receipt.get("aborted") is not False:
        return {"status":"recipient_transaction_not_observed_successful"}
    result={"status":"indexer_reports_successful_recipient_delivery",
            "bridge_tx":hx("0x"+t["id"],64,"Shellnet bridge transaction"),
            "delivery_message":hx("0x"+msg["id"],64,"Shellnet delivery message"),
            "recipient_tx":hx("0x"+receipt["id"],64,"Shellnet recipient transaction"),
            "asset_credit_independently_verified":False}
    expected={"USDC":3,"NACKL":1}.get(source["asset"])
    balances=msg.get("value_other")
    result["asset_transfer_status"]="not_available"
    if expected is not None and type(balances) is list and len(balances)<=64:
        found=[c for c in balances if type(c) is dict and c.get("currency")==expected]
        if len(found)==1:
            raw=found[0].get("value")
            require(isinstance(raw,str) and re.fullmatch(r"0x[0-9a-fA-F]{1,32}",raw),
                    "unexpected Shellnet extra-currency quantity")
            amount=str(int(raw,16))
            result.update(currency_id=expected,reported_amount_base_units=amount,
                          asset_transfer_status="indexer_reports_exact_asset_transfer"
                          if amount==source["amount_base_units"] else "indexer_asset_amount_mismatch")
        elif len(found)>1:
            result["asset_transfer_status"]="ambiguous_currency_entries"
    return result


def scan(deposit,pages=2,read=request):
    require(type(pages) is int and 1<=pages<=5,"use 1–5 pages per event type")
    key={"source_bridge":BRIDGE,"chain_id":CHAIN,"dapp_id":"0","deposit_id":deposit["deposit_id"],
         "recipient":deposit["shellnet_recipient"],"amount_base_units":deposit["amount_base_units"]}
    hits, errors, count={},[],0
    for name,prefix in DEST.items():
        cursor=None
        for _ in range(pages):
            args='dst:":'+f'{prefix:064x}'+'",last:30'
            if cursor is not None:
                args+=',before:'+json.dumps(cursor)
            query=('{blockchain{account(account_id:"'+SHELL_BRIDGE[2:]+'",dapp_id:"'+'0'*64+
                   '"){events('+args+'){edges{node{msg_id src src_dapp_id dst created_at body}}'
                   'pageInfo{startCursor hasPreviousPage}}}}}')
            try:
                view=read(query)["account"]["events"]
                edges=view["edges"]
                require(type(edges) is list and len(edges)<=30,"unexpected event page")
                for edge in edges:
                    count+=1
                    try:
                        row=decode_event(edge["node"])
                        if row["event"]==name and all(row.get(k)==v for k,v in key.items()):
                            hits[row["message_id"]]=row
                    except (ValueError,TypeError,KeyError) as e:
                        errors.append(str(e))
                page=view["pageInfo"]
                if not page["hasPreviousPage"]:
                    break
                new=page["startCursor"]
                require(isinstance(new,str) and 1<=len(new)<=512 and new!=cursor,"invalid event page cursor")
                cursor=new
            except (ValueError,TypeError,KeyError,Unavailable) as e:
                errors.append(str(e))
                break
    observations=[]
    for msg_id,row in sorted(hits.items()):
        h=hx(msg_id,64,"message ID")[2:]
        try:
            q=('{blockchain{message(hash:"'+h+'"){boc block_id src_transaction{id aborted '
               'out_messages{id dst msg_type value_other{currency value} dst_transaction{id aborted}}}}}}')
            obj=read(q)["message"]
            v=verify_message(obj["boc"],row)
            v["delivery"]=trace_delivery(obj,deposit,row)
            block=obj.get("block_id")
            if isinstance(block,str) and re.fullmatch(r"[a-fA-F0-9]{64}",block):
                v["indexer_reported_block_id"]=block
            observations.append(dict(v, decoded_event=row, boc=obj["boc"]))
        except (ValueError,TypeError,KeyError,Unavailable) as e:
            errors.append(str(e))
            observations.append({"event":row["event"],"message_id":msg_id,"boc_hash_matched":False})
    proven={x["event"] for x in observations if x["boc_hash_matched"]}
    all_kinds={x["event"] for x in observations}
    if len(all_kinds)>1:
        status="mixed_shellnet_observations"
    elif proven=={"DepositFinalized"}:
        status="shellnet_finalization_message_matched"
    elif proven=={"DepositRefused"}:
        status="shellnet_refusal_message_matched"
    elif observations:
        status="shellnet_event_indexed_without_verified_message"
    else:
        status="shellnet_inconclusive" if errors else "not_observed_in_bounded_shellnet_scan"
    return dict(status=status,events=observations,events_scanned=count,errors=sorted(set(errors)),
                canonical_block_inclusion_verified=False,recipient_balance_independently_verified=False,
                transaction_submitted=False)

def replay(deposit, captured):
    """Replay message BOCs, not a purported graph verdict."""
    rows=captured["events"]
    require(type(rows) is list and len(rows)<=256,"invalid Shellnet message evidence")
    key={"source_bridge":BRIDGE,"chain_id":CHAIN,"dapp_id":"0","deposit_id":deposit["deposit_id"],
         "recipient":deposit["shellnet_recipient"],"amount_base_units":deposit["amount_base_units"]}
    results={}
    for entry in rows:
        row=entry["decoded_event"]
        require(all(row.get(k)==v for k,v in key.items()),"Shellnet event does not match the deposit")
        v=verify_message(entry["boc"],row)
        results[v["message_id"]]=v
    require(bool(results),"no replayable Shellnet messages")
    kinds={m["event"] for m in results.values()}
    return {"status":("mixed_shellnet_observations" if len(kinds)>1 else
                      "shellnet_finalization_message_matched" if kinds=={"DepositFinalized"} else
                      "shellnet_refusal_message_matched"),
            "events":list(results.values()),"canonical_block_inclusion_verified":False,
            "recipient_balance_independently_verified":False,"transaction_submitted":False}
