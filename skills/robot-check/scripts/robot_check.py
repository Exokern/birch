"""Check recorded source-to-consumer bindings against capability requirements. Offline only."""

import argparse
import hashlib
import json
import math
import re
from itertools import pairwise
from pathlib import Path


def require(value, message):
    if not value:
        raise ValueError(message)


def unique(items):
    data = dict(items)
    require(len(data) == len(items), "duplicate field")
    return data


def text(value):
    return isinstance(value, str) and bool(value) and value.strip() == value


def index(value):
    return type(value) is int and value >= 0


def duration(value):
    return type(value) in (float, int) and math.isfinite(value) and value >= 0


def mapping(value):
    return isinstance(value, dict) and all(map(text, value))


def canonical(value):
    return json.dumps(value, sort_keys=True, allow_nan=False)


def sample(row):
    require(
        index(row["ns"]) and re.fullmatch("[0-9a-f]{64}", row["sha256"]),
        "use integer nanoseconds and lower-case SHA-256",
    )


def validate(req):
    require(
        set(req) == {"inputs", "capabilities"}
        and mapping(req["inputs"])
        and req["inputs"]
        and mapping(req["capabilities"])
        and req["capabilities"],
        "expected named inputs and capabilities",
    )
    for names in req["capabilities"].values():
        require(
            isinstance(names, list) and names and set(names) <= req["inputs"].keys(),
            "a capability requires one or more listed inputs",
        )
    used = set()
    for item in req["inputs"].values():
        require(
            set(item) == {"slot", "consumer", "topic", "match", "max_age_ms", "max_gap_ms"},
            "expected slot, consumer, topic, match and two timing budgets",
        )
        require(
            text(item["consumer"]) and text(item["topic"]) and index(item["slot"]),
            "invalid input binding",
        )
        key = (item["consumer"], item["slot"])
        require(key not in used, "conflicting slot requirements")
        used.add(key)
        require(
            mapping(item["match"]) and item["match"] and None not in item["match"].values(),
            "declare at least one known property",
        )
        require(
            duration(item["max_age_ms"])
            and duration(item["max_gap_ms"])
            and item["max_gap_ms"] > 0,
            "invalid timing budget",
        )


def decode(log):
    require(
        log["basis"] in ("simulation", "fixture", "bench", "operation", "replay")
        and text(log["session"]),
        "identify the source session",
    )
    require(type(log.get("inventory_complete", False)) is bool, "invalid completeness claim")
    require(
        log.get("clock_error_ms") is None or duration(log["clock_error_ms"]), "invalid clock error"
    )
    if log.get("remaps") is not None:
        require(mapping(log["remaps"]) and all(map(text, log["remaps"].values())), "invalid remaps")
    require(mapping(log["streams"]) and mapping(log.get("consumers", {})), "invalid inventory")
    samples = {}
    for name, stream in log["streams"].items():
        require(
            mapping(stream.get("properties", {})) and isinstance(stream["samples"], list),
            "expected stream properties and samples",
        )
        series = {}
        last = -1
        for row in stream["samples"]:
            sample(row)
            require(row["ns"] > last, "source timestamps must increase")
            last = row["ns"]
            series[last] = row["sha256"]
        samples[name] = series
    by_consumer = {}
    for consumer, receipts in log.get("consumers", {}).items():
        require(isinstance(receipts, list), "expected ordered receipts")
        out = []
        last = -1
        for receipt in receipts:
            when = receipt["ns"]
            require(
                index(when) and when > last and isinstance(receipt["slots"], list),
                "invalid receipt time or slots",
            )
            last = when
            by_slot = {}
            for slot in receipt["slots"]:
                sample(slot)
                k = slot["slot"]
                require(
                    index(k) and k not in by_slot and text(slot["stream"]),
                    "duplicate or invalid slot",
                )
                by_slot[k] = slot
            out.append((when, by_slot))
        by_consumer[consumer] = out
    return samples, by_consumer


def state(flags):
    return next(s for s in ("mismatch", "unknown", "matched") if s in flags)


