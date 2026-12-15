"""One-command offline replay of included public USDC case 1283."""
from pathlib import Path
from tempfile import TemporaryDirectory

import deposit_capsule as cap
from deposit_diagnostic import read_json, require
from deposit_review_batch import review_batch

HASH = "0xf3db940aab7288334d7e2c311041f146aa482a3d2e98862657e4ddfd35c6aa5a"


def run(examples):
    views = read_json(examples / "public-usdc-1283.rpc.json")
    inclusion = read_json(examples / "public-usdc-1283.inclusion.json")
    shellnet = read_json(examples / "public-usdc-1283.shellnet.json")
    with TemporaryDirectory(prefix="bridge-deposit-demo-") as directory:
        path = Path(directory) / "capsule.json"
        cap.pack(HASH, views, inclusion, shellnet, path)
        result = review_batch([path])
    entry = result["entries"][0]
    require(entry["status"] == "replayed"
            and entry["sepolia_commitments"] == "receipt_and_transaction_roots_rebuilt"
            and entry["shellnet_messages"] == "shellnet_finalization_message_matched",
            "public demonstration did not replay the expected evidence")
    return result
