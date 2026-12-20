"""Project presentation stored separately from technical evidence."""

import os
import tempfile
from base64 import b64decode, b64encode
from io import BytesIO
from pathlib import Path

from PIL import Image
from pydantic import Field

from .skill.scripts import project
from .streams import Contract, require

LIMIT = 2_000_000


class Workspace(Contract):
    name: str = Field(default="", max_length=80)
    logo: str = Field(default="", max_length=2_666_668)


def normalize(settings: Workspace):
    require(
        not settings.name or settings.name.isprintable(), "use a single line for the project name"
    )
    logo = ""
    if settings.logo:
        try:
            data = b64decode(settings.logo, validate=True)
            require(len(data) <= LIMIT, "logo exceeds 2 MB")
            with Image.open(BytesIO(data), formats=["JPEG", "PNG", "WEBP"]) as image:
                require(
                    image.width * image.height <= 4_194_304 and max(image.size) <= 4096,
                    "image exceeds the logo size limit",
                )
                image.thumbnail((512, 144))
                clean = image.convert("RGBA")
                clean.info.clear()
                output = BytesIO()
                clean.save(output, "PNG")
                logo = b64encode(output.getvalue()).decode("ascii")
        except (ValueError, OSError, SyntaxError, Image.DecompressionBombError) as exc:
            raise ValueError("Use PNG, JPEG or WebP up to 2 MB and 4 megapixels.") from exc
    return Workspace(name=settings.name.strip(), logo=logo)


def local(root: Path, settings: Workspace | None = None):
    path = root / ".birch-workspace.json"
    require(not path.is_symlink(), "workspace links are not allowed")
    if settings is None:
        if not path.exists():
            return Workspace()
        require(path.is_file() and path.stat().st_size < 500_000, "invalid workspace settings")
        return normalize(Workspace.model_validate_json(path.read_bytes()))
    settings = normalize(settings)
    with tempfile.NamedTemporaryFile(dir=root, delete=False) as fp:
        temp = Path(fp.name)
        try:
            fp.write(settings.model_dump_json().encode())
            fp.flush()
            os.fsync(fp.fileno())
        except BaseException:
            fp.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)
    return settings


def configure(args):
    project.read(args.project)
    if args.reset:
        require(args.name is None and not args.logo, "reset or update, choose one")
        settings = local(args.project, Workspace())
    else:
        settings = local(args.project)
        if args.name is not None or args.logo:
            logo = settings.logo
            if args.logo:
                require(
                    args.logo.is_file() and args.logo.stat().st_size <= LIMIT,
                    "use a local logo up to 2 MB",
                )
                logo = b64encode(args.logo.read_bytes()).decode("ascii")
            settings = local(
                args.project,
                Workspace(name=args.name if args.name is not None else settings.name, logo=logo),
            )
    return {"name": settings.name, "has_logo": bool(settings.logo)}
