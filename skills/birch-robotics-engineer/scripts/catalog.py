"""Find engineering skills or task examples and stage a pinned skill for review."""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from importlib import metadata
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
        "forschung": "research",
        "studie": "paper",
        "studien": "papers",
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


SAFE_REPO = r"[A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9][A-Za-z0-9_.-]*"
SAFE_PATH = r"(?:\.?[a-zA-Z0-9_][a-zA-Z0-9_.-]*/)*skills/[a-z0-9][a-z0-9-]{0,63}"
TARGETS = {
    "universal": ".agents",
    "codex": ".agents",
    "claude-code": ".claude",
    "github-copilot": ".agents",
    "antigravity": ".agents",
}


def candidate(repo, path, ref, destination):
    require(
        re.fullmatch(SAFE_REPO, repo)
        and re.fullmatch(SAFE_PATH, path)
        and ".." not in (repo + path)
        and re.fullmatch("[a-f0-9]{40}", ref),
        "use OWNER/REPO, a skills/name directory and an exact commit",
    )
    key = repo.split("/")[0] + "/" + path.split("/")[-1]
    hidden = ["--allow-hidden-dirs"] if path.startswith(".") else []
    return stage(
        key,
        destination,
        {
            "repo": repo,
            "ref": ref,
            "path": path + "/SKILL.md",
            "status": "review_required",
            "url": f"https://github.com/{repo}/blob/{ref}/{path}/SKILL.md",
            "install_after_review": [
                "gh",
                "skill",
                "install",
                repo,
                path + "@" + ref,
                *hidden,
                "--agent",
                "universal",
                "--scope",
                "project",
            ],
        },
    )


def stage(key, destination, entry=None):
    entry = entry or show(key, "universal")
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


def snapshot(review):
    """Materialize reviewed bytes once so the approved copy cannot drift on disk."""
    manifest = review / "REVIEW.json"
    require(
        not review.is_symlink() and not manifest.is_symlink() and manifest.is_file(),
        "invalid review",
    )
    record = json.loads(manifest.read_bytes())
    require(
        record.get("status") == "review_required" and record.get("authority") == "none",
        "invalid review status",
    )
    source = record["source"]
    known = any(row["url"] == source for row in records().values())
    match = re.fullmatch(
        r"https://github\.com/("
        + SAFE_REPO
        + r")/blob/([a-f0-9]{40})/("
        + SAFE_PATH
        + r")/SKILL\.md",
        source,
    )
    require(match and ".." not in source, "expected an external skill pinned to an exact commit")
    repo, ref, path = match.groups()
    name = path.split("/")[-1]
    folder = review / name
    require(not folder.is_symlink() and folder.is_dir(), "invalid review folder")
    content = {}
    total = 0
    for f in sorted(folder.rglob("*")):
        require(not f.is_symlink(), "link in review tree")
        if f.is_dir():
            continue
        require(f.is_file(), "non-file in review tree")
        total += f.stat().st_size
        require(total <= 16 * 1024 * 1024 and len(content) < 1024, "review large bundles manually")
        rel = f.relative_to(folder).as_posix()
        require(
            all(
                part.lower() not in (".git", ".agents", ".claude", ".codex")
                for part in f.relative_to(folder).parts
            ),
            "unexpected nested project",
        )
        content[rel] = f.read_bytes()
    actual = {k: hashlib.sha256(data).hexdigest() for k, data in content.items()}
    require(record["sha256"] == actual, "reviewed files changed")
    header = re.match(r"\A---\n(.*?)\n---(?:\n|\Z)", content["SKILL.md"].decode(), re.DOTALL)
    require(header, "skill metadata missing")
    for field, value in (
        ("name", name),
        ("github-repo", "https://github.com/" + repo),
        ("github-path", path),
        ("github-ref", ref),
    ):
        matches = re.findall(r"(?m)^[ \t]*" + field + r":[ \t]*(.*)$", header[1])
        require(
            len(matches) == 1 and matches[0].strip().strip("'\"") == value,
            "source metadata mismatch",
        )
    return name, content, actual, known, source


