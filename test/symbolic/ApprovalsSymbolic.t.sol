// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {Base} from "../utils/Base.sol";
import {Approvals} from "../../src/Approvals.sol";

/// @notice Runs a delegatecall with the ether it was sent, as a Safe transaction with the
/// delegatecall operation does, and reports the outcome instead of reverting.
contract Delegator {
    function run(address target, bytes calldata data) external payable returns (bool ok, bytes memory ret) {
        (ok, ret) = target.delegatecall(data);
    }
}

/// @notice Symbolic proofs, run by Halmos (docs/testing.md#symbolic-proofs). The arguments of
/// each `check_` function are symbolic: Halmos proves the assertions for every value of them.
/// Forge does not run these functions.
///
/// What each proof starts from:
/// - `data` is any calldata of each length halmos.toml lists, its first four bytes included, so a
///   proof reaches every function the contract has, and any function a change might add. The
///   lengths run past the longest call the contract takes, 100 bytes, to 260 bytes.
/// - `trailing` is any bytes of each length halmos.toml lists, sent after a whole approve call.
/// - `value` is any amount of wei, and the caller holds it before the call.
/// - `env` sets the block number, the chain id, the timestamp, `tx.origin`, the coinbase, the
///   prevrandao value and the base fee, each to any value. Halmos leaves the gas price and block
///   hashes symbolic on its own; the gas limit stays at its fixed value.
/// - `caller` is any address. The contract reads the caller's code, so Halmos splits `caller`
///   into each account that has code (the contract, this test, the wallet from Base, `CODED` and
///   `SHORT`) and every address without code, such as a key wallet or a contract still being
///   built.
/// - `CODED` holds 23 bytes of code that start with `env.head`, any three bytes. It is an EIP-7702
///   account when the head is 0xef0100, and an ordinary contract otherwise. `SHORT` holds one
///   byte of code, `env.only`, any byte, so its code is shorter than the three bytes the contract
///   reads.
/// - The contract's storage is arbitrary (`vm.setArbitraryStorage`): every word of both mappings
///   holds any value. A proof therefore covers every state that a history of calls can reach.
/// - Halmos stores a mapping entry under its base slot and keys, and assumes keccak256 has no
///   collisions. A base slot must be a constant, so the proofs that look for writes elsewhere
///   read base slots 0 to 15, each on its own path, at any keys.
contract ApprovalsSymbolicTest is Base {
    /// @dev An account whose 23 bytes of code each proof chooses the head of.
    address internal constant CODED = address(uint160(0xC0DE));
    /// @dev An account whose one byte of code each proof chooses.
    address internal constant SHORT = address(uint160(0x5407));

    /// @dev Base slots 0 to BASES - 1 are searched for writes outside the design's word.
    uint256 internal constant BASES = 16;

    /// @notice The block and transaction a call runs in, every field any value, and the code of
    /// `CODED` and `SHORT`.
    struct Env {
        uint256 blockNumber;
        uint256 chainId;
        uint256 timestamp;
        address origin;
        address coinbase;
        uint256 prevrandao;
        uint256 baseFee;
        bytes3 head;
        bytes1 only;
    }

    /// @notice One key of the mappings: (wallet, networkId, changeId).
    struct Word {
        address wallet;
        bytes32 networkId;
        bytes32 changeId;
    }

    /// @notice The two words one key has: under the mapping of calls made with code, at slot 0,
    /// and under the mapping of calls made without, at slot 1.
    struct Pair {
        uint256 withCode;
        uint256 withoutCode;
    }

    /// @notice An approve call: its kind and arguments. `b` is used by kind 1 only.
    struct Approval {
        uint8 kind;
        bytes32 networkId;
        bytes32 a;
        bytes32 b;
    }

    /// @notice Where another word sits: a base slot below BASES and up to three keys.
    struct Elsewhere {
        uint8 base;
        bytes32 k1;
        bytes32 k2;
        bytes32 k3;
    }

    // ---- Only the caller's own words change ----

    /// @notice A call from any address other than `w.wallet` leaves both words of every key of
    /// that wallet as they were, for any calldata, value, environment and prior state. In
    /// particular it cannot set a zero word of another wallet.
    function check_onlyTheCallersWordsChange(
        address caller,
        Word memory w,
        bytes calldata data,
        uint256 value,
        Env memory env
    ) public {
        vm.assume(caller != w.wallet);
        _setEnvironment(env);
        Pair memory before = _pair(w.wallet, w.networkId, w.changeId);

        _call(caller, data, value, env);

        _assertUnchanged(w.wallet, w.networkId, w.changeId, before);
    }

    /// @notice A whole approve call followed by any trailing bytes, from any caller in any
    /// environment, sets at most the caller's own word for the state its code is in, exactly as
    /// the call without them would, and leaves every word of every other wallet as it was.
    function check_approveWithTrailingBytes(
        address caller,
        Approval memory ap,
        bytes calldata trailing,
        Word memory other,
        Env memory env
    ) public {
        vm.assume(ap.kind >= TRANSACTION && ap.kind <= PROPOSAL);
        vm.assume(other.wallet != caller);
        vm.assume(env.blockNumber >= 1 && env.blockNumber <= type(uint64).max);
        _setEnvironment(env);
        bytes32 changeId = changeIdOf(ap.kind, idFor(ap.kind, ap.a, ap.b));
        Pair memory before = _pair(caller, ap.networkId, changeId);
        Pair memory otherBefore = _pair(other.wallet, other.networkId, other.changeId);

        (bool ok,) = _call(caller, bytes.concat(_approveCall(ap), trailing), 0, env);

        _assertOutcome(caller, ap.networkId, changeId, before, ok, _argumentsNonZero(ap), env.blockNumber);
        _assertUnchanged(other.wallet, other.networkId, other.changeId, otherBefore);
    }

    // ---- A set word never changes ----

    /// @notice Once a word of any wallet is set, under either mapping, no call from anyone, the
    /// wallet itself included, changes it or clears it, for any calldata, value and environment.
    function check_aSetWordNeverChanges(
        address caller,
        Word memory w,
        bytes calldata data,
        uint256 value,
        Env memory env
    ) public {
        _setEnvironment(env);
        Pair memory before = _pair(w.wallet, w.networkId, w.changeId);

        _call(caller, data, value, env);

        Pair memory afterCall = _pair(w.wallet, w.networkId, w.changeId);
        assert(before.withCode == 0 || afterCall.withCode == before.withCode);
        assert(before.withoutCode == 0 || afterCall.withoutCode == before.withoutCode);
    }

    /// @notice A wallet whose word is set, for the state its code is in, calls an approve function
    /// with the same arguments. The call reverts and both of its words stay as they were.
    function check_aRepeatRevertsAndKeepsTheWord(address caller, Approval memory ap, uint256 value, Env memory env)
        public
    {
        vm.assume(ap.kind >= TRANSACTION && ap.kind <= PROPOSAL);
        _setEnvironment(env);
        bytes32 changeId = changeIdOf(ap.kind, idFor(ap.kind, ap.a, ap.b));
        Pair memory before = _pair(caller, ap.networkId, changeId);
        vm.assume((rootOf(caller) == WITH_CODE ? before.withCode : before.withoutCode) != 0);

        (bool ok,) = _call(caller, _approveCall(ap), value, env);

        assert(!ok);
        _assertUnchanged(caller, ap.networkId, changeId, before);
    }

    // ---- No ether stays ----

    /// @notice No call moves ether into or out of the contract: its balance after any call is
    /// its balance before. A call that succeeds carried no value.
    function check_noCallMovesEther(address caller, bytes calldata data, uint256 value, uint256 held, Env memory env)
        public
    {
        // The contract makes no calls (test_codeHasNoCallsCreatesOrSelfdestruct), so it is never
        // the caller.
        vm.assume(caller != address(approvals));
        _setEnvironment(env);
        vm.deal(address(approvals), held);

        (bool ok,) = _call(caller, data, value, env);

        assert(address(approvals).balance == held);
        assert(!ok || value == 0);
    }

    /// @notice From a balance of zero, every call leaves the balance at zero.
    function check_noCallLeavesABalance(address caller, bytes calldata data, uint256 value, Env memory env) public {
        vm.assume(caller != address(approvals));
        _setEnvironment(env);

        _call(caller, data, value, env);

        assert(address(approvals).balance == 0);
    }

    // ---- Delegatecall ----

    /// @notice A delegatecall into any approve function reverts, for any calldata, value and
    /// environment; with no value and whole arguments it reverts with `DelegateCallRefused`. The
    /// only delegatecall that succeeds is a read of `approved`, with no value.
    function check_delegatecallIntoApproveReverts(bytes calldata data, uint256 value, Env memory env) public {
        Delegator delegator = new Delegator();
        vm.setArbitraryStorage(address(delegator));
        _setEnvironment(env);
        vm.deal(address(this), value);
        vm.prank(address(this), env.origin);
        (bool ok, bytes memory ret) = delegator.run{value: value}(address(approvals), data);

        bytes4 selector = data.length >= 4 ? bytes4(data[:4]) : bytes4(0);
        uint256 words = _argumentWords(selector);
        if (words != 0) {
            assert(!ok);
            if (value == 0 && data.length >= 4 + 32 * words) {
                assert(ret.length == 4 && bytes4(ret) == Approvals.DelegateCallRefused.selector);
            }
        }
        if (ok) assert(selector == approvals.approved.selector && value == 0);
    }

    /// @notice No delegatecall changes the storage of the delegating account or of the contract:
    /// no plain slot, array element or mapping entry of depth one, two or three, at base slots 0
    /// to 15 and any keys. It moves none of the contract's ether either.
    function check_delegatecallChangesNoStorage(bytes calldata data, uint256 value, Elsewhere memory e, Env memory env)
        public
    {
        Delegator delegator = new Delegator();
        vm.setArbitraryStorage(address(delegator));
        _setEnvironment(env);
        bytes32[5] memory slots = _otherSlots(e);
        uint256[5] memory own;
        uint256[5] memory theirs;
        for (uint256 i = 0; i < 5; i++) {
            own[i] = uint256(vm.load(address(delegator), slots[i]));
            theirs[i] = _load(slots[i]);
        }

        vm.deal(address(this), value);
        vm.prank(address(this), env.origin);
        delegator.run{value: value}(address(approvals), data);

        for (uint256 i = 0; i < 5; i++) {
            assert(uint256(vm.load(address(delegator), slots[i])) == own[i]);
            assert(_load(slots[i]) == theirs[i]);
        }
        assert(address(approvals).balance == 0);
    }

    // ---- A successful approve writes the design's word and nothing else ----

    /// @notice An approve call from any caller, in any environment, succeeds exactly when no value
    /// is sent, every argument is non-zero and the caller's word for the state its code is in is
    /// zero. It then sets that word, at the design's slot for (caller, networkId, changeId), to
    /// the block number with the caller's code facts above it, and leaves the caller's other word
    /// as it was. A refused call leaves both words as they were.
    function check_approveSetsTheDesignsWord(address caller, Approval memory ap, uint256 value, Env memory env) public {
        vm.assume(ap.kind >= TRANSACTION && ap.kind <= PROPOSAL);
        // Block 0 has no transactions, and 2^64 blocks are out of reach.
        vm.assume(env.blockNumber >= 1 && env.blockNumber <= type(uint64).max);
        _setEnvironment(env);
        bytes32 changeId = changeIdOf(ap.kind, idFor(ap.kind, ap.a, ap.b));
        Pair memory before = _pair(caller, ap.networkId, changeId);

        (bool ok,) = _call(caller, _approveCall(ap), value, env);

        _assertOutcome(caller, ap.networkId, changeId, before, ok, value == 0 && _argumentsNonZero(ap), env.blockNumber);
    }

    /// @notice A successful approve changes no other storage: no plain slot, no array element and
    /// no mapping entry of depth one, two or three, at base slots 0 to 15 and any keys, other than
    /// the design's word.
    function check_approveWritesNothingElse(address caller, Approval memory ap, Elsewhere memory e, Env memory env)
        public
    {
        vm.assume(ap.kind >= TRANSACTION && ap.kind <= PROPOSAL);
        _setEnvironment(env);
        bytes32 changeId = changeIdOf(ap.kind, idFor(ap.kind, ap.a, ap.b));
        // The one word an approval writes: base slot 0 for a caller with code and 1 for a caller
        // without, keys (caller, networkId, changeId).
        vm.assume(
            e.base != rootOf(caller) || e.k1 != bytes32(uint256(uint160(caller))) || e.k2 != ap.networkId
                || e.k3 != changeId
        );

        bytes32[5] memory slots = _otherSlots(e);
        uint256[5] memory before;
        for (uint256 i = 0; i < 5; i++) {
            before[i] = _load(slots[i]);
        }

        (bool ok,) = _call(caller, _approveCall(ap), 0, env);
        vm.assume(ok);

        for (uint256 i = 0; i < 5; i++) {
            assert(_load(slots[i]) == before[i]);
        }
    }

    // ---- helpers ----

    /// @dev Sets every field of `env`, gives `CODED` and `SHORT` their code and makes the
    /// contract's storage arbitrary.
    function _setEnvironment(Env memory env) internal {
        vm.roll(env.blockNumber);
        vm.chainId(env.chainId);
        vm.warp(env.timestamp);
        vm.coinbase(env.coinbase);
        // PREVRANDAO is the opcode DIFFICULTY was; Halmos sets it through vm.difficulty.
        vm.difficulty(env.prevrandao);
        vm.fee(env.baseFee);
        // `head`, then 20 more bytes: the length of an EIP-7702 account's code.
        vm.etch(CODED, abi.encodePacked(env.head, bytes20(0)));
        vm.etch(SHORT, abi.encodePacked(env.only));
        vm.setArbitraryStorage(address(approvals));
    }

    /// @dev Makes one plain call from `caller`, with `env.origin` as `tx.origin` and `value` wei,
    /// and returns the outcome.
    function _call(address caller, bytes memory data, uint256 value, Env memory env)
        internal
        returns (bool ok, bytes memory ret)
    {
        vm.deal(caller, value);
        vm.prank(caller, env.origin);
        (ok, ret) = address(approvals).call{value: value}(data);
    }

    function _load(bytes32 slot) internal view returns (uint256) {
        return uint256(vm.load(address(approvals), slot));
    }

    /// @dev Both words of (w, networkId, changeId), read at the design's slots.
    function _pair(address w, bytes32 networkId, bytes32 changeId) internal view returns (Pair memory p) {
        p.withCode = _load(slotOf(w, networkId, changeId, WITH_CODE));
        p.withoutCode = _load(slotOf(w, networkId, changeId, WITHOUT_CODE));
    }

    /// @dev Both words of (w, networkId, changeId) are as they were in `before`.
    function _assertUnchanged(address w, bytes32 networkId, bytes32 changeId, Pair memory before) internal view {
        Pair memory afterCall = _pair(w, networkId, changeId);
        assert(afterCall.withCode == before.withCode);
        assert(afterCall.withoutCode == before.withoutCode);
    }

    /// @dev What an approve call from `caller` in block `blockNumber` did. It succeeded exactly
    /// when it was `wellFormed` and the caller's word for the state its code is in was zero. That
    /// word is then the block number with the caller's code facts above it, or as it was when the
    /// call was refused, and the caller's other word is as it was.
    function _assertOutcome(
        address caller,
        bytes32 networkId,
        bytes32 changeId,
        Pair memory before,
        bool ok,
        bool wellFormed,
        uint256 blockNumber
    ) internal view {
        uint56 facts = factsOf(caller);
        Pair memory afterCall = _pair(caller, networkId, changeId);
        if (facts == 0) {
            assert(ok == (wellFormed && before.withoutCode == 0));
            assert(afterCall.withoutCode == (ok ? blockNumber : before.withoutCode));
            assert(afterCall.withCode == before.withCode);
        } else {
            assert(ok == (wellFormed && before.withCode == 0));
            assert(afterCall.withCode == (ok ? wordOf(blockNumber, facts) : before.withCode));
            assert(afterCall.withoutCode == before.withoutCode);
        }
    }

    function _approveCall(Approval memory ap) internal pure returns (bytes memory) {
        return callFor(ap.kind, ap.networkId, ap.a, ap.b);
    }

    function _argumentsNonZero(Approval memory ap) internal pure returns (bool) {
        return ap.networkId != 0 && ap.a != 0 && (ap.kind != TRANSACTION || ap.b != 0);
    }

    /// @dev The number of argument words of an approve function, or zero for any other selector.
    function _argumentWords(bytes4 selector) internal pure returns (uint256) {
        if (selector == Approvals.approveTransaction.selector) return 3;
        if (selector == Approvals.approveValidatorKeys.selector) return 2;
        if (selector == Approvals.approveProposal.selector) return 2;
        return 0;
    }

    /// @dev A plain slot, an array element, and mapping entries of depth one, two and three, all
    /// at the base slot `e.base` picks, with keys `e.k1`, `e.k2` and `e.k3`.
    function _otherSlots(Elsewhere memory e) internal pure returns (bytes32[5] memory slots) {
        bytes32 base = _constantBase(e.base);
        slots[0] = base;
        slots[1] = bytes32(uint256(keccak256(abi.encode(base))) + uint256(e.k1));
        slots[2] = keccak256(abi.encode(e.k1, base));
        slots[3] = keccak256(abi.encode(e.k2, slots[2]));
        slots[4] = keccak256(abi.encode(e.k3, slots[3]));
    }

    /// @dev `choice` as a constant on each path, which the storage model needs for a base slot.
    /// halmos.toml sets the loop bound above BASES, so every choice is reached.
    function _constantBase(uint8 choice) internal pure returns (bytes32) {
        vm.assume(choice < BASES);
        for (uint256 i = 0; i < BASES; i++) {
            if (i == choice) return bytes32(i);
        }
        revert();
    }
}
