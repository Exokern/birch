"""Optional closed-loop evaluation for the specific public PushT simulation task."""

import math
import os
from importlib.metadata import version

import numpy as np

from .skill.scripts.engineer import require


def success(coverage):
    if coverage is None:
        return None
    require(math.isfinite(coverage) and 0.0 <= coverage <= 1.000001, "invalid measured overlap")
    return bool(coverage > 0.95)


def predict(exp, obs):
    torch = exp.torch
    side = exp.config["side"]
    x0, xs = exp.normalizers["state"]
    y0, ys = exp.normalizers["action"]
    image = torch.from_numpy(obs["pixels"].copy()).permute(2, 0, 1).float()[None] / 255.0
    resized = torch.nn.functional.interpolate(
        image, size=(side, side), mode="bilinear", align_corners=False, antialias=True
    )
    state = torch.tensor((obs["agent_pos"] - x0) / xs, dtype=torch.float32)
    prediction = exp.model.predict_action_chunk(
        {"observation.state": state[None], exp.config["cameras"][0]: (resized - 0.5) * 2}
    )
    action = prediction[0, 0].numpy() * ys + y0
    require(np.all(np.isfinite(action)), "non-finite prediction")
    return action


def queued(forecast):
    """The small local ACT forecasts the next target. Hold on the first simulation tick."""
    pending = None

    def issue(obs):
        nonlocal pending
        current = obs["agent_pos"].copy() if pending is None else pending
        pending = forecast(obs)
        return current

    return issue


def trial(env, controller, seed, steps, record=None):
    obs, info = env.reset(seed=seed)
    initial = [*obs["agent_pos"].tolist(), *info["block_pose"].tolist()]
    hold = obs["agent_pos"].copy()
    hits = 0
    clipped = 0
    best = None
    first = None
    for i in range(steps):
        # Each step queries the latest simulated observation. No stored future state.
        action = controller(obs) if controller is not None else hold
        bounded = np.clip(action, env.action_space.low, env.action_space.high)
        clipped += int(not np.allclose(action, bounded))
        applied = bounded.astype("float32")
        if record is not None:
            record(i, obs, applied)
        obs, _, done, truncated, info = env.step(applied)
        coverage = info.get("coverage")
        require(success(coverage) is not None, "overlap is unavailable")
        require(success(coverage) == bool(info["is_success"]), "simulation success rule changed")
        hits += int(info["n_contacts"] > 0)
        best = max(float(coverage), best or 0.0)
        if i < 150:
            first = best
        if done or truncated:
            break
    return {
        "initial": initial,
        "steps": i + 1,
        "steps_with_contact": hits,
        "clipped": clipped,
        "best_coverage": best,
        "success": success(best),
        "best_by_150": first if i >= 149 or success(best) else None,
        "by_step_150": success(first) if i >= 149 or success(best) else None,
    }


def rollout(root, directory, *, seeds, steps):
    require(
        1 <= len(seeds) <= 128
        and len(set(seeds)) == len(seeds)
        and all(type(s) is int and 0 <= s < 2**31 for s in seeds),
        "use distinct simulator seeds",
    )
    require(type(steps) is int and 1 <= steps <= 300, "use 1 to 300 simulation steps")
    os.environ["SDL_VIDEODRIVER"] = "dummy"
    os.environ["SDL_AUDIODRIVER"] = "dummy"
    os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"
    try:
        import gym_pusht  # noqa: F401  Registers the packaged, local simulator.
        import gymnasium as gym
    except ImportError as exc:
        raise ValueError("install the pusht extra to test in the simulator") from exc
    from .act import restore

    exp, run = restore(root, directory)
    data = exp.data.report
    require(
        len(data["state_names"]) == len(data["action_names"]) == 2
        and data["fps"] == 10
        and exp.config["cameras"] in (["observation.image"], ["observation.images.overview"]),
        "requires PushT pixel, agent-position and 2D action conventions",
    )
    require(
        not set(exp.config["groups"].values()).intersection(f"pusht-seed-{s}" for s in seeds),
        "use fresh starts outside the demonstration set",
    )
    env = gym.make("gym_pusht/PushT-v0", obs_type="pixels_agent_pos", render_mode="rgb_array")
    results = []
    try:
        for seed in seeds:
            held = trial(env, None, seed, steps)
            act = trial(env, queued(lambda obs: predict(exp, obs)), seed, steps)
            require(
                held["initial"] == act["initial"], "simulator did not reproduce initial conditions"
            )
            results.append({"seed": seed, "hold": held, "act": act})
    finally:
        env.close()
    return {
        "basis": "simulation",
        "hardware": "unverified",
        "rule": "Peak block overlap strictly over 0.95",
        "gym_pusht": version("gym-pusht"),
        "checkpoint_sha256": run["checkpoint_sha256"],
        "steps_per_trial": steps,
        "forecast_delay_steps": 1,
        "pairs": results,
        "successes": {k: sum(r[k]["success"] for r in results) for k in ("act", "hold")},
    }
