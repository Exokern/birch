"""Local LeRobot ACT replay using the upstream policy runner. No robot or Hub client."""

import hashlib
import os
import platform
import sys
from bisect import bisect_right
from contextlib import redirect_stdout
from importlib.metadata import version
from itertools import pairwise
from time import perf_counter
from uuid import uuid4

import numpy as np

from .dataset import names
from .export import output_folder
from .native import local_info
from .robot_check.scripts import robot_check
from .robot_policy_deployment.scripts import edge
from .robot_policy_deployment.scripts.edge_runtime import check_views, input_digest, tensor_hash
from .skill.scripts.project import append, require

STATE = "observation.state"


def reconcile(c, cfg, info):
    """Use explicit semantics. Never guess component order, camera identity or resampling."""
    edge.contract(c)
    require(
        c["fps"] == info["fps"] and c["robot"] == info["robot_type"],
        "dataset fps or robot differs from mapping",
    )
    require(cfg["n_action_steps"] == c["steps"], "different action horizon")
    inputs = cfg["input_features"]
    targets = cfg["output_features"]
    source = info["features"]
    require(
        set(inputs) == {STATE, *c["images"]} and set(targets) == {"action"},
        "map every policy feature",
    )
    for name, key, spec in (
        (STATE, "state", inputs[STATE]),
        ("action", "action", targets["action"]),
    ):
        require(
            name in source
            and source[name]["dtype"] == "float32"
            and spec["type"] == key.upper()
            and spec["shape"] == source[name]["shape"] == [len(c[key]["names"])]
            and names(info, name, explicit=True) == c[key]["names"],
            f"check names, dtype and shape for {name}",
        )
    for policy_name, source_name in c["images"].items():
        s = source.get(source_name, {})
        target = inputs[policy_name]
        require(
            s.get("dtype") in ("image", "video")
            and target["type"] == "VISUAL"
            and len(s["shape"]) == 3
            and s["shape"][-1] == 3
            and target["shape"] == [3, *s["shape"][:2]],
            f"check camera {policy_name} against {source_name}",
        )
    return {STATE: STATE, **c["images"]}


def bindings(c, inputs, keymap, run_id):
    req = {"inputs": {}, "capabilities": {"inference": list(keymap)}}
    log = {
        "basis": "replay",
        "session": run_id,
        "remaps": {},
        "inventory_complete": True,
        "clock_error_ms": 0,
        "streams": {},
        "consumers": {"PolicyRunner": []},
        "scope": "One recorded frame clock. No sensor alignment or physical transport measured.",
    }
    for slot, (name, source) in enumerate(keymap.items()):
        spec = inputs[name]
        props = {"feature": name, "dimensions": spec["shape"], "kind": spec["type"]}
        req["inputs"][name] = {
            "consumer": "PolicyRunner",
            "slot": slot,
            "topic": source,
            "match": props,
            "max_gap_ms": 1010 / c["fps"],
            "max_age_ms": 0,
        }
        log["streams"][source] = {"properties": {}, "samples": []}
    return req, log


def collect(row, keymap):
    values = {}
    for source in keymap.values():
        v = row[source].detach().cpu().numpy()
        if source != STATE:
            require(
                v.ndim == 3
                and v.shape[0] == 3
                and np.isfinite(v).all()
                and v.min() >= 0
                and v.max() <= 1,
                "expected RGB in [0,1]",
            )
            v = np.rint(v.transpose(1, 2, 0) * 255).astype(np.uint8)
        values[source] = v
    check_views(values)
    return values


def receipt(log, values, snapshot, keymap):
    stamp = round(snapshot.capture_time * 1e9)
    slots = []
    for slot, (name, arr) in enumerate(snapshot.features.items()):
        source = keymap[name]
        stream = log["streams"][source]
        stream["samples"].append({"ns": stamp, "sha256": tensor_hash({"feature": values[source]})})
        rgb = name != STATE
        stream["properties"] = {
            "feature": name,
            "dimensions": ([3, *arr.shape[:2]] if rgb else list(arr.shape)),
            "kind": "VISUAL" if rgb else "STATE",
        }
        slots.append(
            {"slot": slot, "stream": source, "ns": stamp, "sha256": tensor_hash({"feature": arr})}
        )
    log["consumers"]["PolicyRunner"].append({"ns": stamp, "slots": slots})


