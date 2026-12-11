// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {Vm} from "forge-std/Test.sol";
import {Base} from "./utils/Base.sol";
import {Approvals} from "../src/Approvals.sol";
import {
    TestWallet,
    TestMultiSend,
    ConstructorCaller,
    OpenForwarder,
    ForcedSender,
    Flooder,
    GasProbe,
    Mortal,
    Redeployer
} from "./utils/Wallets.sol";

/// @notice Unit tests: each rule of the design, one case at a time.
contract ApprovalsTest is Base {
    bytes32 internal constant TX_ID = keccak256("example txId");
    bytes32 internal constant SIGNERS_HASH = keccak256("example signersHash");
    bytes32 internal constant DIGEST = keccak256("example digest");

    // ---- Point 1: a function for each kind, one event ----

    function test_approveTransaction_recordsAndEmits() public {
        vm.roll(19_000_000);
        bytes32 changeId = changeIdOf(TRANSACTION, txApprovalId(TX_ID, SIGNERS_HASH));

        vm.expectEmit(true, true, true, true, address(approvals));
        emit Approvals.Approved(address(wallet), NETWORK_ID_K1, changeId, factsOf(address(wallet)));
        wallet.exec(address(approvals), txCall(NETWORK_ID_K1, TX_ID, SIGNERS_HASH));

        assertEq(approvals.approved(address(wallet), NETWORK_ID_K1, changeId), 19_000_000);
        _wordsAre(address(wallet), changeId, wordFor(address(wallet), 19_000_000), 0);
    }

    function test_approveValidatorKeys_recordsAndEmits() public {
        vm.roll(19_000_001);
        bytes32 changeId = changeIdOf(VALIDATOR_KEYS, DIGEST);

        vm.expectEmit(true, true, true, true, address(approvals));
        emit Approvals.Approved(address(wallet), NETWORK_ID_K1, changeId, factsOf(address(wallet)));
        wallet.exec(address(approvals), keysCall(NETWORK_ID_K1, DIGEST));

        assertEq(approvals.approved(address(wallet), NETWORK_ID_K1, changeId), 19_000_001);
        _wordsAre(address(wallet), changeId, wordFor(address(wallet), 19_000_001), 0);
    }

    function test_approveProposal_recordsAndEmits() public {
        vm.roll(19_000_002);
        bytes32 changeId = changeIdOf(PROPOSAL, DIGEST);

        vm.expectEmit(true, true, true, true, address(approvals));
        emit Approvals.Approved(address(wallet), NETWORK_ID_K1, changeId, factsOf(address(wallet)));
        wallet.exec(address(approvals), proposalCall(NETWORK_ID_K1, DIGEST));

        assertEq(approvals.approved(address(wallet), NETWORK_ID_K1, changeId), 19_000_002);
        _wordsAre(address(wallet), changeId, wordFor(address(wallet), 19_000_002), 0);
    }

    /// @dev The two stored words for (w, NETWORK_ID_K1, changeId), read from storage at the
    /// design's slots: the call made with code, and the call made without.
    function _wordsAre(address w, bytes32 changeId, uint256 withCode, uint256 withoutCode) internal view {
        assertEq(wordAt(w, NETWORK_ID_K1, changeId, WITH_CODE), withCode, "word of the call made with code");
        assertEq(wordAt(w, NETWORK_ID_K1, changeId, WITHOUT_CODE), withoutCode, "word of the call made without code");
    }

    /// @dev The raw log, as a receipt holds it: four topics in this order, and one word of data,
    /// the caller's code facts.
    function test_eventShape_fourTopicsAndTheCodeFacts() public {
        bytes32 changeId = changeIdOf(TRANSACTION, txApprovalId(TX_ID, SIGNERS_HASH));
        vm.recordLogs();
        wallet.exec(address(approvals), txCall(NETWORK_ID_DEVNET, TX_ID, SIGNERS_HASH));
        Vm.Log[] memory logs = vm.getRecordedLogs();

        assertEq(logs.length, 1);
        assertEq(logs[0].emitter, address(approvals));
        assertEq(logs[0].topics.length, 4);
        assertEq(logs[0].topics[0], APPROVED_TOPIC);
        assertEq(logs[0].topics[0], keccak256("Approved(address,bytes32,bytes32,uint56)"));
        assertEq(logs[0].topics[1], bytes32(uint256(uint160(address(wallet)))));
        assertEq(logs[0].topics[2], NETWORK_ID_DEVNET);
        assertEq(logs[0].topics[3], changeId);
        assertEq(logs[0].data.length, 32);
        assertEq(logs[0].data, abi.encode(uint256(factsOf(address(wallet)))));
    }

    function test_selectors() public view {
        assertEq(
            Approvals.approveTransaction.selector, bytes4(keccak256("approveTransaction(bytes32,bytes32,bytes32)"))
        );
        assertEq(Approvals.approveValidatorKeys.selector, bytes4(keccak256("approveValidatorKeys(bytes32,bytes32)")));
        assertEq(Approvals.approveProposal.selector, bytes4(keccak256("approveProposal(bytes32,bytes32)")));
        assertEq(approvals.approved.selector, bytes4(keccak256("approved(address,bytes32,bytes32)")));
    }

    /// @dev One id approved as each of the three kinds gives three records, none read as another.
    function test_kindIsPartOfChangeId() public {
        bytes32 id = txApprovalId(TX_ID, SIGNERS_HASH);
        wallet.exec(address(approvals), txCall(NETWORK_ID_K1, TX_ID, SIGNERS_HASH));
        wallet.exec(address(approvals), keysCall(NETWORK_ID_K1, id));
        wallet.exec(address(approvals), proposalCall(NETWORK_ID_K1, id));

        bytes32 c1 = changeIdOf(TRANSACTION, id);
        bytes32 c2 = changeIdOf(VALIDATOR_KEYS, id);
        bytes32 c3 = changeIdOf(PROPOSAL, id);
        assertTrue(c1 != c2 && c2 != c3 && c1 != c3);
        assertGt(approvals.approved(address(wallet), NETWORK_ID_K1, c1), 0);
        assertGt(approvals.approved(address(wallet), NETWORK_ID_K1, c2), 0);
        assertGt(approvals.approved(address(wallet), NETWORK_ID_K1, c3), 0);
        // The bare id is no changeId of anything approved here.
        assertEq(approvals.approved(address(wallet), NETWORK_ID_K1, id), 0);
    }

    // ---- Point 2: one word an approval, the block number and the code facts, never cleared ----

    function test_wordIsBlockNumberAndStays() public {
        vm.roll(1234);
        wallet.exec(address(approvals), keysCall(NETWORK_ID_K1, DIGEST));
        bytes32 changeId = changeIdOf(VALIDATOR_KEYS, DIGEST);
        vm.roll(99_999);
        // Other approvals by the same wallet and by others leave it as it was.
        wallet.exec(address(approvals), proposalCall(NETWORK_ID_K1, DIGEST));
        TestWallet other = new TestWallet();
        other.exec(address(approvals), keysCall(NETWORK_ID_K1, DIGEST));
        assertEq(approvals.approved(address(wallet), NETWORK_ID_K1, changeId), 1234);
        _wordsAre(address(wallet), changeId, wordFor(address(wallet), 1234), 0);
    }

    function test_unknownApprovalReadsZero() public view {
        assertEq(approvals.approved(address(wallet), NETWORK_ID_K1, keccak256("nothing")), 0);
    }

    /// @dev The word keeps the low 64 bits of the block number, so the facts above them are never
    /// overwritten. No Ethereum block number comes near 2**64.
    function test_blockNumberPast64Bits_storesItsLow64Bits() public {
        uint256 number = (uint256(1) << 64) + 5;
        vm.roll(number);
        assertEq(block.number, number);
        wallet.exec(address(approvals), proposalCall(NETWORK_ID_K1, DIGEST));
        bytes32 changeId = changeIdOf(PROPOSAL, DIGEST);
        _wordsAre(address(wallet), changeId, wordOf(5, factsOf(address(wallet))), 0);
        assertEq(approvals.approved(address(wallet), NETWORK_ID_K1, changeId), 5);
    }

    /// @dev Block 0 is the one block where a record can be an empty word: a caller without code
    /// stores the block number alone, which is zero, so its repeat is taken and logs again. A
    /// caller with code stores its facts, so its repeat reverts, but `approved` returns zero. No
    /// Ethereum transaction runs in block 0, and every other test runs in a later block.
    function test_blockZero_aRecordCanBeAnEmptyWord() public {
        bytes32 changeId = changeIdOf(PROPOSAL, DIGEST);
        address key = makeAddr("key in block zero");
        vm.roll(0);
        vm.recordLogs();
        vm.startPrank(key, key);
        approvals.approveProposal(NETWORK_ID_K1, DIGEST);
        approvals.approveProposal(NETWORK_ID_K1, DIGEST);
        vm.stopPrank();
        assertEq(vm.getRecordedLogs().length, 2);
        _wordsAre(key, changeId, 0, 0);

        wallet.exec(address(approvals), proposalCall(NETWORK_ID_K1, DIGEST));
        _wordsAre(address(wallet), changeId, wordOf(0, factsOf(address(wallet))), 0);
        assertEq(approvals.approved(address(wallet), NETWORK_ID_K1, changeId), 0);
        vm.expectRevert(Approvals.AlreadyApproved.selector);
        wallet.exec(address(approvals), proposalCall(NETWORK_ID_K1, DIGEST));
    }

    // ---- Point 3: a repeat reverts ----

    function test_repeatReverts_eachKind() public {
        wallet.exec(address(approvals), txCall(NETWORK_ID_K1, TX_ID, SIGNERS_HASH));
        wallet.exec(address(approvals), keysCall(NETWORK_ID_K1, DIGEST));
        wallet.exec(address(approvals), proposalCall(NETWORK_ID_K1, DIGEST));
        vm.roll(block.number + 10);

        vm.expectRevert(Approvals.AlreadyApproved.selector);
        wallet.exec(address(approvals), txCall(NETWORK_ID_K1, TX_ID, SIGNERS_HASH));
        vm.expectRevert(Approvals.AlreadyApproved.selector);
        wallet.exec(address(approvals), keysCall(NETWORK_ID_K1, DIGEST));
        vm.expectRevert(Approvals.AlreadyApproved.selector);
        wallet.exec(address(approvals), proposalCall(NETWORK_ID_K1, DIGEST));
    }

    /// @dev Another network, another wallet or another signer list is no repeat.
    function test_notARepeat() public {
        wallet.exec(address(approvals), txCall(NETWORK_ID_K1, TX_ID, SIGNERS_HASH));
        wallet.exec(address(approvals), txCall(NETWORK_ID_DEVNET, TX_ID, SIGNERS_HASH));
        wallet.exec(address(approvals), txCall(NETWORK_ID_K1, TX_ID, keccak256("another list")));
        new TestWallet().exec(address(approvals), txCall(NETWORK_ID_K1, TX_ID, SIGNERS_HASH));
    }

    // ---- Point 4: no value, no fallback ----

    function test_valueReverts_eachFunction() public {
        vm.deal(address(wallet), 1 ether);
        bytes[3] memory calls = [
            txCall(NETWORK_ID_K1, TX_ID, SIGNERS_HASH),
            keysCall(NETWORK_ID_K1, DIGEST),
            proposalCall(NETWORK_ID_K1, DIGEST)
        ];
        for (uint256 i = 0; i < 3; i++) {
            vm.expectRevert();
            wallet.exec{value: 1}(address(approvals), calls[i]);
        }
        assertEq(address(approvals).balance, 0);
    }

    /// @dev The getter takes no ether either. Ether sent to a payable getter would stay in the
    /// contract for good.
    function test_valueReverts_theGetter() public {
        vm.deal(address(this), 1 ether);
        bytes memory data = abi.encodeCall(Approvals.approved, (address(wallet), NETWORK_ID_K1, DIGEST));
        (bool ok, bytes memory ret) = address(approvals).call{value: 1 wei}(data);
        assertFalse(ok);
        assertEq(ret.length, 0);
        assertEq(address(approvals).balance, 0);
    }

    function test_plainTransferReverts() public {
        vm.deal(address(this), 1 ether);
        (bool ok,) = address(approvals).call{value: 1 wei}("");
        assertFalse(ok);
        (ok,) = address(approvals).call{value: 1 wei}(hex"12345678");
        assertFalse(ok);
        assertFalse(payable(address(approvals)).send(1 wei));
        assertEq(address(approvals).balance, 0);
    }

    function test_unknownSelectorReverts() public {
        (bool ok,) = address(approvals).call(hex"deadbeef");
        assertFalse(ok);
        (ok,) = address(approvals).call("");
        assertFalse(ok);
    }

    /// @dev Ether can still be forced in by SELFDESTRUCT, which no contract can refuse. It is then
    /// stuck for good, and nothing in the contract reads it.
    function test_forcedEtherIsInertAndStuck() public {
        vm.deal(address(this), 1 ether);
        new ForcedSender{value: 1 ether}(payable(address(approvals)));
        assertEq(address(approvals).balance, 1 ether);
        wallet.exec(address(approvals), txCall(NETWORK_ID_K1, TX_ID, SIGNERS_HASH));
        assertGt(
            approvals.approved(address(wallet), NETWORK_ID_K1, changeIdOf(1, txApprovalId(TX_ID, SIGNERS_HASH))), 0
        );
        assertEq(address(approvals).balance, 1 ether);
    }

    // ---- Point 5: it refuses delegatecall ----

    function test_delegatecallReverts_eachKind() public {
        vm.expectRevert(Approvals.DelegateCallRefused.selector);
        wallet.execDelegate(address(approvals), txCall(NETWORK_ID_K1, TX_ID, SIGNERS_HASH));
        vm.expectRevert(Approvals.DelegateCallRefused.selector);
        wallet.execDelegate(address(approvals), keysCall(NETWORK_ID_K1, DIGEST));
        vm.expectRevert(Approvals.DelegateCallRefused.selector);
        wallet.execDelegate(address(approvals), proposalCall(NETWORK_ID_K1, DIGEST));
    }

    /// @dev A delegatecall leaves nothing in the wallet's storage and records nothing.
    function test_delegatecallWritesNothing() public {
        bytes32 changeId = changeIdOf(TRANSACTION, txApprovalId(TX_ID, SIGNERS_HASH));
        (bool ok,) = address(wallet)
            .call(
                abi.encodeCall(
                    TestWallet.execDelegate, (address(approvals), txCall(NETWORK_ID_K1, TX_ID, SIGNERS_HASH))
                )
            );
        assertFalse(ok);
        // The slots the delegatecall would have written, in the wallet's own storage.
        assertEq(vm.load(address(wallet), slotOf(address(this), NETWORK_ID_K1, changeId, WITH_CODE)), bytes32(0));
        assertEq(vm.load(address(wallet), slotOf(address(this), NETWORK_ID_K1, changeId, WITHOUT_CODE)), bytes32(0));
        assertEq(approvals.approved(address(wallet), NETWORK_ID_K1, changeId), 0);
        assertEq(approvals.approved(address(this), NETWORK_ID_K1, changeId), 0);
    }

    /// @dev A batch still works: the wallet delegatecalls a MultiSend library, whose inner calls to
    /// this contract are plain calls from the wallet.
    function test_batchThroughMultiSend() public {
        TestMultiSend multiSend = new TestMultiSend();
        address[] memory targets = new address[](2);
        bytes[] memory datas = new bytes[](2);
        targets[0] = address(approvals);
        targets[1] = address(approvals);
        datas[0] = txCall(NETWORK_ID_K1, TX_ID, SIGNERS_HASH);
        datas[1] = keysCall(NETWORK_ID_K1, DIGEST);

        vm.recordLogs();
        wallet.execDelegate(address(multiSend), abi.encodeCall(TestMultiSend.multiSend, (targets, datas)));
        Vm.Log[] memory logs = vm.getRecordedLogs();

        assertEq(logs.length, 2);
        assertEq(logs[0].topics[1], bytes32(uint256(uint160(address(wallet)))));
        assertEq(logs[1].topics[1], bytes32(uint256(uint160(address(wallet)))));
        assertGt(
            approvals.approved(address(wallet), NETWORK_ID_K1, changeIdOf(1, txApprovalId(TX_ID, SIGNERS_HASH))), 0
        );
        assertGt(approvals.approved(address(wallet), NETWORK_ID_K1, changeIdOf(2, DIGEST)), 0);
    }

    /// @dev A batch with a repeat in it reverts whole.
    function test_batchWithRepeatRevertsWhole() public {
        TestMultiSend multiSend = new TestMultiSend();
        address[] memory targets = new address[](2);
        bytes[] memory datas = new bytes[](2);
        targets[0] = address(approvals);
        targets[1] = address(approvals);
        datas[0] = keysCall(NETWORK_ID_K1, DIGEST);
        datas[1] = keysCall(NETWORK_ID_K1, DIGEST);

        vm.expectRevert(Approvals.AlreadyApproved.selector);
        wallet.execDelegate(address(multiSend), abi.encodeCall(TestMultiSend.multiSend, (targets, datas)));
        assertEq(approvals.approved(address(wallet), NETWORK_ID_K1, changeIdOf(2, DIGEST)), 0);
    }

    // ---- Any caller is recorded, with its code facts; the 6529 chain decides which count ----

    /// @dev Each kind is recorded under `caller`, in the mapping for the state its code is in,
    /// with its code facts, and `approved` shows it only when the caller had code.
    function _recordedFor(address caller) internal view {
        bytes32[3] memory ids = [
            changeIdOf(TRANSACTION, txApprovalId(TX_ID, SIGNERS_HASH)),
            changeIdOf(VALIDATOR_KEYS, DIGEST),
            changeIdOf(PROPOSAL, DIGEST)
        ];
        bool hasCode = caller.code.length != 0;
        for (uint256 i = 0; i < 3; i++) {
            assertEq(recordedBlock(caller, NETWORK_ID_K1, ids[i]), block.number);
            assertEq(approvals.approved(caller, NETWORK_ID_K1, ids[i]), hasCode ? block.number : 0);
            if (hasCode) _wordsAre(caller, ids[i], wordFor(caller, block.number), 0);
            else _wordsAre(caller, ids[i], 0, block.number);
        }
    }

    function _approveAllKinds(address caller) internal {
        vm.prank(caller, caller);
        approvals.approveTransaction(NETWORK_ID_K1, TX_ID, SIGNERS_HASH);
        vm.prank(caller, caller);
        approvals.approveValidatorKeys(NETWORK_ID_K1, DIGEST);
        vm.prank(caller, caller);
        approvals.approveProposal(NETWORK_ID_K1, DIGEST);
    }

    /// @dev A key wallet's call is recorded, with zero code facts, in the mapping of calls made
    /// without code, and `approved` does not show it. The chain's first rule never counts it: a
    /// key wallet signs on the chain directly, so a phished call here gains nothing.
    function test_keyWalletIsRecordedWithoutCode() public {
        address key = makeAddr("key wallet");
        assertEq(key.code.length, 0);
        vm.expectEmit(true, true, true, true, address(approvals));
        emit Approvals.Approved(key, NETWORK_ID_K1, changeIdOf(TRANSACTION, txApprovalId(TX_ID, SIGNERS_HASH)), 0);
        _approveAllKinds(key);
        _recordedFor(key);
    }

    /// @dev A contract approving from its constructor has no code yet, so its call is recorded as
    /// a call made without code, under the contract's address, and `approved` does not show it.
    function test_contractUnderConstructionIsRecordedWithoutCode() public {
        bytes32 changeId = changeIdOf(TRANSACTION, txApprovalId(TX_ID, SIGNERS_HASH));
        vm.recordLogs();
        ConstructorCaller c = new ConstructorCaller(address(approvals), txCall(NETWORK_ID_K1, TX_ID, SIGNERS_HASH));
        Vm.Log[] memory logs = vm.getRecordedLogs();
        assertEq(logs.length, 1);
        assertEq(logs[0].topics[1], bytes32(uint256(uint160(address(c)))));
        assertEq(logs[0].data, abi.encode(uint256(0)));
        assertGt(address(c).code.length, 0);
        _wordsAre(address(c), changeId, 0, block.number);
        assertEq(approvals.approved(address(c), NETWORK_ID_K1, changeId), 0);
    }

    /// @dev The constructor's call does not use up the deployed contract's own approval: the
    /// contract approves the same id once it has code, and that call is the one `approved` shows.
    function test_constructorThenTheDeployedContract() public {
        bytes memory data = proposalCall(NETWORK_ID_K1, DIGEST);
        bytes32 changeId = changeIdOf(PROPOSAL, DIGEST);
        vm.roll(500);
        ConstructorCaller c = new ConstructorCaller(address(approvals), data);
        vm.roll(501);
        vm.expectEmit(true, true, true, true, address(approvals));
        emit Approvals.Approved(address(c), NETWORK_ID_K1, changeId, factsOf(address(c)));
        c.exec(address(approvals), data);

        _wordsAre(address(c), changeId, wordFor(address(c), 501), 500);
        assertEq(approvals.approved(address(c), NETWORK_ID_K1, changeId), 501);
        vm.expectRevert(Approvals.AlreadyApproved.selector);
        c.exec(address(approvals), data);
    }

    /// @dev An EIP-7702 account: its code is 0xef0100 followed by the address it delegates to, so
    /// its code facts are 23 bytes and that prefix.
    function test_delegatedAccountIsRecorded_etched() public {
        address account = makeAddr("eip-7702 account");
        makeDelegated(account, address(wallet));
        assertEq(account.code.length, 23);
        assertEq(factsOf(account), DELEGATED_FACTS);
        vm.expectEmit(true, true, true, true, address(approvals));
        emit Approvals.Approved(
            account, NETWORK_ID_K1, changeIdOf(TRANSACTION, txApprovalId(TX_ID, SIGNERS_HASH)), DELEGATED_FACTS
        );
        _approveAllKinds(account);
        _recordedFor(account);
    }

    /// @dev A key wallet calls, then becomes an EIP-7702 account and calls again: one record in
    /// each mapping, and a third call in either state reverts.
    function test_keyWalletThenDelegatedAccount() public {
        address account = makeAddr("key wallet, later delegated");
        bytes32 changeId = changeIdOf(PROPOSAL, DIGEST);
        vm.roll(700);
        vm.prank(account, account);
        approvals.approveProposal(NETWORK_ID_K1, DIGEST);
        vm.prank(account, account);
        vm.expectRevert(Approvals.AlreadyApproved.selector);
        approvals.approveProposal(NETWORK_ID_K1, DIGEST);

        makeDelegated(account, address(wallet));
        vm.roll(701);
        vm.prank(account, account);
        approvals.approveProposal(NETWORK_ID_K1, DIGEST);
        _wordsAre(account, changeId, wordOf(701, DELEGATED_FACTS), 700);
        assertEq(approvals.approved(account, NETWORK_ID_K1, changeId), 701);
        vm.prank(account, account);
        vm.expectRevert(Approvals.AlreadyApproved.selector);
        approvals.approveProposal(NETWORK_ID_K1, DIGEST);
    }

    /// @dev An EIP-7702 account calls, then clears its delegation and calls again: the second
    /// call is recorded as one made without code, and `approved` keeps showing the first.
    function test_delegatedAccountThenKeyWallet() public {
        address account = makeAddr("delegated, later a key wallet");
        bytes32 changeId = changeIdOf(VALIDATOR_KEYS, DIGEST);
        makeDelegated(account, address(wallet));
        vm.roll(800);
        vm.prank(account, account);
        approvals.approveValidatorKeys(NETWORK_ID_K1, DIGEST);

        vm.etch(account, "");
        vm.roll(801);
        vm.expectEmit(true, true, true, true, address(approvals));
        emit Approvals.Approved(account, NETWORK_ID_K1, changeId, 0);
        vm.prank(account, account);
        approvals.approveValidatorKeys(NETWORK_ID_K1, DIGEST);
        _wordsAre(account, changeId, wordOf(800, DELEGATED_FACTS), 801);
        assertEq(approvals.approved(account, NETWORK_ID_K1, changeId), 800);
        vm.prank(account, account);
        vm.expectRevert(Approvals.AlreadyApproved.selector);
        approvals.approveValidatorKeys(NETWORK_ID_K1, DIGEST);
    }

    /// @dev The same through a real EIP-7702 authorization: the account delegates to a wallet's
    /// code and runs that code to call this contract. The key is a throwaway test key that forge
    /// derives from a label; it exists only inside this test.
    function test_delegatedAccountIsRecorded_signedAuthorization() public {
        TestWallet implementation = new TestWallet();
        (address account, uint256 testKey) = makeAddrAndKey("eip-7702 test account");
        vm.signAndAttachDelegation(address(implementation), testKey);
        assertEq(account.code.length, 23);
        assertEq(bytes3(account.code), bytes3(hex"ef0100"));

        vm.recordLogs();
        TestWallet(payable(account)).exec(address(approvals), txCall(NETWORK_ID_K1, TX_ID, SIGNERS_HASH));
        Vm.Log[] memory logs = vm.getRecordedLogs();
        assertEq(logs.length, 1);
        assertEq(logs[0].topics[1], bytes32(uint256(uint160(account))));
        assertEq(logs[0].data, abi.encode(uint256(DELEGATED_FACTS)));
        assertEq(
            approvals.approved(account, NETWORK_ID_K1, changeIdOf(TRANSACTION, txApprovalId(TX_ID, SIGNERS_HASH))),
            block.number
        );
    }

    /// @dev A contract with any code is recorded as a call made with code, even code of one zero
    /// byte, whose facts are its length alone.
    function test_anyCodeIsRecorded() public {
        address a = makeAddr("one-byte code");
        vm.etch(a, hex"00");
        assertEq(factsOf(a), uint56(1) << 24);
        _approveAllKinds(a);
        _recordedFor(a);
    }

    /// @dev The code facts: the length, and the first three bytes with zeros where the code is
    /// shorter. Longer code shows its first three bytes only.
    function test_codeFacts_lengthAndFirstThreeBytes() public {
        bytes[5] memory codes =
            [bytes(hex"ab"), hex"abcd", hex"abcdef", hex"abcdef0123", abi.encodePacked(hex"ef0100", address(this))];
        uint56[5] memory want = [
            (uint56(1) << 24) | 0xab0000,
            (uint56(2) << 24) | 0xabcd00,
            (uint56(3) << 24) | 0xabcdef,
            (uint56(5) << 24) | 0xabcdef,
            DELEGATED_FACTS
        ];
        for (uint256 i = 0; i < codes.length; i++) {
            address a = makeAddr(string.concat("code ", vm.toString(i)));
            vm.etch(a, codes[i]);
            assertEq(factsOf(a), want[i]);
            vm.recordLogs();
            vm.prank(a, a);
            approvals.approveProposal(NETWORK_ID_K1, DIGEST);
            Vm.Log[] memory logs = vm.getRecordedLogs();
            assertEq(logs[0].data, abi.encode(uint256(want[i])));
            _wordsAre(a, changeIdOf(PROPOSAL, DIGEST), wordOf(block.number, want[i]), 0);
        }
    }

    /// @dev The length has 32 bits of the facts. Ethereum caps code at 24,576 bytes (EIP-170), so
    /// this caller, with code past 65,535 bytes, exists only in a test: it shows that the length
    /// is not cut to 16 bits.
    function test_codeFacts_codeLongerThan65535Bytes() public {
        address big = makeAddr("code of 65,537 bytes");
        bytes memory code = new bytes(65_537);
        code[0] = 0x60;
        code[1] = 0x80;
        code[2] = 0x60;
        vm.etch(big, code);
        uint56 want = (uint56(65_537) << 24) | 0x608060;
        assertEq(factsOf(big), want);
        vm.roll(77);
        vm.recordLogs();
        vm.prank(big);
        approvals.approveProposal(NETWORK_ID_K1, DIGEST);
        Vm.Log[] memory logs = vm.getRecordedLogs();
        assertEq(logs[0].data, abi.encode(uint256(want)));
        bytes32 changeId = changeIdOf(PROPOSAL, DIGEST);
        _wordsAre(big, changeId, wordOf(77, want), 0);
        assertEq(approvals.approved(big, NETWORK_ID_K1, changeId), 77);
    }

    /// @dev The same with code of 2^24 + 1 bytes, which shows that the length is not cut to 24
    /// bits or fewer. A cut to 25 to 31 bits would need code of 2^25 bytes or more to show, which
    /// costs more gas to hold in memory than a test has at Foundry's default limit of 2^30. The
    /// bytecode proof and the code snapshot hold those bits. The calldata of `vm.etch` is built
    /// once, in place: a second copy of the code in memory would also cost more than that limit.
    function test_codeFacts_codeLongerThan16777215Bytes() public {
        address huge = makeAddr("code of 16,777,217 bytes");
        uint256 length = 16_777_217;
        bytes4 etch = Vm.etch.selector;
        address cheats = address(vm);
        bool ok;
        assembly ("memory-safe") {
            // etch(address,bytes): the selector, the address, the offset of the bytes, their
            // length, then the code, whose first three bytes are set and whose rest is zero.
            let start := mload(0x40)
            let size := add(100, and(add(length, 31), not(31)))
            mstore(0x40, add(start, size))
            mstore(start, etch)
            mstore(add(start, 4), huge)
            mstore(add(start, 36), 0x40)
            mstore(add(start, 68), length)
            mstore(add(start, 100), 0)
            mstore8(add(start, 100), 0x60)
            mstore8(add(start, 101), 0x80)
            mstore8(add(start, 102), 0x60)
            ok := call(gas(), cheats, 0, start, size, 0, 0)
        }
        assertTrue(ok, "etch");
        assertEq(huge.code.length, length);
        uint56 want = (uint56(length) << 24) | 0x608060;
        vm.roll(78);
        vm.recordLogs();
        vm.prank(huge);
        approvals.approveProposal(NETWORK_ID_K1, DIGEST);
        Vm.Log[] memory logs = vm.getRecordedLogs();
        assertEq(logs[0].data, abi.encode(uint256(want)));
        bytes32 changeId = changeIdOf(PROPOSAL, DIGEST);
        _wordsAre(huge, changeId, wordOf(78, want), 0);
        assertEq(approvals.approved(huge, NETWORK_ID_K1, changeId), 78);
    }

    /// @dev The facts are those of the caller, not of the account that started the transaction or
    /// of this contract: a wallet called by a key wallet shows the wallet's code.
    function test_codeFactsAreTheImmediateCallers() public {
        address key = makeAddr("key that drives the wallet");
        vm.recordLogs();
        vm.prank(key, key);
        wallet.exec(address(approvals), proposalCall(NETWORK_ID_K1, DIGEST));
        Vm.Log[] memory logs = vm.getRecordedLogs();
        assertEq(logs[0].topics[1], bytes32(uint256(uint160(address(wallet)))));
        assertEq(logs[0].data, abi.encode(uint256(factsOf(address(wallet)))));
        assertGt(factsOf(address(wallet)), 0);
        assertEq(recordedBlock(key, NETWORK_ID_K1, changeIdOf(PROPOSAL, DIGEST)), 0);
    }

    /// @dev The stated limit: a contract that calls for anyone lets anyone approve in its name.
    function test_openForwarderLetsAnyoneApprove() public {
        OpenForwarder forwarder = new OpenForwarder();
        vm.prank(makeAddr("stranger"));
        forwarder.forward(address(approvals), txCall(NETWORK_ID_K1, TX_ID, SIGNERS_HASH));
        assertGt(
            approvals.approved(address(forwarder), NETWORK_ID_K1, changeIdOf(1, txApprovalId(TX_ID, SIGNERS_HASH))), 0
        );
    }

    // ---- Point 7: networkId and the id are not zero ----

    function test_zeroArgumentsRevert() public {
        bytes[7] memory calls = [
            txCall(0, TX_ID, SIGNERS_HASH),
            txCall(NETWORK_ID_K1, 0, SIGNERS_HASH),
            txCall(NETWORK_ID_K1, TX_ID, 0),
            keysCall(0, DIGEST),
            keysCall(NETWORK_ID_K1, 0),
            proposalCall(0, DIGEST),
            proposalCall(NETWORK_ID_K1, 0)
        ];
        for (uint256 i = 0; i < calls.length; i++) {
            vm.expectRevert(Approvals.ZeroArgument.selector);
            wallet.exec(address(approvals), calls[i]);
        }
    }

    /// @dev The delegatecall check comes first, then the zero check.
    function test_checkOrder() public {
        vm.expectRevert(Approvals.DelegateCallRefused.selector);
        wallet.execDelegate(address(approvals), proposalCall(0, 0));
        vm.prank(makeAddr("key"));
        vm.expectRevert(Approvals.ZeroArgument.selector);
        approvals.approveProposal(0, 0);
    }

    // ---- Point 10: the layout is two mappings, at slots 0 and 1, and nothing else ----

    function test_mappingSlotsAndImmutableHoldNothingInStorage() public {
        wallet.exec(address(approvals), txCall(NETWORK_ID_K1, TX_ID, SIGNERS_HASH));
        vm.prank(makeAddr("key wallet"));
        approvals.approveProposal(NETWORK_ID_K1, DIGEST);
        for (uint256 i = 0; i < 4; i++) {
            assertEq(vm.load(address(approvals), bytes32(i)), bytes32(0));
        }
    }

    /// @dev Nothing but the one word is written: the storage writes of a call are exactly one.
    function test_exactlyOneStorageWrite() public {
        vm.record();
        wallet.exec(address(approvals), txCall(NETWORK_ID_K1, TX_ID, SIGNERS_HASH));
        (, bytes32[] memory writes) = vm.accesses(address(approvals));
        assertEq(writes.length, 1);
        assertEq(
            writes[0],
            slotOf(address(wallet), NETWORK_ID_K1, changeIdOf(1, txApprovalId(TX_ID, SIGNERS_HASH)), WITH_CODE)
        );
    }

    /// @dev The same for a caller without code: one write, under the other mapping.
    function test_exactlyOneStorageWrite_withoutCode() public {
        address key = makeAddr("key wallet");
        vm.record();
        vm.prank(key, key);
        approvals.approveTransaction(NETWORK_ID_K1, TX_ID, SIGNERS_HASH);
        (, bytes32[] memory writes) = vm.accesses(address(approvals));
        assertEq(writes.length, 1);
        assertEq(writes[0], slotOf(key, NETWORK_ID_K1, changeIdOf(1, txApprovalId(TX_ID, SIGNERS_HASH)), WITHOUT_CODE));
    }

    // ---- Point 11: what an event costs its emitter ----

    /// @dev The gas of one approval call from a wallet: no 21,000 transaction base and no
    /// calldata, but the CALL with its cold account access, the dispatcher, the delegatecall check,
    /// the caller's code facts (the caller is warm), a fresh slot (22,100) and a four-topic log
    /// with one word of data (2,131). Each kind has its own test so that each call finds this
    /// contract cold, as a Safe's call does.
    function _coldCallGas(bytes memory data) internal returns (uint256) {
        GasProbe probe = new GasProbe();
        vm.cool(address(approvals));
        return probe.measure(address(approvals), data);
    }

    function test_gas_coldApproveTransaction() public {
        uint256 used = _coldCallGas(txCall(NETWORK_ID_K1, TX_ID, SIGNERS_HASH));
        emit log_named_uint("gas, cold call of approveTransaction", used);
        assertGt(used, 28_000);
        assertLt(used, 29_500);
    }

    function test_gas_coldApproveValidatorKeys() public {
        uint256 used = _coldCallGas(keysCall(NETWORK_ID_K1, DIGEST));
        emit log_named_uint("gas, cold call of approveValidatorKeys", used);
        assertGt(used, 28_000);
        assertLt(used, 29_500);
    }

    function test_gas_coldApproveProposal() public {
        uint256 used = _coldCallGas(proposalCall(NETWORK_ID_K1, DIGEST));
        emit log_named_uint("gas, cold call of approveProposal", used);
        assertGt(used, 28_000);
        assertLt(used, 29_500);
    }

    /// @dev The least an event costs a flooder under the Cancun rules: one contract approving
    /// distinct ids in a loop, so every call after the first finds this contract warm. The design
    /// uses 25,000 gas an event as the floor; this measures the real one.
    function test_gasFloorOfABatchedFlood() public {
        Flooder flooder = new Flooder();
        flooder.flood(approvals, NETWORK_ID_K1, 1, 1); // the first call pays the cold access
        vm.cool(address(approvals));
        flooder.warm(approvals);
        uint256 n = 200;
        uint256 before = gasleft();
        flooder.flood(approvals, NETWORK_ID_K1, 1000, n);
        uint256 used = before - gasleft();
        emit log_named_uint("gas an event, batched flood, loop overhead included", used / n);
        assertGt(used / n, 23_000);
    }

    /// @dev A Safe transaction with a non-zero safeTxGas gives the inner call that much gas. Too
    /// little and the approval is not made at all; nothing is half-written. The two figures are
    /// for the Cancun rules these tests run under. A wallet that sets safeTxGas takes its figure
    /// from the network it is on (docs/gas.md).
    function test_tooLittleGasRecordsNothing() public {
        bytes memory data = txCall(NETWORK_ID_K1, TX_ID, SIGNERS_HASH);
        bytes32 changeId = changeIdOf(1, txApprovalId(TX_ID, SIGNERS_HASH));
        vm.cool(address(approvals));
        assertFalse(wallet.execWithGas(address(approvals), data, 20_000));
        assertEq(approvals.approved(address(wallet), NETWORK_ID_K1, changeId), 0);
        vm.cool(address(approvals));
        assertTrue(wallet.execWithGas(address(approvals), data, 40_000));
        assertGt(approvals.approved(address(wallet), NETWORK_ID_K1, changeId), 0);
    }

    // ---- The deployed code: no calls, no creation, no self-destruct, one kind of log ----

    function test_codeHasNoCallsCreatesOrSelfdestruct() public view {
        bytes memory code = address(approvals).code;
        // The CBOR metadata at the end is data, not code; its length is in the last two bytes.
        uint256 end = code.length - 2 - (uint256(uint8(code[code.length - 2])) << 8 | uint8(code[code.length - 1]));
        uint256 log4s;
        uint256 sstores;
        for (uint256 i = 0; i < end; i++) {
            uint8 op = uint8(code[i]);
            if (op >= 0x60 && op <= 0x7f) {
                i += op - 0x5f; // skip PUSH1..PUSH32 data
                continue;
            }
            assertTrue(op != 0xf0, "CREATE");
            assertTrue(op != 0xf1, "CALL");
            assertTrue(op != 0xf2, "CALLCODE");
            assertTrue(op != 0xf4, "DELEGATECALL");
            assertTrue(op != 0xf5, "CREATE2");
            assertTrue(op != 0xfa, "STATICCALL");
            assertTrue(op != 0xff, "SELFDESTRUCT");
            assertTrue(op != 0x31 && op != 0x47, "BALANCE or SELFBALANCE");
            assertTrue(op < 0xa0 || op > 0xa3, "LOG0 to LOG3");
            assertTrue(op != 0x5c && op != 0x5d, "TLOAD or TSTORE");
            if (op == 0xa4) log4s++;
            if (op == 0x55) sstores++;
        }
        assertEq(log4s, 1, "one LOG4");
        assertEq(sstores, 1, "one SSTORE");
    }

    /// @dev Every opcode of the runtime, with its exact count; any other opcode is refused. A change
    /// that adds a path, a second write, a different event or a read of the block environment
    /// (ORIGIN, CHAINID, TIMESTAMP, EXTCODEHASH and the like are absent; EXTCODESIZE and
    /// EXTCODECOPY appear once each, for the caller's code facts) changes these counts, and this
    /// table is a second thing to edit beside the snapshots, in plain sight in the diff.
    function test_opcodeAllowlistWithExactCounts() public view {
        uint8[56] memory ops = [
            0x00,
            0x01,
            0x03,
            0x10,
            0x12,
            0x14,
            0x15,
            0x16,
            0x17,
            0x19,
            0x1b,
            0x1c,
            0x20,
            0x30,
            0x33,
            0x34,
            0x35,
            0x36,
            0x3b,
            0x3c,
            0x43,
            0x50,
            0x51,
            0x52,
            0x54,
            0x55,
            0x56,
            0x57,
            0x5b,
            0x5f,
            0x60,
            0x61,
            0x63,
            0x66,
            0x67,
            0x6e,
            0x7f,
            0x80,
            0x81,
            0x82,
            0x83,
            0x84,
            0x85,
            0x86,
            0x88,
            0x89,
            0x90,
            0x91,
            0x92,
            0x93,
            0x94,
            0x95,
            0xa4,
            0xf3,
            0xfd,
            0xfe
        ];
        uint16[56] memory counts = [
            uint16(1),
            20,
            18,
            1,
            3,
            6,
            16,
            10,
            2,
            1,
            12,
            2,
            9,
            1,
            4,
            1,
            9,
            5,
            1,
            1,
            1,
            34,
            21,
            30,
            2,
            1,
            25,
            20,
            43,
            32,
            82,
            51,
            10,
            2,
            2,
            1,
            2,
            26,
            24,
            14,
            17,
            11,
            3,
            3,
            1,
            1,
            35,
            21,
            6,
            4,
            1,
            2,
            1,
            1,
            11,
            1
        ];
        bytes memory code = address(approvals).code;
        uint256 end = code.length - 2 - (uint256(uint8(code[code.length - 2])) << 8 | uint8(code[code.length - 1]));
        uint256[256] memory seen;
        for (uint256 i = 0; i < end; i++) {
            uint8 op = uint8(code[i]);
            seen[op]++;
            if (op >= 0x60 && op <= 0x7f) i += op - 0x5f;
        }
        uint256[256] memory allowed;
        for (uint256 k = 0; k < ops.length; k++) {
            allowed[ops[k]] = counts[k];
            assertEq(seen[ops[k]], counts[k], string.concat("count of opcode ", vm.toString(ops[k])));
        }
        for (uint256 op = 0; op < 256; op++) {
            if (allowed[op] == 0) assertEq(seen[op], 0, string.concat("opcode not allowed: ", vm.toString(op)));
        }
    }

    // ---- The calldata each function takes, and what it returns ----

    /// @dev The getter returns one word. It refuses a wallet word that is not an address, and
    /// arguments cut short.
    function test_getterRefusesMalformedArguments() public view {
        bytes32 walletWord = bytes32(uint256(uint160(address(wallet))));
        bytes4 selector = Approvals.approved.selector;
        (bool ok, bytes memory ret) =
            address(approvals).staticcall(abi.encodePacked(selector, walletWord, NETWORK_ID_K1, DIGEST));
        assertTrue(ok);
        assertEq(ret.length, 32);

        bytes32 dirty = walletWord | bytes32(uint256(1) << 160);
        (ok, ret) = address(approvals).staticcall(abi.encodePacked(selector, dirty, NETWORK_ID_K1, DIGEST));
        assertFalse(ok);
        assertEq(ret.length, 0);

        (ok, ret) =
            address(approvals).staticcall(abi.encodePacked(selector, walletWord, NETWORK_ID_K1, bytes31(DIGEST)));
        assertFalse(ok);
        assertEq(ret.length, 0);
    }

    /// @dev An approve function returns no data. Arguments cut short are refused and write
    /// nothing: the missing byte is not read as zero.
    function test_approveReturnsNothingAndRefusesShortArguments() public {
        bytes[3] memory calls = [
            txCall(NETWORK_ID_K1, TX_ID, SIGNERS_HASH),
            keysCall(NETWORK_ID_K1, DIGEST),
            proposalCall(NETWORK_ID_K1, DIGEST)
        ];
        for (uint256 i = 0; i < 3; i++) {
            bytes memory short = new bytes(calls[i].length - 1);
            for (uint256 j = 0; j < short.length; j++) {
                short[j] = calls[i][j];
            }
            vm.record();
            vm.prank(address(wallet));
            (bool ok, bytes memory ret) = address(approvals).call(short);
            assertFalse(ok);
            assertEq(ret.length, 0);
            (, bytes32[] memory writes) = vm.accesses(address(approvals));
            assertEq(writes.length, 0);

            vm.prank(address(wallet));
            (ok, ret) = address(approvals).call(calls[i]);
            assertTrue(ok);
            assertEq(ret.length, 0);
        }
    }

    // ---- Smaller cases ----

    /// @dev A STATICCALL cannot write, so an approve function reverts under it.
    function test_staticcallReverts() public {
        vm.prank(address(wallet));
        (bool ok,) = address(approvals).staticcall(proposalCall(NETWORK_ID_K1, DIGEST));
        assertFalse(ok);
    }

    /// @dev An EIP-7702 account delegated to this contract runs its code in the account's own
    /// context, which the delegatecall check refuses.
    function test_accountDelegatedToThisContractReverts() public {
        address account = makeAddr("delegated to approvals");
        makeDelegated(account, address(approvals));
        vm.prank(address(wallet));
        (bool ok, bytes memory ret) = account.call(proposalCall(NETWORK_ID_K1, DIGEST));
        assertFalse(ok);
        assertEq(bytes4(ret), Approvals.DelegateCallRefused.selector);
    }
}

