from io import BytesIO

from PIL import Image


def profile_dict():
    return {
        "robot": "Bench arm",
        "task": "Place connector",
        "method": "leader",
        "state": {"names": ["shoulder", "grip"], "units": ["rad", "fraction"], "hz": 50},
        "action": {"names": ["target", "grip"], "units": ["rad", "fraction"], "hz": 50},
        "action_kind": "command",
        "clock": "shared",
        "sync_ms": 12,
        "cameras": {
            "wrist": {"hz": 10, "width": 32, "height": 24},
            "outside": {"hz": 10, "width": 32, "height": 24},
        },
        "gripper": {"name": "grip", "open": 0.0, "closed": 1.0, "require_close": True},
        "min_duration_s": 0.8,
        "limit_s": 30,
        "reserve_mb": 10,
    }


def jpeg(i, w=32, h=24):
    fp = BytesIO()
    Image.new("RGB", (w, h), color=(i % 250, 50, 80)).save(fp, format="JPEG")
    return fp.getvalue()


def recording():
    from exokern_birch.streams import Sample

    for n in range(51):
        t = 1_000_000_000 + n * 20_000_000
        yield Sample("state", t, (n * 0.02, float(n >= 25)))
        yield Sample("action", t, (n * 0.02 + 0.1, float(n >= 23)))
        if n % 5 == 0:
            yield Sample("camera.wrist", t, jpeg(n))
            yield Sample("camera.outside", t + 4_000_000, jpeg(n + 10))
