"""Unit tests for tools/changelog.py (no network, no git)."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import changelog  # noqa: E402


def write(directory: Path, name: str, text: str) -> Path:
    path = directory / name
    path.write_text(text, encoding="utf-8")
    return path


class FragmentTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_parses_header_and_body(self):
        frag = changelog.parse_fragment(write(self.dir, "a.md", (
            "category: std\npr: 297\nissues: 193, freak-editors#4\n"
            "compat: `x` changed.\nperf: 400x at 20k items ([bench](https://example.invalid))\n"
            "---\nFaster sorts.\n")))
        self.assertEqual(frag.errors, [])
        self.assertEqual((frag.category, frag.pr), ("std", 297))
        self.assertEqual(frag.issues, ["#193", "freak-editors#4"])
        self.assertEqual(frag.body, "Faster sorts.")

    def test_rejects_bad_fragments(self):
        cases = {
            "no-sep.md": "category: std\nFaster.\n",
            "bad-cat.md": "category: misc\n---\nX.\n",
            "compat-cat.md": "category: compat\n---\nX.\n",
            "empty.md": "category: std\n---\n\n",
            "perf.md": "category: perf\nperf: 2x faster\n---\nX.\n",
            "key.md": "category: std\nauthor: me\n---\nX.\n",
        }
        for name, text in cases.items():
            with self.subTest(name=name):
                self.assertTrue(changelog.parse_fragment(write(self.dir, name, text)).errors)

    def test_render_orders_sections_omits_empty_and_copies_compat(self):
        frags = [
            changelog.parse_fragment(write(self.dir, "b.md", "category: fixes\npr: 2\n---\nFixed b.\n")),
            changelog.parse_fragment(write(self.dir, "a.md",
                                           "category: language\npr: 1\ncompat: Rename x.\n---\nNew a.\n")),
        ]
        text = changelog.render_section("9.9.9", frags, "Test", "2026-01-01", "docs/releases/v9.9.9.md")
        self.assertTrue(text.startswith('## 9.9.9 "Test"\n'))
        lang, fixes, compat = (text.index("### Language and syntax"), text.index("### Bug fixes"),
                               text.index("### Compatibility and migration"))
        self.assertLess(lang, fixes)
        self.assertLess(fixes, compat)
        self.assertNotIn("### Runtime", text)
        self.assertIn("- Rename x. ([#1](https://github.com/FREAK-lang-dev/Freak-lang/pull/1))", text)

    def test_insert_section_goes_above_previous_release(self):
        base = "# Changelog\n\nIntro.\n\n## 0.16.0\n\nOld.\n"
        out = changelog.insert_section(base, "## 0.16.1\n\nNew.\n", "0.16.1")
        self.assertLess(out.index("## 0.16.1"), out.index("## 0.16.0"))
        with self.assertRaises(SystemExit):
            changelog.insert_section(out, "## 0.16.1\n", "0.16.1")

    def test_needs_fragment_paths(self):
        self.assertEqual(changelog.needs_fragment([".github/workflows/ci.yml", "tests/x.py"]), [])
        self.assertEqual(changelog.needs_fragment(["std/json.fk", "docs/a.md"]), ["std/json.fk"])
        # Shipped V4 preview tooling (CLI manifest, preview launcher) needs a fragment too.
        shipped = ["src/compiler/v4/tools/preview_protocol.fk", "src/compiler/v4/tools/preview_launcher.fk"]
        self.assertEqual(changelog.needs_fragment(shipped), shipped)

    def test_audit_aborts_on_unknown_refs(self):
        with self.assertRaises(SystemExit):
            changelog.merged_prs_in_range("no-such-ref-for-audit", "HEAD")
        with self.assertRaises(SystemExit):
            changelog._is_ancestor("0" * 40, "HEAD")

    def test_only_fragment_files_count_as_fragments(self):
        self.assertTrue(changelog.is_fragment_path("changelog.d/bitwise.md"))
        for path in ("changelog.d/README.md", "changelog.d/next.toml", "changelog.d/old/x.md", "docs/x.md"):
            with self.subTest(path=path):
                self.assertFalse(changelog.is_fragment_path(path))

    def test_audit_ignores_planning_files(self):
        prs = [{"number": 7, "title": "json", "labels": []}]
        saved = (changelog.merged_prs_in_range, changelog.pr_files)
        changelog.merged_prs_in_range = lambda base, head: prs
        changelog.pr_files = lambda number, include_removed=True: ["std/json.fk", "changelog.d/next.toml"]
        try:
            import io
            from contextlib import redirect_stdout
            buf = io.StringIO()
            with redirect_stdout(buf):
                changelog.main(["audit", "a", "b"])
            self.assertIn("#7\tjson", buf.getvalue())
        finally:
            changelog.merged_prs_in_range, changelog.pr_files = saved

    def test_infer_pr_uses_latest_addition_of_a_reused_slug(self):
        frag = changelog.Fragment(path=changelog.FRAGMENT_DIR / "reused.md")
        asked = []
        saved = (changelog._run, changelog._gh_json)
        changelog._run = lambda args: "newsha\noldsha\n"  # git log: newest first
        changelog._gh_json = lambda path: asked.append(path) or [{"number": 9, "merged_at": "x"}]
        try:
            self.assertEqual(changelog.infer_pr(frag), 9)
            self.assertIn("/commits/newsha/pulls", asked[0])
        finally:
            changelog._run, changelog._gh_json = saved

    def test_audit_reads_every_page(self):
        head = changelog._run(["git", "rev-parse", "HEAD"]).strip()
        pages = [[{"number": n, "merged_at": None}] * 100 for n in range(6)]
        pages.append([{"number": 77, "merged_at": "x", "merge_commit_sha": head}])
        pages.append([])
        saved = (changelog._gh_json, changelog._is_ancestor)
        changelog._gh_json = lambda path: pages[int(path.rsplit("page=", 1)[1]) - 1]
        changelog._is_ancestor = lambda sha, ref: ref == "HEAD"
        try:
            self.assertEqual([p["number"] for p in changelog.merged_prs_in_range(head, "HEAD")], [77])
        finally:
            changelog._gh_json, changelog._is_ancestor = saved

    def test_pr_files_reads_past_ten_pages_and_refuses_truncation(self):
        saved = changelog._gh_json
        pages = [[{"filename": f"docs/{n}.md"}] * 100 for n in range(10)] + [[{"filename": "std/json.fk"}]]
        changelog._gh_json = lambda path: pages[int(path.rsplit("page=", 1)[1]) - 1]
        try:
            self.assertEqual(changelog.pr_files(1)[-1], "std/json.fk")
            pages[:] = [[{"filename": "docs/x.md"}] * 100] * 31
            with self.assertRaises(SystemExit):
                changelog.pr_files(1)
        finally:
            changelog._gh_json = saved

    def test_check_only_warns_on_malformed_fragments(self):
        write(self.dir, "bad.md", "category: misc\n---\nX.\n")
        saved = changelog.FRAGMENT_DIR
        changelog.FRAGMENT_DIR = self.dir
        try:
            import io
            from contextlib import redirect_stdout
            buf = io.StringIO()
            with redirect_stdout(buf):
                self.assertEqual(changelog.main(["check"]), 0)
                self.assertEqual(changelog.main(["check", "--strict"]), 1)
            self.assertIn("::warning", buf.getvalue())
        finally:
            changelog.FRAGMENT_DIR = saved

    def test_deleted_fragment_does_not_count(self):
        changed = write(self.dir, "changed.txt", "std/json.fk\nchangelog.d/gone-for-good.md\n")
        saved = changelog.FRAGMENT_DIR
        changelog.FRAGMENT_DIR = self.dir  # no fragments to validate
        try:
            import io
            from contextlib import redirect_stdout
            buf = io.StringIO()
            with redirect_stdout(buf):
                self.assertEqual(changelog.main(["check", "--files", str(changed), "--strict"]), 1)
            self.assertIn("No changelog fragment", buf.getvalue())
        finally:
            changelog.FRAGMENT_DIR = saved
        saved = (changelog.merged_prs_in_range, changelog._gh_json)
        changelog.merged_prs_in_range = lambda base, head: [{"number": 8, "title": "rm", "labels": []}]
        changelog._gh_json = lambda path: [{"filename": "std/json.fk", "status": "modified"},
                                           {"filename": "changelog.d/x.md", "status": "removed"}]
        try:
            import io
            from contextlib import redirect_stdout
            buf = io.StringIO()
            with redirect_stdout(buf):
                changelog.main(["audit", "a", "b"])
            self.assertIn("#8\trm", buf.getvalue())
        finally:
            changelog.merged_prs_in_range, changelog._gh_json = saved


if __name__ == "__main__":
    unittest.main()
