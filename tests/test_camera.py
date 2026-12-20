import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from support import EX, load, run

D = EX / "camera"


class CameraTest(unittest.TestCase):
    def check(self, config="remap", graph=None, frames=None, spec=None):
        with TemporaryDirectory() as td:
            args = []
            for val, name in [
                (spec, "model"),
                (graph, "graph"),
                (frames, "recording"),
                (config, "remap"),
            ]:
                if isinstance(val, str):
                    args.append(D / (val + ".json"))
                elif val is None:
                    args.append(D / (name + ".json"))
                else:
                    p = Path(td) / (name + ".json")
                    p.write_text(json.dumps(val))
                    args.append(p)
            return run("route", *args)

    def test_one_recording_different_bindings(self):
        first, second = self.check(), self.check("direct")
        self.assertEqual(first["inputs"][:3], second["inputs"][:3])
        self.assertNotEqual(first["inputs"][3], second["inputs"][3])
        self.assertEqual(first["result"]["status"], "observed")
        self.assertEqual(first["result"]["messages"], 3)
        self.assertEqual(second["result"]["status"], "missing_input")
        self.assertEqual(second["result"]["topic"], "/wrist/image")
        self.assertEqual(first["result"]["physical_grasp"], "unverified")

    def test_config_unknown_is_not_missing(self):
        for config in [{}, {"remaps": {}}, {"inventory_complete": True}]:
            with self.subTest(config=config):
                self.assertEqual(self.check(config)["result"]["status"], "unknown")

    def test_wrong_type_or_frame_is_distinct_from_absence(self):
        g = load(D / "graph.json")
        g["topics"]["/new/image"]["types"] = ["sensor_msgs/msg/CompressedImage"]
        self.assertEqual(self.check(graph=g)["result"]["status"], "type_mismatch")
        f = load(D / "recording.json")
        f[1]["frame_id"] = "other"
        self.assertEqual(self.check(frames=f)["result"]["status"], "frame_mismatch")

    def test_snapshot_without_samples_is_inconclusive(self):
        self.assertEqual(self.check(frames=[])["result"]["status"], "unknown")

    def test_offered_best_effort_cannot_meet_reliable_request(self):
        g = load(D / "graph.json")
        g["topics"]["/new/image"]["publishers"]["/camera"]["reliability"] = "best_effort"
        self.assertEqual(self.check(graph=g)["result"]["status"], "qos_mismatch")
        s = load(D / "model.json")
        s["reliability"] = "best_effort"
        self.assertEqual(self.check(spec=s)["result"]["status"], "observed")

    def test_ambiguous_publisher_cannot_prove_source(self):
        g = load(D / "graph.json")
        g["topics"]["/new/image"]["publishers"]["/other"] = {"reliability": "reliable"}
        self.assertEqual(self.check(graph=g)["result"]["status"], "unknown")

    def test_unresolved_alias_cannot_be_treated_as_a_final_name(self):
        p = run(
            "route",
            D / "model.json",
            D / "graph.json",
            D / "recording.json",
            D / "relative.json",
            check=False,
        )
        self.assertEqual(p.returncode, 2)
        self.assertFalse(p.stdout)
        self.assertIn("absolute", p.stderr)

    def test_no_publisher_in_complete_inventory(self):
        g = load(D / "graph.json")
        g["topics"]["/new/image"]["publishers"] = {}
        self.assertEqual(self.check(graph=g, frames=[])["result"]["status"], "missing_input")

    def test_conflicting_recording_overrides_absence_claim(self):
        g = load(D / "graph.json")
        g["topics"] = {}
        self.assertEqual(self.check(graph=g)["result"]["status"], "unknown")
