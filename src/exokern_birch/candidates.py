"""Compare pinned external PushT policies with matching resets and retain the observations."""

import os
import sys
import time
import urllib.request
from contextlib import redirect_stdout
from importlib.metadata import version
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image

from .export import output_folder
from .pusht import success, trial
from .skill.scripts.engineer import read_json, require
from .skill.scripts.project import append, initialize
from .station import Station, file_hash
from .streams import Capture, Profile, Sample, capture_info, samples

CATALOG = Path(__file__).resolve().parent / "assets" / "pusht.json"
DEFAULT = ("act_pusht", "vqbet_pusht")
POLICIES = (*DEFAULT, "diffusion_pusht")


def prepare(root, key, fetch=False):
    catalog = read_json(CATALOG.read_bytes())
    require(key in catalog, "unknown policy")
    spec = catalog[key]
    target = root / key

    def verify(folder):
        for name, (sha, size) in spec["files"].items():
            path = folder / name
            require(
                path.is_file()
                and not path.is_symlink()
                and path.stat().st_size == size
                and file_hash(path) == sha,
                f"incomplete or changed policy file {name}",
            )

    require(not target.is_symlink() and not root.is_symlink(), "use a local model directory")
    if not target.exists():
        require(
            fetch,
            "weights not found, provide verified files or opt into the public downloads with --fetch",
        )
        root.mkdir(mode=0o700, exist_ok=True)
        with output_folder(target) as stage:
            stage.mkdir()
            for name, (_, size) in spec["files"].items():
                url = f"https://huggingface.co/{spec['id']}/resolve/{spec['revision']}/{name}"
                with (
                    urllib.request.urlopen(url, timeout=45) as src,
                    (stage / name).open("xb") as out,
                ):
                    require(src.geturl().startswith("https://"), "expected HTTPS")
                    while block := src.read(1024 * 1024):
                        require(out.tell() + len(block) <= size, "unexpected download size")
                        out.write(block)
            verify(stage)
    verify(target)
    return target


class Published:
    """Use local audited LeRobot classes with the publishers' preprocessing and weights."""

    def __init__(self, path, key, threads):
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
        try:
            import torch
            from lerobot.configs.policies import PreTrainedConfig
            from lerobot.policies.act.modeling_act import ACTPolicy
            from lerobot.policies.factory import make_pre_post_processors
            from lerobot.policies.vqbet.modeling_vqbet import VQBeTPolicy
            from safetensors.torch import load_file
        except ImportError as exc:
            raise ValueError("install the pusht extra with Python 3.12+") from exc
        self.torch = torch
        torch.set_num_threads(threads)
        torch.manual_seed(0)
        cfg = PreTrainedConfig.from_pretrained(path, local_files_only=True, trust_remote_code=False)
        cfg.pretrained_backbone_weights = None
        cfg.device = "cpu"
        cfg.push_to_hub = False
        if key == "diffusion_pusht":
            try:
                import diffusers  # noqa: F401
                from lerobot.policies.diffusion.modeling_diffusion import DiffusionPolicy
            except ImportError as exc:
                raise ValueError("install the optional diffusion extra to use this policy") from exc
            cls = DiffusionPolicy
        else:
            cls = {"act_pusht": ACTPolicy, "vqbet_pusht": VQBeTPolicy}[key]
        with redirect_stdout(sys.stderr):
            self.model = cls(cfg)
        self.model.load_state_dict(load_file(path / "model.safetensors"), strict=True)
        self.model.eval()
        self.before, self.after = make_pre_post_processors(
            cfg,
            pretrained_path=path,
            preprocessor_overrides={"device_processor": {"device": "cpu"}},
            trust_remote_code=False,
        )

    def reset(self, seed):
        self.torch.manual_seed(seed)
        self.model.reset()

    def __call__(self, obs):
        torch = self.torch
        frame = torch.from_numpy(obs["pixels"].copy()).permute(2, 0, 1).float()[None] / 255.0
        pos = torch.from_numpy(obs["agent_pos"].copy()).float()[None]
        batch = self.before({"observation.image": frame, "observation.state": pos})
        out = self.after(self.model.select_action(batch))[0].detach().cpu().numpy()
        require(out.shape == (2,) and np.all(np.isfinite(out)), "unexpected policy output")
        return out


