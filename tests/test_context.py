"""Reproduce mistakes in an unfamiliar ROS workspace and ambiguous training goals."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from portable import invoke
from support import SKILL


def setup(*args):
    return invoke("birch-robotics-engineer/scripts/choose.py", options=args)


class Context(unittest.TestCase):
    def test_guided_recording_handles_camera_mounts_without_link_names(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "camera.xml").write_text(
                '<mujoco><worldbody><body name="tool_camera"/></worldbody></mujoco>'
            )
            for lang, message in (("de", "Kamerahalterung"), ("en", "Camera mount")):
                result = subprocess.run(
                    [
                        sys.executable,
                        "-IS",
                        SKILL / "scripts/choose.py",
                        "--workspace",
                        d,
                        "--guided",
                        "--goal",
                        "record",
                        "--lang",
                        lang,
                    ],
                    check=False,
                    cwd=d,
                    text=True,
                    capture_output=True,
                    input="1\n",
                    timeout=10,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("camera.xml", result.stdout)
                self.assertIn(message, result.stdout)
                self.assertNotIn("camera_body_without_local_camera", result.stdout)

    def test_deployment_finds_policy_and_recorded_views_without_reading_weights(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            model, meta = p / "model", p / "data/meta"
            model.mkdir()
            meta.mkdir(parents=True)
            ckpt = model / "config.json"
            ckpt.write_text(
                json.dumps(
                    {
                        "type": "act",
                        "repo_id": "private-text",
                        "n_obs_steps": True,
                        "chunk_size": 100,
                        "n_action_steps": 8,
                        "output_features": {"action": {"type": "ACTION", "shape": [2]}},
                        "input_features": {
                            "observation.state": {"type": "STATE", "shape": [2]},
                            "observation.image": {"type": "VISUAL", "shape": [3, 96, 96]},
                        },
                    }
                )
            )
            (model / "model.safetensors").write_bytes(b"not actually weights")
            desc = meta / "info.json"
            desc.write_text(
                json.dumps(
                    {
                        "codebase_version": "v3.0",
                        "features": {
                            "action": {"dtype": "float32"},
                            "observation.images.overview": {"dtype": "image"},
                        },
                    }
                )
            )
            for goal in ("diagnose", "deploy", "verify", "record"):
                r = setup("--goal", goal, "--workspace", d, "--lang", "de")
                w = r["workspace"]
                self.assertEqual(w["bytes"], ckpt.stat().st_size + desc.stat().st_size)
                self.assertTrue(w["complete"])
                self.assertIn("inspect_policy", r["checks"])
                self.assertIn("verify_camera_mapping", r["checks"])
                self.assertNotIn("inspect_export", r["checks"])
                self.assertNotIn("private-text", json.dumps(r))
                self.assertEqual(r["authority"], "none")
                self.assertEqual(r["conflicts"], [])
                self.assertEqual(w["findings"], [])
                self.assertEqual(
                    {v["kind"]: v["names"] for v in w["views"]},
                    {"policy": ["observation.image"], "dataset": ["observation.images.overview"]},
                )
                self.assertTrue(all(v["delivery"] == "unverified" for v in w["views"]))
                policy = next(e for e in w["evidence"] if e["kind"] == "action-config")
                self.assertEqual(policy["architecture"], "act")
                self.assertEqual(policy["path"], "model/config.json")
                self.assertEqual(policy["weights"], "model.safetensors")
                self.assertEqual(policy["declared_steps"], {"chunk_size": 100, "n_action_steps": 8})
            self.assertEqual(setup("--workspace", d)["plan"]["simulator"], "none")
            explicit = setup("--workspace", d, "--sim", "mujoco")
            self.assertEqual(explicit["plan"]["simulator"], "mujoco")
            self.assertIn("inspect_policy", explicit["checks"])
            cli = subprocess.run(
                [
                    sys.executable,
                    "-IS",
                    SKILL / "scripts/choose.py",
                    "--workspace",
                    d,
                    "--guided",
                    "--goal",
                    "diagnose",
                    "--lang",
                    "de",
                ],
                cwd=d,
                check=True,
                capture_output=True,
                text=True,
                input="1\n",
                timeout=10,
            )
            for key in ("model/config.json", "observation.image", "observation.images.overview"):
                self.assertIn(key, cli.stdout)
            (model / "model.safetensors").unlink()
            (model / "policy_preprocessor.json").touch()
            r = setup("--goal", "diagnose", "--workspace", d)
            policy = next(e for e in r["workspace"]["evidence"] if e["kind"] == "action-config")
            self.assertIsNone(policy["weights"])
            self.assertEqual(r["plan"]["learning"], "none")

    def test_lone_onnx_name_is_a_hint_and_other_model_families_stay_open(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            (p / "detector.onnx").write_bytes(b"opaque")
            (p / "deploy.py").write_text("raise RuntimeError()")
            r = setup("--goal", "deploy", "--workspace", d)
            self.assertIn("inspect_export", r["checks"])
            self.assertEqual(r["workspace"]["bytes"], 0)
            self.assertEqual(r["workspace"]["evidence"][0]["kind"], "onnx-file")
            self.assertNotIn("inspect_policy", r["checks"])
            self.assertEqual(r["plan"]["learning"], "none")
            self.assertEqual(r["authority"], "none")
            self.assertNotIn(
                "inspect_export", setup("--goal", "onboard", "--workspace", d)["checks"]
            )

    def test_ignore_unrelated_or_linked_configs_and_keep_read_limits(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            q = p / "assets"
            q.mkdir()
            cfg = q / "config.json"
            cfg.write_text("unrelated")
            (p / "model.safetensors").touch()
            (q / "model.safetensors").symlink_to(p / "model.safetensors")
            r = setup("--goal", "diagnose", "--workspace", d)
            self.assertTrue(r["workspace"]["complete"])
            self.assertEqual(r["workspace"]["bytes"], 0)
            (q / "model.safetensors").unlink()
            (q / "model.safetensors").touch()
            cfg.write_text(json.dumps({"type": "act", "architectures": ["image_processor"]}))
            r = setup("--goal", "deploy", "--workspace", d)
            self.assertNotIn("inspect_policy", r["checks"])
            cfg.write_bytes(b"0" * 1_000_001)
            r = setup("--goal", "diagnose", "--workspace", d)
            self.assertIn("incomplete_scan", r["checks"])
            self.assertEqual(r["workspace"]["bytes"], 0)
            cfg.unlink()
            cfg.symlink_to(p / "model.safetensors")
            self.assertEqual(setup("--goal", "diagnose", "--workspace", d)["workspace"]["bytes"], 0)

    def test_camera_declarations_are_distinct_from_mounted_parts_and_images(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "meta").mkdir()
            (root / "meta/info.json").write_text(
                json.dumps(
                    {
                        "codebase_version": "v3.0",
                        "features": {
                            "action": {"dtype": "float32"},
                            "observation.images.side": {"dtype": "video"},
                            "observation.images.tool": {"dtype": "image"},
                        },
                    }
                )
            )
            model = root / "arm.xml"
            model.write_text(
                '<mujoco><default><camera fovy="52"/></default>'
                '<worldbody><body name="tool_camera"><geom/></body></worldbody></mujoco>'
            )
            result = setup("--goal", "record", "--workspace", tmp)
            self.assertIn("inspect_camera_delivery", result["checks"])
            self.assertNotIn("visual_without_collision", result["checks"])
            cameras = {v["path"]: v for v in result["workspace"]["views"]}
            self.assertEqual(cameras["arm.xml"]["names"], [])
            self.assertEqual(cameras["arm.xml"]["mounts"], ["tool_camera"])
            self.assertEqual(
                cameras["meta/info.json"]["names"],
                ["observation.images.side", "observation.images.tool"],
            )
            self.assertEqual(cameras["arm.xml"]["delivery"], "unverified")
            model.write_text(
                '<mujoco><include file="parts.xml"/><worldbody>'
                '<camera name="side"/><body name="tool_camera"><camera name="tool"/>'
                "</body></worldbody></mujoco>"
            )
            result = setup("--goal", "simulate", "--workspace", tmp)
            cams = next(v for v in result["workspace"]["views"] if v["path"] == "arm.xml")
            self.assertEqual(cams["names"], ["side", "tool"])
            self.assertTrue(cams["requires_expansion"])
            self.assertEqual(cams["delivery"], "unverified")
            self.assertFalse(result["workspace"]["findings"])

    def test_scene_include_or_unnamed_view_does_not_prove_a_missing_feed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "scene.xml").write_text(
                '<mujoco><include file="other.xml"/><worldbody>'
                '<body name="cam_front"/><camera/></worldbody></mujoco>'
            )
            r = setup("--goal", "simulate", "--workspace", tmp, "--lang", "de")
            view = r["workspace"]["views"][0]
            self.assertEqual(view["count"], 1)
            self.assertEqual(view["names"], [])
            self.assertTrue(view["requires_expansion"])
            self.assertIn("Kamer", " ".join(r["next_steps"]))
            self.assertFalse(r["workspace"]["findings"])

    def test_nested_ros_project_beats_a_default_and_flags_only_visual_link(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            pkg = base / "src" / "assembly" / "cell_bringup"
            (pkg / "worlds").mkdir(parents=True)
            (pkg / "package.xml").write_text(
                "<package><exec_depend>ros_gz_sim</exec_depend></package>"
            )
            scene = pkg / "worlds" / "press.sdf"
            scene.write_text(
                '<sdf><model name="press"><link name="plate"><visual name="mesh"/>'
                '</link><link name="base"><visual/><collision/></link></model></sdf>'
            )
            r = setup("--goal", "simulate", "--workspace", td, "--lang", "de")
            self.assertEqual(r["plan"]["simulator"], "gazebo")
            self.assertEqual(r["origins"]["simulator"], "workspace")
            self.assertEqual(
                r["workspace"]["findings"],
                [
                    {
                        "path": scene.relative_to(base).as_posix(),
                        "link": "plate",
                        "issue": "visual_without_collision",
                    }
                ],
            )
            self.assertIn("Kollision", " ".join(r["next_steps"]))
            self.assertEqual(r["workspace"]["device_access"], "unverified")
            self.assertTrue(
                any(e["path"].endswith("package.xml") for e in r["workspace"]["evidence"])
            )
            self.assertNotIn(td, json.dumps(r))
            scene.write_text(scene.read_text().replace("</link>", "<collision/></link>"))
            self.assertFalse(
                setup("--goal", "simulate", "--workspace", td)["workspace"]["findings"]
            )

    def test_scan_is_bounded_does_not_execute_import_or_leave_the_project(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            ws = base / "robot"
            (ws / "src").mkdir(parents=True)
            for name in ("build", ".venv", "node_modules", ".git", "install", "log"):
                (ws / name).mkdir()
                (ws / name / "other.sdf").write_text("<sdf/>")
            (base / "private").mkdir()
            (base / "private" / "unrelated.mjcf").write_text("<mujoco/>")
            (ws / "other").symlink_to(base / "private")
            (ws / "src" / "alias.xml").symlink_to(base / "private" / "unrelated.mjcf")
            (ws / "src" / "pyproject.toml").write_text("bad [project")
            (ws / "src" / "task.launch.py").write_text("raise SystemExit('do not execute')\n")
            (ws / "src" / "sensor.xml").write_text(
                '<!DOCTYPE r [<!ENTITY a SYSTEM "file:///no-such">]><r>&a;</r>'
            )
            (ws / "src" / "large.xml").write_bytes(b"<mujoco/>" + b" " * 1_000_000)
            r = setup("--goal", "simulate", "--workspace", ws)
            self.assertFalse(r["workspace_hints"])
            self.assertFalse(r["workspace"]["complete"])
            self.assertIn("incomplete_scan", r["checks"])
            self.assertEqual(r["status"], "clarify")
            self.assertIsNone(r["plan"]["simulator"])
            self.assertNotIn("private", json.dumps(r["workspace"]))

    def test_training_clarifies_source_and_objective_before_committing(self):
        for focus in ("navigation", "synthetic-images"):
            with self.subTest(focus=focus):
                opts = ("--goal", "train", "--focus", focus, "--lang", "de")
                r = setup(*opts)
                self.assertEqual(r["status"], "clarify")
                self.assertIsNone(r["plan"]["simulator"])
                self.assertIsNone(r["plan"]["learning"])
                self.assertTrue(1 <= len(r["questions"]) <= 2)
                r = setup(*opts, "--source", "demonstrations", "--target", "actions")
                self.assertEqual(r["plan"]["simulator"], "none")
                self.assertEqual(r["plan"]["learning"], "lerobot")
                self.assertFalse(r["questions"])
        r = setup(
            "--goal",
            "train",
            "--focus",
            "navigation",
            "--target",
            "control",
            "--source",
            "rollouts",
        )
        self.assertEqual(r["plan"]["simulator"], "gazebo")
        self.assertNotEqual(r["plan"]["learning"], "lerobot")
        r = setup(
            "--goal",
            "train",
            "--focus",
            "synthetic-images",
            "--target",
            "perception",
            "--source",
            "generate",
        )
        self.assertEqual(r["plan"]["simulator"], "isaac-sim")
        self.assertNotEqual(r["plan"]["learning"], "lerobot")
        self.assertNotIn("action_labels", r["checks"])
        r = setup(
            "--goal",
            "train",
            "--focus",
            "synthetic-images",
            "--target",
            "actions",
            "--source",
            "images",
        )
        self.assertIn("missing_actions", r["conflicts"])

    def test_evaluation_recordings_stay_separate_from_demonstrations(self):
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            task = ws / "recordings" / "PushT-v0_0"
            features = {
                "action": {"dtype": "float32"},
                "observation.image": {"dtype": "video"},
                "next.success": {"dtype": "bool"},
                "next.reward": {"dtype": "float32"},
                "next.done": {"dtype": "bool"},
            }
            text = json.dumps(
                {
                    "codebase_version": "v3.0",
                    "features": features,
                    "splits": {"train": "0:1"},
                    "robot_type": None,
                }
            )

            def add(root, metadata=text):
                (root / "meta").mkdir(parents=True)
                (root / "meta/info.json").write_text(metadata)

            for worker in ("env_0", "env_1"):
                add(task / worker)
            # Interrupted runs may not have an aggregate report yet.
            interrupted = setup("--goal", "train", "--workspace", task / "env_0")
            self.assertEqual(interrupted["status"], "clarify")
            self.assertFalse(interrupted["workspace"]["data_hints"])
            (ws / "eval_info.json").write_text("{}")
            for root in (ws, task, task / "env_1"):
                opts = ("--goal", "train", "--workspace", root)
                r = setup(*opts, "--lang", "de")
                self.assertEqual(r["source"], "auto")
                self.assertIsNone(r["choices"]["learning"])
                self.assertIn("training_source", r["conflicts"])
                self.assertIn("Trainingsdaten", " ".join(r["questions"]))
                self.assertIn("reserve_evaluation", r["checks"])
                self.assertNotIn(td, json.dumps(r))
                requested = setup(*opts, "--source", "demonstrations", "--learning", "lerobot")
                self.assertEqual(requested["status"], "clarify")
                self.assertEqual(requested["choices"]["learning"], "lerobot")
                self.assertEqual(
                    setup(*opts, "--source", "rollouts", "--target", "actions")["status"],
                    "proposed",
                )
            replay = setup("--goal", "verify", "--workspace", ws)
            self.assertEqual(replay["status"], "proposed")
            self.assertIn("verify-pusht --lerobot", " ".join(replay["next_steps"]))
            # The same features are also present in the public PushT demonstrations.
            demos = json.loads(text)
            demos["features"]["action"]["names"] = {"motors": ["x", "y"]}
            demos["robot_type"] = "unknown"
            add(ws / "recordings" / "public_1", json.dumps(demos))
            add(ws / "examples")
            r = setup("--goal", "train", "--workspace", ws)
            self.assertEqual(r["source"], "demonstrations")
            self.assertEqual(r["status"], "proposed")
            self.assertEqual(
                [e["path"] for e in r["workspace"]["evidence"] if e["kind"] == "declared-actions"],
                ["examples/meta/info.json", "recordings/public_1/meta/info.json"],
            )
            self.assertIn("reserve_evaluation", r["checks"])

    def test_unrelated_task_and_legacy_holdout_without_reading_sibling_contents(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            paths = (root / "recordings" / "assembly_task_7", root / "holdout")
            info = {
                "codebase_version": "v3.0",
                "features": {"action": {}, "observation.state": {}},
            }
            for path in paths:
                (path / "meta").mkdir(parents=True)
                (path / "meta/info.json").write_text(json.dumps(info))
            (root / "manifest.json").touch()
            (root / "holdout.groups.json").touch()
            (root / "eval_info.json").touch()
            # The neighboring summary does not turn every session into an evaluation.
            r = setup("--goal", "train", "--workspace", paths[0])
            self.assertEqual(r["source"], "demonstrations")
            info["features"].update({"next.reward": {}, "next.done": {}, "next.success": {}})
            (paths[0] / "meta/info.json").write_text(json.dumps(info))
            for path in paths:
                r = setup("--goal", "train", "--workspace", path)
                self.assertEqual(r["status"], "clarify")
                self.assertNotIn("verify-pusht", " ".join(r["next_steps"]))
            (root / "eval_info.json").unlink()
            r = setup("--goal", "train", "--workspace", paths[0])
            self.assertEqual(r["workspace_hints"]["evaluation"], ["possible-evaluation-recording"])
            self.assertEqual(r["status"], "clarify")

    def test_image_folder_and_demonstration_metadata_carry_different_evidence(self):
        with tempfile.TemporaryDirectory() as td:
            meta = Path(td) / "data" / "capture" / "meta"
            meta.mkdir(parents=True)
            filename = meta / "info.json"
            args = (
                "--workspace",
                td,
                "--goal",
                "train",
                "--focus",
                "synthetic-images",
                "--target",
                "actions",
            )
            for action in (False, True):
                features = {"observation.image": {"dtype": "video"}}
                if action:
                    features["action"] = {"dtype": "float32"}
                filename.write_text(json.dumps({"codebase_version": "v3.0", "features": features}))
                r = setup(*args)
                if action:
                    self.assertEqual(r["plan"]["learning"], "lerobot")
                    self.assertEqual(r["plan"]["simulator"], "none")
                    self.assertEqual(r["source"], "demonstrations")
                    self.assertIn("verify_dataset", r["checks"])
                else:
                    self.assertIn("missing_actions", r["conflicts"])

    def test_four_independent_choices_and_scoped_memory(self):
        with tempfile.TemporaryDirectory() as td:
            project = Path(td) / "arm"
            invoke(
                "birch-robotics-engineer/scripts/project.py",
                options=("init", project, "--id", "arm", "--goal", "transfer", "--demo"),
            )
            opts = (
                "--project",
                project,
                "--goal",
                "train",
                "--source",
                "demonstrations",
                "--target",
                "actions",
            )
            r = setup(
                *opts, "--data", "foxglove", "--sim", "mujoco", "--compute", "runpod", "--save"
            )
            self.assertEqual(
                r["choices"],
                {
                    "simulator": "mujoco",
                    "learning": "lerobot",
                    "data": "foxglove",
                    "compute": "runpod",
                },
            )
            self.assertEqual(setup(*opts)["choices"]["data"], "foxglove")
            self.assertIn("approval", r["checks"])
            self.assertFalse(r["installed"])
            self.assertTrue(r["alternatives"])
            self.assertEqual(setup("--goal", "record")["choices"]["data"], "mcap")
            self.assertEqual(
                setup("--project", project, "--goal", "onboard")["choices"]["data"], "none"
            )
            r = setup(*opts, "--data", "auto", "--save")
            self.assertNotEqual(r["choices"]["data"], "foxglove")

    def test_guided_choices_can_show_alternatives_without_installing(self):
        out = subprocess.run(
            [
                sys.executable,
                "-I",
                "-S",
                SKILL / "scripts/choose.py",
                "--guided",
                "--goal",
                "record",
                "--lang",
                "de",
            ],
            input="3\n1\n",
            capture_output=True,
            check=False,
            text=True,
            timeout=10,
        )
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("Alternativen", out.stdout)
        self.assertIn("Foxglove", out.stdout)
        self.assertIn("MCAP", out.stdout)
        self.assertIn("Keine Installation", out.stdout)

    def test_dialog_asks_for_missing_source_and_target_then_recommends_a_tool(self):
        p = subprocess.run(
            [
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
                "navigation",
            ],
            text=True,
            input="demonstrations\nactions\n1\n",
            capture_output=True,
            check=False,
            timeout=10,
        )
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("Demonstrationen", p.stdout)
        self.assertIn("Lernen · LeRobot", p.stdout)
        self.assertNotIn("Vor der Auswahl klären", p.stdout)

    def test_visual_alternatives_and_generic_data_sources_never_infer_an_install(self):
        p = setup("--goal", "train", "--focus", "synthetic-images")
        self.assertIn("isaac-sim", [a["choice"] for a in p["alternatives"]])
        q = setup(
            "--goal", "train", "--source", "rollouts", "--focus", "parallel", "--target", "actions"
        )
        self.assertEqual(q["choices"]["learning"], "isaac-lab")
        self.assertIn("reward_and_reset", q["checks"])
        self.assertNotIn("action_labels", q["checks"])
        x = setup(
            "--goal", "train", "--target", "actions", "--source", "images", "--learning", "existing"
        )
        self.assertIn("missing_actions", x["conflicts"])

    def test_navigation_yaml_separates_dock_names_from_usable_goals(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "map.yaml").write_text(
                "image: floor.pgm\nresolution: 0.05\norigin: [-2, -3, 0]\n"
            )
            params = root / "robot.yml"
            params.write_text("# docking_server:\nnotes: 'ros__parameters: docks:'\n")
            x = setup("--goal", "diagnose", "--workspace", tmp)
            self.assertNotIn("verify_dock_pose", x["checks"])
            self.assertIn("map-declaration", {v["kind"] for v in x["workspace"]["evidence"]})
            params.write_text(
                "docking_server:\n  ros__parameters:\n    docks: [charger]\n"
                "    charger:\n      frame: map\n      pose: [0.,0.,0.]\n"
            )
            x = setup("--goal", "diagnose", "--workspace", tmp)
            self.assertIn("verify_dock_pose", x["checks"])
            self.assertIn("dock-declaration", {v["kind"] for v in x["workspace"]["evidence"]})
            self.assertIn("unknown", " ".join(x["next_steps"]).lower())
            self.assertEqual(x["workspace"]["device_access"], "unverified")
            self.assertEqual(x["choices"]["simulator"], "none")
            self.assertFalse((root / "floor.pgm").exists())
            unrelated = setup("--goal", "train", "--workspace", tmp)
            self.assertNotIn("verify_dock_pose", unrelated["checks"])

    def test_navigation_target_controls_method_and_workspace_is_not_a_connection(self):
        x = setup(
            "--goal",
            "train",
            "--focus",
            "navigation",
            "--source",
            "demonstrations",
            "--target",
            "localization",
        )
        self.assertEqual(x["choices"]["learning"], "existing")
        self.assertIn("target_metric", x["checks"])
        self.assertNotIn("action_labels", x["checks"])
        y = setup("--goal", "simulate", "--sim", "gazebo", "--data", "hugging-face")
        self.assertIn("remote_data_access", y["checks"])
        self.assertEqual(y["workspace"]["device_access"], "unverified")
