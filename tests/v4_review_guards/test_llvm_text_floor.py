"""Preserve LLVM floor diagnostics when filtering by necessary literals."""

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src/compiler/v4/tools"))
import llvm_text_floor as floor  # noqa: E402


class LLVMTextFloorTests(unittest.TestCase):
    def test_exact_errors_in_rule_order(self):
        cases = [
            ("memory(none)", 16, "memory(...) effects attribute"),
            ("nofpclass(nan)", 16, "nofpclass attribute"),
            ("zext\tnneg", 18, "zext nneg"),
            ("or\r\n disjoint", 18, "or disjoint"),
            ("writable", 18, "writable attribute"),
            ("dead_on_unwind", 18, "dead_on_unwind attribute"),
            ("uitofp nneg", 19, "uitofp nneg"),
            ("trunc nsw", 19, "trunc nuw/nsw"),
            ("getelementptr inbounds nusw", 19, "getelementptr nusw/nuw"),
            ("range(i8 0, 1)", 19, "range(...) attribute"),
            ("initializes((0, 1))", 19, "initializes(...) attribute"),
            ("splat \t(i8 0)", 19, "splat (...) constant"),
            ("icmp\u2003samesign", 20, "icmp samesign"),
            ("captures(none)", 21, "captures(...) attribute"),
        ]
        expected = []
        for source, major, description in cases:
            message = f"{description} needs LLVM {major}, the floor is {floor.MIN_LLVM_MAJOR}"
            self.assertEqual(floor.text_floor_problems(source), [message])
            expected.append(message)
        self.assertEqual(floor.text_floor_problems("trunc nuw"), [expected[7]])
        self.assertEqual(floor.text_floor_problems("getelementptr nuw"), [expected[8]])
        module = "\n".join(source for source, _, _ in reversed(cases))
        expected.append("typed pointer type; LLVM 17 and later accept only opaque ptr")
        self.assertEqual(floor.text_floor_problems("i8*\n" + module + "\n" + module), expected)

    def test_scrubbing_boundaries_and_partial_matches(self):
        module = (
            'define void @"writable"() { ; i8* trunc nsw\r\n'
            '  %x = add nuw i8 1, 2\n'
            '  %y = getelementptr inbounds i8, ptr %p, i64 0\n'
            '  ret void\n}\n'
            '@s = constant [8 x i8] c"or disjoint * memory(none)"\n'
            'unwritable writable_ zext nnegated nosplat( \u00e9captures(\n'
        )
        self.assertEqual(floor.text_floor_problems(module), [])
        self.assertEqual(len(floor.text_floor_problems('%"quoted name" *')), 1)


if __name__ == "__main__":
    unittest.main()
