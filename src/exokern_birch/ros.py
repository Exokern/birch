"""Explicit, receive-only ROS 2 mappings for files and optional ROS sessions."""

from __future__ import annotations

import os
import statistics
import tempfile
from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from pathlib import Path

from PIL import Image

from .skill.scripts.engineer import absolute, require
from .station import file_hash
from .streams import Camera, Capture, Sample, Vector, image_format, validate

JOINT = "sensor_msgs/msg/JointState"
ODOM = "nav_msgs/msg/Odometry"
TWIST = "geometry_msgs/msg/TwistStamped"
RAW = "sensor_msgs/msg/Image"
COMPRESSED = "sensor_msgs/msg/CompressedImage"
SCAN = "sensor_msgs/msg/LaserScan"
SUPPORTED = {JOINT, ODOM, TWIST, RAW, COMPRESSED}
TWIST_FIELDS = {"v" + a: "m/s" for a in "xyz"} | {"w" + a: "rad/s" for a in "xyz"}
POSE_FIELDS = {a: "m" for a in "xyz"} | {"q" + a: "1" for a in "xyzw"}


def pixels(msg, spec):
    require((msg.width, msg.height) == (spec.width, spec.height), "image size changed")
    require(msg.encoding in {"rgb8", "bgr8", "mono8"}, "only rgb8, bgr8 and mono8 supported")
    mono = msg.encoding == "mono8"
    stride = msg.step
    require(
        spec.width * (1 if mono else 3) <= stride
        and len(msg.data) == stride * spec.height <= 64 * 1024 * 1024,
        "invalid row stride or data length",
    )
    mode = "L" if mono else "RGB"
    raw = "BGR" if msg.encoding == "bgr8" else mode
    im = Image.frombytes(mode, (spec.width, spec.height), bytes(msg.data), "raw", raw, stride, 1)
    buf = BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


@dataclass(frozen=True)
class Binding:
    key: str
    type: str
    spec: Camera | Vector
    frame_id: str
    child_frame_id: str | None

    def convert(self, msg):
        require(msg.header.frame_id == self.frame_id, "unexpected coordinate frame for " + self.key)
        t = msg.header.stamp
        require(0 <= t.nanosec < 10**9 and t.sec >= 0, "invalid source stamp")
        when = t.sec * 10**9 + t.nanosec
        if self.type == JOINT:
            require(
                len(set(msg.name)) == len(msg.name) == len(msg.position), "ambiguous joint order"
            )
            data = dict(zip(msg.name, msg.position))
            require(set(self.spec.names) <= data.keys(), "joint missing")
            values = tuple(float(data[n]) for n in self.spec.names)
        elif self.type in (TWIST, ODOM):
            odom = self.type == ODOM
            twist = msg.twist.twist if odom else msg.twist
            data = {"v" + a: getattr(twist.linear, a) for a in "xyz"}
            data.update({"w" + a: getattr(twist.angular, a) for a in "xyz"})
            if odom:
                require(msg.child_frame_id == self.child_frame_id, "unexpected velocity frame")
                data.update({a: getattr(msg.pose.pose.position, a) for a in "xyz"})
                data.update({"q" + a: getattr(msg.pose.pose.orientation, a) for a in "xyzw"})
                if any(name.startswith("q") for name in self.spec.names):
                    require(
                        abs(sum(data["q" + a] ** 2 for a in "xyzw") - 1) < 1e-3,
                        "orientation is not a unit quaternion",
                    )
            values = tuple(float(data[n]) for n in self.spec.names)
        elif self.type == COMPRESSED:
            require("compressedDepth" not in msg.format, "depth needs an explicit conversion")
            values = bytes(msg.data)
            require(image_format(values) in ("jpeg", "png"), "unexpected image codec")
        else:
            values = pixels(msg, self.spec)
        sample = Sample(self.key, when, values)
        validate(sample, {self.key: self.spec})
        return sample


