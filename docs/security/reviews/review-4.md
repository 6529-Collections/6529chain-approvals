# Review 4: 6529chain-approvals at a56e2b7

Reviewed: commit a56e2b7 of the 6529chain-approvals repository, detached, with lib/forge-std and
lib/safe-smart-account as pinned. The design was read with git from `design/tx-catalog.md` at the
specification repository's origin/main, which is 25172f9, the commit DESIGN-NOTES.md names: N2.1,
N2.2, N2.3 and N2.3.1, the owner questions, the open points, D.4.2 and D.4.5. DELEGATION-TO-MULTISIG.md
was not reviewed. I formed the findings below before reading docs/security/reviews/. Nothing was
deployed. No file in the worktree was changed apart from this one; mutants, the placement run and
an extra test were made in scratch copies outside it. The only RPC used was my own Anvil on port
8631, stopped by its process id afterwards.

## Score: 9 out of 10

The contract is correct and matches N2.1 point by point, apart from the two departures
DESIGN-NOTES.md states, one of them the owner's ruling of 29 November 2026. I read the source and
the disassembled runtime and found no way to record in another account's name, change or delete a
word, hold ether through a call, reach a call or a create, or collide storage. Every check the
brief lists passes here, and CI passed on GitHub for this commit, as did the first nightly run.
Every vector and hash recomputes with independent code, the placement fixture reproduces byte for
byte on my own Anvil and its proofs verify against the state root, and the deploy script and
docs/deploying.md do what they say. Review 3's three must-fix items are done. What keeps the score
at 9 and not higher is one Low and some stale or loose statements. Of eight backdoors I planted,
the unedited opcode allowlist refuses all eight. With the allowlist table rewritten, as a careful
author would, four pass every automated layer: two that forge only the event, one keyed on
356-byte calldata, and one keyed on the block gas limit. Two of the four are cheap to close. None
of this is a flaw in the contract, and none blocks a Sepolia test deployment.

## Findings

### Critical

None.

### High

None.

### Medium

None.

### Low

**L1. Calldata past 292 bytes is still untested, so a backdoor keyed on it, or only on the event,
passes every automated layer once the opcode table is rewritten.**

Files: test/ApprovalsEnvironment.t.sol lines 48 and 93; halmos.toml line 10; docs/testing.md lines
125 to 132 and 355 to 363; SECURITY.md line 35.

What is wrong. Review 3's L1 asked for the environment fuzz test and Halmos to take calldata well
past 292 bytes. The disposition in docs/security/reviews.md was to state the bound, and the tests
still stop where they did: trailing bytes `% 193` (line 48) and any call `% 261` (line 93), and
Halmos at 260 bytes and 192 trailing bytes. I planted eight backdoors in `_record`, each in a
scratch copy. In each copy I wrote the snapshots, vectors, tester files and DeployTest's
documented constants again, and rewrote the counts table of `test_opcodeAllowlistWithExactCounts`
to match the new runtime. Results, leaving out the two exact whole-transaction gas tests in the
Safe suites that any edit moves:

| # | Planted change | Forge | Halmos |
| --- | --- | --- | --- |
| 1 | Calldata of 356 bytes: word and event under the address in the last 20 bytes | Passes | 10 of 10 pass |
| 2 | `block.gaslimit` equal to a constant: the same | Passes | 10 of 10 pass |
| 3 | `blobhash(0)` equal to a chosen versioned hash: the same | Passes | 8 proofs stop with an error |
| 4 | The caller's code hash equal to a constant: the same | Passes | 5 proofs fail |
| 5 | `gasleft() % 4096 == 1529`: the same | 3 invariants and 1 environment test fail | 5 proofs fail |
| 6 | `tx.gasprice` equal to a constant: the same | Both environment tests fail | 5 proofs fail |
| 7 | Event only: a 132-byte call whose trailing word's hash starts with 4 chosen bytes names the address in that word; the word stays the caller's | Passes | 10 of 10 pass |
| 8 | Event only: calldata of 356 bytes names the address in the last 20 bytes | Passes | 10 of 10 pass |

The unedited allowlist refuses all eight: each adds opcodes the table lacks and changes 34 to 38
counts. That is a strong tripwire, and the edit it forces is 68 to 72 lines of the test file.
But it sits in the same change as the source, so against a deliberate author it adds a visible
diff, not a check. Mutants 1 and 8 key on calldata length; 7 keys on a hash, which no fuzzer
draws; 2 keys on a value neither Forge nor Halmos 0.3.3 can set.

