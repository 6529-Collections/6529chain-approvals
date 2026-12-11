# Changelog

Nothing is released yet: there is no tag. Two builds run on Sepolia: version 1, the build of
commit `a56e2b7`, since 30 November 2026, and version 2, the build of commit `ae330e0`, since 10
December 2026. Nothing is on Ethereum mainnet ([docs/deployments.md](docs/deployments.md)). The
code hash of a release is in `test/snapshots/Approvals.code.json` at its tag.

## Unreleased

### Version 2

- Each call records two facts about the caller's code, read during the call: its length and its
  first three bytes. Together they are `callerCodeFacts`, a `uint56` equal to
  `(length << 24) | firstThreeBytes`, and zero when the caller has no code. The 6529 chain decides
  which calls count. That turns on what the caller was at the call: a contract wallet such as a
  Safe, a key wallet, a contract inside its constructor or an EIP-7702 account. Version 1 recorded
  only the address, so a reader had to learn the caller's code at the approval's block some other
  way.
- The event is `Approved(address indexed wallet, bytes32 indexed networkId, bytes32 indexed
  changeId, uint56 callerCodeFacts)`. It has four topics, as before, and now 32 bytes of data, the
  facts as one word. Topic 0 is
  `0x7ac92b0f559ea0dbfd17748c95df7aeec26ad0772a534a01ed73fb3266d76768`. Version 1's event had no
  data and another topic 0, and a reader of version 2 skips it.
- Version 2 stores approvals in two mappings in place of one. `withCode`, at slot 0, holds the
  calls a wallet made while it had code: the block number in bits 0 to 63 of the word and the
  facts in bits 64 to 119.
  `withoutCode`, at slot 1, holds the calls it made while it had none: the block number. A wallet
  records each id once in each state. So a call from a constructor, or by a key wallet that later
  becomes an EIP-7702 account, cannot use up the record the wallet makes later with code.
- `approved(wallet, networkId, changeId)` returns the block number of the call the wallet made
  while it had code, or zero. A call made without code is in the event and under slot 1.
- The three approve functions keep their selectors and arguments. `changeId`, the kind-1 id,
  and the refusal of a delegatecall, a zero argument and ether are unchanged.
- The salt name is `6529chain.approvals.v2`, which gives the address
  `0x9636A7BD8Fa653d9CB1A718B7CccEeb97215603e` on every network. The runtime is 1,051 bytes,
  against 959. Version 2 is on Sepolia since block 12,310,538
  ([deployments/sepolia-v2.json](deployments/sepolia-v2.json)). Version 1 stays on Sepolia at
  `0x9B34487efDC7796998AB13635B832dD83b2b6b5E` as history
  ([deployments/sepolia-v1.json](deployments/sepolia-v1.json)). The 6529 chain reads neither yet:
  its reader is being built against version 2.
- A cold `approveTransaction` from a contract wallet costs 28,565 gas in local Forge under the
  Cancun rules, 518 more than version 1's 28,047. In a batch of 200 approvals from one contract,
  one event costs 26,104 gas.
- The unit, fuzz, environment, invariant, vector, snapshot, deploy, Safe, Halmos, Medusa and fork
  tests moved with the contract, and so did the vector file, the bytecode proof and the other
  tools. `tools/prove_runtime.py` now also runs concrete calls of every function, so a path no
  call can take is not counted as proof that a function works.
- An independent review of version 1 ([docs/security/reviews.md](docs/security/reviews.md))
  recommended a second version. Its other findings are closed or handed to their owners.
