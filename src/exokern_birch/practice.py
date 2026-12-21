"""A reproducible, simulation-only learning exercise with held-out initial poses."""

import math
from argparse import Namespace
from importlib.metadata import version
from itertools import product
from pathlib import Path

import numpy as np

from . import scara
from .curation import audit
from .export import output_folder
from .outcomes import assess
from .skill.scripts import project
from .skill.scripts.engineer import read_json, require
from .station import Station, add_trial, file_hash, verified_take
from .streams import Profile, Sample, samples

# Define the assessment before fitting. Input is simulator pose at reset, never the final object state.
CENTER = (-0.066, -0.15, 0.0)
RADIUS = (0.042, 0.033, math.radians(10))
TRAIN = tuple(product((-1, 0, 1), (-1, 0, 1), (-1, 1)))
TEST = (
    (-0.8, -0.4, 0.5),
    (-0.45, 0.7, -0.3),
    (0.35, 0.75, 0.45),
    (0.75, -0.55, -0.6),
    (0.45, 0.25, 0.6),
    (-0.6, 0.03, 0.85),
    (-0.25, -0.6, -0.2),
    (0.1, -0.55, 0.35),
)
MODEL = "evidence/model.npz"
REPORT = "evidence/practice.json"


def physical(normalized):
    return [c + r * v for c, r, v in zip(CENTER, RADIUS, normalized, strict=True)]


def features(pose):
    x, y, a = ((v - c) / r for c, r, v in zip(CENTER, RADIUS, pose, strict=True))
    require(all(abs(k) <= 1.000001 for k in (x, y, a)), "outside the training workspace")
    return [1.0, x, y, a, x * x, y * y, x * y, x * a, y * a]


def profile():
    base = Profile.load(scara.ROOT / "demo.json").model_dump()
    base["state"]["names"] += ["initial_x", "initial_y", "initial_yaw"]
    base["state"]["units"] += ["m", "m", "rad"]
    base.update(
        cameras={},
        reference_tags={},
        criterion={"signal": "stable_on_fixture", "unit": "binary", "op": "eq", "target": 1.0},
        coverage={
            "x": ["left", "middle", "right"],
            "y": ["near", "middle", "far"],
            "angle": ["negative", "positive"],
        },
    )
    return Profile.model_validate(base)


def collect(root, index, normalized, intervention="none"):
    pose = physical(normalized)
    p = profile()
    station = Station(root, p, origin="simulation", source_id=f"practice-{index:02d}")

    def log(model, data, indices, i):
        stamp = 1_000_000_000 + i * 2_000_000
        station.ingest(Sample("state", stamp, scara.values(data.qpos[indices]) + tuple(pose)))
        station.ingest(Sample("action", stamp, scara.values(data.ctrl)))

    try:
        key = station.start()
        result = scara.experiment(pose=pose, intervention=intervention, record=log)
        station.stop()
        tags = {k: p.coverage[k][n + 1] for k, n in zip(("x", "y"), normalized[:2])}
        tags["angle"] = "positive" if normalized[2] > 0 else "negative"
        # Deliberately keep even false successes. The independent criterion must catch them.
        rec = station.decide(
            key, "keep", tags, "Endpoint reached" if result["reached"] else "Endpoint missed"
        )
    finally:
        station.close()
    project.append(
        root / f"evidence/outcomes/{key}.json",
        {
            "episode": key,
            "capture_sha256": rec["sha256"],
            "signal": "stable_on_fixture",
            "unit": "binary",
            "value": int(result["stable_on_fixture"]),
            "observed_by": "MuJoCo object pose, speed and fixture contacts after release",
        },
    )
    assess(root, key)
    return result


def training_data(root, selection):
    poses = []
    actions = []
    for key in selection["selected"]:
        rec, path = verified_take(root, key)
        require(
            rec["origin"] == "simulation" and rec["profile"] == profile().model_dump(),
            "wrong exercise input",
        )
        pose = None
        commands = []
        for sample in samples(path, profile()):
            if pose is None and sample.stream == "state":
                pose = sample.data[-3:]
            if sample.stream == "action":
                commands.append(sample.data)
        require(pose is not None and len(commands) == 951, "incomplete exercise")
        poses.append(pose)
        actions.append(commands)
    require(np.array_equal(poses, [physical(p) for p in TRAIN]), "training demonstrations changed")
    return np.asarray(poses), np.asarray(actions)


