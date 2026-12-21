"""Independent object acceptance in contact simulation, including the release counterexample."""

import importlib.util
import unittest

from support import ROOT

from exokern_birch.streams import Profile, capture_info


class Provenance(unittest.TestCase):
    def test_demo_describes_the_instrument_and_independent_result(self):
        root = ROOT / "src" / "exokern_birch" / "assets"
        info = capture_info(root / "demo.mcap", Profile.load(root / "demo.json"))
        self.assertEqual(info["origin"], "simulation")
        self.assertTrue(info["engine"].startswith("MuJoCo"))
        self.assertIn("source_id", info)
        self.assertTrue(info["transfer"]["stable_on_fixture"])
        self.assertTrue(info["transfer"]["opposing_contact"])


@unittest.skipUnless(importlib.util.find_spec("mujoco"), "requires the simulation extra")
class Simulation(unittest.TestCase):
    def test_endpoint_alone_cannot_establish_transfer(self):
        from simulation import render

        successful = render.check()
        self.assertTrue(successful["reached"], successful)
        self.assertTrue(successful["opposing_contact"])
        self.assertTrue(successful["stable_on_fixture"])
        self.assertGreater(successful["lift_m"], 0.12)
        missed = render.check(intervention="miss")
        self.assertTrue(missed["reached"])
        self.assertFalse(missed["stable_on_fixture"])
        self.assertFalse(missed["opposing_contact"])
        dropped = render.check(intervention="early_release")
        self.assertTrue(dropped["opposing_contact"])
        self.assertTrue(dropped["reached"])
        self.assertFalse(dropped["stable_on_fixture"])

    def test_yaw_and_position_variants_are_real_simulator_inputs(self):
        from simulation import render

        poses = set()
        for position in ["center", "rear-left", "rear-right"]:
            for orientation in ["straight", "angled"]:
                trial = render.check(position=position, orientation=orientation)
                self.assertTrue(trial["stable_on_fixture"], trial)
                poses.add(tuple(trial["initial_xy_yaw"]))
        self.assertEqual(len(poses), 6)

    def test_renderer_failure_cannot_leave_a_partial_recording(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch

        from exokern_birch import scara

        with TemporaryDirectory() as d:
            recording = Path(d) / "take.mcap"
            with (
                patch.object(
                    scara.mujoco, "Renderer", side_effect=RuntimeError("no graphic context")
                ),
                self.assertRaisesRegex(RuntimeError, "no graphic context"),
            ):
                scara.render(recording)
            self.assertFalse(recording.exists())
            self.assertFalse(list(Path(d).iterdir()))
            recording.write_bytes(b"earlier")
            with self.assertRaises(FileExistsError):
                scara.render(recording)
            self.assertEqual(recording.read_bytes(), b"earlier")
