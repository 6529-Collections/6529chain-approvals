# Review 1: the approvals contract, its tests and its two notes

Reviewed: commit 201cab9 of this repository (src/Approvals.sol, test/, foundry.toml, STUDY.md,
DESIGN-NOTES.md), against design/tx-catalog.md at the specification repository's origin/main,
25172f9, which is the commit DESIGN-NOTES.md names. Parts read: N2.1, N2.2, N2.3, N2.3.1, N2.11
(TQ-N2-1 to TQ-N2-9), N2.13 (open point 14), D.4.2, and section 7.5 of the superseded
identity-groups draft for the comparison table.

## Score: 8 out of 10

The contract is right. It matches N2.1 point by point: the three functions and their arguments,
both hash formulas, the event and its topic order, one mapping at slot 0 with the slot formula of
point 10, the stored block number, the repeat that reverts, the delegatecall refusal and both
caller rules. Its 988-byte runtime holds one SSTORE, one LOG4 and no call, create or
self-destruct. Its one departure, the zero checks of kind 1, is stated and sound. I found no way
to record an approval in another account's name, to change or delete a word, or to leave ether
in it through a call. The score is held back by the tests, by one figure and by gaps in the
notes. The tests check the two properties the chain relies on only through the four functions
that exist: a contract with an added function that zeroes anyone's word, or that records an
approval in anyone's name, passes all 48 tests at the repository's full settings. The gas test
measures warm calls where it says cold, and its figure reached DESIGN-NOTES.md and STUDY.md
about 2,500 gas too low. STUDY.md's threat model leaves out Safe modules and the passkey cost of
the EIP-7702 ruling. With findings 1 and 2 fixed and the Low items taken in, I would score it 9.

## Findings

### Critical

None.

### High

None.

### Medium

**1. The tests cannot see an added entry point.**
Files: test/ApprovalsFuzz.t.sol lines 143-157, test/Approvals.t.sol lines 71-76 and 424-446,
test/ApprovalsInvariant.t.sol lines 283-301.

- What is wrong. The claims that an approval can be recorded only by the account it names and
  that a word never changes are tested only through approveTransaction, approveValidatorKeys and
  approveProposal. I ran 16 mutants of src/Approvals.sol against the suite in a scratch copy.
  Three that break those claims survive, each with 48 of 48 tests passing at 10,000 fuzz runs
  and 256 invariant runs:
  - `reset(address w, bytes32 n, bytes32 c)` that sets anyone's word to zero;
  - `approveFor(address w, bytes32 networkId, bytes32 d)` that goes through the same record path
    as the real functions, with `who` in place of `msg.sender`, and records a kind-3 approval
    in any account's name with no caller check;
  - `revoke(bytes32 n, bytes32 c)` that deletes the caller's own word.

  The random-calldata fuzz did not reach the new selectors. The opcode scan counts LOG4 but not
  SSTORE, so a second record path with its own event is caught (one such mutant died only on
  that count) but one that shares the event is not. test_selectors checks that the four
  selectors are right, not that no others exist. The invariant handler only calls the four
  functions.
- Why it matters. These are the two properties N2.2 and N2.3 rely on. The contract is permanent
  and the chain pins its code hash, so the tests are part of the release's evidence (N2.1 point
  12; D.4.2, L1 to L3). A later edit to the source should fail a test, not only a reading.
- Fix. Three small additions, any one of which kills all three mutants; the first two are a few
  lines each.
  1. In test_codeHasNoCallsCreatesOrSelfdestruct, assert exactly one SSTORE, and assert that the
     external selectors are exactly the four: read `methodIdentifiers` from
     out/Approvals.sol/Approvals.json with vm.readFile, or count the PUSH4 values the dispatcher
     compares against.
  2. Add symbolic tests over arbitrary calldata. I wrote four for halmos 0.3.3 in a scratch copy
     (not added here). Setup: a wallet with code approves one proposal at block 100. Checks: any
     calldata from another contract, or from the wallet itself, leaves that word at 100; any
     calldata from another contract sets no zero word of the wallet's; no calldata and value
     leaves a balance. With calldata of 0, 4, 36, 68, 100 and 132 bytes all four pass on this
     contract in 2.5 seconds and each mutant above fails one. The core of one:

     ```solidity
     function check_ownWordNeverChanges(bytes memory data) public {
         vm.roll(300);
         vm.prank(WALLET);
         (bool ok,) = address(approvals).call(data);
         ok;
         assert(approvals.approved(WALLET, NET, keccak256(abi.encodePacked(uint8(3), DIGEST))) == 100);
     }
     ```
  3. A test that takes the artifact's runtime, writes the deployed address at the immutable's
     offset (byte 484, 32 bytes), and compares it with `address(approvals).code`. That pins the
     reviewed code and is the evidence a release needs for its code hash (see 10).

