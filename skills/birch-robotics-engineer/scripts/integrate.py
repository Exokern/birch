"""Review one integration. Install pinned wheels and test in a new venv only on approval."""

import argparse
import hashlib
import importlib.util
import json
import os
import platform
import re
import subprocess
import sys
import tempfile
from pathlib import Path

BASE = Path(__file__).resolve().parent
RECIPES = {
    "mcap": (
        "mcap",
        "https://mcap.dev/docs/python/",
        "Read back three signed JSON samples with timestamps.",
    ),
    "mujoco": (
        "mujoco",
        "https://mujoco.readthedocs.io/",
        "Compare two simulated drops to the analytic solution.",
    ),
    "rerun": (
        "rerun-sdk",
        "https://rerun.io/docs/",
        "Read MCAP, write a time series and run Rerun RRD verification.",
    ),
    "foxglove": (
        "foxglove-sdk",
        "https://docs.foxglove.dev/docs/sdk/",
        "Read MCAP, log with Foxglove, read back with MCAP.",
    ),
    "hugging-face": (
        "huggingface-hub",
        "https://huggingface.co/docs/huggingface_hub/package_reference/cli",
        "Parse a synthetic model card and list one isolated cache entry with hf.",
    ),
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def pins(contents):
    rows = []
    for line in contents.replace("\\\n", " ").splitlines():
        if not line.strip():
            continue
        req, *hashes = line.strip().split("--hash=")
        require(
            re.fullmatch(
                r"[a-z0-9][a-z0-9._-]*==[0-9][0-9a-z.]*"
                r"(?: ; [a-zA-Z0-9_. '<>=!-]+)?",
                req.strip(),
            )
            and hashes
            and all(re.fullmatch("sha256:[a-f0-9]{64}", item.strip()) for item in hashes),
            "expected an exact version and wheel hashes in each shipped lock row",
        )
        rows.append(req.strip())
    require(rows, "empty package list")
    return rows


def environment(home):
    # Run trusted tools in a fresh working directory without project or account configuration.
    return {
        **{
            k: os.environ[k]
            for k in ("SYSTEMROOT", "WINDIR", "LANG", "LC_ALL", "TMP", "TEMP", "TMPDIR")
            if k in os.environ
        },
        "PATH": os.defpath,
        **{
            k: str(home)
            for k in (
                "HOME",
                "USERPROFILE",
                "APPDATA",
                "LOCALAPPDATA",
                "XDG_CONFIG_HOME",
                "XDG_DATA_HOME",
                "XDG_CACHE_HOME",
                "HF_HOME",
            )
        },
        "PIP_CONFIG_FILE": os.devnull,
        "HF_HUB_OFFLINE": "1",
        "HF_DATASETS_OFFLINE": "1",
        "HF_HUB_DISABLE_TELEMETRY": "1",
        "DO_NOT_TRACK": "1",
        "PYTHONNOUSERSITE": "1",
    }


def plan(tool, directory):
    requested = directory.expanduser()
    dest = requested.parent.resolve(strict=True) / requested.name
    require(
        requested.name not in ("", ".", "..")
        and not dest.is_symlink()
        and not dest.exists()
        and dest.parent.is_dir(),
        "use a new directory in a trusted existing parent",
    )
    require(sys.version_info >= (3, 11), "use Python 3.11+")
    package, source, proof = RECIPES[tool]
    lock = (BASE.parent / "assets" / "locks" / (tool + ".txt")).read_bytes()
    requirements = pins(lock.decode("ascii"))
    require(any(k.startswith(package + "==") for k in requirements), "unexpected package selection")
    report = {
        "tool": tool,
        "destination": str(dest),
        "package": package,
        "source": source,
        "proof": proof,
        "status": "review",
        "authority": "none",
        "installed": False,
        "python": platform.python_version(),
        "interpreter": sys.executable,
        "host": [platform.system(), platform.machine()],
        "venv_available": all(
            importlib.util.find_spec(k) is not None for k in ("venv", "ensurepip")
        ),
        "pins": requirements,
        "lock_sha256": digest(lock),
        "scripts": {
            k: digest((BASE / k).read_bytes())
            for k in ("integrate.py", "probe.py", "data_probe.py")
        },
        "network": "Public PyPI index and wheel storage only during installation. No project data or account required.",
        "limits": "A venv separates packages, not system permissions. Check source and wheel availability for this host. No real task, hardware or account is tested.",
    }
    report["sha256"] = digest(json.dumps(report, sort_keys=True).encode())
    return report, lock


def call(command, home, label, timeout):
    result = subprocess.run(
        command,
        timeout=timeout,
        cwd=home,
        env=environment(home),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=False,
    )
    if result.returncode:
        # Avoid copying general subprocess output or credentials to reports.
        why = "check platform, dependencies, storage and access"
        if b"No matching distribution" in result.stderr:
            why = "no matching wheel or inaccessible package index"
        elif b"DO NOT MATCH" in result.stderr:
            why = "wheel hash mismatch"
        raise ValueError(f"{label} failed ({result.returncode}), {why}")
    return result.stdout


def install(review, lock, approval):
    require(approval == review["sha256"], "approval does not match this integration plan")
    require(review["venv_available"], "install Python venv and ensurepip support first")
    root = Path(review["destination"])
    require(digest(lock) == review["lock_sha256"], "package lock changed")
    root.mkdir(mode=0o700)
    (root / ".gitignore").write_text("*\n", encoding="ascii")
    (root / "plan.json").write_text(json.dumps(review, indent=2), encoding="utf-8")
    evidence = root / "evidence"
    evidence.mkdir(mode=0o700)
    venv = root / "venv"
    python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        home = Path(tmp)
        lockfile = home / "requirements.txt"
        lockfile.write_bytes(lock)
        call([sys.executable, "-I", "-m", "venv", str(venv)], home, "venv", 120)
        pip = [
            str(python),
            "-I",
            "-m",
            "pip",
            "--isolated",
            "--disable-pip-version-check",
            "--no-cache-dir",
            "--no-input",
        ]
        call(
            [
                *pip,
                "install",
                "--index-url",
                "https://pypi.org/simple",
                "--only-binary=:all:",
                "--require-hashes",
                "--no-deps",
                "-r",
                str(lockfile),
            ],
            home,
            "install",
            600,
        )
        call([*pip, "check"], home, "dependency check", 90)
        versions = json.loads(call([*pip, "list", "--format=json"], home, "inventory", 90))
        for filename, sha in review["scripts"].items():
            require(digest((BASE / filename).read_bytes()) == sha, "proof implementation changed")
        data = call(
            [
                str(python),
                "-I",
                str(BASE / "probe.py"),
                review["tool"],
                "--evidence",
                str(evidence),
            ],
            home,
            "functional test",
            120,
        )
        lines = [line for line in data.splitlines() if line.startswith(b"BIRCH_PROBE ")]
        require(len(lines) == 1, "missing proof")
        witness = json.loads(lines[0].split(b" ", 1)[1])
        require(witness.get("status") in ("verified", "stepped"), "functional test failed")
    result = {
        "tool": review["tool"],
        "status": "verified",
        "authority": "none",
        "installed": True,
        "python": str(python),
        "plan_sha256": approval,
        "versions": versions,
        "files": {
            p.relative_to(root).as_posix(): digest(p.read_bytes())
            for p in evidence.rglob("*")
            if p.is_file()
        },
        "proof": witness,
    }
    (root / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("tool", choices=RECIPES)
    cli.add_argument("new_directory", type=Path)
    cli.add_argument(
        "--approve", help="exact plan SHA-256 after review and installation permission"
    )
    args = cli.parse_args()
    try:
        review, lock = plan(args.tool, args.new_directory)
        result = review if args.approve is None else install(review, lock, args.approve)
        print(json.dumps(result, allow_nan=False, indent=2))
    except (OSError, ValueError, subprocess.TimeoutExpired, KeyError, TypeError) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
