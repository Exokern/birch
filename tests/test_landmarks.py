"""Static 3D landmarks and held-out moving points separate geometry from timing."""

import json
import tempfile
import unittest
from copy import deepcopy
from importlib.util import find_spec
from pathlib import Path

import numpy as np
from support import EX
from test_cli import invoke


@unittest.skipUnless(find_spec("scipy"), "install [kinematics] or [baseline]")
class Landmarks(unittest.TestCase):
    def setUp(self):
        from exokern_birch import landmarks

        self.api = landmarks
        self.path = EX / "camera" / "landmarks.json"
        self.case = json.loads(self.path.read_bytes())
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.target = Path(d.name) / "points.json"

    def measure(self):
        self.target.write_text(json.dumps(self.case))
        return self.api.evaluate(self.target)

    def test_geometry_and_timing_have_different_controls(self):
        proc = invoke("landmarks", self.path)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        r = json.loads(proc.stdout)
        self.assertEqual(r["geometry"]["status"], "candidate_supported")
        self.assertAlmostEqual(r["geometry"]["current_test_max_m"], 0.006)
        np.testing.assert_allclose(r["geometry"]["candidate"]["xyz_m"], [0, -0.006, 0], atol=1e-8)
        self.assertEqual(r["motion"]["status"], "possible_time_offset")
        self.assertAlmostEqual(r["motion"]["offset_s"], 0.020)
        self.assertEqual(r["clock_alignment"], "unverified")
        self.assertEqual(r["authority"], "none")

    def test_keep_good_existing_rotation_and_report_unavailable_motion(self):
        self.case.pop("motion")
        self.case["current"] = {"xyz_m": [0, 0, 0], "xyzw": [0.0, 0.0, 2**-0.5, 2**-0.5]}
        for p in self.case["static"]:
            x, y, z = p["target_m"]
            p["source_m"] = [y, -x, z]
        out = self.measure()
        self.assertEqual(out["geometry"]["status"], "retain_current")
        self.assertLess(out["geometry"]["candidate_test_max_m"], 1e-8)
        self.assertEqual(out["motion"]["status"], "unverified")

    def test_fit_cannot_hide_a_bad_holdout_duplicate_or_different_units(self):
        pts = self.case["static"]
        first = deepcopy(self.case)
        pts[-1]["target_m"][1] += 0.02
        self.assertEqual(self.measure()["geometry"]["status"], "unresolved")
        self.assertEqual(self.measure()["motion"]["status"], "unverified")
        self.case = first
        for pt in self.case["static"]:
            pt["source_m"] = [x * 1000 for x in pt["source_m"]]
        self.assertEqual(self.measure()["geometry"]["status"], "unresolved")
        self.case["static"][-1]["source_m"] = self.case["static"][0]["source_m"]
        with self.assertRaises(ValueError):
            self.measure()

    def test_collinear_or_one_direction_only_is_inconclusive(self):
        self.case["motion"].pop(1)
        self.assertEqual(self.measure()["motion"]["status"], "ambiguous")
        for i, p in enumerate(self.case["static"]):
            p["source_m"] = [i * 0.01, 0, 0]
        self.assertEqual(self.measure()["geometry"]["status"], "ambiguous")

    def test_heldout_motion_must_support_the_same_offset(self):
        self.case["motion"][-1]["target_m"][1] += 0.02
        r = self.measure()
        self.assertEqual(r["geometry"]["status"], "candidate_supported")
        self.assertEqual(r["motion"]["status"], "unexplained")
