"""Write or check test/fixtures/approvals-vectors.json: the exact bytes the 6529 chain reads.

Each case gives the inputs of one approval and every value the chain's handler computes or
checks: the id, the changeId, the caller's code facts, the event's four topics and its data, the
mapping the word is stored under, its storage slot and the stored word. The values are computed
here, in Python, from the design's formulas. test/Vectors.t.sol then makes each approval on the
real contract and checks that the EVM produces exactly these bytes, so two independent
implementations agree on every value in the file.

Usage:
    python tools/make_vectors.py           write the file
    python tools/make_vectors.py --check   exit 1 if the file differs from what this computes
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from snapshots import keccak256  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "test" / "fixtures" / "approvals-vectors.json"
CODE_SNAPSHOT = ROOT / "test" / "snapshots" / "Approvals.code.json"

# The canonical CREATE2 deployer and the one salt for every network (docs/deploying.md).
CREATE2_DEPLOYER = "0x4e59b44847b379578588920ca78fbf26c0b4956c"
SALT_NAME = "6529chain.approvals.v2"

NETWORKS = [
    ("the 6529 chain, launch k = 1", "0xf2da16732d8b1807cf341522824d9942be9c3d21def66ac1ee79610191c7dedf"),
    ("a 6529 devnet", "0x53929f81f84ac199d1155e0cff0ae25cc43ca45d7434abdabf675c583f1c02b5"),
]
KINDS = {1: "TRANSACTION", 2: "VALIDATOR_KEYS", 3: "PROPOSAL"}
FUNCTIONS = {
    1: "approveTransaction(bytes32,bytes32,bytes32)",
    2: "approveValidatorKeys(bytes32,bytes32)",
    3: "approveProposal(bytes32,bytes32)",
}
EVENT = "Approved(address,bytes32,bytes32,uint56)"
V1_EVENT = "Approved(address,bytes32,bytes32)"
# The mapping at slot 0 holds calls made with code, and the one at slot 1 calls made without.
WITH_CODE, WITHOUT_CODE = 0, 1
# The runtime code of Safe v1.4.1's SafeProxy, 171 bytes, as its factory deploys it.
SAFE_PROXY_CODE = (
    "0x608060405273ffffffffffffffffffffffffffffffffffffffff600054167fa619486e000000000000000000000000"
    "0000000000000000000000000000000060003514156050578060005260206000f35b3660008037600080366000845a"
    "f43d6000803e60008114156070573d6000fd5b3d6000f3fea264697066735822122003d1488ee65e08fa41e58e888a"
    "9865554c535f2c77126a82cb4c0f917f31441364736f6c63430007060033"
)


def b(hexstr: str) -> bytes:
    return bytes.fromhex(hexstr[2:] if hexstr.startswith("0x") else hexstr)


def h(data: bytes) -> str:
    return "0x" + data.hex()


def label_address(label: str) -> str:
    """A test address: the last 20 bytes of keccak256 of a label."""
    return "0x" + keccak256(label.encode())[-40:]


def word_of_address(addr: str) -> bytes:
    """An address word: 12 zero bytes, then the address."""
    return bytes(12) + b(addr)


def selector(signature: str) -> str:
    return keccak256(signature.encode())[:10]


def signers_hash(entries):
    """keccak256 over the list in order, each entry uint8 role || uint8 keyType || bytes32 address word."""
    encoded = b"".join(bytes([e["role"], e["keyType"]]) + word_of_address(e["address"]) for e in entries)
    return encoded, keccak256(encoded)


def change_id(kind: int, ident: str) -> str:
    return keccak256(bytes([kind]) + b(ident))


def slot_of(wallet: str, network_id: str, cid: str, mapping_root: int) -> str:
    outer = keccak256(word_of_address(wallet) + mapping_root.to_bytes(32, "big"))
    middle = keccak256(b(network_id) + b(outer))
    return keccak256(b(cid) + b(middle))


def code_facts(code: bytes) -> int:
    """The code's length in bits 24 to 55 and its first three bytes in bits 0 to 23, with zeros
    where the code is shorter. Zero for empty code."""
    return (len(code) << 24) | int.from_bytes(code[:3].ljust(3, bytes(1)), "big")


# Each test wallet with the code it has when it calls: a Safe proxy, a key wallet, a contract of
# one zero byte, and an EIP-7702 account.
WALLETS = [
    ("a test Safe", label_address("approvals vectors: a test Safe"), SAFE_PROXY_CODE),
    ("a key wallet, an address with leading zero bytes", "0x000000000000000000000000000000000000beef", "0x"),
    ("a contract of one zero byte, the address of all ones", "0xffffffffffffffffffffffffffffffffffffffff", "0x00"),
    (
        "a test EIP-7702 account",
        label_address("approvals vectors: a test EIP-7702 account"),
        "0xef0100" + label_address("approvals vectors: a delegation target")[2:],
    ),
]


def signers_hash_cases():
    """Signer lists that pin signersHash: one entry; a co-signer; a contract wallet as entry 0;
    a role-5 entry; the fee-mode-2 sponsor; and pairs that differ only in order or in key type."""
    safe = WALLETS[0][1]
    key_a = label_address("approvals vectors: key wallet A")
    key_b = label_address("approvals vectors: key wallet B")
    key_c = label_address("approvals vectors: key wallet C")
    sponsor = label_address("approvals vectors: sponsor wallet")
    safe_b = label_address("approvals vectors: a second test Safe")
    lo, hi = sorted([key_b, key_c], key=lambda x: int(x, 16))
    e = lambda role, key_type, address: {"role": role, "keyType": key_type, "address": address}
    lists = [
        ("one entry: a key wallet as entry 0", [e(0, 1, key_a)]),
        ("a key wallet as entry 0 and a key wallet co-signing", [e(0, 1, key_a), e(2, 1, key_b)]),
        (
            "a contract wallet as entry 0, a key wallet and a contract wallet co-signing",
            [e(0, 3, safe)] + sorted([e(2, 1, key_b), e(2, 3, safe_b)], key=lambda x: int(x["address"], 16)),
        ),
        ("a key wallet as entry 0 and a MERGE_SOURCE (role 5) key wallet", [e(0, 1, key_a), e(5, 1, key_b)]),
        (
            "fee mode 2: a contract wallet as entry 0, the sponsor second, a contract wallet co-signing",
            [e(0, 3, safe), e(1, 1, sponsor), e(2, 3, safe_b)],
        ),
        ("order A: two co-signers in ascending order", [e(0, 3, safe), e(2, 1, lo), e(2, 1, hi)]),
        (
            "order B: the same co-signers in the other order (the chain refuses it, co-signers must ascend; "
            "its hash shows order counts)",
            [e(0, 3, safe), e(2, 1, hi), e(2, 1, lo)],
        ),
        ("key type A: the co-signer as a key wallet", [e(0, 1, key_a), e(2, 1, safe_b)]),
        ("key type B: the same co-signer as a contract wallet", [e(0, 1, key_a), e(2, 3, safe_b)]),
    ]
    out = []
    for name, entries in lists:
        encoded, sh = signers_hash(entries)
        out.append({"name": name, "entries": entries, "encoded": h(encoded), "signersHash": sh})
    return out


def must_skip(address, good):
    """Logs the contract never emits, which the chain's approvals handler must skip. Each is one
    change to a good case."""
    t = good["topics"]
    d = good["data"]
    other_net = NETWORKS[1][1] if t[2] == NETWORKS[0][1] else NETWORKS[0][1]
    dirty_wallet = "0x01" + t[1][4:]
    cases = [
        ("data is empty", address, t, "0x"),
        ("data of two words", address, t, d + "00" * 32),
        ("code facts with a bit set above bit 55", address, t, "0x" + "00" * 24 + "01" + d[-14:]),
        ("code facts with a length of zero and a non-zero prefix", address, t, "0x" + "00" * 29 + "608060"),
        ("code facts with a length of one and a non-zero second prefix byte", address, t, "0x" + "00" * 28 + "01608000"),
        ("code facts with a length of one and a non-zero third prefix byte", address, t, "0x" + "00" * 28 + "01600060"),
        ("code facts with a length of two and a non-zero third prefix byte", address, t, "0x" + "00" * 28 + "02608060"),
        ("three topics", address, t[:3], d),
        ("five topics", address, t + [t[3]], d),
        ("the first version's event, with three topics after its own first topic and no data",
         address, [keccak256(V1_EVENT.encode())] + t[1:], "0x"),
        ("another event's first topic", address, [keccak256(b"Approved(address,bytes32)")] + t[1:], d),
        ("another network's id", address, [t[0], t[1], other_net, t[3]], d),
        ("a wallet word with a non-zero high byte", address, [t[0], dirty_wallet, t[2], t[3]], d),
        ("the zero wallet", address, [t[0], "0x" + "00" * 32, t[2], t[3]], d),
        ("a zero changeId", address, [t[0], t[1], t[2], "0x" + "00" * 32], d),
        ("emitted by another contract", "0x" + keccak256(b"approvals vectors: another contract")[-40:], t, d),
    ]
    return [{"why": why, "emitter": e, "topics": topics, "data": data} for why, e, topics, data in cases]


def code_facts_examples():
    """Code facts for each shape of caller, for a reader that sorts callers by them."""
    target = label_address("approvals vectors: a delegation target")[2:]
    shapes = [
        ("no code: a key wallet, or a contract inside its constructor", "0x"),
        ("an EIP-7702 account: 23 bytes that begin 0xef0100", "0xef0100" + target),
        ("a Safe v1.4.1 proxy", SAFE_PROXY_CODE),
        ("code of one byte", "0xfe"),
        ("code of two bytes", "0x6080"),
        ("code of three bytes that begin as a delegation does but is not 23 bytes long", "0xef0100"),
        ("code of 24 bytes that begins as a delegation does", "0xef0100" + target + "00"),
        ("code of 23 bytes that does not begin as a delegation does", "0xef0101" + target),
    ]
    out = []
    for name, code in shapes:
        facts = code_facts(b(code))
        out.append({
            "name": name,
            "code": code,
            "codeLength": len(b(code)),
            "firstThreeBytes": h(facts.to_bytes(7, "big")[-3:]),
            "callerCodeFacts": facts,
            "data": h(facts.to_bytes(32, "big")),
            "mappingRoot": WITHOUT_CODE if facts == 0 else WITH_CODE,
        })
    return out


def emitter():
    """The approvals contract's address under the one salt, and its code hash."""
    code = json.loads(CODE_SNAPSHOT.read_text(encoding="utf-8"))
    salt = keccak256(SALT_NAME.encode())
    address = "0x" + keccak256(bytes([0xFF]) + b(CREATE2_DEPLOYER) + b(salt) + b(code["initCodeHash"]))[-40:]
    return address, salt, code["initCodeHash"]


