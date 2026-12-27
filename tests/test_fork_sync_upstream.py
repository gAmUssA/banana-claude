"""Exercise the fork's sync script against real temporary git repositories."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

SCRIPT = (
    Path(__file__).resolve().parents[1]
    / ".claude/skills/banana-sync-upstream/scripts/sync_upstream.py"
)


class SyncUpstreamTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        # Machine settings such as commit signing must not reach these repositories.
        self.env = {
            **{k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            **{
                f"GIT_{who}_{key}": value
                for who in ("AUTHOR", "COMMITTER")
                for key, value in (
                    ("NAME", "Test"),
                    ("EMAIL", "test@example.invalid"),
                    ("DATE", "2026-01-01T00:00:00Z"),
                )
            },
        }
        self.upstream = self.root / "upstream"
        self.git(self.root, "init", "-q", "-b", "main", str(self.upstream))
        self.commit(self.upstream, "shared.txt", "one\n")
        self.origin = self.root / "origin.git"
        self.git(
            self.root, "clone", "-q", "--bare", str(self.upstream), str(self.origin)
        )
        self.fork = self.root / "fork"
        self.git(self.root, "clone", "-q", str(self.origin), str(self.fork))

    def git(self, cwd: Path, *arguments: str) -> str:
        return subprocess.run(
            ["git", *arguments],
            cwd=cwd,
            env=self.env,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    def commit(self, repo: Path, name: str, content: str) -> None:
        (repo / name).write_text(content, encoding="utf-8")
        self.git(repo, "add", name)
        self.git(repo, "commit", "-q", "-m", f"Change {name}")

    def fork_commit(self, name: str, content: str) -> None:
        self.commit(self.fork, name, content)
        self.git(self.fork, "push", "-q", "origin", "main")

    def run_script(self, *arguments: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-I", str(SCRIPT), *arguments, "--repo", str(self.fork)],
            env=self.env,
            capture_output=True,
            text=True,
        )

    def setup_fork(self) -> dict[str, Any]:
        result = self.run_script("setup", "--upstream-url", str(self.upstream))
        self.assertEqual(result.returncode, 0, result.stderr)
        report: dict[str, Any] = json.loads(result.stdout)
        return report

    def status(self, *arguments: str) -> dict[str, Any]:
        result = self.run_script("status", *arguments)
        self.assertEqual(result.returncode, 0, result.stderr)
        report: dict[str, Any] = json.loads(result.stdout)
        return report

    def assert_refused(self, message: str, *arguments: str) -> None:
        result = self.run_script(*arguments)
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertEqual(result.stdout, "")
        self.assertIn(message, result.stderr)

    def test_setup_blocks_upstream_pushes_and_can_run_again(self) -> None:
        self.assertTrue(self.setup_fork()["upstream_added"])
        self.git(self.fork, "config", "remote.upstream.gh-resolved", "base")
        self.assertFalse(self.setup_fork()["upstream_added"])
        config = self.git(self.fork, "config", "--list", "--local")
        self.assertNotIn("remote.upstream.gh-resolved", config)
        self.assertIn("remote.origin.gh-resolved=base", config)
        with self.assertRaises(subprocess.CalledProcessError):
            self.git(self.fork, "push", "upstream", "HEAD:refs/heads/leak")
        self.assertEqual(self.git(self.upstream, "branch", "--list", "leak"), "")

    def test_setup_refuses_a_different_upstream(self) -> None:
        self.git(self.fork, "remote", "add", "upstream", "/somewhere/else")
        self.assert_refused("points to", "setup", "--upstream-url", str(self.upstream))

    def test_setup_accepts_ssh_and_https_and_refuses_a_clone_of_upstream(self) -> None:
        ssh = "git@github.com:agricidaniel/banana-claude.git"
        self.git(self.fork, "remote", "add", "upstream", ssh)
        self.assertEqual(self.run_script("setup").returncode, 0)
        self.git(self.fork, "remote", "set-url", "origin", ssh)
        self.assert_refused("origin is the upstream", "setup")

    def test_up_to_date(self) -> None:
        self.setup_fork()
        self.fork_commit("fork.txt", "fork\n")
        report = self.status()
        self.assertEqual(report["state"], "up_to_date")
        self.assertEqual((report["ahead"], report["behind"]), (1, 0))
        self.assertTrue(report["upstream_push_blocked"])

    def test_fast_forward_fetches_new_upstream_commits(self) -> None:
        self.setup_fork()
        self.commit(self.upstream, "shared.txt", "two\n")
        report = self.status()
        self.assertEqual(report["state"], "fast_forward")
        self.assertEqual((report["ahead"], report["behind"]), (0, 1))
        self.assertEqual(len(report["upstream_commits"]), 1)

    def test_clean_merge_leaves_the_checkout_alone(self) -> None:
        self.setup_fork()
        self.fork_commit("fork.txt", "fork\n")
        self.commit(self.upstream, "shared.txt", "two\n")
        before = self.git(self.fork, "rev-parse", "HEAD")
        report = self.status()
        self.assertEqual(report["state"], "clean_merge")
        self.assertEqual(report["conflicts"], [])
        self.assertEqual(report["fork_files"], ["fork.txt"])
        self.assertEqual(report["changed_on_both_sides"], [])
        self.assertEqual(self.git(self.fork, "rev-parse", "HEAD"), before)
        self.assertEqual(self.git(self.fork, "status", "--porcelain"), "")

    def test_conflicts_name_the_files(self) -> None:
        self.setup_fork()
        self.fork_commit("shared.txt", "fork\n")
        self.commit(self.upstream, "shared.txt", "upstream\n")
        report = self.status()
        self.assertEqual(report["state"], "conflicts")
        self.assertEqual(report["conflicts"], ["shared.txt"])
        self.assertEqual(report["changed_on_both_sides"], ["shared.txt"])

    def test_another_upstream_branch(self) -> None:
        self.setup_fork()
        self.git(self.upstream, "switch", "-q", "-c", "release/next")
        self.commit(self.upstream, "next.txt", "next\n")
        self.assertEqual(self.status()["state"], "up_to_date")
        report = self.status("--ref", "upstream/release/next")
        self.assertEqual(report["state"], "fast_forward")

    def test_refusals(self) -> None:
        self.assert_refused("Missing remote: upstream", "status")
        self.setup_fork()
        self.assert_refused("does not exist", "status", "--ref", "upstream/absent")
        self.assert_refused("Pass --ref", "status", "--ref", "main")
        (self.fork / "draft.txt").write_text("draft\n", encoding="utf-8")
        self.assert_refused("working tree has changes", "status")
        (self.fork / "draft.txt").unlink()
        self.upstream.rename(self.root / "gone")
        self.assert_refused("git fetch failed", "status")


if __name__ == "__main__":
    unittest.main()
