"""Differential gate for RAILGUN (x86-64 Linux and Windows).

RAILGUN is FREAK's own backend, written in FREAK and compiled by V4
(railgun/railgun.fk and muzzle.fk). Its first shot reads the LLVM text module V4 emits
and writes x86-64 assembly itself (Intel syntax, System V ABI); no LLVM
pass touches the code. With -o it writes the ELF64 object itself instead
(MUZZLE, RAILGUN's own encoder); the system linker still finishes the job
until FUSE exists.

Every native example is compiled once by V4 to its module for the host.
Then:

- LLVM route: Clang compiles the module at -O0, as V4 debug builds do;
- RAILGUN route: railgun turns the same module into a .s file, Clang
  assembles it;
- MUZZLE route: railgun -o writes the object for the same module.

Both objects link against the same runtime objects and run with no
arguments and empty stdin. The gate requires the same exit status, stdout
and stderr. The MUZZLE route must link to the same loaded sections
(code, data, relocated addresses) as the RAILGUN route, byte for byte,
so Clang's assembler is the oracle for every instruction MUZZLE encodes.
A program codegen refuses for the host is listed, not failed.

RAILGUN also builds the V3.5 compiler: Clang turns V3.5's own C (the
compiler the V4 bootstrap starts from) into LLVM text at -O0, RAILGUN
turns that into assembly, and the result must compile V3.5's source to
the same C and the same LLVM text as the reference V3.5 compiler. Its
MUZZLE object must link to the same loaded sections too.

Before the examples, RAILGUN builds itself: V4 compiles its sources to a
module (kept by the build that links RAILGUN, so the V4 front end reads
RAILGUN's sources once per target; the Win64 module is emitted alongside
it), the V4-built RAILGUN turns that module into assembly, and the
linked result (RAILGUN built by RAILGUN) must write the same assembly for
its own module, byte for byte: a fixed point. MUZZLE's object for that
module must link to the same loaded sections, and the self-built RAILGUN
must write the same object bytes. The examples then run through the
self-built RAILGUN.

Every example (and RAILGUN itself) also goes through rgir: `railgun
--import` turns the module into rgir text, which must print back byte for
byte; SLAMFIRE compiles it to a MUZZLE object, and the program must behave
like the LLVM route, again after CONDENSER's passes (--condense) and again
with MAGNETO's registers on top (--magneto), and again through APFSDS
(--release: CONDENSER + APFSDS's passes + MAGNETO). RAILGUN built through
rgir, through CONDENSER + MAGNETO and through APFSDS must write the same
assembly, rgir and objects as the V4-built one. MAGNETO's Windmill also runs a seeded stress test of
random parallel moves on a symbolic machine, and each assembly kernel in
kernels/ (MAGNETO's AVX2 block liveness) is checked by its own C stress
test against a plain solver, on its AVX2 and its scalar path.

The rgir side (RAILGUN's own IR, read from its .rgir text form) is gated
on rgir_tests/: every program prints back byte for byte, passes the
CONDENSER verifier, and SLAMFIRE lowers it straight to a MUZZLE object
that links and runs to the result the file names; every file in bad/ is
refused by the verifier with the code it names.

CONDENSER's hashing: `railgun --blake3` must reproduce the official BLAKE3
test vectors; in rgir_tests/hash/ every alpha-equivalent variant of a
function (renamed values and blocks, another block order, an unreachable
block, an unused slot) must hash like the original and every real change
must not; RAILGUN's own rgir hashes the same through both RAILGUN builds.

Win64 (RECOIL): on any host, every example's Windows module and RAILGUN's
own go through RAILGUN's Win64 assembly, which Clang assembles for
x86_64-w64-windows-gnu, and through MUZZLE's COFF object; the two objects
must hold the same sections, bytes, relocations, symbols and unwind data.
On a Windows host the examples run as Win64 programs against the LLVM
route, the MUZZLE checks compare COFF objects, and the rgir and V3.5 steps
(System V only so far) are listed as not run.
"""
from __future__ import annotations

import argparse
from concurrent.futures import Future, ThreadPoolExecutor
import os
from pathlib import Path
import platform
import shutil
import struct
import subprocess
import sys
import time

V4_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(V4_ROOT / "tools"))

import build_v4  # noqa: E402
import check_v4 as checks  # noqa: E402
import llvm_inprocess_gate as inprocess  # noqa: E402
import llvm_module_gate  # noqa: E402
import v35_seed  # noqa: E402

# RAILGUN's sources, flattened by build_v4 in this order: the core (LLVM text
# front, instruction selection, main), MUZZLE (encoder + ELF writer), rgir
# (arenas, text form, CONDENSER verifier), SLAMFIRE (rgir -> MUZZLE), the
# LLVM-text importer (railgun --import), CONDENSER (hashing and passes) and
# MAGNETO (register allocation, Windmill).
RAILGUN_SOURCES = tuple(Path(__file__).resolve().parent / name
                        for name in ("railgun.fk", "muzzle.fk", "rgir.fk", "slamfire.fk", "rgir_import.fk", "condenser.fk", "magneto.fk", "apfsds.fk", "fuse.fk"))
