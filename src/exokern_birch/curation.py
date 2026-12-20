"""Audit decisions against the project record and the underlying measurements."""

from collections import Counter
from itertools import combinations, product

import numpy as np
from mcap.exceptions import McapError

from .outcomes import resolve
from .station import EPISODES, context, evidence_index, folder, load_record, verified_take
from .streams import Profile, capture_info, require, samples


def motion_metrics(times, values):
    """Descriptive only. Mixed axes are deliberately not reduced to one norm."""
    if len(times) < 2 or min(np.diff(times)) <= 0:
        return None
    dt = np.diff(times) * 1e-9
    q = np.asarray(values, dtype=float)
    dq = np.diff(q, axis=0)
    velocity = dq / dt[:, None]
    acceleration = (
        np.diff(velocity, axis=0) / ((dt[1:] + dt[:-1])[:, None] / 2) if len(dt) > 1 else None
    )
    signs = [v[v != 0] for v in np.sign(dq).T]
    return {
        "start": q[0].tolist(),
        "path": np.abs(dq).sum(axis=0).round(9).tolist(),
        "peak_speed": np.abs(velocity).max(axis=0).round(9).tolist(),
        "peak_acceleration": None
        if acceleration is None
        else np.abs(acceleration).max(axis=0).round(9).tolist(),
        "reversals": [int((v[:-1] * v[1:] < 0).sum()) for v in signs],
    }


def recheck(record, path, profile):
    times = []
    states = []

    def observe():
        for sample in samples(path, profile, decode=False):
            if window := record.get("source_window_ns"):
                require(window[0] <= sample.t_ns < window[1], "source window violated")
            if sample.stream == "state":
                times.append(sample.t_ns)
                states.append(sample.data)
            yield sample

    provenance = capture_info(path, profile)
    from .timing import measured as check_recording

    measured = check_recording(profile, observe(), provenance)
    require(
        all(
            provenance.get(k) == record.get(k)
            for k in ("source_id", "origin", "source_window_ns", "original_sha256")
        ),
        "source attribution changed",
    )
    return measured, motion_metrics(times, states)


def recording_contract(profile):
    # Known starting conditions belong to a take. Keep the measurement contract constant.
    return profile.model_copy(update={"reference_tags": {}})


def choose(records, profile, *, allow_derived=False):
    """Keep disjoint clips together in the split. Reject overlaps and repeated content."""
    kept = []
    identities = {}
    content = set()
    target = recording_contract(profile).model_dump()
    for rec in sorted(records, key=lambda r: r["id"]):
        excluded = rec.setdefault("excluded", [])
        accepted = rec.get("signals_accepted", rec.get("exportable"))
        rec["exportable"] = False
        if "integrity" in excluded:
            continue
        if rec["decision"] != "keep":
            excluded.append(rec["decision"])
        if rec["profile"].get("criterion"):
            outcome = rec.get("outcome") or {"status": "pending"}
            if outcome["status"] != "met":
                excluded.append("outcome_" + outcome["status"])
        if rec.get("context_changed"):
            excluded.append("context_changed")
        if dict(rec["profile"], reference_tags={}) != target:
            excluded.append("other_profile")
        if rec["profile"]["action_kind"] == "derived" and not allow_derived:
            excluded.append("unreviewed_derivation")
        excluded.extend(rec["audit"]["blockers"])
        if (not accepted or not rec["audit"]["eligible"]) and not excluded:
            excluded.append("not_exportable")
        if excluded:
            continue
        identity = rec["source_id"]
        digest = rec["audit"]["sample_sha256"]
        window = rec.get("source_window_ns") or [0, 2**63]
        seen = identities.setdefault(identity, [])
        if any(window[0] < end and window[1] > start for start, end in seen):
            excluded.append("repeat_source")
        if digest in content:
            excluded.append("duplicate_content")
        # Link alias groups even when the current file is a duplicate.
        content.add(digest)
        seen.append(window)
        if not excluded:
            rec["exportable"] = True
            kept.append(rec)
    return kept


