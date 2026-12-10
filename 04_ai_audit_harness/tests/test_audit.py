"""Tests for the local checks. Run with python -m unittest discover -s tests."""

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import audit  # noqa: E402


class AuditTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.root_path()
        subprocess.run(["git", "init", "-q", self.root], check=True)

    def tearDown(self):
        self.tmp.cleanup()

    def root_path(self):
        return self.tmp.name

    def write(self, name, text):
        path = Path(self.root, name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def test_cjk_in_prose_is_found(self):
        self.write("README.md", "English line\n这是一行中文\n")
        out = []
        audit.check_prose(self.root, out)
        self.assertTrue(any(x["check"] == "cjk-prose" for x in out))

    def test_plain_ascii_prose_is_clean(self):
        self.write("README.md", "This line is plain ASCII.\n")
        out = []
        audit.check_prose(self.root, out)
        self.assertEqual(out, [])

    def test_smart_punctuation_is_found(self):
        self.write("README.md", "A smart quote: \u201chello\u201d\n")
        out = []
        audit.check_prose(self.root, out)
        self.assertTrue(any(x["check"] == "prose-punctuation" for x in out))

    def test_phrase_dash_is_found(self):
        self.write("notes.md", "A phrase \u2014 then another clause\n")
        out = []
        audit.check_prose(self.root, out)
        self.assertTrue(any(x["check"] == "phrase-dash" for x in out))

    def test_word_hyphen_and_number_range_are_allowed(self):
        self.write("notes.md", "A well-known case covers 2013\u20132020.\n")
        out = []
        audit.check_prose(self.root, out)
        self.assertFalse(any(x["check"] == "phrase-dash" for x in out))

    def test_course_code_is_found_with_allowlist(self):
        self.write("notes.md", "STAT 404 and ISO 9001\n")
        out = []
        audit.check_prose(self.root, out)
        codes = [x["text"] for x in out if x["check"] == "source-identifier"]
        self.assertEqual(len(codes), 1)
        self.assertIn("STAT 404", codes[0])

    def test_history_scan_reads_old_commits(self):
        self.write("a.txt", "one\n")
        subprocess.run(["git", "-C", self.root, "add", "a.txt"], check=True)
        subprocess.run(
            ["git", "-C", self.root, "-c", "user.name=T", "-c", "user.email=t@e",
             "commit", "-q", "-m", "Use generated value in the demo"],
            check=True,
        )
        out = []
        audit.check_history(self.root, out)
        self.assertTrue(any(x["check"] == "history" for x in out))

    def test_spelling_check_is_advisory(self):
        self.write("README.md", "We organize the colors.\n")
        out = []
        audit.check_spelling(self.root, out)
        self.assertTrue(all(x["severity"] == "warning" for x in out))
        self.assertEqual(len(out), 2)

    def test_archive_is_skipped(self):
        self.write("archive/old.md", "中文内容\n")
        out = []
        audit.check_prose(self.root, out)
        self.assertEqual(out, [])


class LayerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        subprocess.run(["git", "init", "-q", self.root], check=True)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name, text):
        path = Path(self.root, name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def run_main(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = audit.main(["--root", self.root, "--no-external", "--format", "json", *args])
        return code, json.loads(out.getvalue())

    def test_waiver_downgrades_and_records_reason(self):
        self.write("README.md", "English line\n\u8fd9\u662f\u4e00\u884c\u4e2d\u6587\n")
        self.write(".audit-waivers.json", json.dumps([
            {"id": "quoted-source", "rule": "cjk-prose",
             "path": "README.md", "reason": "verbatim quotation"}
        ]))
        code, items = self.run_main()
        self.assertEqual(code, 0)
        hit = next(x for x in items if x["check"] == "cjk-prose")
        self.assertEqual(hit["severity"], "advisory")
        self.assertEqual(hit["waiver"], "quoted-source")
        self.assertIn("verbatim quotation", hit["detail"])

    def test_waiver_without_reason_is_infra(self):
        self.write("README.md", "plain text\n")
        self.write(".audit-waivers.json", json.dumps([
            {"id": "x", "rule": "cjk-prose", "path": "README.md"}
        ]))
        code, items = self.run_main()
        self.assertEqual(code, 2)
        self.assertTrue(any(x["severity"] == "infra" for x in items))

    def test_stale_waiver_is_reported(self):
        self.write("README.md", "plain text\n")
        self.write(".audit-waivers.json", json.dumps([
            {"id": "stale", "rule": "cjk-prose", "path": "README.md",
             "reason": "no longer needed"}
        ]))
        code, items = self.run_main()
        self.assertEqual(code, 0)
        self.assertTrue(any(x["check"] == "waiver-unused" for x in items))

    def test_advisory_rule_survives_strict(self):
        self.write("notes.md", "A phrase \u2014 then another clause\n")
        code, items = self.run_main("--strict", "--advisory-rule", "phrase-dash")
        self.assertEqual(code, 0)
        hit = next(x for x in items if x["check"] == "phrase-dash")
        self.assertEqual(hit["severity"], "advisory")

    def test_infra_wins_over_error(self):
        out = [
            {"severity": "error", "check": "x", "path": ".", "line": 0,
             "text": "", "detail": ""},
            {"severity": "infra", "check": "y", "path": ".", "line": 0,
             "text": "", "detail": ""},
        ]
        with contextlib.redirect_stdout(io.StringIO()):
            code = audit.render(out, "text", True)
        self.assertEqual(code, 2)

    def test_advisory_never_fails_even_strict(self):
        out = [{"severity": "advisory", "check": "x", "path": ".", "line": 0,
                "text": "", "detail": ""}]
        with contextlib.redirect_stdout(io.StringIO()):
            code = audit.render(out, "text", True)
        self.assertEqual(code, 0)

    def test_infra_cannot_be_waived(self):
        out = [{"severity": "infra", "check": "history", "path": ".", "line": 0,
                "text": "", "detail": "failed"}]
        waivers = [{"id": "w", "rule": "history", "path": "*", "reason": "r"}]
        audit.apply_waivers(out, waivers)
        self.assertEqual(out[0]["severity"], "infra")
        self.assertTrue(any(x["check"] == "waiver-unused" for x in out))

    def test_explicit_missing_waiver_file_is_infra(self):
        self.write("README.md", "plain text\n")
        code, items = self.run_main("--waivers", self.root + "/absent.json")
        self.assertEqual(code, 2)
        self.assertTrue(any(x["check"] == "waiver-config" for x in items))


if __name__ == "__main__":
    unittest.main()
