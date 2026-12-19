"""Self-tests for the V4 parity runner (no compiler needed)."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_parity  # noqa: E402


def manifest() -> dict:
    return json.loads(run_parity.MANIFEST.read_text(encoding="utf-8"))


def with_listed_failure(document: dict) -> str:
    """List one valid failure, so manifest tests don't depend on the live
    manifest listing any (every lane can be green)."""
    ident = "suite/01_hello"
    document["expected_failures"][ident] = {"lane": "std", "row": "a row", "kind": "k"}
    return ident


def programs_with(document: dict) -> dict[str, run_parity.Program]:
    loaded = run_parity.load_manifest(run_parity.discover_corpora(), document)
    return {p.ident: p for p in loaded}


class CorpusTests(unittest.TestCase):
    def test_every_corpus_is_discovered_with_expectations(self):
        programs = run_parity.discover_corpora()
        corpora = {p.corpus for p in programs}
        self.assertEqual(corpora, set(run_parity.CORPORA))
        for p in programs:
            self.assertTrue(p.stdout, p.ident)
        golden = json.loads((run_parity.GOLDEN_ROOT / "cases.json").read_text(encoding="utf-8"))
        self.assertEqual(sum(p.corpus == "golden" for p in programs), len(golden["cases"]))
        suite = [*run_parity.SUITE_ROOT.glob("[0-9]*.fk"), *run_parity.SUITE_ROOT.glob("test_*.fk")]
        self.assertEqual(sum(p.corpus == "suite" for p in programs), len(suite))
        bench = list(run_parity.BENCH_ROOT.glob("*.fk"))
        self.assertTrue(bench)
        self.assertEqual(sum(p.corpus == "bench" for p in programs), len(bench))

    def test_checked_in_manifest_loads_and_names_live_rows(self):
        loaded = programs_with(manifest())
        checklist = run_parity.CHECKLIST.read_text(encoding="utf-8")
        self.assertEqual(run_parity.stale_rows(list(loaded.values()), checklist), [])
        self.assertEqual(loaded["suite/test_eventually"].oracle, "V3.5 (parity.json)")


class ManifestTests(unittest.TestCase):
    def test_unknown_program_is_rejected(self):
        document = manifest()
        document["expected_failures"]["suite/no_such_program"] = {"lane": "std", "row": "x", "kind": "y"}
        with self.assertRaises(run_parity.ManifestError):
            programs_with(document)

    def test_lane_is_a_closed_set(self):
        document = manifest()
        ident = with_listed_failure(document)
        document["expected_failures"][ident]["lane"] = "someone"
        with self.assertRaises(run_parity.ManifestError):
            programs_with(document)

    def test_entry_needs_row_lane_and_kind(self):
        document = manifest()
        ident = with_listed_failure(document)
        del document["expected_failures"][ident]["kind"]
        with self.assertRaises(run_parity.ManifestError):
            programs_with(document)

    def test_v35_rejected_program_cannot_be_an_expected_failure(self):
        document = manifest()
        ident = next(iter(document["v35_rejected"]))
        document["expected_failures"][ident] = {"lane": "surface", "row": "x", "kind": "y"}
        with self.assertRaises(run_parity.ManifestError):
            programs_with(document)

    def test_oracle_override_identical_to_recorded_expectation_is_rejected(self):
        document = manifest()
        recorded = {p.ident: p.stdout for p in run_parity.discover_corpora()}
        document["v35_oracle"]["suite/01_hello"] = {"stdout": recorded["suite/01_hello"], "reason": "r"}
        with self.assertRaises(run_parity.ManifestError):
            programs_with(document)

    def test_stale_row_text_is_reported(self):
        document = copy.deepcopy(manifest())
        # Build the stale entry here: the live manifest may list no failure
        # that names a checklist row (every lane can be green).
        ident = "suite/01_hello"
        document["expected_failures"][ident] = {"lane": "std", "row": "a row nobody wrote", "kind": "k"}
        loaded = programs_with(document)
        stale = run_parity.stale_rows(list(loaded.values()), run_parity.CHECKLIST.read_text(encoding="utf-8"))
        self.assertEqual(len(stale), 1)
        self.assertIn(ident, stale[0])


class JudgeTests(unittest.TestCase):
    def program(self, **kwargs) -> run_parity.Program:
        base = dict(ident="suite/x", corpus="suite", path=Path("x.fk"), stdout=["a", "b"], oracle="test")
        base.update(kwargs)
        return run_parity.Program(**base)

    def test_listed_failure_that_passes_is_xpass(self):
        p = self.program(expected_failure={"lane": "std", "row": "r", "kind": "k"})
        self.assertEqual(run_parity.judge_status(p, None), "xpass")
        self.assertEqual(run_parity.judge_status(p, "mir: x"), "xfail")

    def test_unlisted_failure_fails(self):
        p = self.program()
        self.assertEqual(run_parity.judge_status(p, "mir: x"), "fail")
        self.assertEqual(run_parity.judge_status(p, None), "pass")

    def test_v35_rejected_never_gates(self):
        p = self.program(v35_rejected="reason")
        self.assertEqual(run_parity.judge_status(p, None), "v3-rejected")
        self.assertEqual(run_parity.judge_status(p, "mir: x"), "v3-rejected")

    def test_run_comparison(self):
        p = self.program()
        self.assertIsNone(run_parity.compare_run(p, 0, "a\nb\n", ""))
        self.assertIsNone(run_parity.compare_run(p, 0, "a\nb", ""))
        self.assertEqual(run_parity.compare_run(p, 1, "a\nb\n", "")[0], "exit 1")
        self.assertEqual(run_parity.compare_run(p, 0, "a\nb\n", "boom")[0], "stderr output")
        self.assertEqual(run_parity.compare_run(p, 0, "a\nc\n", "")[0], "stdout differs at line 2")
        self.assertEqual(run_parity.compare_run(p, 0, "a\n", "")[0], "stdout differs at line 2")
        self.assertEqual(run_parity.compare_run(p, 0, "", "")[0], "stdout differs at line 1")
        self.assertEqual(run_parity.compare_run(p, 0, "a\nb\nc\n", "")[0], "stdout differs at line 3")

    def test_compile_classification(self):
        compiled = run_parity.run_safety.parse_compiler_output(
            "v4-build-stage=lex diagnostics=0\nv4-build-stage=mir diagnostics=1\n"
            "2|0@4:9|unknown task: std_abs|no task called std_abs\nv4-aborted-after=mir\n")
        self.assertEqual(run_parity.classify_compile(compiled), "mir: unknown task: std_abs")
        clean = run_parity.run_safety.parse_compiler_output("v4-build-stage=codegen diagnostics=0\n@@V4-MODULE\n; m\n")
        self.assertIsNone(run_parity.classify_compile(clean))
        empty = run_parity.run_safety.parse_compiler_output("v4-build-stage=codegen diagnostics=0\n")
        self.assertEqual(run_parity.classify_compile(empty), "no module emitted")

    def test_module_followed_by_nonzero_exit_is_a_crash(self):
        compiled = run_parity.run_safety.parse_compiler_output(
            "v4-build-stage=codegen diagnostics=0\n@@V4-MODULE\n; m\n")
        self.assertIsNotNone(compiled.module)
        run_parity.record_compiler_exit(compiled, 139, "free(): double free detected\n")
        self.assertEqual(run_parity.classify_compile(compiled), "compiler crash(exit=139)")
        self.assertIn("double free", compiled.raw)
        ok = run_parity.run_safety.parse_compiler_output(
            "v4-build-stage=codegen diagnostics=0\n@@V4-MODULE\n; m\n")
        run_parity.record_compiler_exit(ok, 0, "")
        self.assertIsNone(run_parity.classify_compile(ok))


class RuntimeCacheTests(unittest.TestCase):
    def test_included_file_change_invalidates_cached_objects(self):
        import os
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "runtime"
            root.mkdir()
            (root / "rt.c").write_text('#include "impl.inc"\n')
            inc = root / "impl.inc"
            inc.write_text("int f(void) { return 1; }\n")
            obj = Path(tmp) / "rt.o"
            obj.write_text("object")
            os.utime(root / "rt.c", (100, 100))
            os.utime(inc, (100, 100))
            os.utime(obj, (200, 200))
            self.assertFalse(run_parity.object_is_stale(obj, run_parity.runtime_tree_mtime(root)))
            os.utime(inc, (300, 300))
            self.assertTrue(run_parity.object_is_stale(obj, run_parity.runtime_tree_mtime(root)))
            self.assertTrue(run_parity.object_is_stale(Path(tmp) / "missing.o", 0.0))


if __name__ == "__main__":
    unittest.main()
