# Bridge Deposit Diagnostic v1.21.0

Testnet beta for Arbitrum Sepolia → Shellnet. No wallet, keys, real funds,
new transfer, services or packages to install. Python 3.10+ is needed;
only live network reads also use system curl.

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
