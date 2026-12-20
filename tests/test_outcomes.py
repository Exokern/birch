"""A controller reporting completion alone must not decide a process outcome."""

import importlib.util
import json
import subprocess
import sys
import unittest

from test_curation import LibraryCase

from exokern_birch.curation import audit
from exokern_birch.station import library
from exokern_birch.streams import Profile


class Outcomes(LibraryCase):
    def setUp(self):
        super().setUp()
        rule = {"signal": "fixture_latch", "unit": "binary", "op": "eq", "target": 1.0}
        self.profile = Profile.model_validate(dict(self.profile.model_dump(), criterion=rule))
        self.case = self.add("original")
        self.file = self.root / "evidence" / "outcomes" / "000001.json"
        self.file.parent.mkdir(exist_ok=True)

    def measure(self, value, **changes):
        out = {
            "episode": "000001",
            "capture_sha256": self.case["sha256"],
            "signal": "fixture_latch",
            "unit": "binary",
            "value": value,
            "observed_by": "fixture sensor A",
        }
        out.update(changes)
        self.file.write_text(json.dumps(out))

    def check(self, ok=True):
        proc = subprocess.run(
            [sys.executable, "-m", "exokern_birch", "outcome", str(self.root), "000001"],
            check=False,
            text=True,
            capture_output=True,
        )
        self.assertEqual(proc.returncode, 0 if ok else 2, proc.stderr)
        if ok:
            return json.loads(proc.stdout)

    def test_pending_then_positive_with_exact_binding(self):
        self.assertTrue(self.case["audit"]["eligible"])
        self.assertFalse(self.case["exportable"])
        self.assertTrue(self.case["signals_accepted"])
        self.assertEqual(audit(self.root)["selected"], [])
        self.assertIn("outcome_pending", audit(self.root)["episodes"][0]["excluded"])
        self.measure(1)
        self.assertEqual(library(self.root)[0]["outcome"]["status"], "pending")
        self.assertEqual(self.check()["status"], "met")
        self.assertEqual(library(self.root)[0]["outcome"]["status"], "met")
        self.assertEqual(audit(self.root)["selected"], ["000001"])
        self.assertTrue(audit(self.root)["episodes"][0]["exportable"])
        self.check(ok=False)
        self.file.write_text("changed")
        self.assertEqual(audit(self.root)["selected"], [])
        self.assertIn("outcome_changed", audit(self.root)["episodes"][0]["excluded"])

    def test_false_success_cannot_be_positive(self):
        self.measure(0)
        self.assertEqual(self.check()["status"], "failed")
        self.assertEqual(audit(self.root)["selected"], [])
        self.assertIn("outcome_failed", audit(self.root)["episodes"][0]["excluded"])

    @unittest.skipUnless(importlib.util.find_spec("lerobot"), "optional LeRobot")
    def test_export_keeps_independent_evidence_and_checks_it_on_import(self):
        from exokern_birch.dataset import read_numeric
        from exokern_birch.export import export

        dest = self.root.parent / "export"
        self.measure(1)
        with self.assertRaisesRegex(ValueError, "eligible"):
            export(self.root, dest)
        outcome = self.check()
        export(self.root, dest)
        meta = dest / "meta" / "exokern.json"
        record = json.loads(meta.read_bytes())
        self.assertEqual(record["episodes"]["0"]["outcome"], outcome)
        self.assertEqual(read_numeric(dest).report["episodes"], 1)
        record["episodes"]["0"]["outcome"]["value"] = 0
        meta.write_text(json.dumps(record))
        with self.assertRaisesRegex(ValueError, "outcome"):
            read_numeric(dest)

    def test_unrelated_result_untrusted_assertion_and_invalid_units_rejected(self):
        for bad in (
            {"capture_sha256": "f" * 64},
            {"signal": "controller_done"},
            {"value": True},
            {"unit": "mm"},
            {"observed_by": ""},
            {"episode": "000002"},
            {"success": True},
        ):
            self.measure(**{"value": 1, **bad})
            self.check(ok=False)
            self.assertFalse(audit(self.root)["selected"])
        self.file.unlink()
        self.file.symlink_to(self.root / "project.json")
        self.check(ok=False)

    def test_context_change_before_check(self):
        import hashlib

        from exokern_birch.skill.scripts import project

        header, _events, last = project.read(self.root)
        event = project.updated(
            self.root,
            {"base": 1, "project": header["project"], "demo": True, "goal": "New fixture"},
            header,
            1,
        )
        project.append(
            self.root / "history" / "00000002.json",
            {
                "previous": last,
                "event": event,
                "digest": hashlib.sha256(project.encode(event)).hexdigest(),
            },
        )
        self.measure(1)
        self.check(ok=False)
        self.assertEqual(audit(self.root)["selected"], [])
