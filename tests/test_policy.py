"""Small exact tests for source lineage, time leakage and held-out imitation error."""

import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path

import numpy as np
from support import EX


def available(name):
    return bool(importlib.util.find_spec(name))


def write_fixture(root, *, conflict=False, duplicate=False, time_error=False, invalid=False, n=6):
    import pyarrow as pa
    import pyarrow.parquet as pq

    target = root / "data" / "chunk-000"
    target.mkdir(parents=True)
    meta = root / "meta" / "episodes" / "chunk-000"
    meta.mkdir(parents=True)
    spec = {"shape": [2], "names": ["x", "y"], "dtype": "float32"}
    (root / "meta" / "info.json").write_text(
        json.dumps(
            {
                "codebase_version": "v3.0",
                "total_episodes": n,
                "total_frames": n * 16,
                "fps": 10,
                "features": {"observation.state": spec, "action": spec},
            }
        )
    )
    records = []
    traces = []
    for i in range(n):
        k = 0 if duplicate and i == 1 else i
        records.append(
            {
                "episode_index": i,
                "length": 16,
                "data/chunk_index": 0,
                "data/file_index": 0,
                "dataset_from_index": 16 * i,
                "dataset_to_index": 16 * (i + 1),
            }
        )
        for j in range(16):
            traces.append(
                {
                    "frame_index": j,
                    "episode_index": i,
                    "index": 16 * i + j,
                    "timestamp": j / 10 + (2 if time_error and i == 1 else 0),
                    "observation.state": [k + j * 0.1, np.sin(j) + 0.1 * k],
                    "action": [2 * (k + (j - 1) * 0.1) + 0.5, 3 * (np.sin(j - 1) + 0.1 * k)],
                }
            )
    if invalid:
        traces[4]["action"][1] = float("nan")
    pq.write_table(pa.Table.from_pylist(records), meta / "file-000.parquet")
    pq.write_table(pa.Table.from_pylist(traces), target / "file-000.parquet")
    if conflict:
        pq.write_table(pa.Table.from_pylist(traces[:3]), target / "file-001.parquet")


