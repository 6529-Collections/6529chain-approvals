#!/usr/bin/env python3
"""Runs a mutation campaign over src/ and fails on any surviving mutant without a triage row.

Usage (Python 3.10 or later; needs Slither, from requirements-tools.in, and Forge):

    python tools/check_mutants.py --run            # run the campaign, then check it
    python tools/check_mutants.py --log FILE       # check the log of an earlier campaign
    python tools/check_mutants.py --run --mutators ROR --no-check   # one mutator's share

The campaign is slither-mutate over `Approvals` with `--comprehensive`: every mutant of every
mutator, not only the minor mutants of uncaught severe ones. Each mutant is compiled and run
against the suite below, with fuzz tests at 64 runs and the invariants at 16 runs of 32 calls.
Every mutator runs at once in its own copy of the tree, `--jobs` at a time, because each mutant
recompiles the tests. The parts of the suite that catch a mutant for the wrong reason are left
out: SnapshotsTest and DeployTest, which compare the build with the reviewed code hash; the gas
tests, whose bounds nearly any change moves; and the Safe tests that measure the lowest
`safeTxGas` or send the least gas that lets a Safe transaction return. The symbolic proofs are
left out too; Forge does not run them.

slither-mutate rewrites Solidity expressions. In an assembly block it only comments a line out,
so the masks and shifts of `_callerCodeFacts` get no mutant of their own. The unit and fuzz
tests of the facts, tools/prove_runtime.py and the code snapshot hold them.

A mutant that compiles and passes the suite survives. Each survivor needs a row in
docs/security/mutation-triage.md saying why it is not a gap in the tests, matched by mutator,
original code and mutated code. The row's Sites column says how many survivors it covers, so the
same change surviving at one more place in the code fails the check until someone reviews it.

The check also fails on an incomplete campaign: a mutator whose section is missing, whose build or
run exited with an error, or which did not finish, and a section whose summary counts do not
match the mutants it lists (`--verbose` logs every mutant, caught or not, so each compiled mutant
has an outcome). Each section must also show that `Approvals` was started and finished, what its
own mutator found, and one result per mutant kind, either counts or "Zero ... mutants analyzed";
its footer and every mutant it lists must name its own mutator. A shard with no mutants passes
only on that evidence. Rows that match no survivor are reported as stale. Exits 0 when the
campaign is complete and every survivor is triaged at its count, 1 otherwise.

slither-mutate 0.11.6 restores each file in text mode after a mutant, which writes CRLF line
endings on Windows and shifts the byte offsets of every later mutant. The campaign runs it with
text-mode writes forced to LF, so the result is the same on every platform.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
TRIAGE = ROOT / "docs" / "security" / "mutation-triage.md"
LOG = ROOT / "mutation_campaign.log"
CONTRACTS = "Approvals"
# slither-mutate runs this through a shell, so the patterns are in double quotes, which sh and
# cmd.exe both keep whole.
TEST_CMD = (
    'forge test --no-match-contract "^(SnapshotsTest|DeployTest)$"'
    ' --no-match-test "^(test_gas_|test_lowestSafeTxGas_|test_lowSafeTxGas_noRefund_warmTarget|test_emitter|test_opcodeAllowlistWithExactCounts)"'
    " --fuzz-runs 64 --fail-fast"
)
TEST_ENV = {"FOUNDRY_INVARIANT_RUNS": "16", "FOUNDRY_INVARIANT_DEPTH": "32"}
MUTATORS = ("AOR", "ASOR", "BOR", "CR", "FHR", "LIR", "LOR", "MIA", "MVIE", "MVIV", "MWA", "ROR", "RR", "SBR", "UOR")
# What a copy of the tree needs to build and run the suite. The symbolic proofs are left out,
# since Forge does not run them, and so are the snapshots, which only the tests left out read.
COPY = ("foundry.toml", "lib", "script", "src", "test")
SKIP = ("symbolic", "snapshots")

# A mutant's code can span lines, so a result runs from its `[MUTATOR] Line N:` to its outcome.
RESULT = re.compile(
    r"\[([A-Z]+)\] Line (\d+): '(.*?)' ==> '(.*?)' --> (UNCAUGHT|CAUGHT|COMPILATION FAILURE)[ \t]*$", re.S | re.M
)
SUMMARY = re.compile(r"(Revert|Comment|Tweak) mutants: (\d+) caught of (\d+)")
SECTION = re.compile(r"^=== ([A-Z]+)\n", re.M)
FOOTER = re.compile(r"^=== END ([A-Z]+) exit (-?\d+)$", re.M)
FINISHED = "Finished mutation testing assessment"
# Per-contract evidence that slither-mutate analyzed the contract: it starts and finishes each
# contract, reports what the mutator found there, and ends with one result per mutant kind,
# either counts or an explicit zero.
KINDS = ("Revert", "Comment", "Tweak")
MUTATING = re.compile(r"Mutating contract (\w+)[ 	]*$", re.M)
DONE = re.compile(r"Done mutating (\w+)\.[ 	]*$", re.M)
FOUND = re.compile(r"Mutator ([A-Z]+) found \d+ caught \w+ mutants \(out of \d+ that compile\)")
KIND_RESULT = re.compile(r"(?:(Revert|Comment|Tweak) mutants: \d+ caught of \d+|Zero (Revert|Comment|Tweak) mutants analyzed)")
# Forge prints box-drawing characters; read every child's output as UTF-8 whatever the platform's
# default encoding.
TEXT = {"text": True, "encoding": "utf-8", "errors": "replace"}
ROW = re.compile(r"^\|\s*(\w+)\s*\|\s*`(.*)`\s*\|\s*`(.*)`\s*\|\s*(\d+)\s*\|(.*)\|\s*$")


def _norm(code: str) -> str:
    return " ".join(code.replace("\\|", "|").split())


def parse_log(text: str) -> list[dict]:
    """Every mutant the campaign reported, with its mutator, line, code and outcome."""
    mutants = []
    for m in RESULT.finditer(text):
        mutator, number, original, mutated, outcome = m.groups()
        mutants.append(
            {"mutator": mutator, "line": int(number), "original": original, "mutated": mutated, "outcome": outcome}
        )
    return mutants


def totals(text: str) -> tuple[int, int]:
    """Mutants that compiled and mutants caught, summed over slither-mutate's summary lines."""
    compiled = caught = 0
    for m in SUMMARY.finditer(text):
        caught += int(m.group(2))
        compiled += int(m.group(3))
    return compiled, caught


