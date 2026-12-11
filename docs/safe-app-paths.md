# Getting a Safe's approval into the Safe app

A Safe has no key. To sign a 6529 chain action, its owners make the Safe call the approvals
contract: `approveTransaction(networkId, txId, signersHash)`, `approveValidatorKeys(networkId,
digest)` or `approveProposal(networkId, digest)`. Before the Safe makes that call, the call a
6529 app drafted has to reach the owners in the Safe app: from the validator app (section A) or
from 6529.io (section B). "The three values" below means the call's arguments: three for a
transaction, two for validator keys or a proposal.

The statements about Safe{Wallet}, its Transaction Builder, Safe's services and WalletConnect
were checked on 10 December 2026 against their public source and documents. For Safe{Wallet} and
the Builder, that is `safe-global/safe-wallet-monorepo` at commit `ac187403`, where the Builder is
version 2.1.0. Those products change, so check a statement again before building on it. Three
statements are marked *not checked*: public sources did not settle them.

## What the validator app has today

As of its release 0.28.0:

- It finds browser wallets, connects to one, and asks it to sign typed data. It never asks a
  wallet to send an Ethereum transaction.
- Its own window has no wallet, so each signing step opens in the default browser. A grant can
  also go to 6529.io's signing page in a link, or be saved as a typed-data file and signed
  elsewhere.
- It recognizes a Safe as a contract and tells its owner that a Safe cannot sign in this version.
- Its pages load nothing remote and cannot be framed.

**Missing.** It has no WalletConnect or Reown code, no Safe Apps SDK, no Transaction Service
client, no Transaction Builder file and no `eth_sendTransaction`. Nothing knows the approvals
contract's address or ABI, computes `signersHash` or the calldata, drafts a transaction with a
Safe as a signer, or shows the `Approved` event.

## A. From the validator app

None of these paths is built yet (section D). In every path the node drafts the action with the
Safe as a signer, and the page shows it in plain words (section C). The node computes the call:
the approvals contract, value 0, operation CALL, one function and its values. Once the chain
reads approvals, which it does not yet, it takes a proof of the stored word, which anyone can
send once the approval's block is final on Ethereum. So the page can show "Approved on Ethereum"
and then "Accepted on the 6529 chain", and no path needs an answer back from Safe.

