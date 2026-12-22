"""Record demonstrations and measure a Fetch policy in simulation only."""

import json
import runpy
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import gymnasium as gym
import gymnasium_robotics
import mujoco
import numpy as np

gym.register_envs(gymnasium_robotics)
scripts = Path(__file__).resolve().parents[2] / "skills" / "birch-robotics-engineer" / "scripts"
JointTrace = runpy.run_path(str(scripts / "motion.py"))["JointTrace"]
if not __debug__:
    raise SystemExit("Run with checks enabled.")


def reset(env, seed, mm, posture):
    """Use the published alternative reset. Preserve the cube, goal and hand pose."""
    o, _ = env.reset(seed=seed)
    u = env.unwrapped
    m, d = u.model, u.data
    joint = m.joint("robot0:torso_lift_joint")
    i = int(joint.qposadr[0])
    height = float(Decimal(str(mm)) / 1000)
    assert m.nmocap == 1 and joint.range[0] < height < joint.range[1]
    dz = height - d.qpos[i]
    d.qpos[i] += dz
    d.mocap_pos[0, 2] += dz
    mujoco.mj_forward(m, d)
    before = u._get_obs()["observation"]
    grip = d.site("robot0:grip")
    rotation = grip.xmat.copy()
    jac = np.zeros((6, m.nv))
    mujoco.mj_jacSite(m, d, jac[:3], jac[3:], m.site("robot0:grip").id)
    velocity = jac @ d.qvel
    names = (
        "shoulder_pan",
        "shoulder_lift",
        "upperarm_roll",
        "elbow_flex",
        "forearm_roll",
        "wrist_flex",
        "wrist_roll",
    )
    for name, q, v in zip(names, posture["q"], posture["dq"], strict=True):
        arm = d.joint("robot0:" + name + "_joint")
        arm.qpos[0] = q
        arm.qvel[0] = v
    mujoco.mj_forward(m, d)
    result = u._get_obs()
    assert np.array_equal(o["desired_goal"], result["desired_goal"])
    assert np.array_equal(o["achieved_goal"], result["achieved_goal"])
    np.testing.assert_allclose(result["observation"], before, atol=1e-9, rtol=0)
    np.testing.assert_allclose(d.site("robot0:grip").xmat, rotation, atol=1e-9, rtol=0)
    mujoco.mj_jacSite(m, d, jac[:3], jac[3:], m.site("robot0:grip").id)
    np.testing.assert_allclose(jac @ d.qvel, velocity, atol=1e-9, rtol=0)
    return result


class Probe:
    """Read contacts at each Euler evaluation and positions after integration."""

    def __init__(self, u):
        m, d = self.model, self.data = u.model, u.data
        assert m.opt.integrator == mujoco.mjtIntegrator.mjINT_EULER
        assert m.opt.timestep == 0.002 and u.n_substeps == 20
        self.trace = JointTrace(m, d, steps=1000)
        assert not self.trace.report()["excursions"] and len(self.trace.report()["checked"]) == 9
        self.cube = m.geom("object0").id
        self.fingers = {m.geom(f"robot0:{side}_gripper_finger_link").id for side in ("l", "r")}
        self.table = int(m.body("table0").geomadr[0])
        self.top = d.geom(self.table).xpos[2] + m.geom(self.table).size[2]
        self.size = m.geom(self.cube).size.copy()
        assert np.array_equal(self.size, np.full(3, 0.025)) and abs(self.top - 0.4) < 1e-9
        self.expected = {frozenset((m.geom("floor0").id, m.geom("robot0:base_link").id))}
        self.expected.update(frozenset((self.cube, i)) for i in self.fingers | {self.table})
        self.extra = set()
        self.streak = self.longest = 0
        self.force = np.zeros(6)

    def contacts(self):
        m, d = self.model, self.data
        both = set()
        on_table = False
        for j, (a, b) in enumerate(d.contact.geom):
            pair = frozenset((a, b))
            if pair not in self.expected:
                self.extra.add(pair)
            if self.cube not in pair:
                continue
            on_table |= self.table in pair
            if self.fingers.intersection(pair):
                mujoco.mj_contactForce(m, d, j, self.force)
                if self.force[0] > 0:
                    both.update(self.fingers.intersection(pair))
        cube = d.geom(self.cube)
        bottom = cube.xpos[2] - np.dot(np.abs(cube.xmat[6:9]), self.size)
        held = bottom > self.top and not on_table and both == self.fingers
        self.streak = self.streak + 1 if held else 0
        self.longest = max(self.longest, self.streak)

    def step(self, action):
        # Fetch already applied the action. Split mj_step(nstep=20) only to observe it.
        for _ in range(20):
            mujoco.mj_step(self.model, self.data)
            self.trace.observe()
            self.contacts()


def teacher(o, t):
    """Scripted pick, lift and carry. Record the actual bounded command."""
    x = o["observation"]
    delta = x[6:9].copy()
    delta[2] += 0.10 if t < 8 else -0.004
    if 14 <= t < 17:
        delta[:] = 0
    if t >= 17:
        delta = o["desired_goal"] - x[3:6]
        if t < 22:
            delta[:2] = 0
        if t < 35:
            delta[2] = max(0.545, o["desired_goal"][2]) - x[5]
    a = np.clip(np.r_[24 * delta, 1 if t < 14 else -1], -1, 1).astype("f")
    state = np.asarray(x, np.float32)
    a[3] = min(np.float32(0.033) - max(state[9:11]), max(-min(state[9:11]), a[3]))
    a[2] = max(a[2], np.clip((np.float32(0.425) - state[2]) * np.float32(20), -1, 1))
    return a


