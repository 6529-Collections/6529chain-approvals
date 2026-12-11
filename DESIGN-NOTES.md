# Design notes

`Approvals` records a call from any caller, with two facts about the caller's code, and leaves it
to the 6529 chain to say which calls count. These notes give the reason for each choice in the
code, then how an earlier draft differs. Where the code and an earlier text of the design differ,
the code is the design.

## What the contract records

- **Any caller is recorded.** The contract records an approval from any caller, under the caller's
  own address. Its own checks refuse a delegatecall, a zero argument and a repeat. It also
  refuses a call that sends ether, a call to no function of its own and arguments that do not
  decode. An earlier draft had the contract refuse a caller with no code and a caller whose code
  is an EIP-7702 delegation.
  The contract cannot change, so that refusal would have shut out EIP-7702 accounts for good,
  however many Ethereum accounts become EIP-7702 accounts. Which callers count is now the chain's
  rule, which a rule version can change.
- **The caller's code facts are recorded.** The chain's rule turns on what the caller was at the
  moment of the call. It can be a contract wallet such as a Safe, a key wallet, a contract inside
  its constructor, or an EIP-7702 account. An address can gain or drop a delegation in any block,
  and a contract has no code until its constructor returns, so the answer can differ from one call
  of an address to the next. The contract reads the caller's code during the call, and puts what
  it reads in the event's data and in the stored word. The first version recorded only the
  address, so a reader had to learn the caller's code at the approval's block some other way.
- **The facts are the code's length and its first three bytes.** Together they are
  `callerCodeFacts`, a `uint56`: `(length << 24) | firstThreeBytes`. The bytes are zeros where the
  code is shorter than three bytes, and the whole is zero when the caller has no code. That is
  enough to tell apart no code, an EIP-7702 delegation and a known wallet's proxy without storing
  the whole code hash. A delegation is 23 bytes that begin `0xef0100`. A Safe v1.4.1 proxy is 171
  bytes that begin `0x608060`. The facts and the block number fit one storage word, so a call
  still makes one storage write. The facts do not identify the code: two contracts can share a
  length and first three bytes, and every EIP-7702 account shows the same facts whatever code it
  delegates to. A code hash would name the exact code and, for an EIP-7702 account, its delegate.
  It does not fit the word beside the block number.
- **Two mappings.** `withCode`, at slot 0, holds the calls a wallet made while it had code.
  `withoutCode`, at slot 1, holds the calls it made while it had none. A wallet records each id at
  most once in each, and a repeat in the same state reverts with `AlreadyApproved`. With one
  mapping, a call made without code would use up the id. A contract that called from its
  constructor, or a key wallet that later became an EIP-7702 account, could not record that id
  again once it had code. Under the proposed rule a call made without code never counts, so the
  wallet could never approve that action. With two mappings, a wallet that called while it had no
  code can call again once it has code, and the other way round. A call made without code still
  writes a word, so every event costs its sender a fresh storage slot.
- **`approved` reads only the record made with code.** It returns the block number in the low 64
  bits of the `withCode` word, or zero. The function keeps the first version's signature, which
  has room for one answer, and gives the answer for the record that can count under the proposed
  rule. A call made without code is in the event and under slot 1. The facts of a call made with
  code are in the event and in bits 64 to 119 of the word. A reader that needs either reads the
  event or proves the word.
- **Which calls count stays out of the contract.** The contract records what the caller was, and
  the chain decides. The proposed first rule is in STUDY.md, "Who can call, and which approvals
  count". A call made with a contract's code counts as a contract wallet's, when the wallet also
  had code at a block before the approval's. A call made by an EIP-7702 account does not count:
  a later rule version can count it, after an opt-in on the chain. A call made without code never
  counts. The rule is proposed and not adopted yet, and the chain's reader is being built against
  this version.
- **Zero arguments of kind 1.** For kind 1 the id is `keccak256(txId || signersHash)`, which is
  never zero in practice, so a check that the id is not zero would do nothing. The contract
  refuses a zero `txId` or a zero `signersHash` instead. Neither is zero for a real transaction,
  so no valid approval is refused, and a blank field is caught.
