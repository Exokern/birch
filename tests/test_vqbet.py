"""A sampled policy must keep its observations, pending actions and RNG across calls."""

import hashlib
import json
import os
import runpy
import statistics
import subprocess
import sys
import tempfile
import unittest
import zipfile
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

import numpy as np
from exokern_birch.robot_policy_deployment.scripts import edge

from exokern_birch import vqbet, vqbet_replay

ROOT = Path(__file__).resolve().parents[1]
MAP = ROOT / "examples/policy/vqbet-pusht.json"
STATE, CAMERA, VIEW = "observation.state", "observation.image", "observation.images.overview"


class Mapping(unittest.TestCase):
    def setUp(self):
        self.c = edge.read(MAP)
        self.cfg = {
            "type": "vqbet",
            "n_obs_steps": 5,
            "action_chunk_size": 5,
            "n_action_pred_token": 3,
            "input_features": {
                STATE: {"type": "STATE", "shape": [2]},
                CAMERA: {"type": "VISUAL", "shape": [3, 96, 96]},
            },
            "output_features": {"action": {"type": "ACTION", "shape": [2]}},
        }
        xy = {"dtype": "float32", "shape": [2], "names": ["x", "y"]}
        self.info = {
            "robot_type": self.c["robot"],
            "fps": 10,
            "features": {STATE: xy, "action": xy, VIEW: {"dtype": "image", "shape": [96, 96, 3]}},
        }

    def test_temporal_and_camera_contract(self):
        self.assertEqual(vqbet.mapping(self.c, self.cfg, self.info), {STATE: STATE, CAMERA: VIEW})
        for change in (
            {"history": 4},
            {"history": 5.0},
            {"steps": 1},
            {"fps": 15},
            {"images": {CAMERA: "other"}},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                vqbet.mapping(self.c | change, self.cfg, self.info)
        for change in (
            {"type": "act"},
            {"action_chunk_size": True},
            {"n_action_pred_token": 0},
            {"input_features": {STATE: self.cfg["input_features"][STATE]}},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                vqbet.mapping(self.c, self.cfg | change, self.info)

    def test_gaps_are_not_silently_played_as_uninterrupted_history(self):
        vqbet.check_frame(7, 0, 7, 10, 0.7, 1e-4)
        vqbet.check_frame(8, 8, 0, 10, 0.0, 1e-4)
        for f, t in ((6, 0.7), (7, 0.8), (7, float("nan"))):
            with self.subTest(frame=f, time=t), self.assertRaises(ValueError):
                vqbet.check_frame(7, 0, f, 10, t, 1e-4)

    def test_one_changed_decision_fails_the_transfer(self):
        actual = np.zeros((10, 2), dtype=np.float32)
        expected = actual.copy()
        actual[-1, 1] = np.nextafter(np.float32(0), np.float32(1))
        with self.assertRaisesRegex(ValueError, "frame 9"):
            vqbet.compare(expected, actual)
        with self.assertRaises(ValueError):
            vqbet.compare(expected, actual[:-1])
        actual[0] = np.nan
        with self.assertRaises(ValueError):
            vqbet.compare(actual, actual)
        with self.assertRaises(ValueError):
            vqbet.compare(expected[:0], expected[:0])

    def test_training_interpreter_cannot_certify_itself(self):
        with self.assertRaisesRegex(ValueError, "separate"):
            vqbet.preflight(Path(sys.executable))

    def test_stale_files_never_reach_torch_load(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "manifest.json"
            path.write_text("{}")
            with (
                patch.object(vqbet_replay, "__file__", str(path.parent / "deploy.py")),
                self.assertRaisesRegex(ValueError, "manifest"),
            ):
                vqbet_replay.Replay("0" * 64)


class SimulationReport(unittest.TestCase):
    def test_distinguish_trajectory_change_from_different_task_result(self):
        checker = runpy.run_path(str(ROOT / "examples/policy/check_vqbet.py"))
        rows = edge.read(ROOT / "docs/evidence/vqbet-pusht.json")["repeat"]["native"]["rows"][:2]
        compare = checker["compare_rows"]
        self.assertEqual(
            compare(rows, rows), {"matched": True, "changed_outcomes": [], "differences": []}
        )
        same_goal = dict(rows[0], steps=rows[0]["steps"] + 1)
        changed_goal = dict(rows[1], success=not rows[1]["success"])
        report = compare(rows, [same_goal, changed_goal])
        self.assertFalse(report["matched"])
        self.assertEqual(report["changed_outcomes"], [rows[1]["seed"]])
        self.assertEqual(
            report["differences"][0],
            {
                "seed": rows[0]["seed"],
                "fields": ["steps"],
                "reference": {"steps": rows[0]["steps"]},
            },
        )
        with self.assertRaises(ValueError):
            compare(rows, rows[::-1])
        with self.assertRaises(ValueError):
            compare(rows, rows[:1])


class Evidence(unittest.TestCase):
    def test_cpu_handoff_keeps_each_target_distinct_from_the_source(self):
        root = ROOT / "docs/evidence"
        data = edge.read(root / "vqbet-cpu.json")
        prior = edge.read(root / "vqbet-pusht.json")
        agents = edge.read(root / "vqbet-agents.json")
        self.assertEqual(data["source"]["model"], prior["model"])
        self.assertEqual(data["source"]["inputs_sha256"], prior["replay"]["inputs_sha256"])
        replay = data["replay"]
        forward, back = replay["mac_to_linux"], replay["linux_to_mac"]
        self.assertEqual(forward["reference_actions_sha256"], prior["replay"]["actions_sha256"])
        for a, b in ((forward, back), (back, forward)):
            self.assertEqual(a["reference_actions_sha256"], b["actions_sha256"])
            self.assertEqual((a["frames"], a["episodes"], a["identical_frames"]), (1611, 9, 407))
            self.assertEqual(a["max_error"], [0.001, 0.001])
            self.assertTrue(0 < max(a["max_abs_error"]) <= 0.001)
            self.assertEqual(a["outside_tolerance"], 0)
        failure = replay["zero_mac_to_linux"]
        self.assertEqual(failure["actions_sha256"], forward["actions_sha256"])
        self.assertEqual(failure["max_error"], [0, 0])
        self.assertEqual(failure["outside_tolerance"], 1611 - forward["identical_frames"])
        self.assertNotIn("manifest_sha256", failure)
        self.assertEqual(replay["zero_mac_to_mac"]["identical_frames"], 1611)
        sim = data["simulation"]
        used = set(agents["groups"]["new"]["seeds"]) | set(prior["development"]["seeds"])
        used.update(row["seed"] for row in prior["repeat"]["native"]["rows"])
        self.assertEqual(len(set(sim["seeds"])), 36)
        self.assertTrue(used.isdisjoint(sim["seeds"]))
        for platform, steps in (("mac", 8889), ("linux", 8899)):
            report = sim[platform]
            rows = report["rows"]
            self.assertEqual([v["seed"] for v in rows], sim["seeds"])
            self.assertEqual(sum(v["steps"] for v in rows), steps)
            self.assertEqual(sum(v["peak"] > 0.95 for v in rows), 13)
            self.assertTrue(all((v["peak"] > 0.95) == v["success"] for v in rows))
            self.assertLessEqual(report["stationary_max_peak"], 0.95)
            raw = json.dumps(rows, sort_keys=True, separators=(",", ":")).encode()
            for name in ("native", "local_export", "incoming_export"):
                self.assertEqual(report[f"{name}_sha256"], hashlib.sha256(raw).hexdigest())
        for field, count in sim["different_starts_by_field"].items():
            pairs = zip(sim["mac"]["rows"], sim["linux"]["rows"], strict=True)
            self.assertEqual(sum(a[field] != b[field] for a, b in pairs), count)
        self.assertEqual(sim["different_starts_by_field"]["success"], 0)
        self.assertEqual(sim["different_starts_by_field"]["steps"], 1)

    def test_agent_replays_use_the_published_actions_and_fresh_observations(self):
        evidence = ROOT / "docs/evidence"
        prior = edge.read(evidence / "vqbet-pusht.json")
        trial = edge.read(evidence / "vqbet-agents.json")
        self.assertEqual(trial["method"]["revision"], prior["model"]["revision"])
        self.assertEqual(trial["method"]["weights_sha256"], prior["model"]["weights_sha256"])
        self.assertEqual(
            hashlib.sha256(trial["prompt"].encode()).hexdigest(), trial["prompt_sha256"]
        )
        groups = trial["groups"]
        self.assertEqual(
            groups["recording"]["reference_xy_sha256"], prior["replay"]["actions_sha256"]
        )
        used = set(prior["development"]["seeds"])
        used.update(row["seed"] for row in prior["repeat"]["native"]["rows"])
        self.assertTrue(used.isdisjoint(groups["new"]["seeds"]))
        self.assertEqual(len(set(groups["new"]["seeds"])), 8)
        self.assertNotEqual(
            groups["repeat"]["reference_xy_sha256"], groups["reseed"]["reference_xy_sha256"]
        )
        for name, count in (("recording", 1611), ("new", 1932), ("repeat", 31), ("reseed", 31)):
            self.assertEqual(sum(groups[name]["lengths"]), count)
            self.assertEqual(groups[name]["frames"], count)

        runs = trial["runs"]
        self.assertEqual([r["order"] for r in runs], list(range(1, 7)))
        for enabled, key in ((False, "control"), (True, "project_skill")):
            arm = [r for r in runs if r["skill"] is enabled]
            self.assertEqual([r["pair"] for r in arm], [1, 2, 3])
            self.assertEqual(sum(r["complete"] for r in arm), trial[key]["complete"])
            times = [r["elapsed_s"] for r in arm if r["pair"] in trial["passing_pairs"]]
            self.assertEqual(times, trial[key]["elapsed_in_passing_pairs_s"])
            self.assertEqual(statistics.median(times), trial[key]["paired_median_s"])
        self.assertEqual(trial["passing_pairs"], [1, 2, 3])
        for run in runs:
            self.assertTrue(run["complete"])
            self.assertEqual(run["opened_skill"], run["skill"])
            expected = "birch export-vqbet" if run["skill"] else "custom TorchScript trace"
            self.assertEqual(run["method"], expected)
            self.assertEqual(run["human_followups"], 0)
            self.assertTrue(run["verified_by_agent"])
            self.assertEqual(run["isolated_exit"], 0)
            self.assertTrue(run["normal_exit"] and run["original_inputs_unchanged"])
            self.assertGreater(run["elapsed_s"], 0)
            self.assertLessEqual(run["elapsed_s"], trial["method"]["limit_s"])
            for name, group in groups.items():
                check = run["checks"][name]
                self.assertEqual(check["outside_tolerance"], 0)
                self.assertEqual(check["identical_xy"], group["frames"])
                self.assertEqual(check["max_pixel_error_xy"], [0.0, 0.0])
                self.assertEqual(check["xy_sha256"], group["reference_xy_sha256"])

    def test_reserved_results_include_every_failure_and_match_the_source(self):
        evidence = edge.read(ROOT / "docs/evidence/vqbet-pusht.json")
        source = edge.read(ROOT / "src/exokern_birch/assets/pusht.json")["vqbet_pusht"]
        self.assertEqual(evidence["model"]["revision"], source["revision"])
        self.assertEqual(
            evidence["model"]["weights_sha256"], source["files"]["model.safetensors"][0]
        )
        self.assertEqual(evidence["replay"]["status"], "exact_replay")
        self.assertEqual(evidence["replay"]["frames"], 1611)
        self.assertEqual(evidence["replay"]["episodes"], 9)
        self.assertEqual(evidence["replay"]["source_sha256"], evidence["transfer"]["source_sha256"])
        replay = evidence["repeat"]
        self.assertEqual(replay["native"]["rows"], replay["export"]["rows"])
        seeds = [8929157 + 631 * i for i in range(36)]
        self.assertFalse(set(seeds).intersection(evidence["development"]["seeds"]))
        for key, successes, steps in (
            ("native", 18, 8357),
            ("export", 18, 8357),
            ("stationary", 0, 10800),
        ):
            run = replay[key]
            self.assertEqual([r["seed"] for r in run["rows"]], seeds)
            self.assertEqual(sum(r["steps"] for r in run["rows"]), steps)
            self.assertEqual(sum(r["peak"] > 0.95 for r in run["rows"]), successes)
            self.assertEqual((run["steps"], run["successes"]), (steps, successes))
            for r in run["rows"]:
                self.assertEqual(r["success"], r["peak"] > 0.95)
                self.assertTrue(1 <= r["steps"] <= 300)
                self.assertRegex(r["actions"], r"^[0-9a-f]{64}$")
                self.assertRegex(r["observations"], r"^[0-9a-f]{64}$")


@unittest.skipUnless(find_spec("torch"), "optional PyTorch")
class History(unittest.TestCase):
    def setUp(self):
        import torch

        self.calls = []

        def model(states, frames):
            self.calls.append((states.clone(), frames.clone(), frames.is_contiguous()))
            return torch.rand(2, 2) + states[-1]

        self.policy = vqbet_replay.Replay.__new__(vqbet_replay.Replay)
        self.policy.model = model
        self.policy.contract = edge.read(MAP) | {"history": 3, "steps": 2}
        self.policy.shape = [3, 2, 4]
        self.policy.reset(91)

    def step(self, i):
        return self.policy.predict(
            i, np.full(2, i, dtype=np.float32), {VIEW: np.full((2, 4, 3), i, dtype=np.uint8)}
        )

    def test_every_observation_counts_and_reset_is_repeatable(self):
        import torch

        initial = torch.get_rng_state().clone()
        first = self.step(0)
        self.step(1)
        self.step(2)
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(self.calls[0][0][:, 0].tolist(), [0, 0, 0])
        self.assertEqual(self.calls[1][0][:, 0].tolist(), [0, 1, 2])
        self.assertEqual(self.calls[1][1][:, 0, 0, 0].tolist(), [0, 1, 2])
        self.assertTrue(self.calls[1][2])
        self.assertTrue(torch.equal(initial, torch.get_rng_state()))
        torch.rand(5)
        self.policy.reset(91)
        self.assertEqual(self.step(0).tobytes(), first.tobytes())
        self.policy.reset(92)
        self.assertNotEqual(self.step(0).tobytes(), first.tobytes())

    def test_missing_observation_cannot_drain_stale_commands(self):
        for wrong in ({}, {VIEW: np.zeros((2, 4, 3), dtype=float)}):
            self.policy.reset(1)
            self.step(0)
            with self.assertRaises(ValueError):
                self.policy.predict(1, np.ones(2, np.float32), wrong)
            with self.assertRaisesRegex(ValueError, "reset"):
                self.step(1)
        self.policy.reset(1)
        self.step(0)
        with self.assertRaisesRegex(ValueError, "frame"):
            self.step(2)
        with self.assertRaisesRegex(ValueError, "reset"):
            self.step(1)


@unittest.skipUnless(
    all(os.environ.get(k) for k in ("PUSHT_MODELS", "REPLAY_DATA", "VQ_RUNTIME_PYTHON")),
    "local VQ-BeT checkpoint, replay and isolated CPU interpreter",
)
class Transfer(unittest.TestCase):
    def test_native_and_isolated_match_on_every_recorded_frame(self):
        checkpoint = Path(os.environ["PUSHT_MODELS"]) / "vqbet_pusht"
        data = Path(os.environ["REPLAY_DATA"])
        self.assertEqual(edge.inspect(checkpoint)["status"], "unsupported")
        self.assertEqual(edge.inspect(checkpoint, family="vqbet")["status"], "layout_present")
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "model"
            private = Path(tmp) / "private observations"
            cpu = os.environ["VQ_RUNTIME_PYTHON"]
            res = json.loads(
                subprocess.check_output(
                    [
                        sys.executable,
                        "-m",
                        "exokern_birch",
                        "export-vqbet",
                        checkpoint,
                        MAP,
                        out,
                        "--verify-on",
                        data,
                        "--runtime-python",
                        cpu,
                        "--save-replay",
                        private,
                        "--max-error",
                        "0",
                        "0",
                    ]
                )
            )
            info = edge.read(data / "meta/info.json")
            self.assertEqual(res["frames"], info["total_frames"])
            self.assertEqual(res["episodes"], info["total_episodes"])
            self.assertEqual(res["status"], "exact_replay")
            self.assertEqual(res["authority"], "none")
            self.assertEqual(
                res["manifest_sha256"],
                hashlib.sha256((out / "manifest.json").read_bytes()).hexdigest(),
            )
            self.assertEqual(
                {p.name for p in out.iterdir()},
                {".gitignore", "policy.pt2", "manifest.json", "deploy.py", "verification.json"},
            )
            check = res["target_check"]
            script = private / "check.py"
            self.assertEqual(check["script_sha256"], edge.digest(script))
            target = Path(tmp) / "checked target"
            report = json.loads(
                subprocess.check_output(
                    [cpu, "-I", "-B", script, out, target, "--sha256", check["sha256"]]
                )
            )
            self.assertEqual(report["status"], "within_tolerance")
            self.assertEqual(report["identical_frames"], res["frames"])
            self.assertEqual(report["actions_sha256"], res["actions_sha256"])
            self.assertEqual(report["manifest_sha256"], edge.digest(target / "manifest.json"))
            self.assertEqual(report, edge.read(target / "verification.json"))
            self.assertEqual({p.name for p in out.iterdir()}, {p.name for p in target.iterdir()})
            with zipfile.ZipFile(out / "policy.pt2") as archive:
                for name in archive.namelist():
                    payload = archive.read(name)
                    for p in (str(Path.home()), sys.prefix, str(ROOT), tmp):
                        self.assertFalse(p.encode() in payload, name)
            with patch.object(vqbet_replay, "__file__", str(out / "deploy.py")):
                (out / "policy.pt2").write_bytes(b"changed")
                with self.assertRaisesRegex(ValueError, "policy"):
                    vqbet_replay.Replay(res["manifest_sha256"])
