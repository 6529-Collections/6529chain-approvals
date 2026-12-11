#!/usr/bin/env python3
"""Prove, over every path of the approvals contract's runtime bytecode, that a call is refused for
one of the design's reasons, with that reason's data, or does exactly what the design says.

The Halmos proofs cover the stored word but cannot read logs. This tool runs the runtime itself
symbolically and covers the event and every refusal as well. Calldata, the caller, the caller's
code, the call value, the block number and storage are symbols. Every JUMPI whose condition is not
yet decided on its path forks into both branches, so the explored paths include every feasible
one. A path must end in one of three ways.

It refuses: it ends in REVERT. Then it has decided one of the design's eight reasons to refuse,
it returns that reason's data and it has written nothing.

- Five reasons are Solidity's own and return no data: the call carries value; the calldata is
  shorter than four bytes; the selector is not one of the four; an argument is missing; the
  wallet word of approved() is not an address.
- Three are the contract's, in the order of its source, and each returns its error's selector:
  ADDRESS is not the contract's address, which is a delegatecall (DelegateCallRefused); an
  argument is zero (ZeroArgument); the word at the design's slot is not zero (AlreadyApproved),
  the slot being under root 0 when the caller's code facts are not zero and under root 1 when
  they are. One of the three counts only on a path that decided every earlier test in the call's
  favor, so a call the design refuses for two reasons gets the data of the first.

It records: it runs an approve function and ends in STOP or RETURN. Then it has decided that the
call value is zero, that every argument word is present and nonzero, that ADDRESS is the
contract's own address and that the word at the design's slot is zero, and:

- the path decided whether the caller's code facts are zero, the facts being the low 32 bits of
  EXTCODESIZE(caller) shifted left 24 bits, with the first three bytes of the caller's code below;
- there is exactly one SSTORE, at keccak256(changeId || keccak256(networkId || keccak256(caller ||
  root))), with root 0 when the facts are not zero and 1 when they are, writing the low 64 bits of
  the block number with the facts in the 56 bits above them;
- there is exactly one LOG4, whose data is the facts as one word, with topics Approved's signature
  hash, CALLER, the networkId argument and changeId = keccak256(kind || id), with id =
  keccak256(txId || signersHash) for kind 1 and the digest for kinds 2 and 3;
- no data is returned.

It answers: it runs approved() and ends in RETURN. Then it has decided that the call value is
zero, that all three argument words are present and that the wallet word is an address. It writes
nothing and returns the low 64 bits of the word at the design's slot under root 0 for its
arguments.

No other path may succeed, and each approve function must have a path that records for a caller
with code and one for a caller without. A reason to refuse holds for every call on the path that
decided it. So a call the design takes cannot end on a refusing path, and the path it does end on
records or answers as the design says.

The tool does not price gas. It holds the work of a path to the reviewed runtime's instead.

- A path that records or answers runs exactly as many instructions as the reviewed runtime's
  path: 338 for approveTransaction from a caller with code and 337 from one without, 293 and 292
  for approveValidatorKeys, 298 and 297 for approveProposal, and 142 for approved().
- A path that refuses runs no more than the longest refusal of its function there: 292 for
  approveTransaction, 248 for approveValidatorKeys, 253 for approveProposal, 65 for approved(),
  and 43 where the call reaches no function.
- No path runs more than 400 instructions, which stops the run early on any code.
- Memory stays within its first 512 bytes, where the runtime uses 321.
- A path makes at most one SLOAD, and none after its write. No path ends in INVALID, which takes
  all the gas of a call.

It also refuses code with an opcode outside the reviewed runtime's allowlist, a read of any
account's code but the caller's, a jump to a computed target or to what is no JUMPDEST, memory at
a symbolic offset or length, a loop, or a term of more than 256 parts. A change that needs one of
these fails the proof instead of passing it unseen, and code that asks for more work than the
bounds allow fails it at once instead of exhausting the machine. The counts are the reviewed
runtime's own, so another build of the same source that runs other counts fails until its counts
are read and written here.

Outside the proof: what a call costs in gas. Two kinds of added cost pass.

- Work in a refusing path, up to its function's count. approveTransaction's refusal of a missing
  argument runs 46 instructions, and its count is 292. The refusal of calldata shorter than four
  bytes runs 19, and its count is 43: a runtime in which it first hashes 512 bytes six times
  passes, and so does one in which it first reads a storage slot.
- A dearer instruction in place of a cheaper one, on any path. The counts hold how many
  instructions a path runs, and not what each costs. After the one SSTORE and the one LOG4 of a
  path that records, the dearest instructions the tool allows are a path's one SLOAD, 2,100 gas
  at today's prices for a slot the transaction has not read, and a KECCAK256 of 512 bytes, 126
  gas and at most 48 more for memory the call has not yet paid for.

Also outside: the EVM's own rules, by which a call sent with too little gas fails on any contract,
and so does an approve call made inside a STATICCALL; and the tool's model of the opcodes it
allows, which is this repository's own.

The tool does not check that the conditions of a path can hold together, so a symbolic path may
be one that no call can take. It is held to the same proof: a refusal that no call reaches fails
it unless it has one of the design's reasons. And a function whose only path no call can take
would pass it, so the tool also runs the runtime on concrete calls, the witnesses. Each approve
function, from a caller with no code, with a contract's code, with an EIP-7702 delegation, with
one byte of code, with 171 bytes of code, the length of a Safe v1.4.1 proxy, and with 24,576
bytes, the most code EIP-170 lets an account hold, in block 21,000,000 and in block 2**64 - 1,
stores exactly the design's word, logs exactly the design's event and returns nothing. approved() returns the block number of a call made with code and zero
for one made without. And for each of the eight reasons, calls the design refuses for it fail
with that reason's data: a repeat, a zero in each argument, a call with value to each of the four
functions, a call at another address, a call without its last byte, a wallet word with a bit
above its low 160, three bytes of calldata and a fifth selector.

Usage:
    python tools/prove_runtime.py                       # the build in out/, at the CREATE2 address
    python tools/prove_runtime.py --code-file FILE --address ADDRESS
    python tools/prove_runtime.py --rpc URL --address ADDRESS

Exits 0 when the proof holds and 1 with each failure otherwise.
"""

from __future__ import annotations

import argparse
import functools
import json
import pathlib
import re
import sys
from dataclasses import dataclass, field

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import snapshots  # noqa: E402


@functools.lru_cache(maxsize=4096)
def keccak256(data: bytes) -> str:
    """snapshots.keccak256, with each answer kept: that function is written in Python, and the
    concrete calls hash the same few words many times."""
    return snapshots.keccak256(data)


