# Review 7, third addendum: the tests and tools at `5bb8336`

This addendum re-scores the tests and tools of 6529 Approvals a third time. It covers the
repository at commit `5bb8336` against `6fcb672`, the commit the second addendum scored. Four
commits lie between the two. `2f644b4` changes the tool and its tests. `50d762f`, `51978fd` and
`5bb8336` change documents only. The reviewer wrote none of the code, none of the tests and none
of the fixes.

Each statement is marked CONFIRMED when the reviewer reproduced it, and SUSPECTED when it rests
on reading or on an estimate. Forge, Halmos, Medusa and Slither were not run for this addendum.
The Python tools were run, without a network. Every changed tool and every planted runtime ran
in a process limited to 2 GiB of memory and 170 seconds. Three changed tools did not end and
were stopped at 170 seconds. Each of the three was run again alone and was stopped again. The
slowest other run of the prover's classes against a changed tool took 11.9 seconds.

## Scores

| | Review 7 | First addendum | Second addendum | Now |
| --- | --- | --- | --- | --- |
| The contract | 9 of 10 | 9 of 10 | 9 of 10 | 9 of 10. It stands |
| The tests and tools | 7 of 10 | 8.5 of 10 | 8.8 of 10 | 9.0 of 10 |

The contract's score stands because the contract did not change. `src/`, `test/` and `script/`
are the same at `6fcb672` and at `5bb8336`, and `tools/` is the same at `2f644b4` and at
`5bb8336` (CONFIRMED). Nothing found here touches the contract.

The tests and tools rise from 8.8 to 9.0. They are a 9.

The second addendum named four changes and one condition: "the same campaign, run again, finds
no single change that passes every test and lets a wrong runtime through". The four changes
were made, and so were the four that the 9 did not need (CONFIRMED, below). The same campaign
was then run again here, on the tool as it stands.

- The reviewer's program, run afresh on the new source, makes 1,247 single changes. 1,241 fail
  a test. The six that pass change nothing the tool does, and none of the six accepts a wrong
  runtime (CONFIRMED). At `6fcb672`, 181 of 1,268 passed. 32 of them let a wrong runtime
  through, and 40 more were in `main()` and the two lines that call it.
- All 102 weakenings written by hand fail a test, each by an assertion (CONFIRMED). At
  `6fcb672`, 14 passed.
- The tool as it stands refuses each of the 43 wrong runtimes (CONFIRMED).

So the condition is met.

The score is 9.0 and not more because a wider search found two more parts of the tool that no
test holds. That search made 2,594 single changes of ten kinds that no program had made
before. Four of them pass the tests and let a wrong runtime through. Three of the four are one
weakening of one line (N-9), and the fourth is another (N-10). Both findings are Low. Both are
gaps in what holds the tool, not faults in the tool. Each needs one small test to close.

The tool itself is right today. 48 wrong runtimes were built, 43 for the second addendum and
five here, and the tool as it stands refuses every one (CONFIRMED). 45 of them do something
other than the design on some call. Two of the new five refuse a call with value as the design
does and spend more work on it than its count allows. In one the wrong write sits on a path
that no call takes.

## What became of N-4 to N-8

Each row was checked in the code and by running it, not in the documents' account of it.

