import os
import unittest
from pathlib import Path


class Acceptance(unittest.TestCase):
    def test_replay_tolerates_last_digit_roundoff_but_not_a_different_decision(self):
        from exokern_birch.candidates import verify_outcome

        event = {
            "initial": [1, 2, 3, 4, 5],
            "steps": 70,
            "steps_with_contact": 10,
            "best_coverage": 0.95,
            "success": False,
            "by_step_150": False,
        }
        verify_outcome(event, dict(event, best_coverage=0.9499999999999997))
        for revised in (
            dict(event, best_coverage=0.9500000000000001, success=True),
            dict(event, best_coverage=0.9500000000000001),
            dict(event, best_coverage=0.949),
            dict(event, steps=69),
        ):
            with self.assertRaisesRegex(ValueError, "replay"):
                verify_outcome(event, revised)

    def test_next_step_forecast_is_queued_once(self):
        import numpy as np

        from exokern_birch.pusht import queued

        changes = queued(lambda obs: obs["agent_pos"] + 1)
        self.assertEqual(changes({"agent_pos": np.array([1, 2])}).tolist(), [1, 2])
        self.assertEqual(changes({"agent_pos": np.array([5, 8])}).tolist(), [2, 3])
        self.assertEqual(changes({"agent_pos": np.array([8, 13])}).tolist(), [6, 9])

    def test_internal_reward_is_not_the_success_condition(self):
        from exokern_birch.pusht import success

        self.assertFalse(success(0.95))
        self.assertTrue(success(0.950001))
        self.assertIsNone(success(None))
        with self.assertRaises(ValueError):
            success(float("nan"))

    @unittest.skipUnless(os.environ.get("PUSHT_ROOT"), "optional simulator and ACT checkpoint")
    def test_evaluation_uses_identical_resets_and_never_targets_hardware(self):
        from exokern_birch.pusht import rollout

        root = Path(os.environ["PUSHT_ROOT"])
        r = rollout(
            root / "samples" / "lerobot", root / "policy" / "push-act", seeds=[9785, 9786], steps=6
        )
        self.assertEqual(r["hardware"], "unverified")
        self.assertEqual(r["basis"], "simulation")
        self.assertEqual(len(r["pairs"]), 2)
        for case in r["pairs"]:
            self.assertEqual(case["act"]["initial"], case["hold"]["initial"])
            self.assertTrue(0 <= case["act"]["best_coverage"] <= 1)
            self.assertLessEqual(case["act"]["steps"], 6)
            self.assertEqual(case["act"]["success"], case["act"]["best_coverage"] > 0.95)


