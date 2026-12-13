"""Round-trip gate for the typed LLVM module (backend delivery lane, B1).

Until lowering builds the typed module in `freak_codegen_llvm` directly, the
V4 compiler's `module-check` mode reads the text codegen emits into the
module, runs the module's structural checks (unique symbols and named
types, defined named types, one terminator per block, every operand defined
and labels only where a label belongs, direct calls matching their callee,
returns matching their function) and prints the module back. This gate runs
that mode over every native example for every V4 target and requires:

- the compiler reports `v4-module-check=ok` (read, checked and printed with
  no difference, compared inside FREAK);
- the printed module is byte for byte the module the plain mode emits
  (compared here, independently of the FREAK comparison).

A program codegen refuses for a target (a native contract error, such as
the wasm32 C-boundary fences) has no module; it is listed, not failed.

With --with-compiler it also round-trips the V4 compiler's own module (the
crates plus tools/build_llvm.fk), the largest module V4 emits.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import re
import shutil
import sys
import time

import build_v4
import check_v4 as checks

V4_ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = V4_ROOT / "examples"
# Every V4 target codegen emits for: the four 64-bit release targets and
# the Web lane's wasm32 (the same list the layout oracles use).
TARGETS = (*checks.NativeLayoutTriples.BASE, checks.NativeLayoutTriples.WASM)
# Examples named v35_* are V3.5 sources kept for deferred V4 work
# (tests/deferred/v35-loops); V4 refuses them by design.
DEFERRED_PREFIX = "v35_"
MODULE_MARKER = re.compile(r"^@@V4-MODULE\r?\n", re.MULTILINE)
CHECK_OK = re.compile(r"^v4-module-check=ok (.*)$", re.MULTILINE)
CHECK_ERROR = re.compile(r"^v4-module-check-error=(.*)$", re.MULTILINE)
NATIVE_REFUSAL = re.compile(r"^v4-native-contract-error=(.*)$", re.MULTILINE)

# Budgets for ONE compiler process. They are sized for the largest module
# the gate builds, the V4 compiler's own (--with-compiler), not for the
# examples, which finish in seconds well inside them. Each --jobs worker
# runs one compile at a time under its own copy of these limits, so the
# gate's worst case is jobs x COMPILE_MEMORY_LIMIT_MB; keep --jobs low on
# small runners when --with-compiler is on. Re-measure and change them when
# the reader gets faster or the compiler's module grows past them.
# Module-check of the compiler took about 37 minutes in December 2026
# (about 13 for a plain compile); an hour leaves room for a slower runner.
COMPILE_TIMEOUT_SECONDS = 3600
# The compiler's module holds about 520k instructions as typed records next
# to its text; 8 GiB keeps a runaway reader from taking the runner down
# while leaving that run room.
COMPILE_MEMORY_LIMIT_MB = 8192
# The compiler's module text is about 28 MB on stdout; 256 MiB catches a
# printer that loops without cutting off a real module.
COMPILE_OUTPUT_LIMIT_MB = 256


def examples() -> list[Path]:
    return sorted(path for path in EXAMPLES.glob("*.fk") if not path.name.startswith(DEFERRED_PREFIX))


def root_mode(source: Path) -> str:
    """The root mode an example builds in: bootstrap for the V3-shaped
    scripts check_v4.py builds with --bootstrap-root, strict otherwise."""
    bootstrap = {file_name for _, file_name, _, _, mode in checks.NATIVE_PARITY_BLOCKER_PROGRAMS if mode == "bootstrap"}
    return "bootstrap" if source.name in bootstrap else "strict"


def run_compiler(compiler: Path, source: Path, target: str, root_mode: str, check: bool) -> tuple[str, str]:
    """(diagnostic prefix, module text) of one compile; raises on failure."""
    command = [str(compiler), str(source.resolve()), target, "unwind", root_mode]
    if check:
        command.append("module-check")
    # Examples that `use std::...` need the std root, as build_v4 passes it.
    command.append("std=" + str(build_v4.std_root()))
    result = checks.run_with_heartbeat(
        command, label=f"V4 compile ({'module-check' if check else 'plain'}): {source.name} {target}",
        timeout_seconds=COMPILE_TIMEOUT_SECONDS, memory_limit_mb=COMPILE_MEMORY_LIMIT_MB,
        output_limit_mb=COMPILE_OUTPUT_LIMIT_MB,
    )
    markers = list(MODULE_MARKER.finditer(result.stdout))
    if result.returncode != 0 or len(markers) != 1:
        error = CHECK_ERROR.search(result.stdout)
        detail = error.group(1) if error else (result.stdout[-2000:] + result.stderr[-2000:])
        raise RuntimeError(f"{source.name} {target}: {detail}")
    return result.stdout[:markers[0].start()], result.stdout[markers[0].end():]


class Refused(Exception):
    """Codegen refuses this program for this target (a native contract
    error such as the wasm32 C-boundary fences), so there is no module."""


def round_trip(compiler: Path, source: Path, target: str, root_mode: str = "strict") -> str:
    try:
        _, plain = run_compiler(compiler, source, target, root_mode, check=False)
    except RuntimeError as exc:
        refusal = NATIVE_REFUSAL.search(str(exc))
        if refusal is None:
            raise
        raise Refused(f"{source.name} {target}: {refusal.group(1)}") from exc
    prefix, checked = run_compiler(compiler, source, target, root_mode, check=True)
    ok = CHECK_OK.search(prefix)
    if ok is None:
        raise RuntimeError(f"{source.name} {target}: no module-check report")
    if checked != plain:
        plain_lines, checked_lines = plain.splitlines(), checked.splitlines()
        for number, (left, right) in enumerate(zip(plain_lines, checked_lines), start=1):
            if left != right:
                raise RuntimeError(f"{source.name} {target}: line {number} differs:\n  emitted {left!r}\n  printed {right!r}")
        raise RuntimeError(f"{source.name} {target}: printed module has {len(checked_lines)} lines, emitted {len(plain_lines)}")
    return ok.group(1)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--with-compiler", action="store_true",
                        help="also round-trip the V4 compiler's own module (slow: compiles every crate)")
    parser.add_argument("--skip-examples", action="store_true",
                        help="with --with-compiler, round-trip only the compiler's module")
    parser.add_argument("--jobs", type=int, default=max(1, min(4, os.cpu_count() or 1)))
    args = parser.parse_args()
    clang = shutil.which("clang")
    if clang is None:
        parser.error("clang is required to build the V4 compiler")
    started = time.monotonic()
    compiler = build_v4.bootstrap(clang, 2)
    cases = [] if args.skip_examples else [(source, target) for source in examples() for target in TARGETS]
    failures: list[str] = []
    reports: list[str] = []
    refused: list[str] = []

    def one(case: tuple[Path, str]) -> None:
        source, target = case
        try:
            reports.append(f"{source.name} {target}: {round_trip(compiler, source, target, root_mode(source))}")
        except Refused as exc:
            refused.append(str(exc))
        except RuntimeError as exc:
            failures.append(str(exc))

    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        list(pool.map(one, cases))
    if args.with_compiler:
        entry = V4_ROOT / "tools" / "build_llvm.fk"
        flattened = build_v4.FlattenedSource(build_v4.compiler_sources(entry))
        flat = checks.RUNTIME_BUILD_ROOT / "flatten" / "llvm_module_gate_compiler.flat.fk"
        flat.parent.mkdir(parents=True, exist_ok=True)
        flat.write_bytes(flattened.data)
        try:
            reports.append(f"V4 compiler {build_v4.host_target()}: {round_trip(compiler, flat, build_v4.host_target(), 'bootstrap')}")
        except RuntimeError as exc:
            failures.append(str(exc))
        finally:
            flat.unlink(missing_ok=True)
    for line in sorted(reports):
        print(f"llvm-module-gate {line}")
    for line in sorted(refused):
        print(f"llvm-module-gate refused by codegen (no module) {line}")
    for failure in failures:
        print(f"llvm-module-gate FAILED {failure}", file=sys.stderr)
    elapsed = time.monotonic() - started
    print(f"llvm-module-gate: {len(reports)} modules round-tripped, {len(refused)} refused by codegen, "
          f"{len(failures)} failed, {elapsed:.0f} s")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
