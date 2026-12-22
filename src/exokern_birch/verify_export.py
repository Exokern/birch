"""Check an ACT export with the native runner and a separate local CPU interpreter."""

import hashlib
import json
import math
import os
import platform
import re
import runpy
import subprocess
import sys
import tempfile
from contextlib import redirect_stdout
from importlib.metadata import version
from importlib.util import find_spec
from pathlib import Path


def child():
    """Invoked with -I and no import of the training package or checkpoint."""
    if any(find_spec(k) for k in ("torch", "torchvision", "lerobot", "exokern_birch")):
        raise ValueError("use a separate CPU environment without training packages or BIRCH")
    if not all(find_spec(k) for k in ("onnxruntime", "numpy")):
        raise ValueError("install NumPy and ONNX Runtime in the separate interpreter")
    if len(sys.argv) == 1:
        return
    _, stage, entry_sha, inputs, expected, provider = sys.argv
    bundle = Path(stage)
    path = bundle / "deploy.py"
    with path.open("rb") as stream:
        if path.is_symlink() or hashlib.file_digest(stream, "sha256").hexdigest() != entry_sha:
            raise ValueError("standalone interface changed")
    code = runpy.run_path(str(path))
    api, _, _ = code["_load"](provider)
    trace = api["execute"](
        bundle, Path(inputs), expected, 2, entry=code["predict"], provider=provider
    )
    trace["versions"] = {
        "python": platform.python_version(),
        "numpy": version("numpy"),
        "onnxruntime": version("onnxruntime"),
    }
    print(json.dumps(trace, allow_nan=False))


def isolated(python, *args, script=Path(__file__)):
    """Preserve venv symlinks. The caller chooses the trusted local interpreter."""
    if not python.is_file():
        raise ValueError("runtime interpreter not found")
    try:
        result = subprocess.run(
            [python.absolute(), "-I", "-B", script.absolute(), *args],
            capture_output=True,
            text=True,
            check=False,
            timeout=300,
            env={
                k: os.environ[k]
                for k in ("PATH", "SYSTEMROOT", "TMP", "TEMP", "TMPDIR")
                if k in os.environ
            },
        )
    except subprocess.TimeoutExpired as e:
        raise ValueError("CPU verification timed out") from e
    if result.returncode:
        msg = result.stderr.strip().splitlines()
        raise ValueError(
            "CPU interpreter failed: " + (msg[-1][:400] if msg else str(result.returncode))
        )
    return json.loads(result.stdout) if args else None


