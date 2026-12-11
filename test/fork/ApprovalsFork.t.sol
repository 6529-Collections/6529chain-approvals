// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {Approvals} from "../../src/Approvals.sol";
import {Base} from "../utils/Base.sol";
import {TestWallet} from "../utils/Wallets.sol";

/// @dev The parts of Safe v1.4.1 these tests call, as the contracts deployed on Sepolia expose them.
interface ISafeProxyFactory {
    function createProxyWithNonce(address singleton, bytes memory initializer, uint256 saltNonce)
        external
        returns (address proxy);
}

interface ISafe {
    function setup(
        address[] calldata owners,
        uint256 threshold,
        address to,
        bytes calldata data,
        address fallbackHandler,
        address paymentToken,
        uint256 payment,
        address payable paymentReceiver
    ) external;

    function getTransactionHash(
        address to,
        uint256 value,
        bytes calldata data,
        uint8 operation,
        uint256 safeTxGas,
        uint256 baseGas,
        uint256 gasPrice,
        address gasToken,
        address refundReceiver,
        uint256 nonce
    ) external view returns (bytes32);

    function execTransaction(
        address to,
        uint256 value,
        bytes calldata data,
        uint8 operation,
        uint256 safeTxGas,
        uint256 baseGas,
        uint256 gasPrice,
        address gasToken,
        address payable refundReceiver,
        bytes memory signatures
    ) external payable returns (bool);

    function nonce() external view returns (uint256);
}

interface IMultiSendCallOnly {
    function multiSend(bytes memory transactions) external payable;
}

