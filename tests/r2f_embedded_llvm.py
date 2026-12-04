#!/usr/bin/env python3
"""Exercise both standalone LLVM object routes through the actual compiler stage."""

import argparse
import os
from pathlib import Path
import platform
import shutil
import stat
import subprocess
import tempfile

from r2f_runtime_pointer_abi import EXPECTED_FACTS, HERE, MODE, NEGATIVE

ROUTES = ("embedded-text", "native-irbuilder")
SCALARS = """
task r2f_shift_edge(v: int, n: int) -> int {
    give back (v >> n) ^ (v << n)
}
task r2f_fold_constant() -> int {
    give back 9223372036854775807 << 63
}
"""
FACTS = (EXPECTED_FACTS + "export|r2f_shift_edge|i64|i64,i64\n"
         + "export|r2f_fold_constant|i64|\n").encode()


def run(argv, work, *, error=None, stage=False):
    argv = [str(x) for x in argv]
    environment = (dict(PATH="", LC_ALL="C", LANG="C", HOME=str(work), TMPDIR=str(work))
                   if stage else None)
    proc = subprocess.run(argv, cwd=work, env=environment, stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, timeout=30)
    summary = proc.stdout + proc.stderr
    if error is None:
        assert proc.returncode == 0, (argv, proc.returncode, summary)
    else:
        assert proc.returncode != 0 and error in summary, (argv, proc.returncode, summary)
    return proc.stdout


def stage_command(producer, source, route, opt):
    return [*producer, source, "--llvm", *MODE, f"--runtime-object={route}", f"--runtime-opt={opt}"]


def check_trace(trace):
    # Under -f, strace prefixes the pid. A native object must be compiled
    # inside the original process, with no attempt to exec a tool.
    calls = [line for line in trace.read_text().splitlines() if "execve" in line]
    assert len(calls) == 1 and ' = 0' in calls[0], calls


