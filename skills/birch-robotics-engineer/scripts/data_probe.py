"""Prove local file interoperability using a fixture or one recorded state channel."""

import argparse
import hashlib
import json
import math
import os
import subprocess
import sys
import tempfile
from pathlib import Path

DATA_TOOLS = ("mcap", "rerun", "foxglove", "hugging-face")
SAMPLES = [(0, 0.25), (10_000_000, -0.5), (20_000_000, 1.0)]


def require(value, message):
    if not value:
        raise ValueError(message)


def write_signal(path):
    from mcap.writer import Writer

    with path.open("xb") as out:
        writer = Writer(out, enable_crcs=True, enable_data_crcs=True)
        writer.start()
        schema = writer.register_schema(
            "RobotState",
            "jsonschema",
            b'{"type":"object","properties":{"values":{"type":"array","items":{"type":"number"}}}}',
        )
        channel = writer.register_channel("/state", "json", schema)
        for stamp, v in SAMPLES:
            writer.add_message(channel, stamp, json.dumps({"values": [v]}).encode(), stamp)
        writer.finish()


def state(path, index, topic="/state", field="values"):
    from mcap.reader import NonSeekingReader

    samples = []
    require(type(index) is int and index >= 0, "invalid state index")
    with path.open("rb") as stream:
        reader = NonSeekingReader(stream, validate_crcs=True, record_size_limit=32 * 1024 * 1024)
        for _, ch, msg in reader.iter_messages(log_time_order=False, topics=[topic]):
            require(ch.message_encoding == "json", "expected a JSON channel")
            item = json.loads(msg.data)[field]
            if field == "values":
                require(isinstance(item, list) and index < len(item), "state index absent")
                item = item[index]
            require(type(item) in (float, int) and math.isfinite(item), "invalid state")
            require(msg.log_time == msg.publish_time or field != "values", "ambiguous time basis")
            require(not samples or msg.log_time > samples[-1][0], "non-increasing timestamps")
            require(len(samples) < 100_000, "select a shorter recording")
            samples.append((msg.log_time, item))
    require(samples, "no state samples")
    return samples


def cli(module, args, home):
    cmd = [
        sys.executable,
        "-I",
        "-c",
        f"from {module} import main; raise SystemExit(main())",
        *args,
    ]
    child = subprocess.run(
        cmd,
        stdin=subprocess.DEVNULL,
        cwd=home,
        env={
            **{
                k: os.environ[k]
                for k in ("SYSTEMROOT", "WINDIR", "PATH", "LD_LIBRARY_PATH", "LANG")
                if k in os.environ
            },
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
            "HF_HUB_OFFLINE": "1",
            "HF_HUB_DISABLE_TELEMETRY": "1",
            "DO_NOT_TRACK": "1",
        },
        capture_output=True,
        check=False,
        timeout=35,
    )
    require(child.returncode == 0, "local CLI failed: " + module + " " + " ".join(args[:2]))
    return child.stdout


def to_rerun(path, samples):
    require(not path.exists() and not path.is_symlink(), "use a fresh RRD destination")
    with tempfile.TemporaryDirectory() as temp:
        host = Path(temp)
        cli("rerun_cli.__main__", ["analytics", "disable"], host)
        import rerun as rr

        rec = rr.RecordingStream("birch_state", recording_id="birch-state-1")
        rec.save(path)
        try:
            for stamp, v in samples:
                rec.set_time("sensor_ns", sequence=stamp)
                rec.log("robot/state", rr.Scalars(v))
        finally:
            rec.disconnect()
        cli("rerun_cli.__main__", ["rrd", "verify", str(path.resolve())], host)
    return "MCAP state to RRD. Structural verification by Rerun. No pixel or synchronization test."


def to_foxglove(path, samples):
    import foxglove as fg

    with fg.open_mcap(path) as _sink:
        signal = fg.Channel(
            "/birch/state", schema={"type": "object", "properties": {"value": {"type": "number"}}}
        )
        for stamp, v in samples:
            signal.log({"value": v}, log_time=stamp)
    require(state(path, 0, "/birch/state", "value") == samples, "Foxglove roundtrip mismatch")
    return "Foxglove SDK write and independent MCAP value and log time readback. No viewer test."


def hf_cache(directory):
    from huggingface_hub import ModelCard

    cache = directory / "cache"
    mock = cache / "models--example--fixture" / "snapshots" / ("a" * 40)
    mock.mkdir(parents=True)
    card = mock / "README.md"
    card.write_text(
        "---\nlibrary_name: lerobot\ntags: [robotics]\n---\nSynthetic fixture.\n", encoding="utf-8"
    )
    parsed = ModelCard.load(card)
    require(parsed.data.library_name == "lerobot", "model card decoding mismatch")
    with tempfile.TemporaryDirectory() as tmp:
        host = Path(tmp)
        module = "huggingface_hub.cli.hf"
        help_text = cli(module, ["cache", "ls", "--help"], host)
        require(b"cache-dir" in help_text and b"format" in help_text, "unrecognized hf CLI")
        result = json.loads(
            cli(
                module,
                ["cache", "ls", "--cache-dir", str(cache.resolve()), "--format", "json"],
                host,
            )
        )
    require(
        len(result) == 1 and "example/fixture" in json.dumps(result), "unexpected hf cache listing"
    )
    return {
        "status": "verified",
        "repo": "example/fixture",
        "library": parsed.data.library_name,
        "scope": "Synthetic model card and one isolated HF CLI cache entry. Hub access, weights, and credentials untested.",
    }


def proof(tool, directory, recording=None, index=0):
    if tool == "hugging-face":
        require(recording is None, "no MCAP input for HF CLI")
        return hf_cache(directory)
    path = recording or (directory / "signal.mcap")
    if recording is None:
        write_signal(path)
    samples = state(path, index)
    require(recording is not None or samples == SAMPLES, "MCAP fixture mismatch")
    scope = "MCAP JSON values and nanosecond timestamps read back. No clock provenance check."
    if tool == "rerun":
        scope = to_rerun(directory / "state.rrd", samples)
    if tool == "foxglove":
        scope = to_foxglove(directory / "state.mcap", samples)
    with path.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    return {
        "status": "verified",
        "basis": "local_record" if recording else "fixture",
        "count": len(samples),
        "state_index": index,
        "timestamps_ns": [t for t, _ in samples]
        if len(samples) <= 10
        else [samples[0][0], samples[-1][0]],
        "input_sha256": digest,
        "scope": scope,
    }


def check(tool, directory):
    if directory is None:
        with tempfile.TemporaryDirectory() as tmp:
            return proof(tool, Path(tmp))
    return proof(tool, directory)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("tool", choices=("mcap", "rerun", "foxglove"))
    p.add_argument("recording", type=Path)
    p.add_argument("new_directory", type=Path)
    p.add_argument("--index", type=int, required=True)
    args = p.parse_args()
    try:
        args.new_directory.mkdir(mode=0o700)
        result = proof(args.tool, args.new_directory, args.recording, args.index)
        print(json.dumps(result, indent=2, allow_nan=False))
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        OverflowError,
        subprocess.TimeoutExpired,
    ) as exc:
        p.error(str(exc))
