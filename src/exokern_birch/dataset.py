"""Read the numerical projection of a local LeRobot v3 dataset without executing dataset code."""

import re
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

import numpy as np

from .skill.scripts.engineer import read_json, require
from .skill.scripts.project import encode
from .skill.scripts.workspace import training_exclusion
from .station import file_hash


@dataclass(frozen=True)
class Take:
    number: int
    group: str
    state: np.ndarray
    action: np.ndarray
    outcomes: dict[str, np.ndarray] | None = None


@dataclass(frozen=True)
class Numeric:
    takes: list[Take]
    report: dict


def names(info, key, *, explicit=False):
    """Keep source order. Policy replay needs a declared, unambiguous axis sequence."""
    schema = info["features"][key]
    dims = schema["shape"]
    require(
        len(dims) == 1 and type(dims[0]) is int and 1 <= dims[0] <= 512, "expected a flat vector"
    )
    fields = schema.get("names")
    if isinstance(fields, dict):
        require(
            all(
                isinstance(group, str) and group.strip() and isinstance(axes, list) and axes
                for group, axes in fields.items()
            )
            and (not explicit or len(fields) == 1),
            "ambiguous feature names",
        )
        fields = [n for group in fields.values() for n in group]
    if explicit:
        require(isinstance(fields, list) and fields, "missing explicit feature names")
    if not fields:
        fields = [key + "." + str(i) for i in range(dims[0])]
    require(
        isinstance(fields, list)
        and len(fields) == dims[0]
        and all(isinstance(n, str) and n for n in fields)
        and len(set(fields)) == len(fields),
        "ambiguous feature names",
    )
    return fields


def groups_from(path, view=None):
    data = read_json(path.read_bytes())
    if "views" not in data:
        require(view is None and isinstance(data, dict), "expected a group map")
        return data
    options = [x for x in data["views"] if x["name"] == view]
    require(len(options) == 1, "select one source view with --view")
    return options[0]["sources"]


def columns(table, key, width):
    arr = np.asarray(table[key].to_pylist(), dtype=np.float64)
    require(
        arr.shape == (len(table), width)
        and np.all(np.isfinite(arr))
        and np.all(np.abs(arr) < 3e38),
        "expected finite " + key + " vectors in the declared shape",
    )
    return arr


def timing(path, ex, episodes):
    """Confirm that the latest input precedes the *next* recorded command in every episode."""
    from .streams import Profile

    profile = Profile.model_validate(ex["profile"])
    require(
        profile.clock != "unknown"
        and profile.purpose != "evaluation"
        and profile.action is not None,
        "not a training recording",
    )
    if profile.action_kind == "derived":
        require(ex.get("derived_accepted") is True, "unreviewed action derivation")
    channels = set(profile.channels())
    minimum = None
    statuses = set()
    with path.open("rb") as stream:
        for i in range(len(episodes)):
            previous = None
            length = episodes[i]["length"]
            source = ex["episodes"][str(i)]
            require(source["frames"] == length, "recording lineage length mismatch")
            require(
                source.get("diagnostic", False) is False,
                "diagnostic capture is not a training source",
            )
            check = source.get("timing") or {}
            error = 0
            if source.get("origin") in ("live", "replay"):
                require(
                    check.get("status") == "event_checked"
                    and not check.get("issues")
                    and re.fullmatch("[a-f0-9]{64}", check.get("evidence_sha256", ""))
                    and type(check.get("bound_ms")) in (int, float)
                    and 0 <= check["bound_ms"] <= profile.sync_ms,
                    "unverified clock in a recorded episode",
                )
                error = check["bound_ms"] * 1e6
                statuses.add("event_checked")
            elif source.get("origin") == "simulation":
                statuses.add("simulation_clock")
            else:
                statuses.add("unverified")
            if rule := profile.criterion:
                from .outcomes import criterion_met

                result = ex["episodes"][str(i)].get("outcome") or {}
                require(
                    result.get("status") == "met"
                    and criterion_met(rule, result.get("value"))
                    and all(result.get(k) == v for k, v in rule.model_dump().items())
                    and re.fullmatch("[a-f0-9]{64}", result.get("sha256", "")),
                    "missing or inconsistent outcome",
                )
            for j in range(length):
                raw = stream.readline(8193)
                require(0 < len(raw) <= 8192, "invalid source time row")
                row = read_json(raw)
                require(row["episode"] == i and row["frame"] == j, "wrong alignment index")
                times = row["t_ns"]
                require(
                    set(times) == channels
                    and all(type(t) is int and 0 <= t < 2**63 for t in times.values()),
                    "missing or invalid source times",
                )
                require(
                    max(times.values()) - min(times.values()) + error <= profile.sync_ms * 1e6,
                    "source skew exceeds recording tolerance",
                )
                if previous is not None:
                    require(
                        all(times[k] > previous[k] for k in channels), "non-monotone source times"
                    )
                    lead = times["action"] - max(previous[k] for k in channels if k != "action")
                    require(
                        lead > error,
                        "observations must precede the next action including clock error",
                    )
                    minimum = lead if minimum is None else min(lead, minimum)
                previous = times
        require(not stream.read(1), "extra alignment rows")
    require(len(statuses) == 1, "mixed simulation and observation time bases")
    return (None if minimum is None else minimum / 1e6), statuses.pop()


