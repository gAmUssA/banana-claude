#!/usr/bin/env python3
"""Prepare this fork for an upstream sync, or report what a sync would do.

Usage:
  sync_upstream.py setup  [--repo DIR] [--upstream-url URL]
  sync_upstream.py status [--repo DIR] [--ref upstream/main] [--base origin/main]

setup writes only local git configuration: it adds the upstream remote when it
is missing, blocks pushes to it, and makes origin the default repository of gh.
status fetches both remotes and never changes a branch or the working tree.

Output: one JSON object on stdout. Diagnostics go to stderr.
status "state": up_to_date, fast_forward, clean_merge or conflicts.
Exit 0: the report is complete, conflicts included. Exit 1: a precondition or
git failed, so nothing is known. Exit 2: wrong arguments.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

UPSTREAM_URL = "https://github.com/AgriciDaniel/banana-claude.git"
BLOCKED_PUSH_URL = "no_push"
MAX_COMMITS = 50


class SyncError(RuntimeError):
    """A failure whose message says what to do next."""


def git(repo: Path, *arguments: str, accept: tuple[int, ...] = (0,)) -> tuple[int, str]:
    """Run git and return its exit code and output; other exit codes raise."""
    try:
        result = subprocess.run(
            ["git", "-C", str(repo), *arguments],
            capture_output=True,
            encoding="utf-8",
            errors="replace",
        )
    except FileNotFoundError as exc:
        raise SyncError("git is not on PATH. Install git, then run again.") from exc
    if result.returncode not in accept:
        raise SyncError(
            f"git {arguments[0]} failed with exit {result.returncode}: "
            f"{result.stderr.strip() or 'no diagnostic'}"
        )
    return result.returncode, result.stdout


def remotes(repo: Path) -> set[str]:
    return set(git(repo, "remote")[1].split())


def repository_id(url: str) -> str:
    """Reduce a GitHub HTTPS or SSH URL to owner/name; keep any other URL."""
    # No scheme literal here: upstream's host check would read it as a new host.
    match = re.fullmatch(
        r"(?:\w+://)?(?:git@)?github\.com[:/](.+?)(?:\.git)?/?", url, re.I
    )
    return match.group(1).lower() if match else url


def setup(repo: Path, upstream_url: str) -> dict[str, Any]:
    names = remotes(repo)
    if "origin" not in names:
        raise SyncError("No origin remote. Run this inside a clone of the fork.")
    origin = git(repo, "remote", "get-url", "origin")[1].strip()
    if repository_id(origin) == repository_id(upstream_url):
        raise SyncError("origin is the upstream repository. Clone the fork instead.")
    added = "upstream" not in names
    if added:
        git(repo, "remote", "add", "upstream", upstream_url)
    current = git(repo, "remote", "get-url", "upstream")[1].strip()
    if repository_id(current) != repository_id(upstream_url):
        raise SyncError(
            f"The upstream remote points to {current}, not {upstream_url}. "
            "Correct it with git remote set-url, then run setup again."
        )
    git(repo, "remote", "set-url", "--push", "upstream", BLOCKED_PUSH_URL)
    # Exit 5 means the key was not set.
    git(repo, "config", "--unset-all", "remote.upstream.gh-resolved", accept=(0, 5))
    git(repo, "config", "--replace-all", "remote.origin.gh-resolved", "base")
    return {
        "ok": True,
        "origin": origin,
        "upstream": current,
        "upstream_added": added,
        "upstream_push": BLOCKED_PUSH_URL,
    }


def resolve(repo: Path, ref: str) -> str:
    code, output = git(
        repo,
        "rev-parse",
        "--verify",
        "--quiet",
        "--end-of-options",
        f"{ref}^{{commit}}",
        accept=(0, 1),
    )
    if code:
        raise SyncError(f"{ref} does not exist after the fetch. Check the branch name.")
    return output.strip()


def changed_files(repo: Path, start: str, end: str) -> list[str]:
    output = git(repo, "diff", "--name-only", "--no-renames", "-z", start, end)[1]
    return [name for name in output.split("\0") if name]


def merge_conflicts(repo: Path, base: str, ref: str) -> list[str]:
    """Merge in memory. git exits 1 for conflicts and higher for real failures."""
    code, output = git(
        repo,
        "merge-tree",
        "--write-tree",
        "--name-only",
        "--no-messages",
        "-z",
        base,
        ref,
        accept=(0, 1),
    )
    names = [name for name in output.split("\0") if name][1:]
    if code and not names:
        raise SyncError("git merge-tree reported conflicts without naming a file.")
    return names if code else []


def status(repo: Path, ref: str, base: str) -> dict[str, Any]:
    if not ref.startswith("upstream/") or not base.startswith("origin/"):
        raise SyncError(
            "Pass --ref as upstream/<branch> and --base as origin/<branch>."
        )
    missing = {"origin", "upstream"} - remotes(repo)
    if missing:
        raise SyncError(
            f"Missing remote: {', '.join(sorted(missing))}. Run setup first."
        )
    if git(repo, "status", "--porcelain")[1]:
        raise SyncError("The working tree has changes. Commit or move them first.")
    for remote in ("origin", "upstream"):
        git(repo, "fetch", "--quiet", "--prune", "--no-tags", remote)
    base_sha, ref_sha = resolve(repo, base), resolve(repo, ref)
    code, output = git(repo, "merge-base", base_sha, ref_sha, accept=(0, 1))
    if code:
        raise SyncError(f"{base} and {ref} share no history. Check both remotes.")
    start = output.strip()
    ahead, behind = (
        int(count)
        for count in git(
            repo, "rev-list", "--left-right", "--count", f"{base_sha}...{ref_sha}"
        )[1].split()
    )
    conflicts = merge_conflicts(repo, base_sha, ref_sha) if ahead and behind else []
    if not behind:
        state = "up_to_date"
    elif not ahead:
        state = "fast_forward"
    else:
        state = "conflicts" if conflicts else "clean_merge"
    fork_files = changed_files(repo, start, base_sha)
    upstream_files = changed_files(repo, start, ref_sha)
    commits = git(
        repo, "log", "--format=%h %s", f"--max-count={MAX_COMMITS}",
        f"{base_sha}..{ref_sha}",
    )[1].splitlines()  # fmt: skip
    push_url = git(repo, "remote", "get-url", "--push", "upstream")[1].strip()
    return {
        "ok": True,
        "state": state,
        "base": base,
        "base_sha": base_sha,
        "ref": ref,
        "ref_sha": ref_sha,
        "ahead": ahead,
        "behind": behind,
        "conflicts": conflicts,
        "changed_on_both_sides": sorted(set(fork_files) & set(upstream_files)),
        "fork_files": fork_files,
        "upstream_file_count": len(upstream_files),
        "upstream_commits": commits,
        "upstream_commits_truncated": behind > len(commits),
        "upstream_push_blocked": push_url == BLOCKED_PUSH_URL,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    setup_parser = commands.add_parser("setup")
    setup_parser.add_argument("--upstream-url", default=UPSTREAM_URL)
    status_parser = commands.add_parser("status")
    status_parser.add_argument("--ref", default="upstream/main")
    status_parser.add_argument("--base", default="origin/main")
    for command in (setup_parser, status_parser):
        command.add_argument("--repo", type=Path, default=Path.cwd())
    arguments = parser.parse_args(argv)
    try:
        if arguments.command == "setup":
            report = setup(arguments.repo, arguments.upstream_url)
        else:
            report = status(arguments.repo, arguments.ref, arguments.base)
    except SyncError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
