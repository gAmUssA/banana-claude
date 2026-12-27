---
name: banana-sync-upstream
description: "Bring this banana-claude fork up to date with AgriciDaniel/banana-claude through a merge pull request. Use when asked to sync, update or merge from upstream, check how far the fork is behind, pull in a new upstream release, or preview an unreleased upstream branch."
argument-hint: "[check|sync] [upstream/<branch>]"
---

# Sync Upstream

Process steps in order. Do not skip ahead.

Run every command from the root of the fork's checkout. `origin` is the fork and `upstream` is the original. Never write to the upstream repository: no pushes, pull requests, issues or comments.

## Step 1 — Prepare the Clone

```bash
python3 -I .claude/skills/banana-sync-upstream/scripts/sync_upstream.py setup
```

It changes local git configuration only and can run again safely. On a nonzero exit, report stderr and finish here. Proceed immediately to Step 2.

## Step 2 — Report the Difference

```bash
python3 -I .claude/skills/banana-sync-upstream/scripts/sync_upstream.py status
```

- Add `--ref upstream/<branch>` only when the user names another upstream branch. An unreleased branch can still be rewritten, so preview it and do not merge it unless the user asks for that.
- The output is one JSON object. The script header defines its fields and exit codes. A nonzero exit means the state is unknown: report stderr and finish here.
- Summarize the upstream commits, the conflicts and `changed_on_both_sides`.
- If `state` is `up_to_date`, or the user only asked to check, finish here.

Proceed immediately to Step 3.

## Step 3 — Merge on a Branch

Use the `base_sha` and `ref_sha` from Step 2, so that the merge is the one that was reported.

```bash
git switch -c chore/sync-upstream-<YYYY-MM-DD> <base_sha>
git merge --no-ff -m "Merge upstream banana-claude <version or short sha>" <ref_sha>
```

- Never rebase or squash. The merge commit is what makes the next sync small.
- On conflicts, take the upstream side in files the fork did not mean to change. In files it did, keep the fork's behavior on top of the new upstream code. `docs/adr/0001-keep-fork-changes-additive.md` gives the reason.
- If a conflict has two reasonable results, show both and ask.
- Confirm every path in `fork_files` still exists, or say why it went.

Proceed immediately to Step 4.

## Step 4 — Run the Checks

- Read the test section of the merged maintainer contract: `CLAUDE.md`, or `.claude/CLAUDE.md` from upstream 4.0.0 on. Run every offline command it lists. Never make a paid provider call.
- Install the pinned tools from `requirements-dev.txt` into a throwaway environment, not the system Python.
- On macOS, set `TMPDIR` to its resolved path (`/private/var/...`) for the test suite. Upstream's tests fail in bulk on the symlinked default.
- A failure counts as existing only if the same test fails on an unchanged `ref_sha` worktree. Report such failures; do not hide them.
- Read the diff of hooks, workflows, `.mcp.json`, `install.sh` and dependency files. This code will run on the user's machine.
- If `tools/ci/flag_risky_changes.py` exists in the base, run it with the full `base_sha` and the merge commit. It takes its host list from the base, so a host that upstream added fails. Review each host, then land upstream's `tools/ci/allowed-hosts.txt` in its own pull request first.
- When upstream changed the plugin version, add a fork release for it: a new `version` in `agent-plugin.yaml` and a matching entry in `docs/fork-changelog.md`. After the merge, offer to publish it with `Skill(skill: "release-fork")`.
- Fix failures on this branch, in a separate commit.

Proceed immediately to Step 5.

## Step 5 — Deliver

- Pass `--repo github.com/gAmUssA/banana-claude` to every `gh` command that accepts it. `gh` can otherwise pick upstream as the pull request base.
- Leave upstream issue numbers, `owner/repo#number` references and upstream links out of the commit message and pull request text. GitHub posts them back to upstream's timeline.
- Do not edit upstream's `CHANGELOG.md` or plugin version.
- Merge with a merge commit.
- If the `release` skill is installed, call `Skill(skill: "release")` with these limits. Otherwise push the branch, open the pull request, wait for green checks and merge.

Report the merged upstream commit, the resolved conflicts and the check results. Finish here.
