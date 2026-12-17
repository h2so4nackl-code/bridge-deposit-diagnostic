# Bridge Deposit Diagnostic v5.0.0

A standalone, read-only companion to Bridge Withdrawal Diagnostic. This
tool checks the reverse direction: **Arbitrum Sepolia → Acki Nacki Shellnet**.
No wallet, keys, signing, gas or new transfer. Mainnet is not supported.

## Start here: v5.0.0

Follow [START-HERE](START-HERE.md) to check your setup and replay the public
example offline with `bridge_deposit.py`. Python 3.10+ is required; only
live lookups also need curl.

The current CLI provides public
source receipt and transaction root reconstruction, offline replay,
bounded Shellnet event lookup and message-ID verification, linked recipient
delivery observations, batch JSON/CSV/HTML, an offline setup check, and a
disabled Mainnet preflight. The deposit leg does not use a ZK circuit.

## New in v5.0.0: offline support triage

Replay one prepared capsule into a concise support summary that separates
source commitments, destination message evidence and verification limits.
No raw evidence, local paths, or transaction identifiers are included by
default. See [the support command](START-HERE.md#prepare-a-support-summary).

## New in v3.0.0: offline demo, HTML, and CI

Run `python3 bridge_deposit.py demo` to replay the included public USDC
testnet case without a wallet, connection, or dependencies to install
beyond Python. For a self-contained HTML report, run
`python3 bridge_deposit.py demo --format html > deposit-demo.html`.
The same HTML option works for batch capsule reviews. Reports exclude raw
evidence and local paths; they include public transaction identifiers.
The read-only GitHub Actions workflow runs tests, doctor and the
deterministic demo without a provider credential.

## New in v2.2.0: offline capsule batch review

Replay up to 20 prepared evidence capsules independently in one run.
Receive a JSON or CSV triage list even when individual files are absent
or invalid. See the [batch review semantics](START-HERE.md#review-a-batch-of-capsules).
This is separate from the existing batch manifest command for raw input.

## New in v2.1.0: offline reports and comparisons

Summarize a replayed capsule in plain text, or compare the evidence
coverage of two capsules for the same deposit. Neither operation checks
live state or claims a transfer succeeded. See [the examples](START-HERE.md#review-a-capsule-and-compare-two-captures).

## New in v2.0.0: portable offline evidence

Package saved Sepolia views and inclusion evidence, plus optional Shellnet
message evidence, into one canonical JSON file. Replay independently
recomputes the evidence instead of trusting an exported verdict. A digest
only authenticates bytes when obtained through a separate trusted channel;
it does not authenticate either chain. See the [walkthrough](START-HERE.md#take-an-offline-evidence-capsule-with-you).

## Public testnet demonstration: case 1283

[Public USDC case 1283](https://sepolia.arbiscan.io/tx/0xf3db940aab7288334d7e2c311041f146aa482a3d2e98862657e4ddfd35c6aa5a)
(0.001 USDC) was reported finalized by both Sepolia RPCs. The tool reconstructed both
source trie roots and matched the Shellnet finalization message by its hash
and decoded fields. Shellnet's indexer reported a successful recipient
transaction carrying the exact 1000 ECC3 base units. This capture does not
independently authenticate the Shellnet state, inclusion or consensus.
See the files beginning `examples/public-usdc-1283`.

The receipt and cell serialization helpers were adapted from the companion
[Bridge Withdrawal Diagnostic](https://github.com/h2so4nackl-code/bridge-withdrawal-diagnostic).

## Legacy CLI: source-only compatibility mode

Python 3.10+ and curl are needed for live lookups. Offline replay needs
only Python. Extract the ZIP and open a terminal in its root folder. On
Windows, use `py -3` in place of `python3` if needed.

    python3 deposit_diagnostic.py 0xYOUR_64_HEX_DEPOSIT_HASH

For an offline demonstration using deliberately fictional data:

    python3 deposit_diagnostic.py 0xe1e1e1e1e1e1e1e1e1e1e1e1e1e1e1e1e1e1e1e1e1e1e1e1e1e1e1e1e1e1e1e1 --offline examples/synthetic-usdc.json --shellnet-events examples/synthetic-shellnet-events.json

Use `--save-evidence FILE` to save a new JSON file with the two source views;
an existing file is never overwritten. The only supported live calls are
read methods on the two built-in Sepolia RPCs. The tool does not read
wallet files or automatically search Shellnet.

### How to read the legacy report

- `source_deposit_corroborated`: both RPC observations agree on the
  supported Bridge transaction and its Deposit event, amount, token,
  destination and token debit (USDC custody transfer or NACKL burn).
- `source_reverted`: both RPCs report that the direct deposit call reverted.
- `not_observed`, `source_inconclusive` or `source_views_disagree`:
  data is absent, unavailable, invalid or conflicting. None means a failed
  bridge transfer. Do not retry a deposit based only on these statuses.
- An optional `--shellnet-events` JSON file lets you compare decoded events
  from elsewhere against the EVM deposit. See the synthetic example for
  the required fields. The tool does not read these events from Shellnet,
  authenticate the imported file, or prove that the destination received
  funds. A mixture of finalization and refusal observations is ambiguous
  and sent for manual review.

The index labeled `receipt_log_position` is local to the receipt. It is not
the block-wide `block_log_index`. The two can differ, and only the
receipt-local position is used by the upstream finalize-deposit argument.
The legacy CLI does not build or submit that argument. Source finality is
reported by RPC providers; no receipt inclusion proof, chain consensus
or Shellnet credit is independently verified. Direct calls only; router
or multicall transactions are not diagnosed by the legacy CLI.

### Legacy public example: case 1007

Deposit ID 1007, 1000 USDC base units (0.001 USDC), was read from
[two configured RPCs for this existing Arbitrum Sepolia transaction](https://sepolia.arbiscan.io/tx/0x107f0705aa76d7d29fb167c31aefc1ab298fe1249ceae6d0802c2d80a85fd706).
Both reported it finalized on the source. Shellnet credit was not checked.
See the included JSON report and replay the recorded responses:

    python3 deposit_diagnostic.py 0x107f0705aa76d7d29fb167c31aefc1ab298fe1249ceae6d0802c2d80a85fd706 --offline examples/public-usdc-1007.rpc.json

## Tests

    python3 -m unittest discover -s tests

## Sources

- [Pinned v0.10.0 deployment](https://github.com/gosh-sh/bridge/blob/v0.10.0/README.md#the-current-deployment)
- [EVM deposit event and receipt layout](https://github.com/gosh-sh/bridge/blob/v0.10.0/docs/EVM-contracts-spec.md)
- [Shellnet-side bridge and emitted events](https://github.com/gosh-sh/bridge/blob/v0.10.0/contracts/an/exchange/eccBridge.sol)

Independent tool; not an official release of the Acki Nacki Bridge team.
