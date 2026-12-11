# Review 7, addendum: a second look at the tests and tools

This addendum re-scores the tests and tools of 6529 Approvals after the answers to review 7.
It covers the repository at commit `50dd445` against `70251da`, the commit review 7 scored the
tests and tools at. The reviewer wrote none of the code and none of the fixes.

Each statement is marked CONFIRMED when the reviewer reproduced it, and SUSPECTED when it rests
on reading or on an estimate. Forge, Halmos, Medusa and Slither were not run for this addendum.
The Forge tests were read. The Python tools were run.

## Scores

| | Review 7 | Now |
| --- | --- | --- |
| The contract | 9 of 10 | 9 of 10. It stands |
| The tests and tools | 7 of 10 | 8.5 of 10 |

The contract's score stands because the contract did not change. `src/` is the same at both
commits (CONFIRMED). The code a public Sepolia endpoint returns for
`0x9636A7BD8Fa653d9CB1A718B7CccEeb97215603E` hashes to the deployment record's hash and passes the
new proof with 31 paths, 24 of them reverting (CONFIRMED). No answer to review 7 gave a reason to
lower or to raise the 9.

The tests and tools rise from 7 to 8.5. The bytecode proof now does what review 7 said it did
not: it asks why a path reverts, what it returns and how much work it does. Every wrong runtime
of review 7 fails it, and no new wrong runtime built for this addendum passes it. What holds the
score under 9 is in the tests of the tool, not in the tool: 11 of 35 single weakenings of the
new checks pass every unit test of the prover (finding N-1). The list of changes that would make it a 9 is at
the end.

## What became of each finding

| Finding | Status | What was checked |
| --- | --- | --- |
| M-1 | Fixed | CONFIRMED. All thirteen wrong runtimes of Appendix A fail the proof. Runtimes G and I to M fail because a path reverts for no reason the design gives. The 13 one-byte changes that refused a call the design takes all fail now |
| L-1 | Fixed | CONFIRMED for the tool: runtime A fails on the path and on a concrete call. `test_valueReverts_theGetter` sends 1 wei to `approved` and asserts failure, no data and a zero balance (read, not run) |
| L-2 | Fixed | CONFIRMED for the tool: runtimes B, C and D fail, and the 64 one-byte changes that took a refused call all fail now. The two Forge tests assert what their names say (read, not run) |
| L-3 | Partly fixed, and labelled so | CONFIRMED. The tool bounds a path at 400 instructions, 512 bytes of memory and one `SLOAD`. Runtimes E and F fail. Gas is not priced, and the documents say so. What is left is finding N-3 |
| L-4 | Fixed | CONFIRMED. Over all 25,710 one-byte changes the tool never crashed, and the slowest proof took 0.05 seconds. The 559 changes that asked for huge lists are among them. Traced memory stayed under 1 MB on every hand-built runtime |
| L-5 | Fixed, with one limit | The block number mask: `test_blockNumberPast64Bits_storesItsLow64Bits` tests past 2^64, and the fuzz tests draw block numbers up to 2^64 - 1 (read, not run). The length mask: `test_codeFacts_codeLongerThan65535Bytes` fails a cut to 16 bits. A cut to anything from 17 to 31 bits passes every Forge test. The bytecode proof fails it (CONFIRMED for a cut to 24 bits), and so does the code snapshot |
| L-6 | Fixed. One sentence about it is wrong | The Safe test and `RedeployedCodeTest` assert what their names say (read, not run). The row for L-6 and the changelog misdescribe the second test (finding N-2) |
| I-1 | Answered in text | CONFIRMED by reading SECURITY.md: the code hash and the singleton, and a Safe's setup |
| I-2 | Answered | CONFIRMED by reading: the test, the text in STUDY.md and SECURITY.md, and the vector file's formula, which now says "not zero for a block number from 1 to 2^64 - 1" |
| I-3 | Answered in text | CONFIRMED by reading STUDY.md and SECURITY.md |
| I-4 | Fixed | CONFIRMED. 1,587 one-byte changes altered only revert data and passed. None passes now. A path must return exactly its reason's bytes, and 36 bytes that begin with the right selector fail |
| I-5 | Answered in text | CONFIRMED by reading the script's header and the deploy guide |
| I-6 | Fixed | CONFIRMED. The vector file lists 16 logs to skip. The three new ones are the three shapes review 7 named |
| I-7 | Answered in text | CONFIRMED by reading STUDY.md, README.md and the gas guide: each figure names its rules |

