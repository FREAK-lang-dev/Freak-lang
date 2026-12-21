"""build_v4.py --incremental: the LLVM module may arrive with CRLF lines.

On Windows the compiler's stdout is text, so every line of the emitted
module ends in CRLF and a body's closing brace reads "}\\r". The splitter
must read that module exactly like the LF one; before this test it fell
back with "unterminated LLVM definition" on every Windows build.
"""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "compiler" / "v4" / "tools"))

import v4_incremental  # noqa: E402

MODULE = "\n".join([
    "target triple = \"x86_64-pc-windows-msvc\"",
    "@counter = internal global i64 0",
    "define i64 @helper(i64 %x) {",
    "entry:",
    "  ret i64 %x",
    "}",
    "define i32 @main() {",
    "entry:",
    "  %v = call i64 @helper(i64 1)",
    "  ret i32 0",
    "}",
    "",
])
# The entry module owns main, the second module owns helper.
BODIES = {"@main": (0, "task"), "@helper": (1, "task")}


class IncrementalCrlfModuleTests(unittest.TestCase):
    def parts(self, text: str) -> dict[int, tuple[str, str]]:
        splitter = v4_incremental.Splitter(text, BODIES, 0)
        return {module: splitter.part(module) for module in (0, 1)}

    def test_crlf_module_splits_like_lf(self) -> None:
        crlf = MODULE.replace("\n", "\r\n")
        self.assertIn("}\r\n", crlf)
        self.assertEqual(self.parts(crlf), self.parts(MODULE))

    def test_parts_declare_the_other_module(self) -> None:
        parts = self.parts(MODULE.replace("\n", "\r\n"))
        self.assertIn("declare i64 @helper(i64 %x)", parts[0][0])
        self.assertIn("define hidden i64 @helper", parts[1][0])
        self.assertNotIn("\r", parts[0][0] + parts[1][0])


if __name__ == "__main__":
    unittest.main()
