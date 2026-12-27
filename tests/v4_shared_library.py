#!/usr/bin/env python3
"""V4 shared libraries: a DLL on Windows, a .so on Linux.

Builds src/compiler/v4/examples/shared_library/plugin.fk, then calls it from
Python and, when a C# compiler is here, from Host.cs (the same DllImport calls
a Unity script makes). Also checks that only the launched tasks are visible,
that root values are set when the library loads, that two libraries in one
process keep their own state, and that bad libraries are refused by name.

tests/v4_cli_route.py calls verify_cli() on the installed `freak`; standalone,
this builds with build_v4.py, which also works on Windows:

    python tests/v4_shared_library.py --work NEW_DIR [--require-csharp]
"""
from __future__ import annotations

import argparse
import ctypes
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Callable

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "src/compiler/v4/examples/shared_library"
BUILD_V4 = ROOT / "src/compiler/v4/tools/build_v4.py"
WINDOWS_TRIPLE = "x86_64-w64-windows-gnu"
WINDOWS = os.name == "nt"

# Literal on purpose: what the example promises, not what the build reports.
EXPORTS = {"add", "lerp", "is_even", "scale_all", "greet", "count_down"}
HOST_OUTPUT = """add 42
lerp True
is_even True False
scale_all True
Hello, Mitsurugi \u00e9 \u5fa1\u5263!
count_down 3 2 1 0
"""

# Root values, a word and a list among them, are set by the library's load
# constructor. Two copies must count on their own.
STATE = """use std::ffi::{c_int}
pilot mut count = 40
pilot mut name = "ab" + "cd"
@extern_callback("C")
launch task next_count() -> c_int {
    count = count + 1
    give back count + name.length()
}
"""

DIVIDING = """use std::ffi::{c_int}
@extern_callback("C")
launch task divide(a: c_int, b: c_int) -> c_int { give back a / b }
"""

# An imported file's launched callback stays inside the library.
IMPORTING = """use helper::{twice}
use std::ffi::{c_int}
@extern_callback("C")
launch task quad(a: c_int) -> c_int { give back twice(twice(a)) }
"""
HELPER = """use std::ffi::{c_int}
@extern_callback("C")
launch task twice(a: c_int) -> c_int { give back a * 2 }
"""

REFUSED = {
    "close": ("""@extern_callback("C")
launch task close(a: std::ffi::c_int) -> std::ffi::c_int { give back a }
""", "a shared library cannot export close"),
    "nothing": ("""@extern_callback("C")
task quiet(a: std::ffi::c_int) -> std::ffi::c_int { give back a }
""", "a shared library exports nothing here"),
}

# Builds SOURCE as a library at OUTPUT with extra options; the exit status and
# everything printed.
Builder = Callable[..., "tuple[int, str]"]


def library_name(stem: str) -> str:
    return stem + ".dll" if WINDOWS else f"lib{stem}.so"


def exported(library: Path) -> set[str]:
    """The names other programs can look up, read from the file."""
    if library.suffix == ".dll":
        tool = next((found for name in ("llvm-readobj", *(f"llvm-readobj-{v}" for v in range(22, 14, -1)))
                     if (found := shutil.which(name))), None)
        if tool is None:
            return set()
        listing = subprocess.run([tool, "--coff-exports", str(library)], capture_output=True, text=True, check=True).stdout
        return {line.split()[1] for line in listing.splitlines() if line.strip().startswith("Name:")}
    listing = subprocess.run(["nm", "-D", "--defined-only", str(library)], capture_output=True, text=True, check=True).stdout
    return {line.split()[-1] for line in listing.splitlines() if line.strip()}


def call_example(library: Path) -> None:
    lib = ctypes.CDLL(str(library))
    c_float, c_int = ctypes.c_float, ctypes.c_int
    assert lib.add(40, -50) == -10
    lib.lerp.argtypes, lib.lerp.restype = [c_float] * 3, c_float
    assert lib.lerp(0, 10, 0.25) == 2.5
    lib.is_even.restype = ctypes.c_bool
    assert lib.is_even(4) and not lib.is_even(7)
    values = (c_float * 3)(1, 2, 3)
    lib.scale_all.argtypes, lib.scale_all.restype = [ctypes.POINTER(c_float), c_int, c_float], None
    lib.scale_all(values, 3, 2.5)
    assert list(values) == [2.5, 5.0, 7.5]
    name, whole = "\u5fa1\u5263".encode(), "Hello, \u5fa1\u5263!".encode()
    small = ctypes.create_string_buffer(5)
    # A buffer that is too small is filled, never overrun, and the need told.
    assert lib.greet(name, len(name), small, 4) == len(whole)
    assert small.raw == whole[:4] + b"\0", small.raw
    seen: list[int] = []
    tick = ctypes.CFUNCTYPE(None, c_int)(seen.append)
    lib.count_down(3, tick)
    assert seen == [3, 2, 1, 0]
    for hidden in ("private_helper", "text_from", "main", "freak_v4_word_drop"):
        try:
            getattr(lib, hidden)
        except AttributeError:
            continue
        raise AssertionError(f"{library.name} shows {hidden}")


