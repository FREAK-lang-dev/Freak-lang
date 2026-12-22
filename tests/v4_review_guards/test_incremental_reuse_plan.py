"""build_v4.py --incremental: which modules the compiler may skip.

plan_reuse predicts from the previous build's manifest; it must never name a
module whose text, dependencies, object or build identity changed. The check
after the compile (Splitter.skipped_error) must refuse an object whose symbols
no longer match the program.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import tempfile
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


class ReusePlanTests(unittest.TestCase):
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
        self.keys = {lib: units.module_key(IDENTITY, lib, texts[lib], []),
                     user: units.module_key(IDENTITY, user, texts[user], [[lib, texts[lib]]])}
        self.record = {"identity": IDENTITY, "clean": True, "facts": "words", "tls": True, "modules": {
            lib: {"text": texts[lib], "key": self.keys[lib], "reaches": []},
            user: {"text": texts[user], "key": self.keys[user], "reaches": [lib]}}}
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

    def test_nothing_changed_skips_everything(self) -> None:
        plan = self.plan()
        self.assertEqual(plan.keys, self.keys)
        self.assertTrue(plan.tls)
        self.assertEqual(plan.arguments(), [f"reuse={self.lib}", f"reuse={self.user}", "facts=words"])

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
