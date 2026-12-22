"""Choose a project stack. No installation, network, device access or job submission."""

import argparse
import json
import os
import platform
import runpy
import shutil
import subprocess
import sys
from importlib import metadata
from pathlib import Path

# Resolve only the shipped sibling in either the wheel or an isolated skill directory.
if __package__:
    from .advice import SOURCES, TARGETS, adapt, alternatives, context_steps
    from .project import append, read, read_json, require
    from .workspace import inspect as inspect_workspace
else:
    siblings = Path(__file__).resolve().parent
    inspect_workspace = runpy.run_path(str(siblings / "workspace.py"))["inspect"]
    advice = runpy.run_path(str(siblings / "advice.py"))
    adapt, context_steps, alternatives = (
        advice[key] for key in ("adapt", "context_steps", "alternatives")
    )
    SOURCES, TARGETS = advice["SOURCES"], advice["TARGETS"]
    project = runpy.run_path(str(Path(__file__).resolve().with_name("project.py")))
    append, read, read_json, require = (
        project[k] for k in ("append", "read", "read_json", "require")
    )

GOALS = ("simulate", "record", "train", "deploy", "diagnose", "verify", "start", "onboard")
FOCI = ("general", "manipulation", "navigation", "synthetic-images", "parallel")
OPTIONS = {
    "simulator": ("auto", "none", "existing", "mujoco", "gazebo", "isaac-sim", "newton"),
    "learning": ("auto", "none", "existing", "lerobot", "isaac-lab"),
    "data": ("auto", "none", "existing", "mcap", "rerun", "foxglove", "hugging-face"),
    "compute": ("auto", "local", "existing", "runpod", "brev", "hf-jobs"),
}
LABELS = {
    "mcap": "MCAP",
    "rerun": "Rerun",
    "foxglove": "Foxglove",
    "hugging-face": "Hugging Face",
    "newton": "Newton",
    "mujoco": "MuJoCo",
    "gazebo": "Gazebo",
    "isaac-sim": "Isaac Sim",
    "isaac-lab": "Isaac Lab",
    "lerobot": "LeRobot",
    "runpod": "RunPod",
    "brev": "NVIDIA Brev",
    "hf-jobs": "Hugging Face Jobs",
}
GERMAN = {
    "demonstrations": "Aufnahmen mit Zielaktionen",
    "images": "vorhandene Bilder",
    "generate": "Bilder erzeugen",
    "rollouts": "in einer Umgebung interagieren",
    "actions": "Aktionen vorhersagen",
    "control": "Bewegungen steuern",
    "perception": "Objekte erkennen",
    "localization": "Position bestimmen",
    "planning": "Wege planen",
    "onboard": "ersten Roboter identifizieren",
    "none": "ohne",
    "auto": "Empfehlung",
    "existing": "vorhandene Lösung",
    "local": "lokal",
    "general": "allgemein",
    "manipulation": "Greifen und Handhabung",
    "navigation": "Navigation",
    "synthetic-images": "synthetische Kamerabilder",
    "parallel": "viele parallele Lernumgebungen",
    "simulate": "simulieren",
    "record": "aufzeichnen",
    "train": "trainieren",
    "deploy": "Inferenz prüfen",
    "diagnose": "Fehler suchen",
    "verify": "Ergebnis prüfen",
    "start": "erstes Projekt",
}
MODULES = {
    "mujoco": "mujoco",
    "newton": "newton",
    "isaac-sim": "isaacsim",
    "isaac-lab": "isaaclab",
    "mcap": "mcap",
    "rerun": "rerun-sdk",
    "foxglove": "foxglove-sdk",
    "hugging-face": "huggingface-hub",
    "lerobot": "lerobot",
}
TOOLS = {"gazebo": "gz", "runpod": "runpodctl", "brev": "brev", "hf-jobs": "hf", "ros2": "ros2"}


