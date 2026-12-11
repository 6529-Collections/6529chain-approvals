// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {Vm, VmSafe} from "forge-std/Vm.sol";
import {Approvals} from "../../src/Approvals.sol";
import {SetupCaller} from "../utils/Wallets.sol";
import {
    SafeBase,
    Safe,
    SafeL2,
    Enum,
    ModuleManager,
    OwnerManager,
    MultiSend,
    MultiSendCallOnly,
    SignMessageLib
} from "./SafeBase.sol";

/// @notice The approvals contract driven by Safe's own code, v1.4.1: a 2-of-3 Safe made by Safe's
/// proxy factory, transactions signed by its owners over the Safe's EIP-712 hash and run through
/// execTransaction. This suite and the gas suite below each run twice, once on the Safe singleton
/// and once on SafeL2 (the concrete contracts at the end of this file).
abstract contract SafeIntegrationTest is SafeBase {
    event ExecutionSuccess(bytes32 indexed txHash, uint256 payment);
    event ExecutionFailure(bytes32 indexed txHash, uint256 payment);
    event ApproveHash(bytes32 indexed approvedHash, address indexed owner);

    /// @dev An upper bound on the lowest safeTxGas that lets an approval through, for every kind.
    uint256 internal constant SAFE_TX_GAS_BOUND = 40_000;

    // ---- The Safe itself ----

    function test_setup_aTwoOfThreeSafeFromTheFactory() public view {
        assertEq(safe.VERSION(), "1.4.1");
        assertEq(safe.getThreshold(), 2);
        assertEq(safe.getOwners().length, 3);
        for (uint256 i = 0; i < 3; i++) {
            assertTrue(safe.isOwner(ownerAddr[i]));
        }
        assertEq(safe.nonce(), 0);
        assertEq(address(uint160(uint256(vm.load(address(safe), SINGLETON_SLOT)))), singleton);
        assertEq(address(uint160(uint256(vm.load(address(safe), FALLBACK_HANDLER_SLOT)))), address(fallbackHandler));
    }

    /// @dev The hash the owners sign, computed here from EIP-712, is the one the Safe computes.
    function test_txHash_isTheSafesOwn() public {
        (bytes memory data,) = _approval(TRANSACTION, "hash");
        SafeTx memory t = _tx(safe, address(approvals), data, CALL, 0);
        assertEq(_txHash(safe, t), _safesHash(t));

        t.value = 7;
        t.operation = DELEGATECALL;
        t.safeTxGas = 50_000;
        t.baseGas = 21_000;
        t.gasPrice = 3 gwei;
        t.gasToken = makeAddr("gas token");
        t.refundReceiver = payable(makeAddr("refund receiver"));
        t.nonce = 9;
        assertEq(_txHash(safe, t), _safesHash(t));
    }

    function _safesHash(SafeTx memory t) internal view returns (bytes32) {
        return safe.getTransactionHash(
            t.to,
            t.value,
            t.data,
            t.operation,
            t.safeTxGas,
            t.baseGas,
            t.gasPrice,
            t.gasToken,
            t.refundReceiver,
            t.nonce
        );
    }

    // ---- Operation CALL: each kind is recorded under the Safe ----

    function test_call_approveTransaction() public {
        _checkCallRecords(TRANSACTION);
    }

    function test_call_approveValidatorKeys() public {
        _checkCallRecords(VALIDATOR_KEYS);
    }

    function test_call_approveProposal() public {
        _checkCallRecords(PROPOSAL);
    }

    function _checkCallRecords(uint8 kind) internal {
        vm.roll(21_000_000 + kind);
        (bytes memory data, bytes32 changeId) = _approval(kind, "call");
        SafeTx memory t = _tx(safe, address(approvals), data, CALL, 0);
        bytes memory sigs = _sign2(t);
        bytes32 h = _txHash(safe, t);

        vm.expectEmit(true, true, true, true, address(approvals));
        emit Approvals.Approved(address(safe), NETWORK_ID_K1, changeId, factsOf(address(safe)));
        vm.expectEmit(true, true, true, true, address(safe));
        emit ExecutionSuccess(h, 0);
        vm.recordLogs();
        assertTrue(_exec(safe, t, sigs));

        // The receipt holds one Approved log: from the approvals contract, the Safe as topic 1.
        Vm.Log[] memory logs = vm.getRecordedLogs();
        uint256 found;
        for (uint256 i = 0; i < logs.length; i++) {
            if (logs[i].emitter != address(approvals)) continue;
            found++;
            assertEq(logs[i].topics.length, 4);
            assertEq(logs[i].topics[0], APPROVED_TOPIC);
            assertEq(logs[i].topics[1], bytes32(uint256(uint160(address(safe)))));
            assertEq(logs[i].topics[2], NETWORK_ID_K1);
            assertEq(logs[i].topics[3], changeId);
            assertEq(logs[i].data, abi.encode(uint256(factsOf(address(safe)))));
        }
        assertEq(found, 1);

        assertEq(_recorded(address(safe), changeId), 21_000_000 + kind);
        assertEq(approvals.approved(address(safe), NETWORK_ID_K1, changeId), 21_000_000 + kind);
        assertEq(wordAt(address(safe), NETWORK_ID_K1, changeId, WITH_CODE), wordFor(address(safe), 21_000_000 + kind));
        assertEq(wordAt(address(safe), NETWORK_ID_K1, changeId, WITHOUT_CODE), 0);
        assertEq(safe.nonce(), 1);
        // Nothing is recorded under the owners, the executor or the singleton.
        for (uint256 i = 0; i < 3; i++) {
            assertEq(_recorded(ownerAddr[i], changeId), 0);
        }
        assertEq(_recorded(address(this), changeId), 0);
        assertEq(_recorded(singleton, changeId), 0);
    }

    /// @dev The approvals contract records an approval from any caller, a key wallet too, but always
    /// under the caller's own address. A Safe owner who calls it from its key wallet approves in
    /// its own name: nothing is recorded under the Safe, so the owner's call can never stand for
    /// the Safe. The Safe's own approval of the same id is a separate record.
    function test_ownerKeyWallet_recordsUnderTheOwnerNotTheSafe() public {
        address owner = ownerAddr[0];
        assertEq(owner.code.length, 0);
        (bytes32 txId, bytes32 signersHash) = _args("owner key wallet");
        bytes32 changeId = changeIdOf(TRANSACTION, txApprovalId(txId, signersHash));

        vm.roll(21_000_300);
        vm.expectEmit(true, true, true, true, address(approvals));
        emit Approvals.Approved(owner, NETWORK_ID_K1, changeId, 0);
        vm.prank(owner, owner);
        approvals.approveTransaction(NETWORK_ID_K1, txId, signersHash);

        assertEq(_recorded(owner, changeId), 21_000_300);
        // The owner is a key wallet: its call is on record as one made without code, and
        // `approved` does not show it.
        assertEq(approvals.approved(owner, NETWORK_ID_K1, changeId), 0);
        assertEq(_recorded(address(safe), changeId), 0);
        assertEq(wordAt(address(safe), NETWORK_ID_K1, changeId, WITH_CODE), 0);
        assertEq(wordAt(address(safe), NETWORK_ID_K1, changeId, WITHOUT_CODE), 0);
        assertEq(safe.nonce(), 0);

        vm.roll(21_000_301);
        (bytes memory data,) = _approval(TRANSACTION, "owner key wallet");
        assertTrue(_signAndExec(_tx(safe, address(approvals), data, CALL, 0)));
        assertEq(_recorded(address(safe), changeId), 21_000_301);
        assertEq(_recorded(owner, changeId), 21_000_300);
    }

    // ---- Operation DELEGATECALL: refused ----

    /// @dev With safeTxGas 0 (and no refund) the Safe requires the inner call to succeed, so the
    /// refusal reverts execTransaction whole with GS013. The nonce is not used: the signed
    /// transaction stays pending and can never succeed.
    function test_delegatecall_safeTxGasZero_revertsWhole() public {
        for (uint8 kind = 1; kind <= 3; kind++) {
            (bytes memory data, bytes32 changeId) = _approval(kind, "delegatecall");
            SafeTx memory t = _tx(safe, address(approvals), data, DELEGATECALL, 0);
            bytes memory sigs = _sign2(t);

            vm.startStateDiffRecording();
            vm.expectRevert(bytes("GS013"));
            _exec(safe, t, sigs);
            Vm.AccountAccess[] memory accesses = vm.stopAndReturnStateDiff();

            assertEq(_standingWrites(accesses).length, 0);
            assertEq(safe.nonce(), 0);
            assertEq(_recorded(address(safe), changeId), 0);
        }
    }

    /// @dev With safeTxGas above 0 the Safe tolerates a failed inner call: execTransaction returns
    /// false, emits ExecutionFailure and uses the nonce. The approvals contract refuses before it
    /// touches storage, so the only storage write left standing is the Safe's nonce.
    function test_delegatecall_safeTxGasSet_failsAndUsesNonce() public {
        for (uint8 kind = 1; kind <= 3; kind++) {
            (bytes memory data, bytes32 changeId) = _approval(kind, "delegatecall");
            SafeTx memory t = _tx(safe, address(approvals), data, DELEGATECALL, 100_000);
            bytes memory sigs = _sign2(t);
            bytes32 h = _txHash(safe, t);

            vm.expectEmit(true, true, true, true, address(safe));
            emit ExecutionFailure(h, 0);
            vm.startStateDiffRecording();
            bool ok = _exec(safe, t, sigs);
            Vm.AccountAccess[] memory accesses = vm.stopAndReturnStateDiff();

            assertFalse(ok);
            assertEq(safe.nonce(), kind);
            assertEq(_recorded(address(safe), changeId), 0);

            Vm.StorageAccess[] memory writes = _standingWrites(accesses);
            assertEq(writes.length, 1);
            assertEq(writes[0].account, address(safe));
            assertEq(writes[0].slot, NONCE_SLOT);
            assertEq(uint256(writes[0].previousValue), kind - 1);
            assertEq(uint256(writes[0].newValue), kind);

            // The approvals contract's code was entered by DELEGATECALL, read no storage, and reverted.
            uint256 delegated;
            for (uint256 i = 0; i < accesses.length; i++) {
                if (accesses[i].kind != VmSafe.AccountAccessKind.DelegateCall) continue;
                if (accesses[i].account != address(approvals)) continue;
                delegated++;
                assertTrue(accesses[i].reverted);
                assertEq(accesses[i].storageAccesses.length, 0);
            }
            assertEq(delegated, 1);
        }
    }

    // ---- Batches ----

    /// @dev The Safe delegatecalls MultiSendCallOnly, which calls the approvals contract from the
    /// Safe's address once for each entry.
    function test_multiSendCallOnly_batchOfTwo() public {
        vm.roll(21_000_100);
        (bytes memory d1, bytes32 c1) = _approval(TRANSACTION, "batch first");
        (bytes memory d2, bytes32 c2) = _approval(PROPOSAL, "batch second");
        bytes memory batch = bytes.concat(_entry(0, address(approvals), d1), _entry(0, address(approvals), d2));
        SafeTx memory t = _tx(
            safe, address(multiSendCallOnly), abi.encodeCall(MultiSendCallOnly.multiSend, (batch)), DELEGATECALL, 0
        );

        vm.expectEmit(true, true, true, true, address(approvals));
        emit Approvals.Approved(address(safe), NETWORK_ID_K1, c1, factsOf(address(safe)));
        vm.expectEmit(true, true, true, true, address(approvals));
        emit Approvals.Approved(address(safe), NETWORK_ID_K1, c2, factsOf(address(safe)));
        assertTrue(_signAndExec(t));

        assertEq(_recorded(address(safe), c1), 21_000_100);
        assertEq(_recorded(address(safe), c2), 21_000_100);
        assertEq(_recorded(address(multiSendCallOnly), c1), 0);
        assertEq(safe.nonce(), 1);
    }

    /// @dev A batch that repeats an approval reverts whole: the entries before the repeat are
    /// undone too. MultiSendCallOnly reverts with no data, so the reason is lost.
    function test_multiSendCallOnly_batchWithRepeat_revertsWhole() public {
        (bytes memory d1, bytes32 c1) = _approval(TRANSACTION, "batch first");
        (bytes memory d2, bytes32 c2) = _approval(PROPOSAL, "batch second");
        bytes memory batch = bytes.concat(
            _entry(0, address(approvals), d1), _entry(0, address(approvals), d2), _entry(0, address(approvals), d1)
        );
        bytes memory call = abi.encodeCall(MultiSendCallOnly.multiSend, (batch));

        // safeTxGas 0: execTransaction reverts, the nonce is not used.
        SafeTx memory t = _tx(safe, address(multiSendCallOnly), call, DELEGATECALL, 0);
        bytes memory sigs = _sign2(t);
        vm.expectRevert(bytes("GS013"));
        _exec(safe, t, sigs);
        assertEq(safe.nonce(), 0);
        assertEq(_recorded(address(safe), c1), 0);
        assertEq(_recorded(address(safe), c2), 0);

        // safeTxGas above 0: ExecutionFailure, the nonce is used, still nothing recorded.
        t = _tx(safe, address(multiSendCallOnly), call, DELEGATECALL, 300_000);
        sigs = _sign2(t);
        bytes32 h = _txHash(safe, t);
        vm.expectEmit(true, true, true, true, address(safe));
        emit ExecutionFailure(h, 0);
        assertFalse(_exec(safe, t, sigs));
        assertEq(safe.nonce(), 1);
        assertEq(_recorded(address(safe), c1), 0);
        assertEq(_recorded(address(safe), c2), 0);
    }

    /// @dev A batch entry that would delegatecall the approvals contract fails the whole batch:
    /// MultiSendCallOnly refuses delegatecall entries, and MultiSend, which runs them, reaches the
    /// approvals contract's own refusal.
    function test_batch_delegatecallEntry_revertsWhole() public {
        (bytes memory d1, bytes32 c1) = _approval(TRANSACTION, "batch first");
        (bytes memory d2, bytes32 c2) = _approval(PROPOSAL, "batch second");
        bytes memory batch = bytes.concat(_entry(0, address(approvals), d1), _entry(1, address(approvals), d2));

        SafeTx memory t = _tx(
            safe, address(multiSendCallOnly), abi.encodeCall(MultiSendCallOnly.multiSend, (batch)), DELEGATECALL, 0
        );
        bytes memory sigs = _sign2(t);
        vm.expectRevert(bytes("GS013"));
        _exec(safe, t, sigs);

        t = _tx(safe, address(multiSend), abi.encodeCall(MultiSend.multiSend, (batch)), DELEGATECALL, 0);
        sigs = _sign2(t);
        vm.expectRevert(bytes("GS013"));
        _exec(safe, t, sigs);

        assertEq(safe.nonce(), 0);
        assertEq(_recorded(address(safe), c1), 0);
        assertEq(_recorded(address(safe), c2), 0);
    }

    /// @dev A batch sent to MultiSendCallOnly as a CALL, not a DELEGATECALL, runs from
    /// MultiSendCallOnly's own address: the approval is recorded under MultiSendCallOnly, not the
    /// Safe. MultiSendCallOnly also takes a direct call from anyone, so it is a contract that calls
    /// for anyone (STUDY.md, first risk): anyone can approve in its name. MultiSend refuses to be
    /// called other than by delegatecall.
    function test_multiSendCallOnly_byCall_approvesInItsOwnName() public {
        (bytes memory d1, bytes32 c1) = _approval(TRANSACTION, "batch first");
        (bytes memory d2, bytes32 c2) = _approval(PROPOSAL, "batch second");

        bytes memory call = abi.encodeCall(MultiSendCallOnly.multiSend, (_entry(0, address(approvals), d1)));
        assertTrue(_signAndExec(_tx(safe, address(multiSendCallOnly), call, CALL, 0)));
        assertEq(_recorded(address(safe), c1), 0);
        assertGt(_recorded(address(multiSendCallOnly), c1), 0);

        vm.prank(makeAddr("anyone"));
        multiSendCallOnly.multiSend(_entry(0, address(approvals), d2));
        assertGt(_recorded(address(multiSendCallOnly), c2), 0);

        vm.expectRevert(bytes("MultiSend should only be called via delegatecall"));
        multiSend.multiSend(_entry(0, address(approvals), d2));
    }

    // ---- A repeat ----

    /// @dev The approvals contract refuses a repeat with AlreadyApproved. execTransaction keeps no
    /// return data, so with safeTxGas 0 the owners see only GS013, and the nonce is not used. The
    /// signed repeat then holds that nonce, and the Safe's later transactions wait until the
    /// owners sign another transaction at the same nonce, here an empty call to the Safe itself.
    function test_repeat_safeTxGasZero_revertsAndHoldsTheNonce() public {
        vm.roll(100);
        (bytes memory data, bytes32 changeId) = _approval(TRANSACTION, "repeat");
        assertTrue(_signAndExec(_tx(safe, address(approvals), data, CALL, 0)));
        assertEq(_recorded(address(safe), changeId), 100);

        vm.roll(200);
        (bytes32 txId, bytes32 signersHash) = _args("repeat");
        vm.prank(address(safe));
        vm.expectRevert(Approvals.AlreadyApproved.selector);
        approvals.approveTransaction(NETWORK_ID_K1, txId, signersHash);

        SafeTx memory repeat = _tx(safe, address(approvals), data, CALL, 0);
        bytes memory sigs = _sign2(repeat);
        vm.expectRevert(bytes("GS013"));
        _exec(safe, repeat, sigs);
        assertEq(safe.nonce(), 1);
        assertEq(_recorded(address(safe), changeId), 100);

        // The owners replace it at nonce 1; the signed repeat is then dead.
        assertTrue(_signAndExec(_tx(safe, address(safe), "", CALL, 0)));
        assertEq(safe.nonce(), 2);
        vm.expectRevert(bytes("GS026"));
        _exec(safe, repeat, sigs);
        assertEq(_recorded(address(safe), changeId), 100);
    }

    /// @dev With safeTxGas above 0 a repeat fails inside: ExecutionFailure, the nonce is used, the
    /// first record stays as it was.
    function test_repeat_safeTxGasSet_failsAndUsesNonce() public {
        vm.roll(100);
        (bytes memory data, bytes32 changeId) = _approval(PROPOSAL, "repeat");
        assertTrue(_signAndExec(_tx(safe, address(approvals), data, CALL, 0)));

        vm.roll(200);
        SafeTx memory repeat = _tx(safe, address(approvals), data, CALL, 100_000);
        bytes memory sigs = _sign2(repeat);
        bytes32 h = _txHash(safe, repeat);
        vm.expectEmit(true, true, true, true, address(safe));
        emit ExecutionFailure(h, 0);
        assertFalse(_exec(safe, repeat, sigs));
        assertEq(safe.nonce(), 2);
        assertEq(_recorded(address(safe), changeId), 100);
    }

    // ---- safeTxGas ----

    /// @dev With a refund (gasPrice above 0) the Safe gives the inner call exactly safeTxGas. Too
    /// little: the approval fails, nothing is recorded, the nonce is used, and the Safe still pays
    /// the executor for the gas.
    function test_lowSafeTxGas_withRefund_failsUsesNonceAndPays() public {
        address executor = makeAddr("executor");
        vm.deal(address(safe), 1 ether);
        vm.txGasPrice(1 gwei);
        (bytes memory data, bytes32 changeId) = _approval(TRANSACTION, "low gas");
        SafeTx memory t = _tx(safe, address(approvals), data, CALL, 20_000);
        t.gasPrice = 1 gwei;
        t.refundReceiver = payable(executor);
        bytes memory sigs = _sign2(t);
        bytes32 h = _txHash(safe, t);

        vm.expectEmit(true, false, false, false, address(safe));
        emit ExecutionFailure(h, 0);
        vm.prank(executor, executor);
        assertFalse(_exec(safe, t, sigs));
        assertEq(safe.nonce(), 1);
        assertEq(_recorded(address(safe), changeId), 0);
        assertGt(executor.balance, 0);
    }

    /// @dev With no refund (gasPrice 0) the Safe gives the inner call all the gas it has left, less
    /// 2,500 (and within the 63/64 rule), whatever safeTxGas says. safeTxGas is then only the
    /// least gas the executor must leave for the call (check GS010). An executor who sends enough
    /// gas makes even safeTxGas 1 work.
    function test_lowSafeTxGas_noRefund_ampleGasRecords() public {
        (bytes memory data, bytes32 changeId) = _approval(TRANSACTION, "low gas");
        assertTrue(_signAndExec(_tx(safe, address(approvals), data, CALL, 1)));
        assertGt(_recorded(address(safe), changeId), 0);
    }

    /// @dev The executor picks the transaction's gas limit. If the approvals contract is cold, as it
    /// is in a plain transaction, a starved approval cannot fail alone. The cold CALL costs 2,600,
    /// more than the 2,500 the Safe holds back, so the 63/64 rule sets the call's gas; a starved
    /// call spends all of it and leaves the Safe about 1/64, a few hundred gas, too little to emit
    /// ExecutionFailure. The whole transaction then reverts with the nonce unused. So with the
    /// least gas that lets execTransaction return, the approval is recorded, even at safeTxGas 1.
    function test_lowSafeTxGas_noRefund_coldTargetCannotBeStarved() public {
        (bytes memory data, bytes32 changeId) = _approval(TRANSACTION, "low gas");
        SafeTx memory t = _tx(safe, address(approvals), data, CALL, 1);
        bytes memory cd = _execCalldata(t, _sign2(t));
        uint256 g = _leastGasThatReturns(cd, Executor.TightCold);

        uint256 snap = vm.snapshotState();
        _prepareTarget(Executor.TightCold);
        (bool ok,) = address(safe).call{gas: g - 1}(cd);
        assertFalse(ok);
        vm.revertToState(snap);
        assertEq(safe.nonce(), 0);

        _prepareTarget(Executor.TightCold);
        (bool ok2, bytes memory ret) = address(safe).call{gas: g}(cd);
        assertTrue(ok2);
        assertTrue(abi.decode(ret, (bool)));
        assertGt(_recorded(address(safe), changeId), 0);
    }

    /// @dev But an executor can warm the approvals contract first, with an EIP-2930 access list or
    /// a contract of its own that touches it before calling the Safe. The CALL then costs 100, not
    /// 2,600, the Safe keeps its 2,500 back, and that is enough to emit ExecutionFailure. With a
    /// too-low safeTxGas and the least gas that passes GS010, the approval fails, nothing is
    /// recorded and the nonce is used.
    function test_lowSafeTxGas_noRefund_warmTargetTightExecutorFails() public {
        (bytes memory data, bytes32 changeId) = _approval(TRANSACTION, "low gas");
        SafeTx memory t = _tx(safe, address(approvals), data, CALL, 20_000);
        bytes memory cd = _execCalldata(t, _sign2(t));
        bytes32 h = _txHash(safe, t);
        uint256 g = _leastGasThatReturns(cd, Executor.TightWarm);

        _prepareTarget(Executor.TightWarm);
        vm.expectEmit(true, true, true, true, address(safe));
        emit ExecutionFailure(h, 0);
        (bool ok, bytes memory ret) = address(safe).call{gas: g}(cd);
        assertTrue(ok);
        assertFalse(abi.decode(ret, (bool)));
        assertEq(safe.nonce(), 1);
        assertEq(_recorded(address(safe), changeId), 0);
    }

    /// @dev The lowest safeTxGas that records each kind whatever the executor does, measured. With a
    /// refund, the inner call gets exactly safeTxGas, so the lowest is the approval's own need.
    /// With no refund, the worst executor warms the approvals contract and sends the least gas
    /// that lets execTransaction return; the inner call then gets a little more than safeTxGas.
    function test_lowestSafeTxGas_approveTransaction() public {
        _measureLowestSafeTxGas(TRANSACTION, "approveTransaction");
    }

    function test_lowestSafeTxGas_approveValidatorKeys() public {
        _measureLowestSafeTxGas(VALIDATOR_KEYS, "approveValidatorKeys");
    }

    function test_lowestSafeTxGas_approveProposal() public {
        _measureLowestSafeTxGas(PROPOSAL, "approveProposal");
    }

    function _measureLowestSafeTxGas(uint8 kind, string memory name) internal {
        uint256 withRefund = _lowestSafeTxGas(kind, true, Executor.Ample, 1, 100_000);
        uint256 noRefund = _lowestSafeTxGas(kind, false, Executor.TightWarm, 2, 100_000);
        emit log_named_uint(string.concat("lowest safeTxGas with a refund, ", name), withRefund);
        emit log_named_uint(string.concat("lowest safeTxGas with no refund, any executor, ", name), noRefund);

        // With a refund, a tight executor of either kind cannot defeat that lowest figure either.
        assertTrue(_records(kind, withRefund, true, Executor.TightWarm));
        assertTrue(_records(kind, withRefund, true, Executor.TightCold));
        // With no refund and the approvals contract cold, no safeTxGas is too low.
        assertTrue(_records(kind, 1, false, Executor.TightCold));

        assertLt(noRefund, withRefund);
        assertLe(withRefund, SAFE_TX_GAS_BOUND);
    }

    /// @dev How an executor sends a Safe transaction: with ample gas (one million), or with the
    /// least gas that lets execTransaction return, the approvals contract cold or warmed first.
    enum Executor {
        Ample,
        TightCold,
        TightWarm
    }

    /// @dev Binary search for the lowest safeTxGas in [lo, hi] that records the approval. It checks
    /// that lo - 1 fails and hi records.
    function _lowestSafeTxGas(uint8 kind, bool refund, Executor executor, uint256 lo, uint256 hi)
        internal
        returns (uint256)
    {
        lo = lo - 1;
        assertFalse(_records(kind, lo, refund, executor));
        assertTrue(_records(kind, hi, refund, executor));
        while (hi - lo > 1) {
            uint256 mid = (lo + hi) / 2;
            if (_records(kind, mid, refund, executor)) hi = mid;
            else lo = mid;
        }
        return hi;
    }

    /// @dev Whether one approval of `kind` with this safeTxGas is recorded, the refund at 1 wei a
    /// gas or none. Each try asserts that execTransaction returned and that its result matches the
    /// record. The state is put back afterwards.
    function _records(uint8 kind, uint256 safeTxGas, bool refund, Executor executor) internal returns (bool recorded) {
        uint256 snap = vm.snapshotState();
        (bytes memory data, bytes32 changeId) = _approval(kind, "lowest");
        SafeTx memory t = _tx(safe, address(approvals), data, CALL, safeTxGas);
        if (refund) t.gasPrice = 1;
        bytes memory cd = _execCalldata(t, _sign2(t));
        uint256 g = executor == Executor.Ample ? 1_000_000 : _leastGasThatReturns(cd, executor);
        _prepareTarget(executor);
        (bool ok, bytes memory ret) = address(safe).call{gas: g}(cd);
        assertTrue(ok);
        recorded = _recorded(address(safe), changeId) != 0;
        assertEq(abi.decode(ret, (bool)), recorded);
        vm.revertToState(snap);
    }

    /// @dev The least gas with which a call of `cd` on the Safe returns rather than reverts: the
    /// tightest gas limit an executor can choose, less the transaction's intrinsic gas.
    function _leastGasThatReturns(bytes memory cd, Executor executor) internal returns (uint256) {
        uint256 lo = 0;
        uint256 hi = 1_000_000;
        while (hi - lo > 1) {
            uint256 mid = (lo + hi) / 2;
            uint256 snap = vm.snapshotState();
            _prepareTarget(executor);
            (bool ok,) = address(safe).call{gas: mid}(cd);
            vm.revertToState(snap);
            if (ok) hi = mid;
            else lo = mid;
        }
        return hi;
    }

    /// @dev Checks that the approvals contract is cold, as a plain transaction finds it, then warms
    /// it if the executor does so first. Each try runs inside a snapshot, and reverting the snapshot
    /// makes the contract cold again.
    function _prepareTarget(Executor executor) internal {
        assertTrue(_isCold(address(approvals)));
        if (executor == Executor.TightWarm) assertGt(address(approvals).code.length, 0);
    }

    // ---- A module ----

    /// @dev An enabled module makes the Safe approve with no owner signature and without using the
    /// nonce. execTransactionFromModuleReturnData passes back the approvals contract's own error,
    /// which execTransaction does not. A module's delegatecall is refused like an owner's.
    function test_module_approvesWithoutOwnerSignatures() public {
        address module = makeAddr("module");
        assertTrue(
            _signAndExec(_tx(safe, address(safe), abi.encodeCall(ModuleManager.enableModule, (module)), CALL, 0))
        );
        assertTrue(safe.isModuleEnabled(module));
        assertEq(safe.nonce(), 1);

        vm.roll(21_000_200);
        (bytes memory data, bytes32 changeId) = _approval(TRANSACTION, "module");
        vm.expectEmit(true, true, true, true, address(approvals));
        emit Approvals.Approved(address(safe), NETWORK_ID_K1, changeId, factsOf(address(safe)));
        vm.prank(module);
        assertTrue(safe.execTransactionFromModule(address(approvals), 0, data, CALL));
        assertEq(_recorded(address(safe), changeId), 21_000_200);
        assertEq(safe.nonce(), 1);

        vm.prank(module);
        (bool ok, bytes memory ret) = safe.execTransactionFromModuleReturnData(address(approvals), 0, data, CALL);
        assertFalse(ok);
        assertEq(ret, abi.encodeWithSelector(Approvals.AlreadyApproved.selector));

        (bytes memory other, bytes32 otherId) = _approval(PROPOSAL, "module");
        vm.prank(module);
        (ok, ret) = safe.execTransactionFromModuleReturnData(address(approvals), 0, other, DELEGATECALL);
        assertFalse(ok);
        assertEq(ret, abi.encodeWithSelector(Approvals.DelegateCallRefused.selector));
        assertEq(_recorded(address(safe), otherId), 0);

        vm.prank(makeAddr("not a module"));
        vm.expectRevert(bytes("GS104"));
        safe.execTransactionFromModule(address(approvals), 0, other, CALL);
    }

    // ---- Setup ----

    /// @dev Safe's setup makes one delegatecall its creator chooses, and code run that way calls
    /// as the Safe. So whoever creates a Safe can have it approve before any owner signs anything.
    /// The record is the one an owners' transaction leaves: the same mapping and the same facts.
    function test_setup_theCreatorCanHaveTheSafeApprove() public {
        SetupCaller setupCaller = new SetupCaller();
        (bytes memory data, bytes32 changeId) = _approval(PROPOSAL, "setup");
        address[] memory owners = new address[](3);
        for (uint256 i = 0; i < 3; i++) {
            owners[i] = ownerAddr[i];
        }
        bytes memory init = abi.encodeCall(
            Safe.setup,
            (
                owners,
                2,
                address(setupCaller),
                abi.encodeCall(SetupCaller.run, (address(approvals), data)),
                address(fallbackHandler),
                address(0),
                0,
                payable(address(0))
            )
        );
        vm.roll(21_000_300);
        Safe made = Safe(payable(address(factory.createProxyWithNonce(singleton, init, 7))));
        assertEq(made.nonce(), 0);
        assertEq(approvals.approved(address(made), NETWORK_ID_K1, changeId), 21_000_300);
        assertEq(wordAt(address(made), NETWORK_ID_K1, changeId, WITH_CODE), wordOf(21_000_300, factsOf(address(made))));
        assertEq(wordAt(address(made), NETWORK_ID_K1, changeId, WITHOUT_CODE), 0);
        assertEq(factsOf(address(made)), factsOf(address(safe)));
    }

    // ---- Owners that are contracts ----

    /// @dev A Safe whose third owner is another Safe (a 1-of-1). Returns both.
    function _safeWithASafeOwner() internal returns (Safe team, Safe ownerSafe) {
        address[] memory one = new address[](1);
        one[0] = ownerAddr[2];
        ownerSafe = _newSafe(one, 1, 1);
        vm.label(address(ownerSafe), "owner safe");

        address[] memory three = new address[](3);
        three[0] = ownerAddr[0];
        three[1] = ownerAddr[1];
        three[2] = address(ownerSafe);
        team = _newSafe(three, 2, 2);
        vm.label(address(team), "team safe");
    }

    /// @dev The owner Safe makes one transaction of its own, signed by its single owner.
    function _ownerSafeRuns(Safe ownerSafe, address to, bytes memory data, Enum.Operation op) internal {
        SafeTx memory t = _tx(ownerSafe, to, data, op, 0);
        assertTrue(_exec(ownerSafe, t, _ecdsa(ownerKey[2], _txHash(ownerSafe, t))));
    }

    /// @dev Signatures from owner 1 (ECDSA) and the owner Safe, in ascending owner order.
    function _withOwnerSafe(bytes memory eoaSig, Safe ownerSafe, bytes memory ownerSafeEntry)
        internal
        view
        returns (bytes memory)
    {
        return address(ownerSafe) < ownerAddr[0]
            ? bytes.concat(ownerSafeEntry, eoaSig)
            : bytes.concat(eoaSig, ownerSafeEntry);
    }

    /// @dev A contract owner signs by calling approveHash on the Safe ahead of time. The executor
    /// is no owner; the Safe finds the owner's approval in its approvedHashes.
    function test_approvedHash_ownerThatIsASafe() public {
        (Safe team, Safe ownerSafe) = _safeWithASafeOwner();
        (bytes memory data, bytes32 changeId) = _approval(VALIDATOR_KEYS, "approved hash");
        SafeTx memory t = _tx(team, address(approvals), data, CALL, 0);
        bytes32 h = _txHash(team, t);

        vm.expectEmit(true, true, true, true, address(team));
        emit ApproveHash(h, address(ownerSafe));
        _ownerSafeRuns(ownerSafe, address(team), abi.encodeCall(Safe.approveHash, (h)), CALL);
        assertEq(team.approvedHashes(address(ownerSafe), h), 1);

        bytes memory sigs = _withOwnerSafe(_ecdsa(ownerKey[0], h), ownerSafe, _approvedHashEntry(address(ownerSafe)));
        vm.prank(makeAddr("executor"));
        assertTrue(_exec(team, t, sigs));
        assertGt(_recorded(address(team), changeId), 0);
        assertEq(_recorded(address(ownerSafe), changeId), 0);
    }

    /// @dev The other way a contract owner signs: EIP-1271. The owner Safe marks the team Safe's
    /// transaction encoding as signed with SignMessageLib (by delegatecall), and the team Safe asks
    /// it through isValidSignature, which Safe's fallback handler answers.
    function test_contractSignature_ownerThatIsASafe() public {
        (Safe team, Safe ownerSafe) = _safeWithASafeOwner();
        (bytes memory data, bytes32 changeId) = _approval(PROPOSAL, "contract signature");
        SafeTx memory t = _tx(team, address(approvals), data, CALL, 0);
        bytes memory hashData = _txHashData(team, t);

        _ownerSafeRuns(
            ownerSafe, address(signMessageLib), abi.encodeCall(SignMessageLib.signMessage, (hashData)), DELEGATECALL
        );

        // Static part: r = the owner Safe, s = where its signature data starts (after both 65-byte
        // entries), v = 0. Dynamic part: an empty signature, so the handler reads signedMessages.
        bytes memory entry = abi.encodePacked(bytes32(uint256(uint160(address(ownerSafe)))), uint256(130), uint8(0));
        bytes memory sigs =
            bytes.concat(_withOwnerSafe(_ecdsa(ownerKey[0], keccak256(hashData)), ownerSafe, entry), bytes32(0));
        assertTrue(_exec(team, t, sigs));
        assertGt(_recorded(address(team), changeId), 0);
    }

    // ---- Owners change ----

    /// @dev The record belongs to the Safe's address, not to its owners: after an owner is swapped,
    /// another removed and the threshold lowered, it is unchanged, and the new owners cannot make
    /// it again.
    function test_ownersChange_recordStays() public {
        vm.roll(300);
        (bytes memory data, bytes32 changeId) = _approval(TRANSACTION, "owners change");
        assertTrue(_signAndExec(_tx(safe, address(approvals), data, CALL, 0)));

        vm.roll(400);
        (address newOwner, uint256 newKey) = makeAddrAndKey("new owner");
        // Safe keeps its owners as a list in setup order: owner 1, 2, 3.
        assertTrue(
            _signAndExec(
                _tx(
                    safe,
                    address(safe),
                    abi.encodeCall(OwnerManager.swapOwner, (ownerAddr[1], ownerAddr[2], newOwner)),
                    CALL,
                    0
                )
            )
        );
        assertEq(_recorded(address(safe), changeId), 300);
        assertTrue(
            _signAndExec(
                _tx(
                    safe,
                    address(safe),
                    abi.encodeCall(OwnerManager.removeOwner, (ownerAddr[0], ownerAddr[1], 1)),
                    CALL,
                    0
                )
            )
        );
        assertEq(safe.getThreshold(), 1);
        assertFalse(safe.isOwner(ownerAddr[1]));
        assertFalse(safe.isOwner(ownerAddr[2]));
        assertTrue(safe.isOwner(newOwner));

        assertEq(_recorded(address(safe), changeId), 300);
        assertEq(wordAt(address(safe), NETWORK_ID_K1, changeId, WITH_CODE), wordFor(address(safe), 300));

        SafeTx memory repeat = _tx(safe, address(approvals), data, CALL, 0);
        bytes memory sig = _ecdsa(newKey, _txHash(safe, repeat));
        vm.expectRevert(bytes("GS013"));
        _exec(safe, repeat, sig);
        assertEq(_recorded(address(safe), changeId), 300);
    }
}

