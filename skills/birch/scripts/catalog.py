"""Find engineering skills or task examples and stage a pinned skill for review."""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

ASSETS = Path(__file__).resolve().parent.parent / "assets"
AGENTS = (
    "universal",
    "codex",
    "claude-code",
    "github-copilot",
    "gemini-cli",
    "antigravity",
    "cursor",
    "opencode",
)
REPO = re.compile("[a-zA-Z0-9_.-]+/[a-zA-Z0-9_.-]+")
SCOPE = {"authority": "none", "installation": "unchecked"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def records():
    entries = {}
    for file in ("catalog", "store"):
        for obj in json.loads((ASSETS / (file + ".json")).read_bytes()):
            key = obj["id"]
            path = obj["path"]
            ref = obj["ref"]
            require(
                REPO.fullmatch(key) and REPO.fullmatch(obj["repo"]) and key not in entries,
                "invalid or ambiguous catalog reference",
            )
            require(
                re.fullmatch(r"[.a-zA-Z0-9/_-]+", path)
                and ".." not in path
                and not path.startswith("/"),
                "invalid skill path",
            )
            if obj["repo"] == "Exokern/birch":
                require(re.fullmatch(r"v\d+\.\d+\.\d+", ref), "expected a release tag")
            else:
                require(
                    re.fullmatch(r"[a-f0-9]{40}", ref)
                    and re.fullmatch(r"[a-f0-9]{40}", obj["git_blob"]),
                    "expected fixed Git revision and file identity",
                )
            obj["url"] = f"https://github.com/{obj['repo']}/blob/{ref}/{path}"
            obj["status"] = "review_required" if path.endswith("SKILL.md") else "task_manifest"
            entries[key] = obj
    return entries


def github(args):
    command = shutil.which("gh")
    require(command, "GitHub CLI unavailable. Use the source link or install a reviewed CLI.")
    try:
        p = subprocess.run(
            [command, "skill", *args],
            stdin=subprocess.DEVNULL,
            timeout=90,
            env={
                **os.environ,
                "GH_PROMPT_DISABLED": "1",
                "GH_NO_UPDATE_NOTIFIER": "1",
                "GH_PAGER": "cat",
            },
            capture_output=True,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ValueError("GitHub CLI timed out") from exc
    require(
        p.returncode == 0,
        "GitHub request failed. Check gh version, repository access, sign-in and network.",
    )
    return p.stdout.decode("utf-8")


def search(query, kind, remote):
    terms = {
        "einstecken": "insertion",
        "stecken": "insertion",
        "fügen": "insertion",
        "stecker": "insertion",
        "steckverbinder": "insertion",
        "lernen": "learning",
        "trainieren": "training",
        "greifen": "pick",
        "kalibrierung": "calibration",
        "kamera": "camera",
        "bereitstellung": "deployment",
        "fehlerdiagnose": "diagnose",
        "diagnose": "diagnose",
        "simulation": "simulation",
        "aufgaben": "task",
        "rechner": "compute",
        "anmelden": "cli",
        "einrichtung": "setup",
        "prüfen": "check",
        "roboter": "robot",
        "daten": "data",
        "greifer": "gripper",
    }
    words = [terms.get(k, k) for k in query.casefold().split()]
    matches = [
        d
        for d in records().values()
        if (kind == "all" or d["kind"] == kind)
        and all(q in " ".join(d[k] for k in ("id", "summary", "repo")).lower() for q in words)
    ]
    results = []
    if remote:
        require(
            kind != "task" and query.strip() and len(query) <= 120 and not query.startswith("-"),
            "use a short public engineering search term",
        )
        data = json.loads(
            github(["search", query, "--limit", "12", "--json", "repo,path,skillName,description"])
        )
        require(isinstance(data, list), "check GitHub CLI output version")
        # Search results never enter the trusted staging list.
        for d in data[:12]:
            if not isinstance(d, dict) or not REPO.fullmatch(str(d.get("repo", ""))):
                continue
            results.append(
                {
                    "repo": d["repo"],
                    "path": str(d.get("path", ""))[:300],
                    "name": str(d.get("skillName", ""))[:120],
                    "status": "unreviewed",
                }
            )
    return {**SCOPE, "matches": matches, "github": results, "contacted_github": remote}


def show(key, agent):
    row = records().get(key)
    require(row is not None, "use a full ID such as robium-ai/simulation")
    row.update(SCOPE)
    if row["path"].endswith("SKILL.md"):
        name = row["id"].split("/")[1]
        path = row["path"].removesuffix("/SKILL.md")
        require(name == path.split("/")[-1], "skill folder differs from the catalog ID")
        hidden = ["--allow-hidden-dirs"] if path.startswith(".") else []
        row["preview"] = ["gh", "skill", "preview", row["repo"], name + "@" + row["ref"], *hidden]
        row["install_after_review"] = [
            "gh",
            "skill",
            "install",
            row["repo"],
            path + "@" + row["ref"],
            *hidden,
            "--agent",
            agent,
            "--scope",
            "project",
        ]
    return row


def stage(key, destination):
    entry = show(key, "universal")
    require(
        entry["status"] == "review_required",
        "task manifests are documentation. Review the linked files.",
    )
    target = destination.resolve()
    require(
        not destination.is_symlink()
        and not target.exists()
        and target.parent.is_dir()
        and not any(
            s.lower() in (".agents", ".codex", ".claude", ".github", ".gemini", "skills", ".agent")
            for s in target.parts
        ),
        "use a new review directory outside agent and skills folders",
    )
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        sandbox = Path(tmp) / "files"
        sandbox.mkdir(mode=0o700)
        args = entry["install_after_review"][2:-4]
        github([*args, "--dir", str(sandbox)])
        folder = sandbox / key.split("/")[1]
        require(
            set(sandbox.iterdir()) == {folder} and folder.is_dir() and not folder.is_symlink(),
            "unexpected staging layout",
        )
        files = {}
        for path in sorted(folder.rglob("*")):
            require(not path.is_symlink(), "unexpected link in staged skill")
            if path.is_dir():
                continue
            require(path.is_file(), "expected regular files")
            with path.open("rb") as f:
                files[path.relative_to(folder).as_posix()] = hashlib.file_digest(
                    f, "sha256"
                ).hexdigest()
        entry_text = (folder / "SKILL.md").read_text(encoding="utf-8")
        header = re.match(r"\A---\n(.*?)\n---(?:\n|\Z)", entry_text, re.DOTALL)
        error = "GitHub CLI source metadata differs from the requested revision"
        require(header, error)
        for field, expected in (
            ("repo", "https://github.com/" + entry["repo"]),
            ("ref", entry["ref"]),
            ("path", entry["path"].removesuffix("/SKILL.md")),
        ):
            values = re.findall(r"(?m)^[ \t]*github-" + field + r":[ \t]*(.*)$", header[1])
            accepted = {expected}
            # gh skill install writes qualified refs for tags but literal SHAs for commits.
            if field == "ref" and entry["repo"] == "Exokern/birch":
                accepted.add("refs/tags/" + expected)
            require(len(values) == 1 and values[0].strip() in accepted, error)
        manifest = {
            "source": entry["url"],
            "sha256": files,
            "authority": "none",
            "status": "review_required",
        }
        (sandbox / "REVIEW.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        (sandbox / ".gitignore").write_text("*\n", encoding="utf-8")
        require(not target.exists() and not target.is_symlink(), "review directory already exists")
        sandbox.rename(target)
    return {
        **SCOPE,
        "directory": str(target),
        "files": len(files),
        "source": entry["url"],
        "status": "review_required",
        "scope": "Checked CLI source labels. Review all files, dependencies, permissions and licensing before activation.",
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    find = sub.add_parser("search", help="offline by default")
    find.add_argument("term", nargs="*", help="English keywords or a tool name")
    find.add_argument("--kind", choices=["engineering", "task", "all"], default="engineering")
    find.add_argument(
        "--github", action="store_true", help="also send this public search term to GitHub"
    )
    detail = sub.add_parser("show", help="show a source and review commands")
    detail.add_argument("id")
    detail.add_argument("--agent", choices=AGENTS, default="universal")
    get = sub.add_parser("stage", help="download via gh into a new inactive review folder")
    get.add_argument("id")
    get.add_argument("directory", type=Path)
    args = p.parse_args()
    try:
        if args.action == "search":
            result = search(" ".join(args.term), args.kind, args.github)
        elif args.action == "show":
            result = show(args.id, args.agent)
        else:
            result = stage(args.id, args.directory)
        print(json.dumps(result, indent=2, allow_nan=False))
    except (
        ValueError,
        TypeError,
        OSError,
        KeyError,
        AttributeError,
        IndexError,
        RecursionError,
    ) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
