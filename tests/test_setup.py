"""Separate the user's project choice from package discovery and payment authority."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from portable import invoke
from support import SKILL

SCRIPT = "birch-robotics-engineer/scripts/choose.py"


def choose(*opts, check=True):
    return invoke(SCRIPT, options=opts, check=check)


class SetupTest(unittest.TestCase):
    def test_step_files_are_design_clues_without_loading_the_assemblies(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            for name in ("assembly.STEP", "arm.StP"):
                (root / name).write_bytes(b"\xff" * 16)
            (root / "not-a-model.step.md").touch()
            (root / "linked.step").symlink_to(root / "arm.StP")
            result = choose("--goal", "onboard", "--workspace", root, "--lang", "de")
            info = result["workspace"]
            self.assertEqual(info["bytes"], 0)
            self.assertEqual(info["device_access"], "unverified")
            self.assertEqual(
                [r["path"] for r in info["evidence"] if r["kind"] == "step-file"],
                ["arm.StP", "assembly.STEP"],
            )
            self.assertIn("compare_design_to_delivery", result["checks"])
            self.assertIn("Stückliste", " ".join(result["next_steps"]))
            self.assertEqual(result["authority"], "none")
            self.assertNotIn(
                "compare_design_to_delivery",
                choose("--goal", "train", "--workspace", root)["checks"],
            )

    def test_fresh_no_lab_exercise_stays_local(self):
        out = choose("--goal", "simulate", "--focus", "manipulation")
        self.assertEqual(
            out["plan"], {"simulator": "mujoco", "learning": "none", "compute": "local"}
        )
        self.assertFalse(out["installed"])
        self.assertEqual(out["authority"], "none")

    def test_navigation_and_camera_rendering_need_different_capabilities(self):
        sim = lambda focus: choose("--goal", "simulate", "--focus", focus)["plan"]["simulator"]
        self.assertEqual((sim("navigation"), sim("synthetic-images")), ("gazebo", "isaac-sim"))

    def test_training_without_a_simulator_and_a_deliberate_combination(self):
        a = choose("--goal", "train")["plan"]
        self.assertEqual((a["learning"], a["simulator"]), ("lerobot", "none"))
        b = choose(
            "--goal", "train", "--sim", "mujoco", "--learning", "lerobot", "--compute", "runpod"
        )
        self.assertEqual(
            b["plan"], {"learning": "lerobot", "simulator": "mujoco", "compute": "runpod"}
        )
        self.assertIn("approval", b["checks"])
        self.assertFalse(b["installed"])

    def test_parallel_training_proposes_isaac_lab_and_flags_incompatible_path(self):
        a = choose("--goal", "train", "--focus", "parallel")
        self.assertEqual(a["plan"]["learning"], "isaac-lab")
        self.assertEqual(a["plan"]["simulator"], "newton")
        self.assertIn("isaac_compatibility", a["checks"])
        b = choose("--goal", "train", "--learning", "isaac-lab", "--sim", "mujoco")
        self.assertIn("isaac_lab_pair", b["conflicts"])
        self.assertEqual(b["plan"]["simulator"], "mujoco")

    def test_signals_from_existing_project_and_ambiguity(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "pyproject.toml"
            file.write_text('[project]\ndependencies=["mujoco>=3", "lerobot>=0.5"]')
            args = ("--goal", "simulate", "--focus", "navigation", "--workspace", tmp)
            a = choose(*args)
            self.assertEqual(a["plan"]["simulator"], "mujoco")
            self.assertEqual(a["origins"]["simulator"], "workspace")
            self.assertEqual(choose(*args, "--sim", "gazebo")["plan"]["simulator"], "gazebo")
            file.write_text('[project]\ndependencies=["mujoco","isaacsim"]')
            b = choose(*args)
            self.assertIn("multiple_simulators", b["conflicts"])
            self.assertIsNone(b["plan"]["simulator"])
            self.assertEqual(len(list(Path(tmp).iterdir())), 1)

    def test_diagnosis_does_not_impose_a_stack(self):
        a = choose("--goal", "diagnose")
        self.assertEqual(a["plan"]["learning"], "none")
        self.assertEqual(a["plan"]["simulator"], "none")

    def test_later_choice_and_reset_preserve_project_history(self):
        with tempfile.TemporaryDirectory() as td:
            dest = Path(td) / "work"
            invoke(
                "birch-robotics-engineer/scripts/project.py",
                options=("init", dest, "--id", "test", "--goal", "Navigation", "--demo"),
            )
            ctx = ("--project", dest, "--goal", "simulate")
            choose(*ctx, "--sim", "gazebo", "--compute", "runpod", "--save")
            a = choose(*ctx)
            self.assertEqual(a["plan"]["simulator"], "gazebo")
            self.assertEqual(a["origins"]["simulator"], "project")
            self.assertIn("approval", a["checks"])
            self.assertEqual(choose(*ctx, "--sim", "none")["plan"]["simulator"], "none")
            self.assertEqual(choose(*ctx)["plan"]["simulator"], "gazebo")
            choose(*ctx, "--sim", "auto", "--save")
            self.assertEqual(choose(*ctx)["plan"]["simulator"], "mujoco")
            self.assertEqual(
                invoke("birch-robotics-engineer/scripts/project.py", options=("status", dest))[
                    "revision"
                ],
                0,
            )
            self.assertEqual(choose("--project", td, "--save", check=False).returncode, 2)

    def test_interactive_german_prompt_takes_defaults_without_changing_anything(self):
        with tempfile.TemporaryDirectory() as td:
            proc = subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-S",
                    SKILL / "scripts/choose.py",
                    "--guided",
                    "--lang",
                    "de",
                ],
                input="\n" * 6,
                text=True,
                check=False,
                capture_output=True,
                cwd=td,
                timeout=10,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("MuJoCo", proc.stdout)
            self.assertEqual(list(Path(td).iterdir()), [])

    def test_preferences_do_not_leak_to_another_project(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = Path(tmp) / "one"
            b = Path(tmp) / "two"
            for d in (a, b):
                invoke(
                    "birch-robotics-engineer/scripts/project.py",
                    options=("init", d, "--id", d.name, "--goal", "Example"),
                )
            choose("--project", a, "--sim", "existing", "--save")
            self.assertNotEqual(
                choose("--project", b, "--goal", "simulate")["plan"]["simulator"], "existing"
            )
            self.assertEqual(choose("--save", check=False).returncode, 2)

    def test_new_isaac_lab_default_is_version_sensitive(self):
        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / "requirements.txt"
            f.write_text("isaaclab==2.3.2\n")
            args = ("--workspace", td, "--goal", "train", "--focus", "parallel")
            plan = choose(*args)
            self.assertEqual(plan["plan"]["simulator"], "isaac-sim")
            self.assertIn("isaac_lab_version", plan["checks"])
            f.write_text("isaaclab==3.1.0\n")
            plan = choose(*args)
            self.assertEqual(plan["plan"]["simulator"], "newton")
            self.assertIn("isaac_backend", plan["checks"])
            self.assertTrue(plan["next_steps"])

    def test_preferences_do_not_force_an_unrelated_installation(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp) / "project"
            invoke(
                "birch-robotics-engineer/scripts/project.py",
                options=("init", d, "--id", "lab", "--goal", "Arm"),
            )
            choose(
                "--project",
                d,
                "--goal",
                "train",
                "--sim",
                "mujoco",
                "--learning",
                "lerobot",
                "--compute",
                "brev",
                "--save",
            )
            for goal in ("diagnose", "verify", "onboard"):
                result = choose("--project", d, "--goal", goal)
                self.assertEqual(
                    result["plan"], {"simulator": "none", "learning": "none", "compute": "local"}
                )
                self.assertEqual(result["preferences"]["learning"], "lerobot")
                self.assertNotIn("approval", result["checks"])
            self.assertEqual(choose("--project", d, "--goal", "train")["plan"]["compute"], "brev")

    def test_setup_respects_explicit_stack_and_explains_why(self):
        out = choose("--goal", "train", "--learning", "lerobot", "--sim", "mujoco", "--lang", "de")
        self.assertIn("MuJoCo", " ".join(out["explanation"]))
        self.assertIn("Adapter", " ".join(out["next_steps"]))
        out = choose("--goal", "onboard")
        self.assertEqual(out["plan"]["simulator"], "none")
        self.assertIn("hardware_variant", out["checks"])
        self.assertNotIn("functional_test", out["checks"])

    def test_user_can_accept_recommendation_in_one_answer_after_named_goal(self):
        cmd = [
            sys.executable,
            "-I",
            "-S",
            SKILL / "scripts/choose.py",
            "--guided",
            "--lang",
            "de",
            "--goal",
            "train",
            "--focus",
            "manipulation",
        ]
        proc = subprocess.run(
            cmd, input="\n", text=True, check=False, capture_output=True, timeout=10
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("LeRobot", proc.stdout)
        self.assertIn("Demonstrationen", proc.stdout)
        self.assertNotIn("Was möchtest du tun?", proc.stdout)

    def test_optional_existing_backend_not_overwritten(self):
        out = choose("--goal", "simulate", "--sim", "existing")
        self.assertIn("identify_stack", out["checks"])
        self.assertEqual(out["origins"]["simulator"], "requested")

    def test_probe_is_explicit_and_stays_local(self):
        result = choose("--goal", "simulate")
        self.assertEqual(result["probes"], {})
        result = choose("--goal", "simulate", "--probe")
        self.assertEqual(result["probes"]["mujoco"]["status"], "unavailable") if result[
            "inventory"
        ]["distributions"]["mujoco"] is None else self.assertEqual(
            result["probes"]["mujoco"]["status"], "stepped"
        )
        self.assertEqual(result["authority"], "none")
        result = choose("--goal", "simulate", "--sim", "isaac-sim", "--probe")
        self.assertEqual(result["probes"]["isaac-sim"]["status"], "unverified")

    def test_newton_is_a_standalone_choice_without_assuming_isaac(self):
        result = choose("--goal", "simulate", "--sim", "newton", "--probe")
        self.assertIn("newton", result["inventory"]["distributions"])
        self.assertEqual(result["plan"]["learning"], "none")
        self.assertEqual(result["probes"]["newton"]["status"], "unavailable")
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "requirements.txt").write_text("newton==1.9.0\n")
            plan = choose("--workspace", td, "--goal", "simulate")
            self.assertEqual(plan["plan"]["simulator"], "newton")
            self.assertEqual(plan["origins"]["simulator"], "workspace")

    def test_drop_checks_analytic_solution_and_time_step_refinement(self):
        from exokern_birch.skill.scripts.probe import evidence

        good = evidence("fixture", [0.0495405, 0.04929525])
        self.assertEqual(good["status"], "stepped")
        self.assertEqual(good["device"], "cpu")
        for bad in ([0, 0], [-0.04954, -0.04930], [0.04954, 0.04955], [0.05, 0.05]):
            self.assertEqual(evidence("fixture", bad)["status"], "failed")

    def test_available_physics_engines_run_the_same_gravity_experiment(self):
        import json

        from test_cli import invoke as run_cmd

        for engine in ("mujoco", "newton"):
            out = run_cmd("setup", "--goal", "simulate", "--sim", engine, "--probe")
            self.assertEqual(out.returncode, 0, out.stderr)
            result = json.loads(out.stdout)
            check = result["probes"][engine]
            if result["inventory"]["distributions"][engine] is None:
                self.assertEqual(check["status"], "unavailable")
            else:
                self.assertEqual(check["status"], "stepped", check)
                self.assertLess(abs(check["drop_m"][1] - 0.04905), 0.0003)
                self.assertEqual(check["duration_s"], 0.1)

    def test_guided_setup_explains_conflicts_once_and_does_not_print_raw_codes(self):
        proc = subprocess.run(
            [
                sys.executable,
                "-I",
                "-S",
                SKILL / "scripts/choose.py",
                "--guided",
                "--lang",
                "de",
                "--goal",
                "simulate",
                "--focus",
                "general",
                "--sim",
                "none",
            ],
            check=False,
            input="\n",
            capture_output=True,
            text=True,
            timeout=12,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertNotIn("simulation_disabled", proc.stdout)
        self.assertEqual(proc.stdout.count("Simulator auswählen"), 1)

    def test_guided_setup_uses_the_users_language_for_missing_packages(self):
        proc = subprocess.run(
            [
                sys.executable,
                "-I",
                "-S",
                SKILL / "scripts/choose.py",
                "--guided",
                "--lang",
                "de",
                "--goal",
                "simulate",
                "--focus",
                "general",
                "--sim",
                "newton",
                "--probe",
            ],
            check=False,
            input="\n",
            capture_output=True,
            text=True,
            timeout=12,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertNotIn("unavailable", proc.stdout)
        self.assertIn("in dieser Python-Umgebung nicht gefunden", proc.stdout)