# RAILGUN's assembly kernels (AGENTS.md: AVX2 on proven hot paths only),
# linked into every RAILGUN the gate builds. MAGNETO's block liveness is
# the first; its C stress test compares it with a plain solver.
KERNELS_DIR = Path(__file__).resolve().parent / "kernels"
KERNELS = (KERNELS_DIR / "magneto_liveness.S",)
KERNEL_TESTS = (KERNELS_DIR / "magneto_liveness_test.c",)
# Programs that pin a RAILGUN fix the examples do not cover; compared like
# the examples.
REGRESSIONS = Path(__file__).resolve().parent / "regressions"
# rgir programs: each prints back byte for byte (--print), and SLAMFIRE's
# object links and runs to the "; expect-stdout:" / "; expect-exit:" lines.
# Every file in bad/ must fail --verify with its "; expect-fail:" code.
RGIR_TESTS = Path(__file__).resolve().parent / "rgir_tests"
# CONDENSER hashing (bible doc 02 section 4). Functions in hash/*.rgir are
# named <group>__<variant>: each variant must hash like <group>__base,
# except diff_* variants, which must not.
HASH_TESTS = RGIR_TESTS / "hash"
# Canonical stream v1 digests, pinned so a change to the stream format (the
# key of every cache built on it) is deliberate: bump the "rgir-hash v1"
# tag in condenser.fk and these together.
HASH_V1_PINS = {"sum__base": "98390ab6c073907eee485756460a865c"}
# BLAKE3-256 of the official test vector inputs (byte i is i % 251), from
# BLAKE3's test_vectors.json (first 32 bytes of each "hash"): `railgun
# --blake3 <len>` must reproduce them. Literal on purpose: a known answer.
BLAKE3_VECTORS = {
    0: "af1349b9f5f9a1a6a0404dea36dcc9499bcb25c9adc112b7cc9a93cae41f3262",
    1: "2d3adedff11b61f14c886e35afa036736dcd87a74d27b5c1510225d0f592e213",
    63: "e9bc37a594daad83be9470df7f7b3798297c3d834ce80ba85d6e207627b7db7b",
    64: "4eed7141ea4a5cd4b788606bd23f46e212af9cacebacdc7d1f4c6dc7f2511b98",
    65: "de1e5fa0be70df6d2be8fffd0e99ceaa8eb6e8c93a63f2d8d1c30ecb6b263dee",
    1023: "10108970eeda3eb932baac1428c7a2163b0e924c9a9e25b35bba72b28f70bd11",
    1024: "42214739f095a406f3fc83deb889744ac00df831c10daa55189b5d121c855af7",
    1025: "d00278ae47eb27b34faecf67b4fe263f82d5412916c1ffd97c8cb7fb814b8444",
    2048: "e776b6028c7cd22a4d0ba182a8bf62205d2ef576467e838ed6f2529b85fba24a",
    2049: "5f4d72f40d7a5f82b15ca2b2e44b1de3c2ef86c426c95c1af0b6879522563030",
    3072: "b98cb0ff3623be03326b373de6b9095218513e64f1ee2edd2525c7ad1e5cffd2",
    3073: "7124b49501012f81cc7f11ca069ec9226cecb8a2c850cfe644e327d22d3e1cd3",
    4096: "015094013f57a5277b59d8475c0501042c0b642e531b0a1c8f58d2163229e969",
    4097: "9b4052b38f1c5fc8b1f9ff7ac7b27cd242487b3d890d15c96a1c25b8aa0fb995",
    8192: "aae792484c8efe4f19e2ca7d371d8c467ffb10748d8a5a1ae579948f718a2a63",
    8193: "bab6c09cb8ce8cf459261398d2e7aef35700bf488116ceb94a36d0f5f1b7bc3b",
    16384: "f875d6646de28985646f34ee13be9a576fd515f76b5b0a26bb324735041ddde4",
    31744: "62b6960e1a44bcc1eb1a611a8d6235b6b4b78f32e7abc4fb4c6cdcce94895c47",
    102400: "bc3e3d41a1146b069abffad3c0d44860cf664390afce4d9661f7902e7943e085",
}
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
    # The importer (an optional fourth element: the flags before the
    # module): rgir has no volatile access, so a volatile load is refused
    # rather than left for CONDENSER to drop; and a Windows triple after a
    # header line still refuses the module (SLAMFIRE is System V only).
    ("volatile load in --import",
     "define void @f(ptr %p) {\nentry:\n  %v = load volatile i64, ptr %p\n  ret void\n}\n",
     "RAILGUN-FAIL rgir import: volatile memory access is not supported yet", ("--import",)),
    ("Win64 triple after a header in --import",
     '; ModuleID = "m"\nsource_filename = "m"\ntarget triple = "x86_64-w64-windows-gnu"\n'
     "define i64 @f() {\nentry:\n  ret i64 7\n}\n",
     "RAILGUN-FAIL rgir import: SLAMFIRE has no Win64 lowering yet", ("--import",)),
    # An alloca in a loop needs a fresh allocation per run; a fixed slot
    # would hand every iteration the same address.
    ("alloca outside the entry block in --import",
     "define i64 @f(i1 %c) {\nentry:\n  br i1 %c, label %a, label %b\na:\n  %p = alloca i64\n"
     "  store i64 1, ptr %p\n  br label %b\nb:\n  ret i64 0\n}\n",
     "RAILGUN-FAIL rgir import: alloca outside the entry block is not supported yet", ("--import",)),
    # A separately compiled callee returns small aggregates in registers,
    # not through the hidden pointer RAILGUN uses inside a module.
    ("external aggregate return in --import",
     "declare { i64, i64 } @make_pair()\ndefine i64 @f() {\nentry:\n  %p = call { i64, i64 } @make_pair()\n"
     "  %a = extractvalue { i64, i64 } %p, 0\n  ret i64 %a\n}\n",
     "RAILGUN-FAIL rgir import: external @make_pair returns an aggregate", ("--import",)),
)
WORK = checks.RUNTIME_BUILD_ROOT / "railgun_gate"
# RAILGUN targets x86-64: System V in ELF objects (Linux) and Win64 in COFF
# objects (RECOIL; Windows). On a Windows host the programs run Win64 code;
# there the MUZZLE checks compare COFF objects, and the rgir and V3.5 steps
# (System V only so far) are listed as not run. AArch64 is a later slice.
LINUX_TRIPLE = "x86_64-unknown-linux-gnu"
WIN64_TRIPLE = "x86_64-w64-windows-gnu"
SUPPORTED_TRIPLES = (LINUX_TRIPLE, WIN64_TRIPLE)
ON_WIN64 = sys.platform == "win32"


def exe(path: Path) -> Path:
    return path.with_name(inprocess.exe_name(path.name))
# Same budgets as the in-process gate: examples finish in well under a second.
STEP_TIMEOUT_SECONDS = 300
STEP_MEMORY_LIMIT_MB = 2048


class Skipped(Exception):
    """No comparison is possible for this program (listed, not failed)."""


# RAILGUN's own module, kept by the build that links RAILGUN, so the V4
# front end runs over RAILGUN's sources once per target, not twice.
OWN_MODULE = WORK / "self" / "railgun.ll"


def build_railgun(clang: str) -> Path:
    """RAILGUN itself, compiled by V4 (bootstrap root scope: root pilot globals);
    its module stays in OWN_MODULE for the self-build."""
    output = exe(WORK / "railgun")
    output.parent.mkdir(parents=True, exist_ok=True)
    OWN_MODULE.unlink(missing_ok=True)
    built = checks.run_with_heartbeat(
        [sys.executable, "-u", str(V4_ROOT / "tools" / "build_v4.py"), *map(str, RAILGUN_SOURCES), "-o", str(output),
         "--keep-llvm", str(OWN_MODULE),
         "--bootstrap-root", *(arg for kernel in KERNELS for arg in ("--link-input", str(kernel)))],
        label="RAILGUN build", timeout_seconds=STEP_TIMEOUT_SECONDS, memory_limit_mb=STEP_MEMORY_LIMIT_MB,
    )
    if built.returncode != 0:
        raise RuntimeError(f"V4 did not build RAILGUN:\n{built.stdout[-3000:]}{built.stderr[-3000:]}")
    return output


def kernel_objects(clang: str, work: Path) -> list[Path]:
    """RAILGUN's assembly kernels, assembled for the host."""
    objects = []
    for kernel in KERNELS:
        obj = work / (kernel.stem + ".o")
        made = run([clang, "-c", str(kernel), "-o", str(obj)], f"assemble {kernel.name}")
        if made.returncode != 0:
            raise RuntimeError(f"RAILGUN's kernel {kernel.name} did not assemble:\n{made.stderr[-2000:]}")
        objects.append(obj)
    return objects


def check_kernels(clang: str) -> None:
    """Each kernel's own stress test, linked with the kernel."""
    work = WORK / "kernels"
    work.mkdir(parents=True, exist_ok=True)
    for test, kernel in zip(KERNEL_TESTS, KERNELS):
        program = exe(work / test.stem)
        made = run([clang, "-w", "-O1", str(test), str(kernel), "-o", str(program)], f"build {test.name}")
        if made.returncode != 0:
            raise RuntimeError(f"kernel test {test.name} did not build:\n{made.stderr[-2000:]}")
        ran = run([str(program)], test.stem)
        if ran.returncode != 0:
            raise RuntimeError(f"kernel {kernel.name} failed its stress test:\n{ran.stdout[-1000:]}")
        print(f"railgun-gate kernel {ran.stdout.strip()}")


