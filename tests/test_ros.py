"""Conformance tests use real ROS 2 SQLite and MCAP containers, no ROS daemon."""

import importlib.util
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as Obj

import numpy as np

from exokern_birch.streams import Profile, samples

JOINT = "sensor_msgs/msg/JointState"
IMAGE = "sensor_msgs/msg/Image"
CMD = "geometry_msgs/msg/TwistStamped"


def arm():
    return Profile(
        robot="Arm",
        task="reach",
        method="operator",
        clock="shared",
        sync_ms=8,
        min_duration_s=0.25,
        state={"names": ["j1", "finger"], "units": ["rad", "m"], "hz": 10},
        action={"names": ["j1", "finger"], "units": ["rad", "m"], "hz": 10},
        action_kind="command",
        cameras={"wrist": {"width": 4, "height": 2, "hz": 10}},
    )


def binding():
    return {
        "state": {"topic": "/state", "type": JOINT, "frame_id": "base"},
        "action": {"topic": "/target", "type": JOINT, "frame_id": "base"},
        "camera.wrist": {"topic": "/right/image", "type": IMAGE, "frame_id": "right_optical"},
    }


def header(frame="base"):
    return Obj(stamp=Obj(sec=1, nanosec=25), frame_id=frame)


class Messages(unittest.TestCase):
    def setUp(self):
        from exokern_birch import ros

        self.ros = ros

    def test_mapping_is_explicit_and_disjoint(self):
        for key, value in [
            ("topic", "/state"),
            ("topic", "relative"),
            ("type", "std_msgs/msg/String"),
            ("type", IMAGE),
        ]:
            b = binding()
            b["action"][key] = value
            with self.assertRaises(ValueError):
                self.ros.plan(arm(), b)
        b = binding()
        del b["state"]
        with self.assertRaises(ValueError):
            self.ros.plan(arm(), b)

    def test_joint_names_control_order_and_units_and_frame_are_checked(self):
        get = self.ros.plan(arm(), binding())["/state"]
        msg = Obj(header=header(), position=[2.0, 1.0], name=["finger", "j1"])
        self.assertEqual(get.convert(msg).data, (1.0, 2.0))
        self.assertEqual(get.convert(msg).t_ns, 1000000025)
        msg.name = ["j1", "j1"]
        with self.assertRaises(ValueError):
            get.convert(msg)
        msg.name = ["j1", "finger"]
        msg.header.frame_id = "another"
        with self.assertRaises(ValueError):
            get.convert(msg)
        p = arm()
        p.state.units[1] = "cm"
        with self.assertRaises(ValueError):
            self.ros.plan(p, binding())

    def test_mobile_uses_parent_and_child_frames_and_units(self):
        p = Profile(
            robot="cart",
            task="route",
            method="teleop",
            clock="shared",
            sync_ms=8,
            min_duration_s=1,
            state={"names": ["x", "y", "vx", "wz"], "units": ["m", "m", "m/s", "rad/s"], "hz": 30},
            action={"names": ["vx", "wz"], "units": ["m/s", "rad/s"], "hz": 20},
            action_kind="command",
        )
        m = self.ros.plan(
            p,
            {
                "state": {
                    "type": "nav_msgs/msg/Odometry",
                    "topic": "/odom",
                    "frame_id": "map",
                    "child_frame_id": "body",
                },
                "action": {"type": CMD, "frame_id": "body", "topic": "/cmd"},
            },
        )
        twist = Obj(linear=Obj(x=0.3, y=0.4, z=0), angular=Obj(x=0, y=0, z=-0.3))
        msg = Obj(
            header=header("map"),
            child_frame_id="body",
            pose=Obj(
                pose=Obj(position=Obj(x=0.52, y=0.3, z=0), orientation=Obj(x=0, y=0, z=0, w=1.0))
            ),
            twist=Obj(twist=twist),
        )
        self.assertEqual(m["/odom"].convert(msg).data, (0.52, 0.3, 0.3, -0.3))
        msg.child_frame_id = "other"
        with self.assertRaises(ValueError):
            m["/odom"].convert(msg)
        self.assertEqual(
            m["/cmd"].convert(Obj(header=header("body"), twist=twist)).data, (0.3, -0.3)
        )

    def test_padded_bgr_image_is_converted_and_depth_is_not_guessed(self):
        from io import BytesIO

        from PIL import Image

        g = self.ros.plan(arm(), binding())["/right/image"]
        obj = Obj(
            header=header("right_optical"),
            width=4,
            height=2,
            step=16,
            encoding="bgr8",
            data=bytes(([50, 30, 10] * 4 + [0] * 4) * 2),
        )
        img = Image.open(BytesIO(g.convert(obj).data))
        self.assertEqual(img.getpixel((1, 1)), (10, 30, 50))
        obj.encoding = "16UC1"
        with self.assertRaises(ValueError):
            g.convert(obj)


