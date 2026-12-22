"""Reproduce the published SO-101 filtering comparison locally. No data editing or downloads."""

import argparse
import json
import tempfile
from dataclasses import replace
from importlib.metadata import version
from pathlib import Path

import numpy as np
from exokern_birch.skill.scripts.engineer import require
from rdq.checks import Thresholds, check_idle
from rdq.dataset import load_dataset
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler

from exokern_birch import policy

EVIDENCE = Path(__file__).resolve().parents[2] / "docs/evidence/dataset-reviews.json"


def repeat(root, record):
    data = policy.read_numeric(root)
    require(
        data.report["source_sha256"] == record["source"], "use the pinned SO-101 numeric sample"
    )
    upstream = load_dataset(root)
    require(
        not upstream.truncated and len(upstream.episodes) == len(data.takes) == 50,
        "expected 50 full episodes",
    )
    for take in data.takes:
        require(
            take.group == str(take.number)
            and np.array_equal(take.action, upstream.episodes[take.number].features["action"]),
            "readers differ on episode IDs or actions",
        )

    for run in record["runs"]:
        with tempfile.TemporaryDirectory() as work:
            baseline = policy.train(root, Path(work) / "original", seed=run["seed"], holdout=10)
        split = baseline["split"]
        train = split["train"]
        require(list(map(int, split["holdout"])) == run["holdout"], "holdout changed")

        # Derive the thresholds on the training episodes only. Keep the test set intact.
        subset = replace(
            upstream,
            episodes={i: e for i, e in upstream.episodes.items() if str(i) in train},
            not_checked=[],
        )
        flagged = check_idle(subset, Thresholds())
        drop = {i for f in flagged if f.check == "episodes.idle_padding" for i in f.episodes}
        require(
            len(subset.episodes) == 40
            and not subset.not_checked
            and sorted(drop) == run["excluded"],
            "training flags changed",
        )
        keep = [i for i in train if int(i) not in drop]
        x, y, _ = policy.windows(data.takes, keep, 1, 1)
        scale = StandardScaler().fit(x)
        ridge = Ridge(alpha=1.0, solver="svd").fit(scale.transform(x), y)
        test, targets, _ = policy.windows(data.takes, split["holdout"], 1, 1)
        predicted = ridge.predict(scale.transform(test))
        # Both fits use the original training partition's action scale for scoring.
        _, all_targets, _ = policy.windows(data.takes, train, 1, 1)
        denominator = StandardScaler().fit(all_targets).scale_
        rmse = np.sqrt(np.mean((predicted - targets) ** 2, axis=0))
        comparison = [
            baseline["metrics"]["ridge"]["mean_scaled_rmse"],
            float(np.mean(rmse / denominator)),
            baseline["metrics"]["hold_last_command"]["mean_scaled_rmse"],
        ]
        expected = [
            run["original"]["scaled"],
            run["filtered"]["scaled"],
            run["original"]["persistence"],
        ]
        np.testing.assert_allclose(denominator, run["scale"], rtol=1e-7)
        np.testing.assert_allclose(rmse, run["filtered"]["axis_rmse"], rtol=1e-7)
        np.testing.assert_allclose(comparison, expected, rtol=1e-7)
        require(
            len(y) == run["filtered"]["n"] and len(test) == run["filtered"]["frames"],
            "window counts changed",
        )
        print(run["seed"], len(drop), *comparison)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    args = parser.parse_args()
    require(version("rdq") == "0.3.5", "requires rdq==0.3.5")
    print("seed dropped original filtered persistence")
    repeat(args.data, json.loads(EVIDENCE.read_bytes())["idle_comparison"]["measurements"])