def exercise(producer, gcc, nm, tracer, work, backend):
    test_source = (HERE / "pointer.fk").read_text() + SCALARS
    consumer = (HERE / "consumer.c").read_text().replace(
        "int main(void) {",
        "extern int64_t r2f_shift_edge(int64_t value, int64_t count);\n"
        "extern int64_t r2f_fold_constant(void);\n\n"
        "int main(void) {\n"
        "    if (r2f_shift_edge(INT64_MIN, 64) != 0 ||\n"
        "        r2f_shift_edge(INT64_MIN, -1) != -1 ||\n"
        "        r2f_shift_edge(-1, 65) != 1 ||\n"
        "        r2f_fold_constant() != INT64_MIN) return 3;",
    )
    for opt in ("0", "2", "3"):
        objects = []
        # Path changes (including the filename) must not affect the artifact.
        for index, filename in enumerate(("pointer.fk", "elsewhere.fk")):
            build = work / f"{backend}-O{opt}-{index}"
            build.mkdir()
            source = build / filename
            source.write_text(test_source)
            generation = build / (source.name + ".r2f-emit")
            obj = generation / "lowered.o"
            abi = generation / "abi"
            checked = build / (source.name + ".r2f-check")
            if index == 0:
                run([*producer, source.name, "--llvm", *MODE, "--runtime-check-only"], build, stage=True)
                assert {p.name for p in build.iterdir()} == {source.name, checked.name}
                assert {p.name for p in checked.iterdir()} == {"abi"}
                assert (checked / "abi").read_bytes() == FACTS
            trace = build / "strace.log"
            cmd = stage_command(producer, source.name, backend, opt)
            if tracer and index == 0:
                cmd = [tracer, "-qq", "-f", "-e", "trace=execve,execveat", "-o", trace, *cmd]
            run(cmd, build, stage=True)
            if trace.exists():
                check_trace(trace)
                trace.unlink()
            expected = {source.name, generation.name} | ({checked.name} if index == 0 else set())
            assert {p.name for p in build.iterdir()} == expected
            assert {p.name for p in generation.iterdir()} == {"abi", "lowered.o"}
            assert obj.stat().st_nlink == 1 and stat.S_ISREG(obj.stat().st_mode)
            data = obj.read_bytes()
            assert data[:7] == b"\x7fELF\x02\x01\x01" and data[16:20] == b"\x01\x00\x3e\x00"
            assert abi.read_bytes() == FACTS
            objects.append(data)
            if index == 0:
                undefined = run([nm, "-u", obj], build)
                defined = run([nm, "--defined-only", "-g", obj], build)
                assert {line.split()[-1] for line in undefined.splitlines()} == {
                    "r2f_native_observe", "r2f_native_tag"
                }
                assert {line.split()[-1] for line in defined.splitlines()} == {
                    "r2f_pointer_dispatch", "r2f_pointer_dispatch_tag",
                    "r2f_pointer_constant", "r2f_shift_edge", "r2f_fold_constant",
                }
                shutil.copyfile(HERE / "abi.h", build / "abi.h")
                (build / "consumer.c").write_text(consumer)
                run([gcc, "-std=c11", "-Werror", "-Wall", "consumer.c", obj, "-o", "consumer"], build)
                print(f"{backend} O{opt}: " + run([build / "consumer"], build).strip())
        assert objects[0] == objects[1], (backend, opt, "nondeterministic object")

    negatives = work / backend
    negatives.mkdir()
    for label, (bad, expected) in NEGATIVE.items():
        source = negatives / f"{label}.fk"
        source.write_text(bad + "\n")
        obj = source.with_suffix(".o")
        abi = source.with_suffix(".fk.r2f-abi")
        obj.write_text("stale object")
        abi.write_bytes(FACTS)
        run(stage_command(producer, source.name, backend, "0"), negatives, error=expected, stage=True)
        assert obj.read_text() == "stale object" and abi.read_bytes() == FACTS
        assert not (negatives / (source.name + ".r2f-emit")).exists()
    for opt in ("1", "02", "9", "2 --runtime-opt=3"):
        source = negatives / "bad-profile.fk"
        source.write_text(SCALARS)
        run(stage_command(producer, source.name, backend, opt), negatives,
            error="standalone compilation requires", stage=True)
        assert not source.with_suffix(".o").exists()
        assert not (negatives / (source.name + ".r2f-emit")).exists()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", required=True, type=Path)
    parser.add_argument("--cli-stage", action="store_true", help="use installed freak's private stage")
    parser.add_argument("--disabled-compiler", type=Path, help="test the default-build fail-closed stub")
    parser.add_argument("--gcc", default="/usr/bin/gcc")
    parser.add_argument("--nm", default="/usr/bin/nm")
    parser.add_argument("--strace", type=Path, help="also verify no execve beyond the compiler")
    args = parser.parse_args()
    assert platform.system() == "Linux" and platform.machine() == "x86_64"
    stage = ["__runtime-library-stage"] if args.cli_stage else []
    producer = [args.compiler.resolve(strict=True), *stage]
    with tempfile.TemporaryDirectory(prefix="r2f-embedded-llvm-") as path:
        work = Path(path)
        if args.disabled_compiler:
            disabled = work / "disabled"
            disabled.mkdir()
            source = disabled / "test.fk"
            source.write_text(SCALARS)
            for backend in ROUTES:
                run(stage_command([args.disabled_compiler.resolve(strict=True), *stage], source.name, backend, "0"),
                    disabled, error="standalone embedded LLVM is unavailable", stage=True)
                assert {item.name for item in disabled.iterdir()} == {source.name}
        for backend in ROUTES:
            exercise(producer, args.gcc, args.nm, args.strace, work, backend)
    print("Both routes preserve ABI facts, reject out-of-scope inputs and emit deterministic standalone ELF.")


if __name__ == "__main__":
    main()
