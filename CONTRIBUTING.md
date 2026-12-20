# Contributing

This repository holds one contract, its tests, its deployment script and the Python checkers in
`tools/`. The 6529 chain's side of approvals lives in the validator repository, and the design in
the 6529 chain's specification, which is not published yet.

## Before you start

1. Read [STUDY.md](STUDY.md) and [DESIGN-NOTES.md](DESIGN-NOTES.md).
2. Read [docs/development.md](docs/development.md) for the toolchain and the checks.
3. Open an issue before any change to `src/`. A deployed contract cannot be changed, and the 6529
   chain is to pin its code hash once a release lists it. So a change to behavior means another
   contract at a new address, as the second version was.
   Even a comment in `src/Approvals.sol` changes the code hash, because the metadata hashes the
   source text.

## A pull request

The rules on `main` require a pull request, every CI check (`ci.yml`), the Writing check and DCO,
and linear history, and refuse force-pushes and deletion. One maintainer can merge a pull
request, including their own, once the required checks pass. The issue requirement for
changes to the contract still applies. See [Merging into main](AGENTS.md#merging-into-main).

- One focused change, branched from `main`.
- The description says what changed and why, which checks you ran, and any security impact.
- Every check in [docs/development.md](docs/development.md#checks) passes.
- Text follows the 6529 writing guide: `6529-writer check --diff origin/main` shows no strict hit
  ([AGENTS.md](AGENTS.md#writing) gives the install line and each page's voice).
- A change to `src/` or to the compiler settings updates `test/snapshots/` with
  `python tools/snapshots.py`, so the new code hash shows in the diff.
- Every commit is signed off.

## Sign your work

This repository uses the [Developer Certificate of Origin](https://developercertificate.org/).
Signing off a commit states that you wrote it, or otherwise have the right to submit it under the
repository's license. Add the sign-off with `-s`:

```sh
git commit -s -m "docs: fix a broken link in gas.md"
```

Git adds a `Signed-off-by:` line with the `user.name` and `user.email` you configured. Never sign
off for another person.
