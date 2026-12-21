"""Replay a trusted local BIRCH ACT bundle with NumPy and ONNX Runtime CPU. No robot IO."""

import argparse
import hashlib
import json
import platform
import runpy
import tempfile
from itertools import combinations
from pathlib import Path
from time import perf_counter
from types import SimpleNamespace
from uuid import uuid4

import numpy as np

if __package__:
    from . import edge
else:
    edge = SimpleNamespace(**runpy.run_path(str(Path(__file__).with_name("edge.py"))))

require = edge.require
STATE = "observation.state"


def tensor_hash(data):
    """Hash labeled arrays in a portable byte order, including exact shape and type."""
    h = hashlib.sha256()
    for name, value in sorted(data.items()):
        a = np.ascontiguousarray(value, dtype=value.dtype.newbyteorder("<"))
        require(np.isfinite(a).all(), "non-finite feature")
        h.update(
            json.dumps(
                [name, a.shape, a.dtype.str], ensure_ascii=True, separators=(",", ":")
            ).encode()
        )
        h.update(a.tobytes())
    return h.hexdigest()


def input_digest(values, task_sha256, stamp):
    sig = {"observations": tensor_hash(values), "task_sha256": task_sha256, "t": stamp}
    return hashlib.sha256(json.dumps(sig, sort_keys=True).encode()).hexdigest()


def normalize(x, stat, inverse=False):
    mean = np.asarray(stat["mean"], dtype=np.float32)
    std = np.asarray(stat["std"], dtype=np.float32)
    eps = stat["eps"]
    require(
        mean.shape == std.shape
        and edge.number(eps)
        and eps > 0
        and np.isfinite(std).all()
        and np.all(std >= 0)
        and np.isfinite(mean).all(),
        "invalid normalization statistics",
    )
    result = x * std + mean if inverse else (x - mean) / (std + np.float32(eps))
    require(result.shape == x.shape and np.isfinite(result).all(), "invalid processed tensor")
    return result


def verify(bundle, expected):
    edge.sha(expected)
    meta = bundle / "bundle.json"
    model = bundle / "model.onnx"
    require(
        not bundle.is_symlink()
        and not meta.is_symlink()
        and meta.is_file()
        and edge.digest(meta) == expected,
        "bundle digest differs from expected",
    )
    doc = edge.read(meta)
    require(
        doc["format"] == 1
        and not model.is_symlink()
        and model.is_file()
        and edge.digest(model) == doc["model_sha256"],
        "ONNX file changed or missing",
    )
    edge.contract(doc["contract"])
    require(
        doc["keys"][0] == STATE
        and set(doc["keys"][1:]) == set(doc["contract"]["images"])
        and len(set(doc["keys"])) == len(doc["keys"]),
        "invalid ACT feature mapping",
    )
    return doc


def check_views(values):
    """Refuse ambiguous multi-view samples without guessing which sensor is at fault."""
    for a, b in combinations((name for name in values if name != STATE), 2):
        require(
            not np.array_equal(values[a], values[b]),
            f"identical camera pixels for {a} and {b}. Check both sources before prediction",
        )


def inputs_for(bundle, values):
    check_views(values)
    data = {}
    prepared = {}
    for i, (key, name, shape) in enumerate(
        zip(bundle["keys"], bundle["names"], bundle["shapes"], strict=True)
    ):
        if key == STATE:
            x = values[STATE]
            require(x.dtype == np.float32 and x.ndim == 1, "expected a float32 state vector")
            label = "state"
        else:
            rgb = values[bundle["contract"]["images"][key]]
            require(
                rgb.dtype == np.uint8 and rgb.ndim == 3 and rgb.shape[-1] == 3,
                "expected HWC RGB bytes",
            )
            x = np.ascontiguousarray(rgb.transpose(2, 0, 1), dtype=np.float32) / np.float32(255)
            label = f"rgb/{i - 1}"
        x = x[None]
        require(list(x.shape) == shape, "input shape changed")
        data[name] = prepared[label] = normalize(x, bundle["normalize"][key])
    return data, prepared


def optimization_mode(doc, override=None):
    """Keep a verified runtime setting on transfer. An explicit replay may compare another."""
    mode = doc.get("runtime_optimization", "default")
    allowed = ("default", "disabled")
    require(
        mode in allowed and (override is None or override in allowed), "invalid optimization mode"
    )
    return mode if override is None else override


