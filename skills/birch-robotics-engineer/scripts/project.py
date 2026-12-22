"""Local, append-only project history. No device access or control authority."""

import argparse
import json
import os
import re
import tempfile
from contextlib import contextmanager
from datetime import UTC, datetime
from hashlib import sha256
from html import escape
from pathlib import Path

if __package__:
    from .engineer import read_json, require
else:
    # A portable skill can run under python -I. Resolve only the bundled helper
    # without adding either the project or the caller's directory to sys.path.
    from runpy import run_path

    _helper = run_path(str(Path(__file__).resolve().with_name("engineer.py")))
    read_json, require = _helper["read_json"], _helper["require"]

# These are evidence categories. Completing them grants no operating permission.
STEPS = [
    (
        "identity",
        "Hardware identifizieren",
        "Identify hardware",
        ("arm", "controller", "supply_label", "kit", "computer", "country", "manual"),
    ),
    ("mounting", "Mechanische Befestigung prüfen", "Review mechanical mounting", ("mounting",)),
    (
        "electrical",
        "Stromversorgung und Verkabelung klären",
        "Review supply and cabling",
        ("electrical",),
    ),
    ("safeguards", "Sicherheitseinrichtungen prüfen", "Review safeguards", ("safeguards",)),
    ("network", "Netzwerkverbindung dokumentieren", "Document network connectivity", ("network",)),
    ("webapp", "Bedienoberfläche prüfen", "Check operator interface", ("webapp",)),
    ("versions", "Software und Firmware abgleichen", "Check software and firmware", ("versions",)),
    (
        "commissioning_plan",
        "Erstinbetriebnahme vorbereiten",
        "Review commissioning plan",
        ("commissioning_plan",),
    ),
    ("sdk", "SDK einrichten und prüfen", "Check development environment", ("sdk",)),
    ("application", "Erste eigene Anwendung testen", "Test first application", ("application",)),
]
PROOF = {
    "arm": {"nameplate", "manufacturer"},
    "controller": {"nameplate", "manufacturer"},
    "supply_label": {"nameplate", "manufacturer"},
    "manual": {"manual"},
    "kit": {"inspection"},
    "computer": {"user", "inspection"},
    "country": {"user"},
    **{key: {"review"} for key in ("mounting", "electrical", "safeguards", "commissioning_plan")},
    **{
        key: {"test", "measurement"}
        for key in ("network", "webapp", "versions", "sdk", "application")
    },
}
REQUIRES = {
    "supply_label": ("controller",),
    "manual": ("controller", "arm"),
    "mounting": ("arm", "country"),
    "electrical": ("supply_label", "kit", "manual", "country"),
    "safeguards": ("mounting", "electrical"),
    "network": ("controller", "computer"),
    "webapp": ("network",),
    "versions": ("controller", "arm"),
    "commissioning_plan": ("safeguards", "versions", "webapp"),
    "sdk": ("versions", "computer"),
    "application": ("sdk", "commissioning_plan"),
}
WATCH = {
    "mounting": ("fixture", "tool", "base"),
    "electrical": ("power_source", "cabling"),
    "safeguards": ("camera", "tool", "layout", "payload", "firmware", "safety_config", "gripper"),
    "versions": ("firmware",),
    "application": (
        "camera",
        "calibration",
        "model",
        "dataset",
        "gripper",
        "tool",
        "program",
        "environment",
    ),
}
UNCONFIRMED = {"reported", "unreadable", "conflict", "unknown"}
SOURCES = UNCONFIRMED | {
    "manual",
    "nameplate",
    "inspection",
    "user",
    "manufacturer",
    "measurement",
    "review",
    "test",
}
BASIS = {"calculation", "simulation", "observation", "bench", "operation", "documentation"}