def csharp(work: Path, folder: Path, required: bool) -> str:
    """Run Host.cs beside the library: Mono (Unity's own runtime) or .NET."""
    mcs, mono, dotnet = shutil.which("mcs"), shutil.which("mono"), shutil.which("dotnet")
    env = {**os.environ, "LD_LIBRARY_PATH": str(folder)}
    if mcs and mono and not WINDOWS:
        subprocess.run([mcs, "-out:" + str(folder / "Host.exe"), str(EXAMPLE / "Host.cs")], check=True)
        command, runtime = [mono, str(folder / "Host.exe")], "Mono"
    elif dotnet:
        version = subprocess.check_output([dotnet, "--version"], text=True, cwd=work).split(".")[0]
        project = work / "host"
        project.mkdir()
        shutil.copy2(EXAMPLE / "Host.cs", project)
        (project / "host.csproj").write_text(
            '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><OutputType>Exe</OutputType>'
            f"<TargetFramework>net{version}.0</TargetFramework></PropertyGroup></Project>\n", encoding="utf-8")
        # The SDK leaves sources under the output folder out of the build, so
        # that folder has to be inside the project, not around it.
        output = project / "out"
        built = subprocess.run([dotnet, "build", "-v", "quiet", "-o", str(output), str(project / "host.csproj")],
                               capture_output=True, text=True, timeout=300)
        assert built.returncode == 0, built.stdout + built.stderr
        shutil.copy2(folder / library_name("plugin"), output)
        command, runtime = [dotnet, str(output / "host.dll")], ".NET " + version
    else:
        assert not required, "--require-csharp: no mcs and mono, and no dotnet"
        return "C# host skipped: no Mono or .NET here"
    ran = subprocess.run(command, cwd=folder, env=env, capture_output=True, timeout=120)
    printed = ran.stdout.decode("utf-8").replace("\r\n", "\n").lstrip("\ufeff")
    assert (ran.returncode, printed) == (0, HOST_OUTPUT), (ran.returncode, printed, ran.stderr)
    return f"C# host (DllImport) on {runtime}: numbers, bool, array, text, callback"


def verify(build: Builder, work: Path, require_csharp: bool = False) -> list[str]:
    work.mkdir(parents=True)
    checks = []

    def library(stem: str, source: str, *options: str) -> Path:
        path = work / f"{stem}.fk"
        path.write_text(source, encoding="utf-8")
        output = work / library_name(stem)
        status, printed = build(path, output, *options)
        assert status == 0 and output.is_file(), (stem, status, printed)
        return output

    (work / "helper.fk").write_text(HELPER, encoding="utf-8")
    plugin = library("plugin", (EXAMPLE / "plugin.fk").read_text(encoding="utf-8"))
    call_example(plugin)
    visible = exported(plugin)
    if plugin.suffix == ".so":
        assert visible == EXPORTS, visible
    else:
        assert not visible or EXPORTS <= visible, visible
    checks.append("shared library: exact exports, called from Python")
    checks.append("shared library: " + csharp(work, work, require_csharp))

    first = library("state", STATE, "--bootstrap-root")
    second = work / library_name("state_again")
    shutil.copy2(first, second)
    one, two = ctypes.CDLL(str(first)), ctypes.CDLL(str(second))
    assert [one.next_count(), one.next_count(), two.next_count()] == [45, 46, 45]
    checks.append("shared library: root values set on load, and separate for two libraries in one process")

    # A panic ends the host process with the status a FREAK program has.
    dividing = library("dividing", DIVIDING)
    ran = subprocess.run([sys.executable, "-c", f"import ctypes; ctypes.CDLL({str(dividing)!r}).divide(1, 0)"],
                         capture_output=True, text=True)
    assert ran.returncode == 101 and "division by zero" in ran.stderr + ran.stdout, (ran.returncode, ran.stderr)
    checks.append("shared library: a panic exits with status 101")

    quad = ctypes.CDLL(str(library("importing", IMPORTING, "-g")))
    assert quad.quad(5) == 20 and not hasattr(quad, "twice")
    checks.append("shared library: imported tasks stay inside (also with -g)")

    for stem, (source, message) in REFUSED.items():
        path = work / f"{stem}.fk"
        path.write_text(source, encoding="utf-8")
        output = work / library_name(stem)
        status, printed = build(path, output)
        assert status != 0 and message in printed and not output.exists(), (stem, status, printed)
    checks.append(f"shared library: {len(REFUSED)} named refusals")
    return checks


