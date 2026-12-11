# Development

## Toolchain

| Tool | Version | Why |
| --- | --- | --- |
| Foundry | 1.7.1 | Build, tests, gas snapshot, coverage, deployment script |
| solc | 0.8.37, pinned in `foundry.toml` with `auto_detect_solc = false` | The same as the 6529-provenance repository |
| EVM version | cancun | PUSH0 and MCOPY only. Ethereum mainnet and Sepolia have both, so one bytecode and one CREATE2 address serve the two |
| Optimizer | on, 200 runs, no via-IR | 200 is Foundry's default run count |
| Metadata | CBOR with an IPFS hash | Sourcify and Etherscan report an exact source match. The metadata hashes the source text and the settings, so `test/snapshots/` pins the build |
| Python | 3.12, standard library only for `tools/` | The checkers and generators need no packages; Slither, Halmos, sigstore and uv are pinned with hashes in `requirements-*.txt`, and `tools/check_locks.py` checks each is the compile of its `.in` |
| Halmos | 0.3.3 | Symbolic proofs in `test/symbolic/` |
| Slither | 0.11.6 | Static analysis, triaged in `docs/security/slither-triage.md` |
| Medusa | in CI only | The fuzzing campaign in `test/medusa/` |

`lib/` holds forge-std v1.17.0 and Safe's safe-smart-account v1.4.1 as pinned git submodules.
The Safe tests import Safe's sources by relative path, not by remapping: solc writes every
remapping into the metadata, so a new remapping would change the approvals contract's code hash.

## Checks

CI runs each of these on every pull request and push to `main`
([`.github/workflows/ci.yml`](../.github/workflows/ci.yml)), with two exceptions. The Writing check
runs in [`writing.yml`](../.github/workflows/writing.yml). The two rows marked Live networks run
each day, on demand and on pull requests that touch what they read
([`live.yml`](../.github/workflows/live.yml)). The nightly workflow runs the long campaigns.

