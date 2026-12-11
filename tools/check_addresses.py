"""Check the contract address, init code hash and code hash that the documents give.

The values come from the build, out/Approvals.sol/Approvals.json, and from the salt name that
docs/deploying.md documents (`SALT=$(cast keccak "NAME")`). The documents are DOCUMENTS below, or
the files named on the command line. The check fails when:

- a document lacks a value it must give (REQUIRED below);
- a document gives a 20-byte address or a 32-byte value the check does not know: neither one of
  this build's values, nor the CREATE2 deployer, nor a value it computes (the `Approved` topic, the
  tester files' changeIds), nor one in a deployment record under deployments/;
- an address is written in mixed case that is not its EIP-55 checksum.

So a copy of an old address or hash left in a document fails, wherever it sits. Example values
whose 32 or 20 bytes are all one byte but at most one are skipped, and so is hex longer than 32
bytes, such as calldata.

Standard library only. Run it after `forge build`:
    python tools/check_addresses.py             check DOCUMENTS
    python tools/check_addresses.py FILE...     check these files
"""

from __future__ import annotations

import json
import pathlib
import re
import sys

# Import the sibling tools without leaving a __pycache__ in tools/.
sys.dont_write_bytecode = True
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import make_tx_builder  # noqa: E402
from snapshots import keccak256  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
ARTIFACT = ROOT / "out" / "Approvals.sol" / "Approvals.json"
SCRIPT = ROOT / "script" / "Deploy.s.sol"
RECORDS = ROOT / "deployments"
DEPLOYING = "docs/deploying.md"
DOCUMENTS = ["docs/deploying.md", "docs/deployments.md", "TESTING.md", "README.md", "deployments/README.md"]
# The values each document must give. The others may give none.
REQUIRED = {
    "docs/deploying.md": ("address", "initCodeHash", "codeHash", "salt", "deployDataHash"),
    "docs/deployments.md": ("address", "initCodeHash", "codeHash", "salt"),
    "TESTING.md": ("address",),
}
CREATE2_DEPLOYER = make_tx_builder.CREATE2_DEPLOYER
EVENT = "Approved(address,bytes32,bytes32,uint56)"
# Version 1's event, which the documents name so that a reader can skip it.
V1_EVENT = "Approved(address,bytes32,bytes32)"
# The Safe events docs/deploying.md names for a deployment sent from a Safe.
SAFE_EVENTS = ("ExecutionSuccess(bytes32,uint256)", "ExecutionFailure(bytes32,uint256)")

ADDRESS = re.compile(r"(?<![0-9a-fA-Fx])0x[0-9a-fA-F]{40}(?![0-9a-fA-F])")
WORD = re.compile(r"(?<![0-9a-fA-Fx])0x[0-9a-fA-F]{64}(?![0-9a-fA-F])")
SALT_LINE = re.compile(r'SALT=\$\(cast keccak "([^"]+)"\)')
SALT_NAMES = re.compile(r"6529chain\.approvals(?:\.[a-z0-9]+)+")


def checksum(address: str) -> str:
    return make_tx_builder.checksum_address(address)


def build_values(init: bytes, runtime: bytes, immutables: list[int], salt_name: str) -> dict[str, str]:
    """The values a deployment of this build with `salt_name` has. `runtime` is the build's
    runtime with zeros at the immutable's places, which hold the contract's own address once
    deployed."""
    salt = keccak256(salt_name.encode("utf-8"))
    init_code_hash = keccak256(init)
    deployer = bytes.fromhex(CREATE2_DEPLOYER[2:])
    address = checksum(keccak256(b"\xff" + deployer + bytes.fromhex(salt[2:]) + bytes.fromhex(init_code_hash[2:]))[-40:])
    code = bytearray(runtime)
    for start in immutables:
        code[start:start + 32] = bytes(12) + bytes.fromhex(address[2:])
    return {
        "salt": salt,
        "initCodeHash": init_code_hash,
        "address": address,
        "codeHash": keccak256(bytes(code)),
        "deployDataHash": keccak256(bytes.fromhex(salt[2:]) + init),
    }


def read_build() -> tuple[bytes, bytes, list[int]]:
    artifact = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    init = bytes.fromhex(artifact["bytecode"]["object"][2:])
    runtime = bytes.fromhex(artifact["deployedBytecode"]["object"][2:])
    refs = artifact["deployedBytecode"]["immutableReferences"].values()
    starts = [r["start"] for group in refs for r in group if r["length"] == 32]
    if sum(len(group) for group in refs) != len(starts):
        raise ValueError("the build has an immutable that is not 32 bytes; this tool writes only the address")
    return init, runtime, starts