def build():
    lists = signers_hash_cases()
    address, salt, init_code_hash = emitter()
    tx_ids = [
        keccak256(b"approvals vectors: txId 1"),
        keccak256(b"approvals vectors: txId 2"),
        "0x0000000000000000000000000000000000000000000000000000000000000001",
        "0xffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff",
    ]
    digests = [
        keccak256(b"approvals vectors: digest 1"),
        "0xffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff",
        "0x00000000000000000000000000000000000000000000000000000000000000ff",
        keccak256(b"approvals vectors: digest 4"),
    ]
    blocks = [1, 21_000_000, 4_294_967_296, 18_446_744_073_709_551_615]

    cases = []
    for kind in (1, 2, 3):
        for i in range(4):
            net_name, net = NETWORKS[i % 2]
            wallet_name, wallet, code = WALLETS[(i + kind) % len(WALLETS)]
            facts = code_facts(b(code))
            mapping_root = WITHOUT_CODE if facts == 0 else WITH_CODE
            block = blocks[(i + kind) % len(blocks)]
            if kind == 1:
                signers = lists[(2, 4, 0, 3)[i]]
                tx_id = tx_ids[i]
                inputs = {
                    "networkId": net, "wallet": wallet, "txId": tx_id,
                    "signersHash": signers["signersHash"], "signerList": signers["name"],
                }
                ident = keccak256(b(tx_id) + b(signers["signersHash"]))
                args = b(net) + b(tx_id) + b(signers["signersHash"])
            else:
                digest = digests[i]
                inputs = {"networkId": net, "wallet": wallet, "digest": digest}
                ident = digest
                args = b(net) + b(digest)
            cid = change_id(kind, ident)
            cases.append({
                "name": f"kind {kind} {KINDS[kind]}, {wallet_name}, {net_name}, block {block}",
                "kind": kind,
                "function": FUNCTIONS[kind],
                "calldata": h(b(selector(FUNCTIONS[kind])) + args),
                "inputs": inputs,
                "id": ident,
                "changeId": cid,
                "negatives": {str(k): change_id(k, ident) for k in (1, 2, 3) if k != kind},
                "emitter": address,
                "callerCode": code,
                "callerCodeFacts": facts,
                "topics": [keccak256(EVENT.encode()), h(word_of_address(wallet)), net, cid],
                "data": h(facts.to_bytes(32, "big")),
                "blockNumber": block,
                "logIndexInReceipt": 0,
                "mappingRoot": mapping_root,
                "slot": slot_of(wallet, net, cid, mapping_root),
                "word": h((block | (facts << 64)).to_bytes(32, "big")),
                "emptySlot": slot_of(wallet, net, cid, 1 - mapping_root),
            })

    return {
        "description": (
            "The bytes the 6529 chain checks for an approval: the event's topics and data for the approvals "
            "handler, and the storage slot and word for the route that proves the stored word. Computed by "
            "tools/make_vectors.py from the design's formulas, and checked against the contract by "
            "test/Vectors.t.sol. Every address, code and id is test data."
        ),
        "formulas": {
            "addressWord": "12 zero bytes, then the 20-byte address",
            "signersHash": "keccak256(for each signature-list entry in order: uint8 role || uint8 keyType || bytes32 address word)",
            "id": "kind 1: keccak256(bytes32 txId || bytes32 signersHash); kinds 2 and 3: the digest",
            "negatives": "the changeIds of the same id under the other two kinds, which must not count for this case",
            "changeId": "keccak256(uint8 kind || bytes32 id), 33 bytes",
            "callerCodeFacts": (
                "(length of the caller's code << 24) | its first three bytes, with zeros where the code is "
                "shorter, read during the call; zero when the caller has no code"
            ),
            "topics": "keccak256('Approved(address,bytes32,bytes32,uint56)'), the wallet's address word, networkId, changeId",
            "data": "callerCodeFacts as one big-endian 32-byte word",
            "mappingRoot": "0 when callerCodeFacts is not zero (a call made with code), 1 when it is zero (a call made without)",
            "slot": "keccak256(changeId || keccak256(networkId || keccak256(addressWord(wallet) || bytes32(mappingRoot))))",
            "word": "(callerCodeFacts << 64) | the approval's Ethereum block number, as a big-endian uint256; not zero for a block number from 1 to 2^64 - 1",
            "emptySlot": "the same key under the other mapping, which this call leaves untouched",
        },
        "event": {"signature": EVENT, "topic0": keccak256(EVENT.encode())},
        "selectors": {sig: selector(sig) for sig in FUNCTIONS.values()},
        "networks": [{"name": n, "networkId": v} for n, v in NETWORKS],
        "emitter": {
            "address": address,
            "how": f"CREATE2 through {CREATE2_DEPLOYER} with salt keccak256('{SALT_NAME}')",
            "salt": salt,
            "initCodeHash": init_code_hash,
        },
        "logIndexes": (
            "logIndexInReceipt is the log's place in its own receipt, which eth_log's logPos takes; each case "
            "is a lone approval in its own transaction, so it is 0. logIndexInBlock depends on the block's "
            "other transactions; test/fixtures/approvals-placement.json gives both indexes from real blocks."
        ),
        "signersHashCases": lists,
        "codeFactsExamples": code_facts_examples(),
        "handlerMustSkip": must_skip(address, next(c for c in cases if c["inputs"]["wallet"] == WALLETS[0][1])),
        "caseCount": len(cases),
        "cases": cases,
    }


def main() -> int:
    text = json.dumps(build(), indent=2) + "\n"
    if "--check" in sys.argv[1:]:
        if not OUT.exists() or OUT.read_text(encoding="utf-8") != text:
            print(f"{OUT.relative_to(ROOT)} differs from what tools/make_vectors.py computes", file=sys.stderr)
            return 1
        return 0
    OUT.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
