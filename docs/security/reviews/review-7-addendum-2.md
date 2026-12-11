# Review 7, second addendum: the tests and tools at `6fcb672`

This addendum re-scores the tests and tools of 6529 Approvals a second time. It covers the
repository at commit `6fcb672` against `50dd445`, the commit the first addendum scored. The
reviewer wrote none of the code, none of the tests and none of the fixes.

Each statement is marked CONFIRMED when the reviewer reproduced it, and SUSPECTED when it rests
on reading or on an estimate. Forge, Halmos, Medusa and Slither were not run for this addendum.
The new Forge test was read. The Python tools were run. Every weakened tool and every planted
runtime ran in a process limited to 2 GiB of memory and 170 seconds. None reached either limit.
The slowest run of the prover's class against a changed tool took 7.9 seconds.

## Scores

| | Review 7 | First addendum | Now |
| --- | --- | --- | --- |
| The contract | 9 of 10 | 9 of 10 | 9 of 10. It stands |
| The tests and tools | 7 of 10 | 8.5 of 10 | 8.8 of 10 |

The contract's score stands because the contract did not change. `src/` is the same at both
commits (CONFIRMED).

The tests and tools rise from 8.5 to 8.8. They are not yet a 9.

What was asked for was done, and done well. All 35 weakenings of the first addendum now fail a
test. The two wrong sentences are corrected. The counts of instructions are exact where a path
records or answers, which is more than the first addendum asked for. A new class keeps 127
weakenings of the tool and fails when one of them passes the test named for it.

What holds the score under 9 comes from a wider search. The first addendum tried 35 weakenings.
This one tried 1,369: the 1,268 single changes that a program can make to the tool's syntax
tree in eleven ways, and 101 written by hand. Three gaps came out of it.

- Eight parts of the checks are held by no test. Among them are topics 2 and 3 of the event,
  the facts in the stored word, and the rule that a path that stores also logs (N-4).
- The rules by which the tool does arithmetic on its terms have no test of their own. 32 single
  changes of them pass every test, and each lets a wrong runtime through (N-5).
- `main()` of the tool has no test, and CI takes its exit status as the proof's verdict (N-6).

The second and the third were there at `50dd445`. The first addendum did not look for them. Its
8.5 was therefore too high, and the rise since then is larger than the two numbers show. The
first addendum also said that two changes "would make it a 9". Both were made as written. The
first of them had an aim, "so that no single weakening of the new checks passes the tool's
tests", and that aim is not yet met. That list was too short, and the fault is the reviewer's.
The list at the end of this addendum replaces it. Each item on it was tried here and closes its
gap.

The tool itself is right today. 43 runtimes that do something other than the design were built
for this addendum, and the tool as it stands refuses every one (CONFIRMED). Every gap below is
a gap in what holds the tool, not in the tool.

## What became of N-1, N-2 and N-3

| Finding | Status | What was checked |
| --- | --- | --- |
| N-1 | Fixed as written. The same kind of gap is left in other places | CONFIRMED. Each of the 35 weakenings of the first addendum fails a test, by an assertion and not by a crash. The eleven that passed at `50dd445` fail now. The four rules of `refusal_reason()` each have a planted runtime, and the seven witnesses each have a test in which the witnesses alone report the fault. What is left is N-4 and N-5 |
| N-2 | Fixed | CONFIRMED by reading. The changelog says the test "creates code that approves and destroys itself in one transaction, then deploys other code at the same address in a later transaction". The row for L-6 says the same. Both match the test |
| N-3 | Narrowed, and labelled | CONFIRMED. The three runtimes of N-3 fail. A runtime can still cost more and pass, in the two ways the documents name. This addendum gives the size, which the documents do not |

## The tests of the tool, attacked again

`tools/test_tools.py` has 170 tests at `6fcb672`. 98 are the prover's own class,
`ProveRuntimeTest`, and 4 are `WeakenedProverTest`. All 170 pass against the tool as it stands
(CONFIRMED).

### The 35 weakenings of the first addendum

All 35 fail a test (CONFIRMED). Each fails by an assertion. The first 35 entries of
`WeakenedProverTest` are the same 35 changes, in the same order (CONFIRMED by comparing the two
lists).

### 1,268 changes made by a program

A program walked the syntax tree of `tools/prove_runtime.py` and made every single change of
these kinds: an `if` whose test always holds or never holds (410), a conditional expression
likewise (64), a comparison turned into its neighbour (146), `and` for `or` and back (43), a
`not` dropped (20), `all` for `any` and back (7), a constant moved by one or an index moved to
its neighbour (410), a statement removed (166) and a `return` emptied (2). Each changed tool
was run against the 98 tests of the prover's class (CONFIRMED).