/// @notice The contract deployed on Sepolia, run on a fork of Sepolia: its code is the reviewed
/// build, and it behaves as the local tests say, called by a key wallet, by a test wallet contract
/// and by a Safe made from Safe v1.4.1's own contracts on Sepolia. The tests in test/ check the
/// build; these check the deployment.
/// @dev Run with FOUNDRY_PROFILE=fork and SEPOLIA_RPC_URL set (docs/testing.md#live-networks). The
/// default profile leaves test/fork/ out, so `forge test` needs no network. The fork runs two
/// blocks behind the endpoint's newest, since a public endpoint keeps recent state only, unless
/// SEPOLIA_FORK_BLOCK names one, which needs an archive endpoint. Forge runs the forked code under
/// the profile's Cancun rules, not the Glamsterdam rules Sepolia runs, so these tests check behavior,
/// not Sepolia's gas.
contract ApprovalsForkTest is Base {
    address internal constant DEPLOYED = 0x9636A7BD8Fa653d9CB1A718B7CccEeb97215603e;
    /// @dev extcodehash of DEPLOYED, from deployments/sepolia-v2.json and test/snapshots/.
    bytes32 internal constant CODE_HASH = 0xe0bc0d94e4ca9c5759bde20769e2f010fdf3577258b778dd1d5c69d89657dcff;
    /// @dev The code facts of a Safe v1.4.1 proxy as Safe's factory deploys it: 171 bytes that
    /// begin 0x608060.
    uint56 internal constant SAFE_PROXY_FACTS = (uint56(171) << 24) | 0x608060;

    /// @dev Safe v1.4.1's canonical deployments, which Sepolia holds at these addresses.
    address internal constant SAFE_SINGLETON = 0x41675C099F32341bf84BFc5382aF534df5C7461a;
    address internal constant SAFE_PROXY_FACTORY = 0x4e1DCf7AD4e460CfD30791CCC4F9c8a4f820ec67;
    address internal constant FALLBACK_HANDLER = 0xfd0732Dc9E303f09fCEf3a7388Ad10A83459Ec99;
    address internal constant MULTI_SEND_CALL_ONLY = 0x9641d764fc13c8B624c04430C7356C1C7C8102e2;

    uint8 internal constant OP_CALL = 0;
    uint8 internal constant OP_DELEGATECALL = 1;

    event Approved(address indexed wallet, bytes32 indexed networkId, bytes32 indexed changeId, uint56 callerCodeFacts);
    event ExecutionFailure(bytes32 txHash, uint256 payment);

    address internal owner;
    uint256 internal ownerKey;
    ISafe internal safe;

    function setUp() public override {
        uint256 forkBlock = vm.envOr("SEPOLIA_FORK_BLOCK", uint256(0));
        if (forkBlock == 0) {
            // Two blocks behind the newest, which every server behind a public endpoint has.
            vm.createSelectFork(vm.envString("SEPOLIA_RPC_URL"));
            vm.rollFork(block.number - 2);
        } else {
            vm.createSelectFork(vm.envString("SEPOLIA_RPC_URL"), forkBlock);
        }
        approvals = Approvals(DEPLOYED);
        wallet = new TestWallet();
        vm.label(DEPLOYED, "Approvals (Sepolia)");

        (owner, ownerKey) = makeAddrAndKey("fork safe owner");
        address[] memory owners = new address[](1);
        owners[0] = owner;
        bytes memory init = abi.encodeCall(
            ISafe.setup, (owners, 1, address(0), "", FALLBACK_HANDLER, address(0), 0, payable(address(0)))
        );
        // A salt of this block, so the proxy's address is free on every run.
        uint256 salt = uint256(keccak256(abi.encode("fork", block.number)));
        safe = ISafe(ISafeProxyFactory(SAFE_PROXY_FACTORY).createProxyWithNonce(SAFE_SINGLETON, init, salt));
        vm.label(address(safe), "safe (Sepolia v1.4.1)");
    }

    // ---- The deployment is the build ----

    function test_fork_deployedCodeIsTheReviewedBuild() public view {
        assertEq(DEPLOYED.codehash, CODE_HASH);
        assertEq(DEPLOYED.code.length, 1051);
    }

    function test_fork_safeContractsAreThere() public view {
        assertGt(SAFE_SINGLETON.code.length, 0);
        assertGt(SAFE_PROXY_FACTORY.code.length, 0);
        assertGt(FALLBACK_HANDLER.code.length, 0);
        assertGt(MULTI_SEND_CALL_ONLY.code.length, 0);
        assertGt(address(safe).code.length, 0);
    }

    /// @dev The Safe is a proxy as Safe's own factory deploys it on Sepolia, so its code facts
    /// are the ones a deployed Safe v1.4.1 shows.
    function test_fork_theSafesCodeFacts() public view {
        assertEq(factsOf(address(safe)), SAFE_PROXY_FACTS);
    }

    // ---- A key wallet, then a test wallet contract with each kind ----

    function test_fork_aKeyWalletsCallIsRecordedWithoutCode() public {
        address key = makeAddr("fork key wallet");
        assertEq(key.code.length, 0);
        bytes32 changeId = changeIdOf(VALIDATOR_KEYS, keccak256("fork key wallet digest"));
        vm.expectEmit(true, true, true, true, DEPLOYED);
        emit Approved(key, NETWORK_ID_K1, changeId, 0);
        vm.prank(key, key);
        approvals.approveValidatorKeys(NETWORK_ID_K1, keccak256("fork key wallet digest"));
        assertEq(wordAt(key, NETWORK_ID_K1, changeId, WITHOUT_CODE), block.number);
        assertEq(wordAt(key, NETWORK_ID_K1, changeId, WITH_CODE), 0);
        // `approved` shows calls made with code only.
        assertEq(approvals.approved(key, NETWORK_ID_K1, changeId), 0);
    }

    /// @dev An account with an EIP-7702 delegation's code is recorded with that code's facts, and
    /// apart from the call the same address made as a key wallet.
    function test_fork_aDelegatedAccountIsRecordedWithItsCodeFacts() public {
        address account = makeAddr("fork delegated account");
        bytes32 digest = keccak256("fork delegated digest");
        bytes32 changeId = changeIdOf(PROPOSAL, digest);
        vm.prank(account, account);
        approvals.approveProposal(NETWORK_ID_K1, digest);
        uint256 first = block.number;

        makeDelegated(account, address(wallet));
        vm.roll(block.number + 1);
        vm.expectEmit(true, true, true, true, DEPLOYED);
        emit Approved(account, NETWORK_ID_K1, changeId, DELEGATED_FACTS);
        vm.prank(account, account);
        approvals.approveProposal(NETWORK_ID_K1, digest);

        assertEq(wordAt(account, NETWORK_ID_K1, changeId, WITHOUT_CODE), first);
        assertEq(wordAt(account, NETWORK_ID_K1, changeId, WITH_CODE), wordOf(first + 1, DELEGATED_FACTS));
        assertEq(approvals.approved(account, NETWORK_ID_K1, changeId), first + 1);
    }

    function test_fork_eachKindIsRecordedWithItsBlockAndEvent() public {
        for (uint8 kind = TRANSACTION; kind <= PROPOSAL; kind++) {
            bytes32 a = keccak256(abi.encode("fork a", kind));
            bytes32 b = keccak256(abi.encode("fork b", kind));
            bytes32 changeId = changeIdOf(kind, idFor(kind, a, b));
            vm.expectEmit(true, true, true, true, DEPLOYED);
            emit Approved(address(wallet), NETWORK_ID_K1, changeId, factsOf(address(wallet)));
            wallet.exec(DEPLOYED, callFor(kind, NETWORK_ID_K1, a, b));
            assertEq(approvals.approved(address(wallet), NETWORK_ID_K1, changeId), block.number);
            assertEq(
                wordAt(address(wallet), NETWORK_ID_K1, changeId, WITH_CODE), wordFor(address(wallet), block.number)
            );
            assertEq(wordAt(address(wallet), NETWORK_ID_K1, changeId, WITHOUT_CODE), 0);
        }
    }

    function test_fork_aRepeatReverts() public {
        bytes memory data = keysCall(NETWORK_ID_K1, keccak256("fork repeat"));
        wallet.exec(DEPLOYED, data);
        vm.expectRevert(Approvals.AlreadyApproved.selector);
        wallet.exec(DEPLOYED, data);
    }

    function test_fork_zeroArgumentsRevert() public {
        vm.expectRevert(Approvals.ZeroArgument.selector);
        wallet.exec(DEPLOYED, txCall(NETWORK_ID_K1, bytes32(0), keccak256("s")));
        vm.expectRevert(Approvals.ZeroArgument.selector);
        wallet.exec(DEPLOYED, proposalCall(bytes32(0), keccak256("p")));
    }

    function test_fork_etherIsRefused() public {
        vm.deal(address(this), 1 ether);
        // Ether can be forced into any contract, so the live balance need not be zero: compare.
        uint256 before = DEPLOYED.balance;
        (bool ok,) = DEPLOYED.call{value: 1}(keysCall(NETWORK_ID_K1, keccak256("fork value")));
        assertFalse(ok);
        assertEq(DEPLOYED.balance, before);
        assertEq(address(this).balance, 1 ether);
    }

    // ---- A Safe made from Safe v1.4.1's contracts on Sepolia ----

    function test_fork_aSafeApprovesThroughExecTransaction() public {
        bytes32 txId = keccak256("fork safe tx");
        bytes32 signersHash = keccak256("fork safe signers");
        bytes32 changeId = changeIdOf(TRANSACTION, txApprovalId(txId, signersHash));
        vm.expectEmit(true, true, true, true, DEPLOYED);
        emit Approved(address(safe), NETWORK_ID_K1, changeId, SAFE_PROXY_FACTS);
        assertTrue(_exec(DEPLOYED, txCall(NETWORK_ID_K1, txId, signersHash), OP_CALL));
        assertEq(approvals.approved(address(safe), NETWORK_ID_K1, changeId), block.number);
        assertEq(wordAt(address(safe), NETWORK_ID_K1, changeId, WITH_CODE), wordOf(block.number, SAFE_PROXY_FACTS));
        // Nothing is on record for the owner whose key signed the Safe's transaction.
        assertEq(wordAt(owner, NETWORK_ID_K1, changeId, WITH_CODE), 0);
        assertEq(wordAt(owner, NETWORK_ID_K1, changeId, WITHOUT_CODE), 0);
    }

    function test_fork_aSafeBatchThroughMultiSendCallOnlyIsRecordedForTheSafe() public {
        bytes memory inner = keysCall(NETWORK_ID_K1, keccak256("fork batch"));
        bytes memory batch = abi.encodePacked(OP_CALL, DEPLOYED, uint256(0), inner.length, inner);
        bytes32 changeId = changeIdOf(VALIDATOR_KEYS, keccak256("fork batch"));
        assertTrue(_exec(MULTI_SEND_CALL_ONLY, abi.encodeCall(IMultiSendCallOnly.multiSend, (batch)), OP_DELEGATECALL));
        assertEq(approvals.approved(address(safe), NETWORK_ID_K1, changeId), block.number);
    }

    function test_fork_aSafeDelegatecallIntoTheContractFailsAndWritesNothing() public {
        bytes32 digest = keccak256("fork delegatecall");
        bytes32 changeId = changeIdOf(PROPOSAL, digest);
        // With safeTxGas 0, Safe reverts the whole transaction when the inner call fails.
        vm.expectRevert(bytes("GS013"));
        this.execExternal(DEPLOYED, proposalCall(NETWORK_ID_K1, digest), OP_DELEGATECALL);
        assertEq(approvals.approved(address(safe), NETWORK_ID_K1, changeId), 0);
        assertEq(safe.nonce(), 0);
    }

    function execExternal(address to, bytes memory data, uint8 operation) external returns (bool) {
        return _exec(to, data, operation);
    }

    /// @dev The Safe's one owner signs a transaction at the Safe's nonce, with safeTxGas 0 and no
    /// refund, and it runs.
    function _exec(address to, bytes memory data, uint8 operation) internal returns (bool) {
        bytes32 h = safe.getTransactionHash(to, 0, data, operation, 0, 0, 0, address(0), address(0), safe.nonce());
        (uint8 v, bytes32 r, bytes32 s) = vm.sign(ownerKey, h);
        return safe.execTransaction(
            to, 0, data, operation, 0, 0, 0, address(0), payable(address(0)), abi.encodePacked(r, s, v)
        );
    }
}
