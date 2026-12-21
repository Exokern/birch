"""Check cycle denominators, false success and measurement uncertainty offline."""

import copy
import json
import tempfile
import unittest
from pathlib import Path

from portable import invoke
from test_verify_task import contract, trial, verify

SCRIPT = "robot-task-verification/scripts/verify_task.py"


class Cycles(unittest.TestCase):
    def test_threshold_straddled_by_error_bound_is_not_a_pass_or_failure(self):
        cfg = contract()
        cfg["rules"][0]["absolute_error"] = 0.2
        for v, state in [
            (7.5, "unknown"),
            (7.4, "unknown"),
            (7.2, "fail"),
            (7.7, "pass"),
            (8, "pass"),
        ]:
            with self.subTest(value=v):
                result = verify(trial((8, v, 8)), cfg)
                self.assertEqual(result["trials"][0]["status"], state)
                if state == "unknown":
                    self.assertIn("uncertainty", str(result["trials"][0]["rules"][0]["issues"]))
                    self.assertFalse(result["false_positives"])
        cfg["rules"][0]["absolute_error"] = -0.1
        self.assertEqual(verify(trial(), cfg, check=False).returncode, 2)

    def test_equality_interval_and_shared_origins(self):
        cfg = contract()
        cfg["rules"][0].update(op="eq", threshold=1, absolute_error=0.2)
        self.assertEqual(verify(trial((1, 1, 1)), cfg)["unresolved"], ["dock-17"])
        self.assertEqual(verify(trial((0, 0, 0)), cfg)["false_positives"], ["dock-17"])
        cfg["rules"][0].update(op="ge", absolute_error=0.1, sources=["meter", "second"])
        cfg["lineage"] = {"second": ["nav"]}
        t = trial()
        t["observations"] += [dict(o, source="second", value=0) for o in t["observations"]]
        self.assertEqual(verify(t, cfg)["trials"][0]["status"], "unknown")

    def series(self, ids, trials, flags=(), check=True):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "schedule.json"
            p.write_text(json.dumps({"task": "dock", "cycles": ids}))
            return invoke(
                SCRIPT,
                contract(),
                {"task": "dock", "basis": "fixture", "trials": trials},
                options=["--series", p, *flags],
                check=check,
            )

    def test_missing_planned_cycle_is_visible_even_when_every_record_passes(self):
        ids = [{"id": "abc", "variant": "left"}, {"id": "dock-17", "variant": "right"}]
        result = self.series(ids, [trial()])
        self.assertEqual(result["series"]["missing"], ["abc"])
        self.assertEqual(
            result["series"]["total"],
            {"pass": 1, "fail": 0, "unknown": 0, "conflict": 0, "missing": 1},
        )
        self.assertEqual(result["series"]["pass_count_bounds"], [1, 2])
        self.assertIn("series", result["sha256"])
        self.assertEqual(self.series(ids, [trial()], ["--strict"], False).returncode, 3)

    def test_duplicate_or_unplanned_cycles_cannot_change_the_denominator(self):
        row = {"id": "a", "variant": "good"}
        for ids in [[row, row], [row], [], [dict(row, variant="")]]:
            self.assertEqual(self.series(ids, [trial()], check=False).returncode, 2)

    def test_series_uses_predeclared_order_instead_of_arrival_order(self):
        ids = [{"id": str(i), "variant": "A" if i % 2 else "B"} for i in range(7)]
        trials = [dict(trial((8, 0, 8)), id=str(i)) for i in [3, 6, 1, 2, 4]]
        out = self.series(ids, trials)["series"]
        self.assertEqual(out["longest_failure_run"], {"count": 4, "start": "1", "end": "4"})
        self.assertEqual(out["by_variant"]["B"]["missing"], 1)
        self.assertEqual(out["by_variant"]["A"]["fail"], 2)
        self.assertEqual(out["by_signal"]["power"]["fail"], 5)
        self.assertEqual(out["pass_count_bounds"], [0, 2])

    def test_counts_stay_separate_from_controller_reports(self):
        ids = [{"id": x, "variant": "A"} for x in ["p", "f", "u", "m"]]
        out = self.series(
            ids,
            [
                dict(trial(), id="p", reported=False),
                dict(trial((8, 0, 8)), id="f"),
                dict(trial(()), id="u"),
            ],
        )
        self.assertEqual(out["false_positives"], ["f"])
        self.assertEqual(out["false_negatives"], ["p"])
        self.assertEqual(out["series"]["pass_count_bounds"], [1, 3])
        self.assertEqual(out["series"]["missing"], ["m"])
        self.assertEqual(out["series"]["by_signal"]["power"]["fail"], 1)

    def test_thousand_expected_cycles_can_include_a_missing_record(self):
        ids = [{"id": str(i), "variant": "A"} for i in range(1000)]
        good = trial()
        out = self.series(
            ids, [dict(copy.copy(good), id=str(i)) for i in range(999)], ["--summary"]
        )
        self.assertNotIn("trials", out)
        self.assertEqual(out["series"]["pass_count_bounds"], [999, 1000])
        self.assertEqual(out["series"]["planned"], 1000)
        self.assertEqual(out["series"]["missing"], ["999"])
