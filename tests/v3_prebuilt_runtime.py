#!/usr/bin/env python3
"""Packaged runtime objects (runtime/prebuilt/) in native Linux/macOS builds.

  python3 tests/v3_prebuilt_runtime.py INSTALL

INSTALL is an installed-layout FREAK (bin/, runtime/, std/) whose freak was
stamped by tools/prebuilt_runtime.py. The test works on a copy.
"""

from __future__ import annotations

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
EXPECTED = "3 Yuuko\n"


class Install:
    def __init__(self, source: Path, root: Path):
        self.source, self.root = source, root
        self.home = root / "freak"
        shutil.copytree(source, self.home, ignore=shutil.ignore_patterns("v4"))
        (root / "cache").mkdir(mode=0o700)
        (root / "work").mkdir()
        self.program = root / "work/names.fk"
        self.program.write_text(PROGRAM, encoding="utf-8")

    def restore(self) -> None:
        shutil.rmtree(self.home / "runtime")
        shutil.copytree(self.source / "runtime", self.home / "runtime")

    def build(self, *flags: str, run: bool = True, **extra: str) -> str:
        """Builds and runs the program; returns the build log."""
        env = {key: value for key, value in os.environ.items() if key != "FREAK_HOME"}
        env.update(XDG_CACHE_HOME=str(self.root / "cache"), FREAK_RUNTIME_CACHE_TRACE="1", **extra)
        result = subprocess.run([str(self.home / "bin/freak"), "build", str(self.program), *flags],
                                env=env, cwd=self.root, capture_output=True, text=True, timeout=180)
        log = result.stdout + result.stderr
        assert result.returncode == 0, f"build {flags} {extra} failed:\n{log}"
        if run:
            output = subprocess.run([str(self.program.with_suffix(""))], capture_output=True, text=True, timeout=30)
            assert (output.returncode, output.stdout) == (0, EXPECTED), f"{flags} {extra}: {output}"
        return log


def used(log: str) -> bool:
    return "FREAK_RUNTIME_CACHE prebuilt runtime " in log


def main() -> int:
    source = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory(prefix="freak-prebuilt-") as scratch:
        install = Install(source, Path(scratch).resolve())
        runtime = install.home / "runtime"

        for flags in ((), ("--c",), ("--opt=0",), ("--opt=3",), ("--llvm-text",)):
            assert used(install.build(*flags)), f"{flags}: packaged objects not used"
        print("ok  every ordinary build links the packaged objects")

        refused = [((), {"FREAK_RUNTIME_BUNDLE": "off"}), ((), {"CCC_OVERRIDE_OPTIONS": "+-fno-inline"})]
        if sys.platform.startswith("linux"):
            refused.append((("--size-sections",), {}))
        for flags, extra in refused:
            assert not used(install.build("--opt=0", *flags, **extra)), f"{flags} {extra}: used packaged objects"
        print("ok  builds that need their own runtime objects compile them")

        if sys.platform.startswith("linux"):
            clang = shutil.which(os.environ.get("FREAK_CLANG", "clang"))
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
        damaged("changed object", lambda: flip(prebuilt / "common.o"))
        damaged("missing object", lambda: (prebuilt / "llvm.o").unlink())
        damaged("missing directory", lambda: shutil.rmtree(prebuilt))

        def rewrite_manifest() -> None:
            manifest = prebuilt / "prebuilt.manifest"
            manifest.write_text(manifest.read_text().replace("source common", "source unused"))

        damaged("changed manifest", rewrite_manifest)

        def edit_source() -> None:
            with (runtime / "freak_runtime.c").open("a", encoding="utf-8") as out:
                out.write("\nint freak_prebuilt_probe_symbol = 7;\n")

        damaged("edited runtime source", edit_source)
        assert b"freak_prebuilt_probe_symbol" in install.program.with_suffix("").read_bytes(), \
            "the edited runtime source is missing from the program"
    print("packaged runtime: all checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