Why it matters. The 6529 chain reads an approval mainly from the event, through the role-1 line
and APPROVAL_PROVE's log route (N2.3, N2.3.1 check 5). Mutants 7 and 8 forge exactly that. A block
gas limit, as in mutant 2, is a value a block proposer can steer. The contract can never be
changed once deployed.

Fix.
1. Widen the environment test to whole approve calls of any total length up to 4,096 bytes. I
   added such a test in a scratch copy (a struct of inputs, the total length bounded from the
   call's own length to 4,096, the tail filled from a seed, the same assertions on the one write
   and all four topics). At 10,000 runs it passes on the reviewed code in 0.3 seconds and fails
   mutants 1 and 8 at once. Make `testFuzz_anyCallWritesAtMostTheCallersWord` assert topics 2 and
   3, the emitter and the empty data as well.
2. In docs/testing.md "What is not tested" and SECURITY.md line 35, say plainly that the automated
   layers are regression checks: a deliberate change that also rewrites the opcode table passes
   them when it keys on a hash, the block gas limit or calldata past the tested lengths, or forges
   only the event. The defense against that is review of `src/Approvals.sol` at the tagged commit
   and the init code hash in the release record. List the block gas limit there too; today it is
   only in the bounds list.
3. Add mutants 1, 2, 7 and 8 to the planted-bugs table in docs/testing.md.
4. Before mainnet, consider one run of a prover that can read logs, so that the event, like the
   word, is proven to name the caller.

### Informational

**I1. CI and nightly results are out of date.** docs/testing.md line 347 says "The nightly workflow
has not run yet". Scheduled run 46349129372, on 5b7eb44, passed all 19 jobs at 03:46 UTC on 30
November, before a56e2b7 was committed: deep fuzz, Halmos over every length, 30 minutes of Medusa
and all 15 mutation shards with the triage check. Lines 231 and 335 cite CI run 46326074740 of
65daedc; run 46390946400 of a56e2b7 itself passed all six jobs. Cite the current runs.

**I2. docs/testing.md lines 360 to 363 understate the proofs.** They say a change keyed on the
caller's code, "its length or its hash", passes the proofs. My mutant 4, keyed on the caller's
code hash, failed five proofs: the account `CODED` has three symbolic bytes of code, and Halmos
treats a hash of symbolic data as a free value, so it finds a caller whose code hash matches. A
condition on code length still passes, since `CODED` is always 23 bytes. Say "its length", or
"a code length or exact code that no account in the proofs has".

**I3. Internal role words remain.** docs/security/reviews.md line 40 says the amendment "is with
the chain-side lead", and tools/make_vectors.py line 90 says "the lists the chain lead asked
for". Review 3's I7 removed the others. Once the repository is public, cite a decision record or
an issue, or describe the lists by what they cover.

**I4. A stale constant in the Safe tests.** test/safe/SafeIntegration.t.sol lines 27 and 28 name
`STUDY_SAFE_TX_GAS = 40_000` "STUDY.md's advice for a non-zero safeTxGas". STUDY.md now says to
leave `safeTxGas` at zero and gives no figure; test/safe/README.md gives 25,226 as enough. Rename
the constant and its comment to what the test asserts: an upper bound on the lowest working
`safeTxGas`. Tests are outside the code hash.

**I5. CHANGELOG.md lines 13 and 14** say the mutation campaign, among others, runs "all in CI". It
runs in the nightly workflow, as do the long Halmos and Medusa runs. Say which run where.

**I6. TESTING.md and docs/safe-app-paths.md disagree on what is confirmed.** TESTING.md lines 187
and 188 state that the Transaction Builder "always sends a single call as a plain call", and lines
64 to 67 that the files match what the builder exports. docs/safe-app-paths.md lines 62 to 65
still mark the checksum's loading and the single plain call "to confirm". Confirm both on Sepolia
and drop the marks, or soften TESTING.md and ask testers to report the operation Safe{Wallet}
shows.

**I7. The contract's own comment counts one departure.** src/Approvals.sol lines 9 to 11 say N2.1
specifies the contract "with one change the owner ruled". DESIGN-NOTES.md lists two: point 6 and
the kind-1 zero check of point 7. The comment is part of the hashed source, so change it only if
`src/` changes for another reason before deployment; otherwise leave it and let DESIGN-NOTES.md
stand as the full list.

**I8. DESIGN-NOTES.md lines 42 to 45 need one more case for the amendment.** "An address without
code cannot gain contract code later in the block" holds for a key wallet. A contract that
approves from its own constructor has no code at the call and has code after the block, so the
proposed rule, which reads the state after the block, counts its approval as a contract's. That
is likely the intent, since the approval is the new contract's own, but N2.1 point 6 names a
contract still under construction among the callers it refuses. The amendment should state the
case.