def inventory():
    versions = {}
    for label, name in MODULES.items():
        try:
            versions[label] = metadata.version(name)
        except metadata.PackageNotFoundError:
            versions[label] = None
    return {
        "os": platform.system(),
        "arch": platform.machine(),
        "python": platform.python_version(),
        "distributions": versions,
        "executables": {k: bool(shutil.which(v)) for k, v in TOOLS.items()},
        "gpu": "unverified",
        "accounts": "unverified",
    }


def preferences(root):
    if root is None:
        return {}, None, None
    meta, _, _ = read(root)
    directory = root / "preferences"
    require(
        not directory.is_symlink() and (not directory.exists() or directory.is_dir()),
        "invalid preferences folder",
    )
    paths = sorted(directory.glob("*.json"))
    values = {}
    for i, path in enumerate(paths, 1):
        require(path.name == f"{i:08d}.json" and not path.is_symlink(), "invalid preference log")
        doc = read_json(path.read_bytes())
        require(
            doc["project"] == meta["project"] and doc["demo"] is meta["demo"], "wrong preferences"
        )
        values = doc["choices"]
        require(
            isinstance(values, dict)
            and all(k in OPTIONS and v in OPTIONS[k] for k, v in values.items()),
            "unrecognized project preference",
        )
    return values, meta, directory / f"{len(paths) + 1:08d}.json"


def propose(goal, focus, prefs, hints, flags, env, scan, source, target, de):
    reasons = {}
    plan = {}
    checks = []
    conflicts = []
    for field, opts in OPTIONS.items():
        v = prefs.get(field, "auto")
        if field not in flags and (
            goal in ("onboard", "diagnose", "verify")
            or (field == "simulator" and goal in ("record", "deploy"))
            or (field == "learning" and goal in ("simulate", "start"))
        ):
            v = "auto"
        if v != "auto":
            plan[field] = v
            reasons[field] = "project"
            continue
        found = sorted(set(hints).intersection(opts))
        if field == "compute":
            plan[field] = "local"
            reasons[field] = "local_first"
        elif field == "data" and goal in ("onboard", "start", "simulate"):
            plan[field] = "none"
            reasons[field] = "no_data_requested"
        elif field == "learning" and goal not in ("train", "record", "deploy"):
            plan[field] = "none"
            reasons[field] = "no_learning_requested"
        elif field == "simulator" and goal not in ("simulate", "train", "start"):
            plan[field] = "none"
            reasons[field] = "no_simulation_requested"
        elif len(found) > 1:
            plan[field] = None
            reasons[field] = "clarify"
            conflicts.append("multiple_" + field + "s")
        elif found:
            plan[field] = found[0]
            reasons[field] = "workspace"
        elif field == "data":
            plan[field] = {
                "record": "mcap",
                "train": "existing",
                "verify": "existing",
                "deploy": "existing",
                "diagnose": "existing",
            }.get(goal, "none")
            reasons[field] = "preserve_records"
        elif field == "learning":
            if goal == "train" and focus == "parallel":
                plan[field] = "isaac-lab"
                reasons[field] = "parallel_training"
            elif goal == "train":
                plan[field] = "lerobot"
                reasons[field] = "demonstrations"
            else:
                plan[field] = "none"
                reasons[field] = "inspect_existing_inputs"
        elif goal == "train" and (focus != "parallel" or prefs.get("learning") == "lerobot"):
            plan[field] = "none"
            reasons[field] = "training_from_data"
        else:
            plan[field], reasons[field] = {
                "navigation": ("gazebo", "navigation"),
                "synthetic-images": ("isaac-sim", "synthetic_images"),
                "parallel": ("newton", "parallel_training"),
            }.get(focus, ("mujoco", "local_physics"))
    for field, choice in flags.items():
        if choice != "auto":
            reasons[field] = "requested"
    source, questions = adapt(
        goal, focus, source, target, scan, plan, reasons, checks, conflicts, de
    )
    if plan["data"] == "hugging-face":
        checks.append("remote_data_access")
    if plan["learning"] == "isaac-lab":
        installed = env["distributions"]["isaac-lab"] or ""
        clues = hints.get("isaac-lab", [])
        legacy = "major-2" in clues or ("major-3" not in clues and installed.startswith("2."))
        checks += ["isaac_lab_version", "isaac_backend"]
        if reasons["simulator"] in (
            "local_physics",
            "training_from_data",
            "no_simulation_requested",
            "parallel_training",
        ):
            plan["simulator"] = "isaac-sim" if legacy else "newton"
            reasons["simulator"] = "isaac_lab_2" if legacy else "isaac_lab_3"
        if plan["simulator"] not in ("isaac-sim", "existing", "newton") or (
            legacy and plan["simulator"] == "newton"
        ):
            conflicts.append("isaac_lab_pair")
    if goal == "simulate" and plan["simulator"] == "none":
        conflicts.append("simulation_disabled")
    if goal == "train" and plan["learning"] == "none":
        conflicts.append("training_disabled")
    if plan["simulator"] == "isaac-sim" or plan["learning"] == "isaac-lab":
        checks.append("isaac_compatibility")
        if plan["compute"] == "local" and env["os"] not in ("Linux", "Windows"):
            conflicts.append("unsupported_local_isaac_host")
    if "existing" in plan.values():
        checks.append("identify_stack")
    if plan["compute"] != "local":
        checks += [
            "account",
            "region",
            "transfer",
            "quota",
            "cost_limit",
            "deadline",
            "recovery",
            "shutdown",
            "approval",
        ]
    if goal == "record" or (
        goal == "train"
        and target not in ("perception", "localization", "planning")
        and source not in ("generate", "rollouts")
    ):
        checks += ["timing", "action_labels", "independent_outcome"]
    if plan["learning"] not in (None, "none") and plan["simulator"] not in (None, "none"):
        checks.append("environment_adapter")
    if any(v == "workspace" for v in reasons.values()):
        checks.append("confirm_active_environment")
    if goal == "onboard":
        checks += ["hardware_variant", "manual_revision", "site_review"]
    else:
        checks.append("functional_test")
    return (
        plan,
        reasons,
        list(dict.fromkeys(checks)),
        list(dict.fromkeys(conflicts)),
        source,
        questions,
    )


