"""Keep the fork's ACR manifest in step with the plugin it packages."""

from __future__ import annotations

import json
import re
import unittest

from tests._support import ROOT


class AcrPackageTests(unittest.TestCase):
    def test_manifest_version_matches_the_plugin(self) -> None:
        manifest = (ROOT / "agent-plugin.yaml").read_text(encoding="utf-8")
        plugin = json.loads(
            (ROOT / ".claude-plugin/plugin.json").read_text(encoding="utf-8")
        )
        self.assertEqual(
            re.findall(r"^version: (\S+)$", manifest, re.M),
            [plugin["version"]],
            "Set version in agent-plugin.yaml to the version in plugin.json.",
        )

    def test_declared_skill_exists(self) -> None:
        manifest = (ROOT / "agent-plugin.yaml").read_text(encoding="utf-8")
        paths = re.findall(r"^\s+path: (\S+)$", manifest, re.M)
        self.assertEqual(paths, ["skills/banana"])
        self.assertTrue((ROOT / paths[0] / "SKILL.md").is_file())


if __name__ == "__main__":
    unittest.main()
