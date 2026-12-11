// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {Approvals} from "../../src/Approvals.sol";

/// @notice A contract wallet the harness acts through. It needs no cheatcodes, so the harness
/// runs unchanged under Medusa, Echidna and Forge.
contract Actor {
    function call(address target, bytes calldata data) external returns (bool ok) {
        (ok,) = target.call(data);
    }

    /// @notice A call that passes on the ether this call brought. If the target refuses it, the
    /// ether stays with this account.
    function callWithValue(address target, bytes calldata data) external payable returns (bool ok) {
        (ok,) = target.call{value: msg.value}(data);
    }

    /// @notice A call with the delegatecall operation, as a Safe transaction sent with the wrong
    /// operation makes.
    function delegate(address target, bytes calldata data) external returns (bool ok) {
        (ok,) = target.delegatecall(data);
    }

    /// @notice One word of this account's own storage, so the harness can check that a
    /// delegatecall wrote nothing here.
    function load(bytes32 slot) external view returns (bytes32 word) {
        assembly ("memory-safe") {
            word := sload(slot)
        }
    }
}

/// @notice Calls the approvals contract from its constructor, while it has no code yet, and then
/// makes the same call again. It keeps both outcomes and never reverts. Once deployed it can make
/// the call a third time, now with code.
contract ConstructorActor {
    bool public first;
    bool public repeat;

    constructor(address target, bytes memory data) {
        (first,) = target.call(data);
        (repeat,) = target.call(data);
    }

    function call(address target, bytes calldata data) external returns (bool ok) {
        (ok,) = target.call(data);
    }
}