def self_build(clang: str, railgun: Path, runtime: list[Path]) -> Path:
    """RAILGUN built by RAILGUN, checked to be a fixed point."""
    work = WORK / "self"
    work.mkdir(parents=True, exist_ok=True)
    # Every RAILGUN links its kernels next to the runtime.
    runtime = [*kernel_objects(clang, work), *runtime]
    module = OWN_MODULE
    if not module.is_file():
        raise RuntimeError(f"V4 built RAILGUN but did not keep its module at {module}")
    first = run([str(railgun), str(module)], "RAILGUN (V4-built) on itself")
    if first.returncode != 0:
        raise RuntimeError(f"RAILGUN refused its own module: {first.stdout[-500:]}")
    assembly = work / "railgun.s"
    assembly.write_text(first.stdout, encoding="utf-8")
    obj = work / "railgun.o"
    made = run([clang, "-c", "-x", "assembler", str(assembly), "-o", str(obj)], "assemble RAILGUN")
    if made.returncode != 0:
        raise RuntimeError(f"RAILGUN's own assembly did not assemble:\n{made.stderr[-2000:]}")
    self_built = exe(work / "railgun-self")
    linked = inprocess.link(clang, [obj, *runtime], self_built)
    if linked.returncode != 0:
        raise RuntimeError(f"RAILGUN built by RAILGUN did not link:\n{linked.stderr[-2000:]}")
    second = run([str(self_built), str(module)], "RAILGUN (self-built) on itself")
    if second.returncode != 0 or second.stdout != first.stdout:
        raise RuntimeError("RAILGUN built by RAILGUN is not a fixed point: its assembly for its own module differs")
    lines = first.stdout.count("\n")
    print(f"railgun-gate self-build: fixed point ({lines} lines of assembly for its own module)")
    muzzled = work / "railgun-muzzle.o"
    muzzle_object(railgun, module, muzzled, "RAILGUN's own module")
    if ON_WIN64:
        same_coff(obj, muzzled, "RAILGUN's own module")
    else:
        muzzle_built = work / "railgun-muzzle"
        linked = inprocess.link(clang, [muzzled, *runtime], muzzle_built)
        if linked.returncode != 0:
            raise RuntimeError(f"RAILGUN's MUZZLE object did not link:\n{linked.stderr[-2000:]}")
        same_loaded(self_built, muzzle_built, "RAILGUN's own module")
        fuse_self(railgun, self_built, [muzzled, *runtime], module, first.stdout, work)
    again = work / "railgun-muzzle-self.o"
    muzzle_object(self_built, module, again, "RAILGUN's own module (self-built RAILGUN)")
    if again.read_bytes() != muzzled.read_bytes():
        raise RuntimeError("RAILGUN built by RAILGUN writes a different object for its own module")
    print(f"railgun-gate MUZZLE: RAILGUN's own object ({muzzled.stat().st_size} bytes) matches the assembler's; "
          "the self-built RAILGUN writes the same object")
    if ON_WIN64:
        print("railgun-gate rgir self-build: not run (SLAMFIRE lowers System V only so far)")
        return self_built
    # RAILGUN built through rgir: imported, verified, compiled by SLAMFIRE.
    # It must write what the V4-built RAILGUN writes, for every route.
    rgir_obj, rgir_text = rgir_object(railgun, module, work, "railgun-rgir", "RAILGUN's own module")
    rgir_built = exe(work / "railgun-rgir")
    linked = inprocess.link(clang, [rgir_obj, *runtime], rgir_built)
    if linked.returncode != 0:
        raise RuntimeError(f"RAILGUN built through rgir did not link:\n{linked.stderr[-2000:]}")
    third = run([str(rgir_built), str(module)], "RAILGUN (built through rgir) on itself")
    if third.returncode != 0 or third.stdout != first.stdout:
        raise RuntimeError("RAILGUN built through rgir writes different assembly for its own module")
    reimported = run([str(rgir_built), "--import", str(module)], "rgir import (RAILGUN built through rgir)")
    if reimported.returncode != 0 or reimported.stdout != rgir_text:
        raise RuntimeError("RAILGUN built through rgir imports its own module differently")
    again = work / "railgun-rgir-self.o"
    shot = run([str(rgir_built), "--rgir", str(work / "railgun-rgir.rgir"), "-o", str(again)], "SLAMFIRE (built through rgir)")
    if shot.returncode != 0 or again.read_bytes() != rgir_obj.read_bytes():
        raise RuntimeError("RAILGUN built through rgir writes a different SLAMFIRE object for its own module")
    # RAILGUN built through CONDENSER and MAGNETO: the same rgir after
    # CONDENSER's passes, registers allocated by MAGNETO. It must agree with
    # the others on every route, CONDENSER's and MAGNETO's own output
    # included.
    own_rgir = work / "railgun-rgir.rgir"
    condensed = condensed_text(railgun, own_rgir, work, "RAILGUN's own rgir")
    condensed_obj = condensed_object(railgun, own_rgir, work / "railgun-condensed.o", "RAILGUN's own rgir", CONDENSE_MAGNETO)
    condensed_built = exe(work / "railgun-condensed")
    linked = inprocess.link(clang, [condensed_obj, *runtime], condensed_built)
    if linked.returncode != 0:
        raise RuntimeError(f"RAILGUN built through CONDENSER did not link:\n{linked.stderr[-2000:]}")
    fourth = run([str(condensed_built), str(module)], "RAILGUN (built through CONDENSER) on itself")
    if fourth.returncode != 0 or fourth.stdout != first.stdout:
        raise RuntimeError("RAILGUN built through CONDENSER writes different assembly for its own module")
    recondensed = run([str(condensed_built), "--rgir", str(own_rgir), "--condense"], "CONDENSER (built through CONDENSER)")
    if recondensed.returncode != 0 or recondensed.stdout != condensed:
        raise RuntimeError("RAILGUN built through CONDENSER condenses its own rgir differently")
    again = work / "railgun-condensed-self.o"
    shot = run([str(condensed_built), "--rgir", str(own_rgir), *CONDENSE_MAGNETO, "-o", str(again)], "SLAMFIRE (built through CONDENSER)")
    if shot.returncode != 0 or again.read_bytes() != condensed_obj.read_bytes():
        raise RuntimeError("RAILGUN built through CONDENSER + MAGNETO writes a different object for its own rgir")
    print(f"railgun-gate CONDENSER self-build: RAILGUN's own rgir condensed from {rgir_text.count(chr(10))} to "
          f"{condensed.count(chr(10))} lines; RAILGUN built from it with MAGNETO writes the same assembly, condensed rgir and "
          "CONDENSER + MAGNETO object")
    # RAILGUN built through APFSDS (--release): the same checks, and its
    # own --release object of its rgir is the V4-built one's (fixed point).
    release_obj = condensed_object(railgun, own_rgir, work / "railgun-release.o", "RAILGUN's own rgir", RELEASE)
    release_built = exe(work / "railgun-release")
    linked = inprocess.link(clang, [release_obj, *runtime], release_built)
    if linked.returncode != 0:
        raise RuntimeError(f"RAILGUN built through APFSDS did not link:\n{linked.stderr[-2000:]}")
    fifth = run([str(release_built), str(module)], "RAILGUN (built through APFSDS) on itself")
    if fifth.returncode != 0 or fifth.stdout != first.stdout:
        raise RuntimeError("RAILGUN built through APFSDS writes different assembly for its own module")
    again = work / "railgun-release-self.o"
    shot = run([str(release_built), "--rgir", str(own_rgir), *RELEASE, "-o", str(again)], "APFSDS (built through APFSDS)")
    if shot.returncode != 0 or again.read_bytes() != release_obj.read_bytes():
        raise RuntimeError("RAILGUN built through APFSDS writes a different --release object for its own rgir")
    print("railgun-gate APFSDS self-build: RAILGUN built with --release writes the same assembly and the same "
          "--release object of its own rgir")
    own = hashes(railgun, work / "railgun-rgir.rgir", "RAILGUN's own rgir")
    functions = sum(1 for line in rgir_text.splitlines() if line.startswith("fn "))
    if len(own) != functions or hashes(rgir_built, work / "railgun-rgir.rgir", "RAILGUN's own rgir (built through rgir)") != own:
        raise RuntimeError("RAILGUN built through rgir hashes its own functions differently (or some went unhashed)")
    print(f"railgun-gate rgir self-build: RAILGUN imported ({rgir_text.count(chr(10))} lines of rgir), verified and "
          "compiled by SLAMFIRE writes the same assembly, rgir, object and function hashes "
          f"({functions} functions) as the V4-built RAILGUN")
    return self_built


