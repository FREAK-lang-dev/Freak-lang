#!/usr/bin/env python3
"""Prove repeated V3 word self-concatenation has linear copy work."""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


APPENDS = 8192
SCALING_PROGRAM = f"""task main() {{
    pilot mut text: word = "s"
    repeat {APPENDS} times {{
        text = text + "x"
    }}
    say text.length()
    say text.checksum()
}}
"""

GLOBAL_SCALING_PROGRAM = f"""pilot mut global_text: word = "s"

task main() {{
    repeat {APPENDS} times {{
        global_text = global_text + "x"
    }}
    say global_text.length()
    say global_text.checksum()
    global_text = ""
}}
"""

FIELD_SCALING_PROGRAM = f"""shape Box {{
    value: word
}}

task work() {{
    pilot box: Box = Box {{ value: "s" }}
    repeat {APPENDS} times {{
        box.value = box.value + "x"
    }}
    say box.value.length()
    say box.value.checksum()
    box.value = ""
}}

extern task freak_v3_live_arrays() -> int
extern task freak_v3_live_shapes() -> int
extern task freak_v3_live_words() -> int
task main() {{
    work()
    say freak_v3_live_arrays()
    say freak_v3_live_shapes()
    say freak_v3_live_words()
}}
"""

FIELD_CORRECTNESS_PROGRAM = """shape Box {
    value: word
}

pilot mut suffix_calls: int = 0

task make_suffix() -> word {
    suffix_calls += 1
    give back "heap" + "suffix"
}

task work() {
    pilot box: Box = Box { value: "seed" }
    box.value = box.value + "12345678901"
    box.value = box.value + make_suffix()
    say box.value
    say suffix_calls
    box.value = ""
}

extern task freak_v3_live_arrays() -> int
extern task freak_v3_live_shapes() -> int
extern task freak_v3_live_words() -> int
task main() {
    work()
    say freak_v3_live_arrays()
    say freak_v3_live_shapes()
    say freak_v3_live_words()
}
"""

CORRECTNESS_PROGRAM = """task main() {
    pilot mut text: word = "a" + "b"
    text = text + "123456789"
    text = text + text
    say text
    text = text + "123456789"
    text = text + ("heap" + "suffix")
    say text
    pilot suffix: word = "y" + "z"
    text = text + suffix
    say text
    say suffix
    pilot source: word = "borrow" + "ed"
    pilot derived: word = source + "!"
    say source
    say derived
    say source
}
"""

OVERFLOW_PROBE = r"""#include "freak_runtime.h"
#include <stdint.h>
#include <string.h>

int main(int argc, char** argv) {
    freak_word small = freak_word_lit("x");
    freak_word malformed = {
        .data = "x",
        .length = SIZE_MAX,
        .char_count = SIZE_MAX,
        .heap = false,
    };
    if (argc > 1 && strcmp(argv[1], "append") == 0) {
        freak_word_append_owned(&small, malformed, false);
        return 0;
    }
    (void)freak_word_concat(small, malformed);
    return 0;
}
"""

AUDIT_RE = re.compile(
    r"FREAK concat audit: concat_calls=(\d+) append_calls=(\d+) "
    r"allocations=(\d+) growths=(\d+) copied_bytes=(\d+)"
)


def generated_void_body(generated: str, backend: str, symbol: str) -> str:
    """Select one exact emitted definition, excluding comments and literals."""
    comments = r"/\*[\s\S]*?\*/|//[^\n]*" if backend == "c" else r";[^\n]*"
    ignored = comments + r"""|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'"""
    masked = re.sub(
        ignored,
        lambda match: re.sub(r"[^\n]", " ", match.group()),
        generated,
    )
    prefix = "void " if backend == "c" else "define void @"
    metadata = "" if backend == "c" else r"(?: !dbg ![0-9]+)?"
    definitions = list(re.finditer(
        r"^" + prefix + re.escape(symbol) + r"\([^\n]*\)" + metadata + r" \{",
        masked, re.MULTILINE
    ))
    assert len(definitions) == 1, f"expected one {backend} definition of {symbol}"
    start = definitions[0].end()
    depth = 1
    for index in range(start, len(masked)):
        depth += (masked[index] == "{") - (masked[index] == "}")
        if depth == 0:
            return masked[start:index]
    raise AssertionError(f"unterminated {backend} definition of {symbol}")


