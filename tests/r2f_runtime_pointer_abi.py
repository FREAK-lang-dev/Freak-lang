#!/usr/bin/env python3
"""Check ABI-1 pointer lowering through the opt-in V3.5 compiler executable."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

TARGET = "x86_64-unknown-linux-gnu"
HERE = Path(__file__).resolve().parent / "fixtures" / "r2f-pointer-abi"
MODE = ("--runtime-library-r15", "--strict-borrow", f"--target={TARGET}")
EXPECTED_FACTS = """FREAK-RUNTIME-LIBRARY-ABI-1
import|r2f_native_observe|i64|opaque_const_ptr,i64,i64,i64,i64,opaque_const_ptr
import|r2f_native_tag|i64|opaque_const_ptr
export|r2f_pointer_dispatch|i64|i64,opaque_const_ptr,i64,i64,i64,opaque_const_ptr
export|r2f_pointer_dispatch_tag|i64|opaque_const_ptr
export|r2f_pointer_constant|i64|opaque_const_ptr
"""

IMPORT = "extern task r2f_native_tag(arg: opaque_const_ptr) -> int\n"
DECL = "task r2f_wrapper(p: opaque_const_ptr) -> int"
NEGATIVE = {
    "pointer-result": (
        "task r2f_wrapper(p: opaque_const_ptr) -> opaque_const_ptr { give back p }",
        "borrowed parameter only",
    ),
    "pointer-import-result": (
        "extern task r2f_native(arg: int) -> opaque_const_ptr\n"
        "task r2f_wrapper() -> int { give back 0 }",
        "borrowed parameter only",
    ),
    "pointer-storage": (DECL + " { pilot q = p; give back 3 }", "local storage"),
    "pointer-return-value": (DECL + " { give back p }", "must return an int expression"),
    "pointer-arithmetic": (DECL + " { give back p ^ 1 }", "must return an int expression"),
    "pointer-read": (DECL + " { give back p.read() }", "must return an int expression"),
    "pointer-compare": (DECL + " { give back p == p }", "must return an int expression"),
    "integer-as-pointer": (
        IMPORT + DECL + " { give back r2f_native_tag(0) }",
        "must be an original opaque_const_ptr parameter",
    ),
    "scalar-as-pointer": (
        IMPORT + "task r2f_wrapper(p: int) -> int { give back r2f_native_tag(p) }",
        "must be an original opaque_const_ptr parameter",
    ),
    "pointer-as-integer": (
        "extern task r2f_native_tag(arg: int) -> int\n" + DECL
        + " { give back r2f_native_tag(p) }",
        "must be an int parameter or pure int expression",
    ),
    "pointer-arity": (
        IMPORT + DECL + " { give back r2f_native_tag() }", "exact positional argument list",
    ),
    "pointer-cast": (
        IMPORT + DECL + " { give back r2f_native_tag(word_to_int(p)) }",
        "must be an original opaque_const_ptr parameter",
    ),
    "missing-import": (DECL + " { give back r2f_native_tag(p) }", "declared bare extern task import"),
    "unused-import": (IMPORT + DECL + " { give back 0 }", "unused standalone runtime import"),
    "app-startup": ("task main() -> int { give back 0 }", "ASCII r2f_ identifiers"),
    "extern-c-block": (
        'extern [C] { task r2f_native_tag(arg: c_int) -> c_int }\n'
        + DECL + " { give back 0 }",
        "only bare extern task declarations",
    ),
    "pointer-container": (
        "task r2f_container(p: List<opaque_const_ptr>) -> int { give back 0 }",
        "require int or borrowed opaque_const_ptr",
    ),
}


def run(cmd, cwd, *, expect=None):
    cmd = [str(x) for x in cmd]
    proc = subprocess.run(cmd, cwd=cwd, text=True, capture_output=True, timeout=60, check=False)
    if expect is None:
        assert proc.returncode == 0, (cmd, proc.stdout, proc.stderr)
    else:
        assert proc.returncode != 0 and expect in proc.stdout + proc.stderr, (
            cmd, expect, proc.stdout, proc.stderr
        )
    return proc.stdout


def exercise(compiler, gcc, clang, work, backend):
    work.mkdir()
    ext = "c" if backend == "c" else "ll"
    for name in ("pointer.fk", "abi.h", "consumer.c"):
        shutil.copyfile(HERE / name, work / name)
    source = "pointer.fk"
    checked = work / f"{source}.r2f-check"
    emitted = work / f"{source}.r2f-emit"
    output = emitted / f"{source}.{ext}"
    facts = emitted / "abi"
    command = [compiler, source, f"--{backend}", *MODE]
    run([*command, "--runtime-check-only"], work)
    assert not emitted.exists()
    assert (checked / "abi").read_text() == EXPECTED_FACTS
    run(command, work)
    text = output.read_text()
    assert facts.read_text() == EXPECTED_FACTS
    assert (checked / "abi").read_text() == EXPECTED_FACTS
    old_c = work / f"{source}.c"
    old_c.write_text("unrelated neighboring file")
    run([*command, "--invalid-option"], work, expect="requires one explicit")
    run(command, work, expect="destination already exists")
    run([*command, "--runtime-check-only"], work, expect="destination already exists")
    assert output.read_text() == text
    assert facts.read_text() == EXPECTED_FACTS
    assert (checked / "abi").read_text() == EXPECTED_FACTS
    assert old_c.read_text() == "unrelated neighboring file"
    assert not list(work.glob("freak-r2f-stage-*"))
    assert "main(" not in text and "freak_runtime.h" not in text
    if backend == "llvm":
        assert f'target triple = "{TARGET}"' in text
        assert "declare i64 @r2f_native_observe(ptr, i64, i64, i64, i64, ptr)" in text
        assert "define i64 @r2f_pointer_dispatch(i64 %p0, ptr %p1, i64 %p2, i64 %p3, i64 %p4, ptr %p5)" in text
        assert re.search(r"call i64 @r2f_native_observe\(ptr %p5, i64 %p0, i64 %p4, i64 %t\d+, i64 %p3, ptr %p1\)", text)
        assert not any(bad in text for bad in ("inttoptr", "ptrtoint", "nonnull", "alloca", "load ", "store "))
    else:
        assert text.count("const void *") == 7
        assert "intptr_t" not in text and "uintptr_t" not in text

    for opt in ("-O0", "-O2"):
        cc = [gcc, "-std=c11", "-Werror", "-Wall", "-include", "abi.h"] if backend == "c" else [
            clang, f"--target={TARGET}", "-Werror",
        ]
        run([*cc, opt, "-fPIC", "-fno-stack-protector", "-c", output, "-o", "pointer.o"], work)
        undefined = run(["nm", "-u", "pointer.o"], work)
        assert {line.split()[-1] for line in undefined.splitlines()} == {
            "r2f_native_observe", "r2f_native_tag"
        }
        run([gcc, "-std=c11", "-Werror", "-Wall", "consumer.c", "pointer.o", "-o", "consumer"], work)
        summary = run([work / "consumer"], work)
        print(f"{backend} {opt}: {summary.strip()}")

    for label, (bad, expected) in NEGATIVE.items():
        name = f"{label}.fk"
        (work / name).write_text(bad + "\n")
        stale_code = work / f"{name}.{ext}"
        stale_facts = work / f"{name}.r2f-abi"
        stale_code.write_text("previous emitter output")
        stale_facts.write_text(EXPECTED_FACTS)
        run([compiler, name, f"--{backend}", *MODE], work, expect=expected)
        assert not (work / f"{name}.r2f-emit").exists(), label
        assert not (work / f"{name}.r2f-check").exists(), label
        assert stale_code.read_text() == "previous emitter output", label
        assert stale_facts.read_text() == EXPECTED_FACTS, label

    # The parameter name is not a new scalar or pointer type in application builds.
    name = "application-pointer.fk"
    (work / name).write_text(DECL + " { give back 0 }\ntask main() {}\n")
    run([compiler, name, f"--{backend}"], work, expect="unknown or non-value type")
    assert not (work / f"{name}.{ext}").exists()
    assert not (work / f"{name}.r2f-abi").exists()
    print(f"{backend}: {len(NEGATIVE)} sandbox ABI negatives plus ordinary-app isolation")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", required=True, type=Path)
    parser.add_argument("--clang", default="clang")
    parser.add_argument("--gcc", default="gcc")
    args = parser.parse_args()
    assert os.uname().machine == "x86_64" and os.uname().sysname == "Linux"
    gcc, clang = (Path(shutil.which(x) or x).resolve(strict=True) for x in (args.gcc, args.clang))
    with tempfile.TemporaryDirectory(prefix="r2f-pointer-abi-") as work:
        for backend in ("c", "llvm"):
            exercise(args.compiler.resolve(strict=True), gcc, clang, Path(work) / backend, backend)


if __name__ == "__main__":
    main()
