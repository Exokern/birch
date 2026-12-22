"""Check the public Fetch example against the earlier per-trial measurements."""

import hashlib
import json
import runpy
import unittest

from support import ROOT


class FetchExample(unittest.TestCase):
    def setUp(self):
        self.example = ROOT / "examples/fetch"
        self.api = runpy.run_path(str(self.example / "run.py"))
        self.reference = json.loads((ROOT / "docs/evidence/fetch-motion.json").read_bytes())

    def rows(self, key):
        data = self.reference
        for height, group in zip(data["heights_mm"], data["models"][key]["heights"], strict=True):
            for seed, r in zip(data["seeds"], group, strict=True):
                yield {
                    "height_mm": height,
                    "seed": seed,
                    "high": seed in data["high_goals"],
                    "start_mm": 120.0,
                    "end_mm": r[0],
                    "integrated_mm": r[0],
                    "held_steps": r[1],
                    "motion": ("outside" if r[2] or r[3] else "within_declared"),
                    "extra_pairs": r[4],
                    "zero_mm": 200.0,
                }

    def score(self, rows):
        return self.api["assess"](rows, self.reference)

    def test_receives_only_the_protocol_and_signal_channels_it_needs(self):
        p = self.api["protocol"](self.reference)
        self.assertEqual(set(p), {"posture", "seeds", "heights_mm", "high_goals"})
        self.assertEqual(len(set(p["seeds"])), 100)
        self.assertTrue(all(s >= 250 for s in p["seeds"]))
        self.assertEqual(len(p["high_goals"]), 51)
        self.assertEqual(set(p["heights_mm"]), {39.6, 56.1, 72.6, 105.6})

    def test_joint_failures_remain_visible_when_the_object_reaches_the_target(self):
        ok = self.score(list(self.rows("learned")))
        self.assertTrue(ok["accepted"])
        self.assertEqual(ok["passed"], 400)
        rejected = self.score(list(self.rows("previous")))
        self.assertEqual(rejected["passed"], 0)
        self.assertFalse(rejected["accepted"])

    def test_every_height_high_goal_and_control_counts(self):
        for what in (
            "missing",
            "order",
            "failed",
            "zero",
            "nonfinite",
            "invalid_range",
            "low_support",
        ):
            with self.subTest(what=what):
                rows = list(self.rows("learned"))
                if what == "missing":
                    rows.pop()
                elif what == "order":
                    rows[0] = rows[1]
                elif what == "zero":
                    rows[0]["zero_mm"] = 49
                elif what == "nonfinite":
                    rows[4]["end_mm"] = float("nan")
                elif what == "invalid_range":
                    rows[50]["motion"] = "unverified"
                elif what == "failed":
                    for row in [r for r in rows[:100] if r["high"]][:16]:
                        row["end_mm"] = 50.0
                else:
                    for row in rows[:21]:
                        row["held_steps"] = 19
                if what in {"missing", "order", "nonfinite"}:
                    with self.assertRaises(ValueError):
                        self.score(rows)
                else:
                    self.assertFalse(self.score(rows)["accepted"])

    def test_rebuilds_and_transferred_exports_use_the_same_400_trials(self):
        source = ROOT / "docs/evidence/fetch-motion.json"
        evidence = json.loads(source.with_name("fetch-rebuild.json").read_bytes())
        self.assertEqual(evidence["basis_sha256"], hashlib.sha256(source.read_bytes()).hexdigest())
        builds = evidence["builds"]
        self.assertNotEqual(builds["macos"]["model_sha256"], builds["ubuntu"]["model_sha256"])
        self.assertEqual(
            builds["macos"]["model_sha256"], self.reference["models"]["learned"]["onnx_sha256"]
        )
        for fit in builds.values():
            self.assertEqual(fit["frames"], 12100)
            self.assertEqual(len(set(fit["excluded"])), 8)
            self.assertLess(fit["max_export_error"], 1e-4)
        pairs = {}
        for run in evidence["replays"]:
            rows = [dict(zip(evidence["columns"], row, strict=True)) for row in run["rows"]]
            raw = (json.dumps(rows, allow_nan=False) + "\n").encode()
            self.assertEqual(hashlib.sha256(raw).hexdigest(), run["measurements_sha256"])
            summary = self.score(rows)
            self.assertTrue(summary["accepted"])
            self.assertEqual(summary["passed"], run["passed"])
            self.assertEqual(run["passed"], 400)
            self.assertEqual([g["high_passed"] for g in summary["groups"]], [51] * 4)
            self.assertLess(max(r["integrated_mm"] for r in rows), 5.753)
            key = run["trained_on"], run["tested_on"]
            self.assertNotIn(key, pairs)
            pairs[key] = rows
        self.assertEqual(set(pairs), {(x, y) for x in builds for y in builds})
        for host in builds:
            left = pairs["macos", host]
            right = pairs["ubuntu", host]
            for x, y in zip(left, right, strict=True):
                self.assertEqual(x["zero_mm"], y["zero_mm"])
                self.assertEqual(x["start_mm"], y["start_mm"])
                self.assertLess(abs(x["integrated_mm"] - y["integrated_mm"]), 0.0065)

    def test_second_endpoint_and_unexpected_contacts_change_the_verdict(self):
        rows = list(self.rows("learned"))
        rows[0]["integrated_mm"] = 50
        self.assertEqual(self.score(rows)["passed"], 399)
        rows[1]["extra_pairs"] = 1
        self.assertFalse(self.score(rows)["accepted"])
        rows[0]["start_mm"] = 49
        with self.assertRaises(ValueError):
            self.score(rows)
