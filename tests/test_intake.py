"""Offline import lets a user or a host review a take without starting a browser."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from lab_support import profile_dict, recording
from test_cli import invoke
from test_observe import line

from exokern_birch.curation import audit
from exokern_birch.streams import Profile, samples


class Intake(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.data = base / "source.jsonl"
        self.data.write_bytes(b"".join(line(item) for item in recording()))
        self.profile = base / "profile.json"
        self.profile.write_text(
            json.dumps(dict(profile_dict(), method="simulation", coverage={"zone": ["A", "B"]}))
        )
        self.project = base / "test"
        self.path = base / "new.mcap"
        self.call("project", "init", self.project, "--id", "example", "--goal", "check", "--demo")

    def call(self, *args):
        proc = invoke(*args)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)

    def ingest(self):
        return self.call("import-lines", self.profile, self.data, self.path, "--source-id", "first")

    def test_import_inspect_and_review_preserve_data_and_original_identity(self):
        result = self.ingest()
        status = self.call("inspect", self.path)
        self.assertEqual(status["audit"], result["audit"])
        self.assertEqual(status["profile"]["method"], "simulation")
        self.assertEqual(status["sha256"], result["sha256"])
        self.assertEqual(list(samples(self.path, Profile.load(self.profile))), list(recording()))
        args = (
            "review",
            self.project,
            self.path,
            "--decision",
            "keep",
            "--tag",
            "zone=B",
            "--note",
            "checked",
        )
        self.assertNotEqual(invoke(*args, "--sha256", "0" * 64).returncode, 0)
        self.assertFalse((self.project / "evidence/episodes").exists())
        take = self.call(*args, "--sha256", result["sha256"])
        self.assertEqual(take["tags"], {"zone": "B"})
        self.assertEqual(take["source_id"], "first")
        self.assertEqual(take["original_sha256"], result["sha256"])
        self.assertEqual(take["origin"], "simulation")
        self.assertEqual(audit(self.project)["selected"], ["000001"])
        self.call(*args, "--sha256", result["sha256"])
        self.assertEqual(audit(self.project)["selected"], ["000001"])
        self.assertEqual(self.call("inspect", self.path), status)

    def test_bad_source_does_not_create_or_replace_a_capture(self):
        self.data.write_bytes(b'{"stream":"run"}\n')
        args = ("import-lines", self.profile, self.data, self.path, "--source-id", "operator")
        self.assertEqual(invoke(*args).returncode, 2)
        self.assertFalse(self.path.exists())
        self.path.write_bytes(b"old")
        self.assertEqual(invoke(*args).returncode, 2)
        self.assertEqual(self.path.read_bytes(), b"old")

    def test_bad_decision_does_not_create_an_episode_or_assume_real_hardware(self):
        result = self.ingest()
        cmds = (
            "review",
            self.project,
            self.path,
            "--decision",
            "keep",
            "--sha256",
            result["sha256"],
        )
        for tags in (["none"], ["zone=C"], ["zone=B", "zone=A"]):
            self.assertEqual(invoke(*cmds, *(f"--tag={v}" for v in tags)).returncode, 2)
        self.assertFalse(list((self.project / "evidence").glob("episodes/*")))
        other = self.path.parent / "real"
        self.call("project", "init", other, "--id", "example", "--goal", "monitor")
        self.assertEqual(
            invoke(
                "review", other, self.path, "--decision", "failed", "--sha256", result["sha256"]
            ).returncode,
            2,
        )