- **The wallet is not asked.** The contract does not ask the caller, through ERC-1271, whether it
  approves. Asking would make this contract call untrusted code, and a Safe would need a second
  action to answer. So through a contract that forwards calls for anyone, anyone signs as that
  contract's address: for its own account on the chain and, if the contract is bound into an
  identity, for that identity too. The facts do not tell such a contract from a wallet. The 6529
  owner accepted the limit for the contract's own account, and the app warns before a transfer to
  a contract address that is not a known wallet.

What recording every caller costs:

- Once a rule version reads the event, every caller's events reach the chain's reader, a key
  wallet's included. The first reader, which takes proofs alone, reads none. The event's data
  shows which calls were made without code, so a reader can set those aside without reading Ethereum
  state. Under the Cancun rules a key wallet pays a transaction's 21,000 gas base for each call,
  on top of the call. A contract that approves in a loop pays 26,104 gas an event, measured in
  local Forge under the same rules, so it stays the cheapest flood.
- One Ethereum transaction hidden in a batch must not stand for a key's signature. That rests on
  the chain's rule, which does not count an EIP-7702 account's call. The code does not enforce it.
- A reader that ignored the facts would count a phished key wallet's call. So no 6529 chain
  release may list the contract before the chain's rules carry the caller rule.

Anyone can deploy the contract on any network at any time, since it has no owner and one salt
gives one address on every network. So the gate for mainnet use is the 6529 chain release that
lists the contract and opens contract-wallet signing. The mainnet checklist in
`docs/deploying.md` says so.

## Other choices in the code

1. **Compiler and settings.** Solidity 0.8.37, optimizer on with 200 runs, EVM version cancun, no
   via-IR, as the 6529-provenance repository has them. A reviewer built the first version's
   runtime with 0.8.30 and with EVM versions shanghai to osaka and got the same code apart from
   the metadata. Nobody has repeated that for this version.
2. **Metadata.** CBOR metadata with an IPFS hash (`bytecode_hash = "ipfs"`), so Sourcify and
   Etherscan report an exact source match. The metadata hashes the source text and the compiler
   settings, remappings included, so a comment edit or a new remapping changes the code hash. The
   Safe tests import Safe's sources by relative path for this reason. `test/snapshots/` pins the
   reviewed build, and `.gitattributes` fixes line endings, so a rebuild on any machine gives the
   same code.
3. **How delegatecall is refused.** The contract compares `address(this)` with its own address,
   fixed at deployment. That address is an immutable, which Solidity writes into the runtime at
   bytes 489 to 520. So the deployed code hash depends on the address. Under CREATE2 the address
   depends only on the deployer, the salt and the init code, which does not contain the address,
   so both are known before deployment. `script/Deploy.s.sol` predicts both.
4. **Order of checks.** Delegatecall first, then zero arguments. Then the contract reads the
   caller's code facts, which pick the mapping, and checks for a repeat there.
5. **Error names.** `DelegateCallRefused`, `ZeroArgument`, `AlreadyApproved`, with no arguments.
   A Safe hides them: `execTransaction` drops the inner call's return data.
6. **No return value, no helper views.** The approve functions return nothing. Nothing computes a
   `changeId` or a slot for a caller, nothing returns the facts or reads the `withoutCode`
   mapping, and the kinds are not public constants. Each would add code to review for no use the
   design names.
7. **The block number in 64 bits.** The word holds the block number in bits 0 to 63, and
   `approved` returns a `uint64`. `block.number` fits for longer than Ethereum will exist. A
   record's block number is never zero on Ethereum, because block 0 holds no transactions. On a
   chain where a call could run in block 0, `approved` would return zero for a record made there.
8. **Names.** The contract is `Approvals`, in `src/Approvals.sol`. The mappings are the private
   `withCode` and `withoutCode`. The read function is `approved(address,bytes32,bytes32)`, as in
   the first version, where it was the mapping's own getter.