def reporter(sink):
    def write(index, obs, action):
        stamp = index * 100000000
        buf = BytesIO()
        Image.fromarray(obs["pixels"]).save(buf, format="PNG")
        sink.append(Sample("state", stamp, tuple(map(float, obs["agent_pos"]))))
        sink.append(Sample("action", stamp, tuple(map(float, action))))
        sink.append(Sample("camera.overview", stamp, buf.getvalue()))

    return write


def recording_profile(purpose):
    xy = {"names": ["x", "y"], "units": ["px", "px"], "hz": 10}
    return Profile(
        robot="PushT · Gymnasium",
        task="Push the T block onto its target",
        method="simulation",
        state=xy,
        action=xy,
        action_kind="command",
        cameras={"overview": {"width": 96, "height": 96, "hz": 10}},
        clock="shared",
        sync_ms=1,
        min_duration_s=0.1,
        limit_s=31,
        purpose=purpose,
    )


def timed_trial(env, policy, seed, steps, record):
    durations = []

    def predict(obs):
        start = time.perf_counter_ns()
        output = policy(obs)
        durations.append((time.perf_counter_ns() - start) / 1e6)
        return output

    result = trial(env, predict if policy else None, seed, steps, record)
    if durations:
        result["inference_ms"] = {
            "median": float(np.median(durations)),
            "max": max(durations),
            "over_100ms": sum(v > 100.0 for v in durations),
        }
    return result


# The pinned ACT checkpoint forecasts 100 actions. Vary only when to reobserve.
ACT_CHUNK = 100


def act_variant(keys, purpose, steps, execute):
    if execute is None:
        return None
    require(
        type(execute) is int
        and 1 <= execute < min(ACT_CHUNK, steps)
        and "act_pusht" in keys
        and purpose == "evaluation",
        "ACT comparison needs act_pusht, evaluation and a prefix shorter than the chunk and trial",
    )
    return f"act_pusht_first_{execute}"


