#!/usr/bin/env python3
"""Check that each hash-locked requirements-*.txt is the compile of its requirements-*.in.

For each lock it runs the documented uv pip compile command, with the lock as the preferred
versions, and compares the packages, versions and hashes. Comments, extras markers and the order
of lines are left out, since uv versions write those differently. A changed .in that was not
compiled again fails, and so does a hand edit to a lock: a changed version, a hash no fresh
compile gives, or any line that is not a comment, a pin or its hashes, such as a direct URL, an
environment marker, --extra-index-url or -r, which pip would honour. A package that a lock pins
more than once fails as well, whatever the versions, since only one pin of a name is compared. A
hash that only the fresh compile gives passes, since a release can gain wheels on the index after
it was locked. The compile is seeded with the lock's versions only, never its hashes, since uv
keeps a seed's hashes. A lock without its .in fails too.

Usage: python tools/check_locks.py [NAME ...]   (default: every requirements-*.in or .txt at the root)

uv must be on PATH; CI installs the version in requirements-uv.txt. Exits 1 on a mismatch.
"""

from __future__ import annotations

import pathlib
import re
import subprocess
import sys
import tempfile
from typing import Callable

ROOT = pathlib.Path(__file__).resolve().parent.parent
PIN = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)(?:\[[A-Za-z0-9,._-]*\])?==([A-Za-z0-9.!+_-]+)\s*(?P<rest>.*)$")
HASH = re.compile(r"--hash=(sha256:[0-9a-f]{64})")
HASHES_ONLY = re.compile(r"^(--hash=sha256:[0-9a-f]{64}\s*)*\\?$")

Pins = dict[str, tuple[str, frozenset[str]]]


def pins(text: str) -> tuple[Pins, list[str]]:
    """name -> (version, hashes) for every pinned package, and what a lock must not hold: each
    line that is not a comment, a pin or its hashes, and each further pin of a package already
    pinned. The first pin of a package is the one kept, and a further pin's hashes are not added
    to it."""
    out: Pins = {}
    faults: list[str] = []
    name = None
    repeated = False
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        match = PIN.match(stripped)
        if match and HASHES_ONLY.match(match.group("rest")):
            name = re.sub(r"[-_.]+", "-", match.group(1)).lower()
            repeated = name in out
            if repeated:
                faults.append(f"{name} is pinned more than once: first at {out[name][0]}, again at {match.group(2)}")
            else:
                out[name] = (match.group(2), frozenset(HASH.findall(match.group("rest"))))
        elif name and stripped.startswith("--hash=") and HASHES_ONLY.match(stripped):
            if not repeated:
                version, hashes = out[name]
                out[name] = (version, hashes | set(HASH.findall(stripped)))
        else:
            faults.append(f"a line that is not a comment, a pin or its hashes: {stripped}")
            name = None
    return out, faults


def differences(locked: Pins, compiled: Pins) -> list[str]:
    found = []
    for name in sorted(set(locked) | set(compiled)):
        if name not in compiled:
            found.append(f"{name} is locked but the input no longer needs it")
        elif name not in locked:
            found.append(f"{name}=={compiled[name][0]} is needed but not locked")
        elif locked[name][0] != compiled[name][0]:
            found.append(f"{name} is locked at {locked[name][0]}, the input compiles to {compiled[name][0]}")
        elif not locked[name][1] <= compiled[name][1]:
            found.append(f"{name}=={locked[name][0]} has a hash that a fresh compile does not give")
        elif not locked[name][1]:
            found.append(f"{name}=={locked[name][0]} has no hash")
    return found


def seed(text: str) -> str:
    """The lock's pins as name==version lines, without hashes, for uv to prefer. uv keeps the
    hashes of a seed it is given, so a seed with hashes would carry a hand-added one into the
    fresh compile."""
    locked, _ = pins(text)
    return "".join(f"{name}=={version}\n" for name, (version, _) in sorted(locked.items()))


def compile_lock(name: str, workdir: pathlib.Path) -> str:
    lock = ROOT / f"requirements-{name}.txt"
    out = workdir / lock.name
    out.write_text(seed(lock.read_text(encoding="utf-8")), encoding="utf-8")
    subprocess.run(
        ["uv", "pip", "compile", f"requirements-{name}.in", "--python-platform", "x86_64-unknown-linux-gnu",
         "--python-version", "3.12", "--generate-hashes", "--no-header", "--quiet", "-o", str(out)],
        cwd=ROOT, check=True,
    )
    return out.read_text(encoding="utf-8")


def check(name: str, compile_: Callable[[str, pathlib.Path], str], workdir: pathlib.Path) -> tuple[list[str], int]:
    """The problems with one lock, and how many packages it pins."""
    lock = ROOT / f"requirements-{name}.txt"
    if not lock.exists():
        return [f"requirements-{name}.txt is missing; compile requirements-{name}.in"], 0
    if not (ROOT / f"requirements-{name}.in").exists():
        return [f"requirements-{name}.txt has no requirements-{name}.in to be compiled from"], 0
    locked, found = pins(lock.read_text(encoding="utf-8"))
    found += differences(locked, pins(compile_(name, workdir))[0])
    return found, len(locked)


def main(argv: list[str], compile_: Callable[[str, pathlib.Path], str] = compile_lock) -> int:
    names = argv or sorted(
        {p.name[len("requirements-") : -len(".in")] for p in ROOT.glob("requirements-*.in")}
        | {p.name[len("requirements-") : -len(".txt")] for p in ROOT.glob("requirements-*.txt")}
    )
    problems = []
    with tempfile.TemporaryDirectory() as tmp:
        for name in names:
            found, count = check(name, compile_, pathlib.Path(tmp))
            problems += [f"requirements-{name}.txt: {line}" for line in found]
            if not found:
                print(f"requirements-{name}.txt: {count} packages match requirements-{name}.in")
    for line in problems:
        print(line, file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
