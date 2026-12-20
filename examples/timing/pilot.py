"""Generate a reproducible diagnostic input without accessing devices or external data."""

import argparse
from io import BytesIO
from pathlib import Path

from PIL import Image

from exokern_birch.streams import Capture, Profile, Sample


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    cli.add_argument("--budget-ms", type=float, default=8)
    cli.add_argument("--drop-pulse", action="store_true")
    args = cli.parse_args()
    p = Profile(
        robot="Simulation",
        task="Observe reference",
        method="simulation",
        state={"names": ["marker"], "units": ["binary"], "hz": 100},
        action={"names": ["reference"], "units": ["fraction"], "hz": 100},
        action_kind="command",
        cameras={"front": {"hz": 50, "width": 32, "height": 24}},
        clock="shared",
        sync_ms=args.budget_ms,
        min_duration_s=0.1,
    )
    args.folder.mkdir(mode=0o700)
    (args.folder / "profile.json").write_text(p.model_dump_json(indent=2) + "\n")
    images = {}
    for flag in (True, False):
        fp = BytesIO()
        im = Image.new("RGB", (32, 24), (128, 128, 128))
        im.paste((255, 255, 255) if flag else (0, 0, 0), (4, 4, 16, 16))
        im.save(fp, format="PNG")
        images[flag] = fp.getvalue()
    with Capture(
        args.folder / "pilot.mcap", p, provenance={"origin": "simulation", "diagnostic": True}
    ) as dst:
        for i in range(161):
            t = 1_000_000_000 + i * 10_000_000
            state = any(n <= i < n + 12 for n in (20, 60, 120))
            dst.append(Sample("state", t, (float(state),)))
            dst.append(Sample("action", t, (0.0,)))
            if i % 2 == 0:
                visible = state and not (args.drop_pulse and 60 <= i < 100)
                dst.append(Sample("camera.front", t + 2_000_000, images[visible]))


if __name__ == "__main__":
    main()