def display(name, de):
    return (
        LABELS.get(name, GERMAN.get(name, name) if de else name)
        if name
        else ("offen" if de else "open")
    )


def ask(label, choices, current, de):
    print(label)
    print("  ".join(f"{n + 1} {display(value, de)}" for n, value in enumerate(choices)))
    s = input(f"[{display(current, de)}] ").strip()
    if not s:
        return current
    if s.isdecimal() and 1 <= int(s) <= len(choices):
        return choices[int(s) - 1]
    require(s in choices, "select a number from the list")
    return s


def guide(plan, checks, conflicts, goal, de):
    notes = []
    steps = []

    def note(en, german):
        notes.append(german if de else en)

    def todo(en, german):
        steps.append(german if de else en)

    sim = plan["simulator"]
    lab = plan["learning"]
    if sim == "mujoco":
        note(
            "MuJoCo can test contacts and motion locally.",
            "Mit MuJoCo kannst du Kontakte und Bewegungen lokal simulieren.",
        )
        if goal in ("simulate", "start"):
            todo(
                "For a local exercise run birch practice NEW_FOLDER and review REPORT.md.",
                "Für einen Übungslauf ohne Roboter kannst du birch practice NEUER_ORDNER --lang de verwenden. Öffne danach REPORT.md.",
            )
    elif sim == "gazebo":
        note(
            "Gazebo is a candidate for ROS navigation and sensor tests.",
            "Gazebo passt zu ROS-Navigation und simulierten Sensoren.",
        )
        todo(
            "Check ROS distribution, Gazebo release, sensor topics and ros_gz bridge with a short replay.",
            "Prüfe ROS-Version, Gazebo-Version, Sensorkanäle und die ros_gz-Brücke an einer kurzen Aufzeichnung.",
        )
    elif sim == "isaac-sim":
        note(
            "Isaac Sim can supply rendered sensors and synthetic data.",
            "Isaac Sim kann Kameras simulieren und synthetische Bilder erzeugen.",
        )
    elif sim == "newton":
        note(
            "Newton can run parallel physics. Check the exact task and backend.",
            "Newton kann viele Physiksimulationen parallel ausführen. Prüfe die konkrete Aufgabe und das Backend.",
        )
    elif sim == "none" and goal == "train" and "target_metric" not in checks:
        note(
            "Recorded demonstrations can support learning without a simulator.",
            "Für das Lernen aus Aufzeichnungen ist ein Simulator optional.",
        )
    if sim == "newton" and lab != "isaac-lab":
        todo(
            "Run the CPU free-fall check with --probe, then test your scene with its actual solver.",
            "Teste mit --probe den freien Fall auf der CPU. Prüfe danach deine Szene mit dem vorgesehenen Physikverfahren.",
        )
    if lab == "lerobot":
        note(
            "LeRobot supports data from demonstrations and policy training.",
            "LeRobot unterstützt Demonstrationen und das Training von Policies.",
        )
    if lab == "isaac-lab":
        note(
            "Isaac Lab supports many simultaneous environments. Verify the backend for the installed version.",
            "Isaac Lab unterstützt parallele Lernumgebungen. Prüfe das Backend für die eingesetzte Version.",
        )
    if "simulation_disabled" in conflicts:
        todo(
            "Select a simulator for this experiment or change the goal.",
            "Für diesen Versuch musst du einen Simulator auswählen oder das Ziel ändern.",
        )
    if "training_disabled" in conflicts:
        todo(
            "Select an existing training workflow or a learning framework.",
            "Wähle einen vorhandenen Trainingsablauf oder eine Lernumgebung aus.",
        )
    if "unsupported_local_isaac_host" in conflicts:
        todo(
            "Choose a compatible target or another backend. Keep this host for local inspection.",
            "Für diesen Rechner ist die vorgeschlagene Isaac-Umgebung ungeeignet. Wähle ein unterstütztes Zielsystem oder eine andere Lösung.",
        )
    if "isaac_lab_pair" in conflicts:
        todo(
            "Check Isaac Lab version and supported backends. Standalone MuJoCo differs from MuJoCo-Warp.",
            "Prüfe die Isaac-Lab-Version und unterstützte Backends. MuJoCo als eigenes Programm unterscheidet sich von MuJoCo-Warp.",
        )
    if "isaac_compatibility" in checks:
        todo(
            "Verify the release, OS, GPU, VRAM and driver on the actual host before installation.",
            "Prüfe vor der Installation Version, Betriebssystem, GPU, Grafikspeicher und Treiber auf dem Zielsystem.",
        )
    if "timing" in checks:
        todo(
            "Check clocks, actions and independent outcomes in one recording before collecting a series.",
            "Prüfe Uhren, Zielaktionen und Aufgabenerfolg an einer Aufnahme vor der nächsten Serie.",
        )
    if "environment_adapter" in checks:
        todo(
            "Test an adapter with one reset, observation and step in isolation.",
            "Prüfe den Adapter mit einem Startzustand, einer Beobachtung und einem Schritt in der Simulation.",
        )
    if "approval" in checks:
        todo(
            "Verify account, location, costs, data permission and shutdown before provisioning.",
            "Kläre vor einer Buchung Zugang, Standort, Kosten, Datenfreigabe und Abschaltung.",
        )
    if (
        "identify_stack" in checks
        or "confirm_active_environment" in checks
        or any("multiple_" in i for i in conflicts)
    ):
        todo(
            "Confirm which existing environment the project actually runs.",
            "Prüfe, welche der vorhandenen Umgebungen das Projekt tatsächlich verwendet.",
        )
    if goal in ("onboard", "verify", "diagnose", "deploy"):
        todo(
            *{
                "onboard": (
                    "Keep power off for identification. Match robot, controller and labels to the manual.",
                    "Lass das Gerät zur Identifikation ausgeschaltet. Gleiche Typenschilder von Roboter und Steuerung mit dem Handbuch ab.",
                ),
                "verify": (
                    "Check an independent outcome after the controller reports completion.",
                    "Prüfe den Erfolg mit einer unabhängigen Messung nach der Fertigmeldung.",
                ),
                "diagnose": (
                    "Compare the last working recording with the first failure.",
                    "Vergleiche die letzte funktionierende Aufzeichnung mit dem ersten Fehler.",
                ),
                "deploy": (
                    "Inspect the model layout and replay held-out inputs offline on the target.",
                    "Prüfe die Modelldateien und spiele zurückgehaltene Eingaben auf dem Zielrechner offline ab.",
                ),
            }[goal]
        )
    return notes, steps


