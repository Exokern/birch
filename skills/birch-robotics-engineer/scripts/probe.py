"""Small software checks using synthetic inputs in a separate Python interpreter."""

import argparse
import json
import math
import runpy
from pathlib import Path

STEPS = (100, 200)
DURATION = 0.1
G = 9.81


def evidence(engine, drops):
    """Free fall from rest with a first-order integrator. Halving dt should reduce error."""
    exact = 0.5 * G * DURATION**2
    coarse, fine = (abs(x - exact) for x in drops)
    passed = coarse <= 0.00055 and fine <= 0.0003 and fine <= coarse + 1e-6
    return {
        "status": "stepped" if passed else "failed",
        "engine": engine,
        "test": "free_fall",
        "device": "cpu",
        "duration_s": DURATION,
        "steps": list(STEPS),
        "drop_m": drops,
        "analytic_m": exact,
        "error_m": [coarse, fine],
        "scope": "Single rigid body without contact. Does not test a robot, GPU or learning framework.",
    }


def mujoco_drops():
    import mujoco as m

    model = m.MjModel.from_xml_string(
        '<mujoco><option integrator="Euler" gravity="0 0 -9.81"/>'
        '<worldbody><body pos="0 0 1"><freejoint/><geom type="sphere" size="0.05"/>'
        "</body></worldbody></mujoco>"
    )
    for count in STEPS:
        model.opt.timestep = DURATION / count
        data = m.MjData(model)
        start = float(data.qpos[2])
        m.mj_step(model, data, nstep=count)
        if not math.isclose(data.time, DURATION):
            raise ValueError("unexpected simulation time")
        yield start - float(data.qpos[2])


def newton_drops():
    import newton
    import warp as wp

    with wp.ScopedDevice("cpu"):
        scene = newton.ModelBuilder(gravity=(0.0, 0.0, -G))
        ball = scene.add_body(xform=wp.transform(p=wp.vec3(0, 0, 1), q=wp.quat_identity()))
        scene.add_shape_sphere(ball, radius=0.05)
        model = scene.finalize(device="cpu")
        for count in STEPS:
            solver = newton.solvers.SolverXPBD(model, iterations=2)
            a, b = model.state(), model.state()
            drive = model.control()
            start = float(a.body_q.numpy()[0, 2])
            for _ in range(count):
                solver.step(a, b, drive, None, DURATION / count)
                a, b = b, a
            yield start - float(a.body_q.numpy()[0, 2])


def check(engine, directory=None):
    if engine in ("rerun", "mcap", "hugging-face", "foxglove"):
        return runpy.run_path(str(Path(__file__).with_name("data_probe.py")))["check"](
            engine, directory
        )
    if engine == "lerobot":
        import numpy as np
        from lerobot.inference import ObservationSnapshot

        snapshot = ObservationSnapshot({"x": np.ones(1)}, 0.0, "fixture")
        return {
            "status": "snapshot_created" if not snapshot.features["x"].flags.writeable else "failed"
        }
    test = {"newton": newton_drops, "mujoco": mujoco_drops}[engine]
    return evidence(engine, list(test()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "engine",
        choices=["newton", "mujoco", "lerobot", "mcap", "rerun", "foxglove", "hugging-face"],
    )
    parser.add_argument("--evidence", type=Path)
    args = parser.parse_args()
    print("BIRCH_PROBE " + json.dumps(check(args.engine, args.evidence), allow_nan=False))
