"""Unit tests for the checkers in tools/: each one passes on good input and reports the fault it
exists to find. Standard library only; neither Forge nor Slither runs.

    python -m unittest tools.test_tools
"""

from __future__ import annotations

import collections
import contextlib
import io
import itertools
import json
import os
import pathlib
import random
import signal
import subprocess
import sys
import tempfile
import time
import tracemalloc
import types
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import check_addresses  # noqa: E402
import check_coverage  # noqa: E402
import check_locks  # noqa: E402
import check_mutants  # noqa: E402
import check_slither  # noqa: E402
import prove_runtime  # noqa: E402
import live_check  # noqa: E402

SOURCE = """contract C {
    function f(uint256 x) external {
        if (x == 0) revert();
        y = x;
    }
}
"""

LCOV = """TN:
SF:src/C.sol
DA:2,{line2}
FN:2,C.f
FNDA:{fn},C.f
DA:3,{line3}
BRDA:3,0,0,{branch}
DA:4,{line4}
end_of_record
TN:
SF:test/T.sol
DA:1,0
end_of_record
"""

FULL = "| Total | 100.00% (3/3) | 100.00% (4/4) | 100.00% (1/1) | 100.00% (1/1) |"


class CoverageTest(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.dir.name)
        (self.root / "src").mkdir()
        (self.root / "src" / "C.sol").write_text(SOURCE, encoding="utf-8")

    def tearDown(self) -> None:
        self.dir.cleanup()

    def _misses(self, **hits: str) -> list[str]:
        values = {"line2": "5", "line3": "5", "line4": "4", "fn": "5", "branch": "1", **hits}
        return check_coverage.misses(LCOV.format(**values), self.root)

    def test_full_coverage_passes(self) -> None:
        total = check_coverage.parse_total(FULL)
        self.assertEqual(total["branches"], (1, 1))
        self.assertEqual(check_coverage.problems(self._misses(), total), [])

    def test_lines_outside_src_are_ignored(self) -> None:
        self.assertEqual(self._misses(), [])

    def test_a_missed_line_branch_and_function_are_named(self) -> None:
        found = self._misses(line4="0", branch="-", fn="0")
        self.assertIn("line src/C.sol:4: `y = x;`", found)
        self.assertIn("branch src/C.sol:3: `if (x == 0) revert();`", found)
        self.assertIn("function src/C.sol:2: C.f", found)

    def test_a_total_below_100_fails(self) -> None:
        total = check_coverage.parse_total(FULL.replace("(4/4)", "(3/4)"))
        self.assertEqual(check_coverage.problems([], total), ["statements: 3 of 4 covered"])

    def test_an_empty_report_fails(self) -> None:
        total = check_coverage.parse_total(FULL.replace("(1/1) |", "(0/0) |"))
        self.assertTrue(any("measured nothing" in p for p in check_coverage.problems([], total)))

    def test_a_summary_without_a_total_row_is_an_error(self) -> None:
        with self.assertRaises(ValueError):
            check_coverage.parse_total("no table here")


def _finding(check: str, impact: str, elements: list[dict]) -> dict:
    return {"check": check, "impact": impact, "elements": elements}


def _element(kind: str, name: str, path: str = "src/C.sol") -> dict:
    return {"type": kind, "name": name, "source_mapping": {"filename_relative": path}}


TABLE = """| Detector | Impact | Where | Expression | Sites | Reason |
| --- | --- | --- | --- | ---: | --- |
| assembly | Informational | `f` | - | 1 | A reason. |
| incorrect-equality | Medium | `g` | `x == 0` | 2 | Another reason. |
"""


class SlitherTest(unittest.TestCase):
    def setUp(self) -> None:
        self.rows = check_slither.triage_rows(TABLE)
        self.report = {
            "results": {
                "detectors": [
                    _finding("assembly", "Informational", [_element("function", "f"), _element("node", "")]),
                    _finding("incorrect-equality", "Medium", [_element("function", "g"), _element("node", "x == 0")]),
                    _finding("incorrect-equality", "Medium", [_element("function", "g"), _element("node", "x  ==  0")]),
                    _finding("pragma", "Informational", [_element("pragma", "0.8", "lib/x/Y.sol")]),
                ]
            }
        }

    def test_rows_are_read_with_their_sites(self) -> None:
        self.assertEqual(
            self.rows,
            {
                ("assembly", "Informational", "f", ""): 1,
                ("incorrect-equality", "Medium", "g", "x == 0"): 2,
            },
        )

    def test_matching_findings_pass(self) -> None:
        found = check_slither.findings(self.report)
        self.assertEqual(sum(found.values()), 3)  # the finding outside src/ does not count
        self.assertEqual(check_slither.problems(found, self.rows), [])

    def test_a_finding_without_a_row_fails_whatever_its_impact(self) -> None:
        found = check_slither.findings(self.report)
        found[("naming-convention", "Informational", "SELF", "")] += 1
        problems = check_slither.problems(found, self.rows)
        self.assertEqual(len(problems), 1)
        self.assertIn("no triage row", problems[0])

    def test_a_second_site_of_a_triaged_finding_fails(self) -> None:
        found = check_slither.findings(self.report)
        found[("assembly", "Informational", "f", "")] += 1
        self.assertIn("has 2 sites, the row lists 1", check_slither.problems(found, self.rows)[0])

    def test_a_stale_row_fails(self) -> None:
        found = collections.Counter({("assembly", "Informational", "f", ""): 1})
        problems = check_slither.problems(found, self.rows)
        self.assertEqual(len(problems), 1)
        self.assertIn("stale triage row", problems[0])

    def test_the_committed_table_parses(self) -> None:
        text = check_slither.TRIAGE.read_text(encoding="utf-8")
        self.assertGreater(len(check_slither.triage_rows(text)), 0)


CAMPAIGN = """=== ROR
INFO:Slither-Mutate:Mutating contract Approvals
INFO:Slither-Mutate:[ROR] Line 102: 'words[changeId] != 0' ==> 'words[changeId] > 0' --> UNCAUGHT
INFO:Slither-Mutate:[ROR] Line 102: 'words[changeId] != 0' ==> 'words[changeId] == 0' --> CAUGHT
INFO:Slither-Mutate:Mutator ROR found 1 caught tweak mutants (out of 2 that compile)
INFO:Slither-Mutate:Zero Revert mutants analyzed
INFO:Slither-Mutate:Zero Comment mutants analyzed
INFO:Slither-Mutate:Tweak mutants: 1 caught of 2
INFO:Slither-Mutate:Done mutating Approvals.
INFO:Slither-Mutate:Finished mutation testing assessment
=== END ROR exit 0
"""

ROWS = """| Mutator | Original | Mutant | Sites | Reason |
| --- | --- | --- | ---: | --- |
| ROR | `words[changeId] != 0` | `words[changeId] > 0` | 1 | Equivalent. |
"""


class MutantsTest(unittest.TestCase):
    def test_a_triaged_campaign_passes(self) -> None:
        self.assertEqual(check_mutants.completeness(CAMPAIGN, ["ROR"]), [])
        untriaged, stale, miscounted = check_mutants.check(
            check_mutants.parse_log(CAMPAIGN), check_mutants.parse_triage(ROWS)
        )
        self.assertEqual((untriaged, stale, miscounted), ([], set(), []))

    def test_a_survivor_without_a_row_fails(self) -> None:
        untriaged, _, _ = check_mutants.check(check_mutants.parse_log(CAMPAIGN), {})
        self.assertEqual(len(untriaged), 1)

    def test_a_campaign_cut_short_fails(self) -> None:
        cut = CAMPAIGN.replace("INFO:Slither-Mutate:Finished mutation testing assessment\n", "")
        self.assertIn("ROR: slither-mutate did not finish", check_mutants.completeness(cut, ["ROR"]))

    def test_the_committed_table_parses(self) -> None:
        rows = check_mutants.parse_triage(check_mutants.TRIAGE.read_text(encoding="utf-8"))
        self.assertGreater(len(rows), 0)
        self.assertTrue(all(n >= 1 for n in rows.values()))


class AddressesTest(unittest.TestCase):
    # A stand-in build: init code that ends with a 64-byte runtime whose bytes 16 to 47 hold the
    # contract's own address once deployed.
    RUNTIME = bytes(range(16)) + bytes(32) + bytes(range(16, 32))
    INIT = bytes.fromhex("6080") + RUNTIME
    REQUIRED = ("address", "initCodeHash", "codeHash")

    def setUp(self) -> None:
        self.values = check_addresses.build_values(self.INIT, self.RUNTIME, [16], "example.salt.v1")
        self.old = check_addresses.build_values(self.INIT + bytes(1), self.RUNTIME, [16], "example.salt.v1")
        self.good = "".join(
            [
                f"| Address | `{self.values['address']}` |\n",
                f"| Init code hash | `{self.values['initCodeHash']}` |\n",
                f"| Code hash | `{self.values['codeHash']}` |\n",
            ]
        )

    def _problems(self, text: str, known: set[str] | None = None) -> list[str]:
        return check_addresses.problems("doc.md", text, self.values, known or set(), self.REQUIRED)

    def test_the_current_values_pass(self) -> None:
        self.assertEqual(self._problems(self.good), [])

    def test_the_code_hash_holds_the_address(self) -> None:
        own = bytes(12) + bytes.fromhex(self.values["address"][2:])
        code = self.RUNTIME[:16] + own + self.RUNTIME[48:]
        self.assertEqual(self.values["codeHash"], check_addresses.keccak256(code))

    def test_an_old_address_is_named_with_its_line(self) -> None:
        found = self._problems(self.good + f"Send it to {self.old['address']}.\n")
        self.assertEqual(len(found), 1)
        self.assertTrue(found[0].startswith("doc.md:4: " + self.old["address"]))

    def test_an_old_hash_is_named(self) -> None:
        found = self._problems(self.good + f"It hashes to `{self.old['initCodeHash']}`.\n")
        self.assertEqual(len(found), 1)
        self.assertIn(self.old["initCodeHash"], found[0])

    def test_a_missing_value_is_named(self) -> None:
        found = self._problems(self.good.replace(self.values["codeHash"], "0x..."))
        self.assertEqual(found, [f"doc.md: does not give this build's codeHash, {self.values['codeHash']}"])

    def test_a_wrong_checksum_case_is_named(self) -> None:
        address = self.values["address"]
        flipped = address[:2] + "".join(c.swapcase() if c.isalpha() else c for c in address[2:])
        found = self._problems(self.good + f"Or {flipped}.\n")
        self.assertEqual(len(found), 1)
        self.assertIn("EIP-55", found[0])

    def test_examples_calldata_and_known_values_pass(self) -> None:
        lines = [
            "0x" + "11" * 31 + "12 and 0x" + "00" * 32,
            "0x766198c1" + "22" * 32 + self.old["codeHash"][2:],
            f"A recorded transaction {self.old['initCodeHash']}.",
        ]
        text = self.good + "\n".join(lines) + "\n"
        self.assertEqual(self._problems(text, {self.old["initCodeHash"]}), [])

    def test_the_documented_salt_name_is_read(self) -> None:
        text = 'Run:\n\n```bash\nSALT=$(cast keccak "6529chain.approvals.v2")\n```\n'
        self.assertEqual(check_addresses.documented_salt_name(text), "6529chain.approvals.v2")
        self.assertIsNone(check_addresses.documented_salt_name("no salt here"))


class ProveRuntimeTest(unittest.TestCase):
    """prove_runtime holds on the deployed runtime and fails on each planted bug."""

    ROOT = pathlib.Path(__file__).resolve().parent.parent
    ADDRESS = 0x9636A7BD8FA653D9CB1A718B7CCCEEB97215603E
    # Where the dispatcher sends approveTransaction and approved(), and approveTransaction's body.
    APPROVE_TRANSACTION, GETTER, BODY = 0x4E, 0x63, 0xE4
    # The AND that cuts the getter's answer to 64 bits.
    GETTER_AND = 0xB0

    @classmethod
    def setUpClass(cls) -> None:
        text = (cls.ROOT / "test" / "fixtures" / "approvals-runtime.hex").read_text(encoding="utf-8").strip()
        cls.runtime = bytes.fromhex(text.removeprefix("0x"))
        cls.ins = prove_runtime.instructions(prove_runtime.code_region(cls.runtime))

    def patched(self, pc: int, byte: int) -> bytes:
        code = bytearray(self.runtime)
        code[pc] = byte
        return bytes(code)

    def sites(self, opcode: int) -> list[int]:
        return [pc for pc, op, _ in self.ins if op == opcode]

    def first(self, opcode: int, before: int | None = None) -> int:
        sites = [pc for pc in self.sites(opcode) if before is None or pc < before]
        return sites[-1] if before is not None else sites[0]

    def assertFailsWith(self, runtime: bytes, text: str, address: int | None = None) -> None:
        failures = prove_runtime.prove(runtime, address or self.ADDRESS).failures
        self.assertTrue(any(text in line for line in failures), failures)

    def test_the_fixture_is_the_deployed_code(self) -> None:
        record = (self.ROOT / "deployments" / "sepolia-v2.json").read_text(encoding="utf-8")
        self.assertIn(prove_runtime.keccak256(self.runtime), record.lower())

    def test_the_proof_holds_on_the_deployed_code(self) -> None:
        result = prove_runtime.prove(self.runtime, self.ADDRESS)
        self.assertEqual(result.failures, [])
        # Each approve function records twice: for a caller with code, and for one without.
        for name in ("approveTransaction", "approveValidatorKeys", "approveProposal"):
            self.assertEqual(result.succeeded[name], 2)
        self.assertEqual(result.succeeded["approved"], 1)
        self.assertEqual(result.recorded, {(selector, root) for selector in prove_runtime.APPROVE for root in (0, 1)})
        self.assertGreater(result.reverted, 0)

    def test_an_event_that_names_another_address_fails(self) -> None:
        log4 = self.first(0xA4)
        self.assertFailsWith(self.patched(self.first(0x33, before=log4), 0x30), "logs topic 1 ('address',), not CALLER")

    def test_a_slot_keyed_on_another_address_fails(self) -> None:
        self.assertFailsWith(self.patched(self.first(0x33), 0x30), "not the design's")

    def test_another_event_signature_fails(self) -> None:
        topic = self.runtime.find(prove_runtime.APPROVED_TOPIC.to_bytes(32, "big"))
        self.assertFailsWith(self.patched(topic + 5, self.runtime[topic + 5] ^ 1), "not Approved's signature hash")

    def test_storing_another_value_than_the_block_number_fails(self) -> None:
        self.assertFailsWith(self.patched(self.first(0x43), 0x34), "not the block number with the caller's code facts above it")

    def test_a_wrong_own_address_fails(self) -> None:
        # The address next above the code's own, and the one next below.
        for address in (self.ADDRESS + 1, self.ADDRESS - 1):
            with self.subTest(address=hex(address)):
                self.assertFailsWith(self.runtime, "without ADDRESS equal to", address)

    def test_an_opcode_outside_the_allowlist_cannot_be_proven(self) -> None:
        self.assertFailsWith(self.patched(self.first(0x43), 0x32), "outside the reviewed allowlist")

    def test_the_runtime_reads_the_caller_four_times(self) -> None:
        # The planted bugs patch these sites; pin which is which: the slot's key, the event's
        # topic, and the account whose code is copied and measured.
        callers = self.sites(0x33)
        sstore, log4 = self.first(0x55), self.first(0xA4)
        self.assertEqual(len(callers), 4)
        self.assertLess(callers[0], sstore)
        self.assertTrue(sstore < callers[1] < log4)
        self.assertEqual(self.runtime[callers[2] + 1], 0x3C)
        self.assertEqual(self.runtime[callers[3] + 1], 0x3B)

    def test_a_storage_read_after_the_write_cannot_be_proven(self) -> None:
        # PUSH1 1, PUSH1 0, SSTORE, PUSH1 0, SLOAD, POP, STOP, and an empty metadata length.
        code = bytes([0x60, 0x01, 0x60, 0x00, 0x55, 0x60, 0x00, 0x54, 0x50, 0x00, 0x00, 0x00])
        self.assertFailsWith(code, "an SLOAD after an SSTORE")

    def test_code_read_through_an_endpoint_is_checked_against_the_record(self) -> None:
        failure, note = prove_runtime.record_check(self.runtime, self.ADDRESS, self.ROOT)
        self.assertEqual((failure, note), (None, "the deployment record's"))
        failure, _ = prove_runtime.record_check(self.patched(self.GETTER_AND, 0x17), self.ADDRESS, self.ROOT)
        self.assertIn("not the record's", failure)
        # The address next above the record's has no record, and neither has the one next below.
        for address in (self.ADDRESS + 1, self.ADDRESS - 1):
            self.assertEqual(prove_runtime.record_check(self.runtime, address, self.ROOT), (None, "not checked against a deployment record"))
        # Other code at the record's address is not the record's, whether its hash is below the
        # record's or above it. Each differs from the deployed code in one byte of the metadata.
        recorded = prove_runtime.keccak256(self.runtime)
        below, above = (self.patched(self.END + 10, self.runtime[self.END + 10] ^ bits) for bits in (1, 3))
        self.assertLess(prove_runtime.keccak256(below), recorded)
        self.assertGreater(prove_runtime.keccak256(above), recorded)
        for other in (below, above):
            self.assertEqual(prove_runtime.record_check(other, self.ADDRESS, self.ROOT), (
                f"the endpoint returned code hashing to {prove_runtime.keccak256(other)}, not the record's {recorded}", ""))

    def test_an_endpoint_reply_that_is_not_code_is_refused(self) -> None:
        import io
        from unittest import mock

        for body, text in ((b"[]", "not a JSON-RPC response"), (b'{"result": null}', "not code"), (b"not json", "could not be read")):
            with self.subTest(body=body), mock.patch("urllib.request.urlopen", lambda request, timeout, b=body: io.BytesIO(b)):
                with self.assertRaises(SystemExit) as raised:
                    prove_runtime.read_code("https://example.invalid", "0x" + "00" * 20)
                self.assertIn(text, str(raised.exception))
        # An endpoint that cannot be reached, and one that breaks off its reply.
        import http.client

        for error in (OSError("no route to host"), http.client.IncompleteRead(b"0x")):
            def urlopen(request, timeout, error=error):
                raise error

            with self.subTest(error=error), mock.patch("urllib.request.urlopen", urlopen):
                with self.assertRaises(SystemExit) as raised:
                    prove_runtime.read_code("https://example.invalid", "0x" + "00" * 20)
                self.assertEqual(str(raised.exception), f"prove_runtime: the endpoint could not be read: {error}")

    def test_an_endpoint_url_must_be_http_or_https(self) -> None:
        with self.assertRaises(SystemExit) as raised:
            prove_runtime.read_code("file:///etc/passwd", "0x" + "00" * 20)
        self.assertIn("http or https", str(raised.exception))

    # The caller's code facts, the choice of mapping and the event's data.

    def test_a_caller_without_code_recorded_among_those_with_code_fails(self) -> None:
        # PUSH1 1, the mapping for a caller without code, becomes PUSH1 0.
        self.assertEqual(self.runtime[0x286:0x288], bytes([0x60, 0x01]))
        self.assertFailsWith(self.patched(0x287, 0x00), "not the design's")

    def test_facts_built_from_other_bits_fail(self) -> None:
        # The length shifted by 16 bits and not 24; two head bytes kept and not three; two bytes
        # of code copied and not three.
        for pc, was, byte in ((0x358, 0x18, 0x10), (0x34D, 0xE8, 0xF0), (0x345, 0x03, 0x02)):
            with self.subTest(pc=pc):
                self.assertEqual(self.runtime[pc], was)
                self.assertFailsWith(self.patched(pc, byte), "code facts")

    def test_an_event_whose_data_is_not_the_facts_fails(self) -> None:
        # The mask on the event's data loses its top byte.
        self.assertEqual(self.runtime[0x2FE:0x306], bytes([0x66]) + bytes([0xFF]) * 7)
        self.assertFailsWith(self.patched(0x2FF, 0x00), "not the caller's code facts")

    def test_reading_another_accounts_code_cannot_be_proven(self) -> None:
        callers = self.sites(0x33)
        self.assertFailsWith(self.patched(callers[2], 0x30), "EXTCODECOPY of an account other than the caller")
        self.assertFailsWith(self.patched(callers[3], 0x30), "EXTCODESIZE of an account other than the caller")

    def test_copying_more_than_one_word_of_code_cannot_be_proven(self) -> None:
        self.assertEqual(self.runtime[0x344:0x346], bytes([0x60, 0x03]))
        self.assertFailsWith(self.patched(0x345, 0x21), "more than the code's first 32 bytes")

    # Review 5's counterexamples (its L1): runtimes that write nothing wrong, but record nothing.

    def with_block(self, block_for) -> bytes:
        """The runtime with a block appended to its code, and the jump at 0x5d, approveTransaction's
        entry, sent to it. block_for(start) gives the block's bytes, which end by jumping to BODY."""
        code = prove_runtime.code_region(self.runtime)
        meta = self.runtime[len(code) :]
        patched = bytearray(code)
        self.assertEqual(patched[0x5D:0x60], bytes([0x61]) + self.BODY.to_bytes(2, "big"))
        patched[0x5E:0x60] = len(code).to_bytes(2, "big")
        return bytes(patched) + block_for(len(code)) + meta

    def test_a_runtime_that_does_nothing_fails(self) -> None:
        self.assertFailsWith(b"", "no code at the address")
        # STOP and an empty metadata length: every call succeeds and nothing is recorded.
        for state in ("with", "without"):
            self.assertFailsWith(bytes([0x00, 0x00, 0x00]), f"no path through approveTransaction records an approval from a caller {state} code")
        self.assertFailsWith(bytes([0x00, 0x00, 0x00]), "only the three approve functions and approved() may")

    def test_refusals_turned_into_success_fail(self) -> None:
        patched = bytearray(self.runtime)
        for pc in (0x11D, 0x190, 0x1D1, 0x226, 0x2C9):
            self.assertEqual(patched[pc], 0xFD)
            patched[pc] = 0x00
        self.assertFailsWith(bytes(patched), "succeeds without recording an approval")
        # A path that records nothing fails for that, once, and is held to nothing more.
        failures = self.paths(bytes(patched))
        self.assertEqual(len(failures), 16)
        for line in failures:
            self.assertRegex(line, r"^a path through approve\w+ succeeds without recording an approval$")

    def test_a_getter_that_answers_wrongly_fails(self) -> None:
        # The AND that masks the word becomes OR, and ADD. The tool holds a term as a tuple, and
        # Python sorts the first of these answers above the design's and the second below it.
        self.assertEqual(self.runtime[self.GETTER_AND], 0x16)
        for byte in (0x17, 0x01):
            with self.subTest(byte=byte):
                self.assertFailsWith(self.patched(self.GETTER_AND, byte), "not the low 64 bits of the design's slot")

    def test_dropping_one_callers_approvals_fails(self) -> None:
        victim = bytes([0x11] * 20)
        body = self.BODY.to_bytes(2, "big")

        def block(start: int) -> bytes:
            head = bytes([0x5B, 0x33, 0x73]) + victim + bytes([0x14])  # JUMPDEST CALLER PUSH20 EQ
            stop = start + len(head) + 8
            return head + bytes([0x61]) + stop.to_bytes(2, "big") + bytes([0x57, 0x61]) + body + bytes([0x56, 0x5B, 0x00])

        self.assertFailsWith(self.with_block(block), "succeeds without recording an approval")

    def test_dropping_approvals_in_odd_blocks_fails(self) -> None:
        body = self.BODY.to_bytes(2, "big")

        def block(start: int) -> bytes:
            head = bytes([0x5B, 0x43, 0x60, 0x01, 0x16, 0x15])  # JUMPDEST NUMBER PUSH1 1 AND ISZERO
            go = start + len(head) + 5
            return head + bytes([0x61]) + go.to_bytes(2, "big") + bytes([0x57, 0x00, 0x5B, 0x61]) + body + bytes([0x56])

        self.assertFailsWith(self.with_block(block), "succeeds without recording an approval")

    def test_a_computed_jump_cannot_be_proven(self) -> None:
        jump = self.first(0x56)
        push = max(pc for pc, op, _ in self.ins if op in (0x60, 0x61) and pc < jump)
        # PUSH2 0x035f JUMP becomes CALLER SUB PUSH0 JUMP: the jump at 0x5b goes to pc 0, which is
        # no JUMPDEST. test_what_the_symbolic_run_refuses_to_run has a jump to where the call says.
        self.assertEqual(self.runtime[push : jump + 1], bytes([0x61, 0x03, 0x5F, 0x56]))
        self.assertEqual(prove_runtime.prove(self.patched(push, 0x33), self.ADDRESS).failures, ["cannot prove: a jump to 0 at pc 0x5b"])

    # The independent review's counterexample (its M3): a function behind a test no call can
    # pass. Every symbolic path through it that succeeds looks right, and no call ever takes one.
    # The concrete calls show it. So does the test's own refusal, since the proof began to ask
    # why a path reverts: it has none of the design's reasons.

    def guarded(self, entry: int, test: str = "no calldata") -> bytes:
        """The runtime with the dispatcher's jump to `entry` sent to an appended block, which goes
        on to `entry` when its test passes and reverts when it does not. "no calldata": the
        calldata is empty, which a call that carries a selector never is. "some calldata": it is
        not empty, which every such call is. "no value": the call carries no value, which the
        runtime has checked by then, so the block's refusal is on no path."""
        code = prove_runtime.code_region(self.runtime)
        meta = self.runtime[len(code) :]
        jump = bytes([0x61]) + entry.to_bytes(2, "big") + bytes([0x57])  # PUSH2 entry JUMPI
        self.assertEqual(code.count(jump), 1)
        at, start = code.find(jump), len(code)
        there = entry.to_bytes(2, "big")
        if test == "no calldata":
            # JUMPDEST CALLDATASIZE PUSH2 refuse JUMPI PUSH2 entry JUMP JUMPDEST PUSH0 PUSH0 REVERT
            refuse = (start + 10).to_bytes(2, "big")
            block = bytes([0x5B, 0x36, 0x61]) + refuse + bytes([0x57, 0x61]) + there + bytes([0x56, 0x5B, 0x5F, 0x5F, 0xFD])
        else:
            # JUMPDEST, CALLDATASIZE or CALLVALUE ISZERO, PUSH2 entry JUMPI PUSH0 PUSH0 REVERT
            passes = {"some calldata": bytes([0x36]), "no value": bytes([0x34, 0x15])}[test]
            block = bytes([0x5B]) + passes + bytes([0x61]) + there + bytes([0x57, 0x5F, 0x5F, 0xFD])
        patched = bytearray(code)
        patched[at + 1 : at + 3] = start.to_bytes(2, "big")
        return bytes(patched) + block + meta

    def test_a_getter_no_call_can_reach_fails(self) -> None:
        result = prove_runtime.prove(self.guarded(self.GETTER), self.ADDRESS)
        # The symbolic paths still count a getter that answers. The block's refusal fails the
        # proof, and every call of the getter fails a witness.
        self.assertEqual(result.succeeded.get("approved"), 1)
        self.assertIn("a path through approved reverts at pc 0x3f3 for no reason the design gives", result.failures)
        calls = [line for line in result.failures if not line.startswith("a path through")]
        self.assertTrue(calls)
        for line in calls:
            self.assertIn("approved() does not answer for", line)

    def test_an_approve_function_no_call_can_reach_fails(self) -> None:
        result = prove_runtime.prove(self.guarded(self.APPROVE_TRANSACTION), self.ADDRESS)
        self.assertEqual(result.succeeded.get("approveTransaction"), 2)
        self.assertTrue(result.failures)
        self.assertIn("a path through approveTransaction reverts at pc 0x3f3 for no reason the design gives", result.failures)
        self.assertIn("approveTransaction from a caller with no code is refused", result.failures)
        for line in result.failures:
            self.assertIn("approveTransaction", line)

    def test_the_same_block_with_a_test_the_path_has_decided_changes_only_the_counts(self) -> None:
        # The block's five instructions run on every path through the function. Each path means
        # what it meant, and every concrete call passes. The counts fail: both paths that succeed,
        # and the longest refusal, the repeat by a caller with code, which reverts at 0x2c9, or
        # for approved() the wallet word that is not an address, at 0x3af.
        run = "instructions; the reviewed runtime's runs"
        over = "the reviewed runtime's longest refusal there runs"
        expected = {
            self.GETTER: [
                f"a path through approved that answers runs 147 {run} 142",
                f"a path through approved runs 70 instructions before it reverts at pc 0x3af; {over} 65",
            ],
            self.APPROVE_TRANSACTION: [
                f"a path through approveTransaction that records for a caller without code runs 342 {run} 337",
                f"a path through approveTransaction runs 296 instructions before it reverts at pc 0x2c9; {over} 292",
                f"a path through approveTransaction that records for a caller with code runs 343 {run} 338",
                f"a path through approveTransaction runs 297 instructions before it reverts at pc 0x2c9; {over} 292",
            ],
        }
        for entry, counts in expected.items():
            with self.subTest(entry=entry):
                runtime = self.guarded(entry, "no value")
                self.assertEqual(self.paths(runtime), [])
                self.assertEqual(self.calls(runtime), [])
                self.assertEqual(prove_runtime.prove(runtime, self.ADDRESS).failures, counts)

    def test_a_refusal_no_call_can_reach_fails_too(self) -> None:
        # The tool does not check that the conditions of a path can hold together. Every call
        # that reaches this block has calldata, so none takes its refusal, and the witnesses all
        # pass. The refusal still has none of the design's reasons, and that fails the proof.
        for entry, name in ((self.GETTER, "approved"), (self.APPROVE_TRANSACTION, "approveTransaction")):
            with self.subTest(entry=entry):
                runtime = self.guarded(entry, "some calldata")
                self.assertEqual(self.calls(runtime), [])
                self.assertEqual(self.paths(runtime), [self.no_reason(name, 0x3EE)])

    # The getter's wallet argument: the code may use the raw calldata word or its low 160 bits
    # once it has checked that they are equal (the independent review's L10).

    def test_the_getters_wallet_is_compared_in_one_form(self) -> None:
        raw = ("cd", 4)
        clean = prove_runtime.and_(raw, prove_runtime.MASK160)
        slot = prove_runtime.design_getter_slot()
        unchecked = prove_runtime.Path()
        self.assertEqual(prove_runtime.canonical(unchecked, slot), slot)
        checked = prove_runtime.Path()
        prove_runtime.decide(checked, ("eq",) + tuple(sorted((clean, raw), key=repr)), True)
        self.assertEqual(prove_runtime.canonical(checked, clean), raw)
        self.assertEqual(prove_runtime.canonical(checked, slot), prove_runtime.substitute(slot, clean, raw))
        self.assertNotEqual(prove_runtime.canonical(checked, slot), slot)

    def test_the_getter_refuses_a_wallet_argument_with_dirty_padding(self) -> None:
        wallet, network, change_id = 0x1234, 7, 9
        slot = prove_runtime.concrete_slot(wallet, network, change_id, 0)
        storage = {slot: 42 | 0xAB608060 << 64}

        def call(first_word: int):
            data = prove_runtime.GETTER.to_bytes(4, "big") + b"".join(v.to_bytes(32, "big") for v in (first_word, network, change_id))
            return prove_runtime.execute(self.runtime, self.ADDRESS, 0xBEEF, data, storage=storage)

        ok, returned, stores, logs = call(wallet)
        self.assertEqual((ok, returned, stores, logs), (True, (42).to_bytes(32, "big"), [], []))
        self.assertFalse(call(wallet | 1 << 160)[0])
        self.assertFalse(call(wallet | 1 << 255)[0])

    def test_the_concrete_calls_reproduce_the_vector_file(self) -> None:
        # The vector file is checked against the real EVM by test/Vectors.t.sol; here the same
        # cases check the interpreter the witnesses run on.
        vectors = json.loads((self.ROOT / "test" / "fixtures" / "approvals-vectors.json").read_text(encoding="utf-8"))
        self.assertEqual(len(vectors["cases"]), vectors["caseCount"])
        for case in vectors["cases"]:
            with self.subTest(case=case["name"]):
                wallet = int(case["inputs"]["wallet"], 16)
                code = bytes.fromhex(case["callerCode"][2:])
                ok, _, stores, logs = prove_runtime.execute(
                    self.runtime, self.ADDRESS, wallet, bytes.fromhex(case["calldata"][2:]),
                    number=case["blockNumber"], caller_code=code)
                self.assertTrue(ok)
                self.assertEqual(prove_runtime.facts_of(code), case["callerCodeFacts"])
                self.assertEqual(stores, [(int(case["slot"], 16), int(case["word"], 16))])
                self.assertEqual(logs, [([int(t, 16) for t in case["topics"]], bytes.fromhex(case["data"][2:]))])

    # Every path that reverts has one of the design's eight reasons, and returns its data.

    def test_every_refusal_of_the_deployed_code_has_a_reason_of_the_design(self) -> None:
        p = prove_runtime
        result = p.run(self.runtime, self.ADDRESS)
        self.assertEqual(result.failures, [])
        self.assertEqual(result.refused, {
            p.VALUE: 1, p.SHORT: 1, p.UNKNOWN: 1, p.MISSING: 4, p.DIRTY: 1, p.DELEGATECALL: 3, p.ZERO: 7, p.REPEAT: 6})
        self.assertEqual(sum(result.refused.values()), result.reverted)

    def test_the_runtime_holds_each_errors_selector(self) -> None:
        # The tool hashes each error's signature. Here is where the runtime holds the same four
        # bytes, which the tests below change: a PUSH4, shifted left to the top of a word.
        p = prove_runtime
        for reason, shift, pcs in ((p.ZERO, 0xE0, (0x109, 0x17C, 0x1BD)), (p.DELEGATECALL, 0xE2, (0x212,)), (p.REPEAT, 0xE1, (0x2B5,))):
            for pc in pcs:
                with self.subTest(reason=reason, pc=pc):
                    self.assertEqual(self.runtime[pc], 0x63)
                    self.assertEqual(self.runtime[pc + 5 : pc + 8], bytes([0x60, shift, 0x1B]))
                    pushed = int.from_bytes(self.runtime[pc + 1 : pc + 5], "big")
                    self.assertEqual((pushed << shift & p.M256).to_bytes(32, "big")[:4], p.REVERT_DATA[reason])

    def test_a_refusal_with_another_selector_fails(self) -> None:
        zero = prove_runtime.REVERT_DATA[prove_runtime.ZERO]
        wrong = zero[:3] + bytes([zero[3] ^ 1])
        told = f"the design returns ZeroArgument()'s selector 0x{zero.hex()} when an argument is zero"
        # (the PUSH4's pc, the REVERT's pc, the function).
        places = ((0x109, 0x11D, "approveTransaction"), (0x17C, 0x190, "approveValidatorKeys"), (0x1BD, 0x1D1, "approveProposal"))
        for pc, revert, name in places:
            with self.subTest(pc=pc):
                failures = prove_runtime.prove(self.patched(pc + 4, wrong[3]), self.ADDRESS).failures
                self.assertIn(f"a path through {name} reverts at pc {revert:#x} with data 0x{wrong.hex()}; {told}", failures)
                self.assertIn(f"{name} with argument 0 zero is refused with data 0x{wrong.hex()}; {told}", failures)
                for line in failures:
                    self.assertIn(told, line)
        # The other two errors: the last byte of each PUSH4.
        for pc, told in (
            (0x216, "the design returns DelegateCallRefused()'s selector 0x6825609c when ADDRESS is not the contract's address"),
            (0x2B9, "the design returns AlreadyApproved()'s selector 0x101f817a when the word at the design's slot is not zero"),
        ):
            with self.subTest(pc=pc):
                self.assertFailsWith(self.patched(pc, self.runtime[pc] ^ 1), told)

    def test_a_refusal_of_soliditys_that_returns_data_fails(self) -> None:
        # The jump for calldata shorter than four bytes goes to an appended block that reverts
        # with a word of memory: JUMPDEST PUSH1 0x20 PUSH0 REVERT.
        self.assertEqual(self.runtime[0x15:0x18], bytes([0x61, 0x00, 0x4A]))
        runtime = self.built([(0x16, self.END.to_bytes(2, "big"))], [bytes([0x5B, 0x60, 0x20, 0x5F, 0xFD])])
        told = f"with data 0x{bytes(32).hex()}; the design returns no data when the calldata is shorter than four bytes"
        self.assertEqual(prove_runtime.prove(runtime, self.ADDRESS).failures, [
            f"a path through no function reverts at pc 0x3ea {told}",
            f"a call with three bytes of calldata is refused {told}",
        ])

    def test_how_a_failure_names_revert_data(self) -> None:
        p = prove_runtime
        self.assertEqual(p.describe([]), "no data")
        self.assertEqual(p.describe([0x12, 0x34, 0x00, 0xFF]), "data 0x123400ff")
        # One byte that is a term is enough, wherever it stands.
        term = ("b", p.CALLER, 31)
        for data in ([term], [term, 0, 0, 0], [0, term, 0, 0], [0, 0, 0, term]):
            self.assertEqual(p.describe(data), "data that the call's inputs decide", data)

    def test_a_refusal_with_data_that_the_call_decides_fails(self) -> None:
        # The same jump goes to a block that reverts with the caller's address: JUMPDEST CALLER
        # PUSH0 MSTORE PUSH1 0x20 PUSH0 REVERT.
        runtime = self.built([(0x16, self.END.to_bytes(2, "big"))], [bytes([0x5B, 0x33, 0x5F, 0x52, 0x60, 0x20, 0x5F, 0xFD])])
        self.assertEqual(self.paths(runtime), [
            "a path through no function reverts at pc 0x3ed with data that the call's inputs decide; "
            "the design returns no data when the calldata is shorter than four bytes"])

    # The rules by which refusal_reason() grants a reason (review 7's N-1). Each runtime below
    # breaks the rule its test names: run(), the proof of each path, gives the failures listed
    # and no more. WeakenedProverTest shows that the rule is all that refuses the runtime: with
    # that one rule weakened, the tool passes every path of it. A planted block adds
    # instructions, so prove() fails each for its counts as well.

    def error(self, reason: str) -> bytes:
        """A refusal with the selector of the reason's error: PUSH4 selector PUSH1 0xe0 SHL PUSH0
        MSTORE PUSH1 4 PUSH0 REVERT."""
        return bytes([0x63]) + prove_runtime.REVERT_DATA[reason] + bytes([0x60, 0xE0, 0x1B, 0x5F, 0x52, 0x60, 0x04, 0x5F, 0xFD])

    def paths(self, runtime: bytes) -> list[str]:
        """The failures of run(), the proof of each path: no counts and no concrete calls."""
        return prove_runtime.run(runtime, self.ADDRESS).failures

    def calls(self, runtime: bytes) -> list[str]:
        """The failures of the concrete calls alone."""
        return prove_runtime.witnesses(runtime, self.ADDRESS)

    def no_reason(self, name: str, pc: int) -> str:
        return f"a path through {name} reverts at pc {pc:#x} for no reason the design gives"

    def refused_before_the_value_test(self) -> bytes:
        """The top jumps to a block that sends one caller to the no-data revert at 0x4a and then
        tests the value as the top did. At 0x05: PUSH2 block JUMP. The block: JUMPDEST CALLER
        PUSH20 EQ PUSH2 0x004a JUMPI CALLVALUE DUP1 ISZERO PUSH2 0x000f JUMPI PUSH0 PUSH0 REVERT."""
        self.assertEqual(self.runtime[0x05:0x0F], bytes([0x34, 0x80, 0x15, 0x61, 0x00, 0x0F, 0x57, 0x5F, 0x5F, 0xFD]))
        block = (bytes([0x5B, 0x33, 0x73]) + self.VICTIM + bytes([0x14, 0x61, 0x00, 0x4A, 0x57])
                 + bytes([0x34, 0x80, 0x15, 0x61, 0x00, 0x0F, 0x57, 0x5F, 0x5F, 0xFD]))
        return self.built([(0x05, bytes([0x61]) + self.END.to_bytes(2, "big") + bytes([0x56]))], [block])

    def test_value_is_a_reason_only_on_a_path_that_decided_it(self) -> None:
        # The rule: a call carries value on a path that decided so, and not on one that never
        # tested it. This caller's refusal comes before the value test.
        runtime = self.refused_before_the_value_test()
        self.assertEqual(self.paths(runtime), [self.no_reason("no function", 0x4D)])
        self.assertEqual(self.calls(runtime), [])

    def refused_after_the_value_test(self) -> bytes:
        """Review 7's runtime G: one caller is refused with no data after the value test, before
        the calldata is measured and before a selector is compared."""
        return self.wrong_runtimes()["G"]

    def test_short_calldata_and_an_unknown_selector_are_reasons_only_when_decided(self) -> None:
        # The rules: calldata is short on a path that decided so, and a selector is unknown on a
        # path that decided its comparisons. This path decided neither.
        runtime = self.refused_after_the_value_test()
        self.assertEqual(self.paths(runtime), [self.no_reason("no function", 0x405)])
        self.assertEqual(self.calls(runtime), [])

    def caller_gated_selectors(self) -> bytes:
        """Review 7's X1. The dispatcher's comparisons for approved() and the last two approve
        functions move to a block that first sends one caller to the no-data revert at 0x4a. That
        caller can call approveTransaction and none of the other three. At 0x29: PUSH2 block
        JUMP. The block: JUMPDEST CALLER PUSH20 EQ PUSH2 0x004a JUMPI, the three comparisons as
        the runtime has them, PUSH2 0x004a JUMP."""
        tail = self.runtime[0x29:0x4A]
        self.assertEqual(tail[:11], bytes([0x80, 0x63, 0x82, 0x86, 0x80, 0x8F, 0x14, 0x61, 0x00, 0x63, 0x57]))
        block = bytes([0x5B, 0x33, 0x73]) + self.VICTIM + bytes([0x14, 0x61, 0x00, 0x4A, 0x57]) + tail + bytes([0x61, 0x00, 0x4A, 0x56])
        return self.built([(0x29, bytes([0x61]) + self.END.to_bytes(2, "big") + bytes([0x56]))], [block])

    def test_an_unknown_selector_is_a_reason_only_when_all_four_comparisons_fail(self) -> None:
        # The rule: a path that pins no selector refuses for an unknown selector only when it
        # decided all four comparisons false. This caller's path decided one.
        runtime = self.caller_gated_selectors()
        call = (0xDE5D6BBC).to_bytes(4, "big") + (7).to_bytes(32, "big") + (9).to_bytes(32, "big")
        self.assertEqual(prove_runtime.execute(runtime, self.ADDRESS, int.from_bytes(self.VICTIM, "big"), call)[:2], (False, b""))
        self.assertTrue(prove_runtime.execute(runtime, self.ADDRESS, 0xBEEF, call)[0])
        self.assertEqual(self.paths(runtime), [self.no_reason("no function", 0x4D)])
        # No witness is that caller.
        self.assertEqual(self.calls(runtime), [])

    def one_comparison_skipped(self, index: int) -> bytes:
        """The dispatcher's four comparisons move to a block, in which one caller jumps over the
        comparison at `index`. That caller cannot call that function: it is refused with no data,
        as a call of an unknown selector is. At 0x1e: PUSH2 block JUMP. The block: JUMPDEST, the
        comparisons before, CALLER PUSH20 EQ PUSH2 past JUMPI, the comparison, JUMPDEST, the
        comparisons after, PUSH2 0x004a JUMP."""
        four = [self.runtime[pc : pc + 11] for pc in (0x1E, 0x29, 0x34, 0x3F)]
        for comparison in four:  # DUP1 PUSH4 selector EQ PUSH2 entry JUMPI
            self.assertEqual((comparison[:2], comparison[6:8], comparison[10]), (bytes([0x80, 0x63]), bytes([0x14, 0x61]), 0x57))
        past = (self.END + 1 + 11 * index + 27 + 11).to_bytes(2, "big")
        skip = bytes([0x33, 0x73]) + self.VICTIM + bytes([0x14, 0x61]) + past + bytes([0x57])
        block = (bytes([0x5B]) + b"".join(four[:index]) + skip + four[index] + bytes([0x5B]) + b"".join(four[index + 1 :])
                 + bytes([0x61, 0x00, 0x4A, 0x56]))
        return self.built([(0x1E, bytes([0x61]) + self.END.to_bytes(2, "big") + bytes([0x56]))], [block])

    def test_an_unknown_selector_needs_each_of_the_four_comparisons(self) -> None:
        # The same rule, one comparison at a time. The dispatcher compares in this order.
        order = [int.from_bytes(self.runtime[pc + 2 : pc + 6], "big") for pc in (0x1E, 0x29, 0x34, 0x3F)]
        self.assertEqual(order, [0x766198C1, prove_runtime.GETTER, 0xCDE40BC4, 0xDE5D6BBC])
        self.assertEqual(sorted(order), sorted([*prove_runtime.APPROVE, prove_runtime.GETTER]))
        for index, selector in enumerate(order):
            with self.subTest(selector=hex(selector)):
                runtime = self.one_comparison_skipped(index)
                call = selector.to_bytes(4, "big") + (7).to_bytes(32, "big") * 3
                self.assertEqual(prove_runtime.execute(runtime, self.ADDRESS, int.from_bytes(self.VICTIM, "big"), call)[:2], (False, b""))
                self.assertTrue(prove_runtime.execute(runtime, self.ADDRESS, 0xBEEF, call)[0])
                self.assertEqual(self.paths(runtime), [self.no_reason("no function", 0x4D)])
                self.assertEqual(self.calls(runtime), [])

    def value_tested_late(self) -> bytes:
        """Review 7's X2. The value test at the top becomes CALLVALUE PUSH2 0x000f JUMP, so no
        path decides the value there. approved() and two approve functions test it at their
        entry, and approveTransaction only after its zero test, each through a block: JUMPDEST
        CALLVALUE ISZERO PUSH2 on JUMPI PUSH0 PUSH0 REVERT."""
        self.assertEqual(self.runtime[0x05:0x0F], bytes([0x34, 0x80, 0x15, 0x61, 0x00, 0x0F, 0x57, 0x5F, 0x5F, 0xFD]))
        patches, blocks, at = [(0x05, bytes([0x34, 0x61, 0x00, 0x0F, 0x56]) + bytes([0x5B] * 5))], [], self.END
        # The immediate of the jump that follows approveTransaction's zero test, and of the
        # dispatcher's PUSH2 for each other function, with the pc each names.
        for immediate, on in ((0x103, 0x11E), (0x31, 0x63), (0x3C, 0xBE), (0x47, 0xD1)):
            there = on.to_bytes(2, "big")
            self.assertEqual(self.runtime[immediate : immediate + 2], there)
            patches.append((immediate, at.to_bytes(2, "big")))
            blocks.append(bytes([0x5B, 0x34, 0x15, 0x61]) + there + bytes([0x57, 0x5F, 0x5F, 0xFD]))
            at += len(blocks[-1])
        return self.built(patches, blocks)

    def test_the_contracts_errors_are_reasons_only_after_the_value_test(self) -> None:
        # The rule: one of the contract's three errors is a reason only on a path that decided
        # the call value zero. Here approveTransaction compares ADDRESS and tests for zero before
        # it tests the value, so a call with value gets an error where the design returns no data.
        p = prove_runtime
        runtime = self.value_tested_late()
        call = (0x766198C1).to_bytes(4, "big") + bytes(32) + (5).to_bytes(32, "big") + (6).to_bytes(32, "big")
        self.assertEqual(p.execute(self.runtime, self.ADDRESS, 0xBEEF, call, value=1)[:2], (False, b""))
        self.assertEqual(p.execute(runtime, self.ADDRESS, 0xBEEF, call, value=1)[:2], (False, p.REVERT_DATA[p.ZERO]))
        # One path for each argument that is zero, and one for the delegatecall.
        self.assertEqual(self.paths(runtime),
                         [self.no_reason("approveTransaction", 0x11D)] * 3 + [self.no_reason("approveTransaction", 0x226)])
        self.assertEqual(self.calls(runtime), [])

    def address_compared_early(self) -> bytes:
        """approveProposal is entered through a block that compares ADDRESS before the arguments
        are counted: JUMPDEST ADDRESS PUSH20 EQ PUSH2 entry JUMPI, then DelegateCallRefused."""
        self.assertEqual(self.runtime[0x46:0x49], bytes([0x61, 0x00, 0xD1]))
        block = bytes([0x5B, 0x30, 0x73]) + self.ADDRESS.to_bytes(20, "big") + bytes([0x14, 0x61, 0x00, 0xD1, 0x57])
        return self.built([(0x47, self.END.to_bytes(2, "big"))], [block + self.error(prove_runtime.DELEGATECALL)])

    def test_the_contracts_errors_are_reasons_only_after_the_arguments_are_counted(self) -> None:
        # The rule: one of the contract's three errors is a reason only on a path that decided
        # every argument word present. Here a delegatecall with an argument missing gets
        # DelegateCallRefused where the design returns no data.
        p = prove_runtime
        runtime = self.address_compared_early()
        call = (0xDE5D6BBC).to_bytes(4, "big") + (7).to_bytes(32, "big")
        self.assertEqual(p.execute(self.runtime, self.ADDRESS ^ 1, 0xBEEF, call)[:2], (False, b""))
        self.assertEqual(p.execute(runtime, self.ADDRESS ^ 1, 0xBEEF, call)[:2], (False, p.REVERT_DATA[p.DELEGATECALL]))
        self.assertEqual(self.paths(runtime), [self.no_reason("approveProposal", 0x40F)])
        # No witness is a delegatecall with an argument missing.
        self.assertEqual(self.calls(runtime), [])

    def refused_as_a_delegatecall_before_the_address_test(self) -> bytes:
        """approveTransaction refuses one caller with DelegateCallRefused before it compares
        ADDRESS. Its call of the ADDRESS test, at 0xe8, goes to a block first: JUMPDEST CALLER
        PUSH20 EQ ISZERO PUSH2 0x01de JUMPI, then DelegateCallRefused."""
        self.assertEqual(self.runtime[0xE4:0xEC], bytes([0x5B, 0x61, 0x00, 0xEC, 0x61, 0x01, 0xDE, 0x56]))
        block = bytes([0x5B, 0x33, 0x73]) + self.VICTIM + bytes([0x14, 0x15, 0x61, 0x01, 0xDE, 0x57])
        return self.built([(0xE9, self.END.to_bytes(2, "big"))], [block + self.error(prove_runtime.DELEGATECALL)])

    def test_delegate_call_refused_is_a_reason_only_when_address_was_decided_another(self) -> None:
        # The rule: DelegateCallRefused is a reason only on a path that decided ADDRESS is not
        # the contract's own. This path compared nothing, and bans one caller under the design's
        # own error.
        runtime = self.refused_as_a_delegatecall_before_the_address_test()
        self.assertEqual(self.paths(runtime), [self.no_reason("approveTransaction", 0x410)])
        self.assertEqual(self.calls(runtime), [])

    def zero_tested_before_address(self) -> bytes:
        """approveTransaction, with its value tested and its arguments counted, refuses a zero
        networkId before it compares ADDRESS. Its call of the ADDRESS test, at 0xe8, goes to a
        block first: JUMPDEST PUSH1 4 CALLDATALOAD PUSH2 0x01de JUMPI, then ZeroArgument."""
        self.assertEqual(self.runtime[0xE4:0xEC], bytes([0x5B, 0x61, 0x00, 0xEC, 0x61, 0x01, 0xDE, 0x56]))
        block = bytes([0x5B, 0x60, 0x04, 0x35, 0x61, 0x01, 0xDE, 0x57]) + self.error(prove_runtime.ZERO)
        return self.built([(0xE9, self.END.to_bytes(2, "big"))], [block])

    def test_zero_argument_is_a_reason_only_after_the_address_test(self) -> None:
        # The rule: ZeroArgument is a reason only on a path that decided ADDRESS is the contract's
        # own. Here a delegatecall with a zero argument gets ZeroArgument where the design returns
        # DelegateCallRefused. The value and the arguments are decided by then, so the rule of the
        # two tests above does not refuse this path: this one alone does.
        p = prove_runtime
        runtime = self.zero_tested_before_address()
        call = (0x766198C1).to_bytes(4, "big") + bytes(32) + (5).to_bytes(32, "big") + (6).to_bytes(32, "big")
        self.assertEqual(p.execute(self.runtime, self.ADDRESS ^ 1, 0xBEEF, call)[:2], (False, p.REVERT_DATA[p.DELEGATECALL]))
        self.assertEqual(p.execute(runtime, self.ADDRESS ^ 1, 0xBEEF, call)[:2], (False, p.REVERT_DATA[p.ZERO]))
        self.assertEqual(self.paths(runtime), [self.no_reason("approveTransaction", 0x3FB)])
        # No witness is a delegatecall with a zero argument.
        self.assertEqual(self.calls(runtime), [])

    def refused_as_zero_before_the_zero_test(self) -> bytes:
        """approveTransaction refuses one txId with ZeroArgument, after the ADDRESS test and before
        its zero test. The ADDRESS test returns to a block: JUMPDEST PUSH1 0x24 CALLDATALOAD
        PUSH32 EQ ISZERO PUSH2 0x00ec JUMPI, then ZeroArgument."""
        self.assertEqual(self.runtime[0xE5:0xE8], bytes([0x61, 0x00, 0xEC]))
        banned = bytes.fromhex(prove_runtime.keccak256(b"the digest this runtime refuses")[2:])
        block = bytes([0x5B, 0x60, 0x24, 0x35, 0x7F]) + banned + bytes([0x14, 0x15, 0x61, 0x00, 0xEC, 0x57])
        return self.built([(0xE6, self.END.to_bytes(2, "big"))], [block + self.error(prove_runtime.ZERO)])

    def test_zero_argument_is_a_reason_only_when_an_argument_was_decided_zero(self) -> None:
        # The rule: ZeroArgument is a reason only on a path that decided one argument word zero.
        # This path decided none, and bans one txId under the design's own error.
        self.assertEqual(self.paths(self.refused_as_zero_before_the_zero_test()), [self.no_reason("approveTransaction", 0x41E)])

    def repeat_refused_before_zero(self) -> bytes:
        """approveProposal reads the slot and refuses a repeat before it tests its arguments for
        zero. Its own zero test is jumped over: PUSH2 0x01d2 JUMP at 0x1aa. The jump that follows
        the repeat test, at 0x2ae, goes to a block that tests the two argument words: JUMPDEST
        PUSH1 4 CALLDATALOAD ISZERO PUSH2 refuse JUMPI PUSH1 0x24 CALLDATALOAD PUSH2 0x02ca JUMPI
        JUMPDEST, then ZeroArgument. The other two functions pass through the block with their
        arguments tested already."""
        self.assertEqual(self.runtime[0x1A9:0x1AE], bytes([0x5B, 0x81, 0x15, 0x80, 0x61]))
        self.assertEqual(self.runtime[0x2AE:0x2B2], bytes([0x61, 0x02, 0xCA, 0x57]))
        refuse = (self.END + 16).to_bytes(2, "big")
        block = (bytes([0x5B, 0x60, 0x04, 0x35, 0x15, 0x61]) + refuse + bytes([0x57, 0x60, 0x24, 0x35, 0x61, 0x02, 0xCA, 0x57, 0x5B])
                 + self.error(prove_runtime.ZERO))
        return self.built([(0x1AA, bytes([0x61, 0x01, 0xD2, 0x56])), (0x2AF, self.END.to_bytes(2, "big"))], [block])

    def test_already_approved_is_a_reason_only_after_the_zero_test(self) -> None:
        # The rule: AlreadyApproved is a reason only on a path that decided every argument word
        # nonzero. No call can tell this runtime from the design, since no call writes a slot
        # keyed by a zero argument. The proof asks for the design's order all the same. One path
        # for a caller with code, one for a caller without.
        p = prove_runtime
        runtime = self.repeat_refused_before_zero()
        for arguments in (bytes(32) + (9).to_bytes(32, "big"), (7).to_bytes(32, "big") + bytes(32)):
            call = (0xDE5D6BBC).to_bytes(4, "big") + arguments
            self.assertEqual(p.execute(runtime, self.ADDRESS, 0xBEEF, call)[:2], (False, p.REVERT_DATA[p.ZERO]))
        self.assertEqual(self.paths(runtime), [self.no_reason("approveProposal", 0x2C9)] * 2)
        self.assertEqual(self.calls(runtime), [])

    def refused_as_a_repeat_before_the_slot_is_read(self) -> bytes:
        """A caller with code is refused one second argument with AlreadyApproved, before the
        slot is read. The jump that follows the choice of root 0, at 0x281, goes to a block:
        JUMPDEST PUSH1 0x24 CALLDATALOAD PUSH32 EQ ISZERO PUSH2 0x0288 JUMPI, then AlreadyApproved."""
        self.assertEqual(self.runtime[0x280:0x285], bytes([0x5F, 0x61, 0x02, 0x88, 0x56]))
        banned = bytes.fromhex(prove_runtime.keccak256(b"the digest this runtime refuses")[2:])
        block = bytes([0x5B, 0x60, 0x24, 0x35, 0x7F]) + banned + bytes([0x14, 0x15, 0x61, 0x02, 0x88, 0x57])
        return self.built([(0x282, self.END.to_bytes(2, "big"))], [block + self.error(prove_runtime.REPEAT)])

    def test_already_approved_is_a_reason_only_when_the_slot_was_decided_not_zero(self) -> None:
        # The rule: AlreadyApproved is a reason only on a path that read the design's slot and
        # decided the word there is not zero. These paths read nothing. One for each function.
        names = [name for name, _ in prove_runtime.APPROVE.values()]
        self.assertEqual(self.paths(self.refused_as_a_repeat_before_the_slot_is_read()), [self.no_reason(name, 0x41E) for name in names])

    def facts_never_tested(self) -> bytes:
        """The test of the caller's code facts is gone, and every caller is under root 0. At
        0x27b, ISZERO PUSH2 0x0285 JUMPI becomes POP and four JUMPDESTs."""
        self.assertEqual(self.runtime[0x27B:0x280], bytes([0x15, 0x61, 0x02, 0x85, 0x57]))
        return self.built([(0x27B, bytes([0x50, 0x5B, 0x5B, 0x5B, 0x5B]))])

    def test_already_approved_is_a_reason_only_under_the_root_the_path_decided(self) -> None:
        # The rule: the design's slot is under the root that the caller's code facts choose, so
        # AlreadyApproved is a reason only on a path that decided whether the facts are zero.
        # Here a caller without code is refused for a word under root 0. This runtime breaks a
        # second rule, of a path that records: it too must have decided the facts.
        expected = []
        for name, _ in prove_runtime.APPROVE.values():
            expected += [f"a path through {name} writes without deciding whether the caller's code facts are zero",
                         self.no_reason(name, 0x2C9)]
        self.assertEqual(self.paths(self.facts_never_tested()), expected)
        # A path that has not decided the facts is a record from neither kind of caller.
        failures = prove_runtime.prove(self.facts_never_tested(), self.ADDRESS).failures
        for name, _ in prove_runtime.APPROVE.values():
            for state in ("with", "without"):
                self.assertIn(f"no path through {name} records an approval from a caller {state} code", failures)

    def test_a_refusal_that_logs_first_fails(self) -> None:
        # The jump for calldata shorter than four bytes goes to a block that logs and then reverts
        # with no data: JUMPDEST, six PUSH0s, LOG4 PUSH0 PUSH0 REVERT. The EVM undoes the log, and
        # the call has paid for it.
        self.assertEqual(self.runtime[0x15:0x18], bytes([0x61, 0x00, 0x4A]))
        runtime = self.built([(0x16, self.END.to_bytes(2, "big"))], [bytes([0x5B] + [0x5F] * 6 + [0xA4, 0x5F, 0x5F, 0xFD])])
        self.assertEqual(prove_runtime.prove(runtime, self.ADDRESS).failures, ["a path through no function writes before it reverts at pc 0x3f0"])

    def test_a_refusal_by_invalid_fails(self) -> None:
        # The REVERT that refuses a call with value becomes INVALID, which takes the call's gas.
        self.assertEqual(self.runtime[0x0E], 0xFD)
        self.assertFailsWith(self.patched(0x0E, 0xFE), "a path through no function ends in INVALID at pc 0xe")

    def test_a_refusal_that_writes_first_fails(self) -> None:
        # In approved()'s refusal of a wallet word that is not an address, PUSH0 PUSH0 REVERT
        # becomes PUSH0 SSTORE REVERT. The call still fails, with no data, and pays for a write.
        self.assertEqual(self.runtime[0x3AD:0x3B0], bytes([0x5F, 0x5F, 0xFD]))
        self.assertEqual(prove_runtime.prove(self.patched(0x3AE, 0x55), self.ADDRESS).failures,
                         ["a path through approved writes before it reverts at pc 0x3af"])

    def test_a_concrete_call_returns_its_revert_data(self) -> None:
        p = prove_runtime
        call = (0xDE5D6BBC).to_bytes(4, "big") + (7).to_bytes(32, "big") + (9).to_bytes(32, "big")
        zeroed = call[:36] + bytes(32)
        dirty = p.GETTER.to_bytes(4, "big") + (1 << 160).to_bytes(32, "big") + call[4:]
        slot = p.concrete_slot(0xBEEF, 7, int(p.keccak256(bytes([3]) + (9).to_bytes(32, "big")), 16), 1)
        for reason, outcome in (
            (p.VALUE, p.execute(self.runtime, self.ADDRESS, 0xBEEF, call, value=1)),
            (p.SHORT, p.execute(self.runtime, self.ADDRESS, 0xBEEF, call[:3])),
            (p.UNKNOWN, p.execute(self.runtime, self.ADDRESS, 0xBEEF, bytes(4) + call[4:])),
            (p.MISSING, p.execute(self.runtime, self.ADDRESS, 0xBEEF, call[:-1])),
            (p.DIRTY, p.execute(self.runtime, self.ADDRESS, 0xBEEF, dirty)),
            (p.DELEGATECALL, p.execute(self.runtime, self.ADDRESS ^ 1, 0xBEEF, call)),
            (p.ZERO, p.execute(self.runtime, self.ADDRESS, 0xBEEF, zeroed)),
            (p.REPEAT, p.execute(self.runtime, self.ADDRESS, 0xBEEF, call, storage={slot: 1})),
        ):
            with self.subTest(reason=reason):
                self.assertEqual(outcome, (False, p.REVERT_DATA[reason], [], []))
        self.assertEqual(sorted(p.REVERT_DATA), sorted([p.VALUE, p.SHORT, p.UNKNOWN, p.MISSING, p.DIRTY, p.DELEGATECALL, p.ZERO, p.REPEAT]))
        self.assertTrue(p.execute(self.runtime, self.ADDRESS, 0xBEEF, call)[0])

    # Review 7's wrong runtimes (its M-1 and L-1 to L-3). Each refuses a call the design takes,
    # takes a call the design refuses, or does work the design does not do. Each passed the proof
    # while it did not ask why a path reverts.

    END = 0x3E6  # The length of the fixture's code, where an appended block begins.
    NOPS = bytes([0x5B] * 3)  # Three JUMPDESTs, written over a PUSH0 PUSH0 REVERT.
    VICTIM = bytes([0x11] * 20)

    def built(self, patches=(), blocks=()) -> bytes:
        """The runtime with each (pc, bytes) of `patches` written over its code, and `blocks`
        appended to the code, before the metadata."""
        code = bytearray(prove_runtime.code_region(self.runtime))
        self.assertEqual(len(code), self.END)
        for pc, data in patches:
            code[pc : pc + len(data)] = data
        return bytes(code) + b"".join(blocks) + self.runtime[self.END :]

    def gated(self, test: bytes, patches=()) -> bytes:
        """The runtime with each approve function entered through an appended block of its own:
        JUMPDEST, `test`, PUSH2 entry JUMPI PUSH0 PUSH0 REVERT. The block goes on to the function
        when `test` leaves a nonzero word on the stack, and reverts with no data when it does not."""
        patches, blocks, at = list(patches), [], self.END
        # The immediate of the dispatcher's PUSH2 for each approve function, and the entry it names.
        for immediate, entry in ((0x26, 0x4E), (0x3C, 0xBE), (0x47, 0xD1)):
            there = entry.to_bytes(2, "big")
            self.assertEqual(self.runtime[immediate : immediate + 2], there)
            patches.append((immediate, at.to_bytes(2, "big")))
            blocks.append(bytes([0x5B]) + test + bytes([0x61]) + there + bytes([0x57, 0x5F, 0x5F, 0xFD]))
            at += len(blocks[-1])
        return self.built(patches, blocks)

    def led(self, block: bytes) -> bytes:
        """The runtime with `block` run first on every call without value: the first jump, at pc
        0x08, goes to it. The block is to end by jumping on to 0x0f, where that jump went."""
        self.assertEqual(self.runtime[0x08:0x0B], bytes([0x61, 0x00, 0x0F]))
        return self.built([(0x09, self.END.to_bytes(2, "big"))], [block])

    def wrong_runtimes(self) -> dict[str, bytes]:
        p = prove_runtime
        on = bytes([0x61, 0x00, 0x0F])  # PUSH2 0x000f
        is_victim = bytes([0x5B, 0x33, 0x73]) + self.VICTIM + bytes([0x14, 0x15])  # JUMPDEST CALLER PUSH20 EQ ISZERO
        slot = p.concrete_slot(0xA77AC4E2, 0x6529, int(p.keccak256(bytes([3]) + (0xD16E57).to_bytes(32, "big")), 16), 1)
        digest = bytes.fromhex(p.keccak256(b"the digest this runtime refuses")[2:])
        network = bytes.fromhex(p.keccak256(b"the network this runtime refuses")[2:])
        return {
            # The value check moves from the top to the three approve functions: CALLVALUE ISZERO.
            "A": self.gated(bytes([0x34, 0x15]), [(0x0C, self.NOPS)]),
            # The approve functions' two refusals of short calldata are gone.
            "B": self.built([(0x36E, self.NOPS), (0x3D3, self.NOPS)]),
            # So are approved()'s refusals of short calldata and of a wallet word that is no address.
            "C": self.built([(0x397, self.NOPS), (0x3AD, self.NOPS)]),
            # The approve functions return to a block that returns a word: JUMPDEST PUSH1 0x20 PUSH0 RETURN.
            "D": self.returning_to(bytes([0x5B, 0x60, 0x20, 0x5F, 0xF3])),
            # One caller first writes memory at offset 2**32 - 1, which no block's gas pays for:
            # PUSH0 PUSH4 MSTORE.
            "E": self.led(is_victim + on + bytes([0x57, 0x5F, 0x63, 0xFF, 0xFF, 0xFF, 0xFF, 0x52]) + on + bytes([0x56])),
            # Every call first reads 500 storage slots: PUSH2 slot SLOAD POP, 500 times.
            "F": self.led(bytes([0x5B]) + b"".join(bytes([0x61]) + (0x1000 + i).to_bytes(2, "big") + bytes([0x54, 0x50])
                                                  for i in range(500)) + on + bytes([0x56])),
            # One caller is refused.
            "G": self.led(is_victim + on + bytes([0x57, 0x5F, 0x5F, 0xFD])),
            # A kill switch: once one account has approved one proposal, no one can approve.
            # PUSH32 that record's slot, SLOAD ISZERO.
            "H": self.gated(bytes([0x7F]) + slot.to_bytes(32, "big") + bytes([0x54, 0x15])),
            # A time bomb: no approvals from block 30,000,000. PUSH4 NUMBER LT.
            "I": self.gated(bytes([0x63]) + (30_000_000).to_bytes(4, "big") + bytes([0x43, 0x10])),
            # Approvals only in block 21,000,000, the first block of the witnesses. NUMBER PUSH4 EQ.
            "J": self.gated(bytes([0x43, 0x63]) + (21_000_000).to_bytes(4, "big") + bytes([0x14])),
            # No caller with 171 bytes of code, a Safe v1.4.1 proxy's length. CALLER EXTCODESIZE
            # PUSH1 171 EQ ISZERO.
            "K": self.gated(bytes([0x33, 0x3B, 0x60, 0xAB, 0x14, 0x15])),
            # One digest can never be approved. PUSH1 0x24 CALLDATALOAD PUSH32 EQ ISZERO.
            "L": self.gated(bytes([0x60, 0x24, 0x35, 0x7F]) + digest + bytes([0x14, 0x15])),
            # One network can never be approved for. PUSH1 0x04 CALLDATALOAD PUSH32 EQ ISZERO.
            "M": self.gated(bytes([0x60, 0x04, 0x35, 0x7F]) + network + bytes([0x14, 0x15])),
        }

    def test_review_7s_wrong_runtimes_fail(self) -> None:
        no_reason = "for no reason the design gives"
        expected = {
            "A": "a path through approved succeeds without the call value being zero",
            "B": "a path through approveTransaction succeeds without all 3 of its argument words being present",
            "C": "a path through approved succeeds without the wallet word being an address",
            "D": "a path through approveTransaction returns 32 bytes; an approve function returns none",
            "E": "cannot prove: memory past its first 512 bytes at pc 0x409",
            "F": "cannot prove: a second SLOAD on one path at pc 0x3ef",
            "G": f"a path through no function reverts at pc 0x405 {no_reason}",
            "H": "cannot prove: a second SLOAD on one path at pc 0x2a9",
            "I": f"a path through approveTransaction reverts at pc 0x3f4 {no_reason}",
            "J": f"a path through approveValidatorKeys reverts at pc 0x403 {no_reason}",
            "K": f"a path through approveProposal reverts at pc 0x40f {no_reason}",
            "L": f"a path through approveTransaction reverts at pc 0x413 {no_reason}",
            "M": f"a path through approveProposal reverts at pc 0x46f {no_reason}",
        }
        runtimes = self.wrong_runtimes()
        self.assertEqual(sorted(runtimes), sorted(expected))
        for name, runtime in runtimes.items():
            with self.subTest(runtime=name):
                self.assertFailsWith(runtime, expected[name])

    def test_the_other_new_checks_of_a_path_that_succeeds(self) -> None:
        runtimes = self.wrong_runtimes()
        # Each function has its own count of argument words.
        for name, words in (("approveValidatorKeys", 2), ("approveProposal", 2)):
            self.assertFailsWith(runtimes["B"], f"a path through {name} succeeds without all {words} of its argument words being present")
        self.assertFailsWith(runtimes["C"], "a path through approved succeeds without all 3 of its argument words being present")
        # A call the design refuses for a missing argument, and this runtime for a zero one.
        zero = prove_runtime.REVERT_DATA[prove_runtime.ZERO].hex()
        self.assertFailsWith(runtimes["B"], f"with data 0x{zero}; the design returns no data when an argument is missing")

    def test_a_test_of_soliditys_that_is_never_made_fails(self) -> None:
        # Review 7's A, B and C leave each test where it is and take away its refusal, so a path
        # decides the test against the call and goes on. Here the test itself is gone, written
        # over with JUMPDESTs, and no path decides it either way.
        self.assertEqual(self.runtime[0x05:0x0F].hex(), "34801561000f575f5ffd")
        self.assertEqual(self.runtime[0x363:0x371].hex(), "60608486031215610371575f5ffd")
        self.assertEqual(self.runtime[0x39D:0x3B0].hex(), "6001600160a01b03811681146103b0575f5ffd")
        for what, runtime, said, paths in (
            # CALLVALUE stays, for the POP at 0x10. All seven paths that record or answer fail.
            ("the test of the value", self.built([(0x06, bytes([0x5B] * 9))]), "succeeds without the call value being zero", 7),
            ("approveTransaction's count of its words", self.built([(0x363, bytes([0x5B] * 14))]),
             "a path through approveTransaction succeeds without all 3 of its argument words being present", 2),
            ("approved()'s test of its wallet word", self.built([(0x39D, bytes([0x5B] * 19))]),
             "a path through approved succeeds without the wallet word being an address", 1),
        ):
            with self.subTest(what=what):
                self.assertEqual(len([line for line in self.paths(runtime) if said in line]), paths)

    def test_the_witnesses_alone_refuse_four_of_them(self) -> None:
        runtimes = self.wrong_runtimes()
        last = prove_runtime.WITNESS_BLOCKS[1]
        self.assertEqual(last, 2**64 - 1)
        self.assertEqual(prove_runtime.witnesses(runtimes["A"], self.ADDRESS), ["approved() with value is not refused"])
        # The time bomb and the one good block: the calls in the second block are refused.
        late = {name: prove_runtime.witnesses(runtimes[name], self.ADDRESS) for name in ("I", "J")}
        for name, failures in late.items():
            with self.subTest(runtime=name):
                self.assertIn(f"approveProposal from a caller with no code in block {last} is refused", failures)
                self.assertNotIn("approveProposal from a caller with no code is refused", failures)
        # Outside its one block, J refuses a zero argument before the design tests it, with no data.
        zero = prove_runtime.REVERT_DATA[prove_runtime.ZERO].hex()
        self.assertIn("approveProposal with argument 1 zero is refused with no data; the design returns ZeroArgument()'s "
                      f"selector 0x{zero} when an argument is zero", late["J"])
        # The caller with a Safe proxy's length of code, in both blocks, for each function.
        refused = [line for line in prove_runtime.witnesses(runtimes["K"], self.ADDRESS) if line.endswith(" is refused")]
        self.assertEqual(len(refused), 6)
        for line in refused:
            self.assertIn("from a caller with 171 bytes of code", line)

    # The checks of a path that records or answers which no test named until now. Each runtime
    # here fails run() for one of them.

    def returning_to(self, block: bytes) -> bytes:
        """The runtime with each approve function returning to `block`, appended to the code, and
        not to its STOP."""
        for pc in (0x4F, 0xBF, 0xD2):
            self.assertEqual(self.runtime[pc], 0x61)
        return self.built([(pc + 1, self.END.to_bytes(2, "big")) for pc in (0x4F, 0xBF, 0xD2)], [block])

    def last_argument_untested(self) -> bytes:
        """approveTransaction's test of its third argument, DUP1 ISZERO, becomes PUSH0 JUMPDEST."""
        self.assertEqual(self.runtime[0xFE:0x100], bytes([0x80, 0x15]))
        return self.built([(0xFE, bytes([0x5F, 0x5B]))])

    def test_a_zero_argument_that_is_taken_fails(self) -> None:
        # The path that records has not decided the third argument nonzero, and neither has the
        # refusal of a repeat. Twice: for a caller without code and for one with.
        self.assertEqual(self.paths(self.last_argument_untested()), [
            "a path through approveTransaction writes without calldata word 68 being nonzero",
            self.no_reason("approveTransaction", 0x2C9)] * 2)

    def test_a_repeat_that_is_taken_fails(self) -> None:
        # The SLOAD of the repeat test becomes ISZERO, so no path reads the design's slot.
        self.assertEqual(self.runtime[0x2A9], 0x54)
        expected = []
        for name, _ in prove_runtime.APPROVE.values():
            expected += [f"a path through {name} writes without the word at the design's slot being zero",
                         self.no_reason(name, 0x2C9)] * 2
        self.assertEqual(self.paths(self.patched(0x2A9, 0x15)), expected)

    def test_a_second_store_or_a_second_log_fails(self) -> None:
        # Each approve function returns to a block that stores or logs once more and stops:
        # JUMPDEST PUSH0 PUSH0 SSTORE STOP, or JUMPDEST, six PUSH0s, LOG4 STOP. The first store
        # and the first log are the design's.
        names = [name for name, _ in prove_runtime.APPROVE.values()]
        for block, said in (
            (bytes([0x5B, 0x5F, 0x5F, 0x55, 0x00]), "makes 2 SSTOREs, not one"),
            (bytes([0x5B] + [0x5F] * 6 + [0xA4, 0x00]), "emits 2 logs, not one LOG4"),
        ):
            with self.subTest(said=said):
                self.assertEqual(self.paths(self.returning_to(block)), [f"a path through {name} {said}" for name in names for _ in range(2)])
        # The concrete calls: each of the 36 recording calls stores or logs the design's first,
        # and one thing more.
        for block, said in (
            (bytes([0x5B, 0x5F, 0x5F, 0x55, 0x00]), "does not store the design's word at the design's slot"),
            (bytes([0x5B] + [0x5F] * 6 + [0xA4, 0x00]), "does not log the design's event"),
        ):
            with self.subTest(said=said):
                failures = self.calls(self.returning_to(block))
                self.assertEqual(len(failures), 36)
                for line in failures:
                    self.assertTrue(line.endswith(said), line)

    def test_an_event_without_a_record_fails(self) -> None:
        # The refusal of a repeat becomes an event and a STOP. At 0x2b2: PUSH2 block JUMP. The
        # block: JUMPDEST, six PUSH0s, LOG4 STOP. The path logs and does not store, and it is
        # held to each check of a path that records.
        self.assertEqual(self.runtime[0x2B2:0x2B5], bytes([0x60, 0x40, 0x51]))
        block = bytes([0x5B] + [0x5F] * 6 + [0xA4, 0x00])
        failures = self.paths(self.built([(0x2B2, bytes([0x61]) + self.END.to_bytes(2, "big") + bytes([0x56]))], [block]))
        for name, _ in prove_runtime.APPROVE.values():
            self.assertEqual(failures.count(f"a path through {name} makes 0 SSTOREs, not one"), 2)
        self.assertFalse([line for line in failures if "without recording" in line])

    def test_an_event_with_no_data_fails(self) -> None:
        # The SUB that gives the length of the event's data becomes LT, and the length zero.
        self.assertEqual(self.runtime[0x338:0x33B], bytes([0x03, 0x90, 0xA4]))
        names = [name for name, _ in prove_runtime.APPROVE.values()]
        self.assertEqual(self.paths(self.patched(0x338, 0x10)),
                         [f"a path through {name} logs data of 0 bytes, not one word" for name in names for _ in range(2)])

    def test_an_event_with_two_words_of_data_fails(self) -> None:
        # DUP1 SWAP2 SUB SWAP1 LOG4 logs from the pointer to the end of the data. It becomes PUSH2
        # block JUMP JUMPDEST, and the block logs 64 bytes from the pointer and jumps back:
        # JUMPDEST SWAP1 POP PUSH1 0x40 SWAP1 LOG4 PUSH2 0x033a JUMP.
        self.assertEqual(self.runtime[0x336:0x33B], bytes([0x80, 0x91, 0x03, 0x90, 0xA4]))
        block = bytes([0x5B, 0x90, 0x50, 0x60, 0x40, 0x90, 0xA4, 0x61, 0x03, 0x3A, 0x56])
        runtime = self.built([(0x336, bytes([0x61]) + self.END.to_bytes(2, "big") + bytes([0x56, 0x5B]))], [block])
        names = [name for name, _ in prove_runtime.APPROVE.values()]
        self.assertEqual(self.paths(runtime),
                         [f"a path through {name} logs data of 64 bytes, not one word" for name in names for _ in range(2)])

    def test_a_slot_a_word_and_data_that_sort_above_the_designs_fail(self) -> None:
        # The tool holds a term as a tuple and compares it with the design's for equality. A check
        # that compared by order would pass every wrong term on one side of the design's. Each
        # opcode planted here makes a term that Python sorts above the design's, where the plants
        # of the tests around this one make terms that sort below. (pc, the opcode there, the
        # opcode planted, what each of the six paths that record says, and its other failures.)
        for pc, was, byte, said, others in (
            # The CALLER whose word is hashed into the slot becomes NUMBER. The word read is no
            # longer the design's, and neither is the reason of the refusal of a repeat.
            (0x289, 0x33, 0x43, "writes slot ", 12),
            # The AND that masks the block number becomes OR.
            (0x2F8, 0x16, 0x17, "not the block number with the caller's code facts above it", 0),
            # The AND that masks the event's data becomes OR.
            (0x307, 0x16, 0x17, "not the caller's code facts", 0),
        ):
            with self.subTest(pc=hex(pc)):
                self.assertEqual(self.runtime[pc], was)
                failures = self.paths(self.patched(pc, byte))
                self.assertEqual((sum(said in line for line in failures), len(failures)), (6, 6 + others))

    def getter_that_stores(self) -> bytes:
        """Two of approved()'s three POPs, at 0x9d, become SSTORE JUMPDEST: it answers, and it writes."""
        self.assertEqual(self.runtime[0x9D:0xA0], bytes([0x50, 0x50, 0x50]))
        return self.built([(0x9D, bytes([0x55, 0x5B]))])

    def getter_that_logs(self) -> bytes:
        """approved() is entered through a block that logs: JUMPDEST, six PUSH0s, LOG4 PUSH2 0x0063
        JUMP. It answers after a log, and its two refusals come after one too."""
        self.assertEqual(self.runtime[0x30:0x33], bytes([0x61, 0x00, 0x63]))
        return self.built([(0x31, self.END.to_bytes(2, "big"))], [bytes([0x5B] + [0x5F] * 6 + [0xA4, 0x61, 0x00, 0x63, 0x56])])

    def test_a_getter_that_writes_fails(self) -> None:
        self.assertEqual(self.paths(self.getter_that_stores()), ["a path through approved writes state"])
        self.assertEqual(self.paths(self.getter_that_logs()), [
            "a path through approved writes state",
            "a path through approved writes before it reverts at pc 0x3af",
            "a path through approved writes before it reverts at pc 0x399",
        ])

    def test_a_getter_that_returns_two_words_fails(self) -> None:
        # The PUSH1 0x20 that ends approved()'s return data becomes PUSH1 0x40.
        self.assertEqual(self.runtime[0xB3:0xB5], bytes([0x60, 0x20]))
        self.assertEqual(self.paths(self.patched(0xB4, 0x40)), ["a path through approved does not return one word"])

    def test_a_getter_that_returns_less_than_a_word_fails(self) -> None:
        # The same PUSH1 0x20 becomes PUSH1 0x1f, and PUSH1 0.
        self.assertEqual(self.runtime[0xB3:0xB5], bytes([0x60, 0x20]))
        for length in (0x1F, 0x00):
            with self.subTest(length=length):
                self.assertEqual(self.paths(self.patched(0xB4, length)), ["a path through approved does not return one word"])

    def test_a_getter_that_never_answers_fails(self) -> None:
        # approved()'s RETURN becomes REVERT: no path through it succeeds.
        self.assertEqual(self.runtime[0xBD], 0xF3)
        runtime = self.patched(0xBD, 0xFD)
        self.assertEqual(self.paths(runtime), [self.no_reason("approved", 0xBD)])
        self.assertFailsWith(runtime, "no path through approved() returns")
        # The RETURN becomes STOP: the path succeeds and returns nothing at all.
        self.assertEqual(self.paths(self.patched(0xBD, 0x00)), ["a path through approved does not return one word"])

    # The concrete calls, each held by a test of witnesses() alone (review 7's N-1). Each runtime
    # here has one fault, and witnesses() reports that fault and nothing else.

    def test_the_witnesses_alone_report_a_repeat_that_is_taken(self) -> None:
        # The SLOAD of the repeat test becomes ISZERO: the test reads no storage and passes.
        self.assertEqual(self.runtime[0x2A9], 0x54)
        failures = self.calls(self.patched(0x2A9, 0x15))
        # Three functions, six kinds of caller, two blocks.
        self.assertEqual(len(failures), 36)
        for line in failures:
            self.assertRegex(line, r"^a repeat of approve\w+ from a caller with .+ is not refused$")

    def test_the_witnesses_alone_report_a_repeat_that_is_taken_in_a_later_block(self) -> None:
        # A repeat is refused in the block of its record and taken in any later one, and the
        # witnesses repeat a call one block later. At 0x2ad, ISZERO PUSH2 0x02ca JUMPI becomes
        # PUSH2 block JUMP. The block: JUMPDEST DUP1 ISZERO PUSH2 new JUMPI PUSH8 2**64 - 1 AND
        # NUMBER EQ PUSH2 same JUMPI PUSH2 0x02ca JUMP. new: JUMPDEST POP PUSH2 0x02ca JUMP.
        # same: JUMPDEST and AlreadyApproved's refusal.
        self.assertEqual(self.runtime[0x2AD:0x2B2], bytes([0x15, 0x61, 0x02, 0xCA, 0x57]))
        record = bytes([0x61, 0x02, 0xCA, 0x56])
        new, same = self.END + 27, self.END + 33
        block = (bytes([0x5B, 0x80, 0x15, 0x61]) + new.to_bytes(2, "big") + bytes([0x57, 0x67]) + bytes([0xFF] * 8)
                 + bytes([0x16, 0x43, 0x14, 0x61]) + same.to_bytes(2, "big") + bytes([0x57]) + record
                 + bytes([0x5B, 0x50]) + record + bytes([0x5B]) + self.error(prove_runtime.REPEAT))
        failures = self.calls(self.built([(0x2AD, bytes([0x61]) + self.END.to_bytes(2, "big") + bytes([0x56, 0x5B]))], [block]))
        self.assertEqual(len(failures), 36)
        for line in failures:
            self.assertRegex(line, r"^a repeat of approve\w+ from a caller with .+ is not refused$")

    def test_the_witnesses_alone_report_value_that_is_taken(self) -> None:
        # The top's refusal of value is gone: three JUMPDESTs.
        self.assertEqual(self.calls(self.built([(0x0C, self.NOPS)])), [
            "approveTransaction with value is not refused",
            "approveValidatorKeys with value is not refused",
            "approveProposal with value is not refused",
            "approved() with value is not refused",
        ])

    def test_the_witnesses_alone_report_a_delegatecall_that_is_taken(self) -> None:
        # The EQ of the ADDRESS test becomes OR, which is never zero.
        self.assertEqual(self.runtime[0x20A], 0x14)
        names = [name for name, _ in prove_runtime.APPROVE.values()]
        self.assertEqual(self.calls(self.patched(0x20A, 0x17)), [f"{name} at another address is not refused" for name in names])

    def test_the_witnesses_alone_report_an_approve_call_without_its_last_byte_that_is_taken(self) -> None:
        # The refusal of a decoder is gone: of three argument words at 0x36e, or of two at 0x3d3.
        for pc, lines in (
            (0x36E, ["approveTransaction without its last byte is not refused"]),
            (0x3D3, ["approveValidatorKeys without its last byte is not refused", "approveProposal without its last byte is not refused"]),
        ):
            with self.subTest(pc=pc):
                self.assertEqual(self.runtime[pc : pc + 3], bytes([0x5F, 0x5F, 0xFD]))
                self.assertEqual(self.calls(self.built([(pc, self.NOPS)])), lines)

    def test_the_witnesses_alone_report_a_call_of_approved_without_its_last_byte_that_is_taken(self) -> None:
        # The refusal of approved()'s decoder, at 0x397, is gone.
        self.assertEqual(self.runtime[0x397:0x39A], bytes([0x5F, 0x5F, 0xFD]))
        self.assertEqual(self.calls(self.built([(0x397, self.NOPS)])), ["approved() without its last byte is not refused"])

    def test_the_witnesses_alone_report_a_wallet_word_that_is_taken(self) -> None:
        self.assertEqual(self.runtime[0x3AD:0x3B0], bytes([0x5F, 0x5F, 0xFD]))
        self.assertEqual(self.calls(self.built([(0x3AD, self.NOPS)])), ["approved() with a wallet word that is not an address is not refused"])

    def test_the_witnesses_alone_report_a_fifth_selector_that_is_taken(self) -> None:
        # The dispatcher's last three comparisons move to a block that ends by jumping to
        # approved() and not to the revert: a selector that is none of the four runs approved().
        block = bytes([0x5B]) + self.runtime[0x29:0x4A] + bytes([0x61, 0x00, 0x63, 0x56])
        runtime = self.built([(0x29, bytes([0x61]) + self.END.to_bytes(2, "big") + bytes([0x56]))], [block])
        self.assertEqual(self.calls(runtime), ["a call of a fifth selector is not refused"])

    def test_the_witnesses_alone_report_short_calldata_that_is_taken(self) -> None:
        # The jump for calldata shorter than four bytes goes to a block that stops: JUMPDEST STOP.
        self.assertEqual(self.runtime[0x15:0x18], bytes([0x61, 0x00, 0x4A]))
        runtime = self.built([(0x16, self.END.to_bytes(2, "big"))], [bytes([0x5B, 0x00])])
        self.assertEqual(self.calls(runtime), ["a call with three bytes of calldata is not refused"])

    def test_the_witnesses_alone_report_a_zero_in_the_last_argument(self) -> None:
        self.assertEqual(self.calls(self.last_argument_untested()), ["approveTransaction with argument 2 zero is not refused"])

    def test_the_witnesses_alone_report_a_wrong_word_event_or_answer(self) -> None:
        # One fault at a time, and what each of the 36 recording calls says of it: three
        # functions, six kinds of caller, two blocks.
        returns = self.wrong_runtimes()["D"]
        for what, runtime, said in (
            ("NUMBER made CALLVALUE in the word", self.patched(0x2EE, 0x34), "does not store the design's word at the design's slot"),
            ("CALLER made ADDRESS in the event", self.patched(0x30E, 0x30), "does not log the design's event"),
            ("the approve functions return a word", returns, "returns data"),
            ("the getter's AND made OR", self.patched(self.GETTER_AND, 0x17), "approved() does not answer for"),
            ("the getter stores", self.getter_that_stores(), "approved() does not answer for"),
            ("the getter logs", self.getter_that_logs(), "approved() does not answer for"),
        ):
            with self.subTest(what=what):
                failures = self.calls(runtime)
                self.assertEqual(len(failures), 36)
                for line in failures:
                    self.assertIn(said, line)
        self.assertEqual((self.runtime[0x2EE], self.runtime[0x30E]), (0x43, 0x33))

    def test_the_witnesses_alone_report_each_kind_of_caller_that_is_refused(self) -> None:
        # Each approve function refuses a caller whose code has one length: CALLER EXTCODESIZE
        # PUSH2 length EQ ISZERO. The six kinds of caller have six lengths.
        lengths = [len(code) for _, code in prove_runtime.WITNESS_CODES]
        self.assertEqual(lengths, [0, 6, 23, 1, 171, 24_576])
        for label, code in prove_runtime.WITNESS_CODES:
            with self.subTest(caller=label):
                failures = self.calls(self.gated(bytes([0x33, 0x3B, 0x61]) + len(code).to_bytes(2, "big") + bytes([0x14, 0x15])))
                refused = [line for line in failures if line.endswith(" is refused")]
                # Three functions, two blocks.
                self.assertEqual(len(refused), 6)
                for line in refused:
                    self.assertIn(f" from a caller with {label}", line)

    def test_the_witnesses_call_from_addresses_of_more_than_64_bits(self) -> None:
        # approved() refuses a wallet word of more than 64 bits: the mask of its address test is
        # 64 bits long, PUSH1 0x40 for PUSH1 0xa0. Or it refuses a reader whose address has more
        # than 64 bits: it is entered through a block, JUMPDEST CALLER PUSH1 0x40 SHR ISZERO
        # PUSH2 0x0063 JUMPI PUSH0 PUSH0 REVERT. The witnesses' caller and their reader have
        # longer addresses, so approved() answers for none of the 36 records.
        self.assertEqual(self.runtime[0x3A1:0x3A3], bytes([0x60, 0xA0]))
        self.assertEqual(self.runtime[0x30:0x33], bytes([0x61, 0x00, 0x63]))
        block = bytes([0x5B, 0x33, 0x60, 0x40, 0x1C, 0x15, 0x61, 0x00, 0x63, 0x57, 0x5F, 0x5F, 0xFD])
        for what, runtime in (
            ("the wallet", self.patched(0x3A2, 0x40)),
            ("the reader", self.built([(0x31, self.END.to_bytes(2, "big"))], [block])),
        ):
            with self.subTest(what=what):
                failures = self.calls(runtime)
                self.assertEqual(len(failures), 36)
                for line in failures:
                    self.assertIn("approved() does not answer for", line)

    def test_a_concrete_call_the_tool_cannot_run_fails_the_proof(self) -> None:
        # No runtime here passes run() and has a concrete call the tool cannot run: the two run
        # the same opcodes within the same bounds. So the calls are put out of reach by hand, and
        # prove() must say so and not pass.
        def cannot(runtime: bytes, address: int) -> list[str]:
            raise prove_runtime.Unsupported("a concrete call ran more than 400 instructions")

        tool, real = prove_runtime, prove_runtime.witnesses
        tool.witnesses = cannot
        try:
            failures = tool.prove(self.runtime, self.ADDRESS).failures
        finally:
            tool.witnesses = real
        self.assertEqual(failures, ["cannot prove: a concrete call failed: a concrete call ran more than 400 instructions"])

    # What a path has decided, and what the tool refuses to run. Each test is of the symbolic run
    # alone or of a concrete call alone: prove() makes both, and either can report what the
    # other misses.

    def test_a_comparison_a_path_has_settled_is_not_asked_again(self) -> None:
        # approved() is entered through a block that compares the selector once more, with the
        # third function's, and sends a match to the no-data revert at 0x4a: JUMPDEST DUP1 PUSH4
        # selector EQ PUSH2 0x004a JUMPI PUSH2 0x0063 JUMP. The path has found the selector equal
        # to approved()'s, so the comparison is false, and the revert is on no path.
        third = self.runtime[0x36:0x3A]
        self.assertEqual(self.runtime[0x30:0x36], bytes([0x61, 0x00, 0x63, 0x57, 0x80, 0x63]))
        self.assertIn(int.from_bytes(third, "big"), prove_runtime.APPROVE)
        block = bytes([0x5B, 0x80, 0x63]) + third + bytes([0x14, 0x61, 0x00, 0x4A, 0x57, 0x61, 0x00, 0x63, 0x56])
        runtime = self.built([(0x31, self.END.to_bytes(2, "big"))], [block])
        self.assertEqual(self.paths(runtime), [])
        self.assertEqual(self.calls(runtime), [])

    # What leaves on the stack an EQ of a term that each approve path has pinned with a term
    # that it has not.
    BEHIND = {
        # ADDRESS PUSH1 4 CALLDATALOAD EQ: the contract's own address and the networkId.
        "the networkId": bytes([0x30, 0x60, 0x04, 0x35, 0x14]),
        # PUSH1 4 CALLDATALOAD ADDRESS EQ: the same two, the other way round.
        "the networkId, pushed first": bytes([0x60, 0x04, 0x35, 0x30, 0x14]),
        # PUSH0 CALLDATALOAD PUSH1 224 SHR PUSH1 36 CALLDATALOAD PUSH4 0xffffffff AND EQ: the
        # selector and the low 32 bits of the second argument.
        "the second argument": bytes([0x5F, 0x35, 0x60, 0xE0, 0x1C, 0x60, 0x24, 0x35, 0x63, 0xFF, 0xFF, 0xFF, 0xFF, 0x16, 0x14]),
    }

    def write_behind_a_comparison(self, which: str) -> bytes:
        """Each approve function returns to an appended block and not to its STOP: JUMPDEST, the
        comparison BEHIND[which], PUSH2 hidden JUMPI STOP, and at hidden JUMPDEST PUSH1 1 PUSH0
        SSTORE STOP. A second write sits behind a comparison of a term the path has pinned with a
        term it has not."""
        test = self.BEHIND[which]
        hidden = (self.END + len(test) + 6).to_bytes(2, "big")
        return self.returning_to(bytes([0x5B]) + test + bytes([0x61]) + hidden + bytes([0x57, 0x00, 0x5B, 0x60, 0x01, 0x5F, 0x55, 0x00]))

    def test_a_write_behind_a_comparison_of_a_pinned_term_with_another_term_fails(self) -> None:
        # Review 7's N-9. Each approve path has pinned ADDRESS and the selector. An EQ of one of
        # them with a term the path has not pinned is undecided, so the tool forks and finds the
        # second write. A tool that took a pinned term to differ from every other term would
        # never look behind the comparison. No concrete call of the witnesses reaches the write.
        p = prove_runtime
        # approveProposal, with the contract's address as networkId and its own selector as id.
        call = (0xDE5D6BBC).to_bytes(4, "big") + self.ADDRESS.to_bytes(32, "big") + (0xDE5D6BBC).to_bytes(32, "big")
        self.assertIn(0xDE5D6BBC, p.APPROVE)
        succeeded, _, stores, logs = p.execute(self.runtime, self.ADDRESS, 0xBEEF, call)
        self.assertEqual((succeeded, len(stores), len(logs)), (True, 1, 1))
        for which in self.BEHIND:
            with self.subTest(behind=which):
                runtime = self.write_behind_a_comparison(which)
                self.assertEqual(self.paths(runtime), [f"a path through {name} makes 2 SSTOREs, not one"
                                                       for name in self.NAMES for _ in range(2)])
                self.assertEqual(self.calls(runtime), [])
                # A call does reach the write: that one stores twice, and logs once as before.
                succeeded, _, twice, logged = p.execute(runtime, self.ADDRESS, 0xBEEF, call)
                self.assertEqual((succeeded, twice, logged), (True, stores + [(0, 1)], logs))

    def test_one_wallet_that_approved_refuses_fails(self) -> None:
        # approved() returns from its decoder to a block that sends one wallet to the no-data
        # revert at 0x4a: JUMPDEST, the wallet word, PUSH20 EQ PUSH2 0x004a JUMPI PUSH2 0x0071
        # JUMP. The word is read as the call gives it, PUSH1 4 CALLDATALOAD, or with the mask of
        # an address over it, PUSH1 1 PUSH1 1 PUSH1 0xa0 SHL SUB AND. The path has found the two
        # forms equal to each other, and that settles neither against a third value. No witness
        # asks about this wallet.
        self.assertEqual(self.runtime[0x67:0x6A], bytes([0x61, 0x00, 0x71]))
        read, mask = bytes([0x60, 0x04, 0x35]), bytes([0x60, 0x01, 0x60, 0x01, 0x60, 0xA0, 0x1B, 0x03, 0x16])
        for what, word in (("as the call gives it", read), ("masked", read + mask)):
            with self.subTest(word=what):
                block = bytes([0x5B]) + word + bytes([0x73]) + self.VICTIM + bytes([0x14, 0x61, 0x00, 0x4A, 0x57, 0x61, 0x00, 0x71, 0x56])
                runtime = self.built([(0x68, self.END.to_bytes(2, "big"))], [block])
                self.assertEqual(self.paths(runtime), [self.no_reason("approved", 0x4D)])
                self.assertEqual(self.calls(runtime), [])

    # Hand-assembled programs, each followed by an empty metadata length.
    UNDERFLOWS = (
        ("POP", bytes([0x50, 0x00]), 0x0),
        ("DUP1", bytes([0x80, 0x00]), 0x0),
        ("PUSH0 DUP2", bytes([0x5F, 0x81, 0x00]), 0x1),
        ("PUSH0 SWAP1", bytes([0x5F, 0x90, 0x00]), 0x1),
        ("PUSH0 PUSH0 SWAP2", bytes([0x5F, 0x5F, 0x91, 0x00]), 0x2),
    )
    # PUSH0 DUP1 STOP and PUSH0 PUSH0 SWAP1 STOP have the stack they need, and so have DUP16
    # after 16 words and SWAP16 after 17.
    ENOUGH = (bytes([0x5F, 0x80, 0x00]), bytes([0x5F, 0x5F, 0x90, 0x00]),
              bytes([0x5F] * 16 + [0x8F, 0x00]), bytes([0x5F] * 17 + [0x9F, 0x00]))

    def test_what_the_symbolic_run_refuses_to_run(self) -> None:
        other = "of an account other than the caller"
        more = "EXTCODECOPY of more than the code's first 32 bytes"
        programs = [(what, code, f"stack underflow at pc {pc:#x}") for what, code, pc in self.UNDERFLOWS] + [
            ("code that runs off its end: JUMPDEST", bytes([0x5B]), "execution left the code region at pc 0x1"),
            ("ORIGIN", bytes([0x32, 0x00]), "opcode 0x32 at pc 0x0 is outside the reviewed allowlist"),
            ("PUSH0 CALLDATALOAD CALLDATALOAD", bytes([0x5F, 0x35, 0x35, 0x00]), "CALLDATALOAD at a symbolic offset at pc 0x2"),
            ("PUSH0 CALLDATALOAD MLOAD", bytes([0x5F, 0x35, 0x51, 0x00]), "memory at a symbolic offset or length at pc 0x2"),
            # The terms of ADDRESS and NUMBER sort on either side of CALLER's.
            ("ADDRESS EXTCODESIZE", bytes([0x30, 0x3B, 0x00]), f"EXTCODESIZE {other} at pc 0x1"),
            ("NUMBER EXTCODESIZE", bytes([0x43, 0x3B, 0x00]), f"EXTCODESIZE {other} at pc 0x1"),
            # EXTCODECOPY takes the account, the memory offset, the code offset and the length.
            ("no bytes of ADDRESS's code", bytes([0x5F, 0x5F, 0x5F, 0x30, 0x3C, 0x00]), f"EXTCODECOPY {other} at pc 0x4"),
            ("no bytes of NUMBER's code", bytes([0x5F, 0x5F, 0x5F, 0x43, 0x3C, 0x00]), f"EXTCODECOPY {other} at pc 0x4"),
            ("32 bytes of the caller's code from offset 1", bytes([0x60, 0x20, 0x60, 0x01, 0x5F, 0x33, 0x3C, 0x00]), f"{more} at pc 0x6"),
            ("32 bytes from an offset the call gives", bytes([0x60, 0x20, 0x5F, 0x35, 0x5F, 0x33, 0x3C, 0x00]), f"{more} at pc 0x6"),
            ("a length the call gives", bytes([0x5F, 0x35, 0x5F, 0x5F, 0x33, 0x3C, 0x00]), f"{more} at pc 0x5"),
            ("33 bytes of the caller's code", bytes([0x60, 0x21, 0x5F, 0x5F, 0x33, 0x3C, 0x00]), f"{more} at pc 0x5"),
            # A jump to what is no JUMPDEST, or to where the call says. A JUMPI is refused for
            # its target whether or not it jumps.
            ("PUSH0 JUMP", bytes([0x5F, 0x56]), "a jump to 0 at pc 0x1"),
            ("PUSH0 CALLDATALOAD JUMP", bytes([0x5F, 0x35, 0x56]), "a jump to ('cd', 0) at pc 0x2"),
            ("PUSH0 CALLDATALOAD PUSH0 JUMPI", bytes([0x5F, 0x35, 0x5F, 0x57, 0x00]), "a jump to 0 at pc 0x3"),
            ("PUSH0 PUSH0 JUMPI", bytes([0x5F, 0x5F, 0x57, 0x00]), "a jump to 0 at pc 0x2"),
            ("PUSH1 1 PUSH0 CALLDATALOAD JUMPI", bytes([0x60, 0x01, 0x5F, 0x35, 0x57, 0x00]), "a jump to ('cd', 0) at pc 0x4"),
        ]
        for what, code, message in programs:
            with self.subTest(program=what):
                with self.assertRaises(prove_runtime.Unsupported) as raised:
                    prove_runtime.run(code + bytes(2), self.ADDRESS)
                self.assertEqual(str(raised.exception), message)
        # The first 32 bytes of the caller's code are within what the run takes.
        for code in self.ENOUGH + (bytes([0x60, 0x20, 0x5F, 0x5F, 0x33, 0x3C, 0x00]),):
            self.assertEqual(prove_runtime.run(code + bytes(2), self.ADDRESS).paths, 1)

    def test_what_a_concrete_call_refuses_to_run(self) -> None:
        def call(code: bytes, caller: int = 0xBEEF):
            return prove_runtime.execute(code + bytes(2), self.ADDRESS, caller, b"")

        other = "of an account other than the caller"
        programs = [(what, code, 0xBEEF, "stack underflow in a concrete call") for what, code, _ in self.UNDERFLOWS] + [
            ("code that runs off its end: JUMPDEST", bytes([0x5B]), 0xBEEF, "a concrete call left the code region at pc 0x1"),
            ("ORIGIN", bytes([0x32, 0x00]), 0xBEEF, "opcode 0x32 at pc 0x0 is outside the reviewed allowlist"),
            # A caller with a lower address than the contract's, and one with a higher.
            ("ADDRESS EXTCODESIZE", bytes([0x30, 0x3B, 0x00]), 0xBEEF, f"EXTCODESIZE {other}"),
            ("ADDRESS EXTCODESIZE", bytes([0x30, 0x3B, 0x00]), 2**160 - 1, f"EXTCODESIZE {other}"),
            ("no bytes of ADDRESS's code", bytes([0x5F, 0x5F, 0x5F, 0x30, 0x3C, 0x00]), 0xBEEF, f"EXTCODECOPY {other}"),
            ("no bytes of ADDRESS's code", bytes([0x5F, 0x5F, 0x5F, 0x30, 0x3C, 0x00]), 2**160 - 1, f"EXTCODECOPY {other}"),
            # PUSH0 PUSH2 481 MSTORE: the word ends at byte 513.
            ("a word of memory at offset 481", bytes([0x5F, 0x61, 0x01, 0xE1, 0x52, 0x00]), 0xBEEF,
             "a concrete call used memory past its first 512 bytes"),
        ]
        for what, code, caller, message in programs:
            with self.subTest(program=what, caller=caller):
                with self.assertRaises(prove_runtime.Unsupported) as raised:
                    call(code, caller)
                self.assertEqual(str(raised.exception), message)
        # Within what a call may do: the stack these need, a word of memory that ends at byte
        # 512, and no bytes returned from offset 2**255, which are no memory at all.
        nothing = bytes([0x5F, 0x7F]) + (1 << 255).to_bytes(32, "big") + bytes([0xF3])
        for code in self.ENOUGH + (bytes([0x5F, 0x61, 0x01, 0xE0, 0x52, 0x00]), nothing):
            self.assertEqual(call(code), (True, b"", [], []))
        # INVALID, and a jump to what is no JUMPDEST, end a call as the EVM ends it: it fails
        # with no data. PUSH0 JUMP, and PUSH1 1 PUSH0 JUMPI.
        for code in (bytes([0xFE]), bytes([0x5F, 0x56]), bytes([0x60, 0x01, 0x5F, 0x57, 0x00])):
            self.assertEqual(call(code), (False, b"", [], []))

    # The bounds that stand in for a model of gas, and that keep the tool's own work small.

    REVIEWED = (
        ("approveTransaction", "records for a caller with code", 338),
        ("approveTransaction", "records for a caller without code", 337),
        ("approveValidatorKeys", "records for a caller with code", 293),
        ("approveValidatorKeys", "records for a caller without code", 292),
        ("approveProposal", "records for a caller with code", 298),
        ("approveProposal", "records for a caller without code", 297),
        ("approved", "answers", 142),
    )
    LONGEST_REFUSAL = {"approveTransaction": 292, "approveValidatorKeys": 248, "approveProposal": 253, "approved": 65, "no function": 43}
    KECCAK = bytes([0x61, 0x02, 0x00, 0x5F, 0x20, 0x50])  # PUSH2 0x0200 PUSH0 KECCAK256 POP: a hash of 512 bytes.

    def test_the_counts_are_the_deployed_codes(self) -> None:
        result = prove_runtime.run(self.runtime, self.ADDRESS)
        table = {(name, ending): count for name, ending, count in self.REVIEWED}
        table.update({(name, "refuses"): count for name, count in self.LONGEST_REFUSAL.items()})
        self.assertEqual(prove_runtime.STEPS, table)
        measured: dict = {}
        for name, ending, steps, _ in result.work:
            measured.setdefault((name, ending), []).append(steps)
        self.assertEqual(len(result.work), result.paths)
        # One path for each way to record or answer, and the longest refusal of each function.
        self.assertEqual({key: max(counts) for key, counts in measured.items()}, table)
        for name, ending, _ in self.REVIEWED:
            self.assertEqual(len(measured[(name, ending)]), 1)
        # The refusal the tool's docstring names: approveTransaction's, of a missing argument.
        self.assertEqual(min(measured[("approveTransaction", "refuses")]), 46)
        self.assertEqual(prove_runtime.check_work(result), [])

    def test_more_work_on_every_path_fails_the_counts(self) -> None:
        # Review 7's N-3. Each runtime means what the deployed code means on every path, and
        # every concrete call passes. Only the counts fail it. The first hashes 512 bytes 13
        # times at the start of every call without value. The second reads the length of the
        # caller's code 17 times there: CALLER EXTCODESIZE POP.
        on = bytes([0x61, 0x00, 0x0F, 0x56])  # PUSH2 0x000f JUMP
        for what, block, added in (
            ("13 hashes", bytes([0x5B]) + self.KECCAK * 13 + on, 55),
            ("17 reads of the caller's code length", bytes([0x5B]) + bytes([0x33, 0x3B, 0x50]) * 17 + on, 54),
        ):
            with self.subTest(what=what):
                runtime = self.led(block)
                self.assertEqual(self.paths(runtime), [])
                self.assertEqual(self.calls(runtime), [])
                failures = prove_runtime.prove(runtime, self.ADDRESS).failures
                # The seven paths that succeed, and ten refusals: two for each function and two
                # that reach none.
                self.assertEqual(len(failures), 17)
                for name, ending, count in self.REVIEWED:
                    self.assertIn(f"a path through {name} that {ending} runs {count + added} instructions; "
                                  f"the reviewed runtime's runs {count}", failures)
                self.assertEqual(sum("before it reverts" in line for line in failures), 10)

    def test_more_work_in_approved_fails_the_counts(self) -> None:
        # Review 7's N-3: approved() first hashes 512 bytes 63 times. It answers as before.
        self.assertEqual(self.runtime[0x30:0x33], bytes([0x61, 0x00, 0x63]))
        runtime = self.built([(0x31, self.END.to_bytes(2, "big"))], [bytes([0x5B]) + self.KECCAK * 63 + bytes([0x61, 0x00, 0x63, 0x56])])
        self.assertEqual(self.paths(runtime), [])
        self.assertEqual(self.calls(runtime), [])
        over = "the reviewed runtime's longest refusal there runs 65"
        self.assertEqual(prove_runtime.prove(runtime, self.ADDRESS).failures, [
            "a path through approved that answers runs 397 instructions; the reviewed runtime's runs 142",
            f"a path through approved runs 320 instructions before it reverts at pc 0x3af; {over}",
            f"a path through approved runs 306 instructions before it reverts at pc 0x399; {over}",
        ])

    def test_fewer_instructions_fail_the_counts_too(self) -> None:
        # The value test without its DUP1 and POP: CALLVALUE ISZERO PUSH2 0x0010 JUMPI PUSH0 PUSH0
        # REVERT and three JUMPDESTs. Every path runs two instructions fewer and means the same.
        # The counts are the reviewed runtime's own, so a path that succeeds must be read again.
        self.assertEqual(self.runtime[0x05:0x11], bytes([0x34, 0x80, 0x15, 0x61, 0x00, 0x0F, 0x57, 0x5F, 0x5F, 0xFD, 0x5B, 0x50]))
        runtime = self.built([(0x05, bytes([0x34, 0x15, 0x61, 0x00, 0x10, 0x57, 0x5F, 0x5F, 0xFD, 0x5B, 0x5B, 0x5B]))])
        self.assertEqual(self.paths(runtime), [])
        self.assertEqual(self.calls(runtime), [])
        self.assertEqual(sorted(prove_runtime.prove(runtime, self.ADDRESS).failures), sorted(
            f"a path through {name} that {ending} runs {count - 2} instructions; the reviewed runtime's runs {count}"
            for name, ending, count in self.REVIEWED))

    def test_work_in_a_refusal_passes_up_to_its_functions_count(self) -> None:
        # What the counts leave open. The refusal of calldata shorter than four bytes runs 19
        # instructions, and a call that reaches no function may run 43, the count of the refusal
        # of an unknown selector. So that refusal can first hash 512 bytes six times, and not seven.
        def hashing(times: int) -> bytes:
            return self.built([(0x16, self.END.to_bytes(2, "big"))], [bytes([0x5B]) + self.KECCAK * times + bytes([0x5F, 0x5F, 0xFD])])

        self.assertEqual(self.runtime[0x15:0x18], bytes([0x61, 0x00, 0x4A]))
        self.assertIn(("no function", "refuses", 19, 0x4D), prove_runtime.run(self.runtime, self.ADDRESS).work)
        self.assertEqual(prove_runtime.prove(hashing(6), self.ADDRESS).failures, [])
        # It can also read a storage slot, where the deployed code's reads none: JUMPDEST PUSH0
        # SLOAD POP PUSH0 PUSH0 REVERT.
        reading = self.built([(0x16, self.END.to_bytes(2, "big"))], [bytes([0x5B, 0x5F, 0x54, 0x50, 0x5F, 0x5F, 0xFD])])
        self.assertEqual(prove_runtime.prove(reading, self.ADDRESS).failures, [])
        self.assertEqual(prove_runtime.prove(hashing(7), self.ADDRESS).failures, [
            "a path through no function runs 47 instructions before it reverts at pc 0x413; "
            "the reviewed runtime's longest refusal there runs 43"])

    def test_a_refusal_may_run_its_functions_count_and_not_one_more(self) -> None:
        # The edge of a refusal's count. The refusal of calldata shorter than four bytes runs 19
        # instructions, and a call that reaches no function may run 43. With 24 more JUMPDESTs
        # before its REVERT that refusal runs 43 and passes. With 25 it runs 44 and fails.
        def idling(times: int) -> bytes:
            block = bytes([0x5B]) * (1 + times) + bytes([0x5F, 0x5F, 0xFD])
            return self.built([(0x16, self.END.to_bytes(2, "big"))], [block])

        self.assertEqual(self.runtime[0x15:0x18], bytes([0x61, 0x00, 0x4A]))
        at_the_count = idling(24)
        self.assertIn(("no function", "refuses", 43, self.END + 27), prove_runtime.run(at_the_count, self.ADDRESS).work)
        self.assertEqual(prove_runtime.prove(at_the_count, self.ADDRESS).failures, [])
        self.assertEqual(prove_runtime.prove(idling(25), self.ADDRESS).failures, [
            f"a path through no function runs 44 instructions before it reverts at pc {self.END + 28:#x}; "
            "the reviewed runtime's longest refusal there runs 43"])

    def test_a_refusal_of_a_fifth_selector_has_the_count_of_no_function(self) -> None:
        # The dispatcher first compares a fifth selector and refuses it with no data after some
        # hashes. At 0x1e: PUSH2 block JUMP. The block: JUMPDEST DUP1 PUSH4 EQ PUSH2 work JUMPI,
        # the dispatcher's four comparisons, PUSH2 0x004a JUMP, and at work JUMPDEST, the hashes,
        # PUSH0 PUSH0 REVERT. That path pins a selector that is none of the four, so its count is
        # that of a call that reaches no function: with three hashes it runs 43 instructions,
        # and with four it runs 47. The block puts eight instructions or ten on every other
        # path, which fail their own counts.
        four = self.runtime[0x1E:0x4A]
        self.assertEqual(four[:11], bytes([0x80, 0x63, 0x76, 0x61, 0x98, 0xC1, 0x14, 0x61, 0x00, 0x4E, 0x57]))
        work = (self.END + 60).to_bytes(2, "big")
        head = (bytes([0x5B, 0x80, 0x63, 0x12, 0x34, 0x56, 0x78, 0x14, 0x61]) + work + bytes([0x57]) + four
                + bytes([0x61, 0x00, 0x4A, 0x56, 0x5B]))
        for hashes, steps in ((3, 43), (4, 47)):
            with self.subTest(hashes=hashes):
                block = head + self.KECCAK * hashes + bytes([0x5F, 0x5F, 0xFD])
                runtime = self.built([(0x1E, bytes([0x61]) + self.END.to_bytes(2, "big") + bytes([0x56]))], [block])
                self.assertEqual(self.paths(runtime), [])
                result = prove_runtime.run(runtime, self.ADDRESS)
                pc = self.END + len(block) - 1
                self.assertIn(("selector 0x12345678", "refuses", steps, pc), result.work)
                self.assertEqual([line for line in prove_runtime.check_work(result) if "selector" in line], [
                    f"a path through selector 0x12345678 runs {steps} instructions before it reverts at pc {pc:#x}; "
                    "the reviewed runtime's longest refusal there runs 43"][: steps - 43])

    def test_the_bounds_sit_close_above_the_deployed_code(self) -> None:
        result = prove_runtime.run(self.runtime, self.ADDRESS)
        # The numbers the comments on the bounds give.
        self.assertEqual((result.longest, result.memory_end, result.open), (338, 321, 7))
        self.assertEqual((prove_runtime.MAX_PATH_STEPS, prove_runtime.MAX_MEMORY, prove_runtime.MAX_TERM, prove_runtime.MAX_PATHS),
                         (400, 512, 256, 16))

    def test_a_path_longer_than_the_bound_cannot_be_proven(self) -> None:
        # 400 JUMPDESTs and a STOP are 401 instructions; then an empty metadata length.
        code = bytes([0x5B]) * 400 + bytes([0x00, 0x00, 0x00])
        self.assertEqual(prove_runtime.prove(code, self.ADDRESS).failures, ["cannot prove: a path of more than 400 instructions at pc 0x190"])
        # One instruction fewer is within the bound, and fails as a runtime that does nothing.
        self.assertFailsWith(code[1:], "a path through no function succeeds; only the three approve functions and approved() may")

    def test_a_loop_cannot_be_proven(self) -> None:
        # JUMPDEST PUSH0 JUMP, and an empty metadata length: a loop with no end.
        self.assertEqual(prove_runtime.prove(bytes([0x5B, 0x5F, 0x56, 0x00, 0x00]), self.ADDRESS).failures, ["cannot prove: a loop at pc 0x0"])

        # A path may come to one instruction four times, as a subroutine called four times does,
        # and not five. PUSH1 turns, JUMPDEST PUSH1 1 SWAP1 SUB DUP1 PUSH2 0x0002 JUMPI STOP, and an
        # empty metadata length: the JUMPDEST at pc 2 is run `turns` times.
        def counting(turns: int) -> bytes:
            return bytes([0x60, turns, 0x5B, 0x60, 0x01, 0x90, 0x03, 0x80, 0x61, 0x00, 0x02, 0x57, 0x00, 0x00, 0x00])

        self.assertEqual(prove_runtime.MAX_VISITS, 4)
        self.assertEqual(prove_runtime.run(counting(4), self.ADDRESS).longest, 2 + 7 * 4)
        self.assertEqual(prove_runtime.prove(counting(5), self.ADDRESS).failures, ["cannot prove: a loop at pc 0x2"])

    def test_more_instructions_over_all_paths_than_the_bound_cannot_be_proven(self) -> None:
        # `forks` tests of one calldata word each, in a row, and both branches of each go on to
        # the next: PUSH1 i CALLDATALOAD PUSH2 next JUMPI JUMPDEST. Then STOP, and an empty
        # metadata length. That is 2**forks paths, of 7 * 2**forks - 6 instructions in all.
        def forking(forks: int) -> bytes:
            return b"".join(bytes([0x60, i, 0x35, 0x61]) + (8 * i + 7).to_bytes(2, "big") + bytes([0x57, 0x5B])
                            for i in range(forks)) + bytes([0x00, 0x00, 0x00])

        self.assertEqual(prove_runtime.MAX_STEPS, 20_000)
        self.assertEqual(prove_runtime.run(forking(11), self.ADDRESS).paths, 2**11)
        self.assertEqual(prove_runtime.prove(forking(12), self.ADDRESS).failures, ["cannot prove: more than 20,000 instructions over all paths"])

        # The edge of the bound. A JUMPDEST after the JUMPDEST of test i is run 2**(i + 1) times,
        # and one before the first test is run once. 11 tests run 14,330 instructions, and these
        # JUMPDESTs add 5,670.
        def padded(pads: dict[int, int]) -> bytes:
            code = bytes([0x5B]) * pads.get(0, 0)
            for i in range(11):
                there = (len(code) + 7).to_bytes(2, "big")
                code += bytes([0x60, i, 0x35, 0x61]) + there + bytes([0x57, 0x5B]) + bytes([0x5B]) * pads.get(i + 1, 0)
            return code + bytes([0x00, 0x00, 0x00])

        pads = {11: 2, 10: 1, 9: 1, 5: 1, 2: 1, 1: 1}
        self.assertEqual(7 * 2**11 - 6 + sum(count * 2**level for level, count in pads.items()), 20_000)
        self.assertEqual(padded({}), forking(11))
        self.assertEqual(prove_runtime.run(padded(pads), self.ADDRESS).paths, 2**11)
        with self.assertRaises(prove_runtime.Unsupported) as raised:
            prove_runtime.run(padded({**pads, 0: 1}), self.ADDRESS)
        self.assertEqual(str(raised.exception), "more than 20,000 instructions over all paths")

    def test_more_paths_left_open_than_the_bound_cannot_be_proven(self) -> None:
        # `tests` tests of one calldata word each, in a row: PUSH1 i CALLDATALOAD PUSH2 next JUMPI
        # PUSH0 PUSH0 REVERT JUMPDEST. The path that jumps goes on to the next test, and the one
        # that does not is left open until it has ended. Then STOP, and an empty metadata length.
        def opening(tests: int) -> bytes:
            return b"".join(bytes([0x60, i, 0x35, 0x61]) + (11 * i + 10).to_bytes(2, "big") + bytes([0x57, 0x5F, 0x5F, 0xFD, 0x5B])
                            for i in range(tests)) + bytes([0x00, 0x00, 0x00])

        self.assertEqual(prove_runtime.MAX_PATHS, 16)
        result = prove_runtime.run(opening(16), self.ADDRESS)
        self.assertEqual((result.paths, result.open), (17, 16))
        self.assertEqual(prove_runtime.prove(opening(17), self.ADDRESS).failures, ["cannot prove: more than 16 paths left open at pc 0xba"])

    def test_a_second_storage_read_cannot_be_proven(self) -> None:
        # PUSH0 SLOAD PUSH0 SLOAD STOP, and an empty metadata length.
        code = bytes([0x5F, 0x54, 0x5F, 0x54, 0x00, 0x00, 0x00])
        self.assertEqual(prove_runtime.prove(code, self.ADDRESS).failures, ["cannot prove: a second SLOAD on one path at pc 0x3"])

    def test_memory_is_bounded_before_it_is_built(self) -> None:
        path = prove_runtime.Path()
        self.assertEqual(path.read(480, 32), [0] * 32)
        self.assertEqual(path.memory_end, 512)
        # A read or a write lower down leaves the end at the highest byte.
        self.assertEqual(path.read(0, 32), [0] * 32)
        path.write(64, [1] * 32)
        self.assertEqual(path.memory_end, 512)
        for offset, length in ((481, 32), (0, 513), (0, 1 << 16), (1 << 255, 1)):
            with self.subTest(offset=offset, length=length):
                with self.assertRaises(prove_runtime.Unsupported):
                    path.read(offset, length)
                with self.assertRaises(prove_runtime.Unsupported):
                    path.write(offset, [0] * min(length, 1 << 16))
        with self.assertRaises(prove_runtime.Unsupported):
            path.read(("caller",), 32)
        # A length that is a term is refused in the same way.
        for offset, length in ((0, ("caller",)), (("caller",), ("caller",))):
            with self.assertRaises(prove_runtime.Unsupported) as raised:
                path.read(offset, length)
            self.assertEqual(str(raised.exception), "memory at a symbolic offset or length at pc 0x0")
        # No bytes are no memory, whatever the offset, as in the EVM.
        self.assertEqual(path.read(1 << 255, 0), [])
        self.assertEqual(path.read(("caller",), 0), [])
        self.assertEqual(path.memory_end, 512)

    def test_a_huge_memory_read_fails_at_once(self) -> None:
        # This comes first. Without the bound, each runtime below would take memory without end.
        with self.assertRaises(prove_runtime.Unsupported):
            prove_runtime.Path().read(0, 1 << 16)
        # (pc, the byte there, the byte planted, the pc of the read). PUSH1 0x40 MLOAD becomes
        # PUSH1 0xc0 MLOAD, and RETURN's length 0x20 - 0x80, near 2**256. A SHL becomes RETURN,
        # with a length of 0x080fc0bd bytes.
        for pc, was, byte, at in ((0xA3, 0x40, 0xC0, 0xBD), (0x2BC, 0x1B, 0xF3, 0x2BC)):
            with self.subTest(pc=pc):
                self.assertEqual(self.runtime[pc], was)
                tracing = tracemalloc.is_tracing()
                if not tracing:
                    tracemalloc.start()
                tracemalloc.reset_peak()
                before, began = tracemalloc.get_traced_memory()[0], time.perf_counter()
                failures = prove_runtime.prove(self.patched(pc, byte), self.ADDRESS).failures
                seconds, peak = time.perf_counter() - began, tracemalloc.get_traced_memory()[1] - before
                if not tracing:
                    tracemalloc.stop()
                self.assertEqual(failures, [f"cannot prove: memory past its first 512 bytes at pc {at:#x}"])
                self.assertLess(seconds, 5)
                self.assertLess(peak, 1 << 22)

    def test_a_term_that_doubles_fails_at_once(self) -> None:
        # CALLER, then DUP1 OR twenty times: each OR holds the term before it twice, so the last
        # would have two million parts. Then STOP, and an empty metadata length. The eighth OR,
        # at pc 0x10, makes the first term of more than 256.
        code = bytes([0x33]) + bytes([0x80, 0x17]) * 20 + bytes([0x00, 0x00, 0x00])
        self.assertEqual(prove_runtime.prove(code, self.ADDRESS).failures, ["cannot prove: a term of more than 256 parts at pc 0x10"])
        self.assertEqual(prove_runtime.parts(("or", ("caller",), ("caller",)), 256), 3)
        doubled = ("caller",)
        for _ in range(60):
            doubled = ("or", doubled, doubled)
        self.assertEqual(prove_runtime.parts(doubled, 256), 257)
        # The edge of the bound. CALLVALUE is a term of one part, and each ISZERO adds one: 255 of
        # them make a term of 256 parts, which the run takes, and the 256th does not pass.
        self.assertEqual(prove_runtime.run(bytes([0x34]) + bytes([0x15]) * 255 + bytes(3), self.ADDRESS).paths, 1)
        with self.assertRaises(prove_runtime.Unsupported) as raised:
            prove_runtime.run(bytes([0x34]) + bytes([0x15]) * 256 + bytes(3), self.ADDRESS)
        self.assertEqual(str(raised.exception), "a term of more than 256 parts at pc 0x100")

    def test_each_opcode_that_builds_a_term_is_held_to_the_bound(self) -> None:
        # CALLER stays at the bottom of the stack. Above it, CALLVALUE under n ISZEROs is a term
        # of n + 1 parts, and `tail` builds a term from it with the opcode named. `most` is the
        # most ISZEROs with which that term has 256 parts or fewer. With one more the opcode
        # makes a term past the bound, and the run stops at it.
        tails = (
            # CALLER and the opcode: a term of the two.
            ("ADD", [0x33, 0x01], 253), ("SUB", [0x33, 0x03], 253), ("LT", [0x33, 0x10], 253), ("SLT", [0x33, 0x12], 253),
            ("EQ", [0x33, 0x14], 253), ("AND", [0x33, 0x16], 253), ("OR", [0x33, 0x17], 253), ("SHL", [0x33, 0x1B], 253),
            ("SHR", [0x33, 0x1C], 253),
            # The opcode alone: a term of the one.
            ("ISZERO", [0x15], 254), ("NOT", [0x19], 254), ("SLOAD", [0x54], 254),
            # PUSH0 MSTORE PUSH1 0x20 PUSH0 KECCAK256: the hash of the term's word.
            ("KECCAK256", [0x5F, 0x52, 0x60, 0x20, 0x5F, 0x20], 252),
            # PUSH0 MSTORE PUSH1 1 MLOAD: 31 bytes of the term and a zero, each byte a part that
            # holds the term.
            ("MLOAD", [0x5F, 0x52, 0x60, 0x01, 0x51], 6),
        )
        self.assertEqual(sorted(tail[-1] for _, tail, _ in tails), sorted(prove_runtime.BUILDS))
        for name, tail, most in tails:
            with self.subTest(opcode=name):
                within, past = (bytes([0x33, 0x34] + [0x15] * n + tail + [0x00, 0x00, 0x00]) for n in (most, most + 1))
                self.assertEqual(prove_runtime.run(within, self.ADDRESS).paths, 1)
                with self.assertRaises(prove_runtime.Unsupported) as raised:
                    prove_runtime.run(past, self.ADDRESS)
                self.assertEqual(str(raised.exception), f"a term of more than 256 parts at pc {2 + most + len(tail):#x}")

    def test_a_concrete_copy_of_much_code_is_refused_before_it_is_built(self) -> None:
        # PUSH3 0x010000 PUSH0 PUSH0 CALLER EXTCODECOPY STOP, and an empty metadata length.
        code = bytes([0x62, 0x01, 0x00, 0x00, 0x5F, 0x5F, 0x33, 0x3C, 0x00, 0x00, 0x00])
        with self.assertRaises(prove_runtime.Unsupported) as raised:
            prove_runtime.execute(code, self.ADDRESS, 0xBEEF, b"")
        self.assertIn("memory past its first 512 bytes", str(raised.exception))
        # A concrete call has the same bound on its instructions as a symbolic path.
        with self.assertRaises(prove_runtime.Unsupported) as raised:
            prove_runtime.execute(bytes([0x5B]) * 400 + bytes([0x00, 0x00, 0x00]), self.ADDRESS, 0xBEEF, b"")
        self.assertIn("more than 400 instructions", str(raised.exception))

    # Review 7's third look found parts of the checks that no test held (its N-4). Each runtime
    # below has one fault in one such part. The tool refuses each for that fault and for nothing
    # else.

    # Where each approve function tests one argument for zero, DUP ISZERO, and the calldata word.
    ZERO_TESTS = (
        ("approveTransaction", 0xED, 4), ("approveTransaction", 0xF5, 36), ("approveTransaction", 0xFE, 68),
        ("approveValidatorKeys", 0x169, 4), ("approveValidatorKeys", 0x171, 36),
        ("approveProposal", 0x1AA, 4), ("approveProposal", 0x1B2, 36),
    )
    # The contract's five refusals with an error: where each begins, each function with the paths
    # that end in it, its reason, and how many concrete calls it refuses. Each is 24 bytes:
    # PUSH1 0x40 MLOAD PUSH4 selector PUSH1 shift SHL DUP2 MSTORE PUSH1 4 ADD PUSH1 0x40 MLOAD DUP1
    # SWAP2 SUB SWAP1 REVERT.
    ERROR_BLOCKS = (
        (0x106, (("approveTransaction", 3),), prove_runtime.ZERO, 3),
        (0x179, (("approveValidatorKeys", 2),), prove_runtime.ZERO, 2),
        (0x1BA, (("approveProposal", 2),), prove_runtime.ZERO, 2),
        (0x20F, (("approveTransaction", 1), ("approveValidatorKeys", 1), ("approveProposal", 1)), prove_runtime.DELEGATECALL, 3),
        (0x2B2, (("approveTransaction", 2), ("approveValidatorKeys", 2), ("approveProposal", 2)), prove_runtime.REPEAT, 36),
    )
    NAMES = ("approveTransaction", "approveValidatorKeys", "approveProposal")

    def argument_untested(self, pc: int) -> bytes:
        """An approve function's test of one argument, DUP ISZERO at `pc`, becomes PUSH0 JUMPDEST."""
        self.assertIn(self.runtime[pc], (0x80, 0x81, 0x82))
        self.assertEqual(self.runtime[pc + 1], 0x15)
        return self.built([(pc, bytes([0x5F, 0x5B]))])

    def refusal_with_more_bytes(self, pc: int) -> bytes:
        """The refusal that begins at `pc` returns its error's selector and a word of zeros: the
        PUSH1 4 that gives the length of its revert data becomes PUSH1 36."""
        self.assertEqual((self.runtime[pc + 13 : pc + 15], self.runtime[pc + 23]), (bytes([0x60, 0x04]), 0xFD))
        return self.patched(pc + 14, 0x24)

    def refusal_that_writes_first(self, pc: int) -> bytes:
        """The refusal that begins at `pc` stores before it reverts with its error. It begins
        PUSH2 block JUMP, and the block appended to the code is JUMPDEST PUSH1 1 PUSH0 SSTORE and
        then the refusal's 24 bytes."""
        detour = bytes([0x61]) + self.END.to_bytes(2, "big") + bytes([0x56]) + bytes([0x5B]) * 20
        return self.built([(pc, detour)], [bytes([0x5B, 0x60, 0x01, 0x5F, 0x55]) + self.runtime[pc : pc + 24]])

    def networkid_must_be_an_address(self) -> bytes:
        """Each approve function is entered through approved()'s test of its wallet word, made of
        the networkId: PUSH1 4 CALLDATALOAD DUP1 PUSH20 2**160 - 1 AND EQ."""
        return self.gated(bytes([0x60, 0x04, 0x35, 0x80, 0x73]) + bytes([0xFF] * 20) + bytes([0x16, 0x14]))

    def two_argument_words_tested_first(self) -> bytes:
        """Each approve function is entered through a test that two argument words are present:
        PUSH1 0x40 PUSH1 4 CALLDATASIZE SUB SLT ISZERO."""
        return self.gated(bytes([0x60, 0x40, 0x60, 0x04, 0x36, 0x03, 0x12, 0x15]))

    def first_argument_tested_on_a_repeat_only(self) -> bytes:
        """No approve function tests its networkId for zero before it records. The refusal of a
        repeat tests it in their place: it begins PUSH2 block JUMP, and the block appended to the
        code is JUMPDEST PUSH1 4 CALLDATALOAD ISZERO PUSH2 zero JUMPI, the 24 bytes of
        AlreadyApproved's refusal, JUMPDEST, and the 24 bytes of ZeroArgument's. So each refusal
        has its reason, and a first approval records with a networkId of zero."""
        zero = self.END + 9 + 24
        block = (bytes([0x5B, 0x60, 0x04, 0x35, 0x15, 0x61]) + zero.to_bytes(2, "big") + bytes([0x57])
                 + self.runtime[0x2B2 : 0x2B2 + 24] + bytes([0x5B]) + self.runtime[0x106 : 0x106 + 24])
        detour = bytes([0x61]) + self.END.to_bytes(2, "big") + bytes([0x56]) + bytes([0x5B]) * 20
        untested = [(pc, bytes([0x5F, 0x5B])) for _, pc, word in self.ZERO_TESTS if word == 4]
        self.assertEqual(len(untested), 3)
        return self.built(untested + [(0x2B2, detour)], [block])

    def topic_made_zero(self, topic: int) -> bytes:
        """The DUP that takes the event's topic 2, the networkId, or its topic 3, the changeId,
        becomes PUSH0."""
        pc, dup = {2: (0x30C, 0x88), 3: (0x30A, 0x84)}[topic]
        self.assertEqual(self.runtime[pc], dup)
        return self.patched(pc, 0x5F)

    def record_without_an_event(self) -> bytes:
        """The LOG4 becomes STOP: each approve function stores the design's word and logs nothing."""
        self.assertEqual(self.runtime[0x33A], 0xA4)
        return self.patched(0x33A, 0x00)

    def stored_word_with_the_facts_masked(self, mask: bytes) -> bytes:
        """The mask of the facts in the stored word, PUSH15 0xffffffffffffff << 64, becomes `mask`."""
        self.assertEqual(self.runtime[0x2DD:0x2ED], bytes([0x6E]) + bytes([0xFF] * 7) + bytes(8))
        self.assertEqual(len(mask), 15)
        return self.built([(0x2DE, mask)])

    def stored_word_without_the_facts(self) -> bytes:
        """The mask of the facts in the stored word is zero: the block number alone is stored."""
        return self.stored_word_with_the_facts_masked(bytes(15))

    def test_a_first_argument_that_only_a_repeat_tests_for_zero_fails(self) -> None:
        # Every refusal of this runtime has its reason and its data, so the one check that stands
        # in its way is that a path which records has decided each argument nonzero.
        runtime = self.first_argument_tested_on_a_repeat_only()
        self.assertEqual(self.paths(runtime), [
            f"a path through {name} writes without calldata word 4 being nonzero" for name in self.NAMES for _ in range(2)])
        self.assertEqual(self.calls(runtime), [f"{name} with argument 0 zero is not refused" for name in self.NAMES])

    def test_each_argument_that_is_not_tested_for_zero_fails(self) -> None:
        # The path that records has not decided that argument nonzero, and neither has the refusal
        # of a repeat. Twice: for a caller without code and for one with. Of the concrete calls,
        # the one with a zero in that argument is taken.
        self.assertEqual(self.argument_untested(0xFE), self.last_argument_untested())
        for name, pc, word in self.ZERO_TESTS:
            with self.subTest(function=name, word=word):
                runtime = self.argument_untested(pc)
                self.assertEqual(self.paths(runtime), [
                    f"a path through {name} writes without calldata word {word} being nonzero",
                    self.no_reason(name, 0x2C9)] * 2)
                self.assertEqual(self.calls(runtime), [f"{name} with argument {(word - 4) // 32} zero is not refused"])

    def test_a_refusal_with_its_errors_selector_and_more_bytes_fails(self) -> None:
        # The PUSH1 4 that gives the length of the revert data becomes PUSH1 36: the error's
        # selector, and a word of zeros after it.
        for pc, paths, reason, calls in self.ERROR_BLOCKS:
            with self.subTest(pc=pc):
                runtime = self.refusal_with_more_bytes(pc)
                said = f"with data 0x{(prove_runtime.REVERT_DATA[reason] + bytes(32)).hex()}; {prove_runtime.expected(reason)}"
                self.assertEqual(self.paths(runtime), [
                    f"a path through {name} reverts at pc {pc + 23:#x} {said}" for name, count in paths for _ in range(count)])
                # Each concrete call that the block refuses says the same.
                failures = self.calls(runtime)
                self.assertEqual(len(failures), calls)
                for line in failures:
                    self.assertTrue(line.endswith(f" is refused {said}"), line)

    def test_a_refusal_with_data_that_writes_first_fails(self) -> None:
        # The refusal begins PUSH2 block JUMP, and the block appended to the code stores first:
        # JUMPDEST PUSH1 1 PUSH0 SSTORE, and then the refusal's 24 bytes. The call still fails
        # with its error, and pays for a write.
        for pc, paths, _, _ in self.ERROR_BLOCKS:
            with self.subTest(pc=pc):
                runtime = self.refusal_that_writes_first(pc)
                self.assertEqual(self.paths(runtime), [
                    f"a path through {name} writes before it reverts at pc {self.END + 28:#x}" for name, count in paths for _ in range(count)])
                # The EVM undoes the write, so no concrete call shows it.
                self.assertEqual(self.calls(runtime), [])

    def test_an_approve_function_that_refuses_a_networkid_that_is_no_address_fails(self) -> None:
        # Each approve function is entered through approved()'s test of its wallet word, made of
        # the networkId: PUSH1 4 CALLDATALOAD DUP1 PUSH20 2**160 - 1 AND EQ. That a word is no
        # address is a reason for approved() to refuse, and for no approve function.
        self.assertEqual(self.paths(self.networkid_must_be_an_address()), [
            self.no_reason("approveTransaction", 0x408), self.no_reason("approveValidatorKeys", 0x42B), self.no_reason("approveProposal", 0x44E)])

    def test_an_argument_is_missing_by_the_functions_own_count(self) -> None:
        # Each approve function is entered through a test that two argument words are present:
        # PUSH1 0x40 PUSH1 4 CALLDATASIZE SUB SLT ISZERO. For the two functions of two words that
        # is the design's own test. approveTransaction takes three, and the tool takes no other
        # count for its reason than the function's own, though the design refuses that call too.
        runtime = self.two_argument_words_tested_first()
        self.assertEqual(self.paths(runtime), [self.no_reason("approveTransaction", 0x3F5)])
        self.assertEqual(self.calls(runtime), [])

    def test_each_topic_of_the_event_is_compared(self) -> None:
        # One topic is wrong and the other three are right. A bit of the signature hash is
        # flipped; CALLER becomes ADDRESS; the DUP9 that takes the networkId becomes PUSH0; the
        # DUP5 that takes the changeId becomes PUSH0.
        hash_at = self.runtime.find(prove_runtime.APPROVED_TOPIC.to_bytes(32, "big"))
        self.assertEqual((hash_at, self.runtime[0x30E]), (0x311, 0x33))
        for topic, runtime, logged, label in (
            (0, self.patched(hash_at + 31, self.runtime[hash_at + 31] ^ 1), prove_runtime.APPROVED_TOPIC ^ 1, "Approved's signature hash"),
            (1, self.patched(0x30E, 0x30), ("address",), "CALLER"),
            (2, self.topic_made_zero(2), 0, "the networkId argument"),
            (3, self.topic_made_zero(3), 0, "the design's changeId"),
        ):
            with self.subTest(topic=topic):
                self.assertEqual(self.paths(runtime), [
                    f"a path through {name} logs topic {topic} {logged!r}, not {label}" for name in self.NAMES for _ in range(2)])
                failures = self.calls(runtime)
                self.assertEqual(len(failures), 36)
                for line in failures:
                    self.assertTrue(line.endswith(" does not log the design's event"), line)

    def test_a_record_without_an_event_fails(self) -> None:
        # The LOG4 becomes STOP: each approve function stores the design's word and logs nothing.
        runtime = self.record_without_an_event()
        self.assertEqual(self.paths(runtime), [f"a path through {name} emits 0 logs, not one LOG4" for name in self.NAMES for _ in range(2)])
        failures = self.calls(runtime)
        self.assertEqual(len(failures), 36)
        for line in failures:
            self.assertTrue(line.endswith(" does not log the design's event"), line)

    def test_a_stored_word_without_the_facts_or_with_some_of_them_fails(self) -> None:
        # The mask of the facts in the stored word is PUSH15 0xffffffffffffff << 64. Made zero,
        # the block number alone is stored. Made 0xffffffff << 64, the word keeps the three code
        # bytes and the low 8 bits of the code's length.
        said = "not the block number with the caller's code facts above it"
        number = ("and", ("number",), (1 << 64) - 1)
        alone = self.stored_word_without_the_facts()
        self.assertEqual(self.paths(alone), [f"a path through {name} writes {number!r}, {said}" for name in self.NAMES for _ in range(2)])
        some = self.stored_word_with_the_facts_masked(bytes(3) + bytes([0xFF] * 4) + bytes(8))
        failures = self.paths(some)
        self.assertEqual(len(failures), 6)
        for line in failures:
            self.assertRegex(line, r"^a path through approve\w+ writes \('or', \('and', \('number',\), 18446744073709551615\), \('shl', 64, ")
            self.assertTrue(line.endswith(said), line)
        # The concrete calls: without the facts, each record made with code is wrong, three
        # functions, five kinds of caller with code, two blocks. With the low 8 bits of the
        # length, only the caller with 24,576 bytes of code shows it.
        for runtime, count, who in ((alone, 30, " from a caller with "), (some, 6, " from a caller with 24,576 bytes of code")):
            failures = self.calls(runtime)
            self.assertEqual(len(failures), count)
            for line in failures:
                self.assertIn(who, line)
                self.assertNotIn("with no code", line)
                self.assertIn(" does not store the design's word at the design's slot", line)

    def test_an_event_whose_data_is_some_of_the_facts_fails(self) -> None:
        # The mask on the event's data is PUSH7 0xffffffffffffff. Made 0xffffff, the data is the
        # three code bytes. Made 0xffffffff, it has the low 8 bits of the code's length as well.
        self.assertEqual(self.runtime[0x2FE:0x306], bytes([0x66]) + bytes([0xFF]) * 7)
        for mask, count, who in ((bytes(4) + bytes([0xFF] * 3), 30, " from a caller with "),
                                 (bytes(3) + bytes([0xFF] * 4), 6, " from a caller with 24,576 bytes of code")):
            with self.subTest(mask=mask.hex()):
                runtime = self.built([(0x2FF, mask)])
                failures = self.paths(runtime)
                self.assertEqual(len(failures), 6)
                for line in failures:
                    self.assertRegex(line, r"^a path through approve\w+ logs data .+, not the caller's code facts$")
                failures = self.calls(runtime)
                self.assertEqual(len(failures), count)
                for line in failures:
                    self.assertIn(who, line)
                    self.assertNotIn("with no code", line)
                    self.assertIn(" does not log the design's event", line)

    def test_the_witnesses_alone_report_a_getter_that_answers_for_its_own_caller(self) -> None:
        # approved() reads the record of whoever calls it: the DUP4 that takes its wallet argument
        # becomes CALLER. The witnesses ask from another account than the one that approved, as a
        # reader does, and get no answer for any record made with code.
        self.assertEqual(self.runtime[0x7A], 0x83)
        failures = self.calls(self.patched(0x7A, 0x33))
        self.assertEqual(len(failures), 30)
        for line in failures:
            self.assertTrue(line.startswith("approved() does not answer for approve"), line)
            self.assertNotIn("with no code", line)

    def test_each_approve_function_must_record_for_both_kinds_of_caller(self) -> None:
        # A caller without code is refused: the jump for facts of zero, at 0x27c, goes to a block
        # that reverts, JUMPDEST PUSH0 PUSH0 REVERT. Or a caller with code is: PUSH0 PUSH2 0x0288
        # JUMP at 0x280 becomes PUSH0 PUSH0 REVERT.
        self.assertEqual(self.runtime[0x27C:0x285], bytes([0x61, 0x02, 0x85, 0x57, 0x5F, 0x61, 0x02, 0x88, 0x56]))
        for runtime, state in (
            (self.built([(0x27D, self.END.to_bytes(2, "big"))], [bytes([0x5B, 0x5F, 0x5F, 0xFD])]), "without"),
            (self.built([(0x280, bytes([0x5F, 0x5F, 0xFD, 0x5B, 0x5B]))]), "with"),
        ):
            with self.subTest(refused=state):
                failures = prove_runtime.prove(runtime, self.ADDRESS).failures
                self.assertEqual([line for line in failures if line.startswith("no path")],
                                 [f"no path through {name} records an approval from a caller {state} code" for name in self.NAMES])

    def one_more_on_every_path(self) -> bytes:
        """The runtime with one more instruction on every path past the value test. The jump at
        0x08 goes to a block: JUMPDEST JUMPDEST, and then the code from 0x10 to 0x4d, which is the
        rest of the dispatcher and its refusal."""
        self.assertEqual(self.runtime[0x08:0x0B], bytes([0x61, 0x00, 0x0F]))
        return self.built([(0x09, self.END.to_bytes(2, "big"))], [bytes([0x5B, 0x5B]) + self.runtime[0x10:0x4E]])

    def one_fewer_on_every_path(self) -> bytes:
        """The runtime with one instruction fewer on every path past the value test. CALLVALUE
        DUP1 ISZERO PUSH2 0x000f JUMPI PUSH0 PUSH0 REVERT JUMPDEST POP becomes CALLVALUE ISZERO
        PUSH2 0x000f JUMPI PUSH0 PUSH0 REVERT, a JUMPDEST no path comes to, JUMPDEST JUMPDEST."""
        self.assertEqual(self.runtime[0x05:0x11], bytes([0x34, 0x80, 0x15, 0x61, 0x00, 0x0F, 0x57, 0x5F, 0x5F, 0xFD, 0x5B, 0x50]))
        return self.built([(0x05, bytes([0x34, 0x15, 0x61, 0x00, 0x0F, 0x57, 0x5F, 0x5F, 0xFD, 0x5B, 0x5B, 0x5B]))])

    def test_one_instruction_more_or_fewer_fails_the_counts(self) -> None:
        # Each runtime means what the deployed code means on every path, and every concrete call
        # passes. A path that records or answers is one instruction off its count. With one more,
        # the longest refusal of each function is one over its count as well.
        last = {"approveTransaction": 0x2C9, "approveValidatorKeys": 0x2C9, "approveProposal": 0x2C9, "approved": 0x3AF,
                "no function": self.END + 0x3F}
        for runtime, by in ((self.one_more_on_every_path(), 1), (self.one_fewer_on_every_path(), -1)):
            with self.subTest(by=by):
                self.assertEqual(self.paths(runtime), [])
                self.assertEqual(self.calls(runtime), [])
                expected = [f"a path through {name} that {ending} runs {count + by} instructions; the reviewed runtime's runs {count}"
                            for name, ending, count in self.REVIEWED]
                if by > 0:
                    expected += [f"a path through {name} runs {count + 1} instructions before it reverts at pc {last[name]:#x}; "
                                 f"the reviewed runtime's longest refusal there runs {count}" for name, count in self.LONGEST_REFUSAL.items()]
                self.assertEqual(sorted(prove_runtime.check_work(prove_runtime.run(runtime, self.ADDRESS))), sorted(expected))

    def test_each_path_is_held_to_its_count_and_no_other_is_named(self) -> None:
        # Review 7's N-10. check_work() on made-up results: the deployed code's 31 paths, with
        # one path in turn given other work. A path that records or answers is named when it
        # runs one instruction more or one fewer. A refusal is named when it runs one more than
        # its function's longest, and not when it runs exactly that, or less. No other path is
        # named, so the check leaves no path out.
        p = prove_runtime
        work = list(p.run(self.runtime, self.ADDRESS).work)
        self.assertEqual(len(work), 31)
        self.assertEqual(p.check_work(p.Result(work=work)), [])
        exact = {(name, ending): count for name, ending, count in self.REVIEWED}

        def over(name: str, steps: int, pc: int) -> str:
            return (f"a path through {name} runs {steps} instructions before it reverts at pc {pc:#x}; "
                    f"the reviewed runtime's longest refusal there runs {self.LONGEST_REFUSAL[name]}")

        for at, (name, ending, steps, pc) in enumerate(work):
            with self.subTest(path=at, name=name, ending=ending, steps=steps):
                def failures(count: int) -> list[str]:
                    return p.check_work(p.Result(work=work[:at] + [(name, ending, count, pc)] + work[at + 1 :]))

                if ending == "refuses":
                    most = self.LONGEST_REFUSAL[name]
                    self.assertLessEqual(steps, most)
                    self.assertEqual(failures(1), [])
                    self.assertEqual(failures(most), [])
                    self.assertEqual(failures(most + 1), [over(name, most + 1, pc)])
                else:
                    count = exact[(name, ending)]
                    self.assertEqual(steps, count)
                    for off in (count - 1, count + 1):
                        self.assertEqual(failures(off), [
                            f"a path through {name} that {ending} runs {off} instructions; the reviewed runtime's runs {count}"])
        # All 31 at once: each is named, in the paths' order.
        late = [(name, ending, 401, pc) for name, ending, _, pc in work]
        self.assertEqual(p.check_work(p.Result(work=late)), [
            over(name, 401, pc) if ending == "refuses" else
            f"a path through {name} that {ending} runs 401 instructions; the reviewed runtime's runs {exact[(name, ending)]}"
            for name, ending, _, pc in late])

    def value_refused_after(self, idle: int) -> bytes:
        """The refusal of a call with value runs `idle` JUMPDESTs before it reverts, and no other
        path changes its count. CALLVALUE DUP1 ISZERO PUSH2 0x000f JUMPI PUSH0 PUSH0 REVERT
        JUMPDEST POP becomes CALLVALUE DUP1 PUSH2 block JUMPI PUSH3 0 POP POP, which is seven
        instructions for a call without value, as before. The block appended to the code is the
        JUMPDESTs and PUSH0 PUSH0 REVERT."""
        self.assertEqual(self.runtime[0x05:0x11], bytes([0x34, 0x80, 0x15, 0x61, 0x00, 0x0F, 0x57, 0x5F, 0x5F, 0xFD, 0x5B, 0x50]))
        top = bytes([0x34, 0x80, 0x61]) + self.END.to_bytes(2, "big") + bytes([0x57, 0x62, 0x00, 0x00, 0x00, 0x50, 0x50])
        return self.built([(0x05, top)], [bytes([0x5B] * idle) + bytes([0x5F, 0x5F, 0xFD])])

    def test_the_refusal_of_a_call_with_value_may_run_its_count_and_not_one_more(self) -> None:
        # Review 7's N-10. The refusal of a call with value runs 11 instructions, and a call that
        # reaches no function may run 43. With 33 JUMPDESTs before its REVERT that refusal runs 43
        # and passes. With 34 it runs 44 and fails, and with 390 it runs 400, the most the tool
        # follows one path. Every other path runs its reviewed count, and every concrete call
        # passes: the count of this one refusal is all that fails.
        p = prove_runtime
        self.assertIn(("no function", "refuses", 11, 0x0E), p.run(self.runtime, self.ADDRESS).work)
        self.assertEqual(p.MAX_PATH_STEPS, 400)
        at_the_count = p.prove(self.value_refused_after(33), self.ADDRESS)
        self.assertEqual(at_the_count.failures, [])
        self.assertIn(("no function", "refuses", 43, self.END + 35), at_the_count.work)
        self.assertEqual(at_the_count.refused[p.VALUE], 1)
        for idle, steps in ((34, 44), (390, 400)):
            with self.subTest(idle=idle):
                self.assertEqual(p.prove(self.value_refused_after(idle), self.ADDRESS).failures, [
                    f"a path through no function runs {steps} instructions before it reverts at pc {self.END + idle + 2:#x}; "
                    "the reviewed runtime's longest refusal there runs 43"])

    # The parts of the tool that the proofs above pass through and never test alone.

    def test_a_forked_path_carries_a_copy_of_all_the_path_did(self) -> None:
        p = prove_runtime
        path = p.Path(pc=7, stack=[1, p.CALLER], memory={0: 1}, decided={p.CALLVALUE: False}, pinned={p.SELECTOR: p.GETTER},
                      stores=[(1, 2)], logs=[([0] * 32, [1, 2, 3, 4])], visits={7: 2}, returned=[0], steps=9, sloads=1, memory_end=64)
        fork = path.fork()
        carried = ("pc", "stack", "memory", "decided", "pinned", "stores", "logs", "visits", "steps", "sloads", "memory_end")
        self.assertEqual(sorted(vars(path)), sorted(carried + ("returned",)))
        for name in carried:
            self.assertEqual(getattr(fork, name), getattr(path, name), name)
        # What a path returned is of its end, which a fork has not come to.
        self.assertIsNone(fork.returned)
        # A copy: what the fork does next is not done to the path it left.
        for name in ("stack", "memory", "decided", "pinned", "stores", "logs", "visits"):
            self.assertIsNot(getattr(fork, name), getattr(path, name), name)
        fresh = p.Path()
        self.assertEqual((fresh.pc, fresh.stack, fresh.memory, fresh.decided, fresh.pinned, fresh.stores, fresh.logs, fresh.visits),
                         (0, [], {}, {}, {}, [], [], {}))
        self.assertEqual((fresh.returned, fresh.steps, fresh.sloads, fresh.memory_end), (None, 0, 0, 0))

    def test_what_a_path_has_decided(self) -> None:
        p = prove_runtime
        selector = p.binop(0x14, p.SELECTOR, p.GETTER)
        other = p.binop(0x14, p.SELECTOR, 0x766198C1)
        self.assertEqual((selector, other), (("eq", p.SELECTOR, p.GETTER), ("eq", p.SELECTOR, 0x766198C1)))
        path = p.Path()
        # A constant is decided by what it is, through any ISZEROs.
        for cond, holds in ((1, True), (0, False), (2**255, True), (("iszero", 0), True), (("iszero", 7), False),
                            (("iszero", ("iszero", 7)), True)):
            self.assertIs(p.evaluate(path, cond), holds, cond)
        # A term is not decided until a path decides it.
        for cond in (p.CALLVALUE, ("iszero", p.CALLVALUE), selector, ("eq", p.CALLER, 5)):
            self.assertIsNone(p.evaluate(path, cond), cond)
        self.assertIsNone(p.known_zero(path, p.CALLVALUE))
        # ISZERO CALLVALUE held: the call value is zero, through any ISZEROs.
        p.decide(path, ("iszero", p.CALLVALUE), True)
        self.assertEqual(path.decided, {p.CALLVALUE: False})
        self.assertIs(p.evaluate(path, p.CALLVALUE), False)
        self.assertIs(p.evaluate(path, ("iszero", p.CALLVALUE)), True)
        self.assertIs(p.evaluate(path, ("iszero", ("iszero", p.CALLVALUE))), False)
        self.assertIs(p.known_zero(path, p.CALLVALUE), True)
        self.assertEqual(path.pinned, {})
        # An EQ with a constant that held pins the term, and decides every other EQ of it.
        p.decide(path, selector, True)
        self.assertEqual(path.pinned, {p.SELECTOR: p.GETTER})
        self.assertIs(p.evaluate(path, selector), True)
        self.assertIs(p.evaluate(path, other), False)
        self.assertIs(p.evaluate(path, ("iszero", other)), True)
        self.assertIs(p.evaluate(path, ("iszero", selector)), False)
        # The constant may be on either side.
        p.decide(path, ("eq", 5, p.CALLER), True)
        self.assertEqual(path.pinned, {p.SELECTOR: p.GETTER, p.CALLER: 5})
        self.assertIs(p.evaluate(path, ("eq", p.CALLER, 6)), False)
        self.assertIs(p.evaluate(path, ("eq", 6, p.CALLER)), False)
        self.assertIs(p.evaluate(path, ("eq", 5, p.CALLER)), True)
        # The same EQ written the other way round is decided by the pin, whichever way it is asked.
        self.assertNotIn(("eq", p.CALLER, 5), path.decided)
        self.assertIs(p.evaluate(path, ("eq", p.CALLER, 5)), True)
        self.assertIs(p.evaluate(path, ("iszero", ("eq", p.CALLER, 5))), False)
        self.assertIs(p.evaluate(path, ("iszero", ("eq", p.CALLER, 6))), True)
        # An EQ of a pinned term with a term the path has not pinned is not decided, whichever
        # side the pinned term is on (review 7's N-9). The path must fork on it.
        for pinned, other in ((p.CALLER, p.ADDRESS), (p.SELECTOR, ("cd", 36))):
            for cond in (("eq", pinned, other), ("eq", other, pinned)):
                self.assertIsNone(p.evaluate(path, cond), cond)
                self.assertIsNone(p.evaluate(path, ("iszero", cond)), cond)
        # An EQ that did not hold pins nothing, and neither does one between two terms.
        path = p.Path()
        p.decide(path, selector, False)
        p.decide(path, ("iszero", other), True)
        p.decide(path, ("eq", p.ADDRESS, p.CALLER), True)
        self.assertEqual(path.pinned, {})
        self.assertEqual(path.decided, {selector: False, other: False, ("eq", p.ADDRESS, p.CALLER): True})
        self.assertIs(p.evaluate(path, selector), False)
        self.assertIsNone(p.evaluate(path, p.binop(0x14, p.SELECTOR, 0xCDE40BC4)))
        # ISZERO of an EQ that did not hold: the EQ held.
        path = p.Path()
        p.decide(path, ("iszero", selector), False)
        self.assertEqual((path.decided, path.pinned), ({selector: True}, {p.SELECTOR: p.GETTER}))

    def test_a_path_that_pins_a_fifth_selector_is_refused_for_its_selector(self) -> None:
        # A selector below the four, the two next to approved()'s, and one above the four.
        p = prove_runtime
        for selector in (1, p.GETTER - 1, p.GETTER + 1, 0xFFFFFFFF):
            with self.subTest(selector=hex(selector)):
                path = p.Path()
                p.decide(path, p.binop(0x14, p.SELECTOR, selector), True)
                self.assertEqual(path.pinned, {p.SELECTOR: selector})
                self.assertEqual(p.refusal_reason(path, self.ADDRESS), p.UNKNOWN)

    def test_a_constant_is_folded_and_a_symbol_is_not(self) -> None:
        def paths(code: bytes) -> int:
            result = prove_runtime.run(code + bytes(2), self.ADDRESS)
            self.assertFalse([line for line in result.failures if "INVALID" in line])
            return result.paths

        # PUSH0 ISZERO PUSH1 1 EQ PUSH2 0x000a JUMPI INVALID JUMPDEST STOP: ISZERO of a constant
        # is a constant, the test is decided, and the one path jumps.
        self.assertEqual(paths(bytes([0x5F, 0x15, 0x60, 0x01, 0x14, 0x61, 0x00, 0x0A, 0x57, 0xFE, 0x5B, 0x00])), 1)
        # PUSH1 1 ISZERO PUSH2 0x0008 JUMPI STOP JUMPDEST INVALID: ISZERO of a constant that is
        # not zero is zero, and the one path does not jump.
        self.assertEqual(paths(bytes([0x60, 0x01, 0x15, 0x61, 0x00, 0x08, 0x57, 0x00, 0x5B, 0xFE])), 1)
        # PUSH0 NOT PUSH32 2**256 - 1 EQ PUSH2 0x0029 JUMPI INVALID JUMPDEST STOP: so is NOT.
        self.assertEqual(paths(bytes([0x5F, 0x19, 0x7F]) + bytes([0xFF] * 32) + bytes([0x14, 0x61, 0x00, 0x29, 0x57, 0xFE, 0x5B, 0x00])), 1)
        # CALLER ISZERO PUSH2 0x0007 JUMPI STOP JUMPDEST STOP, and the same with NOT: of a symbol
        # they are terms, the test is not decided, and there are two paths.
        for op in (0x15, 0x19):
            self.assertEqual(paths(bytes([0x33, op, 0x61, 0x00, 0x07, 0x57, 0x00, 0x5B, 0x00])), 2)

    def test_what_is_too_short_to_be_code_is_no_code(self) -> None:
        # A runtime ends in the two bytes of its metadata's length, so three bytes are the least
        # that hold an instruction.
        for runtime in (b"", bytes(1), bytes(2)):
            with self.subTest(length=len(runtime)):
                result = prove_runtime.prove(runtime, self.ADDRESS)
                self.assertEqual(result.failures, ["cannot prove: no code at the address"])
                self.assertEqual((result.paths, result.reverted, result.longest, result.memory_end, result.open), (0, 0, 0, 0, 0))
                self.assertEqual((result.succeeded, result.recorded, result.refused, result.work), ({}, set(), {}, []))
        # STOP, and an empty metadata length: one path of one instruction, which is no function.
        result = prove_runtime.run(bytes(3), self.ADDRESS)
        self.assertEqual((result.paths, result.reverted, result.longest, result.memory_end, result.open), (1, 0, 1, 0, 0))
        self.assertEqual(prove_runtime.prove(bytes(3), self.ADDRESS).failures[0],
                         "a path through no function succeeds; only the three approve functions and approved() may")

    def test_the_code_region_ends_where_the_metadata_begins(self) -> None:
        # The last two bytes give the metadata's length, and both of them count.
        self.assertEqual(prove_runtime.code_region(bytes([0x5B] * 5) + bytes(300) + (300).to_bytes(2, "big")), bytes([0x5B] * 5))
        self.assertEqual(prove_runtime.code_region(bytes([0x5B] * 5) + bytes(2)), bytes([0x5B] * 5))
        code = prove_runtime.code_region(self.runtime)
        self.assertEqual((len(code), code[-1]), (self.END, 0xFE))
        self.assertEqual(int.from_bytes(self.runtime[-2:], "big"), len(self.runtime) - self.END - 2)

    def test_instructions_are_read_with_their_immediates(self) -> None:
        # PUSH0 STOP PUSH1 7 PUSH32 1..32 JUMPDEST DUP1 RETURN, and a PUSH2 that the end of the
        # code cuts short, which reads zeros there as the EVM does. Only a PUSH has an immediate.
        word = bytes(range(1, 33))
        code = bytes([0x5F, 0x00, 0x60, 0x07, 0x7F]) + word + bytes([0x5B, 0x80, 0xF3, 0x61, 0xAB])
        self.assertEqual(prove_runtime.instructions(code), [
            (0, 0x5F, 0), (1, 0x00, None), (2, 0x60, 7), (4, 0x7F, int.from_bytes(word, "big")), (37, 0x5B, None),
            (38, 0x80, None), (39, 0xF3, None), (40, 0x61, 0xAB00)])
        self.assertEqual(prove_runtime.instructions(b""), [])

    def test_the_opcodes_the_tool_runs_are_the_ones_it_names(self) -> None:
        # NAMES holds each opcode the tool runs beside PUSH0 to PUSH32, DUP1 to DUP16 and SWAP1 to
        # SWAP16. No other opcode can be proven, on a symbolic path or in a concrete call.
        self.assertEqual(len(prove_runtime.NAMES), 33)
        allowed = set(prove_runtime.NAMES) | set(range(0x5F, 0xA0))
        for op in range(256):
            code = bytes([op, 0x00, 0x00])
            said = f"opcode {op:#04x} at pc 0x0 is outside the reviewed allowlist"
            for run in (lambda: prove_runtime.run(code, self.ADDRESS), lambda: prove_runtime.execute(code, self.ADDRESS, 0xBEEF, b"")):
                try:
                    run()
                    message = ""
                except prove_runtime.Unsupported as error:
                    message = str(error)
                self.assertEqual(message == said, op not in allowed, f"{op:#04x}: {message}")

    def test_each_opcode_that_touches_memory_is_held_to_the_bound(self) -> None:
        # Each program touches memory up to byte `end` with one opcode: 512 bytes is within the
        # bound, and 513 is past it, on a symbolic path and in a concrete call.
        def programs(end: int) -> tuple:
            whole, word, last = end.to_bytes(2, "big"), (end - 32).to_bytes(2, "big"), (end - 1).to_bytes(2, "big")
            return (
                ("KECCAK256", bytes([0x61]) + whole + bytes([0x5F, 0x20, 0x00])),  # PUSH2 end PUSH0 KECCAK256 STOP
                ("MLOAD", bytes([0x61]) + word + bytes([0x51, 0x00])),  # PUSH2 end - 32 MLOAD STOP
                ("MSTORE", bytes([0x5F, 0x61]) + word + bytes([0x52, 0x00])),  # PUSH0 PUSH2 end - 32 MSTORE STOP
                # PUSH1 1 PUSH0 PUSH2 end - 1 CALLER EXTCODECOPY STOP: one byte of the caller's code.
                ("EXTCODECOPY", bytes([0x60, 0x01, 0x5F, 0x61]) + last + bytes([0x33, 0x3C, 0x00])),
                ("LOG4", bytes([0x5F] * 4 + [0x61]) + whole + bytes([0x5F, 0xA4, 0x00])),  # four PUSH0s, PUSH2 end PUSH0 LOG4 STOP
                ("RETURN", bytes([0x61]) + whole + bytes([0x5F, 0xF3])),  # PUSH2 end PUSH0 RETURN
                ("REVERT", bytes([0x61]) + whole + bytes([0x5F, 0xFD])),  # PUSH2 end PUSH0 REVERT
            )

        self.assertEqual(prove_runtime.MAX_MEMORY, 512)
        for (name, within), (_, past) in zip(programs(512), programs(513)):
            with self.subTest(opcode=name):
                at = len(past) - (1 if name in ("RETURN", "REVERT") else 2)
                result = prove_runtime.run(within + bytes(2), self.ADDRESS)
                self.assertEqual((result.paths, result.memory_end), (1, 512))
                with self.assertRaises(prove_runtime.Unsupported) as raised:
                    prove_runtime.run(past + bytes(2), self.ADDRESS)
                self.assertEqual(str(raised.exception), f"memory past its first 512 bytes at pc {at:#x}")
                ok, returned, _, _ = prove_runtime.execute(within + bytes(2), self.ADDRESS, 0xBEEF, b"")
                self.assertEqual((ok, len(returned)), (name != "REVERT", 512 if name in ("RETURN", "REVERT") else 0))
                with self.assertRaises(prove_runtime.Unsupported) as raised:
                    prove_runtime.execute(past + bytes(2), self.ADDRESS, 0xBEEF, b"")
                self.assertEqual(str(raised.exception), "a concrete call used memory past its first 512 bytes")


    def test_a_jump_to_an_instruction_that_is_no_jumpdest_is_no_jump(self) -> None:
        # PUSH1 4 JUMP STOP CALLER STOP, and PUSH1 1 PUSH1 6 JUMPI STOP CALLER STOP: the target is
        # an instruction, and no JUMPDEST. No path is proven through such a jump, and a concrete
        # call ends there with nothing returned, as in the EVM. With a JUMPDEST in CALLER's place
        # both go on to the STOP.
        for code, at in ((bytes([0x60, 0x04, 0x56, 0x00, 0x33, 0x00]), 2), (bytes([0x60, 0x01, 0x60, 0x06, 0x57, 0x00, 0x33, 0x00]), 4)):
            with self.subTest(code=code.hex()):
                target = len(code) - 2
                self.assertEqual(code[target], 0x33)
                with self.assertRaises(prove_runtime.Unsupported) as raised:
                    prove_runtime.run(code + bytes(2), self.ADDRESS)
                self.assertEqual(str(raised.exception), f"a jump to {target} at pc {at:#x}")
                self.assertEqual(prove_runtime.execute(code + bytes(2), self.ADDRESS, 0xBEEF, b""), (False, b"", [], []))
                landed = code[:target] + bytes([0x5B]) + code[target + 1 :] + bytes(2)
                self.assertEqual(prove_runtime.run(landed, self.ADDRESS).paths, 1)
                self.assertEqual(prove_runtime.execute(landed, self.ADDRESS, 0xBEEF, b""), (True, b"", [], []))

    def test_a_concrete_call_copies_the_callers_code_to_where_it_is_told(self) -> None:
        # PUSH32 ff..ff PUSH0 MSTORE fills the first word of memory. PUSH1 length PUSH1 offset
        # PUSH1 dest CALLER EXTCODECOPY copies into it, and PUSH1 0x40 PUSH0 RETURN returns two
        # words of memory. The caller's code is the ten bytes 1 to 10.
        def copied(dest: int, offset: int, length: int) -> bytes:
            code = bytes([0x7F]) + bytes([0xFF]) * 32 + bytes([0x5F, 0x52, 0x60, length, 0x60, offset, 0x60, dest, 0x33, 0x3C,
                                                               0x60, 0x40, 0x5F, 0xF3, 0x00, 0x00])
            ok, returned, stores, logs = prove_runtime.execute(code, self.ADDRESS, 0xBEEF, b"", caller_code=bytes(range(1, 11)))
            self.assertEqual((ok, stores, logs), (True, [], []))
            return returned

        ones = bytes([0xFF])
        for dest, offset, length, memory in (
            # From the start of the code to the start of memory.
            (0, 0, 4, bytes([1, 2, 3, 4]) + ones * 28 + bytes(32)),
            # From its byte 2 to memory's byte 3: the bytes around them stay.
            (3, 2, 4, ones * 3 + bytes([3, 4, 5, 6]) + ones * 25 + bytes(32)),
            # Across the end of the code, and past it: zeros, as in the EVM.
            (3, 8, 4, ones * 3 + bytes([9, 10, 0, 0]) + ones * 25 + bytes(32)),
            (3, 10, 4, ones * 3 + bytes(4) + ones * 25 + bytes(32)),
            # Across the end of the first word of memory.
            (30, 2, 4, ones * 30 + bytes([3, 4, 5, 6]) + bytes(30)),
            # No bytes.
            (3, 2, 0, ones * 32 + bytes(32)),
        ):
            with self.subTest(dest=dest, offset=offset, length=length):
                self.assertEqual(copied(dest, offset, length), memory)

    def test_a_concrete_call_is_in_block_1_unless_another_is_named(self) -> None:
        # NUMBER PUSH0 MSTORE PUSH1 0x20 PUSH0 RETURN, and an empty metadata length.
        code = bytes([0x43, 0x5F, 0x52, 0x60, 0x20, 0x5F, 0xF3, 0x00, 0x00])
        self.assertEqual(prove_runtime.execute(code, self.ADDRESS, 0xBEEF, b""), (True, (1).to_bytes(32, "big"), [], []))
        self.assertEqual(prove_runtime.execute(code, self.ADDRESS, 0xBEEF, b"", number=7), (True, (7).to_bytes(32, "big"), [], []))

    def test_a_concrete_call_reads_zeros_past_the_end_of_its_calldata(self) -> None:
        # PUSH32 offset CALLDATALOAD PUSH0 MSTORE PUSH1 0x20 PUSH0 RETURN, called with 3 bytes of
        # calldata and with 33.
        def loaded(offset: int, calldata: bytes) -> bytes:
            code = bytes([0x7F]) + offset.to_bytes(32, "big") + bytes([0x35, 0x5F, 0x52, 0x60, 0x20, 0x5F, 0xF3, 0x00, 0x00])
            ok, returned, stores, logs = prove_runtime.execute(code, self.ADDRESS, 0xBEEF, calldata)
            self.assertEqual((ok, stores, logs), (True, [], []))
            return returned

        three, more = bytes([1, 2, 3]), bytes(range(1, 34))
        for offset, word in ((0, three + bytes(29)), (1, three[1:] + bytes(30)), (2, three[2:] + bytes(31)), (3, bytes(32)),
                             (2**256 - 1, bytes(32))):
            with self.subTest(calldata=3, offset=offset):
                self.assertEqual(loaded(offset, three), word)
        for offset, word in ((0, more[:32]), (1, more[1:]), (2, more[2:] + bytes(1)), (32, more[32:] + bytes(31)), (33, bytes(32))):
            with self.subTest(calldata=33, offset=offset):
                self.assertEqual(loaded(offset, more), word)

    def test_the_witnesses_make_the_calls_the_tool_names(self) -> None:
        # Each concrete call that witnesses() makes on the deployed code, as execute() is handed
        # it. Another call of the same kind would do as well for most of these, and a call that
        # is changed must be changed here too.
        p = prove_runtime
        made = []
        real = p.execute

        def recording(runtime, address, caller, calldata, **call):
            made.append((address, caller, calldata, call))
            return real(runtime, address, caller, calldata, **call)

        p.execute = recording
        try:
            self.assertEqual(p.witnesses(self.runtime, self.ADDRESS), [])
        finally:
            p.execute = real
        count = collections.Counter
        # 36 records, each with its repeat and its reading: three functions, six kinds of caller,
        # two blocks. A zero in each argument: 3 + 2 + 2. Value, another address and a missing
        # byte for each approve function. Five calls of approved() or of no function.
        self.assertEqual(len(made), 3 * 36 + 7 + 9 + 5)
        # Three calls at another address, which differs in its last bit.
        self.assertEqual(count(address ^ self.ADDRESS for address, *_ in made), {0: 126, 1: 3})
        # Four calls with value, of 1 wei.
        self.assertEqual(count(call.get("value", 0) for *_, call in made), {0: 125, 1: 4})
        # Each record in its block and its repeat in the next. Every other call in block 1.
        last = 2**64 - 1
        self.assertEqual(count(call.get("number", 1) for *_, call in made), {1: 57, 21_000_000: 18, 21_000_001: 18, last: 18, last + 1: 18})
        # Calldata: three bytes; a selector and two words or three; each of those less a byte.
        self.assertEqual(count(len(calldata) for _, _, calldata, _ in made), {3: 1, 67: 2, 68: 56, 99: 2, 100: 68})
        # The four selectors, a fifth that differs from approved()'s in its last bit, and the
        # three bytes.
        getter = p.GETTER.to_bytes(4, "big")
        self.assertEqual(count(calldata[:4] for _, _, calldata, _ in made), {
            getter: 39, bytes.fromhex("766198c1"): 30, bytes.fromhex("cde40bc4"): 29, bytes.fromhex("de5d6bbc"): 29,
            getter[:3]: 1, (p.GETTER ^ 1).to_bytes(4, "big"): 1})
        # Two callers: the one that approves, and the one that reads the 36 records.
        callers = count(caller for _, caller, *_ in made)
        self.assertEqual(sorted(callers.values()), [36, 93])
        # Both are addresses.
        self.assertTrue(all(0 < caller < 1 << 160 for caller in callers), callers)
        approver = max(callers, key=callers.get)
        # approved() is asked about the approver, and once with a bit above its low 160.
        wallets = count(calldata[4:36] for _, _, calldata, _ in made if calldata[:4] == getter and len(calldata) == 100)
        self.assertEqual(wallets, {approver.to_bytes(32, "big"): 37, (approver | 1 << 160).to_bytes(32, "big"): 1})
        # Each kind of caller makes a record and its repeat, for each function in each block.
        codes = count(call.get("caller_code", b"") for *_, call in made)
        self.assertEqual(codes, {code: 12 + (57 if not code else 0) for _, code in p.WITNESS_CODES})
        # A repeat and a reading find the record's word in storage, and nothing else.
        self.assertEqual(count(len(call.get("storage") or {}) for *_, call in made), {1: 72, 0: 57})
        # A zero in each argument of each approve function, one at a time.
        zeros = sorted((calldata[:4].hex(), i) for _, _, calldata, _ in made for i in range((len(calldata) - 4) // 32)
                       if calldata[4 + 32 * i : 36 + 32 * i] == bytes(32))
        self.assertEqual(zeros, [("766198c1", 0), ("766198c1", 1), ("766198c1", 2), ("cde40bc4", 0), ("cde40bc4", 1),
                                 ("de5d6bbc", 0), ("de5d6bbc", 1)])

    def test_an_endpoint_reply_that_is_code_is_returned_and_one_with_an_error_is_refused(self) -> None:
        from unittest import mock

        address = "0x" + "11" * 20
        asked, sent = [], []

        def replying(reply):
            def urlopen(request, timeout):
                asked.append((request.full_url, json.loads(request.data), timeout))
                sent.append((request.get_method(), sorted(request.header_items())))
                return io.BytesIO(json.dumps(reply).encode())

            return mock.patch("urllib.request.urlopen", urlopen)

        # No code, a byte, and hexadecimal in either case.
        for code in ("0x", "0x00", "0x60806040", "0xABcdEF"):
            with self.subTest(code=code), replying({"jsonrpc": "2.0", "id": 1, "result": code}):
                self.assertEqual(prove_runtime.read_code("https://example.invalid", address), code)
        request = {"jsonrpc": "2.0", "id": 1, "method": "eth_getCode", "params": [address, "latest"]}
        self.assertEqual(asked[0], ("https://example.invalid", request, 30))
        # It is posted as JSON, under the tool's name. urllib writes a header's name with one capital.
        self.assertEqual(sent[0], ("POST", [("Content-type", "application/json"), ("User-agent", "approvals-prove-runtime")]))
        # An http endpoint is asked in the same way, and so is a scheme written in capitals.
        for url in ("http://example.invalid", "HTTPS://example.invalid"):
            with self.subTest(url=url), replying({"jsonrpc": "2.0", "id": 1, "result": "0x00"}):
                self.assertEqual(prove_runtime.read_code(url, address), "0x00")
                self.assertEqual((asked[-1], sent[-1]), ((url, request, 30), sent[0]))
        # Any other scheme is refused before anything is sent, and so is a URL without one.
        before = len(asked)
        for url in ("file:///etc/passwd", "ftp://example.invalid", "ws://example.invalid", "example.invalid", ""):
            with self.subTest(url=url), replying({"jsonrpc": "2.0", "id": 1, "result": "0x00"}):
                with self.assertRaises(SystemExit) as raised:
                    prove_runtime.read_code(url, address)
                self.assertEqual(str(raised.exception), f"prove_runtime: --rpc takes an http or https URL, not {url!r}")
        self.assertEqual(len(asked), before)
        # What is not code: a number, what is not hexadecimal, half a byte, no 0x, nothing.
        for result in (5, "0xzz", "0x123", "6080", ""):
            with self.subTest(result=result), replying({"jsonrpc": "2.0", "id": 1, "result": result}):
                with self.assertRaises(SystemExit) as raised:
                    prove_runtime.read_code("https://example.invalid", address)
                self.assertEqual(str(raised.exception), f"prove_runtime: the endpoint returned {result!r}, not code")
        # An error, whatever else the reply holds.
        for reply in ({"error": {"code": -32000, "message": "no"}}, {"error": "no", "result": "0x00"}):
            with self.subTest(reply=reply), replying(reply):
                with self.assertRaises(SystemExit) as raised:
                    prove_runtime.read_code("https://example.invalid", address)
                self.assertEqual(str(raised.exception), f"prove_runtime: the endpoint refused eth_getCode: {reply['error']}")


class TermRulesTest(unittest.TestCase):
    """The rules by which prove_runtime rewrites the terms of a symbolic path, each tested alone
    (review 7's N-5). A rule that folds what it should not makes one side of a test of the
    runtime disappear from the proof. A rule that folds less makes the tool refuse more."""

    C, A, S, V = prove_runtime.CALLER, prove_runtime.ADDRESS, prove_runtime.SELECTOR, prove_runtime.CALLVALUE
    X, Y = ("cd", 4), ("cd", 36)
    M = (1 << 256) - 1
    MASK160 = (1 << 160) - 1
    # The first three bytes of the caller's code, as EXTCODECOPY writes them to memory.
    HEAD = tuple(("b", prove_runtime.CODEHEAD, i) for i in range(3))

    def test_a_symbol_is_named_for_what_it_holds(self) -> None:
        # A failure prints the term it found, and a reader knows a symbol in it by its name.
        p = prove_runtime
        self.assertEqual((p.CALLER, p.ADDRESS, p.CALLVALUE, p.NUMBER), (("caller",), ("address",), ("callvalue",), ("number",)))
        self.assertEqual((p.CODESIZE, p.CODEHEAD), (("extcodesize",), ("extcode",)))

    def test_the_width_of_a_term(self) -> None:
        C, A, S, V, X, Y, M, head = self.C, self.A, self.S, self.V, self.X, self.Y, self.M, self.HEAD
        for term, bits in (
            # A constant: its own bits, and one bit for zero.
            (0, 1), (1, 1), (0xFF, 8), (0x100, 9), (M, 256),
            # The three symbols with a width, and others.
            (C, 160), (A, 160), (S, 32), (X, 256), (V, 256), (prove_runtime.NUMBER, 256), (prove_runtime.CODESIZE, 256),
            # A mask: the narrower of the term and the mask.
            (("and", X, 0xFF), 8), (("and", C, (1 << 200) - 1), 160), (("and", X, 5 << 10), 13),
            # An OR: its wider side, whichever that is.
            (("or", C, ("and", X, 0xFF)), 160), (("or", ("and", X, 0xFF), C), 160), (("or", ("and", X, 0xFF), ("and", Y, 0xFFFF)), 16),
            (("or", C, ("shl", 8, ("and", C, 255))), 160),
            # A shift left by a constant: that many bits more, and never more than a word.
            (("shl", 8, ("and", X, 0xFF)), 16), (("shl", 95, C), 255), (("shl", 96, C), 256), (("shl", 100, C), 256),
            # A shift by a term, and any other term: a word.
            (("shl", X, 1), 256), (("shr", 8, C), 256), (("add", C, 1), 256), (("not", C), 256), (("sload", 0), 256),
            # A word read from memory: what follows its leading zero bytes.
            (("mload", (0,) * 29 + head), 24), (("mload", (0,) * 31 + head[:1]), 8), (("mload", head + (0,) * 29), 256),
            (("mload", (0,) * 32), 1),
        ):
            with self.subTest(term=term):
                self.assertEqual(prove_runtime.width(term), bits)

    def test_a_mask_of_low_bits(self) -> None:
        for mask, bits in ((0, 0), (1, 1), (3, 2), (0xFF, 8), (self.MASK160, 160), (self.M, 256),
                           (2, 0), (5, 0), (0xFE, 0), (self.MASK160 ^ 2, 0), (1 << 255, 0)):
            with self.subTest(mask=mask):
                self.assertEqual(prove_runtime.low_ones(mask), bits)

    def test_and(self) -> None:
        C, A, S, X, Y, M, mask = self.C, self.A, self.S, self.X, self.Y, self.M, self.MASK160
        for a, b, want in (
            (0b1100, 0b1010, 0b1000),
            # With zero, and with the whole word.
            (C, 0, 0), (0, C, 0), (X, M, X), (M, X, X),
            # A mask of low bits no narrower than the term is the term. One bit narrower is not,
            # and neither is a mask with a hole, however wide.
            (C, mask, C), (mask, C, C), (A, mask, A), (C, M >> 1, C), (S, 0xFFFFFFFF, S),
            (C, mask >> 1, ("and", C, mask >> 1)), (A, mask >> 1, ("and", A, mask >> 1)), (S, 0x7FFFFFFF, ("and", S, 0x7FFFFFFF)),
            (C, mask ^ 2, ("and", C, mask ^ 2)), (C, M ^ 2, ("and", C, M ^ 2)),
            (X, 0xFF, ("and", X, 0xFF)), (0xFF, X, ("and", X, 0xFF)),
            # A mask of a mask: one mask of the bits in both.
            (("and", X, 0xFF), 0x0F, ("and", X, 0x0F)), (("and", X, 0x0F), 0xFF, ("and", X, 0x0F)), (("and", X, 0xF0), 0x0F, 0),
            (("and", X, 0x3C), 0x0F, ("and", X, 0x0C)),
            # A mask of an OR: the mask of each side, and a side it makes zero is gone.
            (("or", A, C), 0xFF, ("or", ("and", A, 0xFF), ("and", C, 0xFF))),
            (("or", ("and", X, 0xFF), ("shl", 8, Y)), 0xFF, ("and", X, 0xFF)),
            (prove_runtime.or_(X, ("shl", 8, X)), 0xFF, ("and", X, 0xFF)),
            (("or", ("shl", 8, Y), ("and", X, 0xFF)), 0xFF, ("and", X, 0xFF)),
            (("or", ("shl", 8, X), ("shl", 16, Y)), 0xFF, 0),
            # A mask of a shift left: the shift of a mask, and zero when the mask is all below.
            (("shl", 8, C), 0xFF, 0), (("shl", 8, C), 0xFF00, ("shl", 8, ("and", C, 0xFF))),
            (("shl", 8, C), 0x1FF00, ("shl", 8, ("and", C, 0x1FF))), (("shl", 8, C), 0x1FFFF, ("shl", 8, ("and", C, 0x1FF))),
            (("shl", 8, ("and", X, 0xFF)), 0xFFFF, ("shl", 8, ("and", X, 0xFF))),
            (("shl", 96, C), M, ("shl", 96, C)),
            # Any other term keeps its mask.
            (("shl", X, 1), 0xFF, ("and", ("shl", X, 1), 0xFF)), (("not", X), 0xFF, ("and", ("not", X), 0xFF)),
            (("not", ("and", X, 0xFF)), 0xFF, ("and", ("not", ("and", X, 0xFF)), 0xFF)),
            (("shr", 8, X), 0xFF, ("and", ("shr", 8, X), 0xFF)),
            # Two terms: in one order, whichever comes first.
            (C, A, ("and", A, C)), (A, C, ("and", A, C)), (X, X, ("and", X, X)),
        ):
            with self.subTest(a=a, b=b):
                self.assertEqual(prove_runtime.and_(a, b), want)

    def test_or(self) -> None:
        C, A, M = self.C, self.A, self.M
        for a, b, want in (
            (0b1100, 0b1010, 0b1110), (0, 0, 0),
            # With zero: the other side. With anything else, one bit included: an OR.
            (0, C, C), (C, 0, C), (1, C, ("or", C, 1)), (C, 1, ("or", C, 1)), (M, C, ("or", C, M)),
            # Two terms: in one order, whichever comes first.
            (C, A, ("or", A, C)), (A, C, ("or", A, C)), (C, C, ("or", C, C)),
        ):
            with self.subTest(a=a, b=b):
                self.assertEqual(prove_runtime.or_(a, b), want)

    def test_an_operation_on_two_constants(self) -> None:
        # The first operand is the one on top of the stack, as the EVM takes it.
        M, top = self.M, 1 << 255
        for op, a, b, want in (
            (0x01, 1, 2, 3), (0x01, M, 1, 0), (0x01, M, M, M - 1),
            (0x03, 5, 3, 2), (0x03, 3, 5, M - 1), (0x03, 0, 1, M),
            (0x10, 4, 5, 1), (0x10, 5, 5, 0), (0x10, 6, 5, 0), (0x10, 0, M, 1), (0x10, M, 0, 0),
            # Signed: M is -1, and 1 << 255 is the least number there is.
            (0x12, 5, 6, 1), (0x12, 6, 5, 0), (0x12, 5, 5, 0), (0x12, M, 1, 1), (0x12, 1, M, 0), (0x12, M, M, 0),
            (0x12, M - 1, M, 1), (0x12, top, 0, 1), (0x12, 0, top, 0), (0x12, top, top - 1, 1), (0x12, top - 1, top, 0),
            (0x14, 5, 5, 1), (0x14, 5, 6, 0),
            (0x16, 0b1100, 0b1010, 0b1000), (0x17, 0b1100, 0b1010, 0b1110),
            # A shift: the first operand is how far. 256 bits or more leave nothing.
            (0x1B, 0, 7, 7), (0x1B, 1, 1, 2), (0x1B, 8, M, M ^ 0xFF), (0x1B, 255, 1, top), (0x1B, 255, 3, top),
            (0x1B, 256, 1, 0), (0x1B, 257, M, 0), (0x1B, M, 1, 0),
            (0x1C, 0, 7, 7), (0x1C, 1, 2, 1), (0x1C, 8, 0xFF00, 0xFF), (0x1C, 255, top, 1), (0x1C, 255, M, 1),
            (0x1C, 256, M, 0), (0x1C, 257, M, 0), (0x1C, M, M, 0),
        ):
            with self.subTest(op=prove_runtime.NAMES[op], a=a, b=b):
                self.assertEqual(prove_runtime.binop(op, a, b), want)

    def test_an_operation_on_a_term(self) -> None:
        C, A, X, Y, head = self.C, self.A, self.X, self.Y, self.HEAD
        word = ("mload", head + (0,) * 29)
        for op, a, b, want in (
            # EQ: one for a term and itself; else an EQ in one order, whichever comes first.
            (0x14, C, C, 1), (0x14, X, X, 1), (0x14, C, A, ("eq", A, C)), (0x14, A, C, ("eq", A, C)),
            (0x14, 5, C, ("eq", C, 5)), (0x14, C, 5, ("eq", C, 5)),
            # ADD and SUB: zero added or taken away changes nothing. Nothing else is folded.
            (0x01, X, 0, X), (0x01, 0, X, X), (0x03, X, 0, X),
            (0x01, X, 5, ("add", X, 5)), (0x01, 5, X, ("add", 5, X)), (0x01, X, Y, ("add", X, Y)),
            (0x03, X, 5, ("sub", X, 5)), (0x03, 0, X, ("sub", 0, X)), (0x03, X, X, ("sub", X, X)), (0x03, 5, X, ("sub", 5, X)),
            # A comparison or a shift of a term stays as it is.
            (0x10, X, 5, ("lt", X, 5)), (0x10, 5, X, ("lt", 5, X)), (0x10, X, X, ("lt", X, X)),
            (0x12, X, 5, ("slt", X, 5)), (0x12, 5, X, ("slt", 5, X)), (0x12, X, X, ("slt", X, X)),
            (0x1B, 8, X, ("shl", 8, X)), (0x1B, X, 0, ("shl", X, 0)), (0x1B, 0, X, ("shl", 0, X)), (0x1B, X, 8, ("shl", X, 8)),
            (0x1C, 8, X, ("shr", 8, X)), (0x1C, X, 8, ("shr", X, 8)), (0x1C, 0, X, ("shr", 0, X)), (0x1C, 232, X, ("shr", 232, X)),
            # AND and OR go by their own rules.
            (0x16, C, self.MASK160, C), (0x16, X, 0, 0), (0x17, 0, C, C), (0x17, C, 1, ("or", C, 1)),
            # A word read from memory, shifted right by whole bytes: its leading bytes, with
            # zeros before them. By 256 bits or more nothing is left. By other than whole bytes
            # it stays a shift.
            (0x1C, 232, word, ("mload", (0,) * 29 + head)), (0x1C, 240, word, ("mload", (0,) * 30 + head[:2])),
            (0x1C, 248, word, ("mload", (0,) * 31 + head[:1])), (0x1C, 8, word, ("mload", (0,) + head + (0,) * 28)),
            (0x1C, 0, word, word), (0x1C, 256, word, 0), (0x1C, 1 << 200, word, 0),
            (0x1C, 4, word, ("shr", 4, word)), (0x1C, 233, word, ("shr", 233, word)),
        ):
            with self.subTest(op=prove_runtime.NAMES[op], a=a, b=b):
                self.assertEqual(prove_runtime.binop(op, a, b), want)

    def test_a_word_in_memory(self) -> None:
        X, Y, M = self.X, self.Y, self.M
        word_bytes, word_of = prove_runtime.word_bytes, prove_runtime.word_of
        self.assertEqual(word_bytes(0x0102), [0] * 30 + [1, 2])
        self.assertEqual(word_bytes(M), [0xFF] * 32)
        self.assertEqual(word_bytes(X), [("b", X, i) for i in range(32)])
        # 32 bytes make a number, or the term whose bytes they are in order.
        for value in (0, 7, 0x0102, 1 << 255, M, X, self.C):
            self.assertEqual(word_of(word_bytes(value)), value)
        # Anything else is a word read from memory: bytes of a term and constants, bytes of a
        # term out of their places, bytes of two terms.
        x, y = word_bytes(X), word_bytes(Y)
        for data in (x[:1] + [0] * 31, [0] + x[1:], x[1:] + [0], x[1:] + x[:1], x[:16] + y[16:], y[:1] + x[1:], x[:31] + [7],
                     # One byte of a term 32 times: its first, and its last.
                     x[:1] * 32, x[31:] * 32):
            with self.subTest(data=data):
                self.assertEqual(word_of(data), ("mload", tuple(data)))

    def test_the_hash_of_bytes_in_memory(self) -> None:
        X, Y = self.X, self.Y
        keccak = prove_runtime.keccak_term
        x, y = prove_runtime.word_bytes(X), prove_runtime.word_bytes(Y)
        # Bytes that are all constants are hashed.
        self.assertEqual(keccak([]), 0xC5D2460186F7233C927E7DB2DCC703C0E500B653CA82273B7BFAD8045D85A470)
        self.assertEqual(keccak(list(b"abc")), 0x4E03657AEA45A94FC7D47BA826C8D667C0D1E6E33A64A036EC44F58FA12D6C45)
        # Anything else is a term of segments: a run of constants, a whole word of a term, or a
        # part of one, from its first byte to the byte after its last.
        for memory, segments in (
            (x, (("w", X),)), (x + y, (("w", X), ("w", Y))), (y + x, (("w", Y), ("w", X))), (x + x, (("w", X), ("w", X))),
            ([3] + x, (("c", b"\x03"), ("w", X))), (x + [1, 2], (("w", X), ("c", b"\x01\x02"))),
            ([1, 2] + x + [3] + y, (("c", b"\x01\x02"), ("w", X), ("c", b"\x03"), ("w", Y))),
            (x[30:], (("p", X, 30, 32),)), (x[31:], (("p", X, 31, 32),)), (x[30:31], (("p", X, 30, 31),)),
            (x[:31], (("p", X, 0, 31),)), (x[1:], (("p", X, 1, 32),)), (x[:1], (("p", X, 0, 1),)), (x[5:9], (("p", X, 5, 9),)),
            # Two parts that meet are one part, and the whole word when they are all of it.
            (x[:16] + x[16:], (("w", X),)), (x[4:8] + x[8:12], (("p", X, 4, 12),)),
            # Parts that do not meet, that come out of order, or that are of two terms, stay apart.
            (x[:16] + [0] + x[16:], (("p", X, 0, 16), ("c", b"\x00"), ("p", X, 16, 32))),
            (x[:2] + x[3:5], (("p", X, 0, 2), ("p", X, 3, 5))), (x[1:2] + x[:1], (("p", X, 1, 2), ("p", X, 0, 1))),
            (x[:16] + x[:16], (("p", X, 0, 16), ("p", X, 0, 16))), (x[:1] + y[1:], (("p", X, 0, 1), ("p", Y, 1, 32))),
            (x[:16] + y[16:], (("p", X, 0, 16), ("p", Y, 16, 32))),
            # The two terms the other way round: of two terms, Python sorts one above the other.
            (y[:1] + x[1:], (("p", Y, 0, 1), ("p", X, 1, 32))), (y[:16] + x[16:], (("p", Y, 0, 16), ("p", X, 16, 32))),
        ):
            with self.subTest(memory=memory):
                self.assertEqual(keccak(list(memory)), ("keccak", segments))

    def test_one_term_replaced_in_another(self) -> None:
        X, Y, C = self.X, self.Y, self.C
        substitute = prove_runtime.substitute
        self.assertEqual(substitute(X, X, Y), Y)
        self.assertEqual(substitute(("and", X, 5), X, 7), ("and", 7, 5))
        self.assertEqual(substitute(("keccak", (("w", ("and", X, 5)), ("w", X))), ("and", X, 5), X), ("keccak", (("w", X), ("w", X))))
        self.assertEqual(substitute(("or", C, 5), X, Y), ("or", C, 5))
        self.assertEqual(substitute(5, X, Y), 5)

    # What a term means, to test the rules against.

    @staticmethod
    def signed(value: int) -> int:
        return value - (1 << 256) if value >> 255 else value

    def value(self, term, env: dict) -> int:
        """What a term means once each symbol has a value. Written apart from the tool."""
        if isinstance(term, int):
            return term
        if term in env:
            return env[term]
        name = term[0]
        if name == "mload":
            return int.from_bytes(bytes(x if isinstance(x, int) else self.value(x[1], env).to_bytes(32, "big")[x[2]] for x in term[1]), "big")
        a = self.value(term[1], env)
        if name == "iszero":
            return int(a == 0)
        if name == "not":
            return self.M - a
        b = self.value(term[2], env)
        if name == "and":
            return a & b
        if name == "or":
            return a | b
        if name == "eq":
            return int(a == b)
        if name == "add":
            return (a + b) % 2**256
        if name == "sub":
            return (a - b) % 2**256
        if name == "lt":
            return int(a < b)
        if name == "slt":
            return int(self.signed(a) < self.signed(b))
        if name == "shl":
            return b * 2**a % 2**256 if a < 256 else 0
        if name == "shr":
            return b // 2**a if a < 256 else 0
        raise AssertionError(f"a term the test does not know: {term!r}")

    OPERATIONS = {0x01: "add", 0x03: "sub", 0x10: "lt", 0x12: "slt", 0x14: "eq", 0x16: "and", 0x17: "or", 0x1B: "shl", 0x1C: "shr"}

    def test_the_rules_keep_what_a_term_means(self) -> None:
        # A rule may rewrite a term and may not change what it means. Terms are built by the tool's
        # own rules: first by each operation on each two of 40 symbols and constants at the edges,
        # and then 4,000 more, each from two terms built before it or from those 40. For seven sets
        # of values of the symbols, at their edges and at random, each term means what the EVM's
        # operation makes of what its operands mean, and has no more bits than width() says.
        p = prove_runtime
        rng = random.Random(6529)
        M, mask = self.M, self.MASK160
        pool = [self.C, self.A, self.S, self.X, self.Y, self.V, p.NUMBER, p.CODESIZE,
                ("mload", (0,) * 29 + self.HEAD), ("mload", self.HEAD + (0,) * 29),
                0, 1, 2, 5, 8, 24, 64, 96, 159, 160, 224, 232, 248, 255, 256, 0xFF, 0xFF00, 0xFFFF, 0x0F0F, (1 << 32) - 1, (1 << 64) - 1,
                mask >> 1, mask, mask ^ 2, 1 << 159, 1 << 160, 1 << 255, (1 << 255) - 1, M - 1, M]
        symbols = (self.C, self.A, ("cd", 0), self.X, self.Y, self.V, p.NUMBER, p.CODESIZE, p.CODEHEAD)
        edges = (0, 1, 0xFF, 1 << 159, mask, 1 << 255, M)
        envs = [{symbol: edge & (mask if symbol in (self.C, self.A) else M) for symbol in symbols} for edge in (0, M)]
        for _ in range(5):
            envs.append({symbol: (rng.choice(edges) if rng.random() < 0.3 else rng.getrandbits(256)) & (mask if symbol in (self.C, self.A) else M)
                         for symbol in symbols})
        seen, first = set(pool), tuple(pool)
        self.assertEqual(len(first), 40)
        every = [(op, a, b) for op in self.OPERATIONS for a in first for b in first]
        # Half of the later operands are of the 40, so that terms of few parts keep coming.
        later = ((rng.choice(list(self.OPERATIONS)), *(rng.choice(first if rng.random() < 0.5 else pool) for _ in range(2)))
                 for _ in range(4000))
        for op, a, b in itertools.chain(every, later):
            term = p.binop(op, a, b)
            for env in envs:
                means = self.value((self.OPERATIONS[op], self.value(a, env), self.value(b, env)), env)
                self.assertEqual(self.value(term, env), means, (p.NAMES[op], a, b, term))
                self.assertLess(means, 1 << p.width(term), term)
            if term not in seen and p.parts(term, 12) <= 12:
                seen.add(term)
                pool.append(term)
        # Most of what was built is new terms, of every kind the rules build.
        self.assertGreater(len(pool), 8000)
        self.assertEqual({term[0] for term in pool if isinstance(term, tuple) and len(term) == 3},
                         {"add", "and", "eq", "lt", "or", "shl", "shr", "slt", "sub"})

    def test_two_strings_of_bytes_with_one_term_are_one_string(self) -> None:
        # keccak_term() may not give one term to two strings of bytes that differ. 3,000 strings
        # are made of runs of constants and of parts of two words whose 64 bytes all differ, so
        # that two strings are equal only when they are made of the same bytes.
        rng = random.Random(6529)
        words = {self.X: bytes(range(1, 33)), self.Y: bytes(range(101, 133))}
        parts = {term: prove_runtime.word_bytes(term) for term in words}
        strings: dict = {}
        for _ in range(3000):
            memory: list = []
            for _ in range(rng.randint(1, 4)):
                if rng.random() < 0.3:
                    memory += [rng.choice((0, 0xEE, 0xFF)) for _ in range(rng.randint(1, 3))]
                else:
                    first = rng.choice((0, 0, 1, 15, 16, 29, 30, 31, rng.randint(0, 31)))
                    last = rng.choice((32, 32, first + 1, rng.randint(first + 1, 32)))
                    memory += parts[rng.choice((self.X, self.Y))][first:last]
            string = bytes(x if isinstance(x, int) else words[x[1]][x[2]] for x in memory)
            term = prove_runtime.keccak_term(memory)
            if all(isinstance(x, int) for x in memory):
                self.assertEqual(term, int(prove_runtime.keccak256(string), 16))
            self.assertEqual(strings.setdefault(term, string), string, memory)
        self.assertGreater(len(strings), 2000)


class ProveRuntimeMainTest(unittest.TestCase):
    """prove_runtime's main(): what it reads, what it prints and what it returns (review 7's N-6).
    CI runs the tool as a command and takes its exit status for the proof's verdict."""

    ROOT, ADDRESS, END = ProveRuntimeTest.ROOT, ProveRuntimeTest.ADDRESS, ProveRuntimeTest.END
    TOOL = ROOT / "tools" / "prove_runtime.py"
    FIXTURE = ROOT / "test" / "fixtures" / "approvals-runtime.hex"
    HASH = "0xe0bc0d94e4ca9c5759bde20769e2f010fdf3577258b778dd1d5c69d89657dcff"
    # What the tool prints of the deployed code, after the hash and where the code came from.
    SUMMARY = """: 31 paths, 24 revert; the rest end in STOP or RETURN:
  approveProposal: 2
  approveTransaction: 2
  approveValidatorKeys: 2
  approved: 1
Each path that reverts decided one of the design's reasons to refuse, returns that reason's
data and has written nothing:
  the call carries value: 1
  the calldata is shorter than four bytes: 1
  the selector is not one of the four: 1
  an argument is missing: 4
  the wallet word is not an address: 1
  ADDRESS is not the contract's address: 3
  an argument is zero: 7
  the word at the design's slot is not zero: 6
Each approve function records for a caller with code and for one without; every path that
writes makes one SSTORE at the design's slot and one LOG4 with the design's topics and data;
approved() returns the low 64 bits of the word under root 0; the concrete calls agree.
Each path that records or answers runs as many instructions as the reviewed runtime's, and
each that refuses runs no more than its function's longest refusal there. The longest path
runs 338, of 400 allowed. The paths use 321 bytes of memory, of 512. A path reads storage
once at most. Gas is not priced.
"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.runtime = bytes.fromhex(cls.FIXTURE.read_text(encoding="utf-8").strip().removeprefix("0x"))
        # A wrong runtime: the mask on the event's data, PUSH7 0xffffffffffffff, is made
        # 0xffffffff, and the data keeps the low 8 bits of the length of the caller's code.
        assert cls.runtime[0x2FE:0x306] == bytes([0x66]) + bytes([0xFF]) * 7
        cls.wrong = cls.runtime[:0x2FF] + bytes(3) + cls.runtime[0x302:]
        # Other code than the record's that the proof holds on: one bit of the metadata differs.
        cls.other = cls.runtime[: cls.END + 10] + bytes([cls.runtime[cls.END + 10] ^ 1]) + cls.runtime[cls.END + 11 :]

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = pathlib.Path(folder.name)

    def summary(self, note: str, code_hash: str | None = None) -> str:
        return f"Code hash {code_hash or self.HASH} ({note})" + self.SUMMARY

    def file(self, runtime: bytes, text: str = "0x{}\n") -> str:
        path = self.folder / "runtime.hex"
        path.write_text(text.format(runtime.hex()), encoding="utf-8")
        return str(path)

    def failures(self, runtime: bytes) -> str:
        """What the tool prints of a runtime that fails: each failure, on standard error."""
        failures = prove_runtime.prove(runtime, self.ADDRESS).failures
        self.assertTrue(failures)
        return "".join(f"prove_runtime: {line}\n" for line in failures)

    def main(self, *arguments: str) -> tuple[int, str, str]:
        """main()'s return value, and what it wrote to standard output and to standard error."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = prove_runtime.main(list(arguments))
        return status, out.getvalue(), err.getvalue()

    def no_build(self):
        from unittest import mock

        return mock.patch.object(prove_runtime, "build_runtime", side_effect=AssertionError("the build was read"))

    def test_the_fixtures_hash_and_the_two_other_runtimes(self) -> None:
        self.assertEqual(prove_runtime.keccak256(self.runtime), self.HASH)
        self.assertEqual(prove_runtime.prove(self.other, self.ADDRESS).failures, [])
        self.assertNotEqual(prove_runtime.keccak256(self.other), self.HASH)
        wrong = prove_runtime.prove(self.wrong, self.ADDRESS).failures
        # Six paths that record, and the six records of the caller with 24,576 bytes of code.
        self.assertEqual(len(wrong), 12)
        self.assertTrue(wrong[0].startswith("a path through approveTransaction logs data "), wrong[0])
        self.assertTrue(wrong[-1].endswith("does not log the design's event"), wrong[-1])

    def test_the_deployed_code_in_a_file_passes_and_the_summary_is_printed(self) -> None:
        with self.no_build():
            for text in ("0x{}\n", "{}", "  0x{}  \n\n"):
                with self.subTest(text=text):
                    self.assertEqual(self.main("--code-file", self.file(self.runtime, text), "--address", hex(self.ADDRESS)),
                                     (0, self.summary("read from a file"), ""))
            self.assertEqual(self.main("--address", hex(self.ADDRESS), "--code-file", str(self.FIXTURE)),
                             (0, self.summary("read from a file"), ""))

    def test_a_wrong_runtime_in_a_file_fails_and_no_summary_is_printed(self) -> None:
        with self.no_build():
            self.assertEqual(self.main("--code-file", self.file(self.wrong), "--address", hex(self.ADDRESS)), (1, "", self.failures(self.wrong)))
            # The deployed code at another address than its own is wrong too.
            status, out, err = self.main("--code-file", str(self.FIXTURE), "--address", hex(self.ADDRESS ^ 1))
            self.assertEqual((status, out), (1, ""))
            self.assertIn("prove_runtime: a path through approveTransaction writes without ADDRESS equal to", err)

    def test_without_a_file_or_an_endpoint_the_build_is_proven(self) -> None:
        from unittest import mock

        for runtime, expected in ((self.runtime, (0, self.summary("the build's"), "")), (self.wrong, (1, "", self.failures(self.wrong)))):
            built = mock.patch.object(prove_runtime, "build_runtime", return_value=(runtime, self.ADDRESS))
            with self.subTest(status=expected[0]), built as build:
                self.assertEqual(self.main(), expected)
                build.assert_called_once_with()

    def test_code_read_through_an_endpoint_is_proven_and_checked_against_the_record(self) -> None:
        from unittest import mock

        url, address = "https://example.invalid", hex(self.ADDRESS)
        record = json.loads((self.ROOT / "deployments" / "sepolia-v2.json").read_text(encoding="utf-8"))
        self.assertEqual((int(record["address"], 16), record["codeHash"].lower()), (self.ADDRESS, self.HASH))

        def read(runtime: bytes):
            return mock.patch.object(prove_runtime, "read_code", return_value="0x" + runtime.hex())

        with self.no_build():
            # The record's code at the record's address.
            with read(self.runtime) as asked:
                self.assertEqual(self.main("--rpc", url, "--address", address), (0, self.summary("the deployment record's"), ""))
                asked.assert_called_once_with(url, address)
            # Code that passes the proof and is not the record's fails, and for that alone.
            with read(self.other):
                self.assertEqual(self.main("--rpc", url, "--address", address), (1, "", (
                    f"prove_runtime: the endpoint returned code hashing to {prove_runtime.keccak256(self.other)}, "
                    f"not the record's {record['codeHash']}\n")))
            # Code that fails the proof fails for the proof and for the record.
            with read(self.wrong):
                status, out, err = self.main("--rpc", url, "--address", address)
                self.assertEqual((status, out), (1, ""))
                self.assertEqual(err.splitlines(keepends=True)[:-1], self.failures(self.wrong).splitlines(keepends=True))
                self.assertIn("prove_runtime: the endpoint returned code hashing to ", err.splitlines()[-1])
            # No code at the record's address fails for that, and is compared with nothing.
            with read(b""):
                self.assertEqual(self.main("--rpc", url, "--address", address),
                                 (1, "", "prove_runtime: cannot prove: no code at the address\n"))
            # At an address with no record, the code is proven and compared with nothing.
            elsewhere = self.ADDRESS ^ 1
            self.assertEqual(self.runtime.count(self.ADDRESS.to_bytes(20, "big")), 1)
            moved = self.runtime.replace(self.ADDRESS.to_bytes(20, "big"), elsewhere.to_bytes(20, "big"))
            with read(moved):
                self.assertEqual(self.main("--rpc", url, "--address", hex(elsewhere)),
                                 (0, self.summary("not checked against a deployment record", prove_runtime.keccak256(moved)), ""))

    def test_the_build_is_read_with_its_address_at_each_immutable(self) -> None:
        from unittest import mock

        # A build whose runtime, of 100 bytes, names its own address at byte 3 and at byte 50.
        init, runtime, starts = b"init code", bytes([0xEE]) * 100, [3, 50]
        word = self.ADDRESS.to_bytes(32, "big")
        with mock.patch.object(check_addresses, "read_build", return_value=(init, runtime, starts)) as read, \
                mock.patch.object(check_addresses, "documented_salt_name", return_value="a salt") as named, \
                mock.patch.object(check_addresses, "build_values", return_value={"address": f"{self.ADDRESS:#042x}"}) as valued:
            built = prove_runtime.build_runtime()
        self.assertEqual(built, (bytes([0xEE]) * 3 + word + bytes([0xEE]) * 15 + word + bytes([0xEE]) * 18, self.ADDRESS))
        read.assert_called_once_with()
        named.assert_called_once_with((self.ROOT / "docs" / "deploying.md").read_text(encoding="utf-8"))
        valued.assert_called_once_with(init, runtime, starts, "a salt")

    def test_a_reason_that_no_path_refused_for_is_counted_as_none(self) -> None:
        from unittest import mock

        # prove() is not run: its result is one with no failure and no path. The summary has a
        # line for each of the eight reasons, and each says 0.
        nothing = mock.patch.object(prove_runtime, "prove", return_value=prove_runtime.Result())
        with self.no_build(), nothing as proven:
            status, out, err = self.main("--code-file", self.file(self.runtime), "--address", hex(self.ADDRESS))
        proven.assert_called_once_with(self.runtime, self.ADDRESS)
        self.assertEqual((status, err), (0, ""))
        self.assertEqual(len(prove_runtime.REVERT_DATA), 8)
        self.assertEqual([line for line in out.splitlines() if line.startswith("  ")], [f"  {reason}: 0" for reason in prove_runtime.REVERT_DATA])

    def test_an_address_is_needed_with_a_file_or_an_endpoint_and_only_one_of_them_is_taken(self) -> None:
        from unittest import mock

        with self.no_build(), mock.patch.object(prove_runtime, "read_code", side_effect=AssertionError("an endpoint was read")):
            for arguments, said in (
                (("--code-file", str(self.FIXTURE)), "--address is needed with --code-file or --rpc"),
                (("--rpc", "https://example.invalid"), "--address is needed with --code-file or --rpc"),
                (("--code-file", str(self.FIXTURE), "--rpc", "https://example.invalid", "--address", hex(self.ADDRESS)),
                 "not allowed with argument"),
                (("--code-file",), "expected one argument"),
                (("runtime.hex",), "unrecognized arguments"),
            ):
                with self.subTest(arguments=arguments):
                    out, err = io.StringIO(), io.StringIO()
                    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as raised:
                        prove_runtime.main(list(arguments))
                    self.assertEqual((raised.exception.code, out.getvalue()), (2, ""))
                    self.assertIn(said, err.getvalue())

    def test_the_help_says_what_the_tool_proves_and_what_it_leaves_out(self) -> None:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as raised:
            prove_runtime.main(["--help"])
        self.assertEqual((raised.exception.code, err.getvalue()), (0, ""))
        text = " ".join(out.getvalue().split())
        self.assertIn(" ".join(prove_runtime.__doc__.split("\n\n")[0].split()), text)
        for said in ("Gas is outside the proof", "A dearer instruction in place of a cheaper one passes",
                     "a file holding the runtime as hex", "read the runtime at --address through this JSON-RPC endpoint",
                     "which its code compares ADDRESS with"):
            self.assertIn(said, text)

    def test_the_command_exits_with_mains_verdict(self) -> None:
        # The tool as CI runs it: a command, whose exit status is the verdict.
        def command(*arguments: str) -> tuple[int, str, str]:
            tool, environment = self.TOOL, None
            # A copy that WeakenedProverTest changed in memory is no command until it is a file.
            changed = getattr(prove_runtime, "weakened", None)
            if changed is not None:
                tool = self.folder / "prove_runtime.py"
                tool.write_text(changed, encoding="utf-8")
                environment = {**os.environ, "PYTHONPATH": str(self.TOOL.parent)}
            done = subprocess.run([sys.executable, "-B", str(tool), *arguments], capture_output=True, text=True, timeout=120,
                                  env=environment)
            return done.returncode, done.stdout, done.stderr

        self.assertEqual(command("--code-file", str(self.FIXTURE), "--address", hex(self.ADDRESS)), (0, self.summary("read from a file"), ""))
        self.assertEqual(command("--code-file", self.file(self.wrong), "--address", hex(self.ADDRESS)), (1, "", self.failures(self.wrong)))
        status, out, err = command("--code-file", str(self.FIXTURE))
        self.assertEqual((status, out), (2, ""))
        self.assertIn("--address is needed with --code-file or --rpc", err)



# ---- A process for weakened copies of prove_runtime ----

# What a process that runs weakened copies of the tool may take: bytes of memory, seconds for one
# job, and seconds in all.
WEAKENED_MEMORY = 2 << 30
WEAKENED_SECONDS = 60
WEAKENED_PROCESS_SECONDS = 170


def limit_memory(limit: int) -> bool:
    """Has the operating system refuse this process memory past `limit` bytes, and each process
    it starts. True when the limit is in place: on Windows through a job object, and elsewhere
    through the limit on the address space. The job also ends those processes when this one
    ends. A lower limit that the process came with is kept, and a limit of no bytes is none."""
    if limit <= 0:
        return False
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class Basic(ctypes.Structure):
            _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                        ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                        ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                        ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD)]

        class Extended(ctypes.Structure):
            _fields_ = [("Basic", Basic), ("IoInfo", ctypes.c_uint64 * 6), ("ProcessMemoryLimit", ctypes.c_size_t),
                        ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                        ("PeakJobMemoryUsed", ctypes.c_size_t)]

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateJobObjectW.restype = wintypes.HANDLE
        kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        job = kernel.CreateJobObjectW(None, None)
        info = Extended()
        info.Basic.LimitFlags = 0x100 | 0x2000  # JOB_OBJECT_LIMIT_PROCESS_MEMORY and JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        info.ProcessMemoryLimit = limit
        # JobObjectExtendedLimitInformation is class 9. The job lasts as long as the process.
        return bool(job and kernel.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))
                    and kernel.AssignProcessToJobObject(job, kernel.GetCurrentProcess()))
    import resource

    try:
        soft, hard = resource.getrlimit(resource.RLIMIT_AS)
        # Only a privileged process may raise its hard limit, so a lower one stays as it is.
        hard = limit if hard == resource.RLIM_INFINITY else min(hard, limit)
        soft = hard if soft == resource.RLIM_INFINITY else min(soft, hard)
        resource.setrlimit(resource.RLIMIT_AS, (soft, hard))
    except (ValueError, OSError):
        return False
    return True


def weakened_tool(source: str, old: str | None = None, new: str = "") -> types.ModuleType:
    """A copy of prove_runtime built in memory from `source`, with the one text `old` changed to
    `new`. No file is written."""
    changed = source
    if old is not None:
        if source.count(old) != 1:
            raise ValueError(f"not once in prove_runtime.py: {old!r}")
        changed = source.replace(old, new)
    copy = types.ModuleType("prove_runtime_copy")
    copy.__file__ = prove_runtime.__file__
    # The tool's dataclasses look their module up by name as they are built, and the tool puts
    # its folder on the import path.
    path = list(sys.path)
    sys.modules[copy.__name__] = copy
    try:
        exec(compile(changed, copy.__file__, "exec"), copy.__dict__)
    finally:
        del sys.modules[copy.__name__]
        sys.path[:] = path
    # The changed source, for a test that runs the tool as a command. None for the tool as it is.
    copy.weakened = None if old is None else changed
    return copy


def run_against(tool: types.ModuleType, name: str) -> unittest.TestResult:
    """The result of one test of this file, run with `tool` in the place of prove_runtime. `name`
    is a test of ProveRuntimeTest, or Class.test for a test of another class."""
    owner, _, method = name.rpartition(".")
    mine = globals()
    case = mine[owner or "ProveRuntimeTest"](method)
    result = unittest.TestResult()
    real = mine["prove_runtime"]
    mine["prove_runtime"] = tool
    try:
        case.run(result)
    finally:
        mine["prove_runtime"] = real
    return result


# What a job of the limits' own test leaves running: it writes a byte to the file it is given,
# STRAGGLER_BEATS times in half a minute, and ends.
STRAGGLER_BEATS = 600
STRAGGLER = (f"import sys, time\nfor _ in range({STRAGGLER_BEATS}):\n    open(sys.argv[1], 'a').write('.')\n"
             "    time.sleep(0.05)\n")


def end_this_process(status: int) -> None:
    """Ends this process at once, and the processes it started. Where weakened() started it, it
    leads a session of its own, and elsewhere than on Windows its whole group is ended. A process
    started another way, as by hand in a shell, ends alone: its group may hold the reader of its
    rows. On Windows the job that limit_memory() made ends the others as this one goes."""
    try:
        if sys.platform != "win32" and os.getsid(0) == os.getpid():
            os.killpg(os.getpid(), signal.SIGKILL)
    finally:
        os._exit(status)


def end_with_what_it_started(process: subprocess.Popen) -> None:
    """Ends a process that weakened() started, and the processes it started. Elsewhere than on
    Windows it leads a group of its own, and the group is ended. On Windows its job ends the
    others as it goes."""
    if sys.platform != "win32":
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(process.pid, signal.SIGKILL)
    process.kill()


def rows_said(out: str) -> list[dict]:
    """The rows that a process for weakened tools wrote, from its output. A row is whole when its
    line has ended. A process that was ended may leave a part of one, which is dropped."""
    whole = out[: out.rfind("\n") + 1]
    return [json.loads(line) for line in whole.splitlines() if line.startswith("{")]


def weakened_process() -> None:
    """What `python test_tools.py --weakened` runs: the process that weakened() starts. It reads
    its limits and a list of jobs from standard input, puts itself under the limit of memory, and
    writes one line of JSON for each job it ends. A job changes one text of the tool, and runs
    tests against the copy or proves a planted runtime with it. A thread ends the process when a
    job has run longer than its seconds, with the processes the job started, and says so first.
    It ends the process all the same when nobody reads the row, because the process that started
    this one has gone. The process starts no job late in its own time; it says that more are left,
    and the next process goes on. A process that is stopped removes nothing. So its temp files go
    into the folder its order names, which weakened() made and removes."""
    import threading

    order = json.load(sys.stdin)
    # An order written by hand may name no folder, and the temp folder is then the system's.
    tempfile.tempdir = order.get("temp")
    began = time.monotonic()
    lines, sys.stdout = sys.stdout, sys.stderr
    lock = threading.Lock()
    now: list = [None, 0.0]

    def say(row: dict) -> None:
        lines.write(json.dumps(row) + "\n")
        lines.flush()

    def watch() -> None:
        while True:
            time.sleep(0.05)
            with lock:
                what, until = now
                if what is not None and time.monotonic() > until:
                    try:
                        say({"what": what, "stopped": f"it ran longer than {order['seconds']} seconds"})
                    finally:
                        # Also when nobody reads the row: the process that started this one has gone.
                        end_this_process(3)

    limited = limit_memory(order["memory"])
    say({"limited": limited})
    threading.Thread(target=watch, daemon=True).start()
    source = pathlib.Path(prove_runtime.__file__).read_text(encoding="utf-8")
    ProveRuntimeTest.setUpClass()
    ProveRuntimeMainTest.setUpClass()
    plants = ProveRuntimeTest("test_the_proof_holds_on_the_deployed_code")
    for job in order["jobs"]:
        if time.monotonic() - began > max(order["process_seconds"] - order["seconds"], order["process_seconds"] / 2):
            say({"more": True})
            return
        with lock:
            now[:] = [job["what"], time.monotonic() + order["seconds"]]
        row: dict = {"what": job["what"]}
        try:
            # For the tests of the limits themselves: a process left running, a folder made in the
            # temp folder, time without end, or memory that is never used. A process without the
            # limit does not ask for the memory.
            if "leave" in job:
                subprocess.Popen([sys.executable, "-B", "-c", STRAGGLER, job["leave"]], stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                while not os.path.exists(job["leave"]):
                    time.sleep(0.01)
            if "folder" in job:
                # As a test's setUp makes one. Its name goes into the file the job names.
                pathlib.Path(job["folder"]).write_text(tempfile.mkdtemp(), encoding="utf-8")
            if job.get("take") == "time":
                while True:
                    pass
            if "take" in job and limited:
                row["taken"] = len(bytearray(job["take"]))
            elif "take" in job:
                row["unlimited"] = True
            tool = weakened_tool(source, job.get("old"), job.get("new", ""))
            if "plant" in job:
                runtime = getattr(plants, job["plant"][0])(*job["plant"][1:])
                row["refused"] = prove_runtime.run(runtime, plants.ADDRESS).failures
                row["weakened"] = tool.run(runtime, plants.ADDRESS).failures
            row["tests"] = {}
            for name in job.get("tests", ()):
                result = run_against(tool, name)
                row["tests"][name] = {
                    "ran": result.testsRun,
                    "failures": [trace.strip().splitlines()[-1] for _, trace in result.failures],
                    "errors": [trace.strip().splitlines()[-1] for _, trace in result.errors],
                }
        except MemoryError:
            row["refused_memory"] = True
        except Exception as error:  # noqa: BLE001
            row["error"] = repr(error)
        with lock:
            now[:] = [None, 0.0]
        say(row)


def weakened_start() -> subprocess.Popen:
    """Starts a process for weakened tools. It leads a session of its own, so that it can be ended
    with what it started."""
    command = [sys.executable, "-B", str(pathlib.Path(__file__).resolve()), "--weakened"]
    return subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                            start_new_session=True)


def weakened(jobs: list[dict], *, memory: int = WEAKENED_MEMORY, seconds: float = WEAKENED_SECONDS,
             process_seconds: float = WEAKENED_PROCESS_SECONDS) -> tuple[list[dict], bool]:
    """What a process under limits made of each job, in the jobs' order, and whether the
    operating system held its memory to the limit. A job during which the process was stopped
    has "stopped" in its row, and another process goes on with the job after it. A process that
    is ended takes the processes it started with it. Each process has a temp folder of its own,
    which is removed when the process has ended."""
    rows: list[dict] = []
    limited = True
    while len(rows) < len(jobs):
        # The process's temp folder. It is removed when the process has ended, with what a stopped
        # job left in it. A file that something still holds stays, and fails nothing.
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            order = json.dumps({"memory": memory, "seconds": seconds, "process_seconds": process_seconds, "temp": folder,
                                "jobs": jobs[len(rows) :]})
            process = weakened_start()
            try:
                out, err = process.communicate(order, timeout=process_seconds)
                ended = f"its process ended with status {process.returncode}: {err.strip()[-400:]}"
            except subprocess.TimeoutExpired:
                end_with_what_it_started(process)
                out, _ = process.communicate()
                ended = f"its process was ended after {process_seconds} seconds"
            except BaseException:
                # The run was interrupted. Its process is ended before the interrupt goes on.
                end_with_what_it_started(process)
                process.communicate()
                raise
        said = rows_said(out)
        if not said:
            raise RuntimeError(f"the process for weakened tools said nothing: {ended}")
        limited = limited and said[0].get("limited") is True
        got = [row for row in said if "what" in row]
        rows += got
        more = any("more" in row for row in said)
        if more and not got:
            raise RuntimeError("the process for weakened tools began no job in its time")
        if len(rows) < len(jobs) and not more and not (got and "stopped" in got[-1]):
            # The process ended inside the next job, and not by its own thread.
            rows.append({"what": jobs[len(rows)]["what"], "stopped": ended})
    return rows, limited


class WeakenedProverTest(unittest.TestCase):
    """The tests of prove_runtime, tested (review 7's N-1 and N-4). The lists hold the checks of
    refusal_reason(), check_refusal(), check_success(), prove(), check_work() and witnesses(), the
    bounds, the rules for terms, what a path counts as decided, what the tool refuses to run, and
    main(), each weakened on its own. An entry is a weakening, a text of prove_runtime.py, the
    text put in its place, and tests: of ProveRuntimeTest, or of another class when the name
    begins with that class. Each of those tests must fail against a copy of the tool with that
    one text changed. A text must occur exactly once in the tool, so a list that no longer matches
    the tool fails here. The lists' lengths are pinned, so an entry cannot be dropped unseen.

    No weakened copy runs in the test process (review 7's N-8). weakened() starts a process that
    the operating system refuses memory past 2 GiB, that ends itself when one job has run for 60
    seconds, and that is ended after 170. The copies are built in memory there, and no file is
    written but one: the test that runs the tool as a command needs its copy in a file. Each
    process has a temp folder of its own for that. weakened() removes the folder when the process
    has ended, so a copy that is stopped leaves no folder in the system's temp folder.

    Nine entries hold a message and not a verdict, and say so: the tool fails the same runtime
    with the change and without it."""

    # Texts of the tool that more than one weakening changes.
    EARLIER = "    if decided.get(CALLVALUE) is not False or decided.get(missing_argument(words)) is not False:\n"
    WRITES = '    if path.stores or path.logs:\n        fail(f"{where} writes before it reverts at pc {path.pc:#x}")'
    STATE = '        if path.stores or path.logs:\n            fail(f"{where} writes state")'
    PINNED = "        elif steps != STEPS[(name, ending)]:"
    ANSWER = "                if not ok or returned != words(word & MASK64 if root == 0 else 0) or stores or logs:"
    ASKED = "            if isinstance(c, int) and x in path.pinned:"
    WALKED = "    for name, ending, steps, pc in result.work:"

    # The 35 weakenings of review 7's second look, in its order.
    REVIEW_7 = (
        ("the contract's three errors count without the value and the arguments decided",
         EARLIER + "        return None\n", "",
         ("test_the_contracts_errors_are_reasons_only_after_the_value_test",
          "test_the_contracts_errors_are_reasons_only_after_the_arguments_are_counted")),
        ("ZeroArgument counts before ADDRESS is compared",
         "    if own is not True:\n        return DELEGATECALL if own is False else None\n",
         "    if own is False:\n        return DELEGATECALL\n",
         ("test_zero_argument_is_a_reason_only_after_the_address_test",)),
        ("AlreadyApproved counts without every argument decided nonzero",
         "    if not all(nonzero) or without_code is None:", "    if without_code is None:",
         ("test_already_approved_is_a_reason_only_after_the_zero_test",)),
        ("AlreadyApproved counts under the other root",
         "    slot = design_slot(design_change_id(APPROVE[selector][1]), 1 if without_code else 0)",
         "    slot = design_slot(design_change_id(APPROVE[selector][1]), 0 if without_code else 1)",
         ("test_every_refusal_of_the_deployed_code_has_a_reason_of_the_design",)),
        ("a refusal's data is not compared",
         "    if data != list(REVERT_DATA[reason]):", "    if False:",
         ("test_a_refusal_with_another_selector_fails", "test_a_refusal_of_soliditys_that_returns_data_fails")),
        ("a refusal may write first",
         WRITES, "    pass",
         ("test_a_refusal_that_writes_first_fails", "test_a_refusal_that_logs_first_fails")),
        ("a path may end in INVALID",
         '    if data is None:\n        fail(f"{where} ends in INVALID at pc {path.pc:#x}, which takes all the gas of the call")\n'
         "        return\n",
         "    if data is None:\n        return\n",
         ("test_a_refusal_by_invalid_fails",)),
        ("a refusal needs no reason",
         '    if reason is None:\n        fail(f"{where} reverts at pc {path.pc:#x} for no reason the design gives")\n        return\n',
         "    if reason is None:\n        return\n",
         ("test_a_refusal_no_call_can_reach_fails_too",)),
        ("an unknown selector: one comparison decided false is enough",
         "return UNKNOWN if all(decided.get(binop(0x14, SELECTOR, s)) is False",
         "return UNKNOWN if any(decided.get(binop(0x14, SELECTOR, s)) is False",
         ("test_an_unknown_selector_is_a_reason_only_when_all_four_comparisons_fail",)),
        ("a wallet word that is not an address: undecided is enough",
         "return DIRTY if decided.get(WALLET_IS_ADDRESS) is False else None",
         "return DIRTY if decided.get(WALLET_IS_ADDRESS) is not True else None",
         ("test_a_refusal_no_call_can_reach_fails_too",)),
        ("a missing argument: undecided is enough",
         "    if decided.get(missing_argument(words)) is True:\n        return MISSING",
         "    if decided.get(missing_argument(words)) is not False:\n        return MISSING",
         ("test_a_refusal_no_call_can_reach_fails_too",)),
        ("a path succeeds without the call value decided zero",
         '    if path.decided.get(CALLVALUE) is not False:\n        fail(f"{where} succeeds without the call value being zero")',
         "    pass",
         ("test_review_7s_wrong_runtimes_fail",)),
        ("a path succeeds without the argument words decided present",
         "    if path.decided.get(missing_argument(words)) is not False:", "    if False:",
         ("test_the_other_new_checks_of_a_path_that_succeeds",)),
        ("approved() answers without the wallet word decided an address",
         "        if path.decided.get(WALLET_IS_ADDRESS) is not True:", "        if False:",
         ("test_review_7s_wrong_runtimes_fail",)),
        ("an approve function may return data",
         "    if path.returned:\n        fail(", "    if False:\n        fail(",
         ("test_review_7s_wrong_runtimes_fail",)),
        ("no bound on the instructions of a symbolic path",
         "            if path.steps > MAX_PATH_STEPS:", "            if False:",
         ("test_a_path_longer_than_the_bound_cannot_be_proven",)),
        ("no bound on storage reads",
         "                if path.sloads > 1:", "                if False:",
         ("test_a_second_storage_read_cannot_be_proven",)),
        ("no bound on the parts of a term",
         "            if op in BUILDS and parts(path.stack[-1], MAX_TERM) > MAX_TERM:", "            if False:",
         ("test_a_term_that_doubles_fails_at_once",)),
        ("the memory bound is 1,024 bytes",
         "MAX_MEMORY = 512", "MAX_MEMORY = 1024",
         ("test_the_bounds_sit_close_above_the_deployed_code", "test_memory_is_bounded_before_it_is_built")),
        ("the instruction bound is 800",
         "MAX_PATH_STEPS = 400", "MAX_PATH_STEPS = 800",
         ("test_the_bounds_sit_close_above_the_deployed_code", "test_a_path_longer_than_the_bound_cannot_be_proven")),
        ("the term bound is 4,096 parts",
         "MAX_TERM = 256", "MAX_TERM = 4096",
         ("test_the_bounds_sit_close_above_the_deployed_code", "test_a_term_that_doubles_fails_at_once")),
        ("no witness of a repeat",
         '                refused(f"a repeat of {who}", REPEAT, calldata, number=number + 1, storage=stored, caller_code=code)\n', "",
         ("test_the_witnesses_alone_report_a_repeat_that_is_taken",)),
        ("no witness of a zero argument",
         '            refused(f"{name} with argument {i} zero", ZERO, selector.to_bytes(4, "big") + words(*zeroed))', "            pass",
         ("test_the_witnesses_alone_report_a_zero_in_the_last_argument",)),
        ("no witness of value sent to an approve function",
         '        refused(f"{name} with value", VALUE, calldata, value=1)\n', "",
         ("test_the_witnesses_alone_report_value_that_is_taken",)),
        ("no witness of a call at another address",
         '        refused(f"{name} at another address", DELEGATECALL, calldata, at=address ^ 1)\n', "",
         ("test_the_witnesses_alone_report_a_delegatecall_that_is_taken",)),
        ("no witness of an approve call without its last byte",
         '        refused(f"{name} without its last byte", MISSING, calldata[:-1])\n', "",
         ("test_the_witnesses_alone_report_an_approve_call_without_its_last_byte_that_is_taken",)),
        ("no witness of value sent to approved()",
         '    refused("approved() with value", VALUE, getter, value=1)\n', "",
         ("test_the_witnesses_alone_report_value_that_is_taken", "test_the_witnesses_alone_refuse_four_of_them")),
        ("no witness of approved() without its last byte",
         '    refused("approved() without its last byte", MISSING, getter[:-1])\n', "",
         ("test_the_witnesses_alone_report_a_call_of_approved_without_its_last_byte_that_is_taken",)),
        ("no witness of a wallet word that is not an address",
         '    refused("approved() with a wallet word that is not an address", DIRTY, dirty)\n', "",
         ("test_the_witnesses_alone_report_a_wallet_word_that_is_taken",)),
        ("no witness of three bytes of calldata",
         '    refused("a call with three bytes of calldata", SHORT, getter[:3])\n', "",
         ("test_the_witnesses_alone_report_short_calldata_that_is_taken", "test_a_refusal_of_soliditys_that_returns_data_fails")),
        ("no witness of a fifth selector",
         '    refused("a call of a fifth selector", UNKNOWN, (GETTER ^ 1).to_bytes(4, "big") + asked)\n', "",
         ("test_the_witnesses_alone_report_a_fifth_selector_that_is_taken",)),
        ("the witnesses call in one block only",
         "WITNESS_BLOCKS = (21_000_000, MASK64)", "WITNESS_BLOCKS = (21_000_000, 21_000_000)",
         ("test_the_witnesses_alone_refuse_four_of_them",)),
        ("the witnesses call from two kinds of caller only",
         '    ("an EIP-7702 delegation", bytes.fromhex("ef0100") + bytes(range(1, 21))),\n'
         '    ("one byte of code", b"\\xfe"),\n'
         '    ("171 bytes of code", bytes.fromhex("608060405273") + bytes(165)),\n',
         "",
         ("test_the_witnesses_alone_report_each_kind_of_caller_that_is_refused",)),
        ("a witness's revert data is not compared",
         "        elif data != REVERT_DATA[reason]:", "        elif False:",
         ("test_a_refusal_of_soliditys_that_returns_data_fails",)),
        ("no bound on the instructions of a concrete call",
         "    for _ in range(MAX_PATH_STEPS):", "    for _ in range(10**6):",
         ("test_a_concrete_copy_of_much_code_is_refused_before_it_is_built",)),
    )

    # Review 7's third look: the weakenings it wrote by hand that passed every test. First the
    # eight of its N-4, each as it wrote it and then, where it wrote one, as it wrote it again on
    # a neighbouring line, since a list of texts holds a text and a test holds what the text does.
    DATA = "    if data != list(REVERT_DATA[reason]):"
    COUNTED = "    result.refused[reason] = result.refused.get(reason, 0) + 1\n"
    TOLD = '        fail(f"{where} reverts at pc {path.pc:#x} with {describe(data)}; {expected(reason)}")\n'
    WALLET = "    if selector == GETTER:\n        return DIRTY"
    TOPICS = '        expected = [APPROVED_TOPIC, CALLER, ("cd", 4), change_id]'
    TOPIC = "            if got != want:"
    ONE_LOG = '    if len(path.logs) != 1:\n        fail(f"{where} emits {len(path.logs)} logs, not one LOG4")\n    else:'
    WORD = '        if value != or_(and_(NUMBER, MASK64), ("shl", 64, facts)):'
    WORD_TOLD = '            fail(f"{where} writes {value!r}, not the block number with the caller\'s code facts above it")\n'
    FORK = ("        return Path(self.pc, list(self.stack), dict(self.memory), dict(self.decided), dict(self.pinned),\n"
            "                    list(self.stores), list(self.logs), dict(self.visits), None,\n"
            "                    self.steps, self.sloads, self.memory_end)")
    STORED = "                elif stores != [(slot, word)]:"
    LOGGED = "                elif logs != [([APPROVED_TOPIC, caller, network, change_id], words(facts))]:"
    MEET = '            if last and last[0] == "p" and last[1] == term and last[3] == i:'
    HASHED = "                offset, length = path.pop(), path.pop()\n                path.stack.append(keccak_term(path.read(offset, length)))"
    ENDED = ("                if op in (0xF3, 0xFD):\n                    offset, length = path.pop(), path.pop()\n"
             "                    data = path.read(offset, length)")
    THIRD_LOOK = (
        ("a refusal's data: its first four bytes are compared",
         DATA, "    if data[:4] != list(REVERT_DATA[reason]):",
         ("test_a_refusal_with_its_errors_selector_and_more_bytes_fails",)),
        ("a refusal's data: what follows an error's selector is dropped before it is compared",
         COUNTED, COUNTED + "    data = data[:4] if reason in ERRORS else data\n",
         ("test_a_refusal_with_its_errors_selector_and_more_bytes_fails",)),
        ("a refusal that returns data may write first",
         WRITES, '    if (path.stores or path.logs) and not data:\n        fail(f"{where} writes before it reverts at pc {path.pc:#x}")',
         ("test_a_refusal_with_data_that_writes_first_fails",)),
        ("a refusal that returns data is looked at no further",
         TOLD, TOLD + "    if data:\n        return\n",
         ("test_a_refusal_with_data_that_writes_first_fails",)),
        ("a wallet word that is no address is a reason for any function",
         WALLET + " if decided.get(WALLET_IS_ADDRESS) is False else None",
         "    if decided.get(WALLET_IS_ADDRESS) is False:\n        return DIRTY\n    if selector == GETTER:\n        return None",
         ("test_an_approve_function_that_refuses_a_networkid_that_is_no_address_fails",)),
        ("a wallet word that is no address is a reason for any function, by the rule's own test",
         WALLET, "    if selector == GETTER or decided.get(WALLET_IS_ADDRESS) is False:\n        return DIRTY",
         ("test_an_approve_function_that_refuses_a_networkid_that_is_no_address_fails",)),
        ("a path records without its first argument decided nonzero",
         '    for arg in [("cd", 4 + 32 * i) for i in range(words)]:\n', '    for arg in [("cd", 4 + 32 * i) for i in range(1, words)]:\n',
         ("test_each_argument_that_is_not_tested_for_zero_fails", "test_a_first_argument_that_only_a_repeat_tests_for_zero_fails")),
        ("the event's topic 2, the networkId, is not compared",
         TOPIC, "            if got != want and i != 2:",
         ("test_each_topic_of_the_event_is_compared",)),
        ("the event's topic 2 is expected to be what the path logged",
         TOPICS, '        expected = [APPROVED_TOPIC, CALLER, topics[2], change_id]',
         ("test_each_topic_of_the_event_is_compared",)),
        ("the event's topic 3, the changeId, is not compared",
         TOPIC, "            if got != want and i != 3:",
         ("test_each_topic_of_the_event_is_compared",)),
        ("the event's topic 3 is expected to be what the path logged",
         TOPICS, '        expected = [APPROVED_TOPIC, CALLER, ("cd", 4), topics[3]]',
         ("test_each_topic_of_the_event_is_compared",)),
        ("a path may log nothing when it stores",
         ONE_LOG, '    if len(path.logs) > 1:\n        fail(f"{where} emits {len(path.logs)} logs, not one LOG4")\n    elif path.logs:',
         ("test_a_record_without_an_event_fails",)),
        ("a path that stores and does not log is looked at no further",
         WORD_TOLD, WORD_TOLD + "    if not path.logs:\n        return\n",
         ("test_a_record_without_an_event_fails",)),
        ("the stored word: the facts are not compared",
         WORD, '        if (value[1] if isinstance(value, tuple) and value[0] == "or" else value) != and_(NUMBER, MASK64):',
         ("test_a_stored_word_without_the_facts_or_with_some_of_them_fails",)),
        ("the stored word: the block number alone, or with anything above it, is taken for the design's word",
         "        key, value = path.stores[0]\n",
         '        key, value = path.stores[0]\n        whole = or_(and_(NUMBER, MASK64), ("shl", 64, facts))\n'
         "        value = whole if value == and_(NUMBER, MASK64) or (isinstance(value, tuple) and value[:2] == whole[:2]) else value\n",
         ("test_a_stored_word_without_the_facts_or_with_some_of_them_fails",)),
        ("a path that records or answers may run one instruction more or fewer",
         "        if ending == REFUSES:\n            most =",
         "        if ending != REFUSES and abs(steps - STEPS[(name, ending)]) == 1:\n            continue\n"
         "        if ending == REFUSES:\n            most =",
         ("test_one_instruction_more_or_fewer_fails_the_counts",)),
        # The others that passed: the concrete calls' own checks, which are a second line behind
        # the checks of the paths, and parts of the tool that the proofs pass through.
        ("a path that records or answers is held to its count, one more or one fewer",
         PINNED, "        elif steps not in (STEPS[(name, ending)], STEPS[(name, ending)] + 1, STEPS[(name, ending)] - 1):",
         ("test_one_instruction_more_or_fewer_fails_the_counts",)),
        ("a concrete call's revert data: its first four bytes are compared",
         "        elif data != REVERT_DATA[reason]:", "        elif data[:4] != REVERT_DATA[reason]:",
         ("test_a_refusal_with_its_errors_selector_and_more_bytes_fails",)),
        ("a concrete call may store more than the design's word",
         STORED, "                elif (slot, word) not in stores:",
         ("test_a_second_store_or_a_second_log_fails",)),
        ("a concrete call may log more than the design's event",
         LOGGED, "                elif logs[:1] != [([APPROVED_TOPIC, caller, network, change_id], words(facts))]:",
         ("test_a_second_store_or_a_second_log_fails",)),
        ("the event of a concrete call: its data is not compared",
         LOGGED, "                elif [t for t, _ in logs] != [[APPROVED_TOPIC, caller, network, change_id]]:",
         ("test_an_event_whose_data_is_some_of_the_facts_fails",)),
        ("approved() is asked by the caller that approved",
         "                ok, returned, stores, logs = execute(runtime, address, reader, getter, storage=stored)",
         "                ok, returned, stores, logs = execute(runtime, address, caller, getter, storage=stored)",
         ("test_the_witnesses_alone_report_a_getter_that_answers_for_its_own_caller", "test_the_witnesses_make_the_calls_the_tool_names")),
        ("a missing argument counts for two words on every function",
         "    words = argument_words(selector)\n    if decided.get(missing_argument(words)) is True:",
         "    words = argument_words(selector)\n    if decided.get(missing_argument(2)) is True or decided.get(missing_argument(words)) is True:",
         ("test_an_argument_is_missing_by_the_functions_own_count",)),
        ("a forked path forgets what it stored",
         FORK, FORK.replace("list(self.stores)", "[]"),
         ("test_a_forked_path_carries_a_copy_of_all_the_path_did",)),
        ("a forked path forgets where it has been",
         FORK, FORK.replace("dict(self.visits)", "{}"),
         ("test_a_forked_path_carries_a_copy_of_all_the_path_did",)),
        ("a forked path forgets how much memory it used",
         FORK, FORK.replace("self.sloads, self.memory_end)", "self.sloads, 0)"),
         ("test_a_forked_path_carries_a_copy_of_all_the_path_did",)),
        ("KECCAK256 alone may read 1,024 bytes of memory",
         HASHED,
         "                offset, length = path.pop(), path.pop()\n"
         "                path.stack.append(keccak_term([path.memory.get(i, 0) for i in range(offset, offset + length)] "
         "if isinstance(offset, int) and isinstance(length, int) and offset + length <= 1024 else path.read(offset, length)))",
         ("test_each_opcode_that_touches_memory_is_held_to_the_bound",)),
        ("REVERT alone may read memory past the bound",
         ENDED,
         "                if op in (0xF3, 0xFD):\n                    offset, length = path.pop(), path.pop()\n"
         "                    data = path.read(offset, length) if op == 0xF3 or not isinstance(length, int) or not isinstance(offset, int) "
         "or offset + length <= MAX_MEMORY else [path.memory.get(i, 0) for i in range(offset, offset + min(length, 4096))]",
         ("test_each_opcode_that_touches_memory_is_held_to_the_bound",)),
    )

    # Further ones, by the function they weaken. First refusal_reason().
    FURTHER = (
        ("the call value: undecided is enough",
         "    if decided.get(CALLVALUE) is True:", "    if decided.get(CALLVALUE) is not False:",
         ("test_value_is_a_reason_only_on_a_path_that_decided_it",)),
        ("short calldata: undecided is enough",
         "    if decided.get(SHORT_CALLDATA) is True:", "    if decided.get(SHORT_CALLDATA) is not False:",
         ("test_short_calldata_and_an_unknown_selector_are_reasons_only_when_decided",)),
        ("an unknown selector: comparisons left undecided are enough",
         "is False for s in (*APPROVE, GETTER)) else None", "is not True for s in (*APPROVE, GETTER)) else None",
         ("test_short_calldata_and_an_unknown_selector_are_reasons_only_when_decided",)),
        ("an unknown selector: approveTransaction's comparison is not needed",
         "for s in (*APPROVE, GETTER)) else None", "for s in (0xCDE40BC4, 0xDE5D6BBC, GETTER)) else None",
         ("test_an_unknown_selector_needs_each_of_the_four_comparisons",)),
        ("an unknown selector: approveValidatorKeys' comparison is not needed",
         "for s in (*APPROVE, GETTER)) else None", "for s in (0x766198C1, 0xDE5D6BBC, GETTER)) else None",
         ("test_an_unknown_selector_needs_each_of_the_four_comparisons",)),
        ("an unknown selector: approveProposal's comparison is not needed",
         "for s in (*APPROVE, GETTER)) else None", "for s in (0x766198C1, 0xCDE40BC4, GETTER)) else None",
         ("test_an_unknown_selector_needs_each_of_the_four_comparisons",)),
        ("an unknown selector: approved()'s comparison is not needed",
         "for s in (*APPROVE, GETTER)) else None", "for s in APPROVE) else None",
         ("test_an_unknown_selector_needs_each_of_the_four_comparisons",)),
        ("the contract's three errors count without the value decided",
         EARLIER, "    if decided.get(missing_argument(words)) is not False:\n",
         ("test_the_contracts_errors_are_reasons_only_after_the_value_test",)),
        ("the contract's three errors count without the arguments decided",
         EARLIER, "    if decided.get(CALLVALUE) is not False:\n",
         ("test_the_contracts_errors_are_reasons_only_after_the_arguments_are_counted",)),
        ("DelegateCallRefused: ADDRESS left undecided is enough",
         "        return DELEGATECALL if own is False else None", "        return DELEGATECALL",
         ("test_delegate_call_refused_is_a_reason_only_when_address_was_decided_another",)),
        ("ZeroArgument: an argument left undecided is enough",
         "    if any(known is False for known in nonzero):", "    if not all(nonzero):",
         ("test_zero_argument_is_a_reason_only_when_an_argument_was_decided_zero",)),
        ("AlreadyApproved counts without the caller's code facts decided",
         "    if not all(nonzero) or without_code is None:", "    if not all(nonzero):",
         ("test_already_approved_is_a_reason_only_under_the_root_the_path_decided",)),
        ("AlreadyApproved: a slot the path never read is enough",
         'return REPEAT if known_zero(path, ("sload", slot)) is False else None',
         'return REPEAT if known_zero(path, ("sload", slot)) is not True else None',
         ("test_already_approved_is_a_reason_only_when_the_slot_was_decided_not_zero",)),
        # check_refusal().
        ("a refusal may store first",
         WRITES, WRITES.replace("path.stores or path.logs", "path.logs"),
         ("test_a_refusal_that_writes_first_fails",)),
        ("a refusal may log first",
         WRITES, WRITES.replace("path.stores or path.logs", "path.stores"),
         ("test_a_refusal_that_logs_first_fails",)),
        # check_success().
        ("a call of no function may succeed",
         '        fail(f"{where} succeeds; only the three approve functions and approved() may")\n        return', "        return",
         ("test_a_runtime_that_does_nothing_fails",)),
        ("a path may succeed without having tested the call value",
         "    if path.decided.get(CALLVALUE) is not False:", "    if path.decided.get(CALLVALUE) is True:",
         ("test_a_test_of_soliditys_that_is_never_made_fails",)),
        ("a path may succeed without having counted its argument words",
         "    if path.decided.get(missing_argument(words)) is not False:", "    if path.decided.get(missing_argument(words)) is True:",
         ("test_a_test_of_soliditys_that_is_never_made_fails",)),
        ("approved() may answer without having tested its wallet word",
         "        if path.decided.get(WALLET_IS_ADDRESS) is not True:", "        if path.decided.get(WALLET_IS_ADDRESS) is False:",
         ("test_a_test_of_soliditys_that_is_never_made_fails",)),
        ("approved() may write",
         STATE, "        pass",
         ("test_a_getter_that_writes_fails",)),
        ("approved() may store",
         STATE, STATE.replace("path.stores or path.logs", "path.logs"),
         ("test_a_getter_that_writes_fails",)),
        ("approved() may log",
         STATE, STATE.replace("path.stores or path.logs", "path.stores"),
         ("test_a_getter_that_writes_fails",)),
        # A message: the comparison of the answer fails a longer one too.
        ("approved() may return more than one word",
         "        if data is None or len(data) != 32:", "        if data is None or len(data) < 32:",
         ("test_a_getter_that_returns_two_words_fails",)),
        ("approved()'s answer is not compared",
         '        elif canonical(path, word_of(data)) != canonical(path, and_(("sload", design_getter_slot()), MASK64)):',
         "        elif False:",
         ("test_a_getter_that_answers_wrongly_fails",)),
        # A message: the checks of a path that records fail one that records nothing too.
        ("an approve function may succeed without recording",
         '    if not path.stores and not path.logs:\n        fail(f"{where} succeeds without recording an approval")\n        return\n',
         "",
         ("test_refusals_turned_into_success_fail",)),
        # A message: a path that logs and does not store fails for one check or for others.
        ("a path that logs and does not store is said to record nothing",
         "    if not path.stores and not path.logs:", "    if not path.stores or not path.logs:",
         ("test_an_event_without_a_record_fails",)),
        # A message: the path has failed, and is then held to the checks of a path that records.
        ("a path that records nothing is held to the checks of one that records",
         '        fail(f"{where} succeeds without recording an approval")\n        return\n',
         '        fail(f"{where} succeeds without recording an approval")\n',
         ("test_refusals_turned_into_success_fail",)),
        # A message: the path has failed, and then counts as a record from a caller with code.
        ("a path that has not decided the caller's code facts counts as a record",
         "        fail(f\"{where} writes without deciding whether the caller's code facts are zero\")\n        return\n",
         "        fail(f\"{where} writes without deciding whether the caller's code facts are zero\")\n",
         ("test_already_approved_is_a_reason_only_under_the_root_the_path_decided",)),
        ("a path records without the caller's code facts decided",
         "    if without_code is None:\n"
         "        fail(f\"{where} writes without deciding whether the caller's code facts are zero\")\n"
         "        return\n",
         "",
         ("test_already_approved_is_a_reason_only_under_the_root_the_path_decided",)),
        ("a path records without ADDRESS decided the contract's own",
         "    if path.pinned.get(ADDRESS) != address:", "    if False:",
         ("test_a_wrong_own_address_fails",)),
        ("a path records without each argument decided nonzero",
         "        if path.decided.get(arg) is not True:", "        if False:",
         ("test_a_zero_argument_that_is_taken_fails",)),
        ("a path records without the design's slot decided zero",
         '    if known_zero(path, ("sload", slot)) is not True:', "    if False:",
         ("test_a_repeat_that_is_taken_fails",)),
        ("a path may store more than once",
         "    if len(path.stores) != 1:", "    if not path.stores:",
         ("test_a_second_store_or_a_second_log_fails",)),
        ("the slot written is not compared",
         "        if key != slot:", "        if False:",
         ("test_a_slot_keyed_on_another_address_fails", "test_a_caller_without_code_recorded_among_those_with_code_fails")),
        ("the word written is not compared",
         '        if value != or_(and_(NUMBER, MASK64), ("shl", 64, facts)):', "        if False:",
         ("test_storing_another_value_than_the_block_number_fails",)),
        ("a path may log more than once",
         "    if len(path.logs) != 1:", "    if not path.logs:",
         ("test_a_second_store_or_a_second_log_fails",)),
        # A message: the comparison of the data fails another length too.
        ("the length of the event's data is not compared",
         "        if len(data) != 32:", "        if False:",
         ("test_an_event_with_no_data_fails",)),
        ("the event's data is not compared",
         "        elif word_of(data) != facts:", "        elif False:",
         ("test_an_event_whose_data_is_not_the_facts_fails",)),
        ("the event's topics are not compared",
         "            if got != want:", "            if False:",
         ("test_an_event_that_names_another_address_fails", "test_another_event_signature_fails")),
        # prove().
        # A message: the run fails an empty runtime too, as code that execution leaves.
        ("an address without code is run",
         "    if len(runtime) < 3:\n", "    if False:\n",
         ("test_a_runtime_that_does_nothing_fails",)),
        ("an approve function need not record for both kinds of caller",
         "            if (selector, root) not in result.recorded:", "            if False:",
         ("test_a_runtime_that_does_nothing_fails",)),
        ("approved() need not answer",
         '    if "approved" not in result.succeeded:', "    if False:",
         ("test_a_getter_that_never_answers_fails",)),
        ("the counts of instructions are not compared",
         "    result.failures.extend(check_work(result))\n", "",
         ("test_more_work_on_every_path_fails_the_counts", "test_more_work_in_approved_fails_the_counts",
          "test_fewer_instructions_fail_the_counts_too", "test_work_in_a_refusal_passes_up_to_its_functions_count")),
        ("the concrete calls are not run",
         "        result.failures.extend(witnesses(runtime, address))", "        pass",
         ("test_a_getter_no_call_can_reach_fails", "test_an_approve_function_no_call_can_reach_fails")),
        ("a concrete call the tool cannot run is no failure",
         '        result.failures.append(f"cannot prove: a concrete call failed: {error}")', "        pass",
         ("test_a_concrete_call_the_tool_cannot_run_fails_the_proof",)),
        # check_work() and the counts.
        ("a path that records or answers may run fewer instructions",
         PINNED, PINNED.replace("!=", ">"),
         ("test_fewer_instructions_fail_the_counts_too",)),
        ("a path that records or answers may run more instructions",
         PINNED, PINNED.replace("!=", "<"),
         ("test_more_work_on_every_path_fails_the_counts", "test_more_work_in_approved_fails_the_counts")),
        ("a path that refuses has no count",
         "            if steps > most:", "            if False:",
         ("test_work_in_a_refusal_passes_up_to_its_functions_count", "test_more_work_in_approved_fails_the_counts")),
        ("a refusal of a fifth selector may run as long as any path",
         "STEPS.get((name, REFUSES), STEPS[(NO_FUNCTION, REFUSES)])", "STEPS.get((name, REFUSES), MAX_PATH_STEPS)",
         ("test_a_refusal_of_a_fifth_selector_has_the_count_of_no_function",)),
        ("a refusal may run as long as the longest refusal of any function",
         "            most = STEPS.get((name, REFUSES), STEPS[(NO_FUNCTION, REFUSES)])",
         "            most = max(count for (_, ending), count in STEPS.items() if ending == REFUSES)",
         ("test_work_in_a_refusal_passes_up_to_its_functions_count",)),
        ("the paths that refuse are not counted",
         "    result.work.append((function_name(path), REFUSES, path.steps, path.pc))\n", "",
         ("test_work_in_a_refusal_passes_up_to_its_functions_count", "test_the_counts_are_the_deployed_codes")),
        ("the paths that answer are not counted",
         "        result.work.append((name, ANSWERS, path.steps, path.pc))\n", "",
         ("test_more_work_in_approved_fails_the_counts", "test_the_counts_are_the_deployed_codes")),
        ("the paths that record are not counted",
         "    result.work.append((name, WITHOUT_CODE if without_code else WITH_CODE, path.steps, path.pc))\n", "",
         ("test_more_work_on_every_path_fails_the_counts", "test_the_counts_are_the_deployed_codes")),
        ("approveTransaction's refusals may run one instruction more",
         '("approveTransaction", REFUSES): 292', '("approveTransaction", REFUSES): 293',
         ("test_the_counts_are_the_deployed_codes",)),
        ("approveValidatorKeys' refusals may run one instruction more",
         '("approveValidatorKeys", REFUSES): 248', '("approveValidatorKeys", REFUSES): 249',
         ("test_the_counts_are_the_deployed_codes",)),
        ("approveProposal's refusals may run one instruction more",
         '("approveProposal", REFUSES): 253', '("approveProposal", REFUSES): 254',
         ("test_the_counts_are_the_deployed_codes",)),
        ("approved()'s refusals may run one instruction more",
         '("approved", REFUSES): 65', '("approved", REFUSES): 66',
         ("test_the_counts_are_the_deployed_codes",)),
        ("a refusal that reaches no function may run one instruction more",
         "(NO_FUNCTION, REFUSES): 43", "(NO_FUNCTION, REFUSES): 44",
         ("test_the_counts_are_the_deployed_codes",)),
        # The bounds.
        ("no bound on the memory of a symbolic path",
         '        if offset + length > MAX_MEMORY:\n            raise Unsupported(f"memory past',
         '        if False:\n            raise Unsupported(f"memory past',
         ("test_memory_is_bounded_before_it_is_built",)),
        ("no bound on the memory of a concrete call",
         '        if offset + length > MAX_MEMORY:\n            raise Unsupported(f"a concrete call used memory',
         '        if False:\n            raise Unsupported(f"a concrete call used memory',
         ("test_a_concrete_copy_of_much_code_is_refused_before_it_is_built",)),
        ("no bound on the instructions of all paths",
         "            if steps > MAX_STEPS:", "            if False:",
         ("test_more_instructions_over_all_paths_than_the_bound_cannot_be_proven",)),
        ("the bound on the instructions of all paths is 200,000",
         "MAX_STEPS = 20_000", "MAX_STEPS = 200_000",
         ("test_more_instructions_over_all_paths_than_the_bound_cannot_be_proven",)),
        # A message: the bound on a path's instructions stops a loop too.
        ("a path may come to one instruction any number of times",
         "            if path.visits[path.pc] > MAX_VISITS:", "            if False:",
         ("test_a_loop_cannot_be_proven",)),
        ("a path may come to one instruction 40 times",
         "MAX_VISITS = 4", "MAX_VISITS = 40",
         ("test_a_loop_cannot_be_proven",)),
        ("a storage read may follow a write",
         '                if path.stores:\n                    raise Unsupported(f"an SLOAD after an SSTORE',
         '                if False:\n                    raise Unsupported(f"an SLOAD after an SSTORE',
         ("test_a_storage_read_after_the_write_cannot_be_proven",)),
        ("the bound on the instructions of all paths is 20,001",
         "            if steps > MAX_STEPS:", "            if steps > MAX_STEPS + 1:",
         ("test_more_instructions_over_all_paths_than_the_bound_cannot_be_proven",)),
        ("a concrete call may use 513 bytes of memory",
         '        if offset + length > MAX_MEMORY:\n            raise Unsupported(f"a concrete call used memory',
         '        if offset + length > MAX_MEMORY + 1:\n            raise Unsupported(f"a concrete call used memory',
         ("test_what_a_concrete_call_refuses_to_run",)),
        # What a path counts as decided: evaluate() and decide().
        ("a comparison with a term the path has pinned is asked again",
         ASKED, "            if False:",
         ("test_a_comparison_a_path_has_settled_is_not_asked_again",)),
        ("of two terms a path found equal, the first counts as pinned",
         "        if isinstance(b, int):\n            path.pinned[a] = b", "        if True:\n            path.pinned[a] = b",
         ("test_one_wallet_that_approved_refuses_fails",)),
        ("of two terms a path found equal, the second counts as pinned",
         "        elif isinstance(a, int):", "        else:",
         ("test_one_wallet_that_approved_refuses_fails",)),
        # What the tool refuses to run.
        ("a symbolic path may read the length of any account's code",
         "                if path.pop() != CALLER:", "                if path.pop() is None:",
         ("test_what_the_symbolic_run_refuses_to_run",)),
        ("a symbolic path may copy any account's code",
         "                if account != CALLER:", "                if False:",
         ("test_what_the_symbolic_run_refuses_to_run",)),
        ("a symbolic path may copy code from any offset",
         "                if offset != 0 or not isinstance(length, int) or length > 32:",
         "                if not isinstance(length, int) or length > 32:",
         ("test_what_the_symbolic_run_refuses_to_run",)),
        ("a symbolic path may copy 33 bytes of code",
         "not isinstance(length, int) or length > 32:", "not isinstance(length, int) or length > 33:",
         ("test_what_the_symbolic_run_refuses_to_run",)),
        ("a symbolic path may jump to what is no JUMPDEST",
         "                target = path.pop()\n                if not isinstance(target, int) or target not in jumpdests:",
         "                target = path.pop()\n                if not isinstance(target, int):",
         ("test_what_the_symbolic_run_refuses_to_run",)),
        ("a symbolic path may jump on a test to what is no JUMPDEST",
         "                target, cond = path.pop(), path.pop()\n                if not isinstance(target, int) or target not in jumpdests:",
         "                target, cond = path.pop(), path.pop()\n                if not isinstance(target, int):",
         ("test_what_the_symbolic_run_refuses_to_run",)),
        # A message: the path fails as one that ends in INVALID.
        ("a symbolic path takes an opcode outside the allowlist for INVALID",
         "            elif op in (0x00, 0xF3, 0xFD, 0xFE):", "            elif True:",
         ("test_what_the_symbolic_run_refuses_to_run",)),
        ("a concrete call takes an opcode outside the allowlist for INVALID",
         "        elif op == 0xFE:", "        elif True:",
         ("test_what_a_concrete_call_refuses_to_run",)),
        ("a concrete call may read the length of any account's code",
         "            if pop() != caller:", "            if pop() is None:",
         ("test_what_a_concrete_call_refuses_to_run",)),
        ("a concrete call may copy any account's code",
         "            if account != caller:", "            if False:",
         ("test_what_a_concrete_call_refuses_to_run",)),
        # witnesses().
        ("a call the design refuses and the runtime takes passes",
         '        if ok:\n            failures.append(f"{what} is not refused")\n        elif', "        if not ok and",
         ("test_the_witnesses_alone_report_value_that_is_taken", "test_the_witnesses_alone_report_a_fifth_selector_that_is_taken")),
        ("an approval the runtime refuses passes",
         '                if not ok:\n                    failures.append(f"{who} is refused")',
         "                if not ok:\n                    pass",
         ("test_the_witnesses_alone_report_each_kind_of_caller_that_is_refused",)),
        ("the word a concrete call stores is not compared",
         "                elif stores != [(slot, word)]:", "                elif False:",
         ("test_the_witnesses_alone_report_a_wrong_word_event_or_answer",)),
        ("the event a concrete call logs is not compared",
         "                elif logs != [([APPROVED_TOPIC, caller, network, change_id], words(facts))]:", "                elif False:",
         ("test_the_witnesses_alone_report_a_wrong_word_event_or_answer",)),
        ("a concrete approve call may return data",
         "                elif returned:", "                elif False:",
         ("test_the_witnesses_alone_report_a_wrong_word_event_or_answer",)),
        ("approved()'s answer to a concrete call is not compared",
         ANSWER, "                if not ok or stores or logs:",
         ("test_the_witnesses_alone_report_a_wrong_word_event_or_answer",)),
        ("approved() may write when it answers a concrete call",
         ANSWER, "                if not ok or returned != words(word & MASK64 if root == 0 else 0):",
         ("test_the_witnesses_alone_report_a_wrong_word_event_or_answer",)),
        ("a zero is tried in the first argument only",
         "        for i in range(len(args)):", "        for i in range(1):",
         ("test_the_witnesses_alone_report_a_zero_in_the_last_argument",)),
        ("the witnesses' caller has an address of 64 bits",
         'h("caller") & MASK160', 'h("caller") & MASK64',
         ("test_the_witnesses_call_from_addresses_of_more_than_64_bits",)),
        ("the witnesses' reader has an address of 64 bits",
         'h("reader") & MASK160', 'h("reader") & MASK64',
         ("test_the_witnesses_call_from_addresses_of_more_than_64_bits",)),
        ("the witnesses repeat a call in the block of its record",
         "number=number + 1", "number=number",
         ("test_the_witnesses_alone_report_a_repeat_that_is_taken_in_a_later_block",)),
        ("a refusal may run one instruction more than its function's count",
         "            if steps > most:", "            if steps > most + 1:",
         ("test_a_refusal_may_run_its_functions_count_and_not_one_more",)),
        # The bound on the paths left open.
        ("no bound on the paths left open",
         "            if len(work) > MAX_PATHS:", "            if False:",
         ("test_more_paths_left_open_than_the_bound_cannot_be_proven",)),
        ("the bound on the paths left open is 17",
         "            if len(work) > MAX_PATHS:", "            if len(work) > MAX_PATHS + 1:",
         ("test_more_paths_left_open_than_the_bound_cannot_be_proven",)),
        ("the bound on the paths left open is 160",
         "MAX_PATHS = 16", "MAX_PATHS = 160",
         ("test_more_paths_left_open_than_the_bound_cannot_be_proven", "test_the_bounds_sit_close_above_the_deployed_code")),
        # The rules for terms: width(), and_(), or_() and binop(). A rule that folds what it
        # should not takes a test of the runtime out of the proof.
        ("the caller is taken for 159 bits wide",
         "WIDTH = {CALLER: 160,", "WIDTH = {CALLER: 159,",
         ("TermRulesTest.test_the_width_of_a_term", "TermRulesTest.test_and", "TermRulesTest.test_the_rules_keep_what_a_term_means")),
        ("ADDRESS is taken for 159 bits wide",
         " ADDRESS: 160,", " ADDRESS: 159,",
         ("TermRulesTest.test_the_width_of_a_term", "TermRulesTest.test_and", "TermRulesTest.test_the_rules_keep_what_a_term_means")),
        ("the selector is taken for 31 bits wide",
         " SELECTOR: 32}", " SELECTOR: 31}",
         ("TermRulesTest.test_the_width_of_a_term", "TermRulesTest.test_and", "TermRulesTest.test_the_rules_keep_what_a_term_means")),
        ("a term with a mask is as wide as the mask, whatever the term",
         "        return min(width(t[1]), t[2].bit_length())", "        return t[2].bit_length()",
         ("TermRulesTest.test_the_width_of_a_term",)),
        ("an OR is as wide as its first side",
         "        return max(width(t[1]), width(t[2]))", "        return width(t[1])",
         ("TermRulesTest.test_the_width_of_a_term", "TermRulesTest.test_the_rules_keep_what_a_term_means")),
        ("a shift left is as wide as what it shifts",
         "        return min(width(t[2]) + t[1], 256)", "        return width(t[2])",
         ("TermRulesTest.test_the_width_of_a_term", "TermRulesTest.test_the_rules_keep_what_a_term_means")),
        ("a word read from memory is a byte narrower than its bytes",
         "        return max(8 * (32 - zeros), 1)", "        return max(8 * (31 - zeros), 1)",
         ("TermRulesTest.test_the_width_of_a_term", "TermRulesTest.test_the_rules_keep_what_a_term_means")),
        ("a mask is taken for all ones up to its highest bit",
         "    return mask.bit_length() if mask & (mask + 1) == 0 else 0", "    return mask.bit_length()",
         ("TermRulesTest.test_a_mask_of_low_bits", "TermRulesTest.test_and", "TermRulesTest.test_the_rules_keep_what_a_term_means")),
        ("a mask one bit narrower than its term is dropped",
         "width(a) <= low_ones(b)):", "width(a) <= low_ones(b) + 1):",
         ("TermRulesTest.test_and", "TermRulesTest.test_the_rules_keep_what_a_term_means")),
        ("a mask of a term with a mask keeps the term's own mask",
         "            return and_(a[1], a[2] & b)", "            return and_(a[1], a[2])",
         ("TermRulesTest.test_and", "TermRulesTest.test_the_rules_keep_what_a_term_means")),
        ("a mask of an OR masks its first side only",
         "            return or_(and_(a[1], b), and_(a[2], b))", "            return or_(and_(a[1], b), a[2])",
         ("TermRulesTest.test_and", "TermRulesTest.test_the_rules_keep_what_a_term_means")),
        ("a mask of a shift left is not shifted with it",
         "            inner = and_(a[2], b >> a[1])", "            inner = and_(a[2], b)",
         ("TermRulesTest.test_and", "TermRulesTest.test_the_rules_keep_what_a_term_means")),
        ("an OR with one is its other side",
         '    if a == 0:\n        return b\n    if b == 0:\n        return a\n    return ("or",)',
         '    if a in (0, 1):\n        return b\n    if b in (0, 1):\n        return a\n    return ("or",)',
         ("TermRulesTest.test_or", "TermRulesTest.test_the_rules_keep_what_a_term_means")),
        ("SUB takes the word on top of the stack from the one below it",
         "            return (a - b) & M256", "            return (b - a) & M256",
         ("TermRulesTest.test_an_operation_on_two_constants", "TermRulesTest.test_the_rules_keep_what_a_term_means")),
        ("LT holds for two equal words",
         "            return int(a < b)", "            return int(a <= b)",
         ("TermRulesTest.test_an_operation_on_two_constants", "TermRulesTest.test_the_rules_keep_what_a_term_means")),
        ("SLT compares its words as unsigned",
         "            return int(sa < sb)", "            return int(a < b)",
         ("TermRulesTest.test_an_operation_on_two_constants", "TermRulesTest.test_the_rules_keep_what_a_term_means")),
        ("a shift left keeps the bits it shifts out of the word",
         "            return (b << a) & M256 if a < 256 else 0", "            return b << a if a < 256 else 0",
         ("TermRulesTest.test_an_operation_on_two_constants", "TermRulesTest.test_the_rules_keep_what_a_term_means")),
        ("a constant added to a term is dropped",
         "    if op == 0x01 and b == 0:", "    if op == 0x01 and isinstance(b, int):",
         ("TermRulesTest.test_an_operation_on_a_term", "TermRulesTest.test_the_rules_keep_what_a_term_means")),
        ("a constant taken from a term is dropped",
         "    if op == 0x03 and b == 0:", "    if op == 0x03 and isinstance(b, int):",
         ("TermRulesTest.test_an_operation_on_a_term", "TermRulesTest.test_the_rules_keep_what_a_term_means")),
        ("a memory word shifted right by bits is shifted by whole bytes",
         " and a % 8 == 0 and isinstance(b, tuple)", " and isinstance(b, tuple)",
         ("TermRulesTest.test_an_operation_on_a_term", "TermRulesTest.test_the_rules_keep_what_a_term_means")),
        ("a memory word shifted right keeps its last bytes",
         "        return word_of((0,) * n + tuple(b[1][: 32 - n]))", "        return word_of((0,) * n + tuple(b[1][n:]))",
         ("TermRulesTest.test_an_operation_on_a_term", "TermRulesTest.test_the_rules_keep_what_a_term_means")),
        # keccak_term() and word_of(): two strings of bytes that differ may not make one term.
        ("the hash: two parts of a term that do not meet are one part",
         MEET, '            if last and last[0] == "p" and last[1] == term:',
         ("TermRulesTest.test_the_hash_of_bytes_in_memory", "TermRulesTest.test_two_strings_of_bytes_with_one_term_are_one_string")),
        ("the hash: parts of two terms are one part of the first",
         MEET, '            if last and last[0] == "p" and last[3] == i:',
         ("TermRulesTest.test_the_hash_of_bytes_in_memory", "TermRulesTest.test_two_strings_of_bytes_with_one_term_are_one_string")),
        ("the hash: a part that ends a word is the whole word",
         "(s[2], s[3]) == (0, 32)", "s[3] == 32",
         ("TermRulesTest.test_the_hash_of_bytes_in_memory", "TermRulesTest.test_two_strings_of_bytes_with_one_term_are_one_string")),
        ("the hash: a part that begins a word is the whole word",
         "(s[2], s[3]) == (0, 32)", "s[2] == 0",
         ("TermRulesTest.test_the_hash_of_bytes_in_memory", "TermRulesTest.test_two_strings_of_bytes_with_one_term_are_one_string")),
        ("the hash: a constant after a constant takes its place",
         '                segments[-1] = ("c", last[1] + bytes([x]))', '                segments[-1] = ("c", bytes([x]))',
         ("TermRulesTest.test_the_hash_of_bytes_in_memory", "TermRulesTest.test_two_strings_of_bytes_with_one_term_are_one_string")),
        ("a word: a term's bytes out of their places are the term",
         " and x[2] == i for i, x in enumerate(data)):", " for i, x in enumerate(data)):",
         ("TermRulesTest.test_a_word_in_memory",)),
        ("a word: bytes of two terms are the first term",
         "isinstance(x, tuple) and x[1] == data[0][1] and x[2] == i", "isinstance(x, tuple) and x[2] == i",
         ("TermRulesTest.test_a_word_in_memory",)),
        # How the code is read.
        ("the metadata's length is read from the runtime's last byte",
         'int.from_bytes(runtime[-2:], "big")]', 'int.from_bytes(runtime[-1:], "big")]',
         ("test_the_code_region_ends_where_the_metadata_begins",)),
        ("PUSH0 has no immediate",
         "            out.append((pc, op, 0 if op == 0x5F else None))", "            out.append((pc, op, None))",
         ("test_instructions_are_read_with_their_immediates",)),
        ("a PUSH that the end of the code cuts short reads the bytes there are",
         'int.from_bytes(code[pc + 1 : pc + 1 + n].ljust(n, b"\\0"), "big")', 'int.from_bytes(code[pc + 1 : pc + 1 + n], "big")',
         ("test_instructions_are_read_with_their_immediates",)),
        # main() and read_code(): what the command returns, prints and reads.
        ("the command returns 0 whatever the proof finds",
         "    if result.failures:\n        return 1", "    if False:\n        return 1",
         ("ProveRuntimeMainTest.test_a_wrong_runtime_in_a_file_fails_and_no_summary_is_printed",
          "ProveRuntimeMainTest.test_the_command_exits_with_mains_verdict")),
        ("the command's exit status is not main()'s",
         "    sys.exit(main(sys.argv[1:]))", "    main(sys.argv[1:])",
         ("ProveRuntimeMainTest.test_the_command_exits_with_mains_verdict",)),
        ("the failures are not printed",
         '        print(f"prove_runtime: {line}", file=sys.stderr)', "        pass",
         ("ProveRuntimeMainTest.test_a_wrong_runtime_in_a_file_fails_and_no_summary_is_printed",)),
        ("code read through an endpoint is not compared with the record",
         "        if failure:\n            result.failures.append(failure)", "        if False:\n            result.failures.append(failure)",
         ("ProveRuntimeMainTest.test_code_read_through_an_endpoint_is_proven_and_checked_against_the_record",)),
        ("a file is proven as the build's",
         '    note = "the build\'s" if not (args.code_file or args.rpc) else "read from a file"', '    note = "the build\'s"',
         ("ProveRuntimeMainTest.test_the_deployed_code_in_a_file_passes_and_the_summary_is_printed",)),
        ("an endpoint's reply with an error is read for its result",
         '    if "error" in reply:', '    if "error" in reply and "result" not in reply:',
         ("test_an_endpoint_reply_that_is_code_is_returned_and_one_with_an_error_is_refused",)),
        ("an endpoint's result that is not hexadecimal is taken for code",
         '    if not isinstance(result, str) or not re.fullmatch(r"0x([0-9a-fA-F]{2})*", result):', "    if not isinstance(result, str):",
         ("test_an_endpoint_reply_that_is_code_is_returned_and_one_with_an_error_is_refused",)),
        # What a second program of single changes found unheld: a comparison turned into either
        # of its other neighbours, a constant moved by one anywhere, an operator swapped.
        ("a term that ADD builds is not held to the bound",
         "BUILDS = (0x01, 0x03,", "BUILDS = (0x03,",
         ("test_each_opcode_that_builds_a_term_is_held_to_the_bound",)),
        ("the bound on a term is held at the bottom of the stack",
         "parts(path.stack[-1], MAX_TERM) > MAX_TERM", "parts(path.stack[0], MAX_TERM) > MAX_TERM",
         ("test_each_opcode_that_builds_a_term_is_held_to_the_bound",)),
        ("ISZERO of any constant is one",
         'int(a == 0) if isinstance(a, int) else ("iszero", a)', 'int(a >= 0) if isinstance(a, int) else ("iszero", a)',
         ("test_a_constant_is_folded_and_a_symbol_is_not",)),
        ("a path may jump to any instruction up to JUMPDEST",
         "if op == 0x5B}\n    result = Result()", "if op <= 0x5B}\n    result = Result()",
         ("test_a_jump_to_an_instruction_that_is_no_jumpdest_is_no_jump",)),
        ("a concrete call may jump to any instruction up to JUMPDEST",
         "if op == 0x5B}\n    storage = dict(storage or {})", "if op <= 0x5B}\n    storage = dict(storage or {})",
         ("test_a_jump_to_an_instruction_that_is_no_jumpdest_is_no_jump",)),
        ("a getter that returns less than a word is not told so",
         "        if data is None or len(data) != 32:", "        if data is None or len(data) > 32:",
         ("test_a_getter_that_returns_less_than_a_word_fails",)),
        ("the getter's answer is compared by order",
         '        elif canonical(path, word_of(data)) != canonical(path, and_(("sload", design_getter_slot()), MASK64)):',
         '        elif canonical(path, word_of(data)) > canonical(path, and_(("sload", design_getter_slot()), MASK64)):',
         ("test_a_getter_that_answers_wrongly_fails",)),
        ("ADDRESS is compared by order",
         "    if path.pinned.get(ADDRESS) != address:", "    if path.pinned.get(ADDRESS) < address:",
         ("test_a_wrong_own_address_fails",)),
        ("the slot is compared by order",
         "        if key != slot:", "        if key < slot:",
         ("test_a_slot_a_word_and_data_that_sort_above_the_designs_fail",)),
        ("the stored word is compared by order",
         '        if value != or_(and_(NUMBER, MASK64), ("shl", 64, facts)):',
         '        if value < or_(and_(NUMBER, MASK64), ("shl", 64, facts)):',
         ("test_a_slot_a_word_and_data_that_sort_above_the_designs_fail",)),
        ("an event with more than a word of data is not told so",
         "        if len(data) != 32:", "        if len(data) < 32:",
         ("test_an_event_with_two_words_of_data_fails",)),
        ("the event's data is compared by order",
         "        elif word_of(data) != facts:", "        elif word_of(data) < facts:",
         ("test_a_slot_a_word_and_data_that_sort_above_the_designs_fail",)),
        ("a concrete call is in block 2 unless another is named",
         "value: int = 0, number: int = 1,", "value: int = 0, number: int = 2,",
         ("test_a_concrete_call_is_in_block_1_unless_another_is_named",)),
        ("calldata read past its end is a byte short",
         'calldata[offset : offset + 32].ljust(32, b"\\0")', 'calldata[offset : offset + 32].ljust(31, b"\\0")',
         ("test_a_concrete_call_reads_zeros_past_the_end_of_its_calldata",)),
        ("the witnesses' reader has every low bit of its address set",
         'h("reader") & MASK160', 'h("reader") | MASK160',
         ("test_the_witnesses_make_the_calls_the_tool_names",)),
        ("the build's address is written a byte short",
         "patched[start : start + 32] = ", "patched[start : start + 31] = ",
         ("ProveRuntimeMainTest.test_the_build_is_read_with_its_address_at_each_immutable",)),
        ("an address below the record's is checked against the record",
         '    if address != int(record["address"], 16):', '    if address > int(record["address"], 16):',
         ("test_code_read_through_an_endpoint_is_checked_against_the_record",)),
        ("code whose hash is above the record's is the record's",
         'code_hash != record["codeHash"].lower()', 'code_hash < record["codeHash"].lower()',
         ("test_code_read_through_an_endpoint_is_checked_against_the_record",)),
        ("a reason that no path refused for is counted once",
         "{result.refused.get(reason, 0)}", "{result.refused.get(reason, 1)}",
         ("ProveRuntimeMainTest.test_a_reason_that_no_path_refused_for_is_counted_as_none",)),
        ("an EQ that a pin decides holds, whichever way it was asked",
         "return (path.pinned[x] == c) == truth", "return (path.pinned[x] == c) >= truth",
         ("test_what_a_path_has_decided",)),
        ("32 bytes of one term, none after its place, are the term",
         "x[2] == i for i, x in enumerate(data)", "x[2] <= i for i, x in enumerate(data)",
         ("TermRulesTest.test_a_word_in_memory",)),
        ("the hash: a part goes on into a term that sorts below its own",
         "last[1] == term and last[3] == i:", "last[1] >= term and last[3] == i:",
         ("TermRulesTest.test_the_hash_of_bytes_in_memory",)),
        ("every opcode from PUSH0 up has an immediate",
         "0 if op == 0x5F else None", "0 if op >= 0x5F else None",
         ("test_instructions_are_read_with_their_immediates",)),
        # What a third list found unheld: a slice opened at one end, a text emptied.
        ("a concrete EXTCODECOPY copies from the start of the code",
         "caller_code[offset : offset + length]", "caller_code[: offset + length]",
         ("test_a_concrete_call_copies_the_callers_code_to_where_it_is_told",)),
        ("a concrete EXTCODECOPY writes over memory from its start",
         "memory[dest : dest + length] = caller_code", "memory[: dest + length] = caller_code",
         ("test_a_concrete_call_copies_the_callers_code_to_where_it_is_told",)),
        ("the request does not say that its body is JSON",
         '{"content-type": "application/json", "user-agent"', '{"user-agent"',
         ("test_an_endpoint_reply_that_is_code_is_returned_and_one_with_an_error_is_refused",)),
        # What review 7's fourth look found unheld: its N-9 and N-10.
        ("a term the path has pinned is taken to differ from every other term",
         ASKED, "            if x in path.pinned:",
         ("test_what_a_path_has_decided", "test_a_write_behind_a_comparison_of_a_pinned_term_with_another_term_fails")),
        ("the counts leave out the last path",
         WALKED, "    for name, ending, steps, pc in result.work[:-1]:",
         ("test_each_path_is_held_to_its_count_and_no_other_is_named",)),
        ("the counts leave out the first path",
         WALKED, "    for name, ending, steps, pc in result.work[1:]:",
         ("test_each_path_is_held_to_its_count_and_no_other_is_named",
          "test_the_refusal_of_a_call_with_value_may_run_its_count_and_not_one_more")),
    )
    WEAKENINGS = REVIEW_7 + THIRD_LOOK + FURTHER

    # A rule of refusal_reason(), by its weakening, and the runtime of ProveRuntimeTest planted
    # for it: the method that builds it, and its arguments. The first five are the four rules of
    # review 7's N-1, the second of them in its two halves.
    ONE_RULE = (
        ("an unknown selector: one comparison decided false is enough", "caller_gated_selectors"),
        ("the contract's three errors count without the value decided", "value_tested_late"),
        ("the contract's three errors count without the arguments decided", "address_compared_early"),
        ("ZeroArgument counts before ADDRESS is compared", "zero_tested_before_address"),
        ("AlreadyApproved counts without every argument decided nonzero", "repeat_refused_before_zero"),
        ("the call value: undecided is enough", "refused_before_the_value_test"),
        ("short calldata: undecided is enough", "refused_after_the_value_test"),
        ("an unknown selector: comparisons left undecided are enough", "refused_after_the_value_test"),
        ("DelegateCallRefused: ADDRESS left undecided is enough", "refused_as_a_delegatecall_before_the_address_test"),
        ("ZeroArgument: an argument left undecided is enough", "refused_as_zero_before_the_zero_test"),
        ("AlreadyApproved: a slot the path never read is enough", "refused_as_a_repeat_before_the_slot_is_read"),
        ("an unknown selector: approveTransaction's comparison is not needed", "one_comparison_skipped", 0),
        ("an unknown selector: approved()'s comparison is not needed", "one_comparison_skipped", 1),
        ("an unknown selector: approveValidatorKeys' comparison is not needed", "one_comparison_skipped", 2),
        ("an unknown selector: approveProposal's comparison is not needed", "one_comparison_skipped", 3),
        # The eight parts of review 7's N-4, each in the ways it was weakened, and the count of
        # argument words.
        ("a refusal's data: its first four bytes are compared", "refusal_with_more_bytes", 0x106),
        ("a refusal's data: what follows an error's selector is dropped before it is compared", "refusal_with_more_bytes", 0x2B2),
        ("a refusal that returns data may write first", "refusal_that_writes_first", 0x106),
        ("a refusal that returns data is looked at no further", "refusal_that_writes_first", 0x20F),
        ("a wallet word that is no address is a reason for any function", "networkid_must_be_an_address"),
        ("a wallet word that is no address is a reason for any function, by the rule's own test", "networkid_must_be_an_address"),
        ("a path records without its first argument decided nonzero", "first_argument_tested_on_a_repeat_only"),
        ("the event's topic 2, the networkId, is not compared", "topic_made_zero", 2),
        ("the event's topic 2 is expected to be what the path logged", "topic_made_zero", 2),
        ("the event's topic 3, the changeId, is not compared", "topic_made_zero", 3),
        ("the event's topic 3 is expected to be what the path logged", "topic_made_zero", 3),
        ("a path may log nothing when it stores", "record_without_an_event"),
        ("a path that stores and does not log is looked at no further", "record_without_an_event"),
        ("the stored word: the facts are not compared", "stored_word_without_the_facts"),
        ("the stored word: the block number alone, or with anything above it, is taken for the design's word",
         "stored_word_without_the_facts"),
        ("a missing argument counts for two words on every function", "two_argument_words_tested_first"),
        # The comparison of review 7's N-9, behind each of three conditions.
        ("a term the path has pinned is taken to differ from every other term", "write_behind_a_comparison", "the networkId"),
        ("a term the path has pinned is taken to differ from every other term", "write_behind_a_comparison",
         "the networkId, pushed first"),
        ("a term the path has pinned is taken to differ from every other term", "write_behind_a_comparison", "the second argument"),
    )

    AS_IT_IS = "the tool as it is"
    made: tuple | None = None
    limited = False

    @classmethod
    def setUpClass(cls) -> None:
        cls.source = pathlib.Path(prove_runtime.__file__).read_text(encoding="utf-8")

    @classmethod
    def named(cls) -> list[str]:
        return sorted({name for *_, names in cls.WEAKENINGS for name in names})

    @classmethod
    def rows(cls) -> tuple[dict, list[dict], list[dict]]:
        """What a process under limits made of the tool as it is, of each weakening and of each
        runtime planted for a rule. One process does all of it, unless one is stopped."""
        if cls.made is None:
            changes = {what: (old, new) for what, old, new, _ in cls.WEAKENINGS}
            jobs = [{"what": cls.AS_IT_IS, "tests": cls.named()}]
            jobs += [{"what": what, "old": old, "new": new, "tests": list(names)} for what, old, new, names in cls.WEAKENINGS]
            jobs += [{"what": what, "old": changes[what][0], "new": changes[what][1], "plant": [planted, *arguments]}
                     for what, planted, *arguments in cls.ONE_RULE]
            rows, cls.limited = weakened(jobs)
            count = len(cls.WEAKENINGS)
            cls.made = (rows[0], rows[1 : 1 + count], rows[1 + count :])
        return cls.made

    def test_the_lists_are_counted_and_each_text_occurs_once(self) -> None:
        # Review 7's 35, the 28 of its third look, and the further ones. A list that loses an
        # entry fails here.
        self.assertEqual((len(self.REVIEW_7), len(self.THIRD_LOOK), len(self.FURTHER)), (35, 28, 162))
        self.assertEqual(len(self.WEAKENINGS), 225)
        self.assertEqual(len(self.ONE_RULE), 34)
        whats = [what for what, *_ in self.WEAKENINGS]
        self.assertEqual(len(set(whats)), len(whats))
        changes = [(old, new) for _, old, new, _ in self.WEAKENINGS]
        self.assertEqual(len(set(changes)), len(changes))
        for what, old, new, names in self.WEAKENINGS:
            with self.subTest(weakening=what):
                self.assertEqual(self.source.count(old), 1)
                self.assertNotEqual(old, new)
                self.assertTrue(names)
                for name in names:
                    owner, _, method = name.rpartition(".")
                    self.assertIn(owner, ("", "TermRulesTest", "ProveRuntimeMainTest"))
                    self.assertTrue(callable(getattr(globals()[owner or "ProveRuntimeTest"], method, None)), name)
        self.assertLessEqual({what for what, *_ in self.ONE_RULE}, set(whats))
        self.assertEqual(len({tuple(rule) for rule in self.ONE_RULE}), len(self.ONE_RULE))

    def test_the_tool_as_it_is_passes_every_named_test(self) -> None:
        as_it_is, _, _ = self.rows()
        self.assertEqual(sorted(as_it_is), ["tests", "what"], as_it_is)
        self.assertEqual(sorted(as_it_is["tests"]), self.named())
        for name, result in as_it_is["tests"].items():
            with self.subTest(test=name):
                self.assertEqual(result, {"ran": 1, "failures": [], "errors": []})

    def test_each_weakening_fails_each_test_named_for_it(self) -> None:
        _, rows, _ = self.rows()
        self.assertEqual([row["what"] for row in rows], [what for what, *_ in self.WEAKENINGS])
        for (what, _, _, names), row in zip(self.WEAKENINGS, rows):
            with self.subTest(weakening=what):
                # Neither stopped at a limit nor ended by an exception.
                self.assertEqual(sorted(row), ["tests", "what"], row)
                for name in names:
                    result = row["tests"][name]
                    self.assertEqual(result["ran"], 1, name)
                    # By an assertion of the test, and not by an exception in the weakened tool.
                    self.assertTrue(result["failures"], f"{name} passes")
                    self.assertEqual(result["errors"], [], name)

    def test_each_runtime_planted_for_a_rule_breaks_that_rule_and_no_other(self) -> None:
        # The tool refuses the runtime, and the tool with that one rule weakened passes every
        # path of it.
        _, _, rows = self.rows()
        self.assertEqual([row["what"] for row in rows], [what for what, *_ in self.ONE_RULE])
        for (what, planted, *_), row in zip(self.ONE_RULE, rows):
            with self.subTest(rule=what, runtime=planted):
                self.assertEqual(sorted(row), ["refused", "tests", "weakened", "what"], row)
                self.assertTrue(row["refused"])
                self.assertEqual(row["weakened"], [])

    def test_a_job_that_takes_too_much_is_stopped_and_the_next_goes_on(self) -> None:
        quick = {"what": self.AS_IT_IS, "tests": ["test_what_is_too_short_to_be_code_is_no_code"]}
        passed = {"what": self.AS_IT_IS, "tests": {quick["tests"][0]: {"ran": 1, "failures": [], "errors": []}}}
        # Memory: the operating system refuses a job 3 GiB, and the process goes on. Linux and
        # Windows hold the limit. A process without the limit does not ask for the memory.
        rows, limited = weakened([{"what": "memory", "take": 3 << 30}, quick])
        if sys.platform in ("win32", "linux"):
            self.assertTrue(limited)
        refused = {"what": "memory", "refused_memory": True}
        unlimited = {"what": "memory", "unlimited": True, "tests": {}}
        self.assertEqual(rows, [refused if limited else unlimited, passed])
        rows, limited = weakened([{"what": "memory", "take": 3 << 30}, quick], memory=0)
        self.assertEqual((rows, limited), ([unlimited, passed], False))
        with tempfile.TemporaryDirectory() as folder:
            # Time: the process ends itself inside a job that runs longer than its seconds, and
            # another process does the next job. What the job had started ends with it.
            first = pathlib.Path(folder) / "first"
            rows, _ = weakened([{"what": "time", "take": "time", "leave": str(first)}, quick], seconds=2)
            self.assertEqual(rows, [{"what": "time", "stopped": "it ran longer than 2 seconds"}, passed])
            self.assertTrue(self.stopped_writing(first))
            # A process that does not end itself is ended by the one that started it, and what
            # its job had started ends with it too.
            second = pathlib.Path(folder) / "second"
            rows, _ = weakened([{"what": "time", "take": "time", "leave": str(second)}, quick], seconds=60, process_seconds=5)
            self.assertEqual(rows, [{"what": "time", "stopped": "its process was ended after 5 seconds"}, passed])
            self.assertTrue(self.stopped_writing(second))

    def test_a_stopped_process_leaves_nothing_in_the_temp_folder(self) -> None:
        from unittest import mock

        quick = {"what": self.AS_IT_IS, "tests": ["test_what_is_too_short_to_be_code_is_no_code"]}
        passed = {"what": self.AS_IT_IS, "tests": {quick["tests"][0]: {"ran": 1, "failures": [], "errors": []}}}
        # A job makes a folder in its temp folder, as a test's setUp does, and runs without end. Its
        # process is stopped and removes nothing. weakened() gave the process a temp folder of its
        # own, and removes that one. For the time of the test the temp folder is `root`: here, and
        # through the environment in the process. So a folder made outside the process's own would
        # be left in `root`.
        with tempfile.TemporaryDirectory() as notes, tempfile.TemporaryDirectory() as root:
            note = pathlib.Path(notes) / "made"
            temp = dict.fromkeys(("TMPDIR", "TEMP", "TMP"), root)
            with mock.patch.dict(os.environ, temp), mock.patch.object(tempfile, "tempdir", root):
                rows, _ = weakened([{"what": "time", "take": "time", "folder": str(note)}, quick], seconds=2)
            self.assertEqual(rows, [{"what": "time", "stopped": "it ran longer than 2 seconds"}, passed])
            made = pathlib.Path(note.read_text(encoding="utf-8"))
            # The job's folder was inside the process's own, which was inside `root`.
            self.assertEqual(made.parent.parent, pathlib.Path(root))
            self.assertFalse(made.exists())
            self.assertEqual(os.listdir(root), [])

    @staticmethod
    def stopped_writing(beat: pathlib.Path, seconds: float = 10, still: float = 2) -> bool:
        """Whether the process that a job left writing to `beat` was ended: the file is there, has
        not grown for `still` seconds, and holds fewer bytes than a process left alone writes.
        Asked for `seconds` at most."""
        until = time.monotonic() + seconds
        size, since = -1, time.monotonic()
        while time.monotonic() < until:
            found = beat.stat().st_size if beat.exists() else -1
            if found != size:
                size, since = found, time.monotonic()
            elif size >= 0 and time.monotonic() - since >= still:
                return size < STRAGGLER_BEATS
            time.sleep(still / 20)
        return False

    def test_a_file_counts_as_stopped_only_when_it_is_still_and_short(self) -> None:
        import threading

        with tempfile.TemporaryDirectory() as folder:
            beat = pathlib.Path(folder) / "beat"

            def asked_while_written(rest: float, **asked: float) -> bool:
                # What stopped_writing() answers while a thread rests `rest` seconds and writes a
                # byte, in turn.
                done = threading.Event()

                def write() -> None:
                    while not done.wait(rest):
                        with beat.open("a") as file:
                            file.write(".")

                writer = threading.Thread(target=write)
                writer.start()
                try:
                    return self.stopped_writing(beat, **asked)
                finally:
                    done.set()
                    writer.join()

            # No file: the process never wrote.
            self.assertFalse(self.stopped_writing(beat, seconds=0.5, still=0.2))
            # A process that rests between its bytes for less than the still time is running.
            # Here it rests a tenth of that time.
            self.assertFalse(asked_while_written(0.05, seconds=1.5, still=0.5))
            # So is one that rests a whole second, under the still time that is the default: the
            # one the tests of the limits ask with.
            self.assertFalse(asked_while_written(1, seconds=3))
            self.assertLess(beat.stat().st_size, STRAGGLER_BEATS)
            self.assertTrue(self.stopped_writing(beat, seconds=2, still=0.2))
            # A file with every byte is a process that ran to its own end.
            beat.write_text("." * STRAGGLER_BEATS)
            self.assertFalse(self.stopped_writing(beat, seconds=2, still=0.2))

    def test_a_process_that_nobody_reads_ends_itself_and_what_it_started(self) -> None:
        # The process that started it has gone, as when a run is ended from outside. The row that
        # says a job was stopped cannot be written, and the process ends all the same.
        with tempfile.TemporaryDirectory() as folder:
            beat = pathlib.Path(folder) / "beat"
            order = {"memory": WEAKENED_MEMORY, "seconds": 2, "process_seconds": WEAKENED_PROCESS_SECONDS,
                     "jobs": [{"what": "time", "take": "time", "leave": str(beat)}]}
            process = weakened_start()
            left = True
            try:
                process.stdin.write(json.dumps(order))
                process.stdin.close()
                self.assertIn("limited", json.loads(process.stdout.readline()))
                process.stdout.close()
                self.assertEqual(process.wait(timeout=30), 3 if sys.platform == "win32" else -signal.SIGKILL)
                left = not self.stopped_writing(beat)
                self.assertFalse(left)
            finally:
                if left:
                    end_with_what_it_started(process)
                process.wait()
                for pipe in (process.stdin, process.stdout, process.stderr):
                    pipe.close()

    def test_an_interrupted_run_ends_its_process_and_what_it_started(self) -> None:
        from unittest import mock

        real = subprocess.Popen.communicate
        with tempfile.TemporaryDirectory() as folder:
            beat = pathlib.Path(folder) / "beat"
            calls: list[subprocess.Popen] = []

            def interrupted(process: subprocess.Popen, order: str | None = None, timeout: float | None = None) -> tuple:
                # The first call hands the order over and waits until the job's process writes.
                # Then it is interrupted, as by Ctrl-C.
                calls.append(process)
                if len(calls) > 1:
                    return real(process, order, timeout)
                until = time.monotonic() + 30
                while not beat.exists() and time.monotonic() < until:
                    with contextlib.suppress(subprocess.TimeoutExpired):
                        real(process, order, 0.1)
                    order = None
                raise KeyboardInterrupt

            try:
                with mock.patch.object(subprocess.Popen, "communicate", interrupted), self.assertRaises(KeyboardInterrupt):
                    weakened([{"what": "time", "take": "time", "leave": str(beat)}])
                self.assertEqual(len(calls), 2)
                self.assertIsNotNone(calls[0].returncode)
                self.assertTrue(self.stopped_writing(beat))
            finally:
                if calls and calls[0].poll() is None:
                    end_with_what_it_started(calls[0])
                    real(calls[0])

    def test_a_row_cut_short_fails_its_job_and_the_next_process_goes_on(self) -> None:
        from unittest import mock

        quick = {"what": self.AS_IT_IS, "tests": ["test_what_is_too_short_to_be_code_is_no_code"]}
        passed = {"what": self.AS_IT_IS, "tests": {quick["tests"][0]: {"ran": 1, "failures": [], "errors": []}}}
        real = subprocess.Popen.communicate
        calls: list[subprocess.Popen] = []

        def cut(process: subprocess.Popen, order: str | None = None, timeout: float | None = None) -> tuple:
            # The first process is ended while it writes its second row.
            calls.append(process)
            if len(calls) > 1:
                return real(process, order, timeout)
            end_with_what_it_started(process)
            real(process, None, timeout)
            return '{"limited": true}\n' + json.dumps(passed) + '\n{"what": "the to', ""

        with mock.patch.object(subprocess.Popen, "communicate", cut):
            rows, _ = weakened([quick, quick, quick])
        self.assertEqual(len(calls), 2)
        self.assertEqual([rows[0], rows[2]], [passed, passed])
        self.assertEqual((sorted(rows[1]), rows[1]["what"]), (["stopped", "what"], self.AS_IT_IS))
        self.assertTrue(rows[1]["stopped"].startswith("its process ended with status "), rows[1])

    @unittest.skipIf(sys.platform == "win32", "a process has no group and no session on Windows")
    def test_a_process_ends_its_group_only_where_it_leads_a_session(self) -> None:
        # weakened() starts its process in a session of its own, and the process ends its group. A
        # process started another way may lead a group all the same, as the first command of a
        # shell's pipeline does. That group may hold the reader of its rows, so the process ends
        # alone. And it ends with its status whatever the ending of its group raises.
        code = ("import os, subprocess, sys, time\n"
                "sys.path.insert(0, sys.argv[1])\n"
                "import test_tools\n"
                "def refused(*_):\n"
                "    raise ProcessLookupError\n"
                "if sys.argv[3:] == ['refused']:\n"
                "    os.killpg = refused\n"
                "subprocess.Popen([sys.executable, '-B', '-c', test_tools.STRAGGLER, sys.argv[2]])\n"
                "while not os.path.exists(sys.argv[2]):\n"
                "    time.sleep(0.01)\n"
                "test_tools.end_this_process(3)\n")
        here = str(pathlib.Path(__file__).resolve().parent)
        session, group = {"start_new_session": True}, {"process_group": 0}
        with tempfile.TemporaryDirectory() as folder:
            for leads, how, more, status, ended in (("a session", session, [], -signal.SIGKILL, True),
                                                    ("a group", group, [], 3, False),
                                                    ("a session, refused", session, ["refused"], 3, False)):
                with self.subTest(leads=leads):
                    beat = pathlib.Path(folder) / leads
                    process = subprocess.Popen([sys.executable, "-B", "-c", code, here, str(beat), *more],
                                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                               **how)
                    left = True
                    try:
                        self.assertEqual(process.wait(timeout=60), status)
                        left = not self.stopped_writing(beat, seconds=10 if ended else 3)
                        self.assertEqual(not left, ended)
                    finally:
                        # While a process of the group runs, the group's number is not given away.
                        if left:
                            with contextlib.suppress(ProcessLookupError, PermissionError):
                                os.killpg(process.pid, signal.SIGKILL)
                        process.wait()

    def test_a_process_is_ended_whatever_its_group_answers(self) -> None:
        # The group may be gone already, and macOS refuses a group of ended processes.
        from unittest import mock

        for error in (ProcessLookupError, PermissionError):
            with self.subTest(error=error.__name__):
                process = subprocess.Popen([sys.executable, "-B", "-c", "import time; time.sleep(60)"],
                                           stdin=subprocess.DEVNULL, start_new_session=True)
                try:
                    with mock.patch.object(os, "killpg", side_effect=error, create=True):
                        end_with_what_it_started(process)
                    self.assertEqual(process.wait(timeout=30), 1 if sys.platform == "win32" else -signal.SIGKILL)
                finally:
                    process.kill()
                    process.wait()

    def test_a_part_of_a_row_is_dropped_and_a_broken_row_is_not(self) -> None:
        whole = '{"limited": true}\n{"what": "a", "tests": {}}\n'
        rows = [{"limited": True}, {"what": "a", "tests": {}}]
        self.assertEqual(rows_said(whole), rows)
        # A process that was ended while it wrote a row leaves a part of it.
        self.assertEqual(rows_said(whole + '{"what": "b", "te'), rows)
        self.assertEqual(rows_said('{"what": "b", "te'), [])
        self.assertEqual(rows_said(""), [])
        # What is no row is passed over, and a row that ended and does not parse is an error.
        self.assertEqual(rows_said("a warning\n" + whole), rows)
        with self.assertRaises(json.JSONDecodeError):
            rows_said(whole + '{"what": "b", "te\n')

    @unittest.skipUnless(sys.platform == "linux", "the limit on the address space is held on Linux")
    def test_a_lower_limit_that_the_process_came_with_is_kept(self) -> None:
        # Only a privileged process may raise its hard limit. So a limit below the one asked for
        # stays, the hard one and the soft one, and the limit asked for is in place all the same.
        # A limit above the one asked for is lowered to it. A run that itself came with a limit
        # cannot give a process more, so it skips the cases above its own, and its result counts
        # each one as skipped.
        import resource

        code = ("import resource, sys\n"
                "sys.path.insert(0, sys.argv[1])\n"
                "import test_tools\n"
                "asked, soft, hard = (int(word) for word in sys.argv[2:5])\n"
                "resource.setrlimit(resource.RLIMIT_AS, (soft, hard))\n"
                "print(test_tools.limit_memory(asked), *resource.getrlimit(resource.RLIMIT_AS))\n")
        here = str(pathlib.Path(__file__).resolve().parent)
        own = resource.getrlimit(resource.RLIMIT_AS)[1]
        asked, below, above = 3 << 29, 1 << 30, 2 << 30
        for came, kept in (((below, below), (below, below)), ((above, above), (asked, asked)),
                           ((below, above), (below, asked)), ((asked, asked), (asked, asked))):
            with self.subTest(came=came):
                if own != resource.RLIM_INFINITY and came[1] > own:
                    self.skipTest("this run came with a lower limit than the case's")
                done = subprocess.run([sys.executable, "-B", "-c", code, here, str(asked), *map(str, came)],
                                      capture_output=True, text=True, timeout=120)
                self.assertEqual((done.returncode, done.stdout.split()), (0, ["True", *map(str, kept)]), done.stderr[-400:])

    def test_the_limits_are_the_ones_the_documents_give(self) -> None:
        self.assertEqual((WEAKENED_MEMORY, WEAKENED_SECONDS, WEAKENED_PROCESS_SECONDS), (2 << 30, 60, 170))
        self.rows()
        if sys.platform in ("win32", "linux"):
            self.assertTrue(self.limited)


class LocksTest(unittest.TestCase):
    """check_locks compares packages, versions and hashes, not the text uv writes around them."""

    A = "sha256:" + "a" * 64
    B = "sha256:" + "b" * 64
    LOCK = "\n".join(
        [
            "# header",
            "eth-hash[pycryptodome]==0.8.0 \\",
            f"    --hash={A} \\",
            f"    --hash={B}",
            "    # via web3",
            "Sigstore==4.6.0 \\",
            f"    --hash={A}",
            "",
        ]
    )

    def locked(self) -> dict:
        pins, faults = check_locks.pins(self.LOCK)
        self.assertEqual(faults, [])
        return pins

    def test_pins_read_names_versions_and_hashes_and_drop_extras(self) -> None:
        pins = self.locked()
        self.assertEqual(pins["eth-hash"], ("0.8.0", frozenset({self.A, self.B})))
        self.assertEqual(pins["sigstore"], ("4.6.0", frozenset({self.A})))

    def test_the_same_pins_in_another_layout_match(self) -> None:
        other = "\n".join(
            [f"sigstore==4.6.0 --hash={self.A}", "eth-hash==0.8.0 \\", f"    --hash={self.B} \\", f"    --hash={self.A}"]
        )
        self.assertEqual(check_locks.differences(self.locked(), check_locks.pins(other)[0]), [])

    def test_a_hash_the_index_gained_after_locking_passes(self) -> None:
        compiled = {"eth-hash": ("0.8.0", frozenset({self.A, self.B, "sha256:" + "c" * 64})), "sigstore": ("4.6.0", frozenset({self.A}))}
        self.assertEqual(check_locks.differences(self.locked(), compiled), [])

    def test_a_changed_version_a_new_package_and_a_foreign_hash_are_named(self) -> None:
        compiled = {
            "eth-hash": ("0.8.1", frozenset()),
            "rich": ("14.0.0", frozenset()),
            "sigstore": ("4.6.0", frozenset({self.B})),
        }
        found = check_locks.differences(self.locked(), compiled)
        self.assertEqual(len(found), 3)
        self.assertIn("eth-hash is locked at 0.8.0", found[0])
        self.assertIn("rich==14.0.0 is needed but not locked", found[1])
        self.assertIn("a hash that a fresh compile does not give", found[2])

    def test_a_package_the_input_no_longer_needs_is_named(self) -> None:
        found = check_locks.differences(self.locked(), {"sigstore": ("4.6.0", frozenset({self.A}))})
        self.assertEqual(found, ["eth-hash is locked but the input no longer needs it"])

    def test_lines_pip_would_honour_but_a_pin_is_not_are_reported(self) -> None:
        for line in (
            f"foo @ https://example.invalid/foo-1.0-py3-none-any.whl --hash={self.A}",
            "--extra-index-url https://example.invalid/simple",
            "--index-url https://example.invalid/simple",
            "--find-links https://example.invalid/",
            "-r other.txt",
            "-c constraints.txt",
            f"bar==1.0 ; sys_platform == 'linux' --hash={self.A}",
            f"baz==1.0 @ https://example.invalid/baz.whl --hash={self.A}",
        ):
            with self.subTest(line=line):
                _, faults = check_locks.pins(self.LOCK + line + "\n")
                self.assertEqual(faults, [f"a line that is not a comment, a pin or its hashes: {line}"])

    def test_a_package_pinned_twice_is_reported_with_both_versions(self) -> None:
        c = "sha256:" + "c" * 64
        twice = self.LOCK + f"ETH_Hash==0.8.1 \\\n    --hash={c}\nrich==14.0.0 --hash={self.A}\n"
        pins, faults = check_locks.pins(twice)
        self.assertEqual(faults, ["eth-hash is pinned more than once: first at 0.8.0, again at 0.8.1"])
        # The first pin is kept as it was. The second pin's version and hash are not added to it.
        self.assertEqual(pins["eth-hash"], ("0.8.0", frozenset({self.A, self.B})))
        self.assertEqual(pins["rich"], ("14.0.0", frozenset({self.A})))

    def test_the_same_pin_given_twice_is_reported_too(self) -> None:
        _, faults = check_locks.pins(self.LOCK + f"sigstore==4.6.0 --hash={self.A}\n")
        self.assertEqual(faults, ["sigstore is pinned more than once: first at 4.6.0, again at 4.6.0"])

    def test_main_names_the_file_of_a_package_pinned_twice(self) -> None:
        import contextlib
        import io

        # The last pin of sigstore is the one a fresh compile gives. A check that compared only
        # the last pin of a name would pass this lock and never look at the first.
        twice = f"sigstore==4.5.0 --hash={self.B}\n" + self.LOCK
        printed = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "requirements-a.in").write_text("sigstore\n", encoding="utf-8")
            (root / "requirements-a.txt").write_text(twice, encoding="utf-8")
            saved = check_locks.ROOT
            check_locks.ROOT = root
            try:
                with contextlib.redirect_stderr(printed):
                    code = check_locks.main(["a"], compile_=lambda name, _: self.LOCK)
            finally:
                check_locks.ROOT = saved
        self.assertEqual(code, 1)
        self.assertIn("requirements-a.txt: sigstore is pinned more than once: first at 4.5.0, again at 4.6.0\n", printed.getvalue())

    def test_the_seed_holds_versions_and_no_hashes(self) -> None:
        # uv keeps a seed's hashes, so a hash in the seed would survive into the fresh compile.
        self.assertEqual(check_locks.seed(self.LOCK), "eth-hash==0.8.0\nsigstore==4.6.0\n")

    def test_compile_lock_hands_uv_the_seed_and_never_the_lock_s_hashes(self) -> None:
        seen: dict = {}

        def fake_run(args, cwd, check):
            out = pathlib.Path(args[args.index("-o") + 1])
            seen["seed"] = out.read_text(encoding="utf-8")
            out.write_text("compiled\n", encoding="utf-8")

        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "requirements-a.txt").write_text(self.LOCK, encoding="utf-8")
            work = root / "work"
            work.mkdir()
            saved_root, saved_run = check_locks.ROOT, check_locks.subprocess.run
            check_locks.ROOT, check_locks.subprocess.run = root, fake_run
            try:
                result = check_locks.compile_lock("a", work)
            finally:
                check_locks.ROOT, check_locks.subprocess.run = saved_root, saved_run
        self.assertEqual(result, "compiled\n")
        self.assertEqual(seen["seed"], "eth-hash==0.8.0\nsigstore==4.6.0\n")
        self.assertNotIn("--hash", seen["seed"])

    def test_a_lock_without_its_input_is_named(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "requirements-orphan.txt").write_text(self.LOCK, encoding="utf-8")
            saved = check_locks.ROOT
            check_locks.ROOT = root
            try:
                found, _ = check_locks.check("orphan", lambda name, _: self.LOCK, root)
                code = check_locks.main([], compile_=lambda name, _: self.LOCK)
            finally:
                check_locks.ROOT = saved
        self.assertEqual(found, ["requirements-orphan.txt has no requirements-orphan.in to be compiled from"])
        self.assertEqual(code, 1)

    def test_main_names_a_missing_lock_and_a_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "requirements-a.in").write_text("sigstore==4.6.0\n", encoding="utf-8")
            (root / "requirements-a.txt").write_text(self.LOCK, encoding="utf-8")
            (root / "requirements-b.in").write_text("rich\n", encoding="utf-8")
            saved = check_locks.ROOT
            check_locks.ROOT = root
            try:
                same = check_locks.main([], compile_=lambda name, _: self.LOCK)
                changed = check_locks.main(["a"], compile_=lambda name, _: self.LOCK.replace("4.6.0", "4.7.0"))
                found, _ = check_locks.check("b", lambda name, _: "", root)
            finally:
                check_locks.ROOT = saved
        self.assertEqual((same, changed), (1, 1))
        self.assertEqual(found, ["requirements-b.txt is missing; compile requirements-b.in"])
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "requirements-a.in").write_text("sigstore==4.6.0\n", encoding="utf-8")
            (root / "requirements-a.txt").write_text(self.LOCK, encoding="utf-8")
            check_locks.ROOT = root
            try:
                self.assertEqual(check_locks.main([], compile_=lambda name, _: self.LOCK), 0)
            finally:
                check_locks.ROOT = saved


class LiveCheckTest(unittest.TestCase):
    """live_check against a fake endpoint: no network."""

    SINGLETON = "0x5afe"
    TRUE = "0x" + "00" * 31 + "01"
    FALSE = "0x" + "00" * 32
    # One test call as a record lists it: a Safe's call, stored with its code facts above block 90.
    CALL = {
        "wallet": "0x2Ac836ee061Fadf0d94F9A3C3C9f5A021229B80b",
        "networkId": "0x" + "11" * 32,
        "changeId": "0x" + "22" * 32,
        "transaction": "0x" + "33" * 32,
        "blockHash": "0x" + "55" * 32,
        "topics": [
            "0x" + "aa" * 32,
            "0x" + "00" * 12 + "2ac836ee061fadf0d94f9a3c3c9f5a021229b80b",
            "0x" + "11" * 32,
            "0x" + "22" * 32,
        ],
        "data": "0x" + "00" * 28 + "ab608060",
        "slot": "0x" + "44" * 32,
        "word": "0x" + "00" * 20 + "ab608060" + "00" * 7 + "5a",
        "approved": 90,
    }
    RECORD = {
        "address": "0x9636A7BD8Fa653d9CB1A718B7CccEeb97215603e",
        "codeHash": live_check.code_hash("0x6080"),
        "deployment": {"factory": "0x4e59b44847b379578588920cA78FbF26c0B4956C"},
        "testCalls": {"calls": [CALL]},
    }

    @staticmethod
    def fake(
        code: str,
        factory_ok: bool = True,
        block: int = 100,
        seen: list | None = None,
        chain: int = 11155111,
        singleton: str = SINGLETON,
        safe_returns: str = TRUE,
        changed: dict | None = None,
        record: dict | None = None,
    ):
        """An endpoint of the network with this chain ID. It holds each test call as the record
        lists it, apart from the fields in changed."""
        record = record or LiveCheckTest.RECORD

        def held(key: str, value: str) -> dict:
            entry = next(entry for entry in live_check.recorded_calls(record) if entry[key] == value)
            return {**entry, **(changed or {})}

        def call(method: str, params: list):
            if seen is not None:
                seen.append((method, params))
            if method == "eth_chainId":
                return hex(chain)
            if method == "eth_blockNumber":
                return hex(block)
            if method == "eth_getBlockByNumber":
                return {"number": params[0], "hash": live_check.keccak256(f"{chain} {params[0]}".encode())}
            if method == "eth_getCode":
                if params[0] == record["deployment"]["factory"]:
                    return "0xfeed" if factory_ok else "0xbad0"
                if params[0] == live_check.SAFE_SINGLETON:
                    return singleton
                return code
            if method == "eth_estimateGas":
                return hex(21000 if params[0].get("data") is None else 48000)
            if method == "eth_getTransactionReceipt":
                entry = held("transaction", params[0])
                # A Safe's receipt also holds the Safe's own log, which is not the contract's.
                other = {"address": live_check.SAFE.lower(), "topics": ["0x" + "ee" * 32], "data": "0x"}
                return {"logs": [{"address": record["address"].lower(), "topics": entry["topics"], "data": entry["data"]}, other]}
            if method == "eth_getStorageAt":
                return held("slot", params[1])["word"]
            if method == "eth_call":
                if params[0]["to"] == live_check.SAFE:
                    return safe_returns
                # Several Safes approve the same example on the same network.
                query = params[0]["data"]
                entry = next(
                    item for item in live_check.recorded_calls(record)
                    if query == "0x8286808f" + live_check.pad(item["wallet"]) + item["networkId"][2:] + item["changeId"][2:]
                )
                return "0x" + live_check.pad((changed or {}).get("approved", entry["approved"]))
            raise AssertionError(method)

        return call

    def setUp(self) -> None:
        self.saved = live_check.FACTORY_CODE_HASH, live_check.SAFE_SINGLETON_CODE_HASH
        live_check.FACTORY_CODE_HASH = live_check.code_hash("0xfeed")
        live_check.SAFE_SINGLETON_CODE_HASH = live_check.code_hash(self.SINGLETON)

    def tearDown(self) -> None:
        live_check.FACTORY_CODE_HASH, live_check.SAFE_SINGLETON_CODE_HASH = self.saved

    def test_the_recorded_code_on_sepolia_and_none_on_mainnet_pass(self) -> None:
        sepolia, mainnet, found = live_check.run(self.RECORD, self.fake("0x6080"), self.fake("0x", chain=1))
        self.assertEqual(found, [])
        self.assertIsNone(mainnet["codeHash"])
        self.assertEqual(set(mainnet["estimates"]), {"approveTransaction", "approveValidatorKeys", "approveProposal", "safeTransaction"})
        self.assertIn("no code (not deployed)", live_check.table(sepolia, mainnet))

    def test_only_errors_that_can_pass_are_retried(self) -> None:
        self.assertTrue(live_check.retryable({"error": "timed out", "transient": True}))
        self.assertTrue(live_check.retryable({"error": {"code": -32000, "message": "header not found"}}))
        self.assertTrue(live_check.retryable({"error": {"code": -32000, "message": "unknown block"}}))
        self.assertFalse(live_check.retryable({"error": "HTTP 403", "transient": False}))
        self.assertFalse(live_check.retryable({"error": {"code": -32602, "message": "invalid params"}}))

    def endpoint_with_status(self, status: int) -> tuple[list, BaseException | None]:
        """Run the real endpoint() against a urlopen that always answers with an HTTP status."""
        import urllib.error
        from unittest import mock

        calls: list = []

        def answer(request, timeout):
            calls.append(request)
            raise urllib.error.HTTPError("http://example.invalid", status, "status", None, None)

        raised = None
        with mock.patch.object(live_check.urllib.request, "urlopen", answer), mock.patch.object(live_check.time, "sleep", lambda _: None):
            try:
                live_check.endpoint("http://example.invalid")("eth_blockNumber", [])
            except live_check.EndpointError as error:
                raised = error
        return calls, raised

    def test_an_http_403_is_not_sent_again(self) -> None:
        calls, raised = self.endpoint_with_status(403)
        self.assertEqual(len(calls), 1)
        self.assertIn("HTTP 403", str(raised))

    def test_an_http_503_is_sent_again(self) -> None:
        calls, raised = self.endpoint_with_status(503)
        self.assertEqual(len(calls), 3)
        self.assertIn("HTTP 503", str(raised))

    def test_the_mainnet_override_is_the_code_whose_hash_was_checked(self) -> None:
        seen: list = []
        live_check.run(self.RECORD, self.fake("0x6080", seen=seen), self.fake("0x", chain=1))
        reads = [p for m, p in seen if m == "eth_getCode" and p[0] == self.RECORD["address"]]
        self.assertEqual(len(reads), 1)

    def test_the_same_code_on_mainnet_passes(self) -> None:
        self.assertEqual(live_check.run(self.RECORD, self.fake("0x6080"), self.fake("0x6080", chain=1))[2], [])

    def test_other_code_on_sepolia_fails_before_mainnet_is_read(self) -> None:
        seen: list = []
        _, mainnet, found = live_check.run(self.RECORD, self.fake("0x6081"), self.fake("0x", chain=1, seen=seen))
        self.assertEqual(len(found), 1)
        self.assertIn("Sepolia", found[0])
        self.assertEqual((mainnet, seen), ({}, []))

    def test_other_code_on_mainnet_fails(self) -> None:
        found = live_check.run(self.RECORD, self.fake("0x6080"), self.fake("0x6081", chain=1))[2]
        self.assertTrue(any(line.startswith("mainnet") for line in found))

    def test_a_wrong_factory_fails(self) -> None:
        found = live_check.run(self.RECORD, self.fake("0x6080"), self.fake("0x", chain=1, factory_ok=False))[2]
        self.assertTrue(any("CREATE2 deployer" in line for line in found))

    def test_mainnet_estimates_carry_the_sepolia_code_as_an_override(self) -> None:
        seen: list = []
        live_check.run(self.RECORD, self.fake("0x6080"), self.fake("0x", chain=1, seen=seen))
        overrides = [p[2] for m, p in seen if m == "eth_estimateGas" and len(p) == 3]
        self.assertEqual(overrides[:3], [{self.RECORD["address"]: {"code": "0x6080"}}] * 3)
        self.assertEqual(overrides[3][self.RECORD["address"]], {"code": "0x6080"})
        self.assertEqual(overrides[3][live_check.SAFE]["code"], live_check.SAFE_PROXY_CODE)

    def test_the_safe_transaction_is_encoded_as_abi_encode_gives_it(self) -> None:
        inner = "0x" + "ab" * 68
        data = live_check.exec_transaction(self.RECORD["address"], inner)
        words = [data[10 + 64 * i : 74 + 64 * i] for i in range((len(data) - 10) // 64)]
        self.assertEqual(data[:10], "0x6a761202")
        self.assertEqual(int(words[0], 16), int(self.RECORD["address"], 16))
        self.assertEqual(int(words[2], 16), 320)  # data's offset, after ten head words
        self.assertEqual(int(words[9], 16), 320 + 32 + 96)  # the signature's offset
        self.assertEqual(int(words[10], 16), 68)
        self.assertEqual(int(words[14], 16), 65)
        self.assertEqual(int(words[15], 16), int(live_check.SAFE_OWNER, 16))  # r: the owner
        self.assertEqual(words[16], "0" * 64)  # s: 0
        self.assertEqual(words[17][:2], "01")  # v: 1, the sender is the owner

    def test_the_safe_s_storage_is_a_one_of_one_safe_with_nonce_1(self) -> None:
        state = live_check.safe_state()
        word = lambda n: "0x" + live_check.pad(n)  # noqa: E731
        self.assertEqual(state[word(0)], word(int(live_check.SAFE_SINGLETON, 16)))
        self.assertEqual(state[live_check.mapping_slot("0x1", 2)], word(int(live_check.SAFE_OWNER, 16)))
        self.assertEqual(state[live_check.mapping_slot(live_check.SAFE_OWNER, 2)], word(1))
        self.assertEqual((state[word(3)], state[word(4)], state[word(5)]), (word(1), word(1), word(1)))

    def test_arguments_are_never_zero_and_change_with_the_block(self) -> None:
        a = live_check.calldata("approveProposal(bytes32,bytes32)", 2, 1)
        b = live_check.calldata("approveProposal(bytes32,bytes32)", 2, 2)
        self.assertEqual(len(a), 2 + 8 + 2 * 64)
        self.assertNotEqual(a, b)
        self.assertNotIn("0" * 64, [a[10:74], a[74:138]])

    def test_the_selectors_are_the_snapshot_abi_s(self) -> None:
        abi = (pathlib.Path(__file__).resolve().parent.parent / "test" / "snapshots" / "Approvals.abi.json").read_text(encoding="utf-8")
        for signature in [signature for _, signature, _ in live_check.CALLS] + [live_check.APPROVED]:
            self.assertIn(live_check.selector(signature), abi)

    def test_a_sepolia_endpoint_with_another_chain_id_fails_and_is_read_no_further(self) -> None:
        seen: list = []
        mainnet_seen: list = []
        sepolia_call = self.fake("0x6080", chain=1, seen=seen)
        sepolia, mainnet, found = live_check.run(self.RECORD, sepolia_call, self.fake("0x", chain=1, seen=mainnet_seen))
        self.assertEqual(found, ["Sepolia: the endpoint's chain ID is 1, not 11155111; nothing else was read from it"])
        self.assertEqual([method for method, _ in seen], ["eth_chainId"])
        self.assertEqual(sepolia, {"network": "Sepolia", "chainId": 1})
        self.assertEqual((mainnet, mainnet_seen), ({}, []))

    def test_a_mainnet_endpoint_with_another_chain_id_fails_and_is_read_no_further(self) -> None:
        seen: list = []
        _, mainnet, found = live_check.run(self.RECORD, self.fake("0x6080"), self.fake("0x", chain=17000, seen=seen))
        self.assertEqual(found, ["mainnet: the endpoint's chain ID is 17000, not 1; nothing else was read from it"])
        self.assertEqual([method for method, _ in seen], ["eth_chainId"])
        self.assertEqual(mainnet, {"network": "mainnet", "chainId": 17000})

    def test_two_endpoints_that_both_answer_as_sepolia_fail(self) -> None:
        # Mainnet may hold the build's code, so only the chain ID tells these readings from mainnet's.
        seen: list = []
        found = live_check.run(self.RECORD, self.fake("0x6080"), self.fake("0x6080", seen=seen))[2]
        self.assertEqual(found, ["mainnet: the endpoint's chain ID is 11155111, not 1; nothing else was read from it"])
        self.assertEqual([method for method, _ in seen], ["eth_chainId"])

    def test_each_network_s_block_number_and_hash_are_read_and_printed(self) -> None:
        seen: list = []
        sepolia, mainnet, found = live_check.run(self.RECORD, self.fake("0x6080", seen=seen), self.fake("0x", chain=1, block=200))
        self.assertEqual(found, [])
        self.assertEqual((sepolia["chainId"], sepolia["block"]), (11155111, 98))
        self.assertEqual((mainnet["chainId"], mainnet["block"]), (1, 198))
        self.assertEqual(sepolia["blockHash"], live_check.keccak256(b"11155111 0x62"))
        self.assertEqual(mainnet["blockHash"], live_check.keccak256(b"1 0xc6"))
        # The header is read at the block the code and the estimates are read at.
        self.assertEqual([params for method, params in seen if method == "eth_getBlockByNumber"], [["0x62", False]])
        self.assertEqual({params[1] for method, params in seen if method in ("eth_getCode", "eth_estimateGas")}, {"0x62"})
        text = live_check.table(sepolia, mainnet)
        self.assertIn("| Chain ID | 11155111 | 1 |", text)
        self.assertIn("| Block | 98 | 198 |", text)
        self.assertIn(f"| Block hash | `{sepolia['blockHash']}` | `{mainnet['blockHash']}` |", text)

    def test_a_block_the_endpoint_does_not_have_is_an_endpoint_error(self) -> None:
        inner = self.fake("0x6080")

        def call(method: str, params: list):
            return None if method == "eth_getBlockByNumber" else inner(method, params)

        with self.assertRaises(live_check.EndpointError):
            live_check.run(self.RECORD, call, self.fake("0x", chain=1))

    def test_a_wrong_singleton_fails_and_no_safe_transaction_is_estimated(self) -> None:
        for side, singleton in (("Sepolia", "0xbad1"), ("Sepolia", "0x"), ("mainnet", "0xbad1"), ("mainnet", "0x")):
            with self.subTest(side=side, singleton=singleton):
                seen: list = []
                wrong = {"singleton": singleton, "seen": seen}
                sepolia_call = self.fake("0x6080", **(wrong if side == "Sepolia" else {}))
                mainnet_call = self.fake("0x", chain=1, **(wrong if side == "mainnet" else {}))
                sepolia, mainnet, found = live_check.run(self.RECORD, sepolia_call, mainnet_call)
                self.assertEqual(len(found), 1)
                self.assertTrue(found[0].startswith(f"{side}: the code at the Safe singleton {live_check.SAFE_SINGLETON} hashes to"))
                self.assertIn("no Safe transaction was estimated", found[0])
                to_safe = [m for m, p in seen if m in ("eth_estimateGas", "eth_call") and p[0].get("to") == live_check.SAFE]
                self.assertEqual(to_safe, [])
                self.assertNotIn("safeTransaction", (sepolia if side == "Sepolia" else mainnet)["estimates"])

    def test_the_singleton_is_read_at_the_address_the_safe_s_storage_names(self) -> None:
        seen: list = []
        live_check.run(self.RECORD, self.fake("0x6080", seen=seen), self.fake("0x", chain=1))
        methods = [method for method, _ in seen]
        self.assertIn(("eth_getCode", [live_check.SAFE_SINGLETON, "0x62"]), seen)
        self.assertEqual(int(live_check.safe_state()["0x" + live_check.pad(0)], 16), int(live_check.SAFE_SINGLETON, 16))
        # The singleton's code is read before the Safe transaction is estimated.
        self.assertLess(seen.index(("eth_getCode", [live_check.SAFE_SINGLETON, "0x62"])), len(methods) - 2)
        self.assertEqual(methods[-2:], ["eth_estimateGas", "eth_call"])

    def test_the_safe_transaction_is_called_as_it_is_estimated(self) -> None:
        for chain, code in ((11155111, "0x6080"), (1, "0x")):
            with self.subTest(chain=chain):
                seen: list = []
                sepolia_call = self.fake("0x6080", seen=seen if chain != 1 else None)
                live_check.run(self.RECORD, sepolia_call, self.fake(code, chain=1, seen=seen if chain == 1 else None))
                to_safe = [(m, p) for m, p in seen if m in ("eth_estimateGas", "eth_call") and p[0].get("to") == live_check.SAFE]
                self.assertEqual([method for method, _ in to_safe], ["eth_estimateGas", "eth_call"])
                # The same transaction, block and state override.
                self.assertEqual(to_safe[0][1], to_safe[1][1])
                self.assertEqual(to_safe[1][1][2][live_check.SAFE]["code"], live_check.SAFE_PROXY_CODE)

    def test_a_safe_transaction_that_does_not_return_true_fails(self) -> None:
        two_words = self.TRUE + "00" * 32
        for side, returned in (("Sepolia", self.FALSE), ("Sepolia", "0x"), ("Sepolia", two_words), ("mainnet", self.FALSE)):
            with self.subTest(side=side, returned=returned):
                sepolia_call = self.fake("0x6080", **({"safe_returns": returned} if side == "Sepolia" else {}))
                mainnet_call = self.fake("0x", chain=1, **({"safe_returns": returned} if side == "mainnet" else {}))
                found = live_check.run(self.RECORD, sepolia_call, mainnet_call)[2]
                message = f"{side}: the Safe transaction, made as a call, returned {returned}, not true; its estimate is not reported"
                self.assertEqual(found, [message])

    def main_with(self, sepolia_call, mainnet_call) -> tuple[int, str, dict | None]:
        """Run main() on the fixture record and two fake endpoints. Returns the exit code, what it
        printed, and the JSON it wrote, if it wrote any."""
        import contextlib
        import io
        import json
        from unittest import mock

        calls = {"sepolia": sepolia_call, "mainnet": mainnet_call}
        printed = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp:
            record = pathlib.Path(tmp) / "record.json"
            record.write_text(json.dumps(self.RECORD), encoding="utf-8")
            out = pathlib.Path(tmp) / "readings.json"
            with (
                mock.patch.object(live_check, "RECORD", record),
                mock.patch.object(live_check, "endpoint", calls.__getitem__),
                mock.patch.dict(live_check.os.environ),
                contextlib.redirect_stdout(printed),
                contextlib.redirect_stderr(printed),
            ):
                live_check.os.environ.pop("GITHUB_STEP_SUMMARY", None)
                live_check.os.environ.pop("SEPOLIA_RECEIPTS_RPC_URL", None)
                code = live_check.main(["--sepolia-rpc", "sepolia", "--mainnet-rpc", "mainnet", "--json", str(out)])
            written = json.loads(out.read_text(encoding="utf-8")) if out.exists() else None
        return code, printed.getvalue(), written

    def test_main_prints_the_table_and_writes_each_block_s_number_and_hash(self) -> None:
        code, printed, written = self.main_with(self.fake("0x6080"), self.fake("0x", chain=1, block=200))
        self.assertEqual(code, 0)
        self.assertTrue(printed.startswith("| | Sepolia | Ethereum mainnet |"))
        self.assertEqual((written["sepolia"]["chainId"], written["sepolia"]["block"]), (11155111, 98))
        self.assertEqual((written["mainnet"]["chainId"], written["mainnet"]["block"]), (1, 198))
        self.assertEqual(written["sepolia"]["blockHash"], live_check.keccak256(b"11155111 0x62"))
        self.assertEqual(written["mainnet"]["blockHash"], live_check.keccak256(b"1 0xc6"))
        self.assertEqual(written["mainnet"]["safeTransactionReturn"], self.TRUE)
        self.assertEqual(written["sepolia"]["testCalls"][0]["approved"], 90)

    def test_main_prints_no_table_and_writes_nothing_when_a_check_fails(self) -> None:
        code, printed, written = self.main_with(self.fake("0x6080"), self.fake("0x", chain=1, safe_returns=self.FALSE))
        self.assertEqual(code, 1)
        message = f"mainnet: the Safe transaction, made as a call, returned {self.FALSE}, not true; its estimate is not reported"
        self.assertEqual(printed, f"live_check: {message}\n")
        self.assertIsNone(written)

    def test_a_recorded_test_call_takes_one_receipt_one_storage_read_and_one_call(self) -> None:
        seen: list = []
        sepolia, mainnet, found = live_check.run(self.RECORD, self.fake("0x6080", seen=seen), self.fake("0x", chain=1))
        self.assertEqual(found, [])
        entry, address = self.CALL, self.RECORD["address"]
        query = "0x8286808f" + live_check.pad(entry["wallet"]) + entry["networkId"][2:] + entry["changeId"][2:]
        self.assertEqual([params for method, params in seen if method == "eth_getTransactionReceipt"], [[entry["transaction"]]])
        self.assertEqual([params for method, params in seen if method == "eth_getStorageAt"], [[address, entry["slot"], "0x62"]])
        calls = [params for method, params in seen if method == "eth_call" and params[0]["to"] == address]
        self.assertEqual(calls, [[{"to": address, "data": query}, "0x62"]])
        # Of the receipt's two logs, the contract's is the one kept.
        log = {"topics": entry["topics"], "data": entry["data"]}
        self.assertEqual(sepolia["testCalls"], [{"transaction": entry["transaction"], "logs": [log], "word": entry["word"], "approved": 90}])
        self.assertEqual(mainnet["testCalls"], [])
        text = live_check.table(sepolia, mainnet)
        self.assertIn("| The record's test calls | 1 read back as recorded", text)
        self.assertIn("| The Safe singleton | Safe v1.4.1's code | Safe v1.4.1's code |", text)
        self.assertIn("| The same Safe transaction, made as a call, returns | true | true |", text)

    def test_a_test_call_that_differs_from_the_record_is_named_before_mainnet_is_read(self) -> None:
        cases = {
            "the log's data is": {"data": "0x" + "00" * 32},
            "the log's topics are": {"topics": self.CALL["topics"][:3] + ["0x" + "23" * 32]},
            "the word at slot": {"word": "0x" + "00" * 31 + "5a"},
            "approved() returns 91, the record says 90": {"approved": 91},
        }
        for message, changed in cases.items():
            with self.subTest(message=message):
                seen: list = []
                _, mainnet, found = live_check.run(self.RECORD, self.fake("0x6080", changed=changed), self.fake("0x", chain=1, seen=seen))
                self.assertEqual(len(found), 1)
                self.assertIn(f"Sepolia: test call {self.CALL['transaction']}: {message}", found[0])
                self.assertEqual((mainnet, seen), ({}, []))

    def test_a_test_call_whose_receipt_does_not_hold_one_log_of_the_contract_is_named(self) -> None:
        inner = self.fake("0x6080")
        log = {"address": self.RECORD["address"], "topics": self.CALL["topics"], "data": self.CALL["data"]}
        for receipt, count in (({"logs": []}, 0), ({"logs": [log, log]}, 2)):
            with self.subTest(receipt=receipt):

                def call(method: str, params: list, receipt=receipt):
                    return receipt if method == "eth_getTransactionReceipt" else inner(method, params)

                found = live_check.run(self.RECORD, call, self.fake("0x", chain=1))[2]
                message = f"its receipt shows {count} logs from the contract, not one"
                self.assertEqual(found, [f"Sepolia: test call {self.CALL['transaction']}: {message}"])

    def test_a_test_call_whose_receipt_is_null_reports_receipt_unavailable(self) -> None:
        from unittest import mock

        inner = self.fake("0x6080")
        null_reply = b'{"jsonrpc": "2.0", "id": 1, "result": null}'

        def answer(request, timeout):
            return io.BytesIO(null_reply)

        rpc = live_check.endpoint("http://example.invalid")

        def call(method: str, params: list):
            if method == "eth_getTransactionReceipt":
                return rpc(method, params)
            return inner(method, params)

        seen: list = []
        with mock.patch.object(live_check.urllib.request, "urlopen", answer):
            sepolia, mainnet, found = live_check.run(self.RECORD, call, self.fake("0x", chain=1, seen=seen))
        self.assertEqual(
            found,
            [f"Sepolia: test call {self.CALL['transaction']}: transaction receipt unavailable from the Sepolia RPC"],
        )
        self.assertIsNone(sepolia["testCalls"][0]["logs"])
        self.assertEqual((mainnet, seen), ({}, []))

    def test_only_null_receipts_use_the_second_sepolia_endpoint(self) -> None:
        from unittest.mock import Mock

        tx = self.CALL["transaction"]
        method = "eth_getTransactionReceipt"
        inner = self.fake("0x6080")
        receipt = dict(inner(method, [tx]), transactionHash=tx, blockHash=self.CALL["blockHash"], status="0x1")

        def missing(name, params):
            return None if name == method else inner(name, params)

        fallback = Mock(side_effect=["0xaa36a7", receipt])
        call = live_check.with_receipt_fallback(missing, fallback, self.RECORD)
        _, _, found = live_check.run(self.RECORD, call, self.fake("0x", chain=1))
        self.assertEqual(found, [])
        self.assertEqual([c.args for c in fallback.call_args_list], [("eth_chainId", []), (method, [tx])])
        for value in [None, {"logs": []}, receipt]:
            fallback = Mock()
            direct = live_check.with_receipt_fallback(lambda m, p: value, fallback, self.RECORD)
            self.assertEqual(direct("eth_blockNumber" if value is None else method, [tx]), value)
            fallback.assert_not_called()

    def test_no_receipt_from_either_provider_still_fails(self) -> None:
        from unittest.mock import Mock

        inner = self.fake("0x6080")

        def primary(method, params):
            return None if method == "eth_getTransactionReceipt" else inner(method, params)

        call = live_check.with_receipt_fallback(primary, Mock(side_effect=["0xaa36a7", None]), self.RECORD)
        _, mainnet, found = live_check.run(self.RECORD, call, self.fake("0x", chain=1))
        self.assertEqual(mainnet, {})
        self.assertIn("transaction receipt unavailable", found[0])

    def test_the_second_endpoint_must_hold_the_recorded_success_on_sepolia(self) -> None:
        from unittest.mock import Mock

        tx = self.CALL["transaction"]
        receipt = {"transactionHash": tx, "blockHash": self.CALL["blockHash"], "status": "0x1"}
        for responses in [["0x1"], ["0xaa36a7", dict(receipt, transactionHash="0xff")],
                          ["0xaa36a7", dict(receipt, blockHash="0xff")], ["0xaa36a7", dict(receipt, status="0x0")]]:
            with self.subTest(responses=responses):
                call = live_check.with_receipt_fallback(lambda m, p: None, Mock(side_effect=responses), self.RECORD)
                with self.assertRaises(live_check.EndpointError):
                    call("eth_getTransactionReceipt", [tx])

    def test_approved_that_returns_no_word_is_named(self) -> None:
        inner = self.fake("0x6080")

        def call(method: str, params: list):
            if method == "eth_call" and params[0]["to"] == self.RECORD["address"]:
                return "0x"
            return inner(method, params)

        found = live_check.run(self.RECORD, call, self.fake("0x", chain=1))[2]
        self.assertEqual(len(found), 1)
        self.assertIn("approved() returns None, the record says 90", found[0])

    def test_a_record_without_test_calls_skips_the_check(self) -> None:
        record = {key: value for key, value in self.RECORD.items() if key != "testCalls"}
        seen: list = []
        sepolia, mainnet, found = live_check.run(record, self.fake("0x6080", seen=seen), self.fake("0x", chain=1))
        self.assertEqual(found, [])
        self.assertEqual(sepolia["testCalls"], [])
        asked = {method for method, params in seen if method != "eth_call" or params[0]["to"] != live_check.SAFE}
        self.assertEqual(asked, {"eth_chainId", "eth_blockNumber", "eth_getBlockByNumber", "eth_getCode", "eth_estimateGas"})
        self.assertNotIn("test calls", live_check.table(sepolia, mainnet))

    def test_the_repository_s_record_reads_back_from_a_network_that_holds_what_it_lists(self) -> None:
        import json

        self.assertEqual(live_check.RECORD.name, "sepolia-v2.json")
        record = json.loads(live_check.RECORD.read_text(encoding="utf-8"))
        self.assertEqual(record["chainId"], live_check.CHAIN_IDS["Sepolia"])
        # The fake holds a short code in place of the build's.
        record["codeHash"] = live_check.code_hash("0x6080")
        sepolia, _, found = live_check.run(record, self.fake("0x6080", record=record), self.fake("0x", chain=1, record=record))
        self.assertEqual(found, [])
        self.assertEqual(len(sepolia["testCalls"]), len(live_check.recorded_calls(record)))


if __name__ == "__main__":
    if sys.argv[1:] == ["--weakened"]:
        weakened_process()
    else:
        unittest.main()
