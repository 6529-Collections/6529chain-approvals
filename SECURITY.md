# Security

`Approvals` cannot be paid by a call and cannot send ether. It has no payable function, no
`receive` and no `fallback`, and its runtime code has no `CALL`, `CALLCODE`, `DELEGATECALL`,
`STATICCALL`, `CREATE`, `CREATE2` or `SELFDESTRUCT`. It asks nobody for a token approval. Ether
can still be forced into its address by a `SELFDESTRUCT` or as a block reward; nothing reads it
and nothing can move it out. The contract reads one thing from another account: the caller's
code, with `EXTCODESIZE` and `EXTCODECOPY`, which run none of it.

What it protects is the record. Every approval it holds was made by the address it names, and
carries two facts about that address's code as it was during the call: its length and its first
three bytes. No approval is ever changed or deleted. The 6529 chain relies on all three. The
tests, Halmos proofs, Medusa campaign, mutation campaign and Slither triage in
[docs/testing.md](docs/testing.md) check them.

It has had independent reviews in this repository, listed with their findings and what became of
each in [docs/security/reviews.md](docs/security/reviews.md). It has had no external audit.

## Report a vulnerability

Do not open a public issue for a vulnerability. Report it privately, by either route:

- GitHub's private vulnerability reporting, from the repository's Security tab;
- a direct message to the 6529 owner's profile on 6529.io.

Keep the details out of public channels. Include the file and function, the impact and what it
needs, a proof of concept where you can, and the commit you tested. Never include private keys or
other secrets.

In scope: `src/`, `script/`, the vectors in `test/fixtures/`, and the CI workflows.

## What the caller's code facts show

Each call records `callerCodeFacts`, the length of the caller's code and its first three bytes, in
the event's data. For a caller with code, the facts are in the stored word too.

- They are the facts of the immediate caller, `msg.sender`, at the time of the call. They say
  nothing of who started the transaction, or of the caller's code before or after the call.
- A caller can choose its own code, and so its own facts. A contract can be built with the length
  and first three bytes of a Safe proxy. The facts say what the caller was, and do not say who is
  behind it. To know that a caller is a Safe, a reader must check its code hash and its singleton
  in Ethereum's state.
- The facts do not show that a contract wallet's owners signed. A Safe makes the call when its
  owners sign, when one of its modules says so, and when its creator's setup data says so, before
  any owner has signed anything (`test_module_approvesWithoutOwnerSignatures`,
  `test_setup_theCreatorCanHaveTheSafeApprove`). Each leaves the same record.
- Every EIP-7702 account shows the same facts, 23 bytes that begin `0xef0100`, whatever code it
  delegates to. The facts do not say which delegate the account had, and the delegate can change
  in the next transaction. They do not say whether the account's key sent the call or the
  delegate's code did. A contract deployed since the London fork cannot show these facts, because
  EIP-3541 refuses new contract code that begins `0xef`.
- A key wallet and a contract inside its constructor both show no code, so both are recorded with
  facts of zero. Only the transaction's sender tells them apart, and the record does not hold it.
- A record outlives the code that made it. Under EIP-6780 a contract created in a transaction can
  call and destroy itself in that same transaction, and other code can later be deployed at the
  same address with CREATE2. The earlier record stands, with the first code's facts, and the later
  code cannot record that id again (`test_recordStandsWhenOtherCodeTakesTheAddress`).
- A later Ethereum fork can change what `EXTCODESIZE` and `EXTCODECOPY` return. Two public
  proposals would. Under the EOF proposal (EIP-3540), every EOF contract would read as the two
  bytes `0xef00`. A draft instruction, SETDELEGATE (EIP-7819), would let a contract create
  accounts that hold a delegation. This contract cannot change, so a rule that reads the facts
  must name the fork it was written for.
- The chain must not take the facts as proof of a particular wallet implementation beyond what its
  rule says. The proposed rule asks three things of them: no code, an EIP-7702 delegation, or
  other code.
- A record made without code cannot block a later record made with code. The two are in separate
  mappings, and a repeat reverts only within one.

## What it protects, and how