@unittest.skipUnless(available("pyarrow"), "install [baseline]")
class DataTests(unittest.TestCase):
    def setUp(self):
        from exokern_birch import dataset

        self.api = dataset
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name) / "dataset"

    def test_unreadable_parquet_points_to_the_shard_before_training(self):
        write_fixture(self.root)
        part = next((self.root / "data").rglob("*.parquet"))
        for payload in (b"", b"PAR1partial"):
            with self.subTest(payload=payload):
                part.write_bytes(payload)
                with self.assertRaisesRegex(ValueError, "complete local copy") as err:
                    self.api.read_numeric(self.root)
                self.assertIn(part.name, str(err.exception))

    def test_conflicting_extra_shards_are_never_quietly_concatenated(self):
        write_fixture(self.root, conflict=True)
        with self.assertRaisesRegex(ValueError, "shard"):
            self.api.read_numeric(self.root)
        data = self.api.read_numeric(self.root, declared_only=True)
        self.assertEqual(data.report["ignored_rows"], 3)
        self.assertEqual(data.report["frames"], 96)
        self.assertEqual(len(data.takes), 6)

    def test_duplicate_cases_cannot_cross_original_ids(self):
        write_fixture(self.root, duplicate=True)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.api.read_numeric(self.root)
        groups = {str(k): str(k if k != 1 else 0) for k in range(6)}
        data = self.api.read_numeric(self.root, groups=groups)
        self.assertEqual(data.report["groups"], 5)

    def test_unaligned_timestamps_rejected(self):
        write_fixture(self.root, time_error=True)
        with self.assertRaisesRegex(ValueError, "timestamp"):
            self.api.read_numeric(self.root)

    def test_nonfinite_rejected(self):
        write_fixture(self.root, invalid=True)
        with self.assertRaisesRegex(ValueError, "finite"):
            self.api.read_numeric(self.root)

    def test_recorded_observations_must_precede_the_next_action_even_with_monotone_stamps(self):
        from hashlib import sha256

        from exokern_birch.streams import Profile

        write_fixture(self.root, n=2)
        vec = {"names": ["x", "y"], "units": ["m", "m"], "hz": 10}
        p = Profile(
            robot="rig",
            task="timing",
            method="leader",
            clock="shared",
            state=vec,
            action=vec,
            action_kind="command",
            sync_ms=150,
            min_duration_s=0.2,
        )
        meta = self.root / "meta"

        def lineage(delay):
            pairs = [
                {
                    "episode": i,
                    "frame": j,
                    "t_ns": {"state": j * 100000000 + delay, "action": j * 100000000},
                }
                for i in range(2)
                for j in range(16)
            ]
            data = "".join(json.dumps(r) + "\n" for r in pairs).encode()
            (meta / "alignment.jsonl").write_bytes(data)
            (meta / "exokern.json").write_text(
                json.dumps(
                    {
                        "format": 1,
                        "fps": 10,
                        "profile": p.model_dump(),
                        "alignment_sha256": sha256(data).hexdigest(),
                        "episodes": {str(i): {"frames": 16, "source_id": str(i)} for i in (0, 1)},
                    }
                )
            )

        lineage(3000000)
        self.assertEqual(self.api.read_numeric(self.root).report["min_next_action_lead_ms"], 97.0)
        self.assertEqual(self.api.read_numeric(self.root).report["clock_alignment"], "unverified")
        path = meta / "exokern.json"
        info = json.loads(path.read_bytes())
        for e in info["episodes"].values():
            e["origin"] = "live"
        path.write_text(json.dumps(info))
        with self.assertRaisesRegex(ValueError, "clock"):
            self.api.read_numeric(self.root)
        for e in info["episodes"].values():
            e["timing"] = {"status": "event_checked", "evidence_sha256": "7" * 64, "bound_ms": 97.0}
        path.write_text(json.dumps(info))
        with self.assertRaisesRegex(ValueError, "precede"):
            self.api.read_numeric(self.root)
        for e in info["episodes"].values():
            e["timing"]["bound_ms"] = 1.0
        path.write_text(json.dumps(info))
        self.assertEqual(
            self.api.read_numeric(self.root).report["clock_alignment"], "event_checked"
        )
        info["episodes"]["0"]["diagnostic"] = True
        path.write_text(json.dumps(info))
        with self.assertRaisesRegex(ValueError, "diagnostic"):
            self.api.read_numeric(self.root)
        lineage(100000000)
        with self.assertRaisesRegex(ValueError, "future|precede"):
            self.api.read_numeric(self.root)

    def test_incomplete_view_invalid(self):
        write_fixture(self.root)
        with self.assertRaises(ValueError):
            self.api.read_numeric(self.root, groups={"0": "partial"})

    @unittest.skipUnless(os.environ.get("YAM_DIR"), "optional public robotics datasets")
    def test_read_real_yam_and_detect_extra_rows(self):
        groups = json.loads((EX / "learning" / "groups.json").read_text())["views"][0]["sources"]
        data = self.api.read_numeric(
            Path(os.environ["YAM_DIR"]) / "joint", groups=groups, declared_only=True
        )
        self.assertEqual(data.report["frames"], 76307)
        self.assertEqual(data.report["ignored_rows"], 302)
        self.assertEqual(len(data.takes), 200)


