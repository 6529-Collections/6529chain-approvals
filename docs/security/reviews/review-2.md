# Review 2: 6529chain-approvals at 65daedc

Reviewed: commit 65daedc of the 6529chain-approvals repository, with lib/forge-std at v1.17.0
and lib/safe-smart-account at v1.4.1 (bf943f8). The design was read from design/tx-catalog.md at
the specification repository's origin/main, 25172f9, the commit DESIGN-NOTES.md names.
DELEGATION-TO-MULTISIG.md was not reviewed. Nothing was deployed and no file in the repository
was changed apart from this one. Mutants were built in scratch copies outside the repository.

## Score: 8.5 out of 10

The contract is correct. I found no way to record in another account's name, change or delete a
word, hold ether through a call, reach a call or a create, or collide storage. It matches N2.1
point by point, apart from the two departures DESIGN-NOTES.md states, and the any-caller departure
is implemented and tested as written. Every check the repository names passes here and in the
first CI run on GitHub, the vectors and addresses recompute by hand, and the documents are careful,
plain and mostly accurate. Two things hold the score below 9. First, the automated checks are
weaker than the documents say: four backdoors I planted, each of which records approvals in
another account's name, pass all nine Halmos proofs and every behavioral Forge test, and fail only
the tests that any source edit fails (the pinned address and two exact gas figures). Second, the
any-caller departure moves a safety check to the 6529 chain without saying what the chain needs
in order to make it. An event carries no code, the approvals handler reads no Ethereum state, and
a code hash alone does not tell an EIP-7702 account from a contract. The adopted catalogue still
assumes the contract refuses key wallets. Neither blocks a Sepolia test deployment. Both should be
fixed in documents and tests before the Sepolia call for testers, and the second must be settled
in the catalogue before mainnet. With the Medium findings fixed, and L2 to L4, which touch
what testers are told, the repository is a 9.

## Findings

### Critical

None.

### High

None.

### Medium

**M1. The proofs and the Forge suite pass with backdoors that record in another account's name.**

Files: test/symbolic/ApprovalsSymbolic.t.sol lines 19 to 37 and 288 to 292; halmos.toml line 7;
test/Snapshots.t.sol lines 44 to 57; docs/testing.md lines 5, 77 to 106 and the planted-bug table
from line 114; SECURITY.md line 34.

What is wrong. The Halmos proofs make the caller, the value, the block number and calldata of up
to 132 bytes symbolic. The chain id, the timestamp, `tx.origin` and the other environment values
stay at Halmos's fixed defaults, and no calldata longer than 132 bytes is tried. docs/testing.md
lists the calldata bound but not the environment bound, and line 5 and SECURITY.md line 34 say
the rule is proven "for every calldata" and "over arbitrary calldata". I planted five changes in
`_record`, one at a time, regenerated the snapshots as CONTRIBUTING.md asks after a change to
`src/`, and ran `forge test` and the Halmos proofs:

| Mutant | Change | Halmos | Forge failures |
| --- | --- | --- | --- |
| A | Calldata of exactly 164 bytes records under an address taken from bytes 132 to 151 | 9 of 9 pass | 4: the two documented-address tests in DeployTest and the two exact whole-transaction gas tests in the Safe suites |
| B | On chain id 1 only, an id whose low 16 bits are 0x6529 records under an address taken from the id | 9 of 9 pass | The same 4 |
| C | When `tx.origin` is 0x...dEaD, records under an address taken from the id | 9 of 9 pass | 9; the fuzzer found it because Foundry tries that well-known address |
| D | After a timestamp in 2028, records under an address taken from the id | 9 of 9 pass | The same 4 as A |
| E | An added `fallback()` that, for 200 bytes starting 0x12345678, records a proposal approval under an address taken from the calldata, sharing `_record`'s one SSTORE | 9 of 9 pass | The same 4, and `test_DeployedCodeMatchesTheSnapshot`, whose immutable offset moved from 484 to 383 |

In A, B, D and E no behavioral test fails. `test_codeHasNoCallsCreatesOrSelfdestruct` passes (one
SSTORE, one LOG4) and `test_exactlyFourFunctions` passes, because it counts the selectors in the
snapshot file and a fallback has no selector. The tests that do fail are the ones a comment edit
or a refactor also fails, and the fix for those is to update the documented address and gas
figures.

