# Deployment records

Each deployment of 6529 Approvals has one record here, a JSON file named after the network and the
version in the salt name: `sepolia-v2.json` and `mainnet-v2.json` for the build whose salt name is
`6529chain.approvals.v2`. Sepolia has two records: [`sepolia-v2.json`](sepolia-v2.json), the
current build, and [`sepolia-v1.json`](sepolia-v1.json), version 1, kept as history. Mainnet has
none: the contract is not deployed there ([docs/deployments.md](../docs/deployments.md)).

The operator writes the record in step 8 of [docs/deploying.md](../docs/deploying.md) and commits
it with the Transaction Builder files and the update to `docs/deployments.md`. Keep what the
operator wrote. Add a later fact, such as an Etherscan verification, as a new field in a commit of
its own, with its date.

## What a record holds

A record holds two kinds of fact. Chain facts, such as the address, the code hash, the transaction
and the block, anyone can check against the chain. Process facts, such as the approved values, the
command and the checks run, are the operator's statement, and the chain cannot confirm them. The
`$comment` says so.

| Field | Holds |
| --- | --- |
| `$comment` | Which deployment this is, who wrote the record and when, and that process facts are the operator's statement |
| `chainId`, `chain` | The chain ID and its name |
| `contract` | The repository, the tag and its commit, the compiler and its settings, the init code hash, the runtime hash with the address zeroed, and the runtime length, as `test/snapshots/Approvals.code.json` gives them at the tag |
| `address` | The contract address, in EIP-55 mixed case |
| `codeHash` | `extcodehash` of the address, the value the 6529 chain pins with it |
| `deployment.factory` | The CREATE2 deployer, `0x4e59b44847b379578588920cA78FbF26c0B4956C` |
| `deployment.salt`, `deployment.saltName` | The salt and the name it is the Keccak-256 hash of |
| `deployment.releaseRecord` | Where the approved values came from: the GitHub release of the tag, by its link, or a sentence that says there was none |
| `deployment.predictedAddress`, `deployment.predictedCodeHash` | What the dry run of step 4 printed before sending |
| `deployment.sender` | The account that sent the transaction, and whether it is a key or a Safe, with the Safe's threshold |
| `deployment.approvals` | The four `APPROVALS_*` values, as set |
| `deployment.forge` | The Forge version and the command, without signer secrets |
| `deployment.transaction`, `deployment.block`, `deployment.blockHash`, `deployment.gasUsed` | From the receipt |
| `deployment.checkedAfter` | What `check(bytes32)` and `cast codehash` printed, through which kind of endpoint, at which block |
| `deployment.sourceVerification` | The result on Sourcify, Blockscout and Etherscan, or "not verified" |
| `deployment.notes` | Anything else the operator saw or did not do, such as a step of the guide that was not run, or a failed transaction of their own when someone else deployed the same salt and build first |
| `testCalls` | Optional. Approvals the operator sent to a test deployment, read back from the chain |

With no tag, `contract.tag` is null and `contract.tagCommit` is the commit that was built. The two
Sepolia records name commits of the development record, which is not published: see
[docs/security/reviews.md](../docs/security/reviews.md).

For each call, `testCalls` holds the wallet, inputs, `changeId`, transaction, block, log index,
topics, data, code facts, mapping root, slot, stored word, what `approved` returns, and gas used.
`python tools/live_check.py` compares them with the chain.

The Sepolia v2 record also has `safeTests` for 24 December 2026. It lists the test Safes,
their owners, thresholds and creation transactions, the simulation results and the two
transactions that reverted. Match each reverted transaction to the successful call in
`testCalls.calls` by `safeTxHash`. The Ethereum transaction hashes differ.

The top-level `sourceVerification` field gives the later results and their date.
`deployment.sourceVerification` keeps the results at deployment.

## Format

The values below are placeholders, apart from the compiler settings, the runtime length, the
factory and the salt, which are the current build's. Every hash and address is written in full, as
hex with `0x`.

```json
{
  "$comment": "Deployment record of 6529 Approvals, version 2, on Sepolia, written by the operator on YYYY-MM-DD. Chain facts can be checked against Sepolia; process facts are the operator's statement. docs/deployments.md describes the deployment.",
  "chainId": 11155111,
  "chain": "Sepolia",
  "contract": {
    "repository": "6529-Collections/6529chain-approvals",
    "tag": "TAG",
    "tagCommit": "FULL COMMIT HASH",
    "compiler": "0.8.37+commit.f401782d",
    "evmVersion": "cancun",
    "optimizerRuns": 200,
    "initCodeHash": "0x...",
    "runtimeHashWithSelfZeroed": "0x...",
    "runtimeBytes": 1051
  },
  "address": "0x...",
  "codeHash": "0x...",
  "deployment": {
    "factory": "0x4e59b44847b379578588920cA78FbF26c0B4956C",
    "salt": "0x66761a969285b0fe364b1b24a5abae9786a167a47ef141167c8f774b183b98a0",
    "saltName": "6529chain.approvals.v2",
    "releaseRecord": "https://github.com/6529-Collections/6529chain-approvals/releases/tag/TAG",
    "predictedAddress": "0x...",
    "predictedCodeHash": "0x...",
    "sender": {
      "address": "0x...",
      "kind": "key, or Safe vX.Y.Z with threshold N of M"
    },
    "approvals": {
      "APPROVALS_SALT": "0x...",
      "APPROVALS_CHAIN_ID": "11155111",
      "APPROVALS_EXPECTED_ADDRESS": "0x...",
      "APPROVALS_EXPECTED_INIT_CODE_HASH": "0x..."
    },
    "forge": {
      "version": "1.7.1",
      "command": "forge script script/Deploy.s.sol --rpc-url <Sepolia RPC> --broadcast --slow --skip-simulation --gas-estimate-multiplier 110 <signer flags>"
    },
    "transaction": "0x...",
    "block": 0,
    "blockHash": "0x...",
    "gasUsed": 0,
    "checkedAfter": "check(bytes32) passed through a second endpoint at block N and printed the code hash above; cast codehash at block N printed the same.",
    "sourceVerification": {
      "sourcify": "exact match",
      "blockscout": "verified",
      "etherscan": "not verified"
    },
    "notes": ""
  }
}
```

For a deployment from a Safe, `deployment.forge.command` names the `deployData(bytes32)` call that
printed the data, and `deployment.sender` is the Safe. `deployment.checkedAfter` gives the Safe
transaction hash of the `ExecutionSuccess` event with the checks of step 6.