| Command | What it catches |
| --- | --- |
| `forge fmt --check` | Formatting outside `src/`; `src/` is left as it was reviewed, since its text is part of the code hash |
| `forge build --sizes` | A build failure or a contract over the size limit |
| `forge lint --deny notes` | A lint finding in `src/` or `script/`; the tests are left out |
| `python tools/snapshots.py --check` | Any change to the ABI, the storage layout or the code |
| `python tools/prove_runtime.py` | A runtime path that departs from the design, a path whose count of instructions the reviewed runtime's counts do not allow, or a function that fails a concrete call |
| `python tools/make_vectors.py --check` | A vector file that no longer matches the design's formulas |
| `python tools/make_tx_builder.py --check` | Tester files that no longer match the deployment's address |
| `python tools/check_addresses.py` | An address, init code hash or code hash in the documents that does not match the build and the one salt |
| `python tools/make_placement.py` against a fresh Anvil, then `git diff --exit-code` | A placement fixture that no longer reproduces |
| `forge test` | Unit, fuzz, invariant, snapshot, vector, deploy and Safe integration tests ([testing.md](testing.md) explains each layer) |
| `forge snapshot --check` | A gas change in any test but the fuzz and invariant tests and `test_exactlyFourFunctions` ([gas.md](gas.md#the-gas-snapshot)) |
| `python tools/check_coverage.py` | Any line, statement, branch or function of `src/` that no test reaches |
| `python tools/check_slither.py` | A Slither finding with no triage row |
| `halmos --contract ApprovalsSymbolicTest` | A counterexample to any symbolic proof |
| Medusa, 5 minutes (nightly: 30 minutes) | A property the harness breaks |
| `python -m unittest tools.test_tools` | A checker that no longer catches what it looks for |
| `python tools/check_locks.py` | A `requirements-*.txt` that is not the compile of its `.in` file |
| `forge build` and `python tools/snapshots.py --check` on macOS and Windows | A build that differs by platform from the reviewed snapshots |
| `6529-writer check` ([`writing.yml`](../.github/workflows/writing.yml)) | A strict hit of the 6529 writing guide in any page `.6529-writer.json` names; flagged hits print as warnings |
| `python tools/live_check.py` (Live networks workflow) | A Sepolia deployment whose code is not the record's, other code at the mainnet address, a CREATE2 deployer without its canonical code; it also prints each approve call's gas under each network's rules |
| `FOUNDRY_PROFILE=fork forge test` with `SEPOLIA_RPC_URL` (Live networks workflow) | A Sepolia deployment that does not behave as the build does, alone or through Safe v1.4.1's contracts on Sepolia |

`python tools/prove_runtime.py` fails on any of these:

- a path of the runtime that writes anywhere but the design's slot, stores a word other than the
  design's, or emits an event other than `Approved(caller, networkId, changeId, callerCodeFacts)`;
- a path that refuses a call for a reason the design does not give, or refuses with data other
  than the design's;
- a path that records or answers in a count of instructions other than the reviewed runtime's,
  or one that refuses in more instructions than its function's longest refusal there;
- a path that goes past the proof's bounds on memory and storage reads;
- a function that fails a concrete call.

`python tools/check_locks.py` fails on a `requirements-*.txt` that is not the compile of its
`requirements-*.in`. The cases are a changed input not compiled again, a changed version, a hash
no fresh compile gives, and a line that is not a pin or its hashes, such as a direct URL or
`--extra-index-url`.

Run the checks locally before you open a pull request. Leave three kinds of row to CI: Medusa, the
build on the other operating systems, and the two Live networks rows, which need an endpoint.

6529bot reviews every pull request from an author with write access. It gives a general review, a
security review of the contract, a second opinion from GLM (the `glm-swarm` kind) and a review of
the text against the 6529 writing guide. After each push it runs a follow-up and reviews the text
again. [`.github/6529bot.yml`](../.github/6529bot.yml) sets which kinds run and the budget, which
caps what the reviews cost: by day for one pull request, and by day and by month for the
repository. A maintainer can ask for another kind with a `/6529bot review` comment.

## Changing the contract

Any change to `src/Approvals.sol`, a comment included, or to the compiler settings changes the
code hash, the CREATE2 address and the vectors' emitter. After such a change:

1. Run `forge build`, then `python tools/snapshots.py`, and review the diff of `test/snapshots/`.
2. Update the one salt's values in `test/Deploy.t.sol` and the documents until
   `python tools/check_addresses.py` passes. The salt name for the contract's second version is
   `6529chain.approvals.v2`. To set a new name, change it in `docs/deploying.md`,
   `tools/make_vectors.py`, `tools/make_tx_builder.py`, `tools/make_placement.py`,
   `test/Deploy.t.sol` and `test/Vectors.t.sol`.
3. Run `python tools/make_vectors.py`, then `python tools/make_tx_builder.py`.
4. Write `test/fixtures/approvals-runtime.hex` again. It is the build's runtime with the CREATE2
   address written at its immutable, which is the code a deployment of the build holds.
   `build_runtime()` in `tools/prove_runtime.py` returns those bytes, and the file holds them as
   hex after `0x`.
   `tools/test_tools.py` checks the fixture's hash against the deployment record it names and
   plants its bugs at fixed offsets in the fixture, so update the record's name and the offsets.
   The bytecode proof holds each path to the reviewed runtime's counts, as above. A build whose
   counts the proof does not allow fails it until you read its new counts and write them into
   `STEPS` in `tools/prove_runtime.py`, and into `REVIEWED` and `LONGEST_REFUSAL` in
   `tools/test_tools.py`.
   `ProveRuntimeMainTest` in that file expects the tool's summary word for word, with the code
   hash, so both change with the build.
5. Run `python tools/make_placement.py` against a fresh Anvil.
6. Write the gas snapshot again, with the command in [gas.md](gas.md#the-gas-snapshot).
7. Run every check above.
