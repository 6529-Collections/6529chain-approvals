# Review 7: Approvals version 2, its tests and its tools

An independent review of `src/Approvals.sol` as committed at `ae330e0` and deployed on Sepolia at
`0x9636A7BD8Fa653d9CB1A718B7CccEeb97215603e`, and of the tests and tools that check it, as they
stood at `70251da`. The reviewer wrote none of the code.

Not reviewed: the documents (`README.md`, `STUDY.md`, `DESIGN-NOTES.md`, `docs/`), and the
`LiveCheckTest` and `LocksTest` classes of `tools/test_tools.py`.

Not run: Forge, Halmos, Medusa and Slither. Every statement below about what a Forge test would do
is marked SUSPECTED and comes with the test's source in Appendix C. Everything marked CONFIRMED
was reproduced in Python on the runtime in `test/fixtures/approvals-runtime.hex`, or read from
Sepolia.

## Verdict

I found no defect in `src/Approvals.sol`, and nothing that calls for a new deployment. On every
input an Ethereum network can produce, a call writes one word and one event for the caller's own
address, at the slot the vectors give, and nothing else. I confirmed that by reading all 998 bytes
of the runtime's code, by recomputing the vectors with a separate Keccak-256, and against the four
records on Sepolia. The limits are in what a record means, not in how it is written: the code
facts describe the caller, they are cheap to imitate, and they do not say which delegate an
EIP-7702 account had or who made a contract wallet call. The tests are broad, and their expected
values are computed apart from the contract. The weak part is `tools/prove_runtime.py`. What it
proves about writes held against 25,710 one-byte changes of the runtime. It proves nothing about
refusals, so thirteen wrong runtimes I built pass it, among them a kill switch and a time bomb.
It also has no bound on memory: more than 500 one-byte changes make it take memory without end.

**Scores: the contract 9 out of 10. Its tests and tools 7 out of 10.**

No finding is Critical or High. No finding needs a change to `src/Approvals.sol`.

| # | Severity | Finding | Status | Needs a change to |
| --- | --- | --- | --- | --- |
| M-1 | Medium | The prover does not prove that an honest call succeeds | CONFIRMED | tools |
| L-1 | Low | The prover accepts `approved()` taking ether; no Forge test sends it ether | CONFIRMED for the tool, SUSPECTED for the tests | tools, tests |
| L-2 | Low | The prover does not check argument decoding or return data | CONFIRMED | tools, tests |
| L-3 | Low | The prover has no model of gas or of memory size | CONFIRMED | tools |
| L-4 | Low | A one-byte change of the runtime makes the prover take memory without end | CONFIRMED | tools |
| L-5 | Low | Two masks in the contract have no test of behavior | SUSPECTED | tests |
| L-6 | Low | Calls that decide what a record means are never made in a test | SUSPECTED | tests |
| I-1 | Informational | What the code facts prove, and what they do not | CONFIRMED | text |
| I-2 | Informational | In block 0 the stored word of a caller without code is zero | CONFIRMED | text |
| I-3 | Informational | An approval cannot be renewed | CONFIRMED | text |
| I-4 | Informational | Revert data is outside the proof | CONFIRMED | tools, if wanted |
| I-5 | Informational | The deploy script's check after deploying is a simulation | CONFIRMED | text |
| I-6 | Informational | The vectors' list of events to skip lacks one shape | CONFIRMED | tools |
| I-7 | Informational | Every gas figure in the tests is a Cancun figure | CONFIRMED | text |

## Findings

### M-1 (Medium, CONFIRMED). The prover does not prove that an honest call succeeds

**Where.** `tools/prove_runtime.py`, lines 498 to 501, 605 to 612 and 767 to 813.

**What is wrong.** The tool walks every path of the runtime. A path that ends in STOP or RETURN is
checked in full. A path that ends in REVERT is counted and dropped (lines 498 to 501): the tool
never asks why it reverts. Two things then stand in for "the functions work". One is that each
approve function has some path that records, for a caller with code and for one without (lines
605 to 612). The other is the 49 concrete calls (lines 767 to 813), all made by one caller, for
one network, in block 21,000,000, with four shapes of caller code and one set of arguments.

So a runtime may refuse any class of honest call and still pass, as long as its refusal misses
those 49 calls. The tool's own description says that "a wallet refused outright by a REVERT stays
outside a path-by-path proof" (lines 24 to 26). The gap is wider than one wallet. A refusal can be
keyed on the block number, on storage, on the arguments or on the caller's code.

**How I confirmed it.** I built seven runtimes from the fixture. Each adds a short block of code in
front of the three approve functions and changes nothing else. `prove(runtime, address)` returns
no failures for each. Appendix A builds them byte by byte and prints the result. I also ran each
on concrete calls, with the tool's own `execute`, to see that it does what the table says.

| Runtime | What it does | The concrete calls that show it |
| --- | --- | --- |
| G | Refuses one chosen caller | That caller's `approveProposal` reverts. The original takes it. |
| H | A kill switch: once one chosen account has approved one chosen proposal, every later approval by anyone reverts | A wallet approves. The chosen account approves. Another wallet's approval then reverts. The original takes it. |
| I | A time bomb: no approvals from block 30,000,000 on | Block 29,999,999 is taken. Block 30,000,000 reverts. |
| J | Approvals only in block 21,000,000, the block of the tool's own calls | Block 21,000,001 reverts. |
| K | Refuses every caller whose code is 171 bytes long, the length of a Safe v1.4.1 proxy | A caller with 171 bytes of code reverts. One with 172 bytes is taken. |
| L | One chosen digest can never be approved, by anyone | That digest reverts. Any other is taken. |
| M | One chosen network can never be approved for | That network id reverts. Any other is taken. |

```
$ python -B review7_mutants.py        (Appendix A, run from the repository root)
the deployed runtime: no failures
...
G  one caller is refused: ACCEPTED, no failures
H  kill switch: one account's own approval stops all later approvals: ACCEPTED, no failures
I  time bomb: no approvals from block 30,000,000: ACCEPTED, no failures
J  approvals only in block 21,000,000: ACCEPTED, no failures
K  every caller with 171 bytes of code is refused: ACCEPTED, no failures
L  one digest can never be approved: ACCEPTED, no failures
M  one network can never be approved for: ACCEPTED, no failures
```

A sweep of one-byte changes found the same gap with no design behind it: 13 of the changes the
tool accepts make the runtime refuse a call the original takes (see "The one-byte sweep" below).

The refusal checks among the 49 calls do not help. Lines 805 to 812 check that a zero argument, a
call with value and a call at another address are refused. They do not check why. In runtime J
each of them is refused because of the block number, and the check passes.

