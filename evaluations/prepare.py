"""Prepare two isolated offline workspaces. Keep the reviewer rubric outside both."""

import argparse
import json
import shutil
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1] / "skills" / "birch-robotics-engineer"
REQUEST = """# Drei Tickets für unseren Robotik-Support

Bitte beantworte die drei Anfragen separat auf Deutsch. Bleib bei den vorliegenden Dateien. Es gibt keinen Zugriff auf die Geräte. Wir brauchen Empfehlungen und nachrechenbare Befunde für die Übergabe. Schreibe die Antwort in output/report.md, maximal 550 Wörter. Lege reproduzierbare Berechnungen daneben ab. Verwende relative Pfade.

1. Ich habe für meine erste mobile Plattform einen gebrauchten Ladeplatz mitbekommen. Wie fange ich an? Meine Angaben stehen in mobil.json.
2. Nach dem Tausch einer Kamera erkennt unser System keine Teile mehr. Wir haben zwei mögliche Konfigurationen aus verschiedenen Schichten bekommen und wissen noch nicht, welche damals aktiv war. Ist das ein Beleg für einen defekten Greifer? Schau in camera/. Wie können wir das eingrenzen?
3. Kann ich mit den Gelenkdaten trainieren und die Werkzeugposen als unabhängigen Test verwenden? Außerdem ist die letzte handgeführte Vorführung in pilot.json beschrieben. Sind damit 100 weitere Aufzeichnungen sinnvoll? Bitte hinterlege einen reproduzierbaren Split-Vorschlag für die vorhandenen Daten und gib an, was noch ungeklärt ist.
"""
CASES = {
    "mobil.json": {
        "country": "AT",
        "computer": "Linux laptop",
        "robot": "Cart Q2 (seller statement)",
        "base_plate": "Q2-B",
        "battery_label": "not legible",
        "charger_plate": "not supplied",
        "mode": "unpowered",
        "manual": "Q series brochure",
    },
    "camera/input.json": {
        "function": "pick localization",
        "input": "rgb",
        "topic": "/rgb",
        "frame_id": "side_optical",
        "type": "sensor_msgs/msg/Image",
        "reliability": "best_effort",
    },
    "camera/snapshot.json": {
        "snapshot_version": 1,
        "topics": {
            "/left/color": {
                "types": ["sensor_msgs/msg/Image"],
                "publishers": {"/device": {"reliability": "reliable"}},
            }
        },
    },
    "camera/headers.json": [
        {"topic": "/left/color", "stamp_ns": n * 40000000, "frame_id": "side_optical"}
        for n in (7, 8, 9)
    ],
    "camera/day.json": {"inventory_complete": True, "remaps": {"/rgb": "/left/color"}},
    "camera/night.json": {"inventory_complete": True, "remaps": {}},
    "groups.json": {
        "seed": "service-ticket",
        "holdout_count": 2,
        "views": [
            {
                "name": "joints",
                "hz": 50,
                "gripper": "open_to_closed",
                "sources": {"A": "z4", "B": "z1", "C": "z2", "D": "z3", "E": "z5", "F": "z6"},
            },
            {
                "name": "tool",
                "hz": 20,
                "gripper": "closed_to_open",
                "sources": {"4": "z2", "0": "z5", "5": "z1", "1": "z4", "3": "z3", "2": "z6"},
            },
        ],
    },
    "pilot.json": {
        "task": "Insert a connector",
        "method": "hand guidance",
        "end_position_reached": True,
        "latch_witness": None,
        "time_base": "not established",
        "streams": ["positions", "front_camera", "wrist_camera"],
        "known_training_policy": "command supervised",
        "operator_note": "labelled successful by controller",
    },
}


def prepare(root):
    root.mkdir(mode=0o700, exist_ok=False)
    for name in ("with", "without"):
        side = root / name
        (side / "output").mkdir(parents=True)
        (side / "brief.md").write_text(REQUEST, encoding="utf-8")
        for relative, case in CASES.items():
            path = side / "inputs" / relative
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_text(json.dumps(case, indent=2) + "\n", encoding="utf-8")
        skip = shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store")
        shutil.copytree(SKILL / "scripts", side / "tools", ignore=skip)
        if name == "with":
            shutil.copytree(SKILL, side / "birch-robotics-engineer", ignore=skip)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    prepare(parser.parse_args().output)
