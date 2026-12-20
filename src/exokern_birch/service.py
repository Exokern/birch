"""Loopback-only recorder. The API accepts recording decisions, never device commands."""

from __future__ import annotations

import secrets
import threading
import time
from base64 import b64encode
from contextlib import asynccontextmanager
from functools import lru_cache
from io import BytesIO
from itertools import combinations
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import Field

from .station import Station, file_hash, folder, library, verified_take
from .streams import Contract, Profile, image_format, nearest_index, require, samples
from .workspace import Workspace
from .workspace import local as workspace

HERE = Path(__file__).resolve().parent


class Replay:
    def __init__(self, station: Station, read):
        self.station = station
        self.read = read
        self.quit = threading.Event()
        self.thread = threading.Thread(target=self.run, daemon=True, name="observation-replay")

    def start(self):
        self.thread.start()

    def close(self):
        self.quit.set()
        self.thread.join(timeout=3)

    def run(self):
        try:
            while not self.quit.is_set():
                if self.station.state == "review":
                    self.quit.wait(0.04)
                    continue
                epoch = self.station.epoch
                start = time.monotonic()
                first = None
                for s in self.read():
                    if first is None:
                        first = s.t_ns
                    t = start + (s.t_ns - first) / 1e9
                    while (
                        not self.quit.is_set()
                        and epoch == self.station.epoch
                        and t > time.monotonic()
                    ):
                        self.quit.wait(min(0.025, max(0, t - time.monotonic())))
                    if self.quit.is_set():
                        return
                    if epoch != self.station.epoch:
                        break
                    self.station.ingest(s, epoch=epoch)
                else:
                    require(first is not None, "empty replay")
                    with self.station.guard:
                        if epoch == self.station.epoch and self.station.state == "recording":
                            self.station.stop()
                    self.quit.wait(0.02)
        except Exception as exc:  # noqa: BLE001 - the replay worker must interrupt a partial take
            with self.station.guard:
                self.station.fault = "replay_error: " + type(exc).__name__
                if self.station.state == "recording":
                    self.station.stop(interrupted=True)


class Start(Contract):
    diagnostic: bool = False


class TakeID(Contract):
    id: str


class Decision(TakeID):
    decision: Literal["keep", "failed", "discard"]
    tags: dict[str, str] = Field(default_factory=dict)
    note: str = Field(max_length=1000, default="")


def image_url(value: bytes):
    return f"data:image/{image_format(value)};base64," + b64encode(value).decode("ascii")


def trace(points, start=None):
    if not points:
        return []
    if start is None:
        start = points[0][0]
    return [[(stamp - start) / 1e9, values] for stamp, values in points]


def snapshot(s):
    with s.guard:
        streams = {}
        for k, window in s.windows.items():
            elapsed = window[-1] - window[0] if len(window) >= 2 else 0
            streams[k] = {
                "hz": round((len(window) - 1) * 1e9 / elapsed, 1)
                if elapsed and s.fresh(k)
                else None,
                "count": s.sink.count[k] if s.sink else 0,
                "present": s.fresh(k),
            }
        latest = {k: v.data for k, v in s.latest.items() if k in ("state", "action") and s.fresh(k)}
        skew = []
        if all(streams[k]["present"] and times for k, times in s.windows.items()):
            for k, j in combinations(s.windows, 2):
                if s.fields[k].hz > s.fields[j].hz or (
                    s.fields[k].hz == s.fields[j].hz and s.windows[k][-1] > s.windows[j][-1]
                ):
                    k, j = j, k
                t = s.windows[k][-1]
                skew.append(min(abs(t - x) for x in s.windows[j]) / 1e6)
        return {
            "state": s.state,
            "origin": s.origin,
            "profile": s.profile.model_dump(),
            "preflight": s.preflight() if s.origin == "live" else getattr(s, "source_report", None),
            "diagnostic": getattr(s, "diagnostic_mode", s.source_diagnostic),
            "lang": s.meta["lang"],
            "project": s.meta["project"],
            "epoch": s.epoch,
            "id": getattr(s, "current", None),
            "elapsed": time.monotonic() - s.started if s.state == "recording" else 0,
            "storage": s.free(),
            "fault": s.fault,
            "review": s.review,
            "streams": streams,
            "latest": latest,
            "trace": trace(list(s.points)),
            "skew_ms": round(max(skew), 2) if skew and s.profile.clock != "unknown" else None,
        }


def thumbnail(data, budget):
    """Fit a preview into its share of the cache. The recording itself stays lossless here."""
    if len(data) <= budget:
        return data
    from PIL import Image

    with Image.open(BytesIO(data), formats=("JPEG", "PNG", "WEBP")) as image:
        for width in (768, 512, 320, 160, 80):
            image.thumbnail((width, width))
            fp = BytesIO()
            image.convert("RGB").save(fp, "JPEG", quality=80)
            if fp.tell() <= budget:
                return fp.getvalue()
    raise ValueError("preview image exceeds budget")


