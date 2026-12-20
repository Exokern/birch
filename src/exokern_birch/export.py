"""Local, traceable LeRobot datasets from reviewed multi-rate observations."""

import math
import os
import tempfile
from contextlib import contextmanager
from importlib.metadata import version
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image

from .curation import audit
from .skill.scripts.project import encode
from .station import context, file_hash, verified_take
from .streams import Profile, compact, nearest_index, require, samples


@contextmanager
def output_folder(target: Path):
    require(not target.exists() and not target.is_symlink(), "output already exists")
    require(target.parent.is_dir(), "output parent must exist")
    with tempfile.TemporaryDirectory(dir=target.parent, prefix=".robotics-") as tmp:
        root = Path(tmp) / "output"
        yield root
        require(not target.exists() and not target.is_symlink(), "output already exists")
        root.chmod(0o700)
        (root / ".gitignore").write_text("*\n", encoding="utf-8")
        root.rename(target)


def alignment(path, profile, fps):
    fields = profile.channels()
    anchor = min(fields, key=lambda k: fields[k].hz)
    require(
        profile.action is not None and profile.clock != "unknown",
        "activity and clock contract required",
    )
    require(
        type(fps) is int and 1 <= fps <= fields[anchor].hz,
        "output rate must not exceed the slowest input",
    )
    stamps = {key: [] for key in fields}
    for sample in samples(path, profile, decode=False):
        times = stamps[sample.stream]
        require(not times or times[-1] < sample.t_ns, "timestamps must be strictly increasing")
        times.append(sample.t_ns)
    require(all(stamps.values()), "one or more streams are empty")
    # The requested grid is uniform. It does not overwrite original source timestamps.
    tolerance = round(profile.sync_ms * 1e6)
    start = stamps[anchor][0]
    end = min(times[-1] for times in stamps.values())
    require(
        max(times[0] for times in stamps.values()) - start <= tolerance,
        "inconsistent start, trim to a shared interval",
    )
    mapping = {key: {} for key in fields}
    frame = 0
    while frame < min(len(times) for times in stamps.values()):
        tick = start + round(frame * 1e9 / fps)
        if tick > end + tolerance:
            break
        picks = {}
        for key, times in stamps.items():
            index = nearest_index(times, tick)
            require(
                index not in mapping[key], "resampling would duplicate data, reduce output rate"
            )
            require(
                abs(times[index] - tick) <= tolerance,
                "a frame is outside the declared time tolerance",
            )
            mapping[key][index] = frame
            picks[key] = times[index]
        require(
            max(picks.values()) - min(picks.values()) <= tolerance,
            "selected frame exceeds synchronization tolerance",
        )
        frame += 1
    require(frame >= 2, "not enough aligned frames")
    return mapping, frame


def aligned_frames(path, profile, fps):
    mapping, n = alignment(path, profile, fps)
    counters = dict.fromkeys(mapping, 0)
    buffers = {}
    byte_count = 0
    next_frame = 0
    for s in samples(path, profile, decode=False):
        key = s.stream
        frame = mapping[key].get(counters[key])
        counters[key] += 1
        if frame is None:
            continue
        bucket = buffers.setdefault(frame, {})
        bucket[key] = s
        if isinstance(s.data, bytes):
            byte_count += len(s.data)
        require(
            byte_count <= 128 * 1024 * 1024 and len(buffers) <= 512,
            "excessive inter-stream arrival lag",
        )
        while next_frame in buffers and len(buffers[next_frame]) == len(mapping):
            group = buffers.pop(next_frame)
            record = {"task": profile.task}
            for key, sample in group.items():
                if isinstance(sample.data, bytes):
                    with Image.open(BytesIO(sample.data), formats=("JPEG", "PNG", "WEBP")) as im:
                        record["observation.images." + key[7:]] = np.array(im.convert("RGB"))
                    byte_count -= len(sample.data)
                else:
                    record["observation.state" if key == "state" else "action"] = np.array(
                        sample.data, dtype=np.float32
                    )
            yield record, {k: x.t_ns for k, x in group.items()}
            next_frame += 1
    require(next_frame == n and not buffers, "incomplete alignment")


