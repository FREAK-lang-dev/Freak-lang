"""When a tag may publish files that were built before it, and what a release contains."""

from __future__ import annotations

import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import release_prebuild  # noqa: E402

WORKFLOWS = ROOT / ".github" / "workflows"
FILES = ["freak-linux-x64", "freak-linux-arm64", "freak-macos-arm64", "freak-windows-x64", "editor-packages"]


def run(number=1, sha="aaa", event="push", conclusion="success", created="2026-12-24T18:00:00Z"):
    return {"id": number, "head_sha": sha, "event": event, "conclusion": conclusion, "created_at": created,
            "status": "completed" if conclusion else "in_progress", "html_url": f"https://example.invalid/{number}"}


def files(names=FILES, expired=()):
    return [{"name": name, "expired": name in expired} for name in names]


def find(runs, artifacts):
    def api(path):
        found = re.search(r"/runs/(\d+)/artifacts", path)
        return {"artifacts": artifacts[int(found.group(1))]} if found else {"workflow_runs": runs}

    with mock.patch.object(release_prebuild, "_api", api):
        return release_prebuild.find("aaa")[0]


class Find(unittest.TestCase):
    def test_green_prebuild_of_the_commit(self) -> None:
        self.assertEqual(find([run()], {1: files()}), "1")
        self.assertEqual(find([run(event="workflow_dispatch")], {1: files()}), "1")

    def test_other_commits_and_unfinished_or_failed_runs_are_ignored(self) -> None:
        for other in (run(sha="bbb"), run(conclusion="failure"), run(conclusion="cancelled"),
                      run(conclusion=None), run(event="pull_request")):
            with self.subTest(other=other):
                self.assertEqual(find([other], {1: files()}), "")

    def test_newest_complete_run_wins(self) -> None:
        later = run(2, created="2026-12-24T20:00:00Z")
        self.assertEqual(find([run(), later], {1: files(), 2: files()}), "2")
        self.assertEqual(find([run(), later], {1: files(), 2: files(expired=["freak-windows-x64"])}), "1")

    def test_missing_or_expired_files_mean_build(self) -> None:
        self.assertEqual(find([run()], {1: files(FILES[:-1])}), "")
        self.assertEqual(find([run()], {1: files(expired=["editor-packages"])}), "")

    def test_failed_lookup_means_build(self) -> None:
        failure = subprocess.CalledProcessError(1, "gh", stderr="HTTP 502")
        with mock.patch.object(release_prebuild, "_api", side_effect=failure), \
                mock.patch.dict("os.environ", clear=True), \
                mock.patch.object(sys, "argv", ["release_prebuild.py", "find", "--commit", "aaa"]):
            self.assertEqual(release_prebuild.main(), 0)


class Assets(unittest.TestCase):
    def test_every_file_must_be_there_and_not_empty(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for path in release_prebuild.release_assets("1.2.3"):
                (root / path).parent.mkdir(parents=True, exist_ok=True)
                (root / path).write_text("x", encoding="utf-8")
            self.assertEqual(len(release_prebuild.checked_assets(root, "1.2.3")), 22)
            (root / "freak-windows-x64.zip").write_text("", encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "freak-windows-x64.zip"):
                release_prebuild.checked_assets(root, "1.2.3")


class Wiring(unittest.TestCase):
    def test_targets_match_the_build_matrix(self) -> None:
        matrix = re.findall(r"^            target: (\S+)$",
                            (WORKFLOWS / "release-build.yml").read_text(encoding="utf-8"), re.M)
        self.assertEqual(matrix, [target for target, _, _ in release_prebuild.TARGETS])

    def test_prebuild_stamps_the_release_identity(self) -> None:
        # A prebuild with another identity would publish binaries that call
        # themselves something else.
        self.assertIn("build_id: release-v${{", (WORKFLOWS / "release-prebuild.yml").read_text(encoding="utf-8"))
        self.assertIn("build_id: release-${{ needs.version-invariant.outputs.tag }}",
                      (WORKFLOWS / "release.yml").read_text(encoding="utf-8"))

    def test_prebuild_cannot_publish(self) -> None:
        self.assertNotIn(": write", (WORKFLOWS / "release-prebuild.yml").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
