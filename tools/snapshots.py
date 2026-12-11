"""Write or check the snapshots of the built contract in test/snapshots/.

The snapshots pin what was reviewed: the ABI, the storage layout and the code. Any change to
src/Approvals.sol, to the compiler settings or to the compiler changes at least one of them, and
then `python tools/snapshots.py --check` and test/Snapshots.t.sol fail until the snapshots are
written again on purpose, so the change shows in the diff.

Usage, after `forge build`:
    python tools/snapshots.py           write the snapshots
    python tools/snapshots.py --check   exit 1 if they differ from the build
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ARTIFACT = ROOT / "out" / "Approvals.sol" / "Approvals.json"
SNAPSHOTS = ROOT / "test" / "snapshots"


def keccak256(data: bytes) -> str:
    """Keccak-256 (Ethereum's, not SHA3-256), without third-party packages."""
    rc = [
        0x0000000000000001, 0x0000000000008082, 0x800000000000808A, 0x8000000080008000,
        0x000000000000808B, 0x0000000080000001, 0x8000000080008081, 0x8000000000008009,
        0x000000000000008A, 0x0000000000000088, 0x0000000080008009, 0x000000008000000A,
        0x000000008000808B, 0x800000000000008B, 0x8000000000008089, 0x8000000000008003,
        0x8000000000008002, 0x8000000000000080, 0x000000000000800A, 0x800000008000000A,
        0x8000000080008081, 0x8000000000008080, 0x0000000080000001, 0x8000000080008008,
    ]
    rot = [[0, 36, 3, 41, 18], [1, 44, 10, 45, 2], [62, 6, 43, 15, 61], [28, 55, 25, 21, 56], [27, 20, 39, 8, 14]]
    mask = (1 << 64) - 1
    rate = 136
    msg = bytearray(data) + b"\x01"
    while len(msg) % rate:
        msg += b"\x00"
    msg[-1] |= 0x80
    s = [[0] * 5 for _ in range(5)]
    for off in range(0, len(msg), rate):
        block = msg[off:off + rate]
        for i in range(rate // 8):
            s[i % 5][i // 5] ^= int.from_bytes(block[8 * i:8 * i + 8], "little")
        for r in range(24):
            c = [s[x][0] ^ s[x][1] ^ s[x][2] ^ s[x][3] ^ s[x][4] for x in range(5)]
            d = [c[(x - 1) % 5] ^ (((c[(x + 1) % 5] << 1) | (c[(x + 1) % 5] >> 63)) & mask) for x in range(5)]
            s = [[s[x][y] ^ d[x] for y in range(5)] for x in range(5)]
            b = [[0] * 5 for _ in range(5)]
            for x in range(5):
                for y in range(5):
                    n = rot[x][y]
                    b[y][(2 * x + 3 * y) % 5] = ((s[x][y] << n) | (s[x][y] >> (64 - n))) & mask if n else s[x][y]
            s = [[b[x][y] ^ ((~b[(x + 1) % 5][y]) & b[(x + 2) % 5][y]) for y in range(5)] for x in range(5)]
            s[0][0] ^= rc[r]
    out = b"".join(s[i % 5][i // 5].to_bytes(8, "little") for i in range(4))
    return "0x" + out.hex()


def build() -> dict:
    artifact = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    runtime = bytearray.fromhex(artifact["deployedBytecode"]["object"][2:])
    init = bytes.fromhex(artifact["bytecode"]["object"][2:])
    refs = [r for refs in artifact["deployedBytecode"]["immutableReferences"].values() for r in refs]
    for r in refs:
        runtime[r["start"]:r["start"] + r["length"]] = bytes(r["length"])
    metadata = json.loads(artifact["rawMetadata"])
    cbor_length = int.from_bytes(runtime[-2:], "big")
    code = {
        "compiler": metadata["compiler"]["version"],
        "evmVersion": metadata["settings"]["evmVersion"],
        "optimizerRuns": metadata["settings"]["optimizer"]["runs"],
        "initCodeHash": keccak256(init),
        "initCodeLength": len(init),
        "runtimeLength": len(runtime),
        "metadataLength": cbor_length + 2,
        "immutableSelf": [{"start": r["start"], "length": r["length"]} for r in refs],
        "runtimeHashWithSelfZeroed": keccak256(bytes(runtime)),
        "note": "The deployed runtime holds the contract's own address at immutableSelf. Write the address "
                "there to get the deployed code hash.",
    }
    abi = sorted(artifact["abi"], key=lambda e: (e["type"], e.get("name", "")))
    storage = [
        {"label": s["label"], "slot": s["slot"], "offset": s["offset"],
         "type": artifact["storageLayout"]["types"][s["type"]]["label"]}
        for s in artifact["storageLayout"]["storage"]
    ]
    selectors = {sig: "0x" + sel for sig, sel in sorted(artifact["methodIdentifiers"].items())}
    return {
        "Approvals.code.json": code,
        "Approvals.abi.json": {"selectors": selectors, "abi": abi},
        "Approvals.storage.json": {"storage": storage},
    }


def main() -> int:
    check = "--check" in sys.argv[1:]
    wanted = build()
    failed = False
    for name, value in wanted.items():
        path = SNAPSHOTS / name
        text = json.dumps(value, indent=2, sort_keys=True) + "\n"
        if check:
            if not path.exists() or path.read_text(encoding="utf-8") != text:
                print(f"{path.relative_to(ROOT)} differs from the build", file=sys.stderr)
                failed = True
        else:
            path.write_text(text, encoding="utf-8", newline="\n")
            print(f"wrote {path.relative_to(ROOT)}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
