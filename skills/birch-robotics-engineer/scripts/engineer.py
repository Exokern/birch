"""Small offline engineering checks. Emit evidence to stdout, never edit project files."""

import argparse
import hashlib
import itertools
import json
import math
import re
from pathlib import Path


def require(condition, message):
    if not condition:
        raise ValueError(message)


def finite(value, name):
    require(type(value) in (int, float) and math.isfinite(value), f"invalid number for {name}")
    return value


def unique(pairs):
    data = {}
    for key, value in pairs:
        require(key not in data, f"duplicate key {key!r}")
        data[key] = value
    return data


def read_json(raw):
    def invalid(value):
        raise ValueError(f"unexpected {value}")

    return json.loads(raw, object_pairs_hook=unique, parse_constant=invalid)


def absolute(topic):
    require(
        isinstance(topic, str) and re.fullmatch(r"(/[A-Za-z_][A-Za-z_0-9]*)+", topic),
        "use resolved absolute ROS topic names",
    )


def route(model, graph, recording, config):
    """Trace one declared input to a publisher and recorded headers, without starting ROS."""
    require(graph["snapshot_version"] == 1, "expected ros2-snapshot v1")
    require(
        isinstance(graph["topics"], dict)
        and isinstance(recording, list)
        and isinstance(config, dict),
        "expected topics map, header list and binding object",
    )
    name = model["topic"]
    absolute(name)
    for key in ("function", "input", "type", "frame_id"):
        require(isinstance(model[key], str) and model[key].strip(), f"empty model {key}")
    reliabilities = ("reliable", "best_effort")
    require(model["reliability"] in reliabilities, "resolve requested reliability first")
    result = {
        "function": model["function"],
        "input": model["input"],
        "physical_grasp": "unverified",
    }

    def conclusion(status, reason):
        return dict(result, status=status, reason=reason)

    if not isinstance(config.get("remaps"), dict):
        return conclusion("unknown", "Final input binding unavailable")
    for src, dst in config["remaps"].items():
        absolute(src)
        absolute(dst)
    topic = config["remaps"].get(name, name)
    result["topic"] = topic
    for header in recording:
        absolute(header["topic"])
    samples = [header for header in recording if header["topic"] == topic]
    result["messages"] = len(samples)
    entry = graph["topics"].get(topic)
    if entry is not None and not isinstance(entry.get("publishers"), dict):
        return conclusion("unknown", "Publisher inventory unavailable")
    if not entry or not entry["publishers"]:
        if samples or config.get("inventory_complete") is not True:
            return conclusion("unknown", "Capture is incomplete or conflicts with recorded headers")
        return conclusion("missing_input", "No publisher in the declared complete inventory")
    if (
        len(entry["publishers"]) != 1
        or not isinstance(entry.get("types"), list)
        or len(entry["types"]) != 1
    ):
        return conclusion("unknown", "Need a single identifiable publisher and message type")
    if entry["types"][0] != model["type"]:
        return conclusion("type_mismatch", "Published type differs from required input type")
    source, qos = next(iter(entry["publishers"].items()))
    result["source"] = source
    offered = qos.get("reliability")
    if offered not in reliabilities:
        return conclusion("unknown", "Offered reliability unavailable")
    if offered == "best_effort" and model["reliability"] == "reliable":
        return conclusion("qos_mismatch", "Offered reliability below required reliability")
    if not samples or any(
        not h.get("frame_id") or type(h.get("stamp_ns")) is not int for h in samples
    ):
        return conclusion("unknown", "Need recorded frame IDs and timestamps")
    if any(h["frame_id"] != model["frame_id"] for h in samples):
        return conclusion("frame_mismatch", "Recorded frame differs from required frame")
    times = [h["stamp_ns"] for h in samples]
    if times[0] < 0 or any(a >= b for a, b in itertools.pairwise(times)):
        return conclusion("unknown", "Timestamps are inconsistent")
    return conclusion("observed", "Matching publisher and recorded headers for the resolved name")


