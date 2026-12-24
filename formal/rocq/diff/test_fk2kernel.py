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
import unittest.mock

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

    def test_shadowing_renames(self):
        out = fk2kernel.translate(EAT + """
task main() -> int {
    pilot a = "x"
    if true {
        pilot a = "y"
        eat(a)
    }
    pilot a = "z"
    say a
    give back 0
}""")
        self.assertIn('(let mut a (word "x"))', out)
        self.assertIn('(let mut a$1 (word "y")) (expr (call eat (val (var a$1))))', out)
        self.assertIn('(let mut a$2 (word "z")) (expr (len a$2))', out)
        if KCHECK.exists():
            self.assertEqual(kcheck(out), "check=accept run=ok")

    def test_loan_locals_end_at_last_use(self):
        out = fk2kernel.translate("""
shape P { x: int }
task main() -> int {
    pilot mut a = P { x: 4 }
    pilot r = lend a
    pilot k = r.x
    a.x = 9
    give back a.x + k
}""")
        self.assertIn("(letref mut r (lend a)) (let mut k (call $get.P.x (lend r))) (end r)", out)
        if KCHECK.exists():
            self.assertEqual(kcheck(out), "check=accept run=ok")

    def test_write_while_loan_is_live_is_refused(self):
        out = fk2kernel.translate("""
shape P { x: int }
task main() -> int {
    pilot mut a = P { x: 4 }
    pilot r = lend a
    a.x = 9
    pilot k = r.x
    give back 0
}""")
        self.assertIn("(let mut k (call $get.P.x (lend r))) (end r)", out)
        if KCHECK.exists():
            self.assertEqual(kcheck(out).split()[0], "check=reject")

    def test_loan_rebind_and_lend_through(self):
        out = fk2kernel.translate("""
task look(lend w: word) -> int { give back w.length() }
task main() -> int {
    pilot a = "hi"
    pilot b = "there"
    pilot mut r = lend a
    say r
    r = lend b
    pilot n = look(r)
    give back n
}""")
        self.assertIn("(expr (len r)) (end r) (setref r (lend b))", out)
        self.assertIn("(let mut n (call look (lend r))) (end r)", out)
        if KCHECK.exists():
            self.assertEqual(kcheck(out), "check=accept run=ok")

    def test_loan_used_by_give_back_stays_live(self):
        out = fk2kernel.translate("""
task look(lend w: word) -> int { give back w.length() }
task main() -> int {
    pilot a = "hi"
    pilot r = lend a
    give back look(r)
}""")
        self.assertNotIn("(end r)", out)
        self.assertIn("(call look (lend r))", out)

    def test_loan_ends_inside_the_arm_that_drops_it(self):
        out = fk2kernel.translate("""
task main() -> int {
    pilot mut w = "a"
    pilot r = lend mut w
    if process::args_count() > 1 {
        r = lend mut w
        pilot s = lend w
        say s
    } else {
        say r
    }
    give back 0
}""")
        self.assertIn("(if (lt (int 1) (int 1)) (seq (end r) (setref r (lendmut w)) (end r)", out)
        self.assertIn("(seq (expr (len r)) (end r))", out)
        if KCHECK.exists():
            self.assertEqual(kcheck(out), "check=accept run=ok")

    def test_loop_keeps_a_loan_live_until_after_it(self):
        out = fk2kernel.translate("""
task main() -> int {
    pilot mut w = "a"
    pilot r = lend w
    repeat 2 times { say r }
    w = "b"
    give back 0
}""")
        self.assertRegex(out, r"\(while .*\(expr \(len r\)\).*\) \(end r\) \(assign w")
        if KCHECK.exists():
            self.assertEqual(kcheck(out), "check=accept run=ok")

    def test_loan_rebound_each_pass_is_dead_at_the_pass_start(self):
        out = fk2kernel.translate("""
task main() -> int {
    pilot mut w = "a"
    pilot mut r = lend mut w
    repeat 2 times {
        r = lend mut w
    }
    say r
    give back 0
}""")
        self.assertIn("(seq (end r) (seq (setref r (lendmut w))", out)
        if KCHECK.exists():
            self.assertEqual(kcheck(out), "check=accept run=ok")

    def test_passing_a_lend_mut_loan_moves_it(self):
        source = """
task poke(lend mut w: word) -> int {
    w = "z"
    give back 0
}
task main() -> int {
    pilot mut a = "x"
    pilot r = lend mut a
    poke(r)
    poke(r)
    give back 0
}"""
        out = fk2kernel.translate(source)
        self.assertIn("(expr (call poke (lendmut r))) (end r) (expr (call poke (lendmut r)))", out)
        if KCHECK.exists():
            self.assertEqual(kcheck(out).split()[0], "check=reject")

    def test_passing_a_lend_mut_loan_twice_in_one_statement_is_out(self):
        head = """
task poke(lend mut w: word) -> int {
    w = "z"
    give back 0
}
task main() -> int {
    pilot mut a = "x"
    pilot r = lend mut a
"""
        for body in ("    pilot n = poke(r) + poke(r)\n    give back n\n}",
                     "    give back poke(r) + poke(r)\n}"):
            with self.subTest(body=body):
                with self.assertRaisesRegex(fk2kernel.OutOfFragment, "after a call passed on"):
                    fk2kernel.translate(head + body)

    def test_a_move_in_one_give_back_does_not_leak_into_the_next_task(self):
        out = fk2kernel.translate("""
task poke(lend mut w: word) -> int {
    w = "z"
    give back 0
}
task one() -> int {
    pilot mut a = "x"
    pilot r = lend mut a
    give back poke(r)
}
task main() -> int {
    pilot mut b = "y"
    pilot r = lend mut b
    give back poke(r)
}""")
        self.assertEqual(out.count("(call poke (lendmut r))"), 2)

    def test_reading_after_passing_on_a_lend_mut_loan_is_out(self):
        source = """
task poke(lend mut w: word) -> int {
    w = "z"
    give back 0
}
task wlen(lend w: word) -> int {
    give back w.length()
}
task main() -> int {
    pilot mut a = "x"
    pilot r = lend mut a
    pilot n = poke(r) + wlen(lend a)
    pilot m = poke(lend mut a) + 1
    give back n + m
}"""
        with self.assertRaisesRegex(fk2kernel.OutOfFragment, "after a call passed on"):
            fk2kernel.translate(source)
        # A literal after the move, and a plain lend mut (not a loan local), are fine.
        fk2kernel.translate(source.replace("    pilot n = poke(r) + wlen(lend a)\n", "    pilot n = poke(r) + 1\n"))

    def test_rebinding_a_loan_to_another_shape_is_out(self):
        source = """
shape P { n: int }
shape Q { n: int }
task main() -> int {
    pilot p = P { n: 1 }
    pilot q = Q { n: 2 }
    pilot r = lend p
    r = lend q
    give back 0
}"""
        with self.assertRaisesRegex(fk2kernel.OutOfFragment, "another type of loan"):
            fk2kernel.translate(source)

    def test_loan_and_plain_names_stay_apart(self):
        out = fk2kernel.translate("""
task main() -> int {
    pilot a = "x"
    if process::args_count() > 1 {
        pilot r = lend a
        say r
    } else {
        pilot r = "y"
        say r
    }
    give back 0
}""")
        self.assertIn("(letref mut r (lend a))", out)
        self.assertIn('(let mut r$1 (word "y"))', out)

    def test_shapes_become_opaque_move_values(self):
        out = fk2kernel.translate("""
shape P { x: int, w: word }
task main() -> int {
    pilot a = "hi"
    pilot mut p = P { x: 1, w: a }
    p.x = 2
    give back p.x
}""")
        self.assertIn("(call $mk.P.x.w (val (int 1)) (val (var a)))", out)
        self.assertIn("(call $set.P.x (lendmut p) (val (int 2)))", out)
        self.assertIn("(call $get.P.x (lend p))", out)

    def test_repeat_becomes_a_counted_while(self):
        out = fk2kernel.translate(EAT + """
task main() -> int {
    pilot a = "hi"
    repeat 3 times { eat(a) }
    give back 0
}""")
        self.assertIn("(let fixed $count2 (int 3))", out)
        self.assertIn("(while (lt (var $rep1) (var $count2))", out)

    def test_word_concatenation_reads_both_sides(self):
        out = fk2kernel.translate("""
task main() -> int {
    pilot mut a = "hi"
    a = a + "x"
    give back a.length()
}""")
        self.assertIn("(call $concat_lend_val (lend a) (val (word \"x\")))", out)

    def test_repeat_count_is_evaluated_once(self):
        # V4 evaluates the count before the first pass, so a count that
        # moves a word is fine; in the loop condition it would not be.
        out = fk2kernel.translate(EAT + """
task main() -> int {
    pilot w = "hi"
    repeat eat(w) times { say "x" }
    give back 0
}""")
        self.assertIn("(let fixed $count2 (call eat (val (var w))))", out)
        if KCHECK.exists():
            self.assertEqual(kcheck(out), "check=accept run=ok")

    def test_word_compound_addition_reads_both_sides(self):
        out = fk2kernel.translate("""
task main() -> int {
    pilot w = "a"
    w += "b"
    give back w.length()
}""")
        self.assertIn("(assign w (call $concat_lend_val (lend w) (val (word \"b\"))))", out)
        if KCHECK.exists():
            self.assertEqual(kcheck(out), "check=accept run=ok")

    def test_greater_than_keeps_evaluation_order(self):
        source = EAT + """
task peek(lend w: word) -> int { give back 0 }
task main() -> int {
    pilot w = "hi"
    pilot b = peek(lend w) > eat(w)
    give back 0
}"""
        with self.assertRaises(fk2kernel.OutOfFragment) as caught:
            fk2kernel.translate(source)
        self.assertIn("evaluation order", str(caught.exception))
        out = fk2kernel.translate("""
task main() -> int {
    pilot a = 1
    pilot w = "hi"
    pilot b = w.length() > a
    give back 0
}""")
        self.assertIn("(lt (var a) (len w))", out)

    def test_generated_names_cannot_collide_with_source_names(self):
        out = fk2kernel.translate("""
task __clone_word() -> int { give back 0 }
task main() -> int {
    pilot w = "hi"
    pilot c = w.clone()
    give back __clone_word()
}""")
        self.assertIn("(call $clone_word (lend w))", out)
        self.assertIn("(task __clone_word () (skip) (int 0) int)", out)
        if KCHECK.exists():
            self.assertEqual(kcheck(out), "check=accept run=ok")

    def test_escaped_backslash_before_a_hole_still_reads(self):
        # "\\{a}" is an escaped backslash and then a hole, as in V4's HIR scan;
        # "\{a}" stays literal text.
        out = fk2kernel.translate(EAT + r"""
task main() -> int {
    pilot a = "hi"
    eat(a)
    say "\\{a}"
    give back 0
}""")
        self.assertIn("(expr (len a))", out)
        out = fk2kernel.translate(EAT + r"""
task main() -> int {
    pilot a = "hi"
    eat(a)
    say "\{a}"
    give back 0
}""")
        self.assertNotIn("(expr (len a))", out)

    def test_huge_int_literal_is_out_of_fragment(self):
        with self.assertRaises(fk2kernel.OutOfFragment) as caught:
            fk2kernel.translate("task main() -> int {\n    pilot x = " + "9" * 5000
                                + "\n    give back 0\n}")
        self.assertIn("int range", str(caught.exception))

    def test_shape_helper_names_do_not_collide(self):
        out = fk2kernel.translate("""
shape A_B { c: int }
shape A { B_c: bool }
task main() -> int {
    pilot p = A_B { c: 1 }
    pilot q = A { B_c: true }
    give back p.c
}""")
        self.assertIn("(call $mk.A_B.c (val (int 1)))", out)
        self.assertIn("(call $mk.A.B_c (val (bool true)))", out)

    def test_out_of_fragment_reasons(self):
        cases = {
            "use std::io\ntask main() -> int { give back 0 }": "top-level 'use'",
            "task main() -> int {\n pilot a: List<int> = []\n give back 0\n}": "type List",
            "task main() -> int {\n pilot a = 1\n pilot r = lend a\n give back r + 1\n}":
                "value use of a loan local",
            "shape P { x: int }\ntask main() -> int {\n pilot a = P { x: 1 }\n"
            " pilot r = lend a.x\n give back 0\n}": "non-local place",
            "task main() -> int {\n pilot a = 1\n pilot r = lend a\n pilot q = lend r\n"
            " give back 0\n}": "reborrow",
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


class DiffDriverTests(unittest.TestCase):
    def test_compiler_crash_is_its_own_failing_bucket(self):
        import diff_meiya
        crashed = subprocess.CompletedProcess([], -11, stdout="", stderr="")
        with unittest.mock.patch.object(diff_meiya.subprocess, "run", return_value=crashed):
            verdict = diff_meiya.meiya_verdict(Path("freak_v4_compiler"), "x86_64", Path("case.fk"))
        self.assertEqual(verdict[0], "crash")
        # A signal after a borrowck diagnostic is still a crash, not a reject.
        diag = subprocess.CompletedProcess(
            [], -11, stdout="v4-build-stage=borrowck diagnostics=1\n2|0@1:1|moved\n", stderr="")
        with unittest.mock.patch.object(diff_meiya.subprocess, "run", return_value=diag):
            verdict = diff_meiya.meiya_verdict(Path("freak_v4_compiler"), "x86_64", Path("case.fk"))
        self.assertEqual(verdict[0], "crash")
        row = diff_meiya.Row("area/case", "check", kernel="accept", meiya="crash")
        self.assertEqual(diff_meiya.classify(row), "crash")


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
