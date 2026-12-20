"""Reproduce pose checks on pinned public model descriptions, without downloading any meshes."""

import argparse
import json
import tempfile
from hashlib import sha256
from pathlib import Path

import numpy as np
import pinocchio as pin
from fetch_samples import receive

from exokern_birch.reach import solve

MODELS = {
    "fr5": (
        "FAIR-INNOVATION/frcobot_ros/04b24d4a178a250c5d1411e8124a22d51cec8500/frcobot_description/urdf/fr5_robot.urdf",
        10843,
        "d4fd94902583133b8ffd64ea0c16cfaf170f4cef9696f0ae292b5f2c8f84d423",
        "wrist3_Link",
    ),
    "ur5": (
        "Gepetto/example-robot-data/8f5f4206ef32a3604d3c8f615e11e0c5554fc2dd/robots/ur_description/urdf/ur5_robot.urdf",
        12649,
        "cede880fc2a987ef9dd23bbcda3e0ad1e7b1df8b58d638d100cfbff8ebc806cb",
        "tool0",
    ),
}


def check(path, tip):
    full = pin.buildModelFromXML(path.read_text())
    data = full.createData()
    rows = []
    with tempfile.TemporaryDirectory() as folder:
        pose = Path(folder) / "pose.json"
        for x in (0.4, 2.0):
            request = {
                "base": "base_link",
                "tip": tip,
                "target": {"xyz_m": [x, 0.15, 0.25], "xyzw": [1.0, 0, 0, 0]},
                "tool": {"xyz_m": [0, 0, 0.1], "xyzw": [0, 0, 0, 1]},
                "position_tolerance_m": 0.001,
                "orientation_tolerance_rad": 0.01,
            }
            pose.write_text(json.dumps(request))
            result = solve(path, pose)
            q = np.array([result["configuration"][k]["value"] for k in list(full.names)[1:]])
            pin.framesForwardKinematics(full, data, q)
            base, flange = (
                data.oMf[full.getFrameId(name, pin.FrameType.BODY)] for name in ("base_link", tip)
            )
            achieved = base.inverse() * flange * pin.SE3(np.eye(3), np.array([0.0, 0.0, 0.1]))
            expected = pin.SE3(np.diag([1.0, -1.0, -1.0]), np.array(request["target"]["xyz_m"]))
            d = float(np.linalg.norm(achieved.translation - expected.translation))
            a = float(np.linalg.norm(pin.log3(expected.rotation.T @ achieved.rotation)))
            if (
                abs(d - result["position_error_m"]) > 1e-8
                or abs(a - result["orientation_error_rad"]) > 1e-8
            ):
                raise ValueError("full model and chain disagree")
            if (d <= 0.001 and a <= 0.01) != (x == 0.4) or (result["status"] == "witness") != (
                x == 0.4
            ):
                raise ValueError("unexpected reach result")
            rows.append(
                {
                    "request": request,
                    "status": result["status"],
                    "attempts": result["attempts"],
                    "full_model_error_m": d,
                    "full_model_error_rad": a,
                    "versions": result["versions"],
                }
            )
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument(
        "--fetch", action="store_true", help="download the two specific public XML files"
    )
    args = parser.parse_args()
    results = {}
    for name, (remote, size, digest, tip) in MODELS.items():
        url = "https://raw.githubusercontent.com/" + remote
        local = args.folder / (name + ".urdf")
        if args.fetch:
            receive(url, local, size, digest)
        if local.is_symlink() or sha256(local.read_bytes()).hexdigest() != digest:
            raise ValueError("expected the pinned description")
        results[name] = {"source": url, "sha256": digest, "checks": check(local, tip)}
    print(
        json.dumps(
            {
                "basis": "calculation",
                "hardware": "unverified",
                "collision_check": "unverified",
                "models": results,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
