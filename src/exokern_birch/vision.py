"""Strict local verification of LeRobot RGB media and episode intervals."""

import math
import re
from collections import defaultdict
from hashlib import sha256
from io import BytesIO
from pathlib import Path

from PIL import Image

from .dataset import read_numeric
from .skill.scripts.engineer import read_json, require
from .skill.scripts.project import encode
from .station import file_hash

VIDEO_LAYOUT = "videos/{video_key}/chunk-{chunk_index:03d}/file-{file_index:03d}.mp4"
DATA_LAYOUT = "data/chunk-{chunk_index:03d}/file-{file_index:03d}.parquet"


def local(root, path):
    require(
        path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(root.resolve()),
        "missing or non-local media file",
    )
    return path


def dimensions(spec):
    shape = spec["shape"]
    require(
        isinstance(shape, list)
        and len(shape) == 3
        and shape[2] == 3
        and all(type(n) is int and 0 < n <= 8192 for n in shape)
        and shape[0] * shape[1] <= 16777216,
        "expected bounded RGB dimensions [height, width, 3]",
    )
    return shape[1], shape[0]


def embedded(root, key, size):
    from pyarrow.parquet import ParquetFile

    count = 0
    parts = sorted((root / "data").rglob("*.parquet"))
    for part in parts:
        reader = ParquetFile(local(root, part))
        require(key in reader.schema_arrow.names, "missing image field")
        for batch in reader.iter_batches(batch_size=16, columns=[key]):
            for cell in batch.column(0).to_pylist():
                require(
                    isinstance(cell, dict)
                    and isinstance(cell.get("bytes"), bytes)
                    and 0 < len(cell["bytes"]) < 16_777_216,
                    "expected embedded local images",
                )
                with Image.open(BytesIO(cell["bytes"]), formats=["JPEG", "PNG", "WEBP"]) as image:
                    require(
                        image.size == size and not getattr(image, "is_animated", False),
                        "wrong image dimensions or animation",
                    )
                    image.load()
                    require(image.mode == "RGB", "expected RGB image")
                count += 1
    return {"files": len(parts), "decoded": count, "format": "embedded"}


def spans(root, key, info):
    from pyarrow.parquet import ParquetFile

    prefix = f"videos/{key}/"
    fps = info["fps"]
    table = defaultdict(list)
    require(info.get("video_path") == VIDEO_LAYOUT, "unsupported video layout")
    cols = [prefix + k for k in ["chunk_index", "file_index", "from_timestamp", "to_timestamp"]]
    for shard in sorted((root / "meta" / "episodes").rglob("*.parquet")):
        rows = ParquetFile(local(root, shard)).read(columns=["episode_index", "length", *cols])
        for row in rows.to_pylist():
            chunk, file, begin, end = [row[k] for k in cols]
            require(
                all(type(k) is int and 0 <= k < 1_000_000 for k in (chunk, file)), "bad video index"
            )
            require(
                all(
                    type(x) in (int, float)
                    and math.isfinite(x)
                    and 0 <= x <= 1e8
                    and abs(x * fps - round(x * fps)) <= 0.01
                    for x in (begin, end)
                ),
                "non-integral video interval",
            )
            lo, hi = round(begin * fps), round(end * fps)
            require(hi - lo == row["length"], "episode-to-video interval length mismatch")
            path = root / VIDEO_LAYOUT.format(video_key=key, chunk_index=chunk, file_index=file)
            table[path].append((lo, hi, row["episode_index"]))
    for path, ranges in table.items():
        stop = 0
        for begin, end, _ in sorted(ranges):
            require(begin == stop, "overlap or gap in episode video intervals")
            stop = end
        yield local(root, path), stop


def decode_video(path, size, expected, fps):
    try:
        import av
    except ImportError as exc:
        raise ValueError("install the vision extra to verify local video files") from exc
    decoded = 0
    worst = 0.0
    try:
        with (
            path.open("rb") as src,
            av.open(src, mode="r", format="mp4", options={"enable_drefs": "0"}) as container,
        ):
            require(len(container.streams.video) == 1, "expected one video stream per camera file")
            stream = container.streams.video[0]
            stream.thread_count = 2
            require((stream.width, stream.height) == size, "wrong video dimensions")
            require(
                not stream.frames or stream.frames == expected,
                "video frames differ from episode intervals",
            )
            for frame in container.decode(stream):
                require(
                    (frame.width, frame.height) == size and not frame.is_corrupt,
                    "corrupt or resized image",
                )
                require(
                    frame.pts is not None and frame.time_base is not None,
                    "missing presentation time",
                )
                error = abs(float(frame.pts * frame.time_base) - decoded / fps)
                require(error * fps <= 0.01, "presentation time differs from frame index")
                worst = max(worst, error * 1e3)
                decoded += 1
                require(decoded <= expected, "unexpected extra video frames")
    except av.error.FFmpegError as exc:
        raise ValueError("video decode failed") from exc
    require(decoded == expected, "missing decoded frames")
    return decoded, worst


def inspect(root: Path, numeric=None):
    numeric = numeric or read_numeric(root)
    require(not numeric.report["ignored_rows"], "resolve ambiguous rows before image verification")
    info = read_json(local(root, root / "meta/info.json").read_bytes())
    require(info.get("data_path", DATA_LAYOUT) == DATA_LAYOUT, "unsupported data layout")
    features = {k: v for k, v in info["features"].items() if v["dtype"] in ("image", "video")}
    require(0 < len(features) <= 8, "need one to eight local camera streams")
    cameras = {}
    manifest = {}
    for key, spec in features.items():
        require(re.fullmatch(r"observation\.[a-zA-Z0-9_.-]+", key), "invalid camera field")
        size = dimensions(spec)
        if spec["dtype"] == "image":
            result = embedded(root, key, size)
        else:
            files = 0
            decoded = 0
            worst = 0.0
            for part, n in spans(root, key, info):
                before = file_hash(part)
                count, error = decode_video(part, size, n, info["fps"])
                require(before == file_hash(part), "video changed while checking")
                manifest[part.relative_to(root).as_posix()] = before
                files += 1
                decoded += count
                worst = max(worst, error)
            result = {
                "files": files,
                "decoded": decoded,
                "format": "mp4",
                "max_presentation_error_ms": round(worst, 6),
            }
        require(
            result["decoded"] == numeric.report["frames"],
            "image count does not cover the numerical records",
        )
        cameras[key] = {**result, "width": size[0], "height": size[1]}
    # Recheck the numerical file manifest, including embedded images and episode boundaries.
    groups = {str(t.number): t.group for t in numeric.takes}
    require(
        read_numeric(root, groups=groups).report["source_sha256"]
        == numeric.report["source_sha256"],
        "dataset changed during image verification",
    )
    return {
        "cameras": cameras,
        "clock_alignment": "unverified",
        "recording_clock": numeric.report["clock_alignment"],
        "video_manifest_sha256": sha256(encode(manifest)).hexdigest(),
        "scope": "Image decodability, dimensions and file coverage only. Media time cannot establish camera exposure or the robot clock.",
    }
