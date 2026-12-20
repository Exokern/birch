"""Independent events in a diagnostic capture, including coarse and missing pulses."""

import json
import tempfile
import unittest
from io import BytesIO
from pathlib import Path

from PIL import Image
from test_cli import invoke

from exokern_birch.station import file_hash
from exokern_birch.streams import Capture, Profile, Sample


class Reference(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.pilot = root / "pilot.mcap"
        self.config = root / "detector.json"
        self.output = root / "proof.json"

        def source(stamp):
            return {
                "source_clock": "timebase-2",
                "timeline": "common",
                "stamp": stamp,
                "uncertainty_ms": 0.25,
            }

        self.rules = {
            "session": "bench-1",
            "valid_until_ns": 8_000_000_000,
            "reference": "Existing isolated flag and indicator in recorded stream",
            "state": {"channel": "flag", "low": 0.2, "high": 0.8},
            "cameras": {"left": {"box": [0, 0, 4, 4], "low": 50, "high": 190}},
            "streams": {
                "state": source("measurement"),
                "action": source("issued"),
                "camera.left": source("exposure"),
            },
        }
        self.config.write_text(json.dumps(self.rules))

    def capture(
        self, budget=25.0, *, shift=2, skip=False, periodic=False, reverse=False, kind="leader"
    ):
        self.p = Profile(
            robot="Fixture",
            task="Observe",
            method=kind,
            state={"names": ["flag"], "units": ["binary"], "hz": 100},
            action={"names": ["ref"], "units": ["fraction"], "hz": 100},
            action_kind="command",
            cameras={"left": {"hz": 50, "width": 16, "height": 16}},
            clock="shared",
            sync_ms=budget,
            min_duration_s=0.1,
        )
        images = {}
        for key in (True, False):
            buf = BytesIO()
            im = Image.new("L", (16, 16), 128)
            im.paste(255 if key else 0, (0, 0, 4, 4))
            im.save(buf, format="PNG")
            images[key] = buf.getvalue()
        with Capture(
            self.pilot,
            self.p,
            provenance={
                "origin": "simulation" if kind == "simulation" else "live",
                "diagnostic": True,
            },
        ) as dst:
            for i in range(161):
                t = 1_000_000_000 + i * 10_000_000
                state = any(n <= i < n + 12 for n in (20, 60, 100 if periodic else 120))
                dst.append(Sample("state", t, (float(state),)))
                dst.append(Sample("action", t, (0.0,)))
                if i % 2 == 0:
                    value = state and not (skip and 60 <= i < 100)
                    dst.append(
                        Sample("camera.left", t + shift * 1_000_000, images[value != reverse])
                    )

    def detect(self):
        return invoke("sync-events", self.pilot, self.config, self.output)

    def test_two_time_series_distinct_sampling_rates_and_measured_uncertainty(self):
        self.capture()
        result = self.detect()
        self.assertEqual(result.returncode, 0, result.stderr)
        proof = json.loads(self.output.read_text())
        self.assertEqual(proof["reference_sha256"], file_hash(self.pilot))
        self.assertEqual(len(proof["events"]), 3)
        self.assertEqual(proof["streams"]["camera.left"]["uncertainty_ms"], 10.25)
        self.assertEqual(proof["streams"]["state"]["uncertainty_ms"], 5.25)
        report = json.loads(result.stdout)
        self.assertEqual(report["status"], "event_checked")
        self.assertAlmostEqual(report["bound_ms"], 18.5)
        self.assertEqual(report["hardware"], "unverified")
        self.assertNotEqual(self.detect().returncode, 0)

    def test_slow_camera_cannot_certify_eight_milliseconds(self):
        self.capture(budget=8)
        result = self.detect()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("timing_budget", json.loads(result.stdout)["issues"])

    def test_missing_pulses_polarity_and_ambiguous_correspondence_never_autofill(self):
        for kw in ({"skip": True}, {"reverse": True}, {"periodic": True}):
            with self.subTest(kw):
                self.capture(**kw)
                result = self.detect()
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(self.output.exists())
                self.pilot.unlink()

    def test_a_simulation_clock_cannot_qualify_a_live_input(self):
        from exokern_birch.timing import preflight

        self.capture(kind="simulation")
        result = self.detect()
        self.assertEqual(json.loads(result.stdout)["status"], "simulation_clock")
        actual = preflight(self.p, json.loads(self.output.read_text()))
        self.assertIn("timing_origin", actual["issues"])
        self.assertEqual(actual["status"], "inconsistent")

    def test_refuse_unnamed_channel_bad_box_arrival_stamps_and_separate_action_clock(self):
        self.capture()
        for section, field, value in [
            (self.rules["state"], "channel", "other"),
            (self.rules["cameras"]["left"], "box", [15, 15, 4, 4]),
            (self.rules["streams"]["camera.left"], "stamp", "arrival"),
            (self.rules["streams"]["action"], "source_clock", "xyz"),
        ]:
            old = section[field]
            section[field] = value
            self.config.write_text(json.dumps(self.rules))
            self.assertNotEqual(self.detect().returncode, 0)
            self.assertFalse(self.output.exists())
            section[field] = old
