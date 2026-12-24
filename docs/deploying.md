# Deploying 6529 Approvals

You deploy 6529 Approvals once per network, through the canonical CREATE2 deployer at
`0x4e59b44847b379578588920cA78FbF26c0B4956C`, with the salt name `6529chain.approvals.v2` on every
network[^salt]. Its address depends only on the salt and the init code, so you know it before you
deploy, and a build has the same address on Sepolia and on mainnet. The contract has no owner and
no constructor arguments. The account that sends the deployment gains no power over it. Anyone
who sends the same salt and init code to that deployer, on a network where the address holds no
code, deploys the same contract at the same address.

The contract writes its own address into its code when it is deployed, so its code hash depends on
the address too. The 6529 chain pins the contract's address and code hash. Both are known before
you deploy, and both are the same on every network for one build.

Deploy on Sepolia first, then on Ethereum mainnet. The current build, version 2, was deployed on
Sepolia on 10 December 2026, and version 1 on 30 November 2026 ([deployments.md](deployments.md)).
Neither is on mainnet.

What has been run so far:

- Steps 1 to 6 on a local Anvil node, on 29 and 30 November 2026, with version 1, Foundry 1.7.1
  and the Osaka hardfork. That run included the Sepolia flags of step 5 and a deployment by plain
  call, as a Safe makes it.
- Both Sepolia deployments, from a key. Neither ran every step below. There was no release
  tag and no release record, so the approved values were those of the commit's own snapshots, and
  the build was the operator's checkout, not a fresh clone of a tag. Version 1's check after the
  deployment read through the endpoint that sent it. Version 2's read through a second provider.
