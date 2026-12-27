"""build_v4.py --incremental: which modules the compiler may skip.

plan_reuse predicts from the previous build's manifest; it must never name a
module whose text, dependencies, object or build identity changed. The check
after the compile (Splitter.skipped_error) must refuse an object whose symbols
no longer match the program.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "compiler" / "v4" / "tools"))

import v4_incremental as units  # noqa: E402

IDENTITY = {"compiler": "c1", "root_mode": "strict"}
MODULE = """define ccc i64 @lib_one(i64 %a) {
entry:
  ret i64 1
}
define ccc i64 @user_two() {
entry:
  %r = call ccc i64 @lib_one(i64 1)
  ret i64 %r
}
"""
BODIES = {"@lib_one": (1, "task"), "@user_two": (0, "task")}


class ProgramFixture(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        root = Path(self.folder.name)
        self.cache, self.output = root / "cache", root / "program"
        self.user, self.lib = root / "user.fk", root / "lib.fk"
        self.user.write_text("use lib", encoding="utf-8")
        self.lib.write_text("task one", encoding="utf-8")
        texts = {str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in (self.user, self.lib)}
        lib, user = str(self.lib), str(self.user)
        self.keys = {lib: units.module_key(IDENTITY, lib, texts[lib], [], []),
                     user: units.module_key(IDENTITY, user, texts[user], [[lib, texts[lib]]], [])}
        self.record = {"identity": IDENTITY, "clean": True, "facts": "words", "tls": True, "ui": True, "modules": {
            lib: {"spelling": lib, "text": texts[lib], "key": self.keys[lib], "reaches": []},
            user: {"spelling": user, "text": texts[user], "key": self.keys[user], "reaches": [lib]}}}
        self.cache.mkdir()
        for key in self.keys.values():
            (self.cache / f"{key}{units.OBJECT_SUFFIX}").write_bytes(b"object")
            (self.cache / f"{key}.json").write_text("{}", encoding="utf-8")
        self.write()

    def write(self) -> None:
        path = units.manifest_file(self.cache, self.output)
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(self.record), encoding="utf-8")

    def plan(self, identity=None) -> units.Reuse:
        return units.plan_reuse(self.cache, self.output, identity or IDENTITY)


class ReusePlanTests(ProgramFixture):
    def test_nothing_changed_skips_everything(self) -> None:
        plan = self.plan()
        self.assertEqual(plan.keys, self.keys)
        self.assertTrue(plan.tls)
        self.assertTrue(plan.ui)
        self.assertEqual(plan.arguments(), [f"reuse={self.lib}", f"reuse={self.user}", "facts=words"])

    def test_modules_are_named_as_the_compiler_spelled_them(self) -> None:
        # The compiler compares reuse= with its own forward-slash path; on
        # Windows str(Path) has backslashes and would match no module.
        spelled = "C:/work/lib.fk"
        self.assertEqual(units.parse_units(f"v4-module id=0 origin=project start=0 end=1 path={spelled}\r\n")[0][0].spelling,
                         spelled)
        self.record["modules"][str(self.lib)]["spelling"] = spelled
        self.write()
        self.assertIn(f"reuse={spelled}", self.plan().arguments())

    def test_edit_keeps_only_modules_that_do_not_reach_it(self) -> None:
        self.user.write_text("use lib -- edited", encoding="utf-8")
        self.assertEqual(set(self.plan().keys), {str(self.lib)})
        self.user.write_text("use lib", encoding="utf-8")
        self.lib.write_text("task two", encoding="utf-8")
        self.assertEqual(self.plan().keys, {})
        self.assertEqual(self.plan().arguments(), [])

    def test_missing_file_object_or_record_is_not_skipped(self) -> None:
        (self.cache / f"{self.keys[str(self.lib)]}{units.OBJECT_SUFFIX}").unlink()
        self.assertEqual(set(self.plan().keys), {str(self.user)})
        self.lib.unlink()
        self.assertEqual(self.plan().keys, {})
        units.manifest_file(self.cache, self.output).write_text("[broken", encoding="utf-8")
        self.assertEqual(self.plan().keys, {})

    def test_other_identity_or_warnings_skip_nothing(self) -> None:
        self.assertEqual(self.plan({**IDENTITY, "compiler": "c2"}).keys, {})
        self.record["clean"] = False
        self.write()
        self.assertEqual(self.plan().keys, {})

    def test_edited_package_manifest_skips_nothing_that_uses_it(self) -> None:
        # value = "lib::one" -> "lib::two" binds another task, with every
        # .fk file and the module graph as they were.
        (self.lib.parent / units.MANIFEST_NAME).write_text('value = "lib::two"', encoding="utf-8")
        self.assertEqual(self.plan().keys, {})
        first = units.content_hash(self.lib, b"task one")
        (self.lib.parent / units.MANIFEST_NAME).write_text('value = "lib::one"', encoding="utf-8")
        self.assertNotEqual(units.content_hash(self.lib, b"task one"), first)


class BuildObjectsTests(ProgramFixture):
    """build_objects over the program of BODIES, its compiles stubbed."""

    def build(self, reuse=None, compiled_ns=None, scopes=()) -> units.Result:
        spans = [f"v4-module id={index} origin=project start=0 end={path.stat().st_size} path={path}"
                 for index, path in enumerate((self.user, self.lib))]
        bodies = [f"v4-unit-body module={module} kind={kind} symbol={name}" for name, (module, kind) in BODIES.items()]
        report = "\n".join([*spans, "v4-unit-edge 0 1", *(f"v4-unit-scope {row}" for row in scopes), *bodies, "v4-unit-facts words",
                            "v4-diagnostics lex=0 codegen=0"]) + "\n"

        def run(command, label):
            Path(command[-1]).write_bytes(b"object")
            return subprocess.CompletedProcess(command, 0, "", "")

        return units.build_objects(
            clang="clang", module_text=MODULE, compiler_output=report, cache=self.cache, identity=IDENTITY,
            output=self.output, opt=2, run=run, display=str, reuse=reuse,
            compiled_ns=time.time_ns() + units.FILE_CLOCK_SLACK_NS if compiled_ns is None else compiled_ns)

    def compiler_start(self) -> int:
        """A start late enough that the fixture's own files count as older."""
        time.sleep(2 * units.FILE_CLOCK_SLACK_NS / 1e9)
        return time.time_ns()

    def test_rebuild_reuses_every_object(self) -> None:
        self.assertEqual(self.build().compiled, 2)
        result = self.build(self.plan())
        self.assertEqual((result.compiled, result.reused), (0, 2))

    def test_file_written_after_the_compiler_started_is_not_cached(self) -> None:
        before = self.compiler_start()
        # Same length, so the module's span still fits.
        self.lib.write_text("task two", encoding="utf-8")
        os.utime(self.lib)
        with self.assertRaisesRegex(units.Fallback, "lib.fk changed during the build"):
            self.build(compiled_ns=before)

    @unittest.skipIf(sys.platform == "win32", "Windows has no change time")
    def test_change_time_catches_a_restored_mtime(self) -> None:
        before = self.compiler_start()
        os.utime(self.lib, ns=(1, 1))
        with self.assertRaisesRegex(units.Fallback, "lib.fk changed during the build"):
            self.build(compiled_ns=before)

    def test_object_lost_while_its_module_was_skipped_asks_for_a_full_compile(self) -> None:
        self.build()
        plan = self.plan()
        (self.cache / f"{plan.keys[str(self.lib)]}{units.OBJECT_SUFFIX}").unlink()
        with self.assertRaisesRegex(units.Skipped, "lib.fk left the cache"):
            self.build(plan)


    def test_name_scoped_by_another_module_recompiles_its_users(self) -> None:
        # The symbols may still fit: the entry's own global can take the plain
        # name that lib's object reads. The entry reaches lib, so it is the
        # first module named.
        self.build()
        with self.assertRaisesRegex(units.Skipped, "user.fk changed"):
            self.build(self.plan(), scopes=["1 lib__limit"])
        result = self.build(scopes=["1 lib__limit"])
        self.assertEqual(result.compiled, 2)
        self.assertIn("reason=interface", result.lines[1])
        # The next plan holds again, scoped name included.
        self.assertEqual(self.build(self.plan(), scopes=["1 lib__limit"]).reused, 2)


