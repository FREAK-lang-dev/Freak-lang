"""Pin the split V3 jobs in ci.yml: every test step runs in exactly one part."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

WORKFLOW = Path(__file__).resolve().parents[1] / ".github/workflows/ci.yml"
# The jobs ci.yml splits over `matrix.part`, with the parts each must have.
SPLIT_JOBS = {
    "build-and-test": ["suites", "acceptance"],
    "irbuilder-differential": ["differential", "release-gate"],
}
# The one check every part repeats: it proves the freak that part just linked
# really uses the IRBuilder.
RUNS_IN_EVERY_PART = {"IRBuilder is live"}
TEST_COMMAND = re.compile(r"(?:^|[\s/])tests/[\w/.-]+")


def job_text(workflow: str, job: str) -> str:
    match = re.search(rf"(?ms)^  {re.escape(job)}:\n(.*?)(?=^  [a-z][\w-]*:\n|\Z)", workflow)
    assert match, f"ci.yml has no job {job}"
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
    def setUp(self) -> None:
        self.workflow = WORKFLOW.read_text(encoding="utf-8")

    def test_matrix_lists_the_expected_parts(self) -> None:
        for job, parts in SPLIT_JOBS.items():
            with self.subTest(job=job):
                self.assertIn(f"        part: [{', '.join(parts)}]\n", job_text(self.workflow, job))

    def test_every_test_step_names_exactly_one_known_part(self) -> None:
        for job, parts in SPLIT_JOBS.items():
            used = set()
            for name, step in steps(job_text(self.workflow, job)).items():
                with self.subTest(job=job, step=name):
                    named = part_of(step)
                    if name in RUNS_IN_EVERY_PART:
                        self.assertEqual(named, [])
                    elif TEST_COMMAND.search(step):
                        self.assertEqual(len(named), 1)
                    self.assertLessEqual(set(named), set(parts))
                    used.update(named)
            self.assertEqual(used, set(parts), f"{job} has a part that runs nothing")

    def test_an_unassigned_test_step_is_noticed(self) -> None:
        step = "name: New suite\n        run: python -u tests/new_suite.py\n"
        self.assertTrue(TEST_COMMAND.search(step))
        self.assertEqual(part_of(step), [])


if __name__ == "__main__":
    unittest.main()
