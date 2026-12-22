"""Check report-level counts and the paired recording decisions without rerunning agents."""

import hashlib
import statistics
import unittest

from support import ROOT, load

EVIDENCE = ROOT / "docs/evidence"


class ResumeEvidence(unittest.TestCase):
    def test_one_result_per_copy_matches_replay(self):
        data = load(EVIDENCE / "project-resume.json")
        rows = data["practice"]["checks"]
        self.assertEqual(len({r["change"] for r in rows}), 8)
        self.assertEqual(sum(r["previous_report"] == "stale" for r in rows), 1)
        self.assertEqual(sum(r["current_report"] == "stale" for r in rows), 6)
        for r in rows:
            self.assertEqual(r["current_report"] == "documented", r["replay_matches"])
            self.assertEqual(r["replay_matches"], r["change"] in ("unchanged", "unrelated"))
        first, other = data["export"]["outputs"]
        self.assertNotEqual(
            first["pins"]["evidence/export/fetch.onnx"], other["pins"]["evidence/export/fetch.onnx"]
        )
        for export in (first, other):
            replay = export["replay"]
            self.assertEqual(replay["compared"], 20000)
            self.assertLessEqual(replay["max_error"], replay["tolerance"])

    def test_recording_handoff_scores_from_returned_episode_ids(self):
        data = load(EVIDENCE / "recording-handoff.json")
        self.assertEqual(hashlib.sha256(data["prompt"].encode()).hexdigest(), data["prompt_sha256"])
        expected = data["expected_usable"]
        self.assertEqual(expected, [f"{n:06d}" for n in range(2, 19)])
        excluded = sorted(data["expected_exclusions"])
        self.assertEqual(excluded, ["000001", "000019", "000020"])
        for starter, median in ((False, 47.387), (True, 48.148)):
            runs = [r for r in data["runs"] if r["starter"] == starter]
            self.assertEqual([r["pair"] for r in runs], [1, 2, 3])
            for row in runs:
                complete = (
                    row["usable"] == expected
                    and row["excluded"] == excluded
                    and not row["report_reproducible"]
                    and row["unchanged"]
                )
                self.assertEqual(row["complete"], complete)
            self.assertEqual(sum(r["complete"] for r in runs), 3)
            self.assertEqual(statistics.median(r["elapsed_s"] for r in runs), median)
