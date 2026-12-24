#!/usr/bin/env python3
"""Read the approvals contract's live state on Sepolia and Ethereum mainnet.

Checks, against deployments/sepolia-v2.json:

- Both: the endpoint's chain ID is its network's, 11155111 for Sepolia and 1 for mainnet. An
  endpoint of another network is read no further.
- Sepolia: the code at the recorded address hashes to the recorded code hash.
- Sepolia: each test call the record lists reads back as recorded: the contract's log in the
  transaction's receipt, the stored word at the recorded slot, and what approved() returns.
- Ethereum mainnet: the address holds no code, or the same code, which anyone can deploy with the
  one salt.
- Both: the CREATE2 deployer holds its canonical code, and Safe v1.4.1's singleton holds its own.

Measures, with eth_estimateGas at one block on each network, sending nothing:

- each approve function called from a key wallet: on Sepolia against the deployed code, on mainnet
  against the same code placed at the address by a state override;
- a plain transfer, the base cost of a transaction under each network's rules;
- a Safe transaction that carries approveTransaction: a 1-of-1 Safe v1.4.1 proxy that has sent a
  transaction before, placed by a state override on both networks and executed by its owner, whose
  signature Safe takes from the sender. The same transaction, made as an eth_call under the same
  state override, must return true, or its estimate is not reported.

Usage: python tools/live_check.py [--sepolia-rpc URL] [--sepolia-receipts-rpc URL] [--mainnet-rpc URL] [--json FILE]

Prints a Markdown table, with the number and hash of the block each network was read at, and
appends it to $GITHUB_STEP_SUMMARY when that is set. Exits 1 when a check fails and 2 when an
endpoint cannot be read.
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import sys
import time
import urllib.error
import urllib.request
from typing import Any, Callable

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from snapshots import keccak256  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
RECORD = ROOT / "deployments" / "sepolia-v2.json"
SEPOLIA_RPC = "https://ethereum-sepolia-rpc.publicnode.com"
SEPOLIA_RECEIPTS_RPC = "https://sepolia.drpc.org"
MAINNET_RPC = "https://ethereum-rpc.publicnode.com"
CHAIN_IDS = {"Sepolia": 11155111, "mainnet": 1}
FACTORY_CODE_HASH = "0x2fa86add0aed31f33a762c9d88e807c475bd51d0f52bd0955754b2608f7e4989"
EMPTY_CODE_HASH = keccak256(b"")
# A key wallet with no code on either network. eth_estimateGas needs no balance.
CALLER = "0x000000000000000000000000000000000000dEaD"
PLAIN_TARGET = "0x1111111111111111111111111111111111111111"
# Safe v1.4.1 (the L1 singleton) at its canonical address, the same on Sepolia and mainnet, and
# the runtime code of Safe v1.4.1's SafeProxy, read from a proxy its factory made on Sepolia.
SAFE_SINGLETON = "0x41675C099F32341bf84BFc5382aF534df5C7461a"
# The hash of the singleton's code, 23,579 bytes. It was read at SAFE_SINGLETON through both
# default endpoints on 10 December 2026, at Sepolia block 12,310,571 and mainnet block 26,601,562,
# and both gave the same code.
SAFE_SINGLETON_CODE_HASH = "0x1fe2df852ba3299d6534ef416eefa406e56ced995bca886ab7a553e6d0c5e1c4"
SAFE_PROXY_CODE = (
    "0x608060405273ffffffffffffffffffffffffffffffffffffffff600054167fa619486e000000000000000000000000"
    "0000000000000000000000000000000060003514156050578060005260206000f35b3660008037600080366000845a"
    "f43d6000803e60008114156070573d6000fd5b3d6000f3fea264697066735822122003d1488ee65e08fa41e58e888a"
    "9865554c535f2c77126a82cb4c0f917f31441364736f6c63430007060033"
)
SAFE = "0x5afE000000000000000000000000000000006529"
SAFE_OWNER = "0x000000000000000000000000000000000000bEEF"
EXEC_TRANSACTION = "execTransaction(address,uint256,bytes,uint8,uint256,uint256,uint256,address,address,bytes)"
APPROVED = "approved(address,bytes32,bytes32)"
CALLS = (
    ("approveTransaction", "approveTransaction(bytes32,bytes32,bytes32)", 3),
    ("approveValidatorKeys", "approveValidatorKeys(bytes32,bytes32)", 2),
    ("approveProposal", "approveProposal(bytes32,bytes32)", 2),
)

Call = Callable[[str, list], Any]


class EndpointError(Exception):
    pass


def endpoint(url: str, attempts: int = 3) -> Call:
    """A JSON-RPC caller for url. It retries a failed request twice, after 2 and 4 seconds."""

    def call(method: str, params: list) -> Any:
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
        request = urllib.request.Request(url, body, {"content-type": "application/json", "user-agent": "approvals-live-check"})
        for attempt in range(attempts):
            try:
                with urllib.request.urlopen(request, timeout=30) as response:
                    reply = json.load(response)
            except urllib.error.HTTPError as error:
                # 429 and 5xx can pass; any other status is the request's fault and will not.
                reply = {"error": f"HTTP {error.code}", "transient": error.code == 429 or error.code >= 500}
            except (urllib.error.URLError, TimeoutError) as error:
                reply = {"error": str(error), "transient": True}
            except json.JSONDecodeError as error:
                reply = {"error": f"not JSON: {error}", "transient": True}
            # A public endpoint spreads requests over servers, and one may not have the block yet.
            if "error" not in reply or attempt == attempts - 1 or not retryable(reply):
                break
            time.sleep(2 * (attempt + 1))
        if "error" in reply:
            raise EndpointError(f"{method}: {reply['error']}")
        return reply["result"]

    return call


def retryable(reply: dict) -> bool:
    """A failed request worth sending again: a network error, a 429 or 5xx, or a server that has
    not seen the block yet."""
    if "transient" in reply:
        return reply["transient"]
    text = str(reply["error"]).lower()
    return "header not found" in text or "unknown block" in text or "timeout" in text


def selector(signature: str) -> str:
    return keccak256(signature.encode())[:10]


def word(seed: bytes) -> str:
    """A 32-byte argument that is never zero, so no call fails the contract's zero check."""
    return keccak256(seed)[2:]


