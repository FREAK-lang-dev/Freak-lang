#!/usr/bin/env python3
"""Execute V3.5 syntax contracts with a freshly reconstructed native compiler."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from v3_checked_parsing import build_stage2
import v3_word_foundation as foundation


POSITIVE = {
    "semicolon_statements": (
        'pilot answer = 7;\n'
        'task value() -> int { pilot local = answer + 1; give back local; }\n'
        'task main() { pilot a = 1; a += 2; say a; say value(); }\n',
        "3\n8\n",
    ),
    "semicolon_bare_return": (
        'task finish() { say "before"; give back; say "unreachable"; }\n'
        'task main() { finish(); say "after"; }\n',
        "before\nafter\n",
    ),
    "semicolon_nested": (
        'task main() {\n'
        '    pilot count = 0;\n'
        '    repeat 3 times { if count == 1 { count += 1; continue; }; '
        'say count; count += 1; };\n'
        '    say "done; still text"; -- ; in a comment stays a comment\n'
        '}\n',
        "0\n2\ndone; still text\n",
    ),
    "semicolon_when_arm": (
        'task main() { pilot x = 1; when x { 1 -> say "one"; }; '
        'when x { 0 -> say "zero"; 1 -> { say "nested"; }; _ -> say "other"; }; }\n',
        "one\nnested\n",
    ),
    "logic_words_with_calls": (
        'task ext() -> word { give back ".html"; }\n'
        'task here() -> bool { give back true; }\n'
        'task main() { if here() and ext() == ".html"{ say "and"; } '
        'if not here() or ext().length() == 4 { say "wrong"; } else { say "or"; } }\n',
        "and\nor\n",
    ),
    "newline_compatibility": (
        'task value() -> int {\n'
        '    pilot count = 4\n'
        '    give back count\n'
        '}\n'
        'task main() {\n'
        '    say value()\n'
        '}\n',
        "4\n",
    ),
    "while_aliases_and_until": (
        'task main() { pilot n = 0; while n < 3 { say n; n += 1; } '
        'repeat while n < 5 { say n; n += 1; } '
        'repeat until n >= 7 { say n; n += 1; } '
        'while false { say "wrong"; } say n; }\n',
        "0\n1\n2\n3\n4\n5\n6\n7\n",
    ),
    "while_reevaluates_condition": (
        'pilot calls = 0;\n'
        'task next() -> bool { calls += 1; give back calls < 4; }\n'
        'task main() { while next() { say calls; } say calls; }\n',
        "1\n2\n3\n4\n",
    ),
    "while_nested_control_and_return": (
        'task early() -> word { pilot n = 0; repeat while true { '
        'pilot text = "owned" + " result"; n += 1; '
        'if n < 2 { continue; } give back text; } give back "unreachable"; }\n'
        'task main() { pilot outer = 0; while outer < 3 { outer += 1; '
        'if outer == 2 { continue; } pilot inner = 0; repeat while true { '
        'inner += 1; if inner == 2 { break; } say outer; } } say early(); }\n',
        "1\n3\nowned result\n",
    ),
    "counted_forms_and_control": (
        'task main() { for each i in 0..4 { if i == 1 { continue; } say i; } '
        'for each i in 0..=4 step 2 { say i; } '
        'repeat 4 times with i { if i == 1 { continue; } if i == 3 { break; } say i; } '
        'for (pilot i = 0; i < 4; i += 1) { if i == 1 { continue; } '
        'if i == 3 { break; } say i; } }\n',
        "0\n2\n3\n0\n2\n4\n0\n2\n0\n2\n",
    ),
    "counted_capture_and_scope": (
        'task start(value: int) -> int { say "start"; give back value; }\n'
        'task finish(value: int) -> int { say "finish"; give back value + 3; }\n'
        'task stride() -> int { say "step"; give back 2; }\n'
        'task main() { pilot i = 4; for each i in start(i)..finish(i) step stride() '
        '{ say i; } say i; repeat i times with i { say i; } say i; '
        'for (pilot i = i - 3; i < 3; i += 1) { say i; } say i; '
        'pilot with = 2; pilot step = 1; repeat with times with k { say k + step; } }\n',
        "start\nfinish\nstep\n4\n6\n4\n0\n1\n2\n3\n4\n1\n2\n4\n1\n2\n",
    ),
    "counted_empty_backwards_and_edges": (
        'task main() { for each i in 2..2 { panic("empty"); } '
        'for each i in 3..1 { panic("backwards"); } '
        'for each i in 3..=1 { panic("inclusive backwards"); } '
        'repeat 0 times with i { panic("zero"); } '
        'repeat -2 times with i { panic("negative"); } '
        'for each i in -3..2 step 2 { say i; } '
        'pilot passes = 0; for each i in 9223372036854775806..=9223372036854775807 '
        '{ passes += 1; if passes > 3 { panic("overflow repeated"); } say i; } '
        'for each i in 9223372036854775807..=9223372036854775807 step 2 { say i; } '
        'say 1.5; say 1.; }\n',
        "-3\n-1\n1\n9223372036854775806\n9223372036854775807\n9223372036854775807\n1.5\n1\n",
    ),
    "counted_nested_owned_cleanup": (
        'task early() -> word { repeat 3 times with i { '
        'pilot text = "owned" + " loop"; if i < 1 { continue; } give back text; } '
        'give back "wrong"; }\n'
        'task main() { for each i in 0..2 { repeat 3 times with i { '
        'pilot text = "temporary" + " word"; if i == 1 { continue; } '
        'for (pilot i = 0; i < 2; i += 1) { say i; break; } } say i; } say early(); }\n',
        "0\n0\n0\n0\n0\n1\nowned loop\n",
    ),
    "counted_for_projection_step": (
        'task main() { pilot mut xs: List<int> = [0]; '
        'for (pilot i = 0; i < 2; xs[0] += 1) { i += 1; } say xs[0]; }\n',
        "2\n",
    ),
    "repeat_with_constant_stack": (
        'task main() { pilot total = 0; repeat 2000000 times with i { total += 1; } say total; }\n',
        "2000000\n",
    ),
    "bitwise_operators": (
        'task main() {\n'
        '    pilot a = 12; pilot b = 0b1010;\n'
        '    say a & b; say a | b; say a ^ b; say ~a;\n'
        '    say 1 << 4; say 0 - 16 >> 2; say 1 << 65;\n'
        '    say a & 1 == 0; say 1 + 2 << 1; say 0xFF_FF;\n'
        '    pilot mut crc = 255; crc ^= 15; crc <<= 2; crc >>= 1; crc &= 0xFF; crc |= 1; say crc;\n'
        '    pilot xs: List<int> = [1, 2]; say xs[0] | xs[1];\n'
        '    if a > b and a & 4 == 4 { say "and"; }\n'
        '}\n',
        "8\n14\n6\n-13\n16\n-4\n2\ntrue\n6\n65535\n225\n3\nand\n",
    ),
    "bitwise_operand_order_and_pipe": (
        'task l() -> int { say "L"; give back 6; }\n'
        'task r() -> int { say "R"; give back 3; }\n'
        'task twice(n: int) -> int { give back n * 2; }\n'
        'task main() { say l() | r(); say l() << r(); say l() & r(); '
        'say (1 | 2) |> twice(); say 1 | 2 |> twice(); '
        'say "{(process::args_count() > 0)} {1 + process::args_count() > 1}"; }\n',
        "L\nR\n7\nL\nR\n48\nL\nR\n2\n6\n5\ntrue true\n",
    ),
    "int_bit_methods": (
        'task main() {\n'
        '    pilot top = 0x7FFF_FFFF_FFFF_FFFF; pilot bottom = ~top; pilot a = 0x0123_4567_89AB_CDEF;\n'
        '    say top.wrapping_add(1) == bottom; say bottom.wrapping_sub(1) == top; say top.wrapping_mul(2);\n'
        '    say a.wrapping_mul(0x1000_0001); say a.wrapping_add(a);\n'
        '    pilot neg = 0 - 1; say neg.shr_logical(1) == top; say neg.shr_logical(60); say neg.shr_logical(64); say neg >> 60;\n'
        '    say a.rotate_left(8); say a.rotate_right(8); say a.rotate_left(0) == a; say a.rotate_left(64) == a;\n'
        '    say a.rotate_left(68) == a.rotate_left(4); say a.rotate_right(4).rotate_left(4) == a; say bottom.rotate_left(1);\n'
        '    pilot mut acc = 0; repeat 3 times { acc = acc.wrapping_mul(31).wrapping_add(top); } say acc;\n'
        '}\n',
        "true\ntrue\n-2\n8772451625876573679\n163971058432973790\ntrue\n15\n-1\n-1\n"
        "2541551405711093505\n-1224658842671273011\ntrue\ntrue\ntrue\ntrue\n1\n9223372036854774815\n",
    ),
    "int_bit_method_order": (
        'pilot mut base = 1\n'
        'task count() -> int { say "count"; base = 2; give back 1; }\n'
        'task main() { say base.rotate_left(count()); say base.wrapping_add(count()); }\n',
        "count\n2\ncount\n3\n",
    ),
    "method_receiver_before_arguments": (
        'pilot mut value: num = 1.25\n'
        'pilot mut text: word = "old bytes"\n'
        'task digits() -> int { value = 9.25; give back 1; }\n'
        'task index() -> int { text = "new"; give back 1; }\n'
        'task cut() -> int { text = "zz"; give back 2; }\n'
        'pilot mut pattern: word = "ol" + "d"\n'
        'task swap() -> word { pattern = "zz" + "z"; give back "X"; }\n'
        'task main() { say value.to_fixed(digits()); say text.byte_at(index()); '
        'text = "hello world"; say text.substring(0, cut()); say text; '
        'pilot n = 3; say "abcdef".substring(1, n - 1); '
        'say "{fs::exists(\\"a:b\\")}"; say "old bytes".replace(pattern, swap()); say pattern; '
        'say "{~1}"; }\n',
        "1.2\n108\nhe\nzz\nbc\nfalse\nX bytes\nzzz\n-2\n",
    ),
    "byte_values_and_codes": (
        'task main() { pilot s = "A\u00e9"; say s.byte_at(0); say s.byte_at(1); say s.byte_at(9); '
        'say "\u263a".code(); say "".code(); say chr(65) + chr(0x263A); }\n',
        "65\n195\n-1\n9786\n-1\nA\u263a\n",
    ),
    "byte_buffer_indexed_access": (
        'task main() {\n'
        '    pilot buf: ByteBuffer = ByteBuffer::new(); buf.write_word("key!"); buf.seek(1);\n'
        '    say buf.byte_at(0); say buf.byte_at(3); say buf.position();\n'
        '    buf.set_byte(0, 0); buf.set_byte(3, 255); say buf.byte_at(0); say buf.byte_at(3); say buf.read_byte(); say buf.length();\n'
        '    say buf.byte_at(4); say buf.status(); buf.clear_status();\n'
        '    buf.set_byte(0 - 1, 1); say buf.status(); buf.clear_status();\n'
        '    buf.set_byte(1, 256); say buf.status(); say buf.byte_at(1); buf.clear_status();\n'
        '    say buf.byte_at(1); buf.set_byte(4, 1); say buf.status(); say buf.length(); buf.release();\n'
        '}\n',
        "107\n33\n1\n0\n255\n101\n4\n0\n1\n2\n2\n0\n101\n1\n4\n",
    ),
    "interpolated_expressions": (
        'task luck(n: int) -> word { give back "lucky" + n.to_word(); }\n'
        'task main() { pilot n = 7; pilot total = 20; '
        'say "{n * 100 / total}% {luck(n)} {n > 3} {(2.5).to_fixed(1)} {a: 1} \\{n\\}"; '
        'say "{process::args_count() > 0} & { param([string]$u); [Net]::Tls12 }"; }\n',
        "35% lucky7 true 2.5 {a: 1} {n}\ntrue & { param([string]$u); [Net]::Tls12 }\n",
    ),
    "radix_bit_patterns": (
        'fixed pilot RC = 0x8000_0000_0000_808A\n'
        'pilot table: List<int> = [0x6A09E667F3BCC908, 0xBB67AE8584CAA73B]\n'
        'task main() {\n'
        '    say 0xFFFF_FFFF_FFFF_FFFF; say 0x8000_0000_0000_0000; say 0x8000_0000_0000_0001; say RC;\n'
        '    say 0b1' + '0' * 63 + '; say 0b' + '1' * 63 + '0; say 0x7FFF_FFFF_FFFF_FFFF;\n'
        '    say 0x0000_FFFF_FFFF_FFFF_FFFF; say table[1]; say 5 - 0xFFFF_FFFF_FFFF_FFFF;\n'
        '    say 2 * 0xC000_0000_0000_0000 == 0x8000_0000_0000_0000; say ~0xFFFF_FFFF_FFFF_FFFF;\n'
        '    say 0xFFFF_FFFF_FFFF_FFFF.to_word(); say "{0xF000_0000_0000_0000}";\n'
        '    pilot x = 0xDEAD_BEEF_0000_0001; when x { 0xDEAD_BEEF_0000_0001 -> say "matched"; _ -> say "nope"; }\n'
        '}\n',
        "-1\n-9223372036854775808\n-9223372036854775807\n-9223372036854742902\n"
        "-9223372036854775808\n-2\n9223372036854775807\n-1\n-4942790177534073029\n6\n"
        "true\n0\n-1\n-1152921504606846976\nmatched\n",
    ),
}

NEGATIVE = {
    "keyword_as_name": (
        'task main() { pilot mut done = false; }\n',
        "'done' is a FREAK keyword (it can close a block)",
        "done",
    ),
    "nested_list_is_v4": (
        'task main() { pilot xs: List<List<word>> = []; say "x"; }\n',
        "nested lists (List<List<...>>) are not in V3.5",
        "<word",
    ),
    "radix_literal_over_64_bits": (
        'task main() { say 0x1_0000_0000_0000_0000; }\n',
        "a 0x or 0b literal holds at most 64 bits",
        "0x1_",
    ),
    "decimal_literal_keeps_int_range": (
        'task main() { say 9223372036854775808; }\n',
        "integer literal is outside the signed 64-bit range",
        None,
    ),
    "interpolation_type_unknown": (
        'task main() { say "{List::new()}"; }\n',
        "an interpolated {...} must be a word, int, num, or bool, but its type is not known here",
        "",
    ),
    "bitwise_needs_int": (
        'task main() { say 1.5 & 1; }\n',
        "bitwise operator '&' works on int values",
        "",
    ),
    "int_bit_method_needs_int": (
        'task main() { pilot x = 1.5; say x.wrapping_add(1); }\n',
        "non-shape value has no method 'wrapping_add'",
        None,
    ),
    "int_bit_method_argument_type": (
        'task main() { pilot x = 1; say x.rotate_left("2"); }\n',
        "method 'rotate_left' argument 1 expects int, got word",
        None,
    ),
    "semicolon_missing_rhs": (
        'task main() { say 1 + ; }\n',
        "unexpected ';'",
        ";",
    ),
    "semicolon_identifier_column": (
        'task main() { say 1; pilot = 2; }\n',
        "expected an identifier for binding name",
        "=",
    ),
    "while_reserved_identifier": (
        'task main() { pilot while = 1; }\n',
        "'while' is a FREAK keyword",
        "while",
    ),
    "while_condition_type": (
        'task main() { while 1 { say 1; } }\n',
        "repeat while condition must have type bool, got int",
        None,
    ),
    "repeat_while_condition_type": (
        'task main() { repeat while "yes" { say 1; } }\n',
        "repeat while condition must have type bool, got word",
        None,
    ),
    "range_bound_type": (
        'task main() { for each i in 1.5..3 { say i; } }\n',
        "argument 1 expects int, got num", None,
    ),
    "range_step_type": (
        'task main() { for each i in 0..3 step 1.5 { say i; } }\n',
        "argument 3 expects int, got num", None,
    ),
    "range_zero_step": (
        'task main() { for each i in 0..3 step 0 { say i; } }\n',
        "range step must be positive", None,
    ),
    "range_negative_step": (
        'task main() { for each i in 0..3 step -1 { say i; } }\n',
        "range step must be positive", None,
    ),
    "repeat_count_type": (
        'task main() { repeat 2.5 times with i { say i; } }\n',
        "repeat count must have type int, got num", None,
    ),
    "counted_for_initializer_type": (
        'task main() { for (pilot i = 0.5; i < 3; i += 1) { say i; } }\n',
        "counted for initializer must have type int", None,
    ),
    "counted_for_condition_type": (
        'task main() { for (pilot i = 0; 3; i += 1) { say i; } }\n',
        "counted for condition must have type bool, got int", None,
    ),
    "counted_for_step_type": (
        'task main() { for (pilot i = 0; i < 3; i += 1.5) { say i; } }\n',
        "counted for assignment step must have type int", None,
    ),
    "range_binder_scope": (
        'task main() { for each i in 0..1 { say i; } say i; }\n',
        "unknown binding 'i'", None,
    ),
    "repeat_binder_scope": (
        'task main() { repeat 1 times with i { say i; } say i; }\n',
        "unknown binding 'i'", None,
    ),
    "counted_for_binder_scope": (
        'task main() { for (pilot i = 0; i < 1; i += 1) { say i; } say i; }\n',
        "unknown binding 'i'", None,
    ),
    "range_binder_immutable": (
        'task main() { for each i in 0..2 { i = 9; say i; } }\n',
        "iteration binding 'i' is immutable", None,
    ),
    "repeat_binder_immutable": (
        'task main() { repeat 2 times with i { i = 9; say i; } }\n',
        "iteration binding 'i' is immutable", None,
    ),
    "c_style_and": (
        'task main() { pilot a = true; if a && a == true { say "x"; } }\n',
        "'&&' is not a FREAK operator — logical AND is spelled 'and'", "&&",
    ),
    "c_style_or": (
        'task main() { pilot a = true; if a || a == false { say "x"; } }\n',
        "'||' is not a FREAK operator — logical OR is spelled 'or'", "||",
    ),
    "c_style_not": (
        'task main() { pilot a = true; if !a { say "x"; } }\n',
        "prefix '!' is not supported — logical NOT is spelled 'not'", "!a",
    ),
    "counted_for_fixed_initializer": (
        'task main() { for (fixed pilot i = 0; i < 2; i += 1) { say i; } }\n',
        "counted for initializer must start with pilot", "fixed",
    ),
}

# One mistake, one error: uses of a reserved word that was already rejected
# as a declared name are not reported again, and an interpolation whose only
# problem is a reserved name gets no extra "unsupported interpolation" error.
# Each case: program, diagnostics that must appear (each exactly once), text
# that must not appear, and the total number of errors.
CASCADE = {
    "keyword_binding_then_interpolation": (
        'task main() {\n    pilot result = 1\n    say "{result}"\n}\n',
        ("'result' is a FREAK keyword (it belongs to 'check result'), so it can't be used as a binding name",
         ":2:11"),
        ("unsupported interpolation expression", "used as a value name"),
        1,
    ),
    "keyword_value_in_interpolation": (
        'task main() {\n    say "{result}"\n}\n',
        ("so it can't be used as a value name", ":2:11", '2 |     say "{result}"'),
        ("unsupported interpolation expression",),
        1,
    ),
    "keyword_cascade_keeps_independent_errors": (
        'task main() {\n    pilot result = 1\n    say result + 1\n    say "{(1 +}"\n}\n',
        ("so it can't be used as a binding name", "unsupported interpolation expression", ":4:9"),
        ("used as a value name",),
        4,
    ),
    # A reported name consumes silently; what follows it is still an error.
    "keyword_interpolation_keeps_suffix_error": (
        'task main() {\n    pilot result = 1\n    say "{result 123}"\n    say "{result}"\n}\n',
        ("so it can't be used as a binding name", "unexpected number '123' inside interpolation"),
        ("used as a value name",),
        3,
    ),
}

FAULT = {
    "range_dynamic_zero_step": 'task main() { pilot step = 0; for each i in 0..3 step step { say i; } say "after"; }\n',
    "range_dynamic_negative_step": 'task main() { pilot step = -2; for each i in 0..3 step step { say i; } say "after"; }\n',
}


def run(command: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command, cwd=cwd, capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=180, check=False,
    )


def require_ok(result: subprocess.CompletedProcess[str], label: str) -> None:
    assert result.returncode == 0, (
        label, result.returncode, result.stdout, result.stderr,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--compiler", type=Path,
        help="exact-current-source native stage2 compiler; omit to reconstruct",
    )
    parser.add_argument("--clang", default=os.environ.get("FREAK_CLANG") or shutil.which("clang"))
    parser.add_argument("--backend", choices=("c", "llvm"))
    parser.add_argument("--optimization", choices=("O0", "O2", "O3"), default="O2")
    parser.add_argument("--case", choices=tuple(POSITIVE) + tuple(NEGATIVE) + tuple(CASCADE) + tuple(FAULT))
    args = parser.parse_args()
    assert args.clang, "Clang is required; Python transpilation is not a fallback"
    repo = Path(__file__).resolve().parents[1]
    runtime = repo / "freakc/runtime"
    suffix = ".exe" if sys.platform == "win32" else ""
    backends = (args.backend,) if args.backend else ("c", "llvm")
    executed_cases = []
    with tempfile.TemporaryDirectory(prefix="freak-v35-language-") as directory:
        root = Path(directory)
        compiler = (
            args.compiler.resolve(strict=True) if args.compiler
            else build_stage2(clang=args.clang, repo=repo, root=root)
        )
        compile_flags = ("-" + args.optimization,)
        linker_flags = foundation.fast_linker_flags()
        runtime_objs_by_backend = {
            backend: foundation.cached_runtime_objects(
                clang=args.clang,
                repo=repo,
                runtime_root=runtime,
                sources=(
                    ("freak_llvm_runtime.c", "freak_runtime.c")
                    if backend == "llvm"
                    else ("freak_runtime.c",)
                ),
                cflags=compile_flags,
            )
            for backend in backends
        }

        def run_case(kind: str, backend: str, name: str) -> tuple[str, str]:
            if kind == "positive":
                program, expected = POSITIVE[name]
                source = root / f"{name}_{backend}.fk"
                source.write_text(program, encoding="utf-8")
                require_ok(run([str(compiler), str(source), f"--{backend}"], root), name)
                generated = Path(str(source) + (".c" if backend == "c" else ".ll"))
                binary = root / f"{name}_{backend}{suffix}"
                command = [
                    args.clang,
                    "-" + args.optimization,
                    "-o",
                    str(binary),
                    str(generated),
                    *(str(obj) for obj in runtime_objs_by_backend[backend]),
                    "-I",
                    str(runtime),
                    *linker_flags,
                ]
                command.extend(["-lws2_32"] if sys.platform == "win32" else ["-lm"])
                require_ok(run(command, root), f"link {name} {backend}")
                executed = run([str(binary)], root)
                require_ok(executed, f"execute {name} {backend}")
                assert executed.stdout == expected, (name, backend, expected, executed.stdout)
                assert executed.stderr == "", (name, backend, executed.stderr)
                return (backend, name)
            if kind == "negative":
                program, diagnostic, offending_token = NEGATIVE[name]
                source = root / f"{name}_{backend}.fk"
                source.write_text(program, encoding="utf-8")
                artifact = Path(str(source) + (".c" if backend == "c" else ".ll"))
                artifact.write_text("stale output must be rejected", encoding="utf-8")
                rejected = run([str(compiler), str(source), f"--{backend}"], root)
                output = rejected.stdout + rejected.stderr
                assert rejected.returncode != 0, (name, backend, output)
                assert diagnostic in output, (name, backend, output)
                column = program.index(offending_token) + 1 if offending_token else 1
                assert f"{source}:1:{column}" in output, (name, backend, column, output)
                assert not artifact.exists(), (name, backend, "stale output survived")
                return (backend, name)
            if kind == "cascade":
                program, required, forbidden, errors = CASCADE[name]
                source = root / f"{name}_{backend}.fk"
                source.write_text(program, encoding="utf-8")
                rejected = run([str(compiler), str(source), f"--{backend}"], root)
                output = rejected.stdout + rejected.stderr
                assert rejected.returncode != 0, (name, backend, output)
                for text in required:
                    assert output.count(text) == 1, (name, backend, text, output)
                for text in forbidden:
                    assert text not in output, (name, backend, text, output)
                assert output.count("error\x1b[0m: ") == errors, (name, backend, errors, output)
                return (backend, name)
            program = FAULT[name]
            source = root / f"{name}_{backend}.fk"
            source.write_text(program, encoding="utf-8")
            require_ok(run([str(compiler), str(source), f"--{backend}"], root), name)
            generated = Path(str(source) + (".c" if backend == "c" else ".ll"))
            binary = root / f"{name}_{backend}{suffix}"
            command = [
                args.clang,
                "-" + args.optimization,
                "-o",
                str(binary),
                str(generated),
                *(str(obj) for obj in runtime_objs_by_backend[backend]),
                "-I",
                str(runtime),
                *linker_flags,
            ]
            command.extend(["-lws2_32"] if sys.platform == "win32" else ["-lm"])
            require_ok(run(command, root), f"link fault {name} {backend}")
            executed = run([str(binary)], root)
            assert executed.returncode == 1, (name, backend, executed.returncode, executed.stderr)
            assert executed.stdout == "", (name, backend, executed.stdout)
            assert "PANIC: range step must be positive" in executed.stderr, (name, backend, executed.stderr)
            return (backend, name)

        work_items: list[tuple[str, str, str]] = []
        for backend in backends:
            for kind, table in (
                ("positive", POSITIVE),
                ("negative", NEGATIVE),
                ("cascade", CASCADE),
                ("fault", FAULT),
            ):
                for name in table:
                    if args.case and args.case != name:
                        continue
                    work_items.append((kind, backend, name))

        workers = max(1, min(len(work_items), os.cpu_count() or 1, 4))
        if workers > 1:
            with ThreadPoolExecutor(max_workers=workers) as pool:
                results = list(pool.map(lambda item: run_case(*item), work_items))
        else:
            results = [run_case(*item) for item in work_items]
        for backend, name in results:
            executed_cases.append((backend, name))
            print(f"PASS {backend} {name}", flush=True)
    expected_names = [args.case] if args.case else list(POSITIVE) + list(NEGATIVE) + list(CASCADE) + list(FAULT)
    expected_inventory = {(backend, name) for backend in backends for name in expected_names}
    assert len(executed_cases) == len(expected_inventory)
    assert set(executed_cases) == expected_inventory
    print(f"V3.5 language contracts: PASS ({len(executed_cases)} cases)", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