Why it matters. The contract cannot be changed once deployed. The documents present the proofs as
a second line of defense behind review; for changes like these they are not. The real defense is
a reader of the source diff and of the regenerated ABI snapshot, which for E gains a
`"type": "fallback"` entry.

Fix. In each proof make the chain id, timestamp, origin, coinbase, prevrandao, base fee and gas
price symbolic (`vm.chainId`, `vm.warp`, `vm.prank(caller, origin)` and the like with symbolic
values). Add calldata lengths beyond the ABI, such as 164, 196 and 260, and a proof that takes a
valid approve call followed by symbolic trailing bytes. Add a Forge fuzz test that sends each
approve call with random trailing bytes, chain id, timestamp and origin and checks that only the
caller's word changes. Make `test_exactlyFourFunctions` read the build's ABI, not the snapshot,
and refuse any `fallback` or `receive` entry. Add the environment bound to docs/testing.md and
the planted-bug table, and change SECURITY.md line 34 and docs/testing.md line 5 to state the
bounds.

**M2. The any-caller departure: its main cost is not stated and the adopted design still says
the opposite.**

Files: DESIGN-NOTES.md lines 10 to 27; STUDY.md lines 37 to 48; SECURITY.md line 37; TESTING.md
lines 184 to 189; docs/deploying.md lines 238 to 262.

What is right. The code records any caller under `msg.sender` and reads no code. Unit, fuzz,
invariant, Medusa and Halmos tests cover key wallets, contracts under construction, EIP-7702
accounts set by etch and by a signed authorization, and arbitrary code. The CHANGELOG, STUDY.md,
SECURITY.md and TESTING.md all say it. DESIGN-NOTES.md states three costs, and they are right:
the line takes events from key wallets, the flood figures stand, and the reason for point 6 now
rests on a chain rule.

What is missing.

