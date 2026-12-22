"""Keep learning goals, existing evidence and the user's four tool choices separate."""

SOURCES = ("auto", "demonstrations", "images", "generate", "rollouts")
TARGETS = ("auto", "actions", "control", "perception", "localization", "planning")


def adapt(goal, focus, source, target, scan, plan, reasons, checks, conflicts, de):
    questions = []

    def question(code, en, german):
        conflicts.append(code)
        questions.append(german if de else en)

    def suggest(key, value, origin):
        if reasons[key] not in ("project", "workspace", "requested", "clarify"):
            plan[key] = value
            reasons[key] = origin

    if not scan["complete"]:
        checks.append("incomplete_scan")
        if goal in ("simulate", "start", "train") and reasons["simulator"] in (
            "local_physics",
            "navigation",
            "synthetic_images",
            "parallel_training",
        ):
            suggest("simulator", None, "incomplete_scan")
            conflicts.append("incomplete_scan")
    if goal in ("onboard", "start", "diagnose", "verify") and any(
        row["kind"] == "step-file" for row in scan["evidence"]
    ):
        checks.append("compare_design_to_delivery")
    if goal in ("onboard", "diagnose") and scan.get("pdf_files"):
        checks.append("review_local_document")
    issues = {row["issue"] for row in scan["findings"]}
    if "visual_without_collision" in issues and goal in (
        "simulate",
        "start",
        "diagnose",
        "verify",
        "train",
    ):
        checks.append("visual_without_collision")
    if goal in ("onboard", "start", "diagnose", "verify", "simulate") and any(
        row["kind"] == "dock-declaration" for row in scan["evidence"]
    ):
        checks.append("verify_dock_pose")
    views = scan.get("views", [])
    if any(v["mounts"] or v["count"] for v in views) and any(v["kind"] == "mjcf" for v in views):
        checks.append("inspect_camera_delivery")

    if goal in ("start", "train", "record", "deploy", "verify", "diagnose"):
        kinds = {row["kind"] for row in scan["evidence"]}
        if "action-config" in kinds:
            checks.append("inspect_policy")
            if goal == "start" and focus == "general" and reasons["simulator"] == "local_physics":
                suggest("simulator", "none", "inspect_existing_inputs")
        if "onnx-file" in kinds and goal in ("deploy", "verify", "diagnose", "start"):
            checks.append("inspect_export")
        if {"policy", "dataset"} <= {row["kind"] for row in views}:
            checks.append("verify_camera_mapping")

    reserved = scan.get("training_exclusions", 0)
    if reserved and goal in ("start", "diagnose", "verify", "train", "deploy"):
        checks.append("reserve_evaluation")
        if any(e.get("replay_pusht") for e in scan["evidence"]):
            checks.append("replay_pusht")
    if goal != "train":
        return source, questions
    if source == "auto" and len(scan["data_hints"]) == 1:
        source = scan["data_hints"][0]
        checks.append("verify_dataset")
    explicit_goal = focus in ("navigation", "synthetic-images")
    if reserved and (
        (source == "auto" and not scan["data_hints"])
        or (source in ("demonstrations", "images") and source not in scan["data_hints"])
    ):
        question(
            "training_source",
            "These files appear to contain evaluation data. Which separate training data or simulator should we use?",
            "Die Aufnahmen sehen nach Prüfdaten aus. Wo liegen die Trainingsdaten oder sollen wir sie in einer Simulation erzeugen?",
        )
        suggest("simulator", None, "ask_source")
        suggest("learning", None, "ask_source")
        return source, questions
    if source == "auto" and (explicit_goal or target != "auto" or len(scan["data_hints"]) > 1):
        question(
            "training_source",
            "Do you already have demonstrations or labeled images, or must we generate observations or interact with a simulator?",
            "Gibt es bereits Demonstrationen oder beschriftete Bilder, oder sollen wir Daten erzeugen oder in der Simulation lernen?",
        )
        suggest("simulator", None, "ask_source")
        suggest("learning", None, "ask_source")
    if target == "auto" and (explicit_goal or source in ("images", "generate", "rollouts")):
        question(
            "training_target",
            "Should the system learn to localize, plan paths or control motion?"
            if focus == "navigation"
            else "Should the model recognize objects or predict actions?",
            "Soll das System seine Position bestimmen, Wege planen oder Bewegungen steuern?"
            if focus == "navigation"
            else "Soll das Modell Objekte erkennen oder Aktionen vorhersagen?",
        )
        suggest("learning", None, "ask_target")
    if source in ("demonstrations", "images"):
        suggest("simulator", "none", "recordings")
        checks.append("source_independence")
        if source == "images" and target in ("actions", "control"):
            question(
                "missing_actions",
                "Where are the aligned target actions for these images?",
                "Wo sind die zeitlich zugeordneten Zielaktionen für diese Bilder?",
            )
            suggest("learning", None, "missing_actions")
        elif target in ("actions", "control"):
            suggest("learning", "lerobot", "demonstrations")
    elif source in ("generate", "rollouts"):
        if focus == "navigation":
            suggest("simulator", "gazebo", "navigation")
        elif focus == "synthetic-images" or source == "generate":
            suggest("simulator", "isaac-sim", "synthetic_images")
        elif focus != "parallel":
            suggest("simulator", "mujoco", "local_physics")
        if plan["simulator"] == "none":
            conflicts.append("simulation_disabled")
        if source == "rollouts":
            checks.append("reward_and_reset")
            if focus != "parallel" and target != "auto":
                suggest("learning", "existing", "environment_contract")
        elif target != "auto":
            suggest("learning", "existing", "generated_labels")
            checks.append("generated_labels")
    if target in ("perception", "localization", "planning"):
        if not any(v in conflicts for v in ("training_source", "missing_actions")):
            suggest("learning", "existing", "specialized_target")
        checks.append("target_metric")
    if source == "auto" and not explicit_goal and plan["learning"] == "lerobot":
        checks.append("confirm_demonstrations")
    return source, questions