def features(profile):
    out = {}
    for key, spec in (("observation.state", profile.state), ("action", profile.action)):
        out[key] = {"dtype": "float32", "shape": (len(spec.names),), "names": spec.names}
    for name, cam in profile.cameras.items():
        out["observation.images." + name] = {
            "dtype": "image",
            "shape": (cam.height, cam.width, 3),
            "names": ["height", "width", "channels"],
        }
    return out


def export(project, target, *, profile=None, fps=None, allow_derived=False):
    require(not target.exists() and not target.is_symlink(), "output already exists")
    report = audit(project, profile, allow_derived=allow_derived)
    require(report["selected"], "no eligible reviewed demonstrations")
    profile = Profile.model_validate(report["profile"])
    outcomes = {row["id"]: row.get("outcome") for row in report["episodes"]}
    if fps is None:
        fps = math.floor(min(v.hz for v in profile.channels().values()))
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    try:
        from lerobot.datasets.lerobot_dataset import LeRobotDataset
    except ImportError as exc:
        raise ValueError(
            "install the learning extra with Python 3.12+ and LeRobot dataset support"
        ) from exc
    with output_folder(target) as out:
        ds = LeRobotDataset.create(
            "local/recordings",
            root=out,
            fps=fps,
            features=features(profile),
            robot_type=profile.robot,
            use_videos=False,
            video_backend="pyav",
        )
        info = {
            "format": 1,
            "lerobot": version("lerobot"),
            "fps": fps,
            "profile": report["profile"],
            "project": report["project"],
            "revision": report["revision"],
            "context": report["context"],
            "derived_accepted": allow_derived,
            "episodes": {},
            "alignment": "Nearest sample per stream on a uniform grid. See alignment.jsonl for signed source times.",
        }
        total = 0
        try:
            with (out / "meta" / "alignment.jsonl").open("xb") as alignment_file:
                for i, key in enumerate(report["selected"]):
                    rec, path = verified_take(project, key)
                    count = 0
                    skew = 0
                    timing = rec["audit"]["timing"]
                    error = timing["bound_ms"] * 1e6
                    previous = None
                    recorded = Profile.model_validate(rec["profile"])
                    for frame, times in aligned_frames(path, recorded, fps):
                        skew = max(skew, max(times.values()) - min(times.values()))
                        require(
                            skew + error <= recorded.sync_ms * 1e6,
                            "frame skew plus clock error exceeds the timing budget",
                        )
                        if previous is not None:
                            require(
                                times["action"] - previous > error,
                                "observations must precede the next action including clock error",
                            )
                        previous = max(t for k, t in times.items() if k != "action")
                        alignment_file.write(
                            compact({"episode": i, "frame": count, "t_ns": times}) + b"\n"
                        )
                        ds.add_frame(frame)
                        count += 1
                    require(file_hash(path) == rec["sha256"], "measurements changed mid-export")
                    ds.save_episode()
                    total += count
                    info["episodes"][str(i)] = {
                        "take": key,
                        "frames": count,
                        "max_skew_ns": skew,
                        "timing": timing,
                        "diagnostic": rec.get("diagnostic", False),
                        "outcome": outcomes[key],
                        "source_window_ns": rec.get("source_window_ns"),
                        **{k: rec[k] for k in ("source_id", "sha256", "origin", "tags")},
                    }
        finally:
            ds.finalize()
        require(
            context(project)[2:] == (report["revision"], report["context"]),
            "project changed during export",
        )
        for key in report["selected"]:
            if result := outcomes[key]:
                from .skill.scripts.project import digest

                require(
                    digest(project, result["file"]) == result["sha256"],
                    "outcome changed during export",
                )
        info["alignment_sha256"] = file_hash(out / "meta" / "alignment.jsonl")
        (out / "meta" / "exokern.json").write_bytes(encode(info))
    return {
        "directory": str(target),
        "fps": fps,
        "frames": total,
        "episodes": len(info["episodes"]),
        "source_ids": {k: v["source_id"] for k, v in info["episodes"].items()},
        "uploaded": False,
    }
