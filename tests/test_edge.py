"""Portable checks against matching traces and deliberately bad conversions."""

import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from portable import invoke

SCRIPT = "robot-policy-deployment/scripts/edge.py"


def traces():
    contract = {
        "state": {"names": ["a", "b"], "units": ["rad", "rad"], "semantics": "position"},
        "action": {"names": ["a", "b"], "units": ["rad", "rad"], "semantics": "absolute target"},
        "images": {"observation.image": "overhead"},
        "fps": 10,
        "robot": "fixture",
        "steps": 2,
    }
    case = {
        "schema": "birch.replay/1",
        "run_id": "a",
        "source_sha256": "f" * 64,
        "artifact_sha256": "f" * 64,
        "contract": contract,
        "device": "cpu",
        "runtime": "native",
        "samples": [
            {
                "id": str(i),
                "input_sha256": str(i) * 64,
                "prepared_sha256": "d" * 64,
                "actions": [[1, 2], [2, 3]],
                "ms": {"pre": 1, "policy": 4, "post": 2, "total": 8},
            }
            for i in range(5)
        ],
    }
    new = deepcopy(case)
    new["run_id"] = "b"
    return (
        case,
        new,
        {"min_samples": 5, "max_error": [0.1, 0.2], "deadline_ms": 10, "max_misses": 0},
    )


def compare(*cases, check=True):
    return invoke(SCRIPT, *cases, options=("compare",), check=check)


class EdgeTest(unittest.TestCase):
    def test_matches_entire_recorded_replay_without_any_permission(self):
        a, b, r = traces()
        b["samples"][0]["actions"][1][1] = 3.19
        out = compare(a, b, r)
        self.assertEqual(out["status"], "matches_replay")
        self.assertEqual(out["authority"], "none")
        self.assertEqual(out["hardware"], "unverified")
        self.assertEqual(out["candidate"]["ms"]["total"]["p95"], 8)
        self.assertAlmostEqual(out["worst_error"][1], 0.19)
        self.assertEqual(out["comparisons"], 10)

    def test_one_bad_final_action_and_one_late_prediction_count(self):
        a, b, r = traces()
        b["samples"][-1]["actions"][-1][0] = 2.11
        b["samples"][-1]["ms"]["total"] = 10.01
        out = compare(a, b, r)
        self.assertIn("action_error", out["issues"])
        self.assertIn("deadline_misses", out["issues"])
        self.assertEqual(out["candidate"]["misses"], 1)
        self.assertEqual(out["first_error"], {"id": "4", "step": 1, "axis": "a"})
        self.assertEqual(out["status"], "mismatch")

    def test_inputs_are_independent_of_labels_and_preprocessing(self):
        for change in ("input_sha256", "prepared_sha256", "id"):
            a, b, r = traces()
            b["samples"][0][change] = "a" * 64
            out = compare(a, b, r)
            self.assertNotEqual(out["status"], "matches_replay", change)
            self.assertIn(change, out["issues"])

    def test_machine_success_requires_exact_contract_and_model_lineage(self):
        for change in (
            "names",
            "units",
            "semantics",
            "image",
            "fps",
            "source",
            "artifact",
            "order",
        ):
            a, b, r = traces()
            target = b["contract"]["action"]
            if change == "names":
                target[change].reverse()
            if change == "units":
                target[change][0] = "deg"
            if change == "semantics":
                target[change] = "delta"
            if change == "image":
                b["contract"]["images"]["observation.image"] = "wrist"
            if change == "fps":
                b["contract"]["fps"] = 100
            if change == "source":
                b["source_sha256"] = "e" * 64
            if change == "artifact":
                b["artifact_sha256"] = "e" * 64
            if change == "order":
                b["samples"].reverse()
            out = compare(a, b, r)
            self.assertNotEqual(out["status"], "matches_replay", change)

    def test_converted_artifacts_require_explicit_accepted_digest(self):
        a, b, r = traces()
        b["artifact_sha256"] = "e" * 64
        r["candidate_sha256"] = "e" * 64
        self.assertEqual(compare(a, b, r)["status"], "matches_replay")
        r["candidate_sha256"] = "0" * 64
        self.assertIn("artifact_sha256", compare(a, b, r)["issues"])

    def test_insufficient_sample_size_and_self_comparison(self):
        a, b, r = traces()
        self.assertEqual(compare(a, a, r)["status"], "unknown")
        r["min_samples"] = 6
        self.assertEqual(compare(a, b, r)["status"], "unknown")
        b["samples"].pop()
        self.assertEqual(compare(a, b, r)["status"], "unknown")

    def test_malformed_inputs_rejected(self):
        for change in (
            "nan",
            "bool",
            "short",
            "negative",
            "duplicate",
            "lie",
            "null",
            "empty",
            "digest",
            "contract",
        ):
            a, b, r = traces()
            first = b["samples"][0]
            if change == "nan":
                first["actions"][0][0] = float("nan")
            if change == "bool":
                r["max_error"][0] = True
            if change == "short":
                first["actions"].pop()
            if change == "negative":
                r["deadline_ms"] = -1
            if change == "duplicate":
                b["samples"].append(first)
            if change == "lie":
                first["ms"]["policy"] = 45
            if change == "null":
                first["ms"]["pre"] = None
            if change == "empty":
                b["samples"] = []
            if change == "digest":
                first["input_sha256"] = "bad"
            if change == "contract":
                del b["contract"]["action"]["semantics"]
            self.assertEqual(compare(a, b, r, check=False).returncode, 2, change)


class LayoutTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.config = self.root / "config.json"
        self.config.write_text(
            json.dumps(
                {
                    "type": "act",
                    "input_features": {"observation.state": {"type": "STATE", "shape": [1]}},
                    "output_features": {"action": {"type": "ACTION", "shape": [1]}},
                }
            )
        )
        for role, proc in (("pre", "normalizer"), ("post", "unnormalizer")):
            (self.root / f"policy_{role}processor.json").write_text(
                json.dumps(
                    {
                        "steps": [
                            {
                                "registry_name": proc + "_processor",
                                "config": {},
                                "state_file": role + ".safetensors",
                            }
                        ]
                    }
                )
            )
            (self.root / (role + ".safetensors")).write_bytes(b"dummy")
        (self.root / "model.safetensors").write_bytes(b"placeholder")

    def inspect(self):
        return invoke(SCRIPT, self.root, options=("inspect",))

    def test_ordinary_checkpoint_does_not_need_a_birch_run(self):
        r = self.inspect()
        self.assertEqual(r["status"], "layout_present")
        self.assertEqual(r["runtime"], "unverified")
        self.assertFalse(r["birch_record"])
        (self.root / "run.json").write_text("{}")
        s = self.inspect()
        self.assertTrue(s["birch_record"])
        self.assertEqual(r["source_sha256"], s["source_sha256"])
        (self.root / "pre.safetensors").write_bytes(b"changed")
        self.assertNotEqual(self.inspect()["source_sha256"], s["source_sha256"])

    def test_vqbet_requires_one_rgb_view_and_explicit_time_dimensions(self):
        cfg = json.loads(self.config.read_bytes())
        cfg.update(type="vqbet", n_obs_steps=5, action_chunk_size=5, n_action_pred_token=3)
        cfg["input_features"]["observation.image"] = {"type": "VISUAL", "shape": [3, 96, 96]}
        self.config.write_text(json.dumps(cfg))
        self.assertEqual(self.inspect()["status"], "layout_present")
        for change in (
            {"n_obs_steps": True},
            {"action_chunk_size": 0},
            {"n_action_pred_token": None},
            {"input_features": {"observation.image": {}}},
            {"input_features": dict(cfg["input_features"], extra={})},
        ):
            with self.subTest(change=change):
                self.config.write_text(json.dumps(cfg | change))
                self.assertEqual(self.inspect()["status"], "unsupported")

    def test_missing_processor_statistics_or_weights_are_incomplete(self):
        for name in ("pre.safetensors", "model.safetensors", "config.json"):
            (self.root / name).unlink()
            self.assertEqual(self.inspect()["status"], "incomplete")

    def test_no_escaping_state_or_untrusted_step(self):
        p = self.root / "policy_preprocessor.json"
        for data in (
            {"registry_name": "normalizer_processor", "state_file": "../other.safetensors"},
            {"class": "external.module", "registry_name": "device_processor"},
            {"registry_name": "undocumented"},
        ):
            p.write_text(json.dumps({"steps": [data]}))
            self.assertNotEqual(self.inspect()["status"], "layout_present")

    def test_symlink_is_not_a_trusted_local_model(self):
        model = self.root / "model.safetensors"
        model.unlink()
        model.symlink_to("post.safetensors")
        self.assertNotEqual(self.inspect()["status"], "layout_present")


class BoundaryDiagnostics(unittest.TestCase):
    def test_every_bad_value_is_counted_and_first_error_differs_from_peak(self):
        a, b, r = traces()
        b["samples"][0]["actions"][1][1] += 0.3
        b["samples"][4]["actions"][1][1] += 0.9
        detail = compare(a, b, r)
        self.assertEqual(detail["axis_violations"], [0, 2])
        self.assertEqual(detail["first_error"]["id"], "0")
        self.assertEqual(detail["peak_at"][1], {"id": "4", "step": 1})
        self.assertEqual(
            invoke(SCRIPT, a, b, r, options=("compare", "--strict"), check=False).returncode, 3
        )
        b["samples"] = a["samples"]
        self.assertEqual(
            invoke(SCRIPT, a, b, r, options=("compare", "--strict"), check=False).returncode, 0
        )