def parse_triage(text: str) -> dict[tuple[str, str, str], int]:
    """Every triage row's (mutator, original, mutated) key, with the number of sites it covers."""
    rows: dict[tuple[str, str, str], int] = {}
    for line in text.splitlines():
        m = ROW.match(line)
        if m and m.group(1) != "Mutator":
            rows[(m.group(1), _norm(m.group(2)), _norm(m.group(3)))] = int(m.group(4))
    return rows


def sections(text: str) -> dict[str, str]:
    """Each mutator's part of a campaign log, from its `=== MUTATOR` line to the next one."""
    marks = list(SECTION.finditer(text))
    out = {}
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        out[m.group(1)] = text[m.start() : end]
    return out


def completeness(text: str, expected: list[str]) -> list[str]:
    """Problems that make a campaign log incomplete; empty when every expected mutator ran whole."""
    problems = []
    parts = sections(text)
    for mutator in expected:
        part = parts.get(mutator)
        if part is None:
            problems.append(f"{mutator}: no section in the log")
            continue
        footer = FOOTER.search(part)
        if footer is None:
            problems.append(f"{mutator}: no exit status; the run did not end")
        else:
            if footer.group(1) != mutator:
                problems.append(f"{mutator}: the section ends with the footer of {footer.group(1)}")
            if int(footer.group(2)) != 0:
                problems.append(f"{mutator}: exited with status {footer.group(2)}")
        if FINISHED not in part:
            problems.append(f"{mutator}: slither-mutate did not finish")
        problems += _evidence(mutator, part)
        compiled, caught = totals(part)
        listed = [m for m in parse_log(part) if m["outcome"] != "COMPILATION FAILURE"]
        caught_listed = sum(m["outcome"] == "CAUGHT" for m in listed)
        if compiled != len(listed) or caught != caught_listed:
            problems.append(
                f"{mutator}: summary says {compiled} compiled and {caught} caught, "
                f"the log lists {len(listed)} and {caught_listed}"
            )
    return problems


