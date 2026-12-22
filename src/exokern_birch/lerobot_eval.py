"""Check a local LeRobot PushT evaluation by replaying its numeric recordings on CPU."""

import math
from hashlib import sha256
from importlib.metadata import version

import numpy as np

from .candidates import replay_environment
from .dataset import read_numeric
from .native import local_info
from .pusht import success, trial
from .skill.scripts.engineer import read_json, require

TASK = "PushT-v0"


def number(value):
    return type(value) in (float, int) and 0 <= value <= 300


def episodes(report):
    """Resolve one native task. Check counts before loading any simulation or Parquet files."""
    tasks = report["per_task"]
    require(
        isinstance(tasks, list) and len(tasks) == 1 and set(report["per_group"]) == {TASK},
        "expected one PushT-v0 task",
    )
    task = tasks[0]
    require(
        task["task_group"] == TASK and type(task["task_id"]) is int and task["task_id"] == 0,
        "expected PushT-v0 task 0",
    )
    metrics = task["metrics"]
    rows = metrics["per_episode"]
    require(isinstance(rows, list) and 1 <= len(rows) <= 128, "expected 1 to 128 episodes")
    for i, row in enumerate(rows):
        require(
            type(row["episode_ix"]) is int
            and row["episode_ix"] == i
            and type(row["seed"]) is int
            and 0 <= row["seed"] < 2**31
            and type(row["success"]) is bool
            and number(row["sum_reward"])
            and number(row["max_reward"])
            and row["max_reward"] <= 1,
            "invalid episode order, seed or metrics",
        )
    count = len(rows)
    require(len({r["seed"] for r in rows}) == count, "duplicate seed")
    hits = sum(row["success"] for row in rows)
    group = report["per_group"][TASK]
    for key, field in (
        ("successes", "success"),
        ("sum_rewards", "sum_reward"),
        ("max_rewards", "max_reward"),
    ):
        values = metrics[key]
        require(
            isinstance(values, list)
            and len(values) == count
            and all(
                type(value) is type(row[field]) and value == row[field]
                for value, row in zip(values, rows, strict=True)
            ),
            f"{key} differ from per-episode metrics",
        )
        if field != "success":
            for summary in (group, report["overall"]):
                avg = summary["avg_" + field]
                require(
                    number(avg) and math.isclose(avg, sum(values) / count),
                    f"inconsistent average {field}",
                )
    for summary in (task, group, report["overall"]):
        require(
            type(summary["n_episodes"]) is int
            and summary["n_episodes"] == count
            and type(summary["n_success"]) is int
            and summary["n_success"] == hits
            and number(summary["pc_success"])
            and math.isclose(summary["pc_success"], 100 * hits / count),
            "inconsistent success totals",
        )
    return rows


def workers(folder, count):
    """LeRobot writes either one dataset or one dataset per vector environment."""
    base = folder / "recordings"
    top = base / (TASK + "_0")
    require(
        not base.is_symlink() and not top.is_symlink() and top.is_dir(),
        "missing local recordings, evaluate with --eval.recording=true",
    )
    found = set(top.glob("env_*"))
    if not found:
        require((top / "meta").is_dir(), "missing recording metadata")
        return [top]
    require(
        len(found) <= count and not (top / "meta").exists() and not (top / "data").exists(),
        "mixed recording layout",
    )
    ordered = [top / f"env_{i}" for i in range(len(found))]
    require(set(ordered) == found, "expected consecutive env_0, env_1, ... recording layout")
    require(
        all(p.is_dir() and not p.is_symlink() for p in ordered),
        "invalid recording directory or link",
    )
    return ordered


def outline(pose):
    """Reconstruct the T from its pose, independently of the simulator's status flag."""
    from shapely.geometry import Polygon

    x, y, angle = pose
    corners = np.array(
        [[-60, 0], [60, 0], [60, 30], [15, 30], [15, 120], [-15, 120], [-15, 30], [-60, 30]]
    )
    c, s = np.cos(angle), np.sin(angle)
    return Polygon(corners @ np.array([[c, s], [-s, c]]) + [x, y])


