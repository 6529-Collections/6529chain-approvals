// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {Test, Vm} from "forge-std/Test.sol";
import {StdInvariant} from "forge-std/StdInvariant.sol";
import {Approvals} from "../src/Approvals.sol";
import {TestWallet, TestMultiSend} from "./utils/Wallets.sol";

/// @notice Drives the contract with every kind of caller, call and mistake, and keeps its own
/// account of what should be on record. The invariants compare the two.
contract Handler is Test {
    bytes32 internal constant APPROVED_TOPIC = keccak256("Approved(address,bytes32,bytes32,uint56)");

    /// @dev One stored word's key: the mapping at `root` (0 for calls made with code, 1 for calls
    /// made without), then the wallet, the network and the changeId.
    struct Key {
        address wallet;
        bytes32 networkId;
        bytes32 changeId;
        uint256 root;
    }

    Approvals public immutable approvals;
    TestMultiSend internal immutable multiSend;
    TestWallet[3] internal wallets;
    address internal immutable keyWallet;
    address internal immutable delegatedAccount;
    /// @dev An account whose code comes and goes: a key wallet that sets and clears an EIP-7702
    /// delegation.
    address internal immutable shifter;
    bytes32[3] internal networks;

    // The handler's own account.
    Key[] internal recorded;
    uint256[] internal recordedWord;
    mapping(bytes32 => uint256) internal expected; // hash of a key => the word, zero if never
    Key[] internal touched; // every key any call could have written, made or refused
    uint256 public successes;
    uint256 public approvedEvents;
    uint256 public wrongLogs;
    uint256 public refusedWrites;

    constructor(Approvals approvals_) {
        approvals = approvals_;
        multiSend = new TestMultiSend();
        for (uint256 i = 0; i < 3; i++) {
            wallets[i] = new TestWallet();
        }
        keyWallet = makeAddr("key wallet");
        delegatedAccount = makeAddr("eip-7702 account");
        shifter = makeAddr("account whose code comes and goes");
        vm.etch(delegatedAccount, abi.encodePacked(hex"ef0100", address(wallets[0])));
        networks = [
            bytes32(0xf2da16732d8b1807cf341522824d9942be9c3d21def66ac1ee79610191c7dedf),
            bytes32(0x53929f81f84ac199d1155e0cff0ae25cc43ca45d7434abdabf675c583f1c02b5),
            keccak256("a third network")
        ];
    }

    // ---- actions ----

    /// @dev A wallet approves. Small ids make repeats common; large ones make fresh records.
    function approve(uint256 walletSeed, uint256 networkSeed, uint256 kindSeed, uint256 a, uint256 b) external {
        TestWallet w = wallets[walletSeed % 3];
        (uint8 kind, bytes32 networkId, bytes32 x, bytes32 y) = _args(networkSeed, kindSeed, a, b);
        Key memory k = _touch(address(w), networkId, _changeId(kind, x, y));

        vm.recordLogs();
        (bool ok,) =
            address(w).call(abi.encodeCall(TestWallet.exec, (address(approvals), _call(kind, networkId, x, y))));
        _settle(ok, k);
    }

    /// @dev Two approvals in one wallet transaction, through a MultiSend delegatecall.
    function approveBatch(uint256 walletSeed, uint256 networkSeed, uint256 kindSeed, uint256 a, uint256 b) external {
        TestWallet w = wallets[walletSeed % 3];
        (uint8 kind, bytes32 networkId, bytes32 x, bytes32 y) = _args(networkSeed, kindSeed, a, b);
        bytes32 x2 = bytes32(uint256(x) + 1);
        Key memory k1 = _touch(address(w), networkId, _changeId(kind, x, y));
        Key memory k2 = _touch(address(w), networkId, _changeId(kind, x2, y));

        address[] memory targets = new address[](2);
        bytes[] memory datas = new bytes[](2);
        targets[0] = address(approvals);
        targets[1] = address(approvals);
        datas[0] = _call(kind, networkId, x, y);
        datas[1] = _call(kind, networkId, x2, y);

        vm.recordLogs();
        (bool ok,) = address(w)
            .call(
                abi.encodeCall(
                    TestWallet.execDelegate,
                    (address(multiSend), abi.encodeCall(TestMultiSend.multiSend, (targets, datas)))
                )
            );
        Vm.Log[] memory logs = vm.getRecordedLogs();
        if (!ok) {
            // A batch is refused only when one of its two approvals is a repeat. (Forge's log
            // recorder keeps logs of frames that later reverted, so they are not counted here; a
            // real receipt has none, and the invariants check that nothing was written.)
            if (expected[_hash(k1)] == 0 && expected[_hash(k2)] == 0) wrongLogs++;
            return;
        }
        // Both were fresh: the batch reverts whole otherwise.
        if (_countApproved(logs) != 2) wrongLogs++;
        _expectLog(logs, k1, 0);
        _expectLog(logs, k2, 1);
        _note(k1);
        _note(k2);
    }

    /// @dev A key wallet approves. It is recorded under its own address, as a call made without
    /// code; the chain's first rule ignores it.
    function approveAsKeyWallet(uint256 networkSeed, uint256 kindSeed, uint256 a, uint256 b) external {
        _approveAs(keyWallet, networkSeed, kindSeed, a, b);
    }

    /// @dev An EIP-7702 account approves. It is recorded under its own address, as a call made
    /// with code.
    function approveAsDelegatedAccount(uint256 networkSeed, uint256 kindSeed, uint256 a, uint256 b) external {
        _approveAs(delegatedAccount, networkSeed, kindSeed, a, b);
    }

    /// @dev The account whose code comes and goes approves, in whichever state it is in. Its ids
    /// are few, so that it meets its own earlier records in both states.
    function approveAsShifter(uint256 networkSeed, uint256 kindSeed, uint256 a) external {
        _approveAs(shifter, networkSeed, kindSeed, bound(a, 1, 3) * 2, 1);
    }

    /// @dev The same account sets or clears its delegation.
    function shift(bool delegate) external {
        vm.etch(shifter, delegate ? abi.encodePacked(hex"ef0100", address(wallets[1])) : bytes(""));
    }

    /// @dev A wallet sends the call with the delegatecall operation. It must always fail and leave
    /// nothing in the wallet's storage or this contract's.
    function approveByDelegatecall(uint256 walletSeed, uint256 networkSeed, uint256 kindSeed, uint256 a, uint256 b)
        external
    {
        TestWallet w = wallets[walletSeed % 3];
        (uint8 kind, bytes32 networkId, bytes32 x, bytes32 y) = _args(networkSeed, kindSeed, a, b);
        bytes32 changeId = _changeId(kind, x, y);
        _touch(address(w), networkId, changeId);
        _touch(address(this), networkId, changeId);

        vm.recordLogs();
        (bool ok,) =
            address(w).call(abi.encodeCall(TestWallet.execDelegate, (address(approvals), _call(kind, networkId, x, y))));
        if (ok || _countApproved(vm.getRecordedLogs()) != 0) refusedWrites++;
        for (uint256 root = 0; root < 2; root++) {
            if (vm.load(address(w), _slot(Key(address(this), networkId, changeId, root))) != 0) refusedWrites++;
        }
    }

    /// @dev Someone sends ether, with a function call or without one. It must always fail.
    function sendEther(uint256 walletSeed, uint256 value, bool withCall, uint256 a) external {
        TestWallet w = wallets[walletSeed % 3];
        value = bound(value, 1, 1e24);
        vm.deal(address(this), value);
        bytes memory data = withCall ? _call(3, networks[0], bytes32(bound(a, 1, type(uint256).max)), 0) : bytes("");
        (bool ok,) = address(w).call{value: value}(abi.encodeCall(TestWallet.exec, (address(approvals), data)));
        if (ok) refusedWrites++;
    }

    /// @dev Time passes on Ethereum.
    function roll(uint256 blocks) external {
        vm.roll(block.number + bound(blocks, 1, 50_000));
    }

    // ---- what the invariants read ----

    function recordedCount() external view returns (uint256) {
        return recorded.length;
    }

    function recordedAtIndex(uint256 i) external view returns (Key memory, uint256) {
        return (recorded[i], recordedWord[i]);
    }

    function touchedCount() external view returns (uint256) {
        return touched.length;
    }

    function touchedAtIndex(uint256 i) external view returns (Key memory, uint256) {
        Key memory k = touched[i];
        return (k, expected[_hash(k)]);
    }

    function slotOf(Key memory k) external pure returns (bytes32) {
        return _slot(k);
    }

    // ---- internals ----

    /// @dev Notes both of the caller's keys for (networkId, changeId) as ones a call could write,
    /// and returns the one for the state the caller's code is in now.
    function _touch(address caller, bytes32 networkId, bytes32 changeId) internal returns (Key memory) {
        touched.push(Key(caller, networkId, changeId, 0));
        touched.push(Key(caller, networkId, changeId, 1));
        return Key(caller, networkId, changeId, caller.code.length == 0 ? 1 : 0);
    }

    function _approveAs(address caller, uint256 networkSeed, uint256 kindSeed, uint256 a, uint256 b) internal {
        (uint8 kind, bytes32 networkId, bytes32 x, bytes32 y) = _args(networkSeed, kindSeed, a, b);
        Key memory k = _touch(caller, networkId, _changeId(kind, x, y));
        vm.recordLogs();
        vm.prank(caller, caller);
        (bool ok,) = address(approvals).call(_call(kind, networkId, x, y));
        _settle(ok, k);
    }

    function _settle(bool ok, Key memory k) internal {
        Vm.Log[] memory logs = vm.getRecordedLogs();
        bool fresh = expected[_hash(k)] == 0;
        if (!ok) {
            // The only refusal a caller with non-zero arguments can meet is a repeat in the state
            // its code is in.
            if (fresh || _countApproved(logs) != 0) wrongLogs++;
            return;
        }
        if (!fresh || _countApproved(logs) != 1) wrongLogs++;
        _expectLog(logs, k, 0);
        _note(k);
    }

    function _note(Key memory k) internal {
        uint256 word = block.number | (_facts(k.wallet) << 64);
        expected[_hash(k)] = word;
        recorded.push(k);
        recordedWord.push(word);
        successes++;
    }

    /// @dev The code facts of `w` as its code stands: the length in bits 24 to 55, the first three
    /// bytes in bits 0 to 23.
    function _facts(address w) internal view returns (uint256) {
        bytes memory code = w.code;
        uint256 prefix;
        for (uint256 i = 0; i < 3; i++) {
            prefix = (prefix << 8) | (i < code.length ? uint8(code[i]) : 0);
        }
        return (code.length << 24) | prefix;
    }

    /// @dev Counts this contract's logs. Only logs of a call that succeeded are added to
    /// `approvedEvents`; a refused call's are counted to check there are none.
    function _countApproved(Vm.Log[] memory logs) internal returns (uint256 n) {
        for (uint256 i = 0; i < logs.length; i++) {
            if (logs[i].emitter == address(approvals)) n++;
        }
        approvedEvents += n;
    }

    /// @dev The `which`-th log of this contract names the key's wallet, network and changeId and
    /// carries the wallet's code facts, in the design's form. A wallet with code logs non-zero
    /// facts, and one without logs zero.
    function _expectLog(Vm.Log[] memory logs, Key memory k, uint256 which) internal {
        uint256 seen;
        for (uint256 i = 0; i < logs.length; i++) {
            if (logs[i].emitter != address(approvals)) continue;
            if (seen++ != which) continue;
            Vm.Log memory l = logs[i];
            uint256 facts = _facts(k.wallet);
            if (
                l.topics.length != 4 || l.topics[0] != APPROVED_TOPIC
                    || l.topics[1] != bytes32(uint256(uint160(k.wallet))) || l.topics[2] != k.networkId
                    || l.topics[3] != k.changeId || keccak256(l.data) != keccak256(abi.encode(facts))
                    || (facts == 0) != (k.root == 1)
            ) wrongLogs++;
            return;
        }
        wrongLogs++;
    }

    function _args(uint256 networkSeed, uint256 kindSeed, uint256 a, uint256 b)
        internal
        view
        returns (uint8 kind, bytes32 networkId, bytes32 x, bytes32 y)
    {
        kind = uint8(bound(kindSeed, 1, 3));
        networkId = networks[networkSeed % 3];
        // Half the time a small id, so that repeats happen.
        x = a % 2 == 0 ? bytes32(bound(a, 1, 6)) : bytes32(bound(a, 7, type(uint256).max - 1));
        y = bytes32(bound(b, 1, 3));
    }

    function _call(uint8 kind, bytes32 networkId, bytes32 x, bytes32 y) internal pure returns (bytes memory) {
        if (kind == 1) return abi.encodeCall(Approvals.approveTransaction, (networkId, x, y));
        if (kind == 2) return abi.encodeCall(Approvals.approveValidatorKeys, (networkId, x));
        return abi.encodeCall(Approvals.approveProposal, (networkId, x));
    }

    function _changeId(uint8 kind, bytes32 x, bytes32 y) internal pure returns (bytes32) {
        bytes32 id = kind == 1 ? keccak256(bytes.concat(x, y)) : x;
        return keccak256(bytes.concat(bytes1(kind), id));
    }

    function _slot(Key memory k) internal pure returns (bytes32) {
        bytes32 outer = keccak256(bytes.concat(bytes32(uint256(uint160(k.wallet))), bytes32(k.root)));
        return keccak256(bytes.concat(k.changeId, keccak256(bytes.concat(k.networkId, outer))));
    }

    function _hash(Key memory k) internal pure returns (bytes32) {
        return keccak256(abi.encode(k.wallet, k.networkId, k.changeId, k.root));
    }
}