def documented_salt_name(text: str) -> str | None:
    match = SALT_LINE.search(text)
    return match.group(1) if match else None


def is_example(value: str) -> bool:
    """A value made of one byte repeated, with at most one other byte: 0x1111...1112, 0x00...00."""
    data = bytes.fromhex(value[2:])
    most = max(data.count(b) for b in set(data))
    return most >= len(data) - 1


def record_values(texts: list[str]) -> set[str]:
    """Every address and 32-byte value in the deployment records, lower case."""
    found: set[str] = set()
    for text in texts:
        found.update(v.lower() for v in ADDRESS.findall(text))
        found.update(v.lower() for v in WORD.findall(text))
    return found


def problems(name: str, text: str, values: dict[str, str], known: set[str], required: tuple[str, ...]) -> list[str]:
    """What is wrong in one document. `values` are this build's, `known` every other value a
    document may give, lower case."""
    found = []
    allowed = known | {v.lower() for v in values.values()}
    for number, line in enumerate(text.splitlines(), start=1):
        for value in ADDRESS.findall(line) + WORD.findall(line):
            if is_example(value):
                continue
            if value.lower() not in allowed:
                found.append(f"{name}:{number}: {value} is not a value of this build, nor one the check knows")
            elif len(value) == 42 and value != value.lower() and value != checksum(value):
                found.append(f"{name}:{number}: {value} is not in its EIP-55 form, {checksum(value)}")
    lowered = text.lower()
    for key in required:
        if values[key].lower() not in lowered:
            found.append(f"{name}: does not give this build's {key}, {values[key]}")
    return found


def main(argv: list[str]) -> int:
    names = argv or DOCUMENTS
    if not ARTIFACT.exists():
        print(f"{ARTIFACT.relative_to(ROOT)} is missing: run `forge build` first", file=sys.stderr)
        return 2
    deploying = (ROOT / DEPLOYING).read_text(encoding="utf-8")
    salt_name = documented_salt_name(deploying)
    if salt_name is None:
        print(f"{DEPLOYING} documents no salt name in a `SALT=$(cast keccak \"NAME\")` line", file=sys.stderr)
        return 1
    if salt_name != make_tx_builder.SALT_NAME:
        print(f"{DEPLOYING} documents the salt name {salt_name!r}; tools/make_tx_builder.py uses "
              f"{make_tx_builder.SALT_NAME!r}. Make them the same.", file=sys.stderr)
        return 1
    init, runtime, immutables = read_build()
    values = build_values(init, runtime, immutables, salt_name)

    texts = {n: (ROOT / n).read_text(encoding="utf-8") for n in names}
    known = {CREATE2_DEPLOYER.lower()} | {keccak256(e.encode("ascii")) for e in (EVENT, V1_EVENT) + SAFE_EVENTS}
    deployer_hash = re.search(r"CREATE2_DEPLOYER_CODEHASH =\s*(0x[0-9a-fA-F]{64})", SCRIPT.read_text(encoding="utf-8"))
    if deployer_hash:
        known.add(deployer_hash.group(1).lower())
    for _, (_, info) in make_tx_builder.batches(values["address"], make_tx_builder.SEPOLIA,
                                                make_tx_builder.NETWORK_ID).items():
        known.add(info["changeId"])
    # Other salt names the documents mention, such as a footnote's, must give their own values.
    for other in sorted({m for t in texts.values() for m in SALT_NAMES.findall(t)} - {salt_name}):
        known.update(v.lower() for v in build_values(init, runtime, immutables, other).values())
    known |= record_values([p.read_text(encoding="utf-8") for p in sorted(RECORDS.glob("*.json"))])

    found = []
    for name, text in texts.items():
        found += problems(name, text, values, known, REQUIRED.get(name, ()))
    for line in found:
        print(line, file=sys.stderr)
    if found:
        print(f"This build with salt name {salt_name!r}: address {values['address']}, init code hash "
              f"{values['initCodeHash']}, code hash {values['codeHash']}. Replace each old copy with "
              f"the current value; a value from a deployment goes in its record under deployments/.",
              file=sys.stderr)
        return 1
    print(f"address {values['address']}, init code hash {values['initCodeHash']}, code hash "
          f"{values['codeHash']}: {len(texts)} files agree")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
