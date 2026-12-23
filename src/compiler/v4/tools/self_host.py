#!/usr/bin/env python3
"""Check that V4 compiles itself to a fixed point (tier 2, stages 1 and 2).

Steps:
  stage 0  the V4 tool built by native V3.5 (v35_seed.py; no Python
           compiler) compiles the 22 crates plus tools/build_llvm.fk
           (bootstrap mode) to an LLVM module
  stage 1  that module is linked into a native V4 compiler
  stage 2  the stage 1 compiler compiles the same sources again

With --previous, stages 1 and 2 above are replaced by a second chain: the V4
of the last pinned release (previous_v4.py) builds the compiler, and nothing
in that chain runs V3.5:

  previous stage 1  the release's V4 compiles the same sources, and the
                    module is linked into a native V4 compiler
  previous stage 2  that compiler compiles the same sources again

Its module must be byte-identical to stage 0's. The two chains run different
compiler binaries, so a bug (or something planted) in either one that passes
itself on to the compiler it builds shows up as a difference.

With --check-build, the stage 1 compiler then runs check_v4.py's V4
build-command checks (the programs check_v4 compiles with the V4 tool), in
place of the V3.5-built tool. --stage1 runs only those checks with an
existing stage 1 binary.

The run passes when every stage reports 0 diagnostics and the stage 2
module is byte-identical to the stage 0 module. A stage 2 binary built
from it would then be the stage 1 binary, so the bootstrap is a fixed
point. Each compile prints its wall time and peak memory.

This takes about 8 minutes on a hosted runner; stage 0 needs about 2 GB.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import time

import build_v4
import check_v4 as checks
import previous_v4

# Windows text-mode stdout may end the marker line with CRLF.
MODULE_MARKER = re.compile(rb"^@@V4-MODULE\r?\n", re.MULTILINE)


def timed(command: list[str], stdout_path: Path, label: str) -> int:
    """Run a command, print its wall time and peak RSS, return its exit code."""
    started = time.monotonic()
    stderr_path = stdout_path.with_suffix(".err")
    with stdout_path.open("wb") as out, stderr_path.open("wb") as err:
        process = subprocess.Popen(command, stdout=out, stderr=err)
        if hasattr(os, "wait4"):
            # wait4 reports this process's own peak, not a running maximum.
            _, status, usage = os.wait4(process.pid, 0)
            process.returncode = os.waitstatus_to_exitcode(status)
            peak = f"{usage.ru_maxrss // (1024 * 1024 if sys.platform == 'darwin' else 1024)}MB"
        else:
            process.wait()
            peak = "unmeasured"
    elapsed = time.monotonic() - started
    print(f"{label}: exit={process.returncode} elapsed={elapsed:.1f}s peak-memory={peak}", flush=True)
    errors = stderr_path.read_text(encoding="utf-8", errors="replace")
    if errors:
        sys.stderr.write(errors[:4000])
    return process.returncode


def diagnostic_prefix(stdout_path: Path) -> str:
    """The compiler's report: stdout before the module marker, or all of it."""
    data = stdout_path.read_bytes()
    match = MODULE_MARKER.search(data)
    return data[:match.start() if match else len(data)].decode("utf-8", "replace").strip()


def split_module(stdout_path: Path, label: str) -> bytes | None:
    data = stdout_path.read_bytes()
    markers = list(MODULE_MARKER.finditer(data))
    text = diagnostic_prefix(stdout_path)
    print(text)
    if len(markers) != 1:
        print(f"{label}: expected one module marker, found {len(markers)}", file=sys.stderr)
        return None
    if "v4-errors=0" not in text:
        print(f"{label}: compile reported errors", file=sys.stderr)
        return None
    return data[markers[0].end():]


def previous_module(clang: str, flat: Path, target: str, work: Path, opt: int) -> bytes | None:
    """The compiler's module as built through the previous release's V4."""
    previous = previous_v4.fetch(target, work / "previous")
    print(f"previous V4: {previous.release}")
    out = work / "previous_stage1.out"
    code = timed([str(previous.engine), str(flat), target, "unwind", "bootstrap"], out,
                 f"previous stage 1 compile ({previous.release})")
    if code != 0:
        print(diagnostic_prefix(out)[-4000:], file=sys.stderr)
        return None
    module = split_module(out, "previous stage 1")
    if module is None:
        print(f"The crates use something {previous.release}'s V4 does not accept "
              "(see previous-v4.lock).", file=sys.stderr)
        return None
    llvm = work / "previous_stage1.ll"
    llvm.write_bytes(module)
    compiler = work / ("freak_v4_previous_stage1" + previous_v4.EXE)
    linked = subprocess.run(previous_v4.link_command(clang, previous, llvm, compiler, opt),
                            capture_output=True, text=True)
    if linked.returncode != 0:
        print(f"previous stage 1 link failed:\n{linked.stdout}{linked.stderr}", file=sys.stderr)
        return None
    out = work / "previous_stage2.out"
    code = timed([str(compiler), str(flat), target, "unwind", "bootstrap"], out, "previous stage 2 compile")
    if code != 0:
        print(diagnostic_prefix(out)[-4000:], file=sys.stderr)
        return None
    module = split_module(out, "previous stage 2")
    if module is not None:
        (work / "previous_stage2.ll").write_bytes(module)
    return module


