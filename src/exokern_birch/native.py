"""Guard local dataset inputs and use LeRobot's native splitter with source-level ownership."""

import os
import re
import sys
from contextlib import redirect_stdout
from hashlib import sha256
from importlib.metadata import version

import numpy as np

from .dataset import read_numeric
from .export import output_folder
from .policy import partition
from .skill.scripts.engineer import read_json, require
from .skill.scripts.project import encode
from .station import file_hash
from .vision import DATA_LAYOUT, VIDEO_LAYOUT, inspect


def local_info(root):
    """Restrict upstream dataset loaders to a reviewed directory and the standard file layout."""
    require(root.is_dir() and not root.is_symlink(), "use a local dataset directory")
    for folder in ("meta", "data", "videos"):
        base = root / folder
        require(not base.is_symlink(), "dataset link not supported")
        for entry in base.rglob("*"):
            require(not entry.is_symlink(), "dataset link not supported")
    info = read_json((root / "meta/info.json").read_bytes())
    require(
        info.get("data_path") == DATA_LAYOUT and info.get("video_path") in (None, VIDEO_LAYOUT),
        "unsupported local file layout",
    )
    for name, feature in info["features"].items():
        require(
            re.fullmatch(r"[a-zA-Z0-9_.-]+", name) and name not in {".", ".."},
            "invalid feature name",
        )
        if feature["dtype"] == "video":
            require(info.get("video_path") == VIDEO_LAYOUT, "unsupported local video layout")
    return info


def check_stats(data, stats):
    for key, attr in (("observation.state", "state"), ("action", "action")):
        values = np.concatenate([getattr(t, attr) for t in data.takes]).astype(np.float64)
        expected = {
            "mean": values.mean(0),
            "std": values.std(0),
            "min": values.min(0),
            "max": values.max(0),
        }
        require(stats[key]["count"] == [len(values)], "invalid split statistics count")
        for k, array in expected.items():
            saved = np.asarray(stats[key][k], dtype=np.float64)
            require(
                saved.shape == array.shape and np.allclose(saved, array, rtol=1e-5, atol=1e-7),
                f"{key} {k} statistics differ from this partition",
            )


def inspect_source(root, groups, *, for_training=False):
    info = local_info(root)
    data = read_numeric(root, groups=groups, for_training=for_training)
    require(
        data.report["grouping"] != "episode_id_only",
        "supply original demonstration source IDs via --groups before splitting",
    )
    media = (
        inspect(root, data)
        if any(f["dtype"] in ("image", "video") for f in info["features"].values())
        else None
    )
    stats = root / "meta/stats.json"
    check_stats(data, read_json(stats.read_bytes()))
    return data, {
        **data.report,
        "media": media,
        "stats_sha256": file_hash(stats),
        "tasks_sha256": file_hash(root / "meta/tasks.parquet"),
    }


def verify_part(dir_, original, ids):
    owners = {str(i): original.takes[src].group for i, src in enumerate(ids)}
    data, part = inspect_source(dir_, owners)
    for field in ("robot", "fps", "state_names", "action_names"):
        require(original.report[field] == part[field], "partition schema differs")
    for src, item in zip(ids, data.takes, strict=True):
        prior = original.takes[src]
        require(
            np.array_equal(prior.state, item.state) and np.array_equal(prior.action, item.action),
            "partition changed observation or action rows",
        )
    return {
        **part,
        "original_episodes": ids,
        "groups_sha256": sha256(encode(owners)).hexdigest(),
    }, owners


def split(source, target, *, groups=None, seed="exokern-v1", holdout=None):
    """Make two self-contained datasets. Only the train subdirectory belongs in training."""
    require(
        not target.resolve().is_relative_to(source.resolve()),
        "choose an output outside the source dataset",
    )
    with output_folder(target) as stage:
        data, record = inspect_source(source, groups, for_training=True)
        assignments = partition(data, holdout, seed)
        labels = ("train", "holdout")
        indices = {}
        for label in labels:
            allowed = set(assignments[label])
            indices[label] = [t.number for t in data.takes if t.group in allowed]
        for var in ("HF_HUB_OFFLINE", "HF_DATASETS_OFFLINE", "HF_HUB_DISABLE_TELEMETRY"):
            os.environ[var] = "1"
        try:
            from lerobot.datasets.dataset_tools import split_dataset
            from lerobot.datasets.io_utils import write_info
            from lerobot.datasets.lerobot_dataset import LeRobotDataset
        except ImportError as exc:
            raise ValueError("install the learning extra with Python 3.12+") from exc
        with redirect_stdout(sys.stderr):
            parent = LeRobotDataset(
                "local/recordings",
                root=source.absolute(),
                download_videos=False,
                video_backend="pyav",
            )
            datasets = split_dataset(parent, indices, output_dir=stage)
            # LeRobot 0.7.1 labels both outputs "train". Preserve the role inside
            # the standalone dataset, even if it leaves the split directory.
            held = datasets["holdout"].meta
            held.info.splits = {"holdout": f"0:{len(indices['holdout'])}"}
            write_info(held.info, held.root)
        parts = {}
        for label in labels:
            details, owners = verify_part(stage / label, data, indices[label])
            require(
                details.get("training_exclusion")
                == ("reserved-split" if label == "holdout" else None),
                "partition purpose changed",
            )
            parts[label] = details
            (stage / (label + ".groups.json")).write_bytes(encode(owners))
        require(
            record == inspect_source(source, groups, for_training=True)[1],
            "source changed while splitting",
        )
        result = {
            "schema": "birch.split/1",
            "lerobot": version("lerobot"),
            "source": record,
            "seed": seed,
            "partitions": parts,
            "scope": "Source IDs disjoint as supplied. State and action rows and vector statistics checked. "
            "Preserve original timing evidence. Verify scene independence, camera alignment and task labels separately. "
            "Use train only for fitting and normalization.",
        }
        (stage / "manifest.json").write_bytes(encode(result))
        return result
