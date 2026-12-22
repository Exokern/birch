"""Recompute Fetch acceptance from the recorded per-start measurements."""

import hashlib
import statistics
import unittest

from support import ROOT, load

EVIDENCE = ROOT / "docs/evidence"


class FetchEvidence(unittest.TestCase):
    def test_joint_sampling_matches_the_saved_motion_check(self):
        path = EVIDENCE / "fetch-motion.json"
        data = load(path)
        audit = load(EVIDENCE / "fetch-sampling.json")
        self.assertEqual(audit["source_sha256"], hashlib.sha256(path.read_bytes()).hexdigest())
        self.assertEqual(set(audit["checked"]), set(data["models"]))
        counts = {}
        for name, records in audit["checked"].items():
            rows = [r for group in data["models"][name]["heights"] for r in group]
            traces = []
            for field in ("end", "actions", "dense"):
                groups = records[field]
                self.assertEqual(list(map(len, groups)), [100] * 4)
                self.assertLessEqual(set("".join(groups)), set("01"))
                traces.append([int(x) for x in "".join(groups)])
            end, commands, steps = traces
            self.assertEqual(steps, [int(row[2] > 0 or row[3] > 0) for row in rows])
            for a, b, c in zip(end, commands, steps, strict=True):
                self.assertLessEqual(a, b)
                self.assertLessEqual(b, c)
            counts[name] = tuple(map(sum, traces))
        self.assertEqual(
            counts,
            {
                "initial": (177, 400, 400),
                "previous": (0, 400, 400),
                "learned": (0, 0, 0),
                "final": (0, 0, 0),
                "idle": (400, 400, 400),
            },
        )
        coarse = audit["previous_command_peak_mm"]
        dense = [row[2] for group in data["models"]["previous"]["heights"] for row in group]
        self.assertTrue(all(0 < a <= b for a, b in zip(coarse, dense, strict=True)))
        self.assertEqual([round(max(x), 3) for x in (coarse, dense)], [1.722, 6.853])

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

    def test_lift_matches_contact_samples_without_rescoring_agent_sessions(self):
        data = load(EVIDENCE / "fetch-contact.json")
        self.assertEqual((data["samples"], data["period_ms"]), (1000, 2))
        self.assertEqual(data["required_consecutive"], 20)
        self.assertEqual(
            set(data["sources"]),
            {"fetch-01-plan.json", "fetch-01.json", "fetch-01-lift.json", "fetch-starter.json"},
        )
        for name, digest in data["sources"].items():
            self.assertEqual(hashlib.sha256((EVIDENCE / name).read_bytes()).hexdigest(), digest)

        def mask(edges):
            # Half-open intervals, in chronological order.
            self.assertEqual(edges, sorted(set(edges)))
            self.assertTrue(all(type(n) is int and 0 <= n <= 1000 for n in edges))
            return sum(
                ((1 << end) - (1 << start))
                for start, end in zip(edges[::2], edges[1::2], strict=True)
            )

        def counts(batch, seeds, solved):
            self.assertEqual([row[0] for row in batch], seeds)
            accepted = set()
            for seed, gap, free, left, right, table in batch:
                clear, contact = mask(free), mask(table)
                self.assertFalse(clear & contact)
                held = clear & mask(left) & mask(right)
                duration = max(map(len, bin(held)[2:].split("0")))
                if seed in solved:
                    if duration >= data["required_consecutive"]:
                        accepted.add(seed)
                    else:
                        rejected.append((seed, gap, contact.bit_count(), duration))
                if not solved:
                    self.assertEqual(duration, 0)
            return len(accepted)

        rejected = []
        for profile, expected in (("default", 50), ("low", 0)):
            source = "fetch-01.json" if expected else "fetch-01-lift.json"
            original = load(EVIDENCE / source)["policy"]
            seeds = [r["seed"] for r in original]
            solved = {r["seed"] for r in original if r["success"]}
            self.assertEqual(counts(data["original"][profile], seeds, solved), expected)
            counts(data["zero_original"][profile], seeds, set())
        starter = load(EVIDENCE / "fetch-starter.json")
        seeds = starter["seeds"]
        for profile in starter["profiles"]:
            counts(data["zero_starter"][profile], seeds, set())
        totals = {True: 0, False: 0}
        for group in starter["groups"]:
            replays = data["starter"][group["model"]]
            for run, replay in zip(group["runs"], replays, strict=True):
                self.assertEqual(run["onnx_sha256"], replay["onnx_sha256"])
                for trial in run["profiles"]:
                    solved = {
                        s
                        for s, d, lift in zip(
                            seeds, trial["final_mm"], trial["peak_lift_mm"], strict=True
                        )
                        if d < 50 and lift > 0
                    }
                    totals[run["installed"]] += counts(replay[trial["profile"]], seeds, solved)
        self.assertEqual(totals, {True: 900, False: 747})
        self.assertEqual(rejected, [(56884598, -0.0110251, 1000, 0), (56894239, 0.2115776, 925, 8)])

    def test_motion_checks_separate_endpoint_success_from_joint_and_contact_errors(self):
        data = load(EVIDENCE / "fetch-motion.json")
        seeds = set(data["seeds"])
        self.assertEqual((len(seeds), len(data["seeds"])), (100, 100))
        self.assertTrue(seeds.isdisjoint(data["already_solved"]))
        self.assertTrue(seeds.isdisjoint(range(250)))
        self.assertEqual(len(data["already_solved"]), 3)
        training = data["training"]
        skipped = set(training["already_solved"])
        self.assertEqual(len(skipped), 8)
        pairs = training["retained_pairs"]
        self.assertEqual([r[0] for r in pairs], sorted(set(range(250)) - skipped))
        for seed, height, previous, linear, angular, extra, held, distance in pairs:
            self.assertEqual(height, [50, 80][seed % 2])
            self.assertGreater(previous, 0)
            self.assertEqual((linear, angular, extra), (0, 0, 0))
            self.assertGreaterEqual(held, 20)
            self.assertLess(distance, 50)
        self.assertEqual(len(data["start_mm"]), 100)
        self.assertTrue(all(v >= 50 for v in data["start_mm"]))
        self.assertEqual(len(data["high_goals"]), 51)
        self.assertEqual(len(set(data["high_goals"]) & seeds), 51)
        self.assertEqual(data["heights_mm"], [39.6, 56.1, 72.6, 105.6])
        first = load(EVIDENCE / "fetch-01.json")
        self.assertEqual(data["models"]["initial"]["onnx_sha256"], first["model_sha256"])
        self.assertEqual(
            data["models"]["previous"]["other_pairs_seen"],
            [
                ["robot0:r_gripper_finger_link", "table0"],
                ["robot0:l_gripper_finger_link", "table0"],
            ],
        )
        totals = {}
        for name, candidate in data["models"].items():
            heights = candidate["heights"]
            self.assertEqual(len(heights), 4)
            endpoint = held = over = extra = passed = 0
            for group in heights:
                self.assertEqual(len(group), 100)
                for distance, samples, linear, angular, pairs in group:
                    self.assertTrue(0 <= distance < float("inf"))
                    self.assertTrue(0 <= samples <= 1000)
                    self.assertGreaterEqual(min(linear, angular, pairs), 0)
                    reached = distance < 50
                    supported = reached and samples >= 20
                    endpoint += reached
                    held += supported
                    over += linear > 0 or angular > 0
                    extra += pairs > 0
                    passed += supported and linear == angular == pairs == 0
            totals[name] = (endpoint, held, over, extra, passed)
        self.assertEqual(
            totals,
            {
                "initial": (0, 0, 400, 92, 0),
                "previous": (400, 400, 400, 84, 0),
                "learned": (400, 400, 0, 0, 400),
                "final": (400, 400, 0, 0, 400),
                "idle": (0, 0, 400, 0, 0),
            },
        )
        errors = [r[0] for group in data["models"]["final"]["heights"] for r in group]
        self.assertEqual(round(max(errors), 3), 5.919)
        self.assertEqual(len(data["native_2s_mm"]), 400)
        self.assertEqual(round(max(data["native_2s_mm"]), 3), 5.933)