The table "Review 7: what became of each finding" in the reviews page is true row by row, with
two reservations. The row for L-6 says the code "is destroyed and is replaced in one
transaction", which is not what the test does and not what Ethereum allows (N-2). The row for
L-3 says "Bounded, not priced", which is exact, so "partly fixed" above is not a disagreement
with it. The copy of review 7 in the repository has the same text as the report delivered
(CONFIRMED).

## The bytecode proof, attacked again

### The thirteen runtimes of Appendix A

All thirteen fail (CONFIRMED). The first failure of each:

| Runtime | First failure |
| --- | --- |
| A. `approved` takes ether | A path through `approved` succeeds without the call value being zero |
| B. Approve functions take short calldata | A path reverts with `ZeroArgument`'s selector where the design returns no data for a missing argument |
| C. `approved` takes a dirty wallet word | A path through `approved` succeeds without the wallet word being an address |
| D. Approve functions return 32 bytes | An approve function returns 32 bytes |
| E. One caller runs out of gas | Cannot prove: memory past its first 512 bytes |
| F. 500 more cold `SLOAD`s | Cannot prove: a second `SLOAD` on one path |
| G. One caller refused | A path reverts for no reason the design gives |
| H. Kill switch | Cannot prove: a second `SLOAD` on one path |
| I. Time bomb | A path reverts for no reason the design gives |
| J. One good block | A path reverts for no reason the design gives |
| K. 171 bytes of code refused | A path reverts for no reason the design gives |
| L. One digest banned | A path reverts for no reason the design gives |
| M. One network banned | A path reverts for no reason the design gives |

### The one-byte sweep

The same 25,710 one-byte changes of the deployed runtime, in one process (CONFIRMED):

| | The tool at `70251da` | The tool at `50dd445` |
| --- | --- | --- |
| Refused | 23,348 | 25,050 |
| Accepted | 2,362 | 660 |
| Accepted, no difference on the probes | 698 | 660 |
| Accepted, only revert data differs | 1,587 | 0 |
| Accepted, takes a call the original refuses | 64 | 0 |
| Accepted, refuses a call the original takes | 13 | 0 |
| Crashes of the tool | 0 | 0 |
| Slowest single proof | Memory without end | 0.05 seconds |

Each accepted change was run beside the original in a separate small EVM on 181 calls, and on a
repeat, a read through `approved` and a word with a zero block number after each call that
records. All 660 behave as the original does. The ones looked at closely are equivalent
(CONFIRMED by reading the bytes):

- 28 remove the test for calldata shorter than four bytes. Such a call then matches no selector,
  because none of the four ends in a zero byte, and fails at the unknown-selector revert with
  the same empty data. The tool counts 30 paths for these and 23 refusals.
- A `PUSH0` that is the offset of a `REVERT` of no bytes becomes another push.
- A `POP` in a run of `POP`s becomes an operator that joins two dead values.
- The top bit of an error's `PUSH4`, which the shift that follows discards (0x213, 0x2b6).
- A low byte of the mask at 0x2dd, applied to facts already shifted left 64 bits.

No change inside a mask that matters, and no change inside an error selector that reaches the
returned bytes, is accepted (CONFIRMED).

### New runtimes

Each was built to pass. None does (CONFIRMED).

| Runtime | The tool's answer |
| --- | --- |
| One caller is sent to the runtime's own no-data revert at 0x4a, with no new `REVERT` | A path reverts for no reason the design gives |
| One caller is sent to a jump to no `JUMPDEST`, which takes all the gas | Cannot prove: a jump to 12 |
| One digest is refused as `AlreadyApproved` after the slot was read as empty | A path reverts for no reason the design gives |
| `approveTransaction` refuses an id whose last byte is zero, as `ZeroArgument`, after the design's own zero test | A path reverts for no reason the design gives |
| The caller gate of runtime G, with the last two bytes of the runtime claiming more metadata, so that the gate is not in the code region | Cannot prove: a jump to 998 |
| The same with a claim of 65,535 bytes, which makes the region empty | Cannot prove: execution left the code region |
| `ZeroArgument` returned as 36 bytes | A path reverts with other data |
| The length mask cut to 24 bits | A path writes without deciding whether the facts are zero, and 17 more |
| The block number mask cut to 56 bits | A path writes another word |
| The mask of `approved` cut to 56 bits | `approved` does not return the low 64 bits |
| The last three selector comparisons behind a test of the caller (X1 below) | A path reverts for no reason the design gives |
| The value test moved behind `approveTransaction`'s zero test (X2 below) | A path reverts for no reason the design gives |

