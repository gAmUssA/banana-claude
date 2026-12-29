"""The hook for the paid tools must not stop shell commands that do not name it."""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path
from typing import Any

HOOK = Path(__file__).resolve().parents[1] / "skills/banana/scripts/approval_mcp.py"
SHELLS = ("Bash", "PowerShell")


def run_hook(tool: str, tool_input: dict[str, Any]) -> str:
    event = {"tool_name": tool, "tool_input": tool_input, "permission_mode": "default"}
    result = subprocess.run(
        [sys.executable, "-I", str(HOOK)],
        input=json.dumps(event),
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    return result.stdout


class ApprovalHook(unittest.TestCase):
    def assert_denied(self, tool: str, tool_input: dict[str, Any]) -> None:
        answer = json.loads(run_hook(tool, tool_input))["hookSpecificOutput"]
        self.assertEqual(answer["permissionDecision"], "deny")

    def test_unrelated_commands_get_no_decision(self) -> None:
        for tool in SHELLS:
            for command in ("echo $PATH", "FOO=/usr/bin:$PATH true", "echo $UNSET"):
                with self.subTest(tool=tool, command=command):
                    self.assertEqual(run_hook(tool, {"command": command}), "")

    def test_commands_that_name_the_hook_are_denied(self) -> None:
        for tool in SHELLS:
            for command in (
                "python3 approval_mcp.py",
                "echo $PATH; python3 -I $DIR/Approval_MCP.py",
                "python3 approval_'mcp'.py",
                "python3 approval\\_mcp.py",
                "python3 approval_\\\nmcp.py",
            ):
                with self.subTest(tool=tool, command=command):
                    self.assert_denied(tool, {"command": command})

    def test_a_command_that_cannot_be_read_is_denied(self) -> None:
        self.assert_denied("Bash", {})
        self.assert_denied("Bash", {"command": ["echo"]})

    def test_a_paid_tool_without_a_plan_is_still_denied(self) -> None:
        self.assert_denied("mcp__plugin_banana-claude_banana__banana_generate", {})


if __name__ == "__main__":
    unittest.main()