def fit(poses, actions):
    design = np.array([features(p) for p in poses])
    weights, _, rank, _ = np.linalg.lstsq(design, actions.reshape(len(actions), -1), rcond=None)
    require(rank == design.shape[1], "insufficient pose variation")
    return weights


def interpolate(points):
    """Interpolate the observed 100 Hz targets at the simulator's 500 Hz clock."""
    t = np.arange(4751)
    steps = np.arange(0, 4751, 5)
    traj = np.column_stack([np.interp(t, steps, y) for y in points.T])
    jaw = scara.STROKE * np.clip(traj[:, 4], 0.0, 1.0)
    return np.column_stack([traj[:, :4], jaw, jaw])


def replay(points, pose):
    result = scara.experiment(pose=pose, trajectory=interpolate(points))
    return {
        k: result[k]
        for k in ("reached", "stable_on_fixture", "opposing_contact", "lift_m", "tip_error_m")
    }


def evaluate(poses, actions, weights, *, reference):
    rows = []
    for p in TEST:
        pose = physical(p)
        require(not any(np.allclose(train, pose) for train in poses), "held-out pose reused")
        nearest = int(np.argmin(np.linalg.norm((poses - pose) / RADIUS, axis=1)))
        predicted = (np.asarray(features(pose)) @ weights).reshape(951, 5)
        row = {
            "input": pose,
            "nearest": replay(actions[nearest], pose),
            "regression": replay(predicted, pose),
        }
        if reference:
            result = scara.experiment(pose=pose)
            row["reference"] = {k: result[k] for k in row["nearest"]}
        rows.append(row)
    counts = {k: sum(row[k]["stable_on_fixture"] for row in rows) for k in rows[0] if k != "input"}
    return counts, rows


def snapshot(root):
    """Check the recorded project and use its immutable weights without fitting."""
    meta, events, _ = project.read(root)
    require(meta["demo"], "a simulation project is required")
    trial = next((e["trial"] for e in events if e.get("trial", {}).get("file") == REPORT), None)
    require(
        trial and project.digest(root, REPORT) == trial["sha256"],
        "exercise report missing or changed",
    )
    report = read_json((root / REPORT).read_bytes())
    require(project.digest(root, MODEL) == report["model_sha256"], "model changed")
    selected = audit(root)
    require(
        selected["selected"] == report["takes"] and selected["context"] == report["context"],
        "training set or project changed",
    )
    with np.load(root / MODEL, allow_pickle=False) as model:
        weights = model["weights"]
    require(
        weights.shape == (len(features(CENTER)), 951 * 5) and np.isfinite(weights).all(),
        "invalid transfer model",
    )
    weights.setflags(write=False)
    return report, selected, weights


def load_run(root):
    report, selected, weights = snapshot(root)
    poses, actions = training_data(root, selected)
    require(np.allclose(fit(poses, actions), weights, atol=1e-10, rtol=1e-9), "refit differs")
    return report, poses, actions, weights


def perceived(actual, offset_mm):
    require(
        len(offset_mm) == 2 and all(math.isfinite(x) and abs(x) <= 6 for x in offset_mm),
        "use a finite simulated observation offset of at most 6 mm per axis",
    )
    dx, dy = offset_mm
    result = [actual[0] + dx / 1000, actual[1] + dy / 1000, actual[2]]
    features(result)
    return result


def reference_path(pose):
    points = scara.waypoints((*pose[:2], scara.PICK[2]), pose[2], "none")
    return np.array([scara.target(i / 500, points) for i in range(4751)])


def planned(method, observation, poses, actions, weights):
    if method == "reference":
        return reference_path(observation)
    if method == "regression":
        return interpolate((np.asarray(features(observation)) @ weights).reshape(951, 5))
    nearest = int(np.argmin(np.linalg.norm((poses - observation) / RADIUS, axis=1)))
    return interpolate(actions[nearest])


