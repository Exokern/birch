"""Exercise a single GitHub skill, without site-packages, a workspace or the companion."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

from support import ROOT


def invoke(path, *inputs, options=(), check=True, env=None):
    with tempfile.TemporaryDirectory() as tmp:
        paths = []
        for i, value in enumerate(inputs):
            if isinstance(value, Path):
                paths.append(value)
            else:
                file = Path(tmp) / f"{i}.json"
                file.write_text(json.dumps(value), encoding="utf-8")
                paths.append(file)
        proc = subprocess.run(
            [sys.executable, "-I", "-S", ROOT / "skills" / path, *options, *paths],
            cwd=tmp,
            text=True,
            check=False,
            capture_output=True,
            timeout=15,
            env=env,
        )
        if not check:
            return proc
        assert proc.returncode == 0, proc.stderr
        return json.loads(proc.stdout)