def probes(plan, env):
    result = {}
    probe = Path(__file__).resolve().with_name("probe.py")
    for choice in plan.values():
        if choice in (None, "none", "local"):
            continue
        if choice not in (
            "mujoco",
            "newton",
            "lerobot",
            "mcap",
            "rerun",
            "foxglove",
            "hugging-face",
        ):
            result[choice] = {"status": "unverified"}
            continue
        if not env["distributions"][choice]:
            result[choice] = {"status": "unavailable"}
            continue
        result[choice] = {"status": "failed"}
        try:
            run = subprocess.run(
                [sys.executable, "-I", str(probe), choice],
                cwd=probe.parent,
                env={
                    **os.environ,
                    "HF_HUB_OFFLINE": "1",
                    "HF_HUB_DISABLE_TELEMETRY": "1",
                    "HF_DATASETS_OFFLINE": "1",
                },
                capture_output=True,
                timeout=90,
                stdin=subprocess.DEVNULL,
                check=False,
            )
            lines = [x for x in run.stdout.splitlines() if x.startswith(b"BIRCH_PROBE ")]
            if run.returncode == 0 and len(lines) == 1:
                result[choice] = read_json(lines[0].split(b" ", 1)[1])
        except (OSError, subprocess.TimeoutExpired, ValueError):
            pass
    return result


