"""Portable, bounded offline evidence for a single testnet deposit."""
from hashlib import sha256
import json

import deposit_diagnostic as d
import deposit_inclusion as proof
import deposit_shellnet as shell

SCHEMA = "acki-bridge-deposit-capsule/1"
LIMIT = 4 * d.MAX
FIELDS = {"schema", "transaction", "views", "inclusion", "shellnet"}


def encode(obj):
    wire = (json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()
    d.require(len(wire) <= LIMIT, "capsule exceeds byte limit")
    return wire


def verify(doc, checkpoint=None):
    d.require(type(doc) is dict and doc.keys() == FIELDS and doc["schema"] == SCHEMA,
              "unknown capsule schema or fields")
    h = d.hx(doc["transaction"], 64, "EVM transaction hash")
    views = doc["views"]
    source = d.diagnose(h, views, fixture=True)
    d.require(source["status"] == "source_deposit_corroborated", "source deposit not corroborated")
    inclusion = proof.validate(doc["inclusion"], views, h, checkpoint)
    destination = (shell.replay(source["source"], doc["shellnet"]) if doc["shellnet"] is not None
                   else {"status": "not_provided"})
    return {
        "status": "capsule_replayed",
        "transaction": h,
        "source": source["source"],
        "source_rpc_finality": source.get("finality", "not_reported"),
        "sepolia_commitments": inclusion,
        "shellnet_message_evidence": destination,
        "shellnet_consensus_or_credit_verified": False,
        "network_accessed": False,
        "transaction_submitted": False,
    }


def pack(h, views, inclusion, shellnet, output, checkpoint=None):
    doc = {"schema": SCHEMA, "transaction": h, "views": views,
           "inclusion": inclusion, "shellnet": shellnet}
    wire = encode(doc)
    out = verify(doc, checkpoint)
    with output.open("xb") as f:
        f.write(wire)
    out.update(capsule_sha256="0x" + sha256(wire).hexdigest(),
               capsule_digest_matched_external=False)
    return out


def replay(path, checkpoint=None, expected_digest=None):
    with path.open("rb") as f:
        wire = f.read(LIMIT + 1)
    d.require(len(wire) <= LIMIT, "capsule exceeds byte limit")
    digest = "0x" + sha256(wire).hexdigest()
    if expected_digest is not None:
        d.require(digest == d.hx(expected_digest, 64, "expected capsule digest"),
                  "capsule digest differs from independently supplied digest")
    doc = d.decode(wire)
    d.require(wire == encode(doc), "noncanonical capsule encoding")
    out = verify(doc, checkpoint)
    out.update(capsule_sha256=digest, capsule_digest_matched_external=expected_digest is not None)
    return out
