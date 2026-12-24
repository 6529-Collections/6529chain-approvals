# Deployments

6529 Approvals runs on Sepolia, for testing. The current build, version 2, is there since 10
December 2026. Version 1 is there since 30 November 2026 and stays as history. Neither is deployed
on Ethereum mainnet, and the 6529 chain reads no approvals from Ethereum yet.

The commits named here belong to the development record, which is not published: see
[the reviews page](security/reviews.md).

## Where the current build goes

The current build deploys to the address below on every chain where the CREATE2 deployer
`0x4e59b44847b379578588920cA78FbF26c0B4956C` has its canonical code. It uses one salt name on
every network, so Sepolia and Ethereum mainnet get the same address and code hash. Anyone can
compute these values from the source with step 3 of
[deploying.md](deploying.md#3-compare-your-build-with-the-record).

| | |
| --- | --- |
| Build | `src/Approvals.sol` with the settings in `foundry.toml`, as [`test/snapshots/Approvals.code.json`](../test/snapshots/Approvals.code.json) records it |
| Init code hash | `0x0215b564ccdaa5cb5c6be4f4b2e5035e5ce135d1b8e3f4f8ff13f02c9f2e6e0d` |
| Salt | `keccak256("6529chain.approvals.v2")`, `0x66761a969285b0fe364b1b24a5abae9786a167a47ef141167c8f774b183b98a0` |
| Address | `0x9636A7BD8Fa653d9CB1A718B7CccEeb97215603e` |
| Code hash | `0xe0bc0d94e4ca9c5759bde20769e2f010fdf3577258b778dd1d5c69d89657dcff` |
| Sepolia | Deployed at block 12,310,538; see below |
| Ethereum mainnet | Not deployed |

At a release tag, this table is the published copy of these values. An operator reads it on GitHub
at the tag and checks it against the release record before deploying.

A change to the source, the compiler or its settings changes the init code, and so the address and
the code hash. Three checks then fail until the copies are brought up to date:
`test/Deploy.t.sol` until its constants are, `python tools/check_addresses.py` until the documents
are, and `python tools/make_tx_builder.py --check` until the Transaction Builder files are.

Each deployment adds a record to [`deployments/`](../deployments/README.md) and a section here
with the chain, the address, the code hash, the transaction, the block, and the source
verification on Sourcify, Blockscout and Etherscan.

## Sepolia, version 2

| | |
| --- | --- |
| Chain | Sepolia, chain ID 11155111 |
| Address | [`0x9636A7BD8Fa653d9CB1A718B7CccEeb97215603e`](https://eth-sepolia.blockscout.com/address/0x9636A7BD8Fa653d9CB1A718B7CccEeb97215603e) |
| Code hash | `0xe0bc0d94e4ca9c5759bde20769e2f010fdf3577258b778dd1d5c69d89657dcff`, 1,051 bytes, the build of commit `ae330e0` |
| Transaction | [`0x1e58ed2af8f184dc397b5955f8fc147b9546d54f2cc958602997070989b69fc7`](https://eth-sepolia.blockscout.com/tx/0x1e58ed2af8f184dc397b5955f8fc147b9546d54f2cc958602997070989b69fc7), through the CREATE2 deployer with the one salt |
| Block | 12,310,538, 10 December 2026 at 18:14 UTC |
| Gas used | 1,836,947, under Sepolia's Glamsterdam rules |
| Deployer | `0x26A3f4505145b5E6164260cc868e50ddd9863697`, a shared 6529 test key with no power over the contract, which has no owner |
| Source verification | On 24 December 2026, [Sourcify](https://sourcify.dev/server/v2/contract/11155111/0x9636A7BD8Fa653d9CB1A718B7CccEeb97215603e) matched the creation and runtime code exactly. [Blockscout](https://eth-sepolia.blockscout.com/address/0x9636A7BD8Fa653d9CB1A718B7CccEeb97215603e?tab=contract) reports full verification. Etherscan remains unverified. |

The record is [`deployments/sepolia-v2.json`](../deployments/sepolia-v2.json). The chain shows the
deployment's inputs and result: the CREATE2 deployer received the salt and the init code, and the
contract is at the address they predict, with the code hash above. A second provider's endpoint
gave the same code hash at that block. How the deployment was run is the operator's statement in
the record. It was not a full run of [deploying.md](deploying.md): there was no release tag and no
release record.

At Sepolia block 12,405,924 on 24 December 2026, `check(bytes32)` through PublicNode and
`cast codehash` through Tenderly returned the code hash above for the v2.0.0 build. The
[record](../deployments/sepolia-v2.json) keeps this check separate from the original deployment.

### Test approvals

The operator sent four approvals on 10 December 2026, to show the event and the stored word on a
real network. They use a test network id and approve nothing on a 6529 network. The record gives
each one's inputs, topics, data, slot and stored word.

| Caller | Function | Block | Event data | Stored under | `approved` returns | Gas used |
| --- | --- | --- | --- | --- | --- | --- |
| A key wallet, no code | `approveProposal` | 12,310,548 | `0` | slot root 1, calls made without code | 0 | 129,892 |
| A 1-of-1 Safe v1.4.1 | `approveTransaction` | 12,310,550 | `0xab608060` | slot root 0, calls made with code | 12,310,550 | 165,940 |
| The same Safe | `approveValidatorKeys` | 12,310,551 | `0xab608060` | slot root 0 | 12,310,551 | 165,222 |
| The same Safe | `approveProposal` | 12,310,552 | `0xab608060` | slot root 0 | 12,310,552 | 165,244 |

`0xab608060` is the Safe proxy's code facts: 171 bytes of code (`0xab`) that begin `0x608060`. The
gas figures are whole transactions under Sepolia's Glamsterdam rules; a Safe's includes the Safe's
own execution. [gas.md](gas.md) compares them with mainnet's rules.

### Safe thresholds on 24 December 2026

Three Safe v1.4.1 wallets each called all three functions with the
[example inputs](../testing/transaction-builder/). Each successful call used exactly the threshold
number of signatures. For each approval, the event named the Safe and `approved` returned the block
number below. Each block number links to the transaction.

| Safe | `approveTransaction` | `approveValidatorKeys` | `approveProposal` | `approveTransaction` with one signature missing |
| --- | --- | --- | --- | --- |
| [1-of-3](https://eth-sepolia.blockscout.com/address/0xdeb567B2B90961A3B27556D49f55373bfE1281d4) | [12,405,820](https://eth-sepolia.blockscout.com/tx/0xe2f471db2af3b14a48913fbc811aa9fe2c8d6c8b88fab02439d394acf63f93b2) | [12,405,821](https://eth-sepolia.blockscout.com/tx/0x1a5fc1ce798834538187a3d5d4a5563194afc3fb5dcfa548ccf7936eb723a731) | [12,405,822](https://eth-sepolia.blockscout.com/tx/0x2eb2caa1fe92e99a788112adfda721c9d464609897876d19eed4bdce73e602dd) | Simulation only |
| [2-of-3](https://eth-sepolia.blockscout.com/address/0xBB11e6aCb5B58BdfBB946963971a9912e0719056) | [12,405,858](https://eth-sepolia.blockscout.com/tx/0xc07dcd777722057dab4a05995341a45f774417afa937e328806f23e141aa2679) | [12,405,860](https://eth-sepolia.blockscout.com/tx/0x288d6602d25851a547a9f63abc59a9af32f7ecc84a88ff1eaba6b1e3ba3fa97f) | [12,405,861](https://eth-sepolia.blockscout.com/tx/0x3b516f41ef91a52aeb03f9ff78bb0a4273b58c49ff92fafe8c12e2cd0ba5618a) | [12,405,856](https://eth-sepolia.blockscout.com/tx/0xd482e3aac3f905acf8be855e6ec6aee6c2dd93a0e047a03c3509cb5324056b4f) |
| [3-of-5](https://eth-sepolia.blockscout.com/address/0x5DB60df5621E633590368111c0385112D27652ab) | [12,405,863](https://eth-sepolia.blockscout.com/tx/0xd5552452d5af5936def8385f75e6d2ff0c37013c6b738116141fb05837a19392) | [12,405,864](https://eth-sepolia.blockscout.com/tx/0x0dc540e2eeefd047074ddb749eaeb0660a8af006fa448d924572a31b702cfdfc) | [12,405,865](https://eth-sepolia.blockscout.com/tx/0x3fc8b9a33474da93961d827a24f7ac7619775ee8e0fb6f00714181d7a4daa6bb) | [12,405,862](https://eth-sepolia.blockscout.com/tx/0xa17b8fc54055b8360db90d373e465ef2c0ed3ae506ecce0a34e2f68aa4865ff6) |

Each of the three owners signed once for the 1-of-3 Safe. Each possible pair signed once for the
2-of-3 Safe. The same three owners signed all three calls for the 3-of-5 Safe.

With one signature missing, each Safe rejected each of the three calls in simulation with
`GS020`. The two transactions sent below threshold reverted on Sepolia. Neither emitted a log
or recorded an approval. Each Safe's nonce stayed at zero. The same Safe transaction then
succeeded with the missing signature. The [record](../deployments/sepolia-v2.json) gives the
Safe transaction hashes and signers for both attempts.

## Sepolia, version 1

Version 1 recorded the caller's address and nothing about its code. It stays on Sepolia, and
nothing reads it. A reader of version 2 skips its event, whose first topic is
`0xbd9189285dd46303d473d615ccdbe081a34d3524861c59e294f002a06cb5c889`.

| | |
| --- | --- |
| Address | [`0x9B34487efDC7796998AB13635B832dD83b2b6b5E`](https://eth-sepolia.blockscout.com/address/0x9B34487efDC7796998AB13635B832dD83b2b6b5E) |
| Salt | `keccak256("6529chain.approvals.v1")`, `0x363db74f6e91fe1984d3479730e3f0b467970ff839e60b50e66052dbc31638b4` |
| Init code hash | `0xd4d3c76e634f4283d8870dec815762b6710ae8072a18deff3b4daaa031c29cef` |
| Code hash | `0xb234e1d2ac22b530bd2e7a937b02ce58ca99990d349bb12613c6a642bfd4ccb4`, 959 bytes, the build of commit `a56e2b7` |
| Transaction | [`0x413869b4f2d99c523c1fc200b36407d5598db737f84a207abf01701a3c4b1ab4`](https://eth-sepolia.blockscout.com/tx/0x413869b4f2d99c523c1fc200b36407d5598db737f84a207abf01701a3c4b1ab4) |
| Block | 12,242,969, 30 November 2026 at 10:34 UTC |
| Gas used | 1,694,720, under Sepolia's Glamsterdam rules |

The record is [`deployments/sepolia-v1.json`](../deployments/sepolia-v1.json).
