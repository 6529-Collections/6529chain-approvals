# Review 5: 6529chain-approvals at 106bcc0

Reviewed: commit 106bcc0 of the 6529chain-approvals repository, branch `review/combined`, a local
merge of origin/main at 3354ff1 with three pull-request heads: 8d8ec35
(lock files and the macOS and Windows build), 5754935 (live networks) and a691766 (the bytecode
proof). lib/forge-std and lib/safe-smart-account were at their pinned commits. The design was read
from `design/tx-catalog.md` in the specification repository at 6deacf7c, whose N2.1 to N2.3.1 are
unchanged since 25172f9, the commit DESIGN-NOTES.md names. `src/`, `script/`, `test/snapshots/`
and both fixtures that review 4 checked are unchanged since a56e2b7, the build on Sepolia. I formed
the findings below before reading docs/security/reviews.md. No file in the repository was changed.
Counterexamples were built in scratch files outside it. The only network calls were read-only
JSON-RPC calls to the public endpoints the tools name, and `uv pip compile` reads of PyPI. Nothing
was sent.

The pull-request branches moved after this merge was made. Two later commits touch what I
report: cb231de on the lock-files branch changes how `tools/check_locks.py` seeds its compile,
which is the fix for L3, and 945d1a6 on the live-networks branch adds four sent Sepolia
transactions to docs/gas.md. This report scores 106bcc0 only.

## Score: 9 out of 10

The contract is the reviewed build of a56e2b7 and is correct; nothing in this round touches it.
The new layer that matters most, `tools/prove_runtime.py`, is sound for what it claims. I read
every transfer function against the EVM's semantics and found each one exact, and I found no
runtime that passes the proof while it records an approval under the wrong slot or emits a wrong
event. A hand-assembled copy of review 4's mutant 7 (the event names a calldata word for one
chosen hash) fails the proof on all three approve paths, and the same detour without the condition
passes, so the failure is the proof's and not my assembly's. What keeps the score at 9 is three
Lows. The proof says nothing about whether an approval is recorded at all: a runtime that does
nothing passes it, and so do runtimes that silently drop one wallet's approvals or lie in the
getter. The daily fork tests are pinned to a Sepolia block that the default public endpoint stops
serving within about a day. `check_locks.py`, as merged here, passes a lock with a hash that no
fresh compile gives, one of the hand edits its docstring says it fails. None of these is a flaw in the
deployed contract.

## Findings

### Critical

None.

### High

None.

### Medium

None.

### Low

**L1. The bytecode proof proves that a write is right, not that an approval is recorded: a runtime
that records nothing passes it.**

Files: tools/prove_runtime.py lines 18, 408 to 413, 428 and 429, 514 to 522; docs/testing.md lines
214 to 232 and 436 to 447; CHANGELOG.md lines 30 to 32.