def activate(review, project, agent, approval):
    name, content, hashes, known, source = snapshot(review)
    root = project.resolve(strict=True)
    require(
        root != Path.home().resolve()
        and not project.is_symlink()
        and (root / ".git/HEAD").is_file(),
        "select an existing trusted project repository",
    )
    parent = root / TARGETS[agent]
    dest = parent / "skills" / name
    require(
        not any(p.is_symlink() for p in (parent, dest.parent, dest)) and not dest.exists(),
        "expected new project path without links",
    )
    plan = {
        "target": str(dest),
        "agent": agent,
        "source": source,
        "catalogued": known,
        "files": hashes,
        "status": "review_required",
        "authority": "none",
        "execution": "unverified",
        "scope": "Only the skill files are copied. Review all contents, license, host and dependency requirements before approving.",
    }
    plan["sha256"] = hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()
    if approval is None:
        return plan
    require(approval == plan["sha256"], "approval differs from the review plan")
    dest.mkdir(mode=0o700, parents=True, exist_ok=False)
    # Entry point last. Never execute or set an executable bit on third-party files.
    for relative in sorted(content, key=lambda name: name == "SKILL.md"):
        out = dest / relative
        out.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with out.open("xb") as fp:
            fp.write(content[relative])
        require(out.read_bytes() == content[relative], "installed content differs from the review")
    return {**plan, "status": "copied"}


def compatibility(source, text):
    """Recognize known declarations. Unfamiliar prerequisites remain open."""
    if source.startswith("https://github.com/huggingface/skills/") and source.endswith(
        "/skills/hf-cli/SKILL.md"
    ):
        match = re.search(r"Generated with [\x60]huggingface_hub v([0-9.]+)[\x60]", text)
        if match:
            reference = match[1]
            try:
                local = metadata.version("huggingface-hub")
            except metadata.PackageNotFoundError:
                local = None
            return {
                "reference_version": reference,
                "package": "huggingface-hub",
                "local_version": local,
                "status": ("same" if local == reference else "different")
                if local
                else "unavailable",
                "probe": ["probe.py", "hugging-face"],
            }
    return {"status": "unverified"}


def audit(review, project, agent):
    name, content, hashes, known, source = snapshot(review)
    dest = project.resolve(strict=True) / TARGETS[agent] / "skills" / name
    require(dest.is_dir() and dest.resolve() == dest, "missing project copy or linked destination")
    seen = set()
    for path in dest.rglob("*"):
        require(not path.is_symlink(), "linked skill file")
        if path.is_dir():
            continue
        key = path.relative_to(dest).as_posix()
        require(
            key in content
            and path.is_file()
            and path.stat().st_size == len(content[key])
            and path.read_bytes() == content[key],
            "project copy changed or contains additional files",
        )
        seen.add(key)
    require(seen == set(hashes), "incomplete project copy")
    return {
        "status": "files_match",
        "source": source,
        "catalogued": known,
        "authority": "none",
        "execution": "unverified",
        "compatibility": compatibility(source, content["SKILL.md"].decode()),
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
    external = sub.add_parser(
        "candidate", help="stage an unlisted external skill by exact commit for review only"
    )
    external.add_argument("repo")
    external.add_argument("path")
    external.add_argument("commit")
    external.add_argument("directory", type=Path)
    add = sub.add_parser(
        "activate", help="review a proposed copy to this project and opt in by plan digest"
    )
    add.add_argument("review", type=Path)
    add.add_argument("--project", required=True, type=Path)
    add.add_argument("--agent", choices=TARGETS, default="universal")
    add.add_argument("--approve")
    verify = sub.add_parser(
        "audit", help="compare a project skill to its review and check known requirements"
    )
    verify.add_argument("review", type=Path)
    verify.add_argument("--project", required=True, type=Path)
    verify.add_argument("--agent", choices=TARGETS, default="universal")
    args = p.parse_args()
    try:
        if args.action == "search":
            result = search(" ".join(args.term), args.kind, args.github)
        elif args.action == "show":
            result = show(args.id, args.agent)
        elif args.action == "candidate":
            result = candidate(args.repo, args.path, args.commit, args.directory)
        elif args.action == "audit":
            result = audit(args.review, args.project, args.agent)
        elif args.action == "activate":
            result = activate(args.review, args.project, args.agent, args.approve)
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
