import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from support import EX, ROOT, load, run


def sample():
    return {
        "seed": "unchanged",
        "holdout_count": 1,
        "views": [
            {
                "name": "joint",
                "hz": 25,
                "gripper": "open_to_closed",
                "sources": {"0": "takeA", "1": "takeB", "2": "takeC"},
            },
            {
                "name": "pose",
                "hz": 10,
                "gripper": "open_to_closed",
                "sources": {"Y": "takeB", "X": "takeA", "Z": "takeC"},
            },
        ],
    }


class GroupSplit(unittest.TestCase):
    def split(self, case, check=True):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "case.json"
            p.write_text(json.dumps(case))
            r = run("split", p, check=check)
            return r["result"] if check else r

    def test_order_is_irrelevant_and_groups_stay_together(self):
        data = sample()
        r = self.split(data)
        self.assertEqual((r["source_count"], r["overlap_count"]), (3, 3))
        self.assertEqual(len(r["train"]), 2)
        self.assertEqual(len(r["holdout"]), 1)
        self.assertFalse(set(r["holdout"]) & set(r["train"]))
        self.assertEqual(set(r["holdout"] + r["train"]), {"takeA", "takeB", "takeC"})
        data["views"].reverse()
        self.assertEqual(self.split(data)["holdout"], r["holdout"])
        self.assertTrue(r["different_rates"])

    def test_do_not_infer_identity_from_matching_episode_numbers(self):
        data = sample()
        data["views"][1]["sources"] = {"0": "new0", "1": "new1"}
        data["views"][1]["gripper"] = "closed_to_open"
        r = self.split(data)
        self.assertEqual((r["source_count"], r["overlap_count"]), (5, 0))
        self.assertTrue(r["different_gripper_conventions"])

    def test_no_source_is_not_an_independent_sample(self):
        data = sample()
        data["views"][1]["sources"]["X"] = ""
        self.assertEqual(self.split(data, False).returncode, 2)
        data = sample()
        data["holdout_count"] = 3
        self.assertEqual(self.split(data, False).returncode, 2)

    def test_published_yam_versions_share_sources(self):
        data = load(EX / "learning" / "groups.json")
        r = self.split(data)
        self.assertEqual((r["overlap_count"], r["source_count"]), (200, 200))
        self.assertEqual((len(r["train"]), len(r["holdout"])), (160, 40))
        self.assertFalse(r["different_gripper_conventions"])
        self.assertEqual(len(set(r["train"] + r["holdout"])), 200)

    @unittest.skipUnless(os.environ.get("YAM_DIR"), "optional raw files not supplied")
    def test_real_release_reproduces_audit_without_executing_pickle(self):
        p = subprocess.run(
            [sys.executable, str(ROOT / "evaluations" / "yam_audit.py"), os.environ["YAM_DIR"]],
            check=False,
            text=True,
            capture_output=True,
        )
        self.assertEqual(p.returncode, 0, p.stderr)
        r = json.loads(p.stdout)
        self.assertEqual(r["groups"], load(EX / "learning" / "groups.json"))
        self.assertEqual(r["audit"], load(EX / "learning" / "audit.json"))
        self.assertEqual(r["audit"]["joint_rows"], 76307)
        # The card gives 30,523. Counted timestamps and matching action records give 30,462.
        self.assertEqual(r["audit"]["pose_rows"], 30462)
        self.assertEqual(r["audit"]["pairs_beating_shift"], 200)
        self.assertEqual(r["audit"]["different_actions"], 284)
        self.assertEqual(r["audit"]["excluded_conflicts"], {"168": 302})
        self.assertEqual(r["audit"]["different_states"], 302)
        self.assertLess(r["audit"]["paired_mae"], 0.05)
        self.assertLess(r["audit"]["paired_mae"] * 5, r["audit"]["shifted_mae"])
