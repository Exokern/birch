"""Camera coverage and episode-to-video mapping in multiple LeRobot containers."""

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

from lab_support import jpeg
from test_policy import write_fixture


@unittest.skipUnless(importlib.util.find_spec("pyarrow"), "needs the baseline extra")
class Vision(unittest.TestCase):
    def setUp(self):
        import pyarrow as pa
        import pyarrow.parquet as pq

        from exokern_birch import vision

        self.pa, self.pq = pa, pq
        self.api = vision
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        write_fixture(self.root, n=2)
        self.meta = self.root / "meta/info.json"
        self.data = next((self.root / "data").rglob("*.parquet"))
        self.info = json.loads(self.meta.read_bytes())
        self.key = "observation.images.top"
        self.info["features"][self.key] = {"dtype": "image", "shape": [24, 32, 3]}
        self.meta.write_text(json.dumps(self.info))

    def images(self, bad=None):
        rows = self.pq.read_table(self.data).to_pylist()
        for n, row in enumerate(rows):
            row[self.key] = {"bytes": jpeg(n * 6), "path": None}
        if bad:
            rows[8][self.key] = bad
        self.pq.write_table(self.pa.Table.from_pylist(rows), self.data)

    def test_all_embedded_images_decode_in_place(self):
        self.images()
        report = self.api.inspect(self.root)
        self.assertEqual(report["cameras"][self.key]["decoded"], 32)
        self.assertEqual(report["clock_alignment"], "unverified")
        self.images({"bytes": jpeg(9, 54), "path": None})
        with self.assertRaisesRegex(ValueError, "dimensions"):
            self.api.inspect(self.root)
        self.images({"bytes": None, "path": "/outside.jpg"})
        with self.assertRaisesRegex(ValueError, "embedded"):
            self.api.inspect(self.root)

    def test_act_checks_all_camera_pixels_before_the_first_optimization_step(self):
        from exokern_birch import act

        self.images({"bytes": jpeg(0, 48, 24), "path": None})
        output = self.root.parent / (self.root.name + "-run")
        with self.assertRaisesRegex(ValueError, "dimensions"):
            act.run(self.root, output, steps=1, seconds=1)
        self.assertFalse(output.exists())

    @unittest.skipUnless(importlib.util.find_spec("av"), "video support needs PyAV")
    def test_file_intervals_must_be_disjoint_complete_and_backed_by_real_frames(self):
        import av
        import numpy as np

        self.info["features"][self.key]["dtype"] = "video"
        self.info["video_path"] = (
            "videos/{video_key}/chunk-{chunk_index:03d}/file-{file_index:03d}.mp4"
        )
        self.meta.write_text(json.dumps(self.info))
        root = self.root / "videos" / self.key / "chunk-000"
        root.mkdir(parents=True)
        out = root / "file-000.mp4"

        def encode(n):
            with av.open(str(out), "w") as container:
                video = container.add_stream("mpeg4", rate=10)
                video.width, video.height = 32, 24
                video.pix_fmt = "yuv420p"
                for i in range(n):
                    data = av.VideoFrame.from_ndarray(
                        np.full((24, 32, 3), i * 6, dtype=np.uint8), format="rgb24"
                    )
                    for packet in video.encode(data):
                        container.mux(packet)
                for packet in video.encode():
                    container.mux(packet)

        encode(32)
        meta = next((self.root / "meta/episodes").rglob("*.parquet"))
        rows = self.pq.read_table(meta).to_pylist()
        prefix = "videos/" + self.key + "/"
        for i, row in enumerate(rows):
            for key, value in {
                "chunk_index": 0,
                "file_index": 0,
                "from_timestamp": i * 1.6,
                "to_timestamp": (i + 1) * 1.6,
            }.items():
                row[prefix + key] = value
        self.pq.write_table(self.pa.Table.from_pylist(rows), meta)
        result = self.api.inspect(self.root)["cameras"][self.key]
        self.assertEqual(result["decoded"], 32)
        self.assertEqual(result["files"], 1)
        encode(31)
        with self.assertRaisesRegex(ValueError, "frames"):
            self.api.inspect(self.root)
        encode(32)
        rows[1][prefix + "from_timestamp"] = 1.5
        rows[1][prefix + "to_timestamp"] = 3.1
        self.pq.write_table(self.pa.Table.from_pylist(rows), meta)
        with self.assertRaisesRegex(ValueError, "overlap|interval"):
            self.api.inspect(self.root)
        self.info["video_path"] = "../other"
        self.meta.write_text(json.dumps(self.info))
        with self.assertRaisesRegex(ValueError, "layout"):
            self.api.inspect(self.root)