def split(case):
    """Partition by original demonstration across all views of the data."""
    views = case["views"]
    seed = case["seed"]
    count = case["holdout_count"]
    require(
        isinstance(views, list) and views and isinstance(seed, str) and seed.strip(),
        "views and seed required",
    )
    seen = {}
    rates = set()
    conventions = set()
    names = set()
    for view in views:
        key = view["name"]
        require(
            isinstance(key, str) and key.strip() and key not in names,
            "each view needs a unique name",
        )
        names.add(key)
        hz = finite(view["hz"], "Hz")
        require(hz > 0, "sampling rate must be positive")
        rates.add(hz)
        require(
            view["gripper"] in ("open_to_closed", "closed_to_open", "not_applicable"),
            "resolve gripper convention",
        )
        conventions.add(view["gripper"])
        mapping = view["sources"]
        require(isinstance(mapping, dict) and mapping, "provide original source identities")
        for episode, source in mapping.items():
            require(
                episode.strip()
                and isinstance(source, str)
                and source.strip()
                and source == source.strip(),
                "missing or ambiguous source ID",
            )
            seen.setdefault(source, set()).add(key)
    require(type(count) is int and 0 < count < len(seen), "need nonempty train and holdout sets")
    order = sorted(seen, key=lambda src: hashlib.sha256(json.dumps([seed, src]).encode()).digest())
    return {
        "train": sorted(order[count:]),
        "holdout": sorted(order[:count]),
        "source_count": len(order),
        "overlap_count": sum(len(group) > 1 for group in seen.values()),
        "different_rates": len(rates) > 1,
        "different_gripper_conventions": len(conventions) > 1,
        "scope": "Disjoint supplied source IDs only. Session and distribution independence unverified.",
    }


def latch(geometry, traces):
    """Check independent latch signals at part-specific probe positions."""
    tol = finite(geometry["probe_tolerance_mm"], "tolerance")
    path = geometry["path_mm"]
    require(
        tol >= 0 and path and isinstance(traces, list) and traces,
        "need a path, nonnegative tolerance and traces",
    )
    for point in path:
        require(isinstance(point, list) and len(point) == 3, "expected XYZ path")
        for value in point:
            finite(value, "path coordinate")
    targets = {}
    for variant, part in geometry["parts"].items():
        offset = finite(part["latch_x_mm"], "latch offset")
        require(
            abs(offset) + tol <= finite(part["width_mm"], "part width") / 2, "probe outside part"
        )
        targets[variant] = path[-1][0] + offset
    reference = targets[geometry["reference_variant"]]
    results = {}
    wrong = []
    unknown = []
    for row in traces:
        key = row["id"]
        require(
            isinstance(key, str) and key.strip() and key not in results,
            "missing or duplicate trace",
        )
        require(
            type(row["end_reached"]) is bool and isinstance(row["signals"], list), "invalid trace"
        )
        target = targets[row["variant"]]
        readings = set()
        for signal in row["signals"]:
            value = signal["locked"]
            require(value is None or type(value) is bool, "invalid lock signal")
            if abs(finite(signal["x_mm"], "probe position") - target) <= tol:
                readings.add(value)
        if readings == {True}:
            results[key] = "confirmed"
        elif readings == {False}:
            results[key] = "rejected"
            if row["end_reached"]:
                wrong.append(key)
        else:
            unknown.append(key)
            results[key] = "unknown"
    return {
        "inspection_x_mm": targets,
        "probe_shift_mm": {v: x - reference for v, x in targets.items()},
        "false_positive_ids": wrong,
        "open_ids": unknown,
        "results": results,
        "qualification": "open",
        "scope": "Recorded latch observations only. The path has not been qualified.",
    }