| Finding | Status | What was checked |
| --- | --- | --- |
| N-4. Eight parts of the checks were held by no test | Fixed | CONFIRMED. `ProveRuntimeTest` plants a runtime for each of the eight parts, and each test lists the exact failures the tool must give. Each of the eight weakenings is in the kept list of `WeakenedProverTest`, seven of them in both written forms and the one of the first argument in its one form. Each fails the tests named for it, by an assertion. The four weakenings of the concrete calls' own checks fail a test now. With its one part weakened, the tool passes every path of the runtime planted for it, for all 31 entries of that kind. The whole proof of such a weakened tool still refuses 29 of the 31 runtimes, through the counts or the concrete calls. See the documents below |
| N-5. The tool's arithmetic had no test of its own | Fixed | CONFIRMED. `TermRulesTest` has 12 tests. All 34 assertions of the second addendum's Appendix B are in it, read one by one. Two tests go further: nine operations on each two of 40 terms and constants and on 4,000 terms built from them, under seven sets of values, and 3,000 strings of memory bytes. Of the program's 236 changes to the six term rules, two pass, and one of its 19 to `word_of()`. None of the three lets a wrong runtime through. At `6fcb672`, 90 of the 254 changes to the six rules passed, and 32 changes of the rules and of the table of widths let a wrong runtime through |
| N-6. `main()` had no test, and CI takes its exit status | Fixed | CONFIRMED. `ProveRuntimeMainTest` has 10 tests, and one runs the tool as a command and reads its exit status. All 36 changes the program makes in `main()` fail. So do the six it makes in the two lines that call `main()`, four of them at the command test alone. At `6fcb672` all 36 passed, and so did four changes of the two lines |
| N-7. One wrong number, one missing size | Fixed | CONFIRMED. The class pins the three lengths of the kept list, 35, 28 and 159, and the 31 entries that have a planted runtime. The testing guide gives the size of both kinds of added cost, and its figures are the second addendum's. The row for N-3 says "Counted exactly". The branch of `and_()` that did nothing and the unused `MASK56` are gone |
| N-8. `WeakenedProverTest` ran weakened tools in the test process, with no limit | Fixed | CONFIRMED. The weakened copies run in a process of their own. The operating system holds it to 2 GiB, a thread ends it when one copy has run for 60 seconds, and the class ends it after 170. A test shows both limits. The class passed here inside the reviewer's own limits. The limit is needed: three changed tools of this campaign did not end within 170 seconds |

All 227 tests of `tools/test_tools.py` pass on the tool as it stands, in 42 seconds (CONFIRMED).

## The tests of the tool, attacked again

The tool has four test classes of its own: `ProveRuntimeTest` with 131 tests, `TermRulesTest`
with 12, `ProveRuntimeMainTest` with 10 and `WeakenedProverTest` with 6. A changed tool was
built in memory and run against the first three, 153 tests. The one test that runs the tool as
a command was run against each change that passed the other 152. "Passes" below means passes
these 153. Four changed tools were also written to a file, in a copy of the repository, and run
against all 227 tests.

### The same campaign: 1,247 changes made by the reviewer's program

The program is the second addendum's, run afresh on the tool's new source. It turns each
comparison into a neighbour, moves each number by one, swaps `and` with `or` and `all` with
`any`, drops each `not`, makes the test of each `if` and of each conditional expression always
hold and never hold, removes each statement it can, a `raise` among them, and makes a `return
None` return a reason.

| Part of the tool | Changes | Pass |
| --- | ---: | ---: |
| `refusal_reason()`, `check_refusal()`, `check_success()`, `check_work()`, `prove()` | 243 | 0 |
| `run()` | 168 | 0 |
| `execute()` and `witnesses()` | 207 | 0 |
| The term rules: `and_()`, `or_()`, `width()`, `low_ones()`, `binop()`, `keccak_term()`, `word_of()` | 255 | 3 |
| `read_code()`, `record_check()`, `build_runtime()`, `main()` | 62 | 0 |
| The top level: constants, tables, and the two lines that call `main()` | 107 | 2 |
| 25 smaller functions, `evaluate()`, `decide()`, `base()`, `parts()`, `span()` and `canonical()` among them | 205 | 1 |
| All | 1,247 | 6 |

1,241 fail: 998 by an assertion and 243 by an exception in the changed tool (CONFIRMED). The
six that pass were read, and each changes nothing the tool does:

- two remove or move the line that puts the tool's folder on Python's path, which Python has
  there already;
- `a < 256` becomes `a <= 256` in the rule for a left shift, and a shift by 256 is zero either
  way;
- the default of a search for the first byte that is not zero becomes 33, where 32 gives the
  same width of one bit;