### Why the refusals hold

`refusal_reason()` grants a reason only when the path holds a decision on the design's own
term: the call value, the calldata length against 4, all four selector comparisons, the signed
length test for the function's argument count, the wallet word against its low 160 bits,
`ADDRESS` against the contract's address, an argument word, the facts, and the word at the
design's slot under the root the facts choose. A decision is recorded only at a `JUMPI`, from
the condition on the stack. So a reason on a path is true of every call that takes the path,
provided the tool's terms mean what the EVM computes (SUSPECTED as a whole: an argument, not a
proof).

That proviso was tested two ways. The functions that build and simplify terms are unchanged
since `70251da` (CONFIRMED by the diff). A differential fuzz of those rules against concrete
arithmetic found no disagreement in 271,923 values (CONFIRMED).

`check_refusal()` compares the returned bytes with the reason's bytes exactly, fails a path
that stored or logged before it reverted, and fails `INVALID`. `check_success()` now requires
the decisions that review 7 found missing: value zero, every argument word present, and for
`approved` a clean wallet word and no write. Both were read line by line. No gap was found
(SUSPECTED: by reading; CONFIRMED only as far as the runtimes above and the sweep go).

### The bounds

`Path.span()` checks offset and length before it builds anything, and a length of zero touches
no memory at any offset, as in the EVM. `run()` counts instructions per path and in total,
refuses a second `SLOAD`, and measures each new term up to 257 parts and no further. The
concrete calls have the same instruction and memory bounds. The numbers the documents give are
right: 31 paths, 1,590 instructions in all, the longest path 338, memory 321 bytes, the largest
term 26 parts (CONFIRMED).

No way around a bound was found. No runtime made the tool's memory grow: the largest traced
peak was 0.4 MB (CONFIRMED). The tool can be made slow, within limits. Its hash function is
written in Python, and a runtime that hashes 512 bytes at every fifth instruction took 18.4
seconds before the proof failed. Two others took 9.8 and 8.9 seconds (CONFIRMED). The limits of
20,000 instructions symbolically, and of 400 instructions for each of about 110 concrete calls,
put the worst case near two minutes (SUSPECTED: an estimate from those timings). That is slow,
and it is not a hang.

### Correct runtimes the new checks reject

The bounds reject a runtime that does the same thing with more instructions. The deployed code
with 65 instructions that do nothing, run first on every call, fails with "a path of more than
400 instructions". With 55 it passes (CONFIRMED). The reason logic rejects runtimes that are
equivalent and differently ordered: one that reads the slot before the zero test, which can
change no result because no call can write a slot keyed by a zero argument; a dispatcher that
subtracts where the compiler compares; an unsigned length test where the compiler's is signed
(SUSPECTED: by reading the checks, not built).

This does not matter for safety. The tool is written for one runtime and errs toward failing.
It matters for upkeep: another compiler version or setting may need the bounds and the pinned
counts moved, and `test_the_bounds_sit_close_above_the_deployed_code` makes that visible.

## The tests of the tool

### Against the tool as it was

The unit tests of `tools/test_tools.py` at `50dd445` were run against the prover of `70251da`.
All 117 pass against the prover of `50dd445` (CONFIRMED).

19 tests were added. Against the old prover (CONFIRMED):

- 11 fail by assertion as written.
- 4 more fail by assertion once the old prover is lent the new constants they name:
  `test_a_concrete_call_returns_its_revert_data`,
  `test_a_refusal_ahead_of_an_earlier_test_of_the_design_fails`,
  `test_a_refusal_with_another_selector_fails` and `test_the_witnesses_alone_refuse_four_of_them`.
- 3 can only error, because they read outputs the old prover does not have:
  `test_every_refusal_of_the_deployed_code_has_a_reason_of_the_design`,
  `test_the_bounds_sit_close_above_the_deployed_code` and
  `test_memory_is_bounded_before_it_is_built`.
- 1 passes: `test_the_runtime_holds_each_errors_selector`. It tests the fixture's bytes, not the
  tool, and its comment says so.

Three older tests were changed. Two fail against the old prover. The third,
`test_the_same_block_with_a_test_every_call_passes_changes_nothing`, passes against both, as a
test that nothing changes should.