What is wrong. `check_success` returns at once for a path that ends in `STOP` or `RETURN` with no
`SSTORE` and no `LOG4` (lines 428 and 429), whatever its selector. `main` never asks that each
approve function has a path that succeeds. `RETURN` pops its offset and length and reads nothing
(line 410), so the getter's answer is never checked. The proof's own docstring says this ("Every
other path reverts or writes nothing"), and docs/development.md line 34 describes it correctly. But
docs/testing.md line 446 says the proof "fails each of these" for a change keyed on a hash or on
calldata past the tested lengths, lines 436 to 438 say it "fails both" for calldata past 260 bytes
and the caller's code length, and CHANGELOG.md line 30 says it "proves the event as well as the
word". Each holds for a change that writes wrongly, not for one that writes nothing.

Failure scenario. Each runtime below passes `prove()` with no failure, at the deployed address. I
built each from the deployed runtime in `test/fixtures/approvals-runtime.hex`, with only
allowlisted opcodes:

| # | Runtime | Result |
| --- | --- | --- |
| 1 | Three bytes, `00 00 00`: `STOP` and an empty metadata length | Passes: 1 path, "no selector" |
| 2 | The deployed runtime with the five `REVERT`s of `DelegateCallRefused`, `ZeroArgument` (three) and `AlreadyApproved` made `STOP` | Passes: a delegatecall, a zero argument and a repeat each succeed and record nothing |
| 3 | The getter's `AND` at byte 0x99 made `OR` | Passes: `approved()` answers 2^64 - 1 for every wallet and id |
| 4 | `approveTransaction` from one hard-coded caller ends in `STOP` before `_record` (an appended block; the jump at 0x5d redirected to it) | Passes |
| 5 | `approveTransaction` in an odd block ends in `STOP` | Passes |

`python tools/prove_runtime.py --rpc URL --address A` on runtime 1 exits 0 and prints "Every path
that writes makes one SSTORE at the design's slot and one LOG4 with the design's topics." A Safe
that calls runtimes 2, 4 or 5 sees its transaction succeed and its nonce used, and the chain sees
no approval. Made in the source, 4 and 5 would fail Halmos's `check_approveSetsTheDesignsWord` for
calls up to 260 bytes, and 2 the unit tests' exact reverts, so these do not pass every layer; but a
drop keyed on calldata longer than 4,096 bytes passes Halmos, the Forge fuzz tests and the proof
together. The impact is
small, since no wallet sends such a call, and the opcode-count test refuses it unless rewritten.
The point is what the proof is said to cover.

Fix.
1. In `check_success`, fail a path whose selector is pinned to an approve function and that ends
   in `STOP` or `RETURN` without a write. In `prove`, fail when any of the three approve functions
   has no successful path. I applied both as a wrapper in a scratch copy: the deployed runtime
   still passes, and runtimes 1, 2, 4 and 5 fail with their own messages.
2. Check the getter: record `RETURN`'s memory, and require that a path with the getter's selector
   returns one word equal to the low 64 bits of the word at the design's slot for calldata words 4
   (cleaned to 160 bits), 36 and 68. That fails runtime 3.
3. A drop by `REVERT` (a wallet refused outright) stays outside a path-by-path check; say in
   docs/testing.md that Halmos's `check_approveSetsTheDesignsWord`, within its calldata bounds, is
   the layer for it. Until 1 and 2 land, add "a change that records nothing, or drops chosen
   approvals, passes the proof" to "What is not tested", and write CHANGELOG.md line 30 as "proves
   the event and the word on every path that writes".

**L2. The daily fork tests are pinned to Sepolia block 12,277,611, which the default public
endpoint stops serving within about a day.**

Files: test/fork/ApprovalsFork.t.sol lines 70, 71 and 90; .github/workflows/live.yml lines 10,
11, 30 and 87 to 90; docs/testing.md lines 412 and 421 to 428.

What is wrong. `setUp` forks at the fixed `FORK_BLOCK`, and every state read Forge makes is at
that block. The workflow uses `https://ethereum-sepolia-rpc.publicnode.com` unless the repository
variable is set, and `gh variable list` shows no variable. That endpoint is a pool of servers that
keep recent state only. At 19:50 UTC on 5 December, with the head at 12,277,845, I sampled
`eth_getStorageAt` on the approvals contract: 6 of 6 reads 300 blocks back succeeded, 5 of 6 at
3,000, 6 of 6 at 7,000, 0 of 6 at 14,000 and 0 of 6 at 30,000. A read at the deployment block,
12,242,969, failed with "historical state ... is not available". Sepolia adds about 7,200 blocks a
day, and a fork test makes dozens of reads, any of which fails the run.

Failure scenario. The pull-request runs passed because the block was under an hour old. The first
scheduled run, at 05:17 UTC on 6 December, forks about 3,000 blocks back, where some servers
already refuse; within a day or two every run fails `setUp`. A daily job that fails every day for
a reason nobody acts on hides the day it fails for a real one.

Fix. Fork at a recent block chosen at run time: read `eth_blockNumber` in `setUp` through
`vm.rpc`, or pass the block from the workflow, and keep the code-hash and length assertion, which
holds at any block after the deployment. The contract cannot change, and the Safe is made fresh in
each run, so a fixed block buys little. If a fixed block is wanted for replay, make an archive
endpoint a requirement of the job and say so in docs/testing.md.

**L3. `check_locks.py` passes a lock with a hand-added hash, because uv keeps the hashes of the
lock it is seeded with.**

Files: tools/check_locks.py lines 5 to 10, 67 and 68, and 74 to 83; docs/development.md line 46;
tools/test_tools.py lines 304 to 314.

What is wrong. `compile_lock` copies the committed lock into the output path and passes it to
`uv pip compile -o`, so that uv prefers the locked versions. uv also keeps that file's hashes for
an unchanged pin. The fresh compile then carries any hash the committed lock carries, and
`differences` never sees a hash "that a fresh compile does not give". The unit test checks
`differences` against a hand-made compile, so it cannot see uv's behavior.

Failure scenario. In a scratch copy I added `--hash=sha256:eeee...eeee` (64 e's) under `uv==0.11.19`
in `requirements-uv.txt` and under `sigstore==4.6.0` in `requirements-sigstore.txt`, and ran the
reviewed `tools/check_locks.py` with uv 0.11.19. It printed "1 packages match" and "26 packages
match" and exited 0. A pull request can so add the hash of a file that is not on PyPI today, and CI
passes. pip still fetches only from PyPI, so the hash matters only if that file appears there for
the same version later, as a maintainer compromise would make it; that is the case hash-locking
exists for, and the check is described as closing it. A `requirements-*.txt` with no `.in` is also
never read.

Fix. Seed the compile with the lock's `name==version` lines only, without hashes, and fail a lock
with no `.in`. Commit cb231de on the lock-files branch does both: its `check_locks.py`, run on the
same scratch copy, names both planted hashes and exits 1, and passes the four committed locks. Add a
unit test that runs the real
`compile_lock` on a lock with a foreign hash where uv is on PATH, and skips otherwise.

### Informational

**I1. The live check measures mainnet against a code read it never hashed.** tools/live_check.py
lines 226 to 232 read the Sepolia code a second time for the mainnet override, while the hash was
checked on the first read inside `read_network`. The comment says "The override uses Sepolia's code
only once it matches the record". A pool of servers can answer the two reads differently. Keep the
code from `read_network` and use it, or hash `code` before the override.

**I2. The fork suite has no key wallet, and it runs under Foundry's Cancun rules.**
docs/testing.md line 415 and test/fork/ApprovalsFork.t.sol lines 61 and 122 say each kind is
recorded "from a key wallet". `wallet` is a `TestWallet` contract (test/utils/Wallets.sol line 9).
Add one approval through `vm.prank` from an address without code, or say "a test contract". The
fork profile inherits `evm_version = "cancun"`, so the Sepolia deployment runs under Cancun pricing,
not the Glamsterdam rules Sepolia runs. Behavior that depends on gas, such as a Safe transaction
with a non-zero `safeTxGas`, is not exercised under Sepolia's real costs. Say so where
docs/testing.md describes the fork tests.

**I3. Statements the new layers made stale.**
- docs/testing.md lines 43 to 60: the Layers table has no row for the bytecode proof, the live
  networks or the lock check, and the Tools row names three checkers; `tools/test_tools.py` now
  tests seven tools.
- docs/testing.md line 379 omits `python tools/prove_runtime.py` from the job that runs it, and line
  387 says a run "passed all six jobs"; ci.yml now has eight jobs, one of them a two-system matrix.
- TESTING.md lines 44 and 45 say no gas figure "has been measured" on Sepolia; docs/gas.md lines 56
  to 64 give them.
- test/safe/README.md line 11 says a `safeTxGas` of 25,226 "is enough for every kind". That is
  under the Cancun rules. On Sepolia the word and log cost about 109,000 more (docs/gas.md lines 68
  and 69), so a tester who took the figure would fail the approval and use the nonce. Name the
  rules.
- docs/security/reviews.md line 79 says a log-reading prover "is listed for before mainnet";
  `tools/prove_runtime.py` now exists.
- CHANGELOG.md line 32 says the unit tests "plant eight bugs" in the deployed runtime. Six patch
  it, one passes another address, and one is a separate 12-byte program.

**I4. AGENTS.md line 12 says the 6529 chain "pins that address and code hash".** SECURITY.md line 38
says no chain release may list the contract before the amendment, and N2.1 point 6 at the
specification's 6deacf7c still requires a caller with code. Say "will pin". AGENTS.md line 47
installs 6529 Writer by tag; writing.yml pins commit c4367d5, which the tag names today. Give the
commit in both.

**I5. The Live networks workflow skips pull requests that can break it.** live.yml lines 13 to 19
leave out `test/utils/**` (Base.sol and Wallets.sol, which the fork suite inherits), `src/**` and
`tools/snapshots.py`, whose `keccak256` `live_check.py` imports. A change there reaches the live
checks only in the next daily run. Add the paths.

**I6. Small gaps in `prove_runtime.py --rpc`.** It reads `latest` from an endpoint it trusts and
never compares the code with the record's code hash, so it proves whatever the endpoint returns;
`live_check.py` makes that comparison and could share it. An address without code fails with
"execution left the code region at pc 0x0", which reads like a bug in the tool; say "no code at
the address".

**I7. Sepolia headers now have 23 fields; the placement fixture's has 21.** A Sepolia block read on
5 December carries `blockAccessListHash` and `slotNumber`, the two fields the Amsterdam fork adds.
`test/fixtures/approvals-placement.json` holds a raw header from Anvil 1.7.1, whose RLP list has the
21 fields of Prague and Osaka. The chain's receipt and storage-proof routes (N2.3.1) hash the raw
header to the block hash, so its decoder must take the longer header before it reads Sepolia
approvals by proof. That is the validator's work, not this repository's; a note in the fixture's
description would stop a chain-side test from taking the 21-field header as the only form.

## Earlier reviews: were their findings fixed?

I read docs/security/reviews.md and review 4 after forming the findings above.

- **Review 4.** L1 is fixed as its table says: `testFuzz_longApproveCallsWriteOnlyTheCallersWord`
  (test/ApprovalsEnvironment.t.sol line 121) sends whole approve calls of any length from the
  call's own to 4,096 bytes and asserts the one write, the word and all four topics, the emitter
  and empty data; docs/testing.md lines 442 to 449 and SECURITY.md line 35 call the automated
  layers regression checks; the four backdoors are rows 161 to 164 of the planted-bugs table. Its
  fourth item, a prover that reads logs, is `tools/prove_runtime.py` (L1 above for what it leaves
  out). I1 was fixed and is stale again (I3 above). I2 to I6 and I8 to I10 are fixed: the
  code-hash wording, the role words in tools/make_vectors.py, `SAFE_TX_GAS_BOUND`, the CI and
  nightly split in CHANGELOG.md, TESTING.md asking testers to report the operation, the
  constructor case in DESIGN-NOTES.md, the dates, and sigstore installed with `--require-hashes`.
  I7 is kept, as stated.
- **Reviews 1 to 3.** Fixed or superseded as reviews 3 and 4 found; nothing in this round
  reopens them.

## What I checked and found sound

- **The contract.** `src/Approvals.sol` is byte for byte the a56e2b7 source, and N2.1 points 1 to
  11 still read as review 4 checked them, with the two departures DESIGN-NOTES.md states. The build
  matches `test/snapshots/`, the vectors recompute, five documents agree on the address and both
  hashes, and the build with the CREATE2 address written at byte 484 equals
  `test/fixtures/approvals-runtime.hex`, whose hash is the record's code hash. `forge test` runs
  and passes 135 tests, the number docs/testing.md line 17 gives, the cold-call bounds and the
  exact whole-transaction Safe figures among them.
- **The bytecode proof's reasoning.** Every opcode it allows has an exact transfer: PUSH, DUP,
  SWAP, ADD and SUB modulo 2^256, LT, SLT and EQ, SHL and SHR with shifts of 256 and more, AND with
  a mask simplified only when the term's width bound (CALLER and ADDRESS 160 bits, the selector 32,
  an AND by its mask) fits the mask, OR, NOT, ISZERO, byte-level memory with words reassembled only
  when all 32 bytes are one term's in order, KECCAK256 as a term over byte segments that is equal
  exactly when the bytes are, `CALLDATALOAD` at constant offsets only, and `SLOAD` refused after an
  `SSTORE`. A path's decisions record only conditions that held on it, and a value pinned by an
  `EQ` decides only a later `EQ` against a constant, so no feasible path is pruned and two
  structurally equal terms are equal. Each check in `check_success` then implies its property: the
  slot, the low 64 bits, the kept high bits, the four topics and the empty data. A jump target
  outside the code region, a `PUSH` whose immediate runs into the metadata, and execution past the
  region all stop the proof, so a false metadata length cannot hide reachable code. The
  hand-assembled forgery and its control behave as the score paragraph says.
- **The proof's tests.** Each of the eight planted bugs fails with its stated message; the
  computed-jump case fails on the jump, not on a stack underflow.
- **The live check.** The Safe override matches Safe v1.4.1's layout (singleton at slot 0, owners
  at 2, count 3, threshold 4, nonce 5); the `v = 1` signature with `r` the owner is Safe's form for
  an owner who sends the transaction; `exec_transaction` encodes as `abi.encode` does. The CREATE2
  deployer's code on Sepolia hashes to `FACTORY_CODE_HASH`. A run at Sepolia block 12,277,822 and
  mainnet block 26,566,144 printed the figures in docs/gas.md lines 58 to 64, apart from 48,200
  against 48,212 for `approveTransaction` on mainnet, where the arguments differ by block. A read of
  `approved` estimated 21,566 gas on Sepolia, as line 68 says. Sepolia's headers carry the Amsterdam
  fields, so "Sepolia runs the Glamsterdam rules" holds.
