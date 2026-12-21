"""The same JSON diagnostics should be usable by a person or a strict release check."""

import json
import unittest

from portable import invoke
from support import ROOT


def strict(script, *files):
    return invoke(script, *files, options=("--strict",), check=False)


class StrictCLI(unittest.TestCase):
    def test_request_stale_and_clear(self):
        skill = "birch-robotics-engineer/scripts/request.py"
        root = ROOT / "skills/birch-robotics-engineer/assets"
        scene = json.loads((root / "scene.json").read_text())
        request = root / "pick.json"
        self.assertEqual(strict(skill, request, scene).returncode, 0)
        scene["now_ns"] *= 50
        r = strict(skill, request, scene)
        self.assertEqual(r.returncode, 3)
        self.assertEqual(json.loads(r.stdout)["status"], "clarify")

    def test_all_capabilities_have_to_match(self):
        skill = "robot-check/scripts/robot_check.py"
        root = ROOT / "skills/robot-check/assets"
        for case, expected in [("remapped", 0), ("missing", 3), ("shifted", 3)]:
            proc = strict(skill, root / "requirements.json", root / (case + ".json"))
            self.assertEqual(proc.returncode, expected, proc.stderr)
            self.assertEqual(bool(json.loads(proc.stdout)["recheck"]), expected == 3)

    def test_mixed_outcomes_block_but_positive_trial_can_pass(self):
        skill = "robot-task-verification/scripts/verify_task.py"
        root = ROOT / "skills/robot-task-verification/assets"
        plan = root / "dock.json"
        trials = json.loads((root / "dock-trials.json").read_text())
        result = strict(skill, plan, trials)
        self.assertEqual(result.returncode, 3)
        passed = [t["id"] for t in json.loads(result.stdout)["trials"] if t["status"] == "pass"]
        trials["trials"] = [t for t in trials["trials"] if t["id"] in passed and t["reported"]]
        self.assertEqual(strict(skill, plan, trials).returncode, 0)
        trials["trials"][0]["reported"] = False
        self.assertEqual(strict(skill, plan, trials).returncode, 3)
        self.assertEqual(strict(skill, plan, {}).returncode, 2)
