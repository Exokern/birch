"""Compare a local ACT, its export and holding still on matched Gymnasium PushT starts."""

import argparse
import json
import os
from collections import deque
from importlib.metadata import version
from pathlib import Path

import numpy as np
from exokern_birch.robot_policy_deployment.scripts import edge, edge_runtime
from exokern_birch.skill.scripts.engineer import require

from exokern_birch.inference import runner_for
from exokern_birch.pusht import trial


def check(contract, seeds, steps, training):
    mappings = Path(__file__).resolve().parents[1] / "examples/policy"
    require(
        contract in [edge.read(mappings / f) for f in ("native-pusht.json", "pusht.json")],
        "expected a reviewed PushT mapping",
    )
    require(
        1 <= len(seeds) <= 128
        and len(set(seeds)) == len(seeds)
        and all(0 <= n < 2**31 for n in seeds)
        and 1 <= steps <= 300,
        "invalid simulation budget",
    )
    require(
        not set(training).intersection(f"pusht-seed-{n}" for n in seeds),
        "use fresh starts outside the training groups",
    )


def queued(forecast, length):
    queue = deque()
    tick = 0

    def step(obs):
        nonlocal tick
        if not queue:
            block = np.asarray(forecast(obs, tick))
            require(block.shape == (length, 2) and np.isfinite(block).all(), "invalid actions")
            queue.extend(block)
        tick += 1
        return queue.popleft()

    return step


def compare(args):
    os.environ.update(
        HF_HUB_OFFLINE="1",
        HF_DATASETS_OFFLINE="1",
        HF_HUB_DISABLE_TELEMETRY="1",
        SDL_VIDEODRIVER="dummy",
        SDL_AUDIODRIVER="dummy",
        PYGAME_HIDE_SUPPORT_PROMPT="1",
    )
    doc = edge_runtime.verify(args.bundle, args.expected)
    c = doc["contract"]
    trained = edge.read(args.train_groups) if args.train_groups else {}
    require(
        isinstance(trained, dict) and all(isinstance(x, str) and x for x in trained.values()),
        "invalid train group file",
    )
    check(c, args.seeds, args.steps, trained.values())
    info = edge.inspect(args.checkpoint)
    require(
        info["status"] == "layout_present" and info["source_sha256"] == doc["source_sha256"],
        "checkpoint differs",
    )
    import gym_pusht  # noqa: F401
    import gymnasium as gym
    import torch
    from lerobot.inference import ObservationSnapshot

    torch.set_num_threads(2)
    torch.manual_seed(0)
    runner = runner_for(args.checkpoint, c, "cpu")
    session, ort_version = edge_runtime.cpu_session(args.bundle, doc, 2, args.optimization)
    image, camera = next(iter(c["images"].items()))

    def reference(obs, tick):
        snapshot = ObservationSnapshot(
            {image: obs["pixels"].copy(), "observation.state": obs["agent_pos"].astype(np.float32)},
            tick / c["fps"],
            "Push the T-shaped block onto the target",
            observation_id=str(tick),
        )
        return runner.predict(snapshot).canonical_actions

    def candidate(obs, _):
        values = {camera: obs["pixels"], "observation.state": obs["agent_pos"].astype(np.float32)}
        return edge_runtime.predict(session, doc, values)[0]

    env = gym.make("gym_pusht/PushT-v0", obs_type="pixels_agent_pos", render_mode="rgb_array")
    methods = {"hold": None, "native": reference, "converted": candidate}
    results = []
    try:
        for seed in args.seeds:
            row = {"seed": seed}
            runner.reset()
            for name, model in methods.items():
                control = queued(model, c["steps"]) if model else None
                row[name] = trial(env, control, seed, args.steps)
                require(row["hold"]["initial"] == row[name]["initial"], "unmatched initial state")
            results.append(row)
    finally:
        env.close()
    return {
        "basis": "simulation",
        "hardware": "unverified",
        "authority": "none",
        "source_sha256": info["source_sha256"],
        "artifact_sha256": args.expected,
        "training_group_check": "supplied IDs only" if trained else "unverified",
        "versions": {
            **{n: version(n) for n in ("gym-pusht", "lerobot", "torch")},
            "onnxruntime": ort_version,
        },
        "optimization": args.optimization,
        "budget": args.steps,
        "chunk_length": c["steps"],
        "successes": {k: sum(r[k]["success"] for r in results) for k in methods},
        "trials": results,
        "scope": "Each policy consumes its entire chunk then observes again. Compare task outcomes here. Compare individual actions on identical saved inputs separately.",
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("checkpoint", type=Path)
    p.add_argument("bundle", type=Path)
    p.add_argument("--expected", required=True)
    p.add_argument("--train-groups", type=Path, help="original training IDs, if known")
    p.add_argument("--seeds", nargs="+", required=True, type=int)
    p.add_argument("--steps", default=300, type=int)
    p.add_argument("--optimization", default="default", choices=("default", "disabled"))
    args = p.parse_args()
    try:
        print(json.dumps(compare(args), allow_nan=False, indent=2))
    except (OSError, KeyError, TypeError, ImportError, RuntimeError, ValueError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
