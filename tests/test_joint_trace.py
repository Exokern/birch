"""Read measured qpos, including the states between two task observations."""

import importlib.util
import json
import runpy
import unittest

from support import SKILL


@unittest.skipUnless(importlib.util.find_spec("mujoco"), "requires the simulation extra")
class NativeMotion(unittest.TestCase):
    def setUp(self):
        import mujoco

        self.mj = mujoco
        self.trace = runpy.run_path(str(SKILL / "scripts" / "motion.py"))["JointTrace"]
        # The free body places the next two qpos entries at 7 and 8, not 1 and 2.
        self.model = mujoco.MjModel.from_xml_string("""
        <mujoco>
          <option gravity="0 0 0" timestep="0.002"/>
          <worldbody>
            <body pos="1 0 0"><freejoint/><geom size=".01"/></body>
            <body>
              <joint name="lift" type="slide" range="-.05 .1"/>
              <joint name="arm" type="hinge" range="-90 90"/>
              <geom size=".03"/>
            </body>
          </worldbody>
        </mujoco>
        """)
        self.data = mujoco.MjData(self.model)
        self.data.time = 0.4  # a simulator can settle before reset returns

    def step(self):
        self.mj.mj_step(self.model, self.data)

    def test_interior_excursion_even_when_endpoints_look_right(self):
        trace = self.trace(self.model, self.data, steps=2)
        self.step()
        self.data.joint("lift").qpos[0] = 0.10001
        trace.observe()
        self.step()
        self.data.joint("lift").qpos[0] = 0.09
        trace.observe()
        r = trace.report()
        self.assertTrue(r["complete"])
        self.assertEqual(r["status"], "outside")
        self.assertEqual(r["samples"], 3)
        self.assertEqual(r["checked"], ["lift", "arm"])
        (event,) = r["excursions"]
        self.assertEqual((event["name"], event["first_sample"], event["samples"]), ("lift", 1, 1))
        self.assertAlmostEqual(event["peak"], 0.00001)
        self.assertEqual(event["unit"], "model_length")
        json.dumps(r, allow_nan=False)

    def test_reset_is_a_sample_and_incomplete_timing_does_not_hide_violations(self):
        self.data.joint("arm").qpos[0] = -1.6
        r = self.trace(self.model, self.data, steps=10).report()
        self.assertFalse(r["complete"])
        self.assertEqual(r["status"], "outside")
        (event,) = r["excursions"]
        self.assertEqual((event["name"], event["first_sample"], event["unit"]), ("arm", 0, "rad"))

    def test_gap_repeated_sample_and_early_stop(self):
        for schedule in [(2, 0), (0, 1), (1,)]:
            trace = self.trace(self.model, self.data, steps=2)
            for count in schedule:
                for _ in range(count):
                    self.step()
                trace.observe()
            r = trace.report()
            self.assertFalse(r["complete"])
            self.assertEqual(r["status"], "unverified")

    def test_all_declared_position_limits_and_no_unsupported_claims(self):
        trace = self.trace(self.model, self.data, steps=1)
        self.step()
        trace.observe()
        self.assertEqual(trace.report()["status"], "within_declared")
        self.assertEqual(trace.report()["unsupported"], [])
        self.data.qpos[7] = float("nan")
        with self.assertRaises(ValueError):
            self.trace(self.model, self.data, steps=1)

    def test_one_unsupported_bounded_joint_keeps_verdict_open(self):
        model = self.mj.MjModel.from_xml_string("""
        <mujoco><worldbody><body>
          <joint type="ball" name="wrist" range="0 60"/><geom size=".01"/>
          <body pos=".3 0 0"><joint name="lift" type="slide" range="-.05 .1"/><geom size=".03"/></body>
        </body></worldbody></mujoco>
        """)
        data = self.mj.MjData(model)
        trace = self.trace(model, data, steps=1)
        self.mj.mj_step(model, data)
        trace.observe()
        self.assertEqual(trace.report()["unsupported"], ["wrist"])
        self.assertEqual(trace.report()["status"], "unverified")

    def test_task_success_without_model_ranges(self):
        from exokern_birch import scara

        for pick in [False, True]:
            r = scara.experiment(pick_only=pick)
            self.assertTrue(r["held" if pick else "stable_on_fixture"])
            measured = r["position_limits"]
            self.assertEqual(measured["status"], "unverified")
            self.assertEqual(measured["checked"], [])
            self.assertEqual(len(measured["without_range"]), 6)
            self.assertEqual(measured["samples"], 2026 if pick else 4751)
