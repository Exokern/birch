"""Offline VQ-BeT replay on CPU. Load only a trusted bundle with an independently kept digest."""

import hashlib
import json
import sys
from collections import deque
from importlib.util import find_spec
from pathlib import Path

import numpy as np


def check(ok, message):
    if not ok:
        raise ValueError(message)


def verified(path, expected):
    check(path.is_file() and not path.is_symlink(), f"missing or unsafe {path.name}")
    data = path.read_bytes()
    check(hashlib.sha256(data).hexdigest() == expected, f"changed {path.name}")
    return data


class Replay:
    """Use in one CPU worker with two Torch threads. No other thread may use its RNG."""

    def __init__(self, manifest_sha256):
        import io

        root = Path(__file__).parent
        spec = json.loads(verified(root / "manifest.json", manifest_sha256))
        verified(root / "deploy.py", spec["deploy_sha256"])
        blob = verified(root / "policy.pt2", spec["artifact_sha256"])
        import torch

        check(torch.__version__ == spec["torch"], "use the verified CPU Torch version")
        check(torch.get_num_threads() == spec["threads"], "set torch.set_num_threads(2)")
        self.model = torch.export.load(io.BytesIO(blob)).module()
        self.shape = spec["shape"]
        self.contract = spec["contract"]
        self.index = None

    def reset(self, seed):
        import torch

        self.index = None
        check(type(seed) is int and 0 <= seed < 2**63, "expected a nonnegative episode seed")
        self.rng = torch.Generator(device="cpu").manual_seed(seed).get_state()
        self.window = deque(maxlen=self.contract["history"])
        self.pending = deque()
        self.index = 0

    def predict(self, index, state, images):
        """Consume every frame, even while returning the rest of a predicted action chunk."""
        import torch

        expected, self.index = self.index, None
        check(expected is not None, "reset before starting or after a failed frame")
        check(type(index) is int and index == expected, "missing or repeated frame, reset required")
        camera = self.contract["images"]["observation.image"]
        check(isinstance(images, dict) and set(images) == {camera}, "expected the mapped RGB view")
        frame = images[camera]
        check(
            isinstance(frame, np.ndarray)
            and frame.dtype == np.uint8
            and frame.shape == (*self.shape[1:], 3),
            "expected HWC uint8 RGB",
        )
        check(
            isinstance(state, np.ndarray)
            and state.dtype == np.float32
            and state.shape == (len(self.contract["state"]["names"]),)
            and np.isfinite(state).all(),
            "expected a finite float32 state",
        )
        observation = (state.copy(), frame.copy())
        self.window.append(observation)
        while len(self.window) < self.window.maxlen:
            self.window.append(observation)
        if not self.pending:
            states, frames = map(np.stack, zip(*self.window))
            # Preserve the upstream CHW stack. A strided HWC view can change sampled decisions.
            batch = torch.from_numpy(frames).permute(0, 3, 1, 2).contiguous()
            with torch.no_grad(), torch.random.fork_rng(devices=[]):
                torch.set_rng_state(self.rng)
                actions = self.model(torch.from_numpy(states), batch).numpy()
                self.rng = torch.get_rng_state()
            shape = (self.contract["steps"], len(self.contract["action"]["names"]))
            check(
                actions.shape == shape
                and actions.dtype == np.float32
                and np.isfinite(actions).all(),
                "invalid action chunk",
            )
            self.pending.extend(actions)
        self.index = index + 1
        return self.pending.popleft().copy()


def verify():
    if any(find_spec(k) for k in ("lerobot", "torchvision", "exokern_birch", "transformers")):
        raise ValueError("use a separate CPU environment with only NumPy and PyTorch")
    import torch

    if len(sys.argv) == 1:
        return
    _, manifest, inputs, destination = sys.argv
    torch.set_num_threads(2)
    policy = Replay(manifest)
    rows = np.load(inputs, mmap_mode="r", allow_pickle=False)
    view = policy.contract["images"]["observation.image"]
    actions = []
    for row in rows:
        if row["frame"] == 0:
            policy.reset(int(row["episode"]))
        actions.append(policy.predict(int(row["frame"]), row["state"], {view: row["rgb"]}))
    np.save(destination, np.stack(actions), allow_pickle=False)
    print(json.dumps({"torch": str(torch.__version__), "numpy": np.__version__}))


if __name__ == "__main__":
    verify()
