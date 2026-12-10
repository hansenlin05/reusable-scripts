"""Tests for the local checks. Run with python -m unittest discover -s tests."""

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


if __name__ == "__main__":
    unittest.main()
