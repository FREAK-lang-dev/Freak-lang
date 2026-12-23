"""Rules for when a dev release is made, what it is called and how one is promoted."""

from __future__ import annotations

import datetime as dt
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import changelog  # noqa: E402
import dev_release  # noqa: E402

WORKFLOWS = ROOT / ".github" / "workflows"


def run(sha="aaa", event="schedule", conclusion="success", created="2026-12-20T06:00:00Z"):
    return {"event": event, "status": "completed" if conclusion else "in_progress", "conclusion": conclusion,
            "head_sha": sha, "created_at": created, "html_url": "https://example.invalid/run"}


def release(tag, published, prerelease=True, draft=False):
    return {"tag_name": tag, "published_at": published, "prerelease": prerelease, "draft": draft}


class GreenNightly(unittest.TestCase):
    def test_both_green_on_one_commit(self) -> None:
        self.assertEqual(dev_release.green_nightly({"ci.yml": [run()], "v4-ci.yml": [run()]}), "aaa")

    def test_newest_run_decides(self) -> None:
        older_green = run("old", created="2026-12-19T06:00:00Z")
        with self.assertRaisesRegex(dev_release.Skip, "not green"):
            dev_release.green_nightly({"ci.yml": [run()], "v4-ci.yml": [older_green, run(conclusion="failure")]})

    def test_running_missing_or_split_nightlies_skip(self) -> None:
        for v4, reason in (([run(conclusion=None)], "still running"), ([], "no full-matrix run"),
                           ([run("bbb")], "different commits")):
            with self.subTest(reason=reason), self.assertRaisesRegex(dev_release.Skip, reason):
                dev_release.green_nightly({"ci.yml": [run()], "v4-ci.yml": v4})

    def test_reduced_matrix_runs_do_not_count(self) -> None:
        push = run("bbb", event="push", created="2026-12-21T06:00:00Z")
        self.assertEqual(dev_release.green_nightly({"ci.yml": [run()], "v4-ci.yml": [push, run()]}), "aaa")


class Naming(unittest.TestCase):
    def test_stale_or_missing_plan_means_next_minor(self) -> None:
        self.assertEqual(dev_release.next_version("0.16.1", "0.16.1"), "0.17.0")
        self.assertEqual(dev_release.next_version("0.16.1", ""), "0.17.0")

    def test_plan_ahead_of_the_release_wins(self) -> None:
        self.assertEqual(dev_release.next_version("0.16.1", "0.16.2"), "0.16.2")
        self.assertEqual(dev_release.next_version("0.17.0", "1.0.0"), "1.0.0")

    def test_numbers_count_up_per_version(self) -> None:
        tags = ["v0.16.1", "v0.17.0-dev.2", "v0.17.0-dev.10", "v0.18.0-dev.40", "v0.17.0-dev.x"]
        self.assertEqual(dev_release.next_dev_version("0.17.0", tags), "0.17.0-dev.11")
        self.assertEqual(dev_release.next_dev_version("1.0.0", tags), "1.0.0-dev.1")


class Due(unittest.TestCase):
    NOW = dt.datetime(2026, 12, 22, 9, 0, tzinfo=dt.timezone.utc)

    def test_third_nightly_is_due_even_when_it_starts_early(self) -> None:
        dev_release.require_due([release("v0.17.0-dev.1", "2026-12-19T15:00:00Z")], self.NOW)
        with self.assertRaises(dev_release.Skip):
            dev_release.require_due([release("v0.17.0-dev.1", "2026-12-20T06:00:00Z")], self.NOW)

    def test_stable_releases_and_drafts_do_not_reset_the_interval(self) -> None:
        dev_release.require_due([release("v0.17.0", "2026-12-22T06:00:00Z", prerelease=False),
                                 release("v0.17.0-dev.9", None, draft=True)], self.NOW)

    def test_only_dev_prereleases_can_be_pruned(self) -> None:
        listed = [release("v0.17.0", "2026-12-22T00:00:00Z", prerelease=False),
                  release("v0.17.0-dev.1", "2026-12-01T00:00:00Z"),
                  release("v0.17.0-rc.1", "2026-12-02T00:00:00Z"),
                  release("v0.17.0-dev.2", "2026-12-05T00:00:00Z")]
        self.assertEqual([r["tag_name"] for r in dev_release.dev_releases(listed)],
                         ["v0.17.0-dev.2", "v0.17.0-dev.1"])