def preview(root, key):
    record, path = verified_take(root, key)
    profile = Profile.model_validate(record["profile"])
    frames = {k: [] for k in profile.cameras}
    states = []
    # Bound memory for long takes. Keep a sampled preview separate from full-resolution evidence.
    info = record["audit"]["streams"]
    stride = max(1, info.get("state", {}).get("count", 1) // 600)
    start = record["audit"].get("start_ns")
    i = 0
    interval = max(0.045, record["audit"]["duration_s"] / 120)
    budget = 32_000_000 // (122 * max(1, len(frames)))
    ends = {}
    for s in samples(path, profile, decode=False):
        if start is None:
            start = s.t_ns
        if s.stream == "state":
            if i % stride == 0:
                states.append((s.t_ns, s.data))
            i += 1
            last = (s.t_ns, s.data)
        elif s.stream.startswith("camera."):
            name = s.stream[7:]
            bucket = frames[name]
            at = (s.t_ns - start) / 1e9
            ends[name] = (at, s.data)
            if not bucket or (len(bucket) < 121 and at - bucket[-1][0] >= interval - 0.000001):
                bucket.append((at, thumbnail(s.data, budget)))
    if states and states[-1] != last:
        states.append(last)
    for name, (at, data) in ends.items():
        if frames[name][-1][0] != at:
            frames[name].append((at, thumbnail(data, budget)))
        frames[name].sort(key=lambda x: x[0])
    return trace(states, start), frames


def signature(path):
    require(path.is_file() and not path.is_symlink(), "missing evidence or link")
    st = path.stat()
    return st.st_ino, st.st_size, st.st_ctime_ns, st.st_mtime_ns


def application(s: Station, host: str, token: str, source=None):
    require(
        host.startswith("127.0.0.1:") and host[10:].isdigit() and token,
        "loopback and token required",
    )

    @asynccontextmanager
    async def lifespan(app):
        done = threading.Event()

        def supervise():
            while not done.wait(0.25):
                s.watchdog()

        watchdog = threading.Thread(target=supervise, daemon=True, name="capture-limits")
        watchdog.start()
        try:
            if source:
                source.start()
            yield
        finally:
            done.set()
            watchdog.join(2)
            if source:
                source.close()
            s.close()

    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None, lifespan=lifespan)
    allowed = {
        "index.html",
        "app.js",
        "app.css",
        "Inter-Regular.woff2",
        "Inter-Medium.woff2",
        "lockup.svg",
    }

    @app.middleware("http")
    async def boundary(request: Request, call_next):
        headers = request.headers
        origin = headers.get("origin")
        local = "http://" + host
        if headers.get("host") != host or (origin is not None and origin != local):
            return JSONResponse({"error": "Local origin required"}, status_code=403)
        if request.url.path.startswith("/api/"):
            if not secrets.compare_digest(
                headers.get("authorization", "").encode(), ("Bearer " + token).encode()
            ):
                return JSONResponse({"error": "Session key required"}, status_code=401)
            if request.method != "GET":
                if (
                    origin != local
                    or headers.get("content-type", "").split(";")[0] != "application/json"
                ):
                    return JSONResponse({"error": "Local JSON required"}, status_code=403)
                length = headers.get("content-length", "")
                maximum = 2_670_000 if request.url.path == "/api/workspace" else 8192
                if not length.isdigit() or len(length) > 7 or int(length) > maximum:
                    return JSONResponse({"error": "Invalid request length"}, status_code=413)
        response = await call_next(request)
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "Referrer-Policy": "no-referrer",
                "X-Content-Type-Options": "nosniff",
                "Cross-Origin-Resource-Policy": "same-origin",
                "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
            }
        )
        return response

    @app.exception_handler(ValueError)
    async def problem(request, exc):
        return JSONResponse({"error": str(exc)}, status_code=409)

    @app.exception_handler(OSError)
    async def io_problem(request, exc):
        return JSONResponse(
            {"error": "Local file unavailable. Check storage and access."}, status_code=409
        )

    @app.get("/")
    async def shell():
        return FileResponse(HERE / "static" / "index.html")

    @app.get("/{asset}")
    async def static(asset: str):
        if asset in allowed:
            return FileResponse(HERE / "static" / asset)
        return JSONResponse({}, status_code=404)

    @app.get("/api/state")
    def state():
        return snapshot(s)

    @app.get("/api/workspace")
    def identity():
        return workspace(s.root)

    @app.post("/api/workspace")
    def personalize(settings: Workspace):
        return workspace(s.root, settings)

    @app.get("/api/frames")
    def frames():
        with s.guard:
            return {
                key[7:]: image_url(item.data)
                for key, item in s.latest.items()
                if key.startswith("camera.") and (s.fresh(key) or s.state == "review")
            }

    @app.post("/api/start")
    def begin(body: Start):
        return {"id": s.start(diagnostic=body.diagnostic)}

    @app.post("/api/stop")
    def finish(body: TakeID):
        with s.guard:
            require(body.id == getattr(s, "current", None), "stale recording ID")
            return s.stop()

    @app.post("/api/decision")
    def decide(body: Decision):
        return s.decide(body.id, body.decision, body.tags, body.note)

    @lru_cache(maxsize=4096)
    def cached_hash(path, version):
        return file_hash(path)

    @app.get("/api/episodes")
    def episodes():
        from .curation import choose, distribution, missing_pairs

        items = library(s.root, check_file=lambda path: cached_hash(path, signature(path)))
        kept = choose(items, s.profile)
        return {
            "episodes": items,
            "coverage": distribution(s.profile, kept),
            "missing_pairs": missing_pairs(s.profile, kept),
        }

    @lru_cache(maxsize=1)
    def loaded(key, versions):
        return preview(s.root, key)

    def take(key):
        directory = folder(s.root, key)
        return loaded(
            key,
            tuple(
                signature(directory / name)
                for name in ("capture.mcap", "decision.json", "review.json")
            ),
        )

    @app.get("/api/episodes/{key}")
    def detail(key: str):
        return {"trace": take(key)[0]}

    @app.get("/api/episodes/{key}/frames")
    def seek(key: str, at: float = 0):
        _, images = take(key)
        return {
            name: image_url(bucket[nearest_index([x[0] for x in bucket], at)][1])
            for name, bucket in images.items()
            if bucket
        }

    return app


def coverage(profile, items):
    from .curation import choose, distribution

    return distribution(profile, choose(items, profile))
