# Reviews

Each review was made by a reviewer that wrote none of the code, given the code and the design, not
the authors' conclusions. The reports are kept as written.

The reports of reviews 1 to 5 cite the 6529 chain's specification by its part numbers, such as
N2.1, and by a commit of its repository, 25172f9. The specification is not published yet, so
those citations cannot be followed from here. The reports also name
DELEGATION-TO-MULTISIG.md, which is no longer in this repository.

The public repository starts from a single commit. The contract was developed in a private
repository, which is kept as the development record and is not published. The commits and pull
requests that the reviews, the deployment records, the changelog and the repository's other
pages name belong to that record, and the CI runs that the reviews and
[docs/testing.md](../testing.md) name ran there. A reader of the public repository cannot open
them. What a reader can check is the code. After `forge build` on this tree,
`python tools/check_addresses.py` computes the address and the code hash that this build has
once deployed. The check fails if a document that must give them lacks them, or if a document
gives a value it does not know. The two values are the address and the code hash in
[the Sepolia record](../../deployments/sepolia-v2.json), and `python tools/live_check.py`
compares the code on Sepolia with that record.

| Review | Commit | Score | Report |
| --- | --- | --- | --- |
| 1 | 201cab9, 29 November 2026 | 8 of 10 | [review-1.md](reviews/review-1.md) |
| 2 | 65daedc, 30 November 2026 | 8.5 of 10 | [review-2.md](reviews/review-2.md) |
| 3 | 5b7eb44, 30 November 2026 | 8.5 of 10 | [review-3.md](reviews/review-3.md) |
| 4 | a56e2b7, 30 November 2026 | 9 of 10 | [review-4.md](reviews/review-4.md) |
| 5 | 106bcc0, 5 December 2026: a merge of main at 3354ff1 with pull requests #6 (5754935), #7 (8d8ec35) and #8 (a691766) | 9 of 10 | [review-5.md](reviews/review-5.md) |
| 6 | c9de454, 6 and 7 December 2026 | 8 of 10, for version 1 | Not in this repository; [its findings are below](#review-6-what-became-of-each-finding) |
| 7 | ae330e0 for the contract, 70251da for its tests and tools, 10 December 2026 | 9 of 10 for the contract, 7 of 10 for its tests and tools. A second look at 50dd445 scored the tests and tools 8.5 of 10, a third at 6fcb672 scored them 8.8, and a fourth at 5bb8336 scored them 9 | [review-7.md](reviews/review-7.md), [review-7-addendum.md](reviews/review-7-addendum.md), [review-7-addendum-2.md](reviews/review-7-addendum-2.md), [review-7-addendum-3.md](reviews/review-7-addendum-3.md) |

Reviews 1 to 6 saw version 1 of the contract, which recorded the caller's address and nothing
about its code. Review 1 saw it while it still refused key wallets and EIP-7702 accounts; reviews
2 to 6 saw it recording any caller. Version 1's Sepolia deployment is the build of a56e2b7, the
commit review 4 scored.

Review 6 recommended a second version that records what the caller was at the time of the call.
Version 2, the current contract, is a simpler form of that recommendation.

Review 7 saw version 2: its source at ae330e0, the build on Sepolia, and the tests and tools at
70251da. It found no defect in the contract and nothing that calls for a new deployment. Its
findings are about the tests and the tools, the bytecode proof first among them.

The merge rebased these commits. On the `main` branch of the development record, commit bc122af
has the tree of ae330e0, and b8b0bed that of 70251da.

The report and its addenda are kept as their reviewer wrote them. Three passages of the report
need a note:

- Its verdict says that a call writes one word and one event. That is an approve call that
  succeeds. A refused call writes nothing, and `approved` only reads.
- The programs of its appendices run against the tools at 70251da. The tools changed after it,
  and they now refuse the thirteen runtimes of Appendix A, as the first addendum confirms.
- The fourth test of Appendix C says it fails if the length in the facts is cut below 32 bits.
  With its 65,537 bytes of code it fails on a cut to 16 bits or fewer.
  `test_codeFacts_codeLongerThan16777215Bytes` does the same for a cut to 24 bits or fewer, and
  the bytecode proof and the code snapshot hold the bits above.

## Review 1: what became of each finding

| Finding | Severity | What became of it |
| --- | --- | --- |
| 1. The tests cannot see an added entry point | Medium | Fixed: `test/Snapshots.t.sol` pins the code; the opcode scan counts exactly one `SSTORE`; Halmos proofs over arbitrary calldata. Review 2 found the proofs' environment bound; see its M1 |
| 2. The gas test measured warm calls as cold | Medium | Fixed: one cold test per kind, through a probe contract; the figures in STUDY.md and DESIGN-NOTES.md corrected |
| 3. Open point 14 unsettled | Medium | Settled: the 6529 owner accepted the stated limit on 29 November 2026 |
| 4. The EIP-7702 ruling's cost was not in the question | Low | Superseded: the 6529 owner rejected the refusal; the contract records any caller |
| 5. Safe modules and how each kind ends | Low | Fixed in STUDY.md |
| 6. What a stranger gains through a forwarder | Low | Fixed in STUDY.md |
| 7. A file permission for a test that did not exist | Low | Fixed: the vector test exists |
| 8. Invariants dropped reverting actions; one seed | Low | `fail_on_revert = true`. The nightly seed: review 2's L5 |
| 9. Compiler settings | Informational | The toolchain moved to the 6529-provenance repository's |
| 10. The code hash can be known before deployment | Informational | DESIGN-NOTES.md, choice 3; `script/Deploy.s.sol` predicts it |
| 11. The EIP-7702 test | Informational | Moot: the check is gone |
| 12. The slot formula dropped the padding | Informational | Fixed in STUDY.md |
| 13. Two loose threat lines | Informational | Fixed in STUDY.md |
| 14. STUDY.md over two pages | Informational | Cut to about 1,200 words |
| 15. Small tests worth adding | Informational | Added: STATICCALL, an account delegated to the contract, and Safe v1.4.1's own contracts |

## Review 2: what became of each finding

| Finding | Severity | What became of it |
| --- | --- | --- |
| M1. The proofs and the Forge suite pass with planted backdoors | Medium | Fixed: every proof takes the block environment as symbolic; calldata to 260 bytes and an approve with trailing bytes; two environment fuzz tests; `test_exactlyFourFunctions` reads the build's ABI and refuses a fallback. All five planted backdoors now fail (docs/testing.md) |
| M2. The any-caller departure's main cost unstated | Medium | Fixed in DESIGN-NOTES.md and SECURITY.md; the chain's rule for which calls count is proposed and on the mainnet checklist |
| L1. The deployment's approved values come from the build they check | Low | Fixed: docs/deploying.md takes them from the release record and checks the checkout's commit, cleanliness and submodules first |
| L2. "Two independent reviews" | Low | Fixed: the table at the top of reviews.md lists each review |
| L3. Testers sent to a private repository | Low | TESTING.md said that its links would not open until the repository was public. The links lead to the public repository |
| L4. Gas figures for one build and one rule set | Low | Fixed: STUDY.md gives both singletons' range and its basis; `safeTxGas` 0 until Sepolia is measured; testers report the gas used |
| L5. The nightly seed | Low | Fixed: a fresh seed each night, printed |
| L6. sigstore not pinned by hash | Low | Fixed: `requirements-sigstore.txt` is hash-locked and both workflows install it with `--require-hashes` |
| L7. Out-of-date statements | Low | Fixed |
| I1. No contract address in the vectors | Informational | Fixed: the emitter and its CREATE2 inputs; and a placement fixture from real blocks |
| I3. The deploy test's comment overstated | Informational | Fixed, and `tools/check_addresses.py` checks the documents |
| I5. The opt-in approval named no kind | Informational | Fixed in STUDY.md at the time: a kind-1 approval of an opt-in transaction. STUDY.md no longer describes the opt-in, which belongs to a later rule version |
| I2. Medusa's ether property could not fail | Informational | Fixed: a payable action |
| I4. Slither leaves out script/ | Informational | Stated; forge lint and Deploy.t.sol cover the script |
| I6. Maintenance | Informational | Dependabot for actions, pip and submodules; issue templates |
| I7. A key wallet's gas | Informational | DESIGN-NOTES.md uses the measured figure |

## Review 3: what became of each finding

| Finding | Severity | What became of it |
| --- | --- | --- |
| M1. Nothing proves the event names the caller | Medium | SECURITY.md now says the word is proven and the event tested. The environment fuzz tests check all four topics and the empty data; `test_opcodeAllowlistWithExactCounts` refuses any opcode or count the reviewed runtime lacks, such as `ORIGIN` |
| L1. Backdoors keyed on long calldata or the caller's code | Low | Stated in docs/testing.md; the opcode allowlist refuses the `EXTCODE*` such a change needs |
| L2. The placement fixture had no receipts | Low | Fixed: every receipt of the block, as JSON and in its consensus encoding, checked against `receiptsRoot`; the raw header, checked against the block hash |
| L3. Mainnet cannot "wait" | Low | Fixed: the gate is the chain release that lists the contract, and the documents say so |
| I1. Small figures out of date | Informational | Fixed |
| I2. TESTING.md overstated the `safeTxGas` risk | Informational | Fixed: "can fail" |
| I3. "Caps per address and per day" | Informational | Fixed in STUDY.md |
| I4. Which state the caller rule reads | Informational | DESIGN-NOTES.md: the state after the approval's block, and why that errs toward not counting |
| I5. No cases the handler must skip | Informational | Fixed: `handlerMustSkip` in the vector file |
| I6. Dependabot tracked Safe's main branch | Informational | Fixed: Dependabot ignores that submodule |
| I7. Internal roles in public documents | Informational | Fixed in TESTING.md and DESIGN-NOTES.md |
| I8. STUDY.md a little over two pages | Informational | Kept: about 1,200 words |
| I9. sigstore by version only | Informational | Fixed, with review 2's L6 |

## Review 4: what became of each finding

| Finding | Severity | What became of it |
| --- | --- | --- |
| L1. Calldata past 292 bytes untested; event-only and gas-limit backdoors pass once the opcode table is rewritten | Low | `testFuzz_longApproveCallsWriteOnlyTheCallersWord` sends whole approve calls up to 4,096 bytes and checks the word and all four topics; the any-call fuzz checks the whole event; docs/testing.md and SECURITY.md say the automated layers are regression checks and that source review at the tagged commit is the defense; the four backdoors are in the planted-bugs table; a log-reading prover was listed for before mainnet; `tools/prove_runtime.py` now proves the event (review 5) |
| I1. CI and nightly results out of date | Informational | Fixed |
| I2. The caller's code hash | Informational | Fixed: the proofs catch a code-hash key; a code-length key passes |
| I3. Internal role words | Informational | Fixed |
| I4. A stale Safe test constant | Informational | Renamed to the bound it asserts |
| I5. "All in CI" | Informational | Fixed: which run where |
| I6. Transaction Builder facts not confirmed | Informational | TESTING.md asks testers to report the operation Safe{Wallet} shows |
| I7. The contract's comment counts one departure | Informational | Kept: the comment is part of the hashed, deployed source; DESIGN-NOTES.md is the full list |
| I8. A contract approving from its constructor | Informational | Added to the amendment notes in DESIGN-NOTES.md |
| I9. The date reads like a date for counting | Informational | Fixed in README.md, STUDY.md and TESTING.md |
| I10. sigstore by version only | Informational | Fixed, with review 2's L6 |

## Review 5: what became of each finding

Review 5 saw the same contract as review 4 and reviewed what this round added: the bytecode proof,
the live-network checks, the lock-file check, the workflows and the documents.

| Finding | Severity | What became of it |
| --- | --- | --- |
| L1. The bytecode proof proves a write is right, not that an approval is recorded | Low | Fixed: each approve function must have a path that records an approval, no approve path may succeed without one, only the approve functions and `approved` may succeed, and `approved` must return the low 64 bits of the design's slot. The review's five runtimes are unit tests and each fails. A wallet refused by a `REVERT` stays Halmos's layer, as docs/testing.md says |
| L2. The daily fork tests were pinned to a block the public endpoint stops serving | Low | Fixed in #6: the fork runs at the endpoint's newest block, `SEPOLIA_FORK_BLOCK` replays an older one on an archive endpoint, and the Safe's salt is the fork block's |
| L3. `check_locks.py` passed a lock with a hand-added hash | Low | Fixed in #7: the compile is seeded with versions only, a lock without its `.in` fails, and a test checks that `compile_lock` hands uv the seed |
| I1. The live check measured mainnet against a second, unhashed code read | Informational | Fixed in #6: it uses the code whose hash it checked |
| I2. The fork suite had no key wallet and runs under Cancun rules | Informational | Fixed in #6: a key wallet's approval through `vm.prank`, and the docs say the fork checks behavior, not Sepolia's gas |
| I3. Statements the new layers made stale | Informational | Fixed: the Layers and CI tables in docs/testing.md, TESTING.md's gas line, the `safeTxGas` figure in test/safe/README.md, review 4's row above and the changelog |
| I4. AGENTS.md said the chain pins the address; the Writer install named only a tag | Informational | Fixed: the chain is to pin it when a release lists the contract, and the install line names commit c4367d5 |
| I5. The Live networks workflow skipped pull requests that can break it | Informational | Fixed in #6: it also runs on changes to `src/`, `test/utils/` and `tools/snapshots.py` |
| I6. `prove_runtime.py --rpc` trusted the endpoint and gave an unclear message for no code | Informational | Fixed: it compares the code with the record's code hash, prints the hash it proved, says "no code at the address", and reads the code itself |
| I7. Sepolia headers have 23 fields; the placement fixture's has 21 | Informational | Stated in STUDY.md under What the chain reads; the decoder is the validator's work |

## Review 6: what became of each finding

Review 6 was made on 6 and 7 December 2026 by a reviewer working apart from this repository's
authors, on version 1 at c9de454, with the 6529 chain's design beside it. It scored version 1 at
8 of 10 and recommended a second version for mainnet. Its report quotes the 6529 chain's design,
which is not published, so the report is not in this repository. The table gives each finding in
this repository's words.

| Finding | Severity | What became of it |
| --- | --- | --- |
| H1. Version 1 recorded any caller, so a chain reader that trusted the record would count a key wallet's call | High | Version 2: each record carries the caller's code facts, read during the call, and a call made without code is stored apart from one made with code. Which calls count is the 6529 chain's rule, and no chain release lists the contract before that rule says so ([deploying.md](../deploying.md#mainnet-checklist), point 3) |
| M1. The signing instructions understated what appointing a delegate gives away | Medium | STUDY.md and docs/safe-app-paths.md say what the app must show before signers appoint, replace or end a delegate, and that a contract that forwards calls for anyone can act for an identity it is bound into |
| M2. The chain has no reader for a contract wallet's vote on a shared account's proposal | Medium | README.md and STUDY.md mark it as not yet available. The reader is the chain's work; `approveProposal` carries the digest unchanged |
| M3. The bytecode proof counted a path that no call can take as proof that a function works | Medium | Fixed: `tools/prove_runtime.py` also runs concrete calls of every function, from four kinds of caller then and six now, and fails when one does not behave as the design says. `tools/test_tools.py` plants a getter and an approve function behind a test no call can pass, and a control every call passes |
| M4. The deployment guide's receipt checks did not fit a deployment sent from a Safe | Medium | Fixed in [deploying.md](../deploying.md#6-check-the-deployment): separate checks for a key and for a Safe, the Safe's `ExecutionSuccess` event and transaction hash, the code one block earlier, and a second endpoint whose chain ID is checked |
| M5. Passing checks do not show that a change was reviewed | Medium | Open, and the 6529 owner's to settle: the rule on `main` asks for a pull request and its checks, and for no approving review. The mainnet checklist now asks that someone other than the last author compare the tag with the last reviewed commit (point 2) |
| M6. The pinned Foundry action still ran an installer that picks its own latest version | Medium | Fixed: `.github/actions/install-foundry` downloads the pinned release by its exact URL, compares the archive with a pinned SHA-256 for each runner platform, and stops when they differ. The download is retried; a wrong digest is not |
| L1. The advice on a failed Safe approval left out the signed `gasPrice` | Low | Fixed in STUDY.md, TESTING.md, test/safe/README.md and docs/deploying.md: both `safeTxGas` and `gasPrice` at zero, and both are fields of the Safe transaction, not the Ethereum fee |
| L2. The live check trusted the endpoint's label | Low | Fixed: `tools/live_check.py` checks each endpoint's chain ID, records the block hash of its readings, checks the Safe singleton's code, and takes a Safe estimate only when the same call returns true |
| L3. The typed data alone cannot reproduce `signersHash` | Low | STUDY.md and docs/safe-app-paths.md say the app must export the ordered signer list beside the typed data. The export is the app's work |
| L4. The deployment guide said more was rehearsed than was | Low | Fixed: docs/deploying.md lists what has been run, and each record says what its operator did and did not do |
| L5. A failed shell check did not stop the next command | Low | Fixed: the guide runs in one shell with `set -euo pipefail`, and the library check is a test that fails |
| L6. `check_locks.py` kept only the last of two entries for one package | Low | Fixed: a second entry for a name is reported, with a regression test |
| L7. Gas and progress claims had lost their qualifiers | Low | Fixed: each figure names the rules it was measured under and whether it is measured or estimated; dates that were plans are gone |
| L8. Two accounts of an EIP-7702 account before its opt-in | Low | The documents here say one thing: under the first rule as proposed, its call does not count, and a later rule version can count it after an opt-in. The rule itself is the chain's |
| L9. The fork test assumed the live contract holds no ether | Low | Fixed: it compares the balance before and after the refused call |
| L10. The proof rejected a correct getter that used another form of the wallet argument | Low | Fixed: the proof compares the two terms in one form on a path that checked they are equal, with a test of that and of a wallet argument with dirty padding |
| I1. "Holds no money" | Informational | Fixed: the contract has no payable function and cannot send ether. Ether forced into it stays |
| I2. A stored block number of zero would read as no record | Informational | Stated in STUDY.md: on Ethereum no transaction is in block 0 |
| I3. The bounds of the proofs | Informational | docs/testing.md gives the calldata lengths, the callers and the loop limit each proof covers |
| I4. The older multisig paper describes another design | Informational | Removed: DELEGATION-TO-MULTISIG.md proposed another feature, a shared wallet a Safe funds, and its caps, payee and end date were being read as limits on a delegate. It is in this repository's history up to version 1 |
| I5. The address checker reads five files | Informational | docs/deploying.md, step 8, says what it reads and what it cannot tell |

## Review 7: what became of each finding

Review 7 was made on 10 December 2026. It scored the contract at 9 of 10 and its tests and tools
at 7 of 10. No finding changed `src/Approvals.sol`, so the build on Sepolia is the build it
reviewed. The fixes below are in the tools, the tests and the documents.

| Finding | Severity | What became of it |
| --- | --- | --- |
| M-1. The bytecode proof did not prove that an honest call succeeds | Medium | Fixed: a path that ends in `REVERT` must have decided one of the design's eight reasons to refuse, the contract's own three in the order of its source, or the proof fails. The review's thirteen wrong runtimes, a kill switch and a refusal from a chosen block among them, all fail it now, and `tools/test_tools.py` builds each of them ([testing.md](../testing.md#bytecode-proof)) |
| L-1. The proof let `approved` take ether; no Forge test sent it ether | Low | Fixed: a path that succeeds must have decided that the call value is zero, and a witness calls `approved` with value. `test_valueReverts_theGetter` sends it ether |
| L-2. The proof did not check argument decoding or return data | Low | Fixed: a path that succeeds must have decided that every argument word is present, `approved` that its wallet word is an address, and an approve function must return nothing. `test_getterRefusesMalformedArguments` and `test_approveReturnsNothingAndRefusesShortArguments` make the same calls in Forge |
| L-3. The proof had no model of gas or of memory size | Low | Counted, not priced. A path that records or answers runs exactly as many instructions as the reviewed runtime's, and a path that refuses runs no more than its function's longest refusal there. Every path uses at most the first 512 bytes of memory and reads storage once. Two kinds of added cost stay outside the proof: work in a refusal up to that count, and a dearer instruction in place of a cheaper one |
| L-4. A one-byte change of the runtime made the proof take memory without end | Low | Fixed: the memory bound is checked before anything of the size asked for is built, and a term is bounded at 256 parts. Each of the review's runtimes fails in milliseconds |
| L-5. Two masks in the contract had no test of behavior | Low | Fixed: `test_codeFacts_codeLongerThan65535Bytes`, `test_codeFacts_codeLongerThan16777215Bytes` and `test_blockNumberPast64Bits_storesItsLow64Bits`. A length mask cut to 25 to 31 bits passes every Forge test of behavior: code long enough to show it costs more gas than a test has at Foundry's default limit. The bytecode proof and the code snapshot hold those bits. The mutation triage says what holds the assembly block, where the campaign makes no operator mutants |
| L-6. Calls that decide what a record means were never made in a test | Low | Fixed: `test_setup_theCreatorCanHaveTheSafeApprove`, a Safe that approves during its setup before any owner signs, and `test_recordStandsWhenOtherCodeTakesTheAddress`: code is created, approves and destroys itself in one transaction, and other code is deployed at the same address in a later one |
| I-1. What the code facts prove, and what they do not | Informational | Stated in SECURITY.md: other code can show the same length and first three bytes, so a reader that must know a caller is a Safe checks its code hash and its singleton in Ethereum's state. The facts do not show that a wallet's owners signed |
| I-2. In block 0 the stored word of a caller without code is zero | Informational | Stated in STUDY.md, SECURITY.md and testing.md, with `test_blockZero_aRecordCanBeAnEmptyWord`. The vector file's formula now says the word is not zero for a block number from 1 to 2^64 - 1 |
| I-3. An approval cannot be renewed | Informational | Stated in STUDY.md and SECURITY.md: an action that must be approved again needs a new id |
| I-4. Revert data was outside the proof | Informational | Fixed with M-1: a refusing path must return its reason's data, no data for Solidity's five and the error's selector for the contract's three |
| I-5. The deploy script's check after deploying is a simulation | Informational | Stated in the script's header and in [deploying.md](../deploying.md): the check on the chain is `check(bytes32)`, run afterwards |
| I-6. The vectors' list of events to skip lacked one shape | Informational | Fixed: three more logs, for a length of one with a second or a third prefix byte that is not zero, and a length of two with a third. The list has 16 |
| I-7. Every gas figure in the tests is a Cancun figure | Informational | Each figure quoted in the documents names the rules it was measured under, and README.md and STUDY.md give Sepolia's figure beside the local one |

## Review 7: the second look

On 10 December 2026 the same reviewer looked again at the tests and tools, at commit 50dd445
([review-7-addendum.md](reviews/review-7-addendum.md)). The contract's 9 of 10 stood, and the
tests and tools rose from 7 to 8.5 of 10. It found no fault in the bytecode proof and three gaps
around it.

| Finding | Severity | What became of it |
| --- | --- | --- |
| N-1. Eleven checks of the new proof were held by no test | Low | Fixed: each of the eleven has a test. Each of the four rules of `refusal_reason()` has a runtime planted for it that the tool refuses, and the tool with that one rule weakened passes every path of that runtime. Each refusal witness has a test in which the witnesses alone report the fault. `WeakenedProverTest` keeps single weakenings of the tool, the review's 35 among them, and each must fail the test named for it. It kept 127 when the third look read it, and keeps 225 now |
| N-2. Two sentences said the code is replaced "in one transaction" | Informational | Fixed: the changelog and the row for L-6 above say that the other code is deployed in a later transaction |
| N-3. The one instruction bound left short paths much room | Informational | Counted exactly for the paths that record or answer, which must run exactly the reviewed runtime's count of instructions. A refusal is held to its function's longest refusal. The review's three runtimes fail. Work in a refusal up to that count still passes, and so does a dearer instruction in place of a cheaper one |

The second look also named a Forge test that the 9 did not need: a caller with code longer than
2^24 bytes. `test_codeFacts_codeLongerThan16777215Bytes` is that test. A length mask cut to 24
bits or fewer fails it.

## Review 7: the third look

On 11 December 2026 the same reviewer looked a third time, at commit 6fcb672
([review-7-addendum-2.md](reviews/review-7-addendum-2.md)). The contract's 9 of 10 stood, and
the tests and tools rose from 8.5 to 8.8 of 10. This look searched wider than the second. It
made 1,369 single changes to `tools/prove_runtime.py`, 1,268 by a program from the tool's syntax
tree and 101 by hand, and ran the tool's tests against each. It built 43 runtimes that do
something other than the design, and the tool refused every one. It found no fault in the tool
and five gaps in what holds it.

| Finding | Severity | What became of it |
| --- | --- | --- |
| N-4. Eight parts of the checks were held by no test | Low | Fixed: each part has a runtime planted for it that the tool refuses. Each of the eight weakenings is in the kept list, and seven of them twice: as the review wrote it and as it wrote it again on a neighbouring line. For each, the tool with that one part weakened passes every path of the planted runtime, so the part is the only check of a path that refuses it. The four weakenings of the concrete calls' own checks that passed in the same way fail a test now, and so does every other weakening the review wrote by hand |
| N-5. The tool's arithmetic had no test of its own | Low | Fixed: `TermRulesTest` has a table of cases for each rule, the review's 34 assertions among them. Two tests on generated terms go further: each rule keeps what a term means, for every operation on every two of 40 symbols and edge constants and for 4,000 terms built from those, and no two strings of bytes that differ get one hash term |
| N-6. `main()` had no test, and CI takes its exit status | Low | Fixed: `ProveRuntimeMainTest` holds what `main()` returns and prints for the deployed code, for a wrong runtime, for the build, and for code read through an endpoint that is or is not the record's. One test runs the tool as a command and reads its exit status |
| N-7. One wrong number, one missing size | Informational | Fixed: the testing guide gives the kept list's three lengths, and the class pins them. The guide gives the size of both kinds of added cost, in instructions and in gas. The row for N-3 above says "Counted exactly". The branch of `and_()` that did nothing and the unused `MASK56` are gone |
| N-8. `WeakenedProverTest` ran weakened tools in the test process, with no limit | Informational | Fixed: the weakened copies run in a process of their own. The operating system refuses it memory past 2 GiB, it ends itself when one copy has run for 60 seconds, and it is ended after 170. A test shows both limits stopping a process |

Three more changes came of it. The tests plant a path one instruction over its count and one
under, where the nearest was two. The bound on the paths left open is 16, where 1,000 was out
of reach: the deployed code leaves 7 open, and a test sits at the bound's edge. The concrete
calls have a sixth kind of caller, with 24,576 bytes of code, which shows a fault that only code
longer than 255 bytes shows.

The search was then run again on the tool as it stands, with the review's own program and
lists. That run is this repository's own and not the reviewer's. The program makes 1,247 single
changes to the tool, and 1,241 of them fail a test. The six that pass change nothing the tool
does. Two change how the tool finds the module beside it, which Python finds without them. One
moves a bound on a shift whose result is zero on either side of it. Two change a default and an
index that give the same value. One grows the memory of a concrete call by no bytes. Each of
the review's 101 hand-written weakenings fails a test, and the tool refuses each of the review's
43 wrong runtimes.

A second program then made the single changes that the first leaves out. It moves each number
by one in every function, turns each comparison into its other neighbour, swaps an arithmetic
operator for its opposite, and empties a return. Of its 1,051 changes, 105 passed every test. 54
of those were gaps, and each fails a test now:

- the list of opcodes whose terms are held to the bound, entry by entry;
- checks that compared two terms by order, where only equality is meant;
- a jump to an instruction that is no `JUMPDEST`, in the proof and in a concrete call;
- the block of a concrete call that names none, and calldata read past its end;
- a read of memory whose length is a term, which the tool must refuse and not crash on;
- how the build is read, and how the summary counts a reason that no path refused for.

The other 51 change nothing the tool does. Two change the size of a cache. Seven change a type
annotation, which Python never evaluates. 42 change a comparison or a number where no value can
tell the two apart: a length below zero, an opcode that an earlier line has already taken.

A third program empties each text and flips each boolean. It swaps `min` with `max` and `break`
with `continue`, and opens each slice at one end. Of its 389 changes, 51 passed every test. Ten
were gaps, and each fails a test now:

- a concrete `EXTCODECOPY` from an offset other than zero, to a place in memory other than zero;
- what the reader of an endpoint sends, and the URLs it takes;
- the help for `--rpc`, and the names by which a failure prints two symbols.

The other 41 change nothing the tool does. 33 are the names in a table of opcodes, which the
tool keeps for its reader and never prints. Six are in the labels that the witnesses' arbitrary
values are hashed from. One is the name of a term that nothing reads, and one a type annotation.

None of the 98 changes that still pass lets through any of the 43 wrong runtimes. All three
programs make single changes only. Two changes together were not tried.

## Review 7: the fourth look

On 11 December 2026 the same reviewer looked a fourth time, at commit 5bb8336
([review-7-addendum-3.md](reviews/review-7-addendum-3.md)). The contract's 9 of 10 stood, and
the tests and tools rose from 8.8 to 9 of 10. The third look had named a condition for the 9:
its search, run again, must find no single change that passes every test and lets a wrong
runtime through. The reviewer ran that search again, and the condition is met. Its program made
1,247 changes, and the six that pass change nothing the tool does. Each of its 102 hand-written
weakenings fails a test, and the tool refuses each of its 43 wrong runtimes.

The reviewer also checked the counts of the repository's own run, on the repository's lists,
and confirmed them: 2,687 changes, of which 2,589 fail a test and 98 pass. Three counts are of
states between two commits, which the repository does not hold, and the reviewer did not check
them. They are the 105 and the 51 changes that passed before the last tests were added, and
the 64 gaps among them.

It then searched wider. A second program of the reviewer's made 2,594 single changes of ten
kinds that no program had made before, and 219 of them passed the tests. Four of the 219 let a
wrong runtime through. They are two findings, and both are gaps in what holds the tool, not
faults in the tool. The reviewer built five more wrong runtimes, and the tool refused each. It
tried 60 pairs of changes that pass, and none let a wrong runtime through.

| Finding | Severity | What became of it |
| --- | --- | --- |
| N-9. No test held that a comparison of a pinned term with another term stays undecided | Low | Fixed: `test_what_a_path_has_decided` asks for such a comparison both ways round, and it must be undecided. Three runtimes hide a second `SSTORE` behind one, and the tool must refuse each for the write. A call that reaches the write is run on each, and stores twice. The weakening is in the kept list. With it, the tool passes every path of each of the three runtimes, and its whole proof still refuses each by the counts |
| N-10. No test held the count of the last path, or of 14 of the 24 refusals | Low | Fixed: a test runs the count check on made-up results. Each of the 31 paths in turn runs one instruction past its count, and the check must name that path and no other. A runtime is planted in which the refusal of a call with value runs 43 instructions, which passes, and 44, which fails. The kept list holds the check without its first path, and without its last |

The addendum lists five more changes that pass and change no verdict. Each has a test now:

- the concrete calls alone must report an `approved` that logs;
- an `approved` that ends in `STOP` must fail the proof with a message, where the changed tool
  crashed;
- an endpoint that cannot be reached, or that breaks off its reply, must end the tool with its
  own message;
- revert data is named as the call's own when one byte of it is, wherever that byte stands;
- the memory a path uses is the end of its highest byte, and not of its last.

The addendum also found three sentences in the tables of findings that said more than the tests
show. Each is corrected:

- The rows for N-1 and N-4 said that the tool with one part weakened accepts the runtime planted
  for that part. The tests show that it passes every path of the runtime. The whole proof of
  such a tool still refuses 29 of the 31 runtimes, by the counts or by the concrete calls.
- The row for N-4 said that each of the eight weakenings is in the kept list twice. Seven are.
- The row for M3 of review 6 named four kinds of caller. There are six.

The changes that had passed were then run against the tests as they stand now. That run is this
repository's own and not the reviewer's. Each of the four changes of N-9 and N-10 fails a test.
So does each of the 62 changes that the reviewer made by hand for N-10, one for each path left
out of the count check. Of the 219 changes of the reviewer's second program, 205 still pass.
The other 14 are those four and ten that the new tests also catch. All 98 changes of the
three earlier programs still pass, and each changes nothing the tool does. The reviewer ran
each of the 219 and of the 98 on the deployed code and on its 48 wrong runtimes. Apart from
the four, each accepts the first and refuses the others.
