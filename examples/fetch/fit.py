"""Fit the recorded actions with SciPy and export the observation mapping in ONNX."""

import hashlib
import json
from pathlib import Path

import numpy as np
import onnx
import onnxruntime as ort
from onnx import TensorProto as T
from onnx import helper as h
from onnx import numpy_helper as nh
from scipy.optimize import least_squares


def fit(data):
    # Three hand-to-object errors, three object-to-goal errors and height features in cm.
    x, goal = data[:, :, 2:27], data[:, :, 27:30]
    z = goal[..., 2:3] - 0.425
    inputs = np.concatenate(
        [
            x[..., 6:9] * 100,
            (goal - x[..., 3:6]) * 100,
            (x[..., 5:6] - 0.425) * 100,
            np.maximum(z * 100 - 12, 0),
            np.ones_like(z),
        ],
        axis=-1,
    )
    targets = data[:, :, 30:]
    weights = np.empty((50, 9, 4))
    for t in range(50):
        for axis in range(4):

            def residual(w, design=inputs[:, t], target=targets[:, t, axis]):
                return np.r_[np.clip(design @ w, -1, 1) - target, 0.003 * w]

            weights[t, :, axis] = least_squares(residual, np.zeros(9)).x
    return weights, np.clip(np.einsum("nti,tij->ntj", inputs, weights), -1, 1)


def export(weights):
    # Fold the same features and step-dependent linear map into one portable graph.
    projection = np.zeros((28, 9))
    projection[6:9, :3] = 100 * np.eye(3)
    projection[25:28, 3:6] = 100 * np.eye(3)
    projection[3:6, 3:6] = -100 * np.eye(3)
    projection[5, 6] = projection[27, 7] = 100
    constants = {
        "P": projection,
        "bias": [0] * 6 + [-42.5, -54.5, 1],
        "minima": [-1e6] * 7 + [0, 0],
        "weights": weights,
        "lo": -1,
        "hi": 1,
    }
    params = [nh.from_array(np.asarray(x, dtype=np.float32), name) for name, x in constants.items()]
    nodes = [
        h.make_node("MatMul", ["state", "P"], ["linear"]),
        h.make_node("Add", ["linear", "bias"], ["offset"]),
        h.make_node("Max", ["offset", "minima"], ["features"]),
        h.make_node("Gather", ["weights", "step"], ["coefficients"], axis=0),
        h.make_node("MatMul", ["features", "coefficients"], ["raw"]),
        h.make_node("Clip", ["raw", "lo", "hi"], ["action"]),
    ]
    info = h.make_tensor_value_info
    graph = h.make_graph(
        nodes,
        "FetchBC",
        [info("state", T.FLOAT, [28]), info("step", T.INT64, [])],
        [info("action", T.FLOAT, [4])],
        params,
    )
    model = h.make_model(graph, opset_imports=[h.make_opsetid("", 17)], ir_version=9)
    onnx.checker.check_model(model, full_check=True)
    return model.SerializeToString()


def main():
    ort.disable_telemetry_events()
    data = np.load("demos.npy", allow_pickle=False).astype(float)
    if (
        data.shape != (242, 50, 34)
        or not np.isfinite(data).all()
        or np.max(np.abs(data[:, :, 30:])) > 1
    ):
        raise ValueError("Expected 242 full simulation demonstrations")
    seeds = data[:, 0, 0]
    if (
        not np.array_equal(seeds, np.unique(seeds))
        or np.any(seeds < 0)
        or np.any(seeds >= 250)
        or not np.all(data[:, :, 0] == seeds[:, None])
        or not np.all(data[:, :, 1] == np.arange(50))
    ):
        raise ValueError("Expected distinct training seeds and ordered actions")
    weights, expected = fit(data)
    model = export(weights)
    session = ort.InferenceSession(model, providers=["CPUExecutionProvider"])
    errors = []
    for episode, reference in zip(data, expected, strict=True):
        for step, row in enumerate(episode):
            inputs = {"state": row[2:30].astype("f"), "step": np.asarray(step, np.int64)}
            action = session.run(["action"], inputs)[0]
            errors.append(np.max(np.abs(action - reference[step])))
    if not np.isfinite(errors).all() or max(errors) >= 1e-4:
        raise ValueError("Export differs from the fitted predictor")
    Path("policy/fetch.onnx").write_bytes(model)
    Path("fit.json").write_text(
        json.dumps(
            {
                "frames": len(errors),
                "max_export_error": float(max(errors)),
                "mean_action_error": np.mean(
                    np.abs(expected - data[:, :, 30:]), axis=(0, 1)
                ).tolist(),
                "model_sha256": hashlib.sha256(model).hexdigest(),
            },
            indent=2,
            allow_nan=False,
        ),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
