"""Replay one trusted export before copying it to a new CPU environment.

This file travels with the private test data. Verify its digest independently
before execution. Only NumPy, CPU PyTorch and their dependencies are needed.
"""

import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from importlib.metadata import version
from pathlib import Path

import numpy as np


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    require(path.is_file() and not path.is_symlink(), f"missing or unsafe {path.name}")
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def checked_json(path, expected):
    require(path.is_file() and not path.is_symlink(), f"missing or unsafe {path.name}")
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == expected, f"changed {path.name}")
    return json.loads(raw)


def compare(expected, actual, limits, inputs, axes):
    require(
        expected.shape == actual.shape == (len(inputs), len(axes["names"]))
        and len(inputs) > 0
        and actual.dtype == expected.dtype == np.float32
        and np.isfinite(actual).all()
        and np.isfinite(expected).all(),
        "missing or invalid actions",
    )
    threshold = np.asarray(limits, dtype=np.float64)
    require(
        threshold.shape == (expected.shape[1],)
        and np.isfinite(threshold).all()
        and (threshold >= 0).all(),
        "invalid per-axis limits",
    )
    error = np.abs(actual.astype(np.float64) - expected)
    outside = error > threshold
    rows = np.flatnonzero(outside.any(axis=1))
    first = None
    if len(rows):
        i = rows[0]
        axis = np.flatnonzero(outside[i])[0]
        first = {
            "episode": int(inputs["episode"][i]),
            "frame": int(inputs["frame"][i]),
            "axis": axes["names"][axis],
            "unit": axes["units"][axis],
            "limit": float(threshold[axis]),
            "absolute_error": float(error[i, axis]),
        }
    return {
        "status": "outside_tolerance" if len(rows) else "within_tolerance",
        "axes": axes["names"],
        "units": axes["units"],
        "max_abs_error": error.max(axis=0).tolist(),
        "identical_frames": int(
            np.all(expected.view(np.uint32) == actual.view(np.uint32), axis=1).sum()
        ),
        "outside_tolerance": len(rows),
        "first_failure": first,
        "actions_sha256": hashlib.sha256(actual.tobytes()).hexdigest(),
    }


def verify(private, source, target, proof):
    require(not target.exists() and not target.is_symlink(), "use a fresh target folder")
    require(
        not any(target.resolve().is_relative_to(p.resolve()) for p in (private, source)),
        "keep target separate from the source and private replay",
    )
    check = checked_json(private / "check.json", proof)
    ref = check["reference"]
    manifest = checked_json(source / "manifest.json", ref["manifest_sha256"])
    require(
        ref["status"] == "exact_replay" and manifest["policy"] == "vqbet",
        "verify the source export first",
    )
    # Only this explicit full replay may cross the CPU packaging suffix.
    build = version("torch")
    source_build = manifest["torch"]
    release = source_build.removesuffix("+cpu")
    require(
        build == source_build or ("+" not in release and build in (release, release + "+cpu")),
        "use the same PyTorch release and a compatible CPU build",
    )
    paths = {
        private / "check.json": proof,
        private / "check.py": check["script_sha256"],
        private / "inputs.npy": ref["inputs_sha256"],
        private / "actions.npy": check["reference_file_sha256"],
        source / "manifest.json": ref["manifest_sha256"],
        source / "policy.pt2": manifest["artifact_sha256"],
        source / "deploy.py": manifest["deploy_sha256"],
    }

    def recheck():
        for path, expected in paths.items():
            require(digest(path) == expected, f"changed {path.name}")

    recheck()
    inputs = np.load(private / "inputs.npy", mmap_mode="r", allow_pickle=False)
    expected = np.load(private / "actions.npy", mmap_mode="r", allow_pickle=False)
    require(
        len(inputs) == ref["frames"]
        and int((inputs["frame"] == 0).sum()) == ref["episodes"]
        and hashlib.sha256(expected.tobytes()).hexdigest() == ref["actions_sha256"],
        "replay differs from the verified source",
    )
    with tempfile.TemporaryDirectory(dir=target.parent) as work:
        folder = Path(work) / "bundle"
        folder.mkdir(mode=0o700)
        for name in ("deploy.py", "policy.pt2"):
            shutil.copyfile(source / name, folder / name)
            require(digest(folder / name) == paths[source / name], f"changed {name}")
        manifest.update(torch=build, target_replay_sha256=proof)
        out = folder / "manifest.json"
        out.write_text(json.dumps(manifest, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        key = digest(out)
        predictions = Path(work) / "actual.npy"
        proc = subprocess.run(
            [
                sys.executable,
                "-I",
                "-B",
                folder / "deploy.py",
                key,
                private / "inputs.npy",
                predictions,
            ],
            check=False,
            capture_output=True,
            text=True,
            env={
                k: os.environ[k]
                for k in ("PATH", "SYSTEMROOT", "TMP", "TEMP", "TMPDIR")
                if k in os.environ
            },
        )
        if proc.returncode:
            reason = proc.stderr.strip().splitlines()
            raise ValueError(
                "CPU replay failed. " + (reason[-1][:300] if reason else "Check the runtime.")
            )
        runtime = json.loads(proc.stdout)
        require(runtime["torch"] == build, "unexpected target build")
        recheck()
        actual = np.load(predictions, allow_pickle=False)
        result = compare(
            expected, actual, check["max_error"], inputs, manifest["contract"]["action"]
        )
        result.update(
            authority="none",
            hardware="unverified",
            scope="Recorded CPU action replay only. Timing and task success unverified.",
            runtime={
                **runtime,
                "system": platform.system(),
                "machine": platform.machine(),
                "python": platform.python_version(),
            },
            frames=ref["frames"],
            episodes=ref["episodes"],
            max_error=check["max_error"],
            reference_actions_sha256=ref["actions_sha256"],
            inputs_sha256=ref["inputs_sha256"],
            source_manifest_sha256=ref["manifest_sha256"],
            target_replay_sha256=proof,
        )
        if result["outside_tolerance"]:
            return result
        require(digest(out) == key, "target manifest changed")
        for name in ("deploy.py", "policy.pt2"):
            require(digest(folder / name) == paths[source / name], f"changed {name}")
        result["manifest_sha256"] = key
        (folder / "verification.json").write_text(
            json.dumps(result, sort_keys=True, indent=2) + "\n", encoding="utf-8"
        )
        (folder / ".gitignore").write_text("*\n", encoding="utf-8")
        require(not target.exists() and not target.is_symlink(), "target already exists")
        folder.rename(target)
    return result


def main():
    cli = argparse.ArgumentParser(
        description="Test a trusted local VQ-BeT export on this CPU before creating a new bundle."
    )
    cli.add_argument("source", type=Path)
    cli.add_argument("target", type=Path)
    cli.add_argument("--sha256", required=True, help="check.json digest from the original export")
    args = cli.parse_args()
    try:
        report = verify(Path(__file__).resolve().parent, args.source, args.target, args.sha256)
    except (ValueError, KeyError, ImportError, OSError) as exc:
        cli.error(str(exc))
    print(json.dumps(report, sort_keys=True, indent=2, allow_nan=False))
    return int(report["outside_tolerance"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
