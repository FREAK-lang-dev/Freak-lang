"""`freak audit-trust` lists V4 source the Python parser cannot read."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from freakc import trust_audit

BINDINGS = '''extern [C] {
    task abs(value: std::ffi::c_int) -> std::ffi::c_int
    @link_name("labs")
    task long_abs(value: std::ffi::c_long) -> std::ffi::c_long
}
extern task srand(seed: int) -> void
'''

PROGRAM = '''-- abs(1) in a comment, trust me "too" { }
task main() -> int {
    say "abs(2) as text, {abs(0 - 3)} as code"
    trust me "abs reads { no memory" on my honor as .pilot {
        pilot n = abs(0 - 4) & 7
        if n > 1 { say 5 |> long_abs }
    }
    trust me "seeds a generator" { srand(7) }
    srand(8)
    fleet.abs(9)
    give back 0
}
'''

OWN = 'task abs(n: int) -> int { give back n }\ntask twice() -> int { give back abs(2) }\n'


class TrustAudit(unittest.TestCase):
    def setUp(self) -> None:
        self.files = {entry.file: entry for entry in trust_audit.audit(
            {"bindings.fk": BINDINGS, "main.fk": PROGRAM, "own.fk": OWN})}

    def test_blocks_carry_honor_reason_and_calls(self) -> None:
        blocks = self.files["main.fk"].blocks
        self.assertEqual([(b.line, b.honor_level, b.reason) for b in blocks],
                         [(4, "pilot", "abs reads { no memory"), (8, "cadet", "seeds a generator")])
        self.assertEqual([[(c.line, c.name) for c in b.calls] for b in blocks],
                         [[(5, "abs"), (6, "long_abs")], [(8, "srand")]])

    def test_calls_outside_every_block_are_named(self) -> None:
        self.assertEqual([(c.line, c.name) for c in self.files["main.fk"].bare_calls], [(3, "abs"), (9, "srand")])

    def test_declarations_and_own_tasks_are_not_calls_to_c(self) -> None:
        self.assertEqual(self.files["bindings.fk"].bare_calls, [])
        self.assertEqual(self.files["own.fk"].bare_calls, [])


if __name__ == "__main__":
    unittest.main()
