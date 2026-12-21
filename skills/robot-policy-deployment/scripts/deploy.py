"""Offline ACT prediction for a reviewed CPU export. No device or network access.

Verify deploy.py against the trusted deploy_sha256 before importing. The other
files are checked on first use. Requires Python 3.11+, numpy and onnxruntime.
"""

import hashlib
import runpy
from functools import lru_cache
from pathlib import Path

import numpy as np

APPROVED = {}  # Filled by the exporter from local file hashes.


def observations(state, rgb, cameras):
    """Keep the recorded order of state axes and exact source camera identities."""
    x = np.asarray(state)
    if x.ndim != 1 or not x.size or x.dtype.kind not in "iuf":
        raise ValueError("expected a numeric state vector")
    with np.errstate(over="ignore"):
        x = x.astype(np.float32, copy=False)
    if not np.isfinite(x).all():
        raise ValueError("expected a finite state vector in the declared units")
    if "observation.state" in cameras:
        raise ValueError("camera source collides with state")
    if isinstance(rgb, dict):
        views = rgb
    elif len(cameras) == 1:
        views = {next(iter(cameras)): rgb}
    else:
        raise ValueError("multiple cameras require named inputs")
    if not cameras or set(views) != set(cameras):
        raise ValueError("provide each camera by its recorded source name")
    values = {"observation.state": x}
    for key, image in views.items():
        data = np.asarray(image)
        if data.ndim != 3 or data.shape[-1] != 3 or data.dtype != np.uint8:
            raise ValueError("expected HWC RGB bytes")
        values[key] = data
    return values


@lru_cache(maxsize=1)
def _load(provider):
    root = Path(__file__).resolve().parent
    if set(APPROVED) != {"edge.py", "edge_runtime.py", "bundle.json"}:
        raise ValueError("use the deploy.py from a standalone export")
    for name, expected in APPROVED.items():
        path = root / name
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"{name} missing or replaced")
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                raise ValueError(f"{name} changed after export")
    api = runpy.run_path(str(root / "edge_runtime.py"))
    doc = api["verify"](root, APPROVED["bundle.json"])
    session, _ = api["cpu_session"](root, doc, 2, api["optimization_mode"](doc), provider)
    return api, session, doc


def predict(state, images=None, *, rgb=None, provider="cpu"):
    """Return all action steps. Use rgb for one HWC image or images for source-keyed views."""
    if images is not None and rgb is not None:
        raise ValueError("provide each camera only once")
    api, session, doc = _load(provider)
    cameras = set(doc["contract"]["images"].values())
    if rgb is not None:
        if len(cameras) != 1 or isinstance(rgb, dict):
            raise ValueError("rgb requires a single camera array, use images for named views")
        images = rgb
    values = observations(state, images, cameras)
    return api["predict"](session, doc, values)[0]
