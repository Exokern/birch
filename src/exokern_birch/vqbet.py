"""Export the upstream LeRobot VQ-BeT graph and prove the handoff on complete episodes."""

import hashlib
import os
import shutil
import sys
from contextlib import nullcontext, redirect_stdout
from importlib.metadata import version
from pathlib import Path

import numpy as np

from .export import output_folder
from .inference import STATE, collect, episode_window, load_policy, reconcile
from .native import local_info
from .robot_policy_deployment.scripts import edge
from .skill.scripts.project import encode, require
from .verify_export import isolated, thresholds

IMAGE = "observation.image"
DEPLOY = Path(__file__).with_name("vqbet_replay.py")


def mapping(c, cfg, info):
    require(
        cfg["type"] == "vqbet"
        and set(c["images"]) == {IMAGE}
        and set(cfg["input_features"]) == {STATE, IMAGE},
        "expected one VQ-BeT RGB view",
    )
    require(
        all(
            type(cfg.get(k)) is int and cfg[k] > 0
            for k in ("n_obs_steps", "n_action_pred_token", "action_chunk_size")
        )
        and type(c.get("history")) is int
        and c["history"] == cfg["n_obs_steps"],
        "check VQ-BeT history and action chunk",
    )
    return reconcile(c, dict(cfg, n_action_steps=cfg["action_chunk_size"]), info)


def processors(root):
    pre = edge.read(root / "policy_preprocessor.json")["steps"]
    post = edge.read(root / "policy_postprocessor.json")["steps"]
    require(
        [s["registry_name"] for s in pre]
        == [
            "rename_observations_processor",
            "to_batch_processor",
            "device_processor",
            "normalizer_processor",
        ]
        and [s["registry_name"] for s in post] == ["unnormalizer_processor", "device_processor"]
        and not pre[0]["config"].get("rename_map")
        and all(step["config"].get("float_dtype") is None for step in (pre[2], post[1])),
        "expected standard VQ-BeT processors without renaming or precision changes",
    )


def preflight(python):
    require(python.absolute() != Path(sys.executable).absolute(), "use a separate CPU environment")
    isolated(python, script=DEPLOY)


def compare(expected, actual):
    require(
        expected.shape == actual.shape
        and expected.ndim == 2
        and expected.size > 0
        and expected.dtype == actual.dtype == np.float32
        and np.isfinite(expected).all()
        and np.isfinite(actual).all(),
        "missing or invalid actions",
    )
    changed = np.flatnonzero((expected.view(np.uint32) != actual.view(np.uint32)).any(axis=1))
    if changed.size:
        raise ValueError(f"CPU replay differs at frame {changed[0]} ({changed.size} mismatches)")
    return hashlib.sha256(actual.tobytes()).hexdigest()


def save_graph(model, before, after, c, shape, path):
    import torch
    from lerobot.utils.constants import OBS_IMAGES

    class Graph(torch.nn.Module):
        def __init__(self):
            super().__init__()
            self.core = model.vqbet

        def forward(self, states, frames):
            # Retain the native normalization, sampled codebook and inverse transform.
            norm = before.steps[-1]._normalize_observation(
                {STATE: states, IMAGE: frames.float().div(255.0)}, False
            )
            batch = {STATE: norm[STATE][None], OBS_IMAGES: norm[IMAGE][None, :, None]}
            out = self.core(batch, rollout=True)[0, : c["steps"]]
            return after.steps[0]._normalize_action(out, True)

    inputs = (
        torch.zeros(c["history"], len(c["state"]["names"]), dtype=torch.float32),
        torch.zeros(c["history"], *shape, dtype=torch.uint8),
    )
    program = torch.export.export(Graph().eval(), inputs, strict=False)
    for module in program.graph_module.modules():
        if isinstance(module, torch.fx.GraphModule):
            for node in module.graph.nodes:
                node.meta.pop("stack_trace", None)
    torch.export.save(program, path)


def check_frame(index, start, frame, fps, stamp, tolerance):
    require(
        frame == index - start and abs(stamp - frame / fps) <= tolerance,
        f"recorded frame {index} skips a step or differs from the episode clock",
    )


def reference(dataset, info, model, before, after, keys, inputs):
    import torch
    from lerobot.datasets.dataset_metadata import LeRobotDatasetMetadata
    from lerobot.datasets.lerobot_dataset import LeRobotDataset

    meta = LeRobotDatasetMetadata("local/recordings", root=dataset)
    n = meta.total_frames
    dtype = np.dtype(
        [
            ("episode", "<i8"),
            ("frame", "<i8"),
            ("state", "<f4", tuple(info["features"][STATE]["shape"])),
            ("rgb", "u1", tuple(info["features"][keys[IMAGE]]["shape"])),
        ]
    )
    require(n >= 2, "supply complete episodes with 2+ frames")
    needed = n * (dtype.itemsize + 4 * info["features"]["action"]["shape"][0])
    require(needed < shutil.disk_usage(inputs.parent).free, "insufficient space for decoded replay")
    episodes, offsets = episode_window(dataset, meta, range(n))
    data = LeRobotDataset(
        "local/recordings",
        root=dataset,
        episodes=episodes,
        download_videos=False,
        video_backend="pyav",
    )
    rows = np.lib.format.open_memmap(inputs, mode="w+", dtype=dtype, shape=(n,))
    actions = []
    for episode in episodes:
        lo, hi = (
            int(meta.episodes[k][episode]) for k in ("dataset_from_index", "dataset_to_index")
        )
        model.reset()
        torch.manual_seed(episode)
        for i in range(lo, hi):
            row = data[offsets[i]]
            require(
                (int(row["index"]), int(row["episode_index"])) == (i, episode),
                "missing or reordered recording frame",
            )
            check_frame(
                i, lo, int(row["frame_index"]), meta.fps, float(row["timestamp"]), data.tolerance_s
            )
            values = collect(row, keys)
            state, rgb = values[STATE], values[keys[IMAGE]]
            require(
                state.dtype == np.float32
                and np.isfinite(state).all()
                and state.shape == dtype["state"].shape
                and rgb.shape == dtype["rgb"].shape,
                "invalid recorded observation",
            )
            rows[i] = (episode, i - lo, state, rgb)
            batch = before({STATE: row[STATE][None], IMAGE: row[keys[IMAGE]][None]})
            actions.append(after(model.select_action(batch))[0].detach().cpu().numpy().copy())
    rows.flush()
    return np.stack(actions), len(episodes)


