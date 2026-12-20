import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from lab_support import jpeg, profile_dict, recording


class Streams(unittest.TestCase):
    def setUp(self):
        try:
            from exokern_birch import streams
        except ImportError as e:
            self.fail(str(e))
        self.api = streams
        self.profile = streams.Profile.model_validate(profile_dict())

    def analyze(self, samples, data=None):
        profile = self.api.Profile.model_validate(data or profile_dict())
        return self.api.analyze(profile, samples)

    def test_complete_observations_actions_separate_from_grip_event(self):
        report = self.analyze(recording())
        self.assertTrue(report["eligible"])
        self.assertEqual(report["streams"]["state"]["count"], 51)
        self.assertEqual(report["streams"]["camera.wrist"]["hz"], 10)
        self.assertAlmostEqual(report["sync_ms"], 4, places=2)
        self.assertEqual(report["close_times_s"], [0.5])

    def test_lossless_mcap_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "episode.mcap"
            with self.api.Capture(p, self.profile) as target:
                for sample in recording():
                    target.append(sample)
            self.assertEqual(list(self.api.samples(p, self.profile)), list(recording()))
            with self.assertRaises(FileExistsError), self.api.Capture(p, self.profile):
                pass

    def test_missing_or_flat_grip_cannot_pass_for_connector(self):
        samples = [
            replace(s, data=(s.data[0], 0.0)) if s.stream == "state" else s for s in recording()
        ]
        r = self.analyze(samples)
        self.assertIn("missing_grip_close", r["blockers"])
        self.assertFalse(r["eligible"])

    def test_hand_guidance_does_not_turn_feedback_into_actions(self):
        data = profile_dict()
        data.update(method="hand_guided", action_kind="none", action=None)
        r = self.analyze([s for s in recording() if s.stream != "action"], data)
        self.assertIn("action_target_unknown", r["blockers"])
        self.assertFalse(r["eligible"])

    def test_delayed_camera_and_unknown_clock_are_blockers(self):
        data = profile_dict()
        data["clock"] = "unknown"
        delayed = [
            replace(s, t_ns=s.t_ns + 38_000_000) if s.stream == "camera.outside" else s
            for s in recording()
        ]
        r = self.analyze(delayed, data)
        self.assertIn("clock_unverified", r["blockers"])
        self.assertIn("sync_exceeded", r["blockers"])

    def test_gap_missing_camera_and_non_monotonicity(self):
        broken = [
            s
            for s in recording()
            if s.stream != "camera.wrist" and not (s.stream == "state" and s.t_ns == 1400000000)
        ]
        broken.append(broken[-1])
        r = self.analyze(broken)
        self.assertIn("missing:camera.wrist", r["blockers"])
        self.assertIn("gap:state", r["blockers"])
        self.assertIn("order:camera.outside", r["blockers"])

    def test_invalid_shape_nonfinite_payload_and_unknown_channel(self):
        for key, data in [
            ("state", (1.0,)),
            ("action", (2.0, float("nan"))),
            ("camera.wrist", b"bad jpeg"),
            ("camera.wrist", jpeg(1, 13, 55)),
            ("other", (1.0, 2.0)),
        ]:
            with self.subTest(stream=key), self.assertRaises(ValueError):
                self.analyze([self.api.Sample(key, 10, data)])

    def test_minimum_duration(self):
        self.assertIn("too_short", self.analyze(list(recording())[:3])["blockers"])

    def test_profile_rejects_ambiguous_or_malformed_contract(self):
        for key, v in [
            ("state", {"names": ["x", "x"], "units": ["m", "m"], "hz": 30}),
            ("clock", "trusted"),
            ("action_kind", "none"),
            ("sync_ms", float("inf")),
            ("gripper", {"name": "other", "open": 0.0, "closed": 1.0, "require_close": True}),
        ]:
            data = profile_dict()
            data[key] = v
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.api.Profile.model_validate(data)

    def test_two_wheel_base_needs_no_arm_or_camera(self):
        d = profile_dict()
        d.update(robot="Small base", gripper=None, cameras={}, task="Track a bend")
        d["state"].update(names=["x", "yaw"], units=["m", "rad"])
        d["action"].update(names=["linear", "turn"], units=["m/s", "rad/s"])
        r = self.analyze((s for s in recording() if s.stream in ("state", "action")), d)
        self.assertTrue(r["eligible"])
        self.assertEqual(r["close_times_s"], [])

    def test_camera_key_order_cannot_change_audit_or_hide_an_unmatched_last_frame(self):
        data = profile_dict()
        items = list(recording())[:-1]
        a = self.analyze(items, data)
        data["cameras"] = dict(reversed(data["cameras"].items()))
        b = self.analyze(items, data)
        self.assertEqual(a, b)
        self.assertIn("sync_exceeded", b["blockers"])
        self.assertGreater(b["sync_ms"], 90)

    def test_replay_cannot_change_declared_clocks_or_action_semantics(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "sample.mcap"
            with self.api.Capture(path, self.profile, provenance={"source_id": "group1"}) as target:
                for sample in recording():
                    target.append(sample)
            self.assertEqual(self.api.capture_info(path, self.profile)["source_id"], "group1")
            other = self.profile.model_copy(update={"clock": "unknown"})
            with self.assertRaises(ValueError):
                list(self.api.samples(path, other))