def fit(drives):
    """Fit planar yaw and timing errors, then evaluate the frozen estimate on separate drives."""
    limit = finite(drives["max_error_rad"], "residual tolerance")
    span = finite(drives["min_rate_span_rad_s"], "minimum rate span")
    require(limit > 0 and span > 0, "positive bounds required")
    groups = {"fit": [], "holdout": []}
    seen = set()
    for run in drives["runs"]:
        key = run["id"]
        require(
            isinstance(key, str) and key.strip() and key not in seen,
            "use a distinct drive ID per row",
        )
        seen.add(key)
        groups[run["set"]].append(
            (finite(run["omega_rad_s"], "turn rate"), finite(run["bearing_error_rad"], "residual"))
        )
    train, test = groups["fit"], groups["holdout"]
    out = {"estimate": None, "fit_runs": len(train), "holdout_runs": len(test)}
    rates = [x for x, y in train]
    if len(train) < 3 or max(rates) - min(rates) < span:
        return dict(
            out, status="ambiguous", reason="Insufficient angular-rate variation for separation"
        )

    def worst(rows, slope, offset):
        return max(abs(y - (slope * x + offset)) for x, y in rows)

    avg_x = math.fsum(rates) / len(train)
    avg_y = math.fsum(y for x, y in train) / len(train)
    slope = math.fsum((x - avg_x) * (y - avg_y) for x, y in train) / math.fsum(
        (x - avg_x) ** 2 for x, y in train
    )
    through_origin = math.fsum(x * y for x, y in train) / math.fsum(x * x for x in rates)
    models = {
        "within_tolerance": (0, 0),
        "time_offset": (through_origin, 0),
        "yaw_offset": (0, avg_y),
        "combined": (slope, avg_y - slope * avg_x),
    }
    errors = {k: worst(train, *m) for k, m in models.items()}
    out["fit_max_rad"] = errors
    # Select the simplest explanation using the fit partition alone.
    simple = [k for k in ("time_offset", "yaw_offset") if errors[k] <= limit]
    if errors["within_tolerance"] <= limit:
        choice = "within_tolerance"
    elif len(simple) == 2:
        return dict(out, status="ambiguous", reason="Both single-cause fits meet the tolerance")
    elif simple:
        choice = simple[0]
    elif errors["combined"] <= limit:
        choice = "combined"
    else:
        return dict(
            out,
            status="unexplained",
            reason="The planar constant-offset model misses the tolerance",
        )
    dt, yaw = models[choice]
    out.update({"candidate": choice, "estimate": {"offset_s": dt, "yaw_rad": yaw}})
    if not test:
        return dict(out, status="unverified")
    out.update({"baseline_max_rad": worst(test, 0, 0), "holdout_max_rad": worst(test, dt, yaw)})
    return dict(out, status=choice if out["holdout_max_rad"] <= limit else "holdout_failed")


def compare(case):
    """Compare documented results on one benchmark with task-specific weights."""

    def present(value):
        return isinstance(value, str) and bool(value.strip())

    mandatory = case["mandatory"]
    core = {"acceptance", "hardware", "interfaces", "versions", "safety", "data", "license"}
    require(
        isinstance(mandatory, list) and core <= set(mandatory) and all(map(present, mandatory)),
        "missing mandatory requirements",
    )
    metrics = case["metrics"]
    require(
        isinstance(metrics, dict) and metrics and present(case["benchmark"]),
        "need benchmark and weights",
    )
    for metric, rule in metrics.items():
        worst, best, weight = (finite(rule[k], metric) for k in ("worst", "best", "weight"))
        require(worst != best and weight > 0, "metric needs distinct bounds and positive weight")
    total = math.fsum(rule["weight"] for rule in metrics.values())
    options = {}
    scored = {}
    for item in case["options"]:
        key = item["id"]
        kind = item["kind"]
        require(
            present(key)
            and key not in options
            and kind in ("reuse", "configure", "adapter", "contribute", "build"),
            "invalid or duplicate option",
        )
        checks = item.get("checks", {})
        values = item.get("values", {})
        require(isinstance(checks, dict) and isinstance(values, dict), "need check and value maps")
        require(
            all(v is None or type(v) is bool for v in checks.values()),
            "checks must be boolean or null",
        )
        missing = [k for k in ("version", "evidence") if not present(item.get(k))]
        if item.get("benchmark") != case["benchmark"]:
            missing.append("same benchmark")
        if kind == "build" and not present(item.get("advantage_evidence")):
            missing.append("advantage evidence")
        unknown = [k for k in mandatory if checks.get(k) is None]
        failed = [k for k in mandatory if checks.get(k) is False]
        unknown.extend(k for k in metrics if values.get(k) is None)
        record = {"kind": kind, "missing": missing + unknown, "failed": failed}
        if missing or (unknown and not failed):
            record["status"] = "untested"
        elif failed:
            record["status"] = "failed"
        else:
            utilities = {}
            for k, rule in metrics.items():
                scaled = (finite(values[k], k) - rule["worst"]) / (rule["best"] - rule["worst"])
                utilities[k] = max(0.0, min(1.0, scaled))
            score = math.fsum(utilities[k] * rule["weight"] for k, rule in metrics.items()) / total
            scored[key] = score
            record.update(status="eligible", score=score, utilities=utilities)
        options[key] = record
    require(case["baseline"] in options, "baseline missing")
    leaders = sorted(
        k for k, v in scored.items() if math.isclose(v, max(scored.values()), abs_tol=1e-10)
    )
    choice = leaders[0] if len(leaders) == 1 else None
    route = options[choice]["kind"] if choice else ("tie" if leaders else "open")
    if route == "build":
        choice = None
        route = (
            "open"
            if any(v["status"] == "untested" for v in options.values())
            else "review_development"
        )
    return {
        "options": options,
        "choice": choice,
        "route": route,
        "leaders": leaders,
        "scope": "Comparison of supplied evidence only. Verify the underlying artifacts separately.",
    }


