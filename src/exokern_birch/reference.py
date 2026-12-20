"""Measure shared edges from an existing local pilot. Never drive an output or move hardware."""

from __future__ import annotations

from dataclasses import dataclass, field
from io import BytesIO
from typing import Annotated

from PIL import Image, ImageStat
from pydantic import Field

from .skill.scripts import project
from .skill.scripts.engineer import read_json
from .station import file_hash
from .streams import Contract, Name, describe, require, samples
from .timing import Description, Evidence, Source, Stamp, fingerprint, preflight


class Threshold(Contract):
    low: float
    high: float


class Flag(Threshold):
    channel: Name


class Region(Threshold):
    box: list[Annotated[int, Field(ge=0, le=8192)]] = Field(min_length=4, max_length=4)


class Detector(Contract):
    session: Name
    valid_until_ns: Stamp
    reference: Description
    mapping: Description | None = None
    streams: dict[str, Source]
    state: Flag
    cameras: dict[str, Region] = Field(min_length=1, max_length=8)


@dataclass
class Edges:
    rule: Threshold
    hz: float
    times: list[int] = field(default_factory=list)
    half_gap_ms: float = 0.0
    previous: int | None = None
    last_clear: int | None = None
    on: bool = False

    def add(self, stamp, value):
        if self.previous is not None:
            require(
                0 < stamp - self.previous <= 1.75e9 / self.hz,
                "missing or disordered reference samples",
            )
        self.previous = stamp
        if self.rule.low < value < self.rule.high:
            return
        high = value >= self.rule.high
        if self.on != high:
            require(self.last_clear is not None, "begin the recording with a low reference")
            require(len(self.times) < 512, "too many transitions in the reference capture")
            self.times.append((stamp + self.last_clear) // 2)
            # Include any intervening ambiguous samples and round the half gap outwards.
            self.half_gap_ms = max(self.half_gap_ms, ((stamp - self.last_clear + 1) // 2) / 1e6)
            self.on = high
        self.last_clear = stamp

    def check(self):
        require(
            not self.on and len(self.times) >= 6,
            "need three or more complete reference pulses with low intervals on both sides",
        )
        intervals = [b - a for a, b in zip(self.times[::2], self.times[2::2])]
        require(
            max(intervals) - min(intervals) > 4e6 * self.half_gap_ms,
            "periodic or indistinguishable reference pulses cannot be matched reliably",
        )


def detect(pilot, config, output):
    """Check an aperiodic trace, preserve the raw capture and write new evidence."""
    require(
        config.is_file() and not config.is_symlink() and config.stat().st_size <= 100_000,
        "expected a small local detector configuration",
    )
    require(not output.exists() and not output.is_symlink(), "choose a new evidence path")
    cfg = Detector.model_validate(read_json(config.read_bytes()))
    digest = file_hash(pilot)
    profile, origin = describe(pilot)
    require(profile.clock != "unknown", "identify clock sources and any upstream mapping first")
    require(
        set(cfg.streams) == set(profile.channels()) and set(cfg.cameras) == set(profile.cameras),
        "cover every recorded stream and camera with the detector",
    )
    require(
        cfg.state.channel in profile.state.names and cfg.state.low < cfg.state.high,
        "invalid state reference",
    )
    if profile.action is not None:
        require(
            cfg.streams["action"].source_clock == cfg.streams["state"].source_clock,
            "an independent command clock needs its own reference log",
        )
    index = profile.state.names.index(cfg.state.channel)
    edges = {"state": Edges(cfg.state, profile.state.hz)}
    regions = {}
    for name, r in cfg.cameras.items():
        x, y, w, h = r.box
        cam = profile.cameras[name]
        require(
            w * h > 0 and x + w <= cam.width and y + h <= cam.height and 0 <= r.low < r.high <= 255,
            "invalid reference region or luminance thresholds",
        )
        regions["camera." + name] = (x, y, x + w, y + h)
        edges["camera." + name] = Edges(r, cam.hz)
    for sample in samples(pilot, profile):
        if sample.stream == "state":
            value = sample.data[index]
        elif sample.stream in regions:
            with Image.open(BytesIO(sample.data), formats=("JPEG", "PNG", "WEBP")) as im:
                roi = im.crop(regions[sample.stream]).convert("L")
                value = ImageStat.Stat(roi).mean[0]
        else:
            continue
        edges[sample.stream].add(sample.t_ns, value)
    require(file_hash(pilot) == digest, "pilot changed during analysis")
    for k, trace in edges.items():
        trace.check()
        cfg.streams[k].uncertainty_ms += trace.half_gap_ms
    state = edges["state"]
    for k, trace in edges.items():
        require(
            len(trace.times) == len(state.times), "reference counts differ, check for missed events"
        )
        offsets = [a - b for a, b in zip(trace.times, state.times)]
        # Match pulse widths too. A flashed region with unrelated duration is not a clock.
        tolerance = (cfg.streams["state"].uncertainty_ms + cfg.streams[k].uncertainty_ms) * 2e6
        require(
            all(abs(a - b) <= tolerance for a, b in zip(offsets[::2], offsets[1::2])),
            "the reference pulse widths disagree",
        )
    events = [
        {"id": f"pulse-{i // 2 + 1}", "t_ns": {k: v.times[i] for k, v in edges.items()}}
        for i in range(0, len(state.times), 2)
    ]
    evidence = Evidence.model_validate(
        {
            "session": cfg.session,
            "method": "Rising edges of state flag and image luminance. " + cfg.reference[:440],
            "reference_sha256": digest,
            "profile_sha256": fingerprint(profile),
            "mapping": cfg.mapping,
            "streams": {k: v.model_dump() for k, v in cfg.streams.items()},
            "valid_until_ns": cfg.valid_until_ns,
            "events": events,
            "simulation": origin.get("origin") == "simulation"
            or profile.method.casefold() == "simulation",
        }
    ).model_dump()
    report = preflight(profile, evidence, simulation=evidence["simulation"])
    invalid = [k for k in report["issues"] if k != "timing_budget"]
    require(not invalid, "check time reference fields: " + ", ".join(invalid))
    project.append(output, evidence)
    return dict(
        report, reference_sha256=digest, half_gap_ms={k: v.half_gap_ms for k, v in edges.items()}
    )
