"""Read one [step, 25 simulation observations + 3 goal coordinates] per line."""

import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import onnxruntime as ort


def main(digest):
    ort.disable_telemetry_events()
    # This comparison requires an independent interpreter with no simulator or trainer.
    for name in (
        "scipy",
        "sklearn",
        "onnx",
        "torch",
        "mujoco",
        "gymnasium",
        "gymnasium_robotics",
        "exokern_birch",
    ):
        if importlib.util.find_spec(name) is not None:
            raise SystemExit("Use the isolated inference environment.")
    model = Path(__file__).with_name("fetch.onnx").read_bytes()
    if hashlib.sha256(model).hexdigest() != digest:
        raise SystemExit("The model differs from the measured export.")
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    session = ort.InferenceSession(model, options, providers=["CPUExecutionProvider"])
    for line in sys.stdin:
        step, x = json.loads(line)
        if (
            type(step) is not int
            or not 0 <= step < 50
            or not isinstance(x, list)
            or len(x) != 28
            or not all(type(v) in (int, float) for v in x)
        ):
            raise SystemExit("Expected a step in 0..49 and 28 numbers.")
        state = np.asarray(x, np.float32)
        if not np.isfinite(state).all():
            raise SystemExit("Invalid state")
        action = session.run(["action"], {"state": state, "step": np.asarray(step, np.int64)})[0]
        if action.shape != (4,) or not np.isfinite(action).all() or np.max(np.abs(action)) > 1:
            raise SystemExit("Invalid simulated action")
        print(json.dumps(action.tolist(), allow_nan=False), flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
