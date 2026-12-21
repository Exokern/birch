"""A transferred ACT bundle can be replayed without Torch or a robot."""

import importlib.util
import json
import os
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
            exporter = invoke("export-onnx", policy, mapping, bundle)
            self.assertEqual(exporter.returncode, 0, exporter.stderr)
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