/// @notice The gas of a whole Ethereum transaction that carries one approval through a Safe.
abstract contract SafeGasTest is SafeBase {
    /// @dev A second 2-of-3 Safe with the same owners. It runs one transaction in setUp, so its
    /// nonce word is already non-zero when the test's own transaction starts.
    Safe internal usedSafe;

    function setUp() public virtual override {
        super.setUp();
        address[] memory list = new address[](3);
        for (uint256 i = 0; i < 3; i++) {
            list[i] = ownerAddr[i];
        }
        usedSafe = _newSafe(list, 2, 1);
        vm.label(address(usedSafe), "used safe");
        SafeTx memory t = _tx(usedSafe, address(usedSafe), "", CALL, 0);
        assertTrue(_exec(usedSafe, t, _sign2(usedSafe, t)));
    }

    /// @dev An Ethereum transaction to Safe `s` carrying `cd`: its whole gas and the part spent
    /// executing. It checks that the approval was recorded, then puts the state back.
    ///
    /// Without isolation the call is a frame inside the test's own transaction. This then adds the
    /// intrinsic gas (21,000 and the calldata at 4 a zero byte and 16 a non-zero byte; the
    /// EIP-7623 floor is lower here) to the frame's gas, and first checks that the singleton and
    /// the approvals contract are cold, as a new transaction finds them. The Safe is warm, as the
    /// transaction's own target is. Under `forge test --isolate` the call is a transaction of its
    /// own and forge reports its whole gas. No storage refund arises either way.
    function _wholeTransactionGas(Safe s, bytes memory cd, bytes32 changeId)
        internal
        returns (uint256 total, uint256 execution)
    {
        bool isolated = _isolated();
        uint256 snap = vm.snapshotState();
        assertTrue(_isCold(singleton));
        assertTrue(_isCold(address(approvals)));
        (bool ok, bytes memory ret) = address(s).call(cd);
        uint256 used = _lastCallGasUsed();
        assertTrue(ok);
        assertTrue(abi.decode(ret, (bool)));
        assertGt(_recorded(address(s), changeId), 0);
        vm.revertToState(snap);

        total = isolated ? used : _intrinsicGas(cd) + used;
        execution = total - _intrinsicGas(cd);
    }

    function _intrinsicGas(bytes memory cd) internal pure returns (uint256 gas) {
        gas = 21_000;
        for (uint256 i = 0; i < cd.length; i++) {
            gas += cd[i] == 0 ? 4 : 16;
        }
    }

    /// @dev True under `forge test --isolate`: a plain call then reports at least the 21,000 base.
    /// The probe calls the factory, which the measured transactions do not touch.
    function _isolated() internal returns (bool) {
        (bool ok,) = address(factory).call(abi.encodeCall(factory.proxyCreationCode, ()));
        assertTrue(ok);
        return _lastCallGasUsed() >= 21_000;
    }

    /// @dev An approveTransaction call at a given nonce, built without reading the Safe, so that the
    /// test touches neither the Safe nor the singleton before the measured transaction.
    function _approvalTx(bytes memory data, uint256 nonce) internal view returns (SafeTx memory t) {
        t.to = address(approvals);
        t.data = data;
        t.nonce = nonce;
    }

    /// @dev The execution gas of the fresh Safe's transaction, as measured. It depends on Safe's
    /// code (here compiled with solc 0.8.37, not Safe's own 0.7.6 build), on the approvals contract
    /// and on the EVM version, not on the test's addresses or signatures.
    function _expectedExecutionGas() internal pure virtual returns (uint256);

    /// @dev approveTransaction by CALL, safeTxGas 0, no refund, owners 1 and 2 signing: first from
    /// the fresh Safe (its nonce word goes from zero to one), then from the used one (one to two).
    /// The difference is the nonce word's store alone: 22,100 against 5,000.
    function test_gas_wholeTransaction_approveTransaction() public {
        (bytes memory data, bytes32 changeId) = _approval(TRANSACTION, "gas");

        SafeTx memory t = _approvalTx(data, 0);
        bytes memory cd = _execCalldata(t, _sign2(safe, t));
        (uint256 fresh, uint256 freshExecution) = _wholeTransactionGas(safe, cd, changeId);

        t = _approvalTx(data, 1);
        bytes memory usedCd = _execCalldata(t, _sign2(usedSafe, t));
        (uint256 used, uint256 usedExecution) = _wholeTransactionGas(usedSafe, usedCd, changeId);

        emit log_named_uint("calldata bytes", cd.length);
        emit log_named_uint("intrinsic gas, fresh Safe", _intrinsicGas(cd));
        emit log_named_uint("execution gas, fresh Safe", freshExecution);
        emit log_named_uint("whole transaction gas, fresh Safe (nonce 0 to 1)", fresh);
        emit log_named_uint("whole transaction gas, used Safe (nonce 1 to 2)", used);
        assertEq(freshExecution, _expectedExecutionGas());
        assertEq(freshExecution - usedExecution, 17_100);
    }
}

/// @notice The suites on the Safe singleton: the plain contract, which emits no event of its own
/// for a transaction it runs.
contract SafeSingletonIntegrationTest is SafeIntegrationTest {
    function _newSingleton() internal override returns (address) {
        return address(new Safe());
    }
}

contract SafeSingletonGasTest is SafeGasTest {
    function _newSingleton() internal override returns (address) {
        return address(new Safe());
    }

    function _expectedExecutionGas() internal pure override returns (uint256) {
        return 77_486;
    }
}

/// @notice The suites on SafeL2: the same code, plus an event with every field of each transaction
/// it runs, for chains without tracing.
contract SafeL2IntegrationTest is SafeIntegrationTest {
    function _newSingleton() internal override returns (address) {
        return address(new SafeL2());
    }
}

contract SafeL2GasTest is SafeGasTest {
    function _newSingleton() internal override returns (address) {
        return address(new SafeL2());
    }

    function _expectedExecutionGas() internal pure override returns (uint256) {
        return 86_208;
    }
}
