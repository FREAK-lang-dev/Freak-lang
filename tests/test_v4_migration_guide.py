#!/usr/bin/env python3
"""Self-tests for tests/v4_migration_guide.py (no compiler needed)."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import v4_migration_guide as guide  # noqa: E402

FENCE = "```"


def doc(*parts: str) -> str:
    return "\n".join(parts) + "\n"


class ParseGuide(unittest.TestCase):
    def test_single_file_case(self):
        cases = guide.parse_guide(doc(
            '<!-- check: {"name": "pipe", "v4": {"stdout": ["7"]}, "v35": {"stdout": ["8"]}} -->',
            FENCE + "fk", "task main() {", "}", FENCE))
        self.assertEqual(len(cases), 1)
        case = cases[0]
        self.assertEqual(case.name, "pipe")
        self.assertEqual(case.entry, "main.fk")
        self.assertEqual(case.files, {"main.fk": "task main() {\n}\n"})
        self.assertEqual(case.v4, [{"stdout": ["7"]}])
        self.assertEqual(case.v35, [{"stdout": ["8"]}])

    def test_expectation_lists_and_flags(self):
        cases = guide.parse_guide(doc(
            '<!-- check: {"v4": [{"refuses": ["root pilot"]}, {"flags": ["--bootstrap-root"], "stdout": ["12"]}]} -->',
            FENCE + "fk", "say 12", FENCE))
        self.assertEqual(len(cases[0].v4), 2)
        self.assertEqual(cases[0].v4[1]["flags"], ["--bootstrap-root"])

    def test_groups_share_files(self):
        cases = guide.parse_guide(doc(
            '<!-- check: {"group": ["a", "b"], "file": "src/main.fk"} -->',
            FENCE + "fk", "use self::m::{x}", FENCE,
            '<!-- check: {"group": "a", "file": "src/m.fk"} -->',
            FENCE + "fk", "task x() -> int { give back 1 }", FENCE,
            '<!-- check: {"group": "b", "file": "src/m.fk"} -->',
            FENCE + "fk", "launch task x() -> int { give back 1 }", FENCE,
            '<!-- check-group: {"group": "a", "entry": "src/main.fk", "v4": {"refuses": ["private"]}} -->',
            '<!-- check-group: {"group": "b", "entry": "src/main.fk", "v4": {"stdout": ["1"]}} -->'))
        self.assertEqual([case.name for case in cases], ["a", "b"])
        self.assertIn("launch", cases[1].files["src/m.fk"])
        self.assertNotIn("launch", cases[0].files["src/m.fk"])
        self.assertEqual(cases[0].files["src/main.fk"], cases[1].files["src/main.fk"])

    def test_skip_and_other_languages(self):
        cases = guide.parse_guide(doc(
            '<!-- check: {"skip": "fragment"} -->', FENCE + "fk", "x + 1", FENCE,
            FENCE + "toml", "[project]", FENCE))
        self.assertEqual(cases, [])

    def test_unchecked_snippet_is_refused(self):
        with self.assertRaisesRegex(guide.GuideError, "has no check comment"):
            guide.parse_guide(doc(FENCE + "fk", "say 1", FENCE))
        with self.assertRaisesRegex(guide.GuideError, "has no check comment"):
            guide.parse_guide(doc(FENCE + "freak", "say 1", FENCE))

    def test_malformed_checks_are_refused(self):
        bad = {
            "not JSON": '<!-- check: {"v4": } -->',
            "needs v4 or v35": '<!-- check: {"name": "x"} -->',
            "unknown expectation keys": '<!-- check: {"v4": {"stdot": ["1"]}} -->',
            "cannot both print and refuse": '<!-- check: {"v4": {"stdout": ["1"], "refuses": ["e"]}} -->',
            "needs a file": '<!-- check: {"group": "g"} -->',
        }
        for message, line in bad.items():
            with self.subTest(message), self.assertRaisesRegex(guide.GuideError, message):
                guide.parse_guide(doc(line, FENCE + "fk", "say 1", FENCE))

    def test_check_must_touch_its_fence(self):
        with self.assertRaisesRegex(guide.GuideError, "right before its fence"):
            guide.parse_guide(doc('<!-- check: {"v4": {"stdout": ["1"]}} -->', "", "text",
                                  FENCE + "fk", "say 1", FENCE))

    def test_group_needs_files_and_entry(self):
        with self.assertRaisesRegex(guide.GuideError, "has no files"):
            guide.parse_guide(doc('<!-- check-group: {"group": "g", "entry": "a.fk", "v4": {"stdout": []}} -->'))

    def test_duplicate_names(self):
        one = ('<!-- check: {"name": "x", "v4": {"stdout": ["1"]}} -->', FENCE + "fk", "say 1", FENCE)
        with self.assertRaisesRegex(guide.GuideError, "duplicate case name"):
            guide.parse_guide(doc(*one, *one))


class Judge(unittest.TestCase):
    def test_stdout(self):
        self.assertIsNone(guide.judge({"stdout": ["a", "b"]}, True, "", 0, "a\nb\n", ""))
        self.assertIn("stdout", guide.judge({"stdout": ["a"]}, True, "", 0, "b\n", ""))

    def test_unexpected_stderr_and_exit(self):
        self.assertIn("unexpected stderr", guide.judge({"stdout": ["a"]}, True, "", 0, "a\n", "boom"))
        self.assertIn("exit 1", guide.judge({"stdout": ["a"]}, True, "", 1, "a\n", ""))
        self.assertIsNone(guide.judge({"exit": 101, "stderr": ["PANIC"]}, True, "", 101, "", "PANIC: x"))

    def test_refusal(self):
        self.assertIsNone(guide.judge({"refuses": ["unknown task"]}, False, "2|0@1:2|unknown task: f|", None, "", ""))
        self.assertIn("does not mention", guide.judge({"refuses": ["other"]}, False, "unknown task", None, "", ""))
        self.assertIn("but it built", guide.judge({"refuses": ["x"]}, True, "", 0, "1\n", ""))
        self.assertIn("build failed", guide.judge({"stdout": ["1"]}, False, "error", None, "", ""))


class TheGuide(unittest.TestCase):
    def test_every_snippet_of_the_guide_is_checked(self):
        cases = guide.parse_guide(guide.GUIDE.read_text(encoding="utf-8"))
        self.assertTrue(cases)
        for case in cases:
            with self.subTest(case.name):
                self.assertTrue(case.v4, "every guide case states what V4 does")
                self.assertTrue(case.v35, "every guide case states what V3.5 does")


if __name__ == "__main__":
    unittest.main()
