"""The portable skill interprets coverage in upstream reviews, without editing a dataset."""

import json
import tempfile
import unittest
from pathlib import Path

from support import ROOT, load, run


def reports():
    dataset = {
        "path": "private/source",
        "episodes": 3,
        "frames": 300,
        "codebase_version": "3.0",
        "fps": 30.0,
        "features_not_checked": {},
    }
    rdq = {
        "report_version": 1,
        "tool": {"name": "rdq", "version": "0.3.5"},
        "dataset": dataset,
        "findings": [],
        "not_checked": [],
    }
    doctor = {
        "version": "0.3.0",
        "dataset_path": dataset["path"],
        "total_episodes": 3,
        "total_frames": 300,
        "fps": 30,
        "codebase_version": "v3.0",
        "overall_severity": "PASS",
        "checks": [
            {
                "name": "Kinematic Feasibility",
                "severity": "PASS",
                "messages": [{"severity": "PASS", "message": "Skipped: no --urdf given"}],
            }
        ],
    }
    return rdq, doctor


class ReportAdapter(unittest.TestCase):
    def review(self, first, second, *, check=True):
        with tempfile.TemporaryDirectory() as temp:
            files = [Path(temp) / f"input-{i}.json" for i in range(2)]
            for p, d in zip(files, (first, second), strict=True):
                p.write_text(json.dumps(d))
            out = run("dataset-reports", *files, check=check)
            if not check:
                return out
            self.assertEqual([e["role"] for e in out["inputs"]], ["rdq", "doctor"])
            self.assertNotIn("private/source", json.dumps(out))
            self.assertEqual(out["result"]["measured_joint_motion"], "unverified")
            return out["result"]

    def test_published_reports_on_the_three_local_samples(self):
        data = load(ROOT / "docs/evidence/dataset-reviews.json")
        rows = {}
        for pair in data["pairs"]:
            key = pair["doctor"]
            rows[key] = self.review(data["reports"][pair["sample"]], data["doctor"][key])
        self.assertEqual(
            {k: v["status"] for k, v in rows.items()},
            {
                "trivien": "review",
                "lerobot": "review",
                "joint": "conflict",
                "kinematics_release": "incomplete",
                "kinematics_source": "incomplete",
            },
        )
        self.assertEqual(rows["kinematics_release"]["doctor"]["action_limits"], "unsupported")
        self.assertEqual(rows["kinematics_source"]["doctor"]["headline"], "PASS")
        self.assertEqual(rows["kinematics_source"]["doctor"]["action_limits"], "skipped")
        yam = rows["joint"]
        self.assertEqual(yam["rdq"]["frames"] - yam["doctor"]["frames"], 302)
        self.assertEqual(yam["worst_finding"], "failure")
        (padding,) = rows["trivien"]["rdq"]["findings"]
        self.assertEqual(
            (padding["check"], len(padding["episodes"])), ("episodes.idle_padding", 13)
        )
        self.assertEqual(rows["lerobot"]["rdq"]["findings"], [])
        self.assertEqual(rows["lerobot"]["doctor"]["issues"][0]["check"], "Action Quality")

    def test_idle_filter_has_no_gain_on_unchanged_holdouts(self):
        from statistics import fmean

        evidence = ROOT / "docs/evidence"
        trial = load(evidence / "dataset-reviews.json")["idle_comparison"]
        learning = load(evidence / "learning.json")["models"]["so101"]
        runs = trial["measurements"]["runs"]
        self.assertEqual(trial["measurements"]["source"], learning["source"]["source_sha256"])
        self.assertEqual([r["seed"] for r in runs], trial["plan"]["seeds"])
        self.assertEqual([len(r["excluded"]) for r in runs], [12, 11, 9])
        for r in runs:
            self.assertEqual(len(set(r["holdout"])), 10)
            self.assertTrue(set(r["holdout"]).isdisjoint(r["excluded"]))
            full, kept = r["original"], r["filtered"]
            self.assertEqual(full["n"] + full["frames"], 84695 - 50)
            self.assertEqual(full["frames"], kept["frames"])
            self.assertLess(kept["n"], full["n"])
            self.assertEqual(full["persistence"], kept["persistence"])
            for fit in full, kept:
                error = fmean(a / s for a, s in zip(fit["axis_rmse"], r["scale"], strict=True))
                self.assertAlmostEqual(error, fit["scaled"], places=12)
            self.assertLess(full["persistence"], full["scaled"])
            self.assertLess(full["scaled"], kept["scaled"])

    def test_skipped_kinematics_cannot_be_a_pass(self):
        rdq, doctor = reports()
        r = self.review(rdq, doctor)
        self.assertEqual(r["status"], "incomplete")
        self.assertEqual(r["doctor"]["action_limits"], "skipped")
        doctor["version"] = "0.2.0"
        doctor["overall_severity"] = "FAIL"
        doctor["checks"] = [
            {
                "name": "kinematics",
                "severity": "FAIL",
                "messages": [{"severity": "FAIL", "message": "Unknown check: kinematics"}],
            }
        ]
        r = self.review(rdq, doctor)
        self.assertEqual(r["status"], "incomplete")
        self.assertEqual(r["doctor"]["action_limits"], "unsupported")

    def test_guidance_for_real_warnings_and_incomplete_reads(self):
        rdq, doctor = reports()
        row = doctor["checks"][0]
        row.update(
            name="Action Quality", messages=[{"severity": "WARN", "message": "private/source"}]
        )
        rdq["findings"] = [
            {"severity": "warning", "episodes": [1, 2], "check": "episodes.idle_padding"}
        ]
        r = self.review(rdq, doctor)
        self.assertEqual(r["doctor"]["issues"][0]["check"], "Action Quality")
        self.assertEqual(r["worst_finding"], "warning")
        self.assertIn("holdout", r["next_step"])
        rdq["findings"].append({"severity": "info", "episodes": [], "check": "info.partial_read"})
        r = self.review(rdq, doctor)
        self.assertEqual(r["status"], "incomplete")
        self.assertIn("rdq_skipped", r["gaps"])
        rdq["dataset"]["frames"] += 302
        row["messages"][0]["severity"] = "FAIL"
        r = self.review(rdq, doctor)
        self.assertEqual(r["worst_finding"], "failure")
        self.assertEqual(r["status"], "conflict")
        self.assertIn("shards", r["next_step"])

    def test_known_report_shape_is_not_enough_for_kinematics(self):
        rdq, doctor = reports()
        row = doctor["checks"][0]
        row["messages"][0]["message"] = (
            "Checking 6/6 action dims against kinematic limits from a URDF"
        )
        doctor["version"] = "0.4.0"
        self.assertEqual(self.review(rdq, doctor)["doctor"]["action_limits"], "unverified")
        doctor["version"] = "0.3.0"
        row["messages"].append(
            {"severity": "WARN", "message": "no velocity limit declared, skipping this dim"}
        )
        self.assertEqual(self.review(rdq, doctor)["doctor"]["action_limits"], "skipped")
        rdq["findings"] = [{"severity": "critical", "episodes": [], "check": "tasks.missing"}]
        self.assertEqual(self.review(rdq, doctor)["worst_finding"], "failure")

    def test_partial_coverage_and_units_take_priority_over_headline(self):
        rdq, doctor = reports()
        row = doctor["checks"][0]
        for note in [
            "Checking 2/3 action dims against kinematic limits",
            "grip: no finite values, skipping this dim",
            "waist: likely unit mismatch",
        ]:
            row["messages"][0]["message"] = note
            self.assertEqual(self.review(rdq, doctor)["status"], "incomplete")
        row["messages"][0]["message"] = (
            "Checking 3/3 action dims against kinematic limits from a URDF"
        )
        r = self.review(rdq, doctor)
        self.assertEqual(r["doctor"]["action_limits"], "reported")
        self.assertEqual(r["status"], "no_findings")
        rdq["not_checked"] = ["video"]
        self.assertEqual(self.review(rdq, doctor)["status"], "incomplete")

    def test_one_report_cannot_silently_clear_another(self):
        rdq, doctor = reports()
        doctor["checks"][0]["name"] = "Action Quality"
        doctor["checks"][0]["messages"][0]["message"] = "Checked"
        issue = {
            "severity": "warning",
            "check": "episodes.idle_padding",
            "episodes": [1],
            "message": "private/source",
        }
        rdq["findings"] = [issue]
        r = self.review(rdq, doctor)
        self.assertEqual(r["status"], "review")
        self.assertEqual(r["rdq"]["findings"][0]["episodes"], [1])
        rdq["dataset"]["frames"] = 310
        r = self.review(rdq, doctor)
        self.assertEqual(r["status"], "conflict")
        self.assertEqual(r["differences"], ["frames"])
        self.assertEqual((r["rdq"]["frames"], r["doctor"]["frames"]), (310, 300))
        doctor["dataset_path"] = "other"
        self.assertEqual(self.review(rdq, doctor, check=False).returncode, 2)

    def test_reject_malformed_inputs_and_avoid_claims_for_untested_versions(self):
        rdq, doctor = reports()
        doctor["checks"] = []
        self.assertEqual(self.review(rdq, doctor, check=False).returncode, 2)
        rdq, doctor = reports()
        rdq["dataset"]["frames"] = True
        self.assertEqual(self.review(rdq, doctor, check=False).returncode, 2)
        rdq, doctor = reports()
        rdq["tool"]["version"] = "9.9.9"
        self.assertEqual(self.review(rdq, doctor)["status"], "incomplete")
