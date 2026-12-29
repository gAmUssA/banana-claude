"""The paid tools' hook leaves shell commands alone unless they name its script."""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from typing import Any

from tests._support import SCRIPTS

HOOK = SCRIPTS / "approval_mcp.py"
SHELLS = ("Bash", "PowerShell")


def run_hook(tool: str, tool_input: dict[str, Any]) -> str:
    """Start the hook the way hooks.json does and return what it prints."""
    event = {
        "hook_event_name": "PreToolUse",
        "tool_name": tool,
        "tool_input": tool_input,
        "permission_mode": "default",
    }
    result = subprocess.run(
        [sys.executable, "-I", str(HOOK)],
        input=json.dumps(event),
        text=True,
        capture_output=True,
        check=True,
        timeout=20,
    )
    return result.stdout


class ShellHookTests(unittest.TestCase):
    def assert_denied(self, printed: str) -> None:
        answer = json.loads(printed)["hookSpecificOutput"]
        self.assertEqual(answer["permissionDecision"], "deny")
        self.assertIn("started by Claude Code", answer["permissionDecisionReason"])

    def test_unrelated_commands_get_no_opinion(self) -> None:
        commands = (
            "pwd",
            "launchctl print gui/$(id -u)/com.example.agent",
            'tail -n 40 "$(ls -t | head -1)"',
            "find . -name '*.log' -exec ls -la {} \\; ; echo done",
            'show(){ echo "$1"; }; show a',
            "",
        )
        for tool in SHELLS:
            for command in commands:
                with self.subTest(tool=tool, command=command):
                    self.assertEqual(run_hook(tool, {"command": command}), "")

    def test_commands_that_name_the_hook_are_denied(self) -> None:
        commands = (
            "python3 skills/banana/scripts/approval_mcp.py",
            "echo $(python3 -I approval_mcp.py < event.json)",
            "python3 APPROVAL_MCP.PY",
            "python3 -c 'import approval_mcp'",
        )
        for tool in SHELLS:
            for command in commands:
                with self.subTest(tool=tool, command=command):
                    self.assert_denied(run_hook(tool, {"command": command}))

    def test_a_shell_call_without_a_readable_command_is_denied(self) -> None:
        for tool in SHELLS:
            for tool_input in ({}, {"command": None}, {"command": ["pwd"]}):
                with self.subTest(tool=tool, tool_input=tool_input):
                    self.assert_denied(run_hook(tool, tool_input))

    def test_a_paid_tool_without_a_plan_is_still_denied(self) -> None:
        tool = "mcp__plugin_banana-claude_banana__banana_generate"
        answer = json.loads(run_hook(tool, {}))["hookSpecificOutput"]
        self.assertEqual(answer["permissionDecision"], "deny")


if __name__ == "__main__":
    unittest.main()
