"""Did a V3 lane fail only because GitHub never found a Mac for it?

Used by the ``build-and-test (<os>)`` gate in ``ci.yml``, in the merge queue
only. Exits 0 when every job of the V3 matrix lanes passed, except macOS jobs
that no runner ever picked up. A macOS job that started and failed still blocks.

Temporary (TeRiRi, 2026-12): remove this file, its test and its call in the
gate once 0.17.0 is out. The release build tests macOS in full either way.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

# Job name prefixes of the lanes in ci.yml that have macOS parts.
LANES = ("V3 build and test (", "V3.5 IRBuilder differential (")
# GitHub's own message on a job it gave up finding a runner for.
NEVER_STARTED = "The job was not acquired by Runner of type hosted"


def _api(path: str):
    return json.loads(subprocess.run(["gh", "api", path], check=True, capture_output=True, text=True).stdout)


def never_started(job: dict, messages) -> bool:
    return ("(macos-" in job["name"] and job["conclusion"] == "cancelled" and not job["steps"]
            and not job["runner_id"] and any(text.startswith(NEVER_STARTED) for text in messages(job["id"])))


def verdict(jobs: list[dict], messages) -> tuple[list[str], list[str]]:
    """Names of the lane jobs that never started, and of those that block."""
    unstarted, blocking = [], []
    for lane in LANES:
        parts = [job for job in jobs if job["name"].startswith(lane)]
        if not parts:
            blocking.append(f"no jobs named {lane}...)")
        for job in parts:
            if job["conclusion"] == "success":
                continue
            (unstarted if never_started(job, messages) else blocking).append(job["name"])
    return unstarted, blocking


def main() -> int:
    repo, run = os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_RUN_ID"]
    jobs, page = [], 1
    while True:
        found = _api(f"repos/{repo}/actions/runs/{run}/jobs?per_page=100&page={page}")["jobs"]
        jobs += found
        if len(found) < 100:
            break
        page += 1
    unstarted, blocking = verdict(
        jobs, lambda job_id: [note["message"] for note in _api(f"repos/{repo}/check-runs/{job_id}/annotations")])
    for name in unstarted:
        print(f"::warning::GitHub never found a Mac for {name}; not tested on macOS here")
    for name in blocking:
        print(f"::error::{name} did not pass")
    return 1 if blocking or not unstarted else 0


if __name__ == "__main__":
    sys.exit(main())
