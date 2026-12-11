// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {Vm} from "forge-std/Test.sol";
import {Base} from "./utils/Base.sol";
import {Approvals} from "../src/Approvals.sol";

/// @notice Fuzz tests over the parts of a call the other suites hold fixed: bytes after the
/// arguments, and the chain id, timestamp, `tx.origin`, coinbase, prevrandao, base fee and gas
/// price. Whatever they are, an approve call writes exactly one word, the caller's own, at the
/// design's slot, and any other call writes nothing. A change that recorded in another account's
/// name under some environment, or for some calldata length, fails here.
contract ApprovalsEnvironmentTest is Base {
    /// @notice Everything about the block and the transaction that a call could read.
    struct Env {
        uint64 blockNumber;
        uint64 chainId;
        uint64 timestamp;
        address origin;
        address coinbase;
        uint256 prevrandao;
        uint64 baseFee;
        uint64 gasPrice;
    }

    /// @notice An approve call's kind and arguments, and how many trailing bytes follow them.
    struct Call {
        uint8 kindSeed;
        bytes32 networkId;
        bytes32 a;
        bytes32 b;
        uint8 trailingSeed;
    }

    /// @dev Each approve call, with 0 to 192 trailing bytes, from any caller, with or without code,
    /// in any environment: it succeeds, writes exactly the caller's word at the design's slot for
    /// the state its code is in, sets it to the block number and the caller's code facts, and logs
    /// one event that names the caller and carries those facts.
    function testFuzz_approveWithTrailingBytesWritesOnlyTheCallersWord(
        address caller,
        uint8 codeSeed,
        Call memory c,
        bytes32[6] memory fill,
        Env memory env
    ) public {
        _assumeCaller(caller);
        _dress(caller, codeSeed);
        vm.assume(c.networkId != 0 && c.a != 0 && c.b != 0);
        uint8 kind = uint8(bound(c.kindSeed, TRANSACTION, PROPOSAL));
        uint256 blockNumber = _setEnvironment(env);
        bytes memory data = bytes.concat(callFor(kind, c.networkId, c.a, c.b), _prefix(fill, c.trailingSeed % 193));
        bytes32 changeId = changeIdOf(kind, idFor(kind, c.a, c.b));

        vm.record();
        vm.recordLogs();
        vm.prank(caller, env.origin);
        (bool ok,) = address(approvals).call(data);
        assertTrue(ok, "refused");

        _assertOneWrite(caller, c.networkId, changeId, blockNumber);
        Vm.Log[] memory logs = vm.getRecordedLogs();
        assertEq(logs.length, 1, "logs");
        assertEq(logs[0].topics[2], c.networkId, "network topic");
        assertEq(logs[0].topics[3], changeId, "changeId topic");
        _assertEvent(logs[0], caller, data);
    }

    /// @dev Any call of 0 to 260 bytes, from any caller, in any environment, whose first four
    /// bytes are one of the contract's selectors or any other value: it either writes nothing, or
    /// succeeds as an approve call and writes the caller's word for its own arguments.
    function testFuzz_anyCallWritesAtMostTheCallersWord(
        address caller,
        uint8 codeSeed,
        uint8 selectorSeed,
        bytes4 otherSelector,
        bytes32[8] memory fill,
        uint16 lengthSeed,
        Env memory env
    ) public {
        _assumeCaller(caller);
        _dress(caller, codeSeed);
        _setEnvironment(env);
        bytes4[5] memory selectors = [
            Approvals.approveTransaction.selector,
            Approvals.approveValidatorKeys.selector,
            Approvals.approveProposal.selector,
            approvals.approved.selector,
            otherSelector
        ];
        bytes memory data = bytes.concat(selectors[selectorSeed % 5], _prefix(fill, 256));
        uint256 length = lengthSeed % 261;
        assembly ("memory-safe") {
            mstore(data, length)
        }

        vm.record();
        vm.recordLogs();
        vm.prank(caller, env.origin);
        (bool ok,) = address(approvals).call(data);
        (, bytes32[] memory writes) = vm.accesses(address(approvals));
        Vm.Log[] memory logs = vm.getRecordedLogs();
        if (writes.length == 0) {
            // No write, no event: a refused or read-only call logs nothing that a receipt keeps.
            if (ok) assertEq(logs.length, 0, "a call that wrote nothing logged");
            return;
        }

        assertTrue(ok, "a refused call wrote");
        assertEq(writes.length, 1, "writes");
        assertEq(writes[0], _expectedSlot(caller, data), "slot");
        // The one event names the caller and the same network and changeId as the word.
        assertEq(logs.length, 1, "logs");
        _assertEvent(logs[0], caller, data);
    }

    /// @dev Whole approve calls of any total length up to 4,096 bytes, the tail filled from a seed,
    /// from any caller, in any environment: exactly the caller's word is written, and the event
    /// names the caller, the network and the changeId of the call's own arguments.
    function testFuzz_longApproveCallsWriteOnlyTheCallersWord(
        address caller,
        uint8 codeSeed,
        Call memory c,
        uint16 totalSeed,
        bytes32 tailSeed,
        Env memory env
    ) public {
        _assumeCaller(caller);
        _dress(caller, codeSeed);
        vm.assume(c.networkId != 0 && c.a != 0 && c.b != 0);
        uint8 kind = uint8(bound(c.kindSeed, TRANSACTION, PROPOSAL));
        uint256 blockNumber = _setEnvironment(env);
        bytes memory head = callFor(kind, c.networkId, c.a, c.b);
        uint256 total = bound(totalSeed, head.length, 4096);
        bytes memory data = bytes.concat(head, _tail(tailSeed, total - head.length));
        assertEq(data.length, total);
        bytes32 changeId = changeIdOf(kind, idFor(kind, c.a, c.b));

        vm.record();
        vm.recordLogs();
        vm.prank(caller, env.origin);
        (bool ok,) = address(approvals).call(data);
        assertTrue(ok, "refused");
        _assertOneWrite(caller, c.networkId, changeId, blockNumber);
        Vm.Log[] memory logs = vm.getRecordedLogs();
        assertEq(logs.length, 1, "logs");
        _assertEvent(logs[0], caller, data);
    }

    /// @dev The recorded call wrote exactly one word: the one `caller` has for the state its code
    /// is in, at the slot the design gives, holding the block number and the code facts.
    function _assertOneWrite(address caller, bytes32 networkId, bytes32 changeId, uint256 blockNumber) internal {
        (, bytes32[] memory writes) = vm.accesses(address(approvals));
        assertEq(writes.length, 1, "writes");
        assertEq(writes[0], slotOf(caller, networkId, changeId, rootOf(caller)), "slot");
        assertEq(wordAt(caller, networkId, changeId, rootOf(caller)), wordFor(caller, blockNumber), "word");
    }

    /// @dev The event of an approve call `data` from `caller`, checked in full.
    function _assertEvent(Vm.Log memory log, address caller, bytes memory data) internal view {
        bytes4 selector = bytes4(data);
        uint8 kind = selector == Approvals.approveTransaction.selector
            ? TRANSACTION
            : selector == Approvals.approveValidatorKeys.selector ? VALIDATOR_KEYS : PROPOSAL;
        assertEq(log.emitter, address(approvals), "emitter");
        assertEq(log.topics.length, 4, "topic count");
        assertEq(log.topics[0], APPROVED_TOPIC, "event topic");
        assertEq(log.topics[1], bytes32(uint256(uint160(caller))), "wallet topic");
        assertEq(log.topics[2], _word(data, 0), "network topic");
        assertEq(log.topics[3], changeIdOf(kind, idFor(kind, _word(data, 1), _word(data, 2))), "changeId topic");
        assertEq(log.data, abi.encode(uint256(factsOf(caller))), "data");
    }

    /// @dev `length` bytes drawn from a seed, by hashing it with a counter.
    function _tail(bytes32 seed, uint256 length) internal pure returns (bytes memory out) {
        out = new bytes(length);
        for (uint256 i = 0; i < length; i += 32) {
            bytes32 chunk = keccak256(abi.encode(seed, i));
            for (uint256 j = 0; j < 32 && i + j < length; j++) {
                out[i + j] = chunk[j];
            }
        }
    }

    // ---- helpers ----

    /// @dev Sets every field of `env` and returns the block number, which is never 0.
    function _setEnvironment(Env memory env) internal returns (uint256 blockNumber) {
        blockNumber = bound(env.blockNumber, 1, type(uint64).max);
        vm.roll(blockNumber);
        vm.chainId(env.chainId);
        vm.warp(env.timestamp);
        vm.coinbase(env.coinbase);
        vm.prevrandao(env.prevrandao);
        vm.fee(env.baseFee);
        vm.txGasPrice(env.gasPrice);
    }

    /// @dev The first `length` bytes of the words in `fill`.
    function _prefix(bytes32[6] memory fill, uint256 length) internal pure returns (bytes memory out) {
        out = abi.encodePacked(fill);
        assembly ("memory-safe") {
            mstore(out, length)
        }
    }

    function _prefix(bytes32[8] memory fill, uint256 length) internal pure returns (bytes memory out) {
        out = abi.encodePacked(fill);
        assembly ("memory-safe") {
            mstore(out, length)
        }
    }

    /// @dev The design's slot for the approve call in `data`, made by `caller` in the state its
    /// code is in. Fails for data that is not a whole approve call, since no such call may write.
    function _expectedSlot(address caller, bytes memory data) internal view returns (bytes32) {
        bytes4 selector = bytes4(data);
        uint256 words = selector == Approvals.approveTransaction.selector ? 3 : 2;
        require(
            selector == Approvals.approveTransaction.selector || selector == Approvals.approveValidatorKeys.selector
                || selector == Approvals.approveProposal.selector,
            "a call that is not an approve call wrote"
        );
        require(data.length >= 4 + 32 * words, "a short call wrote");
        (bytes32 networkId, bytes32 a, bytes32 b) = (_word(data, 0), _word(data, 1), _word(data, 2));
        uint8 kind = selector == Approvals.approveTransaction.selector
            ? TRANSACTION
            : selector == Approvals.approveValidatorKeys.selector ? VALIDATOR_KEYS : PROPOSAL;
        return slotOf(caller, networkId, changeIdOf(kind, idFor(kind, a, b)), rootOf(caller));
    }

    /// @dev Argument word `i` of `data`, or zero past its end.
    function _word(bytes memory data, uint256 i) internal pure returns (bytes32 w) {
        if (data.length < 4 + 32 * (i + 1)) return 0;
        assembly ("memory-safe") {
            w := mload(add(add(data, 36), mul(i, 32)))
        }
    }

    function _assumeCaller(address caller) internal view {
        vm.assume(caller != address(vm) && caller != CONSOLE && caller != address(this));
    }

    /// @dev Leaves a third of the callers as they are, gives a third plain code and makes a third
    /// EIP-7702 accounts, so that each test meets callers with and without code. An address that
    /// has code already, or sits among the precompiles, is left alone.
    function _dress(address caller, uint8 codeSeed) internal {
        if (caller.code.length != 0 || uint160(caller) <= 0xffff) return;
        if (codeSeed % 3 == 1) vm.etch(caller, abi.encodePacked(hex"60", codeSeed, hex"00"));
        else if (codeSeed % 3 == 2) makeDelegated(caller, address(wallet));
    }
}