def plan(profile, mapping):
    fields = profile.channels()
    require(
        isinstance(mapping, dict) and fields.keys() == mapping.keys(),
        "map each stream exactly once",
    )
    out = {}
    for key, spec in fields.items():
        entry = mapping[key]
        require(isinstance(entry, dict), "expected a topic binding")
        kind = entry["type"]
        allowed = {"topic", "type", "frame_id"} | ({"child_frame_id"} if kind == ODOM else set())
        require(
            entry.keys() == allowed and all(isinstance(v, str) for v in entry.values()),
            "check mapping keys and frames",
        )
        topic = entry["topic"]
        absolute(topic)
        require(topic not in out, "one explicit source per stream")
        if isinstance(spec, Camera):
            require(
                kind in (COMPRESSED, RAW) and entry["frame_id"],
                "expected a stamped camera and optical frame",
            )
        elif kind == JOINT:
            require(
                set(spec.units) <= {"m", "rad"}, "JointState positions require metres or radians"
            )
        else:
            require(
                (kind == ODOM and key == "state" and entry["child_frame_id"]) or kind == TWIST,
                "unsupported message or signal role",
            )
            require(entry["frame_id"], "a reference frame is required")
            units = (TWIST_FIELDS | POSE_FIELDS) if kind == ODOM else TWIST_FIELDS
            require(
                all(units.get(n) == u for n, u in zip(spec.names, spec.units)),
                "unknown ROS fields or unit mismatch",
            )
        out[topic] = Binding(key, kind, spec, entry["frame_id"], entry.get("child_frame_id"))
    return out


def source_hash(bag):
    require(not bag.is_symlink(), "refusing linked bag")
    if bag.is_file():
        require(bag.suffix in {".mcap", ".db3"}, "expected a ROS 2 .mcap or .db3 file")
        return file_hash(bag)
    parts = sorted(p for p in bag.iterdir() if p.suffix in (".mcap", ".db3"))
    require(parts and (bag / "metadata.yaml").is_file(), "expected an uncompressed rosbag2")
    require(not (bag / "metadata.yaml").is_symlink(), "linked metadata not allowed")
    import yaml

    meta = yaml.safe_load((bag / "metadata.yaml").read_bytes())["rosbag2_bagfile_information"]
    require(
        sorted(meta["relative_file_paths"]) == [p.name for p in parts],
        "bag storage files must be local",
    )
    digests = [file_hash(part) for part in parts]
    return digests[0] if len(digests) == 1 else sha256("".join(digests).encode()).hexdigest()


@contextmanager
def open_bag(bag):
    """Use only the installed standard type store. Never compile bag-provided definitions."""
    try:
        from rosbags.rosbag2 import Reader, ReaderError
        from rosbags.serde import SerdeError
        from rosbags.typesys import Stores, get_typestore
    except ImportError as exc:
        raise ValueError("install the rosbag extra for file import") from exc
    store = get_typestore(Stores.ROS2_JAZZY)

    def decode(link, data):
        require(link.ext.serialization_format == "cdr", "unsupported ROS encoding")
        require(len(data) <= 72 * 1024 * 1024, "ROS message too large")
        require(link.msgtype in SUPPORTED | {SCAN}, "unsupported ROS type")
        return store.deserialize_cdr(data, link.msgtype)

    try:
        with Reader(bag) as reader:
            yield reader, decode
    except (ReaderError, SerdeError, AssertionError, IndexError) as exc:
        raise ValueError("cannot read the ROS 2 bag with standard message definitions") from exc


def layout(kind, msg):
    values = {"frame_id": msg.header.frame_id}
    if kind == JOINT:
        values["joints"] = list(msg.name)
        require(
            len(set(msg.name)) == len(msg.name) == len(msg.position), "inconsistent joint positions"
        )
    elif kind == ODOM:
        values["child_frame_id"] = msg.child_frame_id
    elif kind == RAW:
        values.update(width=msg.width, height=msg.height, encoding=msg.encoding)
    elif kind == COMPRESSED:
        with Image.open(BytesIO(bytes(msg.data)), formats=["PNG", "JPEG"]) as image:
            values.update(width=image.width, height=image.height, encoding=image.format)
    elif kind == SCAN:
        values.update(beams=len(msg.ranges), time_increment_s=msg.time_increment)
    return values


