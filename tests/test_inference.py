"""Use recorded LeRobot features, explicit semantics and the upstream prediction path."""

import json
import os
import tempfile
import unittest
from pathlib import Path

from exokern_birch.robot_policy_deployment.scripts import edge
from support import EX, load
from test_cli import invoke

from exokern_birch.inference import reconcile


class ModelMapping(unittest.TestCase):
    def setUp(self):
        self.mapping = load(EX / "policy/pusht.json")
        self.info = {
            "fps": 10,
            "robot_type": "PushT · Gymnasium",
            "features": {
                "observation.state": {"dtype": "float32", "shape": [2], "names": ["x", "y"]},
                "action": {"dtype": "float32", "shape": [2], "names": ["x", "y"]},
                "observation.images.overview": {"dtype": "image", "shape": [96, 96, 3]},
            },
        }
        self.config = {
            "n_action_steps": 100,
            "input_features": {
                "observation.state": {"type": "STATE", "shape": [2]},
                "observation.image": {"type": "VISUAL", "shape": [3, 96, 96]},
            },
            "output_features": {"action": {"type": "ACTION", "shape": [2]}},
        }

    def test_maps_only_declared_and_compatible_inputs(self):
        result = reconcile(self.mapping, self.config, self.info)
        self.assertEqual(result["observation.image"], "observation.images.overview")

    def test_no_implicit_rename_or_resize(self):
        for action in (
            "axis",
            "target",
            "input",
            "image",
            "clock",
            "missing",
            "channel",
            "robot",
            "steps",
            "other",
            "bad",
        ):
            self.setUp()
            info = self.info
            if action == "axis":
                info["features"]["observation.state"]["names"].reverse()
            if action == "target":
                info["features"]["action"]["names"].reverse()
            if action == "input":
                self.config["input_features"]["observation.state"]["shape"] = [4]
            if action == "image":
                info["features"]["observation.images.overview"]["shape"] = [92, 96, 3]
            if action == "clock":
                info["fps"] = 30
            if action == "missing":
                self.mapping["images"] = {}
            if action == "channel":
                self.mapping["images"]["observation.image"] = "wrist"
            if action == "robot":
                info["robot_type"] = "someone else"
            if action == "steps":
                self.config["n_action_steps"] = 51
            if action == "other":
                self.config["input_features"]["observation.environment_state"] = {
                    "type": "ENV",
                    "shape": [2],
                }
            if action == "bad":
                self.mapping["state"]["units"] = []
            with self.subTest(action=action), self.assertRaises(ValueError):
                reconcile(self.mapping, self.config, self.info)

    def test_missing_files_fail_without_trying_other_sources(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "out"
            r = invoke("infer", td, td, EX / "policy/pusht.json", out)
            self.assertEqual(r.returncode, 2)
            self.assertIn("checkpoint", r.stderr)
            self.assertFalse(out.exists())


@unittest.skipUnless(
    os.getenv("REPLAY_DATA") and os.getenv("PUSHT_MODELS"),
    "local PushT weights and matching recordings",
)
class LocalReplay(unittest.TestCase):
    def test_public_act_safetensors_to_replay_and_input_audit(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            model = Path(os.environ["PUSHT_MODELS"]) / "act_pusht"
            out = root / "new"
            result = invoke(
                "infer",
                model,
                os.environ["REPLAY_DATA"],
                EX / "policy/pusht.json",
                out,
                "--frames",
                3,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            result = json.loads(result.stdout)
            self.assertEqual(result["samples"], 3)
            self.assertEqual(result["authority"], "none")
            trace = load(out / "trace.json")
            edge.validate(trace)
            self.assertEqual(len(trace["samples"][0]["actions"]), 100)
            audit = invoke("robot-check", out / "requirements.json", out / "capture.json")
            self.assertEqual(audit.returncode, 0, audit.stderr)
            self.assertEqual(json.loads(audit.stdout)["capabilities"]["inference"], "matched")
            self.assertEqual(json.loads(audit.stdout)["basis"], "replay")
            self.assertLess(max(abs(v) for v in trace["samples"][0]["actions"][0]), 600)

    def test_multi_episode_replay_resets_and_separates_clock_audits(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            model = Path(os.environ["PUSHT_MODELS"]) / "act_pusht"
            dataset = Path(os.environ["REPLAY_DATA"])
            info = load(dataset / "meta" / "info.json")
            r = invoke("infer", model, dataset, EX / "policy/pusht.json", out, "--all-episodes")
            self.assertEqual(r.returncode, 0, r.stderr)
            summary = json.loads(r.stdout)
            self.assertEqual(summary["samples"], info["total_frames"])
            self.assertEqual(summary["episodes"], info["total_episodes"])
            self.assertEqual(summary["input_delivery"], "matched")
            captures = list((out / "episodes").glob("*/capture.json"))
            self.assertEqual(len(captures), info["total_episodes"])
            self.assertEqual(len({load(f)["session"] for f in captures}), len(captures))
            self.assertFalse((out / "inputs").exists())
