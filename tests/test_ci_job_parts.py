"""Pin the split CI jobs: every test and upload step runs in exactly one part."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github/workflows"
# The jobs split over `matrix.part`, by workflow, with the parts each must have.
SPLIT_JOBS = {
    ("ci.yml", "build-and-test"): ["suites", "acceptance"],
    ("ci.yml", "irbuilder-differential"): ["differential", "release-gate"],
    ("v4-ci.yml", "v4-runtime-helpers"): ["helpers", "word-bounds"],
}
# The one check every part repeats: it proves the freak that part just linked
# really uses the IRBuilder.
RUNS_IN_EVERY_PART = {"IRBuilder is live"}
# A test script, a unittest discovery run, or an upload (two parts uploading
# the same artifact name would fail the job).
ASSIGNED_STEP = re.compile(r"(?:^|[\s/])tests/[\w/.-]+|-s tests |uses: actions/upload-artifact@")


def job_text(file: str, job: str) -> str:
    workflow = (WORKFLOWS / file).read_text(encoding="utf-8")
    match = re.search(rf"(?ms)^  {re.escape(job)}:\n(.*?)(?=^  [a-z][\w-]*:\n|\Z)", workflow)
    assert match, f"{file} has no job {job}"
    return match[1]


def steps(job: str) -> dict[str, str]:
    """Map each named step to its text; a repeated name is an error."""
    found: dict[str, str] = {}
    for block in re.split(r"(?m)^      - ", job)[1:]:
        match = re.match(r"name: (.*)\n", block)
        if match:
            assert match[1] not in found, f"two steps are named {match[1]}"
            found[match[1]] = block
    return found


def part_of(step: str) -> list[str]:
    condition = re.search(r"(?m)^        if: (.*)$", step)
    return re.findall(r"matrix\.part == '([\w-]+)'", condition[1]) if condition else []


class JobParts(unittest.TestCase):
    def test_matrix_lists_the_expected_parts(self) -> None:
        for (file, job), parts in SPLIT_JOBS.items():
            with self.subTest(job=job):
                self.assertIn(f"        part: [{', '.join(parts)}]\n", job_text(file, job))

    def test_every_test_step_names_exactly_one_known_part(self) -> None:
        for (file, job), parts in SPLIT_JOBS.items():
            used = set()
            for name, step in steps(job_text(file, job)).items():
                with self.subTest(job=job, step=name):
                    named = part_of(step)
                    if name in RUNS_IN_EVERY_PART:
                        self.assertEqual(named, [])
                    elif ASSIGNED_STEP.search(step):
                        self.assertEqual(len(named), 1)
                    self.assertLessEqual(set(named), set(parts))
                    used.update(named)
            self.assertEqual(used, set(parts), f"{job} has a part that runs nothing")

    def test_macos_differential_is_the_same_lane_run_later(self) -> None:
        mac = job_text("ci.yml", "irbuilder-differential-macos")
        self.assertIn("        part: [differential, release-gate]\n", mac)
        self.assertIn("    steps: *irbuilder-steps\n", mac)
        self.assertIn("    needs: [scope, build-and-test]\n", mac)
        self.assertIn("    steps: &irbuilder-steps\n", job_text("ci.yml", "irbuilder-differential"))
        self.assertIn("      - irbuilder-differential-macos\n", job_text("ci.yml", "build-and-test-gate"))

    def test_an_unassigned_test_step_is_noticed(self) -> None:
        step = "name: New suite\n        run: python -u tests/new_suite.py\n"
        self.assertTrue(ASSIGNED_STEP.search(step))
        self.assertEqual(part_of(step), [])


if __name__ == "__main__":
    unittest.main()
