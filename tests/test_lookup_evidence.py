"""Check the recorded question order, cited locations and totals without invoking an agent."""

import hashlib
import statistics
import unittest

from support import ROOT, load


class LookupEvidence(unittest.TestCase):
    def test_frozen_sources_and_paired_sessions(self):
        record = load(ROOT / "docs/evidence/device-lookup.json")
        questions = {q["id"]: q for q in record["questions"]}
        sources = record["source_files"]
        self.assertEqual(len(questions), 10)
        self.assertEqual(len(sources), 20)
        anchors = record["scoring"]["locator_groups"]
        self.assertEqual(questions.keys(), anchors.keys())
        versions = {"none", "1.2.1", "1.3.0"}
        self.assertEqual(set(record["totals"]), versions)
        self.assertEqual(len(record["runs"]), 9)
        for number in range(1, 4):
            sessions = [s for s in record["runs"] if s["round"] == number]
            self.assertEqual({s["condition"] for s in sessions}, versions)
            self.assertEqual(len({s["input_sha256"] for s in sessions}), 1)
            for run in sessions:
                self.assertCountEqual(run["order"], list(questions))
                items = [
                    f"[{k}] {questions[k]['context']}\n{questions[k]['question']}"
                    for k in run["order"]
                ]
                prompt = record["prompt"] + "\n\n" + "\n\n".join(items) + "\n"
                self.assertEqual(hashlib.sha256(prompt.encode()).hexdigest(), run["input_sha256"])
                rows = run["by_question"]
                self.assertEqual(rows.keys(), questions.keys())
                for k, (_, found, refs) in rows.items():
                    valid = 1 <= len(refs) <= 4
                    for name, start, end in refs:
                        self.assertIn(name, sources)
                        field, size = ("pages", 2) if name.endswith(".pdf") else ("lines", 30)
                        valid &= 0 < start <= end <= sources[name][field] and end - start < size
                    for group in anchors[k]:
                        self.assertTrue(all(name in sources for name, _, _ in group))
                    hit = all(
                        any(
                            name == source and start <= right and end >= left
                            for name, start, end in refs
                            for source, left, right in group
                        )
                        for group in anchors[k]
                    )
                    self.assertIs(found, valid and hit)
                self.assertEqual(sum(a for a, _, _ in rows.values()), run["facts"])
                self.assertEqual(sum(b for _, b, _ in rows.values()), run["citations"])
                self.assertEqual(sum(a and b for a, b, _ in rows.values()), run["supported"])
        for version, total in record["totals"].items():
            runs = [r for r in record["runs"] if r["condition"] == version]
            for key in ("facts", "citations", "supported", "entry", "guide", "lookup_commands"):
                self.assertEqual(sum(r[key] for r in runs), total[key])
            self.assertEqual(statistics.median(r["seconds"] for r in runs), total["median_seconds"])