def standalone_task_symbol(task: str) -> str:
    """Match package_binding.pb_prefix's exact standalone entry identity."""
    digest = hashlib.sha256(b"standalone\n@entry").hexdigest()
    return "__freak_user_pkg_" + digest + "_" + task


def codegen_call_count(body: str, marker: str) -> int:
    """Count the exact call spelling, excluding longer identifier lookalikes."""
    return len(re.findall(r"(?<![A-Za-z0-9_])" + re.escape(marker), body))


def run(command: list[str], cwd: Path, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    """
    Run a subprocess with captured text output and a 180-second timeout.

    Parameters:
        command (list[str]): Command and arguments to execute.
        cwd (Path): Working directory for the subprocess.
        env (dict[str, str] | None): Optional environment variables for the subprocess.

    Returns:
        subprocess.CompletedProcess[str]: The completed subprocess result, including its exit status and captured output.
    """
    return subprocess.run(
        command,
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        errors="replace",
        timeout=180,
        check=False,
    )


def stable_checksum(data: bytes) -> int:
    """
    Compute a deterministic checksum for byte data.

    Parameters:
        data (bytes): The data to checksum.

    Returns:
        int: A non-negative 63-bit checksum value.
    """
    value = 14695981039346656037
    for byte in data:
        value ^= byte
        value = (value * 1099511628211) & ((1 << 64) - 1)
    return value & ((1 << 63) - 1)


def sanitizer_env() -> dict[str, str]:
    """
    Create an environment configured for sanitizer error handling.

    Returns:
        dict[str, str]: A copy of the process environment with sanitizer options configured.
    """
    env = os.environ.copy()
    env.pop("ASAN_OPTIONS", None)
    env.pop("LSAN_OPTIONS", None)
    if sys.platform.startswith("linux"):
        env["ASAN_OPTIONS"] = "halt_on_error=1:detect_leaks=1:exitcode=86"
    return env


import v3_word_foundation as foundation


def compile_generated(
    *,
    clang: str,
    repo: Path,
    runtime_root: Path,
    generated: Path,
    backend: str,
    binary: Path,
    audit: bool,
    force_move: bool,
) -> None:
    """
    Compile generated C or LLVM code into an executable with the selected runtime and build options.

    Parameters:
        clang (str): Path to the Clang compiler.
        repo (Path): Working directory for the compilation command.
        runtime_root (Path): Directory containing the runtime source files.
        generated (Path): Generated source file to compile.
        backend (str): Backend that produced the generated source.
        binary (Path): Output path for the compiled executable.
        audit (bool): Whether to enable word-concatenation auditing.
        force_move (bool): Whether to enable forced-move concatenation behavior.
    """
    compile_flags = ["-g", "-O1"]
    if backend == "llvm":
        compile_flags.append("-DFREAK_RUNTIME_OWNERSHIP_AUDIT=1")
        sources = ("freak_llvm_runtime.c", "freak_runtime.c")
    else:
        compile_flags.append("-DFREAK_C_RUNTIME_OWNERSHIP_AUDIT=1")
        sources = ("freak_runtime.c",)
    if audit:
        compile_flags.append("-DFREAK_WORD_CONCAT_AUDIT=1")
    if force_move:
        compile_flags.append("-DFREAK_WORD_CONCAT_FORCE_MOVE=1")
    if sys.platform != "win32":
        compile_flags.extend(["-fsanitize=address", "-fno-omit-frame-pointer"])
    runtime_objs = foundation.cached_runtime_objects(
        clang=clang,
        repo=repo,
        runtime_root=runtime_root,
        sources=sources,
        cflags=tuple(compile_flags),
    )
    command = [
        clang,
        *compile_flags,
        "-o",
        str(binary),
        str(generated),
        *(str(obj) for obj in runtime_objs),
        "-I",
        str(runtime_root),
        *foundation.fast_linker_flags(),
    ]
    if sys.platform == "win32":
        command.append("-lws2_32")
    else:
        command.append("-lm")
    compiled = run(command, repo)
    assert compiled.returncode == 0, compiled.stdout + compiled.stderr


def main() -> int:
    """
    Run the V3 word concatenation regression tests for the C and LLVM backends.

    Returns:
        int: Zero when all regression checks pass.
    """
    parser = argparse.ArgumentParser()
    parser.add_argument("freak", type=Path)
    parser.add_argument(
        "--runtime-root",
        type=Path,
        help="runtime payload to compile (defaults to the repository runtime)",
    )
    parser.add_argument(
        "--measure-only",
        action="store_true",
        help="print the pre-optimization deterministic work baseline",
    )
    args = parser.parse_args()

    repo = Path(__file__).resolve().parents[1]
    runtime_root = (
        args.runtime_root.resolve()
        if args.runtime_root is not None
        else (repo / "freakc" / "runtime").resolve()
    )
    assert (runtime_root / "freak_runtime.c").is_file(), runtime_root
    assert (runtime_root / "freak_llvm_runtime.c").is_file(), runtime_root
    freak = args.freak.resolve()
    assert freak.is_file(), freak
    clang = os.environ.get("FREAK_CLANG") or shutil.which("clang")
    assert clang, "clang is required for the concat regression"

    expected_bytes = b"s" + (b"x" * APPENDS)
    expected_stdout = [str(len(expected_bytes)), str(stable_checksum(expected_bytes))]

    with tempfile.TemporaryDirectory(prefix="freak-v3-word-concat-") as tmp:
        root = Path(tmp)
        for backend, flag, suffix in (("c", "--c", ".c"), ("llvm", "--llvm", ".ll")):
            source = root / f"scaling_{backend}.fk"
            source.write_text(SCALING_PROGRAM, encoding="utf-8")
            transpiled = run([str(freak), "transpile", str(source), flag], repo)
            assert transpiled.returncode == 0, transpiled.stdout + transpiled.stderr
            generated = Path(str(source) + suffix)
            generated_text = generated.read_text(encoding="utf-8")
            if not args.measure_only:
                helper = (
                    "freak_word_append_owned("
                    if backend == "c"
                    else "call i64 @freak_llvm_word_append_owned("
                )
                assert codegen_call_count(generated_void_body(
                    generated_text, backend, "__freak_user_main"
                ), helper) > 0, generated_text

            modes = (False,) if args.measure_only else (False, True)
            for force_move in modes:
                mode = "move" if force_move else "normal"
                binary = root / (
                    f"scaling_{backend}_{mode}.exe"
                    if sys.platform == "win32"
                    else f"scaling_{backend}_{mode}"
                )
                compile_generated(
                    clang=clang,
                    repo=repo,
                    runtime_root=runtime_root,
                    generated=generated,
                    backend=backend,
                    binary=binary,
                    audit=True,
                    force_move=force_move,
                )
                executed = run([str(binary)], root, sanitizer_env())
                assert executed.returncode == 0, executed.stdout + executed.stderr
                assert executed.stdout.strip().splitlines() == expected_stdout, executed.stdout
                match = AUDIT_RE.search(executed.stderr)
                assert match, executed.stderr
                stats = tuple(int(value) for value in match.groups())
                concat_calls, append_calls, allocations, growths, copied_bytes = stats
                print(
                    f"{backend}/{mode}: concat_calls={concat_calls} "
                    f"append_calls={append_calls} allocations={allocations} "
                    f"growths={growths} copied_bytes={copied_bytes}"
                )
                if args.measure_only:
                    expected_quadratic = APPENDS * (APPENDS + 3) // 2
                    assert stats == (APPENDS, 0, APPENDS, 0, expected_quadratic), stats
                else:
                    assert concat_calls == 0, stats
                    assert append_calls == APPENDS, stats
                    assert allocations == growths, stats
                    assert 1 <= growths <= 16, stats
                    assert copied_bytes <= 4 * len(expected_bytes), stats
                assert "ownership audit found" not in executed.stderr
                assert "AddressSanitizer" not in executed.stderr

            if args.measure_only:
                continue

            correctness_source = root / f"correctness_{backend}.fk"
            correctness_source.write_text(CORRECTNESS_PROGRAM, encoding="utf-8")
            correctness_transpiled = run(
                [str(freak), "transpile", str(correctness_source), flag], repo
            )
            assert correctness_transpiled.returncode == 0, (
                correctness_transpiled.stdout + correctness_transpiled.stderr
            )
            correctness_generated = Path(str(correctness_source) + suffix)
            correctness_text = correctness_generated.read_text(encoding="utf-8")
            direct_append_marker = (
                "freak_word_append_owned(&"
                if backend == "c"
                else "call i64 @freak_llvm_word_append_owned("
            )
            correctness_body = generated_void_body(
                correctness_text, backend, "__freak_user_main"
            )
            assert codegen_call_count(correctness_body, direct_append_marker) == 5, (
                f"{backend} correctness case lost a direct append path"
            )
            correctness_binary = root / (
                f"correctness_{backend}.exe"
                if sys.platform == "win32"
                else f"correctness_{backend}"
            )
            compile_generated(
                clang=clang,
                repo=repo,
                runtime_root=runtime_root,
                generated=correctness_generated,
                backend=backend,
                binary=correctness_binary,
                audit=True,
                force_move=True,
            )
            correctness_executed = run(
                [str(correctness_binary)], root, sanitizer_env()
            )
            assert correctness_executed.returncode == 0, (
                correctness_executed.stdout + correctness_executed.stderr
            )
            assert correctness_executed.stdout.strip().splitlines() == [
                "ab123456789ab123456789",
                "ab123456789ab123456789123456789heapsuffix",
                "ab123456789ab123456789123456789heapsuffixyz",
                "yz",
                "borrowed",
                "borrowed!",
                "borrowed",
            ]
            assert "ownership audit found" not in correctness_executed.stderr
            match = AUDIT_RE.search(correctness_executed.stderr)
            assert match, correctness_executed.stderr
            correctness_stats = tuple(int(value) for value in match.groups())
            expected_correctness_prefix = {
                "c": (1, 9, 7, 6),
                "llvm": (5, 5, 8, 3),
            }[backend]
            assert correctness_stats[:4] == expected_correctness_prefix, (
                correctness_stats
            )

            additional_scaling = [("global", GLOBAL_SCALING_PROGRAM)]
            if backend == "llvm":
                additional_scaling.append(("field", FIELD_SCALING_PROGRAM))
            for scaling_name, scaling_program in additional_scaling:
                extra_source = root / f"scaling_{backend}_{scaling_name}.fk"
                extra_source.write_text(scaling_program, encoding="utf-8")
                extra_transpiled = run(
                    [str(freak), "transpile", str(extra_source), flag], repo
                )
                assert extra_transpiled.returncode == 0, (
                    extra_transpiled.stdout + extra_transpiled.stderr
                )
                extra_generated = Path(str(extra_source) + suffix)
                extra_text = extra_generated.read_text(encoding="utf-8")
                helper = (
                    "freak_word_append_owned("
                    if backend == "c"
                    else "call i64 @freak_llvm_word_append_owned("
                )
                scaling_symbol = (
                    standalone_task_symbol("work")
                    if scaling_name == "field" else "__freak_user_main"
                )
                assert codegen_call_count(generated_void_body(
                    extra_text, backend, scaling_symbol
                ), helper) > 0, extra_text
                extra_binary = root / (
                    f"scaling_{backend}_{scaling_name}.exe"
                    if sys.platform == "win32"
                    else f"scaling_{backend}_{scaling_name}"
                )
                compile_generated(
                    clang=clang,
                    repo=repo,
                    runtime_root=runtime_root,
                    generated=extra_generated,
                    backend=backend,
                    binary=extra_binary,
                    audit=True,
                    force_move=True,
                )
                # Shape ownership is now executable: never suppress leak checks.
                extra_run = run([str(extra_binary)], root, sanitizer_env())
                assert extra_run.returncode == 0, extra_run.stdout + extra_run.stderr
                extra_expected = expected_stdout + (["0", "0", "0"] if scaling_name == "field" else [])
                assert extra_run.stdout.strip().splitlines() == extra_expected, extra_run.stdout
                match = AUDIT_RE.search(extra_run.stderr)
                assert match, extra_run.stderr
                stats = tuple(int(value) for value in match.groups())
                assert stats[0] == 0, stats
                assert stats[1] == APPENDS, stats
                assert stats[2] == stats[3], stats
                assert 1 <= stats[3] <= 16, stats
                assert stats[4] <= 4 * len(expected_bytes), stats
                assert "ownership audit found" not in extra_run.stderr
                assert "AddressSanitizer" not in extra_run.stderr
                print(
                    f"{backend}/{scaling_name}/move: concat_calls={stats[0]} "
                    f"append_calls={stats[1]} allocations={stats[2]} "
                    f"growths={stats[3]} copied_bytes={stats[4]}"
                )

            field_source = root / f"field_owned_suffix_{backend}.fk"
            field_source.write_text(FIELD_CORRECTNESS_PROGRAM, encoding="utf-8")
            field_transpiled = run(
                [str(freak), "transpile", str(field_source), flag], repo
            )
            assert field_transpiled.returncode == 0, (
                field_transpiled.stdout + field_transpiled.stderr
            )
            field_generated = Path(str(field_source) + suffix)
            field_text = field_generated.read_text(encoding="utf-8")
            field_body = generated_void_body(
                field_text, backend, standalone_task_symbol("work")
            )
            if backend == "llvm":
                assert codegen_call_count(field_body, "call i64 @freak_llvm_word_append_owned(") == 2, (
                    "LLVM field correctness case lost a direct append path"
                )
            else:
                assert codegen_call_count(field_body, "freak_word_concat_consuming(__freak_concat_left, __freak_concat_right, true, true)") == 2
                assert codegen_call_count(field_body, "freak_v3_shape_set_word(") > 0
            field_binary = root / (
                f"field_owned_suffix_{backend}.exe"
                if sys.platform == "win32"
                else f"field_owned_suffix_{backend}"
            )
            compile_generated(
                clang=clang,
                repo=repo,
                runtime_root=runtime_root,
                generated=field_generated,
                backend=backend,
                binary=field_binary,
                audit=True,
                force_move=True,
            )
            field_run = run([str(field_binary)], root, sanitizer_env())
            assert field_run.returncode == 0, field_run.stdout + field_run.stderr
            assert field_run.stdout.strip().splitlines() == [
                "seed12345678901heapsuffix",
                "1", "0", "0", "0",
            ], field_run.stdout
            match = AUDIT_RE.search(field_run.stderr)
            assert match, field_run.stderr
            field_stats = tuple(int(value) for value in match.groups())
            # C consumes three staged concatenations; LLVM retains two direct
            # field append calls plus the suffix task's ordinary concatenation.
            expected_field_prefix = {"c": (0, 3, 3, 3), "llvm": (1, 2, 3, 2)}[backend]
            assert field_stats[:4] == expected_field_prefix, field_stats
            assert "ownership audit found" not in field_run.stderr
            assert "AddressSanitizer" not in field_run.stderr
        overflow_source = root / "concat_overflow.c"
        overflow_source.write_text(OVERFLOW_PROBE, encoding="utf-8")
        overflow_binary = root / (
            "concat_overflow.exe" if sys.platform == "win32" else "concat_overflow"
        )
        overflow_command = [
            clang,
            "-O1",
            "-o",
            str(overflow_binary),
            str(overflow_source),
            str(runtime_root / "freak_runtime.c"),
            "-I",
            str(runtime_root),
        ]
        if sys.platform == "win32":
            overflow_command.append("-lws2_32")
        else:
            overflow_command.append("-lm")
        overflow_compiled = run(overflow_command, repo)
        assert overflow_compiled.returncode == 0, (
            overflow_compiled.stdout + overflow_compiled.stderr
        )
        for mode, expected_error in (
            ("concat", "word concatenation size overflow"),
            ("append", "word append size overflow"),
        ):
            command = [str(overflow_binary)]
            if mode == "append":
                command.append("append")
            overflow_run = run(command, root)
            assert overflow_run.returncode != 0, mode
            assert expected_error in overflow_run.stderr, overflow_run.stderr

    if args.measure_only:
        print("V3 word concat deterministic baseline: PASS")
    else:
        print("V3 word concat linear scaling: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
