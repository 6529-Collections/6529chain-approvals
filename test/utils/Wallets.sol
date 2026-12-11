// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {Approvals} from "../../src/Approvals.sol";

/// @notice A stand-in for a contract wallet such as a Safe. Whoever the test lets call it makes it
/// run a call or a delegatecall, as a Safe transaction does with operation 0 (CALL) or 1
/// (DELEGATECALL) once its owners have signed. It is test code: it checks no signatures.
contract TestWallet {
    /// @notice Runs a plain call and passes back a revert as it came.
    function exec(address to, bytes calldata data) external payable returns (bytes memory) {
        (bool ok, bytes memory ret) = to.call{value: msg.value}(data);
        if (!ok) _bubble(ret);
        return ret;
    }

    /// @notice Runs a delegatecall and passes back a revert as it came.
    function execDelegate(address to, bytes calldata data) external returns (bytes memory) {
        (bool ok, bytes memory ret) = to.delegatecall(data);
        if (!ok) _bubble(ret);
        return ret;
    }

    /// @notice Runs a plain call with a gas limit and reports failure instead of reverting, as a
    /// Safe does for a transaction with a non-zero safeTxGas.
    function execWithGas(address to, bytes calldata data, uint256 gasLimit) external returns (bool ok) {
        (ok,) = to.call{gas: gasLimit}(data);
    }

    function _bubble(bytes memory ret) private pure {
        assembly ("memory-safe") {
            revert(add(ret, 32), mload(ret))
        }
    }

    receive() external payable {}
}

/// @notice A stand-in for Safe's MultiSendCallOnly library. A wallet delegatecalls it, and it
/// makes each listed call from the wallet's own address.
contract TestMultiSend {
    function multiSend(address[] calldata targets, bytes[] calldata datas) external {
        require(targets.length == datas.length, "length");
        for (uint256 i = 0; i < targets.length; i++) {
            (bool ok, bytes memory ret) = targets[i].call(datas[i]);
            if (!ok) {
                assembly ("memory-safe") {
                    revert(add(ret, 32), mload(ret))
                }
            }
        }
    }
}

/// @notice A contract that calls the approvals contract from its constructor, while it has no
/// code yet, and can call it again once it is deployed.
contract ConstructorCaller {
    constructor(address approvals, bytes memory data) {
        _call(approvals, data);
    }

    /// @notice Runs a plain call from the deployed contract and passes back a revert as it came.
    function exec(address to, bytes calldata data) external {
        _call(to, data);
    }

    function _call(address to, bytes memory data) private {
        (bool ok, bytes memory ret) = to.call(data);
        if (!ok) {
            assembly ("memory-safe") {
                revert(add(ret, 32), mload(ret))
            }
        }
    }
}

/// @notice A contract that makes any call for anyone, like a public multicall or router. The
/// approvals contract cannot tell it from a wallet, so anyone can approve in its name. This is a
/// stated limit of the design (STUDY.md, "What could go wrong").
contract OpenForwarder {
    function forward(address to, bytes calldata data) external {
        (bool ok, bytes memory ret) = to.call(data);
        if (!ok) {
            assembly ("memory-safe") {
                revert(add(ret, 32), mload(ret))
            }
        }
    }
}

/// @notice A contract that sends its whole balance to a target by SELFDESTRUCT, which no contract
/// can refuse.
contract ForcedSender {
    constructor(address payable target) payable {
        selfdestruct(target);
    }
}

/// @notice Code for a Safe's setup to delegatecall. It makes one call, and because the Safe runs
/// it by delegatecall, the call comes from the Safe itself.
contract SetupCaller {
    function run(address to, bytes calldata data) external {
        (bool ok, bytes memory ret) = to.call(data);
        if (!ok) {
            assembly ("memory-safe") {
                revert(add(ret, 32), mload(ret))
            }
        }
    }
}

/// @notice A contract that makes a call and can then destroy itself. Under EIP-6780 its code is
/// removed only when it is destroyed in the transaction that created it.
contract Mortal {
    function run(address to, bytes calldata data) external {
        (bool ok, bytes memory ret) = to.call(data);
        if (!ok) {
            assembly ("memory-safe") {
                revert(add(ret, 32), mload(ret))
            }
        }
    }

    function die() external {
        selfdestruct(payable(msg.sender));
    }
}

/// @notice Deploys whatever code it is given at one fixed address. The init code is the same every
/// time, so CREATE2 gives the same address, and the init code fetches the code to deploy from
/// here.
contract Redeployer {
    bytes public code;

    function deploy(bytes calldata runtime) external returns (address made) {
        code = runtime;
        bytes memory init = type(Chameleon).creationCode;
        assembly ("memory-safe") {
            made := create2(0, add(init, 32), mload(init), 0)
        }
        require(made != address(0), "create2 failed");
    }
}

/// @notice The init code `Redeployer` runs: it deploys the code its creator holds.
contract Chameleon {
    constructor() {
        bytes memory runtime = Redeployer(msg.sender).code();
        assembly ("memory-safe") {
            return(add(runtime, 32), mload(runtime))
        }
    }
}

/// @notice A flooder: one contract that approves many distinct ids in one transaction.
contract Flooder {
    function flood(Approvals approvals, bytes32 networkId, uint256 first, uint256 count) external {
        for (uint256 i = first; i < first + count; i++) {
            approvals.approveProposal(networkId, bytes32(i));
        }
    }

    function warm(Approvals approvals) external view {
        approvals.approved(address(this), bytes32(0), bytes32(0));
    }
}

/// @notice Measures the gas of one call to the approvals contract, from a contract caller, as a
/// wallet's call would cost: the CALL with its account access, and the callee's frame.
contract GasProbe {
    function measure(address approvals, bytes calldata data) external returns (uint256 used) {
        uint256 before = gasleft();
        (bool ok,) = approvals.call(data);
        used = before - gasleft();
        require(ok, "call failed");
    }
}