**2. The cost of one approval is understated, from a test that measures warm calls.**
Files: test/Approvals.t.sol lines 368-391; DESIGN-NOTES.md lines 89-92; STUDY.md line 66.

- What is wrong. test_gasOfOneApproval calls `vm.cool(address(approvals))` before each of its
  three calls and says each is cold. Only the first is. The callee frames are the same in every
  run, 25,502 gas for kind 1, 25,329 for kind 2 and 25,351 for kind 3, so the difference is on
  the caller's side: about 3,000 on the first call (cold access 2,600) and about 500 on the next
  two (warm access 100). The suite's own log shows it: kind 1, first, 28,530; kinds 2 and 3,
  25,845 and 25,867. With the order reversed, kind 3 first costs 28,326 and kind 1 last costs
  25,974. DESIGN-NOTES.md open point 2 reports "about 25,900 for a cold call of kinds 2 and 3";
  that is a warm call. STUDY.md step 4 says the call costs "about 26,000 gas on top of the
  Safe's own costs". A Safe transaction reaches the contract cold, so the call costs about
  28,300 to 28,500, and the call data the Safe transaction carries (68 or 100 bytes, padded)
  adds about 1,200 to 1,700.
- Why it matters. STUDY.md is the owner's explainer, and N2.1 point 11 is an estimate ([E])
  that this repository is the first to measure. The bound the 30,000 and 25,000 assertions set
  is too loose to notice the error. The flood floor is not affected: the flood is warm calls,
  the suite's own flooder pays 25,862 an event, and a minimal assembly flooder I wrote pays
  25,537, both above D.4.5's 25,000.
- Fix. Measure each kind in its own test function, so each starts cold, or measure the callee
  frame with vm.lastCallGas and add the access cost explicitly. Tighten the bounds (for example
  28,000 to 29,000 cold). Correct DESIGN-NOTES.md open point 2: inside the contract about
  25,350 (kinds 2, 3) and 25,500 (kind 1); a cold call about 28,300 to 28,500, which is about
  1,500 above N2.1 point 11's "about 27,000" (the dispatcher, the two caller checks and the
  masked uint64 write); a flood at least about 25,500 an event. Change STUDY.md step 4 to about
  28,500 plus the call data.

**3. Open point 14 is unsettled and blocks pinning.**
Files: src/Approvals.sol lines 85-95; STUDY.md lines 90-93; DESIGN-NOTES.md lines 85-88.

- What is wrong. Not a defect of this deliverable: the contract admits every caller with code,
  as N2.1 requires, so anyone who can drive a contract that forwards calls signs as that
  contract's address. The design says this must be settled before the code is pinned (N2.13,
  point 14) and both notes say so.
- Why it matters. It is the largest residual of a contract that cannot change, and the only
  route the design names (an ERC-1271 check) changes the functions, so it cannot be added later
  without a second contract.
- Fix. Keep it on the release gate. Either the design settles point 14, or the owner accepts
  N2.1's stated limit by name before deployment.

### Low

**4. The EIP-7702 ruling's cost was not in the question the owner answered.**
File: STUDY.md lines 45-50.

- What is wrong. The refusal is the design's on purpose: N2.1 point 6 requires it, names the
  draft's opted-in 7702 approver as what it refuses, and TQ-N2-3 closed it with answer (a) on 13
  November 2026. The contract reads it correctly and STUDY.md reports it correctly. But TQ-N2-3
  as recorded gives only the batch reason; it does not mention the case draft 7.5 was built for,
  a 7702 account that signs day to day through its delegate, such as a passkey. STUDY.md names
  that cost, which is right, and then says such an account "signs with its key". That holds only
  while the key is kept and the wallet will sign typed data with it. A 7702 account whose key
  was discarded, or whose wallet does not expose the key for typed data, has no route on this
  chain at all, and the ruling is for good (a change needs a second contract).
- Fix. In STUDY.md, say that the cost was not part of TQ-N2-3 as put, and that an account
  without a usable key has no route. Ask the owner to confirm TQ-N2-3 with this cost in view
  before the code is pinned; a one-line confirmation is enough.

**5. STUDY.md's threat model leaves out Safe modules and the other kinds' cancellation.**
File: STUDY.md lines 100-102.

