# Bridge Deposit Diagnostic v5.0.0

Testnet beta for Arbitrum Sepolia → Shellnet. No wallet, keys, real funds,
new transfer, services or packages to install. Python 3.10+ is needed;
only live network reads also use system curl.

## Run the offline public demo

    python3 bridge_deposit.py demo

This replays included case 1283 and writes JSON to stdout. If you prefer a
standalone HTML file, use shell redirection:

    python3 bridge_deposit.py demo --format html > deposit-demo.html

Open the saved file in a browser. It needs no script or network, includes
public transaction identifiers, and includes no raw evidence or local paths.

## Start offline

    python3 bridge_deposit.py doctor

On Windows, run `check-windows.cmd` from the extracted directory, or use
`py -3` in place of `python3` below. The helper is included but has not
been run on Windows in this release. The Linux smoke test passed.

## Replay the existing 0.001 USDC demonstration

    python3 bridge_deposit.py prove 0xf3db940aab7288334d7e2c311041f146aa482a3d2e98862657e4ddfd35c6aa5a --views examples/public-usdc-1283.rpc.json --inclusion examples/public-usdc-1283.inclusion.json

    python3 bridge_deposit.py shellnet 0xf3db940aab7288334d7e2c311041f146aa482a3d2e98862657e4ddfd35c6aa5a --views examples/public-usdc-1283.rpc.json --replay examples/public-usdc-1283.shellnet.json

## Run the casebook

    python3 bridge_deposit.py batch examples/batch-demo.json demo-output

This writes results.json, results.csv and report.html into a new directory.
The demonstration contains two public USDC cases and one synthetic NACKL
case. It does not silently convert missing Shellnet evidence into a failure.

## Run on a public existing deposit

    python3 bridge_deposit.py diagnose HASH --save-evidence SOURCE.json
    python3 bridge_deposit.py prove HASH --views SOURCE.json --capture INCLUSION.json
    python3 bridge_deposit.py shellnet HASH --views SOURCE.json --scan --pages 2 --save SHELLNET.json

The proof capture reconstructs the Nitro header and receipts trie. If raw
transactions are available, it also rebuilds the transaction trie and checks
the direct deposit call. The optional `--checkpoint` must be a block hash
obtained independently; do not treat a hash from the same bundle as an
independent trust source. This direction uses receipt inclusion, not the
withdrawal ZK circuit.

The Shellnet command searches recent finalized/refused events with bounded
pagination, then fetches the matching external message's BOC. It recomputes
the message ID and checks the encoded emitter, destination and deposit
fields. A live result also reports linked recipient delivery and amount
when the public indexer provides them. Those are indexer observations, not
an independent balance/state or consensus proof. An empty bounded scan
does not establish that the deposit failed or was never delivered.

    python3 bridge_deposit.py mainnet-preflight

Mainnet stays disabled. Offline profile comparisons cannot activate it.

## Take an offline evidence capsule with you

    python3 bridge_deposit.py pack-evidence 0xf3db940aab7288334d7e2c311041f146aa482a3d2e98862657e4ddfd35c6aa5a --views examples/public-usdc-1283.rpc.json --inclusion examples/public-usdc-1283.inclusion.json --shellnet examples/public-usdc-1283.shellnet.json --output case-1283.capsule.json
    python3 bridge_deposit.py replay-evidence case-1283.capsule.json

Pack never replaces an existing file. Replay recomputes Sepolia commitments
and verifies the identity and decoded fields of the supplied Shellnet
message, but does not independently verify Shellnet consensus, inclusion
or recipient credit. Source RPC finality is an observation, not a local
consensus proof. An optional caller-trusted exact block hash can be supplied
as `--checkpoint`. Run with `--expected-sha256 0x…` using the complete digest
obtained independently to check transport integrity. The file embeds raw
evidence; review it before sharing and do not package secret data. Existing
`prove`, `shellnet` and `batch` commands are unchanged.

## Review a capsule and compare two captures

With the two capsules already saved on your computer:

    python3 bridge_deposit.py report-evidence case-1283.capsule.json
    python3 bridge_deposit.py compare-evidence case-before.capsule.json case-1283.capsule.json

The plain-text report is deterministic and can be saved using ordinary
shell output redirection. It contains selected replay conclusions, not
raw RPC or BOC evidence. The comparison rejects missing or invalid input
and different transaction hashes. It distinguishes absent, added, reduced,
changed, and mixed message observations; conflicting source bindings make
the remaining coverage comparisons non-comparable. A missing message
does not establish failed delivery; changed RPC finality observations are
not independent finality evidence. A zero exit code means the report or
comparison completed, not that a transfer succeeded.

## Review a batch of capsules

    python3 bridge_deposit.py review-batch case-1.capsule.json case-2.capsule.json
    python3 bridge_deposit.py review-batch case-1.capsule.json case-2.capsule.json --format csv
    python3 bridge_deposit.py review-batch case-1.capsule.json case-2.capsule.json --format html > batch-review.html

Supply 1–20 prepared capsule paths. The review writes only to stdout;
use JSON (default) for counts and review flags, or CSV/HTML for one row per input. Row numbers match argument order. No local paths, raw data, or
validation error payloads are copied to the report. Each capsule is
replayed on its own; byte-identical verified repeats are linked to the
first occurrence rather than counted as separate evidence. Distinct
capsules for the same transaction are not grouped or reconciled.

* `replayed`: the Sepolia deposit call matched the rebuilt commitments,
  and one type of Shellnet message matched (finalization or refusal).
* `incomplete`: a valid capsule with the deposit call unbound or Shellnet
  evidence absent or mixed.
* `missing`, `unreadable`, `invalid`: the individual file cannot provide
  a valid replay; it does not prevent review of the remaining files.

Exit 0 means no item needs review; exit 2 means at least one incomplete,
invalid, missing or unreadable item (or invalid invocation). Duplicates
inherit the first item's outcome. The report never substitutes for
independently verified finality or credit, and no transaction is sent.

## Prepare a support summary

    python3 bridge_deposit.py support-triage case-1283.capsule.json

Add `--include-public-ids` only if you intend to disclose the transaction
hash and capsule digest. The summary contains only reviewed observations,
explicit limits and a next step. It does not disclose capsule contents,
local paths or parser errors. Exit 0 means the saved evidence is reviewable;
exit 2 means it is incomplete or could not be reviewed. Neither exit code
is a verdict on delivery, finality or credit. Do not retry or sign a deposit
based on this report.