def survey(bag: Path):
    """Inventory a local ROS 2 bag before choosing an explicit mapping or guessing roles."""
    original = source_hash(bag)
    with open_bag(bag) as (reader, decode):
        links = reader.connections
        rows = {
            c.id: {"topic": c.topic, "type": c.msgtype, "messages": c.msgcount, "review": []}
            for c in links
        }
        supported = [c for c in links if c.msgtype in SUPPORTED | {SCAN}]
        for c in links:
            flags = rows[c.id]["review"]
            if not c.msgcount:
                flags.append("no_messages")
            if c.msgtype in {
                "geometry_msgs/msg/Twist",
                "std_msgs/msg/Float64MultiArray",
                "std_msgs/msg/Float64",
            }:
                flags.append("no_header")
            if c.msgtype not in SUPPORTED:
                flags.append("no_recorder_mapping")
            if c.msgtype == JOINT:
                flags.append("verify_units_and_role")
        deltas = {c.id: [] for c in supported}
        if supported:
            for link, arrival, data in reader.messages(connections=supported):
                row = rows[link.id]
                flags = row["review"]
                if "cannot_decode" in flags:
                    continue
                try:
                    msg = decode(link, data)
                    info = layout(link.msgtype, msg)
                except (OSError, ValueError, Image.DecompressionBombError):
                    flags.append("cannot_decode")
                    continue
                stamp = msg.header.stamp
                when = stamp.sec * 10**9 + stamp.nanosec
                if (
                    stamp.sec < 0 or not 0 <= stamp.nanosec < 10**9
                ) and "invalid_stamp" not in flags:
                    flags.append("invalid_stamp")
                offset = arrival - when
                change = row.setdefault(
                    "log_minus_header_ns", {"min": offset, "max": offset, "change": 0}
                )
                change["min"] = min(change["min"], offset)
                change["max"] = max(change["max"], offset)
                if "header_begin_ns" not in row:
                    row.update(
                        info, header_begin_ns=when, arrival_begin_ns=arrival, gaps_after_ns=[]
                    )
                else:
                    change["change"] = offset - (row["arrival_begin_ns"] - row["header_begin_ns"])
                    if any(row[k] != v for k, v in info.items()) and "layout_changed" not in flags:
                        flags.append("layout_changed")
                    dt = when - row["header_end_ns"]
                    intervals = deltas[link.id]
                    if dt <= 0:
                        if "nonmonotonic" not in flags:
                            flags.append("nonmonotonic")
                    elif len(intervals) < 4096:
                        intervals.append((row["header_end_ns"], dt))
                    elif dt > row["gap_threshold_ns"] and len(row["gaps_after_ns"]) < 20:
                        row["gaps_after_ns"].append(row["header_end_ns"])
                    if len(intervals) == 4096 and "gap_threshold_ns" not in row:
                        row["gap_threshold_ns"] = 3 * statistics.median(x[1] for x in intervals)
                row.update(header_end_ns=when, arrival_end_ns=arrival)
        for row in rows.values():
            if (
                "header_end_ns" in row
                and "nonmonotonic" not in row["review"]
                and (
                    row["header_end_ns"] < row["arrival_begin_ns"]
                    or row["arrival_end_ns"] < row["header_begin_ns"]
                )
            ):
                row["review"].append("disjoint_time_ranges")
        for key, intervals in deltas.items():
            if not intervals:
                continue
            row = rows[key]
            median = statistics.median(x[1] for x in intervals)
            row["median_hz"] = round(1e9 / median, 3)
            active = [dt for _, dt in intervals if dt <= 3 * median]
            row["active_hz"] = round(1e9 * len(active) / sum(active), 3)
            row["rate_intervals"] = len(intervals)
            row["gap_threshold_ns"] = 3 * median
            row["gaps_after_ns"] = (
                [stamp for stamp, dt in intervals if dt > 3 * median] + row["gaps_after_ns"]
            )[:20]
            if row["gaps_after_ns"]:
                row["review"].append("time_gap")
    require(source_hash(bag) == original, "bag changed while reading")
    return {
        "source_sha256": original,
        "topics": list(rows.values()),
        "hardware": "unverified",
        "action_semantics": "unverified",
        "clock_alignment": "unverified",
        "scope": "First layout per topic. Rates use the first 4096 positive header intervals. Active rate excludes gaps over 3 median intervals (up to 20 gaps shown). Arrival fields are stored bag times. Differences to header stamps describe file values only. Verify source clocks, latency, gripper, command and unit conventions separately.",
    }