def cpu_session(bundle, doc, threads, optimization, provider="cpu"):
    require(1 <= threads <= 64 and optimization in ("default", "disabled"), "invalid CPU settings")
    import onnxruntime as ort

    settings = ort.SessionOptions()
    settings.intra_op_num_threads = threads
    settings.inter_op_num_threads = 1
    if optimization == "disabled":
        settings.graph_optimization_level = ort.GraphOptimizationLevel.ORT_DISABLE_ALL
    ort.disable_telemetry_events()
    weights = (bundle / "model.onnx").read_bytes()
    require(hashlib.sha256(weights).hexdigest() == doc["model_sha256"], "model digest changed")
    providers = ["CPUExecutionProvider"]
    require(provider in ("cpu", "coreml-cpu"), "unknown local CPU provider")
    if provider == "coreml-cpu":
        require(
            "CoreMLExecutionProvider" in ort.get_available_providers(),
            "local ONNX Runtime lacks the Core ML provider",
        )
        require(
            "state" not in doc["names"], "export again to avoid the Core ML reserved input 'state'"
        )
        options = {
            "MLComputeUnits": "CPUOnly",
            "ModelFormat": "MLProgram",
            "RequireStaticInputShapes": "1",
        }
        providers.insert(0, ("CoreMLExecutionProvider", options))
    try:
        session = ort.InferenceSession(weights, sess_options=settings, providers=providers)
    except Exception as exc:
        raise ValueError(f"could not initialize the local {provider} provider: {exc}") from exc
    require(
        session.get_providers() == [p[0] if isinstance(p, tuple) else p for p in providers],
        "unexpected provider fallback",
    )
    session.disable_fallback()
    require([t.name for t in session.get_inputs()] == doc["names"], "ONNX inputs differ")
    return session, ort.__version__


def predict(session, doc, values):
    started = perf_counter()
    feed, prepared = inputs_for(doc, values)
    ready = perf_counter()
    output = session.run(["prediction"], feed)[0]
    produced = perf_counter()
    require(
        output.shape == (1, doc["contract"]["steps"], len(doc["contract"]["action"]["names"])),
        "unexpected output dimensions",
    )
    actions = normalize(output, doc["restore"], True)[0]
    end = perf_counter()
    return (
        actions,
        prepared,
        {
            "pre": 1000 * (ready - started),
            "policy": 1000 * (produced - ready),
            "post": 1000 * (end - produced),
            "total": 1000 * (end - started),
        },
    )


def check_api(entry, values, expected, provider="cpu", *, keyword=False):
    """Verify the public call signature on the same raw observation as the graph runner."""
    images = {name: image for name, image in values.items() if name != STATE}
    rgb = next(iter(images.values())) if len(images) == 1 else images
    if keyword:
        key = "rgb" if len(images) == 1 else "images"
        result = entry(state=values[STATE], provider=provider, **{key: rgb})
    else:
        result = (
            entry(values[STATE], rgb, provider=provider)
            if provider != "cpu"
            else entry(values[STATE], rgb)
        )
    require(
        isinstance(result, np.ndarray)
        and result.dtype == expected.dtype
        and np.array_equal(result, expected),
        "standalone predict differs from CPU replay",
    )


def check_rejections(entry, values, provider="cpu"):
    """Probe the delivered API on invalid copies of the first real observation."""
    views = {k: v for k, v in values.items() if k != STATE}
    counts = {"missing_camera": 0, "duplicate_camera": 0}

    def reject(images, key, reason):
        try:
            entry(state=values[STATE], images=images, provider=provider)
        except ValueError as error:
            if reason not in str(error):
                raise
            counts[key] += 1
        else:
            raise ValueError(f"standalone predict accepted {key}")

    for name in views:
        subset = views.copy()
        del subset[name]
        reject(subset, "missing_camera", "provide each camera")
    for a, b in combinations(views, 2):
        if views[a].shape == views[b].shape:
            reject({**views, b: views[a].copy()}, "duplicate_camera", "identical camera pixels")
    return counts