M256 = (1 << 256) - 1
MASK32 = (1 << 32) - 1
MASK64 = (1 << 64) - 1
MASK160 = (1 << 160) - 1
# keccak256("Approved(address,bytes32,bytes32,uint56)")
APPROVED_TOPIC = 0x7AC92B0F559EA0DBFD17748C95DF7AEEC26AD0772A534A01ED73FB3266D76768
SELECTOR = ("shr", 224, ("cd", 0))
APPROVE = {
    0x766198C1: ("approveTransaction", 1),
    0xCDE40BC4: ("approveValidatorKeys", 2),
    0xDE5D6BBC: ("approveProposal", 3),
}
GETTER = 0x8286808F  # approved(address,bytes32,bytes32)
# The design's eight reasons to refuse a call, in the order it tests them. The first five are
# Solidity's own and return no data: its code for a function that takes no ether, for a call
# that names no function, and for arguments that do not decode. The last three are the
# contract's, and each returns its error's selector.
VALUE = "the call carries value"
SHORT = "the calldata is shorter than four bytes"
UNKNOWN = "the selector is not one of the four"
MISSING = "an argument is missing"
DIRTY = "the wallet word is not an address"
DELEGATECALL = "ADDRESS is not the contract's address"
ZERO = "an argument is zero"
REPEAT = "the word at the design's slot is not zero"
ERRORS = {DELEGATECALL: "DelegateCallRefused()", ZERO: "ZeroArgument()", REPEAT: "AlreadyApproved()"}
# Each reason -> the revert data the design returns for it.
REVERT_DATA = {
    reason: bytes.fromhex(keccak256(ERRORS[reason].encode())[2:10]) if reason in ERRORS else b""
    for reason in (VALUE, SHORT, UNKNOWN, MISSING, DIRTY, DELEGATECALL, ZERO, REPEAT)
}
CALLER, ADDRESS, CALLVALUE, NUMBER = ("caller",), ("address",), ("callvalue",), ("number",)
# The length of the caller's code, and the first 32 bytes of that code with zeros past its end.
CODESIZE, CODEHEAD = ("extcodesize",), ("extcode",)
# Width in bits of the symbols that have one; any other symbol may use all 256 bits.
WIDTH = {CALLER: 160, ADDRESS: 160, SELECTOR: 32}
NAMES = {
    0x00: "STOP", 0x01: "ADD", 0x03: "SUB", 0x10: "LT", 0x12: "SLT", 0x14: "EQ", 0x15: "ISZERO",
    0x16: "AND", 0x17: "OR", 0x19: "NOT", 0x1B: "SHL", 0x1C: "SHR", 0x20: "KECCAK256",
    0x30: "ADDRESS", 0x33: "CALLER", 0x34: "CALLVALUE", 0x35: "CALLDATALOAD", 0x36: "CALLDATASIZE",
    0x3B: "EXTCODESIZE", 0x3C: "EXTCODECOPY", 0x43: "NUMBER", 0x50: "POP", 0x51: "MLOAD", 0x52: "MSTORE", 0x54: "SLOAD", 0x55: "SSTORE",
    0x56: "JUMP", 0x57: "JUMPI", 0x5B: "JUMPDEST", 0xA4: "LOG4", 0xF3: "RETURN", 0xFD: "REVERT",
    0xFE: "INVALID",
}
# The bounds on the whole symbolic run: paths left open while another runs, visits a path makes
# to one instruction, and instructions over all paths. The reviewed runtime leaves 7 paths open
# at most, and runs 1,590 instructions over its 31 paths.
MAX_PATHS = 16
MAX_VISITS = 4
MAX_STEPS = 20_000
# The bounds on one path, symbolic or concrete. The tool does not price gas. These hold a path's
# work near the reviewed runtime's instead, and they keep the tool's own work small on any code,
# so that code which asks for more fails the proof and does not exhaust the machine.
# Instructions: no path may run more than this, which stops the run early on any code. The
# reviewed runtime's longest path, approveTransaction recording for a caller with code, runs 338.
MAX_PATH_STEPS = 400
# Within that, each path is held to the reviewed runtime's own count of instructions. How a path
# ends: it records, for a caller with code or for one without; it answers; or it refuses.
WITH_CODE, WITHOUT_CODE = "records for a caller with code", "records for a caller without code"
ANSWERS, REFUSES = "answers", "refuses"
NO_FUNCTION = "no function"
# (function, how the path ends) -> the instructions the reviewed runtime's path runs. A path
# that records or answers must run exactly as many. A path that refuses may run as many as the
# longest refusal of its function, which is given here: the refusal of a repeat by a caller with
# code for an approve function, of a wallet word that is not an address for approved(), and of
# an unknown selector for a call that reaches no function.
STEPS = {
    ("approveTransaction", WITH_CODE): 338, ("approveTransaction", WITHOUT_CODE): 337,
    ("approveValidatorKeys", WITH_CODE): 293, ("approveValidatorKeys", WITHOUT_CODE): 292,
    ("approveProposal", WITH_CODE): 298, ("approveProposal", WITHOUT_CODE): 297,
    ("approved", ANSWERS): 142,
    ("approveTransaction", REFUSES): 292, ("approveValidatorKeys", REFUSES): 248, ("approveProposal", REFUSES): 253,
    ("approved", REFUSES): 65, (NO_FUNCTION, REFUSES): 43,
}
# Memory, in bytes from offset 0: the reviewed runtime's highest byte is at offset 320, the last
# of the word it logs or reverts with after approveTransaction's two hashes, so it uses 321.
MAX_MEMORY = 512
# The tuples in one term. A term that uses another twice doubles in size, and the tool prints
# terms to order them, so forty such steps would ask for a string no machine holds. The reviewed
# runtime's largest term, a storage slot, has 26.
MAX_TERM = 256
# The opcodes that build a term from the terms they pop.
BUILDS = (0x01, 0x03, 0x10, 0x12, 0x14, 0x15, 0x16, 0x17, 0x19, 0x1B, 0x1C, 0x20, 0x51, 0x54)


class Unsupported(Exception):
    """The code does something the prover does not model, so it cannot prove anything about it."""


# ---- The code ----


def code_region(runtime: bytes) -> bytes:
    """The runtime without its CBOR metadata, whose length is in its last two bytes."""
    return runtime[: len(runtime) - 2 - int.from_bytes(runtime[-2:], "big")]


def instructions(code: bytes) -> list[tuple[int, int, int | None]]:
    """(pc, opcode, immediate) for each instruction of the code region."""
    out, pc = [], 0
    while pc < len(code):
        op = code[pc]
        if 0x60 <= op <= 0x7F:
            n = op - 0x5F
            out.append((pc, op, int.from_bytes(code[pc + 1 : pc + 1 + n].ljust(n, b"\0"), "big")))
            pc += 1 + n
        else:
            out.append((pc, op, 0 if op == 0x5F else None))
            pc += 1
    return out


# ---- Values: an int is concrete; a tuple is a symbolic term ----


def width(t) -> int:
    if isinstance(t, int):
        return max(t.bit_length(), 1)
    if t[0] == "and" and isinstance(t[2], int):
        return min(width(t[1]), t[2].bit_length())
    if t[0] == "or":
        return max(width(t[1]), width(t[2]))
    if t[0] == "shl" and isinstance(t[1], int):
        return min(width(t[2]) + t[1], 256)
    if t[0] == "mload":
        zeros = next((i for i, x in enumerate(t[1]) if x != 0), 32)
        return max(8 * (32 - zeros), 1)
    return WIDTH.get(t, 256)


