"""Render the included simulated transfer. An unconstrained body moves only through contact and gravity."""

import argparse
import itertools
import json
import math
import os
import tempfile
import xml.etree.ElementTree as ET
from contextlib import contextmanager
from io import BytesIO
from pathlib import Path

import mujoco
import numpy as np
from PIL import Image

from exokern_birch.skill.scripts.motion import JointTrace
from exokern_birch.streams import Capture, Profile, Sample

ROOT = Path(__file__).resolve().parent / "assets"
PICK = (-0.066, -0.15, 0.054)
PLACE = (0.185, 0.075, 0.082)
STATIONS = {
    "center": PICK,
    "rear-left": (-0.19, -0.045, 0.054),
    "rear-right": (0.037, -0.047, 0.054),
}
ANGLES = {"straight": 0.0, "angled": math.radians(12)}
STROKE = 0.024
HOME = (-0.14, 0.01, 0.199, 0.0, 0.0)


def waypoints(pick, angle, intervention):
    grip = 0.0 if intervention == "miss" else 1.0
    release = 0.0 if intervention == "early_release" else grip
    return [
        (0.0, HOME),
        (1.4, (*pick[:2], 0.16, 0.0, angle)),
        (2.45, (*pick, 0.0, angle)),
        (2.8, (*pick, grip, angle)),
        (3.12, (*pick, grip, angle)),
        (4.05, (*pick[:2], 0.20, release, angle)),
        (5.85, (*PLACE[:2], 0.20, release, 0.0)),
        (6.85, (*PLACE, release, 0.0)),
        (7.18, (*PLACE, release, 0.0)),
        (7.55, (*PLACE, 0.0, 0.0)),
        (8.5, (*PLACE[:2], 0.195, 0.0, 0.0)),
        (9.5, HOME),
    ]


def scene(pick=PICK):
    xml = ET.parse(ROOT / "cell.xml")
    xml.find(".//body[@name='source']").set("pos", f"{pick[0]} {pick[1]} 0")

    def bolt(parent, x, y, z, r, material):
        ET.SubElement(
            parent, "geom", type="cylinder", size=f"{r} .001", pos=f"{x} {y} {z}", material=material
        )

    for ix in range(-6, 5):
        for iy in range(-4, 5):
            bolt(xml.find(".//body[@name='guides']"), ix / 10, iy / 10, 0, 0.005, "ink")
    for item in ("source", "socket", "column"):
        for a in (-1, 1):
            for b in (-1, 1):
                x, y, z = {
                    "source": (0.087, 0.065, 0.012),
                    "socket": (0.089, 0.072, 0.016),
                    "column": (0.092, 0.092, 0.026),
                }[item]
                bolt(
                    xml.find(f".//body[@name='{item}']"),
                    a * x,
                    b * y,
                    z,
                    0.005,
                    "ink" if item != "column" else "metal",
                )
    for x in range(-2, 3):
        for y in (-1, 1):
            bolt(xml.find(".//body[@name='part']"), 0.0083 * x, 0.008 * y, 0.034, 0.0026, "copper")
    return mujoco.MjModel.from_xml_string(ET.tostring(xml.getroot(), encoding="unicode"))


def target(t, points):
    for (a, start), (b, end) in itertools.pairwise(points):
        if t <= b:
            s = max(0, (t - a) / (b - a))
            alpha = s * s * s * (10 + s * (-15 + 6 * s))
            x, y, z, grasp, yaw = np.array(start) * (1 - alpha) + np.array(end) * alpha
            x += 0.36
            y -= 0.135
            elbow = -math.acos((x * x + y * y - 0.33**2 - 0.322**2) / (2 * 0.33 * 0.322))
            base = math.atan2(y, x) - math.atan2(
                0.322 * math.sin(elbow), 0.33 + 0.322 * math.cos(elbow)
            )
            return np.array([base, elbow, z, yaw - base - elbow, STROKE * grasp, STROKE * grasp])
    raise ValueError("outside trajectory")


def values(vector):
    return tuple(map(float, vector[:4])) + (float((vector[4] + vector[5]) / (2 * STROKE)),)


