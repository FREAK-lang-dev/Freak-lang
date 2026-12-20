"""Process-free checks for the V4 -g gate's assembly label parser."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src/compiler/v4/tools"))
import check_v4  # noqa: E402

# What Clang writes for one quoted (generic instance) and one plain task:
# Mach-O keeps the `_` prefix inside the quotes of a quoted label.
DARWIN_ASSEMBLY = """\
\t.file\t1 "/w" "tactics.fk"
"_tactics::tactics_pick<int>":
\t.loc\t1 20 0
\t.loc\t1 21 5
_engage:
\t.loc\t1 24 0
"""
LINUX_ASSEMBLY = DARWIN_ASSEMBLY.replace('"_tactics', '"tactics').replace("_engage:", "engage:")


class DebugLinesLabelTests(unittest.TestCase):
    def test_darwin_quoted_label_drops_the_prefix_inside_the_quotes(self):
        self.assertEqual(check_v4.debug_lines_label_name('"_tactics::tactics_pick<int>"', True),
                         '"tactics::tactics_pick<int>"')

    def test_darwin_plain_label_drops_the_prefix(self):
        self.assertEqual(check_v4.debug_lines_label_name("_engage", True), "engage")

    def test_other_platforms_keep_the_label(self):
        for name in ('"_tactics::x"', "_engage", "engage"):
            self.assertEqual(check_v4.debug_lines_label_name(name, False), name)

    def test_darwin_and_linux_assembly_give_the_same_pinned_symbols(self):
        want = {'"tactics::tactics_pick<int>"': [("tactics.fk", 20), ("tactics.fk", 21)],
                "engage": [("tactics.fk", 24)]}
        self.assertEqual(check_v4.debug_lines_asm_locations(DARWIN_ASSEMBLY, darwin=True), want)
        self.assertEqual(check_v4.debug_lines_asm_locations(LINUX_ASSEMBLY, darwin=False), want)


if __name__ == "__main__":
    unittest.main()
