#!/usr/bin/env python3
"""freak's own native link plan: the linker arguments for a program, without
asking Clang's driver (`clang -###`) what it would pass.

The in-process route compiles with the LLVM linked into freak and links
through LLD in process (llvm_bridge/freak_lld_shim.cpp). Until now the gates
still ran `clang -###` to learn the link line. This module writes that line
itself, so a host needs no Clang to link:

* Linux (glibc, x86-64 and arm64): a dynamically linked PIE against the
  system glibc (its start files from libc6-dev / glibc-devel, its libc.so and
  libm.so), with compiler-rt's crtbegin/crtend and builtins from the pinned
  LLVM release in place of GCC's crtbeginS.o/crtendS.o and libgcc. Decided
  2026-12-19: system glibc first; a bundled musl for --static links later.

macOS (ld64.lld with the SDK), Windows (COFF) and wasm32 follow; wasm
already passes its arguments to wasm-ld itself (wasm_target.py).

Run it to print the plan for the host:

    python src/compiler/v4/tools/link_plan.py [--llvm-root DIR] a.o b.o -o prog
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
import platform
import sys


class LinkPlanError(RuntimeError):
    """The host lacks a piece the plan needs; the message names the package."""


@dataclass(frozen=True)
class ElfTarget:
    """One Linux glibc target. Every value is an ABI fact of the platform,
    the same one GCC's and Clang's drivers hard-code for it; it changes only
    if the platform's ABI does."""
    # LLD's -m emulation name for the target's ELF flavour.
    emulation: str
    # PT_INTERP: the glibc dynamic loader's fixed path on this architecture.
    dynamic_linker: str
    # The Debian/Ubuntu multiarch directory name (lib/<multiarch>/).
    multiarch: str
    # The triple the LLVM release names its compiler-rt directory after.
    compiler_rt_triple: str


# Keyed by platform.machine(). Add an architecture here (and to CI) when the
# release ships freak for it.
ELF_TARGETS = {
    "x86_64": ElfTarget("elf_x86_64", "/lib64/ld-linux-x86-64.so.2", "x86_64-linux-gnu",
                        "x86_64-unknown-linux-gnu"),
    "aarch64": ElfTarget("aarch64linux", "/lib/ld-linux-aarch64.so.1", "aarch64-linux-gnu",
                         "aarch64-unknown-linux-gnu"),
}
ELF_TARGETS["arm64"] = ELF_TARGETS["aarch64"]

# glibc's start files, in link order around the program: Scrt1.o (the PIE
# _start), crti.o (the .init/.fini prologue) and, last, crtn.o (epilogue).
GLIBC_START = ("Scrt1.o", "crti.o")
GLIBC_END = ("crtn.o",)

# compiler-rt's replacements for GCC's crtbeginS.o/crtendS.o and libgcc.a.
CRT_BEGIN = "clang_rt.crtbegin.o"
CRT_END = "clang_rt.crtend.o"
BUILTINS = "libclang_rt.builtins.a"

# The libraries every freak program links on Linux, after its objects:
# check_v4.runtime_platform_link_args() ("-lm" for the runtime's maths), then
# libc. Keep in step with that function.
LINUX_LIBRARIES = ("-lm",)
# freak's runtime objects define some symbols the module defines too (the
# same rule as check_v4.runtime_platform_final_link_args, "-Wl,-z,muldefs").
LINUX_MULDEFS = ("-z", "muldefs")


def host_elf_target(machine: str | None = None) -> ElfTarget:
    name = (machine or platform.machine()).lower()
    try:
        return ELF_TARGETS[name]
    except KeyError:
        raise LinkPlanError(f"freak's own Linux link plan covers {', '.join(sorted(set(ELF_TARGETS)))}, "
                            f"not {name}") from None


def glibc_dirs(target: ElfTarget, prefix: Path = Path("/")) -> list[Path]:
    """The system library directories, in the order GCC's driver searches
    them: multiarch (Debian, Ubuntu) first, then lib64 (Fedora, Arch, SUSE),
    then plain lib. Only directories that exist are kept."""
    candidates = [prefix / "usr/lib" / target.multiarch, prefix / "lib" / target.multiarch,
                  prefix / "usr/lib64", prefix / "lib64", prefix / "usr/lib", prefix / "lib"]
    seen: list[Path] = []
    for directory in candidates:
        if directory.is_dir() and directory.resolve() not in {d.resolve() for d in seen}:
            seen.append(directory)
    return seen