def execute(bundle, inputs, expected, threads, optimization=None, *, entry=None, provider="cpu"):
    require(1 <= threads <= 64, "use 1 to 64 threads")
    doc = verify(bundle, expected)
    optimization = optimization_mode(doc, optimization)
    manifest = edge.read(inputs / "index.json")
    require(
        doc["contract"] == manifest["contract"]
        and doc["source_sha256"] == manifest["source_sha256"],
        "checkpoint or mapping differs from replay",
    )
    before = perf_counter()
    session, runtime_version = cpu_session(bundle, doc, threads, optimization, provider)
    setup_ms = (perf_counter() - before) * 1000
    trace = {
        "schema": "birch.replay/1",
        "run_id": uuid4().hex,
        "source_sha256": doc["source_sha256"],
        "artifact_sha256": expected,
        "contract": doc["contract"],
        "device": "cpu",
        "runtime": "ONNX Runtime " + runtime_version + " / NumPy " + np.__version__,
        "platform": [platform.system(), platform.machine()],
        "threads": threads,
        "provider": provider,
        "registered_providers": session.get_providers(),
        "setup_ms": setup_ms,
        "optimization": optimization,
        "samples": [],
        "scope": "Fresh predictions including the first call. Session setup timed separately. Excludes input file IO, sensors and controller. Registered providers do not identify placement per operation.",
    }
    for i, row in enumerate(manifest["samples"]):
        p = inputs / f"{i:06d}.npz"
        require(p.is_file() and not p.is_symlink(), "missing replay frame")
        with np.load(p, allow_pickle=False) as record:
            values = dict(record)
        digest = input_digest(values, row["task_sha256"], row["t"])
        require(row["input_sha256"] == digest, "unexpected input digest")
        actions, prepared, timings = predict(session, doc, values)
        if entry is not None:
            check_api(entry, values, actions, provider)
            if not i:
                first = (values, actions)
        trace["samples"].append(
            {
                "id": row["id"],
                "input_sha256": digest,
                "prepared_sha256": tensor_hash(prepared),
                "actions": actions.tolist(),
                "ms": timings,
            }
        )
    edge.validate(trace)
    if entry is not None:
        trace["rejections"] = check_rejections(entry, first[0], provider)
        check_api(entry, *first, provider, keyword=True)
        check_api(entry, *first, provider)
        trace["repeat_first"] = True
    return trace


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("bundle", "inputs", "output"):
        p.add_argument(key, type=Path)
    p.add_argument("--expected", required=True, help="trusted artifact SHA-256 from export-onnx")
    p.add_argument("--threads", type=int, default=2)
    p.add_argument(
        "--provider",
        choices=("cpu", "coreml-cpu"),
        default="cpu",
        help="CPU only. Core ML with ONNX CPU kernels for unsupported operators requires a compatible runtime.",
    )
    p.add_argument(
        "--optimization",
        choices=["default", "disabled"],
        help="override the bundle setting for this replay only",
    )
    args = p.parse_args()
    try:
        require(
            not args.output.exists() and not args.output.is_symlink(),
            "new output directory required",
        )
        trace = execute(
            args.bundle,
            args.inputs,
            args.expected,
            args.threads,
            args.optimization,
            provider=args.provider,
        )
        with tempfile.TemporaryDirectory(dir=args.output.parent) as tmp:
            dest = Path(tmp) / "result"
            dest.mkdir(mode=0o700)
            (dest / ".gitignore").write_text("*\n", encoding="utf-8")
            (dest / "trace.json").write_text(
                json.dumps(trace, indent=2, allow_nan=False), encoding="utf-8"
            )
            require(
                not args.output.exists() and not args.output.is_symlink(),
                "new output directory required",
            )
            dest.rename(args.output)
        print(
            json.dumps(
                {
                    **edge.SCOPE,
                    "status": "replayed",
                    "provider": trace["provider"],
                    "registered_providers": trace["registered_providers"],
                    "setup_ms": trace["setup_ms"],
                    "optimization": trace["optimization"],
                    "samples": len(trace["samples"]),
                    "runtime": trace["runtime"],
                    "total_ms": edge.timing(trace, 0)["ms"]["total"],
                    "output": str(args.output),
                },
                indent=2,
            )
        )
    except (
        OSError,
        ValueError,
        RuntimeError,
        TypeError,
        KeyError,
        ImportError,
        OverflowError,
        EOFError,
    ) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