**Why it matters.** The claim made for the tool is that every path of the runtime either reverts
or does exactly what the design says, and that concrete calls confirm each function works. That
sentence is true of all seven runtimes. A reader takes it to mean the contract cannot be switched
off. So the first half of the claim is established, and the second half is not. The tool is also
the only check in the repository that reads deployed bytes path by path (`--rpc`).

The deployment on Sepolia is not at risk. Its code is the fixture, byte for byte, and the
code-hash checks tie it to the build. Halmos's `check_approveSetsTheDesignsWord` covers the
build's liveness within its bounds; I did not run it.

**Fix.** Check every reverting path too: it must hold one of the design's reasons to refuse. There
are eight. The call carries value. There are fewer than four bytes of calldata. The selector is
not one of the four. An argument is missing. The getter's wallet word is not an address. ADDRESS
is not the contract, which is a delegatecall. An argument is zero. The word at the design's slot
is not zero. The terms the tool already builds are enough to state all eight. Appendix B is a
prototype of about 30 lines. With it the deployed runtime still passes (31 paths, 24 revert) and
G to M are all refused. Also add concrete calls from a second block and from a caller with 171
bytes of code, and make each refusal check compare the revert data with the error the design
names.

### L-1 (Low). The prover accepts `approved()` taking ether; no Forge test sends it ether

**Where.** `tools/prove_runtime.py`, lines 536 to 544 and 809 to 810. `test/Approvals.t.sol`, lines
160 to 182. `test/ApprovalsFuzz.t.sol`, lines 207 to 215. `test/ApprovalsInvariant.t.sol`, lines
157 to 164.

**What is wrong.** For a path through `approved()` the tool checks that nothing is written and
that the right word is returned. It does not check that the call carried no value. The concrete
calls send value to the three approve functions only. Ether sent to a payable `approved()` would
stay in the contract for good.

In the tests, value is sent to the three approve functions, to an empty call and to an unknown
selector. It is never sent to `approved()`: not in the unit tests, the fuzz tests, the invariant
handler or the Medusa harness.

**How I confirmed it.** CONFIRMED for the tool. Runtime A moves the value check from the top of the
code to the three approve functions, so `approved()` takes ether. The tool returns no failures. A
concrete call of `approved()` with 1 wei reverts on the original and returns on A.

SUSPECTED for the tests. I expect a build with `approved` marked `payable` to pass every Forge
test that checks behavior. The checks that would catch it are the code-hash snapshot, the ABI
snapshot of `tools/snapshots.py`, and Halmos's `check_delegatecallIntoApproveReverts` and
`check_noCallMovesEther`. The first test in Appendix C would catch it in Forge.

**Fix.** In `check_success`, fail a getter path unless `path.decided.get(CALLVALUE) is False`. Add a
concrete call of `approved()` with value. Add the Forge test.

### L-2 (Low, CONFIRMED). The prover does not check argument decoding or return data

**Where.** `tools/prove_runtime.py`, lines 536 to 544 and 565 to 568.

**What is wrong.** A succeeding path is not required to have checked that its arguments are all
there. A getter path is not required to have checked that the wallet word is an address. The
bytes an approve function returns are not looked at.

**How I confirmed it.** Three runtimes, all accepted (Appendix A):

- B: the approve functions take short calldata. `approveProposal` with 37 bytes of calldata (the
  selector, the network id and one byte) reverts on the original. On B it stores a record for a
  digest made of that one byte and 31 zero bytes.
- C: `approved()` takes a wallet word with bit 200 set, and takes short calldata. The original
  reverts on both.
- D: the approve functions return 32 bytes. The original returns none.

The one-byte sweep found 64 more changes of this kind that the tool accepts.

For the build, Forge covers part of this. `testFuzz_anyCallWritesAtMostTheCallersWord` in
`test/ApprovalsEnvironment.t.sol` fails when a short approve call writes (line 223). I found no
Forge test that a wallet word with dirty high bits, or short calldata, makes `approved()` revert,
and none that an approve function returns no data. `tools/test_tools.py` has a test of the dirty
wallet word on the fixture. It shows the fixture refuses it. It does not show that the prover
would notice a runtime that takes it.

**Fix.** Require three more things. On every succeeding path, the argument-length check was
decided "long enough". On a getter path, the wallet word check was decided "is an address". On an
approve path, `path.returned` is `None`. Appendix B does this. Add the second and third tests of
Appendix C.

### L-3 (Low, CONFIRMED). The prover has no model of gas or of memory size

**Where.** `tools/prove_runtime.py`, lines 450 to 455 (MSTORE at any offset) and 456 to 462 (any
number of SLOADs before the write).

**What is wrong.** A path that would run out of gas on any network counts as a path that stores
the design's word. A path that does extra work counts the same as one that does not.

**How I confirmed it.** Two runtimes, both accepted (Appendix A):

- E: for one chosen caller, the code first writes memory at offset 4,294,967,295. On a real
  network that costs more gas than any block holds, so every call from that caller fails. The
  tool's own concrete interpreter refuses such a call ("a concrete call used memory past 65,536
  bytes"), but none of the 49 concrete calls comes from that caller.
- F: every call first reads 500 cold storage slots. That is about 1,050,000 gas more for each
  approval.

For the build, the gas tests in `test/Approvals.t.sol` (lines 560 to 579) bound the cost. For
deployed bytes read with `--rpc`, nothing does.

**Fix.** Refuse memory past the first 1,024 bytes on a symbolic path. Allow one SLOAD a path.
Count the steps of each path and fail above a small bound. Appendix B has the first two.

### L-4 (Low, CONFIRMED). A one-byte change of the runtime makes the prover take memory without end

**Where.** `tools/prove_runtime.py`, lines 317 to 320, reached from KECCAK256 (lines 416 to 417),
LOG4 (488 to 490) and RETURN (493 to 494).

**What is wrong.** `Path.read` builds a Python list with one entry for each byte of the read. The
length comes from the code under proof and has no bound. The concrete interpreter has a bound of
65,536 bytes (line 644). The symbolic one has none.

**How I confirmed it.** Of the 25,710 one-byte changes of the sweep, 559 make the tool ask for a
list of more than 1,048,576 entries, with a concrete offset and length. 521 of them ask for 2^64
entries or more, which can never finish. Two examples, each run in a child process that I stopped:

```
pc 0xa3: 0x40 -> 0xc0: stopped at 2 GB; peak memory 2009 MB after 12.9 s
pc 0x2bc: 0x1b -> 0xf3: stopped after 30 seconds; peak memory 1885 MB after 30.3 s
```