def selection(size):
    if type(size) is not int or size < 2:
        raise ValueError("use a local LeRobot dataset with at least two frames")
    end = min(15, size - 1)
    return [i * (size - 1) // end for i in range(end + 1)]


def verification_batches(size, all_frames, bytes_per_frame):
    """Keep temporary images bounded even for long recordings or multiple views."""
    sample = selection(size)
    if not all_frames:
        yield sample
        return
    if bytes_per_frame <= 0:
        raise ValueError("invalid replay frame size")
    width = max(1, min(256, (256 * 1024**2) // bytes_per_frame))
    for start in range(0, size, width):
        yield list(range(start, min(start + width, size)))


def combine(parts, size, episodes, digest):
    """Merge accepted batches without averaging away a failed frame or a late prediction."""
    from .skill.scripts.project import require

    totals = ("samples", "comparisons", "over_frame_interval")
    vary = {*totals, "indices", "worst_error", "episodes", "observations_sha256"}
    proof = dict(parts[0])
    common = {k: v for k, v in proof.items() if k not in vary}
    for part in parts:
        require(
            {k: v for k, v in part.items() if k not in vary} == common
            and part["samples"] == len(part["indices"]),
            "runtime, model or verification settings changed between batches",
        )
    indices = [i for part in parts for i in part["indices"]]
    require(
        indices == (selection(size) if len(indices) < size else list(range(size))),
        "incomplete or unordered frame coverage",
    )
    for key in totals:
        proof[key] = sum(row[key] for row in parts)
    if "rejections" in proof:
        proof["rejections"] = {
            key: sum(part["rejections"][key] for part in parts) for key in proof["rejections"]
        }
    proof["worst_error"] = [
        max(axis) for axis in zip(*(row["worst_error"] for row in parts), strict=True)
    ]
    proof.update(
        indices=indices,
        episodes=episodes,
        observations_sha256=digest,
        batches=len(parts),
        dataset_frames=size,
        coverage="all" if len(indices) == size else "sample",
    )
    return proof


def cpu_requirements(versions):
    """Pin only the packages actually used in the clean interpreter."""
    if set(versions) != {"python", "numpy", "onnxruntime"} or any(
        not isinstance(v, str) or not re.fullmatch(r"[0-9][A-Za-z0-9.+_-]*", v)
        for v in versions.values()
    ):
        raise ValueError("check the CPU package versions")
    return (
        f"# Verified with Python {versions['python']}\n"
        f"numpy=={versions['numpy']}\nonnxruntime=={versions['onnxruntime']}\n"
    )


def thresholds(values, width):
    from .robot_policy_deployment.scripts import edge

    if len(values) != width or not all(edge.number(x) and x >= 0 for x in values):
        raise ValueError("set one nonnegative absolute error per action axis")
    return values


def replay_check(stage, report, trace, logs, inputs, indices, python, errors, *, provider="cpu"):
    from .robot_policy_deployment.scripts import edge
    from .skill.scripts.project import require

    candidate = isolated(
        python,
        stage.absolute(),
        report["deploy_sha256"],
        inputs.absolute(),
        report["artifact_sha256"],
        provider,
    )
    expected = ["CPUExecutionProvider"]
    if provider == "coreml-cpu":
        expected.insert(0, "CoreMLExecutionProvider")
    require(
        candidate.get("provider") == provider and candidate.get("registered_providers") == expected,
        f"could not verify the requested {provider} session",
    )
    require(
        candidate.get("optimization")
        == edge.read(stage / "bundle.json").get("runtime_optimization", "default"),
        "runtime optimization differs from bundle",
    )
    # Report frame-budget overruns separately. This check concerns numerical equivalence.
    limits = {
        "min_samples": len(indices),
        "max_error": errors,
        "deadline_ms": 1000 / trace["contract"]["fps"],
        "max_misses": len(indices),
        "candidate_sha256": report["artifact_sha256"],
    }
    comparison = edge.compare(trace, candidate, limits)
    first = comparison["first_error"]
    where = ""
    if first:
        frame = next(
            index
            for index, sample in zip(indices, trace["samples"], strict=True)
            if sample["id"] == first["id"]
        )
        where = f" at dataset frame {frame}"
    require(
        comparison["status"] == "matches_replay" and candidate.get("repeat_first") is True,
        f"{provider} export check failed: {comparison['issues']}, first error{where} {first}, "
        f"worst error per axis {comparison['worst_error']}",
    )
    evidence = "".join(s["input_sha256"] for s in trace["samples"]).encode("ascii")
    return {
        "status": "matches_replay",
        "authority": "none",
        "samples": len(indices),
        "indices": indices,
        "episodes": len(logs),
        "observations_sha256": hashlib.sha256(evidence).hexdigest(),
        **{k: report[k] for k in ("source_sha256", "artifact_sha256", "deploy_sha256")},
        "native": trace["runtime"],
        "cpu": candidate["runtime"],
        "provider": provider,
        "registered_providers": expected,
        "optimization": candidate["optimization"],
        "versions": candidate["versions"],
        "platform": candidate["platform"],
        "repeat_first": True,
        "rejections": candidate["rejections"],
        "comparisons": comparison["comparisons"],
        "max_error": errors,
        "worst_error": comparison["worst_error"],
        "frame_interval_ms": limits["deadline_ms"],
        "over_frame_interval": comparison["candidate"]["misses"],
        "scope": "Recorded numerical parity only. Timing is observational. No sensor, task or hardware qualification.",
    }


def verified(
    checkpoint,
    mapping,
    output,
    dataset,
    python,
    errors,
    *,
    also_verify=None,
    verify_all=False,
    optimization="default",
):
    from .export import output_folder
    from .inference import reconcile, run_local
    from .native import local_info
    from .onnx_export import convert
    from .robot_policy_deployment.scripts import edge
    from .skill.scripts.project import append, require

    require(also_verify in (None, "coreml-cpu"), "unknown additional CPU provider")
    require(optimization in ("default", "disabled"), "invalid runtime optimization")
    with output_folder(output) as stage:
        isolated(python)
        c = edge.read(mapping)
        model = edge.inspect(checkpoint)
        require(model["status"] == "layout_present", "check the ACT folder first")
        cfg = edge.read(checkpoint / "config.json")
        info = local_info(dataset)
        keymap = reconcile(c, cfg, info)
        size = info["total_frames"]
        frame_bytes = sum(math.prod(cfg["input_features"][key]["shape"]) for key in c["images"])
        thresholds(errors, len(c["action"]["names"]))
        providers = ["cpu", also_verify] if also_verify else ["cpu"]
        batches = {k: [] for k in providers}
        episodes = set()
        evidence = hashlib.sha256()
        report = None
        for indices in verification_batches(size, verify_all, frame_bytes):
            print(
                f"Checking {len(indices)} observations from frame {indices[0]} of {size}",
                file=sys.stderr,
                flush=True,
            )
            with tempfile.TemporaryDirectory(dir=stage.parent) as folder:
                inputs = Path(folder)
                try:
                    with redirect_stdout(sys.stderr):
                        trace, _, logs = run_local(
                            checkpoint.absolute(),
                            dataset.absolute(),
                            c,
                            cfg,
                            keymap,
                            model["source_sha256"],
                            0,
                            len(indices),
                            2,
                            "cpu",
                            inputs,
                            True,
                            indices=indices,
                        )
                except ImportError as exc:
                    raise ValueError(
                        f"install the learning extra with Python 3.12+ ({exc})"
                    ) from exc
                if report is None:
                    print("Exporting the ONNX model", file=sys.stderr, flush=True)
                    report = convert(
                        checkpoint, mapping, stage, standalone=True, optimization=optimization
                    )
                    doc = edge.read(stage / "bundle.json")
                    require(doc["contract"] == c, "mapping changed during export")
                    require(
                        report["source_sha256"] == model["source_sha256"],
                        "checkpoint changed during export",
                    )
                elif edge.inspect(checkpoint)["source_sha256"] != model["source_sha256"]:
                    raise ValueError("checkpoint changed between batches")
                episodes.update(logs)
                for sample in trace["samples"]:
                    evidence.update(sample["input_sha256"].encode("ascii"))
                for provider in providers:
                    print(
                        f"Verifying deploy.py on {provider} in the isolated environment",
                        file=sys.stderr,
                        flush=True,
                    )
                    part = replay_check(
                        stage,
                        report,
                        trace,
                        logs,
                        inputs,
                        indices,
                        python,
                        errors,
                        provider=provider,
                    )
                    batches[provider].append(part)
                if also_verify:
                    require(
                        batches["cpu"][-1]["versions"] == batches[also_verify][-1]["versions"],
                        "CPU package versions changed",
                    )
        proofs = {
            k: combine(parts, size, len(episodes), evidence.hexdigest())
            for k, parts in batches.items()
        }
        proof = proofs["cpu"]
        if verify_all:
            require(
                proof["samples"] == size and len(episodes) == info["total_episodes"],
                "incomplete dataset coverage",
            )
        if also_verify:
            proof["additional_provider"] = proofs[also_verify]
        (stage / "requirements.txt").write_text(
            cpu_requirements(proof["versions"]), encoding="ascii"
        )
        append(stage / "verification.json", proof)
    return {**report, "output": str(output), "runtime": proof["status"], "verification": proof}


if __name__ == "__main__":
    child()