- What is wrong. "Whoever reaches the threshold can approve anything" is incomplete. Any module
  enabled on a Safe (a recovery, roles or delay module, for example) can make the Safe call the
  approvals contract without the owners' threshold; N2.1 says the call runs under "owners,
  threshold, modules, guards". And "an unused one is cancelled only by running another
  transaction at its nonce" holds for kind 1 only: a kind-2 approval stays usable until a higher
  authVersion is applied, and a kind-3 approval cannot be withdrawn and counts until its
  proposal closes.
- Fix. Two sentences: whoever can make the Safe call, owners at the threshold or any enabled
  module, can approve; and how each kind ends.

**6. STUDY.md understates what a stranger gains through a forwarding contract.**
File: STUDY.md lines 90-93.

- What is wrong. It says the stranger can "spend what that address holds on the chain". N2.1
  also lists naming validator keys for that address's own TDH (kind 2) and, with those keys,
  approving NETWORK proposals (kind 3), and claiming credits that pend for the address.
- Fix. One sentence with the three.

**7. foundry.toml grants write access for a test that does not exist.**
File: foundry.toml lines 26-27.

- What is wrong. "The vector test writes vectors/approvals.json" and a read-write permission on
  ./vectors, but there is no vector test and no vectors directory; STUDY.md says the vector file
  is still to come.
- Fix. Remove both lines until the test lands, or add the test in the same change.

**8. The invariant run drops a reverting handler action silently.**
File: foundry.toml lines 31, 36 and 39-46.

- What is wrong. `fail_on_revert = false`. The handler is written never to revert, and this run
  shows 0 reverts, but if a later edit made an action revert, the invariants would pass on fewer
  calls with no sign. Both profiles also use the same seed, so the deep run's first cases are
  likely the default run's.
- Fix. Set `fail_on_revert = true`; give the deep profile its own seed, or none.

### Informational

**9. The compiler settings are reproducible, and two of them do not affect the code.**
Files: foundry.toml lines 13-22; DESIGN-NOTES.md lines 21-28.
A standalone solc 0.8.30 standard-JSON compile of src/Approvals.sol alone, with the stated
settings, gives the same runtime and init code as forge, byte for byte, so the extra files in
forge's build do not move the code hash. solc 0.8.37 gives the same 988-byte runtime, and EVM
versions shanghai, cancun and osaka give the same runtime as prague. Only the optimizer's runs
change it (1,000,000 runs gives 1,294 bytes). So "either would do" is exact: DESIGN-NOTES.md can
say the two versions give identical code, and pinning 0.8.37, as the other project does, costs
nothing. The solc bugs I know of after 0.8.30 concern storage arrays at slot overflow and
transient-storage clearing under via-IR, neither used here; check the published bug list for the
pinned version when the code is pinned.

**10. The code hash can be known before deployment.**
File: DESIGN-NOTES.md lines 29-33.
The immutable has one reference, runtime bytes 484 to 515. Under CREATE2 the address depends on
the init code, which does not hold the address, so address and code hash are both known in
advance. Under plain CREATE from a key they depend on that key's nonce, and one stray transaction
changes both. DESIGN-NOTES.md could say this and give the offset.

**11. The EIP-7702 test is correct on current rules and on the earlier draft rule.**
File: src/Approvals.sol lines 85-95; DESIGN-NOTES.md lines 34-38.
On mainnet since Prague, EXTCODESIZE of a delegated account is 23 and EXTCODECOPY returns the
designator, so the test refuses it; the suite confirms this with a signed authorization. Under
an earlier draft of EIP-7702, in which EXTCODECOPY returned only 0xef01, the zero padding still
gives 0xef0100, so the test would still refuse. It would let such accounts through only if a
fork made these opcodes follow the delegation. The release evidence should record the rule it
relies on. Testing two bytes (0xef01) instead of three is equivalent on mainnet; the suite cannot
tell the two apart, which is fine.

**12. STUDY.md's slot formula drops the padding.**
File: STUDY.md lines 57-58.
`keccak256(wallet || 0)` should read `keccak256(pad32(wallet) || pad32(0))`, as N2.1 point 10
has it, so that no one implementing the chain's slot route hashes 20 bytes.

**13. Two threat-model lines are loose.**
File: STUDY.md lines 103-104 and 112.
"Past finality": the chain reads finalized heads at least 22 minutes old; while Ethereum is not
finalizing, the 22 minutes alone cannot show finality (D.4.4). "Forced ether": besides
SELFDESTRUCT, ether can arrive as a block's fee recipient or a withdrawal's target. Neither
changes the conclusion.

