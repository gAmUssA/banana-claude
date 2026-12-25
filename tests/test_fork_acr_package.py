"""Keep the fork's ACR manifest in step with the plugin it packages."""

from __future__ import annotations

import json
import re
import unittest

from tests._support import ROOT


class AcrPackageTests(unittest.TestCase):
    def test_newest_changelog_entry_names_both_versions(self) -> None:
        manifest = (ROOT / "agent-plugin.yaml").read_text(encoding="utf-8")
        changelog = (ROOT / "docs/fork-changelog.md").read_text(encoding="utf-8")
        plugin = json.loads(
            (ROOT / ".claude-plugin/plugin.json").read_text(encoding="utf-8")
        )
        entry = re.search(
            r"^## (\S+) \(\d{4}-\d\d-\d\d\)\n\nBased on upstream (\S+)\.$",
            changelog,
            re.M,
        )
        assert entry is not None
        self.assertEqual(
            re.findall(r"^version: (\S+)$", manifest, re.M),
            [entry[1]],
            "agent-plugin.yaml and the newest docs/fork-changelog.md entry differ.",
        )
        self.assertEqual(
            entry[2],
            plugin["version"],
            "Upstream's version changed. Add a fork release to docs/fork-changelog.md.",
        )

    def test_declared_skill_exists(self) -> None:
        manifest = (ROOT / "agent-plugin.yaml").read_text(encoding="utf-8")
        paths = re.findall(r"^\s+path: (\S+)$", manifest, re.M)
        self.assertEqual(paths, ["skills/banana"])
        self.assertTrue((ROOT / paths[0] / "SKILL.md").is_file())


if __name__ == "__main__":
    unittest.main()