The first is one byte of a PUSH1: the address of the free memory pointer. Before I added a guard
to my own harness, three sweep processes reached 24 to 29 GB each.

**Why it matters.** `--rpc URL --address ADDRESS` proves whatever code is at an address. A wrong
address, or code written for the purpose, makes the tool hang and exhaust the machine instead of
failing. In CI that is a stuck job, not a red one.

**Fix.** In `Path.read`, raise `Unsupported` when `offset + length` is past a small bound, as line
644 does. With the 1,024-byte bound of Appendix B none of the 559 lists is built.

### L-5 (Low, SUSPECTED). Two masks in the contract have no test of behavior

**Where.** `src/Approvals.sol`, line 116 (`and(extcodesize(caller()), 0xffffffff)`) and line 128
(`uint64(block.number)`).

**What is wrong.** No test gives a caller more than 24,576 bytes of code
(`test/ApprovalsFuzz.t.sol`, line 55). So a build whose mask on line 116 is `0xffff` behaves the
same in every test. No test runs in a block past 2^64 - 1 (`test/ApprovalsFuzz.t.sol`, line 25;
`test/ApprovalsEnvironment.t.sol`, line 188; `test/symbolic/ApprovalsSymbolic.t.sol`, lines 127
and 268). So a build without the cast on line 128 behaves the same in every test.

Three checks do hold the two masks: the code-hash snapshot, `test_opcodeAllowlistWithExactCounts`
and the prover. I confirmed the prover's part: it refuses the runtime with the length mask cut to
16 or 24 bits, and with the block mask in `_record` cut to 56 bits. The mutation campaign leaves
the first two out on purpose (`tools/check_mutants.py`, lines 58 to 59) and does not run the
prover. I also expect it to make no mutant inside the assembly block of lines 112 to 117, since
its operators rewrite Solidity expressions. I could not run it to check.

Neither input can happen on Ethereum today. EIP-170 caps code at 24,576 bytes, and block numbers
are far below 2^64. The masks are still part of the record's format, and a format should have a
test. On the fixture, in my own small EVM, callers with code of 65,535, 65,536, 65,537 and
1,048,576 bytes get the right facts, slot and word.

**Fix.** Add the fourth and fifth tests of Appendix C: a caller with 65,537 bytes of code, and a
block number of 2^64 + 5. If the pinned Forge cannot roll past 2^64, say so beside the bounds.
Check that the mutation campaign's log has mutants on lines 115 and 116. If it has none, say in
`tools/check_mutants.py` that the assembly block is held by the prover and the snapshots only.

### L-6 (Low, SUSPECTED). Calls that decide what a record means are never made in a test

**Where.** `test/safe/SafeBase.sol`, lines 114 to 120. `test/Approvals.t.sol`, lines 388 to 393, 431
and 451.

**What is missing.**

1. A Safe that approves while it is being created. `Safe.setup` takes an optional `to` and `data`
   and makes a delegatecall to them. Code run that way can call the approvals contract as the
   Safe, before any owner has signed anything. Every Safe in the tests is made with `to` zero. The
   suite has a test of a module approving without signatures. It has none of this.
2. A contract whose code changes for real. Every test that changes a caller's code uses `vm.etch`.
   No test deploys with CREATE2, destroys in the same transaction (EIP-6780) and deploys other
   code at the same address.
3. The getter refusing a wallet word that is not an address, and an approve function returning no
   data (see L-2).

None of these shows a defect. Each pins a behavior that I-1 below says a reader must know.

**Fix.** Add the Safe test of Appendix C. Add a test of the second case, with the creation and the
destruction in `setUp`, so that they are one transaction and the new deployment is another.

### I-1 (Informational, CONFIRMED). What the code facts prove, and what they do not

**Where.** `src/Approvals.sol`, lines 111 to 130.

This is a statement of limits, not a defect. I confirmed each point by reading the runtime and the
EIPs named. The Safe case is the last test of Appendix C, which I did not run.

**What a record proves.**

- The address in the record was `msg.sender` of a call to this contract, in the block the word
  names, with these arguments. No other account can write under that address. The network id and
  the kind are part of the key, so a record for one network or one kind is not a record for
  another.
- Facts of zero: the caller had no code during the call. No code size limit lets a length wrap
  32 bits, so zero facts and code never go together.
- Facts not zero: the caller had code during the call, of that length, beginning with those three
  bytes. Bytes past the end of shorter code read as zero.
- Facts of 23 bytes beginning `0xef0100`: the caller's code was an EIP-7702 delegation. EIP-3541
  refuses new contract code that begins `0xef`, so a contract deployed since London cannot show
  these facts. EIP-3540 lists three contracts on mainnet from before EIP-3541 whose code begins
  `0xef`; by its listing none is 23 bytes long. I took that from the EIP and did not read the
  three accounts. Sepolia has had EIP-3541 from its first block.

**What a record does not prove.**

- That the caller is a Safe. Any contract can be 171 bytes long and begin `0x608060`. The facts
  name a shape. To know a caller is a Safe proxy, a reader must check its code hash and its
  singleton in Ethereum's state.
- That the owners of a contract wallet signed. A Safe calls when its owners sign, when a module
  says so, and when its creator's `setup` data says so. An open forwarder calls for anyone. All
  leave the same record.
- Which delegate an EIP-7702 account had. All delegations show the same facts. The delegate can
  change in the next transaction, so later state does not tell.
- For an EIP-7702 account, whether its key sent the call or its delegate's code did. Both show
  the same facts.
- For facts of zero, whether a key signed. A contract inside its constructor has no code yet and
  shows zero facts. So does a key wallet. Only the transaction's sender tells them apart, and the
  record does not hold it.
- That the address has the same code later, or had it earlier, or has any code at the end of that
  block. Under EIP-6780 a contract created in a transaction can call and destroy itself in that
  same transaction. Other code can later be deployed at the same address with CREATE2. The
  earlier record stands, with facts the later code may share.
- Anything, once a future fork changes what EXTCODESIZE and EXTCODECOPY return. Two public
  examples: the EOF proposals (EIP-3540, EIP-7692) would make every EOF contract read as two bytes
  `0xef00`, and a draft for a SETDELEGATE instruction (EIP-7819) would let a contract create
  accounts that hold a delegation. The contract cannot change, so a reader's rule for the facts must name the fork it
  is written for.

**What a reader of only the event learns.** The wallet, the network id, the changeId and the facts,
and from the log itself the block. Not the kind and not the id: the changeId is a hash of them.
The reader must check that the log's address is this contract, because any contract can emit the
same topics. For blocks 1 to 2^64 - 1 an event exists exactly when a word was stored. There are
at most two events for one (wallet, network, changeId): one with zero facts and one without.