def fuse_link(railgun: Path, objects: list[Path], output: Path, what: str) -> None:
    """FUSE, RAILGUN's own linker: the objects become a Linux executable
    with no system linker involved."""
    linked = run([str(railgun), "--fuse", "-o", str(output), *map(str, objects)], f"FUSE {what}")
    if linked.returncode != 0 or not output.exists():
        raise RuntimeError(f"{what}: FUSE did not link: {(linked.stdout + linked.stderr).strip()[-1000:]}")


def fuse_self(railgun: Path, self_built: Path, objects: list[Path], module: Path, assembly: str, work: Path) -> None:
    """RAILGUN linked by FUSE writes the same assembly for its own module,
    and the self-built RAILGUN's FUSE writes the same executable."""
    fused = work / "railgun-fused"
    fuse_link(railgun, objects, fused, "RAILGUN's own objects")
    shot = run([str(fused), str(module)], "RAILGUN (linked by FUSE) on itself")
    if shot.returncode != 0 or shot.stdout != assembly:
        raise RuntimeError("RAILGUN linked by FUSE writes different assembly for its own module")
    again = work / "railgun-fused-self"
    fuse_link(self_built, objects, again, "RAILGUN's own objects (self-built RAILGUN)")
    if again.read_bytes() != fused.read_bytes():
        raise RuntimeError("the self-built RAILGUN's FUSE writes a different executable")
    print(f"railgun-gate FUSE: RAILGUN linked by FUSE ({fused.stat().st_size} bytes) writes the same assembly; "
          "the self-built RAILGUN links the same bytes")


def rgir_object(railgun: Path, module: Path, work: Path, stem: str, what: str) -> tuple[Path, str]:
    """rgir route: --import turns `module` into rgir text, which must print
    back byte for byte; SLAMFIRE + MUZZLE then write the object from it."""
    imported = run([str(railgun), "--import", str(module)], f"rgir import {what}")
    if imported.returncode != 0:
        raise RuntimeError(f"the rgir importer refused {what}: {(imported.stdout + imported.stderr).strip()[-500:]}")
    text = work / (stem + ".rgir")
    text.write_text(imported.stdout, encoding="utf-8")
    printed = run([str(railgun), "--rgir", str(text), "--print"], f"rgir print {what}")
    if printed.returncode != 0 or printed.stdout != imported.stdout:
        raise RuntimeError(f"the rgir of {what} does not print back as imported: {printed.stdout[-500:]}")
    obj = work / (stem + ".o")
    shot = run([str(railgun), "--rgir", str(text), "-o", str(obj)], f"SLAMFIRE {what}")
    if shot.returncode != 0 or not obj.exists():
        raise RuntimeError(f"SLAMFIRE refused the rgir of {what}: {(shot.stdout + shot.stderr).strip()[-500:]}")
    return obj, imported.stdout


# Optimizing routes over rgir: CONDENSER's passes (which verify their
# result), then MAGNETO's register allocation on top.
CONDENSE = ("--condense",)
CONDENSE_MAGNETO = ("--condense", "--magneto")
# APFSDS (--release): CONDENSER + APFSDS's passes (mem2reg, runtime
# division by constants) + MAGNETO.
RELEASE = ("--release",)
# Windmill stress test: random parallel-move sets run on a symbolic
# machine (bible checklist: 1,000+ cases); fixed seed, so reproducible.
WINDMILL_CASES = 2000
WINDMILL_SEED = 20261213


def condensed_object(railgun: Path, rgir: Path, obj: Path, what: str, flags: tuple[str, ...] = CONDENSE) -> Path:
    """The rgir through `flags`' passes, then SLAMFIRE + MUZZLE."""
    shot = run([str(railgun), "--rgir", str(rgir), *flags, "-o", str(obj)], f"{' '.join(flags)} {what}")
    if shot.returncode != 0 or not obj.exists():
        raise RuntimeError(f"{' '.join(flags)} + SLAMFIRE refused the rgir of {what}: {(shot.stdout + shot.stderr).strip()[-500:]}")
    return obj


def condensed_text(railgun: Path, rgir: Path, work: Path, what: str) -> str:
    """CONDENSER's printed result, which must read back and verify."""
    shot = run([str(railgun), "--rgir", str(rgir), "--condense"], f"CONDENSER print {what}")
    if shot.returncode != 0:
        raise RuntimeError(f"CONDENSER refused {what}: {shot.stdout[-500:]}")
    text = work / (rgir.stem + ".condensed.rgir")
    text.write_text(shot.stdout, encoding="utf-8")
    verified = run([str(railgun), "--rgir", str(text), "--verify"], f"verify condensed {what}")
    if verified.returncode != 0:
        raise RuntimeError(f"CONDENSER's printed rgir for {what} does not verify: {verified.stdout[-500:]}")
    return shot.stdout


def muzzle_object(railgun: Path, module: Path, obj: Path, what: str) -> None:
    """MUZZLE route: RAILGUN writes the object for `module` itself."""
    shot = run([str(railgun), str(module), "-o", str(obj)], f"MUZZLE {what}")
    if shot.returncode != 0 or not obj.exists():
        raise RuntimeError(f"MUZZLE refused {what}: {(shot.stdout + shot.stderr).strip()[-500:]}")


# Linker-made sections whose bytes depend on more than the program (the
# build id hashes the whole output, symbol tables included).
LOADED_IGNORED = (".note.gnu.build-id",)