def show_plan(result, de):
    fields = {
        "simulator": "Simulation",
        "learning": "Lernen",
        "data": "Daten und Visualisierung",
        "compute": "Rechenort",
    }
    for field, value in result["choices"].items():
        print(f"  {fields[field] if de else field.title()} · {display(value, de)}")
    for finding in result["workspace"]["findings"][:3]:
        detail = finding.get("link")
        if finding["issue"] == "camera_body_without_local_camera":
            detail = (
                "Kamerahalterung ohne lokale Kameradefinition"
                if de
                else "Camera mount without a local camera definition"
            )
        print(f"  {finding['path']!r} · {detail!r}")
    models = []
    for item in result["workspace"]["evidence"]:
        if "reserve_evaluation" in result["checks"]:
            if item["tool"] == "evaluation":
                models.append(
                    (item["path"], "Vom Training ausgenommen" if de else "Excluded from training")
                )
            elif item["kind"] == "declared-actions":
                models.append(
                    (item["path"], "Trainingsdaten prüfen" if de else "Check training data")
                )
        if item["kind"] == "action-config" and "inspect_policy" in result["checks"]:
            models.append((item["path"], item["architecture"] or "Policy"))
        if item["kind"] == "onnx-file" and "inspect_export" in result["checks"]:
            models.append((item["path"], "ONNX"))
    for path, label in models[:4]:
        print(f"  {path!r} · {label}")
    if len(models) > 4:
        print("  …")
    if "verify_camera_mapping" in result["checks"]:
        for kind in ("policy", "dataset"):
            candidates = [v for v in result["workspace"]["views"] if v["kind"] == kind]
            for group in candidates[:2]:
                names = ", ".join(repr(s) for s in group["names"][:4])
                more = group["truncated"] or group["count"] > 4 or len(candidates) > 2
                print(f"  {group['path']!r} · {names}" + (" …" if more else ""))
    for text in result["explanation"]:
        print(text)