def convert_bag(
    bag: Path, profile, mapping, destination: Path, start_ns=0, stop_ns=2**63, *, timing=None
):
    """Keep the bag unchanged. Filter on header stamps using a half-open interval."""
    require(0 <= start_ns < stop_ns <= 2**63, "bad header-time interval")
    require(
        not destination.exists() and destination.suffix == ".mcap", "provide a new MCAP destination"
    )
    bindings = plan(profile, mapping)
    original = source_hash(bag)
    provenance = {
        "adapter": "rosbag2",
        "source_sha256": original,
        "mapping": mapping,
        "from_ns": start_ns,
        "until_ns": stop_ns,
        "timing": timing,
        "source_window_ns": [start_ns, stop_ns],
        "origin": "simulation" if profile.method.casefold() == "simulation" else "replay",
    }
    ignored = set()
    # Same source is grouped even when a bag is imported again with a different mapping.
    with tempfile.TemporaryDirectory(dir=destination.parent) as d:
        tmp = Path(d) / "converted.mcap"
        with open_bag(bag) as (reader, decode):
            selected = []
            for link in reader.connections:
                if link.topic in bindings:
                    require(
                        link.msgtype == bindings[link.topic].type, "type mismatch on " + link.topic
                    )
                    selected.append(link)
                else:
                    ignored.add(link.topic)
            require(
                len(selected) == len(bindings) and {c.topic for c in selected} == bindings.keys(),
                "missing or ambiguous ROS connection",
            )
            with Capture(tmp, profile, provenance=provenance) as writer:
                for link, _, data in reader.messages(connections=selected):
                    sample = bindings[link.topic].convert(decode(link, data))
                    if start_ns <= sample.t_ns < stop_ns:
                        writer.append(sample)
        require(writer.count.get("state"), "no state in selected header interval")
        from .timing import file_audit

        report = file_audit(tmp, profile)
        require(source_hash(bag) == original, "bag changed during conversion")
        digest = file_hash(tmp)
        os.link(tmp, destination)
    return dict(provenance, audit=report, ignored_topics=sorted(ignored), sha256=digest)


def subscription(profile, mapping):
    """Build only the subscriptions named by the operator. No calls to a controller."""
    try:
        from geometry_msgs.msg import TwistStamped
        from nav_msgs.msg import Odometry
        from rclpy.context import Context
        from rclpy.executors import SingleThreadedExecutor
        from rclpy.node import Node
        from rclpy.qos import qos_profile_sensor_data
        from sensor_msgs.msg import CompressedImage, JointState
        from sensor_msgs.msg import Image as ROSImage
    except ImportError as exc:
        raise ValueError(
            "run in a sourced ROS 2 environment with rclpy and common_interfaces"
        ) from exc
    types = {
        JOINT: JointState,
        ODOM: Odometry,
        TWIST: TwistStamped,
        RAW: ROSImage,
        COMPRESSED: CompressedImage,
    }
    bindings = plan(profile, mapping)

    def read(quit):
        ctx = Context()
        ctx.init(args=[])
        executor = None
        node = None
        try:
            node = Node(
                "exokern_observer_" + str(os.getpid()),
                context=ctx,
                use_global_arguments=False,
                enable_rosout=False,
                start_parameter_services=False,
            )
            executor = SingleThreadedExecutor(context=ctx)
            executor.add_node(node)
            received = deque()
            for topic, binding in bindings.items():

                def on_message(msg, b=binding):
                    received.append(b.convert(msg))

                node.create_subscription(
                    types[binding.type], topic, on_message, qos_profile_sensor_data
                )
            while ctx.ok() and not quit.is_set():
                executor.spin_once(timeout_sec=0.10)
                while received:
                    yield received.popleft()
        finally:
            if executor:
                executor.shutdown(timeout_sec=1.0)
            if node:
                node.destroy_node()
            ctx.try_shutdown()

    return read


