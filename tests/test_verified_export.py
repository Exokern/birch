"""Exercise the installed output path, not just the ONNX graph."""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from support import EX
from test_cli import invoke


class VerifiedExport(unittest.TestCase):
    def test_partial_verification_settings_never_fall_back_to_plain_export(self):
        with tempfile.TemporaryDirectory() as d:
            target = Path(d) / "out"
            for args in (
                ["--max-error", "0.1"],
                ["--runtime-python", sys.executable],
                ["--verify-on", d],
                ["--also-verify", "coreml-cpu"],
                ["--verify-all"],
                ["--optimization", "disabled"],
            ):
                result = invoke("export-onnx", d, d, target, *args)
                self.assertEqual(result.returncode, 2)
                self.assertIn("verification requires", result.stderr)
                self.assertFalse(target.exists())

    def test_complete_verification_batches_cover_every_frame_once(self):
        from exokern_birch.verify_export import verification_batches

        short = list(verification_batches(37, False, 12))
        self.assertEqual(len(short), 1)
        self.assertEqual(len(short[0]), 16)
        for n in (2, 37, 513):
            chunks = list(verification_batches(n, True, 12))
            self.assertEqual([i for indices in chunks for i in indices], list(range(n)))
            self.assertTrue(all(1 <= len(chunk) <= 256 for chunk in chunks))
        large = list(verification_batches(17, True, 64 * 1024**2))
        self.assertTrue(all(len(indices) <= 4 for indices in large))
        for bad in (0, 1, 1.0, True):
            with self.assertRaises(ValueError):
                list(verification_batches(bad, True, 16))

    def test_combined_export_keeps_earlier_peak_and_late_predictions(self):
        from exokern_birch.verify_export import combine

        first = {
            "indices": [0, 1],
            "rejections": {"missing_camera": 2, "duplicate_camera": 1},
            "samples": 2,
            "worst_error": [0.01, 0.0],
            "comparisons": 6,
            "over_frame_interval": 1,
            "episodes": 1,
            "optimization": "disabled",
            "observations_sha256": "a" * 64,
            "artifact_sha256": "f" * 64,
            "versions": {"python": "3.13"},
        }
        second = {
            **first,
            "indices": [2],
            "samples": 1,
            "worst_error": [0, 0.03],
            "over_frame_interval": 0,
            "comparisons": 3,
            "observations_sha256": "b" * 64,
        }
        result = combine([first, second], 3, 1, "c" * 64)
        self.assertEqual(result["indices"], [0, 1, 2])
        self.assertEqual(result["observations_sha256"], "c" * 64)
        self.assertEqual(result["worst_error"], [0.01, 0.03])
        self.assertEqual(result["episodes"], 1)
        self.assertEqual(result["comparisons"], 9)
        self.assertEqual(result["over_frame_interval"], 1)
        self.assertEqual(result["samples"], result["dataset_frames"])
        self.assertEqual(result["rejections"], {"missing_camera": 4, "duplicate_camera": 2})
        self.assertEqual(result["batches"], 2)
        for change in (
            {"versions": {}},
            {"artifact_sha256": "b" * 64},
            {"optimization": "default"},
            {"indices": [1]},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                combine([first, {**second, **change}], 3, 1, "c" * 64)

    def test_optimization_is_bound_to_export_and_explicit_overrides_are_visible(self):
        from exokern_birch.robot_policy_deployment.scripts.edge_runtime import optimization_mode

        self.assertEqual(optimization_mode({}), "default")
        locked = {"runtime_optimization": "disabled"}
        self.assertEqual(optimization_mode(locked), "disabled")
        self.assertEqual(optimization_mode(locked, "default"), "default")
        for bad in ("", "auto", False, None):
            with self.assertRaises(ValueError):
                optimization_mode({"runtime_optimization": bad})

    def test_small_sample_never_claims_full_coverage(self):
        from exokern_birch.verify_export import combine, selection

        proof = {
            "indices": selection(41),
            "samples": 16,
            "worst_error": [0.0],
            "comparisons": 16,
            "over_frame_interval": 0,
            "episodes": 1,
            "observations_sha256": "a" * 64,
        }
        summary = combine([proof], 41, 1, "a" * 64)
        self.assertEqual(summary["coverage"], "sample")
        self.assertEqual(summary["samples"], 16)
        self.assertEqual(summary["dataset_frames"], 41)
        self.assertEqual(summary["batches"], 1)

    def test_failed_late_batch_leaves_no_export_or_private_frames(self):
        from exokern_birch import verify_export as ve

        c = {"images": {"camera": "front"}, "action": {"names": ["x"]}}
        cfg = {"input_features": {"camera": {"shape": [3, 32, 32]}}}
        seen = []

        def run(*args, indices):
            if seen:
                self.assertFalse(seen[-1].exists())
            path = args[-2] / "private.npz"
            path.write_bytes(b"raw measurement")
            seen.append(path)
            return {"samples": [{"input_sha256": "b" * 64} for _ in indices]}, None, {0: {}}

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = {"status": "layout_present", "source_sha256": "a" * 64}
            with (
                patch.object(ve, "isolated"),
                patch(
                    "exokern_birch.robot_policy_deployment.scripts.edge.inspect",
                    return_value=source,
                ),
                patch(
                    "exokern_birch.robot_policy_deployment.scripts.edge.read",
                    side_effect=[c, cfg, {"contract": c}],
                ),
                patch(
                    "exokern_birch.native.local_info",
                    return_value={"total_frames": 257, "total_episodes": 1},
                ),
                patch("exokern_birch.inference.reconcile", return_value={}),
                patch("exokern_birch.inference.run_local", side_effect=run),
                patch("exokern_birch.onnx_export.convert", return_value=source) as convert,
                patch.object(ve, "replay_check", side_effect=[{}, ValueError("last frame failed")]),
                self.assertRaisesRegex(ValueError, "last frame failed"),
            ):
                ve.verified(
                    root,
                    root,
                    root / "out",
                    root,
                    root,
                    [0.01],
                    verify_all=True,
                    optimization="disabled",
                )
            self.assertEqual(convert.call_count, 1)
            self.assertEqual(convert.call_args.kwargs["optimization"], "disabled")
            self.assertEqual(len(seen), 2)
            self.assertEqual(list(root.iterdir()), [])

    def test_provider_must_match_the_requested_session(self):
        from exokern_birch.verify_export import replay_check

        with (
            patch(
                "exokern_birch.verify_export.isolated",
                return_value={"provider": "cpu", "registered_providers": ["CPUExecutionProvider"]},
            ),
            self.assertRaisesRegex(ValueError, "coreml-cpu"),
        ):
            replay_check(
                Path("."),
                {"deploy_sha256": "x", "artifact_sha256": "y"},
                {},
                [],
                Path("."),
                [0, 1],
                Path(sys.executable),
                [0.1],
                provider="coreml-cpu",
            )

    @unittest.skipUnless(
        all(os.getenv(k) for k in ("PORTABLE_PYTHON", "REPLAY_DATA", "PUSHT_MODELS")),
        "local ACT and separate CPU interpreter",
    )
    def test_second_provider_failure_discards_the_entire_delivery(self):
        from exokern_birch import verify_export as ve

        checked = []

        def replay(*args, provider="cpu"):
            checked.append(provider)
            if provider == "coreml-cpu":
                raise ValueError("coreml-cpu: action_error")
            return {
                "status": "matches_replay",
                "versions": {"python": "3.13", "numpy": "2.0", "onnxruntime": "1.23"},
            }

        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "rejected"
            with (
                patch.object(ve, "replay_check", side_effect=replay),
                self.assertRaisesRegex(ValueError, "action_error"),
            ):
                ve.verified(
                    Path(os.environ["PUSHT_MODELS"]) / "act_pusht",
                    EX / "policy/pusht.json",
                    out,
                    Path(os.environ["REPLAY_DATA"]),
                    Path(os.environ["PORTABLE_PYTHON"]),
                    [0.002, 0.002],
                    also_verify="coreml-cpu",
                )
            self.assertEqual(checked, ["cpu", "coreml-cpu"])
            self.assertEqual(list(Path(d).iterdir()), [])

    def test_sample_selection_uses_the_whole_recording_without_duplicate_indices(self):
        from exokern_birch.verify_export import selection

        self.assertEqual(selection(3), [0, 1, 2])
        indices = selection(177)
        self.assertEqual((indices[0], indices[-1], len(indices)), (0, 176, 16))
        self.assertEqual(indices, sorted(set(indices)))
        for size in (None, True, -2, 0, 1, 4.5):
            with self.assertRaises(ValueError):
                selection(size)

    def test_standalone_rejects_invalid_views_for_the_expected_reason(self):
        from exokern_birch.robot_policy_deployment.scripts import deploy
        from exokern_birch.robot_policy_deployment.scripts import edge_runtime as r

        state = np.zeros(3, np.float32)
        im = np.arange(18, dtype=np.uint8).reshape(2, 3, 3)
        values = {"observation.state": state, "front": im, "wrist": im + 1, "side": im[:1]}
        contract = {"contract": {"images": {"a": "front", "b": "wrist", "c": "side"}}}
        with patch.object(deploy, "_load", return_value=({"predict": r.predict}, None, contract)):
            counts = r.check_rejections(deploy.predict, values)
        self.assertEqual(counts, {"missing_camera": 3, "duplicate_camera": 1})
        self.assertTrue(np.array_equal(values["wrist"], im + 1))

        def accepts_duplicates(*, state, images, provider):
            deploy.observations(state, images, {"front", "wrist", "side"})
            return np.zeros((1, 3))

        with self.assertRaisesRegex(ValueError, "accepted duplicate_camera"):
            r.check_rejections(accepts_duplicates, values)
        with self.assertRaisesRegex(ValueError, "accepted missing_camera"):
            r.check_rejections(lambda **kw: None, values)

        def unrelated(**kw):
            raise ValueError("unexpected session failure")

        with self.assertRaisesRegex(ValueError, "unexpected session failure"):
            r.check_rejections(unrelated, values)

    def test_single_camera_rgb_keyword_is_checked_without_rewriting_the_entry(self):
        from exokern_birch.robot_policy_deployment.scripts import deploy

        im = np.arange(18, dtype=np.uint8).reshape(2, 3, 3)
        state = np.ones(2, np.float32)
        output = np.array([[2, 3]], np.float32)

        def infer(_, doc, values):
            self.assertIs(values["front"], im)
            np.testing.assert_array_equal(values["observation.state"], state)
            self.assertEqual(set(values), {"front", "observation.state"})
            return output, {}, {}

        images = {"view": "front"}
        contract = {"contract": {"images": images}}
        with patch.object(deploy, "_load", return_value=({"predict": infer}, None, contract)):
            self.assertIs(deploy.predict(state=state, rgb=im), output)
            self.assertIs(deploy.predict(state, im), output)
            self.assertIs(deploy.predict(state, images={"front": im}), output)
            with self.assertRaisesRegex(ValueError, "once"):
                deploy.predict(state, im, rgb=im)
            with self.assertRaisesRegex(ValueError, "single"):
                deploy.predict(state, rgb={"front": im})
            with self.assertRaisesRegex(ValueError, "HWC"):
                deploy.predict(state, rgb=im.astype(np.float32))
            images["other"] = "wrist"
            with self.assertRaisesRegex(ValueError, "single"):
                deploy.predict(state, rgb=im)

    def test_report_identifies_dataset_frame_in_a_noncontiguous_batch(self):
        from exokern_birch import verify_export as ve

        trace = {"contract": {"fps": 10}, "samples": [{"id": "5/17"}, {"id": "5/32"}]}
        report = {"deploy_sha256": "x", "artifact_sha256": "y"}
        runner = {
            "provider": "cpu",
            "registered_providers": ["CPUExecutionProvider"],
            "optimization": "default",
        }
        result = {
            "status": "mismatch",
            "issues": ["action_error"],
            "first_error": {"id": "5/32", "step": 3, "axis": "y"},
            "worst_error": [0.0, 0.003],
        }
        with (
            patch.object(ve, "isolated", return_value=runner),
            patch("exokern_birch.robot_policy_deployment.scripts.edge.read", return_value={}),
            patch(
                "exokern_birch.robot_policy_deployment.scripts.edge.compare", return_value=result
            ),
            self.assertRaisesRegex(ValueError, "dataset frame 815"),
        ):
            ve.replay_check(
                Path("."),
                report,
                trace,
                [],
                Path("."),
                [800, 815],
                Path(sys.executable),
                [0.001, 0.001],
            )

    def test_cpu_requirements_are_exact_and_only_come_from_the_runtime(self):
        from exokern_birch.verify_export import cpu_requirements

        versions = {"python": "3.13.5", "numpy": "2.2.1", "onnxruntime": "1.23.2"}
        self.assertEqual(
            cpu_requirements(versions),
            "# Verified with Python 3.13.5\nnumpy==2.2.1\nonnxruntime==1.23.2\n",
        )
        for bad in ("", "2\n--index-url OTHER", "file:/secret", "*", None):
            with self.assertRaises(ValueError):
                cpu_requirements({**versions, "numpy": bad})
        with self.assertRaises(ValueError):
            cpu_requirements({**versions, "torch": "9.9.9"})

    def test_explicit_output_tolerance_per_action(self):
        from exokern_birch.verify_export import thresholds

        self.assertEqual(thresholds([0.01, 0], 2), [0.01, 0])
        for err in ([1], [1, 2, 3], [True, 0], [-0.01, 0], [0, np.nan], [0, np.inf]):
            with self.assertRaises(ValueError):
                thresholds(err, 2)

    def test_export_wrapper_must_agree_on_real_api_and_repeat_first_input(self):
        from exokern_birch.robot_policy_deployment.scripts.edge_runtime import check_api

        state = np.array([3.0, 2.0])
        a = np.zeros((2, 3, 3), dtype=np.uint8)
        b = np.ones_like(a)
        y = np.array([[1, 0], [0, 1]], dtype=np.float32)
        raw = {"observation.state": state, "side": a}
        called = []

        def single(s, im):
            self.assertIs(s, state)
            self.assertIs(im, a)
            called.append(True)
            return y

        check_api(single, raw, y)
        self.assertEqual(called, [True])

        def keyword(*, state, rgb, provider):
            self.assertEqual(provider, "cpu")
            self.assertIs(rgb, a)
            return y

        check_api(keyword, raw, y, keyword=True)
        with self.assertRaisesRegex(ValueError, "predict"):
            check_api(lambda **kw: y[::-1], raw, y, keyword=True)
        raw["wrist"] = b

        def named(s, im):
            self.assertEqual(set(im), {"side", "wrist"})
            self.assertIs(im["wrist"], b)
            return y

        check_api(named, raw, y)
        check_api(lambda *, state, images, provider: named(state, images), raw, y, keyword=True)
        self.assertIn("observation.state", raw)
        for wrong in (np.ones((2, 2)), np.array([1]), np.full((2, 2), np.nan), y[:, ::-1]):
            with self.assertRaisesRegex(ValueError, "predict"):
                check_api(lambda *_, bad=wrong: bad, raw, y)

    @unittest.skipUnless(
        os.getenv("TEST_ONNX") and os.getenv("REPLAY_DATA"), "local ACT observations"
    )
    def test_rejects_a_training_interpreter_before_export(self):
        from exokern_birch.verify_export import isolated

        with self.assertRaisesRegex(ValueError, "training"):
            isolated(Path(sys.executable))

    @unittest.skipUnless(
        all(os.getenv(k) for k in ("PORTABLE_PYTHON", "REPLAY_DATA", "PUSHT_MODELS")),
        "local ACT and separate CPU interpreter",
    )
    def test_unavailable_recordings_stop_before_graph_conversion(self):
        import shutil

        from exokern_birch.verify_export import verified

        with tempfile.TemporaryDirectory() as d:
            data = Path(d) / "partial"
            shutil.copytree(Path(os.environ["REPLAY_DATA"]) / "meta", data / "meta")
            policy = Path(os.environ["PUSHT_MODELS"]) / "act_pusht"
            with (
                patch(
                    "exokern_birch.onnx_export.convert",
                    side_effect=AssertionError("conversion started"),
                ),
                self.assertRaisesRegex(ValueError, "episode 0 missing local data"),
            ):
                verified(
                    policy,
                    EX / "policy/pusht.json",
                    Path(d) / "out",
                    data,
                    Path(os.environ["PORTABLE_PYTHON"]),
                    [0.002, 0.002],
                )
            self.assertEqual(list(Path(d).iterdir()), [data])

    @unittest.skipUnless(
        all(os.getenv(k) for k in ("PORTABLE_PYTHON", "REPLAY_DATA", "PUSHT_MODELS")),
        "local ACT and separate CPU interpreter",
    )
    def test_complete_isolated_export_and_rollback(self):
        from exokern_birch.verify_export import verified

        with tempfile.TemporaryDirectory() as d:
            dest = Path(d) / "ready"
            policy = Path(os.environ["PUSHT_MODELS"]) / "act_pusht"
            mapping = EX / "policy/pusht.json"
            raw = Path(os.environ["REPLAY_DATA"])
            cpu = Path(os.environ["PORTABLE_PYTHON"])
            result = invoke(
                "export-onnx",
                policy,
                mapping,
                dest,
                "--verify-on",
                raw,
                "--runtime-python",
                cpu,
                "--max-error",
                "0.002",
                "0.002",
            )
            self.assertEqual(result.returncode, 0, result.stderr[-700:])
            summary = json.loads(result.stdout)
            self.assertEqual(summary["runtime"], "matches_replay")
            proof = json.loads((dest / "verification.json").read_bytes())
            self.assertEqual(proof["provider"], "cpu")
            self.assertEqual(proof["registered_providers"], ["CPUExecutionProvider"])
            self.assertNotIn("additional_provider", proof)
            self.assertEqual(proof["samples"], 16)
            self.assertEqual(proof["coverage"], "sample")
            self.assertEqual(proof["optimization"], "default")
            self.assertEqual(proof["batches"], 1)
            self.assertEqual(proof["comparisons"], 1600)
            self.assertTrue(proof["repeat_first"])
            self.assertEqual(proof["rejections"], {"missing_camera": 1, "duplicate_camera": 0})
            self.assertEqual(proof["deploy_sha256"], summary["deploy_sha256"])
            self.assertEqual(proof["artifact_sha256"], summary["artifact_sha256"])
            self.assertEqual(proof["authority"], "none")
            pins = (dest / "requirements.txt").read_text().splitlines()
            self.assertEqual(len(pins), 3)
            self.assertEqual(pins[0], "# Verified with Python " + proof["versions"]["python"])
            for name, pin in zip(("numpy", "onnxruntime"), pins[1:], strict=True):
                self.assertEqual(pin, name + "==" + proof["versions"][name])
            self.assertFalse(list(dest.rglob("*.npz")))
            self.assertNotIn(str(Path.home()), json.dumps(proof))
            failed = Path(d) / "blocked"
            with (
                patch(
                    "exokern_birch.verify_export.replay_check", side_effect=ValueError("mismatch")
                ),
                self.assertRaisesRegex(ValueError, "mismatch"),
            ):
                verified(policy, mapping, failed, raw, cpu, [0.002, 0.002])
            self.assertEqual(list(Path(d).iterdir()), [dest])