`test_a_huge_memory_read_fails_at_once` is written with care: its first assertion fails against
the old prover before the runtimes that took memory without end are tried (CONFIRMED).

### Against the tool weakened

The better question is whether a later edit that loosens a new check would fail a test. 35
single weakenings were made, one at a time, in a copy of the prover, and the prover's unit tests
were run against each copy (CONFIRMED). 24 fail a test. 11 pass every test:

| Weakening | Does it matter? |
| --- | --- |
| In the unknown-selector reason, `all` four comparisons decided false becomes `any` | Yes. See X1 |
| The contract's three reasons count without value and the arguments decided first | Yes. See X2 |
| `ZeroArgument` counts before `ADDRESS` is compared | Yes: the order of the first two errors. One test plants this, but the rule above also catches its runtime, so neither rule is held alone |
| `AlreadyApproved` counts without every argument decided nonzero | Hardly: no call can write a slot keyed by a zero argument |
| The witness of a repeat is removed | The paths still check a repeat |
| The witness of value sent to an approve function is removed | As above |
| The witness of a call at another address is removed | As above |
| The witness of an approve call without its last byte is removed | As above |
| The witness of `approved` without its last byte is removed | As above |
| The witness of a wallet word that is not an address is removed | As above |
| The witness of a fifth selector is removed | As above |

Seven of the ten refusal witnesses can be deleted unseen. The witnesses are the tool's guard
against its own symbolic paths, so each deserves a test in which the witnesses alone report the
fault, as `test_the_witnesses_alone_refuse_four_of_them` does for four cases.

