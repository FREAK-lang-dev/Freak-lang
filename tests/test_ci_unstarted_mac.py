"""Only macOS jobs that never got a runner may be excused by the CI gate."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import ci_unstarted_mac  # noqa: E402

GAVE_UP = "The job was not acquired by Runner of type hosted even after multiple attempts"


def job(name, conclusion="success", steps=(), runner_id=0):
    return {"id": name, "name": name, "conclusion": conclusion, "steps": list(steps), "runner_id": runner_id}


PASSED = [job("V3 build and test (ubuntu-latest, suites)"), job("V3.5 IRBuilder differential (macos-latest, differential)")]
MAC = "V3 build and test (macos-latest, suites)"


def verdict(extra, message=GAVE_UP, jobs=PASSED):
    return ci_unstarted_mac.verdict([*jobs, extra], lambda _: [message])


class Verdict(unittest.TestCase):
    def test_mac_without_a_runner_is_excused(self) -> None:
        self.assertEqual(verdict(job(MAC, "cancelled")), ([MAC], []))

    def test_everything_else_blocks(self) -> None:
        linux = "V3 build and test (ubuntu-latest, acceptance)"
        for bad in (job(MAC, "failure", ["Build"], 7), job(MAC, "cancelled", ["Build"], 7), job(MAC, None),
                    job(MAC, "timed_out"), job(linux, "cancelled")):
            with self.subTest(bad=bad):
                self.assertEqual(verdict(bad), ([], [bad["name"]]))

    def test_other_cancellations_block(self) -> None:
        self.assertEqual(verdict(job(MAC, "cancelled"), "The run was canceled by someone."), ([], [MAC]))

    def test_a_missing_lane_blocks(self) -> None:
        self.assertEqual(len(verdict(job(MAC, "cancelled"), jobs=PASSED[:1])[1]), 1)

    def test_names_match_the_workflow(self) -> None:
        workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        for lane in ci_unstarted_mac.LANES:
            self.assertIn(f"name: {lane}", workflow)


if __name__ == "__main__":
    unittest.main()
