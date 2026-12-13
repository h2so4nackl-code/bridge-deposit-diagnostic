"""Offline Mainnet deployment preflight; does not enable or diagnose a live route."""
import argparse
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

# No production deployment is trusted by this release. User-supplied data never
# changes this gate or enters the existing Sepolia verifier path.
ROUTE_STATUS = "disabled_awaiting_official_deployment"
PIN_NAMES = ("bridge", "withdrawal_verifier", "nackl", "usdc")
TEST_CHAIN_IDS = {11155111, 421614, 84532, 11155420, 31337, 1337}
MAX_BYTES = 65536
OFFICIAL_HOSTS = {"ackinacki.com", "docs.ackinacki.com", "www.ackinacki.com"}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def fields(obj, required, label):
    require(type(obj) is dict and obj.keys() == set(required),
            f"{label}: missing or unexpected fields")


def positive(value, label):
    require(type(value) is int and 0 < value < 2**64, f"{label}: invalid integer")


def hex_value(value, digits, label):
    require(isinstance(value, str) and re.fullmatch(r"0x[0-9a-fA-F]{%d}" % digits, value)
            and int(value, 16) != 0, f"{label}: expected nonzero {digits}-digit hex")
    return value.lower()


def source_shape(value):
    require(isinstance(value, str) and value == value.strip()
            and not any(ord(c) < 33 for c in value), "deployment source: invalid URL")
    u = urlsplit(value)
    require(u.scheme == "https" and not u.query and not u.fragment
            and u.netloc in OFFICIAL_HOSTS | {"github.com"}
            and u.path not in ("", "/")
            and (u.netloc != "github.com" or u.path.startswith("/gosh-sh/bridge/")),
            "deployment source: use an official Acki Nacki or gosh-sh/bridge URL")


def pins(value, label):
    fields(value, PIN_NAMES, label)
    result = {}
    for name in PIN_NAMES:
        p = value[name]
        fields(p, ("address", "runtime_code_keccak256"), name)
        result[name] = (
            hex_value(p["address"], 40, name+" address"),
            hex_value(p["runtime_code_keccak256"], 64, name+" runtime hash"),
        )
    require(len({p[0] for p in result.values()}) == len(result),
            f"{label}: contract addresses must be distinct")
    return result


def compare(candidate, observation):
    fields(candidate, ("schema", "source_network", "destination_chain_id",
                       "deployment_height", "deployment_source", "contracts"), "candidate profile")
    require(candidate["schema"] == "bridge-mainnet-candidate-v1", "unknown candidate schema")
    require(candidate["source_network"] == "acki-nacki-mainnet", "wrong source network")
    chain, height = candidate["destination_chain_id"], candidate["deployment_height"]
    positive(chain, "destination chain ID")
    positive(height, "deployment height")
    require(chain not in TEST_CHAIN_IDS, "known test chain cannot be used as Mainnet")
    source_shape(candidate["deployment_source"])
    expected = pins(candidate["contracts"], "candidate contracts")

    fields(observation, ("schema", "chain_id", "block_number", "block_hash", "contracts"),
           "offline observation")
    require(observation["schema"] == "bridge-mainnet-observation-v1", "unknown observation schema")
    positive(observation["chain_id"], "observed chain ID")
    require(observation["chain_id"] == chain, "wrong destination network")
    positive(observation["block_number"], "observed block number")
    require(observation["block_number"] >= height, "observed block predates deployment")
    block_hash = hex_value(observation["block_hash"], 64, "observed block hash")
    actual = pins(observation["contracts"], "observed contracts")
    for name in PIN_NAMES:
        require(actual[name][0] == expected[name][0], f"{name}: address mismatch")
        require(actual[name][1] == expected[name][1], f"{name}: runtime hash mismatch")
    return {"destination_chain_id": chain, "observation_block_number": observation["block_number"],
            "observation_block_hash": block_hash, "matched_roles": list(PIN_NAMES)}


def unique(pairs):
    out = {}
    for k, v in pairs:
        require(k not in out, "duplicate JSON key")
        out[k] = v
    return out


def load(path):
    require(path.is_file(), "not a regular input file")
    with path.open("rb") as f:
        data = f.read(MAX_BYTES+1)
    require(len(data) <= MAX_BYTES, "input exceeds 64 KiB")
    return json.loads(data, object_pairs_hook=unique)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", type=Path, help="candidate deployment pins (local JSON)")
    parser.add_argument("--observation", type=Path, help="contract observations (local JSON)")
    a = parser.parse_args()
    out = {"route_status": ROUTE_STATUS, "network_accessed": False, "transaction_submitted": False,
           "deployment_authenticated": False, "source_receipt": "not_checked",
           "source_finality": "not_checked", "destination_credit": "not_checked", "historical_state": "not_checked"}
    code = 0
    try:
        if a.candidate is None and a.observation is None:
            out["preflight"] = "not_requested"
        else:
            require(a.candidate is not None and a.observation is not None,
                    "both --candidate and --observation are required")
            out.update(compare(load(a.candidate), load(a.observation)))
            out["preflight"] = "offline_inputs_match"
    except (OSError, ValueError, RecursionError) as err:
        code = 2
        out.update(preflight="rejected", reason=str(err))
    print(json.dumps(out, indent=2, sort_keys=True))
    return code


if __name__ == "__main__":
    sys.exit(main())