_DOCTOR_LEVELS = ("PASS", "WARN", "FAIL")
_DOCTOR_CHECKS = {
    "Action Quality",
    "Feature Consistency",
    "Temporal Consistency",
    "Metadata & Format Compliance",
    "Kinematic Feasibility",
    "kinematics",
    "Video Integrity",
    "Episode Identity",
    "Episode Health",
    "Data Distribution",
    "Training Readiness",
    "Portability",
    "Per-Episode Summary",
    "Anomaly Detection",
}


def _action_coverage(version, notes, level, missing):
    if version == "0.2.0" or missing == "unsupported":
        return "unsupported"
    if missing:
        return missing
    pattern = r"checking (\d+)/(\d+) action dims against kinematic limits\b"
    dims = [m.groups() for s in notes if (m := re.match(pattern, s))]
    if version != "0.3.0" or len(dims) != 1 or not (int(dims[0][0]) == int(dims[0][1]) > 0):
        return "unverified"
    return "review" if level else "reported"


def _doctor_checks(doctor, gaps):
    # A PASS headline can include skipped checks. Do not forward private diagnostics.
    checks = doctor["checks"]
    require(isinstance(checks, list) and checks, "missing Doctor results")
    worst = _DOCTOR_LEVELS.index(doctor["overall_severity"])
    issues = []
    limits = "not_requested"
    for index, check in enumerate(checks):
        name, messages = check["name"], check["messages"]
        require(
            isinstance(messages, list) and isinstance(name, str) and name.strip(),
            "invalid Doctor check",
        )
        notes = [m["message"].strip().lower() for m in messages]
        level = max(_DOCTOR_LEVELS.index(item["severity"]) for item in (check, *messages))
        worst = max(worst, level)
        missing = None
        if any("unknown check" in note for note in notes):
            missing = "unsupported"
        elif not notes or any(
            not note
            or re.search(
                r"\bskip(?:ped|ping)?\b|units? mismatch|not checked|cannot check|partial subset",
                note,
            )
            for note in notes
        ):
            missing = "skipped"
        if missing:
            gaps.append(f"doctor_check_{index}_{missing}")
        if level:
            label = name if name in _DOCTOR_CHECKS else "other"
            issues.append({"index": index, "check": label, "severity": _DOCTOR_LEVELS[level]})
        if name.strip().lower() in ("kinematic feasibility", "kinematics"):
            require(limits == "not_requested", "duplicate kinematics result")
            limits = _action_coverage(doctor["version"], notes, level, missing)
            if limits in ("unsupported", "skipped", "unverified"):
                gaps.append("action_limits")
    return worst, issues, limits


def _rdq_findings(rdq, gaps):
    source = rdq["dataset"]
    findings = []
    require(
        isinstance(rdq["findings"], list)
        and isinstance(rdq["not_checked"], list)
        and isinstance(source["features_not_checked"], dict),
        "invalid rdq coverage",
    )
    for item in rdq["findings"]:
        ids = item["episodes"]
        require(
            isinstance(ids, list) and all(type(i) is int and i >= 0 for i in ids),
            "invalid episode list",
        )
        require(
            item["severity"] in ("info", "warning", "critical")
            and re.fullmatch(r"[A-Za-z0-9_.-]+", item["check"]),
            "invalid rdq finding",
        )
        findings.append({k: item[k] for k in ("check", "severity", "episodes")})
    exclusions = {"video.not_checked", "info.partial_read", "schema.features_not_checked"}
    if (
        rdq["not_checked"]
        or source["features_not_checked"]
        or any(f["check"] in exclusions for f in findings)
    ):
        gaps.append("rdq_skipped")
    if rdq.get("expected", {}).get("findings_marked"):
        gaps.append("rdq_expected_findings")
    return findings


