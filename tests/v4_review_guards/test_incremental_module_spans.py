"""build_v4.py --incremental: a module row's span may count bytes or scalars.

A V3.5-built compiler measures module spans in bytes; the self-built stage 1
compiler measures them with V4 word length, which counts Unicode scalars.
Both must be read as "the file the compiler saw", and only a real change
of the file during the build may turn incremental reuse off.
"""

from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "compiler" / "v4" / "tools"))

import v4_incremental  # noqa: E402

# std/math.fk opens with an em dash: one scalar, three bytes.
SOURCE = "-- std \u2014 math\ntask one() -> int {\n    give back 1\n}\n"


class IncrementalModuleSpanTests(unittest.TestCase):
    def module(self, path: Path, span: int) -> v4_incremental.Module:
        return v4_incremental.Module(0, "std", 100, 100 + span, path, str(path))

    def test_byte_and_scalar_spans_both_match(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "math.fk"
            path.write_bytes(SOURCE.encode("utf-8"))
            byte_span = len(SOURCE.encode("utf-8"))
            scalar_span = len(SOURCE)
            self.assertEqual(byte_span, scalar_span + 2)
            first = v4_incremental.file_hash(self.module(path, byte_span))
            second = v4_incremental.file_hash(self.module(path, scalar_span))
            self.assertEqual(first, second)

    def test_changed_file_turns_reuse_off(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "math.fk"
            path.write_bytes(SOURCE.encode("utf-8"))
            with self.assertRaises(v4_incremental.Fallback):
                v4_incremental.file_hash(self.module(path, len(SOURCE) - 1))


if __name__ == "__main__":
    unittest.main()
