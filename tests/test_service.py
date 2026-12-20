import argparse
import tempfile
import time
import unittest
from pathlib import Path

from exokern_birch.skill.scripts import project
from fastapi.testclient import TestClient
from lab_support import profile_dict, recording

from exokern_birch.station import Station
from exokern_birch.streams import Profile

HOST = "127.0.0.1:9876"
URL = "http://" + HOST
TOKEN = "local-test-only"
HEAD = {"Authorization": "Bearer " + TOKEN, "Origin": URL}


class Service(unittest.TestCase):
    def setUp(self):
        try:
            from exokern_birch import service
        except ImportError as e:
            self.fail(str(e))
        self.api = service
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name) / "scope"
        project.initialize(
            root,
            argparse.Namespace(goal="Check", id="test", demo=True, lang="en", track="engineering"),
        )
        self.station = Station(
            root, Profile.model_validate(profile_dict()), origin="simulation", source_id="sim-1"
        )
        self.addCleanup(self.station.close)
        self.client = TestClient(service.application(self.station, HOST, TOKEN), base_url=URL)
        self.addCleanup(self.client.close)

    def test_private_api_and_origin(self):
        for url in ["/api/state", "/api/episodes", "/api/frames"]:
            self.assertIn(self.client.get(url).status_code, [401, 403])
        for headers in [
            {"Origin": URL},
            dict(HEAD, Origin="https://invalid.example"),
            dict(HEAD, Host="example.test"),
            {"Authorization": "Bearer " + TOKEN},
        ]:
            self.assertIn(
                self.client.post("/api/start", json={}, headers=headers).status_code, [401, 403]
            )
        self.assertEqual(self.station.state, "idle")
        self.assertEqual(self.client.get("/docs", headers=HEAD).status_code, 404)

    def test_start_stop_previews_and_replay(self):
        r = self.client.post("/api/start", json={}, headers=HEAD)
        self.assertEqual(r.status_code, 200, r.text)
        key = r.json()["id"]
        for sample in recording():
            self.station.ingest(sample)
        snap = self.client.get("/api/state", headers=HEAD).json()
        self.assertEqual(snap["state"], "recording")
        self.assertEqual(snap["streams"]["state"]["count"], 51)
        self.assertEqual(snap["streams"]["camera.wrist"]["hz"], 10)
        self.assertTrue(
            self.client.get("/api/frames", headers=HEAD)
            .json()["wrist"]
            .startswith("data:image/jpeg")
        )
        self.assertEqual(
            self.client.post("/api/stop", json={"id": key}, headers=HEAD).status_code, 200
        )
        review = self.client.get("/api/state", headers=HEAD).json()["review"]
        self.assertTrue(review["audit"]["eligible"])
        save = self.client.post(
            "/api/decision",
            headers=HEAD,
            json={"id": key, "decision": "keep", "tags": {}, "note": "pilot"},
        )
        self.assertEqual(save.status_code, 200, save.text)
        self.assertEqual(len(self.client.get("/api/episodes", headers=HEAD).json()["episodes"]), 1)
        detail = self.client.get("/api/episodes/" + key, headers=HEAD).json()
        self.assertGreater(len(detail["trace"]), 10)
        self.assertEqual(detail["trace"][-1][1], [1.0, 1.0])
        preview = self.client.get("/api/episodes/" + key + "/frames?at=0.3", headers=HEAD).json()
        self.assertTrue(preview["outside"].startswith("data:image/jpeg"))

    def test_preview_spans_entire_take_and_invalidates_when_original_changes(self):
        from io import BytesIO

        import numpy as np
        from PIL import Image

        from exokern_birch.streams import Sample

        s = self.station
        # Noisy images are deliberately over the former cumulative 32 MB preview limit.
        p = profile_dict()
        p["cameras"] = {"test": {"width": 480, "height": 320, "hz": 10}}
        s.close()
        s = Station(s.root, Profile.model_validate(p), origin="simulation", source_id="camera-run")
        self.addCleanup(s.close)
        client = TestClient(self.api.application(s, HOST, TOKEN), base_url=URL)
        self.addCleanup(client.close)
        key = s.start()
        rng = np.random.default_rng(44)
        buf = BytesIO()
        Image.fromarray(rng.integers(0, 256, (320, 480, 3), dtype=np.uint8)).save(buf, "PNG")
        large = buf.getvalue()
        for n in range(501):
            ts = n * 20000000
            s.ingest(Sample("state", ts, (1.0, float(n >= 40))))
            s.ingest(Sample("action", ts, (1.0, float(n >= 40))))
            if n % 5 == 0:
                s.ingest(Sample("camera.test", ts, large))
        s.stop()
        s.decide(key, "keep", {}, "")
        trace, frames = self.api.preview(s.root, key)
        self.assertEqual(trace[-1][0], 10)
        self.assertEqual(frames["test"][-1][0], 10)
        self.assertLess(sum(len(f) for _, f in frames["test"]), 32000000)
        endpoint = f"/api/episodes/{key}"
        self.assertEqual(client.get(endpoint, headers=HEAD).status_code, 200)
        capture = s.root / "evidence" / "episodes" / key / "capture.mcap"
        capture.write_bytes(b"changed")
        self.assertEqual(client.get(endpoint, headers=HEAD).status_code, 409)
        self.assertIn(
            "integrity", client.get("/api/episodes", headers=HEAD).json()["episodes"][0]["excluded"]
        )

    def test_live_offset_compares_cameras_and_refuses_a_partial_clock_check(self):
        from lab_support import jpeg

        from exokern_birch.streams import Sample

        s = self.station
        s.ingest(Sample("state", 0, (0.0, 0.0)))
        s.ingest(Sample("action", 0, (0.0, 0.0)))
        s.ingest(Sample("camera.wrist", 1000000, jpeg(1)))
        self.assertIsNone(self.api.snapshot(s)["skew_ms"])
        s.ingest(Sample("state", 20000000, (0.0, 0.0)))
        s.ingest(Sample("action", 20000000, (0.0, 0.0)))
        s.ingest(Sample("camera.outside", 19000000, jpeg(2)))
        self.assertEqual(self.api.snapshot(s)["skew_ms"], 18)

    def test_stale_stop_and_unknown_operation_are_rejected(self):
        self.station.start()
        r = self.client.post("/api/stop", json={"id": "999999"}, headers=HEAD)
        self.assertEqual(r.status_code, 409)
        self.assertEqual(self.station.state, "recording")
        self.assertEqual(self.client.post("/api/move", json={}, headers=HEAD).status_code, 404)
        self.assertEqual(self.client.get("/api/episodes/not-an-id", headers=HEAD).status_code, 409)

    def test_shell_is_offline_and_exposes_no_access_key(self):
        html = self.client.get("/")
        self.assertEqual(html.status_code, 200)
        self.assertNotIn(TOKEN, html.text)
        self.assertIn("frame-ancestors 'none'", html.headers["content-security-policy"])
        self.assertIn("no-store", html.headers["cache-control"])
        for name in ("/app.js", "/app.css", "/lockup.svg"):
            self.assertEqual(self.client.get(name).status_code, 200)
        self.assertEqual(self.client.get("/project.json", headers=HEAD).status_code, 404)

    def test_product_uses_the_current_lockup_and_ships_the_inter_license(self):
        from hashlib import sha256

        assets = Path(self.api.__file__).parent / "static"
        page = self.client.get("/").text
        self.assertIn('src="./lockup.svg"', page.split("<footer>")[1])
        self.assertNotIn("exokern", page.split("<footer>")[0].casefold())
        for item, digest in {
            "lockup.svg": "4a561cddc9a2b1dbbb8497969f45a404d29b5f9de3cfc977546c8cba7146aa23",
            "Inter-Regular.woff2": "9b0994ef60f1f66c94ad489d4efd491f21cd0c6c4bc4dc94324a1545d35b4cef",
            "Inter-Medium.woff2": "a1a63d0b2e06f42d4640c71c6a2915d5e99b352f5870e412f748d0bb42ef11ab",
        }.items():
            self.assertEqual(sha256(self.client.get("/" + item).content).hexdigest(), digest)
        self.assertIn("SIL OPEN FONT LICENSE", (assets / "Inter-LICENSE.txt").read_text())

    def test_workspace_is_project_local_and_independent_from_evidence(self):
        from base64 import b64decode, b64encode
        from io import BytesIO

        from PIL import Image, PngImagePlugin

        from exokern_birch.station import context

        endpoint = "/api/workspace"
        self.assertEqual(self.client.get(endpoint).status_code, 401)
        before = context(self.station.root)
        pic = BytesIO()
        meta = PngImagePlugin.PngInfo()
        meta.add_text("note", "private marker")
        Image.new("RGB", (1000, 200), "black").save(pic, "PNG", pnginfo=meta)
        data = {"name": "Werk 3", "logo": b64encode(pic.getvalue()).decode()}
        self.assertEqual(self.client.post(endpoint, headers=HEAD, json=data).status_code, 200)
        result = self.client.get(endpoint, headers=HEAD).json()
        self.assertEqual(result["name"], "Werk 3")
        logo = b64decode(result["logo"])
        self.assertNotIn(b"private marker", logo)
        self.assertLessEqual(Image.open(BytesIO(logo)).width, 512)
        self.assertEqual(context(self.station.root), before)
        self.assertNotIn("Werk 3", self.client.get("/api/state", headers=HEAD).text)
        for payload in (
            {"logo": "https://example.org"},
            {"logo": "PHN2Zy8+"},
            {"name": "a\nb"},
            {"name": "a" * 85},
        ):
            self.assertIn(
                self.client.post(endpoint, headers=HEAD, json=payload).status_code, [409, 422]
            )
        self.assertEqual(self.client.get(endpoint, headers=HEAD).json(), result)
        self.assertEqual(
            self.client.post(endpoint, headers=HEAD, json={}).json(), {"name": "", "logo": ""}
        )
        path = self.station.root / ".birch-workspace.json"
        path.unlink(missing_ok=True)
        path.symlink_to(self.station.root / "project.json")
        self.assertEqual(self.client.post(endpoint, headers=HEAD, json=data).status_code, 409)
        self.assertEqual(context(self.station.root), before)

    def test_async_replay_restarts_on_begin(self):
        clip = list(recording())
        runner = self.api.Replay(self.station, lambda: iter(clip))
        runner.start()
        self.addCleanup(runner.close)
        time.sleep(0.15)
        self.assertTrue(self.station.fresh("state"))
        self.station.start()
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline and self.station.state == "recording":
            time.sleep(0.03)
        self.assertEqual(self.station.state, "review")
        self.assertEqual(self.station.review["audit"]["streams"]["state"]["count"], 51)
        self.assertTrue(self.station.review["audit"]["eligible"])

    def test_simulation_variants_cannot_be_invented_by_relabeling_a_replay(self):
        from exokern_birch.cli import ASSETS

        profile = Profile.load(ASSETS / "demo.json")
        self.assertEqual(profile.reference_tags, {"position": "center", "orientation": "straight"})
        self.station.close()
        s = Station(self.station.root, profile, origin="simulation", source_id="known-clip")
        self.addCleanup(s.close)
        key = s.start()
        s.stop()
        with self.assertRaises(ValueError):
            s.decide(key, "keep", {"position": "rear-left"}, "")
        self.assertEqual(s.decide(key, "keep", {}, "")["tags"], profile.reference_tags)

    def test_live_preview_does_not_keep_refreshing_in_review(self):
        from exokern_birch.streams import Sample

        s = self.station
        s.start()
        for item in recording():
            s.ingest(item)
        s.stop()
        before = self.client.get("/api/frames", headers=HEAD).json()
        self.assertTrue(before)
        s.ingest(Sample("state", 3000000000, (0.5, 0.5)))
        self.assertEqual(self.api.snapshot(s)["trace"][-1][1], (1.0, 1.0))
