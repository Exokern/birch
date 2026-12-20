"""Bounded offline tool-pose check using Pinocchio. No meshes, network or controller."""

import xml.etree.ElementTree as ET
from dataclasses import dataclass
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path

import numpy as np
from pydantic import Field

from .skill.scripts.engineer import read_json
from .streams import Contract, Name, require


class Transform(Contract):
    xyz_m: list[float] = Field(min_length=3, max_length=3)
    xyzw: list[float] | None


class Request(Contract):
    base: Name
    tip: Name
    tool: Transform
    target: Transform
    position_tolerance_m: float = Field(gt=0, le=1)
    orientation_tolerance_rad: float | None = Field(default=None, gt=0, le=np.pi)
    starts: int = Field(default=12, ge=1, le=64)
    seed: dict[str, float] | None = None


@dataclass
class Step:
    name: str
    link: str
    kind: str
    xyz: np.ndarray
    rpy: np.ndarray
    axis: np.ndarray
    limits: tuple[float, float] | None


def numbers(text: str):
    values = np.array([float(v) for v in text.split()])
    require(
        values.shape == (3,) and np.isfinite(values).all() and np.max(np.abs(values)) <= 1e5,
        "invalid URDF vector",
    )
    return values


def one(node, tag, optional=False):
    children = node.findall(tag)
    require(len(children) == 1 or (optional and not children), "expected one URDF " + tag)
    return children[0] if children else None


def chain(raw, request):
    try:
        from defusedxml.ElementTree import fromstring
    except ImportError as exc:
        raise ValueError("install the kinematics extra for URDF support") from exc

    try:
        tree = fromstring(raw, forbid_dtd=True)
    except (ValueError, KeyError, ET.ParseError) as exc:
        raise ValueError("use a plain, expanded URDF with no document type") from exc
    require(tree.tag == "robot", "expected a URDF robot")
    links = [item.get("name") for item in tree.findall("link")]
    require(all(links) and len(set(links)) == len(links) <= 2000, "invalid URDF links")
    require(
        request.base in links and request.tip in links and request.base != request.tip,
        "use distinct, named base and tip links from the URDF",
    )
    parents = {}
    joints = set()
    for node in tree.findall("joint"):
        child = one(node, "child").get("link")
        parent = one(node, "parent").get("link")
        require(
            child in links
            and parent in links
            and child not in parents
            and node.get("name")
            and node.get("name") not in joints,
            "invalid URDF joint tree",
        )
        parents[child] = (node, parent)
        joints.add(node.get("name"))
    steps = []
    cursor = request.tip
    seen = set()
    while cursor != request.base:
        require(
            cursor in parents and cursor not in seen and len(seen) < 80,
            "tip must descend from base",
        )
        seen.add(cursor)
        node, parent = parents[cursor]
        kind = node.get("type")
        require(
            kind in ("fixed", "revolute", "prismatic") and node.find("mimic") is None,
            "use independent fixed, bounded revolute or prismatic joints",
        )
        origin = one(node, "origin", True)
        attrs = {} if origin is None else origin.attrib
        require(set(attrs) <= {"xyz", "rpy"}, "unsupported joint transform")
        xyz = numbers(attrs.get("xyz", "0 0 0"))
        rpy = numbers(attrs.get("rpy", "0 0 0"))
        axis = np.zeros(3)
        limits = None
        if kind != "fixed":
            axis_node = one(node, "axis", True)
            axis = numbers("1 0 0" if axis_node is None else axis_node.get("xyz", ""))
            require(abs(np.linalg.norm(axis) - 1) < 1e-5, "expected a unit joint axis")
            axis /= np.linalg.norm(axis)
            limit = one(node, "limit")
            lo = float(limit.get("lower", "nan"))
            hi = float(limit.get("upper", "nan"))
            require(np.isfinite([lo, hi]).all(), "supply finite hard joint limits")
            if (soft := one(node, "safety_controller", True)) is not None:
                lower = float(soft.get("soft_lower_limit", lo))
                upper = float(soft.get("soft_upper_limit", hi))
                require(np.isfinite([lower, upper]).all(), "invalid soft bounds")
                lo = max(lo, lower)
                hi = min(hi, upper)
            require(-1e5 <= lo < hi <= 1e5, "empty or out-of-range joint interval")
            limits = (lo, hi)
        steps.append(Step(node.get("name"), cursor, kind, xyz, rpy, axis, limits))
        cursor = parent
    return steps[::-1]


def skeleton(steps):
    # Only the selected kinematic chain reaches the native library. Do not resolve packages,
    # load mesh references or expand external XML. Joint order is verified after construction.
    def vector(a):
        return " ".join(str(float(x)) for x in a)

    root = ET.Element("robot", name="chain")
    ET.SubElement(root, "link", name="link0")
    for i, s in enumerate(steps):
        ET.SubElement(root, "link", name=f"link{i + 1}")
        j = ET.SubElement(root, "joint", name=f"joint{i}", type=s.kind)
        ET.SubElement(j, "parent", link=f"link{i}")
        ET.SubElement(j, "child", link=f"link{i + 1}")
        ET.SubElement(j, "origin", xyz=vector(s.xyz), rpy=vector(s.rpy))
        if s.limits:
            ET.SubElement(j, "axis", xyz=vector(s.axis))
            # Required by the URDF parser, never used for dynamics or execution.
            ET.SubElement(
                j, "limit", lower=str(s.limits[0]), upper=str(s.limits[1]), effort="0", velocity="0"
            )
    return ET.tostring(root, encoding="unicode")


