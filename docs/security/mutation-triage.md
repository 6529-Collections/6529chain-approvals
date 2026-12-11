# Mutation triage

Every mutant of `src/` that compiles and still passes the test suite has a row below that says
why it is not a gap in the tests. [`tools/check_mutants.py`](../../tools/check_mutants.py) runs the
campaign nightly and fails when a surviving mutant has no row. A row matches a mutant by mutator
and by the first line the mutant changes, before and after. Its Sites column is the number of
places in the code where that change survives, and the check fails when the campaign finds a
different number, so the same change surviving somewhere new needs a fresh look. The campaign
and its last result are in [testing.md](../testing.md#mutation-campaign).

Each survivor below is equivalent: it leaves every return value, revert, event and storage slot
as the original does, on every input. Its bytecode differs, so `SnapshotsTest` and `DeployTest`
would catch it; the campaign leaves those tests out, because they catch every mutant for that
reason alone. A mutant that changes a result a caller can observe gets a test, and no row.

The mutators: BOR bitwise operator, ROR relational operator, SBR Solidity-specific replacement.

slither-mutate's operators rewrite Solidity expressions. Inside the assembly block of
`_callerCodeFacts` the campaign makes two mutants only, each line commented out, and the suite
catches both. It makes none of the masks and shifts there. Those are held by the tests of the
facts (`test_codeFacts_lengthAndFirstThreeBytes`, `test_codeFacts_codeLongerThan65535Bytes`,
`test_codeFacts_codeLongerThan16777215Bytes`, `testFuzz_codeFactsAreLengthAndFirstThreeBytes`),
by the bytecode proof and by the code snapshot.

| Mutator | Original | Mutant | Sites | Reason |
| --- | --- | --- | ---: | --- |
| ROR | `words[changeId] != 0` | `words[changeId] > 0` | 1 | Equivalent. The word is unsigned, so the two comparisons agree on every value. |
| SBR | `uint8 private constant TRANSACTION = 1` | `uint8 private immutable TRANSACTION = 1` | 1 | Equivalent. An immutable set at its declaration holds the same value as the constant in every call. |
| SBR | `uint8 private constant VALIDATOR_KEYS = 2` | `uint8 private immutable VALIDATOR_KEYS = 2` | 1 | Equivalent, for the same reason as `TRANSACTION`. |
| SBR | `uint8 private constant PROPOSAL = 3` | `uint8 private immutable PROPOSAL = 3` | 1 | Equivalent, for the same reason as `TRANSACTION`. |
| SBR | `_record(networkId, TRANSACTION, keccak256(abi.encodePacked(txId, signersHash)))` | `_record(networkId, TRANSACTION, keccak256(abi.encode(txId, signersHash)))` | 1 | Equivalent. For two `bytes32` values, `abi.encode` and `abi.encodePacked` give the same 64 bytes. |
| BOR | `words[changeId] = uint256(uint64(block.number)) \| (uint256(facts) << 64)` | `words[changeId] = uint256(uint64(block.number)) ^ (uint256(facts) << 64)` | 1 | Equivalent. The block number is in bits 0 to 63 and the shifted facts are in bits 64 to 119. No bit is set in both, so OR and XOR give the same word. |
| SBR | `words[changeId] = uint256(uint64(block.number)) \| (uint256(facts) << 64)` | `words[changeId] = uint128(uint64(block.number)) \| (uint128(facts) << 64)` | 1 | Equivalent. The facts are 56 bits, so shifted by 64 they end at bit 119 and a `uint128` loses none of them. The result widens to the same word. |
| SBR | `// memory hold the first three bytes of the code, or zeros.` | `// storage hold the first three bytes of the code, or zeros.` | 1 | Equivalent. The change is inside a comment. |
