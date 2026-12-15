"""Deterministic report and evidence-only comparison of validated capsules."""
import json

import deposit_capsule as cap
import deposit_diagnostic as d

REPLAY_ERRORS = (OSError, ValueError, KeyError, TypeError, RecursionError, d.Unavailable)
SHELL = {
    "not_provided": "not supplied",
    "shellnet_finalization_message_matched": "finalization message matched",
    "shellnet_refusal_message_matched": "refusal message matched",
    "mixed_shellnet_observations": "both refusal and finalization messages matched",
}


def read(path, side, checkpoint=None, digest=None):
    try:
        return cap.replay(path, checkpoint, digest)
    except FileNotFoundError:
        raise d.Invalid(f"{side}: capsule file missing") from None
    except REPLAY_ERRORS:
        # Keep raw payloads and local paths out of reports and comparison errors.
        raise d.Invalid(f"{side}: capsule could not be validated (invalid or unreadable)") from None


def render(result):
    source = result["source"]
    commitment = result["sepolia_commitments"]
    destination = result["shellnet_message_evidence"]
    finality = json.dumps(result["source_rpc_finality"], ensure_ascii=True)
    return "\n".join((
        "Bridge Deposit Diagnostic | offline evidence report | testnet only",
        f"Transaction: {result['transaction']}",
        f"Deposit: {source['asset']}, {source['amount_base_units']} base units",
        f"Sepolia block: {commitment['block_hash']}",
        f"Sepolia replay: {'receipt and transaction roots rebuilt; deposit call matched' if commitment['deposit_calldata_committed'] else 'receipt root rebuilt; deposit call not bound'}",
        f"External block checkpoint: {'matched' if commitment['caller_checkpoint_matched'] else 'not supplied'}",
        f"Recorded Sepolia RPC finality: {finality} (observation, not a local consensus proof)",
        f"Shellnet: {SHELL[destination['status']]} (message evidence, not an inclusion or balance proof)",
        f"Capsule SHA-256: {result['capsule_sha256']}",
        f"External capsule digest: {'matched' if result['capsule_digest_matched_external'] else 'not supplied'}",
        "No independent Shellnet credit or consensus verification. No network access or transaction.",
        "",
    ))


def compare(before, after):
    d.require(before["transaction"] == after["transaction"],
              "capsules identify different transactions")
    prior = before["sepolia_commitments"]
    later = after["sepolia_commitments"]
    a = before["shellnet_message_evidence"]
    b = after["shellnet_message_evidence"]
    rows = []

    def row(component, change):
        rows.append({"component": component, "change": change})

    source_keys = ("deposit_id", "asset", "amount_base_units", "shellnet_recipient")
    if prior["block_hash"] != later["block_hash"] or any(
        before["source"][k] != after["source"][k] for k in source_keys
    ):
        row("source_binding", "conflict")
        # No like-for-like strength comparison across a conflicting binding.
        row("sepolia_transaction_binding", "not_comparable")
        row("shellnet_messages", "not_comparable")
    else:
        row("source_binding", "unchanged")
        previous_bound, current_bound = (x["deposit_calldata_committed"] for x in (prior, later))
        row("sepolia_transaction_binding", "unchanged" if previous_bound == current_bound
            else "added" if current_bound else "regressed")
        old, new = ({(event["message_id"], event["event"]) for event in x.get("events", [])}
                    for x in (a, b))
        if not old and not new:
            row("shellnet_messages", "not_provided_in_both")
        elif not old:
            row("shellnet_messages", "added")
        elif not new:
            row("shellnet_messages", "missing_after")
        elif old == new:
            row("shellnet_messages", "unchanged")
        elif new < old:
            row("shellnet_messages", "regressed")
        elif old < new:
            row("shellnet_messages", "mixed_after" if b["status"] == "mixed_shellnet_observations"
                and a["status"] != b["status"] else "added")
        else:
            row("shellnet_messages", "changed_observations")
    row("sepolia_rpc_finality_observation", "unchanged"
        if before["source_rpc_finality"] == after["source_rpc_finality"] else "changed_observations")
    return {"status": "evidence_compared", "transaction": before["transaction"], "changes": rows,
            "network_accessed": False, "transaction_submitted": False,
            "independent_credit_or_finality_verified": False}