- `word_of()` takes the term from the second byte of a word and not the first, and all 32
  bytes hold the same term;
- a concrete read grows memory when its length equals what is asked, by no bytes.

### 102 weakenings written by hand

These are the 101 of the second addendum, their texts matched to the new source, and one that
was left out then because the kept list already held it. Each text occurs once in the tool. All
102 fail a test, and each by an assertion (CONFIRMED).

### 2,594 changes of ten new kinds

The condition for the 9 is the campaign above. This part goes past it. A second program of the
reviewer's makes the single changes that neither the first program nor the repository's two
programs make. Appendix B lists the ten kinds. 21 of its changes leave the syntax tree as it
was and are not counted.

| Kind of change | Changes | Fail | Pass |
| --- | ---: | ---: | ---: |
| A call replaced by one of its arguments | 535 | 513 | 22 |
| A name replaced by a sibling | 459 | 443 | 16 |
| One element of a tuple, list, set or dict removed | 422 | 413 | 9 |
| Two neighbours swapped | 351 | 236 | 115 |
| An assignment removed | 212 | 210 | 2 |
| Two arguments of a call swapped | 198 | 168 | 30 |
| A comparison made `True` or `False` | 124 | 121 | 3 |
| A `return`, `break` or `continue` removed | 119 | 117 | 2 |
| One operand of an `and` or an `or` dropped | 92 | 80 | 12 |
| A loop that skips its first or its last turn | 82 | 74 | 8 |
| All | 2,594 | 2,375 | 219 |

Of the 2,375 that fail, 1,346 fail by an assertion, 1,026 by an exception, and three by running
until they were stopped at 170 seconds: two that take the limit out of `parts()` and one that
takes the progress out of `base()` (CONFIRMED).

Four of the 219 that pass let a wrong runtime through (CONFIRMED):

- three changes of one line of `evaluate()`, which are N-9;
- one change of the loop of `check_work()`, which is N-10.

The other 215 accept the deployed code and refuse all 48 wrong runtimes (CONFIRMED). They were
read one by one (SUSPECTED). Almost all are of three sorts. The order of entries is changed
where the order means nothing: a dict, a tuple of opcodes, the two sides of an `EQ`, the
operands of `max`. A test is dropped that its neighbour implies. A type annotation is changed.
A few change what a reader sees and not what the tool decides. They are listed under "Seen, and
not findings".

### The repository's own rerun, checked

`docs/security/reviews.md` reports a rerun made by the repository's author with the reviewer's
program and with two further programs. Its numbers were taken as claims and checked on the
author's own lists.

| Claim | Verdict |
| --- | --- |
| The first program makes 1,247 changes, 1,241 fail and six pass | CONFIRMED. The author's list is the reviewer's fresh list, byte for byte. The six are the six above, and the page describes each rightly |
| Each of the 101 hand-written weakenings fails, and the tool refuses the 43 wrong runtimes | CONFIRMED |
| The second program makes 1,051 changes, and 51 pass now | CONFIRMED: 1,000 fail and 51 pass |
| Of the 51, two change the size of a cache, seven a type annotation, and 42 a comparison or a number that no value can tell apart | CONFIRMED by reading each of the 51. One of the 42 is an operator and not a comparison or a number: a concrete call's memory grows by more zero bytes than it needs, and nothing can tell |
| The third program makes 389 changes, and 41 pass now | CONFIRMED: 348 fail, two of them at the command test alone, and 41 pass |
| Of the 41, 33 are names in the table of opcodes, six are labels of the witnesses' values, one is the name of a term and one a type annotation | CONFIRMED by reading each. The six labels change which arbitrary values the witnesses use, and not what the witnesses check |
| None of the 98 lets through any of the 43 wrong runtimes | CONFIRMED, and for the five new runtimes too |
| 2,687 changes, 2,589 fail, 98 pass | CONFIRMED |
| 105 of the second program's changes and 51 of the third's passed before the last tests were added, and 64 of those were gaps | Not checked. These are counts of states between two commits, and the repository does not hold those states. Each kind of gap the page names has a test now (read for a sample) |