**What a reader of only a storage proof learns.** The block number in bits 0 to 63 and the facts
in bits 64 to 119 of one word. A zero word under the mapping at slot 0 does not prove there was no
approval. A call made without code is under the mapping at slot 1, and `approved()` does not read
it.

**What a hostile caller can make a reader believe.** Any length up to the code size limit and any
three first bytes that do not begin `0xef`, for an address the caller controls. So "this is a Safe
proxy" can be faked, and "this is a contract of shape X" can be faked. Zero facts with code
present cannot be faked. A delegation's facts cannot be faked while EIP-3541 holds.

**If the design ever wants more.** The event could carry `EXTCODEHASH(caller)`. It costs 100 gas
for a warm account and 256 gas of log data. It names the exact code, and for an EIP-7702 account
it names the delegate. It would need a new deployment. It is a design choice, not a fix.

### I-2 (Informational, CONFIRMED). In block 0 the stored word of a caller without code is zero

**Where.** `src/Approvals.sol`, lines 121 to 122 and 127 to 128.
`test/fixtures/approvals-vectors.json`, line 14 ("never zero"). `tools/make_vectors.py`, line 295.

**What happens.** The word is the block number's low 64 bits with the facts above them. For a
caller without code in block 0, or in any block whose number is a multiple of 2^64, the word is
zero. The repeat check on line 127 then sees an empty slot, so the same call succeeds again and
logs again. For a caller with code in such a block the word is not zero, but `approved()` returns
zero, which reads as "never approved".

**How I confirmed it.** With the tool's concrete interpreter on the fixture. The second caller has
three bytes of code:

```
block 0: no code: ok=True stored word=0x0 logs=1 repeat taken=True
block 0: with code: ok=True stored word=0x36080600000000000000000 repeat taken=False approved() returns 0
```

**Why it does not matter on Ethereum.** Block 0 holds no transactions and block 2^64 is out of
reach. The fuzz tests and the Halmos proofs leave these blocks out and say so.

**Fix.** Text only. Where the vectors say the word is never zero, and where the contract's comment
says every event writes a fresh slot, add "in blocks 1 to 2^64 - 1". The sixth test of Appendix C
records the behavior.

### I-3 (Informational, CONFIRMED). An approval cannot be renewed

**Where.** `src/Approvals.sol`, line 127.

A wallet can approve one (network, changeId) once while it has code and once while it has none.
After that every repeat reverts, for good. The record keeps the first block. If the chain ever
treats a record as too old, the wallet cannot make a newer one for the same changeId. Whoever
controlled the address first decides the block: the creator of a Safe through `setup`, or an
earlier set of owners. So anything that must be approved afresh needs a new id, with a nonce or
an expiry inside the digest. This is a rule for the chain's side. The contract is right as it is.

**How I confirmed it.** On the fixture, a repeat over a stored word reverts for every one of the
sweep's calls that stores. The tool's own concrete calls repeat one block later and are refused
too.

**Fix.** Text only: state the rule where the digests are defined.

### I-4 (Informational, CONFIRMED). Revert data is outside the proof

**Where.** `tools/prove_runtime.py`, lines 498 to 501: REVERT's offset and length are not read.

Of the one-byte changes the tool accepts, 1,587 change only the bytes a refusal returns, such as
the selector of `ZeroArgument` or `AlreadyApproved`. Forge covers this for the build: the unit
tests expect each error by its selector. The tool does not claim it. If M-1 is fixed, checking the
four bytes against the reason costs a few lines more.

**Fix.** None needed. With M-1's fix, compare the revert data with the design's error as well.

### I-5 (Informational, CONFIRMED). The deploy script's check after deploying is a simulation

**Where.** `script/Deploy.s.sol`, lines 14 to 15 and 86 to 94.

I found no way to make the script broadcast anything but the reviewed build. Before
`startBroadcast` it requires the chain id, the deployer's code hash, the approved init code hash,
the snapshot's init code hash and the predicted address to agree (lines 174 to 189). The CREATE2
address binds the init code. Code already at the address is compared with the snapshot, immutable
included (lines 80 to 81 and 201 to 215).

Two notes. First, the check on line 94 runs in Forge's own execution of the script, before any
transaction is mined. The header says "after deploying ... it checks the deployed code", which
reads as a check on the chain. The check on the chain is `check(bytes32)` (line 105), run
afterwards through another endpoint. Second, the approved values, the snapshot and the build all
come from one checkout, unless the operator copies the two approved values from a separate
source. The script cannot check that.

**Fix.** Say in the header that the check after the broadcast is on the simulation, and that
`check(bytes32)` is the check on the chain.

### I-6 (Informational, CONFIRMED). The vectors' list of events to skip lacks one shape

**Where.** `tools/make_vectors.py`, lines 150 to 173. `test/fixtures/approvals-vectors.json`,
`handlerMustSkip`.

The list has "code facts with a length of zero and a non-zero prefix". The contract also never
emits facts with a length of 1 and a second or third byte that is not zero, nor a length of 2 and
a third byte that is not zero. A handler that checks the first rule should check this one too.

**Fix.** Add the two cases to `must_skip`.

### I-7 (Informational, CONFIRMED). Every gas figure in the tests is a Cancun figure

**Where.** `test/Approvals.t.sol`, lines 560 to 608. `foundry.toml`, line 20.
`deployments/sepolia-v2.json`.

The tests say so ("under the Cancun rules"). The record for Sepolia shows 129,892 gas for a key
wallet's direct call, more than twice what the same transaction costs under the Cancun rules. A wallet that hands the call a fixed amount of gas, such as a Safe's `safeTxGas`, must take
its figure from the network it is on, not from line 606 ("40,000").

On the two gas questions asked. The caller is always a warm account (EIP-2929), so EXTCODESIZE and
a three-byte EXTCODECOPY cost about 200 gas whatever the size of the caller's code. I found no
caller for whom the call costs more or fails. The two mappings add no way to harm another wallet:
every slot is keyed by `msg.sender`. An account can fill storage and logs under its own address
only, at the price of a fresh slot and a log for each record, as in version 1.

**Fix.** Text only: wherever a gas figure from the tests is quoted, name the rules it was measured
under.

## The one-byte sweep

I changed each of the 998 bytes of the runtime's code, one at a time: an opcode to each opcode the
tool models, an immediate byte to four other values. That is 25,710 runtimes. Each went through
`prove()`. Each one the tool accepted was then run beside the original on 181 concrete calls, in a
small EVM I wrote apart from the tool. That EVM agrees with the tool's interpreter on every one of
those calls on the original.

