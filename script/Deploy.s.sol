// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {Script, console} from "forge-std/Script.sol";
import {Approvals} from "../src/Approvals.sol";

/// @title Deploy
/// @notice Deploys `Approvals` through the canonical CREATE2 deployer. The address depends only on
/// the salt and the init code, so it is known before anything is sent, and the same salt and build
/// give the same address on every chain. The contract has no constructor arguments and no owner:
/// whoever sends the transaction gains no power over it.
/// @dev Before anything is broadcast it checks the chain, the deployer's code, this build's init
/// code and the predicted address against the values you approved, and that the build is the one
/// test/snapshots/Approvals.code.json records. After deploying, and when the contract is already
/// there, it checks the deployed code against that snapshot and against the predicted code hash.
/// When it deploys, that check runs in forge's own execution of the script, before any transaction
/// is mined. The check on the chain is `check(bytes32)`, run afterwards.
/// It never reads, holds or prints a key: `vm.startBroadcast()` signs with whatever signer you
/// pass to forge.
/// Environment, every value required:
///   APPROVALS_SALT                     the 32-byte salt, keccak256 of the salt's name
///   APPROVALS_CHAIN_ID                 the chain ID to deploy on
///   APPROVALS_EXPECTED_ADDRESS         the approved contract address, from `predict(bytes32)`
///   APPROVALS_EXPECTED_INIT_CODE_HASH  `initCodeHash` in the release's test/snapshots/Approvals.code.json
/// docs/deploying.md has the full procedure. Send with
/// `--slow --skip-simulation --gas-estimate-multiplier 110`: Foundry 1.7.1 simulates the Osaka
/// rules, and on a chain with the Glamsterdam rules, such as Sepolia, the gas limit it sets from
/// that simulation runs out.
contract Deploy is Script {
    /// @notice The deterministic deployment proxy present on Ethereum and most EVM chains.
    address public constant CREATE2_DEPLOYER = 0x4e59b44847b379578588920cA78FbF26c0B4956C;

    /// @notice keccak256 of the deterministic deployment proxy's runtime code. test/Deploy.t.sol
    /// holds the code itself and checks this hash against it.
    bytes32 public constant CREATE2_DEPLOYER_CODEHASH =
        0x2fa86add0aed31f33a762c9d88e807c475bd51d0f52bd0955754b2608f7e4989;

    /// @notice The reviewed build's code hashes, written by tools/snapshots.py.
    string public constant CODE_SNAPSHOT = "test/snapshots/Approvals.code.json";

    /// @notice What a deployment must match. A zero field means "not given", and the script stops.
    struct Params {
        bytes32 salt;
        uint256 chainId;
        address expectedAddress;
        bytes32 expectedInitCodeHash;
    }

    error MissingApproval(string name);
    error WrongChain(uint256 expected, uint256 actual);
    error DeployerHasNoCode(address deployer);
    error DeployerCodeMismatch(bytes32 actual);
    error InitCodeMismatch(bytes32 expected, bytes32 actual);
    error BuildNotTheReviewedOne(bytes32 snapshot, bytes32 build);
    error RuntimeNotInInitCode(bytes32 snapshot, bytes32 actual);
    error SnapshotHasOtherLayout(string field);
    error PredictionMismatch(address expected, address predicted);
    error DeploymentFailed(address predicted, address deployed);
    error RuntimeNotTheReviewedOne(address deployment, bytes32 codehash);
    error CodeHashMismatch(address deployment, bytes32 predicted, bytes32 actual);
    error NotDeployed(address deployment);

    /// @notice Reads the approved values from the environment and deploys.
    /// @return approvals The contract at the predicted address.
    function run() external returns (Approvals approvals) {
        return deploy(
            Params({
                salt: vm.envOr("APPROVALS_SALT", bytes32(0)),
                chainId: vm.envOr("APPROVALS_CHAIN_ID", uint256(0)),
                expectedAddress: vm.envOr("APPROVALS_EXPECTED_ADDRESS", address(0)),
                expectedInitCodeHash: vm.envOr("APPROVALS_EXPECTED_INIT_CODE_HASH", bytes32(0))
            })
        );
    }

    /// @notice Checks `p`, then deploys, or checks and returns the contract already at the
    /// predicted address.
    /// @param p The salt and the approved values.
    /// @return approvals The contract at the predicted address.
    function deploy(Params memory p) public returns (Approvals approvals) {
        (address predicted, bytes32 codeHash) = _checkBeforeBroadcast(p);
        if (predicted.code.length != 0) {
            _checkDeployed(predicted, codeHash);
            console.log("already deployed; nothing to do");
            return Approvals(predicted);
        }

        vm.startBroadcast();
        (bool ok, bytes memory ret) = CREATE2_DEPLOYER.call(deployData(p.salt));
        vm.stopBroadcast();

        // casting to 'bytes20' is safe because the deployer returns exactly the 20-byte address
        // forge-lint: disable-next-line(unsafe-typecast)
        address deployed = ok && ret.length == 20 ? address(bytes20(ret)) : address(0);
        if (deployed != predicted) revert DeploymentFailed(predicted, deployed);
        _checkDeployed(deployed, codeHash);
        console.log("deployed:", deployed);
        return Approvals(deployed);
    }

    /// @notice Checks the contract at the address `salt` predicts on the chain you point forge
    /// at, without sending anything. Run it after a deployment, through an endpoint you did not
    /// deploy with.
    /// @param salt The salt the contract was deployed with.
    /// @return deployment The address checked.
    /// @return codeHash Its code hash, the value the 6529 chain pins with the address.
    function check(bytes32 salt) external view returns (address deployment, bytes32 codeHash) {
        deployment = predict(salt);
        if (deployment.code.length == 0) revert NotDeployed(deployment);
        codeHash = keccak256(runtimeAt(deployment));
        _checkDeployed(deployment, codeHash);
        console.log("chain id:", block.chainid);
        console.log("checked:", deployment);
        console.log("code hash:");
        console.logBytes32(codeHash);
    }

    /// @notice This build's init code. The contract takes no constructor arguments, so this is
    /// the whole of what the CREATE2 deployer runs.
    /// @dev Virtual so a test can stand in another build.
    function initCode() public pure virtual returns (bytes memory) {
        return type(Approvals).creationCode;
    }

    /// @notice keccak256 of `initCode()`: with the salt, it fixes the address.
    function initCodeHash() public pure returns (bytes32) {
        return keccak256(initCode());
    }

    /// @notice The calldata of the deployment transaction: the salt, then the init code. A Safe
    /// deploys by sending it to `CREATE2_DEPLOYER` as a plain call with value 0.
    /// @param salt The salt.
    function deployData(bytes32 salt) public pure returns (bytes memory) {
        return abi.encodePacked(salt, initCode());
    }

    /// @notice The address this build gets from `salt`, on any chain where the CREATE2 deployer
    /// has its canonical code.
    /// @param salt The salt.
    function predict(bytes32 salt) public pure returns (address) {
        return
            address(uint160(uint256(keccak256(abi.encodePacked(bytes1(0xff), CREATE2_DEPLOYER, salt, initCodeHash())))));
    }

    /// @notice The code hash this build has once deployed with `salt`: the reviewed runtime with
    /// the predicted address written at the immutable's place.
    /// @param salt The salt.
    function predictCodeHash(bytes32 salt) external view returns (bytes32) {
        return keccak256(runtimeAt(predict(salt)));
    }

    /// @notice The runtime code this build has once deployed at `deployment`.
    /// @dev The contract's one immutable, its own address, is written into the runtime by the
    /// constructor, so `type(Approvals).runtimeCode` is not available. Solidity places the
    /// runtime, with zeros at the immutable's place, at the end of the init code. The function
    /// takes those bytes, checks their hash against the snapshot, and writes `deployment` in.
    /// @param deployment The address the code is deployed at.
    function runtimeAt(address deployment) public view returns (bytes memory code) {
        string memory json = vm.readFile(CODE_SNAPSHOT);
        (uint256 start, uint256 length) = _layout(json);
        bytes memory init = initCode();
        if (init.length < length) revert RuntimeNotInInitCode(_zeroedHash(json), bytes32(0));
        code = new bytes(length);
        uint256 offset = init.length - length;
        for (uint256 i = 0; i < length; i++) {
            code[i] = init[offset + i];
        }
        if (keccak256(code) != _zeroedHash(json)) revert RuntimeNotInInitCode(_zeroedHash(json), keccak256(code));
        bytes32 word = bytes32(uint256(uint160(deployment)));
        assembly ("memory-safe") {
            mstore(add(add(code, 32), start), word)
        }
    }

    /// @dev Every check that can stop a wrong deployment before it costs anything.
    function _checkBeforeBroadcast(Params memory p) internal view returns (address predicted, bytes32 codeHash) {
        if (p.salt == bytes32(0)) revert MissingApproval("APPROVALS_SALT");
        if (p.chainId == 0) revert MissingApproval("APPROVALS_CHAIN_ID");
        if (p.expectedAddress == address(0)) revert MissingApproval("APPROVALS_EXPECTED_ADDRESS");
        if (p.expectedInitCodeHash == bytes32(0)) revert MissingApproval("APPROVALS_EXPECTED_INIT_CODE_HASH");
        if (p.chainId != block.chainid) revert WrongChain(p.chainId, block.chainid);
        if (CREATE2_DEPLOYER.code.length == 0) revert DeployerHasNoCode(CREATE2_DEPLOYER);
        if (CREATE2_DEPLOYER.codehash != CREATE2_DEPLOYER_CODEHASH) {
            revert DeployerCodeMismatch(CREATE2_DEPLOYER.codehash);
        }
        bytes32 build = initCodeHash();
        if (p.expectedInitCodeHash != build) revert InitCodeMismatch(p.expectedInitCodeHash, build);
        bytes32 reviewed = vm.parseJsonBytes32(vm.readFile(CODE_SNAPSHOT), ".initCodeHash");
        if (build != reviewed) revert BuildNotTheReviewedOne(reviewed, build);
        predicted = predict(p.salt);
        if (p.expectedAddress != predicted) revert PredictionMismatch(p.expectedAddress, predicted);
        codeHash = keccak256(runtimeAt(predicted));
        console.log("chain id:", block.chainid);
        console.log("init code hash:");
        console.logBytes32(build);
        console.log("predicted address:", predicted);
        console.log("predicted code hash:");
        console.logBytes32(codeHash);
    }

    /// @dev The code at `deployment` is the reviewed runtime of test/snapshots/Approvals.code.json, with
    /// `deployment` itself at the immutable's place and nowhere else changed, and its hash is `codeHash`.
    function _checkDeployed(address deployment, bytes32 codeHash) internal view {
        string memory json = vm.readFile(CODE_SNAPSHOT);
        (uint256 start, uint256 length) = _layout(json);
        bytes memory code = deployment.code;
        if (code.length != length) revert RuntimeNotTheReviewedOne(deployment, deployment.codehash);
        bytes32 self;
        assembly ("memory-safe") {
            self := mload(add(add(code, 32), start))
            mstore(add(add(code, 32), start), 0)
        }
        if (self != bytes32(uint256(uint160(deployment)))) {
            revert RuntimeNotTheReviewedOne(deployment, deployment.codehash);
        }
        if (keccak256(code) != _zeroedHash(json)) revert RuntimeNotTheReviewedOne(deployment, deployment.codehash);
        if (deployment.codehash != codeHash) revert CodeHashMismatch(deployment, codeHash, deployment.codehash);
    }

    /// @dev Where the snapshot puts the one immutable, and the runtime's length. A build with a
    /// second immutable, or one of another width, needs this script changed.
    function _layout(string memory json) internal view returns (uint256 start, uint256 length) {
        if (vm.keyExistsJson(json, ".immutableSelf[1]")) revert SnapshotHasOtherLayout("immutableSelf");
        if (vm.parseJsonUint(json, ".immutableSelf[0].length") != 32) {
            revert SnapshotHasOtherLayout("immutableSelf[0].length");
        }
        start = vm.parseJsonUint(json, ".immutableSelf[0].start");
        length = vm.parseJsonUint(json, ".runtimeLength");
        if (start + 32 > length) revert SnapshotHasOtherLayout("immutableSelf[0].start");
    }

    function _zeroedHash(string memory json) internal pure returns (bytes32) {
        return vm.parseJsonBytes32(json, ".runtimeHashWithSelfZeroed");
    }
}