def read_numeric(
    root: Path,
    *,
    groups=None,
    declared_only=False,
    max_rows=2_000_000,
    outcomes=False,
    for_training=False,
):
    try:
        from pyarrow import ArrowInvalid
        from pyarrow.parquet import ParquetFile
    except ImportError as exc:
        raise ValueError("install the baseline extra for Parquet support") from exc
    manifest = {}

    def trusted_file(path):
        require(
            path.is_relative_to(root)
            and not path.is_symlink()
            and path.resolve().is_relative_to(root.resolve()),
            "dataset file outside input directory",
        )
        key = path.relative_to(root).as_posix()
        manifest[key] = file_hash(path)
        return path

    def open_shard(path):
        trusted_file(path)
        try:
            return ParquetFile(path)
        except (ArrowInvalid, OSError) as exc:
            raise ValueError(
                f"Cannot open {path.relative_to(root)} as Parquet. "
                "Check the format and verify a complete local copy against the original."
            ) from exc

    info = read_json(trusted_file(root / "meta" / "info.json").read_bytes())
    require(info["codebase_version"] in {"v3.0", "v3.1"}, "expected local LeRobot v3 metadata")
    exclusion = training_exclusion(root, info)
    if exclusion and for_training:
        raise ValueError(
            f"Training input rejected ({exclusion.replace('-', ' ')}). "
            "Use a separate training collection. Keep these episodes for evaluation."
        )
    fps = info["fps"]
    require(type(fps) is int and 1 <= fps <= 2000, "expected integer fps")
    states = names(info, "observation.state")
    actions = names(info, "action")
    n = info["total_episodes"]
    total = info["total_frames"]
    require(
        type(n) is int and type(total) is int and 0 < n <= total <= max_rows,
        "dataset exceeds local row budget or is empty",
    )
    grouping = "provided"
    ex = None
    lineage = root / "meta" / "exokern.json"
    if lineage.exists():
        ex = read_json(trusted_file(lineage).read_bytes())
        require(ex["fps"] == fps and len(ex["episodes"]) == n, "incomplete recording lineage")
        require(
            file_hash(trusted_file(root / "meta" / "alignment.jsonl")) == ex["alignment_sha256"],
            "alignment evidence changed",
        )
        intrinsic = {k: v["source_id"] for k, v in ex["episodes"].items()}
        if groups is None:
            groups = intrinsic
            grouping = "recorder"
        else:
            require(intrinsic.keys() == groups.keys(), "incomplete group mapping")
            merged = {}
            for k, src in intrinsic.items():
                require(
                    merged.setdefault(src, groups[k]) == groups[k],
                    "cannot split one original across groups",
                )
    if groups is None:
        grouping = "episode_id_only"
        groups = {str(i): str(i) for i in range(n)}
    require(
        isinstance(groups, dict)
        and set(groups) == {str(i) for i in range(n)}
        and all(
            isinstance(s, str) and s.strip() == s and 0 < len(s) <= 256 for s in groups.values()
        ),
        "provide one source ID per episode",
    )
    required = [
        "episode_index",
        "data/chunk_index",
        "data/file_index",
        "length",
        "dataset_from_index",
        "dataset_to_index",
    ]
    episodes = {}
    for part in sorted((root / "meta" / "episodes").rglob("*.parquet")):
        pf = open_shard(part)
        require(pf.metadata.num_rows <= n, "too many episode records")
        for row in pf.read(columns=required).to_pylist():
            require(
                all(type(row.get(k)) is int and row[k] >= 0 for k in required),
                "bad episode metadata",
            )
            i = row["episode_index"]
            require(0 <= i < n and i not in episodes, "duplicate or unexpected episode metadata")
            episodes[i] = row
    require(len(episodes) == n, "incomplete episode metadata")
    cursor = 0
    for i in range(n):
        row = episodes[i]
        require(
            row["length"] > 0
            and row["dataset_from_index"] == cursor
            and cursor + row["length"] == row["dataset_to_index"],
            "gaps in declared episodes",
        )
        cursor += row["length"]
    require(cursor == total, "declared total differs")
    lead, alignment = (
        timing(root / "meta" / "alignment.jsonl", ex, episodes)
        if ex is not None
        else (None, "unverified")
    )
    extra = (
        {"next.done": "bool", "next.success": "bool", "next.reward": "float32"} if outcomes else {}
    )
    traces = {}
    ignored = 0
    physical_count = 0
    fingerprints = {}
    for part in sorted((root / "data").rglob("*.parquet")):
        path = part.relative_to(root / "data").as_posix()
        match = re.fullmatch(r"chunk-(\d+)/file-(\d+)\.parquet", path)
        require(match, "unknown data shard naming")
        location = tuple(map(int, match.groups()))
        pf = open_shard(part)
        physical_count += pf.metadata.num_rows
        require(physical_count <= max_rows, "physical rows exceed local row budget")
        table = pf.read(
            columns=[
                "episode_index",
                "index",
                "frame_index",
                "timestamp",
                "observation.state",
                "action",
                *extra,
            ]
        )
        signals = {}
        for key, dtype in extra.items():
            require(key in table.column_names, f"missing {key} in evaluation")
            values = table[key].to_numpy()
            require(values.dtype == np.dtype(dtype) and np.isfinite(values).all(), f"invalid {key}")
            signals[key] = values
        idx = table["episode_index"].to_numpy()
        frames = table["frame_index"].to_numpy()
        row_ids = table["index"].to_numpy()
        timestamps = table["timestamp"].to_numpy()
        require(
            all(v.dtype.kind in "iu" for v in (idx, frames, row_ids)), "expected integer indices"
        )
        state = columns(table, "observation.state", len(states))
        action = columns(table, "action", len(actions))
        for key in np.unique(idx):
            i = int(key)
            require(i in episodes, "unknown episode")
            row = episodes[i]
            where = np.flatnonzero(idx == i)
            if location != (row["data/chunk_index"], row["data/file_index"]):
                require(
                    declared_only,
                    "unexpected rows in a non-owning shard, inspect before using --declared-only",
                )
                require(
                    np.all(row_ids[where] >= row["dataset_from_index"])
                    and np.all(row_ids[where] < row["dataset_to_index"]),
                    "ambiguous extra rows",
                )
                ignored += len(where)
                continue
            length = row["length"]
            require(
                i not in traces
                and len(where) == length
                and np.array_equal(row_ids[where], np.arange(length) + row["dataset_from_index"]),
                "invalid global frame index",
            )
            require(np.array_equal(frames[where], np.arange(length)), "invalid frame order")
            require(
                np.allclose(timestamps[where], np.arange(length) / fps, atol=1e-4, rtol=0),
                "episode timestamp mismatch",
            )
            q, u = state[where], action[where]
            group = groups[str(i)]
            fingerprint = sha256(q.tobytes() + u.tobytes()).hexdigest()
            require(
                fingerprints.setdefault(fingerprint, group) == group,
                "duplicate observations and actions across groups",
            )
            result = {k: v[where] for k, v in signals.items()} if signals else None
            traces[i] = Take(i, group, q, u, result)
    require(
        len(traces) == n and physical_count - ignored == total,
        "missing or inconsistent data shards",
    )
    for key, digest in manifest.items():
        require(file_hash(root / key) == digest, "dataset changed while reading")
    report = {
        "source_sha256": sha256(encode(manifest)).hexdigest(),
        "input_files": len(manifest),
        "grouping": grouping,
        "groups": len(set(groups.values())),
        "robot": info.get("robot_type"),
        "frames": total,
        "episodes": n,
        "ignored_rows": ignored,
        "fps": fps,
        "state_names": states,
        "action_names": actions,
        "min_next_action_lead_ms": lead,
        "clock_alignment": alignment,
        "scope": "State, action and recorded outcomes only."
        if outcomes
        else "State and action vectors only. Session, task, units and environment independence require separate checks.",
    }
    if exclusion:
        report["training_exclusion"] = exclusion
    return Numeric([traces[i] for i in range(n)], report)