- **The fork suite.** Apart from I2, it tests what docs/testing.md says: code hash and length, each
  kind with its block, word and event, the refusals, a Safe from Safe's own factory through
  `execTransaction` and MultiSendCallOnly, and a delegatecall that fails with `GS013` and leaves the
  nonce at 0. The fork profile runs only `test/fork/`, and every other profile leaves it out.
- **The lock files.** Apart from L3, `check_locks.py` refuses each line pip would honour that is not
  a pin or its hashes (direct URLs, index options, includes, markers), normalizes names and treats
  extras safely, since `--require-hashes` makes every extra's dependencies appear as pins. The four
  committed locks are the compiles of their inputs today, with no foreign hash: cb231de's checker,
  which seeds without hashes, passes them. A duplicated pin keeps only its last
  entry in the checker, but pip intersects the hash sets of duplicates, so it can only fail an
  install.
- **Workflows and configuration.** Every action is pinned by commit, every workflow's token is
  read-only, credentials are not persisted, the reusable Writing workflow is pinned to the commit
  of v0.10.2 and receives no secrets, and every `pip install` in CI uses `--require-hashes`.
  `.6529-writer.json`, `.github/6529bot.yml` and AGENTS.md hold no secret or private name; the
  false-claim patterns match what they mean to and CI's Writing job passes on these branches.