def calldata(signature: str, count: int, block: int) -> str:
    # Fresh arguments for each block, so no estimate meets an id approved earlier.
    args = "".join(word(b"approvals-live-check" + block.to_bytes(8, "big") + signature.encode() + bytes([i])) for i in range(count))
    return selector(signature) + args


def pad(value: int | str) -> str:
    """A 32-byte word, as 64 hex digits, of an integer or an address."""
    number = int(value, 16) if isinstance(value, str) else value
    return f"{number:064x}"


def mapping_slot(key: str, slot: int) -> str:
    return keccak256(bytes.fromhex(pad(key) + pad(slot)))


def safe_state() -> dict:
    """Storage of a 1-of-1 Safe v1.4.1 proxy: the singleton at slot 0, the owner list at slot 2
    (sentinel 0x1 -> owner -> sentinel), owner count at slot 3, threshold at slot 4, nonce at slot 5."""
    sentinel = "0x1"
    return {
        "0x" + pad(0): "0x" + pad(SAFE_SINGLETON),
        mapping_slot(sentinel, 2): "0x" + pad(SAFE_OWNER),
        mapping_slot(SAFE_OWNER, 2): "0x" + pad(sentinel),
        "0x" + pad(3): "0x" + pad(1),
        "0x" + pad(4): "0x" + pad(1),
        # Nonce 1: a Safe that has sent a transaction before. A Safe's first transaction also
        # pays for the nonce's first write to a slot that was zero.
        "0x" + pad(5): "0x" + pad(1),
    }


def exec_transaction(to: str, data: str) -> str:
    """execTransaction(to, 0, data, CALL, 0, 0, 0, 0, 0, signature), ABI-encoded. The signature is
    Safe's form for an owner who sends the transaction: r is the owner, s is 0, v is 1."""
    inner = bytes.fromhex(data[2:])
    signature = bytes.fromhex(pad(SAFE_OWNER)) + bytes(32) + bytes([1])

    def tail(blob: bytes) -> str:
        return pad(len(blob)) + blob.hex() + "00" * (-len(blob) % 32)

    data_offset = 10 * 32
    signature_offset = data_offset + 32 + len(inner) + (-len(inner) % 32)
    head = [pad(to), pad(0), pad(data_offset), pad(0), pad(0), pad(0), pad(0), pad(0), pad(0), pad(signature_offset)]
    return selector(EXEC_TRANSACTION) + "".join(head) + tail(inner) + tail(signature)


