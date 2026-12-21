"""Compare clock provenance, timestamp meaning and an independent event series."""

from __future__ import annotations

from hashlib import sha256
from itertools import combinations, pairwise
from math import ceil
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from .skill.scripts import project
from .skill.scripts.engineer import read_json
from .streams import Contract, Name, analyze, capture_info, nearest_index, require, samples

Stamp = Annotated[int, Field(ge=0, lt=2**63)]
Description = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class Source(Contract):
    source_clock: Name
    timeline: Name
    stamp: Literal["measurement", "exposure", "issued", "derived_target", "arrival", "unknown"]
    uncertainty_ms: float = Field(gt=0, le=10000)


class Event(Contract):
    id: Name
    t_ns: dict[str, Stamp] = Field(min_length=1, max_length=10)


class Evidence(Contract):
    profile_sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
    reference_sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")] | None = None
    simulation: bool = False
    session: Name
    method: Description
    mapping: Description | None = None
    streams: dict[str, Source] = Field(min_length=1, max_length=10)
    valid_until_ns: Stamp
    events: list[Event] = Field(min_length=3, max_length=256)


def fingerprint(profile):
    return sha256(project.encode(profile.model_dump())).hexdigest()


def read_evidence(path: Path | None):
    if path is None:
        return None
    require(
        path.is_file() and not path.is_symlink() and path.stat().st_size <= 500000,
        "use a small local timing file",
    )
    try:
        return Evidence.model_validate(read_json(path.read_bytes())).model_dump()
    except (ValueError, KeyError) as exc:
        raise ValueError(
            "incomplete timing evidence, check stream metadata and at least three independent events"
        ) from exc


def template(profile, path):
    channels = profile.channels()
    blank = {"source_clock": None, "timeline": None, "stamp": None, "uncertainty_ms": None}
    project.append(
        path,
        {
            "profile_sha256": fingerprint(profile),
            "session": None,
            "method": None,
            "mapping": None,
            "streams": dict.fromkeys(channels, blank),
            "valid_until_ns": None,
            "events": [{"id": f"event-{i}", "t_ns": dict.fromkeys(channels)} for i in (1, 2, 3)],
        },
    )


def preflight(
    profile, evidence=None, *, start_ns=None, end_ns=None, skew_ms=None, simulation=False
):
    report = {
        "profile_sha256": fingerprint(profile),
        "hardware": "unverified",
        "clock": profile.clock,
        "tolerance_ms": profile.sync_ms,
        "observed_skew_ms": skew_ms,
        "bound_ms": None,
        "max_drift_ppm": None,
        "scope": "Reference events in the timestamps actually used. Device identity, event attribution and error bounds need independent confirmation.",
    }
    issues = []
    if profile.clock == "unknown":
        issues.append("clock_unverified")
    if evidence is None:
        if simulation and not issues:
            return dict(
                report,
                status="simulation_clock",
                issues=[],
                bound_ms=0.0,
                scope="Declared simulation time only. No evidence about a physical clock.",
            )
        return dict(
            report,
            status="unverified",
            issues=issues + ["clock_evidence_missing"],
            next_check="Identify the clock, timestamp meaning and error bound for each stream. Compare shared reference events.",
        )
    proof = Evidence.model_validate(evidence)
    if proof.simulation != simulation:
        issues.append("timing_origin")
    report["evidence_sha256"] = sha256(project.encode(proof.model_dump())).hexdigest()
    report["events"] = len(proof.events)
    report["session"] = proof.session
    report["valid_until_ns"] = proof.valid_until_ns
    if proof.profile_sha256 != report["profile_sha256"]:
        issues.append("timing_profile_changed")
    sources = proof.streams
    if set(sources) != set(profile.channels()):
        issues.append("clock_streams")
    if len({s.timeline for s in sources.values()}) != 1 or (
        profile.clock == "shared" and len({s.source_clock for s in sources.values()}) != 1
    ):
        issues.append("clock_domains")
    if profile.clock == "aligned" and not proof.mapping:
        issues.append("mapping_missing")
    for key, s in sources.items():
        required = {
            "state": "measurement",
            "action": "derived_target" if profile.action_kind == "derived" else "issued",
        }.get(key, "exposure")
        if s.stamp != required:
            issues.append("stamp_semantics:" + key)
    if "state" not in sources:
        return dict(report, status="inconsistent", issues=sorted(set(issues)))
    times = []
    # A command stamped on the state clock can share the clock reference, never its semantics.
    for event in proof.events:
        row = event.t_ns.copy()
        if (
            "state" in row
            and "action" in sources
            and sources["action"].source_clock == sources["state"].source_clock
        ):
            row.setdefault("action", row["state"])
        if row.keys() != sources.keys():
            issues.append("event_incomplete")
        times.append(row)
    if len({e.id for e in proof.events}) != len(times):
        issues.append("event_incomplete")
    if "event_incomplete" in issues:
        return dict(report, status="inconsistent", issues=sorted(set(issues)))
    if any(a[k] >= b[k] for a, b in pairwise(times) for k in sources):
        return dict(report, status="inconsistent", issues=sorted(set(issues + ["event_order"])))
    first = times[0]["state"]
    last = times[-1]["state"]
    if (
        proof.valid_until_ns < max(times[-1].values())
        or (start_ns is not None and start_ns < first)
        or (
            end_ns is not None
            and (end_ns > proof.valid_until_ns or (start_ns is not None and start_ns > end_ns))
        )
    ):
        issues.append("timing_expired")
    pairs = {}
    worst = drift = 0.0
    for key, other in combinations(sorted(sources), 2):
        offsets = [row[other] - row[key] for row in times]
        peak = max(abs(x) for x in offsets) / 1e6
        slope = abs(offsets[-1] - offsets[0]) / (last - first)
        elapsed = max(0, (last if end_ns is None else end_ns) - last)
        bound = (
            peak
            + sources[key].uncertainty_ms
            + sources[other].uncertainty_ms
            + slope * elapsed / 1e6
        )
        worst = max(worst, bound)
        drift = max(drift, slope * 1e6)
        pairs[key + "/" + other] = {
            "peak_ms": peak,
            "endpoint_drift_ppm": round(slope * 1e6, 6),
            "bound_ms": round(bound, 6),
        }
    if worst + (skew_ms or 0) > profile.sync_ms:
        issues.append("timing_budget")
    return dict(
        report,
        status="inconsistent"
        if issues
        else ("simulation_clock" if simulation else "event_checked"),
        issues=sorted(set(issues)),
        pairs=pairs,
        bound_ms=round(worst, 6),
        max_drift_ppm=round(drift, 6),
    )


