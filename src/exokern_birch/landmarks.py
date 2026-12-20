"""Check an existing rigid transform and a constant-velocity timing hypothesis offline."""

from hashlib import sha256
from importlib.metadata import version
from typing import Annotated, Literal

import numpy as np
from pydantic import Field

from .skill.scripts.engineer import read_json
from .streams import Contract, Name, require

Vec = Annotated[
    list[Annotated[float, Field(ge=-100000, le=100000)]], Field(min_length=3, max_length=3)
]


class Point(Contract):
    id: Name
    split: Literal["fit", "test"]
    source_m: Vec
    target_m: Vec


class Moving(Point):
    velocity_m_s: Vec


class Current(Contract):
    xyz_m: Vec
    xyzw: list[float] = Field(min_length=4, max_length=4)


class Case(Contract):
    source_frame: Name
    target_frame: Name
    current: Current
    tolerance_m: float = Field(gt=0, le=100)
    uncertainty_m: float = Field(gt=0, le=100)
    static: list[Point] = Field(min_length=1, max_length=10000)
    motion: list[Moving] = Field(default_factory=list, max_length=10000)


def arrays(points, split):
    rows = [p for p in points if p.split == split]
    return tuple(
        np.asarray([getattr(p, key) for p in rows]).reshape(-1, 3)
        for key in ("source_m", "target_m")
    )


def worst(errors):
    return float(np.linalg.norm(errors, axis=1).max(initial=0.0))


def analyze_motion(motion, rotation, translation, limit):
    samples = {}
    for split in ("fit", "test"):
        x, y = arrays(motion, split)
        velocity = np.asarray([p.velocity_m_s for p in motion if p.split == split]).reshape(-1, 3)
        speed = np.linalg.norm(velocity, axis=1)
        if len(x) < 2 or np.any(speed < 1e-9):
            return {
                "status": "ambiguous",
                "reason": "Need distinct nonzero velocities for fitting and checking.",
            }
        unit = velocity / speed[:, None]
        # Require opposing directions in both groups to expose a constant displacement.
        if np.min(unit @ unit[0]) >= 0:
            return {
                "status": "ambiguous",
                "reason": "Require motion in opposing directions in both partitions.",
            }
        samples[split] = (velocity, y - rotation.apply(x) - translation)
    v, delta = samples["fit"]
    offset = float(np.vdot(v, delta) / np.vdot(v, v))
    before = {k: worst(d) for k, (_, d) in samples.items()}
    after = {k: worst(d - speed * offset) for k, (speed, d) in samples.items()}
    status = (
        "within_tolerance"
        if max(before.values()) <= limit
        else "possible_time_offset"
        if max(after.values()) <= limit and before["fit"] > limit and before["test"] > limit
        else "unexplained"
    )
    return {
        "status": status,
        "offset_s": offset,
        "without_delay_max_m": before,
        "with_delay_max_m": after,
        "convention": "target minus transformed source equals target-frame velocity times offset. Verify independently.",
    }


def evaluate(path):
    try:
        from scipy.spatial.transform import Rotation
    except ImportError as exc:
        raise ValueError("install the kinematics extra for rigid landmark comparison") from exc
    require(
        path.is_file() and not path.is_symlink() and path.stat().st_size < 5000000,
        "use a small local point file",
    )
    raw = path.read_bytes()
    data = Case.model_validate(read_json(raw))
    points = data.static + data.motion
    require(
        data.source_frame != data.target_frame and len({p.id for p in points}) == len(points),
        "identify separate frames and unique independent points",
    )
    for key in ("source_m", "target_m"):
        require(
            len({tuple(getattr(p, key)) for p in data.static}) == len(data.static),
            "repeated static coordinates, reserve independent points",
        )
    require(abs(np.linalg.norm(data.current.xyzw) - 1) < 1e-6, "use [x,y,z,w] with unit norm")
    x, y = arrays(data.static, "fit")
    u, v = arrays(data.static, "test")
    geometry = {"status": "ambiguous", "fit": len(x), "test": len(u)}
    out = {
        "source_frame": data.source_frame,
        "target_frame": data.target_frame,
        "input_sha256": sha256(raw).hexdigest(),
        "basis": "calculation",
        "clock_alignment": "unverified",
        "hardware": "unverified",
        "authority": "none",
        "scipy": version("scipy"),
        "geometry": geometry,
        "motion": {"status": "unverified"},
        "tolerance_m": data.tolerance_m,
        "uncertainty_m": data.uncertainty_m,
        "scope": "Rigid corresponding 3D points in metres. Motion assumes locally constant velocity. This is neither a clock reference nor a device configuration.",
    }
    for pts in (x, y, u, v):
        if len(pts) < 3:
            geometry["reason"] = "Use at least three independent points in each partition."
            return out
        spread = np.linalg.svd(pts - pts.mean(axis=0), compute_uv=False) / np.sqrt(len(pts))
        if spread[1] <= max(data.uncertainty_m, spread[0] * 1e-8):
            geometry["reason"] = (
                "Points are collinear or lack spread above the reported uncertainty."
            )
            return out
        if spread[2] <= data.uncertainty_m:
            geometry["limited_depth"] = True
    current = Rotation.from_quat(data.current.xyzw)
    r, _ = Rotation.align_vectors(y - y.mean(axis=0), x - x.mean(axis=0))
    t = y.mean(axis=0) - r.apply(x.mean(axis=0))

    def compare(rotation, translation):
        return tuple(worst(b - rotation.apply(a) - translation) for a, b in ((x, y), (u, v)))

    prior = compare(current, data.current.xyz_m)
    candidate = compare(r, t)
    limit = data.tolerance_m - data.uncertainty_m
    geometry.update(
        current_fit_max_m=prior[0],
        current_test_max_m=prior[1],
        candidate_fit_max_m=candidate[0],
        candidate_test_max_m=candidate[1],
        candidate={"xyz_m": t.tolist(), "xyzw": r.as_quat().tolist()},
    )
    if max(prior) <= limit:
        geometry["status"] = "retain_current"
        r, t = current, data.current.xyz_m
    elif max(candidate) <= limit:
        geometry["status"] = "candidate_supported"
    else:
        geometry["status"] = "unresolved"
        return out
    if data.motion:
        out["motion"] = analyze_motion(data.motion, r, t, limit)
    return out
