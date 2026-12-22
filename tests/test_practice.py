"""A complete simulation with original episodes, independent labels and unseen transfers."""

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from exokern_birch.skill.scripts import project
from support import SKILL

from exokern_birch.curation import audit


@unittest.skipUnless(importlib.util.find_spec("mujoco"), "requires the simulation extra")
class Practice(unittest.TestCase):
    def test_learn_and_replay_without_an_oracle_or_hardware(self):
        from exokern_birch import practice, scara

        with tempfile.TemporaryDirectory() as name:
            dest = Path(name) / "lab"
            result = practice.run(dest, lang="de")
            self.assertEqual(result["hardware"], "unverified")
            self.assertEqual(result["basis"], "simulation")
            self.assertEqual(result["authority"], "none")
            self.assertEqual(result["episodes"], 20)
            self.assertEqual(result["selected"], 18)
            self.assertIn("Simulierte Ablage", (dest / "REPORT.md").read_text(encoding="utf8"))
            self.assertEqual(result["negative_controls"]["miss"]["stable_on_fixture"], False)
            self.assertTrue(result["negative_controls"]["early_release"]["reached"])
            self.assertEqual(
                result["negative_controls"]["early_release"]["stable_on_fixture"], False
            )
            self.assertEqual(result["exclusions"]["outcome_failed"], 2)
            self.assertEqual(result["exclusions"]["missing_grip_close"], 1)
            self.assertFalse(
                set(map(tuple, result["fit_poses"])) & set(map(tuple, result["test_poses"]))
            )
            self.assertGreaterEqual(len(result["test_poses"]), 6)
            counts = result["successes"]
            self.assertGreater(counts["regression"], counts["nearest"])
            self.assertEqual(counts["reference"], len(result["test_poses"]))
            report = audit(dest)
            self.assertEqual(len(report["selected"]), 18)
            meta, events, _ = project.read(dest)
            self.assertTrue(meta["demo"])
            self.assertEqual(events[-1]["trial"]["basis"], "simulation")
            with np.load(dest / "evidence/model.npz", allow_pickle=False) as params:
                self.assertIn("weights", params.files)
            with self.assertRaises((ValueError, FileExistsError)):
                practice.run(dest)
            # The learned model must be able to run the task without querying the demonstrator.
            with patch.object(
                scara, "waypoints", side_effect=AssertionError("oracle used during evaluation")
            ):
                checked = practice.verify(dest)
                with patch.object(
                    scara, "render", return_value=(None, {"stable_on_fixture": True})
                ) as render:
                    practice.render_trial(dest, Path(name) / "trial.mcap", 1, "regression")
                    kwargs = render.call_args.kwargs
                    self.assertEqual(kwargs["trajectory"].shape, (4751, 6))
                    self.assertEqual(kwargs["pose"], result["test_poses"][0])
                    self.assertEqual(kwargs["purpose"], "evaluation")
                with self.assertRaisesRegex(ValueError, "trial"):
                    practice.render_trial(dest, Path(name) / "bad.mcap", 0, "nearest")
            self.assertTrue(checked["matches_run"])
            self.assertEqual(checked["successes"]["regression"], counts["regression"])
            # Change only the observation. Both procedures must face the same stationary part.
            pose = practice.physical(practice.TEST[0])
            with patch.object(
                scara, "render", return_value=(None, {"stable_on_fixture": False})
            ) as renderer:
                practice.render_trial(
                    dest, Path(name) / "miss.mcap", 1, "regression", offset_mm=[0.0, 6.0]
                )
                self.assertEqual(renderer.call_args.kwargs["pose"], pose)
                self.assertFalse(
                    np.allclose(kwargs["trajectory"], renderer.call_args.kwargs["trajectory"])
                )
                self.assertEqual(renderer.call_args.kwargs["purpose"], "evaluation")
            with self.assertRaisesRegex(ValueError, "offset"):
                practice.render_trial(
                    dest, Path(name) / "large.mcap", 1, "nearest", offset_mm=[6000.0, 0.0]
                )
            # Reopen from the portable skill. Reading a report alone cannot validate its inputs.
            self.check_saved_run(dest, result)
            with (dest / "evidence/model.npz").open("ab") as fp:
                fp.write(b"changed")
            with self.assertRaisesRegex(ValueError, "model"):
                practice.verify(dest)

    def check_saved_run(self, dest, result):
        from exokern_birch import practice

        def resume(*flags):
            return subprocess.check_output(
                [
                    sys.executable,
                    "-I",
                    str(SKILL / "scripts/project.py"),
                    "status",
                    str(dest),
                    *flags,
                ],
                text=True,
            )

        def stale():
            state = json.loads(resume())
            self.assertEqual(state["authority"], "none")
            return {t["file"]: t["review"] for t in state["trials"] if t["status"] == "stale"}

        baseline = resume("--history")
        self.assertEqual(stale(), {})
        episode = result["takes"][0]
        folder = f"evidence/episodes/{episode}"
        decision = f"{folder}/decision.json"
        outcome = f"evidence/outcomes/{episode}.json"
        report = "evidence/practice.json"
        for name, expected in (
            ("evidence/model.npz", {report}),
            (f"{folder}/capture.mcap", {decision, outcome, report}),
            (f"{folder}/review.json", {decision, outcome, report}),
            (decision, {decision, outcome, report}),
            (outcome, {outcome, report}),
            (report, {report}),
        ):
            with self.subTest(file=name):
                path = dest / name
                original = path.read_bytes()
                try:
                    if name.endswith(".npz"):
                        with np.load(path, allow_pickle=False) as data:
                            weights = data["weights"].copy()
                        weights[0, :] *= 0.97
                        np.savez(path, weights=weights)
                    elif name.endswith(".mcap"):
                        other = dest / "evidence/episodes" / result["takes"][2]
                        path.write_bytes((other / "capture.mcap").read_bytes())
                    else:
                        path.unlink()
                    affected = stale()
                    self.assertEqual(set(affected), expected)
                    self.assertTrue(all(affected.values()))
                    with self.assertRaises(ValueError):
                        practice.verify(dest)
                    if name.endswith(".mcap"):
                        self.assertIn(episode, resume("--markdown"))
                finally:
                    path.write_bytes(original)
        (dest / "notes.txt").write_text("Review later")
        self.assertEqual(resume("--history"), baseline)

    def test_outside_training_workspace_requires_new_demonstrations(self):
        from exokern_birch import practice

        with self.assertRaisesRegex(ValueError, "outside"):
            practice.features((0.4, 0.4, 0))

    def test_placement_can_fail_under_y_bias_while_the_tool_reaches_the_target(self):
        from exokern_birch import practice, scara

        pose = practice.physical(practice.TEST[0])
        for offset, expected in (([0.0, 0.0], True), ([0.0, 6.0], False)):
            perceived = practice.perceived(pose, offset)
            traj = practice.reference_path(perceived)
            trial = scara.experiment(pose=pose, trajectory=traj)
            self.assertEqual(trial["initial_xy_yaw"], pose)
            self.assertTrue(trial["reached"])
            self.assertEqual(trial["stable_on_fixture"], expected)