def loaded_sections(path: Path) -> dict[str, tuple[int, int, bytes | None]]:
    """name -> (address, size, bytes) of every SHF_ALLOC section of an ELF64
    executable; bytes is None for NOBITS (.bss)."""
    data = path.read_bytes()
    if data[:4] != b"\x7fELF" or data[4] != 2 or data[5] != 1:
        raise RuntimeError(f"{path.name} is not a little-endian ELF64 file")
    shoff, = struct.unpack_from("<Q", data, 0x28)
    shentsize, shnum, shstrndx = struct.unpack_from("<HHH", data, 0x3A)
    headers = [struct.unpack_from("<IIQQQQIIQQ", data, shoff + i * shentsize) for i in range(shnum)]
    names_at = headers[shstrndx][4]

    def name_of(offset: int) -> str:
        end = data.index(b"\0", names_at + offset)
        return data[names_at + offset:end].decode("ascii")

    sections = {}
    for name_off, kind, flags, addr, offset, size, *_ in headers:
        if not flags & 2:  # SHF_ALLOC
            continue
        name = name_of(name_off)
        if name in LOADED_IGNORED:
            continue
        sections[name] = (addr, size, None if kind == 8 else data[offset:offset + size])
    return sections


def same_loaded(reference: Path, candidate: Path, what: str) -> None:
    """The MUZZLE-built executable must load exactly the assembler-built one's bytes."""
    left, right = loaded_sections(reference), loaded_sections(candidate)
    if left.keys() != right.keys():
        raise RuntimeError(f"{what}: MUZZLE's link has sections {sorted(right)}, the assembler's {sorted(left)}")
    for name, (addr, size, content) in left.items():
        addr2, size2, content2 = right[name]
        if (addr, size) != (addr2, size2):
            raise RuntimeError(f"{what}: {name} is at {addr:#x}+{size:#x} with the assembler, "
                               f"{addr2:#x}+{size2:#x} with MUZZLE")
        if content != content2:
            at = next(i for i in range(size) if content[i] != content2[i])
            raise RuntimeError(f"{what}: MUZZLE's {name} differs from the assembler's at {addr + at:#x}")


def coff_object(path: Path) -> tuple[dict[str, tuple[int, int, bytes, list]], list[tuple]]:
    """Sections of a COFF object (characteristics, size, raw bytes, and
    relocations as (offset, type, target)) and its symbols as (name,
    section, value, storage class, type). A relocation's target is a
    symbol name, or ("section", name) for a section symbol. The file and
    aux records are left out: what is compared is what a linker reads."""
    data = path.read_bytes()
    machine, nsec, _, symoff, nsym, opt, _ = struct.unpack_from("<HHIIIHH", data, 0)
    if machine != 0x8664:
        raise RuntimeError(f"{path.name} is not an x86-64 COFF object")
    strings = symoff + nsym * 18

    def long_name(offset: int) -> str:
        end = data.index(b"\0", strings + offset)
        return data[strings + offset:end].decode("ascii")

    raw_sections = []
    for i in range(nsec):
        at = 20 + opt + 40 * i
        raw = data[at:at + 8]
        name = long_name(int(raw[1:].rstrip(b"\0"))) if raw[:1] == b"/" else raw.rstrip(b"\0").decode("ascii")
        _, _, size, pointer, relocs, _, count, _, chars = struct.unpack_from("<IIIIIIHHI", data, at + 8)
        raw_sections.append((name, size, pointer, relocs, count, chars))
    symbols = {}
    listed = []
    i = 0
    while i < nsym:
        at = symoff + 18 * i
        raw = data[at:at + 8]
        name = long_name(struct.unpack_from("<I", raw, 4)[0]) if raw[:4] == b"\0\0\0\0" else raw.rstrip(b"\0").decode("ascii")
        value, number, kind, cls, aux = struct.unpack_from("<IhHBB", data, at + 8)
        section = raw_sections[number - 1][0] if number > 0 else str(number)
        is_section = cls == 3 and number > 0 and value == 0 and name == section and aux == 1
        symbols[i] = ("section", name) if is_section else name
        if not is_section and cls != 103:  # IMAGE_SYM_CLASS_FILE
            listed.append((name, section, value, cls, kind))
        i += 1 + aux
    sections = {}
    for name, size, pointer, relocs, count, chars in raw_sections:
        first = 0
        if chars & 0x01000000:  # IMAGE_SCN_LNK_NRELOC_OVFL: the count is entry 0
            count = struct.unpack_from("<I", data, relocs)[0]
            first = 1
        table = []
        for r in range(first, count):
            offset, index, kind = struct.unpack_from("<IIH", data, relocs + 10 * r)
            table.append((offset, kind, symbols[index]))
        sections[name] = (chars & ~0x01000000, size, data[pointer:pointer + size] if pointer else b"", table)
    return sections, sorted(listed)


def same_coff(reference: Path, candidate: Path, what: str) -> None:
    """MUZZLE's COFF object must hold what the assembler's does: the same
    sections, bytes, relocations and symbols (unwind data included)."""
    (left, left_symbols), (right, right_symbols) = coff_object(reference), coff_object(candidate)
    for name in sorted(set(left) | set(right)):
        if name not in left or name not in right:
            if (left.get(name) or right[name])[1] == 0:
                continue  # an empty section one side does not list
            raise RuntimeError(f"{what}: section {name} only in the {'assembler' if name in left else 'MUZZLE'} object")
        (chars, size, content, table), (chars2, size2, content2, table2) = left[name], right[name]
        if (chars, size) != (chars2, size2):
            raise RuntimeError(f"{what}: {name} is {size} bytes, flags {chars:#x} with the assembler; "
                               f"{size2} bytes, flags {chars2:#x} with MUZZLE")
        if content != content2:
            at = next(i for i in range(size) if content[i] != content2[i])
            raise RuntimeError(f"{what}: MUZZLE's {name} differs from the assembler's at offset {at:#x}")
        if table != table2:
            at = next((i for i, pair in enumerate(zip(table, table2)) if pair[0] != pair[1]), min(len(table), len(table2)))
            raise RuntimeError(f"{what}: {name} relocation {at} differs: assembler "
                               f"{table[at] if at < len(table) else None}, MUZZLE {table2[at] if at < len(table2) else None}")
    if left_symbols != right_symbols:
        only = sorted(set(left_symbols) ^ set(right_symbols))[:3]
        raise RuntimeError(f"{what}: MUZZLE's symbols differ from the assembler's: {only}")


def win64_object(clang: str, railgun: Path, module: Path, work: Path, what: str) -> int:
    """RAILGUN's Win64 assembly (assembled by Clang for WIN64_TRIPLE, the
    oracle on any host) for `module` assembles, and MUZZLE's COFF
    object holds the same sections, relocations, symbols and unwind data
    as the assembler's. Returns the assembly's line count."""
    shot = run([str(railgun), str(module)], f"RAILGUN Win64 {what}")
    if shot.returncode != 0:
        raise RuntimeError(f"RAILGUN refused the Win64 module of {what}: {(shot.stdout + shot.stderr).strip()[-500:]}")
    assembly = work / "win64.s"
    assembly.write_text(shot.stdout, encoding="utf-8")
    assembled = work / "win64-as.obj"
    made = run([clang, f"--target={WIN64_TRIPLE}", "-c", "-x", "assembler", str(assembly), "-o", str(assembled)],
               f"assemble Win64 {what}")
    if made.returncode != 0:
        raise RuntimeError(f"RAILGUN's Win64 assembly for {what} did not assemble:\n{made.stderr[-2000:]}")
    muzzled = work / "win64-muzzle.obj"
    muzzle_object(railgun, module, muzzled, f"{what} (Win64)")
    same_coff(assembled, muzzled, f"{what} (Win64)")
    return shot.stdout.count("\n")


