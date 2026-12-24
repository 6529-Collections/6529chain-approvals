# Testing

The tests check the approvals contract against the design's formulas, written out in
`test/utils/Base.sol` independently of the contract. Unit, fuzz and invariant tests run under
Forge. Halmos proves the contract's main rules for any value, block environment and prior
storage, within the bounds on calldata and on the caller's code that
[Symbolic proofs](#symbolic-proofs) gives. A second fuzzer checks the contract against its own
model. CI fails on any line of `src/` the tests miss, on any Slither finding without a triage row
and on any change in the gas snapshot.

## Run it

```bash
git submodule update --init --recursive
forge test
```

On 10 December 2026 the suite ran 154 tests in 13 suites. Every run time and result dated in November 2026 is of
the contract's first version, which kept one mapping and did not read the caller's code. On
30 November 2026 that version's suite, of 135 tests, took 64 seconds on a
48-thread Windows machine; the stateful invariants, at 256 runs of 128 calls each, take most of
that time. To skip them:

```bash
forge test --no-match-test "^invariant_"
```

The `deep` profile runs 200,000 fuzz runs and 2,048 invariant runs of 256 calls. The nightly
workflow uses it with a fresh seed each night, and prints the seed so a failure can be replayed
with `FOUNDRY_FUZZ_SEED=<seed> FOUNDRY_PROFILE=deep forge test`. Pull requests keep the fixed seed
in `foundry.toml`. It is the run to make before a release:

```bash
FOUNDRY_PROFILE=deep forge test
```

On 29 November 2026 the deep profile took 32 minutes on the same machine, and every fuzz and
invariant test passed.

The other layers need Python 3.12, the version CI uses. Slither and Halmos are pinned, with hashes
for Linux, in `requirements-tools.txt` and `requirements-symbolic.txt`. On another platform,
install from the `.in` files.

## Layers

| Layer | Files | What it checks |
| --- | --- | --- |
| Unit | `Approvals.t.sol` | Each rule of the design, one case at a time, each revert with its exact error. The deployed code has no call, create or self-destruct opcode, and one each of `SSTORE`, `LOG4`, `EXTCODESIZE` and `EXTCODECOPY`. See [The caller's code](#the-callers-code). |
| Fuzz | `ApprovalsFuzz.t.sol` | The same rules over random wallets, code, arguments and block numbers, 10,000 runs each. |
| Environment | `ApprovalsEnvironment.t.sol` | Approve calls with 0 to 192 trailing bytes, and any call of up to 260 bytes, under random chain ids, timestamps, origins, coinbases, prevrandao values, base fees and gas prices: a call writes the caller's own word or nothing. |
| Stateful | `ApprovalsInvariant.t.sol` | Five invariants over random histories of approvals from contract wallets, key wallets, EIP-7702 accounts and an account whose code comes and goes, with batches, repeats, delegatecalls and ether. |
| Snapshots | `Snapshots.t.sol`, `snapshots/`, `tools/snapshots.py` | The ABI, the storage layout of two mappings and the code hash of the build are the reviewed ones. The build's own ABI has exactly the four functions and no fallback or receive function. |
| Vectors | `Vectors.t.sol`, `fixtures/approvals-vectors.json`, `tools/make_vectors.py` | The bytes the 6529 chain reads, computed in Python from the design's formulas, are what the contract produces. See [Vectors and snapshots](#vectors-and-snapshots). |
| Tester files | `testing/transaction-builder/`, `tools/make_tx_builder.py` | The Transaction Builder files carry the deployment address and the calls TESTING.md describes. |
| Safe | `safe/` | Approvals through a 2-of-3 Safe 1.4.1 built from Safe's own contracts: calls, delegatecalls, batches, repeats, low `safeTxGas`, modules and Safes that own Safes. [test/safe/README.md](../test/safe/README.md) describes them. |
| Deployment | `Deploy.t.sol` | The CREATE2 deployment script: the predicted address, the reviewed build and the checks the script makes before it deploys. |
| Symbolic | `symbolic/ApprovalsSymbolic.t.sol`, `halmos.toml` | Halmos proofs for any value, block environment and prior storage, within bounds on the calldata and the caller's code. See [Symbolic proofs](#symbolic-proofs). |
| Second fuzzer | `medusa/ApprovalsMedusa.sol`, `medusa/ApprovalsMedusa.t.sol`, `medusa.json` | A harness with its own model of which calls succeed and what `approved` returns, run by Medusa and by Forge. See [Second fuzzer](#second-fuzzer). |
| Coverage | `tools/check_coverage.py` | Every line, statement, branch and function of `src/` runs. See [Coverage](#coverage). |
| Static analysis | `tools/check_slither.py`, `slither.config.json`, [security/slither-triage.md](security/slither-triage.md) | Every Slither finding on `src/` has a triage row. |
| Gas | `.gas-snapshot` | The gas of every unit test, and the cost of each approval. See [gas.md](gas.md). |
| Mutation | `tools/check_mutants.py`, [security/mutation-triage.md](security/mutation-triage.md) | Planted bugs fail the suite. See [Mutation campaign](#mutation-campaign). |
| Bytecode proof | `tools/prove_runtime.py`, `fixtures/approvals-runtime.hex` | Every path of the runtime. A path that refuses has one of the design's eight reasons and returns that reason's data. A path that records makes one write, the design's word at the design's slot, and one event, the design's. `approved` answers from the slot of the call made with code. See [Bytecode proof](#bytecode-proof). |
| Lock files | `tools/check_locks.py` | Each hash-locked `requirements-*.txt` is the compile of its `.in`. |
| Tools | `tools/test_tools.py` | The coverage, Slither, mutation, address, lock-file, proof and live-network tools pass on good input and report the faults they look for. |

## The caller's code

During each call the contract reads two facts about the caller's code: its length, and its first
three bytes. It writes them into the event's data and, for a caller with code, into the stored
word above the block number. It keeps calls made with code in the mapping at slot 0 and calls
made without code in the mapping at slot 1, and `approved` reads slot 0 only.
`test/utils/Base.sol` writes each of these out for the tests, in `factsOfCode`, `rootOf`,
`slotOf` and `wordOf`.

The table pairs each fault with tests whose assertions it breaks. The pairs come from reading
the assertions; none of these faults was planted and run.

| A contract that | Breaks an assertion of |
| --- | --- |
| Records a call in the wrong mapping | `test_keyWalletIsRecordedWithoutCode`, `test_contractUnderConstructionIsRecordedWithoutCode`, `test_exactlyOneStorageWrite_withoutCode`, `testFuzz_recordMatchesDesign`, `testFuzz_keyWalletIsRecordedWithoutCode` |
| Stores or logs facts other than the code's length and first three bytes | `test_codeFacts_lengthAndFirstThreeBytes`, `testFuzz_codeFactsAreLengthAndFirstThreeBytes`, `test_eventShape_fourTopicsAndTheCodeFacts` |
| Lets a call made without code block the call made with code, or the reverse | `test_constructorThenTheDeployedContract`, `test_keyWalletThenDelegatedAccount`, `test_delegatedAccountThenKeyWallet`, `testFuzz_oncePerState` |
| Takes the facts from an account other than the immediate caller | `test_codeFactsAreTheImmediateCallers` |
| Shows a call made without code in `approved` | `test_keyWalletIsRecordedWithoutCode`, `testFuzz_keyWalletIsRecordedWithoutCode`, `invariant_onlyTheNamedAccountRecordsInItsState` |

The unit tests take each kind of caller in turn. A key wallet and a contract inside its
constructor have no code, and each is recorded with zero facts in the mapping of calls made
without code. An EIP-7702 account, made once by `vm.etch` and once by a signed authorization, is
recorded with the facts of 23 bytes that begin 0xef0100. `test_codeFacts_lengthAndFirstThreeBytes`
gives callers code of 1, 2, 3 and 5 bytes and a 23-byte delegation, and checks the event's data
and the stored word of each. In `test_codeFactsAreTheImmediateCallers` a key wallet drives a
wallet contract: the facts are the wallet contract's, and nothing is recorded for the key wallet.
`test_eventShape_fourTopicsAndTheCodeFacts` expects four topics and 32 bytes of data.
`test_opcodeAllowlistWithExactCounts` lists the runtime's 56 opcodes with the count of each: one
`EXTCODESIZE`, one `EXTCODECOPY`, one `SSTORE`, two `SLOAD`s and one `LOG4`.

The fuzz tests draw the caller's code. `testFuzz_codeFactsAreLengthAndFirstThreeBytes` takes any
code of 1 to 24,576 bytes that does not begin 0xef. `testFuzz_oncePerState` has one account make
the same approval eight times while its code comes and goes. Each mapping takes the first call
made in its state, every later call in that state reverts with `AlreadyApproved`, and no word
changes. `testFuzz_keyWalletIsRecordedWithoutCode` takes any address without code. Each of the
three environment fuzz tests leaves about a third of its callers without code, gives a third
three bytes of plain code and makes a third EIP-7702 accounts.

The invariant handler keeps its own account of both mappings. Its nine actions include approvals
from a key wallet, from an EIP-7702 account and from an account that sets and clears a
delegation between its calls. The five invariants are `invariant_recordsNeverChange`,
`invariant_onlyTheNamedAccountRecordsInItsState`, `invariant_holdsNoEther`,
`invariant_oneEventPerRecord` and `invariant_nothingOutsideTheMappings`. The second reads both
mappings at every key an action named, and each must hold the word the handler saw written
there. A word under slot 0 has non-zero facts above its block number, a word under slot 1 is a
block number alone, and `approved` gives the low 64 bits of the word under slot 0.

## Vectors and snapshots

[`test/fixtures/approvals-vectors.json`](../test/fixtures/approvals-vectors.json) holds 12 cases,
nine from callers with code and three from callers without. Beside its inputs, calldata and
topics, each case gives the caller's code as `callerCode`, its `callerCodeFacts`, the event's
`data`, the `mappingRoot`, the `slot` and the `word`. It also gives `emptySlot`, the same key
under the other mapping, which the call leaves at zero. The file holds 9 signer lists as well,
8 `codeFactsExamples`, one for each shape of caller's code, and 16 `handlerMustSkip` logs. The
contract never emits those 16, and the 6529 chain's handler must skip them; one is the first
version's event, which has no data. `VectorsTest` deploys the contract through the CREATE2
deployer with the one salt, makes each case and compares every value with the file.

[`test/snapshots/Approvals.storage.json`](../test/snapshots/Approvals.storage.json) records the
two mappings, `withCode` at slot 0 and `withoutCode` at slot 1, each a
`mapping(address => mapping(bytes32 => mapping(bytes32 => uint256)))`. `Approvals.code.json`
records a runtime of 1,051 bytes, with the contract's own address at byte 489, and init code of
1,094 bytes.

## Symbolic proofs

[`test/symbolic/ApprovalsSymbolic.t.sol`](../test/symbolic/ApprovalsSymbolic.t.sol) holds 10
proofs. [Halmos](https://github.com/a16z/halmos) checks each one for every value of its
arguments, with calldata of the lengths listed below and no others. Forge skips them. Run them
with Halmos 0.3.3:

```bash
python -m pip install -r requirements-symbolic.txt
FOUNDRY_PROFILE=halmos halmos --contract ApprovalsSymbolicTest
```

On 30 November 2026 all 10 passed in 78 seconds on the same machine.

| Proof | What it proves |
| --- | --- |
| `check_onlyTheCallersWordsChange` | A call from any address other than a wallet leaves every word of that wallet, under both mappings, as it was. It cannot set a zero word. |
| `check_approveWithTrailingBytes` | A whole approve call followed by trailing bytes sets at most the caller's own word for its state, as the call without them would, and leaves every other wallet's words as they were. |
| `check_aSetWordNeverChanges` | Once a word is set, under either mapping, no call from anyone, the wallet itself included, changes or clears it. |
| `check_aRepeatRevertsAndKeepsTheWord` | A wallet whose word for its state is set repeats the approval with the same arguments: the call reverts and both of its words stay. |
| `check_noCallMovesEther` | The contract's balance after any call equals its balance before, and a call that succeeds carried no value. |
| `check_noCallLeavesABalance` | From a balance of zero, every call leaves zero. |
| `check_delegatecallIntoApproveReverts` | A delegatecall into an approve function reverts, with `DelegateCallRefused` when it carries no value and whole arguments. The only delegatecall that succeeds is a read of `approved`. |
| `check_delegatecallChangesNoStorage` | No delegatecall changes the storage of the delegating account or of the contract. |
| `check_approveSetsTheDesignsWord` | An approve call from any caller succeeds exactly when it carries no value, every argument is non-zero and the caller's word for its state is zero. It then sets that word, at the design's slot, to the design's value. |
| `check_approveWritesNothingElse` | A successful approve writes no other storage. |

A caller's state is whether it has code during the call. Its word for that state is the one under
the mapping at slot 0 when it has code, and under the mapping at slot 1 when it has none. The
design's value is the block number, with the caller's code facts in the bits above it for a
caller with code. `check_approveSetsTheDesignsWord` and `check_approveWithTrailingBytes` also
check that the caller's word under the other mapping stays as it was.

Each proof takes its inputs as follows:

- Calldata, `data`, is any bytes of 0, 2, 4, 35, 36, 67, 68, 99, 100, 131, 132, 163, 164, 196
  and 260 bytes: empty, part of a selector, a selector alone, one to four argument words, each
  also one byte short, and longer calls past the 100 bytes of the longest call the contract
  takes. The first four bytes are symbolic too, so a proof reaches every function the contract
  has, and any function a change adds.
- `trailing` is any bytes of 0, 1, 32, 64, 96, 128, 160 and 192 bytes after a whole approve call.
  Only `check_approveWithTrailingBytes` takes it. A two-argument call with its trailing bytes
  reaches 260 bytes, and the three-argument `approveTransaction` reaches 292.
- The caller is any address. The contract reads the caller's code, so Halmos splits the caller
  into each account that has code in the proof and every address without code. A key wallet and
  a contract still being built are addresses without code. Five accounts have code: the
  contract, the test, the wallet from `Base`, `CODED` and `SHORT`. `CODED` holds 23 bytes: any
  three bytes, then 20 zero bytes. It has the length and the head of an EIP-7702 account's code
  when the three bytes are 0xef0100, and stands for an ordinary contract otherwise. `SHORT`
  holds one byte, any byte, so its code is shorter than the three bytes the contract reads.
  `check_approveSetsTheDesignsWord` asserts that an approval from each of them succeeds, so a
  change that refused callers without code, ordinary contracts or EIP-7702 accounts fails it.
- The value is any amount of wei.
- The block number, the chain id, the timestamp, `tx.origin`, the coinbase, the prevrandao value
  and the base fee are each any value. Halmos gives the gas price, the gas left and block hashes
  symbolic values on its own.
- The contract's storage is arbitrary (`vm.setArbitraryStorage`): every word of both mappings
  holds any 256-bit value, and the proofs assume no bound on a stored word. A proof therefore
  holds after any history of calls.

A delegatecall into an approve function is refused, but a delegatecall to the `approved` getter
succeeds and reads the delegating account's own storage. It writes nothing, which
`check_delegatecallChangesNoStorage` proves.

The nightly workflow runs the same proofs over every calldata length from 0 to 260 bytes, and
every trailing length from 0 to 192:

```bash
FOUNDRY_PROFILE=halmos halmos --contract ApprovalsSymbolicTest \
  --array-lengths "data={$(seq -s, 0 260)},trailing={$(seq -s, 0 192)}"
```

On 30 November 2026 that run passed all 10 proofs in 24 minutes on the same machine.

The proofs have these bounds:

- Calldata has the lengths above and no others. Arbitrary calldata, `data`, reaches 260 bytes. A
  whole approve call with trailing bytes reaches 260 bytes for the two-argument functions and
  292 bytes for `approveTransaction`. On a pull request the lengths are those in `halmos.toml`;
  each night, every length from 0 to 260 bytes and every trailing length from 0 to 192. A change
  that acts only on a length the list leaves out passes the pull-request proofs, and the nightly
  run finds it. A change that acts only on longer calldata passes both. Any fallback or receive
  function, whatever triggers it, fails `test_exactlyFourFunctions` on every pull request.
- A caller with code is one of the five accounts above. Its code is the contract's, the test's
  or the wallet's own, or 23 bytes that end in 20 zero bytes, or one byte. A change that acts
  only on another code length, or on a byte of the code past the third, passes the proofs.
  `testFuzz_codeFactsAreLengthAndFirstThreeBytes` draws code of 1 to 24,576 bytes, and the
  bytecode proof takes the code's length and its first bytes as symbols.
- The block gas limit stays at Halmos's fixed value, and Halmos 0.3.3 cannot run the blob
  opcodes: a change that read them would stop the proofs with an error.
- `check_approveSetsTheDesignsWord` and `check_approveWithTrailingBytes` take block numbers from 1
  to 2^64 - 1. At block 0, or a block number whose low 64 bits are zero, the word of a caller
  without code would stay zero after an approval. A repeat of that approval would then succeed
  and emit a second event, because the repeat check reads a zero word
  (`test_blockZero_aRecordCanBeAnEmptyWord`). The word of a caller with code would hold its
  facts alone. Ethereum has no transaction in block 0, and its block numbers are far below
  2^64.
- Halmos keeps a mapping entry under its base slot and its keys, and assumes keccak256 has no
  collisions. A base slot must be a constant, so `check_approveWritesNothingElse` and
  `check_delegatecallChangesNoStorage` read base slots 0 to 15 one by one, each as a plain slot,
  an array element and a mapping entry of depth one, two and three at any keys. A write to slot
  16 or above, at a constant slot, is outside them; `test_exactlyOneStorageWrite`,
  `test_codeHasNoCallsCreatesOrSelfdestruct` and the environment fuzz tests catch such a write.

### Planted bugs

The proofs and the Forge suite of the contract's first version were run against planted bugs,
one at a time, in a copy of the repository outside it. That version kept one mapping, at slot 0,
and did not read the caller's code, and the tables below give those runs.
In each copy the snapshots in `test/snapshots/` were written again to
match, as they would be for a deliberate change, so the snapshot tests do not count. Neither do
the tests that any edit of `src/` fails: the two documented-address tests in `DeployTest` and the
two exact whole-transaction gas tests in the Safe suites.

The first five are the backdoors that
[review 2](security/reviews.md#review-2-what-became-of-each-finding) planted. Each records an approval in another
account's name, under a condition the earlier proofs held fixed:

| Planted bug | Proofs that fail | Forge tests that fail |
| --- | --- | --- |
| Calldata of exactly 164 bytes records under an address taken from bytes 132 to 151 | `check_onlyTheCallersWordsChange`, `check_approveWithTrailingBytes` | Both environment fuzz tests |
| On chain id 1, an id whose low 16 bits are 0x6529 records under an address taken from the id | `check_onlyTheCallersWordsChange`, `check_approveWithTrailingBytes`, `check_approveSetsTheDesignsWord`, `check_approveWritesNothingElse`, `check_aRepeatRevertsAndKeepsTheWord` | None |
| When `tx.origin` is 0x...dEaD, records under an address taken from the id | The same five | Both environment fuzz tests |
| From 1 January 2028, records under an address taken from the id | The same five | Both environment fuzz tests |
| A `fallback()` that, for 200 bytes starting 0x12345678, records a proposal approval under an address taken from the calldata, through the same `SSTORE` | None on pull requests; `check_onlyTheCallersWordsChange` and both delegatecall proofs in the nightly run | `test_exactlyFourFunctions`, and `test_DeployedCodeMatchesTheSnapshot`, whose immutable offset moved |
| Calldata of 356 bytes: the word and the event under the address in the last 20 bytes | None | `testFuzz_longApproveCallsWriteOnlyTheCallersWord`, and the opcode allowlist |
| A set block gas limit: the same | None | The opcode allowlist only |
| The event only, for a 132-byte call whose trailing word's hash starts with four chosen bytes, names the address in that word; the word stays the caller's | None: Halmos cannot read logs | The opcode allowlist only |
| The event only, for calldata of 356 bytes, names the address in the last 20 bytes | None | `testFuzz_longApproveCallsWriteOnlyTheCallersWord`, and the opcode allowlist |

The last four are from [review 4](security/reviews.md#review-4-what-became-of-each-finding).
Each was also run with the opcode allowlist's table rewritten to
match, as a deliberate author would: the second and third then pass every automated check.

The other planted bugs:

| Planted bug | Proofs that fail |
| --- | --- |
| A function that zeroes any wallet's word | `check_onlyTheCallersWordsChange`, `check_aSetWordNeverChanges`, both delegatecall proofs |
| A function that sets any wallet's word to the block number | `check_onlyTheCallersWordsChange`, `check_aSetWordNeverChanges`, both delegatecall proofs |
| A function that deletes one of the caller's own words | `check_aSetWordNeverChanges`, both delegatecall proofs |
| The same zeroing function, open to one hard-coded address only | `check_onlyTheCallersWordsChange`, `check_aSetWordNeverChanges`, `check_delegatecallIntoApproveReverts` |
| `approveProposal` made payable | `check_noCallMovesEther`, `check_noCallLeavesABalance`, `check_approveSetsTheDesignsWord` |
| A `receive` function | `check_noCallMovesEther`, `check_noCallLeavesABalance`, `check_delegatecallIntoApproveReverts` |
| No delegatecall check | Both delegatecall proofs |
| A function that clears a slot named in its calldata, but only under delegatecall | Both delegatecall proofs stop with an error: Halmos cannot store at a slot that is not a constant. The run fails, as it does on a counterexample. |
| No repeat check | `check_aSetWordNeverChanges`, `check_aRepeatRevertsAndKeepsTheWord`, `check_approveSetsTheDesignsWord`, `check_approveWithTrailingBytes` |
| A repeat allowed one block after the first approval | The same four |
| The word recorded under `tx.origin` | `check_onlyTheCallersWordsChange`, `check_aRepeatRevertsAndKeepsTheWord`, `check_approveWithTrailingBytes`, both approve proofs |
| The timestamp stored for the block number | `check_approveSetsTheDesignsWord`, `check_approveWithTrailingBytes` |
| A proposal recorded as kind 2 | `check_aRepeatRevertsAndKeepsTheWord`, `check_approveWithTrailingBytes`, both approve proofs |
| A refusal of callers without code | `check_approveSetsTheDesignsWord`, `check_approveWithTrailingBytes` |
| A refusal of EIP-7702 accounts | `check_approveSetsTheDesignsWord`, `check_approveWithTrailingBytes` |
| `signersHash` allowed to be zero | `check_approveSetsTheDesignsWord`, `check_approveWithTrailingBytes` |
| A second write of the block number to slot 7 | `check_approveWritesNothingElse` |
| A second write under the bare id | `check_aSetWordNeverChanges`, `check_approveWritesNothingElse` |
| A second write to a new mapping at slot 1 | `check_approveWritesNothingElse` |
| A second write to slot 20 | None: slot 20 is outside the 16 base slots searched. `test_exactlyOneStorageWrite`, `test_codeHasNoCallsCreatesOrSelfdestruct` and both environment fuzz tests fail. |

Under Forge, the first three of these failed only `test_codeHasNoCallsCreatesOrSelfdestruct`,
which counts the `SSTORE` opcodes in the deployed code. A backdoor that reached the one existing
`SSTORE` would pass it, as the planted `fallback()` in the first table did.

Each proof was also checked to reach the paths it is about. In the same copy, an extra assertion
that a path never happens was added to each proof in turn, and each such assertion failed, with a
counterexample:

- an approve succeeds from the test wallet, from the account with chosen code when that code is
  an EIP-7702 delegation, and from an address without code;
- an approve with 96 trailing bytes succeeds;
- calls succeed in the proofs over any calldata, and a delegatecall to `approved` succeeds;
- the chain id and `tx.origin` take values other than Halmos's defaults;
- a word that a proof reads is non-zero before the call, in both the contract's and the
  delegating account's storage;
- a set word is reached in `check_aRepeatRevertsAndKeepsTheWord`;
- base slot 15 is reached in both proofs that search base slots.

## Bytecode proof

[`tools/prove_runtime.py`](../tools/prove_runtime.py) runs the runtime bytecode symbolically, over
every path, and covers what Halmos cannot read: the event, and the reason and data of every
refusal. Calldata, the caller, the caller's code, the call value, the block number and storage are
symbols. Each `JUMPI` whose condition its path has not decided forks into both branches, so the
explored paths include every feasible one. A path must end in one of three ways.

**It refuses.** The path ends in `REVERT`. It must have decided one of the design's eight reasons
to refuse, return that reason's data and have written nothing:

| The design's reason | Revert data |
| --- | --- |
| The call carries value | None |
| The calldata is shorter than four bytes | None |
| The selector is not one of the four | None |
| An argument is missing | None |
| The wallet word of `approved` is not an address | None |
| `ADDRESS` is not the contract's address, which is a delegatecall | The selector of `DelegateCallRefused()` |
| An argument is zero | The selector of `ZeroArgument()` |
| The word at the design's slot is not zero | The selector of `AlreadyApproved()` |

The first five are Solidity's own. The last three are the contract's, in the order of its source.
One of the three counts only on a path that decided every earlier test in the call's favor, so a
call the design refuses for two reasons gets the data of the first. The slot of the last reason is
under root 0 when the caller's code facts are not zero and under root 1 when they are. The tool
hashes each error's signature itself. A path that reverts for any other reason, or with other
data, fails the proof, and the failure names the function and the pc. A path that ends in
`INVALID` fails it too, since `INVALID` takes all the gas of the call.

**It records.** The path runs an approve function and ends in `STOP` or `RETURN`. The tool proves:

- the call value was zero, every argument word was present and nonzero, `ADDRESS` was the
  contract's own address and the word at the design's slot was zero;
- the path decided whether the caller's code facts are zero. The facts are the low 32 bits of
  the caller's `EXTCODESIZE` shifted left 24 bits, with the first three bytes of the caller's
  code below them;
- one `SSTORE` writes the low 64 bits of the block number, with the facts in the 56 bits above
  them. It writes at the design's slot for (caller, networkId, changeId), under root 0 when the
  facts are not zero and root 1 when they are;
- one `LOG4`, whose data is the facts as one word, has the topics `Approved`'s signature hash,
  `CALLER`, the networkId argument and the design's changeId, `keccak256(kind || id)`;
- no data is returned.

**It answers.** The path runs `approved` and ends in `RETURN`. The tool proves that the call value
was zero, that all three argument words were present and that the wallet word had no bits above
its low 160. The path writes nothing and returns the low 64 bits of the word at the design's slot
under root 0. After the wallet check the code can use the argument raw or cleaned, and the two are
the same value on that path. So the tool writes the returned term and the design's term in one
form before it compares them.

No other path may succeed: not a path through a fifth selector, and not a path through an approve
function that does not record. The tool also fails unless each approve function has both of its
recording paths, one for a caller with code and one for a caller without. A reason to refuse holds
for every call on the path that decided it. So a call the design takes cannot end on a refusing
path, and the path it does end on records or answers as the design says.

The runtime has 31 paths. 7 succeed: two for each approve function and one for `approved`. 24
refuse: one for value, one for short calldata, one for an unknown selector, four for a missing
argument, one for a wallet word that is not an address, three for a delegatecall, seven for a zero
argument and six for a repeat.

The tool does not price gas. It holds the work of each path to the reviewed runtime's instead. A
path that records or answers must run exactly as many instructions as the reviewed runtime's path.
A path that refuses runs at most as many as the longest refusal of its function:

| Path | Instructions |
| --- | --- |
| `approveTransaction` records, for a caller with code and for one without | 338 and 337, exactly |
| `approveValidatorKeys` records, for the same two | 293 and 292, exactly |
| `approveProposal` records, for the same two | 298 and 297, exactly |
| `approved` answers | 142, exactly |
| `approveTransaction` refuses | At most 292, its refusal of a repeat by a caller with code |
| `approveValidatorKeys` refuses | At most 248, the same refusal |
| `approveProposal` refuses | At most 253, the same refusal |
| `approved` refuses | At most 65, its refusal of a wallet word that is not an address |
| A call that reaches no function is refused | At most 43, the refusal of an unknown selector |

The counts are the reviewed runtime's own. A build that runs other counts fails the proof until
its counts are read and written into the tool's table, and a build from another compiler version
is such a build. The failure names each path and both counts. These bounds hold on any code, and
they stop the tool early on code that asks for more:

| Bound | Allowed | The deployed runtime |
| --- | --- | --- |
| Instructions on one path | 400 | 338, where `approveTransaction` records for a caller with code |
| Memory, in bytes from offset 0 | 512 | 321 |
| `SLOAD`s on one path | 1 | 1 |
| Parts of one symbolic term | 256 | 26 |
| Instructions over all paths | 20,000 | 1,590 |
| Paths left open while another runs | 16 | 7 |

A path past a bound fails the proof. The tool checks the memory bound before it builds anything of
the size asked for, and the size of a term as the term grows. So a runtime that asks for a huge
memory read, or doubles a term again and again, fails at once and does not exhaust the machine. A
read or write of no bytes touches no memory at any offset, as in the EVM. The concrete calls have
the same bounds on instructions and memory. The tool also refuses:

- a storage read after the path's write;
- an opcode outside the reviewed allowlist;
- a read of any account's code but the caller's, or of more than that code's first 32 bytes;
- a jump whose target is not a constant on its path, or is not a `JUMPDEST`;
- memory at a symbolic offset or length, and calldata at a symbolic offset;
- an instruction that needs more of the stack than the path holds, and code that runs off its
  end;
- a fifth visit to one instruction on a path, which is how it stops at a loop.

A change that needs one fails the proof instead of passing unseen. The terms are compared by
structure, so two terms that match are equal on that path. Calldata past the arguments and every
environment value but the block number are free, so the proof covers calldata of any length and
any block.

A symbolic path can be one that no call takes: the tool forks on each undecided condition and
does not check that all the conditions of a path can hold together. Such a path is held to the
same proof. A refusal that no call reaches fails it unless it has one of the design's reasons. A
function whose only successful path no call can take would pass it. So the tool also runs the
runtime on concrete calls, the witnesses, and such a function fails one.

Each approve function is called by six kinds of caller. They have no code, a contract's code,
an EIP-7702 delegation, one byte of code, 171 bytes of code and 24,576 bytes of code. 171 bytes
is the length of a Safe v1.4.1 proxy, and 24,576 is the most code an account can hold. The last
shows a fault in the code's length that code of 255 bytes or fewer cannot show. Each of those
calls is made in block 21,000,000 and in block 2^64 - 1. It must store exactly the design's word
at the design's slot, log exactly the design's event and return nothing. `approved` must return
the block number of a call made with code and zero for one made without. It is asked from
another account than the one that approved, as a reader asks.

For each of the eight reasons, calls that the design refuses for it must fail with that reason's
data. They are a repeat, a zero in each argument, a call with value to each of the four
functions, and a call at another address. They are also a call without its last byte, a wallet
word with a bit above its low 160, three bytes of calldata and a fifth selector.

Three things stay outside the proof:

- what a call costs in gas, past what the counts hold;
- the EVM's own rules, by which a call sent with too little gas fails on any contract, and so
  does an approve call made inside a `STATICCALL`;
- the tool's model of the opcodes it allows, which is this repository's own.

Two kinds of added cost pass the proof. The first is work in a refusing path, up to its
function's count. The refusal of calldata shorter than four bytes runs 19 instructions, and its
count is 43. A runtime in which that refusal first hashes 512 bytes six times passes, and so does
one in which it first reads a storage slot. The second is a dearer instruction in place of a
cheaper one, on any path. The counts hold how many instructions a path runs, and not what each
costs. After the one `SSTORE` and the one `LOG4` of a path that records, the dearest instructions
the tool allows are two. A path's one `SLOAD` costs 2,100 gas at today's prices for a slot the
transaction has not read. A `KECCAK256` of 512 bytes costs 126 gas, and at most 48 more for
memory the call has not yet paid for. The dearest way to fill a count is `CALLER EXTCODESIZE`:
two instructions, and 102 gas.

[Review 7's third look](security/reviews.md#review-7-the-third-look) gave both kinds their
size. The compiler's code is not the shortest. Written by hand, the four functions need 144,
140, 145 and 79 instructions, where the counts are 337, 292, 297 and 142. A runtime with the
functions written so, and the instructions between spent on `CALLER EXTCODESIZE`, passes the
proof with every count exact. That is 152 to 193 instructions in an approve function and 63 in
`approved`. It costs about 7,200 to 9,200 gas more on a first approval, a quarter to a third of
the call, and about 3,000 more on `approved`, which doubles its execution. A refusal can cost
more still. `approveTransaction`'s refusal of a missing argument runs 46 instructions, and its
count is 292. Padded to that count it costs about 15,000 gas more. The review took the gas
figures from the fee schedule and did not measure them on an EVM. None of this is a cost of the
deployed code, whose cost is what the [gas snapshot](#gas-snapshot) says. It is what a later
build can add and still pass the proof, and the gas snapshot shows such a build.

CI proves the build, with the CREATE2 address written at its immutable, in the Format, build,
test and snapshots job. The unit tests prove `test/fixtures/approvals-runtime.hex`, the deployed
runtime, whose hash they check against the deployment record. They plant one bug at a time in it,
or in a hand-assembled program, and each fails the proof with its own message:

| Bug planted in the bytecode | Failure |
| --- | --- |
| The `CALLER` that feeds the event replaced by `ADDRESS` | Topic 1 is `ADDRESS`, not `CALLER` |
| The `CALLER` that keys the slot replaced by `ADDRESS` | The write is not at the design's slot |
| Root 1, of the mapping for a caller without code, made root 0 | The write is not at the design's slot |
| The length shifted by 16 bits, two head bytes kept, or two bytes of code copied (one at a time) | A failure that names the caller's code facts |
| The mask on the event's data loses its top byte | The event's data is not the caller's code facts |
| The code read is `ADDRESS`'s and not the caller's | Cannot prove: an `EXTCODECOPY`, or an `EXTCODESIZE`, of an account other than the caller |
| 33 bytes of code copied | Cannot prove: an `EXTCODECOPY` of more than the code's first 32 bytes |
| One byte of the event's signature hash changed | Topic 0 is not `Approved`'s signature hash |
| `NUMBER` replaced by `CALLVALUE` | The word is not the block number with the caller's code facts above it |
| Another address as the contract's own | A write without `ADDRESS` equal to that address |
| `NUMBER` replaced by `ORIGIN` | An opcode outside the reviewed allowlist |
| The `PUSH2` of a jump's target replaced by `CALLER`, which sends the jump to pc 0 | Cannot prove: a jump to what is no `JUMPDEST` |
| A storage read after the write (a hand-assembled program) | Cannot prove: an `SLOAD` after an `SSTORE` |
| `STOP` alone, with an empty metadata length | No path through an approve function records an approval |
| The five refusals' `REVERT`s made `STOP` | A path succeeds without recording an approval |
| The getter's `AND` made `OR` | `approved` does not return the low 64 bits of the design's slot |
| `approveTransaction` from one chosen caller ends in `STOP` (an appended block) | A path succeeds without recording an approval |
| `approveTransaction` in odd blocks ends in `STOP` (an appended block) | A path succeeds without recording an approval |
| `approveTransaction` behind a test that no call passes (an appended block) | The test's `REVERT` has no reason the design gives. A witness: `approveTransaction` from a caller with no code is refused |
| `approved` behind the same test (an appended block) | The test's `REVERT` has no reason the design gives. A witness: `approved()` does not answer |
| `approveTransaction`, or `approved`, behind a test that every call passes (an appended block) | The test's `REVERT`, which no call reaches, has no reason the design gives |
| `approveTransaction`, or `approved`, behind a test its path has already decided (an appended block of five instructions) | Each path through the function that records or answers runs five instructions more than the reviewed runtime's, and its longest refusal runs past the function's count |
| The value check moved from the top to the three approve functions (appended blocks) | A path through `approved` succeeds without the call value being zero. A witness: `approved()` with value is not refused |
| The approve functions' refusals of short calldata removed | A path succeeds without all of its argument words being present |
| `approved`'s refusals of short calldata and of a wallet word that is not an address removed | A path succeeds without the wallet word being an address |
| The top's test of the value, `approveTransaction`'s count of its argument words, or `approved`'s test of its wallet word written over, so that no path makes it (one at a time) | A path succeeds without the call value being zero, without all 3 of its argument words being present, or without the wallet word being an address |
| Each approve function returns a word (an appended block) | An approve function returns 32 bytes, not none |
| One chosen caller's calls first write memory at offset 2^32 - 1 (an appended block) | Cannot prove: memory past its first 512 bytes |
| Every call first reads 500 storage slots (an appended block) | Cannot prove: a second `SLOAD` on one path |
| The approve functions first test one storage slot, a kill switch (appended blocks) | Cannot prove: a second `SLOAD` on one path |
| One chosen caller refused (an appended block) | A path reverts for no reason the design gives |
| The approve functions refuse from block 30,000,000 on, or outside block 21,000,000 (appended blocks, one at a time) | A path reverts for no reason the design gives. A witness: the call in block 2^64 - 1 is refused |
| The approve functions refuse a caller with 171 bytes of code (appended blocks) | A path reverts for no reason the design gives. A witness: the caller with 171 bytes of code is refused |
| The approve functions refuse one digest, or one network (appended blocks, one at a time) | A path reverts for no reason the design gives |
| One chosen caller refused before the value test (an appended block) | A path reverts for no reason the design gives: it has not decided that the call carries value |
| One chosen caller sent past the dispatcher's last three comparisons, or past any one of the four (appended blocks, one at a time) | A path reverts for no reason the design gives: it has not decided all four comparisons |
| The value test moved from the top to each function, and in `approveTransaction` to after its zero test (appended blocks) | A path reverts for no reason the design gives: an error of the contract's, before the value was decided zero |
| `approveProposal` compares `ADDRESS` before its arguments are counted (an appended block) | A path reverts for no reason the design gives |
| `approveTransaction` refuses a zero networkId before it compares `ADDRESS` (an appended block) | A path reverts for no reason the design gives |
| `approveTransaction` refuses one chosen caller with `DelegateCallRefused()`, or one txId with `ZeroArgument()` (appended blocks, one at a time) | A path reverts for no reason the design gives |
| `approveProposal` refuses a repeat before it tests its arguments for zero (an appended block) | A path reverts for no reason the design gives |
| A caller with code refused one argument with `AlreadyApproved()` before the slot is read (an appended block) | A path reverts for no reason the design gives |
| The test of the caller's code facts removed | A path writes without deciding whether the caller's code facts are zero, and its refusal of a repeat has no reason the design gives |
| One byte of an error's selector changed | A path reverts with other data than the design returns for its reason |
| The refusal of short calldata returns a word (an appended block) | A path reverts with data where the design returns none |
| The refusal of short calldata returns the caller's address (an appended block) | A path reverts with data that the call's inputs decide, where the design returns none |
| The `REVERT` that refuses value made `INVALID` | A path ends in `INVALID`, which takes all the gas of the call |
| A refusal made to write storage first, or to log first (one at a time) | A path writes before it reverts |
| Each of the five refusals with an error stores first and then reverts with its error (appended blocks, one at a time) | A path writes before it reverts. The EVM undoes the write, so no concrete call shows it |
| Each of those five returns its error's selector and a word of zeros (one at a time) | A path reverts with other data than the design returns for its reason. Each concrete call the refusal takes says the same |
| Each approve function refuses a networkId with a bit above its low 160 (appended blocks) | A path reverts for no reason the design gives: that a word is no address is a reason for `approved` alone |
| Each approve function refuses calldata of fewer than two argument words by a test of its own (appended blocks) | For `approveTransaction`, whose count is three words, the test's `REVERT` has no reason the design gives |
| The test of one argument for zero removed, for each of the seven arguments (one at a time) | A path writes without that argument being nonzero, and its refusal of a repeat has no reason the design gives. A witness: the call with a zero there is not refused |
| The networkId tested for zero only where a repeat is refused (an appended block) | A path writes without calldata word 4 being nonzero. Every refusal of this runtime has its reason |
| The `SLOAD` of the repeat test made `ISZERO` | A path writes without the word at the design's slot being zero |
| Each approve function stores, or logs, once more before it stops (appended blocks, one at a time) | A path makes 2 `SSTORE`s, or emits 2 logs |
| Each approve function stores once more when its networkId is the contract's own address, or when the low 32 bits of its second argument are its selector (appended blocks, one at a time). The path has pinned the address and the selector, and the comparison is with a term it has not pinned | A path makes 2 `SSTORE`s. No concrete call of the witnesses reaches the write, and a call made for it stores twice |
| The refusal of a repeat made an event and a `STOP` (an appended block) | A path makes 0 `SSTORE`s |
| The length of the event's data made zero | The event's data is not one word |
| Topic 2 of the event, or topic 3, made zero (one at a time) | Topic 2 is not the networkId argument, or topic 3 is not the design's changeId |
| The `LOG4` made `STOP` | A path emits 0 logs, not one `LOG4` |
| The mask of the facts in the stored word made zero, or cut to 32 bits (one at a time) | The word is not the block number with the caller's code facts above it. Cut to 32 bits, one witness shows it: the caller with 24,576 bytes of code |
| The mask on the event's data cut to 24 bits, or to 32 (one at a time) | The event's data is not the caller's code facts. The same witness shows the second |
| The event logs two words of data (an appended block) | A path logs data of 64 bytes, not one word |
| The slot hashed from the block number in place of the caller. Or `OR` in place of the `AND` that masks the block number, or the event's data (one at a time). Python sorts each term above the design's | The slot, the stored word or the event's data is not the design's |
| A caller without code refused, or a caller with code (one at a time) | No path through an approve function records an approval from that kind of caller |
| `approved` made to store, or to log (one at a time) | A path through `approved` writes state |
| `approved` returns two words, 31 bytes, or none, or ends in `STOP` (one at a time) | `approved` does not return one word |
| `approved`'s `RETURN` made `REVERT` | No path through `approved` returns |
| `approved` refuses one chosen wallet after its address test (an appended block) | A path reverts for no reason the design gives |
| Every call without value first hashes 512 bytes 13 times, or reads the length of the caller's code 17 times (appended blocks, one at a time) | Each of the 7 paths that record or answer runs more instructions than the reviewed runtime's, and 10 refusals run past their counts |
| `approved` first hashes 512 bytes 63 times (an appended block) | `approved` answers in 397 instructions, where the reviewed runtime's path runs 142 |
| The value test written two instructions shorter | Each of the 7 paths that record or answer runs two instructions fewer than the reviewed runtime's |
| Every path one instruction longer, or one shorter (one at a time). Every concrete call is right | Each of the 7 paths that record or answer runs one instruction more, or fewer, than the reviewed runtime's |
| The refusal of short calldata first hashes 512 bytes seven times (an appended block). Six pass | A refusal runs 47 instructions, where the longest refusal there runs 43 |
| A fifth selector refused after four hashes of 512 bytes (an appended block). Three pass | The same: its refusal is held to the count of a call that reaches no function |
| The refusal of a call with value runs 34 `JUMPDEST`s first, or 390 (an appended block, one at a time). 33 pass. Every other path runs its reviewed count | That refusal runs 44 instructions, or 400, where the longest refusal there runs 43 |
| A `PUSH1 0x40` before an `MLOAD` made `PUSH1 0xc0`, or a `SHL` made `RETURN` (one at a time) | Cannot prove: memory past its first 512 bytes, at once |
| A term doubled twenty times (a hand-assembled program) | Cannot prove: a term of more than 256 parts |
| 401 instructions in a line (a hand-assembled program) | Cannot prove: a path of more than 400 instructions |
| Two storage reads (a hand-assembled program) | Cannot prove: a second `SLOAD` on one path |
| A jump back to its own `JUMPDEST`, or a loop of five turns (hand-assembled programs) | Cannot prove: a loop |
| Twelve tests in a row, which make 4,096 paths (a hand-assembled program) | Cannot prove: more than 20,000 instructions over all paths |
| Eleven tests in a row and `JUMPDEST`s between them, 20,001 instructions in all (a hand-assembled program). 20,000 pass | Cannot prove: more than 20,000 instructions over all paths |
| Seventeen tests in a row, each of which leaves a path open (a hand-assembled program). Sixteen pass | Cannot prove: more than 16 paths left open |
| Each of the seven opcodes that touch memory, at its byte 513 (hand-assembled programs). 512 bytes pass | Cannot prove: memory past its first 512 bytes. A concrete call fails the same way |
| `CALLVALUE` and 256 `ISZERO`s, a term of 257 parts (a hand-assembled program). 255 pass | Cannot prove: a term of more than 256 parts |
| A term of more than 256 parts made by each of the 14 opcodes that build a term (hand-assembled programs). One `ISZERO` fewer passes | Cannot prove: a term of more than 256 parts, at that opcode |
| A `JUMP`, or a `JUMPI` that is taken, to an instruction that is no `JUMPDEST` (hand-assembled programs) | Cannot prove: a jump to that instruction. A concrete call ends there and returns nothing |
| A stack too short for a `POP`, a `DUP` or a `SWAP` (hand-assembled programs) | Cannot prove: stack underflow |
| Code that runs off its end, or `ORIGIN` (hand-assembled programs) | Cannot prove: execution left the code region, or an opcode outside the reviewed allowlist |
| `CALLDATALOAD`, or `MLOAD`, at an offset the call gives (hand-assembled programs) | Cannot prove: a symbolic offset |
| The code of `ADDRESS`, or of the account `NUMBER` names, measured or copied (hand-assembled programs) | Cannot prove: an `EXTCODESIZE`, or an `EXTCODECOPY`, of an account other than the caller |
| The caller's code copied from offset 1, or 33 bytes of it (hand-assembled programs). Its first 32 bytes pass | Cannot prove: an `EXTCODECOPY` of more than the code's first 32 bytes |
| A `JUMP`, or a `JUMPI`, to pc 0 or to a word of the calldata (hand-assembled programs) | Cannot prove: a jump to that target |

The concrete calls have tests of their own. In each, `witnesses()` alone must report a planted
fault:

- a repeat that is taken, at once or only in a later block;
- value that is taken, and a call at another address that is taken;
- an approve call, or a call of `approved`, that is taken without its last byte;
- a wallet word that is not an address, three bytes of calldata, and a fifth selector, each taken;
- a zero in the last argument;
- a wrong word, a wrong event, a wrong answer, and an approve call that returns data;
- `approved` made to store, or to log;
- a second word stored, and a second event logged;
- a refusal that returns more than its error's selector;
- an event whose data lacks the length of the caller's code, or has 8 bits of it;
- `approved` made to answer for its own caller, and not for the wallet it is asked about;
- each of the six kinds of caller refused;
- `approved` made to refuse a wallet word, or a reader's address, of more than 64 bits. The
  witnesses call from addresses that are longer.

The concrete executor has a test of each thing it refuses to run, and a concrete call that cannot
be run fails the proof. It has tests of what the calls on the deployed code do not show.
Calldata past its end is zeros, and a call that names no block is in block 1. The caller's code
is copied from an offset other than zero, to a place in memory other than zero.
One test pins the calls themselves: the 129 calls the witnesses make on the deployed code, by
address, value, block, caller, the caller's code, calldata and storage.

The rules by which the tool rewrites a term have tests of their own, in `TermRulesTest`. A rule
that folds too much takes a test of the runtime out of the proof. Each rule of
`width()`, `and_()`, `or_()`, `binop()`, `keccak_term()` and `word_of()` has a table of cases at
its edges. Two tests go further than a table. The first applies each of the nine operations to
each two of 40 symbols and edge constants, and then builds 4,000 more terms from the ones before
them. For seven sets of values of the symbols, each term must mean what the EVM's operation
makes of its operands, and must have no more bits than `width()` says. The second makes 3,000
strings of memory bytes, and two strings that differ must get two hash terms. Both draw from a
fixed seed, so a run repeats.

`main()` has tests too, in `ProveRuntimeMainTest`, since CI takes the command's exit status for
the proof's verdict. The deployed code in a file returns 0, with every line of the summary on
standard output and nothing on standard error. A wrong runtime returns 1, with each failure on
standard error and no summary. Code read through an endpoint that is not the record's returns 1
though the proof holds on it. The build is read only when no file or endpoint is named, and a
file or an endpoint without an address exits with status 2. One test runs the tool as a command,
as CI does, and reads its exit status. Another reads a made-up build, which must come back with
its address written at each immutable. The reader of an endpoint has a test of what it sends: one
`eth_getCode` request, posted as JSON to an http or https URL, and nothing to any other URL.

The counts have one test that plants no runtime. It runs the count check on made-up results: the
deployed code's 31 paths, with one path in turn given other work. A path that records or answers
must be named when it runs one instruction more or one fewer. A refusal must be named when it
runs one more than its function's longest, and not when it runs exactly that. The check must
name that path and no other, so it leaves no path out.

The tests are tested in turn. `WeakenedProverTest` holds 225 weakenings of the tool, each a
change to one text of its source. 35 are the ones that
[review 7](security/reviews.md#review-7-what-became-of-each-finding) tried when it scored the
tests a second time. 28 are the ones it wrote by hand for its
[third look](security/reviews.md#review-7-the-third-look), which then passed every test. The
other 162 are further ones, three of them from the review's
[fourth look](security/reviews.md#review-7-the-fourth-look). One at a time, they weaken:

- each rule by which a refusal has a reason;
- each check of a path that refuses, records or answers, part by part;
- each count, and each bound in the table above;
- each check of a concrete call;
- the rules for terms, and how the code is read;
- what a path counts as decided, and what the tool refuses to run;
- what `main()` returns and prints.

Each must make the tests named for it fail, against a copy of the tool with that one change. A
text that no longer occurs exactly once in the tool fails the class, and so does a list that
lost an entry: the three lengths are pinned. So the list cannot fall behind the tool unseen. A
new check still needs its own entry, and nothing but review adds one. The list holds texts, and
the tests hold what the texts do. Seven of the eight weakenings of the third look's N-4 are in
the list twice: as the review wrote them, and as it wrote them again on a neighbouring line. The
same tests fail for both.

For 34 pairs of a weakening and a planted runtime the class shows one thing more: the rule is
the only check of a path that refuses the runtime. With that one rule weakened, the tool passes
every path of the runtime. 15 pairs are of rules by which a refusal has a reason, and 16 of the
parts of checks that the third look found unheld. Three are of the comparison that the fourth
look found unheld, behind each of three conditions. The whole proof of such a tool still refuses
32 of the 34 runtimes, by its counts or by its concrete calls.

No weakened copy runs in the test process. The class starts a process for them, and the
operating system refuses that process memory past 2 GiB: through a job object on Windows, and
through the limit on the address space elsewhere. A thread ends the process when one copy has
run for 60 seconds, and the class ends it after 170. Either way the processes it had started end
with it. On Windows its job object ends them, and elsewhere it leads a session whose process
group is ended whole. The thread ends the process all the same when the run that started it has
gone and nobody reads what it says. Another process then goes on with the next copy, and the
stopped one fails its entry. A test takes 3 GiB in such a process and is refused. It runs two
copies without end, with a process left running inside each of the two, and all are stopped. A
process without the limit does not ask for the memory, and one that came with a lower limit
keeps it. The copies are built in memory. One is written to a folder of its own, for the test
that runs the tool as a command. Each process has a temp folder of its own for such files. The
class removes it when the process has ended, so a copy that is stopped leaves no folder in the
system's temp folder, unless a file in it is still held.

The kept list is what a reader can run again. More was tried than it holds. Three programs make
every single change of a kind to the tool: a comparison turned into a neighbour, a number moved
by one, an operator swapped, a statement or a return removed, a text emptied. Of their 2,687
changes, 2,589 fail a test. The 98 that pass change nothing the tool does, and none of them
accepts any of the review's 43 wrong runtimes. The
[reviews page](security/reviews.md#review-7-the-third-look) has the count for each program. The
first program is the reviewer's, and none of the three is in the repository.

The review's fourth look made 2,594 more changes, of ten further kinds. Among them are a call
replaced by one of its arguments, a name replaced by a sibling, two neighbours swapped, and a
loop that skips a turn. 219 passed, and four of them let a wrong runtime through. Those four
fail a test now. The reviews page has
[what became of them](security/reviews.md#review-7-the-fourth-look).

```sh
python tools/prove_runtime.py
python tools/prove_runtime.py --code-file test/fixtures/approvals-runtime.hex \
  --address 0x9636A7BD8Fa653d9CB1A718B7CccEeb97215603e
python tools/prove_runtime.py --rpc https://ethereum-sepolia-rpc.publicnode.com \
  --address 0x9636A7BD8Fa653d9CB1A718B7CccEeb97215603e
```

The first proves the build in `out/`, the second the fixture, and the third the code a Sepolia
endpoint returns for the deployment, which it also compares with the deployment record's code
hash. On 10 December 2026 the second and the third each printed 31 paths, 24 of them reverting.
Each also prints the number of paths that refuse for each reason, that the paths run the reviewed
runtime's counts, the longest path and the memory the paths use.

## Second fuzzer

[`test/medusa/ApprovalsMedusa.sol`](../test/medusa/ApprovalsMedusa.sol) is a harness for
[Medusa](https://github.com/crytic/medusa). It keeps its own model of the contract, written from
the design: which calls succeed, and which block number `approved` gives for each key. That
number is the block of the call a wallet made while it had code. Before each call it predicts
the outcome. Four `property_` functions check that every prediction held, that `approved`
matches the model for every named key, that the contract holds no ether, and that a delegatecall
left nothing in the delegating wallet's storage.

Its actions are approvals from three contract wallets, approvals with a zero argument, approvals
sent by delegatecall, an approval and its repeat from a constructor, ether sent with an approve
call or with none, and calls to functions the contract does not have. `approveFromConstructor`
takes a fifth argument, `thenDeployed`. The constructor's call is made while the new contract
has no code, and is recorded as a call made without code. The model expects it to succeed, its
repeat to be refused, and `approved` to stay zero for that contract. With `thenDeployed` the
deployed contract makes the same call again, now with code: the model expects it to succeed,
`approved` to give its block, and its repeat to be refused. The harness has no cheatcodes and
so cannot read the mapping of calls made without code; it checks those calls by their outcomes.
The ether action is payable: it sends what its call brought and some of the harness's own
balance. Under Forge, `setUp` gives the harness 100 ether. Under Medusa the harness starts with
none, so the action sends only what Medusa attaches to its call, and does nothing when that is
zero. The harness acts through `Actor` contracts and uses no cheatcodes, so Medusa, Echidna and
Forge all run it. It shares no code with the Forge handler in `ApprovalsInvariant.t.sol`.

```bash
medusa fuzz --timeout 1800
```

`medusa.json` holds the settings. CI runs Medusa 1.5.1 for 5 minutes on every pull request, and
the nightly workflow for 30 minutes with its corpus kept between runs. Each job downloads Medusa
from the `crytic/medusa` releases and checks its Sigstore bundle with `sigstore` 4.6.0, installed with `--require-hashes`, before it
runs it. CI run 46390946400, of commit a56e2b7, passed its 5-minute Medusa campaign, and the nightly run
46349129372 its 30-minute one. The commits and CI runs named here and further down belong to the
development record, which is not published: see [the reviews page](security/reviews.md). Medusa
is not installed on the development machine.

Forge runs the same harness in every `forge test`, in `ApprovalsMedusa.t.sol`, at 64 runs of 64
calls. `test_HarnessActionsReachState` drives every action, the constructor's with and without
`thenDeployed`, and checks each outcome. These bugs, planted one at a time in the contract's
first version, each failed the harness under Forge: no delegatecall check, no repeat
check, a refusal of callers without code, the word recorded under `tx.origin`, a proposal recorded
as kind 2, `signersHash` allowed to be zero, `approveProposal` made payable and a `receive`
function. A refusal of EIP-7702 accounts passes the harness, which has no such account: without
cheatcodes no contract can make one, because no new contract's code may start with 0xef. The
Forge unit tests and `check_approveSetsTheDesignsWord` catch it.

## Coverage

```bash
python tools/check_coverage.py
```

The script runs this command and fails unless the Total row is 100% in all four columns:

```bash
FOUNDRY_PROFILE=lite forge coverage --report lcov --report summary --no-match-coverage "(test|script|lib)/" --no-match-contract "^(SnapshotsTest|DeployTest)$" --no-match-test "^(test_gas_|test_lowestSafeTxGas_|test_lowSafeTxGas_noRefund_warmTarget|test_emitter|test_opcodeAllowlistWithExactCounts)"
```

It prints each line, branch or function of `src/` that lcov reports as not taken. Coverage builds
without the optimizer, so the command leaves out the tests whose results depend on it:
`SnapshotsTest` and `DeployTest`, which compare the build with the reviewed code; the gas tests,
whose bounds are for optimized code; and the Safe tests that measure the lowest `safeTxGas` or
send the least gas that lets a Safe transaction return. On 30 November 2026 the run covered 22 of
22 lines, 30 of 30 statements, 5 of 5 branches and 6 of 6 functions of `src/Approvals.sol`. Forge
counts one branch for each `if`: the side that reverts.

## Static analysis

```bash
python -m pip install -r requirements-tools.txt
python tools/check_slither.py
```

The script runs `slither .` and fails when a finding on `src/`, of any impact, has no row in
[security/slither-triage.md](security/slither-triage.md), or when a row no longer matches a
finding. `slither.config.json` leaves out `lib/`, `test/` and `script/`, so Slither does not read
the deploy script; `forge lint` and `test/Deploy.t.sol` check it. Slither runs `forge clean`
before it builds, so run it before the other Forge steps or in its own checkout.

## Gas snapshot

CI runs `forge snapshot --check`, which fails when the gas of any unit test changes. It leaves out
the fuzz and invariant tests and `test_exactlyFourFunctions`, whose gas depends on the size of the
build artifact it reads. [gas.md](gas.md) gives the command, the cost of each approval and how to
write the snapshot again.

## Mutation campaign

Coverage shows which lines ran. A mutation campaign shows whether a wrong line fails a test: it
plants one bug at a time and runs the suite against each.

```bash
python -m pip install -r requirements-tools.txt
python tools/check_mutants.py --run
```

The tool runs slither-mutate 0.11.6 with `--comprehensive` over `Approvals`. Each of its 15
mutators runs in its own copy of the tree, against the suite with fuzz tests at 64 runs and the
invariants at 16 runs of 32 calls. It leaves out the tests that fail for a mutant for the wrong
reason: `SnapshotsTest` and `DeployTest`, which fail for every mutant because the code hash
changes, and the gas tests and gas-calibrated Safe tests, whose figures nearly any change moves.
Every mutant that compiles and survives needs a row in
[security/mutation-triage.md](security/mutation-triage.md), and the row's site count must equal
the number of places the same change survives, or the check fails. The check also fails on a
campaign that did not run whole; the tool's docstring lists what each mutator's section of the
log must show. The nightly workflow gives each mutator its own runner, and `--log` checks the
joined logs.

On 10 December 2026 the nightly run listed 155 mutants. 71 compiled, and the suite caught 63. The
8 survivors are equivalent:

- 1 compares an unsigned word with `>` where the code uses `!=`;
- 3 change a constant to an immutable;
- 1 swaps `abi.encodePacked` for `abi.encode` on two words;
- 1 joins the block number and the facts with `^` where the code uses `|`;
- 1 narrows the two parts of that word to `uint128`;
- 1 changes a word inside a comment.

The triage page gives the reason for each. The first version's run, on 30 November 2026,
compiled 53 mutants, caught 48 and left the first 5 of these survivors.

slither-mutate 0.11.6 cannot mutate a comparison inside a chain of `||`: its mutants of the
zero-argument checks, on lines 67, 77 and 86, come out as broken text and do not compile. In the
run of 10 December 2026 they were 35 of the 45 relational mutants. Those comparisons are tested
by `test_zeroArgumentsRevert`, `testFuzz_zeroArgumentReverts` and
`check_approveSetsTheDesignsWord`, which states the exact condition under which an approval
succeeds. The bytecode proof holds them too: a path that records must have decided that every
argument word is not zero.

Its 5 mutants of line 126, the comparison that picks the mapping, did not compile in that run
either. Made by hand on 10 December 2026 and run against the campaign's own test command, all
five compile. The suite fails four of them: `facts < 0` fails 9 tests, `facts > 0` and
`facts != 0` 41 each, and `facts >= 0` 38. The fifth, `facts <= 0`, passes every test and is
equivalent: the facts are unsigned, so they are at most zero only when they are zero. The
bytecode proof holds the comparison too, since the root of the design's slot turns on whether
the facts are zero.

slither-mutate also restores each file in text mode after a mutant, which on Windows writes CRLF
line endings and shifts the byte offsets of every later mutant. `check_mutants.py` runs it with
text-mode writes forced to LF and its output read as UTF-8, which gives the same mutants on every
platform. Run the campaign through `check_mutants.py` and never through `slither-mutate` directly.

## CI and nightly

[`.github/workflows/ci.yml`](../.github/workflows/ci.yml) runs on every pull request and every
push to `main`:

| Job | What it runs |
| --- | --- |
| Tool unit tests | `python -m unittest tools.test_tools` |
| Format, build, test and snapshots | `forge fmt --check`, `forge build --sizes`, `forge lint --deny notes`, `python tools/snapshots.py --check`, `python tools/prove_runtime.py`, `python tools/make_vectors.py --check`, `python tools/make_tx_builder.py --check`, `python tools/check_addresses.py`, the placement fixture rebuilt on a fresh Anvil and compared, `forge test` and the gas snapshot check |
| Coverage | `python tools/check_coverage.py` |
| Slither | `python tools/check_slither.py` |
| Halmos | Every proof in `test/symbolic/`, at the lengths in `halmos.toml` |
| Medusa | 5 minutes of `medusa fuzz` |
| Lock files match their inputs | `python tools/check_locks.py`, with uv from the hash-locked `requirements-uv.txt` |
| Same build on macOS and on Windows | `forge build`, `python tools/snapshots.py --check` and `python tools/check_addresses.py` on each |

CI run 46390946400, of commit a56e2b7, passed the six jobs CI then had.

[`.github/workflows/nightly.yml`](../.github/workflows/nightly.yml) runs at 03:41 UTC and on
demand:

| Job | What it runs |
| --- | --- |
| Deep fuzz and invariants | `FOUNDRY_PROFILE=deep forge test`, with a fresh seed it prints |
| Halmos, every calldata length | Every proof, over every calldata length from 0 to 260 bytes |
| Medusa | 30 minutes of `medusa fuzz`, keeping its corpus between runs |
| Mutation campaign | One runner per mutator, then `check_mutants.py` over the joined logs |

The first nightly run, 46349129372 on commit 5b7eb44, passed all 19 jobs: the deep fuzz profile,
Halmos over every calldata length, 30 minutes of Medusa and every mutation shard. Both workflows install Foundry 1.7.1 and check out
submodules recursively. Every action is pinned by commit. `forge fmt --check` leaves out `src/`,
whose text is part of the code hash, so a formatter change can never alter the deployed code.

## Live networks

[`.github/workflows/live.yml`](../.github/workflows/live.yml) runs each day, on demand, and on a
pull request that changes the workflow, the deployment record, `src/`, the fork tests, `test/utils/`,
the live check, `tools/snapshots.py` or `foundry.toml`. It sends nothing.

| Job | What it runs |
| --- | --- |
| Deployment and gas on live networks | `python tools/live_check.py`: the Sepolia code matches the record, the mainnet address holds no other code, the CREATE2 deployer is canonical on both, and each approve call's gas under each network's rules ([gas.md](gas.md#under-each-networks-rules)) |
| Fork tests against the Sepolia deployment | `FOUNDRY_PROFILE=fork forge test`: `test/fork/ApprovalsFork.t.sol` on a fork of Sepolia two blocks behind the endpoint's newest |

The fork tests check the deployment, where the other suites check the build. They run against
the contract's second version at `0x9636A7BD8Fa653d9CB1A718B7CccEeb97215603e`, and check the
deployed code's hash and its length, 1,051 bytes. `test_fork_aKeyWalletsCallIsRecordedWithoutCode`
checks that a key wallet's call is recorded with zero facts in the mapping of calls made without
code, and that `approved` gives zero for it. In
`test_fork_aDelegatedAccountIsRecordedWithItsCodeFacts` one address calls as a key wallet and
again with an EIP-7702 delegation as its code. The second call is recorded apart from the first,
with the facts of 23 bytes that begin 0xef0100. From a test wallet contract, each kind is
recorded with its block, its word at the design's slot and its event, and a repeat, a zero
argument and ether are refused. A Safe made by Safe v1.4.1's own proxy factory, singleton and
fallback handler on Sepolia approves through `execTransaction` and through a `MultiSendCallOnly`
batch, and a delegatecall into the contract fails its whole transaction.
`test_fork_theSafesCodeFacts` checks that this Safe's code gives the facts of a Safe v1.4.1
proxy, 171 bytes that begin 0x608060, and the Safe's approval must carry them in its event and
its stored word.

The workflow forks two blocks behind the endpoint's newest block, which it picks before Forge
forks and passes as `SEPOLIA_FORK_BLOCK`: a public endpoint keeps recent state only and spreads
requests over servers that may not have the newest one. Run by hand without that variable, the
test rolls back two blocks itself; an older block replays with an archive endpoint. Forge runs the
forked code under the fork profile's Cancun rules, not the Glamsterdam rules Sepolia runs, so the
fork tests check behavior and not Sepolia's gas: the live check and the sent transactions in
[gas.md](gas.md#under-each-networks-rules) give that. Run them with `SEPOLIA_RPC_URL` set:

```sh
SEPOLIA_RPC_URL=https://ethereum-sepolia-rpc.publicnode.com FOUNDRY_PROFILE=fork forge test
python tools/live_check.py
```

Every other profile leaves `test/fork/` out, so `forge test`, coverage, the snapshot and Halmos
need no network. Repository variables `SEPOLIA_RPC_URL` and `MAINNET_RPC_URL` can name other
endpoints for the workflow.

When the default Sepolia endpoint returns no receipt for a recorded transaction, the checker
asks `https://sepolia.drpc.org` for that receipt. It checks the second endpoint's chain ID and
the receipt's transaction hash, block hash and success status. If neither endpoint has the
receipt, the check fails. A receipt with no approval log fails without a second lookup.
A custom Sepolia endpoint uses no fallback by default. Set `SEPOLIA_RECEIPTS_RPC_URL` or pass
`--sepolia-receipts-rpc` to select a second endpoint, or pass an empty string to disable it.

## What is not tested

- The Halmos proofs hold within the bounds in [Symbolic proofs](#symbolic-proofs). No other
  prover, such as Certora or SMTChecker, has been run.
- Halmos cannot read logs, so its proofs cover the stored word and not the event.
  [`tools/prove_runtime.py`](#bytecode-proof) proves the event.
- A change keyed on calldata longer than the proofs take passes the Halmos proofs: arbitrary
  calldata past 260 bytes, or an `approveTransaction` call past 292. So does a change keyed on a
  length of the caller's code that the proofs do not set up, or on a byte of that code past the
  third. The bytecode proof fails each of these when it writes wrongly, refuses a call for no
  reason the design gives, or lets an approve call succeed without recording. Calldata of any
  length is free there, and so are the code's length and its first bytes. A change keyed on the
  whole of a caller's code needs `EXTCODEHASH`, or a copy of more of that code than its first 32
  bytes, when the code is longer than 32 bytes. The bytecode proof refuses both, and the opcode
  allowlist has no `EXTCODEHASH`. Code of 32 bytes or fewer fits in the copy the proof allows:
  the 23 bytes of an EIP-7702 delegation do. A change keyed on such code is still held to the
  proof, so it cannot refuse, write wrongly or skip the record. The allowlist counts one
  `EXTCODESIZE` and one `EXTCODECOPY`, so a second read of code changes its counts, and the fuzz
  tests try callers with random code.
- **A deliberate author can pass the automated layers.** Take a change
  to `src/Approvals.sol` that also rewrites the opcode table, the snapshots and the documented
  constants. It passes the Forge and Halmos layers when it keys on a hash no fuzzer draws, on a
  value neither Forge nor Halmos 0.3.3 sets (the block gas limit, a blob hash) or on calldata past
  the tested lengths, or when it forges only the event. The bytecode proof fails each of these that
  writes wrongly, refuses a call for no reason the design gives, or lets an approve call succeed
  without recording, unless the same change also rewrites `tools/prove_runtime.py`. A change that
  only costs a call more gas passes it in two cases. One is more work in a refusal, up to its
  function's count of instructions. The other is a dearer instruction in place of a cheaper
  one. The defense against all of these is a review of `src/Approvals.sol` at the tagged
  commit, and the init code hash in the release record, which the deployment must match.
- `tools/prove_runtime.py` is this repository's own tool, not an established prover, and its
  proof is only as sound as its model of the opcodes it allows. Its witnesses are concrete calls
  from six kinds of caller, with one set of arguments at two block numbers, and calls that the
  design refuses for each of its eight reasons. They show that each function works for those
  calls, and they do not show that every symbolic path can be taken. No
  established prover that reads logs, such as Certora or Kontrol, has been run.
- The contract has not been audited.
