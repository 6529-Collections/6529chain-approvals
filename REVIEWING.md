# Reviewing the approvals contract

Start with [STUDY.md](STUDY.md): what the contract does, who can call it, what the 6529 chain
reads, and what could go wrong. Then read in this order.

| Read | Then check |
| --- | --- |
| [DESIGN-NOTES.md](DESIGN-NOTES.md) | What the contract records and why: any caller, the caller's code facts, the two mappings and what `approved` reads. Then the other choices in the code, and the earlier draft's differences |
| The 6529 chain's specification, once it is published | Its formulas for `changeId`, the kind-1 id and `signersHash` against the code. Until then, [STUDY.md](STUDY.md) and the vector file state them |
| [`src/Approvals.sol`](src/Approvals.sol) | Three approve functions and the read function `approved`, one event with 32 bytes of data, two mappings at slots 0 and 1, one immutable. `forge inspect Approvals storageLayout` gives the layout |
| [`test/snapshots/`](test/snapshots) | The reviewed init code hash and runtime, and the storage layout with both mappings; `python tools/snapshots.py --check` compares them with your build |
| [`test/fixtures/approvals-vectors.json`](test/fixtures/approvals-vectors.json) | The bytes the chain checks: 12 cases with the caller's code, its facts, the event's data, the slot and the word; 8 examples of code facts; 16 logs a reader must skip. `tools/make_vectors.py` computes them; `test/Vectors.t.sol` checks them |
| [`test/Approvals.t.sol`](test/Approvals.t.sol) | The tests the caller's code adds: `test_keyWalletIsRecordedWithoutCode`, `test_contractUnderConstructionIsRecordedWithoutCode`, `test_constructorThenTheDeployedContract`, `test_keyWalletThenDelegatedAccount`, `test_delegatedAccountThenKeyWallet`, `test_codeFacts_lengthAndFirstThreeBytes`, `test_codeFactsAreTheImmediateCallers` and `test_exactlyOneStorageWrite_withoutCode`. `test_opcodeAllowlistWithExactCounts` holds the opcode counts |
| [`tools/prove_runtime.py`](tools/prove_runtime.py) | The bytecode proof. Of its 31 paths, 24 revert, each with one of the design's eight reasons to refuse and that reason's data, and 7 succeed: two for each approve function (with code and without) and one for `approved` |
| [`test/fixtures/approvals-placement.json`](test/fixtures/approvals-placement.json) | Three approvals in one real block on Anvil, with both log indexes and a storage proof of each word; `tools/make_placement.py` makes it and CI checks it reproduces |
| [docs/testing.md](docs/testing.md) | Unit, fuzz and invariant tests, the Halmos proofs over both mappings, the Medusa harness, coverage, and what is not tested |
| [docs/security/mutation-triage.md](docs/security/mutation-triage.md) and [slither-triage.md](docs/security/slither-triage.md) | Each surviving mutant and each Slither finding, with its reason |
| [`test/safe/`](test/safe) | The same calls through Safe v1.4.1's own contracts: CALL, DELEGATECALL, MultiSendCallOnly, modules, safeTxGas |
| [docs/gas.md](docs/gas.md) | Measured costs against the design's estimates |
| [docs/deploying.md](docs/deploying.md) and [`script/Deploy.s.sol`](script/Deploy.s.sol) | The CREATE2 deployment and its checks |
| [SECURITY.md](SECURITY.md) | The threats and what stops each |

`tools/prove_runtime.py` holds each path to the reviewed runtime's count of instructions. Its
witnesses, concrete calls of every function, keep a path no call can take from counting as proof.

As of 11 December 2026, the 6529 chain's specification is not published. A proposal for the
chain's first reader describes the caller's code facts and the two mappings, and is not adopted.
Until the chain's rules carry them, the code in `src/Approvals.sol` defines them.

## Run it

```sh
forge build
forge test
python tools/snapshots.py --check
python tools/make_vectors.py --check
python tools/prove_runtime.py
```

## Report what you find

A security issue goes through [SECURITY.md](SECURITY.md). Anything else is an issue or a pull
request; [CONTRIBUTING.md](CONTRIBUTING.md) says how.