WIN64_OWN_MODULE = WORK / "win64-own" / "railgun.ll"


def emit_win64_module() -> subprocess.CompletedProcess[str]:
    """RAILGUN's own Win64 module. main starts this next to RAILGUN's build:
    each is one V4 front-end run over RAILGUN's sources, minutes on CI."""
    WIN64_OWN_MODULE.parent.mkdir(parents=True, exist_ok=True)
    return run([sys.executable, "-u", str(V4_ROOT / "tools" / "build_v4.py"), *map(str, RAILGUN_SOURCES),
                "-o", str(WIN64_OWN_MODULE), "--emit-llvm", "--target", WIN64_TRIPLE, "--bootstrap-root"],
               "RAILGUN Win64 module")


def win64_cross(clang: str, compiler: Path, railgun: Path, sources: list[Path], jobs: int,
                own_module: Future[subprocess.CompletedProcess[str]]) -> None:
    """Every example's Win64 module, and RAILGUN's own, through RECOIL's
    Win64 assembly and MUZZLE's COFF writer (checked against Clang's
    assembler; the programs run in the gate on a Windows host)."""
    work = WORK / "win64"
    work.mkdir(parents=True, exist_ok=True)
    own = work / "railgun"
    own.mkdir(exist_ok=True)
    module = WIN64_OWN_MODULE
    built = own_module.result()
    if built.returncode != 0:
        raise RuntimeError(f"V4 did not emit RAILGUN's Win64 module:\n{built.stdout[-3000:]}{built.stderr[-3000:]}")
    lines = win64_object(clang, railgun, module, own, "RAILGUN's own module")
    failures: list[str] = []
    checked: list[str] = []

    def one(source: Path) -> None:
        try:
            _, text = llvm_module_gate.run_compiler(compiler, source, WIN64_TRIPLE, llvm_module_gate.root_mode(source),
                                                     check=False)
        except RuntimeError as exc:
            if llvm_module_gate.NATIVE_REFUSAL.search(str(exc)) is None:
                failures.append(str(exc))
            return
        place = work / source.stem
        place.mkdir(exist_ok=True)
        path = place / "module.ll"
        path.write_bytes(text.encode("utf-8"))
        try:
            win64_object(clang, railgun, path, place, source.name)
            checked.append(source.name)
        except RuntimeError as exc:
            failures.append(str(exc))

    with ThreadPoolExecutor(max_workers=jobs) as pool:
        list(pool.map(one, sources))
    if failures:
        raise RuntimeError("Win64 cross-check failed:\n" + "\n".join(sorted(failures)[:10]))
    if not os.environ.get("RAILGUN_GATE_KEEP"):
        shutil.rmtree(work, ignore_errors=True)
    print(f"railgun-gate Win64: RAILGUN's own module ({lines} lines) and {len(checked)} examples: RECOIL's Win64 "
          "assembly assembles, and every MUZZLE COFF object holds the assembler's sections, relocations, symbols "
          "and unwind data")


def v35_build(clang: str, railgun: Path) -> None:
    """The V3.5 compiler built from its C through RAILGUN, compared with the
    reference V3.5 compiler on V3.5's own source (--c and --llvm)."""
    if ON_WIN64:
        print("railgun-gate V3.5: not run (Clang's Win64 IR for V3.5 is a later step)")
        return
    reference = v35_seed.v35_compiler(clang)
    seed_work = reference.parent
    compiler_c = seed_work / "freakc_gen2.c"
    source = seed_work / "freakc_v3.fk"
    work = WORK / "v35"
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    module = work / "freakc_v35.ll"
    made = run([clang, "-w", "-O0", *v35_seed.C_FLAGS, "-S", "-emit-llvm", str(compiler_c),
                f"-I{checks.RUNTIME_ROOT}", "-o", str(module)], "V3.5 compiler C to LLVM text")
    if made.returncode != 0:
        raise RuntimeError(f"Clang did not turn V3.5's C into LLVM text:\n{made.stderr[-2000:]}")
    shot = run([str(railgun), str(module)], "RAILGUN on the V3.5 compiler")
    if shot.returncode != 0:
        raise RuntimeError(f"RAILGUN refused the V3.5 compiler: {shot.stdout.strip()[-500:]}")
    assembly = work / "freakc_v35.s"
    assembly.write_text(shot.stdout, encoding="utf-8")
    objects = [work / "freakc_v35.o", work / "freak_runtime.o"]
    steps = (
        ([clang, "-c", "-x", "assembler", str(assembly), "-o", str(objects[0])], "assemble the V3.5 compiler"),
        ([clang, "-w", "-O2", *v35_seed.C_FLAGS, "-c", str(checks.RUNTIME_ROOT / "freak_runtime.c"),
          f"-I{checks.RUNTIME_ROOT}", "-o", str(objects[1])], "V3.5 runtime object"),
        ([clang, "-w", *(str(path) for path in objects), "-o", str(work / "freakc_v35_railgun"),
          *checks.runtime_platform_final_link_args()], "link the V3.5 compiler"),
    )
    for command, label in steps:
        done_step = run(command, label)
        if done_step.returncode != 0:
            raise RuntimeError(f"{label} failed:\n{done_step.stderr[-2000:]}")
    muzzled = work / "freakc_v35_muzzle.o"
    muzzle_object(railgun, module, muzzled, "the V3.5 compiler")
    made = run([clang, "-w", str(muzzled), str(objects[1]), "-o", str(work / "freakc_v35_muzzle"),
                *checks.runtime_platform_final_link_args()], "link the V3.5 compiler (MUZZLE)")
    if made.returncode != 0:
        raise RuntimeError(f"the V3.5 compiler's MUZZLE object did not link:\n{made.stderr[-2000:]}")
    same_loaded(work / "freakc_v35_railgun", work / "freakc_v35_muzzle", "the V3.5 compiler")
    for flag, suffix in (("--c", ".c"), ("--llvm", ".ll")):
        outputs = []
        for name, compiler in (("reference", reference), ("railgun", work / "freakc_v35_railgun")):
            place = work / f"{name}{suffix}"
            place.mkdir()
            shutil.copyfile(source, place / source.name)
            # V3.5 writes <input><suffix> next to its input, so each compiler
            # gets its own copy of the source.
            ran = subprocess.run([str(compiler), source.name, flag], cwd=place, capture_output=True, text=True,
                                 timeout=STEP_TIMEOUT_SECONDS)
            if ran.returncode != 0:
                raise RuntimeError(f"V3.5 compiler ({name}) failed on its own source with {flag}:\n"
                                   f"{ran.stdout[-1500:]}{ran.stderr[-1500:]}")
            outputs.append((place / (source.name + suffix)).read_bytes())
        if outputs[0] != outputs[1]:
            raise RuntimeError(f"RAILGUN-built V3.5 compiler writes different {flag} output for its own source")
    print(f"railgun-gate V3.5: the RAILGUN-built V3.5 compiler ({shot.stdout.count(chr(10))} lines of assembly) "
          f"writes the same C and LLVM text for its own source as the reference; its MUZZLE object links the same")