def evidence_plan(meta):
    """Translate a typical manipulator checklist into a platform-specific evidence graph."""
    if meta["track"] != "unboxing":
        return [], {}, {}, {}
    if meta["platform"] == "arm":
        return STEPS, PROOF, REQUIRES, WATCH
    mapping = {
        "arm": "robot",
        "mounting": "installation",
        "webapp": "operator_interface",
        "sdk": "development",
        "network": "link",
    }

    def name(key):
        return mapping.get(key, key)

    mobile = meta["platform"] == "mobile"
    titles = {
        "installation": (
            ("Fahrbereich und Ladestation prüfen", "Review travel area and docking station")
            if mobile
            else ("Aufstellung und Umgebung prüfen", "Review setup and surroundings")
        ),
        "electrical": (
            ("Akku, Ladegerät und Verkabelung abgleichen", "Check battery, charger and cabling")
            if mobile
            else ("Energieversorgung und Leitungen prüfen", "Review energy sources and connections")
        ),
        "link": ("Kommunikationsweg prüfen", "Review communication path"),
        "development": ("Entwicklungsumgebung prüfen", "Check development environment"),
    }
    steps = [
        (name(k), *titles.get(name(k), (de, en)), tuple(map(name, fields)))
        for k, de, en, fields in STEPS
    ]
    proof = {name(k): v for k, v in PROOF.items()}
    required = {name(k): tuple(map(name, v)) for k, v in REQUIRES.items()}
    watched = {name(k): tuple(map(name, v)) for k, v in WATCH.items()}
    if mobile:
        watched["installation"] += ("route", "map", "dock", "terrain")
        watched["electrical"] += ("battery", "charger")
        watched["safeguards"] += ("scanner", "navigation", "speed_limits")
    return steps, proof, required, watched


def impact(meta, record, changed):
    """Calculate a hypothetical change without appending anything or predicting failures."""
    require(changed and all(map(identifier, changed)), "use fact identifiers")
    _, _, required, watched = evidence_plan(meta)
    deps = {
        k: set(v.get("depends_on", ())) | set(required.get(k, ())) | set(watched.get(k, ()))
        for k, v in record["facts"].items()
    }
    initial = set(changed)
    affected = initial.copy()
    while True:
        more = {k for k, inputs in deps.items() if affected & inputs} - affected
        if not more:
            break
        affected.update(more)
    trials = [
        t["revision"] for t in record["trials"] if affected.intersection(t.get("depends_on", ()))
    ]
    return {
        "project": record["project"],
        "revision": record["revision"],
        "changed": sorted(initial),
        "mapped": bool(affected - initial or trials or initial.intersection(deps)),
        "recheck": sorted(affected - initial),
        "trials": trials,
        "scope": "Declared dependencies only. A flagged check needs re-evaluation. Actual impairment is unverified.",
        "authority": "none",
    }


def text(value):
    return isinstance(value, str) and bool(value.strip())


def identifier(value):
    return text(value) and re.fullmatch(r"[a-z][a-z0-9_.-]{0,63}", value)


def now():
    return datetime.now(UTC).isoformat(timespec="seconds")


def encode(obj):
    return (
        json.dumps(obj, indent=2, ensure_ascii=False, sort_keys=True, allow_nan=False) + "\n"
    ).encode()


def append(path, record):
    # The final link is atomic and cannot replace an existing revision.
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        tmp = Path(stream.name)
        try:
            stream.write(encode(record))
            stream.flush()
            os.fsync(stream.fileno())
            os.link(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)


def initialize(root, args):
    require(identifier(args.id) and text(args.goal), "use a project slug and a goal")
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    (root / ".gitignore").write_text("*\n", encoding="utf8")
    (root / "evidence").mkdir(mode=0o700)
    (root / "history").mkdir(mode=0o700)
    append(
        root / "project.json",
        {
            "schema": 1,
            "project": args.id,
            "goal": args.goal,
            "lang": args.lang,
            "track": args.track,
            "platform": getattr(args, "platform", "general"),
            "demo": args.demo,
            "created": now(),
        },
    )


def file_hash(path: Path):
    require(path.is_file() and not path.is_symlink(), "missing recording or unsafe link")
    before = path.stat()
    h = sha256()
    count = 0
    with path.open("rb") as fp:
        for block in iter(lambda: fp.read(1024 * 1024), b""):
            h.update(block)
            count += len(block)
    after = path.stat()
    require(
        count == before.st_size == after.st_size
        and before.st_dev == after.st_dev
        and before.st_ino == after.st_ino
        and before.st_mtime_ns == after.st_mtime_ns
        and not path.is_symlink(),
        f"{path.name} was incomplete or changed during reading. Verify a complete local copy.",
    )
    return h.hexdigest()


