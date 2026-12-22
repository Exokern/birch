import argparse
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from exokern_birch.skill.scripts import project
from lab_support import profile_dict, recording

from exokern_birch.streams import Profile


class StationTests(unittest.TestCase):
    def setUp(self):
        try:
            from exokern_birch import station
        except ImportError as exc:
            self.fail(str(exc))
        self.api = station
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "case"
        project.initialize(
            self.root,
            argparse.Namespace(
                goal="Check measurement", id="demo", demo=True, lang="en", track="engineering"
            ),
        )
        self.profile = Profile.model_validate(profile_dict())

    def test_short_reads_cannot_be_recorded_as_complete_files(self):
        source = self.root / "frame.bin"
        source.write_bytes(b"full observation")
        for partial in (b"", b"full"):
            with (
                self.subTest(partial=partial),
                patch.object(Path, "open", return_value=io.BytesIO(partial)),
                self.assertRaisesRegex(ValueError, "complete local copy"),
            ):
                self.api.file_hash(source)

    def test_an_input_replaced_during_a_read_is_rejected(self):
        source = self.root / "frame.bin"
        source.write_bytes(b"first")
        other = self.root / "other.bin"
        other.write_bytes(b"later")

        class SwappingReader(io.BytesIO):
            def read(self, size):
                if self.tell() == 0:
                    other.replace(source)
                return super().read(size)

        with (
            patch.object(Path, "open", return_value=SwappingReader(b"first")),
            self.assertRaisesRegex(ValueError, "changed"),
        ):
            self.api.file_hash(source)

    def open(self):
        s = self.api.Station(self.root, self.profile, origin="simulation", source_id="example-take")
        self.addCleanup(s.close)
        return s

    def take(self, s):
        s.start()
        for p in recording():
            s.ingest(p)
        return s.stop()

    def test_one_writer_no_double_start_no_implicit_save(self):
        s = self.open()
        with self.assertRaises(RuntimeError):
            self.open()
        with self.assertRaises(ValueError):
            s.stop()
        s.start()
        with self.assertRaises(ValueError):
            s.start()
        s.stop()
        self.assertEqual(s.state, "review")
        with self.assertRaises(ValueError):
            s.start()

    def test_no_previous_preview_frame_carries_over_to_a_new_take(self):
        s = self.open()
        for p in recording():
            s.ingest(p)
        self.assertTrue(s.latest)
        s.start()
        self.assertEqual(s.latest, {})
        self.assertFalse(s.fresh("camera.wrist"))
        s.stop()
        self.assertFalse(s.review["audit"]["eligible"])

    def test_pending_review_requires_the_matching_profile(self):
        s = self.open()
        self.take(s)
        s.close()
        other = Profile.model_validate(dict(self.profile.model_dump(), robot="Other rig"))
        with self.assertRaisesRegex(ValueError, "pending.*profile"):
            self.api.Station(self.root, other, origin="simulation", source_id="another")
        self.assertEqual(self.open().state, "review")

    def test_save_survives_restart_and_updates_project_attribution(self):
        s = self.open()
        r = self.take(s)
        self.assertTrue(r["audit"]["eligible"])
        saved = s.decide(r["id"], "keep", {}, "good run")
        self.assertEqual(saved["source_id"], "example-take")
        self.assertEqual(saved["decision"], "keep")
        self.assertEqual(s.state, "idle")
        s.close()
        self.assertEqual(self.open().library()[0]["note"], "good run")
        meta, events, _ = project.read(self.root)
        self.assertEqual(
            project.status(self.root, meta, events)["trials"][0]["basis"], "simulation"
        )

    def test_failed_and_discarded_are_preserved_but_excluded(self):
        s = self.open()
        for decision in ("failed", "discard"):
            r = self.take(s)
            result = s.decide(r["id"], decision, {}, "")
            self.assertFalse(result["exportable"])
            self.assertTrue(
                (self.root / "evidence" / "episodes" / r["id"] / "capture.mcap").exists()
            )
        self.assertEqual(len(s.library()), 2)

    def test_missing_command_or_interrupted_take_blocks_export(self):
        s = self.open()
        s.start()
        for p in recording():
            if p.stream != "action":
                s.ingest(p)
        s.close()
        s = self.open()
        self.assertEqual(s.state, "review")
        self.assertIn("missing:action", s.review["audit"]["blockers"])
        self.assertFalse(s.decide(s.review["id"], "keep", {}, "")["exportable"])

    def test_previously_reviewed_recording_cannot_be_substituted(self):
        s = self.open()
        r = self.take(s)
        (self.root / "evidence" / "episodes" / r["id"] / "capture.mcap").write_bytes(b"x")
        with self.assertRaises(ValueError):
            s.decide(r["id"], "keep", {}, "")
        self.assertEqual(s.state, "review")

    def test_bad_decision_or_stale_id_leaves_state_unchanged(self):
        s = self.open()
        r = self.take(s)
        for key, decision, tags in [
            ("another", "keep", {}),
            (r["id"], "start", {}),
            (r["id"], "keep", {"zone": "foo"}),
        ]:
            with self.assertRaises(ValueError):
                s.decide(key, decision, tags, "")
        self.assertEqual(s.state, "review")

    def test_lost_decision_is_not_a_pending_review_after_restart(self):
        s = self.open()
        review = self.take(s)
        s.decide(review["id"], "failed", {}, "")
        pending = self.take(s)
        s.close()
        directory = self.root / "evidence/episodes/000001"
        (directory / "decision.json").unlink()
        resumed = self.open()
        self.assertEqual(resumed.review["id"], pending["id"])
        resumed.decide(pending["id"], "keep", {}, "")
        self.assertEqual(resumed.state, "idle")
        self.assertFalse((directory / "decision.json").exists())
        self.assertEqual(resumed.library()[-1]["decision"], "unverified")

    def test_lost_folder_does_not_recycle_an_episode_number(self):
        s = self.open()
        review = self.take(s)
        s.decide(review["id"], "failed", {}, "")
        s.close()
        (self.root / "evidence/episodes/000001").rename(self.root / "backup")
        resumed = self.open()
        self.assertEqual(self.take(resumed)["id"], "000002")
        self.assertEqual(resumed.library()[0]["decision"], "unverified")

    def test_changed_capture_is_visible_at_handoff_even_after_later_trials(self):
        from exokern_birch import station

        s = self.open()
        review = self.take(s)
        s.decide(review["id"], "keep", {}, "")
        for _ in range(6):
            review = self.take(s)
            s.decide(review["id"], "keep", {}, "")
        (self.root / "evidence/episodes/000001/capture.mcap").write_bytes(b"changed")
        with patch.object(project, "checked_decision", side_effect=AssertionError("read old take")):
            station.context(self.root)
        state = project.status(self.root, *project.read(self.root)[:2])
        self.assertEqual(state["trials"][0]["review"], ["recording_changed"])
        self.assertTrue(all(t["status"] == "documented" for t in state["trials"][1:]))
        summary = project.markdown(state)
        self.assertIn("000001", summary)
        self.assertIn("recording_changed", summary)

    def test_large_disk_reserve_blocks_recording(self):
        self.profile.reserve_mb = 10**12
        s = self.open()
        with self.assertRaises(ValueError):
            s.start()
        self.assertEqual(s.state, "idle")

    def test_replay_cannot_be_logged_as_real_or_shared_across_projects(self):
        with self.assertRaises(ValueError):
            self.api.Station(self.root, self.profile, origin="live", source_id=None)

    def test_knowledge_about_setup_changes_marks_a_capture_for_recheck(self):
        s = self.open()
        r = self.take(s)
        s.decide(r["id"], "keep", {}, "")
        meta, events, last = project.read(self.root)
        e = project.updated(
            self.root,
            {
                "project": "demo",
                "demo": True,
                "base": len(events),
                "changes": {"camera": {"source": "reported", "value": "other"}},
            },
            meta,
            len(events),
        )
        import hashlib

        project.append(
            self.root / "history" / f"{len(events) + 1:08d}.json",
            {"previous": last, "event": e, "digest": hashlib.sha256(project.encode(e)).hexdigest()},
        )
        self.assertTrue(s.library()[0]["context_changed"])
        status = project.status(self.root, *project.read(self.root)[:2])
        self.assertEqual(status["trials"][0]["status"], "stale")
        self.assertIn("context_changed", status["trials"][0]["review"])
