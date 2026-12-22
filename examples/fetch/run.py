"""Rebuild and check one CPU-only Fetch project in a new BIRCH demo folder."""

import argparse
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PROJECT = ROOT / "skills/birch-robotics-engineer/scripts/project.py"
ARTIFACTS = (
    "evidence/demos.npy",
    "evidence/fit.json",
    "evidence/training.json",
    "evidence/measurements.json",
    "evidence/protocol.json",
    "evidence/policy/fetch.onnx",
    "evidence/policy/infer.py",
    "evidence/policy/runtime.txt",
    "evidence/policy/input.jsonl",
    "evidence/policy/output.jsonl",
)


def read(path):
    return json.loads(path.read_bytes())


def write(path, data):
    with path.open("x", encoding="utf-8") as f:
        json.dump(data, f, indent=2, allow_nan=False)
        f.write("\n")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def protocol(reference):
    # Take only the published reset and trial identifiers. No targets or predictions.
    p = {k: reference[k] for k in ("posture", "seeds", "heights_mm", "high_goals")}
    if (
        len(set(p["seeds"])) != 100
        or len(p["seeds"]) != 100
        or any(type(s) is not int or s < 250 for s in p["seeds"])
        or p["heights_mm"] != [39.6, 56.1, 72.6, 105.6]
        or len(set(p["high_goals"])) != 51
        or len(p["high_goals"]) != 51
        or not set(p["high_goals"]) <= set(p["seeds"])
    ):
        raise ValueError("Unexpected Fetch evaluation starts")
    return p


def assess(rows, reference):
    p = protocol(reference)
    groups = []
    for mm, batch in zip(
        p["heights_mm"], (rows[i : i + 100] for i in range(0, len(rows), 100)), strict=True
    ):
        passed = high = bad_motion = zero_hits = 0
        for seed, r in zip(p["seeds"], batch, strict=True):
            if (
                r["seed"] != seed
                or r["height_mm"] != mm
                or r["high"] is not (seed in p["high_goals"])
                or any(
                    type(r[k]) not in (int, float) or not 0 <= r[k] < math.inf
                    for k in ("end_mm", "integrated_mm", "zero_mm", "start_mm")
                )
                or r["start_mm"] < 50
                or type(r["held_steps"]) is not int
                or not 0 <= r["held_steps"] <= 1000
                or type(r["extra_pairs"]) is not int
                or r["extra_pairs"] < 0
            ):
                raise ValueError("Invalid or misaligned trial")
            ok = r["motion"] == "within_declared" and r["extra_pairs"] == 0
            bad_motion += not ok
            if ok and max(r["end_mm"], r["integrated_mm"]) < 50 and r["held_steps"] >= 20:
                passed += 1
                high += int(r["high"])
            zero_hits += r["zero_mm"] < 50
        groups.append(
            {
                "height_mm": mm,
                "passed": passed,
                "high_passed": high,
                "motion_failures": bad_motion,
                "idle_hits": zero_hits,
                "accepted": passed >= 80
                and 10 * high >= 7 * len(p["high_goals"])
                and bad_motion == zero_hits == 0,
            }
        )
    return {
        "accepted": all(g["accepted"] for g in groups),
        "passed": sum(g["passed"] for g in groups),
        "groups": groups,
    }


def project(action, root, *args):
    return json.loads(
        subprocess.check_output([sys.executable, "-IBS", PROJECT, action, root, *args])
    )


def prepare(tmp, name, offline):
    cmd = ["uv", "--no-config", "--quiet"]
    if offline:
        cmd.append("--offline")
    folder = tmp / name
    python = folder / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    subprocess.run([*cmd, "venv", "--python", "3.13.12", folder], cwd=tmp, check=True)
    subprocess.run(
        [
            *cmd,
            "pip",
            "install",
            "--no-build",
            "--strict",
            "--python",
            python,
            "-r",
            HERE / f"{name}.txt",
        ],
        cwd=tmp,
        check=True,
    )
    return python


def document(root, tmp, state, summary, model):
    trial = {
        "basis": "simulation",
        "goal": state["goal"],
        "file": "evidence/result.json",
        "artifacts": {name: digest(root / name) for name in ARTIFACTS},
        "result": f"{summary['passed']}/400 strict passes. Accepted: {summary['accepted']}. Model SHA-256 {model}.",
        "countercheck": "Replayed the commands using native stepping and tested idle controls from identical starts.",
        "uncertainty": "Modified resets and simulated state. No release, placement stability or hardware test.",
        "versions": "Python 3.13.12, Gymnasium Robotics 1.4.3, MuJoCo 4.2.0, ONNX Runtime 1.32.0",
    }
    event = tmp / "event.json"
    write(
        event,
        {"project": state["project"], "base": state["revision"], "demo": True, "trial": trial},
    )
    project("record", root, event)


