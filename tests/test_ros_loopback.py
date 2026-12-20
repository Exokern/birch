"""Opt-in rclpy integration using randomly named synthetic observation topics on loopback."""

import argparse
import os
import tempfile
import time
import unittest
import uuid
from pathlib import Path


@unittest.skipUnless(
    os.getenv("EXOKERN_TEST_LOCAL_ROS") == "1", "opt-in isolated ROS 2 loopback test"
)
class LocalDDS(unittest.TestCase):
    def test_observation_subscription_with_real_rclpy(self):
        from exokern_birch.skill.scripts import project
        from rclpy.context import Context
        from rclpy.node import Node
        from sensor_msgs.msg import JointState

        from exokern_birch.observe import Observer
        from exokern_birch.ros import JOINT, subscription
        from exokern_birch.station import Station
        from exokern_birch.streams import Profile

        self.assertEqual(os.environ.get("ROS_AUTOMATIC_DISCOVERY_RANGE"), "LOCALHOST")
        self.assertEqual(os.environ.get("RMW_IMPLEMENTATION"), "rmw_cyclonedds_cpp")
        self.assertTrue(
            any('name="' + n + '"' in os.environ.get("CYCLONEDDS_URI", "") for n in ("lo", "lo0"))
        )
        prefix = "/test_" + uuid.uuid4().hex
        spec = {"names": ["slide", "angle"], "units": ["m", "rad"], "hz": 20}
        profile = Profile(
            robot="Synthetic",
            task="Clock check",
            method="generated",
            state=spec,
            action=spec,
            action_kind="command",
            clock="shared",
            sync_ms=2,
            min_duration_s=0.3,
        )
        topics = {
            k: {"topic": prefix + "/" + k, "type": JOINT, "frame_id": "synthetic"}
            for k in ("state", "action")
        }
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "synthetic"
            project.initialize(
                root,
                argparse.Namespace(
                    goal="Loopback", lang="en", id="test", demo=True, track="engineering"
                ),
            )
            station = Station(root, profile, origin="simulation", source_id="synthetic-input")
            ctx = Context()
            ctx.init(args=[])
            node = Node(
                "fixture_" + uuid.uuid4().hex,
                context=ctx,
                enable_rosout=False,
                start_parameter_services=False,
            )
            observer = Observer(station, read=subscription(profile, topics))
            try:
                pubs = {
                    k: node.create_publisher(JointState, t["topic"], 10) for k, t in topics.items()
                }
                observer.start()
                deadline = time.monotonic() + 8
                while time.monotonic() < deadline and not all(
                    p.get_subscription_count() == 1 for p in pubs.values()
                ):
                    self.assertIsNone(station.fault)
                    time.sleep(0.05)
                self.assertTrue(all(p.get_subscription_count() == 1 for p in pubs.values()))
                station.start()
                for i in range(15):
                    for key, pub in pubs.items():
                        msg = JointState()
                        msg.header.frame_id = "synthetic"
                        msg.header.stamp.sec = 1
                        msg.header.stamp.nanosec = i * 50000000
                        msg.name = ["angle", "slide"]
                        msg.position = [0.01 * i, 0.10 if key == "state" else 0.11]
                        pub.publish(msg)
                    time.sleep(0.05)
                deadline = time.monotonic() + 2
                while (
                    time.monotonic() < deadline
                    and station.sink
                    and station.sink.count["action"] < 15
                ):
                    time.sleep(0.02)
                self.assertIsNone(station.fault)
                result = station.stop()["audit"]
                self.assertEqual(result["streams"]["action"]["count"], 15)
                self.assertTrue(result["eligible"])
                self.assertAlmostEqual(result["sync_ms"], 0)
                self.assertEqual(station.latest["state"].data[0], 0.10)
                self.assertEqual(station.latest["action"].data[0], 0.11)
                self.assertTrue(
                    all(node.count_publishers(t["topic"]) == 1 for t in topics.values())
                )
            finally:
                observer.close()
                node.destroy_node()
                ctx.try_shutdown()
                station.close()
