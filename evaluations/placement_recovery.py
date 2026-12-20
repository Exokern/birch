"""Test a static landmark correction on independent simulated transfers with a biased observation."""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from exokern_birch import landmarks, practice, scara
from exokern_birch.streams import require


def evaluate(root):
    report, poses, actions, weights = practice.load_run(root)
    result = landmarks.evaluate(
        Path(__file__).resolve().parents[1] / "examples" / "camera" / "landmarks.json"
    )
    geometry = result["geometry"]
    require(geometry["status"] == "candidate_supported", "no supported alternative")
    correction = geometry["candidate"]
    rotation = Rotation.from_quat(correction["xyzw"])
    require(np.allclose(rotation.as_matrix(), np.eye(3)), "this test isolates a static translation")
    rows = []
    for trial, point in enumerate(practice.TEST, 1):
        actual = practice.physical(point)
        before = practice.perceived(actual, [0, 6])
        adjusted = rotation.apply([*before[:2], scara.PICK[2]]) + correction["xyz_m"]
        after = [float(adjusted[0]), float(adjusted[1]), before[2]]
        row = {"trial": trial}
        for method in ("reference", "regression"):
            row[method] = {}
            for label, input_pose in (("before", before), ("after", after)):
                trajectory = practice.planned(method, input_pose, poses, actions, weights)
                outcome = scara.experiment(pose=actual, trajectory=trajectory)
                row[method][label] = {
                    "placed": outcome["stable_on_fixture"],
                    "reached": outcome["reached"],
                }
        rows.append(row)
    return {
        "basis": "simulation",
        "hardware": "unverified",
        "model_sha256": report["model_sha256"],
        "landmark_inputs_sha256": result["input_sha256"],
        "observation_bias_mm": [0, 6],
        "scope": "Static pose correction only. No timing correction, additional fitting or change to object ground truth.",
        "results": rows,
        "placed": {
            method: {
                state: sum(r[method][state]["placed"] for r in rows)
                for state in ("before", "after")
            }
            for method in ("reference", "regression")
        },
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("project", type=Path)
    print(json.dumps(evaluate(cli.parse_args().project), indent=2))
