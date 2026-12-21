import json
import os
import signal
import subprocess
import sys
import tempfile
import unittest
import urllib.request
from pathlib import Path
from types import SimpleNamespace

from support import EX


def invoke(*args):
    return subprocess.run(
        [sys.executable, "-m", "exokern_birch", *map(str, args)],
        check=False,
        capture_output=True,
        text=True,
    )


class CLI(unittest.TestCase):
    @unittest.skipUnless(os.name == "posix", "POSIX interrupt semantics")
    def test_ctrl_c_preserves_an_interrupted_take_without_a_traceback(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "cell"
            command = [
                sys.executable,
                "-m",
                "exokern_birch",
                "demo",
                "--project",
                str(root),
                "--no-browser",
            ]
            client = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            for attempt in ("capture", "recover"):
                with subprocess.Popen(
                    command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
                ) as p:
                    try:
                        url, key = p.stdout.readline().strip().split("/#key=")
                        headers = {
                            "Origin": url,
                            "Content-Type": "application/json",
                            "Authorization": "Bearer " + key,
                        }
                        path, data = ("start", b"{}") if attempt == "capture" else ("state", None)
                        request = urllib.request.Request(
                            f"{url}/api/{path}", data=data, headers=headers
                        )
                        with client.open(request, timeout=8) as response:
                            result = json.load(response)
                        if attempt == "capture":
                            episode = result["id"]
                        else:
                            self.assertEqual(result["state"], "review")
                        p.send_signal(signal.SIGINT)
                        _, err = p.communicate(timeout=12)
                        self.assertNotIn("Traceback", err)
                        self.assertEqual(p.returncode, 0, err)
                    finally:
                        if p.poll() is None:
                            p.kill()
                directory = root / "evidence" / "episodes" / episode
                review = json.loads((directory / "review.json").read_bytes())
                self.assertIn("interrupted", review["audit"]["blockers"])
                self.assertFalse(review["audit"]["eligible"])
                self.assertFalse((directory / "decision.json").exists())

    def test_doctor_warns_on_overlapping_opencv_packages(self):
        import io
        from contextlib import redirect_stdout
        from unittest.mock import patch

        from exokern_birch.cli import doctor

        output = io.StringIO()
        with patch("exokern_birch.cli.metadata.version", return_value="1"), redirect_stdout(output):
            doctor()
        report = json.loads(output.getvalue())
        self.assertEqual(report["packages"]["gym-pusht"], "1")
        self.assertTrue(any("cv2" in message for message in report["warnings"]))
        self.assertTrue(any("pygame" in message for message in report["warnings"]))

    def test_doctor_explains_why_learning_is_unavailable_on_python_311(self):
        import io
        from contextlib import redirect_stdout
        from unittest.mock import patch

        from exokern_birch.cli import doctor

        output = io.StringIO()
        # Limit the version override to our CLI. Altering sys.version_info process-wide
        # makes lazily imported dependencies select an incompatible typing implementation.
        simulated = SimpleNamespace(version_info=(3, 11), version=sys.version)
        with patch("exokern_birch.cli.sys", simulated), redirect_stdout(output):
            doctor()
        self.assertTrue(any("3.12" in m for m in json.loads(output.getvalue())["warnings"]))

    def test_doctor_names_the_two_simulator_import_providers(self):
        import io
        from contextlib import redirect_stdout
        from importlib.metadata import PackageNotFoundError
        from unittest.mock import patch

        from exokern_birch.cli import doctor

        def installed(name):
            if name in ("gym-pusht", "pygame-ce", "opencv-python-headless"):
                return "1"
            raise PackageNotFoundError(name)

        output = io.StringIO()
        with patch("exokern_birch.cli.metadata.version", installed), redirect_stdout(output):
            doctor()
        notes = json.loads(output.getvalue())["compatibility_notes"]
        self.assertTrue(
            any("pygame-ce" in msg and "opencv-python-headless" in msg for msg in notes)
        )

    def test_workspace_can_be_prepared_by_the_agent(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "cell"
            invoke("project", "init", root, "--id", "abc", "--goal", "inspect")
            p = invoke("workspace", root, "--name", "Cell 02")
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertEqual(
                json.loads(invoke("workspace", root).stdout), {"name": "Cell 02", "has_logo": False}
            )
            self.assertNotEqual(
                invoke("workspace", root, "--logo", root / "project.json").returncode, 0
            )
            self.assertNotIn("Cell 02", invoke("workspace", root, "--reset").stdout)

    def test_offline_checks_and_project_are_callable_outside_repo(self):
        c = invoke("check", "fit", EX / "localization" / "pose.json")
        self.assertEqual(c.returncode, 0, c.stderr)
        self.assertEqual(json.loads(c.stdout)["result"]["status"], "yaw_offset")
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "p"
            c = invoke("project", "init", root, "--id", "robot-a", "--goal", "inspect")
            self.assertEqual(c.returncode, 0, c.stderr)
            self.assertEqual(
                json.loads(invoke("project", "status", root).stdout)["authority"], "none"
            )

    def test_doctor_does_not_claim_a_hardware_connection(self):
        c = invoke("doctor")
        self.assertEqual(c.returncode, 0, c.stderr)
        self.assertEqual(json.loads(c.stdout)["hardware"], "unverified")
        self.assertTrue(json.loads(c.stdout)["demo"]["eligible"])
        versions = json.loads(c.stdout)["packages"]
        self.assertLessEqual(
            {
                "accelerate",
                "onnx",
                "onnxscript",
                "onnxruntime",
                "torch",
                "isaaclab",
                "isaacsim",
                "huggingface-hub",
            },
            set(versions),
        )

    def test_loopback_demo_with_temporary_state(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "project"
            with subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "exokern_birch",
                    "demo",
                    "--project",
                    str(root),
                    "--no-browser",
                    "--lang",
                    "de",
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            ) as p:
                try:
                    link = p.stdout.readline().strip()
                    self.assertTrue(link.startswith("http://127.0.0.1:"), link)
                    url, key = link.split("/#key=")
                    with urllib.request.urlopen(
                        urllib.request.Request(
                            url + "/api/state", headers={"Authorization": "Bearer " + key}
                        ),
                        timeout=5,
                    ) as response:
                        data = json.load(response)
                    self.assertEqual(data["origin"], "simulation")
                    self.assertEqual(data["lang"], "de")
                    self.assertEqual(data["state"], "idle")
                finally:
                    p.terminate()
                    p.wait(timeout=8)

    def test_invalid_input_does_not_touch_existing_directory(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "file.txt"
            p.write_text("existing")
            c = invoke("demo", "--project", td, "--no-browser")
            self.assertEqual(c.returncode, 2)
            self.assertEqual(list(Path(td).iterdir()), [p])

    def test_inspect_without_starting_service_and_no_fabricated_capabilities(self):
        from exokern_birch.cli import ASSETS

        status = invoke("inspect", ASSETS / "demo.json", ASSETS / "demo.mcap")
        self.assertEqual(status.returncode, 0, status.stderr)
        data = json.loads(status.stdout)
        self.assertEqual(data["audit"]["streams"]["camera.overview"]["count"], 191)
        self.assertEqual(data["hardware"], "unverified")
        self.assertIn("import-rosbag", invoke("--help").stdout)
        self.assertIn("--ros2", invoke("observe", "--help").stdout)

    def test_project_level_audit_and_export_commands(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "lab"
            self.assertEqual(
                invoke("project", "init", p, "--id", "test", "--goal", "check data").returncode, 0
            )
            a = invoke("audit", p)
            self.assertEqual(a.returncode, 0, a.stderr)
            self.assertEqual(json.loads(a.stdout)["selected"], [])
            export = invoke("export", p, p / "empty")
            self.assertEqual(export.returncode, 2)
            self.assertIn("no eligible", export.stderr)
            self.assertFalse((p / "empty").exists())

    def test_visual_training_requires_explicit_step_and_time_budgets(self):
        with tempfile.TemporaryDirectory() as d:
            target = Path(d) / "run"
            cmd = invoke("train-act", Path(d) / "dataset", target)
            self.assertEqual(cmd.returncode, 2)
            self.assertIn("--steps", cmd.stderr)
            self.assertIn("--seconds", cmd.stderr)
            self.assertFalse(target.exists())
            self.assertIn("evaluate-act", invoke("--help").stdout)
