"""Skills are reviewed and staged by revision. Robot tasks have a separate shelf."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from portable import invoke
from support import SKILL

SCRIPT = "birch-robotics-engineer/scripts/catalog.py"


class Catalog(unittest.TestCase):
    def test_default_is_local_and_filters_robot_tasks(self):
        r = invoke(SCRIPT, options=("search", "simulation"))
        self.assertTrue(all(m["kind"] == "engineering" for m in r["matches"]))
        self.assertIn("robium-ai/simulation", [m["id"] for m in r["matches"]])
        self.assertFalse(r["contacted_github"])
        self.assertEqual(r["authority"], "none")
        self.assertFalse(invoke(SCRIPT, options=("search", "cable-insertion"))["matches"])
        tasks = invoke(SCRIPT, options=("search", "insertion", "--kind", "task"))["matches"]
        self.assertIn("NVIDIA/isaac-cable-insertion-policy-training", [m["id"] for m in tasks])
        self.assertIn("Exokern/variant-latch", [m["id"] for m in tasks])

    def test_vendor_collision_requires_namespace(self):
        data = invoke(SCRIPT, options=("search", "runpod"))
        ids = {r["id"] for r in data["matches"]}
        self.assertTrue({"robium-ai/runpod", "runpod/runpod"} <= ids)
        self.assertEqual(invoke(SCRIPT, options=("show", "runpod"), check=False).returncode, 2)
        for key in ("robium-ai/runpod", "runpod/runpod"):
            out = invoke(SCRIPT, options=("show", key, "--agent", "claude-code"))
            self.assertEqual(out["id"], key)
            self.assertIn(out["ref"], out["preview"][4])
            self.assertIn("claude-code", out["install_after_review"])
            self.assertNotIn("--force", out["install_after_review"])

    def test_github_preview_uses_short_name_and_install_uses_full_path(self):
        r = invoke(SCRIPT, options=("show", "robium-ai/simulation"))
        self.assertEqual(r["preview"][4], "simulation@" + r["ref"])
        self.assertEqual(r["install_after_review"][4], "skills/simulation@" + r["ref"])
        r = invoke(SCRIPT, options=("show", "brevdev/brev-cli", "--agent", "codex"))
        self.assertIn("--allow-hidden-dirs", r["preview"])
        self.assertIn("project", r["install_after_review"])
        self.assertEqual(r["status"], "review_required")

    def test_external_sources_are_exact_and_local_skills_are_tagged(self):
        r = invoke(SCRIPT, options=("search", "--kind", "all"))
        self.assertEqual(len({m["id"] for m in r["matches"]}), len(r["matches"]))
        self.assertGreaterEqual(len(r["matches"]), 34)
        for m in r["matches"]:
            if m["repo"] != "Exokern/birch":
                self.assertRegex(m["ref"], "^[0-9a-f]{40}$")
                self.assertIn(m["ref"], m["url"])
            else:
                self.assertTrue(m["ref"].startswith("v"))
                self.assertTrue((SKILL.parents[1] / m["path"]).is_file())

    def test_staging_never_overwrites_or_installs_in_agent_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            for p in (
                Path(tmp),
                Path(tmp) / ".agents" / "skills",
                Path(tmp) / ".claude" / "skills",
            ):
                r = invoke(SCRIPT, options=("stage", "robium-ai/simulation", p), check=False)
                self.assertEqual(r.returncode, 2)
                self.assertIn("review directory", r.stderr)
            self.assertFalse(list(Path(tmp).iterdir()))

    def test_outside_search_is_unreviewed_and_cannot_be_staged(self):
        from exokern_birch.skill.scripts import catalog

        response = [
            {"skillName": "new", "repo": "a/b", "path": "skills/new/SKILL.md", "description": "new"}
        ]
        with patch.object(catalog, "github", return_value=json.dumps(response)) as gh:
            out = catalog.search("new", "engineering", True)
        self.assertIn("--json", gh.call_args.args[0])
        self.assertEqual(out["github"][0]["status"], "unreviewed")
        with self.assertRaises(ValueError):
            catalog.show("a/new", "codex")

    def test_localized_search_and_no_unchecked_installation_claim(self):
        e = invoke(SCRIPT, options=("search", "einstecken", "--kind", "task"))
        self.assertEqual(len(e["matches"]), 3)
        self.assertNotIn("installed", e)
        self.assertEqual(e["installation"], "unchecked")
        for term in (
            "Lernen",
            "Simulation",
            "Greifen",
            "Kalibrierung",
            "Kamera",
            "Bereitstellung",
            "Fehlerdiagnose",
        ):
            with self.subTest(term=term):
                self.assertTrue(
                    invoke(SCRIPT, options=("search", term, "--kind", "all"))["matches"]
                )

    def check_staged_revision(self, key, revision, *, expected, extra=""):
        from exokern_birch.skill.scripts import catalog

        spec = catalog.show(key, "universal")
        path = spec["path"].removesuffix("/SKILL.md")

        def install(args):
            self.assertEqual(args[2], path + "@" + spec["ref"])
            folder = Path(args[args.index("--dir") + 1]) / key.split("/")[1]
            folder.mkdir()
            (folder / "SKILL.md").write_text(
                "---\nmetadata:\n"
                f"    github-path: {path}\n"
                f"    github-ref: {revision}\n"
                f"    github-repo: https://github.com/{spec['repo']}\n"
                f"{extra}---\n# Example\n",
                encoding="utf-8",
            )

        with tempfile.TemporaryDirectory() as tmp, patch.object(catalog, "github", install):
            dest = Path(tmp) / "review"
            if expected:
                result = catalog.stage(key, dest)
                self.assertEqual(result["status"], "review_required")
                self.assertEqual(result["source"], spec["url"])
                self.assertEqual(result["files"], 1)
                self.assertTrue((dest / "REVIEW.json").is_file())
            else:
                with self.assertRaisesRegex(ValueError, "source metadata"):
                    catalog.stage(key, dest)
                self.assertFalse(list(Path(tmp).iterdir()))

    def test_github_cli_qualified_release_tag_works_for_each_bundled_skill(self):
        from exokern_birch.skill.scripts import catalog

        keys = [
            k
            for k, s in catalog.records().items()
            if s["repo"] == "Exokern/birch" and s["status"] == "review_required"
        ]
        self.assertEqual(len(keys), 4)
        for key in keys:
            tag = catalog.show(key, "universal")["ref"]
            for revision in (tag, "refs/tags/" + tag):
                with self.subTest(key=key, revision=revision):
                    self.check_staged_revision(key, revision, expected=True)

    def test_staging_rejects_branches_wrong_tags_and_conflicting_metadata(self):
        from exokern_birch.skill.scripts import catalog

        key = "Exokern/robot-check"
        tag = catalog.show(key, "universal")["ref"]
        for revision in ("refs/heads/" + tag, "refs/tags/v0.0.0", tag + "-extra"):
            with self.subTest(revision=revision):
                self.check_staged_revision(key, revision, expected=False)
        self.check_staged_revision(key, tag, expected=False, extra="    github-ref: other\n")
        self.check_staged_revision(
            key, tag, expected=False, extra="    github-path: skills/other\n"
        )

    def test_external_skill_still_requires_an_exact_commit(self):
        from exokern_birch.skill.scripts import catalog

        key = "robium-ai/simulation"
        sha = catalog.show(key, "universal")["ref"]
        self.check_staged_revision(key, sha, expected=True)
        for revision in ("refs/tags/" + sha, sha[:8], "main"):
            with self.subTest(revision=revision):
                self.check_staged_revision(key, revision, expected=False)