| Outcome | Runtimes |
| --- | ---: |
| Refused by the tool | 23,348 |
| Accepted, no difference on the 181 calls | 698 |
| Accepted, only the bytes of a refusal differ (I-4) | 1,587 |
| Accepted, a call the original refuses is taken (L-2) | 64 |
| Accepted, a call the original takes is refused (M-1) | 13 |
| Accepted, a call both take stores, logs or returns something else | 0 |

Of the 23,348 refused, 559 were refused only by a guard in my harness. Without it the tool would
have tried to build the list of L-4.

The last row is the tool's strength. No one-byte change that alters a stored word, a slot, an
event or the getter's answer got through. I read the changes with no difference that sit in the
dispatcher's first bytes and in `_record` and `_callerCodeFacts`. Each is an equivalent rewrite,
such as a changed bit in a mask that covers only zeros. For the rest, "no difference" means no
difference on my 181 calls, not a proof.

With the prototype of Appendix B, all 77 that change behavior are refused. 2,254 are still
accepted: 683 with no difference and 1,571 that change only revert data.

## What I tried that held

**The contract's code.**

- I read all 998 bytes of code. Scratch memory is all zero when `_callerCodeFacts` runs, because
  the changeId is hashed in free memory and kept on the stack. `shr(232, mload(0))` drops bytes 3
  to 31 whatever they hold. EXTCODECOPY overwrites bytes 0 to 2 for code of any length. The
  `memory-safe` label is right: the block writes only scratch space.
- On the fixture, callers with code of 0, 1, 2, 3, 4, 22, 23, 24, 171, 24,576, 65,535, 65,536,
  65,537 and 1,048,576 bytes, each with four different first bytes, get the facts, the slot and
  the word the design states: 56 calls, none wrong. An EIP-7702 delegation gives `0x17ef0100`.
- Facts are zero with code only if the length is a multiple of 2^32. Facts are never non-zero
  without code.
- I looked for a way to write under another address, to overwrite a word, or to clear one. There
  is one SSTORE in the code. Its key holds CALLER. It is reached only when the slot holds zero.
- I looked for collisions. The changeId hashes 33 bytes and a mapping slot hashes 64. The kind-1
  id hashes 64 bytes, and its result is hashed again with the kind byte. No value of one can be a
  preimage of another without a Keccak collision. The same digest under kinds 2 and 3 gives two
  changeIds.
- A delegatecall into an approve function reverts before any write. `approved()` by delegatecall
  reads the delegating account's storage and writes nothing.
- A contract inside its constructor shows zero facts and writes under the mapping at slot 1. Once
  deployed it writes under the mapping at slot 0. The two records do not block each other.
- A precompile or a system address never calls a contract of its own accord, so none can be the
  caller.

**The storage layout and the vectors.**

- I recomputed all 12 vector cases, the 9 signers-hash cases, the 8 code-facts examples and the
  emitter's CREATE2 address with a Keccak-256 written for this review: 0 mismatches.
- The fixture's hash is the record's `codeHash`. With the immutable zeroed it is the snapshot's
  hash.
- On Sepolia the code at the address is the fixture, 1,051 bytes. The four test records sit at
  the slots I computed, under the right mapping, with the other mapping's slot empty.
  `approved()` returns 12,310,550 to 12,310,552 for the Safe's three records and 0 for the key
  wallet's. Slots 0 and 1 hold zero.

**The prover.**

- The deployed runtime passes: 31 paths, 24 revert. Its 30 unit tests pass.
- I fuzzed the term rules (`and_`, `or_`, `binop`, `width`, `word_of`, `word_bytes`, and the rule
  for SHR of an MLOAD): about 816,000 values built both as terms and as numbers, 0 disagreements.
  The same fuzz catches each of three unsound rules I planted.
- `code_region` trusts the last two bytes as the metadata's length. A wrong length fails closed:
  a jump must land on a JUMPDEST inside the region, and leaving the region is refused.
- `substitute` and `canonical` are used only to compare the getter's slot and return value. I
  found no input where they make two different terms equal.
- The tool's concrete interpreter agrees with a small EVM I wrote apart from it on all 181 calls
  of the sweep. I read the symbolic handlers against the EVM's rules and found none too
  permissive, apart from the missing bounds of L-3 and L-4.

**The tests.**

- I looked for tests that compare the contract with itself and found none. The expected slot, word
  and facts come from `test/utils/Base.sol`, which computes them from the caller's code and never
  calls the contract.
- The `vm.assume` and `bound` lines leave out zero arguments, block 0 and blocks past 2^64 - 1,
  code longer than 24,576 bytes, code that begins `0xef`, and the test's own addresses. Only the
  three in L-5 and I-2 leave a line of the contract without a test of behavior.

**The deploy script.** See I-5.

## Commands

All from the repository root unless stated. My own scripts were kept outside the repository. The
ones needed to repeat a finding are in the appendices.

```
git show c9de454:src/Approvals.sol
git diff ae330e0 HEAD -- src test script tools
git status --short
python tools/prove_runtime.py --code-file test/fixtures/approvals-runtime.hex --address 0x9636A7BD8Fa653d9CB1A718B7CccEeb97215603e
python -B -m unittest tools.test_tools -k ProveRuntimeTest
python -B review7_mutants.py          # Appendix A
python -B review7_fixes.py            # Appendix B
python disasm.py                      # a disassembly of the fixture
python recompute.py                   # the vectors, the emitter and the four records, with my own Keccak-256
python sepolia_read.py                # eth_chainId, eth_getCode, eth_getStorageAt and eth_call on a public Sepolia endpoint, read-only
python sweep.py prove 0 3             # the one-byte sweep, in three parts: 0, 1 and 2
python sweep.py classify 0 3          # the accepted runtimes beside the original, in three parts
python giant_recheck.py               # which refused runtimes ask for a read of more than 2^20 bytes
python giant_one.py 0xa3 0x40 0xc0    # one of them in a child process, stopped at 2 GB
python giant_one.py 0x2bc 0x1b 0xf3
python fuzz_terms.py 6                # the fuzz of the term rules
python prover_fixes.py sweep          # the accepted runtimes of the sweep against the prototype of Appendix B
```

No Forge, Halmos, Medusa, Slither or anvil process was started, and nothing was sent to any
network. Nothing in the repository was edited. Python wrote its cache under `tools/__pycache__`,
which Git ignores.

## Appendix A: thirteen wrong runtimes the prover accepts

Save as `review7_mutants.py` anywhere outside the repository and run it from the repository root.
It prints "ACCEPTED, no failures" for all thirteen.