**X1** shows that the first survivor is not an equivalent edit. In X1 the dispatcher's
comparisons for `approved`, `approveValidatorKeys` and `approveProposal` move to an appended
block that first compares `CALLER` with one address and, on a match, jumps to the no-data
revert at 0x4a. That caller can call `approveTransaction` and none of the other three
functions. The bytes: at 0x29, `PUSH2` the block's pc and `JUMP`; the block is `JUMPDEST CALLER
PUSH20 EQ PUSH2 0x004a JUMPI`, then the three original `DUP1 PUSH4 EQ PUSH2 JUMPI` groups, then
`PUSH2 0x004a JUMP`. The tool refuses X1: a path reverts for no reason the design gives. The
copy with `any` accepts X1, and that copy passes every unit test of the prover (CONFIRMED).

**X2** does the same for the second survivor. The value test at the top becomes `CALLVALUE
PUSH2 0x000f JUMP`, so no path decides the value there. `approved`, `approveValidatorKeys` and
`approveProposal` test value at their entry, and `approveTransaction` only after its zero test.
A call of `approveTransaction` with value and a zero argument then returns `ZeroArgument`'s
selector where the deployed code returns no data. The tool refuses X2. The copy without the
rule accepts it and passes every unit test of the prover (CONFIRMED).

## The Forge tests added (read, not run)

Each asserts what its name says (SUSPECTED to pass: the gas snapshot lists every one of them,
which is the only evidence of a run seen here).

| Test | What it asserts | Remark |
| --- | --- | --- |
| `test_valueReverts_theGetter` | 1 wei to `approved` fails with no data, and the balance stays zero | |
| `test_getterRefusesMalformedArguments` | A good call returns 32 bytes. A wallet word with bit 160 set, and arguments one byte short, fail with no data | |
| `test_approveReturnsNothingAndRefusesShortArguments` | For each function, a call one byte short fails with no data and no write, and the whole call succeeds and returns nothing | |
| `test_codeFacts_codeLongerThan65535Bytes` | A caller with 65,537 bytes of code is logged, stored and read with that length | Fails a cut to 16 bits, not one to 17 to 31 |
| `test_blockNumberPast64Bits_storesItsLow64Bits` | At block 2^64 + 5 the word holds 5 under the facts, and `approved` returns 5 | A caller with code only. It asserts the block number first, so a test VM that cut the number would fail it |
| `test_blockZero_aRecordCanBeAnEmptyWord` | In block 0 a caller without code approves twice and logs twice, and a caller with code is refused its repeat while `approved` returns 0 | |
| `test_setup_theCreatorCanHaveTheSafeApprove` | A Safe made with setup data that calls the contract has a record with a Safe's facts, and its nonce is 0 | Runs for both Safe singletons |
| `test_recordStandsWhenOtherCodeTakesTheAddress` | The first code is gone, its record stands, other code at the same address is refused the same id and records a new one with its own facts | It asserts the code is gone and the address is the same, so it cannot pass by accident |

## The documents

Checked: the Bytecode proof, Mutation campaign and What is not tested sections of the testing
guide, the reviewer's guide, the development guide, the changelog and the reviews page.

- The Bytecode proof section is accurate. Its counts, its bounds table, its eight reasons and
  its list of what stays outside the proof match the tool (CONFIRMED). Its sentence "a call the
  design refuses for two reasons gets the data of the first" is true of the tool and is the
  rule that no test holds alone (N-1).
- "On 10 December 2026 the second and the third each printed 31 paths, 24 of them reverting":
  both reproduced (CONFIRMED).
- The Mutation campaign section's figures, 155 mutants, 71 compiled, 63 caught and 8 survivors,
  were not reproduced (SUSPECTED). The triage page has the 8 rows. The reasons given for the
  three new survivors are right: `|` and `^` agree when no bit is set on both sides, a
  `uint128` loses nothing of a 120-bit value, and the third change is inside a comment
  (CONFIRMED by reading).
- What is not tested says that a change that only costs more gas within the bounds passes the
  proof. That is true and is measured below (N-3).
- The changelog and the reviews page each have one wrong sentence (N-2).
- Nothing in these documents overstates what the tool proves. The changelog's "it stops at once
  on code that asks for more" holds for memory, terms and instructions (CONFIRMED). It is not a
  claim about time, and N-3 gives the time.

## New findings

### N-1. Eleven checks of the new proof are held by no test (Low)

CONFIRMED. See "Against the tool weakened". The tool is right today. An edit that changed `all`
to `any`, dropped an ordering rule or deleted a witness would pass every unit test of the prover, and X1 and
X2 show that two of those edits would let a wrong runtime through. For the contract the
repository runs a mutation campaign and writes a reason for each survivor. The tool that
carries most of the proof of the event and the refusals has no such campaign.

Fix: one planted runtime for each of the four rules, X1 and X2 among them, with a runtime that
tests zero before `ADDRESS` but after the arguments are counted, so that each rule is the only
one that catches its runtime. One test for each of the seven witnesses, on `witnesses()` alone.
Then keep the list of weakenings as a test of the tests.

### N-2. Two sentences say the code is replaced "in one transaction" (Informational)

CONFIRMED. The changelog says "code that approves and is replaced at the same address in one
transaction", and the reviews page's row for L-6 says "code that approves, is destroyed and is
replaced in one transaction". The test creates the code, approves and destroys it in one
transaction, and deploys other code at the address in a later one. Under EIP-6780 the address
cannot be taken again in the transaction that destroys it. SECURITY.md and the test's own
comment say it rightly.

### N-3. The one instruction bound leaves short paths much room (Informational)

CONFIRMED for the runtimes, SUSPECTED for the gas figures, which come from the fee schedule
and were not measured. The bound of 400 is set by `approveTransaction`'s 338. The successful
path of `approved` runs 142 instructions, `approveValidatorKeys` 293 and `approveProposal` 298.
A runtime in which `approved` first hashes 512 bytes 63 times passes the proof: about 8,400 gas
more on every read. One that does the same 13 times on every call passes: about 1,750 gas more.
One that reads the caller's code length 17 more times on every call passes. The documents say
that gas within the bounds is outside the proof, so this is a measure of that sentence and not
a contradiction of it.

Fix, if wanted: bound each function's paths by its own reviewed length, or pin the exact
length of every successful path, which the tool already measures.

## What stands between 8.5 and 9

1. Close N-1: a test for each of the 11 survivors, so that no single weakening of the new
   checks passes the tool's tests. The four in `refusal_reason()` matter most.
2. Close N-2: correct the two sentences.

Those two would make it a 9. Two more would make the 9 firmer and are not needed for it:

3. Per-function instruction bounds (N-3).
4. A Forge test with a caller whose code is longer than 2^24 bytes, if the test VM allows it, so
   that the length mask is held by a test of behavior and not only by the proof and the
   snapshot.

## What was not done

- No Forge, Halmos, Medusa or Slither run. The new Forge tests were read. That they pass is
  taken from the gas snapshot.
- The mutation campaign's counts were not reproduced.
- The sweep changes one byte at a time, and its probes are 181 calls. A change of two bytes,
  or a difference no probe reaches, is outside it.
- The argument that a granted reason is always true rests on the tool's model of the opcodes
  it allows. The model was fuzzed and read, not proven.
