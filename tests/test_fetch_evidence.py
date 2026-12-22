"""Recompute the two Fetch results from the recorded per-start measurements."""

import statistics
import unittest

from support import ROOT, load

EVIDENCE = ROOT / "docs/evidence"


class FetchEvidence(unittest.TestCase):
    def test_same_model_and_seeds_at_both_reset_heights(self):
        plan = load(EVIDENCE / "fetch-01-plan.json")
        self.assertEqual(len(plan["seeds"]), 50)
        self.assertEqual(len(set(plan["seeds"])), 50)
        self.assertEqual(plan["max_steps"], 50)
        original = load(EVIDENCE / "fetch-01.json")
        raised = load(EVIDENCE / "fetch-01-lift.json")
        self.assertRegex(original["model_sha256"], r"^[0-9a-f]{64}$")
        self.assertEqual(original["model_sha256"], raised["model_sha256"])
        for trial, count in [(original, 50), (raised, 0)]:
            self.assertEqual(trial["task"], plan["env"])
            self.assertEqual(trial["already_in_target"], [])
            for arm, expected in [("policy", count), ("stationary", 0)]:
                rows = trial[arm]
                self.assertEqual([r["seed"] for r in rows], plan["seeds"])
                for row, ref in zip(rows, original["policy"], strict=True):
                    self.assertEqual(row["start_mm"], ref["start_mm"])
                    self.assertGreaterEqual(row["start_mm"], 50)
                    self.assertTrue(0 <= row["final_mm"] < float("inf"))
                    self.assertIs(row["success"], row["final_mm"] < 50)
                self.assertEqual(sum(r["success"] for r in rows), expected)
                self.assertEqual(trial["summary"][arm], expected)
            errors = [r["final_mm"] for r in trial["policy"]]
            self.assertEqual(
                trial["summary"]["median_error_mm"], round(statistics.median(errors), 3)
            )
            self.assertEqual(trial["summary"]["worst_error_mm"], max(errors))