def context_steps(checks, plan, de):
    guidance = {
        "incomplete_scan": (
            "Some project files were not inspected. Select the active package or check the skipped paths first.",
            "Teile des Projekts sind ungeprüft. Wähle das aktive Paket oder prüfe zuerst die übersprungenen Dateien.",
        ),
        "visual_without_collision": (
            "A visible link has no local collision element. Inspect the expanded model, then compare contact with an independent depth measurement.",
            "Ein dargestelltes Bauteil hat lokal keine Kollisionsgeometrie. Prüfe das aufgelöste Modell und vergleiche den Kontakt mit einer unabhängigen Tiefenmessung.",
        ),
        "review_local_document": (
            "Local PDFs found. Locate the relevant passage with lookup local in an approved document. Check the exact model and revision.",
            "Lokale PDFs gefunden. Suche mit lookup local im freigegebenen Dokument nach der relevanten Stelle. Prüfe Modell und Versionsstand.",
        ),
        "compare_design_to_delivery": (
            (
                "Count assembly occurrences against the bill of materials. Check mating features. "
                "The delivered variant and physical fit remain unverified until checked independently."
            ),
            (
                "Zähle die Einbaupositionen der Baugruppe und vergleiche sie mit der Stückliste. "
                "Prüfe die Anschlussmaße. Lieferung und reale Passung bleiben bis zum Gegenbeleg offen."
            ),
        ),
        "verify_dock_pose": (
            (
                "Resolve the active map and station frame. Check the approach and footprint against "
                "unknown, occupied and out-of-map cells. Verify charging independently."
            ),
            (
                "Gleiche die aktive Karte und das Bezugssystem der Station ab. Prüfe Anfahrt und "
                "Roboterumriss auf unbekannte, belegte und außerhalb der Karte liegende Zellen. "
                "Prüfe den Ladestrom unabhängig."
            ),
        ),
        "inspect_camera_delivery": (
            (
                "Check the active compiled model. A camera body alone supplies no images. "
                "Match each required view to rendered frames and test the viewpoint under motion."
            ),
            (
                "Prüfe das aktive, kompilierte Modell. Ein Kameragehäuse allein liefert keine Bilder. "
                "Ordne jeder benötigten Ansicht Bilder zu und prüfe die Perspektive bei Bewegung."
            ),
        ),
        "inspect_policy": (
            "Identify the active checkpoint. Check weights, processors, axis order and action horizon with its native tools.",
            "Bestimme die aktive Policy. Prüfe Gewichte, Vorverarbeitung, Achsfolge und Aktionshorizont mit den zugehörigen Werkzeugen.",
        ),
        "verify_camera_mapping": (
            "Trace recorded views through the actual camera mapping. Check a frame per input even when names match.",
            "Verfolge die Kamerazuordnung von der Aufnahme bis zur Policy. Prüfe auch bei gleichen Namen je ein Bild pro Eingang.",
        ),
        "inspect_export": (
            "Confirm which ONNX file is used. Compare its outputs with the original model on identical recorded inputs.",
            "Kläre, welche ONNX-Datei verwendet wird. Vergleiche ihre Ausgaben bei identischen Aufnahmen mit dem Original.",
        ),
        "reserve_evaluation": (
            "Keep evaluation recordings and held-out splits separate from fitting and normalization. Verify the origin of each training episode.",
            "Verwende die Prüfdaten ausschließlich zur Auswertung. Prüfe die Herkunft der Trainingsdaten vor der Normalisierung.",
        ),
        "replay_pusht": (
            "For PushT, use birch verify-pusht --lerobot RUN_DIR on the folder containing eval_info.json.",
            "Prüfe PushT mit birch verify-pusht --lerobot LAUFORDNER. Dort muss eval_info.json liegen.",
        ),
        "verify_dataset": (
            "Read an actual episode and check the declared inputs and labels.",
            "Prüfe an einer echten Aufnahme, ob Eingaben und Zielwerte zur Beschreibung passen.",
        ),
        "generated_labels": (
            "Verify one generated image and its label against a known scene.",
            "Prüfe ein erzeugtes Bild und sein Label anhand einer bekannten Szene.",
        ),
        "reward_and_reset": (
            "Test one reset and a failed step. A reward alone cannot prove success.",
            "Prüfe einen Neustart und einen Fehlversuch. Eine Belohnung allein belegt keinen Erfolg.",
        ),
        "target_metric": (
            "Specify an independent task metric and a new scene for the test.",
            "Lege ein unabhängiges Erfolgskriterium und eine neue Testszene fest.",
        ),
        "confirm_demonstrations": (
            "The learning suggestion assumes existing demonstrations. Check the available recordings and target first.",
            "Die Empfehlung setzt vorhandene Demonstrationen voraus. Prüfe zuerst die Aufnahmen und das Lernziel.",
        ),
        "source_independence": (
            "Keep views of one recording together in the data split.",
            "Halte verschiedene Ansichten derselben Aufnahme bei der Aufteilung zusammen.",
        ),
        "remote_data_access": (
            "Confirm repository access, license and data permissions. No upload is implied.",
            "Prüfe Zugriff, Lizenz und Datenfreigabe. Es wird nichts hochgeladen.",
        ),
    }
    steps = [pair[int(de)] for k, pair in guidance.items() if k in checks]
    data = plan["data"]
    if data in ("rerun", "foxglove", "mcap"):
        steps.append(
            "Prüfe eine Aufzeichnung mit Zeitstempeln und Signalnamen."
            if de
            else "Check one recording with timestamps and signal names."
        )
    return steps


