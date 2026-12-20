"""Vendor-independent observations, explicit action semantics, and MCAP transport."""

from __future__ import annotations

import base64
import itertools
import json
import math
import os
import re
from bisect import bisect_left
from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from typing import Annotated, Literal

from mcap.reader import NonSeekingReader, SeekingReader
from mcap.writer import Writer
from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from .skill.scripts.engineer import read_json, require

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Rate = Annotated[float, Field(gt=0, le=2000)]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class Vector(Contract):
    names: list[Name] = Field(min_length=1, max_length=512)
    units: list[Name]
    hz: Rate

    @model_validator(mode="after")
    def check(self):
        require(
            len(set(self.names)) == len(self.names) == len(self.units),
            "one unit per unique channel required",
        )
        return self


class Camera(Contract):
    width: int = Field(gt=0, le=8192)
    height: int = Field(gt=0, le=8192)
    hz: Rate

    @model_validator(mode="after")
    def pixels(self):
        require(self.width * self.height <= 16777216, "image too large")
        return self


class Gripper(Contract):
    name: Name
    open: float
    closed: float
    require_close: bool = False


class Criterion(Contract):
    """An independent process outcome, outside the recorder's sensor-quality checks."""

    signal: Name
    unit: Name
    op: Literal["eq", "gt", "ge", "lt", "le"]
    target: float


class Profile(Contract):
    robot: Name
    task: Name
    method: Name
    purpose: Literal["demonstrations", "evaluation"] = "demonstrations"
    state: Vector
    action: Vector | None = None
    action_kind: Literal["command", "derived", "none"] = "none"
    derivation: Name | None = None
    cameras: dict[str, Camera] = Field(default_factory=dict, max_length=8)
    gripper: Gripper | None = None
    criterion: Criterion | None = None
    clock: Literal["shared", "aligned", "unknown"] = "unknown"
    sync_ms: float = Field(gt=0, le=1000)
    min_duration_s: float = Field(gt=0, le=3600)
    limit_s: int = Field(default=120, ge=1, le=3600)
    reserve_mb: int = Field(default=512, ge=1)
    coverage: dict[Name, list[Name]] = Field(default_factory=dict, max_length=32)
    reference_tags: dict[Name, Name] = Field(default_factory=dict)

    @model_validator(mode="after")
    def check(self):
        require((self.action_kind == "none") == (self.action is None), "declare action provenance")
        require(self.action_kind != "derived" or self.derivation, "describe target derivation")
        require(self.min_duration_s <= self.limit_s, "bad duration bounds")
        require(
            all(re.fullmatch("[a-z][a-z0-9_]{0,31}", k) for k in self.cameras), "invalid camera ID"
        )
        if self.gripper:
            require(
                self.gripper.name in self.state.names and self.gripper.closed != self.gripper.open,
                "gripper channel or calibration invalid",
            )
        require(
            all(v and len(v) == len(set(v)) for v in self.coverage.values()),
            "need unique coverage values",
        )
        require(
            all(v in self.coverage.get(k, ()) for k, v in self.reference_tags.items()),
            "invalid reference variant",
        )
        return self

    def channels(self) -> dict[str, Vector | Camera]:
        out = {"state": self.state}
        if self.action:
            out["action"] = self.action
        out.update({"camera." + k: v for k, v in self.cameras.items()})
        return out

    @classmethod
    def load(cls, path: Path):
        return cls.model_validate(read_json(path.read_bytes()))


@dataclass(frozen=True, slots=True)
class Sample:
    stream: str
    t_ns: int
    data: tuple[float, ...] | bytes


def validate(sample: Sample, fields, *, decode=True):
    require(type(sample.t_ns) is int and 0 <= sample.t_ns < 2**63, "invalid source timestamp")
    spec = fields.get(sample.stream)
    require(spec is not None, "unexpected channel " + sample.stream)
    value = sample.data
    if isinstance(spec, Camera):
        require(isinstance(value, bytes) and 0 < len(value) < 16_777_216, "invalid frame")
        if decode:
            try:
                with Image.open(BytesIO(value), formats=("JPEG", "PNG", "WEBP")) as im:
                    require(
                        im.size == (spec.width, spec.height)
                        and not getattr(im, "is_animated", False),
                        "frame dimensions or encoding differ",
                    )
                    im.load()
            except (OSError, UnidentifiedImageError, Image.DecompressionBombError) as exc:
                raise ValueError("unreadable image") from exc
    else:
        require(
            isinstance(value, tuple)
            and len(value) == len(spec.names)
            and all(type(v) in (float, int) and math.isfinite(v) and abs(v) < 3e38 for v in value),
            "invalid numeric vector",
        )


