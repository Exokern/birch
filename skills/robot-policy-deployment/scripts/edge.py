"""Check local model files and compare complete offline inference traces. No model execution."""

import argparse
import hashlib
import json
import math
import re
from pathlib import Path
from statistics import median

PROCESSORS = {
    "rename_observations_processor",
    "to_batch_processor",
    "device_processor",
    "normalizer_processor",
    "unnormalizer_processor",
}
SCOPE = {"authority": "none", "hardware": "unverified"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "duplicate JSON field")
        result[key] = value
    return result


def read(path):
    require(path.is_file() and not path.is_symlink(), "expected a regular local JSON file")

    def invalid(_):
        raise ValueError("invalid JSON number")

    return json.loads(path.read_bytes(), object_pairs_hook=unique, parse_constant=invalid)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def sha(value):
    require(isinstance(value, str) and re.fullmatch("[a-f0-9]{64}", value), "expected sha256")


def text(v):
    return isinstance(v, str) and bool(v.strip())


def number(v):
    return type(v) in (int, float) and math.isfinite(v)


def inspect(root, *, family="act"):
    """Resolve the supported LeRobot file layout without reading pickle or importing model code."""
    require(root.is_dir() and not root.is_symlink(), "supply a local checkpoint directory")
    report = {
        **SCOPE,
        "runtime": "unverified",
        "birch_record": (root / "run.json").is_file(),
        "source_sha256": None,
        "files": {},
        "issues": [],
    }

    def check(name, config=False):
        path = root / name
        if path.is_symlink() or not path.is_file() or path.stat().st_size <= 0:
            report["issues"].append("missing_or_unsafe:" + name)
            return None
        if config:
            require(path.stat().st_size <= 4_000_000, "unexpected config size")
        report["files"][name] = digest(path)
        return read(path) if config else None

    cfg = check("config.json", True)
    if cfg is not None:
        require(isinstance(cfg, dict), "expected config object")
        report["policy"] = cfg.get("type")
        for key in ("input_features", "output_features"):
            report[key] = cfg.get(key)
            if not isinstance(cfg.get(key), dict) or not cfg[key]:
                report["issues"].append("missing:" + key)
        kind = cfg.get("type")
        supported = kind == "act" and cfg.get("n_obs_steps", 1) == 1
        if kind == "vqbet":
            supported = all(
                type(cfg.get(k)) is int and cfg[k] > 0
                for k in ("n_obs_steps", "action_chunk_size", "n_action_pred_token")
            ) and set(cfg.get("input_features") or {}) == {"observation.state", "observation.image"}
        if not supported or family not in (None, kind):
            report["issues"].append("unsupported_policy")
    elif "config.json" in report["files"]:
        report["issues"].append("missing:policy")
    for role in ("pre", "post"):
        proc = check(f"policy_{role}processor.json", True)
        if (
            not isinstance(proc, dict)
            or not isinstance(proc.get("steps"), list)
            or not proc["steps"]
        ):
            report["issues"].append("missing:" + role + "processor")
            continue
        for step in proc["steps"]:
            if (
                not isinstance(step, dict)
                or set(step) - {"registry_name", "config", "state_file"}
                or step.get("registry_name") not in PROCESSORS
                or not isinstance(step.get("config", {}), dict)
            ):
                report["issues"].append("unsupported_processor")
                continue
            f = step.get("state_file")
            if f is None:
                if step["registry_name"] in ("normalizer_processor", "unnormalizer_processor"):
                    report["issues"].append("missing:normalization_state")
                continue
            if (
                not isinstance(f, str)
                or not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*\.safetensors", f)
                or f == "model.safetensors"
            ):
                report["issues"].append("unsafe_state_reference")
            else:
                check(f)
    check("model.safetensors")
    if report["issues"]:
        report["status"] = (
            "unsupported"
            if all(e.startswith("unsupported") for e in report["issues"])
            else "incomplete"
        )
    else:
        report["status"] = "layout_present"
        report["source_sha256"] = hashlib.sha256(
            json.dumps(report["files"], sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
    return report


def contract(c):
    require(
        text(c["robot"]) and number(c["fps"]) and c["fps"] > 0, "robot and positive fps required"
    )
    require(type(c["steps"]) is int and c["steps"] > 0, "invalid execution horizon")
    images = c["images"]
    require(
        isinstance(images, dict)
        and all(text(k) and text(v) for k, v in images.items())
        and len(set(images.values())) == len(images),
        "invalid or reused camera",
    )
    for key in ("state", "action"):
        v = c[key]
        names = v["names"]
        require(
            isinstance(names, list)
            and names
            and all(map(text, names))
            and len(set(names)) == len(names),
            "invalid axis names",
        )
        require(
            isinstance(v["units"], list)
            and len(v["units"]) == len(names)
            and all(map(text, v["units"]))
            and text(v["semantics"]),
            "axis units and semantics required",
        )


def validate(t):
    require(t["schema"] == "birch.replay/1", "unsupported replay schema")
    require(all(text(t[k]) for k in ("run_id", "runtime", "device")), "missing run metadata")
    for k in ("source_sha256", "artifact_sha256"):
        sha(t[k])
    c = t["contract"]
    contract(c)
    axes = len(c["action"]["names"])
    rows = t["samples"]
    require(isinstance(rows, list) and rows, "empty trace")
    ids = set()
    for r in rows:
        require(text(r["id"]) and r["id"] not in ids, "missing or duplicate sample ID")
        ids.add(r["id"])
        sha(r["input_sha256"])
        sha(r["prepared_sha256"])
        chunk = r["actions"]
        require(
            isinstance(chunk, list)
            and len(chunk) == c["steps"]
            and all(
                isinstance(row, list) and len(row) == axes and all(map(number, row))
                for row in chunk
            ),
            "invalid or incomplete action sequence",
        )
        ms = r["ms"]
        require(
            all(number(ms[k]) and ms[k] >= 0 for k in ("pre", "policy", "post", "total"))
            and ms["total"] > 0
            and sum(ms[k] for k in ("pre", "policy", "post")) <= ms["total"] + 1e-6,
            "invalid timing breakdown",
        )


def timing(t, limit):
    def summary(key):
        v = sorted(row["ms"][key] for row in t["samples"])
        return {
            "p50": median(v),
            "p95": v[math.ceil(0.95 * len(v)) - 1],
            "p99": v[math.ceil(0.99 * len(v)) - 1],
            "max": v[-1],
        }

    return {
        "count": len(t["samples"]),
        "threads": t.get("threads"),
        "optimization": t.get("optimization"),
        "platform": t.get("platform"),
        "run_id": t["run_id"],
        "runtime": t["runtime"],
        "device": t["device"],
        "ms": {k: summary(k) for k in ("pre", "policy", "post", "total")},
        "misses": sum(row["ms"]["total"] > limit for row in t["samples"]),
    }


def compare(a, b, r):
    validate(a)
    validate(b)
    axes = a["contract"]["action"]["names"]
    err = r["max_error"]
    require(
        isinstance(err, list) and len(err) == len(axes) and all(number(v) and v >= 0 for v in err),
        "set one nonnegative absolute error per action axis",
    )
    for k in ("min_samples", "max_misses"):
        require(type(r[k]) is int and r[k] >= 0, "invalid sample limits")
    require(
        r["min_samples"] > 0 and number(r["deadline_ms"]) and r["deadline_ms"] > 0,
        "invalid deadline or sample count",
    )
    expected = r.get("candidate_sha256", a["artifact_sha256"])
    sha(expected)
    out = {
        **SCOPE,
        "status": "unknown",
        "issues": [],
        "first_error": None,
        "worst_error": None,
        "comparisons": 0,
        "reference": timing(a, r["deadline_ms"]),
        "candidate": timing(b, r["deadline_ms"]),
        "scope": "Recorded inputs and inference only. Excludes sensor transport, controller timing and task success.",
    }
    issues = out["issues"]
    if a["run_id"] == b["run_id"]:
        issues.append("same_run")
    for key in ("contract", "source_sha256"):
        if a[key] != b[key]:
            issues.append(key)
    if expected != b["artifact_sha256"]:
        issues.append("artifact_sha256")
    x, y = a["samples"], b["samples"]
    if len(x) != len(y):
        issues.append("sample_count")
    if len(y) < r["min_samples"]:
        issues.append("too_few_samples")
    for k in ("id", "input_sha256", "prepared_sha256"):
        if any(l[k] != m[k] for l, m in zip(x, y, strict=False)):
            issues.append(k)
    if "contract" in issues or "prepared_sha256" in issues:
        out["status"] = "mismatch"
    if issues:
        return out
    worst = out["worst_error"] = [0.0] * len(axes)
    out["axis_violations"] = [0] * len(axes)
    out["peak_at"] = [None] * len(axes)
    for one, two in zip(x, y, strict=True):
        for step, (u, v) in enumerate(zip(one["actions"], two["actions"], strict=True)):
            out["comparisons"] += 1
            for i, name in enumerate(axes):
                diff = abs(u[i] - v[i])
                if diff > worst[i]:
                    worst[i] = diff
                    out["peak_at"][i] = {"id": one["id"], "step": step}
                if diff > err[i]:
                    out["axis_violations"][i] += 1
                if diff > err[i] and not out["first_error"]:
                    out["first_error"] = {"id": one["id"], "step": step, "axis": name}
                    issues.append("action_error")
    if out["candidate"]["misses"] > r["max_misses"]:
        issues.append("deadline_misses")
    out["status"] = "mismatch" if issues else "matches_replay"
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    sub.add_parser(
        "inspect", help="check a local LeRobot ACT or single-camera VQ-BeT layout"
    ).add_argument("checkpoint", type=Path)
    other = sub.add_parser("compare", help="compare replay traces from two runs")
    other.add_argument("--strict", action="store_true", help="exit 3 unless the replay matches")
    for k in ("reference", "candidate", "limits"):
        other.add_argument(k, type=Path)
    args = p.parse_args()
    try:
        if args.action == "inspect":
            output = inspect(args.checkpoint, family=None)
        else:
            paths = {k: getattr(args, k) for k in ("reference", "candidate", "limits")}
            output = compare(*(read(f) for f in paths.values()))
            output["sha256"] = {k: digest(f) for k, f in paths.items()}
        print(json.dumps(output, indent=2, allow_nan=False))
        if args.action == "compare" and args.strict and output["status"] != "matches_replay":
            p.exit(3)
    except (
        ValueError,
        OSError,
        KeyError,
        TypeError,
        AttributeError,
        RecursionError,
        OverflowError,
    ) as exc:
        p.error(f"invalid input ({exc})")


if __name__ == "__main__":
    main()