def alternatives(goal, focus, plan, de):
    rows = []

    def offer(field, tool, en, german):
        if plan[field] != tool:
            rows.append({"field": field, "choice": tool, "when": german if de else en})

    if goal in ("onboard", "diagnose", "verify"):
        offer(
            "data",
            "existing",
            "Use existing records before new setup.",
            "Prüfe zuerst vorhandene Unterlagen und gespeicherte Signale.",
        )
    if goal in ("start", "simulate", "train"):
        if focus == "synthetic-images":
            offer(
                "simulator",
                "isaac-sim",
                "If labeled images still need to be generated on compatible hardware.",
                "Wenn beschriftete Bilder auf geeigneter Hardware erzeugt werden sollen.",
            )
        elif focus == "parallel":
            offer(
                "learning",
                "isaac-lab",
                "If many independent environments are required.",
                "Wenn viele unabhängige Umgebungen nötig sind.",
            )
        elif focus == "navigation" or plan["simulator"] != "gazebo":
            offer(
                "simulator",
                "gazebo",
                "If testing ROS sensors or navigation.",
                "Bei ROS-Sensoren oder Navigation.",
            )
        if focus not in ("navigation", "synthetic-images", "parallel"):
            offer(
                "simulator",
                "mujoco",
                "For a local contact test.",
                "Für einen lokalen Kontaktversuch.",
            )
        if goal == "train":
            offer(
                "simulator",
                "none",
                "If verified recordings suffice.",
                "Wenn geprüfte Aufnahmen genügen.",
            )
            offer(
                "learning",
                "lerobot",
                "When demonstrations have aligned target actions.",
                "Bei Demonstrationen mit zugeordneten Zielaktionen.",
            )
            offer(
                "learning",
                "existing",
                "If a baseline is already validated.",
                "Wenn bereits ein geprüfter Vergleich existiert.",
            )
    if goal in ("record", "train", "verify", "diagnose"):
        offer(
            "data",
            "foxglove",
            "For visual inspection of a ROS recording.",
            "Zur visuellen Kontrolle einer ROS-Aufnahme.",
        )
        offer(
            "data",
            "rerun",
            "To inspect image and pose streams together.",
            "Für die gemeinsame Prüfung von Bildern und Posen.",
        )
        offer(
            "data",
            "mcap",
            "To preserve original messages and timestamps.",
            "Um Nachrichten und Zeitstempel im Original zu erhalten.",
        )
    if goal in ("train", "deploy"):
        offer(
            "compute",
            "local",
            "For an offline test before renting a GPU.",
            "Für einen lokalen Versuch vor einer GPU-Buchung.",
        )
        offer(
            "compute",
            "existing",
            "When a suitable approved computer already exists.",
            "Bei einem bereits freigegebenen geeigneten Rechner.",
        )
    return rows
