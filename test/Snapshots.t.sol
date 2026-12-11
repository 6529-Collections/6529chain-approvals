// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {Base} from "./utils/Base.sol";
import {Approvals} from "../src/Approvals.sol";

/// @notice The deployed code is the reviewed code. test/snapshots/ holds the hashes of the
/// reviewed build (tools/snapshots.py writes them); any change to the source, the settings or the
/// compiler fails here until the snapshots are written again on purpose.
contract SnapshotsTest is Base {
    function _code() internal view returns (string memory) {
        return vm.readFile("test/snapshots/Approvals.code.json");
    }

    /// @dev The creation code, which with the salt fixes a CREATE2 address, is the reviewed one.
    function test_initCodeIsTheReviewedOne() public view {
        string memory json = _code();
        bytes memory init = type(Approvals).creationCode;
        assertEq(init.length, vm.parseJsonUint(json, ".initCodeLength"));
        assertEq(keccak256(init), vm.parseJsonBytes32(json, ".initCodeHash"));
    }

    /// @dev The deployed runtime is the reviewed one, with this contract's own address written at
    /// the immutable's place and nowhere else.
    function test_runtimeIsTheReviewedOne() public view {
        string memory json = _code();
        bytes memory code = address(approvals).code;
        uint256 start = vm.parseJsonUint(json, ".immutableSelf[0].start");
        assertEq(code.length, vm.parseJsonUint(json, ".runtimeLength"));
        assertEq(vm.parseJsonUint(json, ".immutableSelf[0].length"), 32);

        bytes32 self;
        assembly ("memory-safe") {
            self := mload(add(add(code, 32), start))
        }
        assertEq(self, bytes32(uint256(uint160(address(approvals)))));
        for (uint256 i = 0; i < 32; i++) {
            code[start + i] = 0;
        }
        assertEq(keccak256(code), vm.parseJsonBytes32(json, ".runtimeHashWithSelfZeroed"));
    }

    /// @dev The build's external functions are exactly the four the design names, and it has no
    /// fallback or receive function. It reads the ABI of the build this test runs against, in
    /// out/, so a function or fallback added to src/ fails here even when test/snapshots/ is
    /// written again to match.
    function test_exactlyFourFunctions() public view {
        string memory json = vm.readFile("out/Approvals.sol/Approvals.json");
        // Forge writes methodIdentifiers sorted by signature.
        string[] memory signatures = vm.parseJsonKeys(json, ".methodIdentifiers");
        assertEq(signatures.length, 4);
        assertEq(signatures[0], "approveProposal(bytes32,bytes32)");
        assertEq(signatures[1], "approveTransaction(bytes32,bytes32,bytes32)");
        assertEq(signatures[2], "approveValidatorKeys(bytes32,bytes32)");
        assertEq(signatures[3], "approved(address,bytes32,bytes32)");
        assertEq(bytes4(keccak256(bytes(signatures[0]))), Approvals.approveProposal.selector);
        assertEq(bytes4(keccak256(bytes(signatures[1]))), Approvals.approveTransaction.selector);
        assertEq(bytes4(keccak256(bytes(signatures[2]))), Approvals.approveValidatorKeys.selector);
        assertEq(bytes4(keccak256(bytes(signatures[3]))), approvals.approved.selector);

        string[] memory types = abi.decode(vm.parseJson(json, ".abi[*].type"), (string[]));
        uint256 functions;
        for (uint256 i = 0; i < types.length; i++) {
            bytes32 t = keccak256(bytes(types[i]));
            assertTrue(t != keccak256("fallback"), "the build has a fallback function");
            assertTrue(t != keccak256("receive"), "the build has a receive function");
            if (t == keccak256("function")) functions++;
        }
        assertEq(functions, 4);

        // The snapshot records the same four.
        string[] memory recorded = vm.parseJsonKeys(vm.readFile("test/snapshots/Approvals.abi.json"), ".selectors");
        assertEq(recorded.length, 4);
        for (uint256 i = 0; i < 4; i++) {
            assertEq(recorded[i], signatures[i]);
        }
    }
}
