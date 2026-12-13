"""Tests for the FREAK -> Kernel FREAK translator and the program generator.

They need no V4 compiler. The kcheck tests run only when
formal/rocq/extract/kcheck has been built (make -C formal/rocq kcheck).

    python -B -m unittest discover -s formal/rocq/diff -p "test_*.py" -v
"""
from __future__ import annotations

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import fk2kernel  # noqa: E402
import gen_programs  # noqa: E402

KCHECK = HERE.parent / "extract" / "kcheck"


def kcheck(sexp: str) -> str:
    with tempfile.NamedTemporaryFile("w", suffix=".sx", delete=False) as handle:
        handle.write(sexp)
    try:
        return subprocess.run([str(KCHECK), handle.name], capture_output=True, text=True,
                              check=True).stdout.strip()
    finally:
        Path(handle.name).unlink()


EAT = "task eat(w: word) -> int { give back 0 }\n"


class TranslateTests(unittest.TestCase):
    def test_moves_and_reads(self):
        out = fk2kernel.translate(EAT + """
task main() -> int {
    pilot a = "hi"
    eat(a)
    say a
    give back 0
}""")
        self.assertIn('(let mut a (word "hi"))', out)
        self.assertIn("(expr (call eat (val (var a))))", out)
        self.assertIn("(expr (len a))", out)

    def test_fixed_and_lends(self):
        out = fk2kernel.translate("""
task f(lend a: word, lend mut b: word) -> int { give back 0 }
task main() -> int {
    fixed pilot x = "a"
    pilot y = "b"
    give back f(lend x, lend mut y)
}""")
        self.assertIn("(task f ((lend a word) (lendmut b word)) (skip) (int 0) int)", out)
        self.assertIn('(let fixed x (word "a"))', out)
        self.assertIn("(call f (lend x) (lendmut y))", out)

    def test_shapes_become_opaque_move_values(self):
        out = fk2kernel.translate("""
shape P { x: int, w: word }
task main() -> int {
    pilot a = "hi"
    pilot mut p = P { x: 1, w: a }
    p.x = 2
    give back p.x
}""")
        self.assertIn("(call __mk_P_x_w (val (int 1)) (val (var a)))", out)
        self.assertIn("(call __set_P_x (lendmut p) (val (int 2)))", out)
        self.assertIn("(call __get_P_x (lend p))", out)

    def test_repeat_becomes_a_counted_while(self):
        out = fk2kernel.translate(EAT + """
task main() -> int {
    pilot a = "hi"
    repeat 3 times { eat(a) }
    give back 0
}""")
        self.assertIn("(while (lt (var __rep1) (int 3))", out)

    def test_word_concatenation_reads_both_sides(self):
        out = fk2kernel.translate("""
task main() -> int {
    pilot mut a = "hi"
    a = a + "x"
    give back a.length()
}""")
        self.assertIn("(call __concat_lend_val (lend a) (val (word \"x\")))", out)

    def test_out_of_fragment_reasons(self):
        cases = {
            "use std::io\ntask main() -> int { give back 0 }": "top-level 'use'",
            "task main() -> int {\n pilot a: List<int> = []\n give back 0\n}": "type List",
            "task main() -> int {\n pilot a = 1\n pilot a = 2\n give back 0\n}": "shadowing",
            "task main() -> int {\n if true { give back 1 }\n give back 0\n}": "early give back",
            "task main() -> int {\n pilot x = 9223372036854775807\n give back 0\n}": "int range",
        }
        for source, reason in cases.items():
            with self.subTest(reason=reason):
                with self.assertRaises(fk2kernel.OutOfFragment) as caught:
                    fk2kernel.translate(source)
                self.assertIn(reason, str(caught.exception))

    def test_generated_programs_translate(self):
        for seed in range(200):
            with self.subTest(seed=seed):
                fk2kernel.translate(gen_programs.generate(seed))

    def test_generator_is_deterministic(self):
        self.assertEqual(gen_programs.generate(7), gen_programs.generate(7))
        self.assertNotEqual(gen_programs.generate(7), gen_programs.generate(8))


@unittest.skipUnless(KCHECK.exists(), "kcheck not built (make -C formal/rocq kcheck)")
class KcheckTests(unittest.TestCase):
    def test_use_after_move_is_rejected_and_goes_wrong(self):
        out = kcheck(fk2kernel.translate(EAT + """
task main() -> int {
    pilot a = "hi"
    eat(a)
    eat(a)
    give back 0
}"""))
        self.assertEqual(out, "check=reject run=wrong")

    def test_reinit_after_move_is_accepted(self):
        out = kcheck(fk2kernel.translate(EAT + """
task main() -> int {
    pilot a = "hi"
    eat(a)
    a = "again"
    eat(a)
    give back 0
}"""))
        self.assertEqual(out, "check=accept run=ok")

    def test_by_value_parameter_can_be_reassigned(self):
        # Meiya accepts this; the kernel did not until by-value parameters
        # became writable (the first finding of the diff).
        out = kcheck(fk2kernel.translate("""
task f(r: word) -> int {
    r = "x"
    give back r.length()
}
task main() -> int { give back f("y") }"""))
        self.assertEqual(out, "check=accept run=ok")

    def test_aliased_mutable_lends_are_rejected(self):
        out = kcheck(fk2kernel.translate("""
task both(lend mut a: word, lend mut b: word) -> int { give back 0 }
task main() -> int {
    pilot a = "x"
    give back both(lend mut a, lend mut a)
}"""))
        self.assertEqual(out, "check=reject run=wrong")

    def test_malformed_input_exits_2(self):
        with tempfile.NamedTemporaryFile("w", suffix=".sx", delete=False) as handle:
            handle.write("(program (task))")
        try:
            proc = subprocess.run([str(KCHECK), handle.name], capture_output=True, text=True)
        finally:
            Path(handle.name).unlink()
        self.assertEqual(proc.returncode, 2)


if __name__ == "__main__":
    unittest.main()
