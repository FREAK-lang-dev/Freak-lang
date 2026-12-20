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

* macOS (arm64): ld64.lld against the macOS SDK's libSystem (found through
  $SDKROOT or `xcrun --show-sdk-path`, the Command Line Tools' SDK locator,
  not Clang), with compiler-rt's libclang_rt.osx.a from the pinned release.

Windows (COFF) follows; wasm32 already passes its arguments to wasm-ld
itself (wasm_target.py).

Run it to print the plan for the host:

    python src/compiler/v4/tools/link_plan.py [--llvm-root DIR] a.o b.o -o prog
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
import platform
import re
import subprocess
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
MACHO_LLD_FLAVOR = "ld64.lld"


# ---- macOS ------------------------------------------------------------------

# platform.machine() -> ld64's -arch name. freak ships macOS on arm64 only
# (build_v4.host_target); add x86_64 here with the release.
MACHO_ARCHES = {"arm64": "arm64", "aarch64": "arm64"}

# compiler-rt's builtins for every Apple platform version live in one
# archive under lib/clang/<major>/lib/darwin/ (Clang's driver links it last).
DARWIN_BUILTINS = "libclang_rt.osx.a"

# The SDK to link against, as Apple's tools take it; else xcrun finds it.
SDK_ENV = "SDKROOT"
# The oldest macOS the program runs on, as Clang's driver reads it; else the
# SDK's own version (Clang's choice when nothing names one, so objects Clang
# compiled for the runtime carry the same minimum and LLD has nothing to warn).
DEPLOYMENT_ENV = "MACOSX_DEPLOYMENT_TARGET"
# How long `xcrun --show-sdk-path` may take (it caches after the first run;
# a cold run on a CI image can take a few seconds).
XCRUN_TIMEOUT_SECONDS = 60

_VERSION = re.compile(r"[0-9]+(\.[0-9]+){0,2}")


def macho_arch(machine: str | None = None) -> str:
    name = (machine or platform.machine()).lower()
    try:
        return MACHO_ARCHES[name]
    except KeyError:
        raise LinkPlanError(f"freak's own macOS link plan covers arm64, not {name}") from None


def macos_sdk(environ: dict[str, str] | None = None) -> Path:
    """The macOS SDK: $SDKROOT, else what `xcrun --sdk macosx --show-sdk-path`
    prints. It holds usr/lib/libSystem.tbd, which every program links."""
    env = os.environ if environ is None else environ
    value = env.get(SDK_ENV, "")
    if not value:
        try:
            found = subprocess.run(["xcrun", "--sdk", "macosx", "--show-sdk-path"], capture_output=True,
                                   text=True, check=False, timeout=XCRUN_TIMEOUT_SECONDS)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise LinkPlanError(f"no macOS SDK: set {SDK_ENV} or install the Command Line Tools "
                                f"(xcode-select --install); xcrun failed: {exc}") from None
        value = found.stdout.strip()
        if found.returncode != 0 or not value:
            raise LinkPlanError(f"no macOS SDK: set {SDK_ENV} or install the Command Line Tools "
                                f"(xcode-select --install); xcrun said: {found.stderr.strip()}")
    sdk = Path(value)
    if not (sdk / "usr/lib/libSystem.tbd").is_file():
        raise LinkPlanError(f"{sdk} is not a macOS SDK (no usr/lib/libSystem.tbd)")
    return sdk


def sdk_version(sdk: Path) -> str:
    """The SDK's version from its SDKSettings.json ("Version": "15.2"), the
    file Clang's driver reads for the same number."""
    settings = sdk / "SDKSettings.json"
    try:
        version = str(json.loads(settings.read_text(encoding="utf-8"))["Version"])
    except (OSError, ValueError, KeyError) as exc:
        raise LinkPlanError(f"cannot read the SDK version from {settings}: {exc}") from None
    if not _VERSION.fullmatch(version):
        raise LinkPlanError(f"{settings} names version {version!r}, not N[.N[.N]]")
    return version


def deployment_target(sdk_version_text: str, environ: dict[str, str] | None = None) -> str:
    env = os.environ if environ is None else environ
    value = env.get(DEPLOYMENT_ENV, "") or sdk_version_text
    if not _VERSION.fullmatch(value):
        raise LinkPlanError(f"{DEPLOYMENT_ENV}={value!r} is not a macOS version (N[.N[.N]])")
    return value


def darwin_compiler_rt(root: Path) -> Path:
    found = sorted((root / "lib/clang").glob(f"*/lib/darwin/{DARWIN_BUILTINS}"))
    if not found:
        raise LinkPlanError(f"{DARWIN_BUILTINS} not found under {root / 'lib/clang'}: the LLVM tree predates "
                            "trim-5 or is not the pinned release; fetch it again")
    return found[-1]


def macho_link_arguments(root: Path, objects: list[Path], output: Path, *,
                         machine: str | None = None, sdk: Path | None = None,
                         environ: dict[str, str] | None = None) -> list[str]:
    """ld64.lld's arguments (without the program name) to link `objects`
    into a macOS executable `output`.

    Same shape as Clang's own line (`clang -###` on macOS): arch, platform
    version, SDK root, the program, libSystem, then compiler-rt's builtins.
    No start files: dyld calls main directly (LC_MAIN)."""
    arch = macho_arch(machine)
    sdk = sdk if sdk is not None else macos_sdk(environ)
    version = sdk_version(sdk)
    return [
        "-demangle", "-dynamic", "-arch", arch,
        "-platform_version", "macos", deployment_target(version, environ), version,
        "-syslibroot", str(sdk),
        "-o", str(output),
        *(str(path) for path in objects),
        "-lSystem", str(darwin_compiler_rt(root)),
    ]


# ---- the host ----------------------------------------------------------------

def elf_host() -> bool:
    """Linux glibc on an architecture ELF_TARGETS covers."""
    return sys.platform.startswith("linux") and platform.machine().lower() in ELF_TARGETS


def macho_host() -> bool:
    return sys.platform == "darwin" and platform.machine().lower() in MACHO_ARCHES


def supported_host() -> bool:
    """Whether freak's own plan covers this host: Linux glibc or macOS arm64."""
    return elf_host() or macho_host()


def host_link_command(root: Path, objects: list[Path], output: Path) -> list[str]:
    """[LLD flavour, *arguments] for the host: the line a link driver runs."""
    if elf_host():
        return [LLD_FLAVOR, *elf_link_arguments(root, objects, output)]
    if macho_host():
        return [MACHO_LLD_FLAVOR, *macho_link_arguments(root, objects, output)]
    raise LinkPlanError(f"no own link plan for {sys.platform} {platform.machine()} yet")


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
        print(" ".join(host_link_command(root, args.objects, args.output)))
    except (LinkPlanError, RuntimeError) as exc:
        print(f"link_plan: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
