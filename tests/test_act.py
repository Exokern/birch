"""Opt-in bounded CPU integration with the installed LeRobot ACT implementation."""

import importlib.util
import os
import unittest

from test_curation import LibraryCase


@unittest.skipUnless(
    os.environ.get("TEST_ACT") == "1" and importlib.util.find_spec("lerobot"),
    "opt-in local ACT training",
)
class VisualLearning(LibraryCase):
    def setUp(self):
        super().setUp()
        from exokern_birch import act
        from exokern_birch.export import export

        self.act = act
        for n in range(4):
            self.add("demo-" + str(n), shift=n * 0.6)
        self.dataset = self.root.parent / "dataset"
        export(self.root, self.dataset)

    def run_act(self, name, steps, **kw):
        return self.act.run(
            self.dataset,
            self.root.parent / name,
            steps=steps,
            batch_size=2,
            chunk=3,
            side=64,
            eval_count=2,
            checkpoint_every=1,
            threads=1,
            seconds=90,
            **kw,
        )

    def test_training_reload_and_resume(self):
        first = self.run_act("first", 1)
        root = self.root.parent / "first"
        checkpoint = root / first["checkpoint"]
        self.assertTrue((checkpoint / "model.safetensors").exists())
        self.assertFalse(list(root.rglob("*.pkl")))
        self.assertEqual(first["frames_evaluated"], 2)
        self.assertEqual(first["hardware"], "unverified")
        self.assertEqual(first["dataset"]["clock_alignment"], "simulation_clock")
        self.assertEqual(
            first["media"]["cameras"]["observation.images.wrist"]["decoded"],
            first["dataset"]["frames"],
        )
        self.assertEqual(len(first["split"]["holdout"]), 1)
        self.assertEqual(
            set(first["cameras"]), {"observation.images.wrist", "observation.images.outside"}
        )
        self.assertFalse(first["uploaded"])
        self.assertEqual(first["status"], "completed")
        replay = self.act.evaluate(self.dataset, root)
        self.assertEqual(first["metrics"], replay["metrics"])
        second = self.run_act("second", 2, resume=checkpoint)
        self.assertEqual(second["resumed_at"], 1)
        self.assertEqual(second["step"], 2)
        direct = self.run_act("direct", 2)
        self.assertEqual(second["metrics"], direct["metrics"])
        with self.assertRaises(ValueError):
            self.run_act("direct", 2)
        with (checkpoint / "model.safetensors").open("ab") as fp:
            fp.write(b" ")
        with self.assertRaisesRegex(ValueError, "checkpoint"):
            self.act.evaluate(self.dataset, root)