One thing the page does not say. "Pass every test" was measured there as it is here: on the
three classes of the prover, with the command test. `WeakenedProverTest` fails any tool in
which a text of the kept list no longer occurs once, whatever the change does. 14 of the 98
change such a text, and so do 82 of the 219. A reader who runs all 227 tests against one of
those gets failures of the list's own bookkeeping, as two of them did here. That is the class
doing what it says. It is not a test of what the change does, as N-9 shows.

### Two changes together

The repository's page says that two changes together were not tried. A sample was tried here:
60 pairs drawn by a fixed seed from 136 changes that pass the 152 tests. 59 pairs pass all 153.
The sixtieth fails the command test, as one of its two changes does alone. None of the 60
accepts a wrong runtime (CONFIRMED). This is a sample and proves nothing about the rest.

### Do the survivors matter?

| Survivors | Number | Let a wrong runtime through |
| --- | ---: | ---: |
| Made by the reviewer's first program | 6 | 0 |
| Made by the repository's second program | 51 | 0 |
| Made by the repository's third program | 41 | 0 |
| Made by the reviewer's second program, of the ten new kinds | 219 | 4 |
| Pairs of the above | 59 | 0 |

Each of these 376 changed tools was run on the deployed code and on each of the 48 wrong
runtimes (CONFIRMED). Each accepts the deployed code.

## The counts of instructions (N-3)

Nothing in the counts changed since `6fcb672`. The runtime with the four functions written by
hand and padded with `CALLER EXTCODESIZE` is still accepted with every count exact (CONFIRMED).
The testing guide now gives the size of this: the needed and the reviewed counts, the 152 to
193 free instructions, about 7,200 to 9,200 gas on a first approval and about 3,000 on
`approved`, and the 46 and 292 of `approveTransaction`'s refusal of a missing argument. Each
figure is the second addendum's (CONFIRMED by comparing them; the gas figures stay SUSPECTED, as
they were, since none was measured on an EVM).

N-10 below is a gap in the tests of the count check itself.

## The documents

Checked at `5bb8336`: `docs/security/reviews.md`, `docs/testing.md`, `CHANGELOG.md` and
`docs/development.md`, each sentence that these commits added or changed.

| Text | Verdict |
| --- | --- |
| `reviews.md`, the third look's opening: the date, the commit, 8.5 to 8.8, 1,369 changes as 1,268 and 101, 43 runtimes, "no fault in the tool and five gaps" | True |
| The rows for N-5, N-6, N-7 and N-8 | True, sentence by sentence (CONFIRMED) |
| The row for N-4: "as the review wrote it and as it wrote it again on a neighbouring line" | Nearly. Seven of the eight are in the list in two forms. The one of the first argument was written once and is in the list once. `testing.md` counts rightly: eight of the third look's weakenings are in the list twice, the seven and the one of a count that may differ by one |
| The row for N-4: "the tool with that one part weakened accepts the planted runtime, so the part is all that refuses it" | Says more than the test shows. The class asserts that the weakened tool passes every path of the runtime. The whole proof of the weakened tool still refuses 29 of the 31 planted runtimes, by the counts or by the concrete calls (CONFIRMED). So the part is all that refuses the runtime among the checks of a path. `testing.md` says "passes every path of the runtime", which is right. The row for N-1 has the same word, "accepts". The second addendum called that row true and should have read it as closely |
| "Three more changes came of it": a path one over and one under its count, the bound of 16 open paths with a test at its edge, the sixth kind of caller | True (CONFIRMED) |
| The three paragraphs on the rerun | True where they could be checked. See the table above |
| `testing.md`: 222 weakenings as 35, 28 and 159; 31 entries with a planted runtime as 15 and 16; the limits of 2 GiB, 60 and 170 seconds | True (CONFIRMED) |
| `testing.md`: the paragraphs on `TermRulesTest` and on `ProveRuntimeMainTest` | True. Each sentence names something a test does (CONFIRMED by reading the tests) |
| `testing.md`: the table of bounds, the 129 calls, the six kinds of caller, the seven opcodes that touch memory, the 14 that build a term | True (CONFIRMED) |
| `testing.md` and `CHANGELOG.md`: 2,687 changes, 2,589 fail, 98 pass, "change nothing the tool does" | True (CONFIRMED) |
| `CHANGELOG.md`: 222, 1,369, the bound of 16, the sixth caller | True. "64 further gaps" is the sum of the two counts that were not checked |
| `docs/development.md`: `ProveRuntimeMainTest` expects the summary word for word, with the code hash | True |
| `reviews.md`, the row for M3 of review 6: "from four kinds of caller" | Out of date. There are six kinds now. The row tells what the fix was when it was made, so this is a matter of wording |