def check_refusals(railgun: Path) -> None:
    work = WORK / "refusals"
    work.mkdir(parents=True, exist_ok=True)
    for name, text, wanted, *flags in REFUSALS:
        module = work / "module.ll"
        if text is None:
            module.unlink(missing_ok=True)
        else:
            module.write_text(text, encoding="utf-8")
        ran = run([str(railgun), *(flags[0] if flags else ()), str(module)], f"RAILGUN refusal: {name}")
        if ran.returncode != 1 or wanted not in ran.stdout:
            raise RuntimeError(f"RAILGUN did not refuse the {name} as expected:\n{ran.stdout[-1000:]}")
    print(f"railgun-gate refusals: {len(REFUSALS)} refused as expected")


def expectation(text: str, key: str) -> str | None:
    for line in text.splitlines():
        if line.startswith(f"; {key}:"):
            return line.split(":", 1)[1].strip()
    return None


def hashes(railgun: Path, program: Path, what: str) -> dict[str, str]:
    ran = run([str(railgun), "--rgir", str(program), "--hash"], f"rgir hash {what}")
    if ran.returncode != 0:
        raise RuntimeError(f"CONDENSER could not hash {what}: {ran.stdout[-500:]}")
    digests: dict[str, str] = {}
    for line in ran.stdout.splitlines():
        name, digest = line.split(" ")
        if len(digest) != 32 or name in digests:
            raise RuntimeError(f"CONDENSER printed a bad hash line for {what}: {line!r}")
        digests[name] = digest
    return digests


def check_hash(railgun: Path) -> None:
    lengths = [str(n) for n in BLAKE3_VECTORS]
    ran = run([str(railgun), "--blake3", *lengths], "BLAKE3 test vectors")
    got = dict(line.split(" ") for line in ran.stdout.splitlines()) if ran.returncode == 0 else {}
    wrong = [n for n in lengths if got.get(n) != BLAKE3_VECTORS[int(n)]]
    if wrong:
        raise RuntimeError(f"BLAKE3 disagrees with the official test vectors at lengths {', '.join(wrong)}:\n{ran.stdout[-1000:]}")
    pairs = 0
    for program in sorted(HASH_TESTS.glob("*.rgir")):
        digests = hashes(railgun, program, program.name)
        for name, digest in digests.items():
            group, variant = name.split("__", 1)
            base = digests.get(group + "__base")
            if base is None:
                raise RuntimeError(f"{program.name}: {name} has no {group}__base to compare with")
            if variant == "base":
                continue
            pairs += 1
            if variant.startswith("diff_") and digest == base:
                raise RuntimeError(f"{program.name}: {name} hashes like {group}__base but computes something else")
            if not variant.startswith("diff_") and digest != base:
                raise RuntimeError(f"{program.name}: {name} is alpha-equivalent to {group}__base but hashes differently")
        for name, pinned in HASH_V1_PINS.items():
            if name in digests and digests[name] != pinned:
                raise RuntimeError(f"{program.name}: {name} hashes to {digests[name]}, pinned {pinned} (stream format changed?)")
    print(f"railgun-gate hash: BLAKE3 matches {len(lengths)} official test vectors; "
          f"{pairs} canonical-hash variants agree or differ as written")


def expect_run(program: Path, text: str, what: str) -> None:
    """Run `program`; it must match the "; expect-exit:" / "; expect-stdout:" lines of `text`."""
    ran = run([str(program)], f"run {what}")
    wanted_exit = expectation(text, "expect-exit")
    wanted_out = expectation(text, "expect-stdout")
    if wanted_exit is None and wanted_out is None:
        raise RuntimeError(f"{what} names no expect-exit or expect-stdout line")
    if wanted_exit is not None and ran.returncode != int(wanted_exit):
        raise RuntimeError(f"{what} exited {ran.returncode}, expected {wanted_exit}")
    if wanted_out is not None:
        if ran.returncode != 0:
            raise RuntimeError(f"{what} exited {ran.returncode}")
        if ran.stdout.removesuffix("\n") != wanted_out.replace("\\n", "\n"):
            raise RuntimeError(f"{what} printed {ran.stdout!r}, expected {wanted_out!r}")


def check_windmill(railgun: Path) -> None:
    ran = run([str(railgun), "--windmill-test", str(WINDMILL_CASES), str(WINDMILL_SEED)], "Windmill stress test")
    if ran.returncode != 0 or not ran.stdout.startswith("windmill: ") or "all ok" not in ran.stdout:
        raise RuntimeError(f"MAGNETO's Windmill failed its stress test:\n{ran.stdout[-1000:]}")
    print(f"railgun-gate MAGNETO {ran.stdout.strip()}")


def check_rgir(clang: str, railgun: Path) -> None:
    if ON_WIN64:
        print("railgun-gate rgir: not run (SLAMFIRE lowers System V only so far)")
        return
    work = WORK / "rgir"
    work.mkdir(parents=True, exist_ok=True)
    programs = sorted(RGIR_TESTS.glob("*.rgir"))
    for program in programs:
        text = program.read_text(encoding="utf-8")
        printed = run([str(railgun), "--rgir", str(program), "--print"], f"rgir print {program.name}")
        if printed.returncode != 0 or printed.stdout != text:
            raise RuntimeError(f"rgir {program.name} does not print back as written:\n{printed.stdout[-1000:]}")
        obj = work / (program.stem + ".o")
        exe = work / program.stem
        shot = run([str(railgun), "--rgir", str(program), "-o", str(obj)], f"SLAMFIRE {program.name}")
        if shot.returncode != 0:
            raise RuntimeError(f"SLAMFIRE failed on {program.name}:\n{shot.stdout[-1000:]}")
        linked = run([clang, str(obj), "-o", str(exe)], f"link {program.name}")
        if linked.returncode != 0:
            raise RuntimeError(f"SLAMFIRE object for {program.name} does not link:\n{linked.stderr[-1000:]}")
        condensed_text(railgun, program, work, program.name)
        expect_run(exe, text, f"rgir {program.name} (SLAMFIRE)")
        for flags in (CONDENSE, ("--magneto",), CONDENSE_MAGNETO, RELEASE):
            stem = program.stem + "-" + "-".join(flag.strip("-") for flag in flags)
            built = condensed_object(railgun, program, work / (stem + ".o"), program.name, flags)
            linked = run([clang, str(built), "-o", str(work / stem)], f"link {stem}")
            if linked.returncode != 0:
                raise RuntimeError(f"the {' '.join(flags)} object for {program.name} does not link:\n{linked.stderr[-1000:]}")
            expect_run(work / stem, text, f"rgir {program.name} ({' '.join(flags)})")
    # CONDENSER's passes: each program condenses to exactly its
    # .condensed.rgir, and runs the same either way.
    condense = sorted(path for path in (RGIR_TESTS / "condense").glob("*.rgir") if not path.name.endswith(".condensed.rgir"))
    for program in condense:
        text = program.read_text(encoding="utf-8")
        wanted = program.with_name(program.stem + ".condensed.rgir").read_text(encoding="utf-8")
        if condensed_text(railgun, program, work, program.name) != wanted:
            raise RuntimeError(f"CONDENSER's output for {program.name} differs from {program.stem}.condensed.rgir")
        for flags, stem in (([], program.stem), (["--condense"], program.stem + "-condensed"),
                            (list(CONDENSE_MAGNETO), program.stem + "-magneto")):
            obj = work / (stem + ".o")
            shot = run([str(railgun), "--rgir", str(program), *flags, "-o", str(obj)], f"SLAMFIRE {stem}")
            if shot.returncode != 0 or run([clang, str(obj), "-o", str(work / stem)], f"link {stem}").returncode != 0:
                raise RuntimeError(f"{stem}: no program: {shot.stdout[-500:]}")
            expect_run(work / stem, text, f"rgir {stem}")
    bad = sorted((RGIR_TESTS / "bad").glob("*.rgir"))
    for program in bad:
        code = expectation(program.read_text(encoding="utf-8"), "expect-fail")
        ran = run([str(railgun), "--rgir", str(program), "--verify"], f"rgir verify {program.name}")
        if code is None or ran.returncode != 1 or f"RAILGUN-FAIL rgir-verify {code} " not in ran.stdout:
            raise RuntimeError(f"rgir verifier did not refuse {program.name} with {code}:\n{ran.stdout[-1000:]}")
    print(f"railgun-gate rgir: {len(programs)} programs print back and run as expected through SLAMFIRE + MUZZLE, "
          "plain, with CONDENSER's passes (whose printed result verifies), with MAGNETO, with both and through APFSDS, "
          f"{len(condense)} condense to their pinned output, "
          f"{len(bad)} refused by the verifier with their codes")