class EntityReferenceTests(unittest.TestCase):
    def test_self_strings_and_duplicate_uses_preserve_first_use_order(self) -> None:
        text = '@values = constant [5 x ptr] [ptr @"last one", ptr @z, ptr @values, ptr @z, ptr @a]'
        self.assertEqual(units.parse_module(text)[0].refs, ('@"last one"', "@z", "@a"))
        self.assertEqual(units.entity_refs('@buffer = constant [5 x i8] c"@fake"', "@buffer"), ())

    def test_wide_body_with_references_repeated_in_reverse(self) -> None:
        names = tuple(f"@callee{i}" for i in range(512))
        calls = "".join(f"  call void {name}()\n" for name in (*names, *reversed(names)))
        text = "define void @caller() {\n" + calls + "  ret void\n}\n"
        self.assertEqual(units.parse_module(text)[0].refs, names)


class SplitterOwnershipTests(unittest.TestCase):
    def test_module_queries_visit_the_report_once(self) -> None:
        class CountedBodies(dict):
            visits = 0

            def items(self):
                for item in super().items():
                    self.visits += 1
                    yield item

        bodies = CountedBodies(BODIES)
        splitter = units.Splitter(MODULE, bodies, 0)
        strong = {}
        for module in (0, 1):
            text, interface = splitter.part(module)
            self.assertTrue(text)
            self.assertEqual(splitter.skipped_error(module, interface, strong), "")
        self.assertEqual(strong, {"@lib_one": 1, "@user_two": 0})
        self.assertEqual(bodies.visits, len(bodies))

    def test_roots_and_first_missing_symbol_follow_report_order(self) -> None:
        bodies = {"@z": (7, "init"), "@other": (4, "task"),
                  "@generic": (7, "instance"), "@a": (7, "task")}
        text = "".join(f"define void {name}() {{\n  ret void\n}}\n"
                       for name in ("@a", "@generic", "@other", "@z", "@main"))
        text += "@counter = global i64 0\n"
        splitter = units.Splitter(text, bodies, 7)
        expected = ["@z", "@a", "@main", "@counter"]
        self.assertEqual(splitter.roots(7), expected)
        self.assertEqual(splitter.roots(4), ["@other"])
        self.assertEqual(splitter.roots(99), [])
        self.assertEqual(splitter.skipped_error(7, [], {}), "@z changed")
        self.assertEqual(splitter.skipped_error(7, ["define hidden void @z() {"], {}), "@a changed")
        # Work list mutation and entry extras must never alter owned names.
        self.assertEqual(splitter.part(7), (
            "define hidden void @a() {\n  ret void\n}\n"
            "define hidden void @z() {\n  ret void\n}\n"
            "define void @main() {\n  ret void\n}\n"
            "@counter = hidden global i64 0\n",
            ["define hidden void @a() {", "define hidden void @z() {", "define void @main() {"]))
        self.assertEqual(splitter.roots(7), expected)
        own = ["define hidden void @z() {", "define hidden void @a() {"]
        self.assertEqual(splitter.skipped_error(7, own, {}), "")

    def test_instance_still_requires_a_definition(self) -> None:
        with self.assertRaisesRegex(units.Fallback, "body @missing has no definition"):
            units.Splitter(MODULE, {"@missing": (0, "instance")}, 0)