The first reader, as proposed, also takes a proof that the Safe had code at an earlier block. The
app fetches that proof before the owners sign, since public Ethereum endpoints give one only for
blocks of about the last 13 minutes ([STUDY.md](../STUDY.md#how-a-safe-uses-it)).

In every path the Safe transaction the owners sign has `safeTxGas` 0 and `gasPrice` 0. Only with
both at zero, and in a Safe of version 1.3.0 or later, is a failed approval sure to revert the
whole Safe transaction. An older Safe emits `ExecutionFailure` (`ExecutionFailed` in version
1.0.0) and its nonce advances. With either above zero, the approval can fail while the Safe's
nonce still advances. Both are fields of the Safe transaction, and neither is the fee of the
outer Ethereum transaction that executes it.

For a Safe of version 1.3.0 or later, Safe{Wallet} sets `safeTxGas` to zero, and its form of
advanced parameters has no field for `safeTxGas` or `gasPrice`. `gasPrice` stays zero unless a
signer chooses to pay the fee from the Safe, on a network where Safe{Wallet} offers that. That
choice writes `safeTxGas`, `baseGas`, `gasPrice`, `gasToken` and `refundReceiver` from a quote,
and Safe{Wallet} remembers it for that signer. For a Safe older than 1.3.0, Safe{Wallet} sets
`safeTxGas` to an estimate, so a failed approval there uses the Safe's nonce. The page tells the
owners to check the five fields on the review screen and not to pay the fee from the Safe.

### (a) A Transaction Builder file

1. On the approval screen you press **Save for Safe**. The app saves a JSON file, through the same
   save the Authorize step uses for `grant.json`.
2. You open Safe{Wallet}, choose the Safe, then Apps, then Transaction Builder. The app can link
   straight there for this Safe: Safe{Wallet}'s `/apps/open` route takes the Safe as
   `safe=eth:<address>` and the Builder as `appUrl=https://apps-portal.safe.global/tx-builder`,
   URL-encoded.
3. You drop the file in and check the address, function and three values against the app.
4. Create batch, then Send batch. Safe{Wallet} shows its review screen. You sign with your owner
   wallet.
5. The transaction waits in the Safe's queue. The other owners sign there; anyone executes.

**The file.** The Builder's batch format: `version` "1.0", `chainId` "1", `createdAt`, `meta`
(`name`, `description`, `txBuilderVersion`, `createdFromSafeAddress`, `createdFromOwnerAddress`,
`checksum`) and one transaction: `to` the approvals contract, `value` "0" as a string,
`contractMethod` (the function's name and inputs, from the pinned
`test/snapshots/Approvals.abi.json`) and `contractInputsValues` (the three values). With
`contractMethod` and no `data`, the Builder shows the function name and each named value itself,
verified contract or not. A transaction that carries `data` is shown as hex, even with
`contractMethod` beside it. So we write `contractMethod` and no `data`.

The Builder warns when `meta.checksum` does not match its own hash of the file, and it gives the
same warning for a file with no checksum. So we compute it as the Builder does: Keccak-256 of the
file in the Builder's own serialization, with its keys sorted, `meta.checksum` left out and
`meta.name` set to null. [`tools/make_tx_builder.py`](../tools/make_tx_builder.py) computes it
that way for the test files. A batch of one goes out as a plain CALL: Safe{Wallet} uses MultiSend
only for more than one transaction.

**Signers see** the decoded call in the Builder. In Safe{Wallet}'s review and queue, they see it
decoded only if Safe's backend has the ABI, which it takes from verified contracts; otherwise a
contract interaction with raw data.

**Needs from us:** the file writer and the button. No account with anyone, no key, no change to
the page's CSP or its two wallet methods.

**Third parties:** Safe only. Safe{Wallet}'s web app must be up to run the Builder, and Safe's
hosted services must be up to hold the queue and the owners' signatures.

### (b) WalletConnect

1. You press **Connect a Safe**. The page shows a pairing code (a `wc:` link) to copy, and as a QR
   code.
2. In Safe{Wallet} you choose the Safe, press WalletConnect and paste the code. Safe{Wallet} shows
   the app's name and origin. It warns only when WalletConnect's Verify service calls the origin
   invalid or a known scam, so an origin Verify does not know gets no warning. You approve. The
   page checks that the Safe address it gets is the one it drafted for.
3. You press **Approve with Safe**. The page sends `eth_sendTransaction` from the Safe to the
   approvals contract, with no `gas` field: Safe{Wallet} copies a request's `gas` into
   `safeTxGas`, and sets it back to zero only for a Safe of version 1.3.0 or later.
4. Safe{Wallet} opens its review screen. You sign.
5. The queue as in (a). The pairing stays, so the next approval starts at step 3.

**What the relay sees.** WalletConnect v2 carries every message through the WalletConnect
Network's relay, a third-party service. Its documents say that node operators it admits run its
service nodes and that WalletConnect runs its gateway nodes. The client's default relay is
`wss://relay.walletconnect.org`. The relay sees the pairing topic, then the session topic, which
both sides
subscribe to, so it links the two. It sees each side's IP address and connection times; each
message's time, size and type tag; the project id; and each side's relay client id, which stays
the same across sessions and so links later approvals to earlier ones. Messages are encrypted
end to end (ChaCha20-Poly1305), and the pairing key travels only in the `wc:` link you paste. So
the relay cannot read the call, the Safe's address or the values. It can tell that this IP talked
to a Safe{Wallet} user at that IP, and when. A validator that hides its home address behind Tor
gives it away here: the page connects from your browser, not through the node's Tor.
WalletConnect's Verify service also learns the page's origin and a hash of an encrypted message,
when the page loads Verify's frame from `verify.walletconnect.org`. A page whose CSP does not let
it load that frame sends Verify nothing.

**Needs from us:** a WalletConnect project id from Reown's cloud dashboard, on a 6529 account. It
ships in the open-source app and anyone can copy it. On 10 December 2026 Reown's free plan
allows one project and 2.5 million RPC calls a month and cuts off at its limit; Reown publishes
no limit for the relay itself. Also the WalletConnect sign client compiled into the page's
assets (there is no bundler today);
`connect-src` opened to the relay and Verify; `eth_sendTransaction` allowed by the assets test.
Safe{Wallet} has WalletConnect built in.

**What lands in the queue:** the same Safe transaction as in (a), with the app's URL and name as
its origin. Safe{Wallet} answers `eth_sendTransaction` with the Safe transaction hash, or with the
Ethereum transaction hash when the transaction was executed in the same step. The page needs
neither. **Signers see** Safe{Wallet}'s review, decoded only if the contract is
verified. No browser wallet is needed, so this path works in the app's own window.

### (c) Other ways from a local app

**By hand in the Transaction Builder.** You paste the approvals contract's address into the
Builder. If the contract is verified, the Builder fetches its ABI: from Sourcify first, straight
from your browser, then from Safe's backend. Otherwise you paste the ABI, which the page offers
with a Copy button. You pick the function and paste each value from its own Copy button. Then (a)
from step 4. Signers see what they see in (a). It needs nothing from us beyond what (a) shows, and
the lookup tells Sourcify which contract your browser asked about. It takes more steps, and any
paste can go wrong, so you check the review screen against the page.

**Proposing through Safe's hosted API.** The node builds the Safe transaction (to,
value, data, CALL, `safeTxGas` 0, `gasPrice` 0, next nonce) and its EIP-712 hash in the Safe's
domain. One owner connects an owner wallet in the page, as today, and signs that typed data with
`eth_signTypedData_v4`, a method the page already uses. The app holds no owner key. The node posts
the transaction and signature to Safe's hosted API, and it appears in every owner's queue.
This path has the fewest steps for the first owner. It has four costs. The first owner's wallet
shows the Safe transaction's fields with the call as hex. The node must pick the nonce after any
queued transactions. An owner that is itself a Safe cannot sign this way. The node gains its
first call to an outside service.

Safe's blog dates its API keys and paid plans from 24 February 2026. Without a key, Safe's
documents allow up to 2 requests a second, for exploration only. Safe's API Kit 5.0.4 refuses to
call the hosted services without a key, and it posts proposals to a service it calls the Safe
Queue Service. Safe's API terms bar sharing a key with a third party, so a key cannot ship in an
open-source app: each operator would bring a key, or the node would post without the API Kit.
*Not checked:* whether the hosted service accepts a proposal posted without a key.

**A Safe App served by the validator.** This path does not work. Safe{Wallet} opens a Safe App in a frame and
reads its `manifest.json` from another origin. The page refuses to be framed
(`frame-ancestors 'none'`, `X-Frame-Options: DENY`), and its SameSite=Strict session cookie is not
sent inside Safe{Wallet}'s frame, so the page could not act. Loosening those headers would let
another site frame the page, which is what they are there to stop. Even then the browser must let
a public HTTPS site frame a loopback page: Chrome's local network access rules may prompt or
block, and Safari blocks it (*not checked*). Safe{Wallet} also warns on every custom app.

### Recommendation for the validator app

**Primary: (a), the Transaction Builder file.** It adds no third party beyond Safe, no vendor
account and no key, and leaves the page's CSP and two wallet methods as they are. It reuses a save
the page already has. The Builder shows the decoded call from the file even before the contract is
verified.

**Fallback: by hand in the Transaction Builder,** with Copy buttons for the address, ABI and
values. It needs nothing beyond what (a) shows, and it works when a file won't load.

If owners find the file step slow, add the proposal through Safe's hosted API later, once it is
settled whose key it uses. Add WalletConnect last: it needs a vendor account and a looser CSP,
and its relay links the validator's address to the signer's.

**When Safe's services are down.** Each owner can call the Safe's own `approveHash` with the Safe
transaction hash from their wallet, and anyone then executes with no Safe service. Safe's
open-source command-line tool, `safe-cli`, sends `approveHash` over any Ethereum node with no
Safe service (`approve_hash`, with an owner's account loaded into it). *Not checked:* that it
also executes the transaction from approvals made that way. The page can print the hash and the
steps.

## B. From 6529.io

For people without a validator. 6529.io (`origin/main` of 6529seize-frontend) connects wallets
with Reown AppKit 1.8.19 and wagmi 2.19.5 (`utils/appkit-initialization.utils.ts`), and knows a
Safe connected through WalletConnect by its wallet name (`utils/wallet-detection.ts`,
`isSafeWalletInfo()`). It sends `frame-ancestors 'self'` and `X-Frame-Options: SAMEORIGIN`
(`config/securityHeaders.ts`), so Safe{Wallet} cannot open it as a Safe App today.

- **WalletConnect.** Connecting a Safe works today: from 6529.io's wallet dialog, through
  Safe{Wallet}'s WalletConnect. The approval page would send `eth_sendTransaction`; Safe{Wallet}
  shows its review; the transaction goes to the queue. The page would ask for no 6529.io sign-in,
  because for a Safe, signing in is itself a Safe message that needs the owners' threshold.
- **A Safe App.** Safe{Wallet} opens the page in a frame; the Safe Apps SDK gives it the Safe and
  network (`safe.getInfo()`) and sends the call (`txs.send()`). No pairing, no copying. 6529.io
  would need a route with its own framing headers, a manifest, and a listing in Safe{Wallet}'s app
  list, or every user adds it as a custom app past Safe's warning. The 6529 Safe App already
  does this for transfers, ENS and delegation, with an allowlist of targets and selectors. Adding
  the three functions to that allowlist needs no new route or manifest. That app is not yet listed
  with Safe.
- **The Transaction Builder file.** The same file as the validator app, as a download.
- **Safe's hosted API.** As in A(c), but 6529.io's server can hold the key.

**Primary: WalletConnect.** 6529.io already has it, and Safe owners already connect this way; only
the approval page is new. **Fallback: the Transaction Builder file,** the same code as the
validator app's. Once the 6529 Safe App is listed with Safe, add the approval there.

## C. What the Safe app shows

| Path | Decoded where | If the contract is not verified |
| --- | --- | --- |
| Builder file | The Builder, from `contractMethod`; Safe{Wallet}'s review and queue | Builder decoded; review and queue raw |
| By hand | The Builder (ABI fetched or pasted); review and queue | Same |
| WalletConnect, Safe App | Safe{Wallet}'s review and queue | Raw data |
| Safe's hosted API | First owner: a typed-data prompt, call as hex. Others: the queue | Raw data |

So verify the contract on Sourcify and Etherscan at deployment. The pinned settings embed IPFS
metadata, which gives an exact match (`foundry.toml`). Safe's open-source decoder service fetches
an ABI from Sourcify, Etherscan or Blockscout when it first sees a transaction to the contract.
For a contract that has none it tries again once a day. The settings of Safe's hosted decoder are
not public, so verify the contract before the first approval is proposed. Even decoded, the Safe
screen shows only a function name and its two or three 32-byte values.

The plain words come from the 6529 app before anyone leaves it: the network; the action, its
amounts and addresses; the account it acts for; every signer in order, with its role; the nonce
and time window; the fees and who pays; then the three values and the approvals contract's
address. In the validator app this is the approval screen, above the Save button (a), the Copy
buttons (by hand), the send (WalletConnect) and the owner's signature (API). On 6529.io it is the
approval page; in a Safe App, its screen before `txs.send()`. The file's `meta.name` repeats one
line and the `txId`: the Builder shows `meta.name` as the batch's title, and it never shows
`meta.description`.

A delegate appointment, once the 6529 chain runs delegate rules, needs more. It is a continuing
handover of the Safe's authority on the 6529 chain, and it does not expire. Before the owners sign
a set, a replace or an end, the 6529 app shows:

- the old delegate and the new one, each with its full address, or that there is none;
- the wallet that appoints it;
- the full scope: the delegate can join and leave identities, move all of the wallet's balance,
  set its delegations and approve for it;
- that the appointment does not expire;
- how to end it: another approval by the Safe on Ethereum.

Co-signers who never open the 6529 app see only the Safe screen. The first owner passes them the
plain words, the typed-data file and the signer list. The typed data gives only `txId`. To
recompute `signersHash`, a co-signer needs the ordered signer list itself: the role, key type and
address word of each entry, which the app exports beside the typed data. Each co-signer recomputes
both and compares them in full with the Safe screen (STUDY.md, "What the Safe signers see").

## D. What is not built yet

**Validator app**

1. Node: draft each kind with a Safe as signer; return the call, the typed-data file and the
   ordered signer list (role, key type and address word of each entry).
2. The app's pages: turn the place where a Safe is told it cannot sign into an approval screen:
   plain words, three values, Save for Safe, Copy buttons, the stages from the node. For a
   delegate appointment, the screen in section C.
3. The Transaction Builder file writer from the pinned ABI, saved through the app's own file
   save; the same from the CLI.
4. The `approveHash` steps for when Safe's services are down.
5. Tests: the file against the Builder's format, the values against the chain's vector file.

**6529.io**

1. An approval page: draft, plain words, three values, `eth_sendTransaction` to a Safe connected
   through WalletConnect.
2. The same Transaction Builder file as a download.
3. A check page for co-signers: drop the typed-data file and the signer list; it recomputes `txId`
   from the first and `signersHash` from the second in the browser, and shows the plain words.
4. Later: the three functions in the 6529 Safe App's allowlist, once it is listed with Safe.

**Both:** verify the contract on Sourcify and Etherscan when it is deployed, and settle the three
statements marked *not checked*.
