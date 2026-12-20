import json
import tempfile
import unittest
from pathlib import Path

from support import EX, load, run

D = EX / "variant"


class LatchTest(unittest.TestCase):
    def test_a_unchanged_and_mirrored_b_check(self):
        out = run("latch", D / "geometry.json", D / "traces.json")["result"]
        self.assertEqual(out["inspection_x_mm"], {"A": -6, "B": 6})
        self.assertEqual(out["false_positive_ids"], ["a-2", "b-2"])
        self.assertEqual(out["open_ids"], ["b-3"])
        self.assertEqual(out["results"]["a-1"], "confirmed")
        self.assertEqual(out["results"]["b-1"], "confirmed")
        self.assertEqual(out["results"]["b-4"], "rejected")
        self.assertEqual(out["qualification"], "open")

    def change(self, data, check=True):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "data.json"
            p.write_text(json.dumps(data))
            return run("latch", D / "geometry.json", p, check=check)

    def test_inactive_probe_is_not_latch_evidence(self):
        trace = load(D / "traces.json")[3]
        trace["signals"] = [{"x_mm": -6, "locked": True}]
        self.assertEqual(self.change([trace])["result"]["results"][trace["id"]], "unknown")

    def test_held_out_variants_include_failure_and_missing_witness(self):
        unseen = [
            {
                "id": "hold" + str(i),
                "variant": "B",
                "end_reached": True,
                "signals": [{"x_mm": 6.1, "locked": v}],
            }
            for i, v in enumerate([False, True, None])
        ]
        self.assertEqual(
            self.change(unseen)["result"]["results"],
            {"hold0": "rejected", "hold1": "confirmed", "hold2": "unknown"},
        )

    def test_do_not_treat_string_or_integer_as_boolean(self):
        row = load(D / "traces.json")[0]
        row["signals"][0]["locked"] = "false"
        self.assertEqual(self.change([row], False).returncode, 2)

    def test_conflicting_readings_are_not_a_pass(self):
        row = load(D / "traces.json")[0]
        row["signals"].append({"x_mm": -6.1, "locked": False})
        self.assertEqual(self.change([row])["result"]["results"][row["id"]], "unknown")