No document gives the number of tests, so that number cannot fall behind.

## New findings

### N-9. A comparison of a pinned term with another term (Low)

When a path finds that a term equals a constant, the tool pins the term. `evaluate()` then
decides every later `EQ` of that term with a constant, without a fork. An `EQ` of a pinned term
with another term must stay undecided, so that the path forks and the tool looks at both
branches. One line holds this:

```python
            if isinstance(c, int) and x in path.pinned:
```

No test holds the first half of that test. With `isinstance(c, int)` dropped, the tool decides
that a pinned term never equals another term. It makes no fork, and it never looks at the
branch behind the comparison. The second program made this change in three forms: the operand
dropped, `isinstance(c, int)` replaced by `c`, and replaced by `int`. All three pass the 153
tests. Each accepts three runtimes that hide a second `SSTORE` behind such a comparison, which
the tool as it stands refuses with "makes 2 SSTOREs, not one" (CONFIRMED). Appendix A has the
runtimes. A call reaches the hidden write in two of them: an id whose low 32 bits are the
function's selector, and a networkId equal to the contract's address.

Run against all 227 tests, the first two forms fail two tests of `WeakenedProverTest`
(CONFIRMED). Both failures say that a text of the kept list no longer occurs once: the line is
the text of the entry "a comparison with a term the path has pinned is asked again". Neither
failure says what the change does. The same weakening written on the line before, with the kept
line left as it is, passes all 227 tests and accepts the same three runtimes (CONFIRMED):

```python
        for c, x in ((b, a), (a, b)):
            if x in path.pinned and isinstance(c, tuple):
                return (c == path.pinned[x]) == truth
```

`test_what_a_path_has_decided` pins `SELECTOR` and `CALLER` and asks for comparisons with
constants only.

To close it: one assertion in that test, that `evaluate()` gives `None` for an `EQ` of a pinned
term with another term, asked both ways round. A planted runtime with a write behind such a
comparison would hold it from the outside too, and a kept-list entry would keep it held.

### N-10. The count of the last path (Low)

`check_work()` walks every path the tool explored and holds each to its count. A change that
makes the loop leave out the last path passes all 227 tests (CONFIRMED):

```python
    for name, ending, steps, pc in list(result.work)[:-1]:
```

On the deployed code the last path is the refusal of a call with value, which runs 11
instructions against a count of 43. A runtime in which that refusal runs 44 instructions, and
every other path runs its reviewed count, is refused by the tool as it stands and accepted by
the changed tool. So is one in which it runs 400 (CONFIRMED). Filled with `CALLER EXTCODESIZE
POP`, that is about 13,000 gas more for a call that is refused (SUSPECTED, from the fee
schedule). The cost falls on a caller who sends value by mistake, and nothing else changes.