def evidence_path(root, filename):
    require(text(filename), "evidence file required")
    rel = Path(filename)
    require(
        len(rel.parts) >= 2 and rel.parts[0] == "evidence" and ".." not in rel.parts,
        "use a file inside this project's evidence folder",
    )
    path = root
    for part in rel.parts:
        path = path / part
        require(not path.is_symlink(), "evidence symlink rejected")
    require(path.is_file() and path.stat().st_size > 0, "need a nonempty evidence file")
    return path


def digest(root, filename):
    return file_hash(evidence_path(root, filename))


EPISODE_FILE = re.compile(r"evidence/episodes/([0-9]{6,10})/decision\.json")
OUTCOME_FILE = re.compile(r"evidence/outcomes/([0-9]{6,10})\.json")
DECISION_FIELDS = {"decision", "tags", "note", "signals_accepted", "exportable"}


def context_hash(record):
    # Additional trials do not change the hardware or the current task.
    technical = {"facts": record["facts"], "goal": record["goal"]}
    return sha256(encode(technical)).hexdigest()


def recorded_json(root, filename, expected):
    require(expected is not None, "unindexed record")
    path = evidence_path(root, filename)
    data = path.read_bytes()
    require(sha256(data).hexdigest() == expected, f"unindexed or changed {path.name}")
    obj = read_json(data)
    require(isinstance(obj, dict), "expected a JSON object")
    return obj


class LinkChanged(ValueError):
    """A linked file was missing, unreadable or inconsistent with its recorded value."""


@contextmanager
def checking(kind):
    try:
        yield
    except (OSError, ValueError, KeyError, TypeError, RecursionError) as exc:
        raise LinkChanged(f"{kind}_changed") from exc


def checked_decision(root, key, expected, *, check_file=file_hash):
    """Follow a saved decision to the complete review and actual capture, without decoding it."""
    require(re.fullmatch("[0-9]{6,10}", key), "invalid episode ID")
    folder = f"evidence/episodes/{key}"
    with checking("decision"):
        record = recorded_json(root, f"{folder}/decision.json", expected)
        require(record["id"] == key and "sha256" in record, "wrong recording")
    with checking("review"):
        review = {k: v for k, v in record.items() if k not in DECISION_FIELDS}
        # The recorder wrote this exact snapshot via append(). Stream the file as-is.
        require(
            digest(root, f"{folder}/review.json") == sha256(encode(review)).hexdigest(),
            "review changed",
        )
    with checking("recording"):
        if record["sha256"] is not None:
            capture = evidence_path(root, f"{folder}/capture.mcap")
            require(check_file(capture) == record["sha256"], "recording changed")
        else:
            require(not record["signals_accepted"], "missing recording")
    return record


def check_trial_links(root, result):
    """Recheck recorder links in history order. An unrelated note cannot invalidate a take."""
    context = context_hash(result)
    recordings = {}
    measured = set()
    for trial in result["trials"]:
        path = trial["file"]
        decision = EPISODE_FILE.fullmatch(path)
        outcome = OUTCOME_FILE.fullmatch(path)
        if decision:
            key = decision[1]
            recordings.pop(key, None)
            measured.discard(key)
        if outcome:
            measured.discard(outcome[1])
        if trial["status"] != "documented":
            continue
        problems = trial["review"]
        try:
            if decision:
                record = checked_decision(root, key, trial["sha256"])
                if record["project"] != result["project"] or record["context"] != context:
                    problems.append("context_changed")
                elif record["sha256"] is not None:
                    recordings[key] = record["sha256"]
            elif outcome:
                key = outcome[1]
                data = recorded_json(root, path, trial["sha256"])
                if (
                    key not in recordings
                    or data["episode"] != key
                    or data["capture_sha256"] != recordings[key]
                ):
                    problems.append(f"episode:{key}")
                else:
                    measured.add(key)
            elif path == "evidence/practice.json" and result["demo"]:
                report = recorded_json(root, path, trial["sha256"])
                if report["context"] != context:
                    problems.append("context_changed")
                for key in report["takes"]:
                    if key not in measured:
                        problems.append(f"episode:{key}")
                with checking("model"):
                    require(
                        digest(root, "evidence/model.npz") == report["model_sha256"],
                        "model changed",
                    )
        except LinkChanged as exc:
            problems.append(str(exc))
        except (OSError, ValueError, KeyError, TypeError, RecursionError):
            problems.append("linked_evidence_changed")
        if problems:
            trial["status"] = "stale"