- An independent review of version 2 found no defect in the contract
  ([docs/security/reviews.md](docs/security/reviews.md#review-7-what-became-of-each-finding)).
  Its findings were in the tests and tools, and each is answered there.
- `tools/prove_runtime.py` now proves the refusals as well. A path that reverts must have one of
  the design's eight reasons and return that reason's data, and a path that succeeds must have
  decided that the call carries no value and that its arguments decode. The tool holds each path
  to the reviewed runtime's count of instructions, bounds its memory and storage reads, and
  stops at once on code that asks for more.
- The tests of that tool are tested in turn. `WeakenedProverTest` holds 225 single weakenings
  of the tool, and each must fail the test named for it. The weakened copies run in a process of
  their own, held to 2 GiB of memory and to 60 seconds for each copy.
- A search of 1,369 single changes to the tool found parts of its checks, its arithmetic and
  its `main()` that no test held
  ([docs/security/reviews.md](docs/security/reviews.md#review-7-the-third-look)). Each has
  tests now: a planted runtime for each part of a check, `TermRulesTest` for the rules on terms
  and `ProveRuntimeMainTest` for the command's exit status and output.
- The same search, run again with two more programs of single changes, found 64 further gaps
  in the tool's tests. Each has a test now. Of 2,687 single changes to the tool, 2,589 fail a
  test and the other 98 change nothing the tool does.
- A wider search of 2,594 more changes found two further gaps
  ([docs/security/reviews.md](docs/security/reviews.md#review-7-the-fourth-look)): a comparison
  of a pinned term with another term, and the count of the last path. Each has tests now, and
  a planted runtime.
- The bytecode proof's bound on open paths is 16, where the deployed code leaves 7 open, and the
  concrete calls have a sixth kind of caller, with 24,576 bytes of code.
- The process that runs the weakened copies now ends with the processes it started. Before, it
  ended alone, and a command that a stopped copy had started ran on. The process also keeps a
  lower memory limit that it came with, and asks for no memory where its limit is not in
  place. Only whole rows are read from a process that was ended. A process whose run has gone
  ends itself at its next row, or when its copy's time is up. Before, a process inside a copy
  that ran past its time ran on when the run's process alone was ended. The process that runs
  the copies has a temp folder of its own, which is removed when the process has ended, unless
  a file in it is still held. Before, the folder that a stopped copy's test had made in the
  system's temp folder stayed.
- New Forge tests: `approved` with value and with malformed arguments, an approve function's
  return data and short arguments, callers with more than 65,535 and more than 16,777,215 bytes
  of code, a block number past 64 bits, block 0, and a Safe that approves during its setup. One
  more creates code that approves and destroys itself in one transaction, then deploys other
  code at the same address in a later transaction.
- The vector file lists 16 logs a reader must skip, three more than before.
- The mutation triage has three more equivalent survivors, all on version 2's new lines.
- [docs/safe-app-paths.md](docs/safe-app-paths.md) states each fact about Safe's apps as their
  public source has it on 10 December 2026.
- CI installs Foundry with `.github/actions/install-foundry`: one release archive by its exact
  URL, compared with a pinned SHA-256 for each runner platform. The action it replaces ran an
  installer that could pick its own latest version.
  The Windows archive is unpacked with Windows' own `tar`, since Git Bash on a Windows runner
  does not always have `unzip`.
- `tools/live_check.py` checks each endpoint's chain ID, records the block hash it read at,
  checks the Safe singleton's code, and reads the record's test approvals back from Sepolia.
  `tools/check_locks.py` reports a package pinned twice.
- [docs/deploying.md](docs/deploying.md) has separate receipt checks for a deployment sent from a
  key and from a Safe, and says which steps have been run.
- Removed DELEGATION-TO-MULTISIG.md. It proposed another feature, a shared wallet that a Safe
  funds, and its limits were being read as limits on a Safe's delegate.

### Version 1

- `Approvals` records an approval from any caller. It refuses a delegatecall, a zero argument,
  a repeat and a call that sends ether. The 6529 chain decides which callers count. Before
  this, the contract refused key wallets and EIP-7702 accounts.
- The toolchain follows the 6529-provenance repository: solc 0.8.37, EVM cancun, IPFS metadata.
- Tests against Safe v1.4.1's own contracts, Halmos proofs, a Medusa harness, 100% coverage, a
  mutation campaign, Slither triage and a gas snapshot. CI runs the tests, the short Halmos and
  Medusa runs, coverage, Slither and the gas snapshot on every change; the nightly workflow runs
  the deep fuzz profile, Halmos over every length, a longer Medusa campaign and the mutation
  campaign.
- `test/fixtures/approvals-vectors.json`: the bytes the 6529 chain checks, from two independent
  implementations.
- `script/Deploy.s.sol`: a CREATE2 deployment that refuses to send unless the chain id, address
  and init code hash all match what the operator expects.
- CI installs `sigstore` 4.6.0 from the hash-locked `requirements-sigstore.txt`, and a Foundry
  install that fails waits a minute and tries once more.
- `tools/prove_runtime.py`: a symbolic run of every path of the runtime bytecode, which proves the
  event as well as the word on every path that writes, that each approve function records an
  approval and that `approved` answers from the design's slot, for calldata of any length. CI
  proves the build; the unit tests prove the deployed runtime and fail planted bugs, patched into it
  or hand-assembled.
- CI checks that each hash-locked `requirements-*.txt` is the compile of its `.in`
  (`tools/check_locks.py`), and that macOS and Windows build the same code as the snapshots.
- `tools/live_check.py` and `test/fork/`, run each day by the Live networks workflow: the Sepolia
  deployment's code and behavior, the mainnet address, and each approve call's gas under each
  network's rules.
- STUDY.md, DESIGN-NOTES.md, TESTING.md, the docs, and DELEGATION-TO-MULTISIG.md, a design.
