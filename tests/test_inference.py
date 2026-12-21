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


class RecordingWindows(unittest.TestCase):
    def setUp(self):
        from types import SimpleNamespace

        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.meta = SimpleNamespace(
            total_frames=13,
            total_episodes=3,
            episodes={"dataset_from_index": [0, 4, 10], "dataset_to_index": [4, 10, 13]},
            get_data_file_path=lambda ep: Path("common.parquet"),
            get_video_file_path=lambda ep, key: Path(f"{key}-{ep}.mp4"),
            video_keys=["front", "wrist"],
        )
        (self.root / "common.parquet").write_bytes(b"parquet")
        for ep in (0, 2):
            for key in self.meta.video_keys:
                (self.root / self.meta.get_video_file_path(ep, key)).write_bytes(b"mp4")

    def select(self, rows):
        from exokern_birch.inference import episode_window

        return episode_window(self.root, self.meta, rows)

    def test_selects_only_needed_episodes_and_remaps_global_row_indices(self):
        self.assertEqual(self.select([10, 12]), ([2], [0, 2]))
        self.assertEqual(self.select([0, 3, 10, 11]), ([0, 2], [0, 3, 4, 5]))

    def test_names_missing_input_and_never_substitutes_another_episode(self):
        with self.assertRaisesRegex(ValueError, "episode 1.*front"):
            self.select([4])
        (self.root / "wrist-2.mp4").unlink()
        with self.assertRaisesRegex(ValueError, "episode 2.*wrist"):
            self.select([11])
        (self.root / "common.parquet").unlink()
        with self.assertRaisesRegex(ValueError, "episode 0.*data"):
            self.select([0])

    def test_balanced_windows_use_contiguous_centres_with_real_frame_numbers(self):
        from exokern_birch.inference import center_frames

        self.assertEqual(center_frames(self.meta, 2), [1, 2, 6, 7, 10, 11])
        self.assertEqual(center_frames(self.meta, 3), [0, 1, 2, 5, 6, 7, 10, 11, 12])
        for width in (0, 1, 4, 10_001):
            with self.assertRaises(ValueError):
                center_frames(self.meta, width)

    def test_inconsistent_or_uncovered_indices_do_not_wrap(self):
        for index in (-1, 13):
            with self.assertRaises(ValueError):
                self.select([index])
        self.meta.episodes["dataset_from_index"][-1] = 11
        with self.assertRaises(ValueError):
            self.select([10])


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

    def test_single_explicit_group_matches_recorded_order_for_policy_replay(self):
        for name in ("observation.state", "action"):
            self.info["features"][name]["names"] = {"motors": ["x", "y"]}
        original = json.dumps(self.info)
        binding = reconcile(self.mapping, self.config, self.info)
        self.assertEqual(binding["observation.state"], "observation.state")
        self.assertEqual(json.dumps(self.info), original)
        for field in ("action", "observation.state"):
            for invalid in (
                {"motors": ["y", "x"]},
                {"motors": ["x", "x"]},
                {"first": ["x"], "second": ["y"]},
                {"motors": "xy"},
                {"motors": []},
                {"motors": None},
                {"": ["x", "y"]},
                None,
            ):
                self.info = json.loads(original)
                self.info["features"][field]["names"] = invalid
                with self.subTest(field=field, invalid=invalid), self.assertRaises(ValueError):
                    reconcile(self.mapping, self.config, self.info)

    def test_synthetic_fallback_names_cannot_authorize_policy_inputs(self):
        self.mapping["state"]["names"] = ["observation.state.0", "observation.state.1"]
        del self.info["features"]["observation.state"]["names"]
        with self.assertRaises(ValueError):
            reconcile(self.mapping, self.config, self.info)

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

    def test_one_contiguous_pair_per_episode_from_public_recordings(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            model = Path(os.environ["PUSHT_MODELS"]) / "act_pusht"
            source = Path(os.environ["REPLAY_DATA"])
            n = load(source / "meta/info.json")["total_episodes"]
            args = (
                "infer",
                model,
                source,
                EX / "policy/pusht.json",
                out,
                "--frames-per-episode",
                2,
            )
            for extra in (("--frames", 4), ("--start", 1), ("--all-episodes",)):
                failed = invoke(*args, *extra)
                self.assertEqual(failed.returncode, 2)
                self.assertFalse(out.exists())
            run = invoke(*args)
            self.assertEqual(run.returncode, 0, run.stderr)
            proof = json.loads(run.stdout)
            self.assertEqual(proof["samples"], n * 2)
            self.assertEqual(proof["input_delivery"], "matched")
            trace = load(out / "trace.json")
            self.assertIn("center", trace["scope"])
            ids = [tuple(map(int, r["id"].split("/"))) for r in trace["samples"]]
            self.assertEqual(len(ids), n * 2)
            for j in range(n):
                one, two = ids[2 * j : 2 * j + 2]
                self.assertEqual(one[0], j)
                self.assertEqual(two, (j, one[1] + 1))
                self.assertGreater(one[1], 0)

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