/// @notice The design's invariants over long random runs of the handler's actions.
contract ApprovalsInvariantTest is StdInvariant, Test {
    Approvals internal approvals;
    Handler internal handler;

    function setUp() public {
        vm.roll(1);
        approvals = new Approvals();
        handler = new Handler(approvals);
        targetContract(address(handler));
        bytes4[] memory actions = new bytes4[](9);
        actions[0] = Handler.approve.selector;
        actions[1] = Handler.approveBatch.selector;
        actions[2] = Handler.approveAsKeyWallet.selector;
        actions[3] = Handler.approveAsDelegatedAccount.selector;
        actions[4] = Handler.approveAsShifter.selector;
        actions[5] = Handler.shift.selector;
        actions[6] = Handler.approveByDelegatecall.selector;
        actions[7] = Handler.sendEther.selector;
        actions[8] = Handler.roll.selector;
        targetSelector(FuzzSelector({addr: address(handler), selectors: actions}));
    }

    /// @notice A word, once written, never changes and is never deleted.
    function invariant_recordsNeverChange() public view {
        uint256 n = handler.recordedCount();
        for (uint256 i = 0; i < n; i++) {
            (Handler.Key memory k, uint256 word) = handler.recordedAtIndex(i);
            assertEq(uint256(vm.load(address(approvals), handler.slotOf(k))), word);
        }
    }

    /// @notice A word is set only for the account that made the call, in the mapping for the state
    /// that account's code was in: every key any action could have touched, in either mapping,
    /// holds exactly the word the handler saw written there. `approved` reads the mapping of calls
    /// made with code and no other.
    function invariant_onlyTheNamedAccountRecordsInItsState() public view {
        uint256 n = handler.touchedCount();
        for (uint256 i = 0; i < n; i++) {
            (Handler.Key memory k, uint256 word) = handler.touchedAtIndex(i);
            assertEq(uint256(vm.load(address(approvals), handler.slotOf(k))), word);
            if (k.root == 0) {
                assertEq(approvals.approved(k.wallet, k.networkId, k.changeId), word & type(uint64).max);
                // A call made with code stores non-zero facts above the block number.
                assertTrue(word == 0 || word >> 64 != 0);
            } else {
                // A call made without code stores the block number alone.
                assertEq(word >> 64, 0);
            }
        }
    }

    /// @notice No call the contract accepts leaves it holding ether.
    function invariant_holdsNoEther() public view {
        assertEq(address(approvals).balance, 0);
    }

    /// @notice One event for each record, each in the design's form; refused calls write nothing.
    function invariant_oneEventPerRecord() public view {
        assertEq(handler.approvedEvents(), handler.successes());
        assertEq(handler.successes(), handler.recordedCount());
        assertEq(handler.wrongLogs(), 0);
        assertEq(handler.refusedWrites(), 0);
    }

    /// @notice Nothing is stored outside the two mappings: slots 0 to 3 stay zero.
    function invariant_nothingOutsideTheMappings() public view {
        for (uint256 i = 0; i < 4; i++) {
            assertEq(vm.load(address(approvals), bytes32(i)), bytes32(0));
        }
    }
}
