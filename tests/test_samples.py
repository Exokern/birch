"""Public test inputs require an explicit download and exact source fingerprints."""

import os
import subprocess
import sys
import tempfile
import unittest
from hashlib import sha256
from io import BytesIO
from pathlib import Path

from support import ROOT

SCRIPT = ROOT / "evaluations" / "fetch_samples.py"


class Samples(unittest.TestCase):
    def test_large_optional_camera_inputs_are_separate_and_offline_by_default(self):
        with tempfile.TemporaryDirectory() as name:
            result = subprocess.run(
                [sys.executable, str(SCRIPT), "so101", "so101-video"],
                check=False,
                cwd=name,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("so101-video · 10 files", result.stdout)
            self.assertIn("No download", result.stdout)
            self.assertFalse(list(Path(name).iterdir()))

    def test_inventory_needs_no_network_and_does_not_write_files(self):
        with tempfile.TemporaryDirectory() as name:
            p = subprocess.run(
                [sys.executable, str(SCRIPT), "yam", "pusht"],
                check=False,
                cwd=name,
                capture_output=True,
                text=True,
            )
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertIn("207 files", p.stdout)
            self.assertIn("6 files", p.stdout)
            self.assertEqual(list(Path(name).iterdir()), [])

    def test_partial_download_does_not_replace_existing_files(self):
        import importlib.util

        spec = importlib.util.spec_from_file_location("fetch", SCRIPT)
        fetch = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(fetch)

        class Example(BytesIO):
            def geturl(self):
                return "https://huggingface.co/example"

        data = b"public sample"
        url = "https://huggingface.co/datasets/owner/test/resolve/commit/file"
        with tempfile.TemporaryDirectory() as name:
            path = Path(name) / "case" / "demo"

            def save(content):
                fetch.receive(
                    url,
                    path,
                    len(data),
                    sha256(data).hexdigest(),
                    opener=lambda *a, **kw: Example(content),
                )

            with self.assertRaises(ValueError):
                save(b"partial")
            self.assertFalse(path.exists())
            save(data)
            self.assertEqual(path.read_bytes(), data)
            save(b"other")
            path.write_bytes(b"different")
            with self.assertRaisesRegex(ValueError, "changed"):
                save(data)
            self.assertEqual(path.read_bytes(), b"different")

    @unittest.skipUnless(os.environ.get("YAM_DIR"), "optional release samples")
    def test_local_pins_match_every_original(self):
        p = subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "yam",
                "pusht",
                "so101",
                "--verify",
                os.environ["YAM_DIR"],
            ],
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("218 verified", p.stdout)
