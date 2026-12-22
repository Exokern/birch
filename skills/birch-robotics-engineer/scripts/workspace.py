"""Inspect a bounded set of project files without importing or launching the project."""

import json
import os
import re
import stat
import tomllib
from pathlib import Path
from xml.etree import ElementTree

IGNORE = frozenset(
    {
        "__pycache__",
        "build",
        "dist",
        "install",
        "log",
        "logs",
        "node_modules",
        "vendor",
        "third_party",
        "venv",
        "site-packages",
        "cache",
        "target",
    }
)
ENTRY_LIMIT = 5000
DEPTH_LIMIT = 10
BYTE_LIMIT = 8_000_000
MAX_FILE = 1_000_000
EVIDENCE_LIMIT = 80
WEIGHTS = ("model.safetensors", "model.safetensors.index.json")
POLICY_FILES = frozenset((*WEIGHTS, "policy_preprocessor.json", "policy_postprocessor.json"))


def recording_task(root):
    """LeRobot uses an extra env_N level for parallel workers."""
    if root.parent.name != "recordings" and re.fullmatch(r"env_[0-9]+", root.name):
        return root.parent
    return root


def training_exclusion(root, info):
    """Identify reserved inputs from local metadata and the layout of existing tools."""
    splits = info.get("splits", {})
    if not isinstance(splits, dict):
        raise TypeError("invalid dataset splits")
    for name, span in splits.items():
        label = name.strip().casefold()
        if label in {"holdout", "val", "valid", "validation", "test", "eval", "evaluation"}:
            bounds = re.fullmatch(r"([0-9]+):([0-9]+)", str(span))
            if not bounds or bounds[1] != bounds[2]:
                return "reserved-split"
        # The local fitters read every episode. A partial train range cannot authorize that.
        if label == "train" and "total_episodes" in info and span != f"0:{info['total_episodes']}":
            return "reserved-split"

    # Older split-lerobot runs and lerobot-eval both write a generic train split.
    # Only check for fixed adjacent filenames. Never open or follow these files.
    def marker(path):
        return not path.is_symlink() and path.is_file()

    root = root.resolve()
    if root.name == "holdout" and all(
        marker(root.parent / filename) for filename in ("manifest.json", "holdout.groups.json")
    ):
        return "reserved-holdout"
    task = recording_task(root)
    features = info["features"]
    # LeRobot 0.7.1 records unnamed actions and transition outcomes in this
    # layout. Neither an adjacent summary nor reward columns identify a run alone.
    if (
        task.parent.name == "recordings"
        and re.fullmatch(r".+_[0-9]+", task.name)
        and {"action", "next.done", "next.reward", "next.success"} <= features.keys()
        and isinstance(features["action"], dict)
        and not features["action"].get("names")
        and info.get("robot_type") is None
    ):
        if marker(task.parent.parent / "eval_info.json"):
            return "evaluation-recording"
        # The final report can be absent after an interrupted run.
        return "possible-evaluation-recording"
    return None


