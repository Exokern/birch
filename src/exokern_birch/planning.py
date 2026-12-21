"""Estimate local recording capacity from a representative capture in the same format."""

import math

from .station import file_hash
from .streams import capture_info, require


def plan(
    profile,
    *,
    episodes,
    seconds,
    pilot=None,
    available=None,
    copies=2,
    extra_percent=20,
    timing=None,
):
    from .timing import file_audit, preflight, window

    require(
        type(episodes) is int and 1 <= episodes <= 1000000,
        "enter a positive episode count up to one million",
    )
    require(
        profile.min_duration_s <= seconds <= profile.limit_s,
        "duration is outside the profile bounds",
    )
    require(
        type(copies) is int
        and 1 <= copies <= 10
        and type(extra_percent) is int
        and 0 <= extra_percent <= 1000,
        "invalid storage assumptions",
    )
    attempts = (episodes * (100 + extra_percent) + 99) // 100
    signals = {
        key: {
            "status": "unverified",
            "target_hz": spec.hz,
            "expected_samples": math.ceil(spec.hz * seconds),
        }
        for key, spec in profile.channels().items()
    }
    prospective = preflight(profile, timing, simulation=profile.method.casefold() == "simulation")
    review = prospective["issues"].copy()
    forecast = window(profile, timing, prospective, episodes * seconds)
    if forecast:
        review.extend(forecast["issues"])
    size = None
    reserve = profile.reserve_mb * 1000000
    origin = None
    audit = None
    digest = None
    if pilot is None:
        review.append("pilot_needed")
        if profile.action_kind == "none":
            review.append("action_target_unknown")
        elif profile.action_kind == "derived":
            review.append("validate_derived_targets")
        if profile.purpose == "evaluation":
            review.append("reserved_for_evaluation")
    else:
        digest = file_hash(pilot)
        origin = capture_info(pilot, profile).get("origin", "unverified")
        audit = file_audit(pilot, profile)
        require(file_hash(pilot) == digest, "pilot changed while reading")
        review.extend(audit["blockers"] + audit["warnings"])
        for k, observed in audit["streams"].items():
            signals[k].update(
                status="recorded" if observed["count"] else "missing", observed_hz=observed["hz"]
            )
        incomplete = ("missing:", "coverage:", "rate:", "gap:", "order:", "too_short")
        if audit["duration_s"] > 0 and not any(s.startswith(incomplete) for s in review):
            size = (
                math.ceil(pilot.stat().st_size * seconds / audit["duration_s"]) * attempts * copies
            )
            if available is not None and size + reserve > available:
                review.append("insufficient_storage")
        else:
            review.append("representative_pilot_needed")
    if profile.criterion:
        review.append("independent_result_required")
    return {
        "task": profile.task,
        "robot": profile.robot,
        "method": profile.method,
        "hardware": "unverified",
        "authority": "none",
        "purpose": profile.purpose,
        "episodes": episodes,
        "seconds_each": seconds,
        "signals": signals,
        "timing": prospective,
        "timing_window": forecast,
        "review": list(dict.fromkeys(review)),
        "pilot_origin": origin,
        "pilot_sha256": digest,
        "pilot_audit": audit,
        "storage": {
            "attempts": attempts,
            "extra_percent": extra_percent,
            "copies": copies,
            "available_bytes": available,
            "reserve_bytes": reserve,
            "estimate_bytes": size,
        },
        "scope": "Planning estimate from one encoded MCAP. Recheck with varied scenes. Training files, checkpoints and other formats need separate budgets.",
    }
