"""A transferred ACT bundle can be replayed without Torch or a robot."""

import importlib.util
import json
import os
import runpy
import tempfile
import unittest
from pathlib import Path

import numpy as np
from exokern_birch.robot_policy_deployment.scripts import edge_runtime as runtime
from support import EX, load
from test_cli import invoke


class Conversion(unittest.TestCase):
    @unittest.skipUnless(importlib.util.find_spec("onnx"), "requires conversion extra")
    def test_source_paths_are_removed_from_nested_graphs_and_text(self):
        import onnx

        from exokern_birch.onnx_export import portable_model

        def exported(path):
            graph = onnx.helper.make_graph([], "fixture", [], [])
            n = graph.node.add()
            n.doc_string = path
            sub = n.attribute.add().g.node.add()
            sub.metadata_props.add(key="pkg.torch.onnx.stack_trace", value=path)
            sub.metadata_props.add(key="op", value="unchanged")
            m = onnx.helper.make_model(graph)
            portable_model(m)
            return m.SerializeToString()

        a = exported("/users/private/secret-a")
        self.assertEqual(a, exported("/other/private/secret-b"))
        self.assertNotIn(b"secret", a)
        self.assertIn(b"unchanged", a)

    @unittest.skipUnless(os.getenv("TEST_ONNX"), "requires the learning and conversion extras")
    def test_compact_only_complete_in_order_token_sequences(self):
        import torch

        from exokern_birch.onnx_export import compact_tokens

        class Tokens(torch.nn.Module):
            def __init__(self, indices, axis):
                super().__init__()
                self.indices = indices
                self.axis = axis

            def forward(self, state, left, right):
                first = left.unbind(dim=self.axis)
                second = right.unbind(dim=self.axis)
                return torch.stack(
                    [state, *(first[i] for i in self.indices), *second], dim=self.axis
                )

        for axis, order, should_compact in (
            (0, (0, 1, 2), True),
            (0, (0, 2, 1), False),
            (0, (1, 2), False),
            (0, (0, 0, 2), False),
            (1, (0, 1, 2), False),
        ):
            with self.subTest(axis=axis, order=order):
                args = (torch.ones(3, 2), torch.arange(18.0).reshape(3, 3, 2), torch.zeros(3, 3, 2))
                model = Tokens(order, axis).eval()
                program = torch.export.export(model, args, strict=False)
                self.assertEqual(compact_tokens(program), int(should_compact))
                self.assertEqual(compact_tokens(program), 0)
                forward = program.module()
                for inputs in (args, tuple(2 - x for x in args)):
                    self.assertTrue(torch.equal(forward(*inputs), model(*inputs)))

    def test_invalid_act_horizon_or_observation_width_is_rejected(self):
        from exokern_birch.onnx_export import check_features

        c = load(EX / "policy/pusht.json")
        conf = {
            "n_obs_steps": 1,
            "n_action_steps": 100,
            "chunk_size": 100,
            "input_features": {
                "observation.state": {"type": "STATE", "shape": [2]},
                "observation.image": {"type": "VISUAL", "shape": [3, 96, 96]},
            },
            "output_features": {"action": {"type": "ACTION", "shape": [2]}},
        }
        check_features(c, conf)
        for change in ({"chunk_size": 10}, {"n_obs_steps": 2}, {"temporal_ensemble_coeff": 0.05}):
            with self.assertRaises(ValueError):
                check_features(c, {**conf, **change})
        conf["input_features"]["observation.state"]["shape"] = [3]
        with self.assertRaises(ValueError):
            check_features(c, conf)

    def test_replay_uses_float32_denominator_and_inverse_is_asymmetric(self):
        stat = {"mean": [4, 2], "std": [0, 2], "eps": 1e-8}
        x = np.array([4, 4], dtype=np.float32)
        self.assertEqual(runtime.normalize(x, stat).tolist(), [0, 1])
        self.assertEqual(runtime.normalize(x, stat, True).tolist(), [4, 10])
        for bad in ([-1, 2], [1, float("inf")], [0, 0, 0]):
            with self.assertRaises(ValueError):
                runtime.normalize(x, dict(stat, std=bad))

    def test_model_and_manifest_are_pinned_before_loading(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            doc = folder / "bundle.json"
            doc.write_text(json.dumps({"model_sha256": "b" * 64, "format": 1}))
            self.assertRaises(ValueError, runtime.verify, folder, "a" * 64)
            (folder / "model.onnx").write_bytes(b"a")
            self.assertRaises(ValueError, runtime.verify, folder, runtime.edge.digest(doc))

    def test_standalone_checks_its_helpers_before_loading_them(self):
        from exokern_birch.onnx_export import write_cpu_entry

        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            (folder / "bundle.json").write_text("{}")
            digest = write_cpu_entry(folder)
            self.assertEqual(digest, runtime.edge.digest(folder / "deploy.py"))
            for file in ("LICENSE.txt", "NOTICE.txt", "edge.py", "edge_runtime.py"):
                self.assertGreater((folder / file).stat().st_size, 100)
            entry = runpy.run_path(str(folder / "deploy.py"))
            for file in ("edge_runtime.py", "edge.py", "bundle.json"):
                path = folder / file
                original = path.read_bytes()
                path.write_text("raise AssertionError('unreviewed code ran')")
                with self.assertRaisesRegex(ValueError, "changed"):
                    entry["predict"]([1, 2], np.zeros((2, 2, 3), dtype=np.uint8))
                path.write_bytes(original)

    def test_standalone_preserves_named_views_and_never_guesses_camera_order(self):
        from exokern_birch.robot_policy_deployment.scripts.deploy import observations

        wrist = np.zeros((4, 6, 3), dtype=np.uint8)
        fixed = np.ones_like(wrist)
        views = {"left": wrist, "right": fixed}
        for rgb in (wrist, {"left": wrist}):
            sample = observations([2, 4], rgb, {"left"})
            self.assertIs(sample["left"], wrist)
            self.assertEqual(sample["observation.state"].dtype, np.float32)
        sample = observations([2, 4], views, {"right", "left"})
        self.assertIs(sample["left"], wrist)
        self.assertIs(sample["right"], fixed)
        for bad in (wrist, [wrist, fixed], {"left": wrist}, dict(views, extra=fixed)):
            with self.assertRaises(ValueError):
                observations([1, 2], bad, {"right", "left"})
        for bad in ([1, np.nan], [1e60, 2], [], [[0, 1]], ["0", "1"], [True, True], [1j, 0j]):
            with self.assertRaises(ValueError):
                observations(bad, views, {"right", "left"})
        for bad in (fixed.astype(float), fixed.transpose(2, 0, 1), None):
            with self.assertRaises(ValueError):
                observations([1, 2], bad, {"left"})

    def test_multiview_inputs_require_distinguishable_frames(self):
        from unittest.mock import MagicMock

        from exokern_birch.inference import collect

        x = np.arange(18, dtype="uint8").reshape(2, 3, 3)
        sources = {"a": "a", "b": "b"}
        unscaled = {"mean": 0.0, "std": 1.0, "eps": 1e-8}
        doc = {
            "contract": {"images": sources},
            "keys": ["a", "b"],
            "names": ["0", "1"],
            "shapes": [[1, 3, 2, 3]] * 2,
            "normalize": {"a": unscaled, "b": unscaled},
        }

        def native(rgb):
            tensors = {}
            for key, image in rgb.items():
                tensor = MagicMock()
                tensor.detach.return_value.cpu.return_value.numpy.return_value = (
                    image.transpose(2, 0, 1).astype(np.float32) / 255
                )
                tensors[key] = tensor
            return collect(tensors, sources)

        for op in (native, lambda rgb: runtime.inputs_for(doc, rgb)):
            for second in (x, x.copy(), np.asfortranarray(x)):
                with self.assertRaisesRegex(ValueError, "identical.*a.*b"):
                    op({"a": x, "b": second})
            y = x.copy()
            y[0, 0, 1] += 1
            op({"a": x, "b": y})

    def test_provider_is_explicit_cpu_only_and_never_silently_replaced(self):
        import hashlib
        from unittest.mock import MagicMock, patch

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "model.onnx").write_bytes(b"model")
            doc = {"model_sha256": hashlib.sha256(b"model").hexdigest(), "names": ["robot_state"]}
            ort = MagicMock()
            ort.__version__ = "test"
            cpu = "CPUExecutionProvider"
            apple = "CoreMLExecutionProvider"
            ort.get_available_providers.return_value = [cpu]
            session = ort.InferenceSession.return_value
            session.get_providers.return_value = [cpu]
            entry = MagicMock()
            entry.name = "robot_state"
            session.get_inputs.return_value = [entry]
            with patch.dict("sys.modules", {"onnxruntime": ort}):
                runtime.cpu_session(root, doc, 2, "default")
                self.assertEqual(ort.InferenceSession.call_args.kwargs["providers"], [cpu])
                for choice in ("coreml-cpu", "auto", "azure"):
                    with self.assertRaises(ValueError):
                        runtime.cpu_session(root, doc, 2, "default", choice)
                ort.get_available_providers.return_value = [apple, cpu]
                with self.assertRaisesRegex(ValueError, "provider"):
                    runtime.cpu_session(root, doc, 2, "default", "coreml-cpu")
                session.get_providers.return_value = [apple, cpu]
                runtime.cpu_session(root, doc, 2, "default", "coreml-cpu")
                selected = ort.InferenceSession.call_args.kwargs["providers"]
                self.assertEqual(selected[0][0], apple)
                self.assertEqual(selected[0][1]["MLComputeUnits"], "CPUOnly")
                self.assertEqual(selected[1], cpu)
                with self.assertRaisesRegex(ValueError, "export"):
                    runtime.cpu_session(
                        root, dict(doc, names=["state"]), 2, "default", "coreml-cpu"
                    )

    def test_wrong_task_id_or_input_changes_fingerprint(self):
        x = {"state": np.asarray([1, 2], np.float32)}
        h = runtime.input_digest(x, "A", 10.0)
        self.assertNotEqual(runtime.input_digest(x, "A", 10.1), h)
        self.assertNotEqual(runtime.input_digest(x, "B", 10.0), h)
        self.assertNotEqual(runtime.input_digest({"state": x["state"][::-1]}, "A", 10.0), h)