def _evidence(mutator: str, part: str) -> list[str]:
    """Problems with a section's evidence: every contract started, reported by this
    mutator and finished, one result per mutant kind per contract, and no other mutator named.

    A section with no mutants passes only on this evidence, never on the absence of results.
    """
    problems = []
    contracts = CONTRACTS.split(",")
    started = MUTATING.findall(part)
    done = DONE.findall(part)
    for contract in contracts:
        if contract not in started or contract not in done:
            problems.append(f"{mutator}: no complete result for contract {contract}")
    reported = set(FOUND.findall(part))
    if not reported:
        problems.append(f"{mutator}: no line says what the mutator found")
    elif reported != {mutator}:
        others = ", ".join(sorted(reported - {mutator}))
        problems.append(f"{mutator}: the section reports mutator {others}")
    listed = {m["mutator"] for m in parse_log(part)} - {mutator}
    if listed:
        problems.append(f"{mutator}: the section lists mutants of {', '.join(sorted(listed))}")
    counts = {kind: 0 for kind in KINDS}
    for m in KIND_RESULT.finditer(part):
        counts[m.group(1) or m.group(2)] += 1
    for kind in KINDS:
        if counts[kind] != len(contracts):
            problems.append(
                f"{mutator}: {counts[kind]} {kind} results for {len(contracts)} contracts; "
                "each needs its counts or an explicit zero"
            )
    return problems


def key(mutant: dict) -> tuple[str, str, str]:
    """The mutator and the first line the mutant changes, before and after.

    A mutant of a loop or a struct literal spans several lines; its first changed line names
    the change and keeps the triage table readable. A row therefore covers every place in the
    code where the same change is made.
    """
    before = [_norm(line) for line in mutant["original"].splitlines()] or [""]
    after = [_norm(line) for line in mutant["mutated"].splitlines()] or [""]
    for b, a in zip(before, after):
        if b != a:
            return mutant["mutator"], b, a
    return mutant["mutator"], before[0], after[0]


def check(mutants: list[dict], triaged: dict[tuple[str, str, str], int]) -> tuple[list[dict], set, list[str]]:
    """Survivors without a triage row, rows that match no survivor, and rows whose site count
    differs from the survivors they match."""
    survivors = [m for m in mutants if m["outcome"] == "UNCAUGHT"]
    untriaged = [m for m in survivors if key(m) not in triaged]
    found: dict[tuple[str, str, str], int] = {}
    for m in survivors:
        found[key(m)] = found.get(key(m), 0) + 1
    stale = set(triaged) - set(found)
    miscounted = [
        f"[{k[0]}] `{k[1]}` ==> `{k[2]}`: the row covers {triaged[k]} sites, the campaign found {n}"
        for k, n in sorted(found.items())
        if k in triaged and triaged[k] != n
    ]
    return untriaged, stale, miscounted


def _run_mutator(mutator: str, workdir: pathlib.Path) -> str:
    """Runs one mutator in its own copy of the tree and returns its log."""
    tree = workdir / mutator
    for name in COPY:
        source = ROOT / name
        if source.is_dir():
            shutil.copytree(source, tree / name, ignore=lambda d, names: [n for n in names if n in SKIP])
        else:
            tree.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, tree / name)
    # UTF-8 mode, so slither-mutate reads Forge's output on Windows too.
    env = dict(os.environ, PYTHONUTF8="1", **TEST_ENV)
    build = subprocess.run(["forge", "build"], cwd=tree, env=env, capture_output=True, check=False, **TEXT)
    if build.returncode != 0:
        return f"=== {mutator}\nforge build failed:\n{build.stdout}{build.stderr}\n=== END {mutator} exit {build.returncode}\n"
    args = [sys.executable, str(pathlib.Path(__file__).resolve()), "--slither-mutate", "src/"]
    args += ["--contract-names", CONTRACTS, "--comprehensive", "--verbose", "--mutators-to-run", mutator]
    args += ["--timeout", "300", "--test-cmd", TEST_CMD]
    result = subprocess.run(args, cwd=tree, env=env, capture_output=True, check=False, **TEXT)
    return f"=== {mutator}\n{result.stdout}{result.stderr}\n=== END {mutator} exit {result.returncode}\n"


