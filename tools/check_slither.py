#!/usr/bin/env python3
"""Runs Slither and fails on any finding in src/ that docs/security/slither-triage.md does not list.

Usage (Python 3.10 or later, Slither from requirements-tools.in, Foundry on the PATH):

    python tools/check_slither.py

Every finding counts, whatever its impact. Only findings with an element in a source file under
src/ count; the check reads each element's repository-relative path, so the checkout's own
location cannot hide or add findings.

The triage rows are the table in docs/security/slither-triage.md. A row matches findings by
detector, impact, the function or variable the finding names, and the expression it flags (`-`
when it flags none). Its Sites column is the number of findings with that key. The check fails
when a finding has no row, when more or fewer findings share a row's key than its Sites column
says, and when a row matches no finding, so the table stays exact. Exits 0 when the findings and
the table agree, 1 when they do not, and 2 when Slither cannot run or its output cannot be read.

Slither runs `forge clean` and rebuilds src/ before it reads the build, so run the other Forge
steps after this one, or in another checkout.
"""

from __future__ import annotations

import collections
import json
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
TRIAGE = ROOT / "docs/security/slither-triage.md"

Key = tuple[str, str, str, str]  # (detector, impact, where, expression)


def _norm(code: str) -> str:
    return " ".join(code.replace("\\|", "|").split())


ROW = re.compile(
    r"^\|\s*([a-z0-9-]+)\s*\|\s*(High|Medium|Low|Informational|Optimization)\s*\|\s*`([A-Za-z0-9_]+)`\s*\|"
    r"\s*(?:`(.*)`|-)\s*\|\s*(\d+)\s*\|(.*)\|\s*$"
)


def triage_rows(text: str) -> dict[Key, int]:
    """Sites by (detector, impact, where, expression), from the triage table."""
    rows: dict[Key, int] = {}
    for line in text.splitlines():
        m = ROW.match(line.strip())
        if m:
            key = (m.group(1), m.group(2), m.group(3), _norm(m.group(4) or ""))
            rows[key] = rows.get(key, 0) + int(m.group(5))
    return rows


def in_src(result: dict) -> bool:
    """Whether any element of a finding is in a source file under src/."""
    for element in result.get("elements", []):
        path = element.get("source_mapping", {}).get("filename_relative", "").replace("\\", "/")
        if path.startswith("src/"):
            return True
    return False


def findings(report: dict) -> collections.Counter:
    """How many findings in src/ flag each (detector, impact, where, expression). A finding that
    flags several expressions counts once for each; one that flags none counts once, with an empty
    expression."""
    out: collections.Counter = collections.Counter()
    for r in report.get("results", {}).get("detectors", []):
        if not in_src(r):
            continue
        elements = r.get("elements", [])
        functions = [e["name"] for e in elements if e.get("type") == "function"]
        where = functions[0] if functions else elements[0]["name"] if elements else ""
        nodes = [_norm(e["name"]) for e in elements if e.get("type") == "node"] or [""]
        for node in nodes:
            out[(r["check"], r["impact"], where, node)] += 1
    return out


def problems(found: collections.Counter, rows: dict[Key, int]) -> list[str]:
    out = []
    for key in sorted(set(found) | set(rows)):
        detector, impact, where, expression = key
        n, listed = found.get(key, 0), rows.get(key, 0)
        shown = f"`{expression}`" if expression else "-"
        if listed == 0:
            out.append(f"no triage row: {impact} {detector} in {where}: {shown} ({n} sites)")
        elif n == 0:
            out.append(f"stale triage row, Slither no longer reports it: {impact} {detector} in {where}: {shown}")
        elif n != listed:
            out.append(f"{impact} {detector} in {where}: {shown} has {n} sites, the row lists {listed}")
    return out


def main() -> int:
    proc = subprocess.run(
        ["slither", ".", "--json", "-"], cwd=ROOT, capture_output=True, text=True, stdin=subprocess.DEVNULL
    )
    try:
        report = json.loads(proc.stdout)
    except json.JSONDecodeError:
        print("check_slither: Slither produced no JSON report", file=sys.stderr)
        print(proc.stderr[-4000:], file=sys.stderr)
        return 2
    if not report.get("success", False):
        print(f"check_slither: Slither failed: {report.get('error')}", file=sys.stderr)
        return 2
    found = findings(report)
    rows = triage_rows(TRIAGE.read_text(encoding="utf-8"))
    for (detector, impact, where, expression), n in sorted(found.items()):
        print(f"{impact:<13} {detector:<22} {where:<16} {n} x {expression[:80] or '-'}")
    wrong = problems(found, rows)
    if wrong:
        print(f"\n{TRIAGE.relative_to(ROOT).as_posix()} and Slither disagree:")
        for p in wrong:
            print(f"  {p}")
        print("Fix the finding, or add or correct its row with the reason it is not a defect.")
        return 1
    print(f"\n{sum(found.values())} findings, each with its row in {TRIAGE.relative_to(ROOT).as_posix()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
