"""Replay a trusted local BIRCH ACT bundle with NumPy and ONNX Runtime CPU. No robot IO."""

import argparse
import hashlib
import json
import platform
import runpy
import tempfile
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


def inputs_for(bundle, values):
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


def cpu_session(bundle, doc, threads, optimization):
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
    session = ort.InferenceSession(
        weights, sess_options=settings, providers=["CPUExecutionProvider"]
    )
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


def execute(bundle, inputs, expected, threads, optimization="default"):
    require(1 <= threads <= 64, "use 1 to 64 threads")
    doc = verify(bundle, expected)
    manifest = edge.read(inputs / "index.json")
    require(
        doc["contract"] == manifest["contract"]
        and doc["source_sha256"] == manifest["source_sha256"],
        "checkpoint or mapping differs from replay",
    )
    session, runtime_version = cpu_session(bundle, doc, threads, optimization)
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
        "optimization": optimization,
        "samples": [],
        "scope": "Fresh predictions including the first call. File IO, sensor and controller excluded.",
    }
    for i, row in enumerate(manifest["samples"]):
        p = inputs / f"{i:06d}.npz"
        require(p.is_file() and not p.is_symlink(), "missing replay frame")
        with np.load(p, allow_pickle=False) as record:
            values = dict(record)
        digest = input_digest(values, row["task_sha256"], row["t"])
        require(row["input_sha256"] == digest, "unexpected input digest")
        actions, prepared, timings = predict(session, doc, values)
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
    return trace


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("bundle", "inputs", "output"):
        p.add_argument(key, type=Path)
    p.add_argument("--expected", required=True, help="trusted artifact SHA-256 from export-onnx")
    p.add_argument("--threads", type=int, default=2)
    p.add_argument(
        "--optimization",
        choices=["default", "disabled"],
        default="default",
        help="ONNX Runtime graph optimization policy",
    )
    args = p.parse_args()
    try:
        require(
            not args.output.exists() and not args.output.is_symlink(),
            "new output directory required",
        )
        trace = execute(args.bundle, args.inputs, args.expected, args.threads, args.optimization)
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
                    "optimization": args.optimization,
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