def compare(
    root,
    destination,
    *,
    seeds,
    steps,
    fetch=False,
    threads=2,
    purpose="evaluation",
    policies=DEFAULT,
    act_execute=None,
):
    keys = list(policies)
    require(
        keys and all(k in POLICIES for k in keys) and len(keys) == len(set(keys)),
        "select distinct supported policies",
    )
    profile = recording_profile(purpose)
    require(
        1 <= len(seeds) <= 128
        and len(set(seeds)) == len(seeds)
        and all(type(s) is int and 0 <= s < 2**31 for s in seeds),
        "use distinct simulator seeds",
    )
    require(2 <= steps <= 300 and 1 <= threads <= 16, "use 2 to 300 steps and up to 16 threads")
    variant = act_variant(keys, purpose, steps, act_execute)
    require(not destination.exists(), "output already exists")
    os.environ.update(
        SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy", PYGAME_HIDE_SUPPORT_PROMPT="1"
    )
    try:
        import gym_pusht  # noqa: F401
        import gymnasium as gym
    except ImportError as exc:
        raise ValueError("install the pusht extra with Python 3.12+") from exc
    if "diffusion_pusht" in keys:
        try:
            import diffusers  # noqa: F401
        except ImportError as exc:
            raise ValueError("install the optional diffusion extra for this comparison") from exc
    verify = {k: prepare(root, k, fetch) for k in keys}
    policies = {"hold": None, **{k: Published(verify[k], k, threads) for k in keys}}
    if variant:
        cfg = policies["act_pusht"].model.config
        require(
            cfg.chunk_size == cfg.n_action_steps == ACT_CHUNK
            and cfg.temporal_ensemble_coeff is None,
            "pinned ACT chunk or execution settings changed",
        )
        policies[variant] = policies["act_pusht"]
    results = []
    with output_folder(destination) as stage:
        stage.mkdir()
        append(stage / "profile.json", profile.model_dump())
        env = gym.make("gym_pusht/PushT-v0", obs_type="pixels_agent_pos", render_mode="rgb_array")
        try:
            for seed in seeds:
                row = {"seed": seed}
                for key, policy in policies.items():
                    if variant and key in ("act_pusht", variant):
                        # reset() rebuilds LeRobot's queue using this execution horizon.
                        policy.model.config.n_action_steps = (
                            act_execute if key == variant else ACT_CHUNK
                        )
                    if policy:
                        policy.reset(seed)
                    origin = {
                        "origin": "simulation",
                        "source_id": f"pusht-seed-{seed}",
                        "policy": key,
                    }
                    with Capture(stage / f"{seed}-{key}.mcap", profile, provenance=origin) as sink:
                        row[key] = timed_trial(env, policy, seed, steps, reporter(sink))
                    row[key]["capture_sha256"] = file_hash(stage / f"{seed}-{key}.mcap")
                    require(
                        row["hold"]["initial"] == row[key]["initial"], "initial conditions changed"
                    )
                results.append(row)
        finally:
            env.close()
        versions = ["gym-pusht", "lerobot", "torch", "pymunk", "numpy"]
        if "diffusion_pusht" in keys:
            versions.append("diffusers")
        catalog = read_json(CATALOG.read_bytes())
        report = {
            "basis": "simulation",
            "hardware": "unverified",
            "rule": "Peak block overlap strictly over 0.95",
            "versions": {p: version(p) for p in versions},
            "cpu_threads": threads,
            "purpose": purpose,
            "catalog": {key: catalog[key] for key in keys},
            "steps": steps,
            "trials": results,
            "successes": {k: sum(r[k]["success"] for r in results) for k in policies},
        }
        if variant:
            report["act_execute"] = act_execute
        append(stage / "results.json", report)
    return report


def verify_outcome(measured, record):
    # Geometry libraries can differ in the last digit. The decision itself must agree exactly.
    for field in ("initial", "steps", "steps_with_contact", "success", "by_step_150"):
        require(measured[field] == record[field], f"outcome differs during replay ({field})")
    actual, expected = measured["best_coverage"], record["best_coverage"]
    require(
        success(expected) is record["success"]
        and success(actual) is measured["success"]
        and abs(actual - expected) <= 1e-12,
        "coverage differs during replay",
    )


def verify_actions(env, path, profile, seed, budget, record, station=None):
    """Reset a new simulator and check every observation against the recorded commands."""
    source = iter(samples(path, profile))
    tick = 0

    def action(obs):
        nonlocal tick
        expected = ("state", "action", "camera.overview")
        group = [next(source, None) for _ in expected]
        require(
            all(
                s and s.stream == key and s.t_ns == tick * 100000000
                for key, s in zip(expected, group)
            ),
            "unexpected observation order during replay",
        )
        state, target, image = group
        require(np.array_equal(state.data, obs["agent_pos"]), "state differs during replay")
        with Image.open(BytesIO(image.data), formats=("PNG",)) as frame:
            require(
                np.array_equal(np.asarray(frame), obs["pixels"]),
                "observation differs during replay",
            )
        if station is not None:
            for item in group:
                station.ingest(item)
        tick += 1
        return np.array(target.data, dtype=np.float32)

    result = trial(env, action, seed, budget)
    require(
        next(source, None) is None and result["clipped"] == 0,
        "unexpected trailing or clipped commands",
    )
    verify_outcome(result, record)
    return result


def replay_environment(*, pixels=True):
    os.environ.update(
        SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy", PYGAME_HIDE_SUPPORT_PROMPT="1"
    )
    try:
        import gym_pusht  # noqa: F401
        import gymnasium as gym
    except ImportError as exc:
        hint = "the pusht extra" if pixels else "the pusht-replay group from the locked checkout"
        raise ValueError(f"install {hint} for simulator replay") from exc
    observations = "pixels_agent_pos" if pixels else "environment_state_agent_pos"
    return gym.make("gym_pusht/PushT-v0", obs_type=observations, render_mode="rgb_array")