def show_check(engine, report, de):
    outcomes = {
        "verified": ("Local file check passed", "Lokale Datei erfolgreich geprüft"),
        "stepped": ("Free-fall check passed on the CPU", "Freier Fall auf der CPU bestätigt"),
        "snapshot_created": (
            "Observation created from test data",
            "Testdaten als Beobachtung eingelesen",
        ),
        "unavailable": (
            "Package missing from this Python environment",
            "Paket in dieser Python-Umgebung nicht gefunden",
        ),
        "failed": ("Local check failed", "Lokale Funktionsprüfung fehlgeschlagen"),
        "unverified": ("Separate check needed", "Separate Funktionsprüfung erforderlich"),
    }
    text = outcomes[report["status"]][int(de)]
    if "drop_m" in report:
        measured = f"{1000 * report['drop_m'][-1]:.3f}"
        expected = f"{1000 * report['analytic_m']:.3f}"
        if de:
            text += f" · {measured.replace('.', ',')} mm, berechnet {expected.replace('.', ',')} mm"
        else:
            text += f" · {measured} mm, expected {expected} mm"
    print(f"{display(engine, de)} · {text}")


def run(args):
    prefs, meta, newfile = preferences(args.project)
    env = inventory()
    goal = args.goal or "start"
    focus = args.focus or ("navigation" if meta and meta.get("platform") == "mobile" else "general")
    de = (args.lang or (meta or {}).get("lang")) == "de"
    hints, scan = inspect_workspace(args.workspace, MODULES)
    flags = {k: getattr(args, k) for k in OPTIONS if getattr(args, k) is not None}
    prefs.update(flags)

    def compute():
        plan, reasons, checks, conflicts, source, questions = propose(
            goal, focus, prefs, hints, flags, env, scan, args.source, args.target, de
        )
        notes, steps = guide(plan, checks, conflicts, goal, de)
        steps = questions + context_steps(checks, plan, de) + steps
        if "confirm_active_environment" in checks:
            notes.insert(
                0,
                "Ich habe Hinweise im Projekt gefunden. Die aktive Konfiguration ist noch zu prüfen."
                if de
                else "Project files suggest this stack. Confirm the active configuration.",
            )
        return {
            "goal": goal,
            "focus": focus,
            # Preserve the three-field plan returned by BIRCH 1.1.
            "plan": {k: v for k, v in plan.items() if k != "data"},
            "choices": plan,
            "workspace": scan,
            "source": source,
            "target": args.target,
            "questions": questions,
            "alternatives": alternatives(goal, focus, plan, de),
            "origins": reasons,
            "checks": checks,
            "explanation": notes,
            "next_steps": steps,
            "preferences": prefs,
            "conflicts": conflicts,
            "workspace_hints": hints,
            "inventory": env,
            "saved": args.save,
            "authority": "none",
            "installed": False,
            "status": "clarify" if conflicts else "proposed",
            "scope": "Preferences and software hints. A local smoke test covers only the named operation.",
        }

    previous_advice = []
    if args.guided:
        if not args.goal:
            goal = ask("Was möchtest du tun?" if de else "What do you want to do?", GOALS, goal, de)
        if goal in ("start", "simulate", "train") and not args.focus:
            focus = ask("Worauf kommt es an?" if de else "What matters most?", FOCI, focus, de)
        result = compute()
        if "training_source" in result["conflicts"]:
            args.source = ask(result["questions"][0], SOURCES, "auto", de)
            result = compute()
        if "training_target" in result["conflicts"]:
            args.target = ask(result["questions"][-1], TARGETS, "auto", de)
            result = compute()
        print("Vorschlag" if de else "Suggestion")
        show_plan(result, de)
        if result["conflicts"]:
            print("Vor der Auswahl klären" if de else "Resolve before choosing")
            previous_advice = result["next_steps"]
            for msg in previous_advice:
                print(msg)
        while True:
            label = (
                "1 Empfehlung übernehmen · 2 Werkzeuge anpassen · 3 Alternativen anzeigen"
                if de
                else "1 Accept recommendation · 2 Change tools · 3 Show alternatives"
            )
            answer = input(label + " [1] ").strip().lower()
            if answer in ("3", "a"):
                for option in result["alternatives"]:
                    print(display(option["choice"], de) + " · " + option["when"])
                continue
            require(
                answer in ("", "1", "2", "y", "j", "ja", "yes", "nein", "n", "no"),
                "select 1, 2 or 3",
            )
            break
        if answer in ("2", "j", "y", "ja", "yes"):
            for field, choices in OPTIONS.items():
                question = (
                    {
                        "simulator": "Simulation",
                        "learning": "Lernen",
                        "data": "Daten und Visualisierung",
                        "compute": "Rechenort",
                    }[field]
                    if de
                    else field.title()
                )
                flags[field] = ask(question, choices, prefs.get(field, "auto"), de)
                prefs[field] = flags[field]
            previous_advice = []
            print("Auswahl" if de else "Selection")
            show_plan(compute(), de)
        elif args.save and not flags:
            flags.update({k: v for k, v in result["choices"].items() if v and v != "none"})
            prefs.update(flags)
    result = compute()
    if args.save:
        require(
            newfile and flags, "choose at least one preference and an existing --project to save"
        )
        require(
            not result["conflicts"],
            "Bitte kläre die offenen Punkte vor dem Speichern."
            if de
            else "resolve conflicts before saving",
        )
        newfile.parent.mkdir(mode=0o700, exist_ok=True)
        append(newfile, {"project": meta["project"], "demo": meta["demo"], "choices": prefs})
    result["probes"] = probes(result["choices"], env) if args.probe else {}
    result["integration_options"] = {
        tool: ["integrate", tool, "NEW_DIRECTORY"]
        for tool in result["choices"].values()
        if tool in ("mujoco", "mcap", "rerun", "foxglove", "hugging-face")
        and not result["conflicts"]
        and not env["distributions"].get(tool)
    }
    if args.guided:
        if result["conflicts"] and not previous_advice:
            print("Vor der Auswahl klären" if de else "Resolve before choosing")
        for msg in result["next_steps"]:
            if msg not in previous_advice:
                print(msg)
        for k, v in result["probes"].items():
            show_check(k, v, de)
        if args.save:
            print("Projektwahl gespeichert." if de else "Project preferences saved.")
        print(
            "Keine Installation, Buchung oder Bewegung."
            if de
            else "No installation, booking or motion."
        )
    else:
        print(json.dumps(result, indent=2, allow_nan=False, ensure_ascii=False))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--project", type=Path, help="existing private BIRCH project")
    cli.add_argument(
        "--workspace",
        type=Path,
        help="inspect nested manifests, scenes and dataset metadata without executing them",
    )
    cli.add_argument("--goal", choices=GOALS)
    cli.add_argument("--focus", choices=FOCI)
    cli.add_argument("--sim", dest="simulator", choices=OPTIONS["simulator"])
    cli.add_argument("--learning", choices=OPTIONS["learning"])
    cli.add_argument("--data", choices=OPTIONS["data"])
    cli.add_argument(
        "--source",
        choices=SOURCES,
        default="auto",
        help="data available or still to be produced for this task",
    )
    cli.add_argument(
        "--target",
        choices=TARGETS,
        default="auto",
        help="what the model must learn",
    )
    cli.add_argument("--compute", choices=OPTIONS["compute"])
    cli.add_argument(
        "--probe", action="store_true", help="test selected installed MuJoCo and LeRobot locally"
    )
    cli.add_argument(
        "--save", action="store_true", help="save explicit preferences to this project"
    )
    cli.add_argument("--lang", choices=["de", "en"])
    cli.add_argument("--guided", action="store_true", help="interactive terminal instead of JSON")
    args = cli.parse_args()
    try:
        run(args)
    except (
        ValueError,
        TypeError,
        KeyError,
        EOFError,
        OSError,
        AttributeError,
        RecursionError,
    ) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
