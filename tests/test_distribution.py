"""GitHub skills and the optional wheel must expose the same tools."""

import importlib
import json
import subprocess
import sys
import unittest
from pathlib import Path

from support import ROOT


class Distribution(unittest.TestCase):
    def test_locked_linux_replay_uses_cpu_wheels(self):
        import tomllib

        lock = tomllib.loads((ROOT / "uv.lock").read_text())
        for name in ("torch", "torchvision"):
            wheels = [
                p
                for p in lock["package"]
                if p["name"] == name
                and p["source"].get("registry") == "https://download.pytorch.org/whl/cpu"
            ]
            self.assertEqual(len(wheels), 1, name)
            package = wheels[0]
            self.assertTrue(package["version"].endswith("+cpu"))
            for arch in ("aarch64", "x86_64"):
                self.assertTrue(
                    any(
                        "manylinux" in w["url"]
                        and w["url"].endswith(arch + ".whl")
                        and w["hash"].startswith("sha256:")
                        for w in package["wheels"]
                    ),
                    (name, arch),
                )
            self.assertFalse(
                any(
                    d["name"].startswith(("cuda-", "nvidia-", "triton"))
                    for d in package.get("dependencies", [])
                )
            )

    def test_tools_have_help_and_work_in_wheel(self):
        for name in ("setup", "robot-check", "verify-task", "edge", "infer"):
            r = subprocess.run(
                [sys.executable, "-m", "exokern_birch", name, "--help"],
                text=True,
                check=False,
                capture_output=True,
                timeout=20,
            )
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn(name, r.stdout)
        r = subprocess.run(
            [sys.executable, "-m", "exokern_birch", "setup", "--goal", "train"],
            text=True,
            check=False,
            capture_output=True,
        )
        self.assertEqual(json.loads(r.stdout)["plan"]["learning"], "lerobot")

    def test_three_specialists_are_self_contained(self):
        for skill in ("robot-check", "robot-task-verification", "robot-policy-deployment"):
            src = ROOT / "skills" / skill
            folder = Path(
                importlib.import_module("exokern_birch." + skill.replace("-", "_")).__file__
            ).parent
            for name in ("NOTICE", "LICENSE"):
                self.assertEqual((src / (name + ".txt")).read_bytes(), (ROOT / name).read_bytes())
            entry = (src / "SKILL.md").read_text()
            self.assertIn("name: " + skill + "\n", entry)
            self.assertIn("license: Apache-2.0", entry)
            self.assertIn("scripts/", entry)
            self.assertIn("assets/", entry)
            for f in src.rglob("*"):
                if f.is_file() and f.suffix in (".md", ".py", ".json", ".txt"):
                    self.assertEqual((folder / f.relative_to(src)).read_bytes(), f.read_bytes())

    def test_mismatched_claude_version_stops_packaging_before_writing(self):
        import shutil
        import tempfile
        from unittest.mock import patch

        from evaluations import package_skills

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("pyproject.toml", "LICENSE", "NOTICE"):
                shutil.copyfile(ROOT / name, root / name)
            manifest = root / "skills/.claude-plugin/plugin.json"
            shutil.copytree(ROOT / "skills", root / "skills")
            manifest.write_text('{"version": "0.0.0"}')
            out = root / "release"
            with (
                patch.object(package_skills, "ROOT", root),
                self.assertRaisesRegex(ValueError, "plugin.json"),
            ):
                package_skills.package(out)
            self.assertFalse(out.exists())

    def test_each_release_zip_matches_its_skill_and_is_reproducible(self):
        import tempfile
        import zipfile

        from evaluations.package_skills import package

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            first = package(out / "one")
            second = package(out / "two")
            self.assertEqual(len(first), 6)
            self.assertEqual(first, second)
            (starter,) = (p for p in first if p.startswith("birch-project-"))
            with zipfile.ZipFile(out / "one" / starter) as z:
                self.assertIsNone(z.testzip())
                root = "birch-project/"
                name = "birch-robotics-engineer"
                expected = set()
                for agent, folder in (("AGENTS.md", ".agents"), ("CLAUDE.md", ".claude")):
                    entry = f"{folder}/skills/{name}/"
                    instructions = z.read(root + agent).decode()
                    self.assertIn(entry + "SKILL.md", instructions)
                    self.assertIn("robotics", instructions)
                    self.assertIn("unless", instructions)
                    self.assertLess(len(instructions.split()), 40)
                    expected.add(root + agent)
                    package_root = ROOT / "skills" / name
                    for item in package_root.rglob("*"):
                        if item.suffix in (".json", ".md", ".py", ".txt"):
                            target = root + entry + item.relative_to(package_root).as_posix()
                            self.assertEqual(z.read(target), item.read_bytes())
                            expected.add(target)
                self.assertEqual(set(z.namelist()), expected)
                self.assertEqual(len(z.namelist()), len(expected))
            for name in first.keys() - {starter}:
                with zipfile.ZipFile(out / "one" / name) as z:
                    self.assertIsNone(z.testzip())
                    for entry in z.namelist():
                        self.assertEqual(z.read(entry), (ROOT / "skills" / entry).read_bytes())
                    count = sum(n.endswith("/SKILL.md") for n in z.namelist())
                    self.assertEqual(count, 4 if name.startswith("birch-skills-") else 1)
            with self.assertRaises(FileExistsError):
                package(out / "one")

    def test_task_and_skill_index_points_to_current_sources(self):
        import tomllib

        version = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
        for name in ["store", "catalog"]:
            entries = json.loads(
                (ROOT / "skills/birch-robotics-engineer/assets" / (name + ".json")).read_bytes()
            )
            for row in entries:
                if row["repo"] == "Exokern/birch":
                    self.assertEqual(row["ref"], "v" + version)
                    self.assertTrue((ROOT / row["path"]).is_file(), row)
                    if row["kind"] == "task":
                        self.assertIn(
                            'version: "' + version + '"', (ROOT / row["path"]).read_text()
                        )
        self.assertTrue((ROOT / "store/README.md").is_file())