def updated(root, event, meta, rev):
    require(
        set(event) <= {"project", "base", "demo", "changes", "trial", "next_question", "goal"},
        "unknown event key",
    )
    require(
        event["project"] == meta["project"] and event["demo"] is meta["demo"],
        "wrong project or demonstration mode",
    )
    require(
        type(event["base"]) is int and event["base"] == rev, "project has changed, reread status"
    )
    changes = event.get("changes", {})
    require(
        isinstance(changes, dict)
        and (changes or "trial" in event or "goal" in event or "next_question" in event),
        "empty record",
    )
    if "goal" in event:
        require(text(event["goal"]), "goal must be text")
    if "next_question" in event:
        require(isinstance(event["next_question"], str), "question must be text")
    for key, field in changes.items():
        require(identifier(key) and isinstance(field, dict), "invalid fact key or value")
        require(
            set(field) <= {"value", "source", "file", "reviewer", "depends_on"}, "unknown fact key"
        )
        source = field["source"]
        require(
            source in SOURCES and text(field["value"]), "invalid evidence source or missing value"
        )
        if source not in UNCONFIRMED:
            require(
                text(field.get("reviewer")),
                "attribute documented facts to a real reviewer or test owner",
            )
            require("file" in field, "documented facts need an evidence record")
    if "trial" in event:
        trial = event["trial"]
        require(
            set(trial)
            <= {
                "goal",
                "artifacts",
                "basis",
                "result",
                "file",
                "depends_on",
                "countercheck",
                "uncertainty",
                "versions",
            },
            "unknown trial key",
        )
        require(
            trial["basis"] in BASIS and all(text(trial[k]) for k in ("goal", "result", "file")),
            "invalid trial",
        )
        require(
            all(text(trial[k]) for k in ("countercheck", "uncertainty", "versions") if k in trial),
            "invalid trial detail",
        )
        if "artifacts" in trial:
            files = trial["artifacts"]
            require(isinstance(files, dict) and files, "provide artifact paths and SHA-256 digests")
            for name, expected in files.items():
                require(
                    name == Path(name).as_posix()
                    and name != trial["file"]
                    and isinstance(expected, str)
                    and re.fullmatch("[0-9a-f]{64}", expected)
                    and digest(root, name) == expected,
                    "artifact missing or different from the tested file",
                )
    records = list(changes.values()) + ([event["trial"]] if "trial" in event else [])
    for item in records:
        deps = item.get("depends_on", [])
        require(isinstance(deps, list) and all(map(identifier, deps)), "invalid dependency list")
        if "file" in item:
            item["sha256"] = digest(root, item["file"])
    return dict(event, recorded=now())


def read(root):
    require(
        not root.is_symlink()
        and not (root / "history").is_symlink()
        and (root / "history").is_dir(),
        "expected a project with local history",
    )
    header = root / "project.json"
    require(not header.is_symlink(), "invalid project header")
    data = header.read_bytes()
    meta = read_json(data)
    require(
        meta["schema"] == 1 and meta["track"] in ("unboxing", "engineering"),
        "unknown project format",
    )
    require(
        meta.get("platform", "arm") in ("arm", "mobile", "general")
        and type(meta["demo"]) is bool
        and meta["lang"] in ("de", "en")
        and identifier(meta["project"])
        and text(meta["goal"]),
        "invalid project header",
    )
    meta.setdefault("platform", "arm")
    previous = sha256(data).hexdigest()
    events = []
    for i, path in enumerate(sorted((root / "history").glob("*.json"))):
        require(path.name == f"{i + 1:08d}.json" and not path.is_symlink(), "history gap or link")
        raw = path.read_bytes()
        record = read_json(raw)
        require(
            record["previous"] == previous
            and record["digest"] == sha256(encode(record["event"])).hexdigest(),
            "history mismatch",
        )
        event = record["event"]
        require(
            event["base"] == i
            and event["project"] == meta["project"]
            and event["demo"] is meta["demo"],
            "event mismatch",
        )
        events.append(event)
        previous = sha256(raw).hexdigest()
    return meta, events, previous