def check_input(spec, log, samples, records):
    errors = set()
    gaps = set()
    ages = []
    received = []
    name = None
    uncertainty = log.get("clock_error_ms")
    if uncertainty is None or (uncertainty == 0 and log["basis"] in ("bench", "operation")):
        gaps.add("missing_clock_bound")
        uncertainty = None
    routes = log.get("remaps")
    if routes is None:
        gaps.add("binding_unknown")
    else:
        name = routes.get(spec["topic"], spec["topic"])
        if name not in samples:
            if log.get("inventory_complete"):
                errors.add("missing_stream")
            else:
                gaps.add("partial_inventory")
    if name in samples:
        source = samples[name]
        props = log["streams"][name].get("properties", {})
        for k, v in spec["match"].items():
            if props.get(k) is None:
                gaps.add(f"unknown_{k}")
            elif canonical(props[k]) != canonical(v):
                errors.add(f"different_{k}")
        if len(source) < 2:
            gaps.add("insufficient_samples")
        if any(b - a > spec["max_gap_ms"] * 1e6 for a, b in pairwise(source)):
            errors.add("source_gap")
        for when, slots in records.get(spec["consumer"], []):
            slot = slots.get(spec["slot"])
            if not slot or slot["stream"] != name:
                if any(s["stream"] == name for s in slots.values()):
                    errors.add("slot_shift")
                if slot:
                    errors.add("wrong_stream")
                else:
                    gaps.add("slot_not_observed")
                continue
            if slot["ns"] not in source:
                gaps.add("unmatched_sample")
                continue
            if slot["sha256"] != source[slot["ns"]]:
                errors.add("payload_mismatch")
                continue
            received.append(when)
            if uncertainty is not None:
                age = (when - slot["ns"]) / 1e6
                if age < -uncertainty:
                    errors.add("future_sample")
                ages.append(age + uncertainty)
        if len(received) < 2:
            gaps.add("insufficient_receipts")
        if any(b - a > spec["max_gap_ms"] * 1e6 for a, b in pairwise(received)):
            errors.add("delivery_gap")
        if ages and max(ages) > spec["max_age_ms"]:
            errors.add("age_budget")
    return {
        "status": "mismatch" if errors else "unknown" if gaps else "matched",
        "issues": sorted(errors | gaps),
        "stream": name,
        "consumer": spec["consumer"],
        "slot": spec["slot"],
        "receipts": len(received),
        "worst_age_ms": max(ages, default=None),
    }


def analyze(req, log):
    validate(req)
    src, receipts = decode(log)
    inputs = {key: check_input(item, log, src, receipts) for key, item in req["inputs"].items()}
    caps = {
        key: state({inputs[k]["status"] for k in names})
        for key, names in req["capabilities"].items()
    }
    return {
        "basis": log["basis"],
        "session": log["session"],
        "inputs": inputs,
        "capabilities": caps,
        "recheck": sorted(k for k, v in caps.items() if v != "matched"),
        "hardware": "unverified",
        "authority": "none",
        "scope": "Declared properties, observed slots and timing in the recorded window. No guarantee of calibration accuracy, live delivery or task success.",
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("requirements", type=Path)
    cli.add_argument("capture", type=Path)
    cli.add_argument("--before", type=Path, help="a previous capture under the same requirements")
    cli.add_argument(
        "--strict", action="store_true", help="exit 3 if any capability needs rechecking"
    )
    args = cli.parse_args()
    hashes = {}

    def load(path, label):
        b = path.read_bytes()
        hashes[label] = hashlib.sha256(b).hexdigest()
        obj = json.loads(b, object_pairs_hook=unique)
        canonical(obj)
        return obj

    try:
        req = load(args.requirements, "requirements")
        result = analyze(req, load(args.capture, "capture"))
        if args.before:
            previous = analyze(req, load(args.before, "before"))
            result["previous"] = previous["capabilities"]
            result["lost_matches"] = [
                k for k in result["recheck"] if result["previous"][k] == "matched"
            ]
        result["sha256"] = hashes
        print(json.dumps(result, allow_nan=False, indent=2))
        if args.strict and (result["recheck"]):
            raise SystemExit(3)
    except (
        ValueError,
        TypeError,
        KeyError,
        OverflowError,
        OSError,
        AttributeError,
        RecursionError,
    ) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
