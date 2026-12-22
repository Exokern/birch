"""Off-host CPU replay must stand on its own and fail closed on changed inputs."""

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from exokern_birch import cli, vqbet
from exokern_birch import vqbet_target as target


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Target(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        self.model, self.data, self.out = base / "model", base / "private replay", base / "target"
        self.model.mkdir()
        self.data.mkdir()
        self.actions = np.array([[8, 1], [2, 3], [4, 5]], dtype="<f4")
        self.actual = self.actions.copy()
        np.save(
            self.data / "inputs.npy",
            np.array([(0, 0), (0, 1), (1, 0)], [("episode", "i8"), ("frame", "i8")]),
        )
        np.save(self.data / "actions.npy", self.actions)
        graph, runner = self.model / "policy.pt2", self.model / "deploy.py"
        graph.write_bytes(b"fixture, never deserialized")
        runner.write_bytes(b"fixture, never executed")
        meta = {
            "policy": "vqbet",
            "torch": "2.15.0",
            "artifact_sha256": digest(graph),
            "deploy_sha256": digest(runner),
            "contract": {"action": {"names": ["slide", "turn"], "units": ["mm", "rad"]}},
        }
        manifest = self.model / "manifest.json"
        manifest.write_text(json.dumps(meta))
        self.source = {
            "status": "exact_replay",
            "frames": 3,
            "episodes": 2,
            "manifest_sha256": digest(manifest),
            "inputs_sha256": digest(self.data / "inputs.npy"),
            "actions_sha256": hashlib.sha256(self.actions.tobytes()).hexdigest(),
        }
        self.check = vqbet.save_check(self.data, self.source, [0.125, 0.0])
        self.proof = self.check["sha256"]
        self.runtime = {"torch": "2.15.0+cpu", "numpy": np.__version__}

    def fake_replay(self, command, **kwargs):
        self.assertEqual(command[0], sys.executable)
        self.assertEqual(command[1:3], ["-I", "-B"])
        runner, proof, inputs, dest = command[3:]
        self.assertEqual(Path(runner).name, "deploy.py")
        self.assertEqual(Path(inputs), self.data / "inputs.npy")
        new = Path(runner).with_name("manifest.json")
        self.assertEqual(proof, digest(new))
        self.assertEqual(json.loads(new.read_bytes())["torch"], self.runtime["torch"])
        np.save(dest, self.actual)
        return subprocess.CompletedProcess(command, 0, stdout=json.dumps(self.runtime), stderr="")

    def run_check(self, replay=None):
        with (
            patch.object(target, "version", return_value=self.runtime["torch"]),
            patch.object(target.subprocess, "run", side_effect=replay or self.fake_replay),
        ):
            return target.verify(self.data, self.model, self.out, self.proof)

    def test_passes_at_the_limit_and_keeps_private_files_out_of_the_model(self):
        self.actual[0, 0] += 0.125
        result = self.run_check()
        self.assertEqual(result["status"], "within_tolerance")
        self.assertEqual(result["max_abs_error"], [0.125, 0.0])
        self.assertEqual(result["outside_tolerance"], 0)
        self.assertEqual(result["identical_frames"], 2)
        self.assertEqual(result["axes"], ["slide", "turn"])
        self.assertEqual(result["units"], ["mm", "rad"])
        self.assertEqual(result["authority"], "none")
        self.assertEqual(result["hardware"], "unverified")
        self.assertEqual(self.source["manifest_sha256"], digest(self.model / "manifest.json"))
        self.assertEqual(result["manifest_sha256"], digest(self.out / "manifest.json"))
        self.assertNotEqual(result["manifest_sha256"], self.source["manifest_sha256"])
        self.assertEqual(result, json.loads((self.out / "verification.json").read_bytes()))
        self.assertEqual(
            {p.name for p in self.out.iterdir()},
            {".gitignore", "deploy.py", "manifest.json", "policy.pt2", "verification.json"},
        )
        for name in ("deploy.py", "policy.pt2"):
            self.assertEqual(digest(self.out / name), digest(self.model / name))
        with self.assertRaises(ValueError):
            self.run_check()

    def test_single_late_mismatch_cannot_publish_a_target(self):
        self.actual[2, 1] += 0.0001
        result = self.run_check()
        self.assertEqual(result["status"], "outside_tolerance")
        self.assertEqual(result["outside_tolerance"], 1)
        self.assertEqual(
            result["first_failure"],
            {
                "episode": 1,
                "frame": 0,
                "axis": "turn",
                "unit": "rad",
                "limit": 0.0,
                "absolute_error": float(self.actual[2, 1]) - float(self.actions[2, 1]),
            },
        )
        self.assertFalse(self.out.exists())

    def test_target_runner_must_finish_before_the_model_is_copied(self):
        def failed(command, **kwargs):
            return subprocess.CompletedProcess(command, 1, stderr="no valid independent runtime")

        with self.assertRaisesRegex(ValueError, "no valid independent runtime"):
            self.run_check(failed)
        self.assertFalse(self.out.exists())
        self.out = self.data / "target"
        with self.assertRaisesRegex(ValueError, "separate"):
            self.run_check(failed)
        self.assertFalse(self.out.exists())

    def test_wrong_files_and_other_builds_are_rejected_before_model_execution(self):
        def never(*args, **kwargs):
            self.fail("runner started before preflight")

        for path in (
            self.data / "check.py",
            self.data / "check.json",
            self.data / "inputs.npy",
            self.data / "actions.npy",
            self.model / "manifest.json",
            self.model / "deploy.py",
            self.model / "policy.pt2",
        ):
            with self.subTest(name=path.name):
                original = path.read_bytes()
                path.write_bytes(original + b"x")
                with self.assertRaises(ValueError):
                    self.run_check(never)
                path.write_bytes(original)
        for bad in ("2.16.0+cpu", "2.15.0+cu128", "2.15.0.dev0", "2.15.0+cpu+cpu"):
            self.runtime["torch"] = bad
            with self.assertRaisesRegex(ValueError, "version|build"):
                self.run_check(never)
        self.assertFalse(self.out.exists())

    def test_change_during_replay_or_invalid_prediction_cannot_publish_a_target(self):
        for damaged in (
            self.actions[:2],
            self.actions[:, :1],
            self.actions.astype("f8"),
            self.actions * np.inf,
        ):
            self.actual = damaged
            with self.assertRaises(ValueError):
                self.run_check()
            self.assertFalse(self.out.exists())
        self.actual = self.actions

        def change(command, **kw):
            result = self.fake_replay(command, **kw)
            Path(command[-2]).write_bytes(b"changed")
            return result

        with self.assertRaises(ValueError):
            self.run_check(change)
        self.assertFalse(self.out.exists())

    def test_export_command_keeps_recordings_ephemeral_by_default(self):
        args = cli.arguments(
            [
                "export-vqbet",
                "weights",
                "map",
                "out",
                "--verify-on",
                "data",
                "--runtime-python",
                "cpu",
            ]
        )
        self.assertIsNone(args.save_replay)
        self.assertIsNone(args.max_error)

    def test_private_replay_requires_both_explicit_options_and_distinct_locations(self):
        for path, limits in (
            (None, [0, 0]),
            (self.out, None),
            (self.out, [1]),
            (self.out, [1, -1]),
            (self.out, [1, float("inf")]),
            (self.model, [1, 1]),
            (self.model / "data", [1, 1]),
        ):
            with self.subTest(path=path, limits=limits), self.assertRaises(ValueError):
                vqbet.check_options(self.model, path, limits, 2)
        vqbet.check_options(self.model, None, None, 2)
        vqbet.check_options(self.model, self.out, [1, 0], 2)