1. The chain cannot see code where the rule is meant to live. The approvals handler and its topic
   test read no Ethereum state (N2.3), and the `Approved` event carries no code. To apply "key
   wallets never count" and "EIP-7702 accounts count after an opt-in", the chain needs an account
   proof of each approving wallet at a stated header. A code hash is not enough: telling an
   EIP-7702 delegation (23 bytes starting 0xef0100) from a contract needs the code itself. A Safe
   proxy's code is a few hundred bytes. A large contract's code is larger than one proof step
   (D.5.2's largest is 3,963 bytes). N2.2, N2.3 and N2.3.1 have no such record or check. Under
   the old point 6 the contract made this check for nothing, at the call.
2. Until that exists, the adopted text admits phished key wallets. N2.2 check 5 accepts any
   approval on record. A key wallet that has transacted on the chain is a known address, so N2.3
   stores its approvals, and a keyType-3 transaction of its own address account would pass step 8.
   That is the route point 6 closed.
3. The time of the check matters. An address can gain or drop an EIP-7702 delegation in any
   block. The rule has to judge code at the approval's own block, and must not count approvals
   made before an opt-in. The stored block number and the event's block allow both. Neither is
   written down.
4. The catalogue at 25172f9 still has point 6, TQ-N2-3's outcome (a), part IG's withdrawal of the
   EIP-7702 opt-in types (IG.1) and point 12's evidence list as they were. Nothing in this
   repository tracks the amendment, and the mainnet checklist does not ask for it.
5. TESTING.md line 185 and SECURITY.md line 37 state as fact that the chain never counts key
   wallets. STUDY.md correctly calls it a proposed rule.

Why it matters. The contract is permanent. If keyType 3 opens on the catalogue as adopted, a key
wallet tricked into one `approveTransaction` call has signed a 6529 chain transaction.

Fix. In DESIGN-NOTES.md, state items 1 to 3 as costs of the departure. Ask for the catalogue's
amendment (N2.1 point 6 and point 12, a new N2.2 check, N2.3, N2.3.1, TQ-N2-3, IG.1) and track it.
Add to the mainnet checklist: "the catalogue carries the any-caller rule and the chain's caller
check". In TESTING.md and SECURITY.md, say "the proposed rule" and that it depends on a chain
operation not yet designed. This does not block Sepolia. It blocks mainnet.

### Low

**L1. The deployment's approved values come from the build they check.**

Files: docs/deploying.md lines 27 to 39, 71 to 86 and 104 to 115; script/Deploy.s.sol lines 174 to
197.

The script refuses a wrong chain, a wrong deployer, an unexpected address and a build that differs
from the snapshot, and its post-deploy and `check(bytes32)` checks are right. But step 2 computes
`INIT_CODE_HASH` and `ADDRESS` from the local build, and step 3 passes them back as the approved
values. The snapshot it compares with is in the same checkout. So on a checkout with a changed
`src/` and regenerated snapshots, every check passes and the script deploys that build at its own
address. On mainnet, checklist item 4 (compare with the 6529 chain's configuration) catches this.
On Sepolia nothing outside the checkout does. Fix: take the two expected values from a source
outside the checkout (the release record, or the published address and init code hash read from
the tag on GitHub), and before Sepolia require `forge test --match-contract DeployTest`, which
pins the documented address, and a `git rev-parse HEAD` equal to the recorded commit. In step 5,
say what to do if the receipt has status 0 because someone deployed the same salt and build
first: run `check(bytes32)` and record that transaction.

**L2. The documents claim two independent reviews.**

Files: README.md line 13; SECURITY.md line 14.

The history shows one review (commit 8512577, "review 1's test findings"), made before the
any-caller rewrite (f3c4ed2), and no review report in the repository. STUDY.md line 4 says the
Sepolia deployment "follows an independent review", which agrees with the history. Fix: say what
was reviewed, at which commit, and where the findings are.

**L3. Testers are sent to a private repository.**

Files: TESTING.md lines 54 to 55 and 199 to 200; README.md lines 36 to 41.

The repository is private. Community testers cannot download the Transaction Builder files, clone
it or open an issue. SECURITY.md already says private reporting starts "once the repository is
public". Fix: make it public before the call for testers, or name another channel in TESTING.md.

**L4. The gas figures and the safeTxGas advice hold for one build and one rule set.**

Files: STUDY.md lines 67 to 68 and 109; docs/gas.md line 41; docs/deploying.md lines 146 to 151;
test/safe/README.md lines 14 to 15.

STUDY.md gives 87,000 to 104,000 gas for the whole Safe transaction. That is the plain Safe
singleton. The same suite measures SafeL2, which Safe{Wallet} deploys on many networks, at 95,414
to 112,514. Both are Safe's source compiled with solc 0.8.37, not Safe's deployed 0.7.6 build;
test/safe/README.md says so, STUDY.md does not. docs/deploying.md says Sepolia runs the
Glamsterdam rules, whose state gas made another contract's deployment run out of gas, while
gas.md says mainnet runs Osaka. No approval figure and not the 40,000 safeTxGas advice has been
measured under Glamsterdam. If a fresh slot costs more there, a Safe transaction sent with
safeTxGas 40,000 fails the approval and uses the nonce. Fix: give both ranges and the caveat in
STUDY.md, advise safeTxGas 0 until the Sepolia deployment is measured, and ask testers in
TESTING.md to report the gas used.

**L5. The nightly deep run repeats the same inputs every night.**

Files: foundry.toml line 41; .github/workflows/nightly.yml lines 38 to 41.

`seed = "0x6529"` is inherited by the deep profile (`FOUNDRY_PROFILE=deep forge config` shows it),
and the nightly job does not override it. With unchanged code, every night runs the same 200,000
fuzz cases and the same invariant sequences. Fix: set `FOUNDRY_FUZZ_SEED` to a fresh value each
night and print it, so a failure can be replayed.

**L6. The tool that checks Medusa's signature is not pinned by hash.**

Files: .github/workflows/ci.yml line 203; .github/workflows/nightly.yml line 73.

Slither and Halmos install with `--require-hashes`. `sigstore==4.5.1` installs by version only,
with its dependencies unpinned, and it is the tool that decides whether the downloaded Medusa
binary is genuine. Fix: put sigstore in a hashed requirements file.

**L7. Several statements are out of date with this commit.**

- docs/testing.md line 16: "The suite runs 125 tests". `forge test` runs 130.
- docs/testing.md lines 173 to 175 and 290 to 292: no Medusa campaign and no workflow has run. CI
  run 46326074740 of this commit ran all six jobs, 5 minutes of Medusa included, and passed.
- docs/testing.md line 269: the CI table leaves out the vector and Transaction Builder checks that
  ci.yml lines 76 to 80 run. docs/development.md lines 27 to 40 leave out `forge lint --deny
  notes`.
- docs/development.md line 47: "the vectors' emitter". The vector file has no emitter.
- deployments/README.md line 55: `"runtimeBytes": 1042` is the runtime length before the
  any-caller change. It is now 959.
- docs/testing.md line 30 asks for Python 3.10 or later; docs/development.md says 3.12.

### Informational

**I1. The vector file has no contract address.** The handler's account binding
(`eth_role_account(1)`) and `eth_log`'s emitter are not covered. Add the predicted address and
code hash, and say that the trie key and RLP encoding of the slot route are part D.5's vectors.
The values themselves are right (see below).

**I2. Medusa's ether property cannot fail.** test/medusa/ApprovalsMedusa.sol lines 164 to 166: no
harness action sends value, so `property_HoldsNoEther` is always true. Add a payable action or
say so in docs/testing.md.

**I3. The deploy test's comment overstates what it checks.** test/Deploy.t.sol lines 26 to 29 say
the test fails until docs/deploying.md, docs/deployments.md and TESTING.md are updated. It checks
only its own constants. Only the Transaction Builder files are checked by a tool. A small checker
that finds the address, init code hash and code hash in those documents would close this.

**I4. Slither leaves out script/.** slither.config.json filters `script/`, while SECURITY.md line
28 puts `script/` in scope. The script has no on-chain role, so this is minor; say it.

**I5. STUDY.md's opt-in by approval names no kind.** STUDY.md lines 42 to 45. Say that it would be
a kind-1 approval of an opt-in transaction, and that the chain must accept that one approval
from an account that has not yet opted in.

**I6. Maintenance.** Action SHAs are pinned with nothing to update them (Dependabot or similar),
and there are no issue templates, tags or releases yet. STUDY.md is about 1,180 words, about two
and a half pages; the two-page target is met loosely.

**I7. DESIGN-NOTES.md line 21's "about 49,000 gas" for a key wallet's approval.** Measured with
`forge test --isolate` in a scratch copy: 47,814 for `approveTransaction` and 47,163 for
`approveProposal`, whole transaction, Cancun rules. Close enough; the measured figure is better.

## What I checked and found sound

- **The contract against N2.1.** Points 1 to 5 and 7 to 11 hold: three non-payable functions, the
  ids and `changeId` as specified, the four-topic event with no data and no other emitter, the
  block number stored and never cleared, a repeat that reverts before any write, no receive or
  fallback, the delegatecall refusal by an immutable own address (an EIP-7702 account delegated
  to the contract is refused too), one mapping at slot 0, no pace. The runtime, without its
  metadata, has one CALLVALUE check, one SSTORE, one LOG4, one ADDRESS and no CALL, CALLCODE,
  DELEGATECALL, STATICCALL, CREATE, CREATE2, SELFDESTRUCT, BALANCE or MCOPY. The zero-argument
  departure for kind 1 is stricter than point 7 and refuses no real transaction.
- **Recomputed by hand with cast.** The topic and the three selectors; vector case 0 in full
  (signer list encoding, `signersHash`, id, `changeId`, both other-kind `changeId`s, slot by
  `cast index` and by `cast keccak` of `cast abi-encode`, word, calldata); cases 5 and 11
  (`changeId`, slot, word, calldata); the three tester `changeId`s; the three error selectors; the
  network ids against the specification repository.
- **Addresses and hashes.** The init code hash, the zeroed runtime hash, the code hash with the
  address written at byte 484, and the deploy data hash all recompute from the build. `cast
  compute-address` and `cast create2` give 0x9B34487efDC7796998AB13635B832dD83b2b6b5E for the shared
  salt, and the documented addresses for the per-network salts. Every copy of these values in the
  documents, tests and tester files agrees. The 261,470 gas of the documented Anvil deployment
  agrees with a sum by hand (260,940 before the deployer's and constructor's execution).
- **Deploy script.** Every refusal in docs/deploying.md has a test. The runtime is taken from the
  end of the init code and checked against the snapshot. `check(bytes32)` reads the chain, and the
  document says the post-deploy check under `--skip-simulation` reads Forge's own execution.
- **Safe tests.** They build Safe v1.4.1's own sources from the pinned tag, through Safe's proxy
  factory, with owners signing Safe's EIP-712 hash computed independently, on both the singleton
  and SafeL2. The behavioral conclusions in test/safe/README.md (GS013 with safeTxGas 0, nonce use
  with a non-zero one, the module path, owner Safes by approveHash and EIP-1271, records outliving
  owner changes, MultiSendCallOnly driven by anyone) follow from the tests. The lowest safeTxGas
  figures (25,226 at most) reproduce.
- **CI.** Every action is pinned by commit, credentials are not persisted, permissions are
  read-only. The first CI run of this commit passed all six jobs on GitHub's runners, Medusa
  included, with all four properties passing. The nightly workflow has not run; its cache and
  artifact action SHAs are unverified.
- **Documents.** Plain, short sentences, no filler. Figures for gas, coverage, proofs and addresses
  match what I measured, apart from L4 and L7.

## Commands run and their summary lines

```text
forge build
  Compiler run successful!

forge test
  Ran 11 test suites in 63.35s (360.62s CPU time): 130 tests passed, 0 failed, 0 skipped (130 total tests)

FOUNDRY_PROFILE=halmos halmos --contract ApprovalsSymbolicTest
  Symbolic test result: 9 passed; 0 failed; time: 47.30s

python tools/snapshots.py --check
  (no output) exit 0

python tools/make_vectors.py --check
  (no output) exit 0

python tools/make_tx_builder.py --check
  approvals contract 0x9B34487efDC7796998AB13635B832dD83b2b6b5E, chain ID 11155111, example network id 0x1111111111111111111111111111111111111111111111111111111111111111
  exit 0

python tools/check_coverage.py
  src/ coverage: lines 22/22, statements 30/30, branches 5/5, functions 6/6
  exit 0

python tools/check_slither.py
  1 findings, each with its row in docs/security/slither-triage.md
  exit 0

python -m unittest tools.test_tools
  Ran 16 tests in 0.037s
  OK

forge fmt --check
  exit 0
forge lint --deny notes
  exit 0
forge snapshot --check --no-match-test "^(testFuzz_|invariant_)"
  Ran 9 test suites in 445.19ms (1.75s CPU time): 112 tests passed, 0 failed, 0 skipped (112 total tests)

forge test -vv --match-test gas
  gas an event, batched flood, loop overhead included: 25586
  gas, cold call of approveProposal: 27890
  gas, cold call of approveTransaction: 28047
  gas, cold call of approveValidatorKeys: 27868
  whole transaction gas, fresh Safe (nonce 0 to 1): 103792      (singleton)
  whole transaction gas, used Safe (nonce 1 to 2): 86692        (singleton)
  whole transaction gas, fresh Safe (nonce 0 to 1): 112514      (SafeL2)
  whole transaction gas, used Safe (nonce 1 to 2): 95414        (SafeL2)

gh run view 46326074740
  Coverage, Tool unit tests, Slither, "Format, build, test and snapshots", "Medusa, 5 minutes", Halmos: all passed
  Medusa: Test summary: 4 test(s) passed, 0 test(s) failed

Mutants, in scratch copies, snapshots regenerated, then forge test and Halmos:
  A  forge: 126 passed, 4 failed (documented address x2, Safe exact gas x2)   halmos: 9 passed; 0 failed
  B  forge: 126 passed, 4 failed (the same)                                   halmos: 9 passed; 0 failed
  C  forge: 121 passed, 9 failed (fuzz, invariant and harness tests among them) halmos: 9 passed; 0 failed
  D  forge: 126 passed, 4 failed (the same as A)                              halmos: 9 passed; 0 failed
  E  forge: 125 passed, 5 failed (the same, and the immutable offset 383 != 484) halmos: 9 passed; 0 failed

forge test --isolate (scratch test, a key wallet's whole transaction)
  approveTransaction from a key wallet, whole tx (isolate): 47814
  approveProposal from a key wallet, whole tx (isolate): 47163
```

Not run: the mutation campaign (`tools/check_mutants.py --run`), Medusa locally, and the deep
profile.
