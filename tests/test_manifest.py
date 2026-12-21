"""Replay each published task against its own declared outcome contract."""

import importlib.util
import json
import unittest

from exokern_birch.robot_task_verification.scripts.verify_task import evaluate
from support import EX, ROOT, SKILL, load


def manifest(directory):
    import yaml

    return yaml.safe_load((directory / "robot_skill.yaml").read_bytes())


def trial(name, reported, *obs):
    return {"id": name, "reported": reported, "observations": list(obs), "aligned": True}


def sample(signal, source, unit, value, time):
    return {
        "signal": signal,
        "source": source,
        "unit": unit,
        "value": value,
        "offset_ms": time,
        "independent": True,
    }


@unittest.skipUnless(importlib.util.find_spec("yaml"), "requires the test extra")
class Store(unittest.TestCase):
    def test_mobile_and_catalog_criteria(self):
        examples = json.loads((SKILL / "assets/store.json").read_bytes())
        local = [item for item in examples if item["repo"] == "Exokern/birch"]
        self.assertEqual(len(local), 3)
        for item in local:
            spec = manifest((ROOT / item["path"]).parent)
            self.assertEqual(spec["schema_version"], "0.3")
            self.assertEqual("v" + spec["version"], item["ref"])
            self.assertIn("success_criterion", spec)
        assets = ROOT / "skills/robot-task-verification/assets"
        goal = manifest(ROOT / "store/mobile-dock")["success_criterion"]
        self.assertEqual(goal, load(assets / "dock.json"))
        result = evaluate(goal, load(assets / "dock-trials.json"))
        self.assertTrue(result["false_positives"])
        self.assertTrue(result["unresolved"])

    def test_latch_probe_moves_with_geometry(self):
        goal = manifest(ROOT / "store/variant-latch")["success_criterion"]
        g = load(EX / "variant/geometry.json")
        trials = []
        for r in load(EX / "variant/traces.json"):
            x = g["path_mm"][-1][0] + g["parts"][r["variant"]]["latch_x_mm"]
            relevant = [o for o in r["signals"] if abs(o["x_mm"] - x) <= g["probe_tolerance_mm"]]
            obs = [
                sample("locked", "latch-probe", "binary", int(o["locked"]), 0)
                for o in relevant
                if o["locked"] is not None
            ]
            trials.append(trial(r["id"], r["end_reached"], *obs))
        r = evaluate(goal, {"task": "inspect-latch", "basis": "fixture", "trials": trials})
        self.assertEqual(r["false_positives"], ["a-2", "b-2"])
        self.assertEqual(r["unresolved"], ["b-3"])
        self.assertEqual(r["counts"]["pass"], 2)

    @unittest.skipUnless(importlib.util.find_spec("mujoco"), "requires the simulation extra")
    def test_part_rest_is_independent_from_the_tool(self):
        from exokern_birch.scara import experiment

        goal = manifest(EX / "manifest")["success_criterion"]
        trials = []
        for mode in ("none", "miss", "early_release"):
            result = experiment(intervention=mode)
            obs = sample("rest_s", "fixture-observer", "s", result["rest_s"], 9500)
            trials.append(trial(mode, bool(result["reached"]), obs))
        trials.append(trial("missing", True))
        out = evaluate(goal, {"task": "stable-transfer", "basis": "simulation", "trials": trials})
        self.assertEqual([x["status"] for x in out["trials"]], ["pass", "fail", "fail", "unknown"])
        self.assertEqual(out["unresolved"], ["missing"])
        self.assertIn("miss", out["false_positives"])