def stress(root):
    report, poses, actions, weights = load_run(root)
    controls = report["attempts"]
    cases = []
    for offset in [(0, 0), (-2, 0), (2, 0), (0, -2), (0, 2), (-6, 0), (6, 0), (0, -6), (0, 6)]:
        outcomes = {}
        for method in ("reference", "nearest", "regression"):
            successes = []
            false_success = []
            for index, point in enumerate(TEST, 1):
                actual = physical(point)
                observation = perceived(actual, offset)
                inputs = planned(method, observation, poses, actions, weights)
                result = scara.experiment(pose=actual, trajectory=inputs)
                success = result["stable_on_fixture"]
                if offset == (0, 0):
                    require(
                        success == controls[index - 1][method]["stable_on_fixture"],
                        "control result changed",
                    )
                if success:
                    successes.append(index)
                elif result["reached"]:
                    false_success.append(index)
            outcomes[method] = {
                "successes": len(successes),
                "successful_trials": successes,
                "reached_but_failed": false_success,
            }
        cases.append({"offset_mm": list(offset), "results": outcomes})
    return {
        "basis": "simulation",
        "authority": "none",
        "hardware": "unverified",
        "model_sha256": report["model_sha256"],
        "versions": {k: version(k) for k in ("mujoco", "numpy", "exokern-birch")},
        "starts_per_offset": len(TEST),
        "cases": cases,
        "criterion": report["criterion"],
        "scope": "Fixed simulated observations shifted in base X and Y. True object poses unchanged. No sensor, calibration or hardware tolerance is certified.",
    }


def render_trial(root, output, trial, method, offset_mm=(0.0, 0.0)):
    """Generate an evaluation-only capture of one held-out attempt using the saved model."""
    require(type(trial) is int and 1 <= trial <= len(TEST), "unknown trial")
    require(method in ("regression", "nearest", "reference"), "unknown comparison method")
    require(
        output.suffix == ".mcap" and not output.exists() and not output.is_symlink(),
        "provide a new .mcap file",
    )
    report, poses, actions, weights = load_run(root)
    pose = physical(TEST[trial - 1])
    observation = perceived(pose, offset_mm)
    trajectory = planned(method, observation, poses, actions, weights)
    _, result = scara.render(
        output,
        pose=pose,
        trajectory=trajectory,
        purpose="evaluation",
        source_id=f"practice-test-{trial}-{method}-{offset_mm[0]:g}-{offset_mm[1]:g}",
    )
    return {
        "method": method,
        "trial": trial,
        "result": result,
        "hardware": "unverified",
        "basis": "simulation",
        "offset_mm": list(offset_mm),
        "matches_run": None
        if any(offset_mm)
        else result["stable_on_fixture"]
        == report["attempts"][trial - 1][method]["stable_on_fixture"],
    }


def verify(root):
    report, poses, actions, weights = load_run(root)
    counts, rows = evaluate(poses, actions, weights, reference=False)
    matches = all(
        r[k]["stable_on_fixture"] == old[k]["stable_on_fixture"]
        for r, old in zip(rows, report["attempts"], strict=True)
        for k in counts
    )
    return {
        "basis": "simulation",
        "hardware": "unverified",
        "authority": "none",
        "matches_run": matches,
        "successes": counts,
        "starts": len(rows),
        "model_sha256": report["model_sha256"],
    }


