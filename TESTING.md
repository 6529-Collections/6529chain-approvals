# Testing the approvals contract on Sepolia

A Safe has no private key, so it approves a 6529 chain action by calling the approvals contract on
Ethereum. On Sepolia you can make your own test Safe make that call, see the record the contract
keeps, and check that the calls it must refuse fail. You need a browser wallet and a Sepolia Safe.
A call from the browser wallet account itself is recorded too, under that account's address. A
block explorer shows each call's log. Reading the stored number by hand, or sending a call from
an account with a key, needs [Foundry](https://getfoundry.sh)'s `cast`.

**The 6529 chain does not act on approvals yet.** Its reader of this contract's records is being
built against this version, and counting them waits for the chain's rule on which callers count.
The test files use made-up ids, so an approval made with them stands for no real action on any
6529 network.

You are testing the contract's second version. With each approval it also records two facts
about the caller's code: its length and its first three bytes. It has run on Sepolia since
10 December 2026, from block 12,310,538.

| Item | Value |
| --- | --- |
| Approvals contract on Sepolia | `0x9636A7BD8Fa653d9CB1A718B7CccEeb97215603e` |
| Chain | Sepolia, chain ID 11155111 |

Before you start, open the address on a Sepolia block explorer, such as
`https://eth-sepolia.blockscout.com/address/0x9636A7BD8Fa653d9CB1A718B7CccEeb97215603e`. It must
show a contract. Its source is not verified on the explorer yet, so the explorer shows the
contract's code and no read or write functions. If the page shows no code, you have the wrong
network or address: a call to an address without code succeeds and does nothing.

The first version has run on Sepolia at `0x9B34487efDC7796998AB13635B832dD83b2b6b5E` since
30 November 2026. It keeps its own records, and its event has no data. Do not use it for these
tests: a call made there records nothing in the second version.

The contract has the same address on every network, Ethereum mainnet included. It is not deployed
on mainnet. Check that Safe{Wallet} and your browser wallet show Sepolia before you sign anything.
The Safe{Wallet} Transaction Builder loads a batch file from another network after one warning
("This batch is from another Chain (11155111)!") and keeps the batch loaded. If the builder says
the batch is from another chain, stop. On mainnet the same call costs real ether.

## Where the files are, and where to report

The test files are in `testing/transaction-builder/` of the GitHub repository
[6529-Collections/6529chain-approvals](https://github.com/6529-Collections/6529chain-approvals),
and reports go to its issues.

## What you need

- A Safe of version 1.3.0 or later on Sepolia, created on Sepolia for this test. Safe added the
  chain ID to its EIP-712 domain in 1.3.0; a signature from an older Safe holds on any network
  where the same Safe has the same owners and nonce. In Safe{Wallet}, switch the network to
  Sepolia and create a Safe. One owner is enough. A Safe with several owners and a threshold of 2
  or more also tests signing by more than one owner.
- Sepolia ether in the owner account that executes the transaction. A Sepolia faucet gives it.
- `safeTxGas` and `gasPrice` both left at 0, Safe{Wallet}'s defaults. They are fields of the Safe
  transaction that the owners sign. They are not the gas limit or the fee of the Ethereum
  transaction that executes it, which your wallet sets as usual. Sepolia runs the Glamsterdam
  rules, under which an approval costs far more than on mainnet today
  ([docs/gas.md](docs/gas.md)). With a non-zero `safeTxGas` that turns out too low, or a non-zero
  `gasPrice`, the approval can fail, record nothing and still use your Safe's nonce. With both at
  0, a failing call reverts the whole transaction instead, in a Safe of version 1.3.0 or later.
  An older Safe does not revert, and the failed call still uses its nonce.
- Test keys only. Use a browser wallet account that holds no real funds, and never your mainnet
  Safe.

## The test files

`testing/transaction-builder/` holds one file for each kind of approval. Each is a batch of one
call to the approvals contract at the address above, for the Safe{Wallet} Transaction Builder.
Every file uses the example network id `0x1111...1111`, 32 bytes of `0x11`.

| File | Function | Values after the network id |
| --- | --- | --- |
| `approve-transaction.json` | `approveTransaction`, kind 1 | `txId` 32 bytes of `0x22`, `signersHash` 32 bytes of `0x33` |
| `approve-validator-keys.json` | `approveValidatorKeys`, kind 2 | `authorizationDigest` 32 bytes of `0x44` |
| `approve-proposal.json` | `approveProposal`, kind 3 | `approvalDigest` 32 bytes of `0x55` |

The files follow the Transaction Builder's batch file format version `1.0`, the `version` field,
with the builder's checksum in `meta.checksum` (which detects edits, not origin: anyone can
compute it). They were written by `tools/make_tx_builder.py` to match the files the builder
exports, and have not yet been loaded into the builder. If the builder rejects a file, or warns
that it was changed, report it with the builder's exact message. If it warns that the batch is
from another chain, stop and switch Safe{Wallet} to Sepolia before continuing.

## Make your Safe approve

1. Download one of the three files from `testing/transaction-builder/`. On GitHub, open the file
   and download the raw file.
2. Open your Sepolia Safe in Safe{Wallet}, then open the Transaction Builder from its apps.
3. Load the file into the builder, by dropping it on the builder or choosing it. The builder lists
   one transaction to `0x9636A7BD8Fa653d9CB1A718B7CccEeb97215603e`, with the function and its
   values.
4. Create the batch and send it. Safe{Wallet} opens the transaction for signing.
5. Check the three things in the next section.
6. Sign. If your Safe needs more owners, they sign too. Then execute the transaction.

## Check three things before you sign

1. The target is the approvals contract. The transaction goes to
   `0x9636A7BD8Fa653d9CB1A718B7CccEeb97215603e`. Compare every character.
2. The operation is CALL. Safe{Wallet} shows it in the transaction details as a call, or as
   operation 0. A delegate call, operation 1, lets the target run its code as if it were your
   Safe's own. The approvals contract refuses one, but never sign a delegate call you did not
   expect, to any contract.
3. The values are the file's values. The function is the one in the table above, every value
   matches, and the ether value sent is 0. If Safe{Wallet} shows raw data instead of the decoded
   call, it must be exactly the calldata below for your file.

`approve-transaction.json`:

```text
0x766198c1111111111111111111111111111111111111111111111111111111111111111122222222222222222222222222222222222222222222222222222222222222223333333333333333333333333333333333333333333333333333333333333333
```

`approve-validator-keys.json`:

```text
0xcde40bc411111111111111111111111111111111111111111111111111111111111111114444444444444444444444444444444444444444444444444444444444444444
```

`approve-proposal.json`:

```text
0xde5d6bbc11111111111111111111111111111111111111111111111111111111111111115555555555555555555555555555555555555555555555555555555555555555
```

The first 4 bytes name the function. The 32-byte values follow in order.

If you put more than one call into one batch, Safe{Wallet} sends them through Safe's
MultiSendCallOnly contract. The Safe transaction's target is then MultiSendCallOnly, with operation
DELEGATECALL, and each call inside it is a plain call to the approvals contract. That works too.
Check the target and values of each call inside.

## See the approval

The contract stores the Ethereum block number of your approval, with the two facts about your
Safe's code, and emits an `Approved` event that carries the same facts. Each approval has a
`changeId`, the hash of its kind and id. For the example files it is:

| File | `changeId` |
| --- | --- |
| `approve-transaction.json` | `0x6637a926926497155190aee3c07b3e9aed56befbab4d8bebca249c8a7836aaf8` |
| `approve-validator-keys.json` | `0xcc16b8bcdfa277d5bbee200edd73cae56eb7238ff7bc6b0a47a11e100a9e3adb` |
| `approve-proposal.json` | `0xcfb0a609010fe2071bf982ebcf3f7563df829547e7818b9606c772edc0db2941` |

On the block explorer, open the executed transaction and its logs. One log comes from the
approvals contract:

| Topic | Value |
| --- | --- |
| 0 | `0x7ac92b0f559ea0dbfd17748c95df7aeec26ad0772a534a01ed73fb3266d76768`, the `Approved` event |
| 1 | Your Safe's address, padded with zeros to 32 bytes |
| 2 | The network id, `0x1111...1111` |
| 3 | The `changeId` from the table above |

The log's data is 32 bytes. It holds the facts about the caller's code as one number: the code's
length shifted left by 24 bits, with the code's first three bytes below it. A Safe v1.4.1 proxy
has 171 bytes of code that begin `0x608060`, and 171 is `0xab`, so its number is `0xab608060`.
For such a Safe the data is:

```text
0x00000000000000000000000000000000000000000000000000000000ab608060
```

A Safe of another version, or another kind of contract wallet, shows its own length and first
three bytes. If your Safe's log shows other data, report it with your Safe's version.

The same transaction also holds your Safe's own `ExecutionSuccess` log. If it shows
`ExecutionFailure` instead, the call inside failed: report it.

Note the gas the transaction used, which the explorer shows on the transaction's page, and report
it with the file you used and your Safe's version and threshold. Your figure is a measurement of
this version under the Glamsterdam rules Sepolia runs. It does not give the cost on mainnet
today, which runs other rules ([docs/gas.md](docs/gas.md)). Receipts from the first version do
not carry over: this version does more work in each call.

Then read the stored number: call `approved` with your Safe's address, the network id and the
`changeId`. With `cast` and a Sepolia RPC endpoint of your own:

```bash
cast call 0x9636A7BD8Fa653d9CB1A718B7CccEeb97215603e "approved(address,bytes32,bytes32)(uint64)" $SAFE 0x1111111111111111111111111111111111111111111111111111111111111111 0x6637a926926497155190aee3c07b3e9aed56befbab4d8bebca249c8a7836aaf8 --rpc-url $SEPOLIA_RPC_URL
```

It prints the block number of your approval, or 0 if your Safe has not made it. `approved` shows
only a call from an account that had code when it called, as your Safe has. A call from an
account without code, such as a browser wallet's own, is recorded apart and prints 0 here:
[What is recorded but does not count](#what-is-recorded-but-does-not-count) says more. To compute a
`changeId` yourself, without an endpoint, set `TX_ID`, `SIGNERS_HASH`, `AUTHORIZATION_DIGEST` and
`APPROVAL_DIGEST` to the values in your file and run:

```bash
cast keccak $(cast concat-hex 0x01 $(cast keccak $(cast concat-hex $TX_ID $SIGNERS_HASH)))
cast keccak $(cast concat-hex 0x02 $AUTHORIZATION_DIGEST)
cast keccak $(cast concat-hex 0x03 $APPROVAL_DIGEST)
```

## What should fail

| What you try | Error from the approvals contract |
| --- | --- |
| The same file again, from the same Safe | `AlreadyApproved()`, `0x101f817a` |
| One of the calls as a delegate call, operation 1 | `DelegateCallRefused()`, `0x6825609c` |
| A call with a value of zero, `0x0000...0000` | `ZeroArgument()`, `0xb7852ebb` |

Safe{Wallet} estimates gas before you execute, and a call that fails makes the estimate fail.
Expect Safe{Wallet} to warn you at that point. If you execute it anyway, with the Safe
transaction's `safeTxGas` and `gasPrice` both at their default of 0, the whole Ethereum
transaction reverts in a Safe of version 1.3.0 or later. It records nothing and leaves your Safe's
nonce unused. A Safe of version 1.3.0 to 1.4.1 reverts with Safe's error `GS013`: to see the
approvals contract's own error, open the transaction's trace on the explorer. A Safe of version
1.5.0 reverts with the approvals contract's own error. A Safe older than 1.3.0 does not revert,
and the failed call uses its nonce.

- A repeat: load the same file again and send it from the same Safe. Each Safe can make each
  approval once. To approve again, write files with another example network id, from a clone of
  this repository:

  ```bash
  python tools/make_tx_builder.py --address 0x9636A7BD8Fa653d9CB1A718B7CccEeb97215603e --network-id 0x1111111111111111111111111111111111111111111111111111111111111112 --out my-files
  ```

  The `changeId` stays the same. Read `approved` with the new network id.
- A delegate call: Safe{Wallet} sends a batch of one as a plain call, so you cannot make one
  with the Transaction Builder. Report the operation Safe{Wallet} shows for your batch. If you
  use a tool that lets you set the operation, such as the Safe{Core} SDK, propose one of the
  calls with operation 1.
- A zero value: the test files hold none. Check it without sending anything, with
  `0x0000000000000000000000000000000000000000000000000000000000000000` as the
  `approvalDigest`:

  ```bash
  cast call 0x9636A7BD8Fa653d9CB1A718B7CccEeb97215603e "approveProposal(bytes32,bytes32)" 0x1111111111111111111111111111111111111111111111111111111111111111 0x0000000000000000000000000000000000000000000000000000000000000000 --from $YOUR_ADDRESS --rpc-url $SEPOLIA_RPC_URL
  ```

  It fails with `execution reverted` and the data `0xb7852ebb`.

## What is recorded but does not count

The contract records an approval from any caller, under the caller's own address, with the facts
about the caller's code as it was during the call. Which callers count is for the 6529 chain to
decide. Its proposed first rule counts a call made with a contract's code, from a wallet that
already had code at an earlier block. That is a contract wallet's call. It does not count a call
from an EIP-7702 account, and never counts a call made without code ([STUDY.md](STUDY.md)). The
rule is a proposal and is not released. Under it the chain reads the facts from the stored word,
which anyone proves to it.

- A browser wallet account that calls the contract directly succeeds. The approval is recorded
  under that account's address, apart from the approvals of accounts with code. Under the
  proposed rule it never counts, since an account with a key signs on the chain directly. To see
  it, send `approveProposal` from a test account with the values from `approve-proposal.json`.
  With `cast`, `--account NAME` names an account in Foundry's encrypted keystore.
  `cast wallet import NAME --interactive` adds one. For a hardware wallet, `--ledger` takes the
  place of `--account NAME`:

  ```bash
  cast send 0x9636A7BD8Fa653d9CB1A718B7CccEeb97215603e "approveProposal(bytes32,bytes32)" 0x1111111111111111111111111111111111111111111111111111111111111111 0x5555555555555555555555555555555555555555555555555555555555555555 --rpc-url $SEPOLIA_RPC_URL --account NAME
  ```

  The log's data is 32 zero bytes. Then read `approved` with your account's address: it prints 0,
  because it shows only calls made with code. It prints a block number only if the same account
  approved the same values earlier while it had code. The record is under your account, never
  under your Safe.
- An account your wallet has upgraded with EIP-7702, sometimes called a smart account, has 23
  bytes of code that begin `0xef0100`. Its call is recorded with those facts: the log's data ends
  in `17ef0100`, and `approved` prints the call's block. Under the proposed first rule it does
  not count.
- One account can be recorded twice for the same approval: once for a call it made without code
  and once for a call it made with code, in either order. Neither call blocks the other.

The contract cannot tell a wallet from a contract that forwards calls for anyone, and anyone can
approve in such a contract's name. That limit is known and described in [STUDY.md](STUDY.md).

## Report what you find

Open an issue at
[github.com/6529-Collections/6529chain-approvals/issues](https://github.com/6529-Collections/6529chain-approvals/issues)
for anything that behaves other than described here. That includes a file the builder rejects
and a check you were unable to make. It also includes a call that succeeded where the table above says
it fails, and one that failed where the list above says it is recorded. Include:

- which file or call, what you expected and what happened;
- the Sepolia transaction hash, if there is one, and the gas it used;
- your Safe's address, its version and threshold, as Safe{Wallet} shows them;
- the exact message from the builder, Safe{Wallet}, your wallet or `cast`, or a screenshot of it;
- your browser and wallet, if the problem is in an interface.

A way to record an approval in another account's name is a vulnerability. Report it privately,
as [SECURITY.md](SECURITY.md) says, and not in a public issue.

Never post a seed phrase or a private key. Nobody needs one to look into a report.
