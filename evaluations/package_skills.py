"""Package the reviewed Agent Skills from a clean BIRCH release checkout."""

import argparse
import hashlib
import json
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def package(dest):
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    version = config["project"]["version"]
    manifest = ROOT / "skills/.claude-plugin/plugin.json"
    if json.loads(manifest.read_bytes()).get("version") != version:
        raise ValueError(
            f"Set skills/.claude-plugin/plugin.json to version {version} before packaging"
        )
    skills = {
        Path(v).name: ROOT / v
        for v in config["tool"]["setuptools"]["package-dir"].values()
        if v.startswith("skills/")
    }
    dest.mkdir(mode=0o700)
    files = {}
    for name, folder in skills.items():
        entry = (folder / "SKILL.md").read_text(encoding="utf-8")
        if f"name: {name}\n" not in entry or "license: Apache-2.0\n" not in entry:
            raise ValueError(f"check skill metadata for {name}")
        for legal in ("LICENSE", "NOTICE"):
            if (folder / (legal + ".txt")).read_bytes() != (ROOT / legal).read_bytes():
                raise ValueError(f"check {legal} for {name}")
        for f in sorted(folder.rglob("*")):
            if f.is_symlink():
                raise ValueError("links are not part of release skills")
            if f.is_file() and f.suffix in (".md", ".py", ".txt", ".json"):
                files[f.relative_to(folder.parent).as_posix()] = f.read_bytes()
    results = {}

    def write(base, selection):
        target = dest / f"{base}-{version}.zip"
        with zipfile.ZipFile(target, "x") as archive:
            for relative in sorted(selection):
                info = zipfile.ZipInfo(relative)
                info.create_system = 3
                info.external_attr = 0o100644 << 16
                archive.writestr(info, selection[relative], compress_type=zipfile.ZIP_DEFLATED)
        results[target.name] = hashlib.sha256(target.read_bytes()).hexdigest()

    def contents(skill):
        return {key: value for key, value in files.items() if key.startswith(skill + "/")}

    for skill in skills:
        write(skill + "-skill", contents(skill))
    write("birch-skills", files)

    # New directory only. Existing workspaces retain their own project instructions.
    starter = {}
    main = "birch-robotics-engineer"
    for host, guide in ((".agents", "AGENTS.md"), (".claude", "CLAUDE.md")):
        root = host + "/skills/"
        for key, data in contents(main).items():
            starter["birch-project/" + root + key] = data
        starter["birch-project/" + guide] = (
            f"For robotics work in this project, use the `{main}` skill "
            f"at `{root}{main}/SKILL.md` unless the user asks otherwise.\n"
        ).encode()
    write("birch-project", starter)
    return results


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("new_directory", type=Path)
    print(json.dumps(package(cli.parse_args().new_directory), indent=2))
