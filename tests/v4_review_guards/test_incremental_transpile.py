"""Regression tests for incremental base-crate transpilation in freakc."""

from __future__ import annotations

from pathlib import Path
import unittest

from freakc.__main__ import prepare_incremental_base, transpile, transpile_extension


BASE_SOURCE = """
pilot base_offset = 10

task base_add(x: int) -> int {
    give back x + base_offset
}
"""


class IncrementalTranspileTests(unittest.TestCase):
    def test_compare_array_word_without_integer_conversion(self) -> None:
        source = """
task matches(names: int, name: word) -> bool {
    give back array_get(names, 0) == name
}
"""
        full, diagnostics, _ = transpile(source, Path("find.fk"))
        self.assertEqual(diagnostics, [])
        base = prepare_incremental_base(source, Path("find.fk"))
        assert full is not None and base is not None
        for generated in (full, base.emit_result.impl_c):
            self.assertIn("freak_word_eq(freak_array_get(", generated)

    def test_array_get_task_signature_precedes_runtime_fallback(self) -> None:
        source = """
task array_get(a: int, b: int) -> int { give back a + b }
task matches(name: word) -> bool { give back array_get(1, 2) == name }
"""
        full, diagnostics, _ = transpile(source, Path("task.fk"))
        self.assertEqual(diagnostics, [])
        assert full is not None
        self.assertIn("freak_word_eq(freak_word_from_int(freak_array_get(", full)

    def test_prepare_and_extend_happy_path_and_global_init(self) -> None:
        base = prepare_incremental_base(BASE_SOURCE, Path("base.fk"))
        self.assertIsNotNone(base)
        assert base is not None
        self.assertIn("void __freak_base_init_globals(void);", base.emit_result.header_c)
        self.assertIn("freak_base_add", base.emit_result.header_c)

        ext_source = """
pilot ext_bonus = 5
task main() -> void {
    say base_add(ext_bonus)
}
"""
        result = transpile_extension(base, ext_source, Path("ext.fk"), "base.h")
        self.assertIsNotNone(result)
        assert result is not None
        ext_c, diagnostics, uses_ui = result
        self.assertIsNotNone(ext_c)
        assert ext_c is not None
        self.assertEqual(diagnostics, [])
        self.assertFalse(uses_ui)
        self.assertIn('#include "base.h"', ext_c)
        self.assertIn("__freak_base_init_globals();", ext_c)
        self.assertIn("freak_base_add", ext_c)

    def test_user_task_named_base_init_globals_does_not_collide(self) -> None:
        base = prepare_incremental_base(
            "task base_init_globals() -> int { give back 7 }\n", Path("base.fk")
        )
        self.assertIsNotNone(base)
        assert base is not None
        self.assertIn("int64_t freak_base_init_globals(void);", base.emit_result.header_c)
        self.assertIn("void __freak_base_init_globals(void);", base.emit_result.header_c)

    def test_base_calling_undeclared_extension_helper_falls_back_to_none(self) -> None:
        base = prepare_incremental_base(
            "task bridge() -> word { give back helper() }\n", Path("base.fk")
        )
        self.assertIsNone(base)

    def test_redeclaration_in_extension_falls_back_to_none(self) -> None:
        base = prepare_incremental_base(BASE_SOURCE, Path("base.fk"))
        self.assertIsNotNone(base)
        assert base is not None

        conflicting = """
task base_add(x: int) -> int {
    give back x
}
task main() -> void {
    say base_add(1)
}
"""
        self.assertIsNone(transpile_extension(base, conflicting, Path("ext.fk"), "base.h"))

    def test_extension_with_use_or_ui_falls_back_to_none(self) -> None:
        base = prepare_incremental_base(BASE_SOURCE, Path("base.fk"))
        self.assertIsNotNone(base)
        assert base is not None

        with_resolved_use = "use std::ui::{Window}\ntask main() -> void { say 1 }\n"
        self.assertIsNone(transpile_extension(base, with_resolved_use, Path("ext.fk"), "base.h"))
        with_unresolved_use = "use std::math::{sqrt}\ntask main() -> void { say 1 }\n"
        self.assertIsNone(transpile_extension(base, with_unresolved_use, Path("ext.fk"), "base.h"))
        with_ui = "task main() -> void { ui::quit() }\n"
        self.assertIsNone(transpile_extension(base, with_ui, Path("ext.fk"), "base.h"))

    def test_base_with_main_falls_back_to_none(self) -> None:
        self.assertIsNone(prepare_incremental_base("task main() -> void { say 1 }\n", Path("base.fk")))


if __name__ == "__main__":
    unittest.main()