def status(root, meta, events, *, include_trials=True):
    current = {}
    steps, proof, required, watched = evidence_plan(meta)
    last_goal = 0
    trials = []
    out = dict(meta, revision=len(events), next_question="", authority="none")
    for rev, event in enumerate(events, 1):
        if "goal" in event and event["goal"] != out["goal"]:
            last_goal = rev
        for k in ("next_question", "goal"):
            if k in event:
                out[k] = event[k]
        for key, field in event.get("changes", {}).items():
            current[key] = dict(field, revision=rev)
        if include_trials and "trial" in event:
            trials.append(dict(event["trial"], revision=rev))
    cache = {}
    active = set()
    facts = {}

    def fingerprint(filename):
        if filename not in cache:
            try:
                cache[filename] = digest(root, filename)
            except (ValueError, OSError):
                cache[filename] = None
        return cache[filename]

    def evaluate(item, required, optional):
        problems = []
        if "file" in item and fingerprint(item["file"]) != item.get("sha256"):
            problems.append("evidence_changed")
        changed = [
            name
            for name, expected in item.get("artifacts", {}).items()
            if fingerprint(name) != expected
        ]
        if changed:
            problems.append("artifact_changed")
            item = dict(item, changed_artifacts=changed)
        for dep in sorted(
            set(required) | set(item.get("depends_on", [])) | (set(optional) & current.keys())
        ):
            if (
                dep not in current
                or resolve(dep)["status"] != "documented"
                or current[dep]["revision"] > item["revision"]
            ):
                problems.append(dep)
        return dict(item, status="stale" if problems else "documented", review=problems)

    def resolve(key):
        if key in facts:
            return facts[key]
        require(key not in active, "circular evidence dependency")
        active.add(key)
        field = current[key]
        source = field["source"]
        record = evaluate(field, required.get(key, ()), watched.get(key, ()))
        if key == "application" and last_goal > field["revision"]:
            record["status"] = "stale"
            record["review"].append("goal")
        if source in UNCONFIRMED:
            record["status"] = source
        elif key in proof and source not in proof[key]:
            record["status"] = "unconfirmed"
            record["review"].append("source")
        facts[key] = record
        active.remove(key)
        return record

    for key in current:
        resolve(key)
    out["facts"] = facts
    out["trials"] = [evaluate(t, (), ()) for t in trials]
    for trial in out["trials"]:
        if last_goal > trial["revision"]:
            trial["status"] = "stale"
            trial["review"].append("goal")
    if trials:
        check_trial_links(root, out)
    out["next"] = None
    out["steps"] = []
    if meta["track"] == "unboxing":
        for key, de, en, fields in steps:
            missing = [f for f in fields if facts.get(f, {}).get("status") != "documented"]
            if missing and not out["next"]:
                out["next"] = key
            state = (
                "documented" if not missing else ("current" if out["next"] == key else "pending")
            )
            out["steps"].append(
                {
                    "id": key,
                    "title": de if meta["lang"] == "de" else en,
                    "missing": missing,
                    "status": state,
                }
            )
    return out


