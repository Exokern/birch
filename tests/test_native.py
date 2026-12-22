"""Separate original demonstrations before handing data to upstream training."""

import importlib.util
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from test_cli import invoke
from test_curation import LibraryCase

from exokern_birch.dataset import read_numeric
from exokern_birch.export import export


class SourceLayout(unittest.TestCase):
    def test_reject_local_links_and_alternate_paths(self):
        from exokern_birch.native import local_info
        from exokern_birch.vision import DATA_LAYOUT

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "meta").mkdir()
            info = root / "meta/info.json"
            info.write_text(json.dumps({"data_path": "../outside", "features": {}}))
            with self.assertRaisesRegex(ValueError, "layout"):
                local_info(root)
            info.write_text(json.dumps({"data_path": DATA_LAYOUT, "features": {}}))
            (root / "data").symlink_to(root.parent, target_is_directory=True)
            with self.assertRaisesRegex(ValueError, "link"):
                local_info(root)


@unittest.skipUnless(importlib.util.find_spec("lerobot"), "optional native LeRobot adapter")
class Splitting(LibraryCase):
    def setUp(self):
        super().setUp()
        for i in range(4):
            self.add("source-" + str(i), shift=float(i))
        self.source = self.root.parent / "source"
        self.target = self.root.parent / "groups"
        export(self.root, self.source, fps=10)

    def test_preserves_whole_original_sessions_and_separate_stats(self):
        groups = {"0": "Monday", "1": "Tuesday", "2": "Monday", "3": "Tuesday"}
        group_map = self.root.parent / "sessions.json"
        group_map.write_text(json.dumps(groups))
        result = invoke(
            "split-lerobot", self.source, self.target, "--groups", group_map, "--holdout", 1
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads((self.target / "manifest.json").read_text())
        self.assertEqual(json.loads(result.stdout), report)
        self.assertEqual(report["source"]["grouping"], "provided")
        self.assertEqual(report["source"]["groups"], 2)
        self.assertEqual(report["partitions"]["train"]["frames"], 22)
        self.assertEqual(report["partitions"]["holdout"]["frames"], 22)
        collected = set()
        for key, part in report["partitions"].items():
            original = part["original_episodes"]
            self.assertIn(original, [[0, 2], [1, 3]])
            collected.update(original)
            saved_groups = json.loads((self.target / (key + ".groups.json")).read_text())
            data = read_numeric(self.target / key, groups=saved_groups)
            self.assertEqual(data.report["groups"], 1)
            stats = json.loads((self.target / key / "meta/stats.json").read_text())
            self.assertAlmostEqual(stats["observation.state"]["mean"][0], 0.5 + sum(original) / 2)
            self.assertEqual(data.report["source_sha256"], part["source_sha256"])
            self.assertEqual(data.report["clock_alignment"], "unverified")
        self.assertEqual(collected, {0, 1, 2, 3})

    def test_unknown_origin_invalid_holdout_and_occupied_destinations(self):
        from exokern_birch.native import split

        with self.assertRaisesRegex(ValueError, "distinct original"):
            split(self.source, self.target, holdout=4)
        self.assertFalse(self.target.exists())
        with self.assertRaisesRegex(ValueError, "outside"):
            split(self.source, self.source / "split")
        self.target.mkdir()
        with self.assertRaisesRegex(ValueError, "exists"):
            split(self.source, self.target)
        (self.source / "meta/exokern.json").rename(self.source / "original.json")
        with self.assertRaisesRegex(ValueError, "source IDs"):
            split(self.source, self.target.parent / "empty")

    def test_standalone_holdout_remembers_its_role_when_renamed(self):
        from lerobot.datasets.io_utils import load_info

        from exokern_birch.native import split
        from exokern_birch.policy import train

        result = split(self.source, self.target, holdout=2)
        other = self.root.parent / "renamed"
        (self.target / "holdout").rename(other)
        self.assertEqual(load_info(other).splits, {"holdout": "0:2"})
        groups = {"0": "one", "1": "two"}
        info = read_numeric(other, groups=groups).report
        self.assertEqual(info["source_sha256"], result["partitions"]["holdout"]["source_sha256"])
        self.assertEqual(info["training_exclusion"], "reserved-split")
        dest = self.root.parent / "fit"
        with self.assertRaisesRegex(ValueError, "reserved split"):
            train(other, dest, groups=groups)
        self.assertFalse(dest.exists())
        source = self.target / "train"
        self.assertEqual(load_info(source).splits, {"train": "0:2"})
        self.assertGreater(train(source, dest, groups=groups)["train_frames"], 0)

    def test_inconsistent_statistics_cannot_pass(self):
        from exokern_birch.native import check_stats

        data = read_numeric(self.source)
        stats = self.source / "meta/stats.json"
        info = json.loads(stats.read_text())
        check_stats(data, info)
        info["action"]["mean"][0] += 0.1
        with self.assertRaisesRegex(ValueError, "statistics"):
            check_stats(data, info)