def verify_runs(folders):
    """Replay matched simulation batches without loading the policy or using the network."""
    require(1 <= len(folders) <= 128, "supply one or more compatible comparison directories")
    env = replay_environment()
    runs = {}
    catalog = read_json(CATALOG.read_bytes())
    shared = None
    checked = steps = 0
    try:
        for folder in folders:
            source = folder / "results.json"
            require(
                source.is_file() and not source.is_symlink() and source.stat().st_size <= 2_000_000,
                "expected local results from compare-pusht",
            )
            report = read_json(source.read_bytes())
            budget = report["steps"]
            purpose = report["purpose"]
            require(
                report["basis"] == "simulation"
                and purpose in ("demonstrations", "evaluation")
                and type(budget) is int
                and 2 <= budget <= 300,
                "invalid simulation case",
            )
            settings = (budget, purpose)
            require(shared in (None, settings), "different budgets or trial purposes")
            shared = settings
            for package in ("gym-pusht", "pymunk", "numpy"):
                require(
                    version(package) == report["versions"][package], "simulator versions changed"
                )
            profile = recording_profile(purpose)
            require(
                Profile.load(folder / "profile.json") == profile, "unexpected recording contract"
            )
            selected = report["catalog"]
            require(
                selected and all(k in POLICIES and catalog[k] == v for k, v in selected.items()),
                "unexpected or changed policy references",
            )
            keys = ["hold", *selected]
            variant = act_variant(keys, purpose, budget, report.get("act_execute"))
            if variant:
                keys.append(variant)
            trials = report["trials"]
            require(type(trials) is list and 1 <= len(trials) <= 128, "invalid trial count")
            seen = set()
            successes = dict.fromkeys(keys, 0)
            for row in trials:
                require(
                    set(row) == {"seed", *keys},
                    "recorded policies differ from requested comparison",
                )
                seed = row["seed"]
                require(
                    type(seed) is int and 0 <= seed < 2**31 and seed not in seen, "unexpected seed"
                )
                seen.add(seed)
                run = runs.setdefault(seed, {})
                for key in keys:
                    require(key == "hold" or key not in run, "repeated seed and policy")
                    path = folder / f"{seed}-{key}.mcap"
                    record = row[key]
                    require(file_hash(path) == record["capture_sha256"], "capture changed")
                    require(
                        capture_info(path, profile)
                        == {
                            "origin": "simulation",
                            "source_id": f"pusht-seed-{seed}",
                            "policy": key,
                        },
                        "unexpected capture provenance",
                    )
                    measured = verify_actions(env, path, profile, seed, budget, record)
                    require(
                        file_hash(path) == record["capture_sha256"], "capture changed during replay"
                    )
                    require(
                        key == "hold" or measured["initial"] == run["hold"]["initial"],
                        "unequal starts",
                    )
                    if key == "hold":
                        control = trial(env, None, seed, budget)
                        verify_outcome(control, record)
                        if key in run:
                            verify_outcome(control, run[key])
                    run[key] = measured
                    successes[key] += int(measured["success"])
                    checked += 1
                    steps += measured["steps"]
            require(successes == report["successes"], "reported success total differs")
    finally:
        env.close()
    labels = sorted(set().union(*runs.values()))
    require(
        all(sorted(run) == labels for run in runs.values()),
        "every policy needs the same starting seeds",
    )
    totals = {k: sum(int(row[k]["success"]) for row in runs.values()) for k in labels}
    return {
        "basis": "simulation",
        "hardware": "unverified",
        "purpose": purpose,
        "versions": {k: version(k) for k in ("gym-pusht", "pymunk", "numpy")},
        "steps_per_trial": budget,
        "seeds": sorted(runs),
        "successes": totals,
        "by_step_150": {k: sum(int(row[k]["by_step_150"]) for row in runs.values()) for k in labels}
        if budget >= 150
        else None,
        "successful_seeds": {
            k: sorted(s for s, r in runs.items() if r[k]["success"]) for k in labels
        },
        "verified_captures": checked,
        "verified_steps": steps,
        "scope": "Replayed recorded actions against every stored state, image and task decision. Repeated hold controls count once per starting seed. Model identity and inference latency are outside this check.",
    }


