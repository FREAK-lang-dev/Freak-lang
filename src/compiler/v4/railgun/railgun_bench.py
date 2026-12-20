"""RAILGUN before/after numbers (x86-64 Linux), as src/compiler/v4/railgun/AGENTS.md asks
for on every RAILGUN change.

Runtime: bench/fib_collatz_bench.fk (fib(32) + Collatz 1..1M) is compiled by V4 to
its module once, then built by Clang -O0, Clang -O2, RAILGUN plus the system
assembler, and RAILGUN's rgir routes (SLAMFIRE, CONDENSER, MAGNETO, APFSDS).
All must print the same thing; the best of N wall times is reported.

Compile: RAILGUN (built by V4 + Clang -O2, by itself, and through APFSDS) on its own module,
against Clang -O0 and -O2 on the same module, as assembly text and as an object
written by MUZZLE (-o). Clang's assembler time on RAILGUN's text is listed apart:
the text route needs it, the MUZZLE route does not.

    python -B -u src/compiler/v4/railgun/railgun_bench.py [--runs 5]
"""
from __future__ import annotations

import argparse
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import time

V4_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(V4_ROOT / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import build_v4  # noqa: E402
import llvm_inprocess_gate as inprocess  # noqa: E402
import llvm_module_gate  # noqa: E402
import railgun_gate as gate  # noqa: E402

BENCH_SOURCE = Path(__file__).resolve().parent / "bench" / "fib_collatz_bench.fk"
WORK = gate.WORK / "bench"


def best_of(command: list[str], runs: int) -> tuple[float, str]:
    """Best wall time in ms and the stdout of the last run."""
    best = float("inf")
    out = ""
    for _ in range(runs):
        started = time.perf_counter()
        ran = subprocess.run(command, capture_output=True, text=True, timeout=600)
        elapsed = (time.perf_counter() - started) * 1000
        if ran.returncode != 0:
            raise RuntimeError(f"{command[0]} failed ({ran.returncode}): {(ran.stdout + ran.stderr)[-800:]}")
        best = min(best, elapsed)
        out = ran.stdout
    return best, out


def checked(command: list[str], label: str) -> None:
    ran = subprocess.run(command, capture_output=True, text=True, timeout=600)
    if ran.returncode != 0:
        raise RuntimeError(f"{label} failed:\n{(ran.stdout + ran.stderr)[-2000:]}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--runs", type=int, default=5)
    args = parser.parse_args()
    clang = shutil.which("clang")
    if clang is None:
        parser.error("clang is required")
    triple = build_v4.host_target()
    # The SLAMFIRE and CONDENSER rows lower System V code only so far.
    if triple != gate.LINUX_TRIPLE or platform.machine() not in ("x86_64", "AMD64"):
        print(f"railgun-bench: the bench runs on {gate.LINUX_TRIPLE}; host is {triple}")
        return 0
    inprocess.Mode.work = gate.WORK
    compiler = build_v4.bootstrap(clang)
    runtime = inprocess.runtime_objects(clang)
    railgun = gate.build_railgun(clang)
    self_built = gate.self_build(clang, railgun, runtime)
    # the RAILGUN the gate's self-build linked from its own --release object
    release_built = gate.exe(gate.WORK / "self" / "railgun-release")
    own_module = gate.WORK / "self" / "railgun.ll"
    if WORK.exists():
        shutil.rmtree(WORK)
    WORK.mkdir(parents=True)

    _, module = llvm_module_gate.run_compiler(compiler, BENCH_SOURCE, triple, "strict", check=False)
    module_path = WORK / "bench.ll"
    module_path.write_text(module, encoding="utf-8")
    exes: dict[str, Path] = {}
    for name, opt in (("clang -O0", "-O0"), ("clang -O2", "-O2")):
        obj = WORK / f"bench{opt}.o"
        checked([clang, "-w", opt, "-c", "-x", "ir", str(module_path), "-o", str(obj)], name)
        exes[name] = WORK / f"bench{opt}"
        if inprocess.link(clang, [obj, *runtime], exes[name]).returncode != 0:
            raise RuntimeError(f"{name} build did not link")
    shot = subprocess.run([str(self_built), str(module_path)], capture_output=True, text=True, timeout=600)
    if shot.returncode != 0:
        raise RuntimeError(f"RAILGUN refused the bench: {shot.stdout[-500:]}")
    (WORK / "bench.s").write_text(shot.stdout, encoding="utf-8")
    checked([clang, "-c", "-x", "assembler", str(WORK / "bench.s"), "-o", str(WORK / "bench-rg.o")], "assemble")
    exes["RAILGUN"] = WORK / "bench-rg"
    if inprocess.link(clang, [WORK / "bench-rg.o", *runtime], exes["RAILGUN"]).returncode != 0:
        raise RuntimeError("RAILGUN build did not link")
    checked([str(self_built), "--import", str(module_path), "-o", str(WORK / "bench-sf.o")], "SLAMFIRE")
    exes["RAILGUN rgir + SLAMFIRE"] = WORK / "bench-sf"
    if inprocess.link(clang, [WORK / "bench-sf.o", *runtime], exes["RAILGUN rgir + SLAMFIRE"]).returncode != 0:
        raise RuntimeError("SLAMFIRE build did not link")
    checked([str(self_built), "--import", str(module_path), "--condense", "-o", str(WORK / "bench-cd.o")], "CONDENSER")
    exes["RAILGUN rgir + CONDENSER"] = WORK / "bench-cd"
    if inprocess.link(clang, [WORK / "bench-cd.o", *runtime], exes["RAILGUN rgir + CONDENSER"]).returncode != 0:
        raise RuntimeError("CONDENSER build did not link")
    checked([str(self_built), "--import", str(module_path), "--condense", "--magneto", "-o", str(WORK / "bench-mg.o")], "MAGNETO")
    exes["RAILGUN CONDENSER + MAGNETO"] = WORK / "bench-mg"
    if inprocess.link(clang, [WORK / "bench-mg.o", *runtime], exes["RAILGUN CONDENSER + MAGNETO"]).returncode != 0:
        raise RuntimeError("MAGNETO build did not link")
    checked([str(self_built), "--import", str(module_path), *gate.RELEASE, "-o", str(WORK / "bench-rel.o")], "APFSDS")
    exes["RAILGUN APFSDS (--release)"] = WORK / "bench-rel"
    if inprocess.link(clang, [WORK / "bench-rel.o", *runtime], exes["RAILGUN APFSDS (--release)"]).returncode != 0:
        raise RuntimeError("APFSDS build did not link")

    print(f"railgun-bench runtime: {BENCH_SOURCE.name} (best of {args.runs})")
    expected = None
    for name, exe in exes.items():
        ms, out = best_of([str(exe)], args.runs)
        if expected is None:
            expected = out
        elif out != expected:
            raise RuntimeError(f"{name} printed {out!r}, Clang -O0 printed {expected!r}")
        print(f"  {name:<28} {ms / 1000:6.2f} s")

    # RAILGUN itself built by Clang -O0 (the slice 3 gate compares APFSDS's
    # build against it); the V4 build above links at -O2
    own0_obj = WORK / "railgun-O0.o"
    checked([clang, "-w", "-O0", "-c", "-x", "ir", str(own_module), "-o", str(own0_obj)], "RAILGUN at -O0")
    clang_o0_built = gate.exe(WORK / "railgun-O0")
    kernels = gate.kernel_objects(clang, WORK)
    if inprocess.link(clang, [own0_obj, *kernels, *runtime], clang_o0_built).returncode != 0:
        raise RuntimeError("RAILGUN built by Clang -O0 did not link")
    lines = own_module.read_text(encoding="utf-8").count("\n")
    print(f"railgun-bench compile: RAILGUN's own module ({lines} lines of LLVM text, best of {args.runs})")
    asm = WORK / "own.s"
    rows = (
        ("RAILGUN (V4-built)", [str(railgun), str(own_module)]),
        ("RAILGUN (self-built)", [str(self_built), str(own_module)]),
        ("RAILGUN -o (V4-built)", [str(railgun), str(own_module), "-o", str(WORK / "own-mz.o")]),
        ("RAILGUN -o (Clang -O0-built)", [str(clang_o0_built), str(own_module), "-o", str(WORK / "own-mz.o")]),
        ("RAILGUN -o (self-built)", [str(self_built), str(own_module), "-o", str(WORK / "own-mz.o")]),
        ("RAILGUN --import (rgir text)", [str(railgun), "--import", str(own_module)]),
        ("RAILGUN --import -o", [str(railgun), "--import", str(own_module), "-o", str(WORK / "own-sf.o")]),
        ("RAILGUN --import --condense -o", [str(railgun), "--import", str(own_module), "--condense", "-o", str(WORK / "own-cd.o")]),
        ("RAILGUN ... --magneto -o", [str(railgun), "--import", str(own_module), "--condense", "--magneto", "-o", str(WORK / "own-mg.o")]),
        ("RAILGUN --import --release -o", [str(railgun), "--import", str(own_module), *gate.RELEASE, "-o", str(WORK / "own-rel.o")]),
        ("RAILGUN (APFSDS-built) -o", [str(release_built), str(own_module), "-o", str(WORK / "own-mz.o")]),
        ("clang -O0 -c", [clang, "-w", "-O0", "-c", "-x", "ir", str(own_module), "-o", str(WORK / "own0.o")]),
        ("clang -O2 -c", [clang, "-w", "-O2", "-c", "-x", "ir", str(own_module), "-o", str(WORK / "own2.o")]),
    )
    for name, command in rows:
        ms, out = best_of(command, args.runs)
        if name.startswith("RAILGUN") and "-o" not in command and "--import" not in command:
            asm.write_text(out, encoding="utf-8")
        print(f"  {name:<28} {ms:7.0f} ms")
    ms, _ = best_of([clang, "-c", "-x", "assembler", str(asm), "-o", str(WORK / "own-rg.o")], args.runs)
    print(f"  {'clang as on RAILGUN text':<28} {ms:7.0f} ms")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except RuntimeError as exc:
        print(f"railgun-bench FAILED {exc}", file=sys.stderr)
        sys.exit(1)
