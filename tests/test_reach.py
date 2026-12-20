"""Kinematic pose witnesses are calculations, including when using vendor-supplied models."""

import json
import tempfile
import unittest
from importlib.util import find_spec
from math import pi
from pathlib import Path

from support import EX
from test_cli import invoke


@unittest.skipUnless(
    all(find_spec(name) for name in ("pinocchio", "defusedxml", "scipy")), "install [kinematics]"
)
class Reach(unittest.TestCase):
    def setUp(self):
        from exokern_birch import reach

        self.api = reach
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.arm = EX / "reach" / "arm.urdf"
        self.example = self.arm.read_text()
        self.profile = json.loads((EX / "reach" / "pose.json").read_bytes())

    def solve(self, text=None):
        inp = self.root / "target.json"
        inp.write_text(json.dumps(self.profile))
        source = self.root / "model.urdf"
        source.write_text(text or self.example)
        return self.api.solve(source, inp)

    def test_tool_offset_changes_the_result_even_at_an_identical_endpoint(self):
        result = self.solve()
        self.assertEqual(result["status"], "witness")
        self.assertAlmostEqual(result["configuration"]["yaw"]["value"], pi / 2, places=6)
        self.assertAlmostEqual(result["configuration"]["slide"]["value"], 0.1, places=6)
        self.assertEqual(result["configuration"]["slide"]["unit"], "m")
        self.assertEqual(result["collision_check"], "unverified")
        self.assertLess(result["cross_check_m"], 1e-8)
        self.profile["tool"]["xyz_m"] = [0.0, 0.0, 0.0]
        outside = self.solve()
        self.assertEqual(outside["status"], "not_found")
        self.assertAlmostEqual(outside["position_error_m"], 0.05, places=5)

    def test_orientation_is_a_separate_requirement_and_may_be_explicitly_free(self):
        self.profile["tool"]["xyzw"] = [0, 0, 1, 0]
        self.assertEqual(self.solve()["status"], "not_found")
        self.profile["target"]["xyzw"] = None
        self.profile.pop("orientation_tolerance_rad")
        self.assertEqual(self.solve()["status"], "witness")

    def test_limited_software_range_and_named_seed_are_respected(self):
        text = self.example.replace(
            'upper="0.15" effort="1" velocity="1"/>',
            'upper="0.15" effort="1" velocity="1"/><safety_controller soft_lower_limit="0" soft_upper_limit="0.05" k_velocity="1"/>',
        )
        self.assertEqual(self.solve(text)["status"], "not_found")
        self.profile["seed"] = {"slide": 0.02, "yaw": pi / 2}
        self.assertEqual(self.solve()["status"], "witness")
        self.profile["seed"]["slide"] = 50
        with self.assertRaises(ValueError):
            self.solve()

    def test_incorrect_model_and_frames_are_rejected_instead_of_guessed(self):
        for bad in [
            self.example.replace("prismatic", "continuous"),
            self.example.replace('upper="0.15"', ""),
            self.example.replace('<axis xyz="1 0 0"/>', '<mimic joint="yaw"/>'),
            self.example.replace("1 0 0", "0 0 0"),
            self.example.replace('lower="0"', 'lower="nan"'),
            self.example.replace("<robot name=", "<!DOCTYPE robot><robot name="),
        ]:
            with self.assertRaises(ValueError):
                self.solve(bad)
        for key, value in [
            ("tip", "BASE"),
            ("base", "flange"),
            ("tool", {"xyz_m": [0, 0, 0], "xyzw": [1, 2, 3, 4]}),
            ("position_tolerance_m", 0.0),
            ("orientation_tolerance_rad", None),
        ]:
            previous = self.profile[key]
            self.profile[key] = value
            with self.assertRaises(ValueError):
                self.solve()
            self.profile[key] = previous

    def test_installed_cli_is_reproducible_and_never_authorizes_motion(self):
        result = invoke("reach", self.arm, EX / "reach" / "pose.json")
        self.assertEqual(result.returncode, 0, result.stderr)
        r = json.loads(result.stdout)
        self.assertEqual(r["basis"], "calculation")
        self.assertEqual(r["hardware"], "unverified")
        self.assertEqual(r["authority"], "none")
        self.assertEqual(self.solve()["configuration"], r["configuration"])