def run(destination: Path, lang="en"):
    with output_folder(destination) as root:
        project.initialize(
            root,
            Namespace(
                goal="Transfer a connector and verify stable placement",
                id="transfer",
                lang=lang,
                track="engineering",
                platform="arm",
                demo=True,
            ),
        )
        (root / "evidence/outcomes").mkdir()
        for i, pose in enumerate(TRAIN):
            collect(root, i, pose)
        controls = {
            op: collect(root, len(TRAIN) + n, (0, 0, 1), op)
            for n, op in enumerate(("miss", "early_release"))
        }
        data = audit(root)
        require(
            data["exclusions"].get("outcome_failed") == 2
            and data["exclusions"].get("missing_grip_close") == 1,
            "negative control failed",
        )
        poses, actions = training_data(root, data)
        weights = fit(poses, actions)
        np.savez(root / MODEL, weights=weights)
        counts, rows = evaluate(poses, actions, weights, reference=True)
        versions = {k: version(k) for k in ("mujoco", "numpy", "exokern-birch")}
        report = {
            "basis": "simulation",
            "hardware": "unverified",
            "authority": "none",
            "versions": versions,
            "model_sha256": file_hash(root / MODEL),
            "context": data["context"],
            "episodes": len(data["episodes"]),
            "selected": len(poses),
            "takes": data["selected"],
            "fit_poses": poses.tolist(),
            "exclusions": data["exclusions"],
            "negative_controls": controls,
            "test_poses": [r["input"] for r in rows],
            "successes": counts,
            "attempts": rows,
            "criterion": "At rest for at least 0.5 s on the fixture after release, within 4 mm and 4 degrees.",
            "scope": "Known initial pose in a fixed simulated cell. Open-loop interpolation only. No image inference, physical tolerances, perception error or hardware qualification.",
        }
        project.append(root / REPORT, report)
        (root / "REPORT.md").write_text(summary(report, lang), encoding="utf-8")
        meta, events, last = project.read(root)
        add_trial(
            root,
            meta,
            events,
            last,
            {
                "goal": meta["goal"],
                "basis": "simulation",
                "file": REPORT,
                "result": f"Stable transfers out of {len(rows)} starts: {counts}",
                "versions": str(versions),
                "countercheck": "Miss and early release rejected by final object measurement.",
                "uncertainty": report["scope"],
            },
        )
    return report


def summary(result, lang):
    de = lang == "de"

    def tr(en, ger):
        return ger if de else en

    counts = result["successes"]
    methods = {
        "nearest": tr("Nearest demonstration", "Ähnlichste Demonstration"),
        "regression": tr("Learned trajectory", "Gelernte Bewegung"),
        "reference": tr("Geometric reference", "Geometrische Referenz"),
    }
    lines = [
        "# " + tr("Simulated transfer", "Simulierte Ablage"),
        "",
        tr(
            "A transfer counts when the released part rests on the fixture for at least half a second within 4 mm and 4° of target.",
            "Die Ablage zählt, wenn das losgelassene Teil mindestens eine halbe Sekunde lang innerhalb von 4 mm und 4° am Ziel auf der Aufnahme ruht.",
        ),
        "",
        tr(
            "18 of 20 demonstrations passed. A missed grip and an early release both reached the planned tool pose but failed the independent part check.",
            "18 von 20 Demonstrationen bestanden. Beim Fehlgriff und beim vorzeitigen Loslassen erreichte das Werkzeug seine Zielpose. Die separate Prüfung des Werkstücks erkannte beide Fehler.",
        ),
        "",
        tr("## Eight new starts", "## Acht neue Startlagen"),
        "",
        tr("| Method | Stable placements |", "| Methode | Stabile Ablagen |"),
        "| --- | --- |",
    ]
    lines.extend(
        f"| {label} | {counts[key]} / {len(result['test_poses'])} |"
        for key, label in methods.items()
    )
    if counts["reference"] >= counts["regression"]:
        lines.extend(
            [
                "",
                tr(
                    "Keep the existing geometric solution. The learner did not improve the measured success rate.",
                    "Die bestehende geometrische Lösung beibehalten. Das Lernverfahren erhöhte die gemessene Erfolgsquote nicht.",
                ),
            ]
        )
    lines.extend(
        [
            "",
            tr(
                "The simulator provides the exact starting pose. Test measurement error and friction variability next. This exercise does not verify real-world performance.",
                "Die Simulation liefert die genaue Startpose. Als Nächstes Messfehler und schwankende Reibung prüfen. Die Leistung an echter Hardware ist offen.",
            ),
            "",
            tr("## Inspect the evidence", "## Belege prüfen"),
            "",
            tr(
                "From your project directory run the following commands.",
                "Im Projektordner kannst du die Ergebnisse mit diesen Befehlen prüfen.",
            ),
            "",
            "```sh",
            "birch audit .",
            "birch practice . --verify",
            "birch practice . --render trial.mcap --trial 1 --method regression",
            "birch replay . trial.mcap",
            "```",
            "",
            tr(
                "The two-camera render requires an OpenGL context. The numerical experiment runs without one.",
                "Die Wiedergabe mit zwei Kameras benötigt zum Rendern einen OpenGL-Kontext. Der Zahlenvergleich funktioniert auch ohne ihn.",
            ),
            "",
        ]
    )
    return "\n".join(lines)
