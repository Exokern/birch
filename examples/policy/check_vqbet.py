"""Run the published PushT transfer in simulation. Only load trusted local files."""

import argparse
import hashlib
import json
import runpy
from importlib.util import find_spec
from pathlib import Path
from time import perf_counter_ns

import numpy as np


def outline(pose):
    """Reconstruct the occupied T from its pose, independently of the success flag."""
    from shapely.geometry import Polygon

    x, y, r = pose
    corners = np.array(
        [[-60, 0], [60, 0], [60, 30], [15, 30], [15, 120], [-15, 120], [-15, 30], [-60, 30]]
    )
    c, s = np.cos(r), np.sin(r)
    return Polygon(corners @ np.array([[c, s], [-s, c]]) + [x, y])


def trusted(path, expected):
    data = path.read_bytes()
    if path.is_symlink() or hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(f"unexpected {path.name}")
    return data


def load(args):
    if args.hold:
        return None
    if args.native:
        from exokern_birch.candidates import Published, prepare

        return Published(prepare(args.native, "vqbet_pusht"), "vqbet_pusht", 2)
    if any(find_spec(k) for k in ("exokern_birch", "torchvision", "lerobot", "transformers")):
        raise ValueError("use the independent CPU environment")
    import torch

    torch.set_num_threads(2)
    spec = json.loads(trusted(args.bundle / "manifest.json", args.manifest_sha256))
    path = args.bundle / "deploy.py"
    trusted(path, spec["deploy_sha256"])
    return runpy.run_path(str(path))["Replay"](args.manifest_sha256)


def run(env, agent, seed, native):
    if agent is not None:
        agent.reset(seed)
    obs, info = env.reset(seed=seed)
    start = obs["agent_pos"].copy()
    target = outline(info["goal_pose"])
    peak = 0.0
    frames, commands = hashlib.sha256(), hashlib.sha256()
    durations = []
    clipped = 0
    for i in range(300):
        rgb, pos = obs["pixels"], obs["agent_pos"]
        frames.update(hashlib.sha256(rgb.tobytes() + pos.tobytes()).digest())
        t = perf_counter_ns()
        if agent is None:
            value = start
        elif native:
            value = agent(obs)
        else:
            value = agent.predict(i, pos.astype("float32"), {"observation.images.overview": rgb})
        durations.append((perf_counter_ns() - t) / 1e6)
        action = np.clip(value, env.action_space.low, env.action_space.high).astype("float32")
        if not env.action_space.contains(action):
            raise ValueError("invalid action")
        clipped += int(not np.array_equal(value, action))
        commands.update(action.tobytes())
        obs, _, done, limit, info = env.step(action)
        overlap = target.intersection(outline(info["block_pose"])).area / target.area
        if abs(overlap - info["coverage"]) > 1e-8 or not (
            bool(done) == bool(info["is_success"]) == (overlap > 0.95)
        ):
            raise ValueError("simulator and independent overlap disagree")
        peak = max(peak, float(overlap))
        if done or limit:
            break
    return {
        "seed": seed,
        "steps": i + 1,
        "peak": peak,
        "success": peak > 0.95,
        "clipped": clipped,
        "observations": frames.hexdigest(),
        "actions": commands.hexdigest(),
    }, durations


def compare_rows(reference, rows):
    """Keep trajectory mismatches visible even when every success flag agrees."""
    if [r["seed"] for r in reference] != [r["seed"] for r in rows]:
        raise ValueError("use the same ordered simulation seeds as the native reference")
    differences, outcomes = [], []
    for a, b in zip(reference, rows, strict=True):
        if a.keys() != b.keys():
            raise ValueError("use the same trial fields as the native reference")
        fields = sorted(k for k in b if a[k] != b[k])
        if fields:
            differences.append(
                {"seed": b["seed"], "fields": fields, "reference": {k: a[k] for k in fields}}
            )
        if "success" in fields:
            outcomes.append(b["seed"])
    return {"matched": not differences, "differences": differences, "changed_outcomes": outcomes}


def main():
    import gym_pusht  # noqa: F401
    import gymnasium as gym

    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--native", type=Path, metavar="WEIGHTS_DIR")
    source.add_argument("--bundle", type=Path)
    source.add_argument("--hold", action="store_true")
    parser.add_argument("--manifest-sha256")
    parser.add_argument("--compare", type=Path, metavar="NATIVE_JSON")
    parser.add_argument(
        "--seeds", type=int, nargs="+", default=[8929157 + 631 * i for i in range(36)]
    )
    args = parser.parse_args()
    if bool(args.bundle) != bool(args.manifest_sha256):
        parser.error("use --bundle and --manifest-sha256 together")
    if len(set(args.seeds)) != len(args.seeds):
        parser.error("use distinct seeds")
    if args.compare:
        ref = json.loads(args.compare.read_bytes())
        if ref["method"] != "native" or [r["seed"] for r in ref["rows"]] != args.seeds:
            parser.error("use a native report with the same ordered seeds")
    agent = load(args)
    times = []
    rows = []
    with gym.make(
        "gym_pusht/PushT-v0", obs_type="pixels_agent_pos", render_mode="rgb_array"
    ) as env:
        for seed in args.seeds:
            row, durations = run(env, agent, seed, bool(args.native))
            rows.append(row)
            times.extend(durations)
    result = {
        "method": "native" if args.native else "hold" if args.hold else "export",
        "successes": sum(row["success"] for row in rows),
        "steps": len(times),
        "rows": rows,
        "calls_over_100ms": sum(t > 100 for t in times),
        "max_ms": max(times),
    }
    if args.compare:
        result["comparison"] = compare_rows(ref["rows"], rows)
    print(json.dumps(result, indent=2, allow_nan=False))
    if args.compare and not result["comparison"]["matched"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
