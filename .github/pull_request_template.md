## What changed and why

## Security impact

What this changes for an attacker or for the 6529 chain's reading of approvals. A change to `src/`,
the compiler settings or the remappings changes the code hash and the address; link the issue where
the maintainers agreed to it.

## Gas

Figures that moved in `.gas-snapshot`, and why. A changed figure updates docs/gas.md.

## Checks

- [ ] Every check in [docs/development.md](https://github.com/6529-Collections/6529chain-approvals/blob/main/docs/development.md#checks) that this change can affect passes, or its failure is pasted here
- [ ] `6529-writer check --diff origin/main` shows no strict hit
- [ ] Every commit is signed off (`git commit -s`, see CONTRIBUTING.md)
