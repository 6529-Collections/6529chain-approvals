"""Write test/fixtures/approvals-placement.json from real blocks on a local Anvil node.

The vector file gives the bytes of each approval. This file gives what only a real block shows:
where each Approved log sits, by its index in the block (what the chain's on_event receives) and by
its place in its own receipt (what eth_log's logPos takes); the block's header, raw and as fields;
every receipt of the block, as JSON and in its consensus encoding, checked against the header's
receiptsRoot; and an EIP-1186 proof of each stored word (APPROVAL_PROVE's slot route).

One block holds two transactions:
  0. a key wallet calls approveProposal directly: one log;
  1. a test wallet runs a MultiSend batch of approveTransaction and approveValidatorKeys: two logs,
     at places 0 and 1 of its receipt and 1 and 2 of the block.

Run against a fresh Anvil, after `forge build`:
    anvil --port 8545 --timestamp 1767225600 &
    python tools/make_placement.py --rpc http://localhost:8545
It uses Anvil's unlocked development accounts and its test methods (anvil_setCode,
evm_setAutomine, evm_mine). It never handles a private key.
"""

import argparse
import json
import subprocess
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_vectors import EVENT, change_id, code_facts, slot_of  # noqa: E402
from snapshots import keccak256  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "test" / "fixtures" / "approvals-placement.json"
CREATE2_DEPLOYER = "0x4e59b44847b379578588920ca78fbf26c0b4956c"
SALT = keccak256(b"6529chain.approvals.v2")
NETWORK_ID = "0xf2da16732d8b1807cf341522824d9942be9c3d21def66ac1ee79610191c7dedf"
WALLET = "0x" + keccak256(b"approvals placement: a test wallet")[-40:]
MULTISEND = "0x" + keccak256(b"approvals placement: a test MultiSend")[-40:]
DEPLOY_TIME = 1767225612
BLOCK_TIME = 1767225624


def rlp(item):
    """RLP-encode bytes or a list of items."""
    if isinstance(item, list):
        body = b"".join(rlp(x) for x in item)
        return _rlp_length(len(body), 0xC0) + body
    if len(item) == 1 and item[0] < 0x80:
        return item
    return _rlp_length(len(item), 0x80) + item


def _rlp_length(n, offset):
    if n < 56:
        return bytes([offset + n])
    nb = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return bytes([offset + 55 + len(nb)]) + nb


