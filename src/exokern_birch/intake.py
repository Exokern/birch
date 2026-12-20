"""Local file workflow for an agent or operator without a browser session."""

import os
import tempfile
from pathlib import Path

from .observe import LINE_LIMIT, parse
from .station import Station, file_hash
from .streams import Capture, Profile, describe, require, samples
from .timing import measured


def inspect(path: Path, profile=None):
    before = file_hash(path)
    stored, origin = describe(path)
    require(profile is None or profile == stored, "profile differs from the one recorded in MCAP")
    audit = measured(stored, samples(path, stored, decode=False), origin)
    require(file_hash(path) == before, "recording changed during inspection")
    return {
        "hardware": "unverified",
        "sha256": before,
        "profile": stored.model_dump(),
        "provenance": origin,
        "audit": audit,
    }


def convert_lines(
    source: Path, profile: Profile, destination: Path, source_id: str, *, timing=None
):
    require(
        source_id.isprintable() and 1 <= len(source_id) <= 256 and source_id.strip() == source_id,
        "use a stable original demonstration ID",
    )
    require(
        not destination.exists() and not destination.is_symlink() and destination.suffix == ".mcap",
        "provide a new MCAP path",
    )
    before = file_hash(source)
    origin = {
        "source_id": source_id,
        "source_sha256": before,
        "adapter": "jsonl",
        "timing": timing,
        "origin": "simulation" if profile.method.casefold() == "simulation" else "replay",
    }
    fields = profile.channels()
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        path = Path(temp) / "take.mcap"
        with source.open("rb") as stream, Capture(path, profile, provenance=origin) as recording:
            while raw := stream.readline(LINE_LIMIT + 1):
                recording.append(parse(raw, fields))
        require(recording.count["state"] > 0, "no state samples")
        require(file_hash(source) == before, "input changed while reading")
        result = inspect(path, profile)
        os.link(path, destination)
    return result


def review(root, path, expected, decision, tags, note):
    require(
        file_hash(path) == expected, "review the current file with inspect before registering it"
    )
    p, info = describe(path)
    labels = {}
    for tag in tags:
        key, sep, value = tag.partition("=")
        require(
            sep
            and key not in labels
            and value in p.coverage.get(key, [])
            and p.reference_tags.get(key, value) == value,
            "check coverage labels",
        )
        labels[key] = value
    require(
        len(note) <= 1000 and decision in ("keep", "failed", "discard"), "invalid decision or note"
    )
    source = info.get("source_id") or info.get("source_sha256") or expected
    origin = (
        "simulation"
        if p.method.casefold() == "simulation" or info.get("origin") == "simulation"
        else "replay"
    )
    summary = inspect(path, p)
    require(summary["sha256"] == expected, "reviewed capture changed")
    station = Station(
        root,
        p,
        origin=origin,
        source_id=source,
        source_window_ns=info.get("source_window_ns"),
        original_sha256=expected,
        timing=info.get("timing"),
        diagnostic=info.get("diagnostic", False),
    )
    try:
        key = station.start()
        for item in samples(path, p, decode=False):
            station.ingest(item)
        require(file_hash(path) == expected, "reviewed capture changed")
        report = station.stop()
        require(report["audit"] == summary["audit"], "capture copy differs from original")
        return station.decide(key, decision, labels, note)
    finally:
        station.close()
