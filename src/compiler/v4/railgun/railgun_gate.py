"""Differential gate for RAILGUN's first shot (x86-64 Linux).

RAILGUN is FREAK's own backend, written in FREAK and compiled by V4
(railgun/railgun.fk). Its first shot reads the LLVM text module V4 emits
and writes x86-64 assembly itself (Intel syntax, System V ABI); no LLVM
pass touches the code. The system assembler and linker still finish the
job until MUZZLE and FUSE exist.

Every native example is compiled once by V4 to its module for the host.
Then:

- LLVM route: Clang compiles the module at -O0, as V4 debug builds do;
- RAILGUN route: railgun turns the same module into a .s file, Clang
  assembles it.

Both objects link against the same runtime objects and run with no
arguments and empty stdin. The gate requires the same exit status, stdout
and stderr. A program codegen refuses for the host is listed, not failed.

Before the examples, RAILGUN builds itself: V4 compiles railgun.fk to a
module, the V4-built RAILGUN turns that module into assembly, and the
linked result (RAILGUN built by RAILGUN) must write the same assembly for
its own module, byte for byte: a fixed point. The examples then run
through the self-built RAILGUN.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import time

V4_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(V4_ROOT))

import build_v4  # noqa: E402
import check_v4 as checks  # noqa: E402
import llvm_inprocess_gate as inprocess  # noqa: E402
import llvm_module_gate  # noqa: E402

RAILGUN_SOURCE = Path(__file__).resolve().parent / "railgun.fk"
# Programs that pin a RAILGUN fix the examples do not cover; compared like
# the examples.
REGRESSIONS = Path(__file__).resolve().parent / "regressions"
# Inputs RAILGUN must refuse (exit status 1, a RAILGUN-FAIL line) instead
# of writing assembly: a module it cannot read, one cut off inside a
# function body, and a renamed symbol that would alias another.
REFUSALS = (
    ("unreadable module", None, "RAILGUN-FAIL cannot read "),
    ("truncated function", "define i64 @f() {\nentry:\n  ret i64 7\n",
     "RAILGUN-FAIL function body has no closing brace"),
    # A definition RAILGUN must rename (LLVM wrote its name with \HH escapes)
    # next to an external symbol already spelled like the renamed one.
    ("renamed symbol collision",
     'declare i64 @"rg$f$5cC3$5cA9"()\ndefine i64 @"f\\C3\\A9"() {\nentry:\n'
     '  %r = call i64 @"rg$f$5cC3$5cA9"()\n  ret i64 %r\n}\n',
     "RAILGUN-FAIL renamed symbol rg$f$5cC3$5cA9 collides"),
)
WORK = checks.RUNTIME_BUILD_ROOT / "railgun_gate"
# The first shot emits x86-64 System V assembly in ELF sections, so the gate
# runs only where that links: x86-64 Linux. Windows and AArch64 are later
# RAILGUN slices.
SUPPORTED_TRIPLE = "x86_64-unknown-linux-gnu"
# Same budgets as the in-process gate: examples finish in well under a second.
STEP_TIMEOUT_SECONDS = 300
STEP_MEMORY_LIMIT_MB = 2048


class Skipped(Exception):
    """No comparison is possible for this program (listed, not failed)."""


def build_railgun(clang: str) -> Path:
    """RAILGUN itself, compiled by V4 (bootstrap root scope: root pilot globals)."""
    output = WORK / "railgun"
    output.parent.mkdir(parents=True, exist_ok=True)
    built = checks.run_with_heartbeat(
        [sys.executable, "-u", str(V4_ROOT / "build_v4.py"), str(RAILGUN_SOURCE), "-o", str(output), "--bootstrap-root"],
        label="RAILGUN build", timeout_seconds=STEP_TIMEOUT_SECONDS, memory_limit_mb=STEP_MEMORY_LIMIT_MB,
    )
    if built.returncode != 0:
        raise RuntimeError(f"V4 did not build RAILGUN:\n{built.stdout[-3000:]}{built.stderr[-3000:]}")
    return output


def self_build(clang: str, railgun: Path, runtime: list[Path]) -> Path:
    """RAILGUN built by RAILGUN, checked to be a fixed point."""
    work = WORK / "self"
    work.mkdir(parents=True, exist_ok=True)
    module = work / "railgun.ll"
    built = run([sys.executable, "-u", str(V4_ROOT / "build_v4.py"), str(RAILGUN_SOURCE), "-o", str(module),
                 "--emit-llvm", "--bootstrap-root"], "RAILGUN module")
    if built.returncode != 0:
        raise RuntimeError(f"V4 did not emit RAILGUN's module:\n{built.stdout[-3000:]}{built.stderr[-3000:]}")
    first = run([str(railgun), str(module)], "RAILGUN (V4-built) on itself")
    if first.returncode != 0:
        raise RuntimeError(f"RAILGUN refused its own module: {first.stdout[-500:]}")
    assembly = work / "railgun.s"
    assembly.write_text(first.stdout, encoding="utf-8")
    obj = work / "railgun.o"
    made = run([clang, "-c", "-x", "assembler", str(assembly), "-o", str(obj)], "assemble RAILGUN")
    if made.returncode != 0:
        raise RuntimeError(f"RAILGUN's own assembly did not assemble:\n{made.stderr[-2000:]}")
    self_built = work / "railgun-self"
    linked = inprocess.link(clang, [obj, *runtime], self_built)
    if linked.returncode != 0:
        raise RuntimeError(f"RAILGUN built by RAILGUN did not link:\n{linked.stderr[-2000:]}")
    second = run([str(self_built), str(module)], "RAILGUN (self-built) on itself")
    if second.returncode != 0 or second.stdout != first.stdout:
        raise RuntimeError("RAILGUN built by RAILGUN is not a fixed point: its assembly for railgun.fk differs")
    lines = first.stdout.count("\n")
    print(f"railgun-gate self-build: fixed point ({lines} lines of assembly for its own module)")
    return self_built


def check_refusals(railgun: Path) -> None:
    work = WORK / "refusals"
    work.mkdir(parents=True, exist_ok=True)
    for name, text, wanted in REFUSALS:
        module = work / "module.ll"
        if text is None:
            module.unlink(missing_ok=True)
        else:
            module.write_text(text, encoding="utf-8")
        ran = run([str(railgun), str(module)], f"RAILGUN refusal: {name}")
        if ran.returncode != 1 or wanted not in ran.stdout:
            raise RuntimeError(f"RAILGUN did not refuse the {name} as expected:\n{ran.stdout[-1000:]}")
    print(f"railgun-gate refusals: {len(REFUSALS)} refused as expected")


def run(command: list[str], label: str) -> subprocess.CompletedProcess[str]:
    return checks.run_with_heartbeat(command, label=label, timeout_seconds=STEP_TIMEOUT_SECONDS,
                                     memory_limit_mb=STEP_MEMORY_LIMIT_MB)


def compare(clang: str, compiler: Path, railgun: Path, runtime: list[Path], source: Path, triple: str) -> str:
    try:
        _, module = llvm_module_gate.run_compiler(compiler, source, triple, llvm_module_gate.root_mode(source), check=False)
    except RuntimeError as exc:
        refusal = llvm_module_gate.NATIVE_REFUSAL.search(str(exc))
        if refusal is None:
            raise
        raise Skipped(f"{source.name}: refused by codegen: {refusal.group(1)}") from exc
    work = WORK / source.stem
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    module_path = work / "module.ll"
    module_path.write_bytes(module.encode("utf-8"))
    extra: list[Path] = []
    helpers = source.with_name(source.stem + inprocess.HELPERS_SUFFIX)
    if source.name in inprocess.EMBEDDED_HELPERS:
        helpers = work / (source.stem + inprocess.HELPERS_SUFFIX)
        helpers.write_text(inprocess.EMBEDDED_HELPERS[source.name], encoding="utf-8")
    if helpers.exists():
        helper_object = work / "helpers.o"
        built = run([clang, "-w", "-O2", "-c", str(helpers), "-o", str(helper_object)], f"helpers {helpers.name}")
        if built.returncode != 0:
            raise RuntimeError(f"{source.name}: helpers did not compile:\n{built.stderr}")
        extra.append(helper_object)
    llvm_object = work / "llvm.o"
    made = run([clang, "-w", "-O0", "-c", "-x", "ir", str(module_path), "-o", str(llvm_object)],
               f"LLVM route {source.name}")
    if made.returncode != 0:
        raise RuntimeError(f"{source.name}: Clang refused the module:\n{made.stderr[-2000:]}")
    assembly = work / "railgun.s"
    shot = run([str(railgun), str(module_path)], f"RAILGUN {source.name}")
    if shot.returncode != 0:
        raise RuntimeError(f"{source.name}: RAILGUN refused the module: {(shot.stdout + shot.stderr).strip()[-500:]}")
    assembly.write_text(shot.stdout, encoding="utf-8")
    railgun_object = work / "railgun.o"
    made = run([clang, "-c", "-x", "assembler", str(assembly), "-o", str(railgun_object)], f"assemble {source.name}")
    if made.returncode != 0:
        raise RuntimeError(f"{source.name}: RAILGUN's assembly did not assemble:\n{made.stderr[-2000:]}")
    llvm_exe = work / "llvm"
    railgun_exe = work / "railgun"
    llvm_link = inprocess.link(clang, [llvm_object, *extra, *runtime], llvm_exe)
    railgun_link = inprocess.link(clang, [railgun_object, *extra, *runtime], railgun_exe)
    if llvm_link.returncode != 0 and railgun_link.returncode != 0:
        reason = next((line for line in llvm_link.stderr.splitlines() if line.strip()), "")
        raise Skipped(f"{source.name}: neither route links (needs C the gate does not build): {reason[-200:]}")
    if llvm_link.returncode != 0 or railgun_link.returncode != 0:
        which, failed = ("LLVM", llvm_link) if llvm_link.returncode else ("RAILGUN", railgun_link)
        raise RuntimeError(f"{source.name}: only the {which} route failed to link:\n{failed.stderr[-2000:]}")
    llvm_run, railgun_run = inprocess.outcome(llvm_exe), inprocess.outcome(railgun_exe)
    if llvm_run != railgun_run:
        if llvm_run[0] != railgun_run[0]:
            raise RuntimeError(f"{source.name}: exit status LLVM {llvm_run[0]}, RAILGUN {railgun_run[0]}")
        for name, left, right in (("stdout", llvm_run[1], railgun_run[1]), ("stderr", llvm_run[2], railgun_run[2])):
            if left != right:
                raise RuntimeError(f"{source.name}: {inprocess.first_difference(name, left, right).replace('text', 'LLVM', 1).replace('in-process', 'RAILGUN')}")
    if not os.environ.get("RAILGUN_GATE_KEEP"):
        shutil.rmtree(work, ignore_errors=True)
    return f"{source.name}: same"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--only", action="append", default=[], help="compare only this example (file name); repeatable")
    parser.add_argument("--jobs", type=int, default=max(1, min(4, os.cpu_count() or 1)))
    args = parser.parse_args()
    clang = shutil.which("clang")
    if clang is None:
        parser.error("clang is required")
    triple = build_v4.host_target()
    if triple != SUPPORTED_TRIPLE or platform.machine() not in ("x86_64", "AMD64"):
        print(f"railgun-gate: the first shot targets {SUPPORTED_TRIPLE}; host is {triple}, nothing to compare")
        return 0
    started = time.monotonic()
    inprocess.Mode.work = WORK
    try:
        compiler = build_v4.bootstrap(clang)
        runtime = inprocess.runtime_objects(clang)
        railgun = self_build(clang, build_railgun(clang), runtime)
        check_refusals(railgun)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    sources = [*llvm_module_gate.examples(), *sorted(REGRESSIONS.glob("*.fk"))]
    if args.only:
        sources = [source for source in sources if source.name in args.only]
        if len(sources) != len(set(args.only)):
            parser.error("--only names an example that does not exist")
    reports: list[str] = []
    skipped: list[str] = []
    failures: list[str] = []

    def one(source: Path) -> None:
        try:
            reports.append(compare(clang, compiler, railgun, runtime, source, triple))
        except Skipped as exc:
            skipped.append(str(exc))
        except RuntimeError as exc:
            failures.append(str(exc))

    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        list(pool.map(one, sources))
    for line in sorted(reports):
        print(f"railgun-gate {line}")
    for line in sorted(skipped):
        print(f"railgun-gate not compared: {line}")
    for failure in sorted(failures):
        print(f"railgun-gate FAILED {failure}", file=sys.stderr)
    elapsed = time.monotonic() - started
    print(f"railgun-gate {triple}: {len(reports)} same, {len(skipped)} not compared, {len(failures)} failed, "
          f"{elapsed:.0f} s")
    if not reports and not failures:
        print("railgun-gate FAILED nothing was compared", file=sys.stderr)
        return 1
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
