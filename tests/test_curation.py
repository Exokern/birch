"""Quality at the level of reviewed takes and distinct source demonstrations."""

import argparse
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from exokern_birch.skill.scripts import project
from lab_support import profile_dict, recording

from exokern_birch.station import Station
from exokern_birch.streams import Profile


class LibraryCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "case"
        project.initialize(
            self.root,
            argparse.Namespace(
                goal="Audit source recordings",
                id="assembly",
                lang="de",
                demo=True,
                track="engineering",
            ),
        )
        self.profile = Profile.model_validate(
            dict(profile_dict(), coverage={"position": ["center", "rear-left", "rear-right"]})
        )

    def add(
        self, source, decision="keep", shift=0.0, position="center", skip=None, delay=0, motion=1
    ):
        s = Station(self.root, self.profile, origin="simulation", source_id=source)
        self.addCleanup(s.close)
        key = s.start()
        for item in recording():
            if skip and item.stream == skip:
                continue
            if item.stream in ("state", "action"):
                item = replace(item, data=(shift + motion * item.data[0], item.data[1]))
            s.ingest(replace(item, t_ns=item.t_ns + delay))
        s.stop()
        record = s.decide(key, decision, {"position": position}, "inspection")
        s.close()
        return record


class Curation(LibraryCase):
    def audit(self, **kw):
        from exokern_birch.curation import audit

        return audit(self.root, **kw)

    def test_report_unseen_pairs_even_where_all_marginals_are_represented(self):
        self.profile = Profile.model_validate(
            dict(
                self.profile.model_dump(),
                coverage={"position": ["center", "rear-left"], "yaw": ["zero", "tilted"]},
            )
        )
        for key, position, yaw in [("A", "center", "zero"), ("B", "rear-left", "tilted")]:
            s = Station(self.root, self.profile, origin="simulation", source_id=key)
            self.addCleanup(s.close)
            s.start()
            for p in recording():
                if p.stream == "state" and key == "B":
                    p = replace(p, data=(p.data[0] + 0.1, p.data[1]))
                s.ingest(p)
            r = s.stop()
            s.decide(r["id"], "keep", {"position": position, "yaw": yaw}, "")
            s.close()
        audit = self.audit()
        self.assertEqual(audit["missing"], {"position": [], "yaw": []})
        self.assertEqual(
            audit["missing_pairs"],
            [{"position": "center", "yaw": "tilted"}, {"position": "rear-left", "yaw": "zero"}],
        )

    def test_repeated_bytes_and_formats_are_not_new_demonstrations(self):
        self.add("original")
        self.add("renamed-copy", delay=400000000, position="rear-left")
        self.add("original", shift=0.2, position="rear-left")
        self.add("other", shift=0.9, position="rear-right")
        result = self.audit()
        self.assertEqual(result["selected"], ["000001", "000004"])
        self.assertEqual(
            result["coverage"], {"position": {"center": 1, "rear-left": 0, "rear-right": 1}}
        )
        self.assertEqual(result["missing"], {"position": ["rear-left"]})
        self.assertIn("duplicate_content", result["episodes"][1]["excluded"])
        self.assertIn("repeat_source", result["episodes"][2]["excluded"])
        self.assertAlmostEqual(result["episodes"][0]["motion"]["path"][0], 1.0)
        self.assertEqual(result["episodes"][0]["motion"]["peak_speed"][0], 1.0)
        self.assertEqual(result["start_range"][0], [0.0, 0.9])

    def test_per_take_reference_labels_are_not_a_change_to_the_instrument(self):
        for k, pos in enumerate(("center", "rear-left")):
            self.profile.reference_tags = {"position": pos}
            self.add(str(k), position=pos, shift=0.45 * k)
        report = self.audit()
        self.assertEqual(report["selected"], ["000001", "000002"])
        self.assertEqual(report["profile"]["reference_tags"], {})
        self.assertEqual(report["coverage"]["position"]["rear-left"], 1)

    def test_disjoint_clips_share_a_split_group_without_recounting_overlaps(self):
        from exokern_birch.curation import choose

        records = [self.add("bag", shift=k / 10) for k in range(4)]
        for rec, bounds in zip(records, [[0, 10], [10, 20], [9, 15], None]):
            rec["source_window_ns"] = bounds
        self.assertEqual([r["id"] for r in choose(records, self.profile)], ["000001", "000002"])
        self.assertIn("repeat_source", records[2]["excluded"])
        self.assertIn("repeat_source", records[3]["excluded"])

    def test_changed_file_is_excluded_from_visible_coverage_and_review(self):
        from exokern_birch.station import library, verified_take

        self.add("original")
        (self.root / "evidence/episodes/000001/capture.mcap").write_bytes(b"changed")
        self.assertIn("integrity", library(self.root)[0]["excluded"])
        self.add("other", shift=0.1)
        entry = self.root / "evidence/episodes/000002/decision.json"
        entry.write_text(entry.read_text().replace("center", "changed"))
        with self.assertRaisesRegex(ValueError, "decision"):
            verified_take(self.root, "000002")

    def test_saved_measurements_keep_their_declared_source_interval(self):
        s = Station(
            self.root,
            self.profile,
            origin="simulation",
            source_id="bag",
            source_window_ns=[1000000000, 2100000000],
        )
        self.addCleanup(s.close)
        key = s.start()
        for item in recording():
            s.ingest(item)
        s.stop()
        r = s.decide(key, "keep", {}, "checked")
        self.assertEqual(r["source_window_ns"], [1000000000, 2100000000])
        self.assertEqual(self.audit()["selected"], [key])
        s.close()
        with self.assertRaisesRegex(ValueError, "window"):
            Station(
                self.root,
                self.profile,
                origin="simulation",
                source_id="bag",
                source_window_ns=[2, 1],
            )

    def test_failures_and_diagnostics_are_never_positives(self):
        self.add("A", "failed")
        self.add("B", "discard")
        self.add("C", skip="action")
        result = self.audit()
        self.assertFalse(result["selected"])
        self.assertIn("failed", result["episodes"][0]["excluded"])
        self.assertIn("missing:action", result["episodes"][2]["excluded"])

    def test_reserved_evaluation_episodes_cannot_become_training_examples(self):
        self.profile = Profile.model_validate(dict(self.profile.model_dump(), purpose="evaluation"))
        record = self.add("reserved")
        self.assertIn("reserved_for_evaluation", record["audit"]["blockers"])
        self.assertFalse(self.audit()["selected"])

    def test_new_goal_requires_new_review_even_without_hardware_change(self):
        self.add("A")
        _, _, previous = project.read(self.root)
        import hashlib

        event = {
            "project": "assembly",
            "base": 1,
            "demo": True,
            "goal": "Transfer a different part",
        }
        project.append(
            self.root / "history" / "00000002.json",
            {
                "previous": previous,
                "event": event,
                "digest": hashlib.sha256(project.encode(event)).hexdigest(),
            },
        )
        self.assertEqual(self.audit()["selected"], [])
        self.assertIn("context_changed", self.audit()["episodes"][0]["excluded"])

    def test_substituted_recording_or_changed_review_excluded(self):
        self.add("A")
        self.add("B", shift=0.2)
        folder = self.root / "evidence" / "episodes"
        (folder / "000001" / "capture.mcap").write_bytes(b"corrupted")
        r = folder / "000002" / "decision.json"
        r.write_text(r.read_text().replace('"center"', '"rear-left"'))
        a = self.audit()
        self.assertEqual(a["selected"], [])
        for e in a["episodes"]:
            self.assertIn("integrity", e["excluded"])

    def test_an_empty_or_incomplete_review_cannot_admit_a_recording(self):
        from exokern_birch.station import library, verified_take

        self.add("A")
        take = self.root / "evidence/episodes/000001"
        saved = (take / "review.json").read_bytes()
        for review in (b"{}", b'{"id":"000001"}'):
            with self.subTest(review=review):
                (take / "review.json").write_bytes(review)
                self.assertEqual(self.audit()["selected"], [])
                self.assertIn("integrity", library(self.root)[0]["excluded"])
                with self.assertRaisesRegex(ValueError, "review"):
                    verified_take(self.root, "000001")
        (take / "review.json").write_bytes(saved)
        self.assertEqual(self.audit()["selected"], ["000001"])

    def test_a_lost_decision_is_reported_and_only_its_take_is_excluded(self):
        from exokern_birch.station import library

        self.add("A")
        self.add("B", shift=0.3)
        (self.root / "evidence/episodes/000001/decision.json").unlink()
        result = self.audit()
        self.assertEqual(result["selected"], ["000002"])
        for rows in (result["episodes"], library(self.root)):
            by_id = {row["id"]: row for row in rows}
            self.assertIn("000001", by_id)
            self.assertIn("integrity", by_id["000001"]["excluded"])

    def test_derived_targets_require_a_separate_decision(self):
        self.profile.action_kind = "derived"
        self.profile.derivation = "Future pose reconstruction, test only"
        self.add("A")
        self.assertEqual(self.audit()["selected"], [])
        self.assertEqual(self.audit(allow_derived=True)["selected"], ["000001"])

    def test_inconsistent_active_schemas_require_explicit_selection(self):
        self.add("A")
        self.profile.robot = "Other robot"
        self.add("B", shift=0.3)
        with self.assertRaisesRegex(ValueError, "profile"):
            self.audit()
        self.assertEqual(self.audit(profile=self.profile)["selected"], ["000002"])

    def test_changed_configuration_cannot_enter_the_current_selection(self):
        self.add("A")
        _, _, previous = project.read(self.root)
        import hashlib

        event = {
            "project": "assembly",
            "base": 1,
            "demo": True,
            "changes": {"tool": {"value": "new", "source": "reported"}},
        }
        project.append(
            self.root / "history" / "00000002.json",
            {
                "previous": previous,
                "event": event,
                "digest": hashlib.sha256(project.encode(event)).hexdigest(),
            },
        )
        self.assertEqual(self.audit()["selected"], [])
        self.assertIn("context_changed", self.audit()["episodes"][0]["excluded"])
