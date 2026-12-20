"""Exercise the real local pipe, web API, MCAP and acceptance logic with generated signals."""

import base64
import json
import subprocess
import sys
import tempfile
import time
from io import BytesIO
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, Request, build_opener

import numpy as np
from PIL import Image

from exokern_birch.streams import Profile
from exokern_birch.timing import fingerprint

CLI = [sys.executable, "-m", "exokern_birch"]


def check(condition):
    if not condition:
        raise RuntimeError("generated acceptance case failed")


def command(*args):
    return json.loads(subprocess.check_output([*CLI, *args]))


def profile_and_events():
    vector = {
        "names": [f"joint{i}" for i in range(6)] + ["gap"],
        "units": ["rad"] * 6 + ["fraction"],
        "hz": 100,
    }
    camera = {"width": 640, "height": 480, "hz": 30}
    profile = Profile(
        robot="Generated inputs",
        task="Loopback only",
        method="synthetic-pipe",
        state=vector,
        action=vector,
        action_kind="command",
        clock="shared",
        sync_ms=8,
        cameras={"front": camera, "wrist": camera},
        min_duration_s=1,
        gripper={"name": "gap", "closed": 0.0, "open": 1.0, "require_close": True},
        criterion={"signal": "latch", "op": "eq", "target": 1, "unit": "binary"},
    )
    events = {
        "profile_sha256": fingerprint(profile),
        "session": "generated",
        "method": "Synthetic event series with a deliberately known offset",
        "valid_until_ns": 100_000_000_000,
        "streams": {
            k: {"source_clock": "test", "timeline": "test", "stamp": stamp, "uncertainty_ms": 0.25}
            for k, stamp in zip(
                profile.channels(), ["measurement", "issued", "exposure", "exposure"]
            )
        },
        "events": [
            {
                "id": str(t),
                "t_ns": {"state": t, "camera.front": t + 400_000, "camera.wrist": t + 700_000},
            }
            for t in (100000000, 470000000, 1010000000)
        ],
    }
    return profile, events


def frame_pool():
    rng = np.random.default_rng(61)
    frames = []
    for _ in range(24):
        fp = BytesIO()
        Image.fromarray(rng.integers(0, 256, (480, 640, 3), dtype=np.uint8)).save(
            fp, "JPEG", quality=78
        )
        frames.append(base64.b64encode(fp.getvalue()).decode())
    return frames


def pump(proc, api, frames, epoch, ticks):
    """Generate 100 Hz states and actions plus two 30 Hz VGA streams on one clock."""
    start = time.monotonic()
    last = 0
    for i in range(ticks + 1):
        delta = i / 300
        stamp = epoch + round(delta * 1e9)
        data = []
        if i % 3 == 0:
            for key, lead in (("state", 0), ("action", 0.04)):
                a = delta + lead
                data.append(
                    {
                        "stream": key,
                        "t_ns": stamp,
                        "values": [float(np.sin(a + j)) for j in range(6)] + [float(a < 0.75)],
                    }
                )
        if i % 10 == 0:
            for key, n in (("front", 0), ("wrist", 7)):
                data.append(
                    {
                        "stream": "camera." + key,
                        "t_ns": stamp,
                        "data_base64": frames[(i // 10 + n) % len(frames)],
                    }
                )
        if not data:
            continue
        packet = b"".join((json.dumps(row) + "\n").encode() for row in data)
        time.sleep(max(0, start + delta - time.monotonic()))
        proc.stdin.write(packet)
        proc.stdin.flush()
        if i - last >= 60:
            last = i
            check(len(api("frames")) == 2)
            check(not api("state")["fault"])
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        state = api("state")
        if state["state"] == "idle" and not state["preflight"]["pilot_only"]:
            break
        if (
            state["streams"]["camera.wrist"]["count"] == ticks // 10 + 1
            and state["streams"]["action"]["count"] == ticks // 3 + 1
        ):
            break
        time.sleep(0.01)
    else:
        raise RuntimeError("waiting for the final observation timed out")
    return time.monotonic() - start


def trial(root):
    project = root / "record"
    profile, proof = profile_and_events()
    (root / "profile.json").write_text(profile.model_dump_json())
    (root / "timing.json").write_text(json.dumps(proof))
    command(
        "project",
        "init",
        project,
        "--id",
        "generated",
        "--goal",
        "Exercise only the local input path",
    )
    frames = frame_pool()
    proc = subprocess.Popen(
        [
            *CLI,
            "observe",
            project,
            root / "profile.json",
            "--stdin",
            "--no-browser",
            "--timing",
            root / "timing.json",
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    )
    try:
        link = urlsplit(proc.stdout.readline().decode().strip())
        check(
            link.scheme == "http"
            and link.hostname == "127.0.0.1"
            and link.fragment.startswith("key=")
        )
        origin = f"http://127.0.0.1:{link.port}"
        client = build_opener(ProxyHandler({}))

        def api(path, body=None):
            headers = {
                "Origin": origin,
                "Content-Type": "application/json",
                "Authorization": "Bearer " + link.fragment[4:],
            }
            req = Request(
                origin + "/api/" + path,
                headers=headers,
                data=None if body is None else json.dumps(body).encode(),
            )
            with client.open(req, timeout=30) as response:
                return json.load(response)

        pump(proc, api, frames, 2_000_000_000, 150)
        check(not api("state")["preflight"]["pilot_only"])
        key = api("start", {})["id"]
        elapsed = pump(proc, api, frames, 3_000_000_000, 900)
        review = api("stop", {"id": key})
        check(review["audit"]["eligible"])
        saved = api("decision", {"id": key, "decision": "keep"})
        check(saved["exportable"] is False)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        proc.stdin.close()
        proc.stdout.close()
    path = project / "evidence" / "episodes" / key / "capture.mcap"
    result = command("inspect", path)
    check(result["audit"] == review["audit"] and result["sha256"] == saved["sha256"])
    check(command("audit", project)["exclusions"] == {"outcome_pending": 1})
    folder = project / "evidence" / "outcomes"
    folder.mkdir()
    (folder / f"{key}.json").write_text(
        json.dumps(
            {
                "episode": key,
                "capture_sha256": saved["sha256"],
                "signal": "latch",
                "unit": "binary",
                "observed_by": "generated independent channel",
                "value": 1,
            }
        )
    )
    check(command("outcome", project, key)["status"] == "met")
    check(command("audit", project)["selected"] == [key])
    report = result["audit"]
    check(
        {k: v["count"] for k, v in report["streams"].items()}
        == {"state": 301, "action": 301, "camera.front": 91, "camera.wrist": 91}
    )
    return {
        "input": "generated signals through stdin and loopback only",
        "hardware": "unverified",
        "streams": report["streams"],
        "sample_window_s": report["duration_s"],
        "elapsed_s": round(elapsed, 3),
        "file_bytes": path.stat().st_size,
        "image_resolution": [640, 480],
        "time_budget_ms": profile.sync_ms,
        "max_skew_ms": report["sync_ms"],
        "clock_error_ms": report["timing"]["bound_ms"],
        "grip_closures_s": report["close_times_s"],
        "selected_pending": 0,
        "selected_after_result": 1,
    }


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(trial(Path(tmp)), indent=2))
