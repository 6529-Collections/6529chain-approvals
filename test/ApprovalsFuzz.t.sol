// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {Vm} from "forge-std/Test.sol";
import {Base} from "./utils/Base.sol";
import {Approvals} from "../src/Approvals.sol";
import {TestWallet} from "./utils/Wallets.sol";

/// @notice Fuzz tests: the design's rules over random wallets, code, networks, ids and blocks.
contract ApprovalsFuzzTest is Base {
    /// @dev Any wallet with code, any non-zero arguments, any block: the event, the code facts,
    /// the word and its slot are exactly the design's, and the other mapping stays empty.
    function testFuzz_recordMatchesDesign(
        address w,
        bytes memory code,
        uint8 kindSeed,
        bytes32 networkId,
        bytes32 a,
        bytes32 b,
        uint64 blockNumber
    ) public {
        _assumeUsableAddress(w);
        _giveCode(w, code);
        vm.assume(networkId != 0 && a != 0 && b != 0);
        blockNumber = uint64(bound(blockNumber, 1, type(uint64).max));
        uint8 kind = uint8(bound(kindSeed, 1, 3));
        vm.roll(blockNumber);

        bytes32 changeId = changeIdOf(kind, idFor(kind, a, b));
        vm.recordLogs();
        vm.prank(w);
        (bool ok,) = address(approvals).call(callFor(kind, networkId, a, b));
        assertTrue(ok);

        Vm.Log[] memory logs = vm.getRecordedLogs();
        assertEq(logs.length, 1);
        assertEq(logs[0].emitter, address(approvals));
        assertEq(logs[0].topics.length, 4);
        assertEq(logs[0].topics[0], APPROVED_TOPIC);
        assertEq(logs[0].topics[1], bytes32(uint256(uint160(w))));
        assertEq(logs[0].topics[2], networkId);
        assertEq(logs[0].topics[3], changeId);
        uint56 facts = factsOfCode(w.code);
        assertGt(facts, 0);
        assertEq(logs[0].data, abi.encode(uint256(facts)));

        assertEq(approvals.approved(w, networkId, changeId), blockNumber);
        assertEq(wordAt(w, networkId, changeId, WITH_CODE), wordOf(blockNumber, facts));
        assertEq(wordAt(w, networkId, changeId, WITHOUT_CODE), 0);
    }

    /// @dev Any code at all, a delegation designator and code of one byte included: the facts are
    /// the code's length and its first three bytes, with zeros where it is shorter.
    function testFuzz_codeFactsAreLengthAndFirstThreeBytes(bytes memory code, bytes32 a) public {
        vm.assume(code.length > 0 && code.length <= 24_576 && a != 0);
        // On Ethereum no contract has code that begins 0xef (EIP-3541) and only an EIP-7702
        // delegation does, which is 23 bytes; Forge refuses to etch any other.
        vm.assume(code[0] != 0xef);
        address w = address(0xFAC75);
        vm.etch(w, code);
        uint256 prefix = uint256(uint8(code[0])) << 16;
        if (code.length > 1) prefix |= uint256(uint8(code[1])) << 8;
        if (code.length > 2) prefix |= uint256(uint8(code[2]));
        uint256 want = (code.length << 24) | prefix;

        vm.recordLogs();
        vm.prank(w);
        approvals.approveProposal(NETWORK_ID_K1, a);
        Vm.Log[] memory logs = vm.getRecordedLogs();
        assertEq(logs[0].data, abi.encode(want));
        assertEq(wordAt(w, NETWORK_ID_K1, changeIdOf(PROPOSAL, a), WITH_CODE) >> 64, want);
        assertEq(uint256(factsOfCode(code)), want);
    }

    /// @dev One wallet, one id, calls in any order while its code comes and goes: each mapping
    /// takes the first call made in its state and no other, and a word never changes.
    function testFuzz_oncePerState(bytes32 a, uint8[8] memory steps) public {
        vm.assume(a != 0);
        address w = address(0x57A7E);
        bytes32 changeId = changeIdOf(PROPOSAL, a);
        uint256[2] memory want;
        for (uint256 i = 0; i < steps.length; i++) {
            bool hasCode = steps[i] % 2 == 1;
            vm.etch(w, hasCode ? abi.encodePacked(hex"60", steps[i]) : bytes(""));
            vm.roll(1000 + i);
            uint256 root = hasCode ? WITH_CODE : WITHOUT_CODE;
            vm.prank(w);
            (bool ok, bytes memory ret) = address(approvals).call(proposalCall(NETWORK_ID_K1, a));
            if (want[root] == 0) {
                assertTrue(ok);
                want[root] = wordFor(w, 1000 + i);
            } else {
                assertFalse(ok);
                assertEq(bytes4(ret), Approvals.AlreadyApproved.selector);
            }
            assertEq(wordAt(w, NETWORK_ID_K1, changeId, WITH_CODE), want[WITH_CODE]);
            assertEq(wordAt(w, NETWORK_ID_K1, changeId, WITHOUT_CODE), want[WITHOUT_CODE]);
            assertEq(approvals.approved(w, NETWORK_ID_K1, changeId), want[WITH_CODE] & type(uint64).max);
        }
    }

    /// @dev A repeat reverts at any later block, and the word keeps the first block.
    function testFuzz_repeatRevertsAndWordStays(uint8 kindSeed, bytes32 networkId, bytes32 a, bytes32 b, uint64 gap)
        public
    {
        vm.assume(networkId != 0 && a != 0 && b != 0);
        uint8 kind = uint8(bound(kindSeed, 1, 3));
        vm.roll(100);
        wallet.exec(address(approvals), callFor(kind, networkId, a, b));
        vm.roll(100 + uint256(bound(gap, 0, type(uint32).max)));

        vm.expectRevert(Approvals.AlreadyApproved.selector);
        wallet.exec(address(approvals), callFor(kind, networkId, a, b));
        assertEq(approvals.approved(address(wallet), networkId, changeIdOf(kind, idFor(kind, a, b))), 100);
    }

    /// @dev One id under three kinds is three different records; none answers for another.
    function testFuzz_kindsNeverCollide(bytes32 id, bytes32 txId, bytes32 signersHash) public pure {
        bytes32 c1 = changeIdOf(TRANSACTION, id);
        bytes32 c2 = changeIdOf(VALIDATOR_KEYS, id);
        bytes32 c3 = changeIdOf(PROPOSAL, id);
        assertTrue(c1 != c2 && c2 != c3 && c1 != c3);
        // A kind-1 id is never the raw digest of kind 2 or 3 with the same bytes.
        bytes32 k1 = changeIdOf(TRANSACTION, txApprovalId(txId, signersHash));
        assertTrue(k1 != changeIdOf(VALIDATOR_KEYS, txId));
        assertTrue(k1 != changeIdOf(PROPOSAL, txId));
    }

    /// @dev Any address without code is recorded, under its own address only, as a call made
    /// without code: zero facts, the other mapping empty, and nothing for `approved` to show.
    function testFuzz_keyWalletIsRecordedWithoutCode(
        address key,
        uint8 kindSeed,
        bytes32 networkId,
        bytes32 a,
        bytes32 b
    ) public {
        _assumeUsableAddress(key);
        vm.assume(key.code.length == 0);
        vm.assume(networkId != 0 && a != 0 && b != 0);
        uint8 kind = uint8(bound(kindSeed, 1, 3));
        bytes32 changeId = changeIdOf(kind, idFor(kind, a, b));
        vm.recordLogs();
        vm.prank(key, key);
        (bool ok,) = address(approvals).call(callFor(kind, networkId, a, b));
        assertTrue(ok);
        Vm.Log[] memory logs = vm.getRecordedLogs();
        assertEq(logs[0].topics[1], bytes32(uint256(uint160(key))));
        assertEq(logs[0].data, abi.encode(uint256(0)));
        assertEq(wordAt(key, networkId, changeId, WITHOUT_CODE), block.number);
        assertEq(wordAt(key, networkId, changeId, WITH_CODE), 0);
        assertEq(approvals.approved(key, networkId, changeId), 0);
        assertEq(approvals.approved(address(wallet), networkId, changeId), 0);
        assertEq(wordAt(address(wallet), networkId, changeId, WITHOUT_CODE), 0);
    }

    /// @dev Any EIP-7702 account is recorded, whatever it delegates to, with the same facts: 23
    /// bytes that begin 0xef0100.
    function testFuzz_delegatedAccountIsRecorded(address account, address target, uint8 kindSeed, bytes32 a) public {
        _assumeUsableAddress(account);
        vm.assume(account.code.length == 0);
        vm.assume(a != 0);
        uint8 kind = uint8(bound(kindSeed, 1, 3));
        bytes32 changeId = changeIdOf(kind, idFor(kind, a, a));
        makeDelegated(account, target);
        vm.prank(account);
        (bool ok,) = address(approvals).call(callFor(kind, NETWORK_ID_K1, a, a));
        assertTrue(ok);
        assertEq(approvals.approved(account, NETWORK_ID_K1, changeId), block.number);
        assertEq(wordAt(account, NETWORK_ID_K1, changeId, WITH_CODE), wordOf(block.number, DELEGATED_FACTS));
    }

    /// @dev A contract with any code approves.
    function testFuzz_anyOtherCodeApproves(bytes memory code, bytes32 a) public {
        address w = address(0xC0DE);
        _giveCode(w, code);
        vm.assume(a != 0);
        vm.prank(w);
        approvals.approveProposal(NETWORK_ID_K1, a);
        assertGt(approvals.approved(w, NETWORK_ID_K1, changeIdOf(PROPOSAL, a)), 0);
    }

    /// @dev A zero argument is refused in any position.
    function testFuzz_zeroArgumentReverts(uint8 kindSeed, uint8 zeroAt, bytes32 networkId, bytes32 a, bytes32 b)
        public
    {
        vm.assume(networkId != 0 && a != 0 && b != 0);
        uint8 kind = uint8(bound(kindSeed, 1, 3));
        uint8 slots = kind == TRANSACTION ? 3 : 2;
        zeroAt = uint8(bound(zeroAt, 0, slots - 1));
        if (zeroAt == 0) networkId = 0;
        else if (zeroAt == 1) a = 0;
        else b = 0;
        vm.expectRevert(Approvals.ZeroArgument.selector);
        wallet.exec(address(approvals), callFor(kind, networkId, a, b));
    }

    /// @dev For kinds 2 and 3, the second argument of the helper is unused; a zero there is fine.
    function testFuzz_digestKindsIgnoreSecondHelperArgument(uint8 kindSeed, bytes32 a) public {
        vm.assume(a != 0);
        uint8 kind = uint8(bound(kindSeed, 2, 3));
        wallet.exec(address(approvals), callFor(kind, NETWORK_ID_K1, a, 0));
        assertGt(approvals.approved(address(wallet), NETWORK_ID_K1, changeIdOf(kind, a)), 0);
    }

    /// @dev Any value sent with any call is refused, and the balance stays zero.
    function testFuzz_valueReverts(uint8 kindSeed, bytes32 a, bytes32 b, uint96 value) public {
        vm.assume(a != 0 && b != 0);
        value = uint96(bound(value, 1, type(uint96).max));
        uint8 kind = uint8(bound(kindSeed, 1, 3));
        vm.deal(address(wallet), value);
        vm.expectRevert();
        wallet.exec{value: value}(address(approvals), callFor(kind, NETWORK_ID_K1, a, b));
        assertEq(address(approvals).balance, 0);
    }

    /// @dev Any calldata that is not one of the four functions reverts and changes nothing.
    function testFuzz_unknownCalldataReverts(bytes calldata data) public {
        if (data.length >= 4) {
            bytes4 sel = bytes4(data[:4]);
            vm.assume(
                sel != Approvals.approveTransaction.selector && sel != Approvals.approveValidatorKeys.selector
                    && sel != Approvals.approveProposal.selector && sel != approvals.approved.selector
            );
        }
        vm.record();
        (bool ok,) = address(wallet).call(abi.encodeCall(TestWallet.exec, (address(approvals), data)));
        assertFalse(ok);
        (, bytes32[] memory writes) = vm.accesses(address(approvals));
        assertEq(writes.length, 0);
    }

    /// @dev A delegatecall is refused for any arguments.
    function testFuzz_delegatecallReverts(uint8 kindSeed, bytes32 networkId, bytes32 a, bytes32 b) public {
        uint8 kind = uint8(bound(kindSeed, 1, 3));
        vm.expectRevert(Approvals.DelegateCallRefused.selector);
        wallet.execDelegate(address(approvals), callFor(kind, networkId, a, b));
    }

    // ---- helpers ----

    function _assumeUsableAddress(address w) internal view {
        vm.assume(w != address(0) && w != address(approvals) && w != address(vm) && w != address(this));
        vm.assume(w != CONSOLE && w != CREATE2_FACTORY && w != DEFAULT_TEST_CONTRACT);
        vm.assume(uint160(w) > 0x1ff); // keep clear of precompiles
    }

    /// @dev Gives `w` non-empty code that is not a delegation designator.
    function _giveCode(address w, bytes memory code) internal {
        if (code.length == 0 || uint8(code[0]) == 0xef) code = bytes.concat(hex"00", code);
        if (code.length > 24_576) code = hex"00";
        vm.etch(w, code);
    }
}