def dataset_reports(rdq, doctor):
    """Reconcile rdq and LeRobot Doctor reports from one local dataset snapshot."""
    source, tool = rdq["dataset"], rdq["tool"]
    require(
        type(rdq["report_version"]) is int and rdq["report_version"] == 1 and tool["name"] == "rdq",
        "expected an rdq v1 report",
    )
    path = source["path"]
    require(
        isinstance(path, str) and path.strip() and path == doctor["dataset_path"],
        "reports must name the same local dataset",
    )
    gaps = []
    for label, version, known in (
        ("rdq", tool["version"], {"0.3.5"}),
        ("doctor", doctor["version"], {"0.2.0", "0.3.0"}),
    ):
        require(re.fullmatch(r"\d+\.\d+\.\d+", version), "invalid tool version")
        if version not in known:
            gaps.append(label + "_untested_version")

    def dimensions(blob, prefix):
        counts = {k: blob[prefix + k] for k in ("frames", "episodes")}
        require(all(type(n) is int and n > 0 for n in counts.values()), "invalid dataset counts")
        require(finite(blob["fps"], "fps") > 0, "invalid frame rate")
        fmt = blob["codebase_version"].removeprefix("v")
        require(re.fullmatch(r"\d+\.\d+", fmt), "invalid format version")
        return {**counts, "fps": blob["fps"], "format": fmt}

    a, b = dimensions(source, ""), dimensions(doctor, "total_")
    differences = [k for k in a if a[k] != b[k]]
    findings = _rdq_findings(rdq, gaps)
    worst, issues, limits = _doctor_checks(doctor, gaps)

    # Coverage and severity are independent. A missing check cannot erase a failure.
    worst = max([worst] + [("info", "warning", "critical").index(f["severity"]) for f in findings])
    if differences:
        status = "conflict"
        next_step = (
            "Reconcile shards, episode IDs and timestamps with the manifest before splitting."
        )
    elif gaps:
        status = "incomplete"
        next_step = (
            "Verify the matching robot description, joint names, units and action semantics."
            if "action_limits" in gaps
            else "Inspect skipped work and tool versions in the original reports."
        )
    elif findings or worst:
        status = "review"
        next_step = (
            "Review idle intervals and compare both training selections on one frozen holdout."
            if any(f["check"] == "episodes.idle_padding" for f in findings) and worst < 2
            else "Inspect the reported checks and affected episodes in the source recordings."
        )
    else:
        status = "no_findings"
        next_step = "Check remaining assumptions against original measurements before training."
    return {
        "status": status,
        "differences": differences,
        "gaps": gaps,
        "worst_finding": ("info" if findings else "none", "warning", "failure")[worst],
        "next_step": next_step,
        "rdq": {**a, "version": tool["version"], "findings": findings},
        "doctor": {
            **b,
            "version": doctor["version"],
            "headline": doctor["overall_severity"],
            "issues": issues,
            "action_limits": limits,
        },
        "measured_joint_motion": "unverified",
        "scope": "Reported checks only. Verify the revision and units. Preserve flagged episodes.",
    }


COMMANDS = {
    "dataset-reports": (dataset_reports, ("rdq", "doctor")),
    "compare": (compare, ("case",)),
    "fit": (fit, ("drives",)),
    "latch": (
        latch,
        (
            "geometry",
            "traces",
        ),
    ),
    "split": (split, ("case",)),
    "route": (route, ("model", "graph", "recording", "binding")),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="operation", required=True)
    for op, (fn, roles) in COMMANDS.items():
        sub = subs.add_parser(op, help=fn.__doc__)
        for role in roles:
            sub.add_argument(role, type=Path)
    args = parser.parse_args()
    fn, roles = COMMANDS[args.operation]
    try:
        parts = []
        evidence = []
        for role in roles:
            path = getattr(args, role)
            raw = path.read_bytes()
            parts.append(read_json(raw))
            evidence.append({"role": role, "sha256": hashlib.sha256(raw).hexdigest()})
        result = fn(*parts)
        report = {
            "schema": 1,
            "operation": args.operation,
            "evidence": "offline_calculation",
            "tool_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "inputs": evidence,
            "result": result,
        }
        print(json.dumps(report, sort_keys=True, indent=2, allow_nan=False))
    except (
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        IndexError,
        ArithmeticError,
        OSError,
        RecursionError,
    ) as exc:
        parser.error(f"invalid input: {exc}")


if __name__ == "__main__":
    main()