**I9. The date for reading approvals reads like a date for counting them.** README.md line 16,
STUDY.md line 6 and TESTING.md line 10 give "about 7 to 9 December" for when the chain reads
approvals. The specification's main, 25172f9, still carries N2.1 point 6 and N2.2 check 5 as
adopted, and SECURITY.md line 38 and docs/deploying.md line 279 say no chain release may list the
contract before the amendment. Tie the date to the amendment in those three places.

**I10. Still open from reviews 2 and 3.** sigstore installs by version only, in ci.yml line 214 and
nightly.yml line 113, as docs/testing.md states. The job's token is read-only and the job makes no
release artifact, so the exposure is limited to the Medusa result.

## Earlier reviews: were their findings fixed?

I read docs/security/reviews.md and the three reports after forming the findings above.

- **Review 3.** M1 is fixed as its table says: SECURITY.md line 35 now says the word is proven and
  the event tested; `test_opcodeAllowlistWithExactCounts` exists with exact counts; the trailing-
  bytes environment test asserts all four topics, the emitter and the empty data. Its third fix
  item, longer calldata, was not taken (L1 above). L1 is stated, not widened (L1 above, and I2 for
  one inaccuracy). L2 is fixed: the fixture now holds every receipt with its consensus encoding,
  checked against `receiptsRoot`, and the raw header, checked against the block hash; I verified
  both independently. L3 is fixed in DESIGN-NOTES.md and the mainnet checklist. I1 to I6 are
  fixed. I7 is mostly fixed (I3 above). I8 is kept as stated. I9 is open (I10 above).
- **Review 2.** M1 is fixed for the word, as review 3 found. M2, L1, L2, L4, L5 and L7 are fixed.
  L3 is stated in TESTING.md. L6 is open (I10 above). Its informational items are fixed or stated.
- **Review 1.** Fixed or superseded as its table says.

## What I checked and found sound

- **The contract against N2.1.** Point 1: three non-payable functions with the design's names and
  arguments; id = keccak256(txId || signersHash) for kind 1 and the digest for kinds 2 and 3;
  changeId = keccak256(uint8 kind || bytes32 id) over 33 bytes; the event with three indexed
  fields, four topics and no data, from the one LOG4. Point 2: the word is `uint64(block.number)`,
  read by the public getter, never cleared. Point 3: a repeat reverts before any write. Point 4:
  no owner, admin, upgrade, proxy, receive, fallback or value. Point 5: `address(this)` against an
  immutable fixed in the constructor; the same test refuses an EIP-7702 account delegated to the
  contract (tested) and, by the same reasoning, a CALLCODE. Point 7 with the stated kind-1 departure, which refuses no real
  approval. Points 8 to 10: one CREATE2 address, no pace, one mapping at slot 0 and nothing else
  (`forge inspect` and the storage snapshot agree). Point 6 is the stated departure, implemented
  as written: any caller is recorded under `msg.sender`, and no code is read.
- **The bytecode.** 959 bytes, 906 without the 53 bytes of metadata, the immutable at bytes 484 to
  515. Read by hand from `cast disassemble`: the dispatcher's four selectors, the ABI decoder's
  address cleaning in the getter, the masked `uint64` write after the zero check, two CALLER,
  one NUMBER, one ADDRESS, and no call, create, self-destruct, balance, transient storage, ORIGIN,
  GAS or EXTCODE opcode. Built for Shanghai and for Osaka, the runtime is the same apart from the
  metadata.
- **Recomputed.** With cast: the event topic, the four function selectors and the three error
  selectors; the salt; the init code hash, 1,002 bytes; the address by `cast create2` and `cast
  compute-address`; the code hash with the address written at byte 484; the two per-network
  addresses in the deploying.md footnote; the deploy data, 1,034 bytes, and its hash; the
  deployer's code hash; the three tester changeIds and calldata strings in TESTING.md. With an
  independent script on pycryptodome's Keccak and pyrlp: all 12 vector cases (id, changeId, the
  other kinds' changeIds, topics, slot, word, calldata), all 9 signer lists, and the emitter.
- **The placement fixture.** Regenerated with `tools/make_placement.py` against my own Anvil, it
  came out byte for byte the same as the committed file. Independently: the raw header hashes to
  the block hash and decodes to the stated parent hash, state root, receipts root and number;
  each receipt encoding decodes to its JSON logs; each of the three account proofs walks to the
  approvals contract's account under `stateRoot`, and each storage proof to the block number under
  that account's storage root; the account's code hash is the documented one.
