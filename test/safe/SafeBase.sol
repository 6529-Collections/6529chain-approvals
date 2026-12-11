// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

// Safe's own contracts, v1.4.1, from the lib/safe-smart-account submodule. They are imported by
// path, not through a remapping: solc writes the whole remapping list into the metadata it hashes
// into every contract's code, so a new remapping in foundry.toml would change the approvals
// contract's code hash and fail test/Snapshots.t.sol.
import {Safe} from "../../lib/safe-smart-account/contracts/Safe.sol";
import {SafeL2} from "../../lib/safe-smart-account/contracts/SafeL2.sol";
import {Enum} from "../../lib/safe-smart-account/contracts/common/Enum.sol";
import {ModuleManager} from "../../lib/safe-smart-account/contracts/base/ModuleManager.sol";
import {OwnerManager} from "../../lib/safe-smart-account/contracts/base/OwnerManager.sol";
import {SafeProxyFactory} from "../../lib/safe-smart-account/contracts/proxies/SafeProxyFactory.sol";
import {MultiSend} from "../../lib/safe-smart-account/contracts/libraries/MultiSend.sol";
import {MultiSendCallOnly} from "../../lib/safe-smart-account/contracts/libraries/MultiSendCallOnly.sol";
import {SignMessageLib} from "../../lib/safe-smart-account/contracts/libraries/SignMessageLib.sol";
import {
    CompatibilityFallbackHandler
} from "../../lib/safe-smart-account/contracts/handler/CompatibilityFallbackHandler.sol";

import {Vm} from "forge-std/Test.sol";
import {Base} from "../utils/Base.sol";