def code_hash(code: str) -> str:
    return keccak256(bytes.fromhex(code[2:]))


def one_word(data: str) -> int | None:
    """The integer that returned data holds, or None when the data is not one 32-byte word."""
    return int(data, 16) if len(data) == 66 else None


def block_hash(call: Call, tag: str) -> str:
    header = call("eth_getBlockByNumber", [tag, False])
    if not header:
        raise EndpointError(f"eth_getBlockByNumber: no block {tag}")
    return header["hash"]


def recorded_calls(record: dict) -> list[dict]:
    """The test calls the record lists, or none."""
    return record.get("testCalls", {}).get("calls", [])


def with_receipt_fallback(primary: Call, fallback: Call, record: dict) -> Call:
    """Some Sepolia servers return null for older transactions. Only a missing receipt warrants
    a second lookup. A receipt without an approval log must still fail the check."""
    expected = {entry["transaction"]: entry for entry in recorded_calls(record)}
    checked_chain = False

    def call(method: str, params: list) -> Any:
        nonlocal checked_chain
        result = primary(method, params)
        if method != "eth_getTransactionReceipt" or result is not None:
            return result
        if not checked_chain:
            if int(fallback("eth_chainId", []), 16) != CHAIN_IDS["Sepolia"]:
                raise EndpointError("the receipt fallback is not on Sepolia")
            checked_chain = True
        receipt = fallback(method, params)
        if receipt is None:
            return None
        tx = params[0]
        if (
            receipt.get("transactionHash") != tx
            or receipt.get("blockHash") != expected[tx]["blockHash"]
            or receipt.get("status") != "0x1"
        ):
            raise EndpointError(f"the fallback receipt for {tx} does not confirm success in the recorded block")
        return receipt

    return call


def read_recorded_call(call: Call, address: str, tag: str, entry: dict) -> dict:
    """What the network holds for one recorded test call: the contract's logs in the transaction's
    receipt (or None if the RPC returns no receipt), the word at the recorded slot, and what
    approved() returns. One request for each."""
    receipt = call("eth_getTransactionReceipt", [entry["transaction"]])
    query = selector(APPROVED) + pad(entry["wallet"]) + entry["networkId"][2:] + entry["changeId"][2:]
    logs = (
        None
        if receipt is None
        else [
            {"topics": log["topics"], "data": log["data"]}
            for log in receipt["logs"]
            if int(log["address"], 16) == int(address, 16)
        ]
    )
    return {
        "transaction": entry["transaction"],
        "logs": logs,
        "word": call("eth_getStorageAt", [address, entry["slot"], tag]),
        "approved": one_word(call("eth_call", [{"to": address, "data": query}, tag])),
    }


def read_network(name: str, call: Call, address: str, factory: str, override_code: str | None, recorded: list[dict]) -> tuple[dict, str]:
    """Read one network: its chain ID, the block, the code at the address, the factory and the Safe
    singleton, the recorded test calls, and the estimates. Returns the readings and the code read,
    whose hash is the readings' codeHash. An endpoint of another network is read no further than
    its chain ID. No Safe transaction is estimated unless the singleton holds Safe v1.4.1's code."""
    out: dict[str, Any] = {"network": name, "chainId": int(call("eth_chainId", []), 16)}
    if out["chainId"] != CHAIN_IDS[name]:
        return out, ""
    # Two blocks behind the newest, which every server behind a public endpoint has.
    block = int(call("eth_blockNumber", []), 16) - 2
    tag = hex(block)
    code = call("eth_getCode", [address, tag])
    out.update(
        {
            "block": block,
            "blockHash": block_hash(call, tag),
            "codeHash": code_hash(code) if code not in ("0x", "") else None,
            "factoryCodeHash": code_hash(call("eth_getCode", [factory, tag])),
            "singletonCodeHash": code_hash(call("eth_getCode", [SAFE_SINGLETON, tag])),
            "testCalls": [read_recorded_call(call, address, tag, entry) for entry in recorded],
            "plainTransfer": int(call("eth_estimateGas", [{"from": CALLER, "to": PLAIN_TARGET}, tag]), 16),
            "estimates": {},
        }
    )
    overrides = {} if override_code is None else {address: {"code": override_code}}
    state = [overrides] if overrides else []
    for label, signature, count in CALLS:
        tx = {"from": CALLER, "to": address, "data": calldata(signature, count, block)}
        out["estimates"][label] = int(call("eth_estimateGas", [tx, tag, *state]), 16)
    if out["singletonCodeHash"] != SAFE_SINGLETON_CODE_HASH:
        return out, code
    safe_overrides = {**overrides, SAFE: {"code": SAFE_PROXY_CODE, "stateDiff": safe_state()}}
    inner = calldata(CALLS[0][1], CALLS[0][2], block + 1)
    tx = {"from": SAFE_OWNER, "to": SAFE, "data": exec_transaction(address, inner)}
    out["estimates"]["safeTransaction"] = int(call("eth_estimateGas", [tx, tag, safe_overrides]), 16)
    # execTransaction returns a bool. The estimate alone does not show what the call returned.
    out["safeTransactionReturn"] = call("eth_call", [tx, tag, safe_overrides])
    return out, code