def trace(model_file, snapshot, bag, binding, *, control=None):
    """Relate a saved publisher inventory to an input contract and actual bag headers."""
    from importlib.metadata import version

    from .skill.scripts.engineer import read_json, route

    try:
        import yaml
        from ros2_snapshot.snapshot import normalize
    except ImportError as exc:
        raise ValueError("install the rosbag extra for snapshot integration") from exc

    class Unique(yaml.SafeLoader):
        def construct_mapping(self, node, deep=False):
            pairs = super().construct_pairs(node, deep=deep)
            result = dict(pairs)
            require(len(result) == len(pairs), "ambiguous duplicate snapshot key")
            return result

    def read(path):
        require(
            path.is_file() and not path.is_symlink() and path.stat().st_size <= 16_000_000,
            "invalid input file",
        )
        return path.read_bytes()

    files = {"model": read(model_file), "snapshot": read(snapshot), "binding": read(binding)}
    if control:
        files["control"] = read(control)
    model = read_json(files["model"])
    try:
        require(
            not any(isinstance(token, yaml.AliasToken) for token in yaml.scan(files["snapshot"])),
            "expand YAML aliases before importing a snapshot",
        )
        raw = yaml.load(files["snapshot"], Loader=Unique)
    except (yaml.YAMLError, RecursionError) as exc:
        raise ValueError("invalid snapshot YAML") from exc
    require(
        isinstance(raw, dict)
        and raw.get("snapshot_version") == 1
        and isinstance(raw.get("topics"), dict),
        "expected a versioned saved ROS 2 publisher inventory",
    )
    graph = normalize(raw)
    configs = {"selected": read_json(files["binding"])}
    if control:
        configs["control"] = read_json(files["control"])
    headers = {}
    for cfg in configs.values():
        result = route(model, graph, [], cfg)
        if topic := result.get("topic"):
            headers[topic] = []
    original = source_hash(bag)
    conflicts = set()
    with open_bag(bag) as (reader, decode):
        links = [c for c in reader.connections if c.topic in headers]
        chosen = []
        for link in links:
            if (
                link.msgtype not in SUPPORTED | {SCAN}
                or link.msgtype != model["type"]
                or sum(c.topic == link.topic for c in links) != 1
            ):
                conflicts.add(link.topic)
            else:
                chosen.append(link)
        if chosen:
            for link, _, data in reader.messages(connections=chosen):
                header = decode(link, data).header
                require(0 <= header.stamp.nanosec < 10**9, "invalid nanoseconds")
                group = headers[link.topic]
                require(len(group) < 500_000, "select a shorter diagnostic bag")
                group.append(
                    {
                        "topic": link.topic,
                        "frame_id": header.frame_id,
                        "stamp_ns": header.stamp.sec * 10**9 + header.stamp.nanosec,
                    }
                )
    require(source_hash(bag) == original, "bag changed while tracing")
    report = {
        "basis": "recorded headers",
        "physical_grasp": "unverified",
        "input_sha256": {k: sha256(v).hexdigest() for k, v in files.items()} | {"bag": original},
        "versions": {k: version(k) for k in ("ros2-snapshot", "rosbags", "exokern-birch")},
    }
    for name, cfg in configs.items():
        result = route(model, graph, [h for group in headers.values() for h in group], cfg)
        if result.get("topic") in conflicts:
            result.update(
                status="unknown",
                reason="Conflicting, ambiguous or unsupported recorded message type",
            )
        report[name] = result
    return report
