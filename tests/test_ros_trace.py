"""Same sensor messages, two possible final topic bindings, one missing input."""

import importlib.util
import json
import os
import tempfile
import unittest
import uuid
from pathlib import Path

import test_ros
from support import EX, load
from test_cli import invoke


def inputs(root, topic, frame):
    model = load(EX / "camera/model.json")
    model["frame_id"] = frame
    route = load(EX / "camera/remap.json")
    route["remaps"][model["topic"]] = topic
    for name, obj in (("model", model), ("remap", route)):
        (root / f"{name}.json").write_text(json.dumps(obj))
    return root / "model.json", root / "remap.json", EX / "camera/direct.json"


@unittest.skipUnless(
    importlib.util.find_spec("rosbags") and importlib.util.find_spec("ros2_snapshot"),
    "optional ROS file tools",
)
class Trace(unittest.TestCase):
    def test_file_based_pair_with_package_snapshot_and_rosbag(self):
        from ros2_snapshot.snapshot import dump
        from rosbags.rosbag2 import StoragePlugin

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            topic = "/right/image"
            bag = root / "original"
            test_ros.Bag().make(bag, StoragePlugin.MCAP)
            model, binding, control = inputs(root, topic, "right_optical")
            graph = load(EX / "camera/graph.json")
            graph["topics"] = {topic: graph["topics"]["/new/image"]}
            snapshot = root / "system.yaml"
            dump(graph, str(snapshot))
            args = ["trace-ros", model, snapshot, bag, binding, "--control", control]
            proc = invoke(*args)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            data = json.loads(proc.stdout)
            self.assertEqual(data["selected"]["messages"], 11)
            self.assertEqual(data["selected"]["status"], "observed")
            self.assertEqual(data["control"]["status"], "missing_input")
            self.assertEqual(data["physical_grasp"], "unverified")
            self.assertIn("ros2-snapshot", data["versions"])
            graph["topics"][topic]["publishers"]["/camera"]["reliability"] = "best_effort"
            dump(graph, str(snapshot))
            self.assertEqual(json.loads(invoke(*args).stdout)["selected"]["status"], "qos_mismatch")
            snapshot.write_text("snapshot_version: 1\ntopics: {}\ntopics: {}\n")
            self.assertEqual(invoke(*args).returncode, 2)

    @unittest.skipUnless(os.getenv("EXOKERN_TEST_LOCAL_ROS") == "1", "isolated ROS 2 loopback only")
    def test_native_image_publisher_snapshot_with_received_cdr(self):
        import rclpy
        from rclpy.serialization import serialize_message
        from ros2_snapshot.capture import capture
        from ros2_snapshot.snapshot import dump
        from rosbags.rosbag2 import Writer
        from rosbags.typesys import Stores, get_typestore
        from sensor_msgs.msg import Image

        from exokern_birch.ros import trace

        self.assertEqual(os.environ["ROS_AUTOMATIC_DISCOVERY_RANGE"], "LOCALHOST")
        self.assertIn('name="lo', os.environ["CYCLONEDDS_URI"])
        self.assertIn("<AllowMulticast>false", os.environ["CYCLONEDDS_URI"])
        self.assertEqual(os.environ.get("RMW_IMPLEMENTATION"), "rmw_cyclonedds_cpp")
        uid = uuid.uuid4().hex
        topic = f"/test_{uid}/new/image"
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            bag = root / "original"
            snapshot = root / "local.yaml"
            model, binding, control = inputs(root, topic, "right_optical")
            rclpy.init(args=[])
            node = rclpy.create_node(
                "simulated_camera_" + uid, enable_rosout=False, start_parameter_services=False
            )
            try:
                pub = node.create_publisher(Image, topic, 10)
                observed = []
                node.create_subscription(Image, topic, observed.append, 10)
                snap = capture(wait=0.8, max_wait=3, with_params=False)
                self.assertIn(topic, snap["topics"])
                dump(snap, str(snapshot))
                for i in range(5):
                    msg = Image()
                    msg.header.frame_id = "right_optical"
                    msg.header.stamp.sec = 12
                    msg.header.stamp.nanosec = i * 50000000
                    msg.width = 4
                    msg.height = 2
                    msg.step = 12
                    msg.encoding = "rgb8"
                    msg.data = [i] * 24
                    pub.publish(msg)
                    for _ in range(10):
                        rclpy.spin_once(node, timeout_sec=0.05)
                        if len(observed) > i:
                            break
                self.assertEqual(len(observed), 5)
                with Writer(bag, version=9) as writer:
                    link = writer.add_connection(
                        topic, test_ros.IMAGE, typestore=get_typestore(Stores.ROS2_JAZZY)
                    )
                    for msg in observed:
                        writer.write(
                            link, 12_000_000_000 + msg.header.stamp.nanosec, serialize_message(msg)
                        )
            finally:
                node.destroy_node()
                rclpy.try_shutdown()
            data = trace(model, snapshot, bag, binding, control=control)
            self.assertEqual(data["selected"]["messages"], 5)
            self.assertEqual(data["selected"]["status"], "observed")
            self.assertEqual(data["control"]["status"], "missing_input")