@unittest.skipUnless(
    os.getenv("TEST_ONNX") and os.getenv("REPLAY_DATA") and os.getenv("PUSHT_MODELS"),
    "local ONNX conversion test",
)
class ConvertedModel(unittest.TestCase):
    def test_export_transfer_compare_and_changed_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            policy = Path(os.environ["PUSHT_MODELS"]) / "act_pusht"
            mapping = EX / "policy/pusht.json"
            reference, target, bundle = (folder / i for i in ("torch", "converted", "bundle"))
            output = invoke(
                "infer",
                policy,
                os.environ["REPLAY_DATA"],
                mapping,
                reference,
                "--frames",
                "4",
                "--save-inputs",
            )
            self.assertEqual(output.returncode, 0, output.stderr)
            exporter = invoke("export-onnx", policy, mapping, bundle, "--standalone")
            self.assertEqual(exporter.returncode, 0, exporter.stderr)
            entry_path = bundle / "deploy.py"
            self.assertEqual(
                json.loads(exporter.stdout)["deploy_sha256"], runtime.edge.digest(entry_path)
            )
            with np.load(reference / "inputs" / "000000.npz", allow_pickle=False) as first:
                obs = {k: first[k] for k in first}
            spec = json.loads((bundle / "bundle.json").read_text())
            self.assertEqual(spec["names"][0], "robot_state")
            src = next(iter(spec["contract"]["images"].values()))
            entry = runpy.run_path(str(entry_path))["predict"]
            state, rgb = obs["observation.state"], obs[src]
            expected = runtime.predict(
                runtime.cpu_session(bundle, spec, 2, "default")[0], spec, obs
            )[0]
            np.testing.assert_allclose(entry(state, rgb), expected, rtol=0, atol=1e-5)
            np.testing.assert_allclose(
                entry(state.tolist(), {src: rgb}), expected, rtol=0, atol=1e-5
            )
            with self.assertRaises(ValueError):
                entry(state, rgb[:-1])
            payload = (bundle / "model.onnx").read_bytes()
            self.assertNotIn(b"pkg.torch.onnx.stack_trace", payload)
            self.assertNotIn(os.fsencode(Path.home().as_posix() + "/"), payload)
            digest = json.loads(exporter.stdout)["artifact_sha256"]
            args = ("infer-onnx", bundle, reference / "inputs", target, "--expected", digest)
            run = invoke(*args)
            self.assertEqual(run.returncode, 0, run.stderr)
            limits = {
                "max_error": [0.002, 0.002],
                "min_samples": 4,
                "deadline_ms": 2000,
                "max_misses": 0,
                "candidate_sha256": digest,
            }
            result = runtime.edge.compare(
                load(reference / "trace.json"), load(target / "trace.json"), limits
            )
            self.assertEqual(result["status"], "matches_replay", result)
            self.assertEqual(result["comparisons"], 400)
            self.assertNotEqual(digest, load(reference / "trace.json")["artifact_sha256"])
            p = reference / "inputs" / "000000.npz"
            with np.load(p, allow_pickle=False) as record:
                data = dict(record)
            data["observation.state"][0] += 1
            np.savez(p, **data)
            out = invoke(*args[:3], folder / "invalid", *args[4:])
            self.assertEqual(out.returncode, 2)
            self.assertIn("input digest", out.stderr)
            self.assertFalse((folder / "invalid").exists())