/// @notice What the Safe tests share: Safe's contracts deployed fresh in the test, a 2-of-3 Safe
/// made by Safe's own proxy factory, and owners that sign the Safe's EIP-712 transaction hash with
/// keys that exist only inside the test.
abstract contract SafeBase is Base {
    /// @dev One Safe transaction, field by field as Safe's SafeTx type lists them.
    struct SafeTx {
        address to;
        uint256 value;
        bytes data;
        Enum.Operation operation;
        uint256 safeTxGas;
        uint256 baseGas;
        uint256 gasPrice;
        address gasToken;
        address payable refundReceiver;
        uint256 nonce;
    }

    /// @dev EIP-712 type hashes, written out here rather than read from Safe's code, so that the
    /// hash the owners sign is computed independently of the Safe.
    bytes32 internal constant DOMAIN_TYPEHASH = keccak256("EIP712Domain(uint256 chainId,address verifyingContract)");
    bytes32 internal constant SAFE_TX_TYPEHASH = keccak256(
        "SafeTx(address to,uint256 value,bytes data,uint8 operation,uint256 safeTxGas,uint256 baseGas,uint256 gasPrice,address gasToken,address refundReceiver,uint256 nonce)"
    );

    /// @dev Safe 1.4.1's storage: slot 0 singleton, 1 modules, 2 owners, 3 ownerCount, 4 threshold,
    /// 5 nonce. The fallback handler sits at a hashed slot.
    bytes32 internal constant SINGLETON_SLOT = bytes32(uint256(0));
    bytes32 internal constant NONCE_SLOT = bytes32(uint256(5));
    bytes32 internal constant FALLBACK_HANDLER_SLOT = keccak256("fallback_manager.handler.address");

    Enum.Operation internal constant CALL = Enum.Operation.Call;
    Enum.Operation internal constant DELEGATECALL = Enum.Operation.DelegateCall;

    address internal singleton;
    SafeProxyFactory internal factory;
    MultiSendCallOnly internal multiSendCallOnly;
    MultiSend internal multiSend;
    CompatibilityFallbackHandler internal fallbackHandler;
    SignMessageLib internal signMessageLib;

    /// @dev The three owners of `safe`, in ascending address order, which is the order Safe
    /// requires signatures in.
    address[3] internal ownerAddr;
    uint256[3] internal ownerKey;

    /// @dev A fresh 2-of-3 Safe.
    Safe internal safe;

    /// @dev Deploys the singleton the Safes run on: Safe or SafeL2.
    function _newSingleton() internal virtual returns (address);

    function setUp() public virtual override {
        super.setUp();
        singleton = _newSingleton();
        factory = new SafeProxyFactory();
        multiSendCallOnly = new MultiSendCallOnly();
        multiSend = new MultiSend();
        fallbackHandler = new CompatibilityFallbackHandler();
        signMessageLib = new SignMessageLib();

        for (uint256 i = 0; i < 3; i++) {
            (ownerAddr[i], ownerKey[i]) = makeAddrAndKey(string.concat("safe owner ", vm.toString(i + 1)));
        }
        for (uint256 i = 1; i < 3; i++) {
            for (uint256 j = i; j > 0 && ownerAddr[j - 1] > ownerAddr[j]; j--) {
                (ownerAddr[j - 1], ownerAddr[j]) = (ownerAddr[j], ownerAddr[j - 1]);
                (ownerKey[j - 1], ownerKey[j]) = (ownerKey[j], ownerKey[j - 1]);
            }
        }

        address[] memory list = new address[](3);
        for (uint256 i = 0; i < 3; i++) {
            list[i] = ownerAddr[i];
        }
        safe = _newSafe(list, 2, 0);

        vm.label(singleton, "singleton");
        vm.label(address(factory), "SafeProxyFactory");
        vm.label(address(multiSendCallOnly), "MultiSendCallOnly");
        vm.label(address(multiSend), "MultiSend");
        vm.label(address(fallbackHandler), "CompatibilityFallbackHandler");
        vm.label(address(signMessageLib), "SignMessageLib");
        vm.label(address(safe), "safe");
    }

    // ---- Making Safes ----

    /// @dev A Safe made through Safe's proxy factory, which deploys a proxy and calls setup on it:
    /// Safe's fallback handler, no modules, no guard.
    function _newSafe(address[] memory owners, uint256 threshold, uint256 saltNonce) internal returns (Safe) {
        bytes memory init = abi.encodeCall(
            Safe.setup,
            (owners, threshold, address(0), "", address(fallbackHandler), address(0), 0, payable(address(0)))
        );
        return Safe(payable(address(factory.createProxyWithNonce(singleton, init, saltNonce))));
    }

    // ---- Safe transactions ----

    /// @dev A transaction for `s` at its current nonce, with no refund.
    function _tx(Safe s, address to, bytes memory data, Enum.Operation op, uint256 safeTxGas)
        internal
        view
        returns (SafeTx memory t)
    {
        t.to = to;
        t.data = data;
        t.operation = op;
        t.safeTxGas = safeTxGas;
        t.nonce = s.nonce();
    }

    /// @dev The EIP-712 encoding the owners sign: 0x1901, the Safe's domain separator, the hash of
    /// the SafeTx struct. A contract owner signing through EIP-1271 is handed these bytes.
    function _txHashData(Safe s, SafeTx memory t) internal view returns (bytes memory) {
        bytes32 domain = keccak256(abi.encode(DOMAIN_TYPEHASH, block.chainid, address(s)));
        bytes32 structHash = keccak256(
            bytes.concat(
                abi.encode(SAFE_TX_TYPEHASH, t.to, t.value, keccak256(t.data), t.operation, t.safeTxGas),
                abi.encode(t.baseGas, t.gasPrice, t.gasToken, t.refundReceiver, t.nonce)
            )
        );
        return abi.encodePacked(bytes2(0x1901), domain, structHash);
    }

    function _txHash(Safe s, SafeTx memory t) internal view returns (bytes32) {
        return keccak256(_txHashData(s, t));
    }

    /// @dev One owner's ECDSA signature as Safe packs it: r, s, v.
    function _ecdsa(uint256 key, bytes32 hash) internal pure returns (bytes memory) {
        (uint8 v, bytes32 r, bytes32 s) = vm.sign(key, hash);
        return abi.encodePacked(r, s, v);
    }

    /// @dev A signature entry that points at a hash the owner approved with approveHash, or that
    /// the owner sends itself: r is the owner, v is 1.
    function _approvedHashEntry(address owner) internal pure returns (bytes memory) {
        return abi.encodePacked(bytes32(uint256(uint160(owner))), bytes32(0), uint8(1));
    }

    /// @dev Signatures of owners 1 and 2 over `t` for `s`, a Safe they own.
    function _sign2(Safe s, SafeTx memory t) internal view returns (bytes memory) {
        bytes32 h = _txHash(s, t);
        return bytes.concat(_ecdsa(ownerKey[0], h), _ecdsa(ownerKey[1], h));
    }

    function _sign2(SafeTx memory t) internal view returns (bytes memory) {
        return _sign2(safe, t);
    }

    function _exec(Safe s, SafeTx memory t, bytes memory signatures) internal returns (bool) {
        return s.execTransaction(
            t.to,
            t.value,
            t.data,
            t.operation,
            t.safeTxGas,
            t.baseGas,
            t.gasPrice,
            t.gasToken,
            t.refundReceiver,
            signatures
        );
    }

    /// @dev The calldata of an execTransaction, as an Ethereum transaction to the Safe carries it.
    function _execCalldata(SafeTx memory t, bytes memory signatures) internal pure returns (bytes memory) {
        return abi.encodeCall(
            Safe.execTransaction,
            (
                t.to,
                t.value,
                t.data,
                t.operation,
                t.safeTxGas,
                t.baseGas,
                t.gasPrice,
                t.gasToken,
                t.refundReceiver,
                signatures
            )
        );
    }

    /// @dev Owners 1 and 2 sign `t` for `safe`, and it runs.
    function _signAndExec(SafeTx memory t) internal returns (bool) {
        return _exec(safe, t, _sign2(t));
    }

    /// @dev One entry of a MultiSend batch: operation, to, value 0, data length, data.
    function _entry(uint8 operation, address to, bytes memory data) internal pure returns (bytes memory) {
        return abi.encodePacked(operation, to, uint256(0), data.length, data);
    }

    // ---- Approvals ----

    /// @dev Two non-zero arguments derived from `label`.
    function _args(string memory label) internal pure returns (bytes32 a, bytes32 b) {
        a = keccak256(abi.encode("first argument", label));
        b = keccak256(abi.encode("second argument", label));
    }

    /// @dev Calldata for one approval of `kind`, with the arguments of `label`, and the changeId
    /// the design gives for it.
    function _approval(uint8 kind, string memory label) internal pure returns (bytes memory data, bytes32 changeId) {
        (bytes32 a, bytes32 b) = _args(label);
        data = callFor(kind, NETWORK_ID_K1, a, b);
        changeId = changeIdOf(kind, idFor(kind, a, b));
    }

    /// @dev The block number on record for `wallet_` in the state its code is in: a Safe's under
    /// the mapping of calls made with code, an owner key's under the other.
    function _recorded(address wallet_, bytes32 changeId) internal view returns (uint256) {
        return recordedBlock(wallet_, NETWORK_ID_K1, changeId);
    }

    // ---- Gas ----

    /// @dev The gas the last call spent, from the lastCallGas cheatcode. It is read by hand because
    /// this forge-std's Vm.Gas has a sixth field that forge 1.7.1 does not return, so the typed
    /// call fails to decode. Under `forge test --isolate` the figure includes the intrinsic gas.
    function _lastCallGasUsed() internal view returns (uint256 used) {
        (bool ok, bytes memory ret) = address(vm).staticcall(abi.encodeWithSignature("lastCallGas()"));
        require(ok && ret.length >= 64, "lastCallGas");
        (, used) = abi.decode(ret, (uint64, uint64));
    }

    /// @dev Whether the account `who` is cold in the current transaction: reading its code size
    /// then costs the 2,600 of a first access. The probe is undone, so `who` stays as it was.
    /// vm.cool cannot stand in here: in forge 1.7.1 it cools an account's storage slots but leaves
    /// the account itself warm.
    function _isCold(address who) internal returns (bool cold) {
        uint256 snap = vm.snapshotState();
        uint256 before = gasleft();
        uint256 size;
        assembly ("memory-safe") {
            size := extcodesize(who)
        }
        cold = before - gasleft() >= 2_600;
        require(size > 0, "no code");
        vm.revertToState(snap);
    }

    // ---- State diffs ----

    /// @dev The storage writes that stand after a recorded call: those no revert undid.
    function _standingWrites(Vm.AccountAccess[] memory accesses) internal pure returns (Vm.StorageAccess[] memory out) {
        uint256 n;
        for (uint256 i = 0; i < accesses.length; i++) {
            for (uint256 j = 0; j < accesses[i].storageAccesses.length; j++) {
                Vm.StorageAccess memory s = accesses[i].storageAccesses[j];
                if (s.isWrite && !s.reverted) n++;
            }
        }
        out = new Vm.StorageAccess[](n);
        n = 0;
        for (uint256 i = 0; i < accesses.length; i++) {
            for (uint256 j = 0; j < accesses[i].storageAccesses.length; j++) {
                Vm.StorageAccess memory s = accesses[i].storageAccesses[j];
                if (s.isWrite && !s.reverted) out[n++] = s;
            }
        }
    }
}