/// @notice Stateful fuzzing harness for Medusa (docs/testing.md#second-fuzzer). Every action is
/// a public function the fuzzer calls with random arguments; every `property_` function must
/// return true after every call.
///
/// The harness keeps its own model of the contract, written from the design: which calls
/// succeed, and which block number `approved` gives for each key. It predicts the outcome of each
/// call before making it, so a call the model expects to fail that succeeds, or the reverse,
/// breaks `property_ModelPredictsEveryOutcome`. It shares no code with the contract, with
/// test/utils/ or with the Forge handler in test/ApprovalsInvariant.t.sol.
contract ApprovalsMedusa {
    uint8 internal constant TRANSACTION = 1;
    uint256 internal constant ACTORS = 3;
    /// @dev Ids run from 1 to IDS, so repeats are common.
    uint256 internal constant IDS = 6;

    Approvals public immutable approvals;
    Actor[ACTORS] public actors;
    bytes32[3] internal networks;

    struct Key {
        address wallet;
        bytes32 networkId;
        bytes32 changeId;
    }

    // The model. modelWord is the block number of the call a wallet made while it had code, which
    // is what `approved` gives. modelRecords counts every call recorded, with code or without.
    mapping(bytes32 key => uint256 blockNumber) public modelWord;
    Key[] internal touched; // every key an action named, made or refused
    uint256 public modelRecords;

    bool public outcomeMismatch;
    string public lastMismatch;
    bool public delegatecallLeftATrace;

    constructor() {
        approvals = new Approvals();
        for (uint256 i = 0; i < ACTORS; i++) {
            actors[i] = new Actor();
        }
        networks = [keccak256("network one"), keccak256("network two"), keccak256("network three")];
    }

    // ---------------------------------------------------------------------------------------
    // Actions
    // ---------------------------------------------------------------------------------------

    /// A wallet approves. The model expects success exactly when the word is still zero.
    function approve(uint8 actor, uint8 kind, uint8 network, uint8 a, uint8 b) public {
        Actor who = actors[actor % ACTORS];
        (uint8 k, bytes32 networkId, bytes32 x, bytes32 y) = _args(kind, network, a, b);
        bytes32 changeId = _changeId(k, x, y);
        bytes32 h = _remember(address(who), networkId, changeId);
        bool expected = modelWord[h] == 0;
        if (_expect(who.call(address(approvals), _calldata(k, networkId, x, y)), expected, "approve")) {
            modelWord[h] = block.number;
            modelRecords++;
        }
    }

    /// A wallet approves with one argument zero. It must be refused.
    function approveWithZero(uint8 actor, uint8 kind, uint8 network, uint8 a, uint8 b, uint8 zeroAt) public {
        Actor who = actors[actor % ACTORS];
        (uint8 k, bytes32 networkId, bytes32 x, bytes32 y) = _args(kind, network, a, b);
        uint256 at = zeroAt % (k == TRANSACTION ? 3 : 2);
        if (at == 0) networkId = 0;
        else if (at == 1) x = 0;
        else y = 0;
        _remember(address(who), networkId, _changeId(k, x, y));
        _expect(who.call(address(approvals), _calldata(k, networkId, x, y)), false, "approve with a zero");
    }

    /// A wallet sends the approval with the delegatecall operation. It must be refused, and leave
    /// nothing in the wallet's storage at either slot the contract's own write could use.
    function approveByDelegatecall(uint8 actor, uint8 kind, uint8 network, uint8 a, uint8 b) public {
        Actor who = actors[actor % ACTORS];
        (uint8 k, bytes32 networkId, bytes32 x, bytes32 y) = _args(kind, network, a, b);
        bytes32 changeId = _changeId(k, x, y);
        _remember(address(who), networkId, changeId);
        _remember(address(this), networkId, changeId);
        _expect(who.delegate(address(approvals), _calldata(k, networkId, x, y)), false, "delegatecall");
        if (
            who.load(_slot(address(this), networkId, changeId, 0)) != 0
                || who.load(_slot(address(this), networkId, changeId, 1)) != 0
        ) delegatecallLeftATrace = true;
    }

    /// A contract approves from its constructor, while it has no code, then repeats the approval.
    /// The first call is recorded as one made without code, which `approved` does not show, and
    /// the repeat is refused. With `thenDeployed` the contract makes the call again once it has
    /// code: that call is recorded as one made with code, and its repeat is refused.
    function approveFromConstructor(uint8 kind, uint8 network, uint8 a, uint8 b, bool thenDeployed) public {
        (bytes memory data, bytes32 networkId, bytes32 changeId) = _approval(kind, network, a, b);
        ConstructorActor c = new ConstructorActor(address(approvals), data);
        bytes32 h = _remember(address(c), networkId, changeId);
        // The new contract's address has made no call before.
        if (_expect(c.first(), true, "approve from a constructor")) modelRecords++;
        _expect(c.repeat(), false, "repeat from a constructor");
        if (!thenDeployed) return;
        if (_expect(c.call(address(approvals), data), true, "approve once deployed")) {
            modelWord[h] = block.number;
            modelRecords++;
        }
        _expect(c.call(address(approvals), data), false, "repeat once deployed");
    }

    /// A wallet sends ether, with an approve call or with no calldata. Every such call must be
    /// refused, so `property_HoldsNoEther` can fail. The action is payable: it sends what the call
    /// brought, and up to `amount` wei more of the harness's own balance.
    function sendEther(uint8 actor, bool withCall, uint8 kind, uint8 network, uint8 a, uint64 amount) public payable {
        uint256 value =
            msg.value + (amount < address(this).balance - msg.value ? amount : address(this).balance - msg.value);
        if (value == 0) return;
        Actor who = actors[actor % ACTORS];
        (uint8 k, bytes32 networkId, bytes32 x, bytes32 y) = _args(kind, network, a, a);
        bytes memory data;
        if (withCall) {
            data = _calldata(k, networkId, x, y);
            _remember(address(who), networkId, _changeId(k, x, y));
        }
        _expect(who.callWithValue{value: value}(address(approvals), data), false, "ether sent");
    }

    /// A call to a function the contract does not have. It must be refused.
    function callUnknownFunction(uint8 actor, bytes4 selector, uint8 a) public {
        if (_isApprovalsFunction(selector)) return;
        Actor who = actors[actor % ACTORS];
        bytes memory data = abi.encodePacked(selector, bytes32(uint256(a)), bytes32(uint256(a)), bytes32(uint256(a)));
        _expect(who.call(address(approvals), data), false, "unknown function");
    }

    // ---------------------------------------------------------------------------------------
    // Properties
    // ---------------------------------------------------------------------------------------

    function property_ModelPredictsEveryOutcome() public view returns (bool) {
        return !outcomeMismatch;
    }

    /// For every key any action named, `approved` gives the block number of the call the model
    /// recorded as made with code, or zero if it recorded none: a word is set only for the wallet
    /// that made the call, a set word never changes, and a call made without code does not show.
    function property_WordsMatchTheModel() public view returns (bool) {
        for (uint256 i = 0; i < touched.length; i++) {
            Key memory k = touched[i];
            uint256 word = approvals.approved(k.wallet, k.networkId, k.changeId);
            if (word != modelWord[_hash(k.wallet, k.networkId, k.changeId)]) return false;
        }
        return true;
    }

    function property_HoldsNoEther() public view returns (bool) {
        return address(approvals).balance == 0;
    }

    function property_DelegatecallLeavesNoTrace() public view returns (bool) {
        return !delegatecallLeftATrace;
    }

    // ---------------------------------------------------------------------------------------
    // Helpers
    // ---------------------------------------------------------------------------------------

    function touchedCount() external view returns (uint256) {
        return touched.length;
    }

    /// Records a mismatch when a call's success differs from the model's prediction, and returns
    /// whether the call succeeded.
    function _expect(bool ok, bool expected, string memory what) internal returns (bool) {
        if (ok != expected && !outcomeMismatch) {
            outcomeMismatch = true;
            lastMismatch = string(abi.encodePacked(what, ok ? " succeeded" : " reverted"));
        }
        return ok;
    }

    function _remember(address wallet, bytes32 networkId, bytes32 changeId) internal returns (bytes32) {
        touched.push(Key(wallet, networkId, changeId));
        return _hash(wallet, networkId, changeId);
    }

    function _args(uint8 kind, uint8 network, uint8 a, uint8 b)
        internal
        view
        returns (uint8 k, bytes32 networkId, bytes32 x, bytes32 y)
    {
        k = uint8(1 + kind % 3);
        networkId = networks[network % 3];
        x = bytes32(1 + uint256(a) % IDS);
        y = bytes32(1 + uint256(b) % 2);
    }

    /// The calldata and the key of the approval the arguments pick.
    function _approval(uint8 kind, uint8 network, uint8 a, uint8 b)
        internal
        view
        returns (bytes memory data, bytes32 networkId, bytes32 changeId)
    {
        (uint8 k, bytes32 n, bytes32 x, bytes32 y) = _args(kind, network, a, b);
        return (_calldata(k, n, x, y), n, _changeId(k, x, y));
    }

    /// The design's id: kind 1 hashes txId and signersHash together; kinds 2 and 3 use the digest.
    /// changeId = keccak256(uint8 kind || bytes32 id).
    function _changeId(uint8 kind, bytes32 x, bytes32 y) internal pure returns (bytes32) {
        bytes32 id = kind == TRANSACTION ? keccak256(abi.encodePacked(x, y)) : x;
        return keccak256(abi.encodePacked(kind, id));
    }

    function _calldata(uint8 kind, bytes32 networkId, bytes32 x, bytes32 y) internal pure returns (bytes memory) {
        if (kind == TRANSACTION) {
            return abi.encodeWithSignature("approveTransaction(bytes32,bytes32,bytes32)", networkId, x, y);
        }
        if (kind == 2) return abi.encodeWithSignature("approveValidatorKeys(bytes32,bytes32)", networkId, x);
        return abi.encodeWithSignature("approveProposal(bytes32,bytes32)", networkId, x);
    }

    /// The design's slot of a word under the mapping at `root`:
    /// keccak256(changeId || keccak256(networkId || keccak256(wallet || root))).
    function _slot(address wallet, bytes32 networkId, bytes32 changeId, uint256 root) internal pure returns (bytes32) {
        bytes32 outer = keccak256(abi.encode(wallet, root));
        return keccak256(abi.encode(changeId, keccak256(abi.encode(networkId, outer))));
    }

    function _hash(address wallet, bytes32 networkId, bytes32 changeId) internal pure returns (bytes32) {
        return keccak256(abi.encode(wallet, networkId, changeId));
    }

    function _isApprovalsFunction(bytes4 selector) internal pure returns (bool) {
        return selector == bytes4(keccak256("approveTransaction(bytes32,bytes32,bytes32)"))
            || selector == bytes4(keccak256("approveValidatorKeys(bytes32,bytes32)"))
            || selector == bytes4(keccak256("approveProposal(bytes32,bytes32)"))
            || selector == bytes4(keccak256("approved(address,bytes32,bytes32)"));
    }
}
