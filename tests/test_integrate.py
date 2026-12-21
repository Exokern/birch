"""Opt-in installation is bound to a target, reviewed packages and proof code."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from portable import invoke
from support import SKILL

SCRIPT = "birch-robotics-engineer/scripts/integrate.py"
TOOLS = ["mujoco", "mcap", "rerun", "foxglove", "hugging-face"]


class Tools(unittest.TestCase):
    def test_preview_is_repeatable_standalone_and_does_not_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            new = Path(tmp) / "fixture"
            approvals = set()
            for name in TOOLS:
                with self.subTest(name=name):
                    a = invoke(SCRIPT, options=[name, new])
                    b = invoke(SCRIPT, options=[name, new])
                    self.assertEqual(a, b)
                    self.assertEqual(a["status"], "review")
                    self.assertFalse(a["installed"])
                    self.assertEqual(a["authority"], "none")
                    self.assertTrue(a["pins"])
                    self.assertTrue(a["proof"])
                    self.assertTrue(a["source"].startswith("https://"))
                    self.assertIn("sha256", a)
                    approvals.add(a["sha256"])
            self.assertEqual(len(approvals), len(TOOLS))
            self.assertFalse(list(Path(tmp).iterdir()))

    def test_wrong_directory_or_tool_cannot_reuse_approval(self):
        with tempfile.TemporaryDirectory() as tmp:
            new = Path(tmp) / "one"
            other = new.with_name("two")
            plan = invoke(SCRIPT, options=["mcap", new])
            for name, d in [("rerun", new), ("mcap", other)]:
                p = invoke(SCRIPT, options=[name, d, "--approve", plan["sha256"]], check=False)
                self.assertEqual(p.returncode, 2)
                self.assertIn("approval", p.stderr)
            self.assertFalse(list(Path(tmp).iterdir()))

    def test_reject_existing_directory_unknown_tool_or_link(self):
        with tempfile.TemporaryDirectory() as tmp:
            link = Path(tmp) / "alias"
            link.symlink_to(Path(tmp) / "missing")
            for name, d in [("mcap", tmp), ("mcap", link), ("my-wheel", link.with_name("one"))]:
                p = invoke(SCRIPT, options=[name, d], check=False)
                self.assertEqual(p.returncode, 2)
            self.assertEqual(len(list(Path(tmp).iterdir())), 1)

    def test_mcap_reader_verifies_the_exact_fixture_with_an_isolated_interpreter(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = subprocess.run(
                [sys.executable, "-I", SKILL / "scripts/probe.py", "mcap", "--evidence", tmp],
                text=True,
                capture_output=True,
                check=False,
                timeout=20,
            )
            self.assertEqual(p.returncode, 0, p.stderr)
            data = json.loads(p.stdout.split("BIRCH_PROBE ")[1])
            self.assertEqual(data["status"], "verified")
            self.assertEqual(data["timestamps_ns"], [0, 10_000_000, 20_000_000])
            self.assertTrue((Path(tmp) / "signal.mcap").is_file())

    def test_setup_probes_the_data_tool_and_offers_review_when_missing(self):
        p = invoke(
            "birch-robotics-engineer/scripts/choose.py", options=["--goal", "record", "--probe"]
        )
        self.assertEqual(p["probes"]["mcap"]["status"], "unavailable")
        self.assertIn("mcap", p["integration_options"])

    def test_pins_only_allow_hashed_wheels_for_public_packages(self):
        from exokern_birch.skill.scripts.integrate import pins

        for name in TOOLS:
            source = (SKILL / "assets/locks" / (name + ".txt")).read_text()
            self.assertTrue(pins(source))
            for extra in [
                "\n--extra-index-url http://localhost",
                "\npkg==3",
                "\n-e .",
                "\nfoo @ file://secret",
            ]:
                with self.assertRaises(ValueError):
                    pins(source + extra)

    def test_probe_does_not_inherit_remote_credentials(self):
        from unittest.mock import patch

        from exokern_birch.skill.scripts.integrate import environment

        with patch.dict(
            os.environ,
            {
                "HF_TOKEN": "private",
                "AWS_SECRET_ACCESS_KEY": "private",
                "PIP_INDEX_URL": "private",
                "PYTHONPATH": "private",
            },
        ):
            safe = environment(Path("/example"))
            self.assertNotIn("private", safe.values())
            self.assertEqual(safe["HF_HUB_OFFLINE"], "1")
            self.assertEqual(safe["PIP_CONFIG_FILE"], os.devnull)
