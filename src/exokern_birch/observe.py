"""Bounded local input adapters. No controller commands, discovery or uploads."""

from __future__ import annotations

import base64
import os
import re
import select
import time
from threading import Event, Thread

from .skill.scripts.engineer import read_json, require
from .streams import Camera, Sample, validate

LINE_LIMIT = 24 * 1024 * 1024


def parse(raw: bytes, fields) -> Sample:
    require(0 < len(raw) <= LINE_LIMIT, "invalid sample length")
    data = read_json(raw)
    require(
        isinstance(data, dict) and isinstance(data.get("stream"), str),
        "expected one observation per line",
    )
    stream = data["stream"]
    require(stream in fields, "unknown observation stream")
    frame = isinstance(fields[stream], Camera)
    key = "data_base64" if frame else "values"
    require(data.keys() == {"stream", "t_ns", key}, "unexpected fields in sample")
    require(isinstance(data[key], str if frame else list), "invalid sample payload")
    values = base64.b64decode(data[key], validate=True) if frame else tuple(data[key])
    sample = Sample(stream, data["t_ns"], values)
    validate(sample, fields)
    return sample


def devices(profile, assignments):
    # Timestamp at host arrival cannot establish optical synchronization by itself.
    require(
        not assignments or profile.clock == "unknown",
        "direct camera receipt timestamps require clock=unknown",
    )
    pairs = {}
    for binding in assignments:
        name, _, number = binding.partition("=")
        require(
            name in profile.cameras and re.fullmatch("[0-9]{1,3}", number),
            "expected camera_name=device_number",
        )
        require(
            name not in pairs and int(number) not in pairs.values(), "duplicate camera assignment"
        )
        pairs[name] = int(number)
    return pairs


def lines(pipe, quit):
    if not hasattr(pipe, "fileno") or not pipe.readable():
        raise ValueError("expected a readable pipe")
    try:
        fd = pipe.fileno()
    except OSError:
        while not quit.is_set():
            line = pipe.readline(LINE_LIMIT + 1)
            if not line:
                return
            yield line
        return
    buf = bytearray()
    # Raw descriptor reads avoid holding the Python buffered stdin lock on shutdown.
    while not quit.is_set():
        if os.name == "posix" and not select.select([fd], [], [], 0.1)[0]:
            continue
        chunk = os.read(fd, 65536)
        if not chunk:
            require(not buf, "unterminated final sample")
            return
        buf.extend(chunk)
        while (end := buf.find(b"\n")) >= 0:
            yield bytes(buf[: end + 1])
            del buf[: end + 1]
        require(len(buf) <= LINE_LIMIT, "line too long")


def frames(camera, device, spec, quit):
    try:
        import cv2
    except ImportError as exc:
        raise ValueError("install the camera extra for explicit local camera input") from exc
    cap = cv2.VideoCapture(device)
    try:
        require(cap.isOpened(), "camera unavailable")
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, spec.width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, spec.height)
        cap.set(cv2.CAP_PROP_FPS, spec.hz)
        while not quit.is_set():
            ok, buf = cap.read()
            stamp = time.monotonic_ns()
            require(
                ok and buf.shape[:2] == (spec.height, spec.width),
                "camera read or resolution mismatch",
            )
            ok, encoded = cv2.imencode(".jpg", buf, [cv2.IMWRITE_JPEG_QUALITY, 95])
            require(ok, "image encoding failed")
            yield Sample("camera." + camera, stamp, encoded.tobytes())
    finally:
        cap.release()


class Observer:
    def __init__(self, station, pipe=None, assignments=(), *, read=None):
        require((pipe is None) != (read is None), "select one observation source")
        self.s = station
        self.pipe = pipe
        self.quit = Event()
        self.cameras = devices(station.profile, assignments)
        self.threads = []
        self.read = read or self.input

    def input(self, quit):
        for raw in lines(self.pipe, quit):
            sample = parse(raw, self.s.fields)
            require(
                sample.stream.removeprefix("camera.") not in self.cameras
                or not sample.stream.startswith("camera."),
                "two producers for one stream",
            )
            yield sample

    def start(self):
        inputs = [("source", self.read(self.quit))]
        for key, device in self.cameras.items():
            inputs.append((key, frames(key, device, self.s.profile.cameras[key], self.quit)))
        for name, reader in inputs:
            t = Thread(target=self.pump, args=(name, reader), daemon=True, name="observe-" + name)
            self.threads.append(t)
            t.start()

    def pump(self, name, reader):
        error = "end_of_input"
        try:
            for sample in reader:
                if self.quit.is_set():
                    return
                self.s.ingest(sample)
        except Exception as exc:  # noqa: BLE001 - terminate on any external reader failure
            error = "input_error_" + type(exc).__name__
        if not self.quit.is_set():
            self.quit.set()
            with self.s.guard:
                self.s.fault = error + ": " + name
                if self.s.state == "recording":
                    self.s.stop(interrupted=True)

    def close(self):
        self.quit.set()
        for thread in self.threads:
            thread.join(timeout=1.0)
