"""Score recorded task outcomes independently of the application's completion flag."""

import argparse
import itertools
import json
import math
import operator
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path

OPS = {
    "ge": operator.ge,
    "gt": operator.gt,
    "eq": operator.eq,
    "lt": operator.lt,
    "le": operator.le,
}
STATES = ("pass", "fail", "unknown", "conflict")


def require(valid, message):
    if not valid:
        raise ValueError(message)


def unique(items):
    result = dict(items)
    require(len(result) == len(items), "duplicate JSON key")
    return result


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


def named(value):
    return isinstance(value, str) and value and value == value.strip()


def fields(obj, expected):
    require(
        isinstance(obj, dict) and set(obj) == set(expected.split()), f"expected fields {expected}"
    )


def origins(graph):
    """Unlisted channels are treated as declared raw sources, never authenticated ones."""
    require(isinstance(graph, dict), "expected a lineage mapping")
    resolved = {}

    def roots(channel, seen=frozenset()):
        require(named(channel) and channel not in seen, "invalid or circular lineage")
        if channel in resolved:
            return resolved[channel]
        if channel not in graph:
            return {channel}
        parents = graph[channel]
        require(
            isinstance(parents, list) and parents, "list the parent sources or omit the raw channel"
        )
        resolved[channel] = set().union(*(roots(p, seen | {channel}) for p in parents))
        return resolved[channel]

    for key in graph:
        roots(key)
    return roots


def validate(plan):
    fields(plan, "task controller rules" + (" lineage" if "lineage" in plan else ""))
    require(named(plan["task"]) and named(plan["controller"]), "task and controller are required")
    rules = plan["rules"]
    require(isinstance(rules, list) and rules, "provide at least one acceptance rule")
    for rule in rules:
        fields(rule, "signal unit sources op threshold from_ms through_ms max_gap_ms")
        require(named(rule["signal"]) and named(rule["unit"]), "signal and unit required")
        require(rule["op"] in OPS and number(rule["threshold"]), "invalid threshold")
        sources = rule["sources"]
        require(
            isinstance(sources, list)
            and sources
            and all(map(named, sources))
            and len(sources) == len(set(sources))
            and plan["controller"] not in sources,
            "require distinct measurement sources outside the controller",
        )
        require(
            all(type(rule[k]) is int for k in ("from_ms", "through_ms", "max_gap_ms"))
            and 0 <= rule["from_ms"] <= rule["through_ms"]
            and rule["max_gap_ms"] > 0,
            "invalid measurement window",
        )
    require(len({r["signal"] for r in rules}) == len(rules), "duplicate rule signal")


def adjudicate(rule, rows, roots, controller, aligned):
    used = roots(controller).copy()
    reasons = []
    failed = set()
    outcomes = defaultdict(set)
    window = (rule["from_ms"], rule["through_ms"])
    for source in rule["sources"]:
        raw = roots(source)
        if used & raw:
            reasons.append(f"{source}: shared origin")
        used.update(raw)
        values = {}
        for row in rows.get((source, rule["signal"]), []):
            t = row["offset_ms"]
            if not window[0] <= t <= window[1]:
                continue
            value = row["value"]
            if row["independent"] is not True or row["unit"] != rule["unit"] or value is None:
                reasons.append(f"{source}: invalid witness at {t} ms")
                continue
            met = OPS[rule["op"]](value, rule["threshold"])
            outcomes[t].add(met)
            if not met:
                failed.add(t)
            if t in values and values[t] != value:
                reasons.append(f"{source}: inconsistent duplicate at {t} ms")
            values[t] = value
        stamps = sorted(values)
        if not stamps or (stamps[0], stamps[-1]) != window:
            reasons.append(f"{source}: missing window boundary")
        if any(b - a > rule["max_gap_ms"] for a, b in itertools.pairwise(stamps)):
            reasons.append(f"{source}: measurement gap")
    conflict = sorted(t for t, s in outcomes.items() if len(s) > 1)
    if not aligned:
        reasons.append("time reference unknown")
    if conflict and aligned:
        status = "conflict"
    elif reasons:
        status = "unknown"
    else:
        status = "fail" if failed else "pass"
    return {
        "signal": rule["signal"],
        "status": status,
        "issues": reasons,
        "failed_at_ms": sorted(failed),
        "conflict_at_ms": conflict,
        "witness_roots": {s: sorted(roots(s)) for s in rule["sources"]},
    }


def evaluate(plan, log):
    validate(plan)
    roots = origins(plan.get("lineage", {}))
    fields(log, "task basis trials")
    require(
        log["task"] == plan["task"]
        and log["basis"] in ("simulation", "bench", "operation", "fixture"),
        "task or evidence basis mismatch",
    )
    require(isinstance(log["trials"], list) and log["trials"], "empty trial list")
    seen = set()
    results = []
    for trial in log["trials"]:
        fields(trial, "id reported aligned observations")
        key = trial["id"]
        require(named(key) and key not in seen, "empty or duplicate trial ID")
        seen.add(key)
        require(
            (trial["reported"] is None or type(trial["reported"]) is bool)
            and type(trial["aligned"]) is bool,
            "invalid report or alignment",
        )
        require(isinstance(trial["observations"], list), "expected observation list")
        rows = defaultdict(list)
        for row in trial["observations"]:
            fields(row, "source independent offset_ms signal unit value")
            require(
                all(named(row[k]) for k in ("source", "signal", "unit"))
                and type(row["independent"]) is bool
                and type(row["offset_ms"]) is int
                and (row["value"] is None or number(row["value"])),
                "invalid observation",
            )
            rows[row["source"], row["signal"]].append(row)
        scores = [
            adjudicate(r, rows, roots, plan["controller"], trial["aligned"]) for r in plan["rules"]
        ]
        flags = {r["status"] for r in scores}
        state = next(s for s in ("conflict", "fail", "unknown", "pass") if s in flags)
        results.append({"id": key, "reported": trial["reported"], "status": state, "rules": scores})
    counts = Counter(r["status"] for r in results)
    return {
        "task": plan["task"],
        "basis": log["basis"],
        "authority": "none",
        "counts": {s: counts[s] for s in STATES},
        "false_positives": [
            r["id"] for r in results if r["reported"] is True and r["status"] == "fail"
        ],
        "false_negatives": [
            r["id"] for r in results if r["reported"] is False and r["status"] == "pass"
        ],
        "unresolved": [r["id"] for r in results if r["status"] in ("unknown", "conflict")],
        "trials": results,
        "scope": "Declared sources and sampled windows only. Sensor origin, physical timing and task suitability require separate confirmation.",
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("criteria", type=Path)
    cli.add_argument("observations", type=Path)
    cli.add_argument(
        "--strict",
        action="store_true",
        help="exit 3 if any task did not pass or a reported result disagrees",
    )
    args = cli.parse_args()
    try:
        blobs = [p.read_bytes() for p in (args.criteria, args.observations)]
        result = evaluate(*(json.loads(b, object_pairs_hook=unique) for b in blobs))
        result["sha256"] = {
            key: sha256(b).hexdigest() for key, b in zip(("criteria", "observations"), blobs)
        }
        print(json.dumps(result, allow_nan=False, indent=2))
        if args.strict and (
            result["counts"]["pass"] != len(result["trials"]) or result["false_negatives"]
        ):
            raise SystemExit(3)
    except (OSError, ValueError, TypeError, OverflowError, RecursionError, KeyError) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
