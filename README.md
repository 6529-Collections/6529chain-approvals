# 6529 Approvals

A Safe has no private key, so it cannot sign on the 6529 chain. Instead, the Safe's owners make the
Safe call this contract on Ethereum, through the Safe's usual signing, to approve one 6529 chain
action. Once the 6529 chain reads this contract, its validators accept the approval as the Safe's
signature on that action. Any other contract wallet works the same way.

## What a Safe can do with it

- **Appoint a delegate** (not yet: the 6529 chain does not run delegate rules today). With one
  approval, the Safe names an address that then acts for it on the 6529 chain with no limit on its
  scope. The delegate can join or leave identities, move all of the Safe's balance, set its
  delegations and approve for it. The Safe goes back to Ethereum only to replace or end its
  delegate.
- **Sign one transaction of its own.** The chain's first reader of this contract, as proposed,
  takes five such transactions. The Safe transfers its balance, claims a transfer held for it,
  leaves an identity, revokes a delegation it made, or renounces one that names it. Setting a
  delegation, such as a hot wallet for mints, allowlists and airdrops, waits for a later rule
  version, and so does an award claim. 6529.io's identities moved to the 6529 chain on
  30 November 2026. Delegations now change only there, and 6529.io honors the chain's.
- **Name validator keys** (not yet: the first reader takes a transaction's approval only). The Safe
  names keys that validate with its own TDH.
- **Approve a proposal** (not yet: the first reader takes a transaction's approval only). The Safe
  approves a network proposal with its own TDH. A shared account's proposal, where the account's
  policy names the Safe as a member, is not open yet: the 6529 chain has no reader for a contract
  wallet's vote on one.

A Safe that was consolidated with an identity's wallets on 6529.io when identities moved to the
chain is in that identity there with the others. Under the first reader it can leave that identity
by an approval of its own, unless it is the identity's last wallet or a member of its policy. It
joins one through its delegate, once the chain runs delegate rules.

Each approval is one call to the contract, and a Safe's batch can carry several in one Ethereum
transaction. The first reader does not watch Ethereum for an approval. Anyone can prove the
approval's record to the chain, and it counts from then, about 15 to 30 minutes after its
Ethereum transaction ([STUDY.md](STUDY.md#how-a-safe-uses-it)). An approval names one action on
one 6529 network, so it cannot be replayed as another action or on another network.

**Status.** The first version, v1, has been on Sepolia for testing since 30 November 2026. This
version, v2, has been there since 10 December 2026, at
`0x9636A7BD8Fa653d9CB1A718B7CccEeb97215603e` ([docs/deployments.md](docs/deployments.md)). Neither
is on Ethereum mainnet, where 6529 deploys it itself. Reviewers that wrote none of the code have
reviewed the contract. Each was given the code and the design, not the authors' conclusions.
[docs/security/reviews.md](docs/security/reviews.md) lists each review and its report. The contract
has had no external audit. The 6529 chain does not read it yet: its reader is being built against
this version.

## The contract

`src/Approvals.sol` is about 130 lines. It has no owner, no admin, no upgrade path and no payable
function, cannot send ether and makes no calls. So nobody can change its code once it is deployed.
A new version is a separate deployment, as v1 and v2 are on Sepolia. A new kind of action needs no
new contract: the 6529 chain's rules decide what an approved transaction, or a delegate, does.

Each record carries what the caller was at the time of the call: the length of its code and its
first three bytes. With them the chain can tell a contract from a key wallet, a contract still being
built, or an EIP-7702 account. The facts do not show that the contract is a Safe
([SECURITY.md](SECURITY.md#what-the-callers-code-facts-show)). The 6529 chain decides which calls
count.

On 10 December 2026 a mainnet node estimated a 1-of-1 Safe's approval at about 76,000 gas. In
local Forge tests under the Cancun rules, a 2-of-3 Safe pays about 87,000, and about 17,000 more
for its first transaction. Under the
Glamsterdam rules that Sepolia already runs, a 1-of-1 Safe's approvals used about 166,000 gas each
on 10 December 2026 ([docs/gas.md](docs/gas.md), [test/safe/README.md](test/safe/README.md)).

## Documentation

Read [STUDY.md](STUDY.md) first.

- [STUDY.md](STUDY.md): what the contract does, who can call what, what the chain reads, how a
  Safe uses it, and its risks.
- [TESTING.md](TESTING.md): for testers on Sepolia.
- [REVIEWING.md](REVIEWING.md): an order for reviewing the code, the tests and the claims.
- [DESIGN-NOTES.md](DESIGN-NOTES.md): the choices made in the code, and how an earlier draft
  differs.
- [docs/](docs/README.md): testing, gas, deployment, the Safe app paths and the security triage.

## Build and test

You need [Foundry](https://getfoundry.sh) 1.7.1 and git.

```sh
git clone --recurse-submodules https://github.com/6529-Collections/6529chain-approvals
cd 6529chain-approvals
forge build
forge test
```

`forge test` runs the unit, fuzz, invariant, snapshot, vector, deploy and Safe integration tests.
CI also runs the Halmos proofs, a Medusa campaign, coverage and Slither. It proves every path of the
runtime bytecode, builds on macOS and Windows, and checks the lock files and the text.
Each day it checks the deployment on Sepolia and the address on mainnet. Each night it runs the
long fuzz, Halmos and mutation campaigns. [docs/testing.md](docs/testing.md) says what each layer
catches, and [docs/development.md](docs/development.md) lists every check.

A change to `main` goes through a pull request that passes every check, with each commit signed
off ([CONTRIBUTING.md](CONTRIBUTING.md)).

## Layout

| Path | What it holds |
| --- | --- |
| `src/Approvals.sol` | The contract |
| `test/` | Forge tests; `test/safe/` runs against Safe v1.4.1's own contracts, `test/symbolic/` holds the Halmos proofs, `test/medusa/` the Medusa harness, `test/fork/` the fork tests of the Sepolia deployment |
| `test/fixtures/approvals-vectors.json` | The exact bytes the 6529 chain checks, for the chain's own tests |
| `test/fixtures/approvals-runtime.hex` | The deployed runtime, which the bytecode proof's tests run |
| `test/fixtures/approvals-placement.json` | Approvals in a real block: each log's index in the block and in its receipt, and a storage proof of each word |
| `test/snapshots/` | The reviewed build's ABI, storage layout and code hashes |
| `script/Deploy.s.sol` | The CREATE2 deployment, with its checks |
| `testing/transaction-builder/` | Safe Transaction Builder files for testers |
| `tools/` | Python checkers and generators, standard library only |
| `lib/` | forge-std and Safe's `safe-smart-account`, as pinned git submodules |

## License

MIT. See [LICENSE](LICENSE).
