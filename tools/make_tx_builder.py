"""Write or check the Safe{Wallet} Transaction Builder files in testing/transaction-builder/.

Each file is a batch of one call to the approvals contract, one file for each kind of approval,
with example ids that stand for no real 6529 chain action. TESTING.md explains how a tester uses
them. The files follow the Transaction Builder's batch file format, version "1.0": the layout the
builder writes when it exports a batch, with its checksum in meta.checksum.

The address defaults to the one the current build gets from the salt name, through the canonical
CREATE2 deployer, using initCodeHash from test/snapshots/Approvals.code.json. Once the contract
is deployed, write the files for the deployed address with --address, and check that it is the
address in the deployment record.

Standard library only. Usage:
    python tools/make_tx_builder.py                     write the files
    python tools/make_tx_builder.py --address 0x...     write them for this address
    python tools/make_tx_builder.py --network-id 0x...  write them with another example network id
    python tools/make_tx_builder.py --check             exit 1 if the committed files differ
"""

import argparse
import json
import sys
from pathlib import Path

# Import snapshots.py for its stdlib Keccak-256 without leaving a __pycache__ in tools/.
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from snapshots import keccak256  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CODE_SNAPSHOT = ROOT / "test" / "snapshots" / "Approvals.code.json"
ABI_SNAPSHOT = ROOT / "test" / "snapshots" / "Approvals.abi.json"
OUT = ROOT / "testing" / "transaction-builder"

CREATE2_DEPLOYER = "0x4e59b44847b379578588920cA78FbF26c0B4956C"
SALT_NAME = "6529chain.approvals.v2"
SEPOLIA = "11155111"
# Fixed so that the same inputs always write the same bytes: 2026-11-29T00:00:00Z in milliseconds.
CREATED_AT = 1795910400000
# The builder writes its own release here on export. It is a label; the builder reads the
# transactions, not this field.
TX_BUILDER_VERSION = "1.18.0"

# Example values: repeated digits, so a signer can compare them on the Safe screen at a glance
# and nobody mistakes them for a real 6529 network or action.
NETWORK_ID = "0x" + "11" * 32
TX_ID = "0x" + "22" * 32
SIGNERS_HASH = "0x" + "33" * 32
AUTHORIZATION_DIGEST = "0x" + "44" * 32
APPROVAL_DIGEST = "0x" + "55" * 32


def word(value: str) -> bytes:
    data = bytes.fromhex(value[2:] if value.startswith("0x") else value)
    if len(data) != 32:
        raise SystemExit(f"{value} is not 32 bytes; give 64 hex characters after 0x")
    return data


def checksum_address(address: str) -> str:
    """EIP-55 mixed-case form of a 20-byte address."""
    plain = address.lower().removeprefix("0x")
    if len(plain) != 40 or any(c not in "0123456789abcdef" for c in plain):
        raise SystemExit(f"{address} is not a 20-byte hex address")
    digest = keccak256(plain.encode("ascii"))[2:]
    return "0x" + "".join(c.upper() if c.isalpha() and int(digest[i], 16) >= 8 else c for i, c in enumerate(plain))


def predict(salt_name: str) -> str:
    """The CREATE2 address of the current build for keccak256(salt_name)."""
    salt = bytes.fromhex(keccak256(salt_name.encode("utf-8"))[2:])
    init_code_hash = word(json.loads(CODE_SNAPSHOT.read_text(encoding="utf-8"))["initCodeHash"])
    deployer = bytes.fromhex(CREATE2_DEPLOYER[2:])
    return checksum_address(keccak256(b"\xff" + deployer + salt + init_code_hash)[-40:])


def change_id(kind: int, approval_id: bytes) -> str:
    """changeId = keccak256(uint8 kind || bytes32 id), as the contract computes it."""
    return keccak256(bytes([kind]) + approval_id)


def _serialize(value) -> str:
    """The Transaction Builder's checksum serialization: object keys sorted and listed first,
    then each value followed by a comma; arrays and scalars as JSON."""
    if isinstance(value, list):
        return "[" + ",".join(_serialize(v) for v in value) + "]"
    if isinstance(value, dict):
        keys = sorted(value)
        return "{" + json.dumps(keys, separators=(",", ":"), ensure_ascii=False) + "".join(
            _serialize(value[k]) + "," for k in keys
        ) + "}"
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


def builder_checksum(batch: dict) -> str:
    """keccak256 of the serialized batch with meta.name set to null and no meta.checksum, the
    value the builder writes to meta.checksum and compares on import."""
    meta = {k: v for k, v in batch["meta"].items() if k != "checksum"}
    meta["name"] = None
    return keccak256(_serialize({**batch, "meta": meta}).encode("utf-8"))


