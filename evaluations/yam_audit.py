"""Read the pinned YAM numeric exports locally. Never unpickle executable objects."""

import collections
import hashlib
import itertools
import json
import math
import pickletools
import statistics
import struct
import sys
from pathlib import Path

import pyarrow.parquet as pq

JOINT = "c56057329fca55ccaa77d93ea8ff15827a7a2084"
POSE = "d792b947935cfad31a5e0c3d7490594a1a6c4e1d"


def check(ok, what):
    if not ok:
        raise ValueError(what)


def pose_gripper(path):
    # Match this release's protocol 4 layout. Read only primitive literals.
    # Never resolve STACK_GLOBAL or invoke REDUCE, BUILD or any other pickle opcode.
    raw = path.read_bytes()
    check(len(raw) < 512000, "unexpected size")
    times = []
    keys = set()
    blobs = {"observations": [], "actions": []}
    section = None
    for op, v, _ in pickletools.genops(raw):
        if op.name == "SHORT_BINUNICODE":
            keys.add(v)
            if v in blobs:
                section = v
        elif op.name == "BINFLOAT":
            times.append(v)
        elif op.name == "SHORT_BINBYTES" and len(v) > 1:
            blobs[section].append(v)
    check(
        {"arm_pos", "arm_quat", "gripper_pos", "timestamps", "f8", "<"} <= keys,
        "unsupported pose encoding",
    )
    check(
        len(times) > 1
        and all(math.isfinite(t) for t in times)
        and all(a < b for a, b in itertools.pairwise(times)),
        "invalid timestamps",
    )
    for values in blobs.values():
        check(
            list(map(len, values)) == [24, 32, 8] * len(times), "unexpected float64 vector layout"
        )
    commands = [struct.unpack("<d", v)[0] for v in blobs["actions"][2::3]]
    check(all(0 <= x <= 1 for x in commands), "unexpected gripper scale")
    return times, commands


def load_joint(path):
    info = json.loads((path / "meta/info.json").read_text())
    check(info["fps"] == 25 and info["total_episodes"] == 200, "unexpected revision")
    rows = {}
    metadata = {}
    for name in sorted((path / "meta/episodes").glob("*/*.parquet")):
        for episode in pq.read_table(name).to_pylist():
            idx = episode["episode_index"]
            check(idx not in metadata, "ambiguous episode index")
            metadata[idx] = episode
    check(set(metadata) == set(range(info["total_episodes"])), "episode coverage")
    rejected = []
    for name in sorted((path / "data").glob("*/*.parquet")):
        for row in pq.read_table(name).to_pylist():
            idx = row["episode_index"]
            episode = metadata[idx]
            owner = info["data_path"].format(
                chunk_index=episode["data/chunk_index"], file_index=episode["data/file_index"]
            )
            if name.relative_to(path).as_posix() != owner:
                rejected.append(row)
                continue
            key = row["index"]
            frame = row["frame_index"]
            check(
                episode["dataset_from_index"] + frame == key and 0 <= frame < episode["length"],
                "index outside episode",
            )
            check(
                key not in rows and abs(row["timestamp"] - frame / info["fps"]) < 0.00001,
                "bad index or timebase",
            )
            rows[key] = row
    check(set(rows) == set(range(info["total_frames"])), "coverage gap in active rows")
    for old in rejected:
        new = rows[old["index"]]
        check(
            (old["frame_index"], old["episode_index"])
            == (new["frame_index"], new["episode_index"]),
            "orphan outside active epoch",
        )
    episodes = []
    for i in range(len(metadata)):
        m = metadata[i]
        seq = [rows[k] for k in range(m["dataset_from_index"], m["dataset_to_index"])]
        check(
            len(seq) == m["length"] and all(r["episode_index"] == i for r in seq),
            "episode boundary mismatch",
        )
        episodes.append([r["action"][6] for r in seq])
    return episodes, {
        "joint_rows": len(rows),
        "joint_physical_rows": len(rows) + len(rejected),
        "excluded_conflicts": dict(collections.Counter(str(r["episode_index"]) for r in rejected)),
        "different_states": sum(
            rows[r["index"]]["observation.state"] != r["observation.state"] for r in rejected
        ),
        "different_actions": sum(rows[r["index"]]["action"] != r["action"] for r in rejected),
    }


def mae(joint, pose, invert=False):
    # Compare commands on a shared nominal time grid. Linear interpolation and no fitted lag.
    errors = []
    for n, v in enumerate(pose):
        k = n * 25 / 10
        if math.ceil(k) >= len(joint):
            break
        a = joint[int(k)]
        b = joint[math.ceil(k)]
        errors.append(abs(a + (b - a) * (k - int(k)) - (1 - v if invert else v)))
    return statistics.mean(errors)


def audit(root):
    joint, stats = load_joint(root / "joint")
    files = sorted((root / "ee").glob("*/data.pkl"))
    check(len(files) == len(joint), "different take counts")
    takes = [p.parent.name for p in files]
    pairs = [pose_gripper(p) for p in files]
    pose = [c for _, c in pairs]
    errors = [mae(j, p) for j, p in zip(joint, pose)]
    shifted = [mae(j, p) for j, p in zip(joint, pose[1:] + pose[:1])]
    inverted = [mae(j, p, True) for j, p in zip(joint, pose)]
    gaps = [abs(len(j) / 25 - len(p) / 10) for j, p in zip(joint, pose)]
    intervals = [b - a for t, _ in pairs for a, b in itertools.pairwise(t)]
    inputs = files + list((root / "joint").rglob("*.parquet")) + [root / "joint/meta/info.json"]
    manifest = "".join(
        f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(root).as_posix()}\n"
        for p in sorted(inputs)
    )
    stats.update(
        {
            "joint_revision": JOINT,
            "pose_revision": POSE,
            "input_files": len(inputs),
            "input_manifest_sha256": hashlib.sha256(manifest.encode()).hexdigest(),
            "pose_rows": sum(map(len, pose)),
            "median_pose_interval_s": round(statistics.median(intervals), 6),
            "max_nominal_duration_gap_s": round(max(gaps), 6),
            "paired_mae": round(statistics.mean(errors), 6),
            "shifted_mae": round(statistics.mean(shifted), 6),
            "inverted_mae": round(statistics.mean(inverted), 6),
            "pairs_beating_shift": sum(a < b for a, b in zip(errors, shifted)),
            "no_close_command_above_half": [takes[i] for i, c in enumerate(pose) if max(c) <= 0.5],
        }
    )
    groups = {
        "seed": "yam-demo-v1",
        "holdout_count": 40,
        "views": [
            {
                "name": "joint",
                "hz": 25,
                "gripper": "open_to_closed",
                "sources": {str(i): v for i, v in enumerate(takes)},
            },
            {
                "name": "pose",
                "hz": 10,
                "gripper": "open_to_closed",
                "sources": {v: v for v in takes},
            },
        ],
    }
    return {"audit": stats, "groups": groups}


if __name__ == "__main__":
    print(json.dumps(audit(Path(sys.argv[1])), indent=2, allow_nan=False))
