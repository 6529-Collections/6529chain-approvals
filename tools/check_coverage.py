"""Fail unless the tests cover every line, statement, branch and function of src/.

Runs `forge coverage` with the lite profile over src/, leaving out test/, script/ and lib/, whose
code a test may deploy (such as a Safe), writes lcov.info and the summary, and
checks that the summary's Total row is 100% in all four columns. Every line, branch or function
of src/ that lcov reports as not taken is printed with its file, line number and source text, so
a failure names the place to test.

Coverage builds without the optimizer, so it leaves out the tests whose figures depend on it:
SnapshotsTest and DeployTest, which compare the build with the reviewed, optimized code; the gas
tests (`test_gas_`), whose bounds are for optimized code; and the Safe tests that measure the
lowest `safeTxGas` an approval needs, or that send a Safe transaction the least gas that lets it
return; and the vectors' `test_emitter`, whose CREATE2 address follows the optimized init code.
None of them adds coverage that other tests lack.

Usage, from the repository root or anywhere else:
    python tools/check_coverage.py                  run forge coverage and check it
    python tools/check_coverage.py LCOV SUMMARY     check a saved lcov.info and summary
"""

from __future__ import annotations

import os
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent

COMMAND = [
    "forge",
    "coverage",
    "--report",
    "lcov",
    "--report",
    "summary",
    "--no-match-coverage",
    "(test|script|lib)/",
    "--no-match-contract",
    "^(SnapshotsTest|DeployTest)$",
    "--no-match-test",
    "^(test_gas_|test_lowestSafeTxGas_|test_lowSafeTxGas_noRefund_warmTarget|test_emitter|test_opcodeAllowlistWithExactCounts)",
]

COLUMNS = ("lines", "statements", "branches", "functions")

# | Total | 100.00% (27/27) | 100.00% (37/37) | 100.00% (7/7) | 100.00% (6/6) |
TOTAL = re.compile(r"^\|\s*Total\s*\|(?P<cells>.*)\|\s*$", re.MULTILINE)
CELL = re.compile(r"\((\d+)/(\d+)\)")


def parse_total(report: str) -> dict[str, tuple[int, int]]:
    """The (covered, total) pairs of the Total row, by column."""
    match = TOTAL.search(report)
    if not match:
        raise ValueError("no Total row in the coverage summary")
    pairs = [(int(a), int(b)) for a, b in CELL.findall(match.group("cells"))]
    if len(pairs) != len(COLUMNS):
        raise ValueError(f"expected {len(COLUMNS)} cells in the Total row, found {len(pairs)}")
    return dict(zip(COLUMNS, pairs))


def misses(lcov: str, root: pathlib.Path = ROOT) -> list[str]:
    """Each line, branch and function in src/ that lcov reports as not taken."""
    out = []
    path = None
    source: list[str] = []
    lines_of: dict[str, int] = {}
    for line in lcov.splitlines():
        if line.startswith("SF:"):
            path = line[3:].replace("\\", "/")
            in_src = path.startswith("src/")
            source = (root / path).read_text(encoding="utf-8").splitlines() if in_src else []
            lines_of = {}
        elif not path or not path.startswith("src/"):
            continue
        elif line.startswith("DA:"):
            number, hits = line[3:].split(",")[:2]
            if hits == "0":
                out.append(f"line {path}:{number}: `{source[int(number) - 1].strip()}`")
        elif line.startswith("BRDA:"):
            number, _, _, hits = line[5:].split(",")
            if hits in ("0", "-"):
                out.append(f"branch {path}:{number}: `{source[int(number) - 1].strip()}`")
        elif line.startswith("FN:"):
            number, name = line[3:].split(",", 1)
            lines_of[name] = int(number)
        elif line.startswith("FNDA:"):
            hits, name = line[5:].split(",", 1)
            if hits == "0":
                out.append(f"function {path}:{lines_of.get(name, 0)}: {name}")
    return out


def problems(found: list[str], total: dict[str, tuple[int, int]]) -> list[str]:
    out = [f"not covered: {m}" for m in found]
    for column in COLUMNS:
        covered, count = total[column]
        if count == 0:
            out.append(f"no {column} in src/: forge coverage measured nothing")
        elif covered != count:
            out.append(f"{column}: {covered} of {count} covered")
    return out


def main(argv: list[str]) -> int:
    if len(argv) > 2:
        lcov = pathlib.Path(argv[1]).read_text(encoding="utf-8")
        report = pathlib.Path(argv[2]).read_text(encoding="utf-8")
    else:
        env = {**os.environ, "FOUNDRY_PROFILE": "lite"}
        result = subprocess.run(COMMAND, capture_output=True, text=True, env=env, cwd=ROOT)
        report = result.stdout
        if result.returncode != 0:
            print(result.stdout[-4000:] + result.stderr[-4000:])
            print("check_coverage: forge coverage failed; the output above says which test")
            return 1
        lcov = (ROOT / "lcov.info").read_text(encoding="utf-8")
    total = parse_total(report)
    found = problems(misses(lcov), total)
    print("src/ coverage: " + ", ".join(f"{c} {total[c][0]}/{total[c][1]}" for c in COLUMNS))
    for p in found:
        print(p)
    if found:
        print("check_coverage: add a test that reaches each place above")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
