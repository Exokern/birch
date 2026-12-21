"""The presence of a publisher never establishes the model's actual input slot."""

import unittest
from copy import deepcopy

from portable import invoke

SCRIPT = "robot-check/scripts/robot_check.py"


def pair():
    spec = {"capabilities": {"grasp": ["wrist", "view"], "localize": ["view"]}, "inputs": {}}
    data = {
        "basis": "simulation",
        "session": "run-1",
        "inventory_complete": True,
        "clock_error_ms": 0,
        "remaps": {"/wrist": "/new"},
        "streams": {},
        "consumers": {"policy": []},
    }
    for t in (0, 40_000_000, 80_000_000):
        data["consumers"]["policy"].append({"ns": t + 2_000_000, "slots": []})
    for i, (name, src) in enumerate((("wrist", "/new"), ("view", "/view"))):
        props = {
            "shape": [240, 320, 3],
            "calibration": name + "-1",
            "frame": name,
            "encoding": "rgb8",
        }
        spec["inputs"][name] = {
            "topic": "/" + name,
            "slot": i,
            "consumer": "policy",
            "match": props,
            "max_gap_ms": 42,
            "max_age_ms": 5,
        }
        data["streams"][src] = {"properties": dict(props), "samples": []}
        for j, r in enumerate(data["consumers"]["policy"]):
            sample = {"ns": r["ns"] - 2_000_000, "sha256": str(j + 1 + 4 * i) * 64}
            data["streams"][src]["samples"].append(sample)
            r["slots"].append(dict(sample, stream=src, slot=i))
    return spec, data


class RobotCheck(unittest.TestCase):
    def test_valid_remap_survives_but_missing_input_only_affects_its_consumers(self):
        req, seen = pair()
        result = invoke(SCRIPT, req, seen)
        self.assertEqual(result["capabilities"], {"grasp": "matched", "localize": "matched"})
        self.assertEqual(result["hardware"], "unverified")
        self.assertEqual(result["inputs"]["wrist"]["receipts"], 3)
        other = deepcopy(seen)
        other["remaps"] = {}
        result = invoke(SCRIPT, req, other, options=())
        self.assertEqual(result["capabilities"], {"grasp": "mismatch", "localize": "matched"})
        self.assertIn("missing_stream", result["inputs"]["wrist"]["issues"])
        other["inventory_complete"] = False
        self.assertEqual(invoke(SCRIPT, req, other)["capabilities"]["grasp"], "unknown")

    def test_missing_first_camera_moves_other_image_to_wrong_slot(self):
        req, d = pair()
        for r in d["consumers"]["policy"]:
            r["slots"].pop(0)
            r["slots"][0]["slot"] = 0
        out = invoke(SCRIPT, req, d)
        self.assertEqual(out["capabilities"]["localize"], "mismatch")
        self.assertIn("slot_shift", out["inputs"]["view"]["issues"])

    def test_publisher_alone_or_missing_final_mapping_does_not_prove_delivery(self):
        req, d = pair()
        del d["consumers"]
        self.assertEqual(invoke(SCRIPT, req, d)["capabilities"]["localize"], "unknown")
        req, d = pair()
        del d["remaps"]
        self.assertEqual(invoke(SCRIPT, req, d)["capabilities"]["grasp"], "unknown")

    def test_same_shape_wrong_payload_or_frame_or_calibration_is_rejected(self):
        for change in ("content", "frame", "calibration", "encoding", "shape"):
            req, d = pair()
            if change == "content":
                d["consumers"]["policy"][1]["slots"][1]["sha256"] = "0" * 64
            else:
                d["streams"]["/view"]["properties"][change] = "bad"
            with self.subTest(change=change):
                self.assertEqual(invoke(SCRIPT, req, d)["inputs"]["view"]["status"], "mismatch")

    def test_undocumented_calibration_and_clocks(self):
        req, d = pair()
        del d["streams"]["/view"]["properties"]["calibration"]
        self.assertEqual(invoke(SCRIPT, req, d)["inputs"]["view"]["status"], "unknown")
        req, d = pair()
        d["clock_error_ms"] = None
        self.assertEqual(invoke(SCRIPT, req, d)["inputs"]["view"]["status"], "unknown")
        d["clock_error_ms"] = 4
        self.assertIn("age_budget", invoke(SCRIPT, req, d)["inputs"]["view"]["issues"])

    def test_a_single_slow_inference_input_cannot_hide_behind_mean_rate(self):
        req, d = pair()
        d["consumers"]["policy"][-1]["ns"] += 7_000_000
        row = invoke(SCRIPT, req, d)["inputs"]["wrist"]
        self.assertEqual(row["worst_age_ms"], 9)
        self.assertIn("age_budget", row["issues"])
        self.assertIn("delivery_gap", row["issues"])

    def test_bad_metadata_or_duplicate_slot_is_an_error(self):
        for change in ("gap", "slot", "undefined", "bad_bool", "digest", "time"):
            req, d = pair()
            if change == "gap":
                req["inputs"]["view"]["max_gap_ms"] = False
            if change == "slot":
                d["consumers"]["policy"][1]["slots"][1]["slot"] = 0
            if change == "undefined":
                req["capabilities"]["grasp"] = ["unlisted"]
            if change == "bad_bool":
                d["inventory_complete"] = "yes"
            if change == "digest":
                d["streams"]["/view"]["samples"][0]["sha256"] = "no"
            if change == "time":
                d["consumers"]["policy"][1]["ns"] = 0
            self.assertEqual(invoke(SCRIPT, req, d, check=False).returncode, 2, change)

    def test_action_semantics_and_axis_order(self):
        req, d = pair()
        for name in ("wrist", "view"):
            req["inputs"][name]["match"] = {
                "axes": ["x", "y"],
                "quantity": "delta",
                "units": ["mm", "mm"],
            }
        d["streams"]["/new"]["properties"] = {
            "axes": ["y", "x"],
            "quantity": "absolute",
            "units": ["m", "m"],
        }
        row = invoke(SCRIPT, req, d)["inputs"]["wrist"]
        self.assertEqual(row["status"], "mismatch")
        for k in ("axes", "quantity", "units"):
            self.assertIn("different_" + k, row["issues"])

    def test_unknown_time_reference_never_makes_ages_look_valid(self):
        req, d = pair()
        d["clock_error_ms"] = None
        d["consumers"]["policy"][0]["ns"] = 1
        self.assertIsNone(invoke(SCRIPT, req, d)["inputs"]["view"]["worst_age_ms"])

    def test_before_comparison_marks_only_newly_failing_capabilities(self):
        import json
        import tempfile
        from pathlib import Path

        req, d = pair()
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "previous.json"
            path.write_text(json.dumps(d))
            d["streams"]["/new"]["properties"]["frame"] = "wrong"
            out = invoke(SCRIPT, req, d, options=("--before", path))
            self.assertEqual(out["lost_matches"], ["grasp"])
            self.assertEqual(out["previous"]["localize"], "matched")

    def test_receipt_index_cannot_temporarily_reuse_an_old_sample(self):
        req, d = pair()
        record = d["consumers"]["policy"]
        record[-1]["slots"][0] = record[0]["slots"][0]
        self.assertIn("age_budget", invoke(SCRIPT, req, d)["inputs"]["wrist"]["issues"])

    def test_unverified_consumer_from_empty_evidence_does_not_fail_others(self):
        req, d = pair()
        d["consumers"]["policy"] = []
        out = invoke(SCRIPT, req, d)
        self.assertEqual(set(out["capabilities"].values()), {"unknown"})
