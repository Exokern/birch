import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from support import ROOT


class BlindComparison(unittest.TestCase):
    def test_two_equal_inputs_and_tools_one_intervention_no_answer_key(self):
        with TemporaryDirectory() as d:
            root = Path(d) / "comparison"
            cmd = [sys.executable, str(ROOT / "evaluations" / "prepare.py"), str(root)]
            self.assertEqual(subprocess.run(cmd, check=False, capture_output=True).returncode, 0)
            self.assertNotEqual(subprocess.run(cmd, check=False, capture_output=True).returncode, 0)
            for path in ("brief.md", "inputs", "tools"):
                a = root / "with" / path
                b = root / "without" / path
                if a.is_file():
                    self.assertEqual(a.read_bytes(), b.read_bytes())
                else:
                    left = {f.relative_to(a): f.read_bytes() for f in a.rglob("*") if f.is_file()}
                    right = {f.relative_to(b): f.read_bytes() for f in b.rglob("*") if f.is_file()}
                    self.assertTrue(left)
                    self.assertEqual(left, right)
            self.assertTrue((root / "with" / "birch-robotics-engineer" / "SKILL.md").is_file())
            self.assertFalse(list((root / "without").rglob("SKILL.md")))
            self.assertFalse(list(root.rglob("*rubric*")))
            self.assertFalse(list(root.rglob("*.pyc")))