/// @notice A record outlives the code that made it. The code at an address can be created, used
/// to approve and destroyed in one transaction (EIP-6780), and other code can later be deployed at
/// the same address with CREATE2. `setUp` is one transaction and each test another.
contract RedeployedCodeTest is Base {
    bytes32 internal constant DIGEST = keccak256("approved by the first code");

    Redeployer internal redeployer;
    address internal reused;
    uint56 internal firstFacts;

    function setUp() public override {
        super.setUp();
        redeployer = new Redeployer();
        vm.roll(500);
        reused = redeployer.deploy(type(Mortal).runtimeCode);
        firstFacts = factsOf(reused);
        Mortal(reused).run(address(approvals), proposalCall(NETWORK_ID_K1, DIGEST));
        Mortal(reused).die();
    }

    function test_recordStandsWhenOtherCodeTakesTheAddress() public {
        bytes32 changeId = changeIdOf(PROPOSAL, DIGEST);
        assertEq(reused.code.length, 0);
        assertEq(wordAt(reused, NETWORK_ID_K1, changeId, WITH_CODE), wordOf(500, firstFacts));
        assertEq(approvals.approved(reused, NETWORK_ID_K1, changeId), 500);

        vm.roll(600);
        assertEq(redeployer.deploy(type(TestWallet).runtimeCode), reused);
        uint56 secondFacts = factsOf(reused);
        assertNotEq(secondFacts, firstFacts);

        // The record still names the first code, and the second cannot replace it.
        vm.expectRevert(Approvals.AlreadyApproved.selector);
        TestWallet(payable(reused)).exec(address(approvals), proposalCall(NETWORK_ID_K1, DIGEST));
        assertEq(wordAt(reused, NETWORK_ID_K1, changeId, WITH_CODE), wordOf(500, firstFacts));

        // A new id is recorded with the second code's facts.
        bytes32 later = keccak256("approved by the second code");
        TestWallet(payable(reused)).exec(address(approvals), proposalCall(NETWORK_ID_K1, later));
        assertEq(wordAt(reused, NETWORK_ID_K1, changeIdOf(PROPOSAL, later), WITH_CODE), wordOf(600, secondFacts));
    }
}