def image_format(data: bytes):
    if data.startswith(b"\xff\xd8"):
        return "jpeg"
    return "png" if data.startswith(b"\x89PNG") else "webp"


def compact(value):
    return json.dumps(value, separators=(",", ":"), allow_nan=False).encode()


class Capture:
    """A single writer. Preserve source stamp and the order in which samples arrived."""

    def __init__(self, path: Path, profile: Profile, *, provenance=None):
        self.fields = profile.channels()
        self.fp = path.open("xb")
        self.count = Counter()
        self.ids = {}
        try:
            self.writer = Writer(self.fp, enable_data_crcs=True)
            self.writer.start(library="exokern-birch")
            self.writer.add_metadata(
                "exokern.profile.v1",
                {
                    "profile": profile.model_dump_json(),
                    "provenance": compact(provenance or {}).decode(),
                },
            )
            for key, field in self.fields.items():
                if isinstance(field, Camera):
                    name = "foxglove.CompressedImage"
                    props = {
                        "timestamp": {
                            "type": "object",
                            "properties": {"sec": {"type": "integer"}, "nsec": {"type": "integer"}},
                        },
                        "frame_id": {"type": "string"},
                        "data": {"type": "string", "contentEncoding": "base64"},
                        "format": {"type": "string"},
                    }
                else:
                    name = "exokern." + key + ".v1"
                    props = {"values": {"type": "array", "items": {"type": "number"}}}
                schema = self.writer.register_schema(
                    name,
                    "jsonschema",
                    compact({"type": "object", "properties": props, "required": list(props)}),
                )
                self.ids[key] = self.writer.register_channel(
                    "/" + key, "json", schema, {"contract": field.model_dump_json()}
                )
        except Exception:
            self.fp.close()
            raise

    def append(self, sample: Sample):
        validate(sample, self.fields, decode=False)
        stream, stamp, value = sample.stream, sample.t_ns, sample.data
        if isinstance(value, bytes):
            sec, nsec = divmod(stamp, 10**9)
            payload = {
                "timestamp": {"sec": sec, "nsec": nsec},
                "frame_id": stream[7:],
                "format": image_format(value),
                "data": base64.b64encode(value).decode("ascii"),
            }
        else:
            payload = {"values": value}
        self.writer.add_message(
            self.ids[stream], stamp, compact(payload), stamp, self.count[stream]
        )
        self.count[stream] += 1

    def close(self):
        if not self.fp.closed:
            try:
                self.writer.finish()
                self.fp.flush()
                os.fsync(self.fp.fileno())
            finally:
                self.fp.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


def describe(path: Path):
    require(path.is_file() and not path.is_symlink(), "expected a local MCAP")
    with path.open("rb") as fp:
        records = [
            m
            for m in SeekingReader(
                fp, validate_crcs=True, record_size_limit=32 * 1024 * 1024
            ).iter_metadata()
            if m.name == "exokern.profile.v1"
        ]
    require(len(records) == 1, "expected one native profile")
    metadata = records[0].metadata
    stored = Profile.model_validate(read_json(metadata["profile"]))
    info = read_json(metadata.get("provenance", "{}"))
    require(isinstance(info, dict), "invalid provenance")
    return stored, info


def capture_info(path: Path, profile: Profile):
    stored, info = describe(path)
    require(stored == profile, "profile differs from the one recorded in MCAP")
    return info


def samples(path: Path, profile: Profile, decode=True) -> Iterator[Sample]:
    capture_info(path, profile)
    fields = profile.channels()
    with path.open("rb") as fp:
        reader = NonSeekingReader(fp, validate_crcs=True, record_size_limit=32 * 1024 * 1024)
        for _, ch, msg in reader.iter_messages(log_time_order=False):
            key = ch.topic.removeprefix("/")
            require(key in fields and ch.message_encoding == "json", "unexpected MCAP channel")
            require(
                read_json(ch.metadata["contract"]) == fields[key].model_dump(),
                "profile does not match stored channel",
            )
            payload = read_json(msg.data)
            value = (
                base64.b64decode(payload["data"], validate=True)
                if isinstance(fields[key], Camera)
                else tuple(payload["values"])
            )
            sample = Sample(key, msg.publish_time, value)
            validate(sample, fields, decode=decode)
            yield sample


def nearest_index(stamps: list[int], t: int):
    i = bisect_left(stamps, t)
    if i == len(stamps) or (i and t - stamps[i - 1] <= stamps[i] - t):
        return i - 1
    return i