| Threat | What stops it | Limit |
| --- | --- | --- |
| Someone records an approval in another address's name | The word and the event always name `msg.sender`. For the word, Halmos proves it for any caller, value, block environment and prior storage, over calldata up to 260 bytes. For the word and the event together, `tools/prove_runtime.py` proves it on every path of the runtime bytecode, for calldata of any length and any block; fuzz tests with random trailing bytes, environments and caller code also check the event's four topics and its data. `test_exactlyFourFunctions` refuses any fallback, and `test_opcodeAllowlistWithExactCounts` refuses any opcode or count the reviewed code does not have, such as a read of `tx.origin` or the chain id | Calldata longer than 260 bytes and the block gas limit are outside the Halmos proofs, and the long-call fuzz test stops at 4,096 bytes; the bytecode proof covers both, but it is this repository's own tool, not an established prover. These layers catch mistakes; against a deliberate change that also rewrites the tests, the defense is review of the source at the tagged commit and the init code hash in the release record ([docs/testing.md](docs/testing.md)) |
| Someone changes or deletes an approval | No code path writes a set word: a repeat reverts before any write, and the one `SSTORE` is behind that check | None known |
| The caller's code facts are recorded wrongly | Each call reads the caller's code once, with `EXTCODESIZE` and `EXTCODECOPY`, and writes what it reads to the word and the event. `tools/prove_runtime.py` proves the facts on every path that writes, and `testFuzz_codeFactsAreLengthAndFirstThreeBytes` checks them for random code | The facts are a length and three bytes, not a code hash; see above for what they do not show |
| A call a wallet made without code uses up an id before the wallet has code | Calls made without code go to a second mapping, so the wallet can still record the id once with code (`test_constructorThenTheDeployedContract`, `test_keyWalletThenDelegatedAccount`) | A wallet records an id once with code. A later call with code reverts, whatever the wallet's code is by then |
| A Safe transaction sent with the delegatecall operation writes into the Safe's storage | The contract compares its own address with the one fixed at deployment and reverts | A delegatecall to the read function `approved` succeeds; it only reads |
| A key wallet or EIP-7702 account is phished into calling an approve function | Nothing in the contract stops the call: it records the approval, with the caller's code facts. Under the proposed first rule of the chain, a call made without code never counts, and neither does an EIP-7702 account's call. A later rule version can count that one after an opt-in on the chain | The rule is proposed and not adopted yet, and no chain release runs the reader. A reader that ignored the facts would count such a call, so no chain release may list the contract before the chain's rules carry the caller rule |
| A contract that makes calls for anyone is driven to approve | Nothing in the contract. Such a contract has code, as a wallet has, so the facts do not tell them apart. The 6529 owner accepted this limit for the contract's own account | Anyone can sign as that contract's address: for its own account on the chain and, if the contract is bound into an identity, for that identity too |
| A stolen Safe signer or a Safe module approves | Nothing in the contract: it trusts whoever can make the Safe call | Change the Safe's owners or modules; see STUDY.md for how each kind of approval ends |
| A flood of approvals slows the chain's reading | The first reader as proposed takes proofs alone, each paid for by its sender. Every event costs its sender a fresh storage slot: 26,104 gas an event in a batch, measured in local Forge under the Cancun rules | The chain's caps are its own, not this contract's |

## Known limits

- The contract cannot be changed or paused. A flaw found after deployment needs another contract
  at a new address, which every wallet must then learn. Records made on the earlier one stay
  readable there, and the chain's rules say whether a reader counts them. The first version on
  Sepolia is such an earlier contract: a reader of this version skips its events.
- The facts are a length and three bytes of the caller's code. They are not a code hash and do
  not identify the code.
- A record's block number is the low 64 bits of `block.number`. On Ethereum it is never zero,
  because block 0 holds no transactions. On a chain where a call could run in block 0, a record
  made there would read as none, and a caller without code would store an empty word, so its
  call could be made again (`test_blockZero_aRecordCanBeAnEmptyWord`). The same holds in a block
  whose number is a multiple of 2^64. The source's comments say that a word is never zero once
  set and that every event writes a fresh slot. They hold for blocks 1 to 2^64 - 1. They cannot
  be reworded without changing the contract's address, because the compiler's metadata hash
  covers the source text.
- An approval cannot be made again. A wallet records an id once while it has code and once while
  it has none, and every later repeat reverts. The record keeps the block of the first call,
  made by whoever controlled the address then: an earlier set of owners, a module, or the Safe's
  creator through its setup. So an action that must be approved afresh needs a new id, with a
  nonce or an expiry inside what the id hashes. That is a rule for the chain's digests. The
  contract takes any id.
- An approval has no expiry of its own. What it can still do is bounded by what it approves: one
  transaction, one authorization, one proposal. One transaction can hand over lasting authority.
  Once the 6529 chain runs delegate rules, an approved appointment gives a delegate the wallet's
  authority on the chain, with no limit on its scope. It has no expiry: it lasts until the wallet
  replaces or ends it.