def inspect(folder, modules):
    clues = {}
    sources = set()
    report = {
        "complete": True,
        "entries": 0,
        "bytes": 0,
        "pdf_files": 0,
        "evidence": [],
        "findings": [],
        "skipped": [],
        "device_access": "unverified",
        "data_hints": [],
        "views": [],
    }
    if folder is None:
        return {}, report
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError("expected a workspace directory")
    folder = folder.resolve()

    def skip(path, reason):
        report["complete"] = False
        if len(report["skipped"]) < 20:
            report["skipped"].append(
                {"path": path.relative_to(folder).as_posix(), "reason": reason}
            )

    def hint(path, name, kind, **details):
        clues.setdefault(name, set()).add(kind)
        if len(report["evidence"]) < EVIDENCE_LIMIT:
            report["evidence"].append(
                {"tool": name, "path": path.relative_to(folder).as_posix(), "kind": kind, **details}
            )
        else:
            report["evidence_truncated"] = True

    def views(path, kind, names, mounts=(), expand=False):
        if len(report["views"]) >= 40:
            report["views_truncated"] = True
            return
        report["views"].append(
            {
                "path": path.relative_to(folder).as_posix(),
                "kind": kind,
                "names": sorted(n[:128] for n in names if n)[:24],
                "count": len(names),
                "mounts": sorted(n[:128] for n in mounts)[:24],
                "truncated": len(names) > 24
                or len(mounts) > 24
                or any(len(n) > 128 for n in (*names, *mounts)),
                "requires_expansion": expand,
                "delivery": "unverified",
            }
        )

    def dependency(path, dep):
        if not isinstance(dep, str):
            raise TypeError("invalid dependency")
        for label, name in modules.items():
            if re.match(r"^\s*" + re.escape(name) + r"(?=\s|\[|[<>=!~;@]|$)", dep, re.IGNORECASE):
                hint(path, label, "dependency")
                match = re.match(r"^\s*isaaclab\s*==\s*([23])\.", dep, re.IGNORECASE)
                if label == "isaac-lab" and match:
                    hint(path, label, "major-" + match.group(1))

    def scan_file(path, siblings):
        name = path.name
        ext = path.suffix.lower()
        if ext == ".pdf":
            # Even the filename can contain private identifiers. Never parse a document on discovery.
            report["pdf_files"] += 1
            return
        if ext in (".step", ".stp"):
            hint(path, "cad", "step-file")
            return
        if ext == ".mcap":
            hint(path, "mcap", "recording-name")
            return
        if ext == ".rrd":
            hint(path, "rerun", "recording-name")
            return
        if ext == ".onnx":
            hint(path, "onnx", "onnx-file")
            return
        config = name == "config.json" and bool(siblings)
        meta = name == "info.json" and path.parent.name == "meta"
        launch = name.endswith(".launch.py")
        if not (
            meta
            or config
            or launch
            or ext in (".yaml", ".yml")
            or ext in (".xml", ".sdf", ".world", ".mjcf", ".urdf", ".xacro")
            or name in ("requirements.txt", "pyproject.toml")
        ):
            return
        limit = min(MAX_FILE, BYTE_LIMIT - report["bytes"])
        if path.stat().st_size > limit:
            skip(path, "size_limit")
            return
        # Refuse links even when a file changes between discovery and open.
        with os.fdopen(
            os.open(
                path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
            ),
            "rb",
        ) as file:
            st = os.fstat(file.fileno())
            if not stat.S_ISREG(st.st_mode):
                raise ValueError("not a regular file")
            raw = file.read(limit + 1)
        report["bytes"] += len(raw)
        if len(raw) > limit or len(raw) != st.st_size:
            skip(path, "incomplete_read")
            return
        text = raw.decode("utf-8-sig")
        if ext in (".yaml", ".yml"):
            # Only hints. Never follow file names, load YAML tags or treat a pose as reachable.
            keys = set(re.findall(r"(?m)^[ \t]*([a-z_]+)[ \t]*:", text))
            if {"image", "resolution", "origin"} <= keys:
                hint(path, "ros2", "map-declaration")
            if {"docking_server", "ros__parameters", "docks"} <= keys:
                hint(path, "nav2", "dock-declaration")
            return
        if config:
            # The native loader owns validation. Do not open referenced files or weights.
            cfg = json.loads(text)
            if not isinstance(cfg, dict):
                return
            inputs, outputs = cfg.get("input_features"), cfg.get("output_features")
            action = outputs.get("action") if isinstance(outputs, dict) else None
            if not (
                isinstance(inputs, dict)
                and inputs
                and isinstance(action, dict)
                and action.get("type") == "ACTION"
            ):
                return
            architecture = cfg.get("type")
            if not isinstance(architecture, str) or not re.fullmatch(
                r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}", architecture
            ):
                architecture = None
            hint(
                path,
                "policy",
                "action-config",
                architecture=architecture,
                declared_steps={
                    k: cfg[k]
                    for k in (
                        "n_obs_steps",
                        "chunk_size",
                        "action_chunk_size",
                        "horizon",
                        "n_action_steps",
                    )
                    if type(cfg.get(k)) is int and cfg[k] > 0
                },
                weights=next((n for n in WEIGHTS if n in siblings), None),
            )
            visual = [
                k for k, v in inputs.items() if isinstance(v, dict) and v.get("type") == "VISUAL"
            ]
            if visual:
                views(path, "policy", visual)
            return
        if meta:
            obj = json.loads(text)
            features = obj.get("features", {})
            if not isinstance(features, dict):
                raise ValueError("metadata")
            if str(obj.get("codebase_version", "")).startswith("v") and features:
                visual = [
                    k
                    for k, v in features.items()
                    if isinstance(v, dict) and v.get("dtype") in ("image", "video")
                ]
                if visual:
                    views(path, "dataset", visual)
                dataset = path.parent.parent
                exclusion = training_exclusion(dataset, obj)
                if exclusion:
                    report["training_exclusions"] = report.get("training_exclusions", 0) + 1
                    replay = (
                        exclusion == "evaluation-recording"
                        and recording_task(dataset).name == "PushT-v0_0"
                    )
                    hint(path, "evaluation", exclusion, replay_pusht=replay)
                elif "action" in features and (visual or "observation.state" in features):
                    sources.add("demonstrations")
                    hint(path, "lerobot", "declared-actions")
                elif visual:
                    sources.add("images")
                    hint(path, "images", "declared-images")
            return
        if launch:
            if re.search(r"['\"](?:ros_gz(?:_\w+)?|gazebo_ros\w*|gz_sim)['\"]", text):
                hint(path, "gazebo", "launch-reference")
            return
        if name in ("requirements.txt", "pyproject.toml"):
            deps = (
                text.splitlines()
                if name == "requirements.txt"
                else tomllib.loads(text).get("project", {}).get("dependencies", [])
            )
            if not isinstance(deps, list):
                raise ValueError("dependencies")
            for dep in deps:
                dependency(path, dep)
            return
        if ext in (".world", ".sdf"):
            hint(path, "gazebo", "world-file")
        if ext == ".mjcf":
            hint(path, "mujoco", "mjcf-name")
        if "\x00" in text or re.search(r"<!\s*(?:ENTITY|DOCTYPE)", text, re.IGNORECASE):
            raise ValueError("no DTD")
        root = ElementTree.fromstring(text)
        if root.tag == "mujoco":
            hint(path, "mujoco", "mjcf")
            # A camera housing and a default template do not create views.
            cameras = [v.get("name", "") for v in root.findall("./worldbody//camera")]
            mounts = [
                b.get("name")
                for b in root.findall("./worldbody//body")
                if re.search(
                    r"(?:^|[^a-z])cam(?:era)?(?:$|[^a-z])", b.get("name", ""), re.IGNORECASE
                )
            ]
            expand = any(e.tag in ("include", "attach", "replicate") for e in root.iter())
            views(path, "mjcf", cameras, mounts, expand)
            if mounts and not cameras and not expand and len(report["findings"]) < 40:
                report["findings"].append(
                    {
                        "path": path.relative_to(folder).as_posix(),
                        "issue": "camera_body_without_local_camera",
                    }
                )
        if root.tag == "sdf" and ext not in (".world", ".sdf"):
            hint(path, "gazebo", "sdf")
        if name == "package.xml":
            for elem in root:
                if not elem.tag.endswith("depend"):
                    continue
                dep = (elem.text or "").strip()
                if re.fullmatch(r"(?:ros_gz|gazebo_ros)(?:_\w+)?", dep):
                    hint(path, "gazebo", "ros_gz")
                if dep in {
                    "rclcpp",
                    "rclpy",
                    "ament_cmake",
                    "ament_python",
                    "ros_gz_sim",
                    "ros_gz_bridge",
                }:
                    hint(path, "ros2", "package-dependency")
        if root.tag not in ("robot", "sdf", "model") or ext == ".xacro":
            return
        for link in root.iter("link"):
            if link.find("visual") is not None and link.find("collision") is None:
                if len(report["findings"]) >= 40:
                    report["findings_truncated"] = True
                    break
                report["findings"].append(
                    {
                        "path": path.relative_to(folder).as_posix(),
                        "link": (link.get("name") or "?")[:128],
                        "issue": "visual_without_collision",
                    }
                )

    queue = [(folder, 0)]
    while queue:
        current, depth = queue.pop(0)
        if current.is_symlink() or not current.resolve().is_relative_to(folder):
            skip(current, "link")
            continue
        try:
            paths = []
            with os.scandir(current) as entries:
                for entry in entries:
                    if report["entries"] >= ENTRY_LIMIT:
                        skip(current, "entry_limit")
                        queue.clear()
                        break
                    report["entries"] += 1
                    if entry.name.startswith(".") or entry.name in IGNORE or entry.is_symlink():
                        continue
                    paths.append(Path(entry.path))
            siblings = {
                p.name
                for p in paths
                if p.name in POLICY_FILES and not p.is_symlink() and p.is_file()
            }
            for path in sorted(paths):
                try:
                    if path.is_symlink() or not path.resolve().is_relative_to(folder):
                        continue
                    if path.is_dir():
                        if depth >= DEPTH_LIMIT:
                            skip(path, "depth_limit")
                        else:
                            queue.append((path, depth + 1))
                    elif path.is_file():
                        scan_file(path, siblings)
                except (
                    OSError,
                    ValueError,
                    AttributeError,
                    TypeError,
                    RecursionError,
                    ElementTree.ParseError,
                ):
                    skip(path, "unreadable_or_invalid")
        except OSError:
            skip(current, "inaccessible")
    report["data_hints"] = sorted(sources)
    return {k: sorted(v) for k, v in sorted(clues.items())}, report
