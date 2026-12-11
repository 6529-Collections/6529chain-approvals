// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {Test, Vm} from "forge-std/Test.sol";
import {Approvals} from "../../src/Approvals.sol";
import {TestWallet} from "./Wallets.sol";

/// @notice What every test file shares: a deployed contract, a wallet, and the design's formulas
/// written out independently of the contract, so each test checks the contract against the
/// design and not against itself.
abstract contract Base is Test {
    /// @dev The 6529 chain's NETWORK_ID for its first launch, k = 1.
    bytes32 internal constant NETWORK_ID_K1 = 0xf2da16732d8b1807cf341522824d9942be9c3d21def66ac1ee79610191c7dedf;
    /// @dev The NETWORK_ID of a 6529 devnet.
    bytes32 internal constant NETWORK_ID_DEVNET = 0x53929f81f84ac199d1155e0cff0ae25cc43ca45d7434abdabf675c583f1c02b5;

    /// @dev keccak256("Approved(address,bytes32,bytes32,uint56)"), the event's first topic.
    bytes32 internal constant APPROVED_TOPIC = 0x7ac92b0f559ea0dbfd17748c95df7aeec26ad0772a534a01ed73fb3266d76768;

    uint8 internal constant TRANSACTION = 1;
    uint8 internal constant VALIDATOR_KEYS = 2;
    uint8 internal constant PROPOSAL = 3;

    /// @dev The mapping at slot 0 holds the calls a wallet made while it had code, and the one at
    /// slot 1 the calls it made while it had none.
    uint256 internal constant WITH_CODE = 0;
    uint256 internal constant WITHOUT_CODE = 1;

    /// @dev The code facts of an EIP-7702 account: 23 bytes that begin 0xef0100.
    uint56 internal constant DELEGATED_FACTS = (uint56(23) << 24) | 0xef0100;

    Approvals internal approvals;
    TestWallet internal wallet;

    function setUp() public virtual {
        approvals = new Approvals();
        wallet = new TestWallet();
        vm.label(address(approvals), "Approvals");
        vm.label(address(wallet), "wallet");
    }

    // ---- The design's formulas ----

    /// @dev id of kind 1: keccak256(txId || signersHash), 64 bytes hashed.
    function txApprovalId(bytes32 txId, bytes32 signersHash) internal pure returns (bytes32) {
        return keccak256(bytes.concat(txId, signersHash));
    }

    /// @dev changeId = keccak256(uint8 kind || bytes32 id), 33 bytes hashed.
    function changeIdOf(uint8 kind, bytes32 id) internal pure returns (bytes32) {
        return keccak256(bytes.concat(bytes1(kind), id));
    }

    /// @dev The code facts of `code`: its length in bits 24 to 55 and its first three bytes in bits
    /// 0 to 23, with zeros where it is shorter. Zero for empty code.
    function factsOfCode(bytes memory code) internal pure returns (uint56) {
        uint256 prefix;
        for (uint256 i = 0; i < 3; i++) {
            prefix = (prefix << 8) | (i < code.length ? uint8(code[i]) : 0);
        }
        // The length of an account's code fits 32 bits, and the prefix is three bytes.
        // forge-lint: disable-next-line(unsafe-typecast)
        return uint56((code.length << 24) | prefix);
    }

    /// @dev The code facts of `w` as its code stands now.
    function factsOf(address w) internal view returns (uint56) {
        return factsOfCode(w.code);
    }

    /// @dev The mapping that takes a call from `w` as its code stands now.
    function rootOf(address w) internal view returns (uint256) {
        return w.code.length == 0 ? WITHOUT_CODE : WITH_CODE;
    }

    /// @dev The word's slot under the mapping at `root`:
    /// keccak256(changeId || keccak256(networkId || keccak256(pad32(wallet) || pad32(root)))).
    function slotOf(address w, bytes32 networkId, bytes32 changeId, uint256 root) internal pure returns (bytes32) {
        bytes32 outer = keccak256(bytes.concat(bytes32(uint256(uint160(w))), bytes32(root)));
        bytes32 middle = keccak256(bytes.concat(networkId, outer));
        return keccak256(bytes.concat(changeId, middle));
    }

    /// @dev The word a call in block `number` stores for a caller with code facts `facts`: the block
    /// number in bits 0 to 63 and the facts in bits 64 to 119.
    function wordOf(uint256 number, uint56 facts) internal pure returns (uint256) {
        return number | (uint256(facts) << 64);
    }

    /// @dev The word a call in block `number` stores for `w` as its code stands now.
    function wordFor(address w, uint256 number) internal view returns (uint256) {
        return wordOf(number, factsOf(w));
    }

    /// @dev The calldata a wallet sends for each kind.
    function txCall(bytes32 networkId, bytes32 txId, bytes32 signersHash) internal pure returns (bytes memory) {
        return abi.encodeCall(Approvals.approveTransaction, (networkId, txId, signersHash));
    }

    function keysCall(bytes32 networkId, bytes32 digest) internal pure returns (bytes memory) {
        return abi.encodeCall(Approvals.approveValidatorKeys, (networkId, digest));
    }

    function proposalCall(bytes32 networkId, bytes32 digest) internal pure returns (bytes memory) {
        return abi.encodeCall(Approvals.approveProposal, (networkId, digest));
    }

    /// @dev The calldata for `kind` with `a` and `b` as its arguments (b is unused for kinds 2, 3).
    function callFor(uint8 kind, bytes32 networkId, bytes32 a, bytes32 b) internal pure returns (bytes memory) {
        if (kind == TRANSACTION) return txCall(networkId, a, b);
        if (kind == VALIDATOR_KEYS) return keysCall(networkId, a);
        return proposalCall(networkId, a);
    }

    /// @dev The id the design gives for `kind` with arguments `a` and `b`.
    function idFor(uint8 kind, bytes32 a, bytes32 b) internal pure returns (bytes32) {
        return kind == TRANSACTION ? txApprovalId(a, b) : a;
    }

    // ---- Reading the contract's storage directly ----

    /// @dev The stored word under the mapping at `root`, read straight from storage at the
    /// design's slot.
    function wordAt(address w, bytes32 networkId, bytes32 changeId, uint256 root) internal view returns (uint256) {
        return uint256(vm.load(address(approvals), slotOf(w, networkId, changeId, root)));
    }

    /// @dev The block number stored for a call `w` made in the state its code is in now, or zero.
    /// Unlike `approved`, it also reads a call made without code.
    function recordedBlock(address w, bytes32 networkId, bytes32 changeId) internal view returns (uint256) {
        return wordAt(w, networkId, changeId, rootOf(w)) & type(uint64).max;
    }

    /// @dev Gives `who` the code of an EIP-7702 account delegated to `target`.
    function makeDelegated(address who, address target) internal {
        vm.etch(who, abi.encodePacked(hex"ef0100", target));
    }
}
