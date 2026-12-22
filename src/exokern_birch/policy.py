"""Train and re-evaluate a CPU baseline for forecasting recorded target actions offline."""

import json
import math
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path

import numpy as np

from .dataset import read_numeric
from .export import output_folder
from .skill.scripts.engineer import read_json, require
from .skill.scripts.project import encode
from .station import file_hash


def partition(data, holdout, seed):
    unique = {t.group for t in data.takes}
    count = holdout if holdout is not None else max(1, round(len(unique) * 0.2))
    require(
        type(count) is int and 0 < count < len(unique),
        "need distinct original groups for fitting and evaluation",
    )
    require(isinstance(seed, str) and seed.strip(), "specify a split seed")
    ordered = sorted(unique, key=lambda src: sha256(json.dumps([seed, src]).encode()).digest())
    return {"train": sorted(ordered[count:]), "holdout": sorted(ordered[:count]), "seed": seed}


def windows(takes, ids, history, horizon):
    # Walk within a demonstration. The action at t is a comparison, never a feature.
    x, y, last = [], [], []
    groups = set(ids)
    for take in takes:
        if take.group not in groups:
            continue
        stop = len(take.state) - horizon
        require(stop >= history, "episode shorter than required history and horizon")
        x.append(
            np.concatenate([take.state[k : k + stop - history + 1] for k in range(history)], axis=1)
        )
        y.append(take.action[history - 1 + horizon :])
        last.append(take.action[history - 1 : stop])
    require(x, "no matching groups")
    return np.concatenate(x), np.concatenate(y), np.concatenate(last)


def measure(data, weights, split):
    x, y, held = windows(data.takes, split["holdout"], weights["history"], weights["horizon"])
    pred = ((x - weights["center"]) / weights["scale"]) @ np.asarray(
        weights["coefficients"]
    ).T + weights["intercept"]
    denom = np.asarray(weights["action_scale"])
    require(
        pred.shape == y.shape and np.all(np.isfinite(pred)) and np.all(denom > 0), "invalid weights"
    )

    def error(yhat):
        diff = yhat - y
        rmse = np.sqrt(np.mean(diff**2, axis=0))
        return {
            "mae": np.mean(abs(diff), axis=0).tolist(),
            "rmse": rmse.tolist(),
            "mean_scaled_rmse": float(np.mean(rmse / denom)),
        }

    scores = {
        "ridge": error(pred),
        "train_mean": error(np.asarray(weights["action_mean"])),
        "hold_last_command": error(held),
    }
    better = scores["ridge"]["mean_scaled_rmse"] < min(
        scores[key]["mean_scaled_rmse"] for key in ("train_mean", "hold_last_command")
    )
    return {"holdout_frames": len(y), "metrics": scores, "improves_both": bool(better)}


def train(
    root: Path,
    destination: Path,
    *,
    groups=None,
    declared_only=False,
    seed="exokern-v1",
    holdout=None,
    history=1,
    horizon=1,
    alpha=1.0,
):
    require(
        1 <= history <= 64 and 1 <= horizon <= 512 and 0 < alpha < 1e12 and math.isfinite(alpha),
        "invalid history, forecast horizon or ridge regularization",
    )
    try:
        from sklearn.linear_model import Ridge
        from sklearn.preprocessing import StandardScaler
    except ImportError as exc:
        raise ValueError("install the baseline extra to train locally") from exc
    with output_folder(destination) as stage:
        data = read_numeric(root, groups=groups, declared_only=declared_only, for_training=True)
        split = partition(data, holdout, seed)
        require(
            data.report["frames"] * len(data.report["state_names"]) * history <= 40_000_000,
            "too many features for this local baseline, shorten history or supply a smaller subset",
        )
        x, y, _ = windows(data.takes, split["train"], history, horizon)
        scaler = StandardScaler().fit(x)
        reg = Ridge(alpha=alpha, solver="svd").fit(scaler.transform(x), y)
        weights = {
            "history": history,
            "horizon": horizon,
            "center": scaler.mean_.tolist(),
            "scale": scaler.scale_.tolist(),
            "coefficients": np.asarray(reg.coef_).reshape(y.shape[1], -1).tolist(),
            "intercept": np.atleast_1d(reg.intercept_).tolist(),
            "action_mean": y.mean(0).tolist(),
            "action_scale": StandardScaler().fit(y).scale_.tolist(),
        }
        stage.mkdir(mode=0o700)
        (stage / "weights.json").write_bytes(encode(weights))
        report = {
            "format": 1,
            "model": "standardized_ridge",
            "alpha": alpha,
            "history": history,
            "horizon": horizon,
            "forecast_s": horizon / data.report["fps"],
            "dataset": data.report,
            "split": split,
            "groups": {str(t.number): t.group for t in data.takes},
            "declared_only": declared_only,
            "train_frames": len(y),
            "weights_sha256": file_hash(stage / "weights.json"),
            "versions": {
                p: version(p) for p in ("numpy", "pyarrow", "scikit-learn", "exokern-birch")
            },
            "hardware": "unverified",
            "scope": "Open-loop action prediction. No claim of task success, safety or transfer.",
            **measure(data, weights, split),
        }
        (stage / "run.json").write_bytes(encode(report))
    return report


def evaluate(root: Path, directory: Path):
    report = read_json((directory / "run.json").read_bytes())
    require(
        report["format"] == 1 and report["model"] == "standardized_ridge", "unsupported baseline"
    )
    file = directory / "weights.json"
    require(file_hash(file) == report["weights_sha256"], "weights changed")
    weights = read_json(file.read_bytes())
    data = read_numeric(root, groups=report["groups"], declared_only=report["declared_only"])
    require(data.report["source_sha256"] == report["dataset"]["source_sha256"], "dataset changed")
    split = report["split"]
    require(split == partition(data, len(split["holdout"]), split["seed"]), "split changed")
    require(
        (weights["history"], weights["horizon"]) == (report["history"], report["horizon"]),
        "checkpoint mismatch",
    )
    results = measure(data, weights, split)
    return {
        **results,
        "training_exclusion": data.report.get("training_exclusion"),
        "hardware": "unverified",
        "scope": report["scope"],
        "clock_alignment": data.report["clock_alignment"],
        "matches_run": all(
            np.allclose(report["metrics"][key]["rmse"], score["rmse"], rtol=1e-7, atol=1e-9)
            for key, score in results["metrics"].items()
        ),
    }
