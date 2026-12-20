"""Compiler-free tests for the differential execution stage (run_execution.py)."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run_execution as rx  # noqa: E402

# Fingerprint of the checked-in generated corpus (execution.json seed 4,
# 48 programs). A generator change must update it deliberately, because it
# changes which programs CI compares.
GENERATED_CORPUS_SHA256 = "c00de783d6172a8eb3d290f688072c1a1e3c7fe17665feaffabc2276a105f63d"


def ran(code: int, out: str, err: str = "") -> rx.SideResult:
    return rx.SideResult(exit=code, stdout=out, stderr=err)


def refused(reason: str) -> rx.SideResult:
    return rx.SideResult(refused=reason)


def program(ident: str = "p", accepts=None, divergence=None, refusals=None) -> rx.Program:
    return rx.Program(ident, "held", b"", ident, accepts or {"v3": True, "v4": True},
                   divergence, refusals or {})


def base_manifest() -> dict:
    return {
        "schema": rx.SCHEMA,
        "generated": {"seed": 1, "count": 2, "reason": "test"},
        "expected_divergences": {},
        "expected_refusals": {},
    }


def corpus() -> dict[str, list[rx.Program]]:
    return {
        "held": [program("both"), program("v4-only", {"v3": False, "v4": True})],
        "generated": rx.generate_programs(1, 2),
    }


class GeneratorTests(unittest.TestCase):
    def test_deterministic_and_distinct(self):
        first = [p.source for p in rx.generate_programs(4, 8)]
        again = [p.source for p in rx.generate_programs(4, 8)]
        self.assertEqual(first, again)
        self.assertEqual(len(set(first)), len(first))
        self.assertNotEqual(rx.generate_program(4, 0), rx.generate_program(5, 0))

    def test_checked_in_corpus_fingerprint(self):
        manifest = json.loads(rx.MANIFEST.read_text(encoding="utf-8"))
        generated = manifest["generated"]
        self.assertEqual((generated["seed"], generated["count"]), (4, 48))
        digest = hashlib.sha256(b"".join(p.source for p in rx.generate_programs(4, 48))).hexdigest()
        self.assertEqual(digest, GENERATED_CORPUS_SHA256)

    def test_programs_use_the_common_subset(self):
        text = rx.generate_program(4, 3)
        self.assertIn("task main() -> int {", text)
        # No num literals (printing differs: docs/v4-migration.md section 4)
        # and no braces inside string literals (V1 interpolation).
        self.assertNotRegex(text, r"\d\.\d")
        for line in text.splitlines():
            if '"' in line:
                quoted = line.split('"')[1::2]
                self.assertFalse(any("{" in q or "}" in q for q in quoted), line)


class ManifestTests(unittest.TestCase):
    def load(self, manifest: dict):
        return rx.load_manifest(manifest, corpus())

    def test_real_manifest_loads(self):
        document = json.loads(rx.MANIFEST.read_text(encoding="utf-8"))
        _, programs = rx.load_manifest(document)
        idents = {p.ident for p in programs}
        self.assertIn("compatible-basic-task", idents)
        self.assertIn("probe-opaque-positive", idents)
        self.assertIn("generated-047", idents)
        for p in programs:
            if p.divergence:
                self.assertTrue(p.divergence["basis"].strip())

    def test_real_manifest_bases_name_live_rows(self):
        document = json.loads(rx.MANIFEST.read_text(encoding="utf-8"))
        _, programs = rx.load_manifest(document)
        self.assertEqual(rx.stale_bases(programs, rx.CHECKLIST.read_text(encoding="utf-8")), [])

    def test_attaches_entries(self):
        manifest = base_manifest()
        manifest["expected_divergences"]["both"] = {"basis": "bible 1", "streams": ["stdout"], "reason": "r"}
        manifest["expected_refusals"]["v4-only"] = {"v4": {"basis": "b", "contains": "mir", "reason": "r"}}
        _, programs = self.load(manifest)
        by = {p.ident: p for p in programs}
        self.assertEqual(by["both"].divergence["streams"], ["stdout"])
        self.assertEqual(by["v4-only"].refusals["v4"]["contains"], "mir")

    def rejects(self, mutate, needle: str):
        manifest = base_manifest()
        mutate(manifest)
        with self.assertRaises(rx.ManifestError) as caught:
            self.load(manifest)
        self.assertIn(needle, str(caught.exception))

    def test_rejections(self):
        self.rejects(lambda m: m.update(schema="x"), "schema")
        self.rejects(lambda m: m.update(extra=1), "keys differ")
        self.rejects(lambda m: m["generated"].update(count=0), "positive int count")
        self.rejects(lambda m: m["expected_divergences"].update(
            nobody={"basis": "b", "streams": ["exit"], "reason": "r"}), "does not hold")
        self.rejects(lambda m: m["expected_divergences"].update(
            both={"basis": " ", "streams": ["exit"], "reason": "r"}), "basis must name")
        self.rejects(lambda m: m["expected_divergences"].update(
            both={"basis": "b", "streams": ["timing"], "reason": "r"}), "streams")
        self.rejects(lambda m: m["expected_divergences"].update(
            both={"basis": "b", "streams": [], "reason": "r"}), "streams")
        self.rejects(lambda m: m["expected_divergences"].update(
            both={"basis": "b", "streams": ["exit"]}), "exactly basis")
        self.rejects(lambda m: m["expected_divergences"].update(
            **{"v4-only": {"basis": "b", "streams": ["exit"], "reason": "r"}}), "nothing runs on both")
        self.rejects(lambda m: m["expected_refusals"].update(
            **{"v4-only": {"v3": {"basis": "b", "contains": "c", "reason": "r"}}}), "already")
        self.rejects(lambda m: m["expected_refusals"].update(
            both={"v5": {"basis": "b", "contains": "c", "reason": "r"}}), "v3 and/or v4")
        self.rejects(lambda m: m["expected_refusals"].update(
            both={"v4": {"basis": "b", "contains": "", "reason": "r"}}), "non-empty")

        def both_lists(m):
            m["expected_divergences"]["both"] = {"basis": "b", "streams": ["exit"], "reason": "r"}
            m["expected_refusals"]["both"] = {"v4": {"basis": "b", "contains": "c", "reason": "r"}}
        self.rejects(both_lists, "both as a divergence and as a refusal")

    def test_duplicate_ids_rejected(self):
        programs = corpus()
        programs["probe"] = [program("both")]
        with self.assertRaises(rx.ManifestError):
            rx.load_manifest(base_manifest(), programs)

    def test_stale_row_basis(self):
        p = program(divergence={"basis": "row: gone row", "streams": ["exit"], "reason": "r"})
        self.assertEqual(len(rx.stale_bases([p], "some checklist")), 1)
        self.assertEqual(rx.stale_bases([p], "has the gone row in it"), [])
        q = program(divergence={"basis": "bible 4.1", "streams": ["exit"], "reason": "r"})
        self.assertEqual(rx.stale_bases([q], ""), [])

    def test_stale_document_section_basis(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "docs").mkdir()
            (root / "docs" / "guide.md").write_text("# Guide\n\n## 4. Printing\n", encoding="utf-8")
            live = program(divergence={"basis": "docs/guide.md section 4 (printing)",
                                       "streams": ["stdout"], "reason": "r"})
            self.assertEqual(rx.stale_bases([live], "", root), [])
            for basis in ("docs/guide.md section 5 (printing)", "docs/gone.md section 4"):
                gone = program(divergence={"basis": basis, "streams": ["stdout"], "reason": "r"})
                self.assertEqual(len(rx.stale_bases([gone], "", root)), 1, basis)


class V3BuilderTests(unittest.TestCase):
    def test_campaign_clang_reaches_the_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            clang = Path(tmp) / "clang-custom"
            clang.write_text("", encoding="utf-8")
            builder = rx.V3Builder(Path(tmp) / "freak", Path(tmp) / "work" / "cache", str(clang))
            self.assertEqual(builder.env["FREAK_CLANG"], str(clang))
            # The CLI does not create its cache parent; the builder does.
            self.assertTrue(Path(builder.env["XDG_CACHE_HOME"]).is_dir())

    @unittest.skipIf(sys.platform == "win32", "the stand-in CLI is a POSIX shell script")
    def test_crash_after_diagnostic_is_broken(self):
        # A V3.5 CLI that prints a diagnostic and then dies by a signal did not
        # refuse the program; the frontend-negative fixture must not pass.
        with tempfile.TemporaryDirectory() as tmp:
            cli = Path(tmp) / "freak"
            cli.write_text("#!/bin/sh\necho 'error: expected expression'\nkill -TERM $$\n", encoding="utf-8")
            cli.chmod(0o755)
            campaign = rx.Campaign(rx.V3Builder(cli, Path(tmp) / "cache", "clang"), None,
                                   Path(tmp) / "work", keep=False)
            p = program(accepts={"v3": False, "v4": False})
            v3 = campaign.side("v3", p)
            self.assertEqual(v3.refused, "")
            self.assertIn("ended abnormally", v3.broken)
            self.assertEqual(rx.judge(p, v3, refused("parse: x"))[0], "broken")
        self.assertTrue(rx.build_crashed(-15))
        self.assertFalse(rx.build_crashed(1))

    @unittest.skipIf(sys.platform == "win32", "the stand-in CLI is a POSIX shell script")
    def test_toolchain_failure_is_broken_not_refused(self):
        # A frontend-rejected program whose V3.5 build dies in Clang must not
        # pass as the expected rejection.
        with tempfile.TemporaryDirectory() as tmp:
            cli = Path(tmp) / "freak"
            cli.write_text("#!/bin/sh\necho '  MISSION FAILED -- clang compilation error'\n"
                           "echo '  BUILD FAILED'\nexit 1\n", encoding="utf-8")
            cli.chmod(0o755)
            builder = rx.V3Builder(cli, Path(tmp) / "cache", "clang")
            campaign = rx.Campaign(builder, None, Path(tmp) / "work", keep=False)
            p = program(accepts={"v3": False, "v4": False})
            v3 = campaign.side("v3", p)
            self.assertEqual(v3.refused, "")
            self.assertIn("MISSION FAILED", v3.broken)
            status, _, _ = rx.judge(p, v3, refused("parse: x"))
            self.assertEqual(status, "broken")


class StreamTests(unittest.TestCase):
    def test_invalid_utf8_bytes_stay_distinct(self):
        # Replacement decoding made b"\\xff" and b"\\xfe" (and a real U+FFFD)
        # compare equal; the campaign compares bytes losslessly.
        ff, fe = rx.stream_text(b"\xff\n"), rx.stream_text(b"\xfe\n")
        self.assertNotEqual(ff, fe)
        self.assertNotEqual(ff, rx.stream_text("\ufffd\n".encode("utf-8")))
        self.assertEqual(rx.stream_text("é\r\n".encode("utf-8")), "é\n")
        self.assertEqual(rx.judge(program(), ran(0, ff), ran(0, fe))[0], "mismatch")

    @unittest.skipIf(sys.platform == "win32", "the stand-in program is a POSIX shell script")
    def test_run_program_keeps_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            outs = []
            for byte in ("377", "376"):
                exe = Path(tmp) / f"p{byte}"
                exe.write_text(f"#!/bin/sh\nprintf '\\{byte}'\n", encoding="utf-8")
                exe.chmod(0o755)
                outs.append(rx.run_program(exe, Path(tmp)))
            self.assertNotEqual(outs[0].stdout, outs[1].stdout)
            self.assertEqual(rx.judge(program(), outs[0], outs[1])[0], "mismatch")


class JudgeTests(unittest.TestCase):
    def test_same(self):
        self.assertEqual(rx.judge(program(), ran(0, "a\n"), ran(0, "a\n"))[0], "same")

    def test_unlisted_difference_is_a_mismatch(self):
        status, note, streams = rx.judge(program(), ran(0, "a\n"), ran(1, "a\n", "boom"))
        self.assertEqual(status, "mismatch")
        self.assertEqual(streams, ("exit", "stderr"))

    def test_listed_divergence_only_covers_its_streams(self):
        listed = {"basis": "bible decision 2", "streams": ["stdout"], "reason": "r"}
        p = program(divergence=listed)
        self.assertEqual(rx.judge(p, ran(0, "5\n"), ran(0, "4\n"))[0], "divergence-expected")
        self.assertEqual(rx.judge(p, ran(0, "5\n"), ran(3, "4\n"))[0], "mismatch")
        self.assertEqual(rx.judge(p, ran(0, "4\n"), ran(0, "4\n"))[0], "stale")

    def test_stopped_runs_fail(self):
        # Both sides time out after printing different text: nothing finished,
        # so nothing may count as the same.
        v3 = rx.SideResult(stopped="timed out after 20 s")
        v4 = rx.SideResult(stopped="timed out after 20 s")
        status, note, _ = rx.judge(program(), v3, v4)
        self.assertEqual(status, "stopped")
        self.assertIn("v3 timed out", note)
        self.assertIn("stopped", rx.FAILING)
        # One side stopping fails too, even when a listed divergence covers
        # every stream.
        listed = {"basis": "bible decision 2", "streams": ["exit", "stdout", "stderr"], "reason": "r"}
        self.assertEqual(rx.judge(program(divergence=listed), ran(0, "a\n"), v4)[0], "stopped")
        # A V4-only fixture: V3 refuses as its frontend expects, V4 stops.
        p = program(accepts={"v3": False, "v4": True})
        self.assertEqual(rx.judge(p, refused("error: expected '(', found '<'"), v4)[0], "stopped")

    def test_build_failures_are_not_refusals(self):
        # A frontend-rejected program whose build is stopped or crashes must
        # not pass as the expected rejection.
        p = program(accepts={"v3": False, "v4": False})
        for v3, v4 in ((rx.SideResult(broken="build stopped: timed out after 120 s"), refused("parse: x")),
                       (refused("error: x"), rx.SideResult(broken="compiler crash (signal 11)"))):
            status, note, _ = rx.judge(p, v3, v4)
            self.assertEqual(status, "broken")
            self.assertIn("did not finish", note)
        self.assertIn("broken", rx.FAILING)
        self.assertTrue(rx.build_broken("v3", "build stopped: timed out"))
        self.assertTrue(rx.build_broken("v3", "build failed without an error line"))
        self.assertTrue(rx.build_broken("v4", "compiler crash (signal 11)"))
        self.assertTrue(rx.build_broken("v4", "link failed"))
        self.assertFalse(rx.build_broken("v3", "error: expected '{', found end of file"))
        self.assertFalse(rx.build_broken("v4", "parse: incomplete syntax node"))

    def test_refusal_the_frontend_expects(self):
        p = program(accepts={"v3": False, "v4": True})
        status, note, _ = rx.judge(p, refused("error: expected '(', found '<'"), ran(0, ""))
        self.assertEqual(status, "refused")
        self.assertIn("frontend expects", note)
        # A frontend-rejected side that builds is not silently accepted.
        self.assertEqual(rx.judge(p, ran(0, ""), ran(0, ""))[0], "refusal-unexpected")

    def test_listed_refusal(self):
        entry = {"basis": "bible 4.1", "contains": "borrowck: Meiya", "reason": "r"}
        p = program(refusals={"v4": entry})
        status, note, _ = rx.judge(p, ran(0, "x"), refused("borrowck: Meiya remembers the field"))
        self.assertEqual(status, "refused")
        self.assertIn("bible 4.1", note)
        self.assertEqual(rx.judge(p, ran(0, "x"), refused("mir: other"))[0], "refusal-unexpected")
        self.assertEqual(rx.judge(p, ran(0, "x"), ran(0, "x"))[0], "stale")

    def test_unlisted_refusal_fails(self):
        status, note, _ = rx.judge(program(), ran(0, ""), refused("codegen: native thing"))
        self.assertEqual(status, "refusal-unexpected")
        self.assertIn("codegen: native thing", note)
        self.assertEqual(rx.judge(program(), refused("type error: x"), ran(0, ""))[0], "refusal-unexpected")

    def test_refusal_table_groups_by_reason(self):
        outcomes = [
            rx.Outcome(program("a"), "refused", "", refused("r1"), ran(0, "")),
            rx.Outcome(program("b"), "refused", "", refused("r1"), refused("r2")),
        ]
        table = rx.refusal_table(outcomes)
        self.assertEqual(table[("v3", "r1")], ["a", "b"])
        self.assertEqual(table[("v4", "r2")], ["b"])


class V3OutputTests(unittest.TestCase):
    def test_first_error_line(self):
        output = ("  \u2713  Lexing (8ms)\n"
                  "\x1b[1;31mtype error\x1b[0m: cannot initialize int binding 'ANSWER' with bool (line 1)\n"
                  " --> program.fk:1:1\n"
                  "\x1b[1;31merror\x1b[0m: later\n")
        self.assertEqual(rx.v3_refusal_reason(output),
                         "type error: cannot initialize int binding 'ANSWER' with bool")
        self.assertEqual(rx.v3_refusal_reason("\x1b[1;31merror\x1b[0m: expected '(', found '<'\n"),
                         "error: expected '(', found '<'")
        self.assertEqual(rx.v3_refusal_reason(""), "build failed without an error line")
        # The general summary of a rejected program is not a reason by itself.
        self.assertEqual(rx.v3_refusal_reason("  \u2620 BUILD FAILED\n"), "build failed without an error line")

    def test_toolchain_failures_are_broken(self):
        # A Clang or payload failure wins over any error-looking line Clang
        # printed before it, and never reads as a program refusal.
        for banner in ("\x1b[1;31m  MISSION FAILED\x1b[0m -- clang compilation error",
                       "  LTO BUILD FAILED -- selected Clang/linker rejected thin LTO",
                       "  PAYLOAD RESOLUTION FAILED"):
            reason = rx.v3_refusal_reason("error: from clang\n" + banner + "\n  \u2620 BUILD FAILED\n")
            self.assertTrue(reason.startswith("build failed: "), reason)
            self.assertNotIn("\x1b", reason)
            self.assertTrue(rx.build_broken("v3", reason))


if __name__ == "__main__":
    unittest.main()