def window(profile, evidence, check, seconds, *, start_ns=None):
    """Reject a duration that cannot fit even with an immediate start and no pauses."""
    if not evidence or check["issues"]:
        return None
    if start_ns is None:
        start_ns = max(evidence["events"][-1]["t_ns"].values())
    finish = start_ns + ceil(seconds * 1_000_000_000)
    projected = preflight(
        profile,
        evidence,
        start_ns=start_ns,
        end_ns=finish,
        skew_ms=check["observed_skew_ms"],
        simulation=check["status"] == "simulation_clock",
    )
    codes = {"timing_expired": "timing_window_short", "timing_budget": "drift_budget"}
    return {
        "assumed_start_ns": start_ns,
        "earliest_end_ns": finish,
        "recording_s": seconds,
        "valid_until_ns": check["valid_until_ns"],
        "projected_bound_ms": projected["bound_ms"],
        "issues": sorted(codes.get(code, code) for code in projected["issues"]),
        "scope": "Optimistic continuous capture from the last reference or latest sample. "
        "Exclude pauses and retries. Recheck timing, drift and measured skew during capture.",
    }


def measured(profile, events, origin):
    result = analyze(profile, events)
    evidence = origin.get("timing")
    result["timing"] = preflight(
        profile,
        evidence,
        start_ns=result["start_ns"],
        end_ns=result["end_ns"],
        skew_ms=result["sync_ms"],
        simulation=origin.get("origin") == "simulation",
    )
    extra = result["timing"]["issues"].copy()
    if origin.get("diagnostic") is True:
        extra.append("diagnostic_only")
    result["blockers"] = sorted(set(result["blockers"] + extra))
    result["eligible"] = not result["blockers"]
    return result


def file_audit(path, profile):
    return measured(profile, samples(path, profile, decode=False), capture_info(path, profile))


def live(station):
    """Run on a locked snapshot. Only compare samples bracketed in the other stream."""
    fields = station.fields
    windows = {key: list(times) for key, times in station.windows.items()}
    issues = ["clock_reset"] if station.clock_reset else []
    for key, times in windows.items():
        if not station.fresh(key):
            issues.append("missing:" + key)
        elif len(times) < 3:
            issues.append("waiting:" + key)
        else:
            rate = (len(times) - 1) * 1e9 / (times[-1] - times[0])
            if not 0.90 * fields[key].hz <= rate <= 1.10 * fields[key].hz:
                issues.append("rate:" + key)
            if any(b - a > 1.75e9 / fields[key].hz for a, b in pairwise(times)):
                issues.append("gap:" + key)
    if station.profile.action_kind == "none" and station.profile.purpose != "evaluation":
        issues.append("action_target_unknown")
    pairs = {}
    for key, other in combinations(windows, 2):
        first, second = sorted([key, other], key=lambda k: fields[k].hz)
        directions = [(first, second)]
        if fields[first].hz == fields[second].hz:
            directions.append((second, first))
        if not windows[key] or not windows[other]:
            continue
        if abs(windows[key][-1] - windows[other][-1]) > 1.75e9 / fields[first].hz:
            issues.append("stream_lag:" + key + "/" + other)
        deltas = []
        for src, dest in directions:
            a, b = windows[src], windows[dest]
            deltas.extend(abs(t - b[nearest_index(b, t)]) for t in a if b[0] <= t <= b[-1])
        if not deltas:
            issues.append("no_overlap:" + key + "/" + other)
        else:
            pairs[key + "/" + other] = max(deltas) / 1e6
    start = min((t[0] for t in windows.values() if t), default=None)
    end = max((t[-1] for t in windows.values() if t), default=None)
    check = preflight(
        station.profile,
        station.timing,
        start_ns=start,
        end_ns=end,
        skew_ms=max(pairs.values(), default=None),
    )
    if station.timing:
        last_reference = station.timing["events"][-1]["t_ns"]
        for stream, times in windows.items():
            reference = last_reference.get(stream, last_reference.get("state"))
            if times and reference is not None and reference > times[-1]:
                issues.append("reference_ahead")
    forecast = None
    if station.state == "idle" and end is not None and not issues:
        forecast = window(
            station.profile, station.timing, check, station.profile.min_duration_s, start_ns=end
        )
        if forecast:
            issues.extend(forecast["issues"])
    issues = sorted(set(issues + check["issues"]))
    return dict(
        check,
        issues=issues,
        pilot_only=bool(issues),
        observed_pairs_ms=pairs,
        timing_window=forecast,
    )