The gap is wider than the last path. A family of 62 changes was made by hand, each leaving out
one path by its place in the tool's order, 31 counted from the first path and 31 from the last.
27 of the 62 pass (CONFIRMED). Read together they say which counts a test holds. The tests hold
the count of each of the seven paths that record or answer, and of ten of the 24 refusals: the
six of a repeat, the two of `approved`, short calldata and a fifth selector. No test fails when
the check leaves out one of the other 14: the seven refusals of a zero argument, the three of a
delegatecall, the approve functions' three of a missing argument, and the one of a call with
value. The tests plant more work on every path at once, and that sends only a function's
longest refusals past its count.

This is not a way for a wrong runtime to pass today. The check is one loop with one rule for
every path, and it is right. The finding is that a later slip in that loop, of the kind a slice
or a filter makes, would pass.

To close it: a test of `check_work()` on a made-up result, in which each of the 31 paths in
turn runs one instruction past its limit and the check must name that path and no other. A
planted runtime in which the refusal of a call with value runs 44 instructions, and a kept-list
entry, would hold the last path from the outside.

### Seen, and not findings

These changes pass, and none changes a verdict (SUSPECTED, by reading; none accepts a wrong
runtime, CONFIRMED):

- The witnesses' check of `approved` no longer looks at logs. The proof's own check of the
  path, "writes state", still refuses such a runtime. No test has the witnesses alone report
  it.
- `check_success()` no longer asks whether `approved` returned at all. A runtime whose
  `approved` ends in `STOP` then crashes the tool where it should fail the proof with a
  message. The exit status is not zero either way.
- `read_code()` no longer catches one kind of error, of the two kinds that no test raises. An
  endpoint that cannot be read then ends the tool with a traceback and not with its own
  message.
- `describe()` leaves the first or the last byte out of its test of revert data, which changes
  the words of a failure in one case.
- `span()` records the end of the last memory access and not the highest. Only the summary's
  figure for memory can change.

## The 9, and what would take the tests further

The tests and tools are a 9. Nothing more is needed for it.

Three things would close what this addendum found. None was made as a change to the
repository, which the reviewer does not write to. The first two were tried as assertions
against the tool and against the changed tools (CONFIRMED).

1. N-9: the assertion on `evaluate()`, a planted runtime and a kept-list entry. The assertion
   holds on the tool as it stands and fails on each of the four forms of the weakening.
2. N-10: the test of `check_work()` on a made-up result, a planted runtime for the refusal of a
   call with value, and a kept-list entry. The test holds on the tool as it stands. It fails on
   the change of N-10 and on each of the family's 62.
3. In `docs/security/reviews.md`, "passes every path of" for "accepts" in the rows for N-1 and
   N-4, and "seven of the eight" where the row for N-4 says each was written twice.

A fourth look would not start from the same programs. The two programs of the reviewer and the
two of the repository now make 5,281 single changes, and four of them matter. The next gaps, if
there are any, are more likely to be found the way N-10's family was: by asking of each check
that walks a list whether a test would notice one entry left out.

## What was not done

- No Forge, Halmos, Medusa or Slither run. `src/`, `test/` and `script/` did not change.
- No network. The tool's endpoint mode was not run, and neither was its build mode, which reads
  Forge's output. Both have tests that stand in for the endpoint and the build, and those tests
  were run.
- A changed tool was run against the prover's three classes, 153 tests, and not against all
  227. Five tools were run against all 227: the tool as it stands, two forms of N-9 as the
  program made them, N-9 written on the line before, and N-10.
- The command test was run against the changes that passed the other 152 tests, and not
  against the changes that had already failed one.
- The 215 other survivors of the ten new kinds were judged by reading and by the 48 runtimes.
- Pairs of changes: a sample of 60.
- The family of 62 changes names a path by its place in the tool's order on the deployed code.
  In a planted runtime with more paths, the same place is another path. The list of 14
  refusals is what the two directions say together. A wrong runtime was built for one of the
  14, the refusal of a call with value.
- The counts that the repository's page gives for states between two commits were not checked.
- The gas figures come from the fee schedule. None was measured on an EVM.
- The wrong runtimes are built on `approveProposal`, on one chosen caller, and on the refusal
  of a call with value. The other two approve functions were not rebuilt with each fault.
