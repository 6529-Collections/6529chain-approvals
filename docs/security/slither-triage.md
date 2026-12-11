# Slither triage

Every Slither finding on `src/` has a row below that says why it is not a defect, whatever its
impact. [`tools/check_slither.py`](../../tools/check_slither.py) runs Slither in CI and fails when
a finding has no row. A row matches findings by detector, impact, the function or variable the
finding names, and the expression it flags, or `-` when it flags none. Its Sites column is the
number of findings with that key. The check also fails when the count differs and when a row
matches no finding, so a new finding of the same kind in the same place needs a fresh look.

On 10 December 2026, Slither 0.11.6 with its 102 detectors reported two Informational findings on
version 2's `src/Approvals.sol`, and nothing of higher impact. `slither.config.json` leaves out `lib/`,
`test/` and `script/`; Slither builds `src/` only. So Slither does not read the deploy script,
`script/Deploy.s.sol`, which SECURITY.md puts in scope. The script runs on the deployer's machine
and leaves nothing on chain but the contract; `forge lint` checks it, and `test/Deploy.t.sol`
tests each check it makes.

| Detector | Impact | Where | Expression | Sites | Reason |
| --- | --- | --- | --- | ---: | --- |
| naming-convention | Informational | `SELF` | - | 1 | `SELF` is an immutable, which Slither expects in mixedCase. The name is style only. Renaming it changes the source, and with it the metadata hash and the code hash that test/snapshots/ pins. |
| assembly | Informational | `_callerCodeFacts` | - | 1 | The function reads the length of the caller's code and its first three bytes with `EXTCODESIZE` and `EXTCODECOPY`. Solidity can give the length, but it reads another account's code only by copying all of it to memory, which would cost gas in step with the size of the caller's code. The block writes bytes 0 to 2 of scratch memory, which Solidity leaves to assembly, and is marked memory-safe. `tools/prove_runtime.py` proves the facts on every path that writes. |