def qty(hexstr):
    """A JSON-RPC quantity as RLP's minimal big-endian bytes."""
    n = int(hexstr, 16)
    return b"" if n == 0 else n.to_bytes((n.bit_length() + 7) // 8, "big")


def receipt_encoding(receipt):
    """A receipt's consensus encoding: type byte (if not legacy) || rlp([status, gas, bloom, logs])."""
    logs = [[bytes.fromhex(l["address"][2:]), [bytes.fromhex(t[2:]) for t in l["topics"]], bytes.fromhex(l["data"][2:])]
            for l in receipt["logs"]]
    body = rlp([qty(receipt["status"]), qty(receipt["cumulativeGasUsed"]), bytes.fromhex(receipt["logsBloom"][2:]), logs])
    kind = int(receipt["type"], 16)
    return body if kind == 0 else bytes([kind]) + body


def trie_root(pairs):
    """The Merkle-Patricia trie root of (key, value) pairs, as Ethereum computes receiptsRoot."""
    def nibbles(b):
        return [x for byte in b for x in (byte >> 4, byte & 15)]

    def hex_prefix(nib, leaf):
        flag = 2 if leaf else 0
        if len(nib) % 2:
            return bytes([(flag + 1) << 4 | nib[0]]) + bytes(nib[i] << 4 | nib[i + 1] for i in range(1, len(nib), 2))
        return bytes([flag << 4]) + bytes(nib[i] << 4 | nib[i + 1] for i in range(0, len(nib), 2))

    def ref(node):
        enc = rlp(node)
        return node if len(enc) < 32 else bytes.fromhex(keccak256(enc)[2:])

    def build(items, depth):
        if len(items) == 1:
            k, v = items[0]
            return [hex_prefix(k[depth:], True), v]
        common = depth
        while all(len(k) > common for k, _ in items) and len({k[common] for k, _ in items}) == 1:
            common += 1
        if common > depth:
            return [hex_prefix(items[0][0][depth:common], False), ref(build(items, common))]
        branch = [b""] * 17
        for n in range(16):
            sub = [(k, v) for k, v in items if len(k) > depth and k[depth] == n]
            if sub:
                branch[n] = ref(build(sub, depth + 1))
        for k, v in items:
            if len(k) == depth:
                branch[16] = v
        return branch

    items = sorted((nibbles(k), v) for k, v in pairs)
    return keccak256(rlp(build(items, 0)))


class Rpc:
    def __init__(self, url):
        self.url = url
        self.n = 0

    def __call__(self, method, *params):
        self.n += 1
        body = json.dumps({"jsonrpc": "2.0", "id": self.n, "method": method, "params": list(params)}).encode()
        req = urllib.request.Request(self.url, body, {"Content-Type": "application/json"})
        with urllib.request.urlopen(req) as r:
            out = json.loads(r.read())
        if "error" in out:
            raise RuntimeError(f"{method}: {out['error']}")
        return out["result"]


def artifact(path, name):
    return json.loads((ROOT / "out" / path / f"{name}.json").read_text(encoding="utf-8"))


def selector(sig):
    return keccak256(sig.encode())[2:10]


def word(hexstr):
    return hexstr[2:].rjust(64, "0")


def encode_multisend(targets, datas):
    """ABI-encode multiSend(address[],bytes[]) by hand."""
    head = selector("multiSend(address[],bytes[])")
    n = len(targets)
    addr_part = word(hex(n)) + "".join(word(t) for t in targets)
    offsets, tails, pos = [], [], 32 * n
    for d in datas:
        raw = d[2:]
        length = len(raw) // 2
        padded = raw + "0" * ((64 - len(raw) % 64) % 64)
        offsets.append(word(hex(pos)))
        tails.append(word(hex(length)) + padded)
        pos += 32 + len(padded) // 2
    bytes_part = word(hex(n)) + "".join(offsets) + "".join(tails)
    first = 64
    second = first + len(addr_part) // 2
    return "0x" + head + word(hex(first)) + word(hex(second)) + addr_part + bytes_part


def encode_exec_delegate(to, data):
    """ABI-encode execDelegate(address,bytes) by hand."""
    raw = data[2:]
    padded = raw + "0" * ((64 - len(raw) % 64) % 64)
    return "0x" + selector("execDelegate(address,bytes)") + word(to) + word(hex(64)) + word(hex(len(raw) // 2)) + padded


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rpc", default="http://localhost:8545")
    rpc = Rpc(parser.parse_args().rpc)

    accounts = rpc("eth_accounts")
    sender, key_wallet = accounts[0], accounts[1]
    init = artifact("Approvals.sol", "Approvals")["bytecode"]["object"]
    rpc("anvil_setCode", WALLET, artifact("Wallets.sol", "TestWallet")["deployedBytecode"]["object"])
    rpc("anvil_setCode", MULTISEND, artifact("Wallets.sol", "TestMultiSend")["deployedBytecode"]["object"])

    # Deploy through the CREATE2 deployer with the one salt.
    rpc("evm_setNextBlockTimestamp", DEPLOY_TIME)
    tx = rpc("eth_sendTransaction", {"from": sender, "to": CREATE2_DEPLOYER, "data": SALT + init[2:]})
    approvals = "0x" + keccak256(bytes([0xFF]) + bytes.fromhex(CREATE2_DEPLOYER[2:]) + bytes.fromhex(SALT[2:])
                                 + bytes.fromhex(keccak256(bytes.fromhex(init[2:]))[2:]))[-40:]
    assert rpc("eth_getTransactionReceipt", tx)["status"] == "0x1"
    assert rpc("eth_getCode", approvals, "latest") != "0x"

    digest = keccak256(b"approvals placement: digest")
    tx_id = keccak256(b"approvals placement: txId")
    signers_hash = keccak256(b"approvals placement: signersHash")
    call_proposal = "0x" + selector("approveProposal(bytes32,bytes32)") + word(NETWORK_ID) + word(digest)
    call_tx = "0x" + selector("approveTransaction(bytes32,bytes32,bytes32)") + word(NETWORK_ID) + word(tx_id) + word(signers_hash)
    call_keys = "0x" + selector("approveValidatorKeys(bytes32,bytes32)") + word(NETWORK_ID) + word(digest)

    rpc("evm_setAutomine", False)
    rpc("evm_setNextBlockTimestamp", BLOCK_TIME)
    h0 = rpc("eth_sendTransaction", {"from": key_wallet, "to": approvals, "data": call_proposal, "gas": "0x30000"})
    batch = encode_multisend([approvals, approvals], [call_tx, call_keys])
    h1 = rpc("eth_sendTransaction", {"from": sender, "to": WALLET, "data": encode_exec_delegate(MULTISEND, batch), "gas": "0x80000"})
    rpc("evm_mine")
    rpc("evm_setAutomine", True)

    r0, r1 = rpc("eth_getTransactionReceipt", h0), rpc("eth_getTransactionReceipt", h1)
    assert r0["blockNumber"] == r1["blockNumber"], "both transactions must be in one block"
    number = r0["blockNumber"]
    block = rpc("eth_getBlockByNumber", number, False)
    receipts = [rpc("eth_getTransactionReceipt", h) for h in block["transactions"]]
    encodings = [receipt_encoding(r) for r in receipts]
    root = trie_root([(rlp(qty(r["transactionIndex"])), e) for r, e in zip(receipts, encodings)])
    assert root == block["receiptsRoot"], f"receipts encode to {root}, the header has {block['receiptsRoot']}"
    # The header's RLP, from Foundry's cast, checked against the block hash.
    raw_header = subprocess.run(["cast", "block", number, "--raw", "--rpc-url", rpc.url],
                                capture_output=True, text=True, check=True).stdout.strip()
    assert keccak256(bytes.fromhex(raw_header[2:])) == block["hash"], "the raw header hashes to the block hash"

    expected = [
        (key_wallet, change_id(3, digest)),
        (WALLET, change_id(1, keccak256(bytes.fromhex(tx_id[2:] + signers_hash[2:])))),
        (WALLET, change_id(2, digest)),
    ]
    logs, approvals_made = [], []
    for receipt in (r0, r1):
        assert receipt["status"] == "0x1"
        for pos, log in enumerate(receipt["logs"]):
            logs.append({
                "transactionIndex": int(receipt["transactionIndex"], 16),
                "logIndexInBlock": int(log["logIndex"], 16),
                "logIndexInReceipt": pos,
                "emitter": log["address"],
                "topics": log["topics"],
                "data": log["data"],
            })
    assert len(logs) == 3
    for log, (wallet, cid) in zip(logs, expected):
        assert log["emitter"].lower() == approvals
        assert log["topics"] == [keccak256(EVENT.encode()), "0x" + word(wallet).lower(), NETWORK_ID, cid], log
        # What the wallet was when it called: the key wallet has no code, the test wallet has.
        facts = code_facts(bytes.fromhex(rpc("eth_getCode", wallet, number)[2:]))
        assert log["data"] == "0x" + word(hex(facts)), log
        mapping_root = 0 if facts else 1
        slot = slot_of(wallet, NETWORK_ID, cid, mapping_root)
        proof = rpc("eth_getProof", approvals, [slot], number)
        value = proof["storageProof"][0]["value"]
        assert int(value, 16) == int(number, 16) | (facts << 64), "the word is the block number and the facts"
        approvals_made.append({
            "wallet": wallet.lower(),
            "changeId": cid,
            "callerCodeFacts": facts,
            "mappingRoot": mapping_root,
            "slot": slot,
            "word": "0x" + word(value),
            "accountProof": proof["accountProof"],
            "storageHash": proof["storageHash"],
            "codeHash": proof["codeHash"],
            "storageProof": proof["storageProof"][0]["proof"],
        })

    out = {
        "description": (
            "Two transactions in one real block of a local Anvil node: where each Approved log sits, by its "
            "index in the block (on_event's logIndex) and its place in its own receipt (eth_log's logPos), "
            "and an EIP-1186 proof of each stored word at that block. Written by tools/make_placement.py; "
            "every address is test data."
        ),
        "node": rpc("web3_clientVersion"),
        "chainId": int(rpc("eth_chainId"), 16),
        "networkId": NETWORK_ID,
        "approvals": approvals,
        "block": {k: block[k] for k in ("number", "hash", "parentHash", "stateRoot", "receiptsRoot", "timestamp")},
        "rawHeader": raw_header,
        "receipts": [
            {
                "transactionIndex": int(r["transactionIndex"], 16),
                "type": r["type"],
                "status": r["status"],
                "cumulativeGasUsed": r["cumulativeGasUsed"],
                "logsBloom": r["logsBloom"],
                "logs": [{"address": l["address"], "topics": l["topics"], "data": l["data"]} for l in r["logs"]],
                "encoding": "0x" + e.hex(),
            }
            for r, e in zip(receipts, encodings)
        ],
        "transactions": [
            {"index": int(r0["transactionIndex"], 16), "what": "a key wallet calls approveProposal directly"},
            {"index": int(r1["transactionIndex"], 16),
             "what": "a test wallet delegatecalls a MultiSend that calls approveTransaction, then approveValidatorKeys"},
        ],
        "logs": logs,
        "storage": approvals_made,
    }
    OUT.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {OUT.relative_to(ROOT)}: block {int(number, 16)}, logs at block indexes "
          f"{[l['logIndexInBlock'] for l in logs]} and receipt places {[l['logIndexInReceipt'] for l in logs]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
