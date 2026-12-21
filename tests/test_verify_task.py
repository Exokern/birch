"""Treat a bare endpoint and missing or contradictory observations as separate evidence."""

import copy
import unittest

from portable import invoke


def contract():
    return {
        "task": "dock",
        "controller": "nav",
        "rules": [
            {
                "signal": "power",
                "unit": "W",
                "op": "ge",
                "threshold": 7.5,
                "sources": ["meter"],
                "from_ms": 100,
                "through_ms": 300,
                "max_gap_ms": 120,
            }
        ],
    }


def trial(values=(8, 8, 8)):
    return {
        "id": "dock-17",
        "reported": True,
        "aligned": True,
        "observations": [
            {
                "signal": "power",
                "source": "meter",
                "independent": True,
                "unit": "W",
                "offset_ms": t,
                "value": v,
            }
            for t, v in zip((100, 200, 300), values)
        ],
    }


def verify(t, rule=None, check=True):
    tests = t if isinstance(t, list) else [t]
    return invoke(
        "robot-task-verification/scripts/verify_task.py",
        rule or contract(),
        {"task": "dock", "basis": "simulation", "trials": tests},
        check=check,
    )


class TaskVerification(unittest.TestCase):
    def test_docking_claim_cannot_replace_charge_measurement(self):
        good, bad, missing = trial(), trial((8, 0, 8)), trial(())
        bad["id"] = "dock-18"
        missing["id"] = "dock-19"
        out = verify([good, bad, missing])
        self.assertEqual(out["counts"], {"pass": 1, "fail": 1, "unknown": 1, "conflict": 0})
        self.assertEqual(out["false_positives"], ["dock-18"])
        self.assertEqual(out["unresolved"], ["dock-19"])
        self.assertEqual(out["trials"][1]["rules"][0]["failed_at_ms"], [200])
        self.assertEqual(out["authority"], "none")

    def test_a_stale_or_discontinuous_or_unattributed_trace_cannot_pass(self):
        for problem in (
            "late",
            "gap",
            "independence",
            "clock",
            "wrong_source",
            "wrong_unit",
            "null",
        ):
            t = trial()
            obs = t["observations"]
            if problem == "late":
                obs[0]["offset_ms"] = 101
            if problem == "gap":
                obs.pop(1)
            if problem == "independence":
                obs[1]["independent"] = False
            if problem == "clock":
                t["aligned"] = False
            if problem == "wrong_source":
                obs[0]["source"] = "nav"
            if problem == "wrong_unit":
                obs[2]["unit"] = "V"
            if problem == "null":
                obs[1]["value"] = None
            with self.subTest(problem=problem):
                self.assertEqual(verify(t)["unresolved"], ["dock-17"])

    def test_disagreeing_independent_meters_do_not_vote(self):
        cfg = contract()
        cfg["rules"][0]["sources"].append("bench")
        t = trial()
        t["observations"] += [dict(o, source="bench", value=0) for o in t["observations"]]
        out = verify(t, cfg)
        self.assertEqual(out["trials"][0]["status"], "conflict")
        self.assertEqual(out["false_positives"], [])
        self.assertEqual(out["unresolved"], ["dock-17"])

    def test_separate_conditions_and_negative_controller_report(self):
        cfg = contract()
        cfg["rules"].append(
            dict(cfg["rules"][0], signal="misalignment", unit="mm", op="le", threshold=1.0)
        )
        t = trial()
        t["reported"] = False
        self.assertEqual(verify(t, cfg)["trials"][0]["status"], "unknown")
        t["observations"] += [
            dict(o, signal="misalignment", unit="mm", value=0.5) for o in t["observations"]
        ]
        self.assertEqual(verify(t, cfg)["false_negatives"], ["dock-17"])
        t["observations"][-1]["value"] = 1.2
        self.assertEqual(verify(t, cfg)["trials"][0]["status"], "fail")

    def test_invalid_criteria_or_reused_id_rejected(self):
        t = trial()
        self.assertEqual(verify([t, copy.deepcopy(t)], check=False).returncode, 2)
        for change in (
            {"sources": ["nav"]},
            {"max_gap_ms": 0},
            {"threshold": True},
            {"op": "almost"},
            {"through_ms": 99},
            {"task": "wrong"},
        ):
            cfg = contract()
            cfg["rules"][0].update(change)
            with self.subTest(change=change):
                self.assertEqual(verify(t, cfg, check=False).returncode, 2)

    def test_unknown_flag_cannot_masquerade_as_false(self):
        t = trial((0, 0, 0))
        t["reported"] = None
        self.assertEqual(verify(t)["false_positives"], [])
        t["observations"][0]["value"] = True
        self.assertEqual(verify(t, check=False).returncode, 2)

    def test_telemetry_derived_from_controller_is_not_a_second_witness(self):
        rule = contract()
        rule["lineage"] = {"meter": ["aggregate"], "aggregate": ["nav"]}
        self.assertEqual(verify(trial(), rule)["trials"][0]["status"], "unknown")
        rule["lineage"] = {"meter": ["raw"], "nav": ["raw"]}
        self.assertEqual(verify(trial(), rule)["trials"][0]["status"], "unknown")
        rule["lineage"] = {"meter": ["raw"], "raw": ["meter"]}
        self.assertEqual(verify(trial(), rule, False).returncode, 2)

    def test_unknown_aggregate_over_duplicate_independent_claims(self):
        rule = contract()
        rule["rules"][0]["sources"].append("copy")
        rule["lineage"] = {"copy": ["meter"]}
        t = trial()
        t["observations"] += [dict(o, source="copy") for o in t["observations"]]
        self.assertEqual(verify(t, rule)["unresolved"], ["dock-17"])
