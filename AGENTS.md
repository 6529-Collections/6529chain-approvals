# Agent guide

Automated coding agents follow [CONTRIBUTING.md](CONTRIBUTING.md), as people do, and the rules
below as well.

## Scope

- The repository holds one contract, `src/Approvals.sol`, its tests, its deployment script and the
  Python checkers in `tools/`. The 6529 chain's side of approvals lives in the validator repository
  and its design in the 6529 chain's specification, which is not published yet.
- **The contract's source is fixed.** Its build, the contract's second version, runs on Sepolia at
  `0x9636A7BD8Fa653d9CB1A718B7CccEeb97215603e`, and the 6529 chain is to pin that address and code
  hash when a release lists the contract. The first version stays on Sepolia at
  `0x9B34487efDC7796998AB13635B832dD83b2b6b5E`. Any edit to `src/`, a comment or a blank line
  included, or to the compiler settings, remappings or file paths, changes the code hash and the
  CREATE2 address. Do not make one without an issue the maintainers have agreed to;
  [development.md](docs/development.md#changing-the-contract) lists what such a change must update.
- **Maturity: independent reviews in this repository, no external audit, not on mainnet.** Both
  versions are deployed on Sepolia only ([deployments.md](docs/deployments.md)). Never write that
  the contract is audited or deployed on mainnet, or that an audit is coming. <!-- writing: allow false-claim: the sentence forbids these claims -->
- Ethereum mainnet deployment and release tags are the 6529 owner's.

## Rules for code and tests

- solc 0.8.37 and Foundry 1.7.1, pinned in `foundry.toml` and CI. No new Solidity dependencies;
  forge-std and Safe's safe-smart-account are the only ones, as pinned submodules.
- Python in `tools/` uses the standard library only. A new checker comes with a test in
  `tools/test_tools.py`.
- Gas figures in `.gas-snapshot` and [gas.md](docs/gas.md) change together, with the reason.
- A new test layer or check is added to CI and to the table in
  [development.md](docs/development.md#checks) in the same change.

## Writing

Before writing or editing any text, run `6529-writer guide --voice <voice>` and follow it; run
`6529-writer check --diff origin/main` before you hand over.

[`.6529-writer.json`](.6529-writer.json) gives each page its voice:

- `solidity`: `src/`, SECURITY.md, STUDY.md, DESIGN-NOTES.md, and gas.md, deploying.md,
  deployments.md and `security/` under `docs/`. NatSpec in `src/` uses it too; the check reads only
  Markdown, and `src/` is fixed.
- `developer`: AGENTS.md, CONTRIBUTING.md, REVIEWING.md, development.md, testing.md, `.github/`
  and `.claude/`.
- `technical`: every other page.

Install the release CI pins with
`pip install "git+https://github.com/6529-Collections/6529-writer@v0.10.2"` (commit c4367d5, which
`writing.yml` pins). The
[6529-writer skill](.claude/skills/6529-writer/SKILL.md) gives the same steps.

## Rules for text

- Numbers come from a run on the current build or a read of the live network, with the block or
  date. Commands are run before they are written down.
- Each fact has one owner page; update the owner and link to it from elsewhere.
- No names, handles or wallets of private people.

## Before you hand over

Run every check in [development.md](docs/development.md#checks) that your change can affect, and
report each result, including failures, with the output. Sign off every commit (`git commit -s`).

## Merging into main

One eligible maintainer can merge a pull request, including their own.
A request to merge covers the maintainer's PR permission. A review request
alone does not authorize a merge. Keep all release and deployment limits.

If GitHub says `BLOCKED`, check the reason. Stop for conflicts, unresolved
feedback, a stale branch, pending or failed required checks, or a change
in policy. When the live rules require zero approvals and the maintainer
has permission to update `main` through a PR, do not ask for a second reviewer.

Review the diff and feedback. Run `seize-merge NUMBER` to check the actor,
rules and head. For an authorized merge, run
`seize-merge NUMBER --merge REVIEWED_HEAD_SHA` with the full commit ID you
reviewed. Report an actual rejection with its reason. Never push directly
to `main`, invent an approval or change protections to land a PR.

If the command is missing, review the [shared helper][merge-helper] and
verify the file's SHA-256 before running it. Use Python 3.10 or later,
Git and an authenticated GitHub CLI. From this repository, run
`python /path/to/merge_6529.py NUMBER` with the same options.

Expected SHA-256 of the linked file is
`f039dfd9f2ffc31f172c61463f3c8a06275301f2010cdf3c16176b52529a86e8`.

[merge-helper]: https://github.com/6529-Collections/6529seize-frontend/blob/9c5898787e625fa22c343b9a619dbab7499a515f/ops/scripts/maintainer-merge/merge_6529.py