def solve(urdf: Path, pose: Path):
    try:
        import pinocchio as pin
        from scipy.optimize import least_squares
        from scipy.spatial.transform import Rotation
    except ImportError as exc:
        raise ValueError("install the kinematics extra for local reach checks") from exc
    require(
        urdf.is_file()
        and not urdf.is_symlink()
        and urdf.stat().st_size < 5_000_000
        and pose.is_file()
        and not pose.is_symlink()
        and pose.stat().st_size < 100_000,
        "provide a small local URDF and target",
    )
    raw = urdf.read_bytes()
    request = Request.model_validate(read_json(pose.read_bytes()))
    attached, goal = request.tool, request.target
    require(
        attached.xyzw is not None
        and (goal.xyzw is None) == (request.orientation_tolerance_rad is None),
        "give tool rotation, and a tolerance only for a specified target orientation",
    )
    for t in (attached, goal):
        require(
            t.xyzw is None or (len(t.xyzw) == 4 and abs(np.linalg.norm(t.xyzw) - 1) < 1e-6),
            "use a normalized quaternion [x, y, z, w]",
        )
        require(np.max(np.abs(t.xyz_m)) <= 1e5, "check metres and reference frames")
    steps = chain(raw, request)
    moving = [s for s in steps if s.limits]
    require(1 <= len(moving) <= 24, "need one to 24 independent moving joints")
    model = pin.buildModelFromXML(skeleton(steps))
    require(
        list(model.names)[1:] == [f"joint{i}" for i, s in enumerate(steps) if s.limits]
        and model.nq == len(moving),
        "unsupported kinematic chain",
    )
    data = model.createData()
    idx = model.getFrameId(f"link{len(steps)}", pin.FrameType.BODY)
    tool = Rotation.from_quat(attached.xyzw)
    target = None if goal.xyzw is None else Rotation.from_quat(goal.xyzw)
    lo, hi = np.array([s.limits for s in moving]).T
    initial = lo + (hi - lo) * 0.5
    if request.seed is not None:
        require(
            set(request.seed) == {s.name for s in moving},
            "supply exactly the moving joint names in the chain",
        )
        initial = np.array([request.seed[s.name] for s in moving])
        require(np.all((lo <= initial) & (initial <= hi)), "seed outside allowed joint range")

    def forward(q):
        pin.framesForwardKinematics(model, data, q)
        frame = data.oMf[idx]
        rot = Rotation.from_matrix(frame.rotation)
        return frame.translation + rot.apply(attached.xyz_m), rot * tool

    def errors(p, r):
        delta = p - goal.xyz_m
        turn = None if target is None else (target.inv() * r).as_rotvec()
        return delta, turn

    def residual(q):
        delta, turn = errors(*forward(q))
        values = delta / request.position_tolerance_m
        return (
            values
            if turn is None
            else np.concatenate((values, turn / request.orientation_tolerance_rad))
        )

    rng = np.random.default_rng(0)
    best = None
    attempts = 0
    for i in range(request.starts):
        q0 = initial if i == 0 else rng.uniform(lo, hi)
        attempts += 1
        result = least_squares(residual, q0, bounds=(lo, hi), max_nfev=250)
        values = residual(result.x)
        score = max(np.linalg.norm(values[:3]), np.linalg.norm(values[3:]))
        if best is None or score < best[0]:
            best = (score, result.x)
        if score <= 1:
            break
    q = best[1]
    require(np.all((lo <= q) & (q <= hi)), "candidate outside bounds")
    # Recompose the transforms separately, including fixed joints and tool in local coordinates.
    r = Rotation.identity()
    p = np.zeros(3)
    coords = iter(q)
    for s in steps:
        p += r.apply(s.xyz)
        r = r * Rotation.from_euler("xyz", s.rpy)
        if s.kind == "revolute":
            r = r * Rotation.from_rotvec(s.axis * next(coords))
        if s.kind == "prismatic":
            p += r.apply(s.axis * next(coords))
    p += r.apply(attached.xyz_m)
    r = r * tool
    position, rotation = forward(q)
    discrepancy = float(np.linalg.norm(position - p))
    disagreement = float((rotation.inv() * r).magnitude())
    require(discrepancy < 1e-8 and disagreement < 1e-8, "independent forward calculations disagree")
    delta, turn = errors(p, r)
    distance = float(np.linalg.norm(delta))
    angle = None if turn is None else float(np.linalg.norm(turn))
    found = (
        best[0] <= 1
        and distance <= request.position_tolerance_m
        and (angle is None or angle <= request.orientation_tolerance_rad)
    )
    return {
        "basis": "calculation",
        "authority": "none",
        "hardware": "unverified",
        "collision_check": "unverified",
        "status": "witness" if found else "not_found",
        "attempts": attempts,
        "urdf_sha256": sha256(raw).hexdigest(),
        "request": request.model_dump(),
        "versions": {v: version(v) for v in ("pin", "scipy", "numpy")},
        "chain": [s.link for s in steps],
        "position_error_m": distance,
        "orientation_error_rad": angle,
        "cross_check_m": discrepancy,
        "cross_check_rad": disagreement,
        "achieved": {"xyz_m": p.tolist(), "xyzw": r.as_quat().tolist()},
        "configuration": {
            s.name: {
                "value": float(v),
                "unit": "rad" if s.kind == "revolute" else "m",
                "bounds": list(s.limits),
                "margin": float(min(v - s.limits[0], s.limits[1] - v)),
            }
            for s, v in zip(moving, q)
        },
        "scope": "Selected URDF chain and static joint ranges only. No path, collision, calibration, load or safety checks. A missed solution leaves reachability open.",
    }
