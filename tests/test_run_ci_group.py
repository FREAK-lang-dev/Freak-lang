#!/usr/bin/env python3
"""Unit tests for tools/run_ci_group.py."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import run_ci_group  # noqa: E402


class RunCiGroupTests(unittest.TestCase):
    def test_parse_tasks_ignores_comments_and_blanks(self) -> None:
        raw = """
        # comment line

        [alpha] echo one
        [beta] echo two
        echo three
        """
        self.assertEqual(
            run_ci_group.parse_tasks(raw),
            [
                ("alpha", "echo one"),
                ("beta", "echo two"),
                ("echo three", "echo three"),
            ],
        )

    def test_parse_tasks_rejects_empty_command(self) -> None:
        with self.assertRaises(ValueError):
            run_ci_group.parse_tasks("[empty]")

    def test_run_group_runs_all_tasks_and_reports_failure(self) -> None:
        py = f'"{sys.executable}"'
        tasks = [
            ("ok-1", f"{py} -c \"print('one')\""),
            ("fail-2", f"{py} -c \"import sys; print('boom'); sys.exit(7)\""),
            ("ok-3", f"{py} -c \"print('three')\""),
        ]
        code, results = run_ci_group.run_group(tasks, jobs=3, shell="exec")
        self.assertEqual(code, 1)
        self.assertEqual([label for label, _, _, _ in results], ["ok-1", "fail-2", "ok-3"])
        self.assertEqual([rc for _, rc, _, _ in results], [0, 7, 0])
        self.assertIn("boom", results[1][3])

    def test_run_group_succeeds_when_all_pass(self) -> None:
        py = f'"{sys.executable}"'
        tasks = [
            ("a", f"{py} -c \"print('a')\""),
            ("b", f"{py} -c \"print('b')\""),
        ]
        code, results = run_ci_group.run_group(tasks, jobs=2, shell="exec")
        self.assertEqual(code, 0)
        self.assertEqual([rc for _, rc, _, _ in results], [0, 0])


if __name__ == "__main__":
    unittest.main()