def load_policy(checkpoint, policy_class, device):
    from lerobot.configs.policies import PreTrainedConfig
    from lerobot.policies.factory import make_pre_post_processors
    from safetensors.torch import load_file

    cfg = PreTrainedConfig.from_pretrained(
        checkpoint, local_files_only=True, trust_remote_code=False
    )
    cfg.pretrained_backbone_weights = None
    cfg.pretrained_path = None
    cfg.push_to_hub = False
    cfg.device = device
    model = policy_class(cfg)
    model.load_state_dict(load_file(checkpoint / "model.safetensors"), strict=True)
    model.to(device).eval()
    before, after = make_pre_post_processors(
        cfg,
        pretrained_path=checkpoint,
        trust_remote_code=False,
        preprocessor_overrides={"device_processor": {"device": device}},
        postprocessor_overrides={"device_processor": {"device": "cpu"}},
    )

    return model, before, after


def runner_for(checkpoint, c, device):
    from lerobot.inference import FeatureSpec, PolicyRunner
    from lerobot.policies.act.modeling_act import ACTPolicy

    model, before, after = load_policy(checkpoint, ACTPolicy, device)

    def vector(name, field):
        f = c[field]
        return FeatureSpec(
            name,
            (len(f["names"]),),
            "float32",
            names=tuple(f["names"]),
            semantics=f["semantics"] + " / " + ",".join(f["units"]),
        )

    features = [vector(STATE, "state")]
    for name in c["images"]:
        _, h, w = model.config.input_features[name].shape
        features.append(
            FeatureSpec(
                name, (h, w, 3), "uint8", kind="rgb", semantics=c["images"][name] + " RGB HWC"
            )
        )
    return PolicyRunner(
        model,
        before,
        after,
        action_interval=1 / c["fps"],
        features=tuple(features),
        action_feature=vector("action", "action"),
        robot_type=c["robot"],
    )


def center_frames(meta, width):
    """Use the same number of adjacent observations from every original episode."""
    require(
        type(width) is int and width >= 2 and width * meta.total_episodes <= 10000,
        "choose at least 2 adjacent frames per episode and up to 10000 total",
    )
    selected = []
    for episode, (start, end) in enumerate(
        zip(meta.episodes["dataset_from_index"], meta.episodes["dataset_to_index"], strict=True)
    ):
        require(end - start >= width, f"episode {episode} shorter than requested window")
        first = start + (end - start - width) // 2
        selected.extend(range(first, first + width))
    return selected


def episode_window(root, meta, indices):
    """Translate absolute frame numbers to LeRobot's selected-episode row numbers."""
    bounds = [0, *meta.episodes["dataset_to_index"]]
    require(
        len(bounds) == meta.total_episodes + 1
        and bounds[-1] == meta.total_frames
        and bounds[:-1] == list(meta.episodes["dataset_from_index"])
        and all(a < b for a, b in pairwise(bounds)),
        "check the original LeRobot episode offsets",
    )
    episodes, offsets = [], []
    length = 0
    for index in indices:
        require(0 <= index < bounds[-1], "requested frame outside dataset")
        episode = bisect_right(bounds, index) - 1
        if not episodes or episode != episodes[-1]:
            files = [("data", meta.get_data_file_path(episode))]
            files.extend((key, meta.get_video_file_path(episode, key)) for key in meta.video_keys)
            for stream, file in files:
                path = root / file
                require(
                    path.is_file() and path.stat().st_size,
                    f"episode {episode} missing local {stream} file {file}",
                )
            episodes.append(episode)
            start = length - bounds[episode]
            length += bounds[episode + 1] - bounds[episode]
        offsets.append(start + index)
    return episodes, offsets


