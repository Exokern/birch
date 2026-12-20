"""Read-only input. No robot, SDK, network service or capture device required."""

import argparse
import importlib.util
import json
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from base64 import b64encode
from io import BytesIO
from pathlib import Path

from exokern_birch.skill.scripts import project
from lab_support import jpeg, profile_dict, recording

from exokern_birch.station import Station
from exokern_birch.streams import Profile, Sample


def line(s):
    obj = {"stream": s.stream, "t_ns": s.t_ns}
    if isinstance(s.data, bytes):
        obj["data_base64"] = b64encode(s.data).decode()
    else:
        obj["values"] = s.data
    return (json.dumps(obj) + "\n").encode()


class Observe(unittest.TestCase):
    def setUp(self):
        from exokern_birch import observe

        self.o = observe
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name) / "station"
        project.initialize(
            self.root,
            argparse.Namespace(
                goal="Offline test", id="intake", lang="en", demo=False, track="engineering"
            ),
        )
        self.spec = Profile.model_validate(profile_dict())
        self.file = self.root.parent / "profile.json"
        self.file.write_text(self.spec.model_dump_json())

    def launch(self):
        s = Station(self.root, self.spec, origin="live", source_id=None)
        self.addCleanup(s.close)
        return s

    def test_lines_round_trip_exactly(self):
        for s in recording():
            self.assertEqual(self.o.parse(line(s), self.spec.channels()), s)

    def test_stream_arrival_alone_never_counts_as_a_bench_result(self):
        s = self.launch()
        s.ingest(next(recording()))
        key = s.start(diagnostic=True)
        for event in recording():
            s.ingest(event)
        s.stop()
        s.decide(key, "keep", {}, "")
        self.assertEqual(project.read(self.root)[1][-1]["trial"]["basis"], "observation")
        sim = Profile.model_validate(dict(self.spec.model_dump(), method="simulation"))
        s.close()
        with self.assertRaisesRegex(ValueError, "simulation"):
            Station(self.root, sim, origin="live", source_id=None)

    def test_bad_pipeline_fails_closed(self):
        for item in (
            b"",
            b"{}",
            b"[]",
            b"NaN",
            b'{"stream":"state","t_ns":3,"values":[1,2],"command":"open"}',
            b'{"stream":"state","t_ns":true,"values":[1,2]}',
            b'{"stream":"state","t_ns":3,"values":[1,2],"values":[3,4]}',
            line(Sample("camera.wrist", 1, jpeg(1, w=64))),
            line(Sample("camera.wrist", 0, b"xxxx")),
            line(Sample("action", 0, (0.1,))),
            line(Sample("state", -1, (0, 1))),
            line(Sample("move", 0, (1, 2))),
        ):
            with self.subTest(item=item[:48]), self.assertRaises(ValueError):
                self.o.parse(item, self.spec.channels())

    def test_camera_needs_explicit_id_and_host_clock_contract(self):
        s = self.launch()
        for mapping in (
            ["wrist=0"],
            ["unknown=0"],
            ["wrist=/file"],
            ["outside=rtsp://example.invalid/"],
        ):
            with self.assertRaises(ValueError):
                self.o.devices(s.profile, mapping)
        s.profile.clock = "unknown"
        self.assertEqual(self.o.devices(s.profile, ["wrist=2"]), {"wrist": 2})
        for mapping in (["wrist=0", "outside=0"], ["wrist=1", "wrist=2"]):
            with self.assertRaises(ValueError):
                self.o.devices(s.profile, mapping)

    @unittest.skipUnless(importlib.util.find_spec("cv2"), "optional OpenCV input")
    def test_opencv_path_reads_a_real_local_stream_and_checks_dimensions_without_opening_a_device(
        self,
    ):
        import threading

        import cv2
        import numpy as np

        movie = str(self.root.parent / "clip.avi")
        writer = cv2.VideoWriter(movie, cv2.VideoWriter_fourcc(*"MJPG"), 10, (32, 24))
        self.assertTrue(writer.isOpened())
        for value in range(4):
            writer.write(np.full((24, 32, 3), value * 55, dtype=np.uint8))
        writer.release()
        spec = self.spec.cameras["wrist"]
        quit = threading.Event()
        feed = self.o.frames("wrist", movie, spec, quit)
        try:
            frame = next(feed)
            self.assertEqual(frame.stream, "camera.wrist")
            self.o.validate(frame, self.spec.channels())
            second = next(feed)
            self.assertNotEqual(frame.data, second.data)
            self.assertLess(frame.t_ns, second.t_ns)
        finally:
            feed.close()
        spec.width = 64
        with self.assertRaisesRegex(ValueError, "resolution"):
            next(self.o.frames("wrist", movie, spec, quit))

    def test_fault_requires_review_and_never_saves_automatically(self):
        s = self.launch()
        with self.assertRaises(ValueError):
            s.start()
        s.ingest(next(recording()))
        s.start(diagnostic=True)
        observer = self.o.Observer(s, BytesIO(b"".join(map(line, recording())) + b"{}\n"))
        observer.start()
        for _ in range(200):
            if s.state != "recording":
                break
            time.sleep(0.01)
        observer.close()
        self.assertEqual(s.state, "review")
        self.assertIn("interrupted", s.review["audit"]["blockers"])
        self.assertTrue(s.fault)
        self.assertEqual(len(s.library()), 0)
        self.assertFalse(s.decide(s.review["id"], "keep", {}, "")["exportable"])
        with self.assertRaises(ValueError):
            s.start()

    def test_streaming_subprocess_works_with_a_real_pipe(self):
        with subprocess.Popen(
            [
                sys.executable,
                "-m",
                "exokern_birch",
                "observe",
                str(self.root),
                str(self.file),
                "--stdin",
                "--no-browser",
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        ) as proc:
            try:
                url, key = proc.stdout.readline().decode().strip().split("/#key=")

                def request(op):
                    headers = {
                        "Authorization": "Bearer " + key,
                        "Origin": url,
                        "Content-Type": "application/json",
                    }
                    data = {"start": b'{"diagnostic":true}', "stop": b'{"id":"000001"}'}.get(op)
                    req = urllib.request.Request(url + "/api/" + op, headers=headers, data=data)
                    with urllib.request.urlopen(req, timeout=5) as response:
                        return json.load(response)

                self.assertEqual(request("state")["origin"], "live")
                proc.stdin.write(line(next(recording())))
                proc.stdin.flush()
                for _ in range(200):
                    if request("state")["streams"]["state"]["present"]:
                        break
                    time.sleep(0.01)
                self.assertTrue(request("state")["preflight"]["pilot_only"])
                self.assertEqual(request("start")["id"], "000001")
                proc.stdin.write(b"".join(map(line, recording())))
                proc.stdin.flush()
                for _ in range(100):
                    if request("state")["streams"]["camera.outside"]["count"] == 11:
                        break
                    time.sleep(0.02)
                audit = request("stop")["audit"]
                self.assertEqual(audit["close_times_s"], [0.5])
                self.assertFalse(audit["eligible"])
                self.assertIn("diagnostic_only", audit["blockers"])
                self.assertEqual(audit["sync_ms"], 4)
            finally:
                proc.terminate()
                proc.wait(timeout=7)
            self.assertNotIn(b"Fatal Python", proc.stderr.read())