def experiment(
    position="center",
    orientation="straight",
    intervention="none",
    record=None,
    *,
    pose=None,
    trajectory=None,
    pick_only=False,
):
    pick = STATIONS[position]
    yaw = ANGLES[orientation]
    if pose is not None:
        pick = (pose[0], pose[1], PICK[2])
        yaw = pose[2]
    if intervention not in ("none", "miss", "early_release"):
        raise ValueError("unknown intervention")
    if trajectory is None:
        points = waypoints(pick, yaw, intervention)
    elif (
        trajectory.shape != (4751, 6) or not np.isfinite(trajectory).all() or intervention != "none"
    ):
        raise ValueError("invalid simulated transfer")
    model = scene(pick)
    data = mujoco.MjData(model)
    part = data.joint("part_free")
    part.qpos[:] = (*pick, math.cos(yaw / 2), 0.0, 0.0, math.sin(yaw / 2))
    indices = model.jnt_qposadr[model.actuator_trnid[:, 0]]
    data.qpos[indices] = target(0, [(0, HOME), (1, HOME)])
    mujoco.mj_forward(model, data)
    workpiece = model.geom("workpiece").id
    pads = {model.geom(side + "_pad").id for side in ("left", "right")}
    support = model.geom("fixture_top").id
    trace = JointTrace(model, data, steps=2025 if pick_only else 4750)
    height = pick[2]
    pinched = False
    error = math.inf
    stable = 0
    held = 0
    for i in range(4751):
        t = i / 500
        if i:
            mujoco.mj_step(model, data)
            trace.observe()
        data.ctrl[:] = target(t, points) if trajectory is None else trajectory[i]
        if i % 5:
            continue
        mujoco.mj_forward(model, data)
        contacts = {g for c in data.contact if workpiece in c.geom for g in c.geom}
        pinched |= pads <= contacts
        xyz = part.qpos[:3]
        height = max(height, float(xyz[2]))
        if pick_only:
            # Finish at the end of the lift, before any lateral transfer.
            in_grasp = pads <= contacts and xyz[2] - pick[2] > 0.12
            held = held + 1 if in_grasp else 0
            if i == 2025:
                return {
                    "held": held >= 11,
                    "position_limits": trace.report(),
                    "observed_hold_s": max(held - 1, 0) / 100,
                    "final_lift_m": float(xyz[2] - pick[2]),
                    "opposing_contact": pads <= contacts,
                    "stopped_at_s": t,
                    "intervention": intervention,
                }
        if 6.85 <= t <= 7.18:
            error = min(error, float(np.linalg.norm(data.body("tip").xpos - PLACE)))
        aligned = np.linalg.norm(xyz - PLACE) < 0.004 and abs(part.qpos[3]) > math.cos(
            math.radians(4) / 2
        )
        still = np.linalg.norm(part.qvel[:3]) < 0.005 and np.linalg.norm(part.qvel[3:]) < 0.03
        stable = (
            stable + 1
            if t >= 8.5
            and aligned
            and still
            and support in contacts
            and not contacts.intersection(pads)
            else 0
        )
        if record:
            record(model, data, indices, i)
    return {
        "intervention": intervention,
        "initial_xy_yaw": [*pick[:2], yaw],
        "opposing_contact": bool(pinched),
        "lift_m": height - pick[2],
        "tip_error_m": error,
        "reached": error < 0.004,
        "stable_on_fixture": stable >= 51,
        "rest_s": max(0, stable - 1) / 100,
        "final_pose": part.qpos.tolist(),
        "position_limits": trace.report(),
    }


def check(position="center", orientation="straight", intervention="none"):
    return experiment(position, orientation, intervention)


@contextmanager
def rendered_capture(path, profile, provenance):
    """Expose the finished MCAP only after graphics teardown and successful finalization."""
    if path.exists() or path.is_symlink():
        raise FileExistsError(path)
    with tempfile.TemporaryDirectory(dir=path.parent) as folder:
        staged = Path(folder) / "capture.mcap"
        with Capture(staged, profile, provenance=provenance) as sink:
            yield sink
        # A hard link is atomic, stays on the same volume and cannot replace a previous run.
        os.link(staged, path)


def render(
    out,
    position="center",
    orientation="straight",
    intervention="none",
    *,
    pose=None,
    trajectory=None,
    purpose="demonstrations",
    source_id=None,
):
    profile = Profile.load(ROOT / "demo.json")
    if pose is None:
        profile.reference_tags = {"position": position, "orientation": orientation}
    else:
        if purpose != "evaluation" or not source_id:
            raise ValueError("practice renderings are for evaluation only")
        profile.reference_tags = {}
        profile.coverage = {}
        profile.purpose = purpose
    outcome = experiment(position, orientation, intervention, pose=pose, trajectory=trajectory)
    provenance = {
        "origin": "simulation",
        "engine": "MuJoCo " + mujoco.__version__,
        "source_id": source_id or f"scara-s4-{position}-{orientation}-{intervention}",
        "transfer": outcome,
    }
    renderer = None
    with rendered_capture(out, profile, provenance) as sink:

        def capture(model, data, indices, i):
            nonlocal renderer
            stamp = 1_000_000_000 + i * 2_000_000
            sink.append(Sample("state", stamp, values(data.qpos[indices])))
            sink.append(Sample("action", stamp, values(data.ctrl)))
            if i % 25:
                return
            if renderer is None:
                renderer = mujoco.Renderer(model, 320, 512)
            for name in profile.cameras:
                renderer.update_scene(data, camera=name)
                image = Image.fromarray(renderer.render())
                buf = BytesIO()
                image.save(buf, "WEBP", quality=81, method=2)
                sink.append(Sample("camera." + name, stamp, buf.getvalue()))

        try:
            run = experiment(
                position,
                orientation,
                intervention,
                record=capture,
                pose=pose,
                trajectory=trajectory,
            )
            if run != outcome:
                raise RuntimeError("Simulation changed during rendering")
        finally:
            if renderer:
                renderer.close()
    return profile, outcome


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "output", type=Path, nargs="?", help="new output.mcap and matching output.json"
    )
    parser.add_argument("--position", choices=STATIONS, default="center")
    parser.add_argument("--orientation", choices=ANGLES, default="straight")
    parser.add_argument("--intervention", choices=("none", "miss", "early_release"), default="none")
    options = parser.parse_args()
    trial = (options.position, options.orientation, options.intervention)
    if options.output:
        destination = options.output.with_suffix(".json")
        if options.output.suffix != ".mcap" or destination.exists() or destination.is_symlink():
            parser.error("provide a new .mcap path with a free .json sidecar")
        profile, result = render(options.output, *trial)
        with destination.open("x") as stream:
            stream.write(profile.model_dump_json(indent=2) + "\n")
    else:
        result = check(*trial)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
