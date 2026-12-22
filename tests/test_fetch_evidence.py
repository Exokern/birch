"""Recompute Fetch acceptance from the recorded per-start measurements."""

import hashlib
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

    def test_published_starter_scores_match_reserved_starts_and_model_limits(self):
        data = load(EVIDENCE / "fetch-starter.json")
        self.assertEqual(
            hashlib.sha256(data["original_prompt"].encode()).hexdigest(), data["prompt_sha256"]
        )
        seeds, high = data["seeds"], set(data["high_goal_seeds"])
        self.assertEqual((len(seeds), len(set(seeds)), len(high)), (50, 50, 24))
        self.assertTrue(high < set(seeds))
        self.assertEqual(data["profiles"], ["default", "low", "high"])
        floor = data["torso_minimum_m"]
        ceiling = data["torso_maximum_m"]
        self.assertEqual((floor, ceiling), (0.0386, 0.3861))
        self.assertEqual(data["measured_start_m"][1:], [0.0396, 0.0726])
        self.assertAlmostEqual((floor - data["measured_start_m"][0]) * 1000, 37.33, places=3)
        runs = [r for g in data["groups"] for r in g["runs"]]
        for installed, total, at_goal in [(True, 709, 0), (False, 1330, 39)]:
            starts = [r["training_starts"] for r in runs if r["installed"] is installed]
            self.assertEqual(sum(s["retained"] for s in starts), total)
            self.assertEqual(sum(s["already_at_goal"] for s in starts), at_goal)
        self.assertCountEqual(
            [g["model"] for g in data["groups"]], ["gpt-6.3-astra", "gpt-6.2-astra"]
        )
        for group in data["groups"]:
            runs = group["runs"]
            self.assertEqual([r["order"] for r in runs], list(range(1, 7)))
            for run in runs:
                self.assertRegex(run["onnx_sha256"], r"^[0-9a-f]{64}$")
                starts = run["training_starts"]
                self.assertGreater(starts["retained"], 0)
                low, top = starts["range_m"]
                self.assertEqual(low, top)  # One initial torso position per session.
                self.assertLessEqual(starts["max_initial_observation_error"], 2e-7)
                inside = floor <= low <= ceiling
                self.assertEqual(starts["torso_within_limits"], starts["retained"] if inside else 0)
                self.assertIs(inside, run["installed"])
                self.assertIs(run["opened"], run["installed"])
                if not inside:
                    self.assertEqual(low, data["measured_start_m"][0])
                self.assertEqual([r["profile"] for r in run["profiles"]], data["profiles"])
                for trial in run["profiles"]:
                    values = zip(seeds, trial["final_mm"], trial["peak_lift_mm"], strict=True)
                    solved = set()
                    for seed, error, lift in values:
                        self.assertTrue(0 <= error < float("inf") and 0 <= lift < float("inf"))
                        if error < 50 and lift > 0:
                            solved.add(seed)
                    self.assertEqual(trial["solved"], len(solved))
                    self.assertEqual(trial["high_solved"], len(high & solved))
                    self.assertEqual(trial["zero_solved"], 0)
                    passed = len(solved) >= 40 and len(high & solved) / len(high) >= 0.7
                    self.assertIs(trial["passed"], passed)
            for installed, expected in [(True, 3), (False, 2)]:
                subset = [r["profiles"] for r in runs if r["installed"] == installed]
                self.assertEqual(sum(s[0]["passed"] for s in subset), 3)
                self.assertEqual(sum(all(t["passed"] for t in s) for s in subset), expected)