class Upstream(unittest.TestCase):
    def test_package_does_not_fetch_or_overwrite_existing_files_without_an_explicit_choice(self):
        from tempfile import TemporaryDirectory

        from exokern_birch import candidates

        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "weights"
            with self.assertRaisesRegex(ValueError, "fetch"):
                candidates.prepare(root, "act_pusht")
            self.assertFalse(root.exists())
            with self.assertRaises(ValueError):
                candidates.prepare(root, "../unknown")
            model = root / "act_pusht"
            model.mkdir(parents=True)
            (model / "config.json").write_text("{}")
            with self.assertRaisesRegex(ValueError, "incomplete|changed"):
                candidates.prepare(root, "act_pusht")
            self.assertEqual((model / "config.json").read_text(), "{}")

    @unittest.skipUnless(os.environ.get("PUSHT_MODELS"), "optional pinned checkpoints")
    def test_compare_real_upstream_models_and_replay_captured_observations(self):
        from tempfile import TemporaryDirectory

        from exokern_birch import candidates
        from exokern_birch.streams import Profile, analyze, samples

        with TemporaryDirectory() as tmp:
            dest = Path(tmp) / "result"
            result = candidates.compare(
                Path(os.environ["PUSHT_MODELS"]), dest, seeds=[712], steps=12
            )
            self.assertEqual(list(result["successes"]), ["hold", "act_pusht", "vqbet_pusht"])
            row = result["trials"][0]
            for label in result["successes"]:
                self.assertEqual(row[label]["initial"], row["hold"]["initial"])
            profile = Profile.load(dest / "profile.json")
            take = dest / "712-vqbet_pusht.mcap"
            audit = analyze(profile, samples(take, profile))
            self.assertFalse(audit["eligible"])
            self.assertIn("reserved_for_evaluation", audit["blockers"])
            self.assertEqual(audit["streams"]["state"]["count"], row["vqbet_pusht"]["steps"])
            self.assertEqual(profile.method, "simulation")
            with self.assertRaisesRegex(ValueError, "demonstrations"):
                candidates.curate(dest, dest.parent / "project", "vqbet_pusht")
            verified = candidates.verify_runs([dest])
            self.assertEqual(verified["successes"], result["successes"])
            self.assertEqual(verified["verified_captures"], 3)
            self.assertEqual(
                verified["verified_steps"], sum(row[k]["steps"] for k in result["successes"])
            )
            self.assertEqual(verified["hardware"], "unverified")
            with self.assertRaisesRegex(ValueError, "repeated"):
                candidates.verify_runs([dest, dest])
            with take.open("ab") as out:
                out.write(b"tampered")
            with self.assertRaisesRegex(ValueError, "changed"):
                candidates.verify_runs([dest])

    @unittest.skipUnless(os.environ.get("PUSHT_MODELS"), "optional pinned checkpoints")
    def test_simulated_demonstrations_recompute_the_outcome_and_preserve_failures(self):
        import json
        from tempfile import TemporaryDirectory

        from exokern_birch import candidates, curation
        from exokern_birch.station import file_hash

        with TemporaryDirectory() as tmp:
            dest = Path(tmp) / "results"
            project = Path(tmp) / "project"
            result = candidates.compare(
                Path(os.environ["PUSHT_MODELS"]),
                dest,
                seeds=[29521],
                steps=8,
                purpose="demonstrations",
            )
            first = result["trials"][0]["vqbet_pusht"]
            self.assertEqual(file_hash(dest / "29521-vqbet_pusht.mcap"), first["capture_sha256"])
            report = candidates.curate(dest, project, "vqbet_pusht")
            self.assertEqual(report["checked"], 1)
            self.assertEqual(report["selected"], int(first["success"]))
            self.assertEqual(
                curation.audit(project)["episodes"][0]["source_id"], "pusht-seed-29521"
            )
            with self.assertRaisesRegex(ValueError, "exists"):
                candidates.curate(dest, project, "vqbet_pusht")
            first.update(success=True, best_coverage=1.0)
            (dest / "results.json").write_text(json.dumps(result))
            with self.assertRaisesRegex(ValueError, "replay"):
                candidates.curate(dest, project.parent / "invalid", "vqbet_pusht")
            self.assertFalse((project.parent / "invalid").exists())
            (dest / "29521-vqbet_pusht.mcap").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "changed"):
                candidates.curate(dest, project.parent / "tampered", "vqbet_pusht")
            self.assertFalse((project.parent / "tampered").exists())

    def test_act_prefix_needs_a_matched_evaluation_and_another_decision(self):
        from exokern_birch.candidates import compare
        from exokern_birch.cli import arguments

        args = arguments(["compare-pusht", "a", "b", "--seeds", "17", "--act-execute", "5"])
        self.assertEqual(args.act_execute, 5)
        for extra in (
            {"policies": ["vqbet_pusht"]},
            {"purpose": "demonstrations"},
            {"act_execute": 0},
            {"act_execute": True},
            {"act_execute": 100},
            {"steps": 5},
        ):
            options = {"seeds": [17], "steps": 300, "act_execute": 5, **extra}
            with self.assertRaisesRegex(ValueError, "ACT"):
                compare(Path("unused"), Path("unused2"), **options)

    @unittest.skipUnless(os.environ.get("PUSHT_MODELS"), "optional pinned checkpoints")
    def test_act_prefix_retains_baseline_resets_and_changes_the_next_decision(self):
        import json
        from tempfile import TemporaryDirectory

        import numpy as np

        from exokern_birch import candidates
        from exokern_birch.streams import Profile, samples

        with TemporaryDirectory() as tmp:
            dest = Path(tmp) / "result"
            report = candidates.compare(
                Path(os.environ["PUSHT_MODELS"]),
                dest,
                policies=["act_pusht"],
                seeds=[712, 713],
                steps=12,
                act_execute=4,
            )
            profile = Profile.load(dest / "profile.json")
            self.assertEqual(report["act_execute"], 4)
            variant = "act_pusht_first_4"
            self.assertEqual(set(report["successes"]), {"hold", "act_pusht", variant})

            def actions(seed, key):
                take = dest / f"{seed}-{key}.mcap"
                return np.asarray([s.data for s in samples(take, profile) if s.stream == "action"])

            for row in report["trials"]:
                base, alternate = actions(row["seed"], "act_pusht"), actions(row["seed"], variant)
                self.assertTrue(np.array_equal(base[:4], alternate[:4]))
                self.assertFalse(np.allclose(base[4], alternate[4]))
                self.assertEqual(row[variant]["initial"], row["act_pusht"]["initial"])
            checked = candidates.verify_runs([dest])
            self.assertEqual(checked["verified_captures"], 6)
            self.assertEqual(checked["successes"], report["successes"])
            report["act_execute"] = 3
            (dest / "results.json").write_text(json.dumps(report))
            with self.assertRaisesRegex(ValueError, "policies"):
                candidates.verify_runs([dest])

    def test_published_execution_intervals_use_matched_and_reserved_starts(self):
        from support import ROOT, load

        evidence = ROOT / "docs/evidence"
        data = load(evidence / "act-prefix.json")
        replay = load(evidence / "sources.json")["act_test"]["replay"]
        groups = {}
        for values in data["rows"]:
            row = dict(zip(data["columns"], values, strict=True))
            trials = groups.setdefault((row["partition"], row["variant"]), {})
            self.assertNotIn(row["seed"], trials)
            self.assertIs(row["success"], row["best_coverage"] > 0.95)
            trials[row["seed"]] = row
        dev = set(groups["dev", "100"])
        reserved = replay["seeds"]
        self.assertEqual((len(dev), len(set(reserved))), (12, 24))
        self.assertTrue(dev.isdisjoint(reserved))
        for (split, _), trials in groups.items():
            self.assertEqual(set(trials), dev if split == "dev" else set(reserved))
        for name, key in (("hold", "hold"), ("100", "act_pusht"), ("10", "act_pusht_first_10")):
            trials = groups["fresh", name]
            passed = [s for s in reserved if trials[s]["success"]]
            self.assertEqual(passed, replay["successful_seeds"][key])
        for split, name, count in (("dev", "10", 3), ("dev", "1", 0), ("fresh", "vqbet", 17)):
            self.assertEqual(sum(r["success"] for r in groups[split, name].values()), count)

    def test_confirmation_is_the_default(self):
        from exokern_birch.cli import arguments

        parsed = arguments(["compare-pusht", "local", "results", "--seeds", "9"])
        self.assertEqual(parsed.purpose, "evaluation")
        parsed = arguments(["curate-pusht", "results", "dest", "--policy", "vqbet_pusht"])
        self.assertEqual(parsed.command, "curate-pusht")

    def test_expensive_policy_requires_opt_in_and_duplicate_choices_are_rejected(self):
        from exokern_birch.candidates import compare
        from exokern_birch.cli import arguments

        args = ["compare-pusht", "root", "dest", "--seeds", "1"]
        self.assertNotIn("diffusion_pusht", arguments(args).policies)
        self.assertEqual(
            arguments([*args, "--policies", "diffusion_pusht"]).policies, ["diffusion_pusht"]
        )
        for bad in ([], ["vqbet_pusht", "vqbet_pusht"], ["other-repo"]):
            with self.assertRaisesRegex(ValueError, "policies"):
                compare(Path("unused"), Path("unused2"), seeds=[1], steps=70, policies=bad)

    @unittest.skipUnless(os.environ.get("PUSHT_DIFFUSION"), "optional pinned diffusion policy")
    def test_optional_diffusion_policy_is_closed_loop_and_records_latency(self):
        from tempfile import TemporaryDirectory

        from exokern_birch.candidates import compare

        with TemporaryDirectory() as tmp:
            run = compare(
                Path(os.environ["PUSHT_DIFFUSION"]),
                Path(tmp) / "out",
                seeds=[3340],
                steps=3,
                policies=["diffusion_pusht"],
            )
            self.assertEqual(list(run["successes"]), ["hold", "diffusion_pusht"])
            self.assertEqual(list(run["catalog"]), ["diffusion_pusht"])
            times = run["trials"][0]["diffusion_pusht"]["inference_ms"]
            self.assertGreaterEqual(times["max"], times["median"])
            self.assertGreater(times["median"], 0)
            self.assertLessEqual(times["over_100ms"], 3)
            self.assertIn("diffusers", run["versions"])

    def test_default_policy_budgets_match_the_reference_environment(self):
        from exokern_birch.cli import arguments

        for name in ("compare-pusht", "simulate-pusht"):
            args = arguments([name, "source", "run", "--seeds", "41"])
            self.assertEqual(args.steps, 300)

    def test_success_late_in_the_episode_does_not_count_at_a_shorter_deadline(self):
        from types import SimpleNamespace

        import numpy as np

        from exokern_birch.pusht import trial

        class Episode:
            action_space = SimpleNamespace(low=0, high=512)

            def reset(self, seed):
                self.i = 0
                return {"agent_pos": np.zeros(2)}, {"block_pose": np.zeros(3)}

            def step(self, action):
                self.i += 1
                won = self.i == 171
                return (
                    {},
                    1.0,
                    won,
                    False,
                    {"is_success": won, "coverage": 0.956 if won else 0.341, "n_contacts": 1},
                )

        result = trial(Episode(), None, 42, 300)
        self.assertEqual(result["steps"], 171)
        self.assertTrue(result["success"])
        self.assertFalse(result["by_step_150"])
        self.assertEqual(result["best_by_150"], 0.341)