@unittest.skipUnless(available("pyarrow") and available("sklearn"), "install [baseline]")
class PolicyTests(unittest.TestCase):
    def setUp(self):
        from exokern_birch import policy

        self.api = policy
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name) / "dataset"
        self.dest = Path(d.name) / "run"

    def test_fit_and_reload_against_disjoint_demonstrations(self):
        write_fixture(self.root)
        groups = {str(k): "trial" + str(k // 2) for k in range(6)}
        report = self.api.train(
            self.root, self.dest, groups=groups, seed="frozen", holdout=1, alpha=0.001
        )
        self.assertTrue(report["improves_both"])
        self.assertEqual(report["train_frames"], 4 * 15)
        self.assertEqual(report["holdout_frames"], 2 * 15)
        self.assertEqual(len(report["split"]["holdout"]), 1)
        self.assertEqual(len(report["split"]["train"]), 2)
        self.assertLess(max(report["metrics"]["ridge"]["rmse"]), 0.001)
        self.assertTrue((self.dest / "weights.json").is_file())
        self.assertEqual(report["metrics"], self.api.evaluate(self.root, self.dest)["metrics"])
        self.assertEqual(report["hardware"], "unverified")
        with self.assertRaises((FileExistsError, ValueError)):
            self.api.train(self.root, self.dest, holdout=2)
        next((self.root / "data").rglob("*.parquet"))
        info = self.root / "meta" / "info.json"
        info.write_text(info.read_text() + "\n")
        with self.assertRaisesRegex(ValueError, "changed"):
            self.api.evaluate(self.root, self.dest)

    def test_source_groups_and_minimum_train_count(self):
        write_fixture(self.root, n=2)
        with self.assertRaisesRegex(ValueError, "distinct"):
            self.api.train(self.root, self.dest, groups={"0": "A", "1": "A"}, holdout=1)
        self.assertFalse(self.dest.exists())

    def test_future_horizon_and_no_current_target_in_feature_history(self):
        write_fixture(self.root, n=4)
        result = self.api.train(self.root, self.dest, history=3, horizon=2, holdout=1)
        self.assertEqual(result["train_frames"], 36)
        self.assertEqual(result["holdout_frames"], 12)
        path = self.dest / "weights.json"
        path.write_text(path.read_text() + " ")
        with self.assertRaisesRegex(ValueError, "weights"):
            self.api.evaluate(self.root, self.dest)

    def test_evaluation_is_readable_but_cannot_be_resplit_or_fitted(self):
        from test_cli import invoke

        from exokern_birch.vision import DATA_LAYOUT

        root = self.root / "recordings" / "task_2"
        write_fixture(root)
        path = root / "meta/info.json"
        info = dict(json.loads(path.read_text()), data_path=DATA_LAYOUT, splits={"train": "0:6"})
        info["features"]["action"]["names"] = None
        for key in ("next.reward", "next.done", "next.success"):
            info["features"][key] = {
                "dtype": "float32" if key == "next.reward" else "bool",
                "shape": [1],
                "names": None,
            }
        path.write_text(json.dumps(info))
        (self.root / "eval_info.json").write_text("{}")
        groups = self.root / "groups.json"
        groups.write_text(json.dumps({str(i): str(i) for i in range(6)}))
        for action, options in (
            ("train", ["--declared-only"]),
            ("train-act", ["--steps", "1", "--seconds", "10"]),
            ("split-lerobot", []),
        ):
            with self.subTest(action=action):
                dest = self.dest.with_name(action)
                result = invoke(action, root, dest, "--groups", groups, *options)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn("evaluation recording", result.stderr)
                self.assertFalse(dest.exists())
        report = json.loads(invoke("dataset", root).stdout)
        self.assertEqual(report["training_exclusion"], "evaluation-recording")
        self.assertEqual(report["episodes"], 6)

    def test_explicit_validation_and_mixed_splits_are_preserved(self):
        write_fixture(self.root)
        path = self.root / "meta/info.json"
        info = json.loads(path.read_text())
        for splits in ({"validation": "0:6"}, {"train": "0:4", "test": "4:6"}, {"train": "0:4"}):
            path.write_text(json.dumps(dict(info, splits=splits)))
            with self.assertRaisesRegex(ValueError, "reserved split"):
                self.api.train(self.root, self.dest)
            self.assertFalse(self.dest.exists())
        path.write_text(json.dumps(dict(info, splits={"train": "0:6", "test": "6:6"})))
        self.assertGreater(self.api.train(self.root, self.dest)["train_frames"], 0)

    def test_train_cli_roundtrip(self):
        from test_cli import invoke

        write_fixture(self.root)
        result = invoke("train", self.root, self.dest, "--history", 2, "--holdout", 2)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["train_frames"], 4 * 14)
        result = invoke("evaluate", self.root, self.dest)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(json.loads(result.stdout)["matches_run"])
