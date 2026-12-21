import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "birch-robotics-engineer"
CLI = SKILL / "scripts" / "engineer.py"
EX = ROOT / "examples"


def run(*args, check=True):
    p = subprocess.run(
        [sys.executable, str(CLI), *map(str, args)], check=False, capture_output=True, text=True
    )
    if check:
        assert p.returncode == 0, (p.stderr, p.stdout)
        return json.loads(p.stdout)
    return p


def load(path):
    return json.loads(path.read_text())
