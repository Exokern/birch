"""Translate chat or dictated requests into grounded, non-executing proposals."""

import copy
import importlib.util
import json
import unittest

from portable import invoke
from test_cli import invoke as cli

SCRIPT = "birch-robotics-engineer/scripts/request.py"


class Requests(unittest.TestCase):
    def setUp(self):
        self.request = {"action": "pick", "roles": {"object": "Teil X", "source": "Y"}}
        self.scene = {
            "id": "cell",
            "basis": "recording",
            "now_ns": 1_100_000_000,
            "max_age_ms": 150,
            "clock_error_ms": 1,
            "entities": [
                {
                    "id": "part-17",
                    "names": ["Teil X", "Part X"],
                    "at": "bin-1",
                    "kind": "object",
                    "ns": 1_000_000_000,
                },
                {"id": "bin-1", "names": ["Y"], "kind": "place", "ns": 1_000_000_000},
            ],
            "capabilities": {"pick": {"object": "object", "source": "place"}},
        }

    def preview(self):
        return invoke(SCRIPT, self.request, self.scene)

    def test_pick_only_never_fills_in_a_destination(self):
        r = self.preview()
        self.assertEqual(r["status"], "preview")
        self.assertEqual(r["resolved"], {"object": "part-17", "source": "bin-1"})
        self.assertFalse(r["sent"])
        self.assertEqual(r["authority"], "none")

    def test_ambiguous_never_guesses_and_an_explicit_id_resolves(self):
        self.scene["entities"].append(dict(self.scene["entities"][0], id="part-76"))
        r = self.preview()
        self.assertEqual(r["status"], "clarify")
        self.assertIn("ambiguous_object", r["issues"])
        self.assertEqual(r["candidates"]["object"], ["part-17", "part-76"])
        self.request["roles"]["object"] = "part-17"
        self.assertEqual(self.preview()["status"], "preview")

    def test_unique_source_relation_can_resolve_otherwise_identical_names(self):
        current = self.scene["entities"][0]
        other = dict(current, id="part-76", at="bin-2")
        second = dict(self.scene["entities"][1], id="bin-2", names=["Z"])
        self.scene["entities"].extend([second, other])
        for role_order in (False, True):
            if role_order:
                self.scene["entities"].reverse()
                self.scene["capabilities"]["pick"] = {"source": "place", "object": "object"}
            for place, expected in (("Y", "part-17"), ("Z", "part-76")):
                self.request["roles"]["source"] = place
                result = self.preview()
                self.assertEqual(result["candidates"]["object"], ["part-17", "part-76"])
                self.assertEqual(result["status"], "preview")
                self.assertEqual(result["resolved"]["object"], expected)
                self.assertEqual(result["authority"], "none")
                self.assertFalse(result["sent"])

    def test_a_source_cannot_override_an_explicit_id_shadowed_by_an_alias(self):
        obj, source = self.scene["entities"]
        self.scene["entities"].extend(
            [
                dict(source, id="other-bin", names=["Z"]),
                dict(obj, id="other-part", names=["PART-17"], at="other-bin"),
            ]
        )
        self.request["roles"] = {"object": "part-17", "source": "Z"}
        self.assertIn("ambiguous_object", self.preview()["issues"])

    def test_source_does_not_resolve_uncertain_incomplete_or_stale_observations(self):
        baseline = copy.deepcopy(self.scene)
        for changed in (
            "object",
            "second",
            "place",
            "other-place",
            "relation",
            "missing",
            "aliased",
            "clock",
            "outside",
            "both-here",
        ):
            with self.subTest(changed):
                self.scene = copy.deepcopy(baseline)
                obj, origin = self.scene["entities"]
                other = dict(obj, id="other", at="z")
                second = dict(origin, id="z", names=["Z"])
                self.scene["entities"].extend([other, second])
                if changed in ("object", "second", "place", "other-place"):
                    {"object": obj, "second": other, "place": origin, "other-place": second}[
                        changed
                    ]["ns"] = 0
                elif changed == "relation":
                    other.pop("at")
                elif changed == "missing":
                    self.scene["entities"].remove(second)
                elif changed == "aliased":
                    second["names"] = ["Y"]
                elif changed == "clock":
                    self.scene["clock_error_ms"] = None
                elif changed == "outside":
                    obj["at"] = "z"
                elif changed == "both-here":
                    other["at"] = origin["id"]
                result = self.preview()
                self.assertIn("ambiguous_object", result["issues"])
                self.assertNotIn("object", result["resolved"])
                self.assertEqual(result["status"], "clarify")

    def test_no_source_or_unknown_input_or_unsupported_capability(self):
        del self.request["roles"]["source"]
        self.assertIn("missing_source", self.preview()["issues"])
        self.request["roles"]["source"] = "not a location"
        self.assertIn("unknown_source", self.preview()["issues"])
        self.request["action"] = "insert"
        self.assertIn("unregistered_action", self.preview()["issues"])

    def test_old_or_future_object_different_source_or_unknown_clocks(self):
        for cause in ("stale", "future", "source", "clock", "budget"):
            self.setUp()
            obj = self.scene["entities"][0]
            if cause == "stale":
                obj["ns"] = 100
            if cause == "future":
                obj["ns"] = 2_000_000_000
            if cause == "source":
                obj["at"] = "other"
            if cause == "clock":
                self.scene["clock_error_ms"] = None
            if cause == "budget":
                self.scene["clock_error_ms"] = 60
            self.assertEqual(self.preview()["status"], "clarify", cause)

    def test_mobile_navigation_or_custom_actions_do_not_require_a_gripper(self):
        self.request = {"action": "dock", "roles": {"destination": "Y"}}
        self.scene["capabilities"] = {"dock": {"destination": "place"}}
        self.assertEqual(self.preview()["status"], "preview")

    def test_role_confusion_does_not_silently_change_the_requested_task(self):
        self.request["roles"]["destination"] = "Y"
        self.assertIn("unexpected_destination", self.preview()["issues"])
        self.request["roles"]["object"] = "Y"
        self.assertEqual(self.preview()["status"], "clarify")

    def test_malformed_or_duplicate_entity_or_command_injection_rejected(self):
        for what in ("duplicate", "approval", "basis", "time", "motion", "empty"):
            self.setUp()
            if what == "duplicate":
                self.scene["entities"].append(copy.deepcopy(self.scene["entities"][0]))
            if what == "approval":
                self.request["approval"] = True
            if what == "basis":
                self.scene["basis"] = "live"
            if what == "time":
                self.scene["now_ns"] = False
            if what == "motion":
                self.request["action"] = ";run abc"
            if what == "empty":
                self.scene["capabilities"]["pick"] = {}
            self.assertEqual(
                invoke(SCRIPT, self.request, self.scene, check=False).returncode, 2, what
            )

    @unittest.skipUnless(importlib.util.find_spec("mujoco"), "simulation extra")
    def test_simulated_pick_really_lifts_and_excludes_a_miss(self):
        r = cli("request", "--example", "pick", "--simulate")
        self.assertEqual(r.returncode, 0, r.stderr)
        result = json.loads(r.stdout)
        self.assertEqual(result["basis"], "simulation")
        sim = result["simulation"]
        self.assertTrue(sim["observed"]["held"])
        for trial in ("observed", "countercheck"):
            self.assertEqual(sim[trial]["position_limits"]["status"], "unverified")
        self.assertGreater(sim["observed"]["final_lift_m"], 0.12)
        self.assertFalse(sim["countercheck"]["held"])
        self.assertNotIn("stable_on_fixture", sim["observed"])
        self.assertFalse(result["sent"])

    def test_recorded_scene_is_never_bound_to_the_builtin_simulator(self):
        self.assertEqual(
            invoke(
                SCRIPT, self.request, self.scene, options=("--simulate",), check=False
            ).returncode,
            2,
        )