def analyze(profile: Profile, events: Iterable[Sample]) -> dict:
    """Report observability and export eligibility. No inference about physical success."""
    fields = profile.channels()
    stamps = {k: [] for k in fields}
    blockers = []
    warnings = []
    grip = profile.gripper
    index = profile.state.names.index(grip.name) if grip else None
    closes = []
    open_seen = False
    first_images = {}
    changing = set()
    fingerprint = sha256()
    epoch = None
    for s in events:
        validate(s, fields)
        if epoch is None:
            epoch = s.t_ns
        payload = s.data if isinstance(s.data, bytes) else compact([float(v) for v in s.data])
        fingerprint.update(compact([s.stream, s.t_ns - epoch, len(payload)]))
        fingerprint.update(payload)
        values = stamps[s.stream]
        if values and values[-1] >= s.t_ns:
            blockers.append("order:" + s.stream)
        values.append(s.t_ns)
        if isinstance(s.data, bytes) and first_images.setdefault(s.stream, s.data) != s.data:
            changing.add(s.stream)
        if grip and s.stream == "state":
            q = (s.data[index] - grip.open) / (grip.closed - grip.open)
            if q < -0.05 or q > 1.05:
                blockers.append("grip_range")
            if q <= 0.25:
                open_seen = True
            elif q >= 0.75 and open_seen:
                closes.append(s.t_ns)
                open_seen = False
    all_first = [min(t) for t in stamps.values() if t]
    start = min(all_first, default=0)
    last = max((max(t) for t in stamps.values() if t), default=start)
    duration = (last - start) / 1e9
    if duration < profile.min_duration_s:
        blockers.append("too_short")
    if duration > profile.limit_s + 0.1:
        blockers.append("over_limit")
    if profile.clock == "unknown":
        blockers.append("clock_unverified")
    if profile.purpose == "evaluation":
        blockers.append("reserved_for_evaluation")
    if profile.action_kind == "none":
        blockers.append("action_target_unknown")
    if profile.action_kind == "derived":
        warnings.append("validate_derived_targets")
    if grip and grip.require_close and not closes:
        blockers.append("missing_grip_close")
    stats = {}
    for key, times in stamps.items():
        target = fields[key].hz
        gaps = [b - a for a, b in itertools.pairwise(times)]
        dt = (times[-1] - times[0]) / 1e9 if times else 0
        rate = (len(times) - 1) / dt if dt > 0 else 0
        worst = max(gaps, default=0)
        if not times:
            blockers.append("missing:" + key)
        else:
            if len(times) < 2 or rate < 0.9 * target or rate > 1.1 * target:
                blockers.append("rate:" + key)
            if worst > 1.75e9 / target:
                blockers.append("gap:" + key)
            if times[0] - start > 1.5e9 / target or last - times[-1] > 1.5e9 / target:
                blockers.append("coverage:" + key)
            if key in first_images and key not in changing:
                warnings.append("identical_frames:" + key)
        stats[key] = {
            "count": len(times),
            "hz": round(rate, 3),
            "max_gap_ms": round(worst / 1e6, 4),
        }
    # Compare the lower-rate samples with their nearest higher-rate neighbours.
    # Include direct camera-to-camera comparisons, which state-only checks can miss.
    skew = {}
    keys = sorted(stamps, key=lambda k: (k.startswith("camera."), k == "action", k))
    for i, key in enumerate(keys):
        for other in keys[i + 1 :]:
            a, b = stamps[key], stamps[other]
            if not a or not b or "order:" + key in blockers or "order:" + other in blockers:
                continue
            if fields[key].hz > fields[other].hz:
                a, b = b, a
            delta = max(abs(t - b[nearest_index(b, t)]) for t in a)
            if fields[key].hz == fields[other].hz:
                delta = max(delta, max(abs(t - a[nearest_index(a, t)]) for t in b))
            skew[key + "/" + other] = delta / 1e6
    sync = max(skew.values(), default=None)
    if sync is not None and sync > profile.sync_ms:
        blockers.append("sync_exceeded")
    return {
        "sample_sha256": fingerprint.hexdigest(),
        "start_ns": start,
        "end_ns": last,
        "streams": stats,
        "blockers": sorted(set(blockers)),
        "warnings": sorted(set(warnings)),
        "duration_s": round(duration, 6),
        "sync_ms": sync,
        "pair_max_ms": skew,
        "close_times_s": [(v - start) / 1e9 for v in closes],
        "eligible": not blockers,
    }