def curate(results, destination, key):
    """Keep only verified, successful demonstrations as positive examples in a new simulation project."""
    from types import SimpleNamespace

    require(key in POLICIES, "unknown policy")
    require(not destination.exists() and not destination.is_symlink(), "output already exists")
    report = read_json((results / "results.json").read_bytes())
    require(
        report["basis"] == "simulation" and report.get("purpose") == "demonstrations",
        "collect separate demonstrations before preparing training data",
    )
    profile = recording_profile("demonstrations")
    require(Profile.load(results / "profile.json") == profile, "unexpected recording contract")
    require(
        report["catalog"].get(key) == read_json(CATALOG.read_bytes())[key],
        "chosen policy unavailable or changed",
    )
    budget = report["steps"]
    rows = report["trials"]
    require(
        type(budget) is int
        and 2 <= budget <= 300
        and isinstance(rows, list)
        and 1 <= len(rows) <= 128,
        "invalid simulation budget",
    )
    seeds = [r["seed"] for r in rows]
    require(
        all(type(i) is int and 0 <= i < 2**31 for i in seeds) and len(set(seeds)) == len(seeds),
        "unexpected seeds",
    )
    os.environ.update(
        SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy", PYGAME_HIDE_SUPPORT_PROMPT="1"
    )
    try:
        import gym_pusht  # noqa: F401
        import gymnasium as gym
    except ImportError as exc:
        raise ValueError("install the pusht extra for the replay check") from exc
    for package in ("gym-pusht", "pymunk", "numpy"):
        require(
            version(package) == report["versions"][package],
            "replay needs the recorded simulator versions",
        )
    with output_folder(destination) as stage:
        initialize(
            stage,
            SimpleNamespace(
                id="pusht", track="engineering", lang="en", goal=profile.task, demo=True
            ),
        )
        append(stage / "evidence" / "results.json", report)
        env = gym.make("gym_pusht/PushT-v0", obs_type="pixels_agent_pos", render_mode="rgb_array")
        verified = []
        try:
            for row in rows:
                seed = row["seed"]
                path = results / f"{seed}-{key}.mcap"
                raw = row[key]["capture_sha256"]
                require(file_hash(path) == raw, "capture changed")
                source = f"pusht-seed-{seed}"
                require(
                    capture_info(path, profile)
                    == {"origin": "simulation", "source_id": source, "policy": key},
                    "unexpected capture provenance",
                )
                station = Station(stage, profile, origin="simulation", source_id=source)
                try:
                    take = station.start()
                    replay = verify_actions(env, path, profile, seed, budget, row[key], station)
                    require(file_hash(path) == raw, "capture changed during replay")
                    station.stop()
                    decision = "keep" if replay["success"] else "failed"
                    note = f"{key} · seed {seed} · replay overlap {replay['best_coverage']:.6f} · input {raw}"
                    rec = station.decide(take, decision, {}, note)
                    require(not station.fault, "project history did not update")
                    verified.append(
                        {
                            "seed": seed,
                            "take": take,
                            "decision": decision,
                            "overlap": replay["best_coverage"],
                            "input_sha256": raw,
                            "capture_sha256": rec["sha256"],
                        }
                    )
                finally:
                    station.close()
        finally:
            env.close()
        from .curation import audit

        review = audit(stage)
        require(
            len(review["episodes"]) == len(rows) and "integrity" not in review["exclusions"],
            "recording verification failed",
        )
        outcome = {
            "basis": "simulation",
            "hardware": "unverified",
            "policy": key,
            "checked": len(rows),
            "selected": len(review["selected"]),
            "exclusions": review["exclusions"],
            "episodes": verified,
        }
        append(stage / "evidence" / "replay.json", outcome)
    return outcome
