// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {Test} from "forge-std/Test.sol";
import {ApprovalsMedusa} from "./ApprovalsMedusa.sol";

/// @notice Runs the Medusa harness under Forge too, so a change that breaks the harness fails
/// `forge test` on every pull request, not only the Medusa campaigns.
contract ApprovalsMedusaTest is Test {
    ApprovalsMedusa internal harness;

    function setUp() public {
        vm.roll(1);
        harness = new ApprovalsMedusa();
        // Ether for the sendEther action. Medusa's own run starts the harness with none.
        vm.deal(address(harness), 100 ether);
        targetContract(address(harness));
    }

    /// The harness's model agrees with the contract over random call sequences.
    /// forge-config: default.invariant.runs = 64
    /// forge-config: default.invariant.depth = 64
    /// forge-config: deep.invariant.runs = 512
    /// forge-config: deep.invariant.depth = 128
    function invariant_MedusaPropertiesHold() public view {
        _assertProperties();
    }

    /// Each action reaches the contract and gets the outcome the model predicts, so a passing
    /// campaign is not a campaign of calls the harness turned away.
    function test_HarnessActionsReachState() public {
        harness.approve(0, 0, 0, 0, 0);
        harness.approve(0, 1, 0, 0, 0);
        harness.approve(1, 2, 1, 3, 1);
        assertEq(harness.modelRecords(), 3);
        // A repeat is refused and changes nothing.
        vm.roll(2);
        harness.approve(0, 0, 0, 0, 0);
        assertEq(harness.modelRecords(), 3);

        harness.approveWithZero(0, 0, 0, 0, 0, 2);
        harness.approveByDelegatecall(2, 0, 0, 0, 0);
        harness.callUnknownFunction(0, 0xdeadbeef, 1);
        assertEq(harness.modelRecords(), 3);
        // A contract with no code yet is recorded under its own address, as a call made without
        // code.
        harness.approveFromConstructor(1, 0, 0, 0, false);
        assertEq(harness.modelRecords(), 4);
        assertEq(harness.touchedCount(), 8);
        // The same, and then the deployed contract's own call is recorded too.
        harness.approveFromConstructor(2, 0, 1, 0, true);
        assertEq(harness.modelRecords(), 6);
        assertEq(harness.touchedCount(), 9);
        // Ether reaches a wallet and is refused by the contract, with a call and without one.
        harness.sendEther(1, true, 0, 0, 0, 1 ether);
        harness.sendEther(1, false, 0, 0, 0, 1 ether);
        assertEq(address(harness.actors(1)).balance, 2 ether);
        assertEq(address(harness.approvals()).balance, 0);
        assertEq(harness.touchedCount(), 10);
        _assertProperties();
    }

    function _assertProperties() internal view {
        assertTrue(harness.property_ModelPredictsEveryOutcome(), harness.lastMismatch());
        assertTrue(harness.property_WordsMatchTheModel(), "words");
        assertTrue(harness.property_HoldsNoEther(), "ether");
        assertTrue(harness.property_DelegatecallLeavesNoTrace(), "delegatecall");
    }
}
