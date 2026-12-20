import json
import tempfile
import unittest
from pathlib import Path

from support import EX, load, run

D = EX / "selection" / "candidates.json"


class Selection(unittest.TestCase):
    def choose(self, data, check=True):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "input.json"
            p.write_text(json.dumps(data))
            r = run("compare", p, check=check)
            return r["result"] if check else r

    def test_brand_and_order_are_irrelevant_in_three_cases(self):
        for case, expected, route in [
            (0, "one", "reuse"),
            (1, "two", "adapter"),
            (2, None, "open"),
        ]:
            data = load(D)
            a, b = data["options"][1:]
            if case >= 1:
                a["checks"]["interfaces"] = False
            if case == 2:
                b["checks"]["acceptance"] = False
            before = self.choose(data)
            self.assertEqual(before["choice"], expected)
            self.assertEqual(before["route"], route)
            a["brand"], b["brand"] = b["brand"], a["brand"]
            data["options"].reverse()
            self.assertEqual(self.choose(data), before)

    def test_missing_or_failed_mandatory_requirement_cannot_be_outweighed(self):
        for val in (None, False):
            data = load(D)
            data["options"][1]["checks"]["license"] = val
            r = self.choose(data)
            self.assertEqual(r["choice"], "two")
            self.assertEqual(r["options"]["one"]["status"], "untested" if val is None else "failed")

    def test_no_version_different_benchmark_missing_measurement_are_untested(self):
        for field, value in [
            ("version", ""),
            ("benchmark", "other"),
            ("values", {}),
            ("evidence", None),
            ("checks", {}),
        ]:
            data = load(D)
            data["options"][1][field] = value
            r = self.choose(data)
            self.assertEqual(r["options"]["one"]["status"], "untested")
            self.assertEqual(r["choice"], "two")

    def test_a_draw_is_not_decided_by_order(self):
        data = load(D)
        data["options"][2]["values"] = data["options"][1]["values"]
        r = self.choose(data)
        self.assertIsNone(r["choice"])
        self.assertEqual(r["route"], "tie")

    def test_reweighting_within_task_can_change_decision(self):
        data = load(D)
        data["options"][1]["values"]["monthly_cost"] = 270
        self.assertEqual(self.choose(data)["choice"], "two")
        data["metrics"]["monthly_cost"]["weight"] = 0.1
        self.assertEqual(self.choose(data)["choice"], "one")

    def test_incomplete_input_cannot_trigger_build(self):
        data = load(D)
        del data["options"][1]["version"]
        data["options"][2]["kind"] = "build"
        r = self.choose(data)
        self.assertIsNone(r["choice"])
        self.assertEqual(r["route"], "open")

    def test_gates_cannot_be_bypassed_with_bad_input(self):
        for field, value in [
            ("baseline", "missing"),
            ("mandatory", []),
            ("mandatory", ["safety"]),
            ("metrics", {}),
        ]:
            data = load(D)
            data[field] = value
            p = self.choose(data, False)
            self.assertEqual(p.returncode, 2)
            self.assertIn("invalid input", p.stderr)