def run_local(
    checkpoint,
    dataset,
    c,
    cfg,
    keymap,
    fingerprint,
    start,
    frames,
    threads,
    device,
    inputs,
    all_episodes,
    indices=None,
    per_episode=None,
):
    for var in ("HF_HUB_OFFLINE", "HF_DATASETS_OFFLINE", "HF_HUB_DISABLE_TELEMETRY"):
        os.environ[var] = "1"
    import torch
    from lerobot.datasets.dataset_metadata import LeRobotDatasetMetadata
    from lerobot.datasets.lerobot_dataset import LeRobotDataset
    from lerobot.inference import ObservationSnapshot

    require(
        device == "cpu"
        or (device == "cuda" and torch.cuda.is_available())
        or (device == "mps" and torch.backends.mps.is_available()),
        "requested device unavailable",
    )
    torch.set_num_threads(threads)
    torch.manual_seed(0)
    meta = LeRobotDatasetMetadata("local/recordings", root=dataset)
    if per_episode is not None:
        indices = center_frames(meta, per_episode)
    selected = range(start, start + frames) if indices is None else indices
    require(
        len(selected) == frames
        and len(selected) > 0
        and (indices is None or sorted(set(selected)) == list(selected)),
        "requested frames exceed dataset or are not ordered",
    )
    episodes, offsets = episode_window(dataset, meta, selected)
    data = LeRobotDataset(
        "local/recordings",
        root=dataset,
        episodes=episodes,
        download_videos=False,
        video_backend="pyav",
    )
    runner = runner_for(checkpoint, c, device)
    run_id = uuid4().hex
    trace = {
        "schema": "birch.replay/1",
        "run_id": run_id,
        "source_sha256": fingerprint,
        "artifact_sha256": fingerprint,
        "contract": c,
        "device": device,
        "runtime": "LeRobot " + version("lerobot") + " PolicyRunner / torch " + version("torch"),
        "platform": [platform.system(), platform.machine()],
        "threads": threads,
        "samples": [],
        "scope": "Fresh predictions. Includes first invocation. Excludes file IO, sensor transport, and controller.",
    }
    if per_episode is not None:
        trace["scope"] += (
            f" Sampled {per_episode} adjacent frames at each episode center. Other frames unchecked."
        )
    logs = {}
    index = {"source_sha256": fingerprint, "contract": c, "samples": []}
    captured = []

    def hook(_module, args):
        # Observe the actual tensors at the entrance to ACT, after the checkpoint's processors.
        batch = args[0]
        prepared = {"state": batch[STATE]}
        for i, image in enumerate(batch.get("observation.images", [])):
            prepared[f"rgb/{i}"] = image
        require(len(prepared) == len(keymap), "unexpected prepared ACT features")
        captured.append(prepared)

    handle = runner.policy.model.register_forward_pre_hook(hook)
    try:
        episode = None
        for offset, t in enumerate(selected):
            row = data[offsets[offset]]
            require(int(row["index"]) == t, "recording index differs from requested frame")
            current = int(row["episode_index"])
            if current != episode:
                require(
                    episode is None or all_episodes,
                    "choose a window in one episode, --frames-per-episode or --all-episodes",
                )
                require(current >= 0 and current not in logs, "invalid or repeated episode index")
                episode = current
                runner.reset()
                req, log = bindings(c, cfg["input_features"], keymap, f"{run_id}/{episode}")
                logs[episode] = log
            values = collect(row, keymap)
            sample_id = f"{episode}/{int(row['frame_index'])}"
            snapshot = ObservationSnapshot(
                {k: values[v] for k, v in keymap.items()},
                float(row["timestamp"]),
                row["task"],
                observation_id=sample_id,
            )
            captured.clear()
            before = perf_counter()
            result = runner.predict(snapshot)
            elapsed = (perf_counter() - before) * 1000
            require(len(captured) == 1, "expected exactly one fresh ACT prediction")
            prepared = {k: v.detach().cpu().numpy() for k, v in captured[0].items()}
            times = result.server_durations
            task_digest = hashlib.sha256(snapshot.task.encode()).hexdigest()
            digest = input_digest(values, task_digest, snapshot.capture_time)
            if inputs:
                np.savez(inputs / f"{offset:06d}.npz", **values)
                index["samples"].append(
                    {
                        "id": sample_id,
                        "t": snapshot.capture_time,
                        "task_sha256": task_digest,
                        "input_sha256": digest,
                    }
                )
            trace["samples"].append(
                {
                    "id": sample_id,
                    "input_sha256": digest,
                    "prepared_sha256": tensor_hash(prepared),
                    "actions": result.canonical_actions.tolist(),
                    "ms": {
                        "total": elapsed,
                        "pre": 1000 * times["preprocessing"],
                        "policy": 1000 * times["policy"],
                        "post": 1000 * times["postprocessing"],
                    },
                }
            )
            receipt(log, values, snapshot, keymap)
    finally:
        handle.remove()
    if inputs:
        append(inputs / "index.json", index)
    return trace, req, logs