def replay(env, row, take, hold):
    seed = row["seed"]
    obs, start = env.reset(seed=seed)
    goal = outline(start["goal_pose"])
    require(
        hold["initial"] == [*obs["agent_pos"], *start["block_pose"]],
        f"reset differs for seed {seed}",
    )
    initial = goal.intersection(outline(start["block_pose"])).area / goal.area
    length = len(take.action)
    require(1 <= length <= 300, f"unexpected duration for seed {seed}")
    signals = take.outcomes
    rewards = []
    peak = 0.0
    outside = 0
    for i, (state, action) in enumerate(zip(take.state, take.action, strict=True)):
        at = f"seed {seed}, frame {i}"
        require(
            np.array_equal(state, np.asarray(obs["agent_pos"], dtype="f")), f"state differs at {at}"
        )
        raw = action.astype("float32")
        require(np.array_equal(raw, action), f"expected float32 targets at {at}")
        # LeRobot passes these values straight through. Clipping would change the recorded trial.
        outside += int(not env.action_space.contains(raw))
        obs, reward, done, cutoff, info = env.step(raw)
        coverage = goal.intersection(outline(info["block_pose"])).area / goal.area
        passed = success(coverage)
        terminal = bool(done or cutoff)
        require(
            abs(info["coverage"] - coverage) < 1e-8
            and passed == done == info["is_success"] == signals["next.success"][i],
            f"geometric outcome differs at {at}",
        )
        require(
            terminal == signals["next.done"][i] == (i == length - 1), f"episode end differs at {at}"
        )
        require(np.float32(reward) == signals["next.reward"][i], f"reward differs at {at}")
        peak = max(peak, float(coverage))
        rewards.append(float(np.float32(reward)))
    # LeRobot sums float32 rewards. The order of additions differs from Python's sum.
    require(
        success(peak) == row["success"]
        and max(rewards) == row["max_reward"]
        and math.isclose(sum(rewards), row["sum_reward"], rel_tol=1e-6, abs_tol=1e-6),
        f"evaluated result differs for seed {seed}",
    )
    return {
        "seed": seed,
        "steps": length,
        "initial_coverage": float(initial),
        "best_coverage": peak,
        "peak_reward": max(rewards),
        "success": success(peak),
        "outside_action_space": outside,
    }


def check_run(env, rows, directories, hold, digest):
    by_seed = {}
    sources = []
    for i, directory in enumerate(directories):
        # The final batch may have fewer active workers. Never zip sorted filenames to rows.
        subset = rows[i :: len(directories)]
        local_info(directory)
        data = read_numeric(directory, max_rows=len(subset) * 300, outcomes=True)
        require(len(data.takes) == len(subset), "unexpected recording count for worker")
        require(
            data.report["fps"] == 10
            and len(data.report["state_names"]) == len(data.report["action_names"]) == 2,
            "expected PushT at 10 Hz with 2D positions and targets",
        )
        sources.append(data.report["source_sha256"])
        for row, take in zip(subset, data.takes, strict=True):
            seed = row["seed"]
            by_seed[seed] = replay(env, row, take, hold[seed])
    trials = [by_seed[r["seed"]] for r in rows]
    return {
        "report_sha256": digest,
        "numeric_sha256": sources,
        "verified_steps": sum(r["steps"] for r in trials),
        "outside_action_space": sum(r["outside_action_space"] for r in trials),
        "successes": sum(r["success"] for r in trials),
        "false_positives_if_reward_above_0_95": sum(
            r["peak_reward"] > 0.95 and not r["success"] for r in trials
        ),
        "by_step_150": sum(r["success"] and r["steps"] <= 150 for r in trials),
        "trials": trials,
    }


def verify_evaluations(folders):
    """Check one or more native evaluations in argument order. Never load a checkpoint."""
    require(
        1 <= len(folders) <= 16 and len({d.resolve() for d in folders}) == len(folders),
        "supply 1 to 16 different evaluation directories",
    )
    plans = []
    seeds = None
    for folder in folders:
        path = folder / "eval_info.json"
        require(
            not folder.is_symlink()
            and not path.is_symlink()
            and path.is_file()
            and path.stat().st_size <= 2_000_000,
            "expected a completed local lerobot-eval directory with eval_info.json",
        )
        raw = path.read_bytes()
        rows = episodes(read_json(raw))
        current = [row["seed"] for row in rows]
        require(seeds is None or seeds == current, "compare the same seeds in the same order")
        seeds = current
        plans.append((rows, sha256(raw).hexdigest()))
    layouts = [workers(folder, len(seeds)) for folder in folders]
    env = replay_environment(pixels=False)
    try:
        require(
            env.unwrapped.control_hz == 10 and env.spec.max_episode_steps == 300,
            "expected PushT at 10 Hz for up to 300 steps",
        )
        hold = {seed: trial(env, None, seed, 300) for seed in seeds}
        runs = [
            check_run(env, rows, dirs, hold, digest)
            for (rows, digest), dirs in zip(plans, layouts, strict=True)
        ]
    finally:
        env.close()
    return {
        "basis": "simulation",
        "hardware": "unverified",
        "scope": "Numeric PushT replay in argument order. Video, policy identity and training independence are unverified.",
        "versions": {
            k: version(k)
            for k in ("gym-pusht", "gymnasium", "numpy", "pymunk", "pyarrow", "shapely")
        },
        "seeds": seeds,
        "initially_solved": [
            r["seed"] for r in runs[0]["trials"] if success(r["initial_coverage"])
        ],
        "hold_successes": sum(r["success"] for r in hold.values()),
        "hold_successful_seeds": [seed for seed in seeds if hold[seed]["success"]],
        "runs": runs,
    }