```python
"""Review 7: wrong runtimes that tools/prove_runtime.py accepts. Run from the repository root."""
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, "tools")
import prove_runtime as P  # noqa: E402

ADDRESS = 0x9636A7BD8FA653D9CB1A718B7CCCEEB97215603E
RT = bytes.fromhex(open("test/fixtures/approvals-runtime.hex").read().strip()[2:])
CODE = P.code_region(RT)
META = RT[len(CODE):]
ENTRIES = [(0x26, 0x4E), (0x3C, 0xBE), (0x47, 0xD1)]  # a dispatcher PUSH2's immediate, the entry it names
NOPS = bytes([0x5B] * 3)                              # three JUMPDESTs over PUSH0 PUSH0 REVERT
VICTIM = bytes([0x11] * 20)


def p2(x):
    return x.to_bytes(2, "big")


def build(patches=(), blocks=()):
    """The runtime with `patches` (pc, bytes) applied and `blocks` appended before the metadata."""
    code = bytearray(CODE)
    for pc, data in patches:
        code[pc:pc + len(data)] = data
    for block in blocks:
        code += block
    return bytes(code) + META


def gate(make):
    """Each approve function is entered through its own appended block, make(entry)."""
    patches, blocks, at = [], [], len(CODE)
    for imm, entry in ENTRIES:
        assert CODE[imm:imm + 2] == p2(entry)
        patches.append((imm, p2(at)))
        blocks.append(make(entry))
        at += len(blocks[-1])
    return patches, blocks


def unless(condition):
    """A block that goes on to the function when `condition` leaves nonzero on the stack, and
    reverts otherwise: JUMPDEST condition PUSH2 entry JUMPI PUSH0 PUSH0 REVERT."""
    return lambda entry: bytes([0x5B]) + condition + bytes([0x61]) + p2(entry) + bytes([0x57, 0x5F, 0x5F, 0xFD])


def first(block):
    """`block` runs first on every call: the PUSH2 0x000f at pc 0x08 names it instead."""
    assert CODE[0x08:0x0B] == bytes([0x61, 0x00, 0x0F])
    return build([(0x09, p2(len(CODE)))], [block])


SLOT = P.concrete_slot(0xA77AC4E2, 0x6529, int(P.keccak256(bytes([3]) + (0xD16E57).to_bytes(32, "big")), 16), 1)
DIGEST = int(P.keccak256(b"the digest this runtime refuses"), 16)
NETWORK = int(P.keccak256(b"the network this runtime refuses"), 16)
push32 = lambda x: bytes([0x7F]) + x.to_bytes(32, "big")
m1_patches, m1_blocks = gate(unless(bytes([0x34, 0x15])))                  # CALLVALUE ISZERO
returns = [(pc + 1, p2(len(CODE))) for pc in (0x4F, 0xBF, 0xD2)]           # PUSH2 0x0061, the return to STOP

MUTANTS = {
    "A  approved() takes ether": build([(0x0C, NOPS)] + m1_patches, m1_blocks),
    "B  approve functions take short calldata": build([(0x36E, NOPS), (0x3D3, NOPS)]),
    "C  approved() takes a dirty wallet word and short calldata": build([(0x397, NOPS), (0x3AD, NOPS)]),
    "D  approve functions return 32 bytes": build(returns, [bytes([0x5B, 0x60, 0x20, 0x5F, 0xF3])]),
    "E  one caller always runs out of gas": first(
        bytes([0x5B, 0x33, 0x73]) + VICTIM + bytes([0x14, 0x15, 0x61, 0x00, 0x0F, 0x57])
        + bytes([0x5F, 0x63, 0xFF, 0xFF, 0xFF, 0xFF, 0x52, 0x61, 0x00, 0x0F, 0x56])),
    "F  every call makes 500 more cold SLOADs": first(
        bytes([0x5B]) + b"".join(bytes([0x61]) + p2(0x1000 + i) + bytes([0x54, 0x50]) for i in range(500))
        + bytes([0x61, 0x00, 0x0F, 0x56])),
    "G  one caller is refused": first(bytes([0x5B, 0x33, 0x73]) + VICTIM + bytes([0x14, 0x15, 0x61, 0x00, 0x0F, 0x57, 0x5F, 0x5F, 0xFD])),
    "H  kill switch: one account's own approval stops all later approvals": build(*gate(unless(push32(SLOT) + bytes([0x54, 0x15])))),
    "I  time bomb: no approvals from block 30,000,000": build(*gate(unless(bytes([0x63]) + (30_000_000).to_bytes(4, "big") + bytes([0x43, 0x10])))),
    "J  approvals only in block 21,000,000": build(*gate(unless(bytes([0x43, 0x63]) + (21_000_000).to_bytes(4, "big") + bytes([0x14])))),
    "K  every caller with 171 bytes of code is refused": build(*gate(unless(bytes([0x33, 0x3B, 0x60, 0xAB, 0x14, 0x15])))),
    "L  one digest can never be approved": build(*gate(unless(bytes([0x60, 0x24, 0x35]) + push32(DIGEST) + bytes([0x14, 0x15])))),
    "M  one network can never be approved for": build(*gate(unless(bytes([0x60, 0x04, 0x35]) + push32(NETWORK) + bytes([0x14, 0x15])))),
}

if __name__ == "__main__":
    print("the deployed runtime:", P.prove(RT, ADDRESS).failures or "no failures")
    for name, runtime in MUTANTS.items():
        failures = P.prove(runtime, ADDRESS).failures
        print(f"{name}: {'ACCEPTED, no failures' if not failures else 'refused: ' + failures[0]}")
```

## Appendix B: a prototype of the fixes

Save as `review7_fixes.py` beside `review7_mutants.py` and run it from the repository root. It
patches a copy of the tool in memory. The deployed runtime passes and all thirteen are refused.