def find_glibc_file(name: str, dirs: list[Path]) -> Path:
    for directory in dirs:
        if (directory / name).is_file():
            return directory / name
    raise LinkPlanError(f"{name} not found in {', '.join(map(str, dirs)) or 'any system library directory'}: "
                        "install the C library's development files (libc6-dev on Debian and Ubuntu, "
                        "glibc-devel on Fedora and SUSE)")


def compiler_rt_dir(root: Path, target: ElfTarget) -> Path:
    """lib/clang/<major>/lib/<triple>/ in the pinned LLVM release (kept by
    build_llvm_bridge's trim; one major per release)."""
    found = sorted((root / "lib/clang").glob(f"*/lib/{target.compiler_rt_triple}"))
    if not found:
        raise LinkPlanError(f"compiler-rt for {target.compiler_rt_triple} not found under {root / 'lib/clang'}: "
                            "the LLVM tree predates trim-5 or is not the pinned release; fetch it again")
    directory = found[-1]
    for name in (CRT_BEGIN, CRT_END, BUILTINS):
        if not (directory / name).is_file():
            raise LinkPlanError(f"{directory / name} is missing from the LLVM release")
    return directory


def elf_link_arguments(root: Path, objects: list[Path], output: Path, *,
                       machine: str | None = None, prefix: Path = Path("/"),
                       compiler_rt: Path | None = None) -> list[str]:
    """ld.lld's arguments (without the program name) to link `objects` into
    a PIE executable `output` against the system glibc.

    Same shape as Clang's own line (`clang -###` with --rtlib=compiler-rt):
    start files, search paths, the program, its libraries, then builtins on
    both sides of libc and the end files."""
    target = host_elf_target(machine)
    dirs = glibc_dirs(target, prefix)
    # compiler_rt: a directory already holding the three pieces (where
    # freak_lb_build finds them, next to itself) instead of the LLVM tree's.
    rt = compiler_rt if compiler_rt is not None else compiler_rt_dir(root, target)
    builtins = str(rt / BUILTINS)
    return [
        "-z", "relro", "--hash-style=gnu", "--build-id", "--eh-frame-hdr",
        "-m", target.emulation, "-pie", "-dynamic-linker", target.dynamic_linker,
        "-o", str(output),
        *(str(find_glibc_file(name, dirs)) for name in GLIBC_START),
        str(rt / CRT_BEGIN),
        *(f"-L{directory}" for directory in dirs),
        *(str(path) for path in objects),
        *LINUX_LIBRARIES, *LINUX_MULDEFS,
        builtins, "-lc", builtins,
        str(rt / CRT_END),
        *(str(find_glibc_file(name, dirs)) for name in GLIBC_END),
    ]


# LLD's driver name for each flavour of freak's own plan, passed as the link
# driver's first argument (freak_lb_link_driver ld.lld ...).
LLD_FLAVOR = "ld.lld"


def supported_host() -> bool:
    """Whether freak's own plan covers this host (Linux glibc for now)."""
    return sys.platform.startswith("linux") and platform.machine().lower() in ELF_TARGETS


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("objects", nargs="+", type=Path)
    parser.add_argument("-o", dest="output", type=Path, required=True)
    parser.add_argument("--llvm-root", type=Path, default=None)
    args = parser.parse_args()
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import build_llvm_bridge  # noqa: E402  (sibling tool)
    if not supported_host():
        print(f"link_plan: no own plan for {sys.platform} {platform.machine()} yet", file=sys.stderr)
        return 2
    try:
        root = build_llvm_bridge.resolve_root(args.llvm_root)
        print(" ".join([LLD_FLAVOR, *elf_link_arguments(root, args.objects, args.output)]))
    except (LinkPlanError, RuntimeError) as exc:
        print(f"link_plan: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
