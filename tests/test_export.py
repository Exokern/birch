import importlib.util
import json
import unittest

from support import ROOT
from test_curation import LibraryCase

from exokern_birch.station import folder
from exokern_birch.streams import Profile


class Frames(LibraryCase):
    def test_vectors_and_images_use_the_same_time_grid(self):
        from exokern_birch.export import aligned_frames

        r = self.add("A")
        path = folder(self.root, r["id"]) / "capture.mcap"
        frames = list(aligned_frames(path, self.profile, 10))
        self.assertEqual(len(frames), 11)
        self.assertEqual(frames[5][0]["action"].tolist()[1], 1.0)
        self.assertAlmostEqual(float(frames[5][0]["observation.state"][0]), 0.5)
        self.assertEqual(frames[0][1]["camera.outside"] - frames[0][1]["state"], 4_000_000)
        self.assertEqual(frames[0][0]["observation.images.wrist"].shape, (24, 32, 3))
        with self.assertRaises(ValueError):
            list(aligned_frames(path, self.profile, 20))

    def test_native_demo_is_a_useful_grid(self):
        from exokern_birch.export import aligned_frames

        src = ROOT / "src" / "exokern_birch" / "assets"
        count = 0
        for frame, times in aligned_frames(src / "demo.mcap", Profile.load(src / "demo.json"), 20):
            self.assertEqual(len(set(times.values())), 1)
            count += 1
        self.assertEqual(count, 191)

    def test_no_empty_or_destructive_export(self):
        from exokern_birch.export import export

        self.add("A", "discard")
        target = self.root.parent / "out"
        with self.assertRaisesRegex(ValueError, "eligible"):
            export(self.root, target)
        self.assertFalse(target.exists())
        target.mkdir()
        with self.assertRaises((ValueError, FileExistsError)):
            export(self.root, target)

    @unittest.skipUnless(
        importlib.util.find_spec("lerobot"), "install [learning] with Python 3.12+"
    )
    def test_immutable_simulator_variants_are_exported_in_one_dataset(self):
        from exokern_birch.dataset import read_numeric
        from exokern_birch.export import export

        for i, pos in enumerate(("center", "rear-left")):
            self.profile.reference_tags = {"position": pos}
            self.add(f"start-{i}", position=pos, shift=0.5 * i)
        target = self.root.parent / "variants"
        result = export(self.root, target)
        self.assertEqual(result["episodes"], 2)
        self.assertEqual(read_numeric(target).report["groups"], 2)
        meta = json.loads((target / "meta" / "exokern.json").read_bytes())
        self.assertEqual(meta["episodes"]["1"]["tags"], {"position": "rear-left"})
        self.assertFalse(meta["profile"]["reference_tags"])

    @unittest.skipUnless(
        importlib.util.find_spec("lerobot"), "install [learning] with Python 3.12+"
    )
    def test_lerobot_local_roundtrip_with_actual_images(self):
        import pyarrow.parquet as pq
        from lerobot.datasets.lerobot_dataset import LeRobotDataset

        from exokern_birch.export import export

        self.add("A")
        self.add("A")
        self.add("B", shift=0.7)
        self.add("F", "failed")
        target = self.root.parent / "lerobot"
        result = export(self.root, target)
        self.assertEqual(result["frames"], 22)
        self.assertEqual(result["fps"], 10)
        self.assertEqual(result["source_ids"], {"0": "A", "1": "B"})
        self.assertFalse((target / ".git").exists())
        provenance = json.loads((target / "meta" / "exokern.json").read_text())
        self.assertEqual(provenance["episodes"]["1"]["take"], "000003")
        self.assertEqual(len((target / "meta" / "alignment.jsonl").read_text().splitlines()), 22)
        ds = LeRobotDataset(
            "local/recordings", root=target, download_videos=False, video_backend="pyav"
        )
        self.assertEqual(ds.num_episodes, 2)
        self.assertEqual(ds.num_frames, 22)
        self.assertEqual(tuple(ds[0]["observation.images.wrist"].shape), (3, 24, 32))
        self.assertAlmostEqual(float(ds[11]["observation.state"][0]), 0.7, places=5)
        self.assertEqual(float(ds[11]["timestamp"]), 0.0)
        self.assertNotEqual(ds[0]["action"][0], ds[0]["observation.state"][0])
        rows = pq.read_table(
            next((target / "data").rglob("*.parquet")), columns=["frame_index"]
        ).to_pydict()
        self.assertEqual(rows["frame_index"], list(range(11)) * 2)
        with self.assertRaises((FileExistsError, ValueError)):
            export(self.root, target)
