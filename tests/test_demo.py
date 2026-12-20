import unittest
from pathlib import Path

from exokern_birch.streams import Profile, analyze, samples

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "src" / "exokern_birch" / "assets"


class Demo(unittest.TestCase):
    def test_shipped_recording_is_a_valid_dual_camera_take_with_commands(self):
        data = ASSETS / "demo.mcap"
        self.assertTrue(data.is_file())
        p = Profile.load(ASSETS / "demo.json")
        frames = list(samples(data, p, decode=False))
        result = analyze(p, frames)
        self.assertTrue(result["eligible"], result)
        self.assertTrue(result["close_times_s"])
        self.assertEqual(
            set(result["streams"]), {"state", "action", "camera.wrist", "camera.overview"}
        )
        self.assertEqual(
            len([f for f in frames if f.stream == "camera.wrist"]),
            len([f for f in frames if f.stream == "camera.overview"]),
        )
        self.assertGreater(result["duration_s"], 6)
        poses = [s.data for s in frames if s.stream == "state"]
        actions = [s.data for s in frames if s.stream == "action"]
        self.assertNotEqual(poses, actions)
        self.assertGreater(len(set(poses)), 100)
        self.assertNotIn("identical_frames:camera.wrist", result["warnings"])