def check_options(output, replay, limits, width):
    require((replay is None) == (limits is None), "use --save-replay and --max-error together")
    if replay is not None:
        thresholds(limits, width)
        a, b = output.resolve(), replay.resolve()
        require(
            not a.is_relative_to(b) and not b.is_relative_to(a),
            "keep the private replay separate from the exported model",
        )


def save_check(folder, result, limits):
    script = folder / "check.py"
    script.write_bytes(Path(__file__).with_name("vqbet_target.py").read_bytes())
    meta = folder / "check.json"
    runner = edge.digest(script)
    meta.write_bytes(
        encode(
            {
                "reference": result,
                "max_error": limits,
                "script_sha256": runner,
                "reference_file_sha256": edge.digest(folder / "actions.npy"),
            }
        )
    )
    return {
        "sha256": edge.digest(meta),
        "script_sha256": runner,
        "scope": "Private replay contains recorded states, RGB images and reference actions.",
    }


def export(checkpoint, contract, output, dataset, python, *, save_replay=None, max_error=None):
    layout = edge.inspect(checkpoint, family="vqbet")
    require(layout["status"] == "layout_present", f"check VQ-BeT files: {layout['issues']}")
    processors(checkpoint)
    c, cfg, info = edge.read(contract), edge.read(checkpoint / "config.json"), local_info(dataset)
    keys = mapping(c, cfg, info)
    shape = cfg["input_features"][IMAGE]["shape"]
    check_options(output, save_replay, max_error, len(c["action"]["names"]))
    preflight(python)
    for k in ("HF_HUB_OFFLINE", "HF_DATASETS_OFFLINE", "HF_HUB_DISABLE_TELEMETRY"):
        os.environ[k] = "1"
    try:
        import torch
        from lerobot.policies.vqbet.modeling_vqbet import VQBeTPolicy
    except ImportError as exc:
        raise ValueError("install the learning extra with Python 3.12+") from exc
    require(version("lerobot") == "0.7.1", "use the reviewed LeRobot 0.7.1 processors")
    private = output_folder(save_replay) if save_replay is not None else nullcontext()
    with (
        private as archive,
        output_folder(output) as stage,
        redirect_stdout(sys.stderr),
        torch.no_grad(),
    ):
        stage.mkdir(mode=0o700)
        torch.set_num_threads(2)
        torch.manual_seed(0)
        model, before, after = load_policy(checkpoint, VQBeTPolicy, "cpu")
        require(model.vqbet.action_head.vqvae_model.discretized.item(), "incomplete VQ codebook")
        artifact = stage / "policy.pt2"
        save_graph(model, before, after, c, shape, artifact)
        deploy = stage / "deploy.py"
        deploy.write_bytes(DEPLOY.read_bytes())
        spec = {
            **edge.SCOPE,
            "policy": "vqbet",
            "source_sha256": layout["source_sha256"],
            "artifact_sha256": edge.digest(artifact),
            "deploy_sha256": edge.digest(deploy),
            "contract": c,
            "shape": shape,
            "threads": 2,
            "torch": str(torch.__version__),
        }
        manifest = stage / "manifest.json"
        manifest.write_bytes(encode(spec))
        proof = edge.digest(manifest)
        if archive is not None:
            archive.mkdir(mode=0o700)
        work = archive if archive is not None else stage.parent
        inputs = work / "inputs.npy"
        expected, count = reference(dataset, info, model, before, after, keys, inputs)
        destination = work / "actions.npy"
        runtime = isolated(python, proof, inputs, destination, script=deploy)
        digest = compare(expected, np.load(destination, allow_pickle=False))
        require(
            layout == edge.inspect(checkpoint, family="vqbet")
            and edge.read(contract) == c
            and edge.digest(manifest) == proof
            and edge.digest(artifact) == spec["artifact_sha256"]
            and edge.digest(deploy) == spec["deploy_sha256"],
            "source or export changed",
        )
        result = {
            **edge.SCOPE,
            "status": "exact_replay",
            "manifest_sha256": proof,
            "source_sha256": layout["source_sha256"],
            "lerobot": version("lerobot"),
            "runtime": runtime,
            "frames": len(expected),
            "episodes": count,
            "inputs_sha256": edge.digest(inputs),
            "actions_sha256": digest,
            "seed": "zero-based episode index",
            "scope": "Recorded inputs, raw float32 actions on CPU. Task outcome and timing unverified.",
        }
        (stage / "verification.json").write_bytes(encode(result))
        if archive is not None:
            result["target_check"] = save_check(archive, result, max_error)
        return result