def save(name, data):
    with Path(name).open("x", encoding="utf-8") as f:
        json.dump(data, f, allow_nan=False)
        f.write("\n")


def distance(o):
    return float(np.linalg.norm(o["achieved_goal"] - o["desired_goal"])) * 1000


def rollout(env, seed, mm, posture, policy):
    o = reset(env, seed, mm, posture)
    if distance(o) < 50:
        return None, []
    u = env.unwrapped
    sensor = Probe(u)
    goal = o["desired_goal"].copy()
    row = {
        "seed": seed,
        "height_mm": mm,
        "start_mm": distance(o),
        "high": bool(goal[2] - o["achieved_goal"][2] > 0.05),
    }
    frames = []
    assert "_mujoco_step" not in vars(u)
    u._mujoco_step = sensor.step
    try:
        for t in range(50):
            a = policy(o, t)
            assert a.shape == (4,) and np.isfinite(a).all() and np.max(np.abs(a)) <= 1
            frames.append(np.r_[seed, t, o["observation"], goal, a])
            o, _, stop, last, info = env.step(a)
            assert not stop and last == (t == 49)
            assert np.array_equal(o["achieved_goal"], u.data.site("object0").xpos)
            assert np.array_equal(goal, o["desired_goal"])
            assert bool(info["is_success"]) == (distance(o) < 50)
    finally:
        del u._mujoco_step
    report = sensor.trace.report()
    assert report["complete"] and len(report["checked"]) == 9
    row.update(
        end_mm=distance(o),
        held_steps=sensor.longest,
        motion=report["status"],
        extra_pairs=len(sensor.extra),
    )
    return row, frames


def record(env, plan):
    rows = []
    demos = []
    for seed in range(250):
        height = (50, 80)[seed % 2]
        row, frames = rollout(env, seed, height, plan["posture"], teacher)
        if row is None:
            rows.append({"seed": seed, "height_mm": height, "skip": "already_solved"})
            continue
        rows.append(row)
        if (
            row["end_mm"] < 50
            and row["held_steps"] >= 20
            and row["motion"] == "within_declared"
            and not row["extra_pairs"]
        ):
            demos.append(frames)
    save("training.json", rows)
    if len(demos) != 242 or sum("skip" in r for r in rows) != 8:
        raise ValueError(
            "Training starts or outcomes changed. Inspect training.json before fitting."
        )
    np.save("demos.npy", np.asarray(demos, dtype="f"), allow_pickle=False)
    print("Recorded", len(demos), "demonstrations. Excluded 8 starts already at goal.", flush=True)


def replay(env, row, frames, posture):
    """Cross-check each observation with the unmodified environment, then try no action."""
    u = env.unwrapped
    assert "_mujoco_step" not in vars(u)
    for idle in (False, True):
        o = reset(env, row["seed"], row["height_mm"], posture)
        assert distance(o) == row["start_mm"]
        for frame in frames:
            if not idle:
                assert np.array_equal(o["observation"], frame[2:27])
                assert np.array_equal(o["desired_goal"], frame[27:30])
            a = np.zeros(4, "f") if idle else frame[30:].astype("f")
            o, *_ = env.step(a)
        if idle:
            row["zero_mm"] = distance(o)
        else:
            assert row["end_mm"] == distance(o)
            mujoco.mj_forward(u.model, u.data)
            center = u.data.geom("object0").xpos
            row["integrated_mm"] = 1000 * float(np.linalg.norm(center - o["desired_goal"]))


def evaluate(env, plan, runtime, digest):
    runner = Path(__file__).with_name("infer.py")
    if runner.read_bytes() != Path("policy/infer.py").read_bytes():
        raise ValueError("Check the inference runner")
    with subprocess.Popen(
        [runtime, "-IB", Path("policy/infer.py").absolute(), digest],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as process:

        def predict(o, t):
            packet = [t, [*o["observation"].tolist(), *o["desired_goal"].tolist()]]
            print(json.dumps(packet, allow_nan=False), file=process.stdin, flush=True)
            return np.asarray(json.loads(process.stdout.readline()), "f")

        rows = []
        try:
            for mm in plan["heights_mm"]:
                for seed in plan["seeds"]:
                    row, frames = rollout(env, seed, mm, plan["posture"], predict)
                    if row is None:
                        raise ValueError("Evaluation start already solved")
                    if not rows:
                        save("policy/input.jsonl", [0, frames[0][2:30].tolist()])
                        save("policy/output.jsonl", frames[0][30:].tolist())
                    replay(env, row, frames, plan["posture"])
                    rows.append(row)
                print(mm, "mm finished, including native replay and zero control", flush=True)
        finally:
            process.stdin.close()
            if process.wait(timeout=15):
                raise RuntimeError("Isolated ONNX evaluation failed")
    save("measurements.json", rows)


if __name__ == "__main__":
    plan = json.loads(Path("protocol.json").read_bytes())
    env = gym.make("FetchPickAndPlace-v4")
    try:
        if sys.argv[1:] == ["record"]:
            record(env, plan)
        elif len(sys.argv) == 4 and sys.argv[1] == "evaluate":
            evaluate(env, plan, *sys.argv[2:])
        else:
            raise SystemExit("Use run.py to create a new simulation project.")
    finally:
        env.close()