- Whether each named test of the 222 kept weakenings fails at the assertion that holds the
  check was not verified one by one. The class asserts that each fails by an assertion and not
  by an exception.

## Appendix A: the five new wrong runtimes

The 43 wrong runtimes of the second addendum are in its Appendix A. Five were added here. The
tool as it stands refuses each (CONFIRMED).

Three hide a second `SSTORE` in `approveProposal`, written by hand in the design's order. After
the event the code computes a condition and jumps to the hidden part when it holds. The hidden
part is `CALLER PUSH20 X EQ ISZERO`, a jump past the write, and `PUSH1 1 PUSH0 SSTORE`, for one
chosen caller X. Each runtime is padded with `JUMPDEST`s so that every path the tool sees runs
its reviewed count.

| Runtime | The condition | Does a call reach the write? |
| --- | --- | --- |
| Behind the id | `PUSH0 CALLDATALOAD PUSH1 224 SHR`, `PUSH1 36 CALLDATALOAD PUSH4 0xffffffff AND`, `EQ` | Yes: X, with an id whose low 32 bits are `approveProposal`'s selector |
| Behind the networkId | `ADDRESS PUSH1 4 CALLDATALOAD EQ` | Yes: X, with the contract's address as networkId |
| Behind the caller | `PUSH0 CALLDATALOAD PUSH1 224 SHR`, `CALLER PUSH4 0xffffffff AND`, `EQ` | No: X's low 32 bits are not the selector. The tool as it stands refuses the path all the same, since it does not ask whether a path's conditions can hold together |

The tool's first failure for each is "a path through approveProposal makes 2 SSTOREs, not one".

Two give the refusal of a call with value more work. At pc 5 the deployed code's test of the
value is replaced by `CALLVALUE ISZERO PUSH2 z JUMPI PUSH2 v JUMP`. Block `z` is three
`JUMPDEST`s and a copy of the dispatcher, so that every other path runs its reviewed count.
Block `v` is a `JUMPDEST`, the added work, and `PUSH0 PUSH0 REVERT`.

| Runtime | The added work | The tool's failure |
| --- | --- | --- |
| One over the count | 31 `JUMPDEST`s | A path through no function runs 44 instructions before it reverts; the reviewed runtime's longest refusal there runs 43 |
| At the bound of a path | 387 `JUMPDEST`s | The same, with 400 instructions |

With 30 `JUMPDEST`s the refusal runs 43 instructions and the tool accepts the runtime. That is
the first kind of added cost that the testing guide names, and not a fault.

## Appendix B: the ten new kinds of change

The reviewer's second program walks the tool's syntax tree, as the first does. For each place
it makes one change and writes the tool again.

| Kind | What it does |
| --- | --- |
| A call replaced by one of its arguments | `int(a == b)` becomes `a == b`, and `isinstance(c, int)` becomes `c`, or `int` |
| A name replaced by a sibling | A name becomes a neighbour in a list of names of the same sort: the masks, the symbols, the endings, the reasons, the bounds, and pairs such as `key` and `value` or `.stores` and `.logs`. `MASK32` becomes `MASK64`, and `MISSING` becomes `DIRTY` |
| One element removed | From a tuple, a list, a set or a dict that is written out |
| Two neighbours swapped | In the same four, and in the targets of an assignment |
| An assignment removed | Inside a function. The statement becomes `pass` |
| Two arguments of a call swapped | Each two that stand side by side |
| A comparison made `True` or `False` | Where the comparison is not the whole test of an `if`, a `while` or a conditional expression. The first program covers the `if` and the conditional expression |
| A `return`, `break` or `continue` removed | The statement becomes `pass`, and the code falls through |
| One operand of an `and` or an `or` dropped | Each operand in turn |
| A loop that skips a turn | The first turn, or the last |

A change whose text differs but whose syntax tree is the same was left out. There were 21.
