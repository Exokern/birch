"""Falsification cases for clock declarations, reference events and current input checks."""

import argparse
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from exokern_birch.skill.scripts import project
from lab_support import profile_dict, recording
from test_cli import invoke

from exokern_birch.curation import audit
from exokern_birch.station import Station
from exokern_birch.streams import Profile


def proof(profile):
    from exokern_birch.timing import fingerprint

    stamps = {
        "state": "measurement",
        "action": "issued",
        "camera.wrist": "exposure",
        "camera.outside": "exposure",
    }
    streams = {
        key: {
            "source_clock": "hardware-counter",
            "timeline": "common",
            "stamp": stamps[key],
            "uncertainty_ms": 0.25,
        }
        for key in profile.channels()
    }
    return {
        "profile_sha256": fingerprint(profile),
        "session": "isolated-rig-a",
        "method": "Independently captured common trigger",
        "streams": streams,
        "valid_until_ns": 5_000_000_000,
        "events": [
            {
                "id": str(i),
                "t_ns": {
                    "state": t,
                    "camera.wrist": t + 1_000_000,
                    "camera.outside": t + 2_000_000,
                },
            }
            for i, t in enumerate([100000000, 300000000, 550000000])
        ],
    }


class Timing(unittest.TestCase):
    def setUp(self):
        from exokern_birch import timing

        self.api = timing
        self.profile = Profile.model_validate(profile_dict())
        self.proof = proof(self.profile)

    def check(self, **kw):
        return self.api.preflight(self.profile, self.proof, **kw)

    def test_a_shared_clock_is_a_claim_and_file_time_is_not_exposure(self):
        self.assertIsNone(self.check()["observed_skew_ms"])
        self.assertEqual(self.check(skew_ms=0)["observed_skew_ms"], 0)
        self.assertEqual(self.api.preflight(self.profile)["status"], "unverified")
        self.assertEqual(self.check()["status"], "event_checked")
        self.assertAlmostEqual(self.check()["bound_ms"], 2.5)
        self.proof["streams"]["camera.wrist"]["stamp"] = "arrival"
        self.assertIn("stamp_semantics:camera.wrist", self.check()["issues"])
        self.assertEqual(self.check()["status"], "inconsistent")

    def test_measured_offset_uncertainty_skew_and_drift_share_one_budget(self):
        self.assertEqual(
            self.check(start_ns=1_000_000_000, end_ns=2_000_000_000, skew_ms=4)["status"],
            "event_checked",
        )
        self.assertIn("timing_budget", self.check(skew_ms=10)["issues"])
        self.proof["events"][-1]["t_ns"]["camera.outside"] += 1_500_000
        result = self.check(start_ns=1_000_000_000, end_ns=4_000_000_000)
        self.assertIn("timing_budget", result["issues"])
        self.assertGreater(result["max_drift_ppm"], 3000)

    def test_old_or_partial_evidence_fails_closed(self):
        self.assertIn(
            "timing_expired", self.check(start_ns=6_000_000_000, end_ns=6_100_000_000)["issues"]
        )
        self.assertIn(
            "timing_expired", self.check(start_ns=50_000_000, end_ns=300_000_000)["issues"]
        )
        self.proof["events"][1]["t_ns"].pop("camera.wrist")
        self.assertIn("event_incomplete", self.check()["issues"])
        self.proof = proof(self.profile)
        self.proof["events"][2]["t_ns"]["state"] = 20
        self.assertIn("event_order", self.check()["issues"])
        self.profile.cameras["wrist"].hz = 24
        self.assertIn("timing_profile_changed", self.check()["issues"])

    def test_different_clocks_need_an_explicit_upstream_mapping_and_an_event(self):
        self.proof["streams"]["camera.wrist"]["source_clock"] = "camera"
        self.assertIn("clock_domains", self.check()["issues"])
        self.profile.clock = "aligned"
        self.proof["profile_sha256"] = self.api.fingerprint(self.profile)
        self.assertIn("mapping_missing", self.check()["issues"])
        self.proof["mapping"] = (
            "Timestamps remapped upstream using recorded trigger edges. Residuals from other pulses."
        )
        self.assertEqual(self.check()["status"], "event_checked")
        self.proof["streams"]["action"]["source_clock"] = "other"
        self.assertIn("event_incomplete", self.check()["issues"])

    def test_held_action_without_independent_stamps_and_unknown_clocks(self):
        self.profile.clock = "unknown"
        self.proof = proof(self.profile)
        self.assertEqual(self.check()["status"], "inconsistent")
        self.assertIn("clock_unverified", self.check()["issues"])
        self.proof["streams"]["action"]["stamp"] = "measurement"
        self.assertIn("stamp_semantics:action", self.check()["issues"])