class Changes(unittest.TestCase):
    def test_only_shipped_files_count(self) -> None:
        manifest = "# comment\nthird_party/llhttp/llhttp.c|runtime/llhttp.c\n"
        paths = ["docs/oni.md", ".github/workflows/ci.yml", "tests/hello.fk", "std/json.fk",
                 "third_party/llhttp/llhttp.c", "third_party/llhttp/README.md"]
        self.assertEqual(dev_release.shipped_changes(paths, manifest), ["std/json.fk", "third_party/llhttp/llhttp.c"])


class Notes(unittest.TestCase):
    def test_notes_pin_the_tag_and_list_fragments(self) -> None:
        fragment = changelog.Fragment(path=Path("x.md"), category="std", body="Folder [watching](docs/oni.md).")
        text = dev_release.render_notes("0.17.0-dev.3", "abc", "v0.17.0-dev.2", [fragment])
        self.assertIn("FREAK_RELEASE_TAG=v0.17.0-dev.3", text)
        self.assertIn("compare/v0.17.0-dev.2...v0.17.0-dev.3", text)
        self.assertIn("### Standard library\n\n- Folder [watching]"
                      "(https://github.com/FREAK-lang-dev/Freak-lang/blob/v0.17.0-dev.3/docs/oni.md).", text)


class Promotion(unittest.TestCase):
    def test_release_prep_is_allowed(self) -> None:
        self.assertEqual(dev_release.promotion_problems({
            "VERSION": ["0.16.1", "0.17.0"],
            "docs/releases/v0.17.0.md": ["# FREAK 0.17.0"],
            "src/compiler/v3/globals.fk": ['pilot FREAK_VERSION = "0.16.1"', 'pilot FREAK_VERSION = "0.17.0"',
                                           'pilot FREAK_BUILD_VERSION = "0.17.1-dev"'],
            "src/cli/version.fk": ['pilot CLI_CODENAME = "Afterburner"'],
        }), [])

    def test_code_changes_are_not(self) -> None:
        self.assertEqual(dev_release.promotion_problems({
            "std/json.fk": ["x"], "src/cli/version.fk": ["    give back 1"], "VERSION.bak": ["1"],
        }), ["std/json.fk", "src/cli/version.fk:     give back 1", "VERSION.bak"])

    def test_version_lines_still_exist(self) -> None:
        # If one is renamed, check-promotion would refuse every release.
        for path, names in {"src/compiler/v3/globals.fk": 3, "src/cli/version.fk": 1}.items():
            lines = (ROOT / path).read_text(encoding="utf-8").splitlines()
            self.assertEqual(sum(bool(dev_release.PROMOTION_LINES[path].match(line)) for line in lines), names, path)


class Wiring(unittest.TestCase):
    def test_nightly_workflows_match(self) -> None:
        names = {re.search(r"^name: (.*)$", (WORKFLOWS / w).read_text(encoding="utf-8"), re.M).group(1)
                 for w in dev_release.NIGHTLY_WORKFLOWS}
        self.assertEqual(names, {"CI", "V4 CI"})
        # Dev releases wait for these two. The report also covers the nightly
        # build with the previous V4, which doesn't hold a dev release back.
        for workflow, listed in (("dev-release.yml", '"CI", "V4 CI"'),
                                 ("nightly-report.yml", '"CI", "V4 CI", "V4 from the previous V4"')):
            self.assertIn(f"workflows: [{listed}]", (WORKFLOWS / workflow).read_text(encoding="utf-8"))
        self.assertRegex((WORKFLOWS / "v4-previous.yml").read_text(encoding="utf-8"),
                         r"(?m)^name: V4 from the previous V4$")

    def test_cli_shows_the_stamped_version(self) -> None:
        prefix = "prerelease-v"
        self.assertIn(f"build_id: {prefix}${{{{", (WORKFLOWS / "dev-release.yml").read_text(encoding="utf-8"))
        shown = re.search(r'starts_with\("prerelease-v"\) \{ give back FREAK_V35_BUILD_ID\.substring\((\d+), '
                          r'FREAK_V35_BUILD_ID\.length\(\) - (\d+)\)',
                          (ROOT / "src/cli/version.fk").read_text(encoding="utf-8"))
        self.assertEqual(shown.groups(), (str(len(prefix)),) * 2)


if __name__ == "__main__":
    unittest.main()
