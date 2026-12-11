# Tests against Safe's own code

These tests run the approvals contract under a real 2-of-3 Safe 1.4.1 whose owners sign the Safe's
EIP-712 transaction hash. They run in local Forge under the Cancun rules.

## What the tests show

- A CALL of each kind is recorded under the Safe, with the Safe as the event's topic 1. The
  event's data and the stored word carry the Safe's code facts: the length of the Safe proxy's
  code and its first three bytes.
- An owner who calls the contract from its own key wallet is recorded under its own address,
  never the Safe's. That call is recorded without code, with zero facts, and `approved` does not
  show it.
- A DELEGATECALL is refused. With `safeTxGas` and `gasPrice` both 0, `execTransaction` reverts
  with GS013 and the nonce stays. With a non-zero `safeTxGas`, it emits `ExecutionFailure`, uses
  the nonce and writes nothing else.
- A MultiSendCallOnly batch records all its approvals or none.
- A repeat fails with `AlreadyApproved`, which the Safe reports only as GS013 or
  `ExecutionFailure`.
- A non-zero `safeTxGas` that is too low fails the approval and uses the nonce when the Safe pays
  a refund, or when the executor warms the approvals contract and sends a tight gas limit.
- A module approves without owner signatures. A Safe that owns a Safe signs by `approveHash` or
  EIP-1271. Records outlive owner changes.
- Anyone can make MultiSendCallOnly approve in its own name by calling it directly.

## Gas in the tests

- With no refund, a `safeTxGas` of 25,502 is enough for every kind, whoever executes. With a
  refund it is 25,744.
- A fresh Safe's first `approveTransaction` costs 104,310 gas as a whole transaction, and 87,210
  once its nonce is no longer zero.

Sepolia runs the Glamsterdam rules, under which an approval costs far more.
[docs/gas.md](../../docs/gas.md) gives the figures and says which are measured. So leave the Safe
transaction's `safeTxGas` and `gasPrice` both at 0. They are fields of the Safe transaction, not
the fee of the Ethereum transaction that executes it.

## How the tests are built

Safe's contracts come from the `lib/safe-smart-account` submodule at tag v1.4.1 (commit
bf943f80fec5ac647159d26161446ac5d716a294). They are imported by path: a remapping would enter the
metadata hashed into the approvals contract's code and change its code hash. They are built with
this repository's settings (solc 0.8.37, Cancun), not Safe's own solc 0.7.6 build, so gas can differ
from deployed Safes. That difference is not measured. Each test deploys the singleton, the proxy
factory, MultiSend, MultiSendCallOnly, the fallback handler and SignMessageLib, with owner keys from
`makeAddrAndKey` that exist only in the test. Every suite runs on both Safe and SafeL2, which costs
about 8,700 gas more a transaction and makes no other difference here. The whole-transaction figure
adds the intrinsic gas to the Safe frame's gas with the singleton and the approvals contract cold;
`forge test --isolate` and a receipt from a local anvil give the same number.
