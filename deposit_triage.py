"""Public-safe, offline support summary for one deposit capsule."""
from deposit_review_batch import review_batch

VERDICTS = {
    "missing": ("not_reviewable", "Locate or recreate the missing evidence capsule."),
    "unreadable": ("not_reviewable", "Provide a readable saved capsule file."),
    "invalid": ("not_reviewable", "Recreate the capsule from the original exports; do not rely on the current file."),
    "incomplete": ("incomplete_evidence", "Review the evidence gaps before drawing a conclusion."),
    "replayed": ("reviewable_evidence", "Give support the observations and ask it to confirm recipient-side status."),
}
GAPS = {
    "sepolia_deposit_call_not_bound": "Provide the recorded source transaction evidence needed to bind the deposit call.",
    "shellnet_messages_mixed": "Ask support to reconcile the observed refusal and finalization messages.",
    "shellnet_messages_not_supplied": "Provide saved Shellnet message evidence if available.",
}


def support_triage(path, include_public_ids=False):
    """Project only fixed support text and selected replayed observations."""
    batch = review_batch([path])
    entry = batch["entries"][0]
    state, next_step = VERDICTS[entry["status"]]
    message = entry.get("shellnet_messages", "not_checked")
    if message == "shellnet_refusal_message_matched":
        next_step = "Ask support to explain the observed refusal message; the replay does not determine delivery."
    result = {
        "schema": "bridge-deposit-support-triage/v1",
        "status": state,
        "next_step": next_step,
        "evidence_gaps": [GAPS[flag] for flag in entry["review_flags"] if flag in GAPS],
        "observations": {
            "capsule": entry["status"],
            "sepolia_commitments": entry.get("sepolia_commitments", "not_checked"),
            "shellnet_messages": message,
        },
        "scope": {
            "network": "testnet_only",
            "independent_sepolia_finality_verified": False,
            "independent_shellnet_inclusion_verified": False,
            "independent_shellnet_credit_verified": False,
            "network_accessed": False,
            "transaction_submitted": False,
        },
        "caution": "Do not repeat or sign a deposit based on this support summary.",
    }
    if include_public_ids and "transaction" in entry:
        result["public_ids"] = {key: entry[key] for key in ("transaction", "capsule_sha256")}
    return result