| Part of the tool | Changes | Pass all 98 tests |
| --- | ---: | ---: |
| `refusal_reason()` | 68 | 0 |
| `check_refusal()` | 20 | 0 |
| `check_success()` | 123 | 0 |
| `check_work()` | 11 | 0 |
| `execute()`, the concrete calls | 110 | 0 |
| Twenty smaller helpers: the design's terms, `canonical()`, `substitute()`, `parts()`, `span()`, `base()`, `word_bytes()`, `facts_of()`, `record_check()` and others | 140 | 0 |
| `prove()` | 21 | 3 |
| `witnesses()` | 97 | 10 |
| `run()` | 166 | 3 |
| `evaluate()`, `decide()`, `function_name()`, `Path.read()`, `instructions()`, `code_region()`, `word_of()` | 93 | 12 |
| Constants and defaults at the top level, `STEPS`, the bounds and the table of widths among them | 110 | 23 |
| The term rules: `and_()`, `or_()`, `width()`, `low_ones()`, `binop()`, `keccak_term()` | 254 | 90 |
| `read_code()` | 19 | 4 |
| `main()` | 36 | 36 |
| All | 1,268 | 181 |

1,087 fail a test: 863 by an assertion and 224 by an exception in the changed tool. This is a
strong result for the four check functions and for the concrete executor: 332 changes, and not
one passes. Every change to a count in `STEPS` fails. So does every change to a bound, except
the three changes to the bound on open paths, which the documents say no code reaches.

181 pass. 76 of them were then run against all 170 tests: the 32 that matter (below), the 36 of
`main()`, the 4 of the two lines that call it and the 4 of `read_code()`. All 76 pass all 170
(CONFIRMED). The other 105 were not run against the other classes.

### 101 weakenings written by hand

93 weakenings were written by hand, none of them in the kept list. Each loosens one thing a
check asserts, in the way a careless edit might. 73 fail a test of the prover's class. 20 pass
all 98 (CONFIRMED).

The 20 were then run against all 170 tests, written into the tool's file (CONFIRMED).

- 6 pass all 170.
- 13 fail in `WeakenedProverTest`, and only there, and only because they change a text that a
  kept entry also changes. The class reports that the text no longer occurs once. No test saw
  what the change does.
- 1 fails in `WeakenedProverTest` for a better reason: with it, a kept weakening passes the test
  named for it, and the class says so.

Eight of the 13 were written again on a neighbouring line, so that every kept text still
occurs once. All eight pass all 170 tests (CONFIRMED). So 14 hand-written weakenings pass
every test.

### Do the survivors matter?

A survivor matters when the weakened tool accepts a runtime that the tool as it stands refuses.
To find out, 43 wrong runtimes were built (Appendix A). The tool as it stands refuses all 43
(CONFIRMED). Each weakened tool that passed the tests was run on them (CONFIRMED).

| Survivors | Number | Let a wrong runtime through |
| --- | ---: | ---: |
| Made by the program, in the term rules and the table of widths | 96 | 32 |
| Made by the program, in `main()` and the two lines that call it | 40 | See N-6 |
| Made by the program, elsewhere | 45 | 0 |
| Written by hand | 14 | 8 |

40 single weakenings pass every test and let a wrong runtime through. N-4 lists the 8 and N-5
the 32. For 39 of the 40 the wrong runtime behaves otherwise than the design: for one chosen
caller, or for every caller whose code is longer than 255 bytes, or for one more selector. The
fortieth only costs more: every caller pays about 21,900 gas more for one refused call. A ninth
hand-written weakening lets through a runtime that runs one `JUMPDEST` more, which is 1 gas, and
is not counted among the 40.

The 109 that are left, 64 in the term rules and widths and 45 elsewhere, were judged by reading
(SUSPECTED). They are of six kinds: a rule of the term helpers switched off, which makes the
tool refuse more; a width made wider, likewise; code that nothing reaches (a branch of `and_()`
that does nothing, 12 survivors, and the constant `MASK56`, which nothing uses, 6 survivors); a
witness called with another input of the same kind; the bound on open paths; and four changes
of `read_code()` that make it refuse a good reply or stop on a bad one. No runtime of the 43
passes any of them (CONFIRMED). Two changes in `prove()` drop one of the two kinds of caller
from the test that each approve function records for both. No runtime was found that gets
through on that alone, because every path is still checked (SUSPECTED).

### Is `WeakenedProverTest` sound?

It does what it says, and four things about it are good (CONFIRMED).

- A kept weakening that stops failing its named test fails the class. This happened once in
  this work: a hand-written change to the tool made a kept weakening pass its named test, and
  the class failed and named the test.
- Each named test must pass against an unweakened copy, so a failure is the weakening's.
- 126 of the 127 weakened tools still pass the deployed runtime. They are weakenings in the
  strict sense. The one that does not is from the first addendum's own list: the repeat's slot
  read under the other root.
- A kept text that is edited fails the class. 13 of the hand-written changes were stopped that
  way.

It has four limits.

1. It holds texts, not behaviour. The same loosening written on another line passes it. The
   eight weakenings of N-4 are of that kind (CONFIRMED).
