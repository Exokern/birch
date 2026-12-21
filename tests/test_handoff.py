"""External handoff must keep exactly the bytes reviewed, scoped to one project."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from portable import invoke

SCRIPT = "birch-robotics-engineer/scripts/catalog.py"


class Handoff(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.project = self.base / "project"
        (self.project / ".git").mkdir(parents=True)
        (self.project / ".git/HEAD").write_text("ref: refs/heads/main")
        self.review = self.base / "review"
        self.folder = self.review / "hf-cli"
        self.folder.mkdir(parents=True)
        self.spec = invoke(SCRIPT, options=["show", "huggingface/hf-cli"])
        self.skill = self.folder / "SKILL.md"
        self.skill.write_text(
            "---\nname: hf-cli\nmetadata:\n    github-path: skills/hf-cli\n    github-ref: "
            + self.spec["ref"]
            + "\n    github-repo: https://github.com/huggingface/skills\n---\nRead the local CLI help.\n"
        )
        (self.folder / "examples").mkdir()
        (self.folder / "examples/demo.txt").write_text("offline")
        self.manifest = self.review / "REVIEW.json"
        self.seal()

    def seal(self):
        files = {
            p.relative_to(self.folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in self.folder.rglob("*")
            if p.is_file()
        }
        self.manifest.write_text(
            json.dumps(
                {
                    "source": self.spec["url"],
                    "sha256": files,
                    "authority": "none",
                    "status": "review_required",
                }
            )
        )

    def run_cli(self, *extra, check=True):
        return invoke(
            SCRIPT,
            options=["activate", self.review, "--project", self.project, *extra],
            check=check,
        )

    def test_default_is_plan_offline_then_copy_reviewed_bytes_only(self):
        plan = self.run_cli("--agent", "codex")
        self.assertEqual(plan["status"], "review_required")
        self.assertFalse((self.project / ".agents").exists())
        self.assertEqual(
            self.run_cli(
                "--agent", "claude-code", "--approve", plan["sha256"], check=False
            ).returncode,
            2,
        )
        done = self.run_cli("--agent", "codex", "--approve", plan["sha256"])
        self.assertEqual(done["status"], "copied")
        self.assertEqual(done["execution"], "unverified")
        dest = self.project / ".agents/skills/hf-cli"
        self.assertEqual((dest / "SKILL.md").read_bytes(), self.skill.read_bytes())
        self.assertEqual((dest / "examples/demo.txt").read_text(), "offline")
        self.assertEqual(self.run_cli("--approve", plan["sha256"], check=False).returncode, 2)

    def test_changes_to_instructions_or_manifest_invalidate_approval(self):
        plan = self.run_cli()
        self.skill.write_text(self.skill.read_text() + "New behavior")
        self.assertEqual(self.run_cli(check=False).returncode, 2)
        self.seal()
        self.assertEqual(self.run_cli("--approve", plan["sha256"], check=False).returncode, 2)
        self.assertFalse((self.project / ".agents").exists())

    def test_reject_symlink_project_path_unreviewed_extras_and_source_mismatch(self):
        (self.project / ".agents").symlink_to(self.base, target_is_directory=True)
        self.assertEqual(self.run_cli(check=False).returncode, 2)
        (self.folder / "unseen").write_text("extra")
        self.assertEqual(self.run_cli("--agent", "claude-code", check=False).returncode, 2)
        self.skill.write_text(self.skill.read_text().replace(self.spec["ref"], "a" * 40))
        self.seal()
        self.assertEqual(self.run_cli("--agent", "claude-code", check=False).returncode, 2)
        self.assertFalse((self.base / "skills").exists())

    def test_unlisted_candidate_requires_full_commit_valid_path_and_separate_review(self):
        from exokern_birch.skill.scripts import catalog

        ref = "b" * 40

        def retrieve(args):
            dest = Path(args[args.index("--dir") + 1]) / "sample"
            dest.mkdir()
            self.assertIn("plugins/a/skills/sample@" + ref, args)
            (dest / "SKILL.md").write_text(
                "---\nname: sample\nmetadata:\n    github-path: plugins/a/skills/sample\n    github-ref: "
                + ref
                + "\n    github-repo: https://github.com/team/demo\n---\nReview only.\n"
            )

        with patch.object(catalog, "github", side_effect=retrieve) as gh:
            target = self.base / "outside"
            for repo, path, rev in [
                ("-bad/name", "skills/sample", ref),
                ("team/demo", "../skills/sample", ref),
                ("team/demo", "skills/sample", "main"),
                ("team/demo", "skills/sample@main", ref),
            ]:
                with self.assertRaises(ValueError):
                    catalog.candidate(repo, path, rev, target)
            gh.assert_not_called()
            staged = catalog.candidate("team/demo", "plugins/a/skills/sample", ref, target)
            self.assertEqual(staged["status"], "review_required")
            plan = invoke(SCRIPT, options=["activate", target, "--project", self.project])
            self.assertEqual(plan["catalogued"], False)
            self.assertFalse((self.project / ".agents").exists())

    def test_audit_reports_local_versions_and_detects_drift(self):
        self.skill.write_text(self.skill.read_text() + "Generated with `huggingface_hub v2.8.0`.\n")
        self.seal()
        self.run_cli("--approve", self.run_cli()["sha256"])
        args = ["audit", self.review, "--project", self.project]
        result = invoke(SCRIPT, options=args)
        self.assertEqual(result["status"], "files_match")
        self.assertEqual(result["compatibility"]["reference_version"], "2.8.0")
        self.assertEqual(result["compatibility"]["status"], "unavailable")
        self.assertEqual(result["execution"], "unverified")
        (self.project / ".agents/skills/hf-cli/EXTRA").write_text("extra")
        self.assertEqual(invoke(SCRIPT, options=args, check=False).returncode, 2)

    def test_version_drift_does_not_become_a_broken_command(self):
        from exokern_birch.skill.scripts import catalog

        version = "Generated with `huggingface_hub v2.8.0`."
        for local, status in [("1.33.0", "different"), ("2.8.0", "same")]:
            with patch.object(catalog.metadata, "version", return_value=local):
                self.assertEqual(catalog.compatibility(self.spec["url"], version)["status"], status)