def run_campaign(mutators: list[str], jobs: int, log: pathlib.Path) -> list[str]:
    """Runs the mutators in parallel, writes their logs, in mutator order, to `log`, and returns
    the problems that make the result incomplete."""
    with tempfile.TemporaryDirectory(prefix="mutation-") as tmp:
        with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as pool:
            logs = list(pool.map(lambda m: _run_mutator(m, pathlib.Path(tmp)), mutators))
    text = "".join(logs)
    log.write_text(text, encoding="utf-8")
    return completeness(text, mutators)


def slither_mutate(argv: list[str]) -> int:
    """Runs slither-mutate in this process with text-mode writes forced to LF."""
    import builtins
    import io

    original_open = io.open

    def lf_open(file, mode="r", buffering=-1, encoding=None, errors=None, newline=None, closefd=True, opener=None):
        if "b" not in mode and ("w" in mode or "a" in mode) and newline is None:
            newline = "\n"
        return original_open(file, mode, buffering, encoding, errors, newline, closefd, opener)

    builtins.open = io.open = lf_open
    pathlib.io.open = lf_open  # type: ignore[attr-defined]
    from slither.tools.mutator.__main__ import main as mutate

    sys.argv = ["slither-mutate", *argv]
    return mutate() or 0


def main(argv: list[str]) -> int:
    if argv[:1] == ["--slither-mutate"]:
        return slither_mutate(argv[1:])
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--run", action="store_true", help="run the campaign first")
    ap.add_argument("--log", type=pathlib.Path, default=LOG, help="campaign log to check")
    ap.add_argument("--jobs", type=int, default=len(MUTATORS), help="mutators run at once")
    ap.add_argument("--mutators", default=",".join(MUTATORS), help="comma-separated mutators to run")
    ap.add_argument("--no-check", action="store_true", help="run only; the nightly job checks the joined logs")
    args = ap.parse_args(argv)
    mutators = [m for m in args.mutators.split(",") if m]
    unknown = set(mutators) - set(MUTATORS)
    if unknown:
        ap.error(f"unknown mutators: {', '.join(sorted(unknown))}")
    if args.run:
        problems = run_campaign(mutators, args.jobs, args.log)
        for problem in problems:
            print(f"incomplete campaign: {problem}")
        if problems:
            return 1
    if args.no_check:
        return 0
    text = args.log.read_text(encoding="utf-8")
    problems = completeness(text, mutators)
    for problem in problems:
        print(f"incomplete campaign: {problem}")
    mutants = parse_log(text)
    compiled, caught = totals(text)
    if compiled == 0:
        # One mutator can find nothing to mutate; a whole campaign cannot.
        problems.append("no mutant compiled in the whole campaign")
        print(f"incomplete campaign: no mutant compiled in {args.log}")
    untriaged, stale, miscounted = check(mutants, parse_triage(TRIAGE.read_text(encoding="utf-8")))
    survived = sum(m["outcome"] == "UNCAUGHT" for m in mutants)
    print(f"{compiled} mutants compiled: {caught} caught, {survived} survived")
    for m in untriaged:
        mutator, before, after = key(m)
        print(f"untriaged survivor: [{mutator}] line {m['line']}: `{before}` ==> `{after}`")
    for line in miscounted:
        print(f"triage row count: {line}")
    for mutator, original, mutated in sorted(stale):
        print(f"stale triage row: [{mutator}] `{original}` ==> `{mutated}`")
    return 1 if problems or untriaged or miscounted else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