def markdown(result):
    de = result["lang"] == "de"
    lines = [
        "# " + result["project"] + (" · DEMO" if result["demo"] else ""),
        "",
        result["goal"],
        "",
        (
            "Keine Freigabe für Strom, Bewegung oder Schutzfunktionen."
            if de
            else "No authorization for power, motion or safety changes."
        ),
        "",
        ("| Schritt | Status |" if de else "| Step | Status |"),
        "| --- | --- |",
    ]
    labels = {
        "current": "🔵 Aktuell" if de else "🔵 Current",
        "pending": "⚪ Offen" if de else "⚪ Pending",
        "documented": "✅ Dokumentiert" if de else "✅ Documented",
    }
    for step in result["steps"]:
        lines.append(f"| {step['title']} | {labels[step['status']]} |")
    if not result["steps"]:
        lines = lines[:-2]
    pending = [key for key, f in result["facts"].items() if f["status"] != "documented"]
    if pending:
        lines += [
            "",
            ("Noch zu prüfen" if de else "To review") + " · " + ", ".join(sorted(pending)),
        ]

    def cell(value):
        return escape(" ".join(value.split())).replace("|", "&#124;")

    if result["facts"]:
        lines += [
            "",
            "| Merkmal | Stand | Nachweis |" if de else "| Fact | Value | Evidence |",
            "| --- | --- | --- |",
        ]
        for k, info in sorted(result["facts"].items()):
            lines.append(f"| {k} | {cell(info['value'])} | {info['source']} · {info['status']} |")
    if result["trials"]:
        stale = [t for t in result["trials"] if t["status"] == "stale"]
        if stale:
            title = "Erneut prüfen" if de else "Recheck"
            lines += ["", f"## {title} · {len(stale)}", ""]
            for item in stale[:5]:
                notes = item["review"] + item.get("changed_artifacts", [])
                lines.append(f"- {cell(item['file'])} · {', '.join(map(cell, notes[:5]))}")
            if len(stale) > 5:
                lines.append(
                    "Alle Einträge im JSON-Status." if de else "See JSON status for all entries."
                )
        lines += ["", "## Letzte Prüfungen" if de else "## Latest checks", ""]
        for item in result["trials"][-5:]:
            lines.append(
                f"- {cell(item['goal'])} · {cell(item['result'])} ({item['basis']}, {item['status']})"
            )
    if result.get("next_question"):
        lines += ["", result["next_question"]]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    init = sub.add_parser("init", help="create a new, private project folder")
    init.add_argument("--id", required=True)
    init.add_argument("--goal", required=True)
    init.add_argument("--lang", choices=["en", "de"], default="en")
    init.add_argument("--track", choices=["engineering", "unboxing"], default="engineering")
    init.add_argument("--platform", choices=["arm", "mobile", "general"], default="general")
    init.add_argument("--demo", action="store_true")
    predict = sub.add_parser("impact", help="show which recorded claims depend on a component")
    predict.add_argument("root", type=Path)
    predict.add_argument("changed", nargs="+")
    record = sub.add_parser("record", help="append a single evidence record")
    show = sub.add_parser("status", help="read project state and recheck evidence hashes")
    show.add_argument("--history", action="store_true")
    show.add_argument("root", type=Path, nargs="?", default=Path("."))
    for cmd in (init, record):
        cmd.add_argument("root", type=Path)
    for cmd in (init, record, show):
        cmd.add_argument("--markdown", action="store_true")
    record.add_argument("event", type=Path)
    args = parser.parse_args()
    try:
        root = args.root
        # No directory traversal or implicit initialization. A partial record still fails.
        if args.action == "status" and root == Path("."):
            present = {p.name for p in root.iterdir() if p.name in ("project.json", "history")}
            if not present:
                message = "No BIRCH record here. Inspect the existing project directly."
                print(
                    message
                    if args.markdown
                    else json.dumps({"project_record": "absent", "next": message})
                )
                return
        if args.action == "init":
            initialize(root, args)
        meta, events, previous = read(root)
        if args.action == "record":
            event = updated(root, read_json(args.event.read_bytes()), meta, len(events))
            events.append(event)
            result = status(root, meta, events)
            append(
                root / "history" / f"{len(events):08d}.json",
                {"previous": previous, "event": event, "digest": sha256(encode(event)).hexdigest()},
            )
        else:
            result = status(root, meta, events)
        if args.action == "impact":
            result = impact(meta, result, args.changed)
        if getattr(args, "history", False):
            result["history"] = events
        print(
            markdown(result)
            if getattr(args, "markdown", False)
            else json.dumps(result, indent=2, ensure_ascii=False, sort_keys=True)
        )
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        AttributeError,
        RecursionError,
    ) as e:
        parser.error(str(e))


if __name__ == "__main__":
    main()