- **The deploy script and docs/deploying.md.** Step 3's commands print the documented values. A
  dry run against my Anvil checks every value and prints the predicted address and code hash;
  with the contract already there it stops at "already deployed; nothing to do", and
  `check(bytes32)` and `cast codehash` print the documented code hash. The script refuses a
  missing value, a wrong chain, a missing or non-canonical deployer, an init code hash other than
  the approved one or the checkout's snapshot, and a predicted address other than the approved
  one, and checks the deployed code against the snapshot with the address written in. DeployTest
  has the 18 tests step 1 names.
- **Halmos.** The proofs reach what they claim, and my mutants 3 to 6 show they see the block
  environment, the gas left, the gas price and a symbolic code hash. Gas and gas price are
  symbolic in Halmos 0.3.3; the block gas limit is fixed at 2^63 - 1; blob opcodes stop a proof
  with an error, as docs/testing.md says.
- **The Safe tests.** Built from Safe 1.4.1's own sources through its proxy factory, on both
  singletons. The whole-transaction figures print as documented: 103,792 and 86,692 on the
  singleton, 112,514 and 95,414 on SafeL2, so STUDY.md's 87,000 to 113,000 holds.
- **Gas.** The cold calls print 28,047, 27,868 and 27,890, and the batched flood 25,586 an event,
  as docs/gas.md says; the design's flood floor of 25,000 holds.
- **CI.** Run 46390946400 of a56e2b7 passed all six jobs; nightly run 46349129372 of 5b7eb44
  passed all 19. Actions are pinned by commit, credentials are not persisted, permissions are
  read-only, and Dependabot leaves Safe's submodule alone.
- **Documents.** Plain prose, short sentences, no marketing words, and figures that agree with
  what I measured apart from I1 to I9. No real wallet address appears: every 20-byte address in
  the documents is the CREATE2 deployer or one of this build's three predicted addresses. Every
  commit carries a sign-off, as CONTRIBUTING.md requires.

## Commands run

```text
forge build                                   Compiling 64 files with Solc 0.8.37 ... Compiler run successful!
forge test                                    Ran 12 test suites in 63.70s: 134 tests passed, 0 failed, 0 skipped (134 total tests)
FOUNDRY_PROFILE=halmos halmos --contract ApprovalsSymbolicTest
                                              Symbolic test result: 10 passed; 0 failed; time: 82.28s
python tools/snapshots.py --check             exit 0, no output
python tools/make_vectors.py --check          exit 0, no output
python tools/make_tx_builder.py --check       exit 0; the three files, their changeIds and calldata
python tools/check_addresses.py               address 0x9B34487efDC7796998AB13635B832dD83b2b6b5E, init code hash
                                              0xd4d3c76e...c29cef, code hash 0xb234e1d2...d4ccb4: 5 files agree
python tools/check_coverage.py                src/ coverage: lines 22/22, statements 30/30, branches 5/5, functions 6/6
python tools/check_slither.py                 1 findings, each with its row in docs/security/slither-triage.md
python -m unittest tools.test_tools           Ran 24 tests ... OK
forge fmt --check                             exit 0
forge lint --deny notes                       exit 0
forge snapshot --check --no-match-test "^(testFuzz_|invariant_|test_exactlyFourFunctions)"
                                              113 tests passed; no gas change
forge test -vv --match-test "test_gas_cold|test_gasFloor|test_gas_wholeTransaction"
                                              28,047 / 27,868 / 27,890; 25,586; 103,792 / 86,692; 112,514 / 95,414
anvil --port 8631 --timestamp 1767225600, then python tools/make_placement.py --rpc http://localhost:8631
                                              wrote ...: block 2, logs at block indexes [0, 1, 2] and receipt places
                                              [0, 0, 1]; identical to the committed fixture; Anvil stopped by its pid
forge script script/Deploy.s.sol (dry run, own Anvil); --sig "check(bytes32)"
                                              all checks pass; already deployed; code hash 0xb234e1d2...d4ccb4
deploying.md step 3, cast compute-address     the documented init code hash, address and code hash
gh run list -R 6529-Collections/6529chain-approvals --limit 5
                                              CI 46390946400 (a56e2b7) success; Nightly 46349129372 success;
                                              three Dependabot update runs success
Independent fixture check (pycryptodome, pyrlp)
                                              12 cases, 9 signer lists and the emitter recomputed; 3 account and
                                              storage proofs verify against stateRoot
Eight planted backdoors, each: forge test and halmos as in L1's table
A widened long-calldata fuzz test in scratch  passes on the reviewed code (10,000 runs); fails mutants 1 and 8
```
