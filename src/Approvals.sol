// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

/// @title 6529 Approvals
/// @notice A contract wallet, such as a Safe, has no private key and so cannot sign a 6529 chain
/// transaction. Instead it calls this contract, through its own signing process, to record that
/// it approves one action on the 6529 chain. Validators read the `Approved` event, or prove the
/// stored word, and the 6529 chain's rules decide whether it counts as that wallet's signature.
/// @dev It records a call from any caller, with the length of the caller's code and its first
/// three bytes as they are during the call, and the chain decides which calls count. A wallet
/// records each id at most once while it has code and at most once while it has none. The
/// contract has no owner, no admin, no upgrade path and no payable function, cannot send ether
/// and makes no calls. Its storage layout is fixed: two mappings, at slots 0 and 1, and nothing
/// else.
contract Approvals {
    /// @notice The three kinds of approval. The kind is hashed into `changeId`, so an id approved
    /// as one kind never counts as another.
    uint8 private constant TRANSACTION = 1;
    uint8 private constant VALIDATOR_KEYS = 2;
    uint8 private constant PROPOSAL = 3;

    /// @dev withCode[wallet][networkId][changeId] records the call `wallet` made while it had
    /// code: the Ethereum block number in bits 0 to 63, and above it, in bits 64 to 119, the
    /// `callerCodeFacts` of that call, which are never zero here. A zero word means it made no
    /// such call. A word, once set, never changes. Slot 0.
    mapping(address wallet => mapping(bytes32 networkId => mapping(bytes32 changeId => uint256 word))) private
        withCode;

    /// @dev withoutCode[wallet][networkId][changeId] is the Ethereum block number of the call
    /// `wallet` made while it had no code, or zero if it made none. A key wallet has no code, and
    /// neither has a contract during its constructor. A word, once set, never changes. Slot 1.
    mapping(address wallet => mapping(bytes32 networkId => mapping(bytes32 changeId => uint256 word))) private
        withoutCode;

    /// @dev This contract's own address, fixed at deployment. It is code, not storage, so the
    /// layout above stays two mappings.
    address private immutable SELF;

    /// @notice `wallet` approved the action that `changeId` names, for the 6529 network
    /// `networkId`. changeId = keccak256(uint8 kind || bytes32 id).
    /// @param callerCodeFacts The length of `wallet`'s code during the call, in bits 24 to 55,
    /// and the code's first three bytes, in bits 0 to 23, with zeros where the code is shorter.
    /// Zero means the wallet had no code.
    event Approved(address indexed wallet, bytes32 indexed networkId, bytes32 indexed changeId, uint56 callerCodeFacts);

    /// @notice The contract was reached by DELEGATECALL, for example by a Safe transaction sent
    /// with the delegatecall operation. Send it as a plain call.
    error DelegateCallRefused();
    /// @notice An argument is zero.
    error ZeroArgument();
    /// @notice This wallet already approved this id, as this kind, for this network, in the state
    /// it is in now: with code, or without.
    error AlreadyApproved();

    constructor() {
        SELF = address(this);
    }

    /// @notice Approve one 6529 chain transaction, signed by exactly the signer list given.
    /// Kind 1, TRANSACTION. The id is keccak256(txId || signersHash).
    /// @param networkId The 6529 network's NETWORK_ID.
    /// @param txId The transaction's id, the EIP-712 digest of its header and body.
    /// @param signersHash keccak256 of the transaction's signature list, entry by entry in
    /// order, each entry uint8 role || uint8 keyType || bytes32 address word.
    function approveTransaction(bytes32 networkId, bytes32 txId, bytes32 signersHash) external {
        _refuseDelegateCall();
        if (networkId == 0 || txId == 0 || signersHash == 0) revert ZeroArgument();
        _record(networkId, TRANSACTION, keccak256(abi.encodePacked(txId, signersHash)));
    }

    /// @notice Approve one authorization of validator keys for this wallet's own address account.
    /// Kind 2, VALIDATOR_KEYS. The id is the authorization's digest.
    /// @param networkId The 6529 network's NETWORK_ID.
    /// @param authorizationDigest The digest of the authorization.
    function approveValidatorKeys(bytes32 networkId, bytes32 authorizationDigest) external {
        _refuseDelegateCall();
        if (networkId == 0 || authorizationDigest == 0) revert ZeroArgument();
        _record(networkId, VALIDATOR_KEYS, authorizationDigest);
    }

    /// @notice Approve one proposal. Kind 3, PROPOSAL. The id is the proposal approval's digest.
    /// @param networkId The 6529 network's NETWORK_ID.
    /// @param approvalDigest The digest of the proposal approval.
    function approveProposal(bytes32 networkId, bytes32 approvalDigest) external {
        _refuseDelegateCall();
        if (networkId == 0 || approvalDigest == 0) revert ZeroArgument();
        _record(networkId, PROPOSAL, approvalDigest);
    }

    /// @notice The Ethereum block number in which `wallet` approved `changeId` for `networkId`
    /// while it had code, or zero if it never did. A call that `wallet` made while it had no
    /// code is recorded apart and does not show here.
    /// @param wallet The approving wallet.
    /// @param networkId The 6529 network's NETWORK_ID.
    /// @param changeId keccak256(uint8 kind || bytes32 id).
    /// @return blockNumber The block number of the approval, or zero.
    function approved(address wallet, bytes32 networkId, bytes32 changeId) external view returns (uint64 blockNumber) {
        // The low 64 bits of the word are the block number; the bits above them are the facts.
        return uint64(withCode[wallet][networkId][changeId]);
    }

    /// @dev Refuses a delegatecall: a Safe transaction sent with the delegatecall operation would
    /// otherwise write into the Safe's own storage.
    function _refuseDelegateCall() private view {
        if (address(this) != SELF) revert DelegateCallRefused();
    }

    /// @dev The caller's code as it is during this call: its length in bits 24 to 55 and its
    /// first three bytes in bits 0 to 23, with zeros where the code is shorter. Zero means no
    /// code. An EIP-7702 account shows 23 bytes that begin 0xef0100.
    function _callerCodeFacts() private view returns (uint56 facts) {
        assembly ("memory-safe") {
            // EXTCODECOPY writes zeros past the end of the code, so bytes 0 to 2 of scratch
            // memory hold the first three bytes of the code, or zeros.
            extcodecopy(caller(), 0, 0, 3)
            facts := or(shl(24, and(extcodesize(caller()), 0xffffffff)), shr(232, mload(0)))
        }
    }

    /// @dev Stores the block number and the caller's code facts for (caller, networkId, changeId)
    /// in the mapping for the caller's state, and emits the event. A repeat in the same state
    /// reverts, so every event writes a fresh storage slot.
    function _record(bytes32 networkId, uint8 kind, bytes32 id) private {
        bytes32 changeId = keccak256(abi.encodePacked(kind, id));
        uint56 facts = _callerCodeFacts();
        mapping(bytes32 => uint256) storage words = (facts == 0 ? withoutCode : withCode)[msg.sender][networkId];
        if (words[changeId] != 0) revert AlreadyApproved();
        words[changeId] = uint256(uint64(block.number)) | (uint256(facts) << 64);
        emit Approved(msg.sender, networkId, changeId, facts);
    }
}