- **Gas and claims.** docs/gas.md's Forge figures, the LOG4 and fresh-slot costs and the 157 to 179
  gas difference agree with each other and with review 4's measurements; STUDY.md and SECURITY.md
  agree with docs/gas.md. SECURITY.md line 35 states the proof's property correctly.

## Commands run

```text
python -m unittest tools.test_tools           Ran 52 tests in 0.181s, OK
forge build                                   Compiling 66 files with Solc 0.8.37 ... Compiler run successful! (19:45:54 to 19:46:03 UTC)
python tools/snapshots.py --check             exit 0
python tools/prove_runtime.py                 25 paths: 21 revert; approveProposal 1, approveTransaction 1,
                                              approveValidatorKeys 1, selector 0x8286808f 1; exit 0
python tools/prove_runtime.py --code-file test/fixtures/approvals-runtime.hex --address 0x9B34...6b5E
                                              the same 25 paths; exit 0
python tools/prove_runtime.py --rpc https://ethereum-sepolia-rpc.publicnode.com --address 0x9B34...6b5E
                                              the same; exit 0
python tools/prove_runtime.py --rpc https://ethereum-rpc.publicnode.com --address 0x9B34...6b5E
                                              "cannot prove: execution left the code region at pc 0x0"; exit 1
python tools/make_vectors.py --check          exit 0
python tools/check_addresses.py               address 0x9B34487efDC7796998AB13635B832dD83b2b6b5E, init code hash
                                              0xd4d3c76e...c29cef, code hash 0xb234e1d2...d4ccb4: 5 files agree
python tools/live_check.py                    Sepolia 12,277,822 / mainnet 26,566,144: 15,000 / 21,000;
                                              130,944 / 48,200; 130,256 / 47,525; 130,279 / 47,547;
                                              Safe 167,483 / 75,854; exit 0
python tools/check_locks.py (uv 0.11.19)      26, 19, 47 and 1 packages match; exit 0
The same, on a scratch copy with a foreign hash in two locks
                                              26 and 1 packages match; exit 0 (L3)
cb231de's check_locks.py on the committed locks, then on the planted copy
                                              all four match, exit 0; then both hashes named, exit 1
Counterexample runtimes 1 to 5 and the hand-assembled forgery, through prove_runtime.prove
                                              1 to 5 pass; the forgery fails on three paths; its control passes
The suggested liveness rule as a wrapper      the deployed runtime passes; 1, 2, 4 and 5 fail; 3 passes
eth_getStorageAt sampling on the Sepolia endpoint
                                              depth 300: 6/6; 3,000: 5/6; 7,000: 6/6; 14,000: 0/6; 30,000: 0/6
gh run view 47560074518 and 47561144917       the fork job's 9 tests passed; both Live networks jobs passed
gh variable list                              no repository variables
forge test -j 1 (no other forge, jest or vitest process running; 19:58:24 to 20:00:50 UTC)
                                              Ran 12 test suites in 144.98s: 135 tests passed, 0 failed,
                                              0 skipped (135 total tests)
```

The targeted gas run (`forge test -vv --match-test "test_gas_cold|test_gasFloor|test_gas_wholeTransaction"`)
was not made: another session's jest run had started when it was due. The full run above includes
those tests, whose bounds and exact whole-transaction figures passed.