def recorded_call_problems(name: str, recorded: list[dict], read: list[dict]) -> list[str]:
    """Where what the network holds for a recorded test call differs from the record."""
    found = []
    for entry, seen in zip(recorded, read):
        where = f"{name}: test call {entry['transaction']}"
        logs = seen["logs"]
        if logs is None:
            found.append(f"{where}: transaction receipt unavailable from the {name} RPC")
        elif len(logs) != 1:
            found.append(f"{where}: its receipt shows {len(logs)} logs from the contract, not one")
        else:
            if [topic.lower() for topic in logs[0]["topics"]] != [topic.lower() for topic in entry["topics"]]:
                found.append(f"{where}: the log's topics are {logs[0]['topics']}, the record says {entry['topics']}")
            if logs[0]["data"].lower() != entry["data"].lower():
                found.append(f"{where}: the log's data is {logs[0]['data']}, the record says {entry['data']}")
        if int(seen["word"], 16) != int(entry["word"], 16):
            found.append(f"{where}: the word at slot {entry['slot']} is {seen['word']}, the record says {entry['word']}")
        if seen["approved"] != entry["approved"]:
            found.append(f"{where}: approved() returns {seen['approved']}, the record says {entry['approved']}")
    return found


def problems(record: dict, net: dict) -> list[str]:
    """What is wrong with one network's readings. An empty list means they pass."""
    name = net["network"]
    if net["chainId"] != CHAIN_IDS[name]:
        return [f"{name}: the endpoint's chain ID is {net['chainId']}, not {CHAIN_IDS[name]}; nothing else was read from it"]
    found = []
    expected = record["codeHash"].lower()
    if name == "Sepolia" and net["codeHash"] != expected:
        found.append(f"Sepolia: code at {record['address']} hashes to {net['codeHash']}, the record says {expected}")
    if name == "mainnet" and net["codeHash"] not in (None, expected):
        found.append(f"mainnet: code at {record['address']} hashes to {net['codeHash']}, not the build's {expected}")
    if net["factoryCodeHash"] != FACTORY_CODE_HASH:
        found.append(f"{name}: the CREATE2 deployer's code hash is {net['factoryCodeHash']}, not the canonical {FACTORY_CODE_HASH}")
    if net["singletonCodeHash"] != SAFE_SINGLETON_CODE_HASH:
        found.append(
            f"{name}: the code at the Safe singleton {SAFE_SINGLETON} hashes to {net['singletonCodeHash']}, "
            f"not Safe v1.4.1's {SAFE_SINGLETON_CODE_HASH}; no Safe transaction was estimated"
        )
    elif one_word(net["safeTransactionReturn"]) != 1:
        found.append(
            f"{name}: the Safe transaction, made as a call, returned {net['safeTransactionReturn']}, not true; "
            "its estimate is not reported"
        )
    return found + recorded_call_problems(name, recorded_calls(record), net["testCalls"])


