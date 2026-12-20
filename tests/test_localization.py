import json
import tempfile
import unittest
from pathlib import Path

from support import EX, load, run

D = EX / "localization"


class Localization(unittest.TestCase):
    def evaluate(self, case, check=True):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "drives.json"
            p.write_text(json.dumps(case))
            r = run("fit", p, check=check)
            return r["result"] if check else r

    def test_time_vs_yaw_on_unseen_runs(self):
        r = run("fit", D / "turns.json")["result"]
        self.assertEqual(r["status"], "time_offset")
        self.assertAlmostEqual(r["estimate"]["offset_s"], 0.08, delta=0.001)
        self.assertLess(r["holdout_max_rad"], 0.001)
        self.assertGreater(r["baseline_max_rad"], 0.06)
        r = run("fit", D / "pose.json")["result"]
        self.assertEqual(r["status"], "yaw_offset")
        self.assertAlmostEqual(r["estimate"]["yaw_rad"], 0.02, delta=0.001)

    def test_insufficient_excitation_abstains(self):
        r = run("fit", D / "ambiguous.json")["result"]
        self.assertEqual(r["status"], "ambiguous")
        self.assertIsNone(r["estimate"])

    def test_mixed_error_with_negative_delay(self):
        data = load(D / "turns.json")
        for row in data["runs"]:
            row["bearing_error_rad"] = 0.04 - 0.17 * row["omega_rad_s"]
        r = self.evaluate(data)
        self.assertEqual(r["status"], "combined")
        self.assertAlmostEqual(r["estimate"]["offset_s"], -0.17)
        self.assertAlmostEqual(r["estimate"]["yaw_rad"], 0.04)

    def test_a_single_large_residual_invalidates_the_fit_without_refitting(self):
        data = load(D / "turns.json")
        good = self.evaluate(data)
        data["runs"][-1]["bearing_error_rad"] = 0.3
        r = self.evaluate(data)
        self.assertEqual(r["status"], "holdout_failed")
        self.assertEqual(r["estimate"], good["estimate"])

    def test_no_leakage_by_drive_id(self):
        data = load(D / "turns.json")
        data["runs"][-1]["id"] = "stationary"
        p = self.evaluate(data, check=False)
        self.assertEqual(p.returncode, 2)
        self.assertIn("drive", p.stderr)

    def test_no_diagnosis_without_holdout(self):
        data = load(D / "turns.json")
        data["runs"] = data["runs"][:-2]
        self.assertEqual(self.evaluate(data)["status"], "unverified")

    def test_no_change_when_already_within_tolerance(self):
        data = load(D / "turns.json")
        for row in data["runs"]:
            row["bearing_error_rad"] = 0.0003
        self.assertEqual(self.evaluate(data)["status"], "within_tolerance")

    def test_non_linear_residual_does_not_support_single_cause(self):
        data = load(D / "turns.json")
        for row in data["runs"]:
            row["bearing_error_rad"] = abs(row["omega_rad_s"]) * 0.06
        self.assertEqual(self.evaluate(data)["status"], "unexplained")