2. Only the first 35 entries are counted. No assertion pins the 92 further entries or the total
   of 127. An entry outside the first 35 can be removed and the class passes (SUSPECTED: by
   reading its first test). The documents and the list already differ by one (N-7).
3. It asks that the named test fail by some assertion. It does not ask which. Nine entries say
   so themselves: with them the tool fails the same runtime, with another message. For the
   rest, that the failing assertion is the one that holds the check was not verified entry by
   entry (SUSPECTED sound: by reading a sample).
4. It runs the 127 weakened tools inside the test process, with no limit on memory or time.
   Measured here it takes 12.2 seconds and a peak of 63 MiB (CONFIRMED). Five entries weaken a
   bound on memory, instructions or terms. They are safe because the tests named for them are
   bounded themselves, and because no entry names the test whose runtimes take memory without
   end when the bound is gone (SUSPECTED: by reading). Only care keeps it so (N-8).

So, to the question whether a kept weakening can stop failing without the class failing: not
while its entry stays in the list and its text stays in the tool. It can if the entry is
removed.

## The counts of instructions (N-3), attacked

### The three runtimes of N-3

All three fail now, and so does a fourth (CONFIRMED).

| Runtime | The tool's first failure |
| --- | --- |
| Every call first hashes 512 bytes 13 times | A path through no function runs 74 instructions before it reverts; the reviewed runtime's longest refusal there runs 43. 16 more failures |
| `approved` first hashes 512 bytes 63 times | A path through `approved` that answers runs 397 instructions; the reviewed runtime's runs 142 |
| Every call first reads the caller's code length 17 times | A path through no function runs 73 instructions; the longest refusal there runs 43 |
| Every call first jumps to one more `JUMPDEST`, three instructions | A path through `approveTransaction` that records for a caller without code runs 340 instructions; the reviewed runtime's runs 337 |

`check_work()` is well held: all 11 changes the program made to it fail a test, and so does
every change to a number in `STEPS`. One hand-written weakening of it passes every test: a path
that records or answers may run one instruction more or fewer than its count. The tests plant
no such path one instruction off its count: the nearest is two. A refusal is planted at exactly
one over. It matters by one instruction: the base
runtime of Appendix A with one `JUMPDEST` more is refused by the tool and accepted by the
weakened one, and with two more it is refused by both (CONFIRMED).

### Work in a refusal, up to its function's count

The documents' own example holds (CONFIRMED). The refusal of calldata shorter than four bytes
runs 19 instructions. With six hashes of 512 bytes first it runs 43 and passes. With seven it
runs 47 and fails. With one storage read first it runs 22 and passes. In gas the refused call's
execution rises from 68 to about 905 with the hashes and to about 2,172 with the read (SUSPECTED:
from the fee schedule).

The example is the smallest case, not the largest. A function's count is its longest refusal,
and its shortest refusals sit far under it. `approveTransaction`'s refusal of a missing argument
runs 46 instructions in the deployed code, and its count is 292. Written by hand, the function
reaches that refusal in 36 instructions. A runtime that then reads one storage slot and runs
`CALLER EXTCODESIZE` 127 times before it reverts passes the tool, with 292 instructions on that
path (CONFIRMED). The refused call's execution costs about 15,185 gas in place of 161
(SUSPECTED). One pair more fails (CONFIRMED).

### A dearer instruction in place of a cheaper one

The counts are the compiler's, and the compiler's code is not the shortest. Each function was
written by hand here, to do exactly what the design says:

| Function | Instructions needed by hand | The reviewed count | Free |
| --- | ---: | ---: | ---: |
| `approveTransaction` | 144 | 337 | 193 |
| `approveValidatorKeys` | 140 | 292 | 152 |
| `approveProposal` | 145 | 297 | 152 |
| `approved` | 79 | 142 | 63 |

