# 6529 Approvals

**Where it stands (10 December 2026).** Two versions of the contract run on Sepolia for testing.
The first has been at `0x9B34487efDC7796998AB13635B832dD83b2b6b5E` since 30 November 2026 and
stays there as history. This one, the second, has been at
`0x9636A7BD8Fa653d9CB1A718B7CccEeb97215603e` since 10 December 2026, the address this build has on
every network. Neither is on Ethereum mainnet. The 6529 chain reads neither yet: its reader is
being built against the second. The chain's rule for which approvals count is proposed below and
not adopted yet.

## What it is for

A Safe, or any other contract wallet, has no private key, so it cannot sign a 6529 chain
transaction. Instead its owners make the Safe call this contract on Ethereum, through the Safe's
normal signing, to approve one 6529 chain action. Once the chain reads the contract, anyone can
prove the record to it, and the chain then accepts it as the Safe's signature on that one action.

What a Safe signs this way, one approval for each action:

- **A delegate**, once the 6529 chain runs delegate rules, which it does not today. One approved
  transaction appoints an address that then acts for the Safe on the chain with no limit on its
  scope: it can join and leave identities and move all of the Safe's balance. The appointment has
  no expiry: it lasts until the Safe replaces or ends it by another approval. The contract needs
  nothing new for it.
- **A transaction of its own address account.** The chain's first reader of this contract, as
  proposed, takes five such transactions. The Safe transfers its balance, claims a transfer held
  for it, leaves an identity, revokes a delegation it made, or renounces one that names it.
  6529.io's identities moved to the chain on 30 November 2026, and delegations now change only
  there. Setting one, such as a hot wallet for mints, allowlists and airdrops, waits for a later
  rule version, and so does an award claim.
- **Validator keys** for its own TDH (kind 2). The first reader does not take this kind.
- **A proposal approval** (kind 3): a network proposal with its TDH. The first reader does not
  take this kind. A shared account's proposal, as a member the account's policy names, is not
  open yet: the 6529 chain has no reader for a contract wallet's vote on a shared account's
  proposal.

A Safe that was consolidated with an identity's wallets on 6529.io when identities moved to the
chain is in that identity with them. Under the first reader it can leave that identity by an
approval of its own, unless it is the identity's last wallet or a member of its policy. It joins
one through its delegate, once the chain runs delegate rules.

## What it does, and what it does not

| Function | Kind | The wallet approves |
| --- | --- | --- |
| `approveTransaction(networkId, txId, signersHash)` | 1 | One 6529 chain transaction, signed by exactly the listed signers |
| `approveValidatorKeys(networkId, authorizationDigest)` | 2 | One authorization of validator keys for its own address |
| `approveProposal(networkId, approvalDigest)` | 3 | One proposal approval |

Each call reads two facts about the caller's code as it is during the call: its length and its
first three bytes. Together they are `callerCodeFacts`, `(length << 24) | firstThreeBytes`. They
are zero for a caller with no code: a key wallet, or a contract inside its constructor. An
EIP-7702 account shows 23 bytes that begin `0xef0100`, and a Safe v1.4.1 proxy 171 bytes that
begin `0x608060`.

The call stores one word under `(caller, networkId, changeId)`, with
`changeId = keccak256(kind || id)`, and emits
`Approved(wallet, networkId, changeId, callerCodeFacts)`. For kind 1 the id is
`keccak256(txId || signersHash)`; for kinds 2 and 3 it is the digest.

