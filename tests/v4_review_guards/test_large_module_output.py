"""build_v4.py builds programs whose LLVM module is larger than the default
output limit of a checked step (8 MB per stream)."""

from __future__ import annotations

from pathlib import Path
import stat
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "compiler" / "v4" / "tools"))

import build_v4  # noqa: E402

FILLER_LINE = "; " + "x" * 1021 + "\n"
FILLER_LINES = 12 * 1024  # 12 MB of module text


@unittest.skipIf(sys.platform == "win32", "the stand-in compiler is a script with a #! line")
class LargeModuleOutputTests(unittest.TestCase):
    def test_module_above_the_default_step_limit_is_returned_whole(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            compiler = Path(folder) / "compiler"
            compiler.write_text(
                f"#!{sys.executable}\nimport sys\n"
                "sys.stdout.write('v4-errors=0\\n@@V4-MODULE\\ndefine i64 @one() {\\n  ret i64 1\\n}\\n')\n"
                f"sys.stdout.write({FILLER_LINE!r} * {FILLER_LINES})\n", encoding="utf-8")
            compiler.chmod(compiler.stat().st_mode | stat.S_IXUSR)
            source = Path(folder) / "main.fk"
            source.write_text("task main() {\n}\n", encoding="utf-8")
            module = build_v4.emit_module(compiler, source, "x86_64-unknown-linux-gnu")
        self.assertEqual(module.count(FILLER_LINE), FILLER_LINES)


if __name__ == "__main__":
    unittest.main()
