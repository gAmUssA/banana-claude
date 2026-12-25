---
name: release-fork
description: "Publish a new ACR release of this banana-claude fork. Use when asked to release, tag, publish or bump the version of the fork."
argument-hint: "[patch|minor|major]"
---

# Release Fork

Process steps in order. Do not skip ahead.

A published version is permanent. If a release is wrong, publish a new one; never move a tag. `docs/adr/0002-give-the-fork-its-own-versions.md` explains the version numbers.

## Step 1 — Prepare the Version

- Choose the next version: patch for fixes, minor for new features or a new upstream version, major for changes that break existing use.
- On a branch from fresh `origin/main`, set `version` in `agent-plugin.yaml` and add the entry at the top of `docs/fork-changelog.md`. Name the upstream version there.
- Run `acr validate .` and `python3 -m unittest tests.test_fork_acr_package`.
- Merge it through a pull request with green checks. If the `release` skill is installed, call `Skill(skill: "release")` for that, and return here after the merge.

Proceed immediately to Step 2.

## Step 2 — Publish the Merge Commit

On a clean `main` that equals `origin/main`, after its checks passed:

```bash
version=$(sed -n 's/^version: //p' agent-plugin.yaml)
git tag -a "$version" -m "banana-claude fork $version"
git push origin "refs/tags/$version"
acr publish --dry-run
acr publish
```

- The tag has no `v`, because tags with a `v` belong to upstream.
- `acr publish` needs exactly one tag on the commit. On any error, report the code and stop. Do not delete a pushed tag without asking.

Proceed immediately to Step 3.

## Step 3 — Verify the Release

- Put the changelog entry in the release: `gh release edit <version> --repo github.com/gAmUssA/banana-claude --notes-file <file>`.
- In an empty scratch Git repository, run `acr init --agent claude-code --freshness none` and `acr install github:gamussa/banana-claude`. `acr list` must show the new version.

Report the release URL and the installed version. Finish here.
