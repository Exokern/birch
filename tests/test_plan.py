"""A pilot gate is based on measured input quality and size, never a claimed robot link."""

import json
import tempfile
import unittest
from pathlib import Path

from lab_support import profile_dict, recording
from support import ROOT, SKILL
from test_cli import invoke

from exokern_birch.streams import Capture, Profile

ASSETS = ROOT / "src" / "exokern_birch" / "assets"


class Planner(unittest.TestCase):
    def test_without_a_pilot_there_is_no_fabricated_disk_or_sync_estimate(self):
        profile = SKILL / "assets" / "hand-guided.json"
        proc = invoke("plan", profile, "--episodes", 100, "--seconds", 30)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout)
        self.assertIsNone(data["storage"]["estimate_bytes"])
        self.assertEqual(data["signals"]["state"]["expected_samples"], 3000)
        self.assertEqual(data["signals"]["camera.wrist"]["expected_samples"], 900)
        self.assertIn("clock_unverified", data["review"])
        self.assertIn("action_target_unknown", data["review"])
        self.assertIn("pilot_needed", data["review"])
        self.assertEqual(data["hardware"], "unverified")
        self.assertEqual(data["signals"]["state"]["status"], "unverified")

    def test_real_pilot_count_includes_protection_for_discards_and_a_working_copy(self):
        from exokern_birch.planning import plan

        p = Profile.load(ASSETS / "demo.json")
        path = ASSETS / "demo.mcap"
        report = plan(p, episodes=10, seconds=9.5, pilot=path, available=1)
        budget = report["storage"]
        self.assertEqual(budget["estimate_bytes"], path.stat().st_size * 12 * 2)
        self.assertEqual(budget["reserve_bytes"], p.reserve_mb * 1000000)
        self.assertIn("insufficient_storage", report["review"])
        self.assertEqual(report["signals"]["state"]["status"], "recorded")
        self.assertEqual(report["signals"]["state"]["observed_hz"], 100)
        self.assertEqual(report["hardware"], "unverified")
        self.assertEqual(report["pilot_origin"], "simulation")
        self.assertEqual(report["authority"], "none")

    def test_missing_grip_and_camera_are_reported_before_another_series(self):
        from dataclasses import replace

        from exokern_birch.planning import plan

        p = Profile.model_validate(profile_dict())
        with tempfile.TemporaryDirectory() as name:
            path = Path(name) / "pilot.mcap"
            with Capture(path, p) as sink:
                for s in recording():
                    if s.stream != "camera.wrist":
                        sink.append(replace(s, data=(s.data[0], 0.0)) if s.stream == "state" else s)
            report = plan(p, episodes=100, seconds=8, pilot=path)
            self.assertIn("missing_grip_close", report["review"])
            self.assertIn("missing:camera.wrist", report["review"])
            self.assertEqual(report["signals"]["camera.wrist"]["status"], "missing")
            self.assertIsNone(report["storage"]["estimate_bytes"])

    def test_bounds_and_unknown_operators(self):
        p = ASSETS / "demo.json"
        for count, duration in ((0, 5), (1, 31), (1, "nan")):
            self.assertEqual(
                invoke("plan", p, "--episodes", count, "--seconds", duration).returncode, 2
            )