def replay(
    checkpoint,
    dataset,
    mapping,
    output,
    frames,
    start,
    threads,
    device,
    save_inputs=False,
    all_episodes=False,
    per_episode=None,
):
    require(
        2 <= frames <= 10000 and start >= 0 and 1 <= threads <= 64,
        "use 2 to 10000 frames, a nonnegative start and 1 to 64 threads",
    )
    root = checkpoint.absolute()
    report = edge.inspect(root)
    require(
        report["status"] == "layout_present",
        "check local LeRobot ACT checkpoint with birch edge inspect first. "
        + ", ".join(report["issues"]),
    )
    cfg = edge.read(root / "config.json")
    info = local_info(dataset)
    if per_episode is not None:
        require(
            not all_episodes and start == 0 and type(per_episode) is int and per_episode >= 2,
            "--frames-per-episode requires start 0 and at least two adjacent frames",
        )
        count = info["total_episodes"]
        require(
            type(count) is int and 0 < count <= 10000 // per_episode,
            "use 2 to 10000 samples in total",
        )
        frames = count * per_episode
        all_episodes = True
    elif all_episodes:
        frames = info["total_frames"]
        require(
            start == 0 and type(frames) is int and 2 <= frames <= 10000,
            "--all-episodes requires start 0 and 2 to 10000 samples",
        )
    c = edge.read(mapping)
    keymap = reconcile(c, cfg, info)
    fingerprint = report["source_sha256"]
    with output_folder(output) as stage:
        stage.mkdir(mode=0o700)
        inputs = stage / "inputs" if save_inputs else None
        if inputs:
            inputs.mkdir(mode=0o700)
            (inputs / ".gitignore").write_text("*\n", encoding="utf-8")
        try:
            with redirect_stdout(sys.stderr):
                trace, req, logs = run_local(
                    root,
                    dataset.absolute(),
                    c,
                    cfg,
                    keymap,
                    fingerprint,
                    start,
                    frames,
                    threads,
                    device,
                    inputs,
                    all_episodes,
                    per_episode=per_episode,
                )
        except ImportError as exc:
            raise ValueError(f"install the learning extra with Python 3.12+ ({exc})") from exc
        edge.validate(trace)
        require(
            edge.inspect(root)["source_sha256"] == fingerprint, "checkpoint changed during replay"
        )
        if all_episodes:
            require(len(logs) == info["total_episodes"], "incomplete episode replay")
        statuses = set()
        for number, log in logs.items():
            checked = robot_check.analyze(req, log)
            statuses.add(checked["capabilities"]["inference"])
            folder = stage
            if all_episodes:
                folder = stage / "episodes" / str(number)
                folder.mkdir(parents=True)
            append(folder / "capture.json", log)
            append(folder / "check.json", checked)
        append(stage / "trace.json", trace)
        append(stage / "requirements.json", req)
    return {
        "authority": "none",
        "hardware": "unverified",
        "samples": frames,
        "actions_per_prediction": c["steps"],
        "run_id": trace["run_id"],
        "device": device,
        "runtime": trace["runtime"],
        "input_delivery": robot_check.state(statuses),
        "episodes": len(logs),
        "scope": trace["scope"],
        "total_ms": edge.timing(trace, 0)["ms"]["total"],
        "output": str(output),
    }
