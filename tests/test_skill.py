"""Portable skill packages must resolve their guides without the host repository."""

import json
import re
import tomllib
import unittest
from pathlib import Path

from support import ROOT, SKILL


class Skill(unittest.TestCase):
    def test_portable_entry_point_and_guides(self):
        raw = (SKILL / "SKILL.md").read_text()
        meta = raw.split("---", 2)[1]
        self.assertEqual(SKILL.name, "birch-robotics-engineer")
        self.assertIn(f"name: {SKILL.name}", meta.splitlines())
        self.assertIn("license: Apache-2.0", meta)
        self.assertIn("unboxing", meta.lower())
        self.assertIn("record", meta.lower())
        self.assertLess(len(raw.splitlines()), 190)
        guides = sorted((SKILL / "references").glob("*.md"))
        self.assertGreaterEqual(len(guides), 11)
        for path in guides:
            self.assertIn("references/" + path.name, raw, path.name)
        for doc in [SKILL / "SKILL.md", *guides]:
            text = doc.read_text()
            for link in re.findall(r"\]\(([^)]+)\)", text):
                if link.startswith("https://"):
                    continue
                dest = (doc.parent / link.split("#")[0]).resolve()
                self.assertTrue(dest.is_relative_to(SKILL) and dest.is_file(), (doc, link))
            self.assertNotIn("/Users/", text)

    def test_install_guide_pins_project_commands(self):
        guide = (ROOT / "docs/install.md").read_text()
        version = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
        pins = re.findall(r"(?:@v|--branch v|/releases/(?:tag|download)/v)(\d+\.\d+\.\d+)", guide)
        self.assertEqual(set(pins), {version})
        for package in ("birch-project", f"{SKILL.name}-skill"):
            self.assertIn(f"/releases/download/v{version}/{package}-{version}.zip", guide)
        for host in ("codex", "claude-code"):
            with self.subTest(agent=host):
                self.assertIn(
                    f"gh skill install Exokern/birch {SKILL.name}@v{version} --agent {host} --scope project",
                    guide.splitlines(),
                )

    def test_claude_plugin_version_matches_project(self):
        project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
        plugin = json.loads((ROOT / "skills/.claude-plugin/plugin.json").read_bytes())
        self.assertEqual(plugin["version"], project["version"])

    def test_no_host_specific_installation_or_inlined_commands_to_control_equipment(self):
        text = (SKILL / "SKILL.md").read_text().lower()
        for required in (
            "language",
            "read-only",
            "simulat",
            "permission",
            "unverified",
            "independent",
            "project.py",
            "exokern",
        ):
            self.assertIn(required, text)
        self.assertNotIn("allowed-tools:", text)
        self.assertFalse((SKILL / "agents" / "openai.yaml").exists())

    def test_installed_package_includes_same_skill_and_assets(self):
        from exokern_birch import skill

        package = Path(skill.__file__).parent
        for path in (
            list(SKILL.rglob("*.md"))
            + list(SKILL.rglob("*.py"))
            + list(SKILL.rglob("*.json"))
            + list(SKILL.rglob("*.txt"))
        ):
            self.assertEqual(path.read_bytes(), (package / path.relative_to(SKILL)).read_bytes())

    def test_portable_installation_carries_license_and_notice(self):
        for name in ("NOTICE", "LICENSE"):
            self.assertEqual(
                (SKILL / (name + ".txt")).read_bytes(), (SKILL.parents[1] / name).read_bytes()
            )