def distribution(profile, kept):
    return {
        group: {tag: sum(r["tags"].get(group) == tag for r in kept) for tag in options}
        for group, options in profile.coverage.items()
    }


def missing_pairs(profile, kept, limit=50):
    """Unseen pairs of requested labels, even when every individual value has examples."""
    gaps = []
    for a, b in combinations(profile.coverage, 2):
        seen = {(r["tags"].get(a), r["tags"].get(b)) for r in kept}
        for x, y in product(profile.coverage[a], profile.coverage[b]):
            if (x, y) not in seen:
                gaps.append({a: x, b: y})
                if len(gaps) >= limit:
                    return gaps
    return gaps


def audit(root, profile=None, *, allow_derived=False):
    meta, events, revision, now = context(root)
    index = evidence_index(events)
    good = []
    rows = []
    current = {}
    for entry in sorted((root / EPISODES).glob("*/decision.json")):
        key = entry.parent.name
        row = {"id": key, "excluded": []}
        rows.append(row)
        try:
            directory = folder(root, key)
            rec, path = verified_take(root, key, index=index)
            require(
                rec["project"] == meta["project"]
                and ((rec["origin"] == "simulation") == meta["demo"]),
                "wrong project",
            )
            before = load_record(directory / "review.json")
            require(all(rec[k] == v for k, v in before.items()), "review changed")
            p = Profile.model_validate(rec["profile"])
            rec["context_changed"] = rec["context"] != now
            rec["outcome"] = resolve(root, rec, index)
            row["outcome"] = rec["outcome"]
            rec["excluded"] = row["excluded"]
            row.update(
                sha256=rec["sha256"],
                source_id=rec["source_id"],
                decision=rec["decision"],
                tags=rec["tags"],
                origin=rec["origin"],
                duration_s=rec["audit"]["duration_s"],
                warnings=rec["audit"]["warnings"],
            )
            measured, motion = recheck(rec, path, p)
            if rec.get("signals_accepted", rec.get("exportable")):
                require(measured == rec["audit"] and measured["eligible"], "recheck failed")
            if not rec["context_changed"] and rec["decision"] == "keep":
                contract = recording_contract(p)
                current[contract.model_dump_json()] = contract
            row.update(
                motion=motion,
                sync_ms=measured["sync_ms"],
                timing=measured["timing"],
                close_times_s=measured["close_times_s"],
            )
            good.append(rec)
        except (ValueError, TypeError, OSError, KeyError, McapError, EOFError, IndexError):
            row["excluded"].append("integrity")
    if profile is None:
        require(len(current) <= 1, "multiple active profiles, supply --profile")
        if current:
            profile = next(iter(current.values()))
        elif good:
            profile = Profile.model_validate(good[-1]["profile"])
    if profile:
        profile = recording_contract(profile)
    kept = choose(good, profile, allow_derived=allow_derived) if profile else []
    coverage = distribution(profile, kept) if profile else {}
    selected = [k["id"] for k in kept]
    selected_ids = set(selected)
    for row in rows:
        row["exportable"] = row["id"] in selected_ids
    starts = [
        row["motion"]["start"] for row in rows if row["id"] in selected_ids and row.get("motion")
    ]
    return {
        "project": meta["project"],
        "revision": revision,
        "context": now,
        "profile": profile.model_dump() if profile else None,
        "selected": selected,
        "episodes": rows,
        "coverage": coverage,
        "missing_pairs": missing_pairs(profile, kept) if profile else [],
        "missing": {k: [v for v, n in values.items() if not n] for k, values in coverage.items()},
        "start_range": [[min(axis), max(axis)] for axis in zip(*starts)],
        "exclusions": dict(Counter(reason for row in rows for reason in row["excluded"])),
        "derived_accepted": allow_derived,
        "scope": "Reviewed signals only. Task success, scene diversity and session independence need separate evidence.",
    }