# RAILGUN prints its assembly on stdout; the V3.5 compiler's is about 20 MB.
STEP_OUTPUT_LIMIT_MB = 64


def run(command: list[str], label: str) -> subprocess.CompletedProcess[str]:
    return checks.run_with_heartbeat(command, label=label, timeout_seconds=STEP_TIMEOUT_SECONDS,
                                     memory_limit_mb=STEP_MEMORY_LIMIT_MB, output_limit_mb=STEP_OUTPUT_LIMIT_MB)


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
    llvm_exe = exe(work / "llvm")
    railgun_exe = exe(work / "railgun")
    llvm_link = inprocess.link(clang, [llvm_object, *extra, *runtime], llvm_exe)
    railgun_link = inprocess.link(clang, [railgun_object, *extra, *runtime], railgun_exe)
    if llvm_link.returncode != 0 and railgun_link.returncode != 0:
        reason = next((line for line in llvm_link.stderr.splitlines() if line.strip()), "")
        raise Skipped(f"{source.name}: neither route links (needs C the gate does not build): {reason[-200:]}")
    if llvm_link.returncode != 0 or railgun_link.returncode != 0:
        which, failed = ("LLVM", llvm_link) if llvm_link.returncode else ("RAILGUN", railgun_link)
        raise RuntimeError(f"{source.name}: only the {which} route failed to link:\n{failed.stderr[-2000:]}")
    muzzled = work / "muzzle.o"
    muzzle_object(railgun, module_path, muzzled, source.name)
    if ON_WIN64:
        same_coff(railgun_object, muzzled, source.name)
    else:
        muzzle_exe = work / "muzzle"
        muzzle_link = inprocess.link(clang, [muzzled, *extra, *runtime], muzzle_exe)
        if muzzle_link.returncode != 0:
            raise RuntimeError(f"{source.name}: the MUZZLE object did not link:\n{muzzle_link.stderr[-2000:]}")
        same_loaded(railgun_exe, muzzle_exe, source.name)
    llvm_run, railgun_run = inprocess.outcome(llvm_exe), inprocess.outcome(railgun_exe)
    routes: list[tuple[str, tuple]] = []
    if not ON_WIN64:
        # FUSE: the MUZZLE object and the runtime, linked by RAILGUN itself.
        fused = work / "fused"
        fuse_link(railgun, [muzzled, *extra, *runtime], fused, source.name)
        routes.append(("FUSE route", inprocess.outcome(fused)))
        rgir_obj, _ = rgir_object(railgun, module_path, work, "rgir", source.name)
        condensed_obj = condensed_object(railgun, work / "rgir.rgir", work / "condensed.o", source.name)
        magneto_obj = condensed_object(railgun, work / "rgir.rgir", work / "magneto.o", source.name, CONDENSE_MAGNETO)
        release_obj = condensed_object(railgun, work / "rgir.rgir", work / "release.o", source.name, RELEASE)
        for route, obj in (("rgir route", rgir_obj), ("CONDENSER route", condensed_obj), ("MAGNETO route", magneto_obj),
                           ("APFSDS route", release_obj)):
            route_exe = work / (obj.stem + ".exe")
            route_link = inprocess.link(clang, [obj, *extra, *runtime], route_exe)
            if route_link.returncode != 0:
                raise RuntimeError(f"{source.name}: the {route} did not link:\n{route_link.stderr[-2000:]}")
            routes.append((route, inprocess.outcome(route_exe)))
    for route, route_run in routes:
        if route_run == llvm_run:
            continue
        if llvm_run[0] != route_run[0]:
            raise RuntimeError(f"{source.name}: exit status LLVM {llvm_run[0]}, {route} {route_run[0]}")
        for name, left, right in (("stdout", llvm_run[1], route_run[1]), ("stderr", llvm_run[2], route_run[2])):
            if left != right:
                raise RuntimeError(f"{source.name}: {route}: {inprocess.first_difference(name, left, right).replace('text', 'LLVM', 1).replace('in-process', route)}")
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
    if triple not in SUPPORTED_TRIPLES or platform.machine() not in ("x86_64", "AMD64"):
        print(f"railgun-gate: RAILGUN targets {', '.join(SUPPORTED_TRIPLES)}; host is {triple}, nothing to compare")
        return 0
    started = time.monotonic()
    inprocess.Mode.work = WORK
    background = ThreadPoolExecutor(max_workers=1)
    win64_module: Future[subprocess.CompletedProcess[str]] | None = None
    try:
        compiler = build_v4.bootstrap(clang)
        if not ON_WIN64:
            # The Win64 module's front-end run overlaps RAILGUN's own build.
            win64_module = background.submit(emit_win64_module)
        runtime = inprocess.runtime_objects(clang)
        railgun = self_build(clang, build_railgun(clang), runtime)
        check_refusals(railgun)
        check_rgir(clang, railgun)
        check_hash(railgun)
        check_windmill(railgun)
        check_kernels(clang)
        v35_build(clang, railgun)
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
    if win64_module is not None:  # on Windows the examples above already are Win64
        try:
            win64_cross(clang, compiler, railgun, sources, args.jobs, win64_module)
        except RuntimeError as exc:
            failures.append(str(exc))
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
