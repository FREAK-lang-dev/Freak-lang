"""Word byte reads used by V4's single-character search."""
from pathlib import Path
import unittest

from freakc.__main__ import transpile


class WordByteAtTests(unittest.TestCase):
    def test_integer_read(self):
        source = """task read(s: word, i: int) -> int {
    pilot value = s.byte_at(i)
    give back value
}
"""
        code, diagnostics, _ = transpile(source, Path("read.fk"))
        self.assertEqual(diagnostics, [])
        self.assertIn("int64_t value = freak_word_byte_at(s, i);", code)

    def test_signature_errors_and_owned_word_boundary(self):
        for expr, message in (
            ("s.byte_at()", "expects 1 argument"),
            ('s.byte_at("bad")', "expects int, got word"),
            ("s.repeated(3)", "does not support owned Word"),
        ):
            with self.subTest(expr=expr):
                source = f"task read(s: word) -> int {{ give back {expr} }}\n"
                _, diagnostics, _ = transpile(source, Path("read.fk"))
                self.assertIn(message, "\n".join(diagnostics))
