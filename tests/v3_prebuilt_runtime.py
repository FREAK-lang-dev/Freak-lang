#!/usr/bin/env python3
"""Packaged runtime objects (runtime/prebuilt/) in native builds.

  python3 tests/v3_prebuilt_runtime.py --install DIR
      tests a copy of an installed-layout FREAK (bin/, runtime/, std/) whose
      freak was stamped by tools/prebuilt_runtime.py
  python3 tests/v3_prebuilt_runtime.py --v3 build/freakc_v3_stage2 --llvm LLVM
      makes that install from this checkout first, the way a release does
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PROGRAM = """task main() -> void {
    pilot names: List<word> = ["Meiya", "Sumika"]
    names.push("Yuuko")
    say word_from_int(names.length()) + " " + names[2]
}
"""
EXPECTED = "3 Yuuko"
UI_PROGRAM = """task main() -> void {
    pilot handle = ui::create_window("FREAK packaged runtime", 64, 64, 1)
    if handle != 0 { say "3 Yuuko" }
    ui::destroy_window(handle)
}
"""
TLS_PROGRAM = "use std::tls\n" + PROGRAM
WINDOWS = sys.platform == "win32"
EXE = ".exe" if WINDOWS else ""
ROOT = Path(__file__).resolve().parents[1]


def make_install(root: Path, v3: Path, llvm: Path) -> Path:
    """Stages a release-layout install whose freak is stamped for its objects."""
    home, build = root / "made", root / "make"
    build.mkdir()
    for line in (ROOT / "packaging/distribution-files.manifest").read_text(encoding="utf-8").splitlines():
        source, _, destination = line.partition("|")
        if destination and not line.startswith("#"):
            (home / destination).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / source, home / destination)
    tool = [sys.executable, str(ROOT / "tools/prebuilt_runtime.py")]
    objects, cli = home / "runtime/prebuilt", build / "cli.fk"
    subprocess.run([*tool, "build", "--out", str(objects)], check=True)
    sources = (ROOT / "packaging/cli-sources.manifest").read_text(encoding="utf-8").split()
    cli.write_bytes(b"".join((ROOT / source).read_bytes() for source in sources))
    subprocess.run([*tool, "stamp", "--out", str(objects), "--cli", str(cli)], check=True)
    subprocess.run([str(v3), str(cli), "--c"], check=True, cwd=ROOT, stdout=subprocess.DEVNULL)
    (home / "bin").mkdir()
    subprocess.run([sys.executable, str(ROOT / "tools/irbuilder_cli.py"), "link", "--llvm", str(llvm),
                    "--cli-c", str(build / "cli.fk.c"), "--out", str(home / f"bin/freak{EXE}")], check=True)
    if WINDOWS:
        shutil.copyfile(llvm / "bin/LLVM-C.dll", home / "runtime/LLVM-C.dll")
    return home


class Install:
    def __init__(self, source: Path, root: Path):
        self.source, self.root = source, root
        self.home = root / "freak"
        shutil.copytree(source, self.home, ignore=shutil.ignore_patterns("v4"))
        (root / "cache").mkdir(mode=0o700)
        (root / "work").mkdir()
        self.program = root / "work/names.fk"
        self.program.write_text(PROGRAM, encoding="utf-8")
        self.binary = self.program.with_suffix(".exe" if WINDOWS else "")

    def restore(self) -> None:
        shutil.rmtree(self.home / "runtime")
        shutil.copytree(self.source / "runtime", self.home / "runtime")
        self.drop_bundle()

    def drop_bundle(self) -> None:
        """Windows archives also carry a MinGW-only bundle for programs
        without std::tls; without it every build exercises prebuilt/."""
        for name in self.home.glob("runtime/*.obj"):
            name.unlink()

    def build(self, *flags: str, run: bool = True, **extra: str) -> str:
        """Builds and runs the program; returns the build log."""
        env = {key: value for key, value in os.environ.items() if key != "FREAK_HOME"}
        env.update(XDG_CACHE_HOME=str(self.root / "cache"), FREAK_RUNTIME_CACHE_TRACE="1", **extra)
        result = subprocess.run([str(self.home / f"bin/freak{EXE}"), "build", str(self.program), *flags],
                                env=env, cwd=self.root, capture_output=True, text=True, encoding="utf-8",
                                errors="replace", timeout=300)
        log = result.stdout + result.stderr
        assert result.returncode == 0, f"build {flags} {extra} failed:\n{log}"
        if run:
            output = subprocess.run([str(self.binary)], capture_output=True, text=True, timeout=30)
            assert (output.returncode, output.stdout.strip()) == (0, EXPECTED), f"{flags} {extra}: {output}"
        return log


def used(log: str) -> bool:
    return "FREAK_RUNTIME_CACHE prebuilt runtime " in log


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--install", type=Path)
    parser.add_argument("--v3", type=Path)
    parser.add_argument("--llvm", type=Path)
    args = parser.parse_args()
    if (args.install is None) == (args.v3 is None or args.llvm is None):
        parser.error("give --install, or --v3 and --llvm")
    with tempfile.TemporaryDirectory(prefix="freak-prebuilt-") as scratch:
        source = args.install or make_install(Path(scratch).resolve(), args.v3.resolve(), args.llvm.resolve())
        source = source.resolve()
        clang = shutil.which(os.environ.get("FREAK_CLANG") or "clang")
        assert clang, "Clang not found"
        native = subprocess.run([clang, "-dumpmachine"], check=True, capture_output=True, text=True).stdout.strip()
        install = Install(source, Path(scratch).resolve())
        runtime = install.home / "runtime"
        if "msvc" in native and (runtime / "freak_runtime.obj").exists():
            log = install.build()
            assert used(log) and "incompatible" not in log, f"MSVC build tried the MinGW bundle:\n{log}"
            print("ok  an MSVC Clang skips the MinGW bundle")
        install.drop_bundle()

        for flags in ((), ("--c",), ("--opt=0",), ("--opt=3",), ("--llvm-text",)):
            assert used(install.build(*flags)), f"{flags}: packaged objects not used"
        install.program.write_text(TLS_PROGRAM, encoding="utf-8")
        for flags in ((), ("--c",)):
            assert used(install.build(*flags)), f"std::tls {flags}: packaged objects not used"
        if WINDOWS:
            install.program.write_text(UI_PROGRAM, encoding="utf-8")
            for flags in ((), ("--c",)):
                assert used(install.build(*flags)), f"std::ui {flags}: packaged objects not used"
        install.program.write_text(PROGRAM, encoding="utf-8")
        print("ok  every ordinary build links the packaged objects")

        refused = [((), {"FREAK_RUNTIME_BUNDLE": "off"}), ((), {"CCC_OVERRIDE_OPTIONS": "+-fno-inline"})]
        if sys.platform.startswith("linux"):
            refused.append((("--size-sections",), {}))
        for flags, extra in refused:
            assert not used(install.build("--opt=0", *flags, **extra)), f"{flags} {extra}: used packaged objects"
        print("ok  builds that need their own runtime objects compile them")

        if sys.platform.startswith("linux"):
            arch = os.uname().machine
            for triple, expected in ((f"{arch}-suse-linux", True), (f"{arch}-alpine-linux-musl", False),
                                     ("riscv64-unknown-linux-gnu", False)):
                driver = install.root / f"clang-{triple}"
                driver.write_text(f'#!/bin/sh\n[ "$*" = -dumpmachine ] && {{ echo {triple}; exit; }}\n'
                                  f'exec "{clang}" "$@"\n', encoding="utf-8")
                driver.chmod(0o755)
                assert used(install.build("--opt=0", FREAK_CLANG=str(driver))) == expected, triple
            print("ok  only Clangs that link for the packaged target use the objects")

        def damaged(name: str, change) -> None:
            install.restore()
            change()
            assert not used(install.build("--opt=0")), f"{name}: packaged objects still used"
            print(f"ok  {name}: built from source")

        def flip(path: Path) -> None:
            data = bytearray(path.read_bytes())
            data[len(data) // 2] ^= 1
            path.write_bytes(bytes(data))

        prebuilt = runtime / "prebuilt"
        if "msvc" in native:
            objects, = prebuilt.glob("*-pc-windows-msvc")
        elif WINDOWS:
            objects, = prebuilt.glob("*-w64-windows-gnu")
        else:
            objects, = (path for path in prebuilt.iterdir() if path.is_dir())
        damaged("changed object", lambda: flip(objects / "common.o"))
        damaged("missing object", lambda: (objects / "llvm.o").unlink())
        damaged("missing directory", lambda: shutil.rmtree(prebuilt))

        def rewrite_manifest() -> None:
            manifest = prebuilt / "prebuilt.manifest"
            manifest.write_bytes(manifest.read_bytes().replace(b"source common", b"source unused"))

        damaged("changed manifest", rewrite_manifest)

        def edit_source() -> None:
            with (runtime / "freak_runtime.c").open("a", encoding="utf-8") as out:
                out.write("\nint freak_prebuilt_probe_symbol = 7;\n")

        damaged("edited runtime source", edit_source)
        assert b"freak_prebuilt_probe_symbol" in install.binary.read_bytes(), \
            "the edited runtime source is missing from the program"
    print("packaged runtime: all checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