9. **License.** MIT, as the source's SPDX line says. The SPDX line is part of the source text the
   metadata hashes, so it is fixed with the code.

## How an earlier draft differs

An earlier draft of the design, of 8 November 2026, gave a smaller contract, `Approvals6529`.
It was not adopted. The rows on rate, reading and the window give the chain's design: the
chain does not read approvals yet. Every difference, and why:

| Point | The draft | Here | Why |
| --- | --- | --- | --- |
| Functions | One, `approve(bytes32 changeId)` | Three, one for each kind | Owners shown a bare hash could approve an authorization of validator keys believing it a transfer; a wallet decodes a function's name |
| What is approved | The txId itself | `keccak256(txId \|\| signersHash)`, hashed with the kind | With the txId alone, whoever includes the transaction could swap one approving member for another, so one txId would have several valid signer lists |
| Network | Not an argument; bound only through the txId | `networkId` argument, topic and storage key | One contract serves every 6529 network, each skips the others' events without reading state, and the network is on the owners' screen |
| Event | `Approved(address indexed approver, bytes32 indexed changeId)`, three topics | `Approved(address indexed wallet, bytes32 indexed networkId, bytes32 indexed changeId, uint56 callerCodeFacts)`, four topics and 32 bytes of data | The topic follows from the network argument, and the data says what the caller was. The first topic differs, so they are different events |
| Stored value | `bool` true | The Ethereum block number, with the caller's code facts above it when the caller had code | Still one storage write. A later rule can read an approval's age, and what the caller was, from the one slot proof |
| Storage slot | `keccak256(changeId \|\| keccak256(approver \|\| 0))` | `keccak256(changeId \|\| keccak256(networkId \|\| keccak256(wallet \|\| root)))`, with root 0 for a call made with code and 1 for one made without | Follows from the network key and the two mappings |
| A repeat | Allowed: sets true again and emits again | Reverts, within the same state | Every event then writes a fresh slot, which is what prices a flood |
| Who may call | Anyone; the chain keeps callers with code at the day's cutoff block, and EIP-7702 accounts that opted in on the chain | Anyone; the contract records what the caller was at the call, and the chain decides which count | The draft's split, kept: the contract records, the chain decides. The call itself now says what the caller was, where the draft looked at a later block |
| Zero arguments | Not checked | Refused | A blank field is caught |
| Delegatecall | `require(address(this) == self, "no delegatecall")` | The same test, with a custom error | Same rule |
| Rate | No limit in the contract; the chain capped 16 an approver a day and 4,096 a day | No limit in the contract. The first reader takes proofs, at their senders' cost. For events, the design so far keeps 4 live entries a wallet for 7 days, a share of 8 events a block and a known-address rule | The contract sets no pace; the caps are the chain's own |
| How the chain reads | Once a day, in the daily Ethereum input | By proof of the stored word, in the first reader as proposed. A later rule version also reads the event, every block, through the chain's Ethereum input | The chain's design replaced the daily input |
| Window | A transaction with an approval may run 7 days | The ordinary 1-day window, `notBefore` up to 6 days ahead | An approved transaction keeps the window every transaction has |
| Deployment | One address on every network through the deterministic deployment proxy | CREATE2 with a named salt, so one address on every network; a chain release lists the address with its code hash | `docs/deploying.md` |
| Safe link | The contract could serve a registry that links a Safe to an identity | There is no such registry | That design was withdrawn, and nothing here is built from it |

## Measured, against the design's estimates

The design estimates about 27,000 gas for the call alone, and uses 25,000 gas as the floor of a
flood. In local Forge under the Cancun rules, one cold call from a contract wallet measures 28,386
to 28,565 gas. That is the design's sum plus the dispatcher, the delegatecall check, the read of
the caller's code and the event's 32 bytes of data. `approveTransaction` costs 518 gas more than
in the first version, 28,565 against 28,047. A flood batched in one contract pays 26,104 gas an
event, loop included, so the floor holds under those rules. `docs/gas.md` has the figures, and
each network's own.