def method(abi: list, name: str) -> dict:
    entry = next(e for e in abi if e.get("type") == "function" and e["name"] == name)
    return {
        "inputs": [{"internalType": i["internalType"], "name": i["name"], "type": i["type"]} for i in entry["inputs"]],
        "name": name,
        "payable": entry["stateMutability"] == "payable",
    }


def batches(address: str, chain_id: str, network_id: str) -> dict:
    abi_snapshot = json.loads(ABI_SNAPSHOT.read_text(encoding="utf-8"))
    abi, selectors = abi_snapshot["abi"], abi_snapshot["selectors"]
    kinds = [
        ("approve-transaction.json", "approveTransaction", 1,
         {"networkId": network_id, "txId": TX_ID, "signersHash": SIGNERS_HASH},
         keccak256(word(TX_ID) + word(SIGNERS_HASH))),
        ("approve-validator-keys.json", "approveValidatorKeys", 2,
         {"networkId": network_id, "authorizationDigest": AUTHORIZATION_DIGEST}, AUTHORIZATION_DIGEST),
        ("approve-proposal.json", "approveProposal", 3,
         {"networkId": network_id, "approvalDigest": APPROVAL_DIGEST}, APPROVAL_DIGEST),
    ]
    out = {}
    for filename, name, kind, values, approval_id in kinds:
        m = method(abi, name)
        if [i["name"] for i in m["inputs"]] != list(values):
            raise SystemExit(f"{name} in {ABI_SNAPSHOT.relative_to(ROOT)} has other inputs than this tool writes")
        cid = change_id(kind, word(approval_id))
        signature = f"{name}({','.join(i['type'] for i in m['inputs'])})"
        calldata = selectors[signature] + "".join(word(v).hex() for v in values.values())
        batch = {
            "version": "1.0",
            "chainId": chain_id,
            "createdAt": CREATED_AT,
            "meta": {
                "name": f"6529 Approvals test: {name}",
                "description": f"One call to 6529 Approvals, kind {kind}, with example ids "
                               f"that approve no real action. Expected changeId {cid}.",
                "txBuilderVersion": TX_BUILDER_VERSION,
                "createdFromSafeAddress": "",
                "createdFromOwnerAddress": "",
            },
            "transactions": [{
                "to": address,
                "value": "0",
                "data": None,
                "contractMethod": m,
                "contractInputsValues": values,
            }],
        }
        batch["meta"]["checksum"] = builder_checksum(batch)
        out[filename] = (batch, {"function": signature, "kind": kind, "changeId": cid, "calldata": calldata})
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--address", help="the approvals contract; default: the address predicted from --salt-name")
    parser.add_argument("--salt-name", default=SALT_NAME, help=f"salt name for the prediction (default {SALT_NAME})")
    parser.add_argument("--chain-id", default=SEPOLIA, help=f"chain ID written in the files (default {SEPOLIA}, Sepolia)")
    parser.add_argument("--network-id", default=NETWORK_ID, help="example 6529 network id (default 0x11...11)")
    parser.add_argument("--out", type=Path, default=OUT, help="directory to write (default testing/transaction-builder)")
    parser.add_argument("--check", action="store_true", help="compare with the files instead of writing them")
    args = parser.parse_args()

    address = checksum_address(args.address) if args.address else predict(args.salt_name)
    network_id = "0x" + word(args.network_id).hex()
    if int(network_id, 16) == 0:
        raise SystemExit("the network id is zero; the contract refuses it")
    if not args.chain_id.isdigit():
        raise SystemExit(f"--chain-id {args.chain_id} is not a decimal chain ID")

    failed = False
    print(f"approvals contract {address}, chain ID {args.chain_id}, example network id {network_id}")
    for filename, (batch, info) in batches(address, args.chain_id, network_id).items():
        path = args.out / filename
        text = json.dumps(batch, indent=2, ensure_ascii=False) + "\n"
        if args.check:
            if not path.exists() or path.read_text(encoding="utf-8") != text:
                print(f"{path} differs from what this tool writes. If the address, chain or ids changed on "
                      f"purpose, run `python tools/make_tx_builder.py` with the same options and commit the files.",
                      file=sys.stderr)
                failed = True
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="\n")
        print(f"  {filename}: {info['function']}, kind {info['kind']}")
        print(f"    changeId {info['changeId']}")
        print(f"    calldata {info['calldata']}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
