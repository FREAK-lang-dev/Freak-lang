"""std::tls units link only into modules that declare a freak_tls_* symbol."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from freakc.v4_native_runtime import RUNTIME_INVENTORY, TLS_SOURCE_NAMES, module_needs_tls  # noqa: E402


class TlsDetection(unittest.TestCase):
    def test_declared_tls_symbol_needs_the_units(self):
        module = "declare ccc i64 @freak_tls_live_sessions()\ndefine i64 @main() {\n  ret i64 0\n}\n"
        self.assertTrue(module_needs_tls(module))

    def test_marker_in_a_string_constant_does_not(self):
        module = '@.str.0 = private constant [12 x i8] c"@freak_tls_x"\ndefine i64 @main() {\n  ret i64 0\n}\n'
        self.assertFalse(module_needs_tls(module))

    def test_own_definition_named_like_tls_does_not(self):
        module = "define i64 @freak_tls_mine() {\n  ret i64 0\n}\n"
        self.assertFalse(module_needs_tls(module))

    def test_tls_sources_come_from_the_manifest(self):
        self.assertEqual(TLS_SOURCE_NAMES, ("freak_tls.c", "freak_tls_core.c", "freak_tls_extra.c"))
        roles = {role for role, _ in RUNTIME_INVENTORY}
        self.assertIn("tls_file", roles)


if __name__ == "__main__":
    unittest.main()