def verify_cli(cli: Path, env: dict[str, str], work: Path, windows_clang: str) -> list[str]:
    """`freak build --shared` through the installed CLI and its launcher."""
    def freak(*args: str, cwd: Path = work, extra: dict[str, str] | None = None) -> tuple[int, str]:
        ran = subprocess.run([str(cli), *args], cwd=cwd, env={**env, "NO_COLOR": "1", **(extra or {})},
                             capture_output=True, timeout=300)
        return ran.returncode, (ran.stdout + ran.stderr).decode("utf-8", "replace")

    def build(source: Path, output: Path, *options: str) -> tuple[int, str]:
        return freak("build", str(source), "--v4", "--shared", "-o", str(output), *options)

    if sys.platform == "darwin":
        work.mkdir(parents=True)
        (work / "plugin.fk").write_bytes((EXAMPLE / "plugin.fk").read_bytes())
        status, printed = build(work / "plugin.fk", work / "libplugin.dylib")
        assert status != 0 and "--shared builds a .so for Linux or a DLL for Windows" in printed, (status, printed)
        return ["shared library: refused by name on macOS"]

    checks = verify(build, work)
    # A comma, which the linker options must not split at.
    names = work / "names,here"
    names.mkdir()
    shutil.copy2(work / "importing.fk", names)
    shutil.copy2(work / "helper.fk", names)
    # The default name and compiler, and the profiles that link differently.
    for options in ((), ("--opt=0",), ("--lto",), ("--size-sections",)):
        status, printed = freak("build", "importing.fk", "--shared", *options, cwd=names,
                                extra={"FREAK_DEFAULT_COMPILER": ""})
        assert status == 0, (options, printed)
        built = names / "libimporting.so"
        assert exported(built) == {"quad"}, (options, exported(built))
        ran = subprocess.run([sys.executable, "-c", f"import ctypes; print(ctypes.CDLL({str(built)!r}).quad(5))"],
                             capture_output=True, text=True, check=True)
        assert ran.stdout.strip() == "20", (options, ran.stdout)
        built.unlink()
    checks.append("shared library: libNAME.so by default; --opt=0, --lto and --size-sections link and run")

    for compiler in ("--v4", "--v3.5"):
        status, printed = freak("run", "importing.fk", compiler, "--shared", cwd=names)
        assert status != 0 and "a library has no main to run" in printed, (compiler, printed)
    status, printed = freak("build", "importing.fk", "--v3.5", "--shared", cwd=names)
    assert status != 0 and "with V4 only" in printed, printed
    checks.append("shared library: freak run and --v3.5 refuse --shared by name")

    if windows_clang != env.get("FREAK_CLANG"):
        # A Windows toolchain is here: cross-link the DLL and read it back.
        status, printed = freak("build", str(work / "plugin.fk"), "--v4", "--shared", f"--target={WINDOWS_TRIPLE}",
                                extra={"FREAK_CLANG": windows_clang})
        dll = work / "plugin.dll"
        assert status == 0 and dll.read_bytes()[:2] == b"MZ", printed
        visible = exported(dll)
        assert not visible or EXPORTS <= visible, visible
        checks.append("shared library: Windows DLL cross-linked" + (", exports read back" if visible else ""))
    return checks


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--work", type=Path, required=True, help="new directory for sources and libraries")
    parser.add_argument("--require-csharp", action="store_true", help="fail when no C# runtime is here")
    args = parser.parse_args()

    def build(source: Path, output: Path, *options: str) -> tuple[int, str]:
        ran = subprocess.run([sys.executable, "-u", str(BUILD_V4), str(source), "--shared", "-o", str(output), *options],
                             cwd=ROOT, capture_output=True, timeout=900)
        return ran.returncode, (ran.stdout + ran.stderr).decode("utf-8", "replace")

    for check in verify(build, args.work.resolve(), args.require_csharp):
        print("ok  " + check)
    return 0


if __name__ == "__main__":
    sys.exit(main())