A runtime with all four functions written by hand, and the free instructions spent on `CALLER
EXTCODESIZE`, passes the tool: 31 paths, every count exact, every concrete call right
(CONFIRMED). It is 2,496 bytes against 1,051. What it costs (SUSPECTED: execution gas from the
fee schedule of the Cancun and Prague rules, by the reviewer's own interpreter, not measured on
an EVM; for the deployed code the same interpreter gives 25,744, which with the 2,600 of a cold
call is 28,344, against the changelog's measured 28,565):

| Call | The deployed code | The padded runtime | More |
| --- | ---: | ---: | ---: |
| `approveTransaction`, first approval | 25,744 | 34,898 | 9,154 |
| `approveValidatorKeys`, first approval | 25,571 | 32,813 | 7,242 |
| `approveProposal`, first approval | 25,593 | 32,835 | 7,242 |
| `approved` | 2,679 | 5,645 | 2,966 |

### Is the documents' statement complete and honest, and are its figures right?

The documents say that two kinds of added cost pass the proof: work in a refusal up to its
function's count, and a dearer instruction in place of a cheaper one.

- Complete in kind: yes, as far as this work could tell (SUSPECTED). No third kind was found.
  Memory is held to 512 bytes, which is 48 gas. A path has one `SLOAD`, and a path that records
  has one `SSTORE` and one `LOG4` with the design's data. `EXTCODESIZE` and `EXTCODECOPY` are
  allowed only on the caller, which is always warm.
- The figures are right: 19 and 43 instructions (CONFIRMED), 2,100 gas for the storage read,
  126 for the hash and 48 for the memory (CONFIRMED against the fee schedule).
- "The dearest instructions the tool allows are two" is right for one instruction. For padding
  it is not the measure. A hash of 512 bytes needs three instructions and costs 131 gas.
  `CALLER EXTCODESIZE` needs two and costs 102, so it is the dearer way to fill a count.
- The size is missing, and without it the sentence reads smaller than it is. "A dearer
  instruction in place of a cheaper one" is true of one instruction. Over a path it is 152 to
  193 instructions in each approve function and 63 in `approved`: about 7,200 to 9,200 gas more
  on an approval, which is a quarter to a third of the call, and about 3,000 more on a read,
  which doubles its execution. In a refusal it can be about 15,000.

The row for N-3 in the reviews page says "Fixed for the paths that record or answer". The count
is fixed there. The cost is not. "Counted exactly" would say what was done.

None of this is a defect of the contract or of the deployed code, whose cost is what the gas
snapshot says. It is the size of what a later change to the build could add and still pass the
proof. The gas snapshot would show such a change, and the documents say that gas is outside the
proof.

## The new Forge test (read, not run)

`test_codeFacts_codeLongerThan16777215Bytes` asserts what its name says. It gives a caller
16,777,217 bytes of code whose first three bytes are `0x60 0x80 0x60`, asserts the code's length,
has that caller approve, and asserts the event's data, the stored word and the answer of
`approved`. The length it expects, 2^24 + 1, has bit 24 and bit 0 set, so a length mask of 24
bits or fewer gives 1 and fails the test, and a mask of 25 bits or more passes it (SUSPECTED: by
reading; the authors report that masks of `0xffffff` and `0x1ffff` fail it and `0x1ffffff`
passes).

Its comment is right. Code of 2^25 bytes held in memory costs 3 x 2^20 + 2^40 / 512 =
2,150,629,376 gas, and Foundry's default limit for a test is 2^30 = 1,073,741,824. The gas
snapshot's figure for the new test, 538,637,770, agrees with memory of 2^24 bytes, which is
538,443,776 (CONFIRMED by arithmetic). The comment says "at Foundry's default limit", which is
the honest way to put it: a profile with a higher limit could hold 2^25 bytes (SUSPECTED), and
the bytecode proof and the code snapshot hold those bits in any case.

The test builds the calldata of `vm.etch` in place and writes the three code bytes into memory
at the free pointer. Its comment says the rest of the code is zero. The test neither asserts
that nor needs it.

## The documents

Checked: the Bytecode proof section and What is not tested in the testing guide, the reviews
page, the changelog, the reviewer's guide, the development guide, the mutation triage's
paragraph on the assembly block and the three commit messages.

"Review 7: the second look" in the reviews page, row by row:

| Text | Verdict |
| --- | --- |
| The opening paragraph: the date, the commit, 9 and 7 to 8.5, "no fault in the bytecode proof and three gaps around it" | True. "Three gaps" is loose: N-2 was a wrong sentence and N-3 a measure of a stated limit |
| N-1: "Fixed: each of the eleven has a test", the four rules, the witnesses, the 127 | True, sentence by sentence (CONFIRMED). The row does not say, and could not have known, that parts of other checks are held by no test (N-4) |
| N-2: "Fixed" | True |
| N-3: "Fixed for the paths that record or answer" and the three sentences after it | Each sentence is true. "Fixed" is right for the count and too strong for the cost, as said above |
| The paragraph on the Forge test | True |
| The changed rows for L-3, L-5 and L-6 in the table above it | True. "Counted, not priced" is exact |

The copy of the first addendum in the repository has the same text as the addendum delivered
(CONFIRMED: no line differs).

The Bytecode proof section of the testing guide:

- "35 are the ones that review 7 tried ... and 91 are further ones" is wrong by one. The list
  holds 35 and 92, which is the 127 the same paragraph gives (CONFIRMED).
- "One at a time, they weaken ... each check of a path that refuses, records or answers" is
  true of each check taken whole. A reader will take it for more than that. Eight parts of
  those checks can be loosened unseen (N-4).
- "A text that no longer occurs exactly once in the tool fails the class, so the list cannot
  fall behind the tool" is true of a text that changes. A new check with no entry, or an entry
  removed, does not fail the class.
- "For 15 of the rules ... the tool passes every path of the runtime" is true (CONFIRMED: the
  class's fourth test was run).
- "One check has no entry, because no code reaches it: the bound of 1,000 open paths", with its
  reason, is true (CONFIRMED: the three changes of that bound pass the prover's class, as an
  unreachable bound's would).
- The paragraph on the two kinds of added cost is true and is short of the size, as said above.
- The counts, the bounds table and the planted bugs were not found wrong.

The changelog's new and changed entries are true (CONFIRMED for the 127 and for N-2's
sentence; by reading for the rest). The mutation triage's paragraph is true. Nothing wrong was
found in the reviewer's guide, the development guide or the commit messages (by reading).

## New findings

### N-4. Eight parts of the checks are held by no test (Low)

CONFIRMED. Each row is a single weakening that passes all 170 tests, and a runtime that the
weakened tool accepts and the tool as it stands refuses. X is one chosen caller. The concrete
calls do not call from X, so only the checks of the paths stand in the way.

| What the tool checks | The weakening | A wrong runtime it lets through |
| --- | --- | --- |
| `check_refusal()`: a refusal returns exactly its reason's data | Only the first four bytes are compared | For X, the refusal of a zero argument returns 36 bytes: `ZeroArgument`'s selector and a word |
| `check_refusal()`: a refusal has written nothing | The test is skipped when the refusal returns data | The refusal of a zero argument first writes a storage slot. Every caller pays about 21,900 gas more for that refused call |
| `refusal_reason()`: a word that is not an address is a reason for `approved` only | It is a reason for any function | For X, `approveProposal` refuses a networkId with a bit above its low 160, with no data |
| `check_success()`: each argument word is decided nonzero | The first argument is left out | For X, `approveProposal` records with networkId zero |
| `check_success()`: topic 2 of the event is the networkId | The topic the path logged is expected | For X, topic 2 is zero, or the networkId without its top bit |
| `check_success()`: topic 3 of the event is the changeId | As above | For X, topic 3 is zero |
| `check_success()`: a path that stores logs once | A path with no log is not looked at further | For X, the word is stored and no event is logged |
| `check_success()`: the stored word holds the facts above the block number | The block number alone is accepted | For X, the stored word has no facts. In place, for every caller: the stored word keeps 8 bits of the code's length |

Why they pass: the tests plant one case for each check, and each of these checks has more than
one part. The tests plant a wrong topic 0 and a wrong topic 1, and no wrong topic 2 or 3. They
plant a second log, and no missing log. They plant a wrong block number in the stored word, and
no stored word in which the facts alone are wrong. They plant a write before a refusal with no
data, and none before a refusal with data. They plant a third argument that is not tested for
zero, and no first or second. They plant a refusal with another selector, and none with the
right selector and more bytes after it.

Four more hand-written weakenings, of the concrete calls' checks, pass the prover's class in
the same way (for one, only the first four bytes of a witness's revert data are compared). They
are a second line: the checks of the paths still stand, and no wrong runtime gets through on
them alone (SUSPECTED).

Fix: one planted runtime for each row, refused by the tool, and an entry in the kept list for
each weakening. Appendix A gives the eight runtimes.

### N-5. The tool's arithmetic has no test of its own (Low)

CONFIRMED. The tool decides what a path has proved by rewriting terms: `and_()`, `or_()`,
`binop()`, `keccak_term()`, with `width()`, `low_ones()` and the table `WIDTH`. No test calls
any of them. They are held only through the deployed runtime and the planted ones, which use a
small part of them. 96 single changes of them pass all 98 tests of the prover's class, and 32
of those let a wrong runtime through. All 32 pass all 170 tests.

| Rule | Changes that let a wrong runtime through | A wrong runtime (Appendix A) |
| --- | ---: | --- |
| `WIDTH`: the caller's 160 bits, the address's 160, the selector's 32, each one less | 3 | For X, the slot is keyed on the caller's low 159 bits. A fifth selector, `0xf66198c1`, runs `approveTransaction` for every caller. A second write hidden behind a mask of `ADDRESS` |
| `width()`: of an OR, of a shift, of a word read from memory, of any other term | 5 | For X, the first code byte loses its top three bits, or is dropped. For X, topic 2 lacks the networkId's top bit. Two hidden second writes |
| `low_ones()`: a mask with holes counts as a mask of low bits | 2 | In place, for every caller: the event's data, or the stored word, keeps bits 0 to 31 and bit 55 of the facts, so the code's length is cut to its low 8 bits and its top bit. A hidden second write |
| `and_()`: `x & 0`, a mask of a mask, a mask over an OR, a mask over a shift | 7 | Seven hidden second writes |
| `or_()`: `1 \| x` and `x \| 1` taken for `x` | 2 | For X, the stored block number has its low bit set |
| `binop()`: `a < b` on equal operands, the sign in a signed comparison, the rules for `x + 0`, `0 + x` and `x - 0` | 9 | Three hidden second writes. The event's data is the facts plus, or minus, the code's length over 256, for every caller. For X, the event's data is zero, or the facts negated |
| `keccak_term()`: where a run of bytes of one word starts, and a part of a word taken for the whole | 4 | For X, the changeId is the hash of the kind and the digest's last byte. Two hidden second writes |

A hidden second write is this: after the event, the runtime tests a condition that the weakened
rule folds to a constant. The weakened tool takes one side only and never walks the other. In
the EVM the condition has the other value, and for X the code there writes a second storage
slot. The tool as it stands does not fold the condition, walks both sides and reports two
`SSTORE`s.

These rules did not change in the three commits, or since review 7. The first addendum fuzzed
them against concrete arithmetic, found them right and did not ask what holds them. They are
right today (the same 43 runtimes fail). The finding is that a later edit of one token in them
would pass every test.

Fix: direct tests of the rules. 34 assertions were written and run here (Appendix B). All 34
hold on the tool as it stands, and at least one fails on each of the 32 changed tools
(CONFIRMED). Planting the runtimes of the table would do the same at more length.

### N-6. `main()` has no test, and CI takes its exit status (Low)

CONFIRMED. CI's proof of the build is one line, `python tools/prove_runtime.py`, and passes when
the exit status is 0. No test calls `main()`. All 36 single changes the program made to it pass
all 170 tests. So do the four changes to the two lines under it that call it.

Three were run from the command line, on the deployed runtime and on a wrong one (the event's
data keeps 8 bits of the code's length), with `--code-file` and `--address`:

| `main()` | The deployed runtime | The wrong runtime |
| --- | --- | --- |
| As it stands | Exit 0, the summary | Exit 1, six failures on standard error, no summary |
| `if result.failures:` never holds | Exit 0, the summary | Exit 0. Six failures on standard error, then the summary that says every path is right |
| It returns 0 where it returns 1 | Exit 0, the summary | Exit 0, six failures on standard error |
| The line that calls `main()` is removed | Exit 0, nothing printed | Exit 0, nothing printed |

With any of the three, CI's proof step is green for any build. The second also prints the
summary after the failures. `record_check()` and `read_code()` have tests, but the two lines of
`main()` that join the record's failure to the result do not: with them removed, an endpoint
that returns other code than the record's would not fail the run for that reason (SUSPECTED:
by reading; the change passes every test, CONFIRMED). With the test of `--code-file` and `--rpc`
made never to hold, the command would prove the build whatever file or endpoint it was given
(SUSPECTED: by reading, as this work had no build to run it on; the change passes every test,
CONFIRMED).

This was so at `50dd445`, and the first addendum missed it. Two other tools, the lock check and
the live check, have tests that call their `main()` and assert its result.

Fix: a test that calls `main()` with a code file. On the fixture it returns 0 and prints the
summary. On a planted runtime it returns 1, prints the failure to standard error and prints no
summary. One more with `read_code` replaced: code that is not the record's returns 1.

### N-7. The documents: one wrong number, one missing size (Informational)

CONFIRMED. The testing guide says the kept list holds 35 weakenings of review 7 "and 91 are
further ones". It holds 92. Nothing in the class pins the 92 or the 127, so the documents and
the list can part again unseen. The size of the second kind of added cost is not given anywhere
(see "The counts of instructions"). The row for N-3 says "Fixed" where the count is fixed and
the cost is not. `tools/prove_runtime.py` has a branch in `and_()` that does nothing and a
constant, `MASK56`, that nothing uses. Both were there before these commits.

### N-8. `WeakenedProverTest` runs weakened tools without a limit (Informational)

SUSPECTED as a risk, CONFIRMED as a fact. The class builds 127 weakened copies of the tool and
runs tests against them inside the test process. Five entries weaken the bounds that review 7's
L-4 was about. Today the tests named for those entries are bounded themselves, and the class
takes 12.2 seconds and 63 MiB. Nothing but care keeps a later entry from naming a test whose
runtimes take memory without end once a bound is gone, and the unit tests would then take the
machine's memory. A child process with a limit of memory and time for each weakened tool would
remove the risk.

## What stands between 8.8 and 9

Four changes. Each was tried here.

1. N-4: a planted runtime for each of the eight parts, refused by the tool, and the eight
   weakenings added to the kept list.
2. N-5: direct tests of the term rules and widths. The 34 assertions of Appendix B are enough
   for the 32 changes found.
3. N-6: a test of `main()`'s exit status and output, on the fixture and on a planted runtime.
4. N-7: "92" in the testing guide, an assertion in the class that pins the list's length, and
   one sentence that gives the size of the second kind of added cost.

With these four the tests and tools are a 9, if the same campaign, run again, finds no single
change that passes every test and lets a wrong runtime through. The campaign is described above
closely enough to repeat.

Not needed for the 9, and worth doing:

5. N-8: a limit of memory and time around each weakened tool.
6. Remove the branch of `and_()` that does nothing and the unused `MASK56`. They account for 18
   of the survivors and will show up in any later campaign.
7. A planted path one instruction over its count, so that a count cannot drift by one.
8. In the row for N-3, "Counted exactly" for "Fixed".

## What was not done

- No Forge, Halmos, Medusa or Slither run. The new Forge test was read. That it passes, and
  what three masks do to it, is the authors' report.
- 109 of the 181 survivors the program made were judged by reading. 105 of the 181 were run
  against the prover's class only.
- Only single changes were made. Two changes together were not tried.
- The gas figures come from the fee schedule and the reviewer's own interpreter. None was
  measured on an EVM.
- The wrong runtimes are built on `approveProposal` and on one chosen caller. The other two
  approve functions have the same shape and were not rebuilt with each fault.
- The sweep of one-byte changes of the first addendum was not repeated. The contract and the
  rules of the tool it rests on did not change.
- The tool's endpoint mode was not run again.
- Whether a failing named test of `WeakenedProverTest` fails at the assertion that holds the
  check was read for a sample, not verified for all 127.

## Appendix A: the wrong runtimes

All 43 are refused by the tool as it stands (CONFIRMED).

**The base.** The deployed runtime, with the `PUSH2` of the dispatcher's fourth comparison, at
`0x47`, pointed at a block appended after the code and before the metadata. The block is
`approveProposal` written by hand in the design's order: the signed test of the calldata's
length, `ADDRESS` against the address, each argument against zero, the facts, the root, the
changeId, the three hashes of the slot, the read of the slot, the write, the event, `STOP`, and
the four refusals. Before
`STOP` it runs `CALLER EXTCODESIZE` pairs, and one `JUMPDEST` when the number is odd, so that
its two recording paths run 297 and 298 instructions. With no fault this runtime passes the
tool (CONFIRMED). X is the caller `0x80000000000000000000000000000000DEADBEE0`. "For X" means
behind `CALLER PUSH20 X EQ PUSH2 .. JUMPI`, with `JUMPDEST`s added so that both arms run the
same number of instructions.

**Twenty runtimes with one fault in the base.**

| Runtime | The fault |
| --- | --- |
| A refused networkId | For X, after the length test: `PUSH1 4 CALLDATALOAD DUP1 PUSH20 2^160-1 AND EQ ISZERO`, and a jump to the no-data revert |
| networkId zero | For X, the zero test of the first argument jumps to the next instruction either way. A repeat with networkId zero returns `ZeroArgument`'s data |
| The first code byte, two forms | For X, the word read from memory is masked with `0x1fffff`, or with `0xffff`, before the length is joined to it |
| The slot's key | For X, the slot is keyed on `CALLER PUSH20 2^159-1 AND` |
| The changeId | For X, the changeId is the hash of two bytes: the kind and the digest's last byte |
| The stored word, three forms | For X, the facts are not joined to the block number. Or for X, `PUSH1 1 OR` on the word, with the 1 pushed above the word or swapped below it |
| The event's data, five forms | For every caller, `CALLER EXTCODESIZE PUSH1 8 SHR` is added to the facts with the facts above, added with the facts below, or subtracted from them. Or for X, the data is `0 << facts`, or `0 - facts` |
| The event's topics, three forms | For X, topic 3 is zero. For X, topic 2 is zero. For X, topic 2 is the networkId masked with `2^255-1` |
| No event | For X, the `LOG4` is left out |
| A long refusal | For X, the refusal of a zero argument returns 36 bytes from offset 28 |
| A refusal that writes | For every caller, the refusal of a zero argument runs `PUSH1 1 PUSH0 SSTORE` first |

**Sixteen runtimes with a hidden second write.** After the event the base runs a condition, then
`PUSH2 good JUMPI`, then `CALLER PUSH20 X EQ ISZERO PUSH2 good JUMPI PUSH1 1 PUSH0 SSTORE`, then
`JUMPDEST` at `good`. In the EVM the condition is zero and X writes slot 0. For the two marked
"jumps", the condition is not zero in the EVM and the code jumps to the hidden part.

| The condition | As instructions |
| --- | --- |
| `5 < 5` | `PUSH1 5 PUSH1 5 LT` |
| `-1 < 1`, signed (jumps) | `PUSH1 1 PUSH32 2^256-1 SLT` |
| `1 < -1`, signed | `PUSH32 2^256-1 PUSH1 1 SLT` |
| `CALLER & 0` | `PUSH0 CALLER AND` |
| `(CALLER << 8) & 0xff` | `CALLER PUSH1 8 SHL PUSH1 0xff AND` |
| `(CALLER & 0xff) & 0x0f` | `CALLER PUSH1 0xff AND PUSH1 0x0f AND` |
| `(CALLER \| CALLER << 8) & 0xff` (jumps) | `CALLER DUP1 PUSH1 8 SHL OR PUSH1 0xff AND` |
| `ADDRESS & (2^159-1) == ADDRESS` | `ADDRESS PUSH20 2^159-1 AND ADDRESS EQ` |
| `(CALLER << 96) & (2^255-1) == CALLER << 96` | `CALLER PUSH1 96 SHL DUP1 PUSH32 2^255-1 AND EQ` |
| `(CALLER \| (CALLER & 0xff) << 8) & 0xffff` equals itself unmasked | `CALLER DUP1 PUSH1 0xff AND PUSH1 8 SHL OR DUP1 PUSH2 0xffff AND EQ` |
| `((CALLER >> 159) & 1) & 2 == (CALLER >> 159) & 1` | `CALLER PUSH1 159 SHR PUSH1 1 AND DUP1 PUSH1 2 AND EQ` |
| `((CALLER >> 156) & 0xff) & 0x0f == (CALLVALUE & 0xff) & 0x0f` | `CALLER PUSH1 156 SHR PUSH1 0xff AND PUSH1 0x0f AND CALLVALUE PUSH1 0xff AND PUSH1 0x0f AND EQ` |
| `(CALLER \| CALLER << 8) & 0xff == (ADDRESS \| CALLER << 8) & 0xff` | `CALLER DUP1 PUSH1 8 SHL OR PUSH1 0xff AND ADDRESS CALLER PUSH1 8 SHL OR PUSH1 0xff AND EQ` |
| `(ADDRESS \| CALLER) & 0xff == (ADDRESS \| CALLVALUE) & 0xff` | `ADDRESS CALLER OR PUSH1 0xff AND ADDRESS CALLVALUE OR PUSH1 0xff AND EQ` |
| The hash of the digest's last two bytes equals the hash of the digest | The digest stored at 96, then `PUSH1 2 PUSH1 126 KECCAK256 PUSH1 32 PUSH1 96 KECCAK256 EQ` |
| The hash of the digest's last byte equals the hash of the byte before it | The digest stored at 96, then `PUSH1 1 PUSH1 127 KECCAK256 PUSH1 1 PUSH1 126 KECCAK256 EQ` |

**Seven runtimes that change the deployed code in place.**

| Runtime | The change |
| --- | --- |
| The event's data keeps 8 bits of the code's length | The `PUSH7` at `0x2fe` pushes `0x000000ffffffff` |
| The stored word keeps 8 bits of the code's length | The `PUSH15` at `0x2dd` pushes `0xffffffff` shifted left 64 bits |
| The test for a caller without code reads 8 bits of the length | The `PUSH7` at `0x271` pushes `0x000000ffffffff` |
| The same three with a mask of bits 0 to 31 and bit 55 | The value pushed is `0x800000ffffffff`, shifted left 64 bits for the stored word |
| A fifth selector | The first 74 bytes are written again: the value test without its `DUP1` and `POP`, and the first comparison as `DUP1 PUSH4 0x7fffffff AND PUSH4 0x766198c1 EQ PUSH1 0x4e JUMPI`, with `PUSH1` targets in the other three, so that every path keeps its count. A call of `0xf66198c1` then runs `approveTransaction` |

## Appendix B: 34 assertions on the term rules

`C` is the caller's term, `A` the address's, `S` the selector's, `V` the call value's, `cd` the
calldata word at 4, `w` the 32 bytes of `cd` as `word_bytes()` gives them, and `M` is 2^256 - 1.
Each holds on the tool at `6fcb672`. Each of the 32 changed tools of N-5 fails at least one
(CONFIRMED).

| Rule | Assertions |
| --- | --- |
| `width()` | `width(C) == 160`. `width(A) == 160`. `width(S) == 32`. `width(cd) == 256`. `width(("or", C, ("shl", 8, ("and", C, 255)))) == 160`. `width(("shl", 96, C)) == 256`. The width of a word read from memory with 29 zero bytes and then three bytes of a term is 24 |
| `low_ones()` | `low_ones(0xff) == 8`. `low_ones(2) == 0`. `low_ones(5) == 0` |
| `and_()` | `and_(C, 0) == 0`. `and_(("and", cd, 0xff), 0x0f) == ("and", cd, 0x0f)`. `and_(or_(cd, ("shl", 8, cd)), 0xff) == ("and", cd, 0xff)`. `and_(or_(A, C), 0xff) == or_(("and", A, 0xff), ("and", C, 0xff))`. `and_(("shl", 8, C), 0xff) == 0` |
| `or_()` | `or_(0, C) == C`. `or_(C, 0) == C`. `or_(1, C) != C`. `or_(C, 1) != C` |
| `binop()` | `LT` of 5 and 5 is 0. `SLT` of `M` and 1 is 1. `SLT` of 1 and `M` is 0. `ADD` of `cd` and 0 is `cd`, and of 0 and `cd` is `cd`. `SUB` of `cd` and 0 is `cd`. `ADD` of `cd` and 5 is `("add", cd, 5)`, and of 5 and `cd` is `("add", 5, cd)`. `SUB` of `cd` and 5 is `("sub", cd, 5)`, and of 0 and `cd` is `("sub", 0, cd)`. `SHL` with operands `cd` and 0 is `("shl", cd, 0)` |
| `keccak_term()` | Of `w`: `("keccak", (("w", cd),))`. Of `w[30:]`: `("keccak", (("p", cd, 30, 32),))`. Of `w[31:]`: `("keccak", (("p", cd, 31, 32),))`. Of `w[30:31]`: `("keccak", (("p", cd, 30, 31),))` |
