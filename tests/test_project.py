import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from support import EX, SKILL

PROJECT = SKILL / "scripts" / "project.py"
FR5 = EX / "fr5"


class Project(unittest.TestCase):
    def test_status_without_arguments_discovers_only_the_working_directory(self):
        def query(folder, *args):
            return subprocess.run(
                [sys.executable, "-I", str(PROJECT), "status", *args],
                cwd=folder,
                capture_output=True,
                text=True,
                check=False,
            )

        before = set(self.root.iterdir())
        for args in ((), (".",), ("--history",)):
            absent = query(self.root, *args)
            self.assertEqual(absent.returncode, 0, absent.stderr)
            self.assertEqual(json.loads(absent.stdout)["project_record"], "absent")
        self.assertEqual(set(self.root.iterdir()), before)
        self.assertIn("No BIRCH", query(self.root, "--markdown").stdout)
        tracked = query(self.db)
        self.assertEqual(tracked.returncode, 0, tracked.stderr)
        self.assertEqual(json.loads(tracked.stdout)["revision"], self.cli("status")["revision"])
        self.assertEqual(query(self.root, "does-not-exist").returncode, 2)
        (self.root / "project.json").write_text("{}")
        self.assertEqual(query(self.root).returncode, 2)
        (self.root / "history").mkdir()
        self.assertEqual(query(self.root).returncode, 2)

    def test_portable_project_script_supports_isolated_python(self):
        for name in ("project.py", "engineer.py"):
            command = [sys.executable, "-I", str(PROJECT.with_name(name)), "--help"]
            result = subprocess.run(
                command, cwd=self.root, capture_output=True, text=True, check=False
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("usage:", result.stdout)

    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.db = self.root / "cell"
        self.init()
        self.file = self.db / "evidence" / "record.txt"
        self.file.write_text("Fictional inspection for unit testing only.")

    def cli(self, op, *args, ok=True):
        p = subprocess.run(
            [sys.executable, str(PROJECT), op, str(self.db), *map(str, args)],
            check=False,
            text=True,
            capture_output=True,
        )
        if ok:
            self.assertEqual(p.returncode, 0, p.stderr)
            return json.loads(p.stdout)
        self.assertEqual(p.returncode, 2, p.stderr)
        self.assertFalse(p.stdout)
        return p.stderr

    def init(self):
        return self.cli(
            "init",
            "--id",
            "lab",
            "--track",
            "unboxing",
            "--platform",
            "arm",
            "--goal",
            "Offline intake",
            "--lang",
            "de",
            "--demo",
        )

    def update(self, changes, ok=True, **other):
        data = {
            "project": "lab",
            "base": self.cli("status")["revision"],
            "demo": True,
            "changes": changes,
        }
        data.update(other)
        p = self.root / "event.json"
        p.write_text(json.dumps(data))
        return self.cli("record", p, ok=ok)

    def field(self, v="fixture", source="review", **other):
        return dict(
            value=v, source=source, file="evidence/record.txt", reviewer="fixture reviewer", **other
        )

    def identify(self):
        return {
            "arm": self.field("FR5", "nameplate"),
            "controller": self.field("unit-A", "nameplate"),
            "supply_label": self.field("class-A", "nameplate"),
            "kit": self.field(source="inspection"),
            "country": self.field("DE", "user"),
            "computer": self.field("Linux", "user"),
            "manual": self.field(source="manual"),
        }

    def complete(self):
        facts = self.identify()
        facts.update(
            {
                key: self.field()
                for key in ["mounting", "electrical", "safeguards", "commissioning_plan"]
            }
        )
        facts.update(
            {
                key: self.field(source="test")
                for key in ["network", "webapp", "versions", "sdk", "application"]
            }
        )
        return self.update(facts)

    def test_fresh_session_and_progress_rendering(self):
        self.cli("record", FR5 / "intake.json")
        fresh = self.cli("status")
        self.assertEqual(fresh["revision"], 1)
        self.assertEqual(fresh["next"], "identity")
        self.assertEqual(fresh["facts"]["arm"]["value"], "FAIRINO FR5")
        self.assertEqual(fresh["facts"]["arm"]["status"], "reported")
        self.assertEqual(len(fresh["steps"]), 10)
        self.assertEqual(fresh["facts"]["supply_label"]["status"], "unreadable")
        self.assertEqual(fresh["authority"], "none")
        text = subprocess.check_output(
            [sys.executable, str(PROJECT), "status", str(self.db), "--markdown"], text=True
        )
        self.assertIn("🔵", text)
        self.assertIn("Typenschild", text)
        self.assertIn("Keine Freigabe", text)

    def test_box_country_and_manual_cannot_substitute_for_plate(self):
        for source in ("reported", "inspection", "manual", "conflict", "unreadable", "user"):
            facts = self.identify()
            facts["supply_label"] = self.field(source=source)
            r = self.update(facts)
            self.assertIn("supply_label", r["steps"][0]["missing"])
            self.assertEqual(r["next"], "identity")

    def test_confirmed_identity_prompts_for_mounting_only(self):
        r = self.update(self.identify())
        self.assertEqual(r["next"], "mounting")
        self.assertEqual(r["steps"][0]["status"], "documented")

    def test_completed_paperwork_never_authorizes_real_execution(self):
        r = self.complete()
        self.assertIsNone(r["next"])
        self.assertEqual(r["authority"], "none")
        self.assertTrue(all(x["status"] == "documented" for x in r["steps"]))

    def test_controller_change_invalidates_dependent_evidence_but_keeps_history(self):
        self.complete()
        r = self.update({"controller": self.field("unit-B", "nameplate")})
        self.assertEqual(r["next"], "identity")
        for field in ("supply_label", "electrical", "versions", "sdk", "application"):
            self.assertEqual(r["facts"][field]["status"], "stale", field)
        self.assertEqual(r["facts"]["mounting"]["status"], "documented")
        history = self.cli("status", "--history")["history"]
        self.assertEqual(history[0]["changes"]["controller"]["value"], "unit-A")
        self.assertEqual(history[1]["changes"]["controller"]["value"], "unit-B")

    def test_new_camera_requires_rechecking_the_application(self):
        self.complete()
        r = self.update({"camera": self.field("device-A", "nameplate")})
        self.assertEqual(r["facts"]["application"]["status"], "stale")
        self.assertEqual(r["facts"]["sdk"]["status"], "documented")
        self.assertEqual(r["facts"]["safeguards"]["status"], "stale")
        self.assertEqual(r["facts"]["network"]["status"], "documented")

    def test_specific_tests_can_track_custom_dependencies(self):
        self.update(
            {
                "camera": self.field("camera1", "nameplate"),
                "calibration": self.field("run1", "measurement", depends_on=["camera"]),
            },
            trial={
                "goal": "check residual",
                "basis": "bench",
                "result": "2 mm",
                "file": "evidence/record.txt",
                "depends_on": ["calibration"],
            },
            next_question="What moves with the lens?",
        )
        r = self.cli("status")
        self.assertEqual(r["next_question"], "What moves with the lens?")
        self.assertEqual(r["trials"][0]["status"], "documented")
        r = self.update({"camera": self.field("camera2", "nameplate")})
        self.assertEqual(r["facts"]["calibration"]["status"], "stale")
        self.assertEqual(r["trials"][0]["status"], "stale")

    def test_missing_or_changed_evidence_forces_review(self):
        self.complete()
        self.file.write_text("different file")
        self.assertEqual(self.cli("status")["facts"]["arm"]["status"], "stale")
        self.file.unlink()
        self.assertEqual(self.cli("status")["next"], "identity")

    def test_changing_task_invalidates_previous_acceptance(self):
        self.update(
            {},
            trial={
                "goal": "grip",
                "basis": "simulation",
                "result": "held",
                "file": "evidence/record.txt",
            },
        )
        updated = self.update({}, goal="Insert and verify the latch")
        self.assertEqual(updated["trials"][0]["status"], "stale")
        self.assertIn("goal", updated["trials"][0]["review"])

    def test_review_requires_attribution_and_local_evidence(self):
        for remove in ("file", "reviewer"):
            facts = self.identify()
            del facts["arm"][remove]
            self.update(facts, ok=False)
        self.assertEqual(self.cli("status")["revision"], 0)

    def test_export_recheck_follows_pinned_files_without_changing_the_robot(self):
        import hashlib

        model = self.db / "evidence" / "policy.onnx"
        model.write_bytes(b"model-A")
        original = hashlib.sha256(model.read_bytes()).hexdigest()
        trial = {
            "goal": "Compare held-out predictions",
            "basis": "calculation",
            "result": "within tolerance",
            "file": "evidence/record.txt",
            "artifacts": {"evidence/policy.onnx": original},
        }
        for bad in ([], {}, {"../policy.onnx": original}, {"evidence/policy.onnx": "0" * 64}):
            with self.subTest(artifacts=bad):
                self.update({}, trial=dict(trial, artifacts=bad), ok=False)
        self.assertEqual(self.cli("status")["revision"], 0)
        before = self.update({}, trial=trial)
        self.assertEqual(before["trials"][-1]["status"], "documented")
        model.write_bytes(b"model-B")
        changed = self.cli("status")
        self.assertEqual(changed["facts"], before["facts"])
        self.assertEqual(changed["revision"], before["revision"])
        self.assertEqual(changed["trials"][-1]["status"], "stale")
        self.assertIn("artifact_changed", changed["trials"][-1]["review"])
        self.assertEqual(changed["trials"][-1]["changed_artifacts"], ["evidence/policy.onnx"])
        model.unlink()
        self.assertEqual(self.cli("status")["trials"][-1]["status"], "stale")
        external = self.root / "other.onnx"
        external.write_bytes(b"model-A")
        model.symlink_to(external)
        self.assertEqual(self.cli("status")["trials"][-1]["status"], "stale")
        model.unlink()
        model.write_bytes(b"model-A")
        self.assertEqual(self.cli("status"), before)

    def test_scope_conflict_stale_writers_and_reinitialization_are_rejected(self):
        self.update({"arm": {"source": "reported", "value": "FR5"}})
        for args in ({"base": 0}, {"project": "other"}, {"demo": False}, {"authority": "motion"}):
            self.update(self.identify(), ok=False, **args)
        self.cli("init", "--id", "new", "--goal", "overwrite", ok=False)
        self.assertEqual(self.cli("status")["revision"], 1)

    def test_escaping_evidence_and_cycles_are_rejected(self):
        (self.db / "evidence" / "link").symlink_to(self.root / "event.json")
        for path in ("../event.json", "/etc/hosts", "evidence/link"):
            self.update({"arm": dict(self.field(source="nameplate"), file=path)}, ok=False)
        self.update(
            {"x": self.field(depends_on=["y"]), "y": self.field(depends_on=["x"])}, ok=False
        )
        self.assertEqual(self.cli("status")["revision"], 0)

    def test_fabricated_trial_cannot_replace_a_review(self):
        r = self.update({"safeguards": self.field("done", "test")})
        self.assertNotEqual(r["facts"]["safeguards"]["status"], "documented")
        self.assertEqual(r["next"], "identity")

    def test_mobile_platform_has_its_own_evidence_and_invalidates_after_base_change(self):
        self.db = self.root / "mobile"
        self.cli(
            "init",
            "--id",
            "lab",
            "--track",
            "unboxing",
            "--platform",
            "mobile",
            "--goal",
            "Map indoor route",
            "--demo",
        )
        self.file = self.db / "evidence" / "record.txt"
        self.file.write_text("Mobile fixture only")
        identity = self.identify()
        del identity["arm"]
        identity["robot"] = self.field("mobile unit", "nameplate")
        s = self.update(identity)
        self.assertEqual(s["steps"][0]["missing"], [])
        self.assertNotIn("arm", s["facts"])
        self.assertEqual(s["next"], "installation")
        self.assertIn("travel", s["steps"][1]["title"])
        self.assertIn("operator_interface", [x["id"] for x in s["steps"]])
        after = self.update({"robot": self.field("new base", "nameplate")})
        self.assertEqual(after["facts"]["manual"]["status"], "stale")

    def test_impact_report_uses_recorded_dependencies_and_never_changes_the_history(self):
        self.complete()
        r = self.update(
            {
                "camera": self.field("device-A", "nameplate"),
                "calibration": self.field("first", "measurement", depends_on=["camera"]),
                "pick": self.field("app", "test", depends_on=["calibration"]),
            },
            trial={
                "goal": "pick",
                "basis": "simulation",
                "file": "evidence/record.txt",
                "result": "tested",
                "depends_on": ["pick"],
            },
        )
        impact = self.cli("impact", "camera")
        self.assertIn("pick", impact["recheck"])
        self.assertIn("calibration", impact["recheck"])
        self.assertEqual(impact["trials"], [2])
        self.assertNotIn("sdk", impact["recheck"])
        self.assertEqual(self.cli("status"), r)
        self.assertEqual(self.cli("impact", "a_new_unknown_field")["mapped"], False)

    def test_changed_goal_requires_new_acceptance_but_preserves_device_identity(self):
        self.complete()
        r = self.update({}, goal="Assemble variant B")
        self.assertEqual(r["facts"]["application"]["status"], "stale")
        self.assertEqual(r["facts"]["arm"]["status"], "documented")
        self.assertEqual(r["next"], "application")

    def test_handoff_shows_actual_evidence_and_pending_question(self):
        self.update(
            {"camera": self.field("Camera P", "nameplate")},
            trial={
                "goal": "analyze alignment",
                "basis": "calculation",
                "result": "error 0.5 mm",
                "file": "evidence/record.txt",
                "depends_on": ["camera"],
            },
            next_question="Welche Belichtung?",
        )
        text = subprocess.check_output(
            [sys.executable, str(PROJECT), "status", str(self.db), "--markdown"], text=True
        )
        self.assertIn("Camera P", text)
        self.assertIn("error 0.5 mm", text)
        self.assertIn("Welche Belichtung?", text)