class Live(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "lab"
        project.initialize(
            self.root,
            argparse.Namespace(goal="pilot", lang="en", id="lab", track="engineering", demo=False),
        )
        self.profile = Profile.model_validate(profile_dict())

    def station(self, evidence=None):
        s = Station(self.root, self.profile, origin="live", source_id=None, timing=evidence)
        self.addCleanup(s.close)
        return s

    def feed(self, s, offset=0):
        for item in recording():
            s.ingest(replace(item, t_ns=item.t_ns + offset))

    def test_clock_choice_alone_never_makes_a_training_series(self):
        s = self.station()
        self.feed(s)
        self.assertTrue(s.preflight()["pilot_only"])
        with self.assertRaisesRegex(ValueError, "pilot"):
            s.start()
        key = s.start(diagnostic=True)
        self.feed(s, 1_100_000_000)
        s.stop()
        take = s.decide(key, "keep", {}, "timing pilot")
        self.assertFalse(take["exportable"])
        self.assertIn("diagnostic_only", take["audit"]["blockers"])
        self.assertIn("clock_evidence_missing", take["audit"]["blockers"])
        self.assertEqual(audit(self.root)["selected"], [])

    def test_verified_live_preview_then_expiration_and_reset(self):
        evidence = proof(self.profile)
        evidence["valid_until_ns"] = 5_300_000_000
        s = self.station(evidence)
        s.ingest(next(recording()))
        with self.assertRaisesRegex(ValueError, "pilot"):
            s.start()
        self.feed(s, 20_000_000)
        self.assertFalse(s.preflight()["pilot_only"])
        key = s.start()
        self.feed(s, 1_200_000_000)
        s.stop()
        t = s.decide(key, "keep", {}, "confirmed")
        self.assertEqual(t["audit"]["timing"]["status"], "event_checked")
        self.assertEqual(audit(self.root)["selected"], [key])
        self.assertEqual(t["audit"]["timing"]["session"], "isolated-rig-a")
        self.assertEqual(audit(self.root)["episodes"][0]["timing"]["status"], "event_checked")
        self.assertIn("reference", audit(self.root)["episodes"][0]["timing"]["scope"].lower())
        self.feed(s, 2_300_000_000)
        self.assertFalse(s.preflight()["pilot_only"])
        key = s.start()
        self.feed(s, 3_600_000_000)
        s.stop()
        r = s.decide(key, "keep", {}, "expired")
        self.assertIn("timing_expired", r["audit"]["blockers"])
        self.assertFalse(r["exportable"])
        self.feed(s)
        self.assertIn("clock_reset", s.preflight()["issues"])

    def test_evidence_must_last_at_least_the_minimum_take(self):
        evidence = proof(self.profile)
        evidence["valid_until_ns"] = 2_500_000_000
        s = self.station(evidence)
        self.feed(s)
        check = s.preflight()
        self.assertIn("timing_window_short", check["issues"])
        self.assertEqual(check["timing_window"]["earliest_end_ns"], 2_804_000_000)
        with self.assertRaisesRegex(ValueError, "pilot"):
            s.start()
        s.start(diagnostic=True)

    def test_a_live_series_cannot_start_on_reference_events_still_in_the_future(self):
        evidence = proof(self.profile)
        last = evidence["events"][-1]["t_ns"]
        for key in last:
            last[key] += 2_000_000_000
        s = self.station(evidence)
        self.feed(s)
        self.assertIn("reference_ahead", s.preflight()["issues"])
        with self.assertRaisesRegex(ValueError, "pilot"):
            s.start()
        self.feed(s, 1_020_000_000)
        self.assertFalse(s.preflight()["pilot_only"])

    def test_a_gap_or_jump_back_cannot_hide_in_a_good_median_rate(self):
        s = self.station(proof(self.profile))
        s.ingest(next(recording()))
        self.feed(s, 50_000_000)
        self.assertIn("gap:state", s.preflight()["issues"])
        with self.assertRaisesRegex(ValueError, "pilot"):
            s.start()
        self.feed(s, 1_070_000_000)
        s.start()
        self.feed(s, 2_100_000_000)
        s.ingest(next(recording()))
        self.assertEqual(s.state, "review")
        self.assertIn("interrupted", s.review["audit"]["blockers"])

    def test_cli_produces_an_incomplete_template_and_a_recheckable_report(self):
        root = self.root
        file = root / "pilot.json"
        file.write_text(self.profile.model_dump_json())
        template = root / "clock.json"
        raw = invoke("preflight", file, "--template", template)
        self.assertEqual(raw.returncode, 0, raw.stderr)
        self.assertEqual(json.loads(raw.stdout)["status"], "unverified")
        self.assertNotEqual(invoke("preflight", file, "--template", template).returncode, 0)
        self.assertNotEqual(invoke("preflight", file, "--timing", template).returncode, 0)
        template.write_text(json.dumps(proof(self.profile)))
        result = json.loads(invoke("preflight", file, "--timing", template).stdout)
        self.assertEqual(result["status"], "event_checked")
        self.assertEqual(result["hardware"], "unverified")