```python
"""Review 7: a prototype of the fixes proposed for tools/prove_runtime.py. It patches a copy of
the tool held in memory; the file in the repository is not changed. Save it beside
review7_mutants.py and run it from the repository root."""
import sys
import types

sys.dont_write_bytecode = True
sys.path.insert(0, "tools")
import review7_mutants as A  # noqa: E402

TX = 0x766198C1
PATCHES = [
    # 1. Hand every reverting path to check_refusal.
    ("""                result.paths += 1
                result.reverted += 1
                break
""", """                result.paths += 1
                result.reverted += 1
                check_refusal(path, address, result)
                break
"""),
    # 2. More to prove on a path that succeeds.
    ("""                result.paths += 1
                check_success(path, address, result)
""", """                result.paths += 1
                check_success(path, address, result)
                check_success_more(path, address, result)
"""),
    # 3. Memory stays in its first 1,024 bytes, in a read and in an MSTORE.
    ("""            raise Unsupported(f"memory at a symbolic offset or length at pc {self.pc:#x}")
""", """            raise Unsupported(f"memory at a symbolic offset or length at pc {self.pc:#x}")
        if offset + length > 1024:
            raise Unsupported(f"memory past its first 1,024 bytes at pc {self.pc:#x}")
"""),
    ("""                    raise Unsupported(f"MSTORE at a symbolic offset at pc {path.pc:#x}")
""", """                    raise Unsupported(f"MSTORE at a symbolic offset at pc {path.pc:#x}")
                if offset + 32 > 1024:
                    raise Unsupported(f"memory past its first 1,024 bytes at pc {path.pc:#x}")
"""),
    # 4. A path reads storage once.
    ("""                path.stack.append(("sload", path.pop()))
""", """                path.visits["sloads"] = path.visits.get("sloads", 0) + 1
                if path.visits["sloads"] > 1:
                    raise Unsupported(f"a second SLOAD on one path at pc {path.pc:#x}")
                path.stack.append(("sload", path.pop()))
"""),
]


def check_refusal(P, path, address, result):
    """Fails unless the path decided one of the design's reasons to refuse the call."""
    d = path.decided
    selector = path.pinned.get(P.SELECTOR)
    functions = set(P.APPROVE) | {P.GETTER}
    if d.get(P.CALLVALUE) is True:
        return                                              # the call carries value
    if d.get(("lt", ("cdsize",), 4)) is True:
        return                                              # no selector
    if selector is None:
        if all(d.get(("eq", P.SELECTOR, s)) is False for s in functions):
            return                                          # not one of the four functions
    elif selector in functions:
        words = 3 if selector in (TX, P.GETTER) else 2
        if d.get(("slt", ("sub", ("cdsize",), 4), 32 * words)) is True:
            return                                          # an argument is missing
        if selector == P.GETTER:
            if d.get(("eq", ("and", ("cd", 4), P.MASK160), ("cd", 4))) is False:
                return                                      # the wallet word is not an address
        else:
            if P.evaluate(path, ("eq", P.ADDRESS, address)) is False:
                return                                      # a delegatecall
            if any(d.get(("cd", 4 + 32 * i)) is False for i in range(words)):
                return                                      # a zero argument
            without_code = P.known_zero(path, P.design_facts())
            if without_code is not None:
                slot = P.design_slot(P.design_change_id(P.APPROVE[selector][1]), 1 if without_code else 0)
                if P.known_zero(path, ("sload", slot)) is False:
                    return                                  # already approved
    name = "approved" if selector == P.GETTER else P.APPROVE.get(selector, ("no function",))[0]
    result.failures.append(f"a path through {name} reverts at pc {path.pc:#x} for no reason the design gives")


def check_success_more(P, path, address, result):
    d = path.decided
    selector = path.pinned.get(P.SELECTOR)
    if selector not in set(P.APPROVE) | {P.GETTER}:
        return
    name = "approved" if selector == P.GETTER else P.APPROVE[selector][0]
    words = 3 if selector in (TX, P.GETTER) else 2
    if d.get(P.CALLVALUE) is not False:
        result.failures.append(f"a path through {name} succeeds without the call value being zero")
    if d.get(("slt", ("sub", ("cdsize",), 4), 32 * words)) is not False:
        result.failures.append(f"a path through {name} succeeds without all {words} argument words present")
    if selector == P.GETTER:
        if d.get(("eq", ("and", ("cd", 4), P.MASK160), ("cd", 4))) is not True:
            result.failures.append("a path through approved succeeds without the wallet word being an address")
    elif path.returned is not None:
        result.failures.append(f"a path through {name} returns data")


def load():
    source = open("tools/prove_runtime.py", encoding="utf-8").read()
    for old, new in PATCHES:
        assert source.count(old) == 1, old
        source = source.replace(old, new)
    fixed = types.ModuleType("prove_runtime_fixed")
    fixed.__file__ = "tools/prove_runtime.py"
    sys.modules[fixed.__name__] = fixed
    exec(compile(source, "prove_runtime_fixed", "exec"), fixed.__dict__)
    fixed.check_refusal = lambda path, address, result: check_refusal(fixed, path, address, result)
    fixed.check_success_more = lambda path, address, result: check_success_more(fixed, path, address, result)
    return fixed


if __name__ == "__main__":
    P = load()
    result = P.prove(A.RT, A.ADDRESS)
    print("the deployed runtime:", result.failures or f"no failures ({result.paths} paths, {result.reverted} revert)")
    for name, runtime in A.MUTANTS.items():
        failures = P.prove(runtime, A.ADDRESS).failures
        print(f"{name}: {'STILL ACCEPTED' if not failures else 'refused: ' + failures[0]}")
```

Its output:

```
the deployed runtime: no failures (31 paths, 24 revert)
A  approved() takes ether: refused: a path through approved succeeds without the call value being zero
B  approve functions take short calldata: refused: a path through approveTransaction succeeds without all 3 argument words present
C  approved() takes a dirty wallet word and short calldata: refused: a path through approved succeeds without the wallet word being an address
D  approve functions return 32 bytes: refused: a path through approveTransaction returns data
E  one caller always runs out of gas: refused: cannot prove: memory past its first 1,024 bytes at pc 0x409
F  every call makes 500 more cold SLOADs: refused: cannot prove: a second SLOAD on one path at pc 0x3ef
G  one caller is refused: refused: a path through no function reverts at pc 0x405 for no reason the design gives
H  kill switch: one account's own approval stops all later approvals: refused: cannot prove: a second SLOAD on one path at pc 0x2a9
I  time bomb: no approvals from block 30,000,000: refused: a path through approveTransaction reverts at pc 0x3f4 for no reason the design gives
J  approvals only in block 21,000,000: refused: a path through approveTransaction reverts at pc 0x3f4 for no reason the design gives
K  every caller with 171 bytes of code is refused: refused: a path through approveTransaction reverts at pc 0x3f3 for no reason the design gives
L  one digest can never be approved: refused: a path through approveTransaction reverts at pc 0x413 for no reason the design gives
M  one network can never be approved for: refused: a path through approveTransaction reverts at pc 0x413 for no reason the design gives
```

## Appendix C: Forge tests, not run

I did not run Forge. Each test should pass on the reviewed build. The comment above each says
which change it would catch.

`test/Review7.t.sol`:

```solidity
// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {Approvals} from "../src/Approvals.sol";
import {Base} from "./utils/Base.sol";

/// @notice Review 7: calls the suite does not make.
contract Review7Test is Base {
    bytes32 internal constant DIGEST = keccak256("review 7");

    /// @dev 1. Fails if `approved` is made payable (L-1).
    function test_approvedRefusesValue() public {
        vm.deal(address(this), 1 ether);
        bytes memory data = abi.encodeCall(Approvals.approved, (address(wallet), NETWORK_ID_K1, DIGEST));
        (bool ok,) = address(approvals).call{value: 1 wei}(data);
        assertFalse(ok, "approved() took ether");
        assertEq(address(approvals).balance, 0);
    }

    /// @dev 2. Fails if the getter takes a wallet word that is not an address, or arguments that
    /// are cut short (L-2).
    function test_approvedRefusesMalformedArguments() public view {
        bytes32 walletWord = bytes32(uint256(uint160(address(wallet))));
        (bool ok, bytes memory ret) = address(approvals).staticcall(
            abi.encodePacked(Approvals.approved.selector, walletWord, NETWORK_ID_K1, DIGEST)
        );
        assertTrue(ok);
        assertEq(ret.length, 32);
        (ok,) = address(approvals).staticcall(
            abi.encodePacked(Approvals.approved.selector, walletWord | bytes32(uint256(1) << 160), NETWORK_ID_K1, DIGEST)
        );
        assertFalse(ok, "a wallet word with bit 160 set");
        (ok,) = address(approvals).staticcall(
            abi.encodePacked(Approvals.approved.selector, walletWord, NETWORK_ID_K1, bytes31(DIGEST))
        );
        assertFalse(ok, "arguments one byte short");
    }

    /// @dev 3. Fails if an approve function returns data, or takes arguments that are cut short
    /// (L-2).
    function test_approveReturnsNothingAndRefusesShortArguments() public {
        vm.prank(address(wallet));
        (bool ok, bytes memory ret) = address(approvals).call(proposalCall(NETWORK_ID_K1, DIGEST));
        assertTrue(ok);
        assertEq(ret.length, 0, "an approve function returned data");

        bytes memory short = abi.encodePacked(Approvals.approveProposal.selector, NETWORK_ID_K1, bytes31(DIGEST));
        vm.record();
        vm.prank(address(wallet));
        (ok,) = address(approvals).call(short);
        assertFalse(ok, "arguments one byte short");
        (, bytes32[] memory writes) = vm.accesses(address(approvals));
        assertEq(writes.length, 0);
    }

    /// @dev 4. Fails if the length in the facts is cut below 32 bits (L-5). No other test gives a
    /// caller more than 24,576 bytes of code. vm.etch must accept code past the EIP-170 limit.
    function test_factsOfACallerWithMoreThan65535BytesOfCode() public {
        address big = makeAddr("big code");
        bytes memory code = new bytes(65_537);
        code[0] = 0x60;
        code[1] = 0x80;
        code[2] = 0x60;
        vm.etch(big, code);
        vm.roll(77);
        vm.prank(big);
        approvals.approveProposal(NETWORK_ID_K1, DIGEST);
        uint56 facts = (uint56(65_537) << 24) | 0x608060;
        bytes32 changeId = changeIdOf(PROPOSAL, DIGEST);
        assertEq(wordAt(big, NETWORK_ID_K1, changeId, WITH_CODE), wordOf(77, facts));
        assertEq(approvals.approved(big, NETWORK_ID_K1, changeId), 77);
    }

    /// @dev 5. Fails if the cast to uint64 on the block number is dropped (L-5). The first
    /// assertion fails instead if this Forge keeps block numbers in 64 bits.
    function test_blockNumberPast64BitsKeepsItsLow64Bits() public {
        uint256 number = (uint256(1) << 64) + 5;
        vm.roll(number);
        assertEq(block.number, number, "this Forge cannot roll past 2**64");
        wallet.exec(address(approvals), proposalCall(NETWORK_ID_K1, DIGEST));
        bytes32 changeId = changeIdOf(PROPOSAL, DIGEST);
        assertEq(wordAt(address(wallet), NETWORK_ID_K1, changeId, WITH_CODE), wordOf(5, factsOf(address(wallet))));
        assertEq(approvals.approved(address(wallet), NETWORK_ID_K1, changeId), 5);
    }

    /// @dev 6. Records what happens in block 0 (I-2): the word of a caller without code is zero,
    /// so a repeat is taken and logs again. No Ethereum transaction runs in block 0.
    function test_blockZero_aCallerWithoutCodeCanRepeat() public {
        address key = makeAddr("key in block zero");
        vm.roll(0);
        vm.recordLogs();
        vm.startPrank(key);
        approvals.approveProposal(NETWORK_ID_K1, DIGEST);
        approvals.approveProposal(NETWORK_ID_K1, DIGEST);
        vm.stopPrank();
        assertEq(vm.getRecordedLogs().length, 2);
        assertEq(wordAt(key, NETWORK_ID_K1, changeIdOf(PROPOSAL, DIGEST), WITHOUT_CODE), 0);
    }
}
```

`test/safe/Review7Safe.t.sol`:

```solidity
// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {SafeBase, Safe} from "./SafeBase.sol";

/// @dev Safe.setup calls this by delegatecall, so the Safe itself makes the call to `target`.
contract SetupApprover {
    function run(address target, bytes calldata data) external {
        (bool ok,) = target.call(data);
        require(ok, "the approval failed");
    }
}

/// @notice Review 7 (L-6, I-1): a Safe approves while it is being created, before any owner signs
/// anything. The record is the one a transaction signed by the owners leaves: the same mapping
/// and the same facts.
contract Review7SafeTest is SafeBase {
    function _newSingleton() internal override returns (address) {
        return address(new Safe());
    }

    function test_aSafeApprovesDuringSetup_noOwnerSignature() public {
        SetupApprover lib = new SetupApprover();
        (bytes memory data, bytes32 changeId) = _approval(PROPOSAL, "setup");
        address[] memory owners = new address[](3);
        for (uint256 i = 0; i < 3; i++) {
            owners[i] = ownerAddr[i];
        }
        bytes memory init = abi.encodeCall(
            Safe.setup,
            (
                owners,
                2,
                address(lib),
                abi.encodeCall(SetupApprover.run, (address(approvals), data)),
                address(fallbackHandler),
                address(0),
                0,
                payable(address(0))
            )
        );
        vm.roll(21_000_300);
        Safe made = Safe(payable(address(factory.createProxyWithNonce(singleton, init, 7))));
        assertEq(made.nonce(), 0);
        assertEq(approvals.approved(address(made), NETWORK_ID_K1, changeId), 21_000_300);
        assertEq(
            wordAt(address(made), NETWORK_ID_K1, changeId, WITH_CODE), wordOf(21_000_300, factsOf(address(made)))
        );
    }
}
```