def verify(root, plan):
    state = project("status", root)
    e = root / "evidence"
    if (
        not state["demo"]
        or state["project"] != "fetch-demo"
        or not any(
            t["file"] == "evidence/result.json"
            and t["status"] == "documented"
            and set(ARTIFACTS) <= t.get("artifacts", {}).keys()
            for t in state["trials"]
        )
    ):
        raise ValueError("Missing or changed Fetch trial. Check the BIRCH project history.")
    if (
        read(e / "protocol.json") != plan
        or digest(e / "policy/fetch.onnx") != read(e / "fit.json")["model_sha256"]
    ):
        raise ValueError("The protocol or export changed")
    summary = assess(read(e / "measurements.json"), plan)
    if summary != read(e / "result.json"):
        raise ValueError("Results differ from the measurements")
    if not summary["accepted"]:
        raise SystemExit(
            "Trial did not meet the acceptance criteria. Inspect evidence/result.json."
        )
    print(f"{summary['passed']}/400 strict passes. Evidence and model hashes verified.")
    print("Export:", e / "policy/fetch.onnx")


def run(root, plan, tmp, offline):
    if not shutil.which("uv"):
        raise SystemExit("Install uv to build the simulation, training and inference environments.")
    if root.exists():
        raise SystemExit("Choose a new output directory or use --verify.")
    for key in (
        "OPENBLAS_NUM_THREADS",
        "MKL_NUM_THREADS",
        "VECLIB_MAXIMUM_THREADS",
        "OMP_NUM_THREADS",
    ):
        os.environ[key] = "1"
    print("Preparing three temporary CPU environments", flush=True)
    try:
        simulation, training, runtime = (
            prepare(tmp, name, offline) for name in ("simulation", "training", "runtime")
        )
    except subprocess.CalledProcessError as error:
        hint = " Use --allow-downloads for a cold cache." if offline else ""
        raise SystemExit(f"Could not prepare dependencies.{hint}") from error
    state = project(
        "init",
        root,
        "--demo",
        "--platform",
        "arm",
        "--id",
        "fetch-demo",
        "--goal",
        "Lift the simulated cube and reach its goal in FetchPickAndPlace-v4.",
    )
    e = root / "evidence"
    policy = e / "policy"
    policy.mkdir()
    write(e / "protocol.json", plan)
    shutil.copyfile(HERE / "infer.py", policy / "infer.py")
    shutil.copyfile(HERE / "runtime.txt", policy / "runtime.txt")
    subprocess.run([simulation, "-IB", HERE / "simulate.py", "record"], cwd=e, check=True)
    subprocess.run([training, "-IB", HERE / "fit.py"], cwd=e, check=True)
    fit = read(e / "fit.json")
    print(
        f"Fitted and checked {fit['frames']} commands. Largest export error {fit['max_export_error']:.3g}.",
        flush=True,
    )
    subprocess.run(
        [simulation, "-IB", HERE / "simulate.py", "evaluate", runtime, fit["model_sha256"]],
        cwd=e,
        check=True,
    )
    summary = assess(read(e / "measurements.json"), plan)
    write(e / "result.json", summary)
    document(root, tmp, state, summary, fit["model_sha256"])


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path, help="new directory for this simulation")
    cli.add_argument(
        "--allow-downloads",
        action="store_true",
        help="let uv fetch Python and pinned dependencies if absent",
    )
    cli.add_argument(
        "--verify", action="store_true", help="check existing files and recompute scores without uv"
    )
    args = cli.parse_args()
    root = args.folder.absolute()
    plan = protocol(read(ROOT / "docs/evidence/fetch-motion.json"))
    if not args.verify:
        with tempfile.TemporaryDirectory() as tmp:
            run(root, plan, Path(tmp).absolute(), not args.allow_downloads)
    verify(root, plan)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError) as error:
        raise SystemExit(str(error)) from error
    except subprocess.CalledProcessError as error:
        raise SystemExit("Project step failed. Check the diagnostic above.") from error
