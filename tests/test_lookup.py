"""Provenance and counterexamples for the standalone reference lookup."""

import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from portable import invoke

SCRIPT = "birch-robotics-engineer/scripts/lookup.py"


class LocalReferences(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.guide = Path(tmp.name) / "private-reference.rst"
        self.guide.write_text("Arm A5\n\nAxis order   PRIVATE\nSoftware version: 5.23\n")

    def run_local(self, *args, success=True, file=None, env=None):
        p = invoke(SCRIPT, options=("local", file or self.guide, *args), check=False, env=env)
        self.assertEqual(p.returncode, 0 if success else 1, p.stderr)
        self.assertNotIn("private-reference", p.stdout + p.stderr)
        self.assertNotIn(str(self.guide.parent), p.stdout + p.stderr)
        self.assertEqual(p.stderr, "")
        result = json.loads(p.stdout)
        self.assertEqual(result["authority"], "none")
        return result

    def test_offline_locations_only_and_independent_markers(self):
        d = self.run_local("axis ORDER", "--model", "A5", "--version", "5.23")
        self.assertNotIn("PRIVATE", json.dumps(d))
        self.assertEqual(d["status"], "review_required")
        self.assertEqual(d["matches"]["query"]["locations"], [{"line": 3}])
        self.assertEqual(d["matches"]["model"]["locations"], [{"line": 1}])
        self.assertEqual(d["matches"]["version"]["locations"], [{"line": 4, "labelled": True}])
        self.assertEqual(d["sha256"], hashlib.sha256(self.guide.read_bytes()).hexdigest())
        self.assertIn("PRIVATE", json.dumps(self.run_local("axis order", "--excerpt")))
        self.guide.write_text("Axis order changed")
        changed = self.run_local("axis order", "--sha256", d["sha256"], success=False)
        self.assertEqual(changed["error"], "source_changed")
        self.assertNotIn("matches", changed)

    def test_model_suffix_and_version_prefix_do_not_count(self):
        for key, value in [("--model", "A"), ("--version", "5.2"), ("--version", "5.23.1")]:
            d = self.run_local("axis order", key, value, success=False)
            self.assertEqual(d["status"], "unresolved")
            self.assertEqual(d["matches"][key[2:]]["count"], 0)
        self.run_local("absent", success=False)

    def test_pdf_anchors_on_separate_pages_never_imply_compatibility(self):
        from exokern_birch.skill.scripts import lookup

        self.guide = self.guide.with_suffix(".pdf")
        self.guide.write_bytes(b"%PDF-1.7")
        pages = "A5\n\f\fDeck\n   Axis     order \n\fVersion 5.23\n\f"
        with patch.object(lookup, "pdf_text", return_value=pages) as extract:
            d = lookup.local(self.guide, "axis order", model="A5", version="5.23")
        extract.assert_called_once_with(b"%PDF-1.7")
        self.assertEqual(d["pages"], 4)
        self.assertEqual(d["pages_without_text"], 1)
        self.assertEqual(d["matches"]["query"]["locations"], [{"pdf_page": 3, "line": 2}])
        self.assertEqual(d["matches"]["version"]["locations"][0]["pdf_page"], 4)
        self.assertEqual(d["status"], "review_required")
        with patch.object(lookup, "pdf_text", return_value="\f \f"):
            d = lookup.local(self.guide, "axis order")
        self.assertEqual(d["status"], "unresolved")
        self.assertEqual(d["pages_without_text"], 2)

    def test_a_model_in_an_unrelated_table_is_only_a_mention(self):
        from exokern_birch.skill.scripts import lookup

        doc = self.guide.with_suffix(".pdf")
        doc.write_bytes(b"%PDF-1.7")
        pages = "A5\n\fAxis order\n\fOther equipment: A7\n\fSoftware version 5.23\f"
        with patch.object(lookup, "pdf_text", return_value=pages):
            other = lookup.local(doc, "axis order", model="A7", version="5.23")
            main = lookup.local(doc, "axis order", model="A5", version="5.23")
        self.assertEqual(other["matches"]["model"]["count"], 1)
        self.assertEqual(other["status"], "unresolved")
        self.assertIn("model_mentioned_elsewhere", other["warnings"])
        self.assertEqual(main["status"], "review_required")
        self.assertEqual(main["matches"]["model"]["on_first_page"], True)
        self.assertFalse(main["matches"]["model"]["on_query_page"])

    def test_numbers_in_manuals_are_not_automatically_edition_identifiers(self):
        from exokern_birch.skill.scripts import lookup

        doc = self.guide.with_suffix(".pdf")
        doc.write_bytes(b"%PDF-1.7")
        pages = (
            "Arm A5\n5.2. Control Box\nUSB 3.0\n\fControl Box\n"
            "5.2. Control Box\n(Torque values have been updated SW 5.18.)\n"
            "5.10 collaborative operation\n\fSoftware Version: 5.23\n"
        )
        with patch.object(lookup, "pdf_text", return_value=pages):
            for number in ("5.2", "3.0", "5.18", "5.10"):
                with self.subTest(version=number):
                    r = lookup.local(doc, "Control Box", model="A5", version=number)
                    self.assertGreater(r["matches"]["version"]["count"], 0)
                    self.assertEqual(r["status"], "unresolved")
                    self.assertIn("version_context_unconfirmed", r["warnings"])
            d = lookup.local(doc, "Control Box", model="A5", version="5.23")
        self.assertEqual(d["status"], "review_required")
        self.assertEqual(d["matches"]["version"]["labelled_lines"], 1)
        self.assertEqual(d["matches"]["version"]["locations"][0]["pdf_page"], 3)

    def test_text_references_keep_unlabelled_locations_for_manual_review(self):
        self.guide.write_text("A5\n2.4.1 Motor\nUSB 3.0\n")
        d = self.run_local("motor", "--version", "2.4.1", success=False)
        self.assertIn("version_context_unconfirmed", d["warnings"])
        self.assertEqual(d["matches"]["version"]["locations"][0]["line"], 2)
        for title in ("Firmware-Version 2.4.1", "## v2.4.1", "Version: 2.4.1"):
            self.guide.write_text(title + "\nA5\n2.4.1 Motor\n")
            d = self.run_local("motor", "--version", "2.4.1")
            self.assertEqual(d["matches"]["version"]["count"], 2)
            self.assertEqual(d["matches"]["version"]["labelled_lines"], 1)

    def test_version_label_is_retained_beyond_the_sample(self):
        self.guide.write_text("2.4.1 Motor\n" * 50 + "Version 2.4.1\n")
        d = self.run_local("motor", "--version", "2.4.1")
        marker = d["matches"]["version"]
        self.assertEqual(marker["labelled_lines"], 1)
        self.assertTrue(marker["truncated"])
        self.assertEqual(len(marker["locations"]), 12)
        self.assertEqual(marker["locations"][-1], {"line": 51, "labelled": True})

    def test_pdf_reader_unavailable_never_falls_back_to_upload(self):
        self.guide = self.guide.with_suffix(".pdf")
        self.guide.write_bytes(b"%PDF-1.7")
        d = self.run_local("axis", env={**os.environ, "PATH": ""}, success=False)
        self.assertEqual(d["error"], "pdftotext_unavailable")

    def test_onboarding_counts_documents_without_exposing_names_or_opening_them(self):
        self.guide.unlink()
        self.guide = self.guide.with_suffix(".PDF")
        self.guide.write_bytes(b"%PDF-PRIVATE")
        self.guide.with_name("alias.pdf").symlink_to(self.guide)
        data = invoke(
            "birch-robotics-engineer/scripts/choose.py",
            options=("--workspace", self.guide.parent, "--goal", "onboard", "--lang", "de"),
        )
        self.assertEqual(data["workspace"]["pdf_files"], 1)
        self.assertEqual(data["workspace"]["bytes"], 0)
        self.assertNotIn("private-reference", json.dumps(data))
        self.assertIn("review_local_document", data["checks"])
        self.assertIn("lookup", " ".join(data["next_steps"]))
        self.assertEqual(data["workspace"]["device_access"], "unverified")

    def test_locators_bounded_and_no_special_files(self):
        self.guide.write_text(("Axis order " + "x" * 2000 + "\n") * 300)
        d = self.run_local("order", "--excerpt")
        self.assertEqual(d["matches"]["query"]["count"], 300)
        self.assertTrue(d["matches"]["query"]["truncated"])
        self.assertLess(len(json.dumps(d)), 6000)
        link = self.guide.with_name("alias.md")
        link.symlink_to(self.guide)
        self.run_local("order", file=link, success=False)
        self.run_local("order", file=self.guide.parent, success=False)
        self.run_local(" ", success=False)
        if hasattr(os, "mkfifo"):
            stream = self.guide.with_name("stream.md")
            os.mkfifo(stream)
            self.run_local("order", file=stream, success=False)


class PublicReferences(unittest.TestCase):
    def test_two_sdk_naming_conventions_and_untrusted_metadata(self):
        from exokern_birch.skill.scripts import lookup

        for tag in ("v2.2.8_robot_v3.9.8", "v2.3.8-robot3.9.8"):
            batch = [{"tag_name": tag, "html_url": "https://invalid.example", "body": "PRIVATE"}]
            with patch.object(lookup, "public_page", return_value=(batch, False)) as read:
                d = lookup.github("owner/sdk", "3.9.8", "releases")
            read.assert_called_once_with("owner/sdk", "releases", 1)
            self.assertEqual(d["status"], "review_required")
            self.assertEqual(d["matches"][0]["tag"], tag)
            self.assertEqual(
                d["matches"][0]["url"], "https://github.com/owner/sdk/releases/tag/" + tag
            )
            self.assertNotIn("PRIVATE", json.dumps(d))

    def test_only_exact_tokens_and_ambiguous_tags(self):
        from exokern_birch.skill.scripts import lookup

        rows = [
            {"name": t, "commit": {"sha": "f" * 40}}
            for t in (
                "v3.9.80",
                "3.9.8.1",
                "v13.9.8",
                "3.9.8-rc1",
                "3.9.8b",
                "v3.9.8",
                "control_v3.9.8",
            )
        ]
        with patch.object(lookup, "public_page", side_effect=[(rows[:5], True), (rows[5:], False)]):
            d = lookup.github("owner/sdk", "3.9.8", "tags")
        self.assertEqual(d["status"], "ambiguous")
        self.assertEqual([m["tag"] for m in d["matches"]], ["v3.9.8", "control_v3.9.8"])
        self.assertEqual(d["matches"][0]["commit"], "f" * 40)
        self.assertEqual(d["examined"], 7)

    def test_variant_qualifiers_and_pre_release_suffixes(self):
        from exokern_birch.skill.scripts import lookup

        for suffix in ("_beta", "_rc1", "_07", "+build", "-dev", "-SNAPSHOT"):
            with self.subTest(suffix=suffix):
                self.assertIsNone(lookup.token("v2.1", version=True).search("v2.1" + suffix))
        self.assertIsNone(lookup.token("A7").search("A7_PRO"))
        self.assertTrue(lookup.token("2.2.8", version=True).search("v2.2.8_robot_v3.9.8"))

    def test_release_notes_or_prereleases_alone_are_leads_only(self):
        from exokern_birch.skill.scripts import lookup

        for row in [
            {"tag_name": "v6", "body": "Do not use with 3.9.8."},
            {"tag_name": "v3.9.8", "prerelease": True},
        ]:
            with patch.object(lookup, "public_page", return_value=([row], False)):
                d = lookup.github("owner/sdk", "3.9.8", "releases")
            self.assertEqual(d["status"], "unresolved")
            self.assertFalse(d["matches"][0]["candidate"])

    def test_no_network_for_unsafe_inputs_and_bounded_partial_results(self):
        from exokern_birch.skill.scripts import lookup

        with patch.object(lookup, "public_page") as read:
            for repo in ("../a", "owner/..", "a/b?secret", "a/b/c", "x@a/b"):
                with self.assertRaises(ValueError):
                    lookup.github(repo, "1.2", "tags")
            with self.assertRaises(ValueError):
                lookup.github("owner/sdk", "", "releases")
            read.assert_not_called()
        with patch.object(lookup, "public_page", return_value=([{"tag_name": "v3"}], True)) as read:
            d = lookup.github("owner/sdk", "3", "releases")
            self.assertLessEqual(read.call_count, 3)
            self.assertEqual(d["status"], "incomplete")

    def test_public_request_is_credential_free_and_does_not_follow_returned_urls(self):
        from exokern_birch.skill.scripts import lookup

        with patch.object(lookup.http.client, "HTTPSConnection") as connect:
            con = connect.return_value
            response = con.getresponse.return_value.__enter__.return_value
            response.status = 200
            response.read.return_value = b'[{"tag_name":"v1.0"}]'
            response.getheader.side_effect = ['<https://invalid.example>; rel="next"', ""]
            with patch.dict(os.environ, {"GH_TOKEN": "never-forward"}):
                res = lookup.github("owner/sdk", "8.41", "releases")
            self.assertEqual(res["status"], "unresolved")
            self.assertEqual(connect.call_count, 2)
            for n, req in enumerate(con.request.call_args_list, 1):
                self.assertEqual(
                    req.args, ("GET", f"/repos/owner/sdk/releases?per_page=100&page={n}")
                )
                self.assertEqual(set(req.kwargs["headers"]), {"User-Agent", "Accept"})
                self.assertNotIn("never-forward", repr(req))
            self.assertTrue(all(c.args == ("api.github.com",) for c in connect.call_args_list))
            response.status = 302
            with self.assertRaisesRegex(ValueError, "github_http_302"):
                lookup.github("owner/sdk", "1.0", "releases")
            self.assertEqual(connect.call_count, 3)
            self.assertEqual(con.close.call_count, 3)

    def test_empty_catalog_and_missing_tag_revision_do_not_confirm_anything(self):
        from exokern_birch.skill.scripts import lookup

        with patch.object(lookup, "public_page", return_value=([], False)):
            self.assertEqual(lookup.github("a/b", "2.5", "tags")["status"], "unresolved")
        with (
            patch.object(lookup, "public_page", return_value=([{"name": "v2.5"}], False)),
            self.assertRaisesRegex(ValueError, "commit"),
        ):
            lookup.github("a/b", "2.5", "tags")

    def test_paper_specialist_found_locally_for_review(self):
        d = invoke("birch-robotics-engineer/scripts/catalog.py", options=("search", "Forschung"))
        self.assertFalse(d["contacted_github"])
        hit = next(m for m in d["matches"] if m["id"] == "huggingface/huggingface-papers")
        self.assertEqual(hit["status"], "review_required")
        self.assertIn(hit["ref"], hit["url"])
