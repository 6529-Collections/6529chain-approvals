# Gas

An approval costs a contract wallet about 28,400 to 28,600 gas of execution for the call to
6529 Approvals, on top of the wallet's own costs. A contract that approves many ids in one
transaction pays about 26,100 gas for each approval after the first. Both figures are measured in
local Forge under the Cancun rules.

Under the Glamsterdam rules Sepolia runs, an approval costs far more. A Sepolia node estimates a
key wallet's whole approval transaction at about 131,000 gas, where a mainnet node estimates about
48,000. For a 1-of-1 Safe the estimates are about 168,000 and about 76,000. Three approvals that a
1-of-1 Safe sent on Sepolia on 10 December 2026 used about 165,000 to 166,000 gas each
([Under each network's rules](#under-each-networks-rules)).

## Cost of each approval

Measured on 10 December 2026 with Foundry 1.7.1 and solc 0.8.37, the optimizer at 200 runs, code
compiled for Cancun and run under the Cancun rules. `forge test -vv --match-test gas` prints each
figure:

| Call | Gas | The first version | Test |
| --- | ---: | ---: | --- |
| `approveTransaction`, cold | 28,565 | 28,047 | `test_gas_coldApproveTransaction` |
| `approveValidatorKeys`, cold | 28,386 | 27,868 | `test_gas_coldApproveValidatorKeys` |
| `approveProposal`, cold | 28,408 | 27,890 | `test_gas_coldApproveProposal` |
| One approval in a batch of 200 distinct `approveProposal` calls from one contract, loop included | 26,104 | 25,586 | `test_gasFloorOfABatchedFlood` |

A cold figure is what a wallet's call costs when 6529 Approvals has not been touched earlier in
the transaction, as in a Safe transaction with one approval. It counts the `CALL` from the wallet,
with its 2,600 gas for the first access to the contract, and the contract's own execution. It
leaves out the 21,000 gas base cost of the transaction, its calldata and the wallet's own work,
such as a Safe's signature checks. The tests assert each cold figure lies between 28,000 and
29,500 gas.

Most of an approval is two items:

- 22,100 gas to write the word to a storage slot that was zero;
- 2,131 gas for the `Approved` log, with four topics and 32 bytes of data.

Each call costs 518 gas more than in the first version: 256 for the log's 32 bytes of data, and
about 260 to read the length of the caller's code and its first three bytes. The contract copies
three bytes whatever the length of the caller's code, so a large wallet pays no more than a small
one.

`approveTransaction` costs 157 to 179 gas more than the other two. It hashes its two id
arguments together, and checks one more argument for zero.

The batched figure is what each approval costs a contract that makes many in one transaction, as
a flood would. After the first call in a transaction, the contract is warm, and each later call
saves the 2,500 gas of the cold access. The test divides the gas of 200 approvals by 200, so the
loop that makes them is included.

## Under each network's rules

`python tools/live_check.py` asks a Sepolia node and a mainnet node, with `eth_estimateGas`, what
each approve call costs as a whole transaction: the base cost, the calldata and the call. It sends
nothing. It first checks each node's chain ID, and it records the block and block hash it read at.
On Sepolia it calls the deployed contract. On mainnet, where the contract is not deployed, it
places the same code at the address with a state override.

For a Safe it places a 1-of-1 Safe v1.4.1 proxy, at nonce 1, on both networks, after checking that
the Safe singleton at Safe's address has Safe v1.4.1's code. The Safe's owner executes a
transaction carrying `approveTransaction`, with the signature Safe takes from an owner who sends
it. The check makes the same transaction as a call and takes the estimate only if the call returns
true. A Safe's first transaction costs more, since it writes the nonce to a slot that was zero,
and a Safe with more owners pays for each further signature check.

The Live networks workflow runs the check each day and prints the table. On 10 December 2026:

| Estimate | Sepolia, block 12,310,629 | Mainnet, block 26,601,622 |
| --- | ---: | ---: |
| A plain transfer | 15,000 | 21,000 |
| `approveTransaction` from a key wallet | 131,656 | 48,722 |
| `approveValidatorKeys` from a key wallet | 130,968 | 48,023 |
| `approveProposal` from a key wallet | 130,990 | 48,045 |
| A 1-of-1 Safe v1.4.1 transaction carrying `approveTransaction` | 168,194 | 76,374 |

Every figure in this table is a node's estimate, not gas used. The arguments change with the
block, so a second run moves each figure by a few tens of gas.

### Gas used on Sepolia

Four approvals were sent on Sepolia on 10 December 2026, from the shared Sepolia test deployer and
from a 1-of-1 Safe v1.4.1 proxy it owns, `0x2Ac836ee061Fadf0d94F9A3C3C9f5A021229B80b`.
[deployments.md](deployments.md#test-approvals) has what each recorded. Each estimate was made
with `eth_estimateGas` for the same transaction just before it was sent.

| Transaction | Block | Gas used | Estimated just before |
| --- | ---: | ---: | ---: |
| [A key wallet's `approveProposal`](https://eth-sepolia.blockscout.com/tx/0xd3a2ee7f840f0cb7d1e2239e045860ff6004957f1bdbe40ac8a428132eeaf0ee) | 12,310,548 | 129,892 | 130,990 |
| [The Safe's `approveTransaction`](https://eth-sepolia.blockscout.com/tx/0x54aefaf5c3e89cc1320dca3accbadb350e184cbfb6e69f911a9fba8ce5c18945) | 12,310,550 | 165,940 | 168,424 |
| [The Safe's `approveValidatorKeys`](https://eth-sepolia.blockscout.com/tx/0xf2fcefef534e476ef619c0386ee0ce334f2f2105b4cd449385550e55952bebda) | 12,310,551 | 165,222 | 167,701 |
| [The Safe's `approveProposal`](https://eth-sepolia.blockscout.com/tx/0xa3e46b5d1f3d774b16ff076f12cb67250b4290b9faab5c8d7250ab59e9148538) | 12,310,552 | 165,244 | 167,723 |

The Safe's three transactions ran at its nonces 2 to 4, sent by its owner, with the signature Safe
takes from an owner who sends the transaction. Each transaction used about 1,100 to 2,500 gas less
than its estimate.

The same Safe was made for the first version's measurements on 5 December 2026. Safe's factory
made it for
[1,260,773 gas](https://eth-sepolia.blockscout.com/tx/0xf3f4767b5af16c836251147c8d39af19907605450efe5d616b49cd05ec73b99a).
Its
[first transaction](https://eth-sepolia.blockscout.com/tx/0x89762090e7038d45d6ce074280c1d592e06982b81b40d8d3173902d880233d83),
at nonce 0, used 263,142 gas, about 95,700 more than that day's estimate for a Safe at nonce 1.
The two differ in what the nonce write costs, and that gap is a measurement set against an
estimate of another transaction, not a measurement of the nonce write alone. Its
[second](https://eth-sepolia.blockscout.com/tx/0xfb5642892301877218147908bdd9d9e08cf5a3ee6aa4c9e9916435b4fbdf5968),
at nonce 1 with the owner's ECDSA signature, used 169,028. Both carried the first version's
`approveTransaction`, which costs 518 gas less in local Forge.

### What Glamsterdam changes

Sepolia runs the Glamsterdam rules. A plain transaction costs less there: 15,000 gas against
21,000. A key wallet's approval is estimated at about 2.7 times its mainnet estimate.

An `eth_estimateGas` of a call to `approved` gave 21,566 gas on Sepolia on 10 December 2026, made
by hand and not by the live check. Set against the 130,990 estimated for `approveProposal`, it
puts the stored word and the log at about 109,000 gas. That figure is a difference of two
estimates, not a measurement.

If mainnet adopts the same pricing, approvals cost as much there, and so does each event of a
flood. Foundry 1.7.1 cannot run the Glamsterdam rules (`anvil --hardfork amsterdam` stops with
"unimplemented Amsterdam"), so these live readings are the only Glamsterdam figures here.

## What is not measured

The figures under [Cost of each approval](#cost-of-each-approval) come from Forge, not from a
node. `test/safe/SafeIntegration.t.sol` measures whole Safe transactions under Forge, with Safe
v1.4.1's own contracts, and [test/safe/README.md](../test/safe/README.md) has those figures.

Under the Glamsterdam rules, a Safe's figures come from the transactions sent on Sepolia and from
the live check's estimates. Only a 1-of-1 Safe was measured there.

No figure here is gas used on mainnet. The contract is not deployed there, and the mainnet column
is a node's estimate with the code placed by a state override.

## The gas snapshot

`.gas-snapshot` holds the gas of every unit test, as `forge snapshot` writes it. CI runs

```bash
forge snapshot --check --no-match-test "^(testFuzz_|invariant_|test_exactlyFourFunctions)"
```

and fails when any figure changes. The fuzz and invariant tests are left out, because their gas
depends on the inputs each run draws. So is `test_exactlyFourFunctions`, which reads the build's
artifact in `out/`: the artifact's size, and with it the test's gas, depends on which files Forge
compiled together. When a change to the contract or the tests moves a figure on purpose, write
the snapshot again and commit it with the change:

```bash
forge snapshot --no-match-test "^(testFuzz_|invariant_|test_exactlyFourFunctions)"
```
