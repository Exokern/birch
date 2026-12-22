"""A bounded, offline LeRobot ACT run. The only output is a local checkpoint and its evaluation."""

import os
import random
import shutil
import time
from hashlib import sha256
from importlib.metadata import version

import numpy as np

from .dataset import read_numeric
from .export import output_folder
from .policy import partition
from .skill.scripts.engineer import read_json, require
from .skill.scripts.project import append, encode
from .station import file_hash


def dependencies():
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["HF_DATASETS_OFFLINE"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    try:
        import torch
        from lerobot.optim.optimizers import load_optimizer_state, save_optimizer_state
        from lerobot.policies.act.modeling_act import ACTPolicy
        from safetensors.torch import load_file, save_file
    except ImportError as exc:
        raise ValueError(
            "ACT requires the learning extra and Python 3.12+ with LeRobot 0.7.1"
        ) from exc
    return torch, ACTPolicy, load_optimizer_state, save_optimizer_state, load_file, save_file


def image_files(root):
    files = [root / "meta" / "tasks.parquet", root / "meta" / "stats.json"]
    files.extend(sorted((root / "videos").rglob("*.mp4")))
    manifest = {}
    for file in files:
        require(file.resolve().is_relative_to(root.resolve()), "image record outside dataset")
        manifest[file.relative_to(root).as_posix()] = file_hash(file)
    return sha256(encode(manifest)).hexdigest()


def training_stats(data, split):
    result = {}
    ids = set(split["train"])
    for key in ("state", "action"):
        x = np.concatenate([getattr(t, key) for t in data.takes if t.group in ids])
        std = x.std(axis=0)
        result[key] = {
            "mean": x.mean(axis=0).tolist(),
            "scale": np.where(std > 1e-7, std, 1.0).tolist(),
        }
    return result


class Experiment:
    def __init__(self, root, data, config):
        (
            self.torch,
            policy_cls,
            self.load_optimizer,
            self.save_optimizer,
            self.load_file,
            self.save_file,
        ) = dependencies()
        from lerobot.configs.types import FeatureType, PolicyFeature
        from lerobot.datasets.lerobot_dataset import LeRobotDataset
        from lerobot.policies.act.configuration_act import ACTConfig

        self.torch.set_num_threads(config["threads"])
        self.torch.manual_seed(config["seed"])
        self.torch.use_deterministic_algorithms(True)
        self.config = config
        self.data = data
        self.starts = {}
        cursor = 0
        for take in data.takes:
            require(len(take.action) > config["chunk"], "episode too short for next-action chunk")
            self.starts[take.number] = cursor
            cursor += len(take.action)
        self.ds = LeRobotDataset(
            "local/recordings", root=root, download_videos=False, video_backend="pyav"
        )
        require(self.ds.num_frames == cursor, "data loader frame count differs from audit")
        state_dim = len(data.report["state_names"])
        target_dim = len(data.report["action_names"])
        inputs = {"observation.state": PolicyFeature(FeatureType.STATE, (state_dim,))}
        for name in config["cameras"]:
            inputs[name] = PolicyFeature(FeatureType.VISUAL, (3, config["side"], config["side"]))
        # The architecture is supplied by LeRobot. Disable pretrained downloads.
        cfg = ACTConfig(
            device="cpu",
            input_features=inputs,
            output_features={"action": PolicyFeature(FeatureType.ACTION, (target_dim,))},
            pretrained_backbone_weights=None,
            chunk_size=config["chunk"],
            n_action_steps=1,
            n_encoder_layers=1,
            n_decoder_layers=1,
            dim_model=64,
            n_heads=4,
            dim_feedforward=128,
            use_vae=False,
            dropout=0.0,
        )
        self.model = policy_cls(cfg)
        self.opt = self.torch.optim.AdamW(self.model.parameters(), lr=config["lr"], foreach=False)
        self.normalizers = {
            k: (np.array(v["mean"]), np.array(v["scale"])) for k, v in config["stats"].items()
        }
        self.split = {
            key: [t for t in data.takes if t.group in groups]
            for key, groups in config["split"].items()
            if key in ("train", "holdout")
        }

    def save(self, out, step):
        require(shutil.disk_usage(out).free >= 600_000_000, "stop before filling local disk")
        path = out / f"step-{step:08d}"
        with output_folder(path) as stage:
            stage.mkdir()
            self.save_file(self.model.state_dict(), stage / "model.safetensors")
            self.save_optimizer(self.opt, stage)
            files = {f.name: file_hash(f) for f in stage.iterdir()}
            append(
                stage / "checkpoint.json",
                {"format": 1, "config": self.config, "step": step, "files": files},
            )
        return path

    def restore(self, path, *, optimizer):
        require(path.is_dir() and not path.is_symlink(), "expected a checkpoint directory")
        meta = read_json((path / "checkpoint.json").read_bytes())
        require(
            meta["format"] == 1 and meta["config"] == self.config,
            "checkpoint context or dataset changed",
        )
        entries = {
            f.name: file_hash(f)
            for f in path.iterdir()
            if f.name not in (".gitignore", "checkpoint.json")
        }
        require(
            entries == meta["files"] and "model.safetensors" in entries,
            "checkpoint contents changed",
        )
        self.model.load_state_dict(self.load_file(path / "model.safetensors"))
        if optimizer:
            self.load_optimizer(self.opt, path)
        return meta["step"]

    def selection(self, part, seed, count):
        rng = random.Random(f"{self.config['seed']}-{part}-{seed}")
        takes = self.split[part].copy()
        rng.shuffle(takes)
        # Rotate through distinct demonstrations before sampling another frame from the same one.
        return [
            (t, rng.randrange(len(t.action) - self.config["chunk"]))
            for t in (takes[i % len(takes)] for i in range(count))
        ]

    def batch(self, items):
        torch = self.torch
        n = self.config["chunk"]
        dim = self.config["side"]
        x0, xs = self.normalizers["state"]
        y0, ys = self.normalizers["action"]
        states = []
        targets = []
        last = []
        images = {k: [] for k in self.config["cameras"]}
        for take, j in items:
            sample = self.ds[self.starts[take.number] + j]
            require(
                int(sample["episode_index"]) == take.number and int(sample["frame_index"]) == j,
                "image and action index mismatch",
            )
            require(
                np.allclose(
                    sample["observation.state"].numpy(), take.state[j], rtol=1e-5, atol=1e-7
                ),
                "image and state differ",
            )
            states.append((take.state[j] - x0) / xs)
            targets.append((take.action[j + 1 : j + 1 + n] - y0) / ys)
            last.append((take.action[j] - y0) / ys)
            for key, frames in images.items():
                im = sample[key]
                require(
                    im.ndim == 3
                    and im.shape[0] == 3
                    and torch.isfinite(im).all().item()
                    and im.min().item() >= 0
                    and im.max().item() <= 1.0,
                    "expected RGB in [0,1]",
                )
                turned = torch.nn.functional.interpolate(
                    im[None], size=(dim, dim), mode="bilinear", align_corners=False, antialias=True
                )
                frames.append((turned[0] - 0.5) * 2)
        batch = {key: torch.stack(frames) for key, frames in images.items()}
        batch["observation.state"] = torch.tensor(np.stack(states), dtype=torch.float32)
        batch["action"] = torch.tensor(np.stack(targets), dtype=torch.float32)
        batch["action_is_pad"] = torch.zeros((len(items), n), dtype=torch.bool)
        return batch, np.stack(last)

    def update(self, step):
        batch, _ = self.batch(self.selection("train", step, self.config["batch_size"]))
        self.model.train()
        self.opt.zero_grad(set_to_none=True)
        loss, _ = self.model(batch)
        loss.backward()
        self.torch.nn.utils.clip_grad_norm_(self.model.parameters(), 1.0, error_if_nonfinite=True)
        self.opt.step()
        return loss.item()

    def evaluate(self):
        examples = self.selection("holdout", 0, self.config["eval_count"])
        blocks = {"act": [], "train_mean": [], "hold_last_command": []}
        self.model.eval()
        stride = self.config["batch_size"]
        for start in range(0, len(examples), stride):
            batch, previous = self.batch(examples[start : start + stride])
            true = batch.pop("action").numpy()
            batch.pop("action_is_pad")
            prediction = self.model.predict_action_chunk(batch).numpy()
            require(
                np.all(np.isfinite(prediction)) and prediction.shape == true.shape,
                "invalid model output",
            )
            blocks["act"].append(np.abs(prediction - true))
            blocks["train_mean"].append(np.abs(true))
            blocks["hold_last_command"].append(np.abs(previous[:, None, :] - true))
        scale = self.normalizers["action"][1]
        metrics = {}
        for key, blocks_for_model in blocks.items():
            errors = np.concatenate(blocks_for_model)
            metrics[key] = {
                "scaled_mae": float(np.mean(errors)),
                "mae": (errors.mean(axis=(0, 1)) * scale).tolist(),
            }
        return {
            "metrics": metrics,
            "frames_evaluated": len(examples),
            "eval_frames": [[take.number, j] for take, j in examples],
            "improves_both": all(
                metrics["act"]["scaled_mae"] < metrics[k]["scaled_mae"]
                for k in ("train_mean", "hold_last_command")
            ),
        }


def run(
    root,
    destination,
    *,
    steps,
    seconds,
    batch_size=4,
    chunk=4,
    side=64,
    eval_count=16,
    checkpoint_every=50,
    threads=2,
    holdout=None,
    groups=None,
    seed=42,
    resume=None,
    lr=0.0003,
):
    from .vision import inspect

    require(
        1 <= steps <= 1_000_000 and 1 <= seconds <= 86400 and 1 <= checkpoint_every <= steps + 1000,
        "invalid local training budget",
    )
    require(
        2 <= batch_size <= 32 and 1 <= chunk <= 64 and 32 <= side <= 256 and side % 16 == 0,
        "invalid batch or image shape",
    )
    require(
        1 <= threads <= 16 and 1 <= eval_count <= 1024 and 0 < lr <= 0.01 and 0 <= seed < 2**31,
        "invalid ACT settings",
    )
    require(not destination.exists() and not destination.is_symlink(), "output already exists")
    data = read_numeric(root, groups=groups, for_training=True)
    split = partition(data, holdout, str(seed))
    media = inspect(root, data)
    cameras = sorted(media["cameras"])
    require(0 < len(cameras) <= 8, "ACT needs one or more local RGB streams")
    config = {
        "source_sha256": data.report["source_sha256"],
        "images_sha256": image_files(root),
        "cameras": cameras,
        "split": split,
        "groups": {str(t.number): t.group for t in data.takes},
        "seed": seed,
        "chunk": chunk,
        "batch_size": batch_size,
        "side": side,
        "threads": threads,
        "eval_count": eval_count,
        "lr": lr,
        "stats": training_stats(data, split),
        "versions": {
            k: version(k) for k in ("exokern-birch", "lerobot", "torch", "torchvision", "numpy")
        },
    }
    exp = Experiment(root, data, config)
    first = exp.restore(resume, optimizer=True) if resume else 0
    require(first < steps, "provide a total step count above the checkpoint step")
    checkpoints = (steps - first + checkpoint_every - 1) // checkpoint_every
    require(
        shutil.disk_usage(destination.parent).free > checkpoints * 150_000_000 + 600_000_000,
        "not enough local space for checkpoints, increase checkpoint interval",
    )
    destination.mkdir(mode=0o700)
    (destination / ".gitignore").write_text("*\n")
    start = time.monotonic()
    step = first
    checkpoint = None
    with (destination / "loss.jsonl").open("x", encoding="utf8") as log:
        while step < steps and time.monotonic() - start < seconds:
            loss = exp.update(step)
            step += 1
            log.write(f'{{"step":{step},"loss":{loss:.12g}}}\n')
            log.flush()
            if step % checkpoint_every == 0:
                checkpoint = exp.save(destination, step)
    if checkpoint is None or step % checkpoint_every:
        checkpoint = exp.save(destination, step)
    seconds_used = time.monotonic() - start
    require(
        image_files(root) == config["images_sha256"]
        and read_numeric(root, groups=config["groups"], for_training=True).report["source_sha256"]
        == config["source_sha256"],
        "source files changed during training",
    )
    result = {
        "model": "LeRobot ACT",
        "device": "cpu",
        "status": "completed" if step == steps else "time_limit",
        "dataset": data.report,
        "step": step,
        "requested_steps": steps,
        "seconds_budget": seconds,
        "optimization_and_save_s": round(seconds_used, 3),
        "resumed_at": first,
        "checkpoint": checkpoint.name,
        "checkpoint_sha256": file_hash(checkpoint / "checkpoint.json"),
        "split": split,
        "cameras": cameras,
        "media": media,
        "hardware": "unverified",
        "uploaded": False,
        "chunk": chunk,
        "scope": "Held-out next-action chunks, offline only. Input preparation and scoring are outside the optimization budget.",
        **exp.evaluate(),
    }
    append(destination / "run.json", result)
    return result


def restore(root, directory):
    from .vision import inspect

    report = read_json((directory / "run.json").read_bytes())
    path = directory / report["checkpoint"]
    require(
        path.parent == directory and path.name == f"step-{report['step']:08d}",
        "invalid checkpoint name",
    )
    require(
        file_hash(path / "checkpoint.json") == report["checkpoint_sha256"],
        "checkpoint metadata changed",
    )
    config = read_json((path / "checkpoint.json").read_bytes())["config"]
    data = read_numeric(root, groups=config["groups"])
    require(
        data.report["source_sha256"] == config["source_sha256"]
        and image_files(root) == config["images_sha256"],
        "source dataset changed",
    )
    require(sorted(inspect(root, data)["cameras"]) == config["cameras"], "camera manifest changed")
    require(
        config["split"] == partition(data, len(config["split"]["holdout"]), str(config["seed"])),
        "split changed",
    )
    require(config["stats"] == training_stats(data, config["split"]), "training statistics changed")
    exp = Experiment(root, data, config)
    exp.restore(path, optimizer=False)
    return exp, report


def evaluate(root, directory):
    exp, report = restore(root, directory)
    result = exp.evaluate()
    return {
        **result,
        "training_exclusion": exp.data.report.get("training_exclusion"),
        "matches_run": result["eval_frames"] == report["eval_frames"]
        and all(
            np.isclose(v["scaled_mae"], report["metrics"][key]["scaled_mae"], rtol=1e-6)
            for key, v in result["metrics"].items()
        ),
        "hardware": "unverified",
        "clock_alignment": report["dataset"].get("clock_alignment", "unverified"),
        "scope": report["scope"],
    }
