"""Inspect, verify or opt into local downloads of the public evaluation fixtures."""

import argparse
import json
import os
import re
import tempfile
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from hashlib import file_digest
from pathlib import Path

CATALOG = Path(__file__).with_name("samples.json")


def verify(path, size, digest):
    if path.is_file() and not path.is_symlink() and path.stat().st_size == size:
        with path.open("rb") as src:
            if file_digest(src, "sha256").hexdigest() == digest:
                return
    raise ValueError(f"Missing or changed file {path}. Use a clean directory.")


def receive(url, path, size, digest, *, opener=urllib.request.urlopen):
    if path.exists() or path.is_symlink():
        return verify(path, size, digest)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        part = Path(tmp) / "part"
        with opener(url, timeout=30) as src, part.open("xb") as out:
            if not src.geturl().startswith("https://"):
                raise ValueError("An HTTPS download is required")
            while block := src.read(262144):
                if out.tell() + len(block) > size:
                    raise ValueError("Download larger than expected")
                out.write(block)
        verify(part, size, digest)
        os.link(part, path)


def inventory(root, group):
    for alias, source in group.items():
        repo = source["dataset"]
        rev = source["revision"]
        if not re.fullmatch(r"[A-Za-z0-9_-]+/[A-Za-z0-9_.-]+", repo) or not re.fullmatch(
            "[a-f0-9]{40}", rev
        ):
            raise ValueError("Unpinned sample")
        for name, (digest, size) in source["files"].items():
            rel = Path(alias) / name
            if (
                not re.fullmatch(r"[a-zA-Z0-9_./-]+", name)
                or ".." in rel.parts
                or rel.is_absolute()
            ):
                raise ValueError("Unknown file name")
            out = root / rel
            if root.is_symlink() or any(
                p.is_symlink() for p in out.parents if p.is_relative_to(root)
            ):
                raise ValueError("Use a local directory without links")
            limit = 225_000_000 if name.endswith(".mp4") else 50_000_000
            if not re.fullmatch("[a-f0-9]{64}", digest) or not 0 < size <= limit:
                raise ValueError("Invalid input hash or size")
            yield f"https://huggingface.co/datasets/{repo}/resolve/{rev}/{name}", out, size, digest


def main():
    catalog = json.loads(CATALOG.read_bytes())
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sets", nargs="+", choices=sorted(catalog))
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument(
        "--fetch", type=Path, metavar="LOCAL_DIR", help="download only the selected files"
    )
    modes.add_argument("--verify", type=Path, metavar="LOCAL_DIR", help="verify files offline")
    args = parser.parse_args()
    root = args.fetch or args.verify or Path(".")
    work = []
    for name in dict.fromkeys(args.sets):
        group = catalog[name]
        files = list(inventory(root, group))
        print(f"{name} · {len(files)} files · {sum(x[2] for x in files):,} bytes")
        for item in group.values():
            print(f"  {item['dataset']}@{item['revision']} · {item['license']}")
        work.extend(files)
    if args.verify:
        for _, file, size, digest in work:
            verify(file, size, digest)
    elif args.fetch:
        root.mkdir(mode=0o700, parents=True, exist_ok=True)

        def fetch(job):
            for attempt in range(3):
                try:
                    return receive(*job)
                except (OSError, TimeoutError):
                    if attempt == 2:
                        raise
                    time.sleep(1 + attempt)

        with ThreadPoolExecutor(max_workers=3) as pool:
            for i, _ in enumerate(pool.map(fetch, work), 1):
                if i % 25 == 0:
                    print(f"{i}/{len(work)} files", flush=True)
    else:
        print("No download requested. Check the dataset terms before using --fetch.")
        return
    print(f"{len(work)} verified")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as error:
        raise SystemExit(str(error)) from None
