# 0001: Keep fork changes additive

- Status: accepted
- Date: 2026-12-25

## Context

This repository is a fork of AgriciDaniel/banana-claude, and it follows upstream.
Upstream changes quickly: its open 4.0.0 branch touches 132 files, including the
README, changelog, workflows, tests and most scripts. Each fork edit to one of
those files can conflict in every later sync.

Options considered: rebase fork commits onto each release, edit upstream files
freely and resolve conflicts, or add files and merge.

## Decision

- Fork work goes into new files where possible.
- Upstream-owned files change only when a feature cannot work otherwise, and the
  change stays as small as a call into a new file.
- The version, changelog and README stay upstream's.
- Syncs are merge commits made with the `banana-sync-upstream` skill. They are never
  rebased or squashed.
- Maintainer skills live in `.claude/skills`, so plugin users do not get them.

## Consequences

- Most syncs merge without conflicts, and `git diff upstream/main` shows the
  whole fork.
- The fork has no version number or changelog of its own. This needs a new
  decision before the fork is published separately.
- Later features, such as more image providers, need to respect this boundary.
