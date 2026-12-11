// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {Vm} from "forge-std/Test.sol";
import {Base} from "./utils/Base.sol";
import {Approvals} from "../src/Approvals.sol";

/// @notice Checks test/fixtures/approvals-vectors.json against the contract. tools/make_vectors.py
/// computes the file in Python from the design's formulas; here the contract is deployed as it
/// will be, through the CREATE2 deployer with the one salt, each case is made on it, and every
/// byte the 6529 chain reads is compared: the emitter, the calldata, the four topics, the data
/// with the caller's code facts, the mapping, the storage slot and the stored word.
contract VectorsTest is Base {
    /// @dev The canonical CREATE2 deployer's runtime code, as Deploy.t.sol etches it.
    bytes internal constant CREATE2_DEPLOYER_CODE =
        hex"7fffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffe03601600081602082378035828234f58015156039578182fd5b8082525050506014600cf3";
    address internal constant CREATE2_DEPLOYER = 0x4e59b44847b379578588920cA78FbF26c0B4956C;

    string internal json;

    function setUp() public override {
        super.setUp();
        json = vm.readFile("test/fixtures/approvals-vectors.json");
        // Deploy as the deployment will: the CREATE2 deployer, the one salt, the reviewed init code.
        vm.etch(CREATE2_DEPLOYER, CREATE2_DEPLOYER_CODE);
        bytes32 salt = vm.parseJsonBytes32(json, ".emitter.salt");
        assertEq(salt, keccak256("6529chain.approvals.v2"));
        (bool ok, bytes memory ret) = CREATE2_DEPLOYER.call(bytes.concat(salt, type(Approvals).creationCode));
        assertTrue(ok);
        approvals = Approvals(address(bytes20(ret)));
    }

    function _at(uint256 i, string memory field) internal pure returns (string memory) {
        return string.concat(".cases[", vm.toString(i), "].", field);
    }

    /// @dev The emitter is the reviewed build's CREATE2 address under the one salt. It depends on
    /// the exact init code, so coverage and mutation runs, which build other code, leave it out.
    function test_emitter() public view {
        address emitter = vm.parseJsonAddress(json, ".emitter.address");
        assertEq(address(approvals), emitter);
        assertEq(keccak256(type(Approvals).creationCode), vm.parseJsonBytes32(json, ".emitter.initCodeHash"));
        uint256 count = vm.parseJsonUint(json, ".caseCount");
        for (uint256 i = 0; i < count; i++) {
            assertEq(vm.parseJsonAddress(json, _at(i, "emitter")), emitter);
        }
    }

    function test_eventTopicZero() public view {
        assertEq(vm.parseJsonBytes32(json, ".event.topic0"), APPROVED_TOPIC);
    }

    /// @dev Each signer list hashes as the design says: uint8 role, uint8 keyType and the 32-byte
    /// address word of each entry, in order. Lists that differ only in order or key type differ.
    function test_signersHashCases() public view {
        uint256 lists;
        while (vm.keyExistsJson(json, string.concat(".signersHashCases[", vm.toString(lists), "]"))) lists++;
        assertEq(lists, 9);
        bytes32[] memory hashes = new bytes32[](lists);
        for (uint256 i = 0; i < lists; i++) {
            string memory p = string.concat(".signersHashCases[", vm.toString(i), "]");
            bytes memory encoded;
            uint256 n;
            while (vm.keyExistsJson(json, string.concat(p, ".entries[", vm.toString(n), "]"))) {
                string memory e = string.concat(p, ".entries[", vm.toString(n), "]");
                encoded = bytes.concat(
                    encoded,
                    bytes1(uint8(vm.parseJsonUint(json, string.concat(e, ".role")))),
                    bytes1(uint8(vm.parseJsonUint(json, string.concat(e, ".keyType")))),
                    bytes32(uint256(uint160(vm.parseJsonAddress(json, string.concat(e, ".address")))))
                );
                n++;
            }
            assertGt(n, 0);
            assertEq(encoded.length, 34 * n);
            assertEq(encoded, vm.parseJsonBytes(json, string.concat(p, ".encoded")));
            hashes[i] = keccak256(encoded);
            assertEq(hashes[i], vm.parseJsonBytes32(json, string.concat(p, ".signersHash")));
            for (uint256 j = 0; j < i; j++) {
                assertTrue(hashes[j] != hashes[i], "two signer lists share a hash");
            }
        }
    }

    /// @dev Every case, made on the contract, gives exactly the file's bytes.
    function test_everyCase() public {
        uint256 count = vm.parseJsonUint(json, ".caseCount");
        assertEq(count, 12);
        for (uint256 i = 0; i < count; i++) {
            _checkCase(i);
        }
    }

    struct Case {
        uint8 kind;
        address wallet;
        bytes32 networkId;
        bytes32 id;
        bytes32 changeId;
        uint256 blockNumber;
        bytes data;
        bytes code;
        uint256 root;
    }

    function _load(uint256 i) internal view returns (Case memory c) {
        c.kind = uint8(vm.parseJsonUint(json, _at(i, "kind")));
        c.wallet = vm.parseJsonAddress(json, _at(i, "inputs.wallet"));
        c.networkId = vm.parseJsonBytes32(json, _at(i, "inputs.networkId"));
        c.id = vm.parseJsonBytes32(json, _at(i, "id"));
        c.changeId = vm.parseJsonBytes32(json, _at(i, "changeId"));
        c.blockNumber = vm.parseJsonUint(json, _at(i, "blockNumber"));
        c.data = vm.parseJsonBytes(json, _at(i, "calldata"));
        c.code = vm.parseJsonBytes(json, _at(i, "callerCode"));
        c.root = vm.parseJsonUint(json, _at(i, "mappingRoot"));
    }

    function _checkCase(uint256 i) internal {
        Case memory c = _load(i);
        _checkDerived(i, c);
        _checkMade(i, c);
        _checkNegatives(i, c);
    }

    /// @dev The file's derived values, recomputed here in Solidity.
    function _checkDerived(uint256 i, Case memory c) internal view {
        if (c.kind == TRANSACTION) {
            bytes32 txId = vm.parseJsonBytes32(json, _at(i, "inputs.txId"));
            bytes32 signersHash = vm.parseJsonBytes32(json, _at(i, "inputs.signersHash"));
            assertEq(c.id, txApprovalId(txId, signersHash));
            assertEq(c.data, txCall(c.networkId, txId, signersHash));
        } else {
            bytes32 digest = vm.parseJsonBytes32(json, _at(i, "inputs.digest"));
            assertEq(c.id, digest);
            assertEq(
                c.data, c.kind == VALIDATOR_KEYS ? keysCall(c.networkId, digest) : proposalCall(c.networkId, digest)
            );
        }
        assertEq(c.changeId, changeIdOf(c.kind, c.id));
        uint56 facts = factsOfCode(c.code);
        assertEq(vm.parseJsonUint(json, _at(i, "callerCodeFacts")), facts);
        assertEq(c.root, c.code.length == 0 ? WITHOUT_CODE : WITH_CODE);
        assertEq(vm.parseJsonBytes32(json, _at(i, "slot")), slotOf(c.wallet, c.networkId, c.changeId, c.root));
        assertEq(vm.parseJsonBytes32(json, _at(i, "emptySlot")), slotOf(c.wallet, c.networkId, c.changeId, 1 - c.root));
    }

    /// @dev The approval made on the contract, by the wallet with the file's code, gives the file's
    /// topics, data, slot and word, and leaves the other mapping's slot empty.
    function _checkMade(uint256 i, Case memory c) internal {
        vm.etch(c.wallet, c.code);
        vm.roll(c.blockNumber);
        vm.recordLogs();
        vm.prank(c.wallet);
        (bool ok,) = address(approvals).call(c.data);
        assertTrue(ok, vm.parseJsonString(json, _at(i, "name")));
        Vm.Log[] memory logs = vm.getRecordedLogs();
        // A lone approval in its transaction: the one log, at place 0 of its receipt.
        assertEq(logs.length, 1);
        assertEq(vm.parseJsonUint(json, _at(i, "logIndexInReceipt")), 0);
        assertEq(logs[0].emitter, address(approvals));
        bytes32[] memory topics = vm.parseJsonBytes32Array(json, _at(i, "topics"));
        assertEq(logs[0].topics.length, 4);
        for (uint256 t = 0; t < 4; t++) {
            assertEq(logs[0].topics[t], topics[t]);
        }
        assertEq(logs[0].data, vm.parseJsonBytes(json, _at(i, "data")));
        assertEq(logs[0].data, abi.encode(uint256(factsOfCode(c.code))));

        bytes32 slot = vm.parseJsonBytes32(json, _at(i, "slot"));
        assertEq(vm.load(address(approvals), slot), vm.parseJsonBytes32(json, _at(i, "word")));
        assertEq(uint256(vm.load(address(approvals), slot)), wordOf(c.blockNumber, factsOfCode(c.code)));
        assertEq(vm.load(address(approvals), vm.parseJsonBytes32(json, _at(i, "emptySlot"))), bytes32(0));
        // `approved` shows a call made with code, and no call made without.
        assertEq(approvals.approved(c.wallet, c.networkId, c.changeId), c.root == WITH_CODE ? c.blockNumber : 0);
    }

    /// @dev Each example's code gives the file's facts, data and mapping.
    function test_codeFactsExamples() public view {
        uint256 n;
        while (vm.keyExistsJson(json, string.concat(".codeFactsExamples[", vm.toString(n), "]"))) {
            string memory p = string.concat(".codeFactsExamples[", vm.toString(n), "]");
            bytes memory code = vm.parseJsonBytes(json, string.concat(p, ".code"));
            uint56 facts = factsOfCode(code);
            assertEq(vm.parseJsonUint(json, string.concat(p, ".callerCodeFacts")), facts);
            assertEq(vm.parseJsonUint(json, string.concat(p, ".codeLength")), code.length);
            assertEq(vm.parseJsonBytes(json, string.concat(p, ".data")), abi.encode(uint256(facts)));
            assertEq(
                vm.parseJsonUint(json, string.concat(p, ".mappingRoot")), code.length == 0 ? WITHOUT_CODE : WITH_CODE
            );
            n++;
        }
        assertEq(n, 8);
    }

    /// @dev The same id under the other two kinds is not on record.
    function _checkNegatives(uint256 i, Case memory c) internal view {
        string[] memory kinds = vm.parseJsonKeys(json, _at(i, "negatives"));
        assertEq(kinds.length, 2);
        for (uint256 k = 0; k < 2; k++) {
            uint8 other = uint8(vm.parseUint(kinds[k]));
            assertTrue(other != c.kind && other >= 1 && other <= 3);
            bytes32 negative = vm.parseJsonBytes32(json, string.concat(_at(i, "negatives"), ".", kinds[k]));
            assertEq(negative, changeIdOf(other, c.id));
            assertEq(approvals.approved(c.wallet, c.networkId, negative), 0);
            assertEq(wordAt(c.wallet, c.networkId, negative, WITH_CODE), 0);
            assertEq(wordAt(c.wallet, c.networkId, negative, WITHOUT_CODE), 0);
        }
    }
}
