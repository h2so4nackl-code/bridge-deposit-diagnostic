"""Bounded offline batch replay of already prepared deposit capsules."""
import csv
from io import StringIO

import deposit_capsule as cap
from deposit_diagnostic import require
from deposit_review import REPLAY_ERRORS

LIMIT = 20
CSV_FIELDS = ("item", "status", "duplicate_of", "transaction", "capsule_sha256",
              "sepolia_commitments", "shellnet_messages", "review_flags")
MATCHES = {"shellnet_finalization_message_matched", "shellnet_refusal_message_matched"}


def review_batch(paths):
    require(1 <= len(paths) <= LIMIT, "review-batch expects 1–20 capsule paths")
    entries, seen = [], {}
    for item, path in enumerate(paths, 1):
        try:
            replay = cap.replay(path)
        except FileNotFoundError:
            entries.append({"item": item, "status": "missing", "review_flags": ["capsule_file_missing"]})
            continue
        except OSError:
            entries.append({"item": item, "status": "unreadable", "review_flags": ["capsule_file_unreadable"]})
            continue
        except REPLAY_ERRORS:
            entries.append({"item": item, "status": "invalid", "review_flags": ["capsule_validation_failed"]})
            continue
        digest = replay["capsule_sha256"]
        first = seen.get(digest)
        if first is not None:
            entries.append({"item": item, "status": "duplicate", "duplicate_of": first,
                            "review_flags": ["byte_identical_verified_capsule"]})
            continue
        seen[digest] = item
        sep = replay["sepolia_commitments"]
        shell = replay["shellnet_message_evidence"]["status"]
        flags = []
        if not sep["deposit_calldata_committed"]:
            flags.append("sepolia_deposit_call_not_bound")
        if shell not in MATCHES:
            flags.append("shellnet_messages_mixed" if shell == "mixed_shellnet_observations"
                         else "shellnet_messages_not_supplied")
        entries.append({
            "item": item, "status": "incomplete" if flags else "replayed",
            "transaction": replay["transaction"], "capsule_sha256": digest,
            "sepolia_commitments": sep["status"], "shellnet_messages": shell,
            "review_flags": flags,
        })
    counts = {key: 0 for key in ("replayed", "incomplete", "invalid", "missing", "unreadable", "duplicate")}
    for entry in entries:
        counts[entry["status"]] += 1
    return {
        "status": "batch_reviewed",
        "summary": counts,
        "entries": entries,
        "needs_review": any(counts[key] for key in ("incomplete", "invalid", "missing", "unreadable")),
        "independent_credit_or_finality_verified": False,
        "network_accessed": False,
        "transaction_submitted": False,
    }


def render_csv(result):
    out = StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=CSV_FIELDS, lineterminator="\n")
    writer.writeheader()
    for entry in result["entries"]:
        writer.writerow({**entry, "review_flags": ";".join(entry["review_flags"])})
    return out.getvalue()


def render_html(result):
    """Render selected triage metadata only. No scripts or external assets."""
    from html import escape

    def safe(value):
        return escape(str(value))

    headings = {
        "item": "Item", "status": "Review result", "duplicate_of": "Duplicate of",
        "transaction": "Public transaction", "capsule_sha256": "Capsule SHA-256",
        "sepolia_commitments": "Sepolia commitments", "shellnet_messages": "Shellnet messages",
        "review_flags": "Review flags",
    }
    body = []
    for entry in result["entries"]:
        cells = []
        for key in CSV_FIELDS:
            value = entry.get(key, "")
            if key == "review_flags":
                value = ", ".join(value)
            cells.append("<td>" + safe(value or "not supplied") + "</td>")
        body.append("<tr>" + "".join(cells) + "</tr>")
    count_keys = ("replayed", "incomplete", "invalid", "missing", "unreadable", "duplicate")
    counts = "".join("<li>" + safe(key) + ": " + safe(result["summary"][key]) + "</li>"
                     for key in count_keys)
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; '
        'style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'">'
        '<title>Bridge Deposit | Offline capsule review</title>'
        '<style>body{margin:2rem;font:16px/1.5 system-ui,sans-serif;color:#14263d}'
        'section{max-width:85rem}table{border-collapse:collapse;width:100%}'
        'th,td{border:1px solid #9aacc2;padding:.65rem;overflow-wrap:anywhere;vertical-align:top}'
        'th{background:#e5edf7;text-align:left}caption{text-align:left;font-weight:bold}'
        'ul{display:flex;flex-wrap:wrap;gap:.5rem 1.8rem;padding-inline-start:1.5rem}'
        '</style></head><body><main><h1>Bridge Deposit: offline capsule review</h1>'
        '<section aria-label="Evidence scope"><p><strong>Testnet only.</strong> '
        'Rebuilt Sepolia commitments are not a consensus proof; recorded RPC finality is an observation. '
        'Shellnet message matches are not independent inclusion or balance proofs. '
        'No network access or transaction. This report does not verify credit or finality.</p>'
        '<p>A replayed refusal is message evidence, not proof of delivery. '
        'No source files or raw observations are embedded; review public transaction identifiers before sharing.</p>'
        '<ul aria-label="Batch counts">' + counts + '</ul></section>'
        '<table><caption>One row per submitted capsule</caption><thead><tr>'
        + "".join('<th scope="col">' + headings[key] + "</th>" for key in CSV_FIELDS)
        + "</tr></thead><tbody>" + "".join(body) + "</tbody></table></main></body></html>\n"
    )