class SkippedInterfaceTests(unittest.TestCase):
    def problem(self, module: int, interface: list[str], text: str = MODULE, strong=None) -> str:
        return units.Splitter(text, BODIES, 0).skipped_error(module, interface, {} if strong is None else strong)

    def test_unchanged_interface_fits(self) -> None:
        whole = units.Splitter(MODULE, BODIES, 0)
        for module in (0, 1):
            self.assertEqual(self.problem(module, whole.part(module)[1]), "")

    def test_changed_needed_symbol_is_refused(self) -> None:
        interface = units.Splitter(MODULE, BODIES, 0).part(0)[1]
        wider = MODULE.replace("@lib_one(i64 %a)", "@lib_one(i64 %a, i64 %b)")
        self.assertEqual(self.problem(0, interface, wider), "@lib_one changed")

    def test_changed_or_new_own_symbol_is_refused(self) -> None:
        interface = units.Splitter(MODULE, BODIES, 0).part(1)[1]
        self.assertEqual(self.problem(1, interface, MODULE.replace("i64 @lib_one(i64 %a)", "double @lib_one(i64 %a)")),
                         "@lib_one changed")
        self.assertEqual(self.problem(1, []), "@lib_one changed")

    def test_symbol_of_another_object_is_refused(self) -> None:
        interface = units.Splitter(MODULE, BODIES, 0).part(1)[1]
        self.assertEqual(self.problem(1, interface, strong={"@lib_one": 0}), "@lib_one is defined twice")


if __name__ == "__main__":
    unittest.main()