One mapping holds the calls a wallet made while it had code: the Ethereum block number, with the
facts above it. A second holds the calls it made while it had none: the block number. A wallet
records each id once in each. So a call from a constructor, or by a key wallet that later becomes
an EIP-7702 account, cannot use up the record the wallet makes later with code. Anyone can read
the block number of a wallet's call made with code through `approved(wallet, networkId,
changeId)`, which returns zero if there is none. A call made without code does not show there.

Its code and rules are fixed at deployment, and no account holds power over it: there is no owner,
admin, pause, upgrade or proxy. It has no payable function and cannot send ether, makes no calls
and asks for no token approvals. It never changes or deletes a stored word, and has no revoke and
no rate limit.

## Who can call, and which approvals count

Anyone can call. Every approval is recorded under the caller's own address, so nobody can approve
in another's name. The contract's own checks refuse a delegatecall (a Safe transaction sent with
the wrong operation), a zero argument and a repeat in the same state, with code or without. It
also refuses a call that sends ether, a call to no function of its own and arguments that do not
decode.

Which approvals count is the chain's decision, by a rule a later rule version can change. The
contract cannot change, so it records what the caller was and judges nothing. The first rule is
proposed and not adopted yet:

- **A call made with a contract's code counts** as a contract wallet's, when the wallet also had
  code at a block before the approval's. So an approval made in the block that creates the
  wallet does not count.
- **A call made by an EIP-7702 account does not count.** Such an account shows 23 bytes of code
  that begin `0xef0100`. It has a key and signs on the chain with it. A later rule version can
  count its call, after an opt-in on the chain.
- **A call made without code never counts.** A key wallet signs on the chain directly, so a
  phished call here gains nothing, and a contract's constructor is not the deployed wallet.
- **The chain reads the facts from the stored word**, which anyone proves to it from Ethereum's
  state. The first reader does not read the event.
- **A proven approval is kept 7 days.** It can be proven again, since the stored word never
  clears. Whoever sends the proof pays its fee.

A wallet run by a passkey is better served by a native passkey key type on the chain, which signs
with no Ethereum call; that is part of the unified accounts design.

## What the chain reads

The stored word, proven from Ethereum's state. The first reader, as proposed, takes two proofs,
which anyone can send. One is of the word, at a block whose header the chain holds. The other
shows that the wallet had code at a block before the approval's. The first reader does not read
the `Approved` event.

The word sits at slot
`keccak256(changeId || keccak256(networkId || keccak256(pad32(wallet) || pad32(root))))`, where
`root` is the mapping's own slot. Slot 0 is the mapping of calls made with code: its word holds
the block number in bits 0 to 63 and the facts in bits 64 to 119. Slot 1 is the mapping of calls
made without code: its word is the block number, and the first reader never reads it. A record's
block number is never zero on Ethereum, because block 0 holds no transactions. An empty word
under slot 0 does not show that the wallet never called: a call made without code is under slot
1, and `approved` does not read it.

The `Approved` event is for apps and indexers. The chain's design has a later rule version read
it too, through the chain's Ethereum input. It has four topics and 32 bytes of data. Topic 0
is `0x7ac92b0f559ea0dbfd17748c95df7aeec26ad0772a534a01ed73fb3266d76768`, the hash of
`Approved(address,bytes32,bytes32,uint56)`. Then come the wallet's address word, the network id
and the `changeId`. The data is `callerCodeFacts` as one word: the code's length in bits 24 to 55
and its first three bytes in bits 0 to 23. A reader must skip the first version's event,
`Approved(address,bytes32,bytes32)`, which has another topic 0 and no data. It must also check
that the log's address is this contract, since any contract can emit an event with the same
topics. One wallet, network and `changeId` have at most two events: one from a call made with
code and one from a call made without.

`test/fixtures/approvals-vectors.json` gives the exact bytes. The placement fixture's block comes
from Anvil, whose header has the 21 fields of Prague and Osaka; Sepolia's headers have 23 since the
Amsterdam fork, so the chain's decoder of a proven header must take both.

## How a Safe uses it

1. The 6529 app builds the transaction and its signer list, and shows both in plain words. Before
   the owners sign, it also fetches a proof of the Safe's code from an Ethereum node. The first
   reader asks for the wallet's code at a block before the approval's, and public endpoints give
   such a proof only for blocks of about the last 13 minutes. Fetched later, the proof needs a
   node that keeps older state.
2. It hands the owners a Safe transaction: target this contract, value 0, operation CALL,
   `safeTxGas` 0 and `gasPrice` 0, calling `approveTransaction` with the network id, `txId` and
   `signersHash`.
3. The owners sign until the threshold is met, and anyone executes it. In local Forge under the
   Cancun rules, the approval's call measures about 28,400 to 28,600 gas, and a 2-of-3 Safe's
   whole transaction about 87,000 to 113,000 (Safe's two singletons, built from Safe's source).
   Under the Glamsterdam rules Sepolia runs, a 1-of-1 Safe's whole approval transaction used
   about 166,000 gas on 10 December 2026. On the same day a mainnet node estimated about 76,000
   ([docs/gas.md](docs/gas.md#under-each-networks-rules)).
4. Once the chain reads approvals, this one is proven to it about 15 to 30 minutes after its
   Ethereum transaction, when the block is final. The chain admits the transaction inside its
   validity window and keeps the proven approval 7 days or until used.

**Getting it into the Safe app.** From the validator app, the main path is a Transaction Builder
file the app saves, which you load into Safe{Wallet}'s Transaction Builder: no key and no third
party besides Safe. The fallback is typing the call in by hand. On 6529.io the main path is
WalletConnect, with the same file as fallback. These paths are planned:
`docs/safe-app-paths.md` has each, and what the apps lack today.

## What the Safe signers see

The Safe app shows `approveTransaction` with three 32-byte hex values, which nobody can read. So
before anyone signs, the 6529 app must say in plain words what will happen, to whom and for how
much, with names rather than hex: the network, the action, the account it acts for, every signer,
the time window and the fees. Then it shows the three values.

A delegate appointment is a continuing handover of the Safe's authority on the 6529 chain, and it
does not expire. Before the signers sign a set, a replace or an end, the app must show the old
delegate and the new one, each with its full address, and the wallet. It must also show the full
scope, that the appointment does not expire, and how to end it.

A signer can check the `txId` without trusting the app. It is the EIP-712 hash of the
transaction, in the domain "6529 Network", version "1", with the network id as salt. The app
offers the transaction as a typed-data file; any EIP-712 library recomputes the hash, to compare
with the Safe screen. The typed data gives only `txId`. To recompute `signersHash`, a signer needs
the ordered signer list itself: the role, key type and address word of each entry. The app must
export that list beside the typed data.

## What could go wrong

- **A contract that calls for anyone.** The chain cannot tell a wallet from a router or other
  contract that forwards calls for whoever asks, Safe's own MultiSendCallOnly included. The
  recorded facts do not settle it: a contract can be built with a known wallet's length and first
  three bytes. Through such a contract, anyone signs as its address: its balance and pending
  credits, its awards, and validator keys for its own TDH. If the contract is bound into an
  identity, anyone can act for that identity too, so the risk is not limited to the contract's
  own account. The 6529 owner accepted the limit for the contract's own account; the app warns
  before a transfer to such an address.
- **A stolen Safe signer, a module, or the Safe's creator.** Whoever can make the Safe call can
  approve anything. A module does it with no owner's signature. So can whoever creates the Safe,
  through its setup, before any owner has signed anything. An approval does not expire on its own
  and outlives a change of owners. An unused transaction approval ends when another transaction
  uses its nonce, a keys approval when a newer authorization applies, a proposal approval when
  the proposal closes.
- **An approval that must be made afresh.** It cannot be. A wallet records an id once while it has
  code, and a repeat reverts for good. The record keeps the block of the first call, whoever
  controlled the address then. An action that must be approved again needs a new id, with a nonce
  or an expiry inside the digest.
- **Code that changes at an address.** A record carries two facts about the code the caller had
  during the call: its length and its first three bytes. They do not identify the code. The
  address can later hold other code, or none, and the record stands. What the facts show and
  what they do not is in [SECURITY.md](SECURITY.md#what-the-callers-code-facts-show).
- **Replay elsewhere.** Each id binds the 6529 network, which is also in the event and the storage
  key. The chain reads only the one contract its rules name. The kind is in the `changeId`.
- **A front-run.** Only the Safe can approve for itself. Whoever holds the owners' signatures can
  execute first, which does only what they signed, and can pad the receipt. The proof of the
  stored word does not depend on the receipt.
- **A reorg.** The chain proves against final Ethereum blocks only, and checks that the stored
  block number is not zero and not above the proof's block.
- **Gas griefing.** The contract makes no calls. A failed approval is sure to revert the whole
  Safe transaction only when the signed Safe `safeTxGas` and `gasPrice` are both zero, and in a
  Safe of version 1.3.0 or later. With either above zero, the approval can fail and still use the
  nonce. Both are fields of the Safe transaction the owners sign; neither is the outer Ethereum
  transaction's fee. Leave both at zero.
- **A flood.** Anyone can approve without limit. The first reader takes proofs alone, each paid
  for by its sender, so a flood slows nobody. Once a later rule version reads the event, a flood
  can slow that reading, and honest wallets still record by proof. In a batch, each event costs
  its sender 26,104 gas, measured in local Forge under the Cancun rules.
- **A record read wrongly.** The vector file pins every byte a reader takes: the slot, the word
  and the event's data.

Once deployed, all of this is permanent, down to the compiler settings and the address. A change
means another contract at a new address, as this second version is. The first version's records
stay on Sepolia, and a reader of this version skips them.