**14. STUDY.md is a little over two pages.**
It is 1,279 words, about two and a half pages. The prose is plain, with no filler or marketing
words that I found. "What is permanent once deployed" repeats points made above and could be
cut to one sentence.

**15. Small tests worth adding.**
A STATICCALL to an approve function reverts. An EIP-7702 account delegated to the approvals
contract itself is refused by the delegatecall check. A run against Safe's own contract code,
which STUDY.md already lists as not yet done.

## What I checked and found sound

- **Against N2.1.** Selectors 0x766198c1, 0xcde40bc4, 0xde5d6bbc and getter 0x8286808f; none
  payable; `changeId = keccak256(uint8 kind || bytes32 id)` over 33 bytes; the kind-1 id over 64
  bytes; event topic 0 is keccak256("Approved(address,bytes32,bytes32)") = 0xbd918928...b5c889,
  as STUDY.md gives it, then wallet, networkId, changeId, no data; storage layout by forge
  inspect is one `mapping(address => mapping(bytes32 => mapping(bytes32 => uint64)))` at slot 0,
  offset 0; the slot formula is tested against vm.load; the word is `uint64(block.number)`, never
  zero on a block that holds a transaction; a repeat reverts before any write; no owner, admin,
  upgrade, receive or fallback; the delegatecall test compares ADDRESS with the immutable; the
  caller rules and the order of checks are as DESIGN-NOTES.md states. Point 7's zero check is the
  one departure, and DESIGN-NOTES.md states it. I found no other.
- **The bytecode.** The full opcode inventory of the 988-byte runtime: one SSTORE, one LOG4, one
  EXTCODESIZE, one EXTCODECOPY, one CALLVALUE check at the dispatcher, three SLOADs (the getter,
  the repeat check, the masked write), and no CALL, CALLCODE, DELEGATECALL, STATICCALL, CREATE,
  CREATE2, SELFDESTRUCT, BALANCE, SELFBALANCE, TLOAD, TSTORE or MCOPY.
- **The assembly.** It writes three bytes into scratch space at 0, reads the word at 0 and shifts
  right by 232 bits, so whatever was in bytes 3 to 31 is discarded and code shorter than three
  bytes is zero-padded. It leaves the free memory pointer alone. The memory-safe annotation is
  correct.
- **Callers.** A key and a contract under construction have no code and are refused. Precompiles
  and system contracts never call out. A STATICCALL cannot write or log. A delegated account
  calling through its own code is the caller and is refused. Code reached by DELEGATECALL, from a
  Safe or from an account delegated to this contract, fails the address test. A Safe's MultiSend
  batch calls from the Safe and works.
- **Storage and ether.** Nothing can collide with the one mapping. The immutable is in code. The
  word and the event are written in the same frame, so a revert drops both. Ether can only be
  forced in and is never read.
- **DESIGN-NOTES.md's table.** Each row matches draft 7.5 and N2.1, including the draft's daily
  caps of 16 an approver and 4,096 a day, its seven-day window and its opt-in for 7702 accounts.
- **STUDY.md's other claims.** The EIP-712 domain (name "6529 Network", version "1", salt
  NETWORK_ID) matches design/canonical-encodings.md. The 22 minutes, the 7 days, the
  known-address rule and the proof route match N2.2 and N2.3. The safeTxGas advice matches the
  suite (20,000 fails, 40,000 records) and Safe's handling of a non-zero safeTxGas.
- **Tools.** Slither 0.11.6: two informational results, the use of assembly and the name of
  `SELF`. Halmos 0.3.3: the four symbolic checks in finding 1 pass on this contract.
- **Mutants.** 16 in all. Eleven were killed: the 7702 check dropped, the 7702 check by code
  size 23, the 7702 check reading tx.origin's code, the delegatecall check dropped, a repeat that emits
  again, the block number cut to 32 bits, the kind hashed as a word, the zero check of kind 1 on
  the id, a second storage variable, a skip of the caller checks for one network id (found by
  the fuzzer's dictionary), and a separate approve-for-anyone function with its own event.
  Five survived: the three in finding 1, and two equivalent ones (the two-byte prefix of finding
  11, and `abi.encode` in place of `abi.encodePacked` for the kind-1 id, which give the same 64
  bytes).

## Test run

From the worktree, `forge test` (forge 1.7.1), unchanged:

```text
Ran 3 test suites in 46.79s (97.05s CPU time): 48 tests passed, 0 failed, 0 skipped (48 total tests)
```
