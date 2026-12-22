"""Native PushT summaries and recordings must agree with a replay from the declared seeds."""

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory


def metrics():
    rows = [
        {"episode_ix": 0, "seed": 7, "sum_reward": 3.5, "max_reward": 1.0, "success": True},
        {"episode_ix": 1, "seed": 8, "sum_reward": 0.5, "max_reward": 0.5, "success": False},
    ]
    counts = {"n_episodes": 2, "n_success": 1, "pc_success": 50.0}
    overall = dict(counts, avg_sum_reward=2.0, avg_max_reward=0.75)
    data = {
        "per_episode": rows,
        "successes": [True, False],
        "sum_rewards": [3.5, 0.5],
        "max_rewards": [1.0, 0.5],
    }
    task = dict(counts, task_group="PushT-v0", task_id=0, metrics=data)
    return {"per_task": [task], "per_group": {"PushT-v0": overall.copy()}, "overall": overall}


class Reports(unittest.TestCase):
    def test_explicit_native_format_preserves_existing_command(self):
        from exokern_birch.cli import arguments

        self.assertFalse(arguments(["verify-pusht", "run"]).lerobot)
        args = arguments(["verify-pusht", "--lerobot", "one", "two"])
        self.assertTrue(args.lerobot)
        self.assertEqual(args.results, [Path("one"), Path("two")])

    def test_unique_starts_and_consistency_across_every_aggregation(self):
        from exokern_birch.lerobot_eval import episodes

        self.assertEqual([r["seed"] for r in episodes(metrics())], [7, 8])
        for path, bad in [
            (("per_task", 0, "task_group"), "Other"),
            (("per_task", 0, "n_episodes"), 1),
            (("per_task", 0, "metrics", "successes"), [1, 0]),
            (("per_task", 0, "metrics", "sum_rewards"), [3.5, 0.6]),
            (("per_task", 0, "metrics", "per_episode", 1, "seed"), 7),
            (("per_task", 0, "metrics", "per_episode", 0, "seed"), None),
            (("per_task", 0, "metrics", "per_episode", 1, "success"), 0),
            (("per_task", 0, "metrics", "per_episode", 0, "episode_ix"), 1),
            (("per_group", "PushT-v0", "avg_max_reward"), 1.0),
            (("overall", "pc_success"), 100.0),
            (("overall", "n_success"), True),
        ]:
            with self.subTest(path=path):
                data = metrics()
                obj = data
                for key in path[:-1]:
                    obj = obj[key]
                obj[path[-1]] = bad
                with self.assertRaises(ValueError):
                    episodes(data)

    def test_exit_without_required_evidence_or_matching_seeds(self):
        from exokern_birch.lerobot_eval import verify_evaluations

        with TemporaryDirectory() as tmp:
            a, b = Path(tmp) / "one", Path(tmp) / "two"
            a.mkdir()
            b.mkdir()
            with self.assertRaisesRegex(ValueError, "eval_info"):
                verify_evaluations([a])
            report = metrics()
            (a / "eval_info.json").write_text(json.dumps(report))
            report["per_task"][0]["metrics"]["per_episode"][0]["seed"] = 6
            (b / "eval_info.json").write_text(json.dumps(report))
            with self.assertRaisesRegex(ValueError, "same seeds"):
                verify_evaluations([a, b])
            with self.assertRaisesRegex(ValueError, "recording"):
                verify_evaluations([a])

    def test_numeric_worker_order_including_incomplete_last_batch(self):
        from exokern_birch.lerobot_eval import workers

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            top = root / "recordings" / "PushT-v0_0"
            folders = [top / f"env_{i}" for i in range(11)]
            for d in folders:
                d.mkdir(parents=True)
            self.assertEqual(workers(root, 13), folders)
            (top / "meta").mkdir()
            with self.assertRaisesRegex(ValueError, "layout"):
                workers(root, 13)
            (top / "meta").rmdir()
            folders[2].rmdir()
            with self.assertRaisesRegex(ValueError, "layout"):
                workers(root, 13)
            folders[2].symlink_to(folders[1], target_is_directory=True)
            with self.assertRaisesRegex(ValueError, "link"):
                workers(root, 13)

    def test_recompute_the_published_counts_from_individual_measurements(self):
        from support import ROOT, load

        evidence = load(ROOT / "docs/evidence/lerobot-eval.json")
        replay = evidence["replay"]
        starts = replay["seeds"]
        self.assertEqual(starts, list(range(87350102, 87350126)))
        self.assertEqual(replay["initially_solved"], [])
        self.assertEqual(replay["hold_successful_seeds"], [])
        self.assertEqual(
            evidence["producer"]["act_pair_first_changed_action_zero_based"], [10] * 24
        )
        observed = []
        for run in replay["runs"]:
            rows = run["trials"]
            self.assertEqual([r["seed"] for r in rows], starts)
            for r in rows:
                self.assertLessEqual(r["initial_coverage"], 0.95)
                self.assertEqual(r["success"], r["best_coverage"] > 0.95)
                self.assertAlmostEqual(
                    r["peak_reward"], min(1, r["best_coverage"] / 0.95), places=6
                )
                if not r["success"]:
                    self.assertEqual(r["steps"], 300)
            totals = {
                "successes": sum(r["success"] for r in rows),
                "by_step_150": sum(r["success"] and r["steps"] <= 150 for r in rows),
                "verified_steps": sum(r["steps"] for r in rows),
                "outside_action_space": sum(r["outside_action_space"] for r in rows),
                "false_positives_if_reward_above_0_95": sum(
                    r["peak_reward"] > 0.95 and not r["success"] for r in rows
                ),
            }
            self.assertEqual(totals, {key: run[key] for key in totals})
            observed.append(tuple(totals.values()))
        self.assertEqual(
            observed,
            [(0, 0, 7200, 46, 1), (1, 0, 7130, 21, 9), (3, 0, 7005, 7, 11), (13, 3, 5795, 0, 2)],
        )
        a, b = evidence["compatibility"]["stock_and_fixed"]["runs"]
        self.assertEqual(a["trials"], b["trials"])
        self.assertEqual([len(r["numeric_sha256"]) for r in (a, b)], [2, 1])

    def test_training_selection_matches_the_recorded_outcomes(self):
        from support import ROOT, load

        directory = ROOT / "docs/evidence"
        review = load(directory / "training-inputs.json")
        runs = load(directory / "lerobot-eval.json")["replay"]["runs"]
        seeds = set(review["selected_seeds_in_1_9_0"])
        self.assertEqual(len(seeds), 19)
        for row, run in zip(review["ridge"], runs, strict=True):
            self.assertEqual([row["numeric_sha256"]], run["numeric_sha256"])
            fitted = [r for r in run["trials"] if r["seed"] in seeds]
            self.assertEqual(len(fitted), len(seeds))
            self.assertEqual(row["failed_episodes_in_fit"], sum(not r["success"] for r in fitted))
            self.assertEqual(row["training_frames"], sum(r["steps"] - 1 for r in fitted))
        controls = load(directory / "learning.json")["models"]
        self.assertEqual(review["controls"].keys(), controls.keys())
        for key, control in controls.items():
            current = review["controls"][key]
            self.assertEqual(current["episodes"], control["source"]["episodes"])
            self.assertEqual(current["weights_sha256"], control["ridge"]["weights_sha256"])

    @unittest.skipUnless(os.environ.get("PUSHT_MODELS"), "optional LeRobot and local checkpoints")
    def test_native_recording_replay_and_changed_frames(self):
        import pyarrow.parquet as pq
        from exokern_birch.skill.scripts.workspace import inspect

        from exokern_birch.dataset import read_numeric
        from exokern_birch.lerobot_eval import verify_evaluations

        with TemporaryDirectory() as tmp:
            results = Path(tmp) / "run"
            model = Path(os.environ["PUSHT_MODELS"]) / "vqbet_pusht"
            command = [
                sys.executable,
                "-I",
                "-m",
                "lerobot.scripts.lerobot_eval",
                "--env.type=pusht",
                f"--policy.path={model}",
                "--policy.device=cpu",
                "--policy.use_amp=false",
                "--policy.pretrained_backbone_weights=null",
                "--policy.push_to_hub=false",
                "--eval.use_async_envs=false",
                "--eval.n_episodes=2",
                "--eval.batch_size=2",
                "--seed=27100",
                f"--output_dir={results}",
                "--eval.recording=true",
            ]
            env = dict(
                os.environ,
                HF_HUB_OFFLINE="1",
                HF_DATASETS_OFFLINE="1",
                SDL_VIDEODRIVER="dummy",
                SDL_AUDIODRIVER="dummy",
            )
            process = subprocess.run(
                command, env=env, check=False, capture_output=True, timeout=180
            )
            self.assertEqual(process.returncode, 0, process.stderr[-1100:])
            checked = verify_evaluations([results])
            self.assertEqual(checked["hardware"], "unverified")
            self.assertEqual(checked["seeds"], [27100, 27101])
            total = json.loads((results / "eval_info.json").read_bytes())["overall"]["n_success"]
            self.assertEqual(checked["runs"][0]["successes"], total)
            self.assertEqual(checked["initially_solved"], [])
            for r in checked["runs"][0]["trials"]:
                self.assertEqual(r["success"], r["best_coverage"] > 0.95)
                self.assertAlmostEqual(
                    r["peak_reward"], min(1, r["best_coverage"] / 0.95), places=6
                )
            self.assertNotIn(tmp, json.dumps(checked))
            _, scan = inspect(results, {})
            self.assertEqual(scan["training_exclusions"], 2)
            self.assertFalse(scan["data_hints"])
            root = results / "recordings" / "PushT-v0_0" / "env_0"
            with self.assertRaisesRegex(ValueError, "evaluation recording"):
                read_numeric(root, for_training=True)
            (data,) = (root / "data").rglob("*.parquet")
            original = pq.ParquetFile(data).read()
            for field in (
                "observation.state",
                "action",
                "next.reward",
                "next.success",
                "next.done",
            ):
                with self.subTest(field=field):
                    rows = original.to_pylist()
                    value = rows[0][field]
                    if isinstance(value, list):
                        value[0] += 20
                    else:
                        rows[0][field] = not value if type(value) is bool else value + 0.5
                    pq.write_table(original.from_pylist(rows, schema=original.schema), data)
                    with self.assertRaisesRegex(ValueError, "seed 27100"):
                        verify_evaluations([results])