def table(sepolia: dict, mainnet: dict) -> str:
    def state(net: dict) -> str:
        if net["codeHash"] is None:
            return "no code (not deployed)"
        return "the build's code" if net["codeHash"] == sepolia["codeHash"] else f"other code {net['codeHash']}"

    def singleton(net: dict) -> str:
        return "Safe v1.4.1's code" if net["singletonCodeHash"] == SAFE_SINGLETON_CODE_HASH else f"other code {net['singletonCodeHash']}"

    def returned(net: dict) -> str:
        return "true" if one_word(net["safeTransactionReturn"]) == 1 else net["safeTransactionReturn"]

    lines = [
        "| | Sepolia | Ethereum mainnet |",
        "| --- | --- | --- |",
        f"| Chain ID | {sepolia['chainId']} | {mainnet['chainId']} |",
        f"| Block | {sepolia['block']:,} | {mainnet['block']:,} |",
        f"| Block hash | `{sepolia['blockHash']}` | `{mainnet['blockHash']}` |",
        f"| The address | {state(sepolia)} | {state(mainnet)}; estimates run the build's code by state override |",
    ]
    if sepolia["testCalls"]:
        lines.append(
            f"| The record's test calls | {len(sepolia['testCalls'])} read back as recorded: the log, the stored word and `approved` | none |"
        )
    lines.append(f"| The Safe singleton | {singleton(sepolia)} | {singleton(mainnet)} |")
    lines.append(f"| Plain transfer | {sepolia['plainTransfer']:,} | {mainnet['plainTransfer']:,} |")
    for label, _, _ in CALLS:
        lines.append(f"| `{label}` from a key wallet | {sepolia['estimates'][label]:,} | {mainnet['estimates'][label]:,} |")
    lines.append(
        f"| A 1-of-1 Safe v1.4.1 transaction carrying `approveTransaction` | {sepolia['estimates']['safeTransaction']:,} | {mainnet['estimates']['safeTransaction']:,} |"
    )
    lines.append(f"| The same Safe transaction, made as a call, returns | {returned(sepolia)} | {returned(mainnet)} |")
    return "\n".join(lines) + "\n"


def run(record: dict, sepolia_call: Call, mainnet_call: Call) -> tuple[dict, dict, list[str]]:
    address, factory = record["address"], record["deployment"]["factory"]
    sepolia, code = read_network("Sepolia", sepolia_call, address, factory, None, recorded_calls(record))
    # The override uses the code whose hash was just checked against the record, so a wrong code is
    # never measured as the build's.
    found = problems(record, sepolia)
    if found:
        return sepolia, {}, found
    mainnet, _ = read_network("mainnet", mainnet_call, address, factory, code, [])
    return sepolia, mainnet, problems(record, mainnet)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--sepolia-rpc", default=os.environ.get("SEPOLIA_RPC_URL", SEPOLIA_RPC))
    parser.add_argument("--sepolia-receipts-rpc", default=os.environ.get("SEPOLIA_RECEIPTS_RPC_URL"),
                        help="second endpoint for null Sepolia receipts (dRPC with the default primary, empty disables)")
    parser.add_argument("--mainnet-rpc", default=os.environ.get("MAINNET_RPC_URL", MAINNET_RPC))
    parser.add_argument("--json", type=pathlib.Path, help="also write the readings as JSON")
    args = parser.parse_args(argv)
    record = json.loads(RECORD.read_text(encoding="utf-8"))
    try:
        primary = endpoint(args.sepolia_rpc)
        receipts = args.sepolia_receipts_rpc
        if receipts is None and args.sepolia_rpc == SEPOLIA_RPC:
            receipts = SEPOLIA_RECEIPTS_RPC
        if receipts:
            primary = with_receipt_fallback(primary, endpoint(receipts), record)
        sepolia, mainnet, found = run(record, primary, endpoint(args.mainnet_rpc))
    except EndpointError as error:
        print(f"live_check: an endpoint could not be read: {error}", file=sys.stderr)
        return 2
    if found:
        for line in found:
            print(f"live_check: {line}", file=sys.stderr)
        return 1
    text = table(sepolia, mainnet)
    print(text, end="")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
            summary.write("### The approvals contract on live networks\n\n" + text)
    if args.json:
        args.json.write_text(json.dumps({"sepolia": sepolia, "mainnet": mainnet}, indent=2) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