def check_build_with(stage1: Path) -> int:
    """Run check_v4's build-command checks with stage 1 as the V4 compiler."""
    os.environ[build_v4.COMPILER_ENV] = str(stage1)
    started = time.monotonic()
    checks.RUNTIME_BUILD_ROOT.mkdir(parents=True, exist_ok=True)
    try:
        checks.check_v4_build_command()
    except (RuntimeError, AssertionError) as exc:
        print(f"FAIL: build-command checks on stage 1: {exc}", file=sys.stderr)
        return 1
    print(f"build-command checks passed on stage 1 ({time.monotonic() - started:.1f}s)")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--work", type=Path, default=checks.RUNTIME_BUILD_ROOT / "self_host",
                        help="directory for the flat source, modules and stage 1 binary")
    parser.add_argument("--opt", type=int, choices=(0, 1, 2, 3), default=2,
                        help="clang optimization level for stage 0 and stage 1 compilers (default 2)")
    parser.add_argument("--check-build", action="store_true",
                        help="after the fixed point, run check_v4's build-command checks on stage 1")
    parser.add_argument("--previous", action="store_true",
                        help="only check that the pinned release's V4 builds the same compiler as V3.5 does")
    parser.add_argument("--stage1", type=Path, default=None,
                        help="skip the bootstrap and run the build-command checks on this stage 1 binary")
    args = parser.parse_args()
    clang = shutil.which("clang")
    if clang is None:
        print("clang is required", file=sys.stderr)
        return 1
    if args.stage1 is not None:
        return check_build_with(args.stage1.resolve())
    target = build_v4.host_target()
    work = args.work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    flat = work / "compiler.flat.fk"
    flat.write_bytes(build_v4.FlattenedSource(build_v4.compiler_sources(checks.V4_ROOT / "tools" / "build_llvm.fk")).data)
    print(f"flattened compiler: {flat} ({flat.stat().st_size} bytes)")

    # Stage 0 is always the V3.5-built compiler, even if FREAK_V4_COMPILER is set.
    tool = build_v4.bootstrap(clang, compiler_opt=args.opt, allow_prebuilt=False)
    stage0_out = work / "stage0.out"
    code = timed([str(tool), str(flat), target, "unwind", "bootstrap"], stage0_out, "stage 0 compile")
    if code != 0:
        print(diagnostic_prefix(stage0_out)[-4000:], file=sys.stderr)
        return 1
    stage0 = split_module(stage0_out, "stage 0")
    if stage0 is None:
        return 1
    if args.previous:
        module = previous_module(clang, flat, target, work, args.opt)
        if module is None:
            return 1
        print(f"stage 0 module sha256          {hashlib.sha256(stage0).hexdigest()}")
        print(f"previous stage 2 module sha256 {hashlib.sha256(module).hexdigest()}")
        if module != stage0:
            print("FAIL: V4 built by the previous V4 differs from V4 built from scratch", file=sys.stderr)
            return 1
        print("same compiler: the previous V4 and V3.5 build byte-identical V4 modules")
        return 0
    stage0_ll = work / "stage0.ll"
    stage0_ll.write_bytes(stage0)

    stage1 = work / ("freak_v4_stage1" + (".exe" if sys.platform == "win32" else ""))
    link = build_v4.cached_native_link_command(clang, stage0_ll, stage1, opt=args.opt)
    linked = subprocess.run(link, capture_output=True, text=True)
    if linked.returncode != 0:
        print(f"stage 1 link failed:\n{linked.stdout}{linked.stderr}", file=sys.stderr)
        return 1
    print(f"stage 1 compiler: {stage1}")

    stage2_out = work / "stage2.out"
    code = timed([str(stage1), str(flat), target, "unwind", "bootstrap"], stage2_out, "stage 2 compile")
    if code != 0:
        print(diagnostic_prefix(stage2_out)[-4000:], file=sys.stderr)
        return 1
    stage2 = split_module(stage2_out, "stage 2")
    if stage2 is None:
        return 1
    (work / "stage2.ll").write_bytes(stage2)

    digest0 = hashlib.sha256(stage0).hexdigest()
    digest2 = hashlib.sha256(stage2).hexdigest()
    print(f"stage 0 module sha256 {digest0}")
    print(f"stage 2 module sha256 {digest2}")
    if stage0 != stage2:
        print("FAIL: stage 2 module differs from stage 0 (no fixed point)", file=sys.stderr)
        return 1
    print("fixed point: stage 2 module is byte-identical to stage 0")
    if args.check_build:
        return check_build_with(stage1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