- On 24 December 2026, Sourcify and Blockscout verified the source of version 2 on Sepolia
  from the Solidity standard JSON input. [The record](deployments.md#sepolia-version-2) gives
  both results. Etherscan remains unverified.
- No Safe has deployed the contract on a live network, and no step has run on mainnet.

Each record under [`deployments/`](../deployments/README.md) says what its operator did.

## Before you start

- Foundry 1.7.1 (`foundryup --install 1.7.1`), git, `jq` and Python 3.12.
- The release record. It is the approval of this deployment, published before you deploy as the
  GitHub release of the tag you deploy, and for mainnet it is the 6529 owner's. It names the tag,
  its full commit hash, the chain ID, the salt name, and the expected address, init code hash and
  code hash. The tag publishes the same values in `docs/deployments.md`. Read that page on GitHub
  at the tag, in a browser, and check that it agrees with the release record.
- Every approved value comes from the release record, never from your checkout or your build. A
  checkout with a changed `src/` and regenerated snapshots passes every check the script makes
  against itself. Step 1 ties your checkout to the recorded commit, and step 3 compares your build
  with the record.
- An RPC endpoint for the target chain, as `RPC_URL`, and a second one from another provider, as
  `SECOND_RPC_URL`, for the checks in step 6.
- A signer: a key you hold, or a Safe. With a key, Forge signs and the script never sees it. Pass
  Forge your signer's flags: `--ledger` or `--trezor` for a hardware wallet, or `--account NAME`
  for an account in Foundry's encrypted keystore (`cast wallet import NAME --interactive`). Never
  put a private key in a shell variable, a file or a command. The account needs ether for the
  transaction's gas limit at its maximum fee per gas. On Sepolia, under the Glamsterdam rules, the
  deployment of version 2 used 1,836,947 gas ([deployments.md](deployments.md)). On Anvil under
  the Osaka rules, version 1's used 261,470.
- One Bash shell for the whole guide, opened for this deployment, with this as its first command:

  ```bash
  set -euo pipefail
  ```

  Each check below ends in `false` when it fails. With this setting a failed check closes the
  shell, and the values you set go with it, so no later step can run by mistake. Without it, a
  failed check prints its message and the next line still runs. If the shell closes, find the
  cause and start again from step 1.

## 1. Check out the recorded commit

Clone the repository, check out the tag, and set `RECORDED_COMMIT` to the full commit hash the
release record gives. Then check the checkout and run the checks that pin the documented values:

```bash
test "$(git rev-parse HEAD)" = "$RECORDED_COMMIT" || { echo "not the recorded commit: stop"; false; }
test -z "$(git status --porcelain)" || { echo "local changes: stop"; false; }
git submodule update --init
test -z "$(git submodule status | grep -v '^ ' || true)" || { echo "a library is not at the pinned commit: stop"; false; }
forge build
python tools/snapshots.py --check
python tools/check_addresses.py
forge test --match-contract DeployTest
```

The three `test` lines print nothing when they hold. The third fails when a line of
`git submodule status` starts with `+` or `-`: a library at another commit than the tag pins.
`tools/snapshots.py --check` prints nothing when the build is the one `test/snapshots/` records.
`tools/check_addresses.py` prints the address, init code hash and code hash and that 5 files agree.
`forge test --match-contract DeployTest` must end with `18 passed; 0 failed`: one of its tests pins
the documented salt, init code hash, address and code hash to the build.

## 2. Set the approved values

Copy each value from the release record. The table gives the values for the current build.

```bash
CHAIN_ID=11155111
SALT=$(cast keccak "6529chain.approvals.v2")
APPROVED_INIT_CODE_HASH=0x0215b564ccdaa5cb5c6be4f4b2e5035e5ce135d1b8e3f4f8ff13f02c9f2e6e0d
APPROVED_ADDRESS=0x9636A7BD8Fa653d9CB1A718B7CccEeb97215603e
APPROVED_CODE_HASH=0xe0bc0d94e4ca9c5759bde20769e2f010fdf3577258b778dd1d5c69d89657dcff
```

| Value | Current build |
| --- | --- |
| Chain ID | `11155111` for Sepolia, `1` for Ethereum mainnet |
| Salt name | `6529chain.approvals.v2` |
| Salt | `0x66761a969285b0fe364b1b24a5abae9786a167a47ef141167c8f774b183b98a0` |
| Init code hash | `0x0215b564ccdaa5cb5c6be4f4b2e5035e5ce135d1b8e3f4f8ff13f02c9f2e6e0d` |
| Address | `0x9636A7BD8Fa653d9CB1A718B7CccEeb97215603e` |
| Code hash | `0xe0bc0d94e4ca9c5759bde20769e2f010fdf3577258b778dd1d5c69d89657dcff` |

`echo $SALT` must print the salt in the table. Take the chain ID from the release record too. A
chain ID read from the endpoint you are about to check would approve whatever chain that endpoint
serves.

## 3. Compare your build with the record

These commands run locally and need no RPC endpoint. Each prints nothing when your build gives the
approved value:

```bash
test "$(forge script script/Deploy.s.sol --sig "initCodeHash()" --json | jq -r '.returns."0".value')" = "$APPROVED_INIT_CODE_HASH" || { echo "init code hash differs: stop"; false; }
test "$(forge script script/Deploy.s.sol --sig "predict(bytes32)" $SALT --json | jq -r '.returns."0".value')" = "$APPROVED_ADDRESS" || { echo "address differs: stop"; false; }
test "$(forge script script/Deploy.s.sol --sig "predictCodeHash(bytes32)" $SALT --json | jq -r '.returns."0".value')" = "$APPROVED_CODE_HASH" || { echo "code hash differs: stop"; false; }
```

Then compute the address with a second tool, from the record's init code hash:

```bash
cast compute-address 0x4e59b44847b379578588920cA78FbF26c0B4956C --salt $SALT --init-code-hash $APPROVED_INIT_CODE_HASH
```

It prints `Computed Address: 0x9636A7BD8Fa653d9CB1A718B7CccEeb97215603e`. The code hash is the
reviewed runtime of `test/snapshots/Approvals.code.json` with the address written at byte 489. On
mainnet, the address and code hash must also be the ones the 6529 chain's mainnet configuration
pins.

## 4. Dry run

Compare the chain the endpoint serves with the approved chain ID. The check fails if they differ:

```bash
test "$(cast chain-id --rpc-url $RPC_URL)" = "$CHAIN_ID" || { echo "wrong chain: stop"; false; }
```

Pass the approved values to the script, and run it without `--broadcast`, so Forge only simulates:

```bash
export APPROVALS_SALT=$SALT APPROVALS_CHAIN_ID=$CHAIN_ID
export APPROVALS_EXPECTED_ADDRESS=$APPROVED_ADDRESS APPROVALS_EXPECTED_INIT_CODE_HASH=$APPROVED_INIT_CODE_HASH
forge script script/Deploy.s.sol --rpc-url $RPC_URL
```

The script checks every value before it sends anything:

| Variable | Error when it is not set, or differs |
| --- | --- |
| `APPROVALS_SALT` | `MissingApproval("APPROVALS_SALT")`; a wrong salt gives `PredictionMismatch` |
| `APPROVALS_CHAIN_ID` | `WrongChain(expected, actual)` |
| `APPROVALS_EXPECTED_ADDRESS` | `PredictionMismatch(expected, predicted)` |
| `APPROVALS_EXPECTED_INIT_CODE_HASH` | `InitCodeMismatch(expected, actual)` |

It also stops with `DeployerHasNoCode` when the CREATE2 deployer is missing,
`DeployerCodeMismatch` when its code is not the canonical one, and `BuildNotTheReviewedOne` when
your build differs from the snapshot in your checkout. It prints the chain ID, the init code hash,
the predicted address and the predicted code hash, then the simulated deployment. Against Sepolia,
before version 2 was deployed there, it printed:

```text
== Logs ==
  chain id: 11155111
  init code hash:
  0x0215b564ccdaa5cb5c6be4f4b2e5035e5ce135d1b8e3f4f8ff13f02c9f2e6e0d
  predicted address: 0x9636A7BD8Fa653d9CB1A718B7CccEeb97215603e
  predicted code hash:
  0xe0bc0d94e4ca9c5759bde20769e2f010fdf3577258b778dd1d5c69d89657dcff
  deployed: 0x9636A7BD8Fa653d9CB1A718B7CccEeb97215603e
```

If the contract is already at the address, the script checks its code and prints
`already deployed; nothing to do`. Then there is nothing to send: go to step 6 and record the
transaction that deployed it.

## 5. Deploy

### From a key

```bash
forge script script/Deploy.s.sol --rpc-url $RPC_URL --broadcast --slow --skip-simulation --gas-estimate-multiplier 110 --account deployer
```

Replace `--account deployer` with your signer's flags, for example `--ledger --sender $SENDER`.
The environment from step 4 still holds the approved values.

Sepolia runs the Glamsterdam rules. Foundry 1.7.1 simulates the Osaka rules and sets the gas limit
from that simulation, which runs out under Glamsterdam's state gas. Both Sepolia deployments of
this contract went through with `--slow --skip-simulation --gas-estimate-multiplier 110`, as their
records show ([v1](../deployments/sepolia-v1.json), [v2](../deployments/sepolia-v2.json)). With
these flags the gas limit is the chain's own `eth_estimateGas` plus 10%. They also worked on Anvil
under the Osaka rules, so use them on mainnet too.

After deploying, the script checks that the code at the address is the snapshot's runtime with the
address at byte 489, and that its code hash is the predicted one. It stops with
`RuntimeNotTheReviewedOne` or `CodeHashMismatch` otherwise. With `--skip-simulation` these checks
read Forge's own execution of the transaction, so step 6 reads the chain.

### From a Safe

The Safe makes one plain call to the CREATE2 deployer, with the salt and then the init code as
data. Print the data:

```bash
forge script script/Deploy.s.sol --sig "deployData(bytes32)" $SALT --json | jq -r '.returns."0".value'
```

It is 1,126 bytes: the 32-byte salt, then the 1,094-byte init code. Build the Safe transaction in
the Safe{Wallet} Transaction Builder with custom data:

| Field | Value |
| --- | --- |
| To | `0x4e59b44847b379578588920cA78FbF26c0B4956C` |
| Value | 0 |
| Operation | CALL |
| Data | The output above |
| `safeTxGas` and `gasPrice` | 0, both |

Run the dry run of step 4 first. The script makes every check, and the address of the sending
account does not change the result. Before signing, each signer checks the target, the operation,
the value and the data. Copy the data from the Safe screen and hash it with `cast keccak`. For the
current build and salt it is `0xffbdbd8d84cf76995fd6c83da7dd701427d9daa4d23f7a8f86f44724169838eb`.
Then run step 6.

`safeTxGas` and `gasPrice` are fields of the Safe transaction the signers sign, not the fee of the
Ethereum transaction that carries it. With both at zero, a failed call to the CREATE2 deployer
reverts the whole Ethereum transaction, in a Safe of version 1.3.0 or later. With either set, or
in an older Safe, the Ethereum transaction can succeed and use the Safe's nonce while the
deployment inside it failed.

CREATE2 derives the address from the data. Data with another salt or another init code deploys at
another address, or fails. A mistake in the data costs gas and leaves the expected address free.

## 6. Check the deployment

Check the mined transaction, then the code. Read everything in this step through the second
endpoint, so the endpoint that sent the transaction does not answer for itself, and check which
chain that endpoint serves first:

```bash
test "$(cast chain-id --rpc-url $SECOND_RPC_URL)" = "$CHAIN_ID" || { echo "wrong chain: stop"; false; }
```

### The transaction, sent from a key

Forge records the transaction hash in `broadcast/Deploy.s.sol/$CHAIN_ID/run-latest.json`.

```bash
TX=$(jq -r '.receipts[0].transactionHash' broadcast/Deploy.s.sol/$CHAIN_ID/run-latest.json)
cast receipt $TX --rpc-url $SECOND_RPC_URL
cast tx $TX input --rpc-url $SECOND_RPC_URL | cast keccak
```

The receipt's `status` must be 1, its `to` the CREATE2 deployer and its `from` your account. The
last command hashes the data the transaction carried. It must print the hash step 5 gives for the
Safe's data, since a key sends the same bytes. Take the receipt's `blockNumber` as `BLOCK`.

If the contract was at the address before you sent anything, you have no transaction of your own
to check. Find the transaction that created the contract on a block explorer and take its hash
as `TX`. Check it the same way, sent from a key, from a Safe or through another contract, except
that its sender is whoever sent it. Record that sender with the transaction.

### The transaction, sent from a Safe

Take the transaction hash from Safe{Wallet} as `TX`, and the Safe's address as `SAFE`. The
receipt of a Safe's transaction does not show the deployment the way a key's does. Its `to` is the
Safe, or a relayer's contract, never the CREATE2 deployer. And its `status` can be 1 when the call
inside failed: if the Safe transaction was signed with `safeTxGas` or `gasPrice` above zero, or
if the Safe is older than version 1.3.0. So check the Safe's own record of the call:

```bash
cast receipt $TX --rpc-url $SECOND_RPC_URL --json | jq '.status, (.logs[] | select(.address | ascii_downcase == ($safe | ascii_downcase)) | {topics, data})' --arg safe $SAFE
```

1. `status` is `"0x1"`.
2. The Safe emitted `ExecutionSuccess`: one of its logs has the first topic
   `0x442e715f626346e8c54381002da614f62bee8d27386535b2521ec8540898556e`. No log of the Safe has
   the first topic `0x23428b18acfb3ea64b08dc0c1d296ea9c09702c09083ca5272e64d115b687d23`, which
   is `ExecutionFailure`.
3. That `ExecutionSuccess` log carries the hash of the Safe transaction the signers approved. A
   Safe of version 1.4.0 or later has it as the log's second topic. A Safe of version 1.1.0 to
   1.3.0 has no second topic there, and the hash is the first 32 bytes of the log's data.
   `cast call $SAFE "VERSION()(string)" --rpc-url $SECOND_RPC_URL` prints the version. Compute
   that hash from the approved fields, with `DATA` the data of step 5 and `NONCE` the Safe's
   nonce before the transaction, and compare. The command has zero for
   `safeTxGas`, `baseGas` and `gasPrice`, and the zero address for the gas token and the refund
   receiver. The hash covers all five, so if the signers approved another value for any of them,
   put that value in its place:

   ```bash
   cast call $SAFE "getTransactionHash(address,uint256,bytes,uint8,uint256,uint256,uint256,address,address,uint256)(bytes32)" 0x4e59b44847b379578588920cA78FbF26c0B4956C 0 $DATA 0 0 0 0 0x0000000000000000000000000000000000000000 0x0000000000000000000000000000000000000000 $NONCE --rpc-url $SECOND_RPC_URL
   ```

The CREATE2 deployer reverts when it creates nothing, and a Safe emits `ExecutionSuccess` only
when its call succeeded. So an `ExecutionSuccess` for this exact Safe transaction means this
transaction created the contract. Take the receipt's `blockNumber` as `BLOCK`. A Safe of version
1.0.0 emits no `ExecutionSuccess`, so check a deployment sent from one by its trace, as in
[the next section](#the-transaction-sent-through-another-contract).

### The transaction, sent through another contract

A transaction can reach the CREATE2 deployer through a contract that is no Safe, such as a
batching contract. Neither check above reads such a transaction. Read its receipt, then replay
it and read its calls:

```bash
cast receipt $TX --rpc-url $SECOND_RPC_URL
cast run $TX --rpc-url $SECOND_RPC_URL
```

The second command needs an endpoint that serves past state. The receipt's `status` must be 1. The
trace must show the CREATE2 deployer, `0x4e59b44847b379578588920cA78FbF26c0B4956C`, creating a
contract at `APPROVED_ADDRESS`. Read outward from that creation: the creation, the deployer's
call and every call or creation that encloses them, up to the transaction's own, must have
succeeded. A call that fails undoes everything inside it, and that includes a creation whose own
call succeeded. So a batching contract that lets a call fail can show a creation that did not
last, while the receipt's `status` is 1. The checks of the code below can miss that: if another
transaction creates the contract later in the same block, they pass, and the record names the
wrong transaction. The address follows from the deployer, the salt and the init code alone, so a
creation there by that deployer used the approved salt and init code. Take the receipt's
`blockNumber` as `BLOCK`.

### The code

```bash
test "$(cast code $APPROVED_ADDRESS --block $((BLOCK - 1)) --rpc-url $SECOND_RPC_URL)" = "0x" || { echo "the address held code before this block: stop"; false; }
forge script script/Deploy.s.sol --sig "check(bytes32)" $SALT --rpc-url $SECOND_RPC_URL
test "$(cast codehash $APPROVED_ADDRESS --block $BLOCK --rpc-url $SECOND_RPC_URL)" = "$APPROVED_CODE_HASH" || { echo "code hash differs: stop"; false; }
```

The first line shows that the address held no code one block earlier, so the contract was created
in `BLOCK`. `check` reads the code at the predicted address and makes the same checks as step 5.
It prints the chain ID, the address and the code hash, and stops with `NotDeployed`,
`RuntimeNotTheReviewedOne` or `CodeHashMismatch` when the chain holds something else. The last
line compares the code hash at `BLOCK` with the approved one. Record the block's hash with its
number: `cast block $BLOCK --field hash --rpc-url $SECOND_RPC_URL`.

### When your transaction created nothing

A receipt with `status` 0, or a Safe's `ExecutionFailure`, deployed nothing. The same holds for a
transaction checked by its trace, if the trace shows no creation that lasted, even when its
receipt's `status` is 1. One cause is that someone deployed the same salt and build after your dry
run and before your transaction. The CREATE2 deployer then fails, since the address already holds
code. Run `check(bytes32)`. If it passes, the contract is in place and nothing more
needs to be sent. Correct code at the address does not show that your transaction put it there.
Find the transaction that created it on a block explorer, and record that transaction, its block
and its sender, with your own transaction's hash as a note. If `check(bytes32)` stops with
`NotDeployed`, read your transaction's trace and find the cause before you send again.

## 7. Verify the source

Sourcify and Blockscout need no API key. On Sepolia:

```bash
forge verify-contract --chain 11155111 --verifier sourcify $APPROVED_ADDRESS src/Approvals.sol:Approvals
forge verify-contract --chain 11155111 --verifier blockscout --verifier-url https://eth-sepolia.blockscout.com/api/ $APPROVED_ADDRESS src/Approvals.sol:Approvals
```

On mainnet, use `--chain 1` and, for Blockscout, `--verifier-url https://eth.blockscout.com/api/`.
The contract has no constructor arguments, so no `--constructor-args` flag is needed. The build
keeps the compiler's IPFS metadata hash, so Sourcify can report an exact match.

Etherscan needs an API key, set as `ETHERSCAN_API_KEY`, with `--verifier etherscan`. Without one,
record Etherscan as not verified.

## 8. Record it

Write the deployment record, `deployments/NETWORK-v2.json`, in the format
[`deployments/README.md`](../deployments/README.md) gives, and add the network to
[deployments.md](deployments.md). Write what you did, not what the steps say: which endpoint
each check read through, whether there was a release record, and any step you did not run. On
Sepolia, write the Transaction Builder files for the deployed address and commit them with the
record:

```bash
python tools/make_tx_builder.py --address $APPROVED_ADDRESS
```

`python tools/check_addresses.py` then reads five documents: `docs/deploying.md`,
`docs/deployments.md`, `TESTING.md`, `README.md` and `deployments/README.md`. They must give
this build's address and hashes. Every other address or 32-byte value in them must be one the
check knows: a value of the build, an example, or a value in a record under `deployments/`. It
reads no other file, and it cannot tell whether a value sits in the right sentence.

## Mainnet checklist

The 6529 owner sends the mainnet deployment himself, from his own key or his own Safe.
Nobody else sends the transaction or holds the signer. Before sending:

1. The 6529 owner's release record for mainnet names the tag, its full commit hash, chain ID `1`,
   the salt name and the expected address, init code hash and code hash. It agrees with
   `docs/deployments.md` at the tag on GitHub and with the Sepolia record of the same tag.
2. Someone other than the author of the last change has compared the tag's source, tests, checkers
   and workflows with the last reviewed commit. Passing checks show that the tag is consistent
   with itself. They do not show that anyone reviewed what changed.
3. The 6529 chain's rules say which calls count as a wallet's approval, from the code facts each
   record carries. Deploying earlier is harmless, since anyone can deploy the same code at the
   same address, but a chain release must not list the contract before its rules say that.
4. The address and code hash equal the values the 6529 chain's mainnet configuration pins.
5. The Sepolia deployment of the same tag passed steps 6 and 7 and is recorded.
6. Step 1 passes on the machine that sends: the recorded commit, no local changes, the pinned
   libraries, the snapshots, `tools/check_addresses.py` and `DeployTest`.
7. Step 3 passes: the build gives the record's init code hash, address and code hash.
8. `cast chain-id --rpc-url $RPC_URL` prints `1`, and `APPROVALS_CHAIN_ID` is `1`.
9. `cast codehash 0x4e59b44847b379578588920cA78FbF26c0B4956C --rpc-url $RPC_URL` prints
   `0x2fa86add0aed31f33a762c9d88e807c475bd51d0f52bd0955754b2608f7e4989`, the deployer's canonical
   code hash.
10. `cast code $APPROVED_ADDRESS --rpc-url $RPC_URL` prints `0x`. If it prints code, someone has
    already deployed the same salt and build. Run `check(bytes32)`: if it passes, the contract is
    in place, nothing needs to be sent, and the record names that transaction.
11. The dry run of step 4 passes with all four approved values and prints the expected address and
    code hash.
12. The signer is the 6529 owner's hardware wallet or Safe, and the sending account holds enough
    ether for the gas limit at the maximum fee.
13. From a Safe, every signer has checked the target, operation CALL, value 0, `safeTxGas` 0,
    `gasPrice` 0 and the data's hash.

After sending, run steps 6 to 8. The mainnet record holds:

- the chain ID, the contract address and its code hash;
- the init code hash, the salt and its name, and the tagged commit;
- the release record it was approved by;
- the sender, and whether it was a key or a Safe, with the Safe's threshold;
- the transaction hash, the block number, the block hash and the gas used;
- the four approved values and the Forge command, as run;
- the results of `check(bytes32)` and `cast codehash` through the second endpoint, with the block;
- the source verification on Sourcify, Blockscout and Etherscan.

The block number is the first block that can hold an approval.

[^salt]: One salt name gives a build the same address and code hash on every chain. The Sepolia
    deployment then carries the exact pair mainnet pins, and apps, wallets and the 6529 chain's
    configuration hold one pair. The cost is that an address in test material is also the live
    mainnet address of that build; [TESTING.md](../TESTING.md) tells testers to check their
    network. The repository does not use a salt name per network. With the current build,
    `6529chain.approvals.sepolia.v2` would give `0xBc9B9Fe234f9FAbdFB5bda3437d06336d4E2a142` and
    `6529chain.approvals.mainnet.v2` would give `0x1D6962DD78857f4a30e31C8971e1FCD2ace25eAE`.