def low_ones(mask: int) -> int:
    """n when mask is 2**n - 1, else 0."""
    return mask.bit_length() if mask & (mask + 1) == 0 else 0


def and_(a, b):
    if isinstance(a, int) and isinstance(b, int):
        return a & b
    if isinstance(a, int):
        a, b = b, a
    if isinstance(b, int):
        if b == 0:
            return 0
        if b == M256 or (low_ones(b) and width(a) <= low_ones(b)):
            return a
        if a[0] == "and" and isinstance(a[2], int):
            return and_(a[1], a[2] & b)
        if a[0] == "or":
            return or_(and_(a[1], b), and_(a[2], b))
        if a[0] == "shl" and isinstance(a[1], int):
            # (x << n) & b is (x & (b >> n)) << n: the low n bits are zero on both sides.
            inner = and_(a[2], b >> a[1])
            return 0 if inner == 0 else ("shl", a[1], inner)
        return ("and", a, b)
    return ("and",) + tuple(sorted((a, b), key=repr))


def or_(a, b):
    if isinstance(a, int) and isinstance(b, int):
        return a | b
    if a == 0:
        return b
    if b == 0:
        return a
    return ("or",) + tuple(sorted((a, b), key=repr))


def binop(op: int, a, b):
    if isinstance(a, int) and isinstance(b, int):
        if op == 0x01:
            return (a + b) & M256
        if op == 0x03:
            return (a - b) & M256
        if op == 0x10:
            return int(a < b)
        if op == 0x12:
            sa, sb = (a - (1 << 256) if a >> 255 else a), (b - (1 << 256) if b >> 255 else b)
            return int(sa < sb)
        if op == 0x14:
            return int(a == b)
        if op == 0x1B:
            return (b << a) & M256 if a < 256 else 0
        if op == 0x1C:
            # Zero for a shift of 256 bits or more, as in the EVM.
            return b >> a
    if op == 0x16:
        return and_(a, b)
    if op == 0x17:
        return or_(a, b)
    if op == 0x14:
        if a == b:
            return 1
        return ("eq",) + tuple(sorted((a, b), key=repr))
    if op == 0x01 and b == 0:
        return a
    if op == 0x01 and a == 0:
        return b
    if op == 0x03 and b == 0:
        return a
    if op == 0x1C and isinstance(a, int) and a % 8 == 0 and isinstance(b, tuple) and b[0] == "mload":
        # A shift right by whole bytes keeps the word's leading bytes, with zeros before them.
        n = min(a // 8, 32)
        return word_of((0,) * n + tuple(b[1][: 32 - n]))
    return ({0x01: "add", 0x03: "sub", 0x10: "lt", 0x12: "slt", 0x1B: "shl", 0x1C: "shr"}[op], a, b)


def keccak_term(memory: list) -> int | tuple:
    """keccak256 of memory bytes. Concrete bytes hash; otherwise a term whose segments merge runs
    of concrete bytes and whole or partial words of one term, so two equal byte strings always
    give the same term."""
    if all(isinstance(x, int) for x in memory):
        return int(keccak256(bytes(memory)), 16)
    segments: list = []
    for x in memory:
        last = segments[-1] if segments else None
        if isinstance(x, int):
            if last and last[0] == "c":
                segments[-1] = ("c", last[1] + bytes([x]))
            else:
                segments.append(("c", bytes([x])))
        else:
            _, term, i = x
            if last and last[0] == "p" and last[1] == term and last[3] == i:
                segments[-1] = ("p", term, last[2], i + 1)
            else:
                segments.append(("p", term, i, i + 1))
    segments = [("w", s[1]) if s[0] == "p" and (s[2], s[3]) == (0, 32) else s for s in segments]
    return ("keccak", tuple(segments))


def word_bytes(value) -> list:
    """The 32 memory bytes of a word, as MSTORE writes it."""
    if isinstance(value, int):
        return list(value.to_bytes(32, "big"))
    return [("b", value, i) for i in range(32)]


def word_of(data):
    """The word that 32 memory bytes make: a number, the term whose bytes they are in order, or an
    mload term over the bytes."""
    data = tuple(data)
    if all(isinstance(x, int) for x in data):
        return int.from_bytes(bytes(data), "big")
    if all(isinstance(x, tuple) and x[1] == data[0][1] and x[2] == i for i, x in enumerate(data)):
        return data[0][1]
    return ("mload", data)


def substitute(term, old, new):
    """term with every occurrence of old replaced by new."""
    if term == old:
        return new
    if isinstance(term, tuple):
        return tuple(substitute(x, old, new) for x in term)
    return term


def parts(term, limit: int) -> int:
    """How many tuples a term is made of, counted as far as limit + 1. A term that uses another
    twice holds it once and counts it twice, so the count stops there and does not walk a term
    too large to walk."""
    count, todo = 0, [term]
    while todo and count <= limit:
        term = todo.pop()
        if isinstance(term, tuple):
            count += 1
            todo.extend(term)
    return count


# ---- The design's terms ----

# CALLDATASIZE < 4: the call names no function.
SHORT_CALLDATA = binop(0x10, ("cdsize",), 4)
# The wallet word of approved() has no bit above its low 160.
WALLET_IS_ADDRESS = binop(0x14, and_(("cd", 4), MASK160), ("cd", 4))


def argument_words(selector: int) -> int:
    """How many argument words the function with this selector takes."""
    return 3 if selector == GETTER or APPROVE[selector][1] == 1 else 2


def missing_argument(words: int):
    """The calldata after the selector is shorter than `words` words, as a signed comparison."""
    return binop(0x12, binop(0x03, ("cdsize",), 4), 32 * words)


def design_change_id(kind: int):
    if kind == 1:
        id_ = keccak_term(word_bytes(("cd", 36)) + word_bytes(("cd", 68)))
    else:
        id_ = ("cd", 36)
    return keccak_term([kind] + word_bytes(id_))


def design_facts():
    """The caller's code facts: the low 32 bits of its code's length, shifted left 24 bits, with
    the code's first three bytes below them."""
    prefix = ("mload", (0,) * 29 + tuple(("b", CODEHEAD, i) for i in range(3)))
    return or_(("shl", 24, and_(CODESIZE, MASK32)), prefix)


def design_slot(change_id, root: int):
    outer = keccak_term(word_bytes(CALLER) + word_bytes(root))
    middle = keccak_term(word_bytes(("cd", 4)) + word_bytes(outer))
    return keccak_term(word_bytes(change_id) + word_bytes(middle))


# ---- Execution ----


@dataclass
class Path:
    pc: int = 0
    stack: list = field(default_factory=list)
    memory: dict = field(default_factory=dict)
    # A condition term -> whether it held, for each JUMPI this path decided.
    decided: dict = field(default_factory=dict)
    # A term -> the constant an EQ that held on this path pinned it to.
    pinned: dict = field(default_factory=dict)
    stores: list = field(default_factory=list)
    logs: list = field(default_factory=list)
    visits: dict = field(default_factory=dict)
    # The bytes RETURN returned, when the path ends in RETURN.
    returned: list | None = None
    # The instructions run and the SLOADs made since the call began, and the end of the highest
    # memory byte read or written.
    steps: int = 0
    sloads: int = 0
    memory_end: int = 0

    def fork(self) -> "Path":
        return Path(self.pc, list(self.stack), dict(self.memory), dict(self.decided), dict(self.pinned),
                    list(self.stores), list(self.logs), dict(self.visits), None,
                    self.steps, self.sloads, self.memory_end)

    def pop(self):
        if not self.stack:
            raise Unsupported(f"stack underflow at pc {self.pc:#x}")
        return self.stack.pop()

    def span(self, offset, length) -> range:
        """The memory bytes offset to offset + length, which must be constants within the bound.
        The check comes before anything of that length is built. No bytes are no memory at all,
        whatever the offset, as in the EVM."""
        if length == 0:
            return range(0)
        if not isinstance(offset, int) or not isinstance(length, int):
            raise Unsupported(f"memory at a symbolic offset or length at pc {self.pc:#x}")
        if offset + length > MAX_MEMORY:
            raise Unsupported(f"memory past its first {MAX_MEMORY} bytes at pc {self.pc:#x}")
        self.memory_end = max(self.memory_end, offset + length)
        return range(offset, offset + length)

    def read(self, offset, length) -> list:
        return [self.memory.get(i, 0) for i in self.span(offset, length)]

    def write(self, offset, data: list) -> None:
        for i, x in zip(self.span(offset, len(data)), data):
            self.memory[i] = x


def base(cond):
    """(term, truth of cond when term is true) with ISZERO layers peeled off."""
    truth = True
    while isinstance(cond, tuple) and cond[0] == "iszero":
        cond, truth = cond[1], not truth
    return cond, truth


def evaluate(path: Path, cond):
    """True, False, or None when the path has not decided cond."""
    term, truth = base(cond)
    if isinstance(term, int):
        return (term != 0) == truth
    if term in path.decided:
        return path.decided[term] == truth
    if term[0] == "eq":
        a, b = term[1], term[2]
        for x, c in ((a, b), (b, a)):
            if isinstance(c, int) and x in path.pinned:
                return (path.pinned[x] == c) == truth
    return None


def known_zero(path: Path, term):
    """True when the path decided term is zero, False when it decided it is not, else None."""
    return evaluate(path, ("iszero", term))


def decide(path: Path, cond, holds: bool) -> None:
    term, truth = base(cond)
    path.decided[term] = holds == truth
    if path.decided[term] and isinstance(term, tuple) and term[0] == "eq":
        a, b = term[1], term[2]
        if isinstance(b, int):
            path.pinned[a] = b
        elif isinstance(a, int):
            path.pinned[b] = a


@dataclass
class Result:
    paths: int = 0
    reverted: int = 0
    succeeded: dict = field(default_factory=dict)
    failures: list = field(default_factory=list)
    # (approve selector, mapping root) for each path that records an approval.
    recorded: set = field(default_factory=set)
    # A reason of the design -> how many paths refuse for it.
    refused: dict = field(default_factory=dict)
    # Over all paths: the most instructions one runs, and the end of the highest memory byte.
    longest: int = 0
    memory_end: int = 0
    # The most paths left open while another ran.
    open: int = 0
    # (function, how the path ends, its instructions, the pc of its last one) for each path that
    # refuses, answers, or records for a caller whose code facts it decided.
    work: list = field(default_factory=list)


def run(runtime: bytes, address: int) -> Result:
    code = code_region(runtime)
    ops = {pc: (op, imm) for pc, op, imm in instructions(code)}
    jumpdests = {pc for pc, (op, _) in ops.items() if op == 0x5B}
    result = Result()
    work = [Path()]
    steps = 0
    while work:
        path = work.pop()
        while True:
            steps += 1
            if steps > MAX_STEPS:
                raise Unsupported(f"more than {MAX_STEPS:,} instructions over all paths")
            if len(work) > MAX_PATHS:
                raise Unsupported(f"more than {MAX_PATHS} paths left open at pc {path.pc:#x}")
            result.open = max(result.open, len(work))
            path.steps += 1
            if path.steps > MAX_PATH_STEPS:
                raise Unsupported(f"a path of more than {MAX_PATH_STEPS} instructions at pc {path.pc:#x}")
            if path.pc not in ops:
                raise Unsupported(f"execution left the code region at pc {path.pc:#x}")
            path.visits[path.pc] = path.visits.get(path.pc, 0) + 1
            if path.visits[path.pc] > MAX_VISITS:
                raise Unsupported(f"a loop at pc {path.pc:#x}")
            op, imm = ops[path.pc]
            nxt = path.pc + (1 + (op - 0x5F) if 0x60 <= op <= 0x7F else 1)
            if 0x5F <= op <= 0x7F:
                path.stack.append(imm)
            elif 0x80 <= op <= 0x8F:
                n = op - 0x7F
                if len(path.stack) < n:
                    raise Unsupported(f"stack underflow at pc {path.pc:#x}")
                path.stack.append(path.stack[-n])
            elif 0x90 <= op <= 0x9F:
                n = op - 0x8F
                if len(path.stack) < n + 1:
                    raise Unsupported(f"stack underflow at pc {path.pc:#x}")
                path.stack[-1], path.stack[-1 - n] = path.stack[-1 - n], path.stack[-1]
            elif op in (0x01, 0x03, 0x10, 0x12, 0x14, 0x16, 0x17, 0x1B, 0x1C):
                a, b = path.pop(), path.pop()
                path.stack.append(binop(op, a, b))
            elif op == 0x15:
                a = path.pop()
                path.stack.append(int(a == 0) if isinstance(a, int) else ("iszero", a))
            elif op == 0x19:
                a = path.pop()
                path.stack.append(M256 ^ a if isinstance(a, int) else ("not", a))
            elif op == 0x20:
                offset, length = path.pop(), path.pop()
                path.stack.append(keccak_term(path.read(offset, length)))
            elif op == 0x30:
                path.stack.append(ADDRESS)
            elif op == 0x33:
                path.stack.append(CALLER)
            elif op == 0x34:
                path.stack.append(CALLVALUE)
            elif op == 0x35:
                offset = path.pop()
                if not isinstance(offset, int):
                    raise Unsupported(f"CALLDATALOAD at a symbolic offset at pc {path.pc:#x}")
                path.stack.append(("cd", offset))
            elif op == 0x36:
                path.stack.append(("cdsize",))
            elif op == 0x3B:
                if path.pop() != CALLER:
                    raise Unsupported(f"EXTCODESIZE of an account other than the caller at pc {path.pc:#x}")
                path.stack.append(CODESIZE)
            elif op == 0x3C:
                account, dest, offset, length = path.pop(), path.pop(), path.pop(), path.pop()
                if account != CALLER:
                    raise Unsupported(f"EXTCODECOPY of an account other than the caller at pc {path.pc:#x}")
                if offset != 0 or not isinstance(length, int) or length > 32:
                    raise Unsupported(f"EXTCODECOPY of more than the code's first 32 bytes at pc {path.pc:#x}")
                path.write(dest, [("b", CODEHEAD, i) for i in range(length)])
            elif op == 0x43:
                path.stack.append(NUMBER)
            elif op == 0x50:
                path.pop()
            elif op == 0x51:
                offset = path.pop()
                path.stack.append(word_of(path.read(offset, 32)))
            elif op == 0x52:
                offset, value = path.pop(), path.pop()
                path.write(offset, word_bytes(value))
            elif op == 0x54:
                # A read after a write on the same path would need a model of what the write
                # changed; the reviewed runtime never makes one, so refuse it rather than reuse
                # the term of the read before the write.
                if path.stores:
                    raise Unsupported(f"an SLOAD after an SSTORE at pc {path.pc:#x}")
                # The design reads storage once a call: the word it may write. A second read is
                # work the design does not do, and state a refusal could be keyed on.
                path.sloads += 1
                if path.sloads > 1:
                    raise Unsupported(f"a second SLOAD on one path at pc {path.pc:#x}")
                path.stack.append(("sload", path.pop()))
            elif op == 0x55:
                key, value = path.pop(), path.pop()
                path.stores.append((key, value))
            elif op == 0x56:
                target = path.pop()
                if not isinstance(target, int) or target not in jumpdests:
                    raise Unsupported(f"a jump to {target!r} at pc {path.pc:#x}")
                nxt = target
            elif op == 0x57:
                target, cond = path.pop(), path.pop()
                if not isinstance(target, int) or target not in jumpdests:
                    raise Unsupported(f"a jump to {target!r} at pc {path.pc:#x}")
                known = evaluate(path, cond)
                if known is None:
                    other = path.fork()
                    decide(other, cond, False)
                    other.pc = nxt
                    work.append(other)
                    decide(path, cond, True)
                    known = True
                if known:
                    nxt = target
            elif op == 0x5B:
                pass
            elif op == 0xA4:
                offset, length = path.pop(), path.pop()
                topics = [path.pop() for _ in range(4)]
                path.logs.append((path.read(offset, length), topics))
            elif op in (0x00, 0xF3, 0xFD, 0xFE):
                data = None
                if op in (0xF3, 0xFD):
                    offset, length = path.pop(), path.pop()
                    data = path.read(offset, length)
                result.paths += 1
                result.longest = max(result.longest, path.steps)
                result.memory_end = max(result.memory_end, path.memory_end)
                if op in (0x00, 0xF3):
                    path.returned = data
                    check_success(path, address, result)
                else:
                    result.reverted += 1
                    check_refusal(path, address, result, data)
                break
            else:
                raise Unsupported(f"opcode {op:#04x} at pc {path.pc:#x} is outside the reviewed allowlist")
            if op in BUILDS and parts(path.stack[-1], MAX_TERM) > MAX_TERM:
                raise Unsupported(f"a term of more than {MAX_TERM:,} parts at pc {path.pc:#x}")
            path.pc = nxt
    return result


def design_getter_slot():
    """The slot approved(wallet, networkId, changeId) reads: root 0, with the wallet argument
    cleaned to 160 bits."""
    outer = keccak_term(word_bytes(and_(("cd", 4), MASK160)) + word_bytes(0))
    middle = keccak_term(word_bytes(("cd", 36)) + word_bytes(outer))
    return keccak_term(word_bytes(("cd", 68)) + word_bytes(middle))


def canonical(path: Path, term):
    """term with the cleaned wallet argument written as the raw calldata word, on a path that
    checked the two are equal. Code may use either form after that check, and both mean the same
    value there, so the proof compares terms in this one form."""
    raw = ("cd", 4)
    clean = and_(raw, MASK160)
    if path.decided.get(WALLET_IS_ADDRESS):
        return substitute(term, clean, raw)
    return term


def function_name(path: Path) -> str:
    """The function a path runs: the one whose selector the path pinned."""
    selector = path.pinned.get(SELECTOR)
    if selector == GETTER:
        return "approved"
    if selector in APPROVE:
        return APPROVE[selector][0]
    return f"selector {selector:#010x}" if isinstance(selector, int) else NO_FUNCTION


def refusal_reason(path: Path, address: int) -> str | None:
    """The design's reason to refuse every call that takes this path: the first of its tests, in
    its own order, that the path decided against the call. None when the path decided no such
    test, or left an earlier one of the contract's own undecided."""
    decided = path.decided
    selector = path.pinned.get(SELECTOR)
    # Solidity's refusals run before any line of the contract and return no data, so which of
    # them refuses a call cannot show, and any one that holds is reason enough.
    if decided.get(CALLVALUE) is True:
        return VALUE
    if decided.get(SHORT_CALLDATA) is True:
        return SHORT
    if selector is None:
        return UNKNOWN if all(decided.get(binop(0x14, SELECTOR, s)) is False for s in (*APPROVE, GETTER)) else None
    if selector != GETTER and selector not in APPROVE:
        return UNKNOWN
    words = argument_words(selector)
    if decided.get(missing_argument(words)) is True:
        return MISSING
    if selector == GETTER:
        return DIRTY if decided.get(WALLET_IS_ADDRESS) is False else None
    # The contract's three, in the order of its source. The data differs from one to the next,
    # so each counts only when every test before it was decided in the call's favor.
    if decided.get(CALLVALUE) is not False or decided.get(missing_argument(words)) is not False:
        return None
    own = evaluate(path, binop(0x14, ADDRESS, address))
    if own is not True:
        return DELEGATECALL if own is False else None
    nonzero = [decided.get(("cd", 4 + 32 * i)) for i in range(words)]
    if any(known is False for known in nonzero):
        return ZERO
    without_code = known_zero(path, design_facts())
    if not all(nonzero) or without_code is None:
        return None
    slot = design_slot(design_change_id(APPROVE[selector][1]), 1 if without_code else 0)
    return REPEAT if known_zero(path, ("sload", slot)) is False else None


def describe(data) -> str:
    """Revert data, as a failure names it."""
    if not all(isinstance(x, int) for x in data):
        return "data that the call's inputs decide"
    return f"data 0x{bytes(data).hex()}" if data else "no data"


def expected(reason: str) -> str:
    """What the design returns when it refuses for `reason`, as a failure names it."""
    data = f"{ERRORS[reason]}'s selector 0x{REVERT_DATA[reason].hex()}" if reason in ERRORS else "no data"
    return f"the design returns {data} when {reason}"


def check_refusal(path: Path, address: int, result: Result, data: list | None) -> None:
    """A path that ends in REVERT, with the revert data it returns, or in INVALID, with None."""
    where = f"a path through {function_name(path)}"
    fail = result.failures.append
    if data is None:
        fail(f"{where} ends in INVALID at pc {path.pc:#x}, which takes all the gas of the call")
        return
    result.work.append((function_name(path), REFUSES, path.steps, path.pc))
    reason = refusal_reason(path, address)
    if reason is None:
        fail(f"{where} reverts at pc {path.pc:#x} for no reason the design gives")
        return
    result.refused[reason] = result.refused.get(reason, 0) + 1
    if data != list(REVERT_DATA[reason]):
        fail(f"{where} reverts at pc {path.pc:#x} with {describe(data)}; {expected(reason)}")
    if path.stores or path.logs:
        fail(f"{where} writes before it reverts at pc {path.pc:#x}")


def check_success(path: Path, address: int, result: Result) -> None:
    """A path that ends in STOP or RETURN."""
    selector = path.pinned.get(SELECTOR)
    name = function_name(path)
    result.succeeded[name] = result.succeeded.get(name, 0) + 1
    where = f"a path through {name}"
    fail = result.failures.append
    if selector != GETTER and selector not in APPROVE:
        fail(f"{where} succeeds; only the three approve functions and approved() may")
        return
    # What Solidity's own code tests before a function's first line.
    words = argument_words(selector)
    if path.decided.get(CALLVALUE) is not False:
        fail(f"{where} succeeds without the call value being zero")
    if path.decided.get(missing_argument(words)) is not False:
        fail(f"{where} succeeds without all {words} of its argument words being present")
    if selector == GETTER:
        result.work.append((name, ANSWERS, path.steps, path.pc))
        if path.decided.get(WALLET_IS_ADDRESS) is not True:
            fail(f"{where} succeeds without the wallet word being an address")
        if path.stores or path.logs:
            fail(f"{where} writes state")
        data = path.returned
        if data is None or len(data) != 32:
            fail(f"{where} does not return one word")
        elif canonical(path, word_of(data)) != canonical(path, and_(("sload", design_getter_slot()), MASK64)):
            fail(f"{where} returns {word_of(data)!r}, not the low 64 bits of the design's slot")
        return
    if path.returned:
        fail(f"{where} returns {len(path.returned)} bytes; an approve function returns none")
    if not path.stores and not path.logs:
        fail(f"{where} succeeds without recording an approval")
        return
    kind = APPROVE[selector][1]
    change_id = design_change_id(kind)
    facts = design_facts()
    without_code = known_zero(path, facts)
    if without_code is None:
        fail(f"{where} writes without deciding whether the caller's code facts are zero")
        return
    root = 1 if without_code else 0
    result.recorded.add((selector, root))
    result.work.append((name, WITHOUT_CODE if without_code else WITH_CODE, path.steps, path.pc))
    slot = design_slot(change_id, root)
    if path.pinned.get(ADDRESS) != address:
        fail(f"{where} writes without ADDRESS equal to {address:#042x}")
    for arg in [("cd", 4 + 32 * i) for i in range(words)]:
        if path.decided.get(arg) is not True:
            fail(f"{where} writes without calldata word {arg[1]} being nonzero")
    if known_zero(path, ("sload", slot)) is not True:
        fail(f"{where} writes without the word at the design's slot being zero")
    if len(path.stores) != 1:
        fail(f"{where} makes {len(path.stores)} SSTOREs, not one")
    else:
        key, value = path.stores[0]
        if key != slot:
            fail(f"{where} writes slot {key!r}, not the design's {slot!r}")
        if value != or_(and_(NUMBER, MASK64), ("shl", 64, facts)):
            fail(f"{where} writes {value!r}, not the block number with the caller's code facts above it")
    if len(path.logs) != 1:
        fail(f"{where} emits {len(path.logs)} logs, not one LOG4")
    else:
        data, topics = path.logs[0]
        expected = [APPROVED_TOPIC, CALLER, ("cd", 4), change_id]
        names = ["Approved's signature hash", "CALLER", "the networkId argument", "the design's changeId"]
        if len(data) != 32:
            fail(f"{where} logs data of {len(data)} bytes, not one word")
        elif word_of(data) != facts:
            fail(f"{where} logs data {word_of(data)!r}, not the caller's code facts")
        for i, (got, want, label) in enumerate(zip(topics, expected, names)):
            if got != want:
                fail(f"{where} logs topic {i} {got!r}, not {label}")


def check_work(result: Result) -> list[str]:
    """Failures of the paths' instruction counts against the reviewed runtime's, STEPS. A path
    that records or answers must run exactly the reviewed count. A path that refuses may run the
    count of its function's longest refusal; one that pins a fifth selector, or none, reaches no
    function."""
    failures = []
    for name, ending, steps, pc in result.work:
        if ending == REFUSES:
            most = STEPS.get((name, REFUSES), STEPS[(NO_FUNCTION, REFUSES)])
            if steps > most:
                failures.append(f"a path through {name} runs {steps} instructions before it reverts at pc {pc:#x}; "
                                f"the reviewed runtime's longest refusal there runs {most}")
        elif steps != STEPS[(name, ending)]:
            failures.append(f"a path through {name} that {ending} runs {steps} instructions; "
                            f"the reviewed runtime's runs {STEPS[(name, ending)]}")
    return failures


def prove(runtime: bytes, address: int) -> Result:
    """run()'s proof of each path, and three things no one path can show: that each function has
    the paths it needs, that the paths do the reviewed runtime's work, and that concrete calls
    agree."""
    if len(runtime) < 3:
        result = Result()
        result.failures.append("cannot prove: no code at the address")
        return result
    try:
        result = run(runtime, address)
    except Unsupported as error:
        result = Result()
        result.failures.append(f"cannot prove: {error}")
        return result
    # Each approve function must be able to record an approval, for a caller with code and for
    # one without, and the getter to answer.
    for selector, (name, _) in APPROVE.items():
        for root, state in ((0, "with"), (1, "without")):
            if (selector, root) not in result.recorded:
                result.failures.append(f"no path through {name} records an approval from a caller {state} code")
    if "approved" not in result.succeeded:
        result.failures.append("no path through approved() returns")
    result.failures.extend(check_work(result))
    # A symbolic path can be one no call takes, so concrete calls must do the same.
    try:
        result.failures.extend(witnesses(runtime, address))
    except Unsupported as error:
        result.failures.append(f"cannot prove: a concrete call failed: {error}")
    return result


# ---- Concrete calls ----


def execute(runtime: bytes, address: int, caller: int, calldata: bytes, *, value: int = 0, number: int = 1,
            storage: dict | None = None, caller_code: bytes = b""):
    """Run one concrete call of the runtime. Returns (succeeded, returned bytes, stores, logs), a
    store being (slot, value) and a log (topics, data). A refused call returns its revert data and
    no stores or logs; one that ends in INVALID or a jump to no JUMPDEST returns no data either,
    as in the EVM."""
    code = code_region(runtime)
    ops = {pc: (op, imm) for pc, op, imm in instructions(code)}
    jumpdests = {pc for pc, (op, _) in ops.items() if op == 0x5B}
    storage = dict(storage or {})
    stack: list[int] = []
    memory = bytearray()
    stores: list = []
    logs: list = []
    halted = (False, b"", [], [])

    def pop() -> int:
        if not stack:
            raise Unsupported("stack underflow in a concrete call")
        return stack.pop()

    def read(offset: int, length: int) -> bytes:
        """Memory from offset to offset + length, within the bound of a symbolic path. The check
        comes before anything of that length is built; no bytes are no memory at all."""
        if length == 0:
            return b""
        if offset + length > MAX_MEMORY:
            raise Unsupported(f"a concrete call used memory past its first {MAX_MEMORY} bytes")
        if len(memory) < offset + length:
            memory.extend(bytes(offset + length - len(memory)))
        return bytes(memory[offset : offset + length])

    pc = 0
    for _ in range(MAX_PATH_STEPS):
        if pc not in ops:
            raise Unsupported(f"a concrete call left the code region at pc {pc:#x}")
        op, imm = ops[pc]
        nxt = pc + (1 + (op - 0x5F) if 0x60 <= op <= 0x7F else 1)
        if 0x5F <= op <= 0x7F:
            stack.append(imm)
        elif 0x80 <= op <= 0x8F:
            n = op - 0x7F
            if len(stack) < n:
                raise Unsupported("stack underflow in a concrete call")
            stack.append(stack[-n])
        elif 0x90 <= op <= 0x9F:
            n = op - 0x8F
            if len(stack) < n + 1:
                raise Unsupported("stack underflow in a concrete call")
            stack[-1], stack[-1 - n] = stack[-1 - n], stack[-1]
        elif op in (0x01, 0x03, 0x10, 0x12, 0x14, 0x16, 0x17, 0x1B, 0x1C):
            a, b = pop(), pop()
            stack.append(binop(op, a, b))
        elif op == 0x15:
            stack.append(int(pop() == 0))
        elif op == 0x19:
            stack.append(M256 ^ pop())
        elif op == 0x20:
            offset, length = pop(), pop()
            stack.append(int(keccak256(read(offset, length)), 16))
        elif op == 0x30:
            stack.append(address)
        elif op == 0x33:
            stack.append(caller)
        elif op == 0x34:
            stack.append(value)
        elif op == 0x35:
            offset = pop()
            stack.append(int.from_bytes(calldata[offset : offset + 32].ljust(32, b"\0"), "big"))
        elif op == 0x36:
            stack.append(len(calldata))
        elif op == 0x3B:
            if pop() != caller:
                raise Unsupported("EXTCODESIZE of an account other than the caller")
            stack.append(len(caller_code))
        elif op == 0x3C:
            account, dest, offset, length = pop(), pop(), pop(), pop()
            if account != caller:
                raise Unsupported("EXTCODECOPY of an account other than the caller")
            read(dest, length)
            memory[dest : dest + length] = caller_code[offset : offset + length].ljust(length, b"\0")
        elif op == 0x43:
            stack.append(number)
        elif op == 0x50:
            pop()
        elif op == 0x51:
            stack.append(int.from_bytes(read(pop(), 32), "big"))
        elif op == 0x52:
            offset, word = pop(), pop()
            read(offset, 32)
            memory[offset : offset + 32] = word.to_bytes(32, "big")
        elif op == 0x54:
            stack.append(storage.get(pop(), 0))
        elif op == 0x55:
            key, word = pop(), pop()
            storage[key] = word
            stores.append((key, word))
        elif op == 0x56:
            nxt = pop()
            if nxt not in jumpdests:
                return halted
        elif op == 0x57:
            target, cond = pop(), pop()
            if cond:
                if target not in jumpdests:
                    return halted
                nxt = target
        elif op == 0x5B:
            pass
        elif op == 0xA4:
            offset, length = pop(), pop()
            topics = [pop() for _ in range(4)]
            logs.append((topics, read(offset, length)))
        elif op == 0x00:
            return True, b"", stores, logs
        elif op == 0xF3:
            offset, length = pop(), pop()
            return True, read(offset, length), stores, logs
        elif op == 0xFD:
            offset, length = pop(), pop()
            return False, read(offset, length), [], []
        elif op == 0xFE:
            return halted
        else:
            raise Unsupported(f"opcode {op:#04x} at pc {pc:#x} is outside the reviewed allowlist")
        pc = nxt
    raise Unsupported(f"a concrete call ran more than {MAX_PATH_STEPS} instructions")


def facts_of(code: bytes) -> int:
    """The code facts of an account whose code is `code`."""
    return (len(code) & MASK32) << 24 | int.from_bytes(code[:3].ljust(3, b"\0"), "big")


def concrete_slot(wallet: int, network: int, change_id: int, root: int) -> int:
    def h(a: int, b: int) -> int:
        return int(keccak256(a.to_bytes(32, "big") + b.to_bytes(32, "big")), 16)

    return h(change_id, h(network, h(wallet, root)))


# The callers the witnesses use: what each holds as code when it calls. The fifth has the length
# of a Safe v1.4.1 proxy's code and begins as it does. The last holds the most code EIP-170 lets
# an account hold, a length whose low eight bits are zero.
WITNESS_CODES = (
    ("no code", b""),
    ("a contract's code", bytes.fromhex("608060405273")),
    ("an EIP-7702 delegation", bytes.fromhex("ef0100") + bytes(range(1, 21))),
    ("one byte of code", b"\xfe"),
    ("171 bytes of code", bytes.fromhex("608060405273") + bytes(165)),
    ("24,576 bytes of code", bytes.fromhex("608060405273") + bytes(24_570)),
)
# The blocks the witnesses call in: one of today's, and the last whose number the word holds whole.
WITNESS_BLOCKS = (21_000_000, MASK64)


def witnesses(runtime: bytes, address: int) -> list[str]:
    """Failures of the concrete calls. Each approve function, from each kind of caller and in each
    block, must store the design's word, log the design's event and return nothing, and approved()
    must answer for it. A call the design refuses must fail with the data of the design's reason:
    one call or more for each of the eight."""

    def h(label: str) -> int:
        return int(keccak256(("prove_runtime witness: " + label).encode()), 16)

    def words(*values: int) -> bytes:
        return b"".join(v.to_bytes(32, "big") for v in values)

    failures: list[str] = []
    caller, reader = h("caller") & MASK160, h("reader") & MASK160
    network, a, b = h("network"), h("a"), h("b")

    def refused(what: str, reason: str, calldata: bytes, at: int = address, **call) -> None:
        """One call the design refuses for `reason`: it must fail, with that reason's data."""
        ok, data, _, _ = execute(runtime, at, caller, calldata, **call)
        if ok:
            failures.append(f"{what} is not refused")
        elif data != REVERT_DATA[reason]:
            failures.append(f"{what} is refused with {describe(data)}; {expected(reason)}")

    for selector, (name, kind) in APPROVE.items():
        args = [network, a] + ([b] if kind == 1 else [])
        calldata = selector.to_bytes(4, "big") + words(*args)
        ident = int(keccak256(words(a, b)), 16) if kind == 1 else a
        change_id = int(keccak256(bytes([kind]) + words(ident)), 16)
        getter = GETTER.to_bytes(4, "big") + words(caller, network, change_id)
        for number in WITNESS_BLOCKS:
            when = "" if number == WITNESS_BLOCKS[0] else f" in block {number}"
            for label, code in WITNESS_CODES:
                who = f"{name} from a caller with {label}{when}"
                facts = facts_of(code)
                root = 0 if facts else 1
                slot = concrete_slot(caller, network, change_id, root)
                word = number | facts << 64
                ok, returned, stores, logs = execute(
                    runtime, address, caller, calldata, number=number, caller_code=code)
                if not ok:
                    failures.append(f"{who} is refused")
                elif stores != [(slot, word)]:
                    failures.append(f"{who} does not store the design's word at the design's slot")
                elif logs != [([APPROVED_TOPIC, caller, network, change_id], words(facts))]:
                    failures.append(f"{who} does not log the design's event")
                elif returned:
                    failures.append(f"{who} returns data")
                stored = {slot: word}
                refused(f"a repeat of {who}", REPEAT, calldata, number=number + 1, storage=stored, caller_code=code)
                ok, returned, stores, logs = execute(runtime, address, reader, getter, storage=stored)
                if not ok or returned != words(word & MASK64 if root == 0 else 0) or stores or logs:
                    failures.append(f"approved() does not answer for {who}")
        for i in range(len(args)):
            zeroed = [0 if j == i else x for j, x in enumerate(args)]
            refused(f"{name} with argument {i} zero", ZERO, selector.to_bytes(4, "big") + words(*zeroed))
        refused(f"{name} with value", VALUE, calldata, value=1)
        refused(f"{name} at another address", DELEGATECALL, calldata, at=address ^ 1)
        refused(f"{name} without its last byte", MISSING, calldata[:-1])
    asked = words(caller, network, a)
    getter = GETTER.to_bytes(4, "big") + asked
    refused("approved() with value", VALUE, getter, value=1)
    refused("approved() without its last byte", MISSING, getter[:-1])
    dirty = GETTER.to_bytes(4, "big") + words(caller | 1 << 160, network, a)
    refused("approved() with a wallet word that is not an address", DIRTY, dirty)
    refused("a call with three bytes of calldata", SHORT, getter[:3])
    refused("a call of a fifth selector", UNKNOWN, (GETTER ^ 1).to_bytes(4, "big") + asked)
    return failures


def build_runtime() -> tuple[bytes, int]:
    """The build in out/, with the CREATE2 address written at its immutable, as deployed."""
    import check_addresses

    init, runtime, starts = check_addresses.read_build()
    salt_name = check_addresses.documented_salt_name((check_addresses.ROOT / "docs" / "deploying.md").read_text(encoding="utf-8"))
    values = check_addresses.build_values(init, runtime, starts, salt_name)
    address = int(values["address"], 16)
    patched = bytearray(runtime)
    for start in starts:
        patched[start : start + 32] = address.to_bytes(32, "big")
    return bytes(patched), address


def read_code(url: str, address: str) -> str:
    """eth_getCode at the newest block, through an http or https JSON-RPC endpoint."""
    import http.client
    import urllib.parse
    import urllib.request

    if urllib.parse.urlparse(url).scheme not in ("http", "https"):
        raise SystemExit(f"prove_runtime: --rpc takes an http or https URL, not {url!r}")
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "eth_getCode", "params": [address, "latest"]}).encode()
    request = urllib.request.Request(url, body, {"content-type": "application/json", "user-agent": "approvals-prove-runtime"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            reply = json.load(response)
    except (OSError, http.client.HTTPException, json.JSONDecodeError) as error:
        raise SystemExit(f"prove_runtime: the endpoint could not be read: {error}") from error
    if not isinstance(reply, dict):
        raise SystemExit(f"prove_runtime: the endpoint replied {reply!r}, not a JSON-RPC response")
    if "error" in reply:
        raise SystemExit(f"prove_runtime: the endpoint refused eth_getCode: {reply['error']}")
    result = reply.get("result")
    if not isinstance(result, str) or not re.fullmatch(r"0x([0-9a-fA-F]{2})*", result):
        raise SystemExit(f"prove_runtime: the endpoint returned {result!r}, not code")
    return result


def record_check(runtime: bytes, address: int, root: pathlib.Path) -> tuple[str | None, str]:
    """For code read through an endpoint: a failure when the address is the recorded deployment's
    and the code is not the record's, and how the code hash may be described."""
    record = json.loads((root / "deployments" / "sepolia-v2.json").read_text(encoding="utf-8"))
    if address != int(record["address"], 16):
        return None, "not checked against a deployment record"
    code_hash = keccak256(runtime)
    if runtime and code_hash != record["codeHash"].lower():
        # An endpoint proves only what it returns; the record says what the address holds.
        return f"the endpoint returned code hashing to {code_hash}, not the record's {record['codeHash']}", ""
    return None, "the deployment record's"


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__.split("\n\n")[0],
        epilog="Gas is outside the proof, and so are the EVM's own rules for a call with too little gas or inside a "
        "STATICCALL. In place of gas the tool holds each path to the reviewed runtime's work: the count of its "
        "instructions, exactly where the path records or answers and at most its function's longest refusal where it "
        "refuses, its memory and its one read of storage. A dearer instruction in place of a cheaper one passes, and "
        "so does more work in a refusal up to that count.",
    )
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--code-file", type=pathlib.Path, help="a file holding the runtime as hex")
    source.add_argument("--rpc", help="read the runtime at --address through this JSON-RPC endpoint")
    parser.add_argument("--address", help="the contract's address, which its code compares ADDRESS with")
    args = parser.parse_args(argv)
    if args.code_file or args.rpc:
        if not args.address:
            parser.error("--address is needed with --code-file or --rpc")
        address = int(args.address, 16)
        if args.rpc:
            text = read_code(args.rpc, args.address)
        else:
            text = args.code_file.read_text(encoding="utf-8").strip()
        runtime = bytes.fromhex(text.removeprefix("0x"))
    else:
        runtime, address = build_runtime()
    result = prove(runtime, address)
    code_hash = keccak256(runtime)
    note = "the build's" if not (args.code_file or args.rpc) else "read from a file"
    if args.rpc:
        failure, note = record_check(runtime, address, pathlib.Path(__file__).resolve().parent.parent)
        if failure:
            result.failures.append(failure)
    for line in result.failures:
        print(f"prove_runtime: {line}", file=sys.stderr)
    if result.failures:
        return 1
    print(f"Code hash {code_hash} ({note}): {result.paths} paths, {result.reverted} revert; the rest end in STOP or RETURN:")
    for name, count in sorted(result.succeeded.items()):
        print(f"  {name}: {count}")
    print("Each path that reverts decided one of the design's reasons to refuse, returns that reason's")
    print("data and has written nothing:")
    for reason in REVERT_DATA:
        print(f"  {reason}: {result.refused.get(reason, 0)}")
    print("Each approve function records for a caller with code and for one without; every path that")
    print("writes makes one SSTORE at the design's slot and one LOG4 with the design's topics and data;")
    print("approved() returns the low 64 bits of the word under root 0; the concrete calls agree.")
    print("Each path that records or answers runs as many instructions as the reviewed runtime's, and")
    print("each that refuses runs no more than its function's longest refusal there. The longest path")
    print(f"runs {result.longest}, of {MAX_PATH_STEPS} allowed. The paths use {result.memory_end} bytes of memory, "
          f"of {MAX_MEMORY}. A path reads storage")
    print("once at most. Gas is not priced.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