@unittest.skipUnless(importlib.util.find_spec("rosbags"), "install [rosbag]")
class Bag(unittest.TestCase):
    def make(self, bag, plugin):
        from rosbags.rosbag2 import Writer
        from rosbags.typesys import Stores, get_typestore

        store = get_typestore(Stores.ROS2_JAZZY)
        F = store.types
        with Writer(bag, version=9, storage_plugin=plugin) as writer:
            conn = {
                k: writer.add_connection(v["topic"], v["type"], typestore=store)
                for k, v in binding().items()
            }
            extra = writer.add_connection(
                "/other_target", "geometry_msgs/msg/Twist", typestore=store
            )
            zero = F["geometry_msgs/msg/Vector3"](0.0, 0.0, 0.0)
            writer.write(
                extra,
                32_000_000_000,
                store.serialize_cdr(F[extra.msgtype](zero, zero), extra.msgtype),
            )
            for i in range(11):
                for key, link in conn.items():
                    header = F["std_msgs/msg/Header"](
                        F["builtin_interfaces/msg/Time"](4 + i // 10, (i % 10) * 100_000_000),
                        binding()[key]["frame_id"],
                    )
                    if link.msgtype == JOINT:
                        msg = F[JOINT](
                            header,
                            ["finger", "j1"],
                            np.array([0.03, float(i + (key == "action"))]),
                            np.zeros(0),
                            np.zeros(0),
                        )
                    else:
                        msg = F[IMAGE](header, 2, 4, "rgb8", 0, 12, np.full(24, i, dtype=np.uint8))
                    # Arrival time is deliberately unrelated to header time.
                    writer.write(
                        link,
                        32_000_000_000 + i * 100_000_000,
                        store.serialize_cdr(msg, link.msgtype),
                    )

    def test_survey_needs_no_mapping_and_separates_arrival_from_source_time(self):
        from rosbags.rosbag2 import StoragePlugin

        from exokern_birch.ros import survey

        for plugin in (StoragePlugin.SQLITE3, StoragePlugin.MCAP):
            with tempfile.TemporaryDirectory() as d:
                folder = Path(d) / "bag"
                self.make(folder, plugin)
                report = survey(folder)
                self.assertEqual(report["hardware"], "unverified")
                self.assertEqual(report["action_semantics"], "unverified")
                panel = {r["topic"]: r for r in report["topics"]}
                cam = panel["/right/image"]
                self.assertEqual(cam["header_begin_ns"], 4_000_000_000)
                self.assertEqual(cam["arrival_begin_ns"], 32_000_000_000)
                self.assertEqual(
                    cam["log_minus_header_ns"],
                    {"min": 28_000_000_000, "max": 28_000_000_000, "change": 0},
                )
                self.assertIn("disjoint_time_ranges", cam["review"])
                self.assertEqual(report["clock_alignment"], "unverified")
                self.assertEqual(cam["median_hz"], 10)
                self.assertEqual(cam["frame_id"], "right_optical")
                self.assertEqual((cam["width"], cam["height"], cam["encoding"]), (4, 2, "rgb8"))
                self.assertEqual(panel["/state"]["joints"], ["finger", "j1"])
                self.assertIn("verify_units_and_role", panel["/target"]["review"])
                self.assertIn("no_header", panel["/other_target"]["review"])
                self.assertNotIn("median_hz", panel["/other_target"])
                self.assertEqual(list(Path(d).iterdir()), [folder])

    def test_survey_flags_gaps_and_conflicting_layouts(self):
        from rosbags.rosbag2 import Writer
        from rosbags.typesys import Stores, get_typestore

        from exokern_birch.ros import survey

        store = get_typestore(Stores.ROS2_JAZZY)
        f = store.types
        with tempfile.TemporaryDirectory() as d:
            bag = Path(d) / "bag"
            with Writer(bag, version=9) as writer:
                link = writer.add_connection("/test", JOINT, typestore=store)
                for i, ns in enumerate((0, 20, 40, 60, 400, 420, 420)):
                    stamp = f["builtin_interfaces/msg/Time"](7, ns * 1000000)
                    header = f["std_msgs/msg/Header"](stamp, "base" if i != 4 else "unknown")
                    msg = f[JOINT](
                        header, ["j1" if i < 2 else "j2"], np.ones(1), np.zeros(0), np.zeros(0)
                    )
                    writer.write(link, 100 + i, store.serialize_cdr(msg, JOINT))
            info = survey(bag)["topics"][0]
            self.assertEqual(info["median_hz"], 50)
            self.assertEqual(info["gaps_after_ns"], [7060000000])
            self.assertTrue({"layout_changed", "nonmonotonic", "time_gap"} <= set(info["review"]))

    @unittest.skipUnless(os.environ.get("YAM_DIR"), "optional public ROS bag")
    def test_arm_simulation_distinguishes_frame_rate_from_rounded_clock_ticks(self):
        from support import EX, load

        from exokern_birch.ros import convert_bag, survey

        source = (
            Path(os.environ["YAM_DIR"])
            / "ros-bags/fixture/rosbag2_so100_sim/rosbag2_so100_sim.mcap"
        )
        rows = {r["topic"]: r for r in survey(source)["topics"]}
        front = rows["/camera/front/image_raw/compressed"]
        self.assertEqual(len(front["gaps_after_ns"]), 2)
        self.assertEqual(front["active_hz"], 15)
        self.assertEqual(front["median_hz"], 16.667)
        self.assertEqual(rows["/joint_states"]["active_hz"], 50)
        self.assertIn("no_header", rows["/arm_controller/commands"]["review"])
        p = Profile.load(EX / "ros/so100.json")
        with tempfile.TemporaryDirectory() as d:
            for i in range(3):
                start = 1700000000000000000 + i * 30000000000
                out = Path(d) / f"{i}.mcap"
                result = convert_bag(
                    source, p, load(EX / "ros/so100-topics.json"), out, start, start + 3000000000
                )
                self.assertEqual(result["audit"]["blockers"], ["action_target_unknown"])
                self.assertEqual(result["audit"]["streams"]["state"]["count"], 134)
                self.assertEqual(result["audit"]["streams"]["camera.front"]["count"], 40)
                self.assertEqual(result["audit"]["streams"]["camera.wrist"]["count"], 40)

    def test_actual_bag_formats_filter_by_header_and_preserve_original(self):
        from rosbags.rosbag2 import StoragePlugin

        from exokern_birch.ros import convert_bag

        for plugin in (StoragePlugin.SQLITE3, StoragePlugin.MCAP):
            with tempfile.TemporaryDirectory() as d:
                folder = Path(d) / "bag"
                self.make(folder, plugin)
                p = arm()
                raw = Path(d) / "take.mcap"
                report = convert_bag(folder, p, binding(), raw, 4_100_000_000, 4_600_000_000)
                self.assertFalse(report["audit"]["eligible"])
                self.assertEqual(report["audit"]["blockers"], ["clock_evidence_missing"])
                self.assertEqual(report["audit"]["streams"]["state"]["count"], 5)
                self.assertEqual(next(samples(raw, p)).t_ns, 4_100_000_000)
                self.assertTrue(report["source_sha256"])
                with self.assertRaises((ValueError, FileExistsError)):
                    convert_bag(folder, p, binding(), raw)
                bad = binding()
                bad["state"]["topic"] = "/missing"
                out = Path(d) / "not-written.mcap"
                with self.assertRaises(ValueError):
                    convert_bag(folder, p, bad, out)
                self.assertFalse(out.exists())
