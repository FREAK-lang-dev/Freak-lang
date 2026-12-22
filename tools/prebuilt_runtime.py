#!/usr/bin/env python3
"""Compile FREAK's C runtime ahead of time for a release archive.

  python3 tools/prebuilt_runtime.py build --out build/prebuilt [--clang CLANG]...
      compiles one object set per Clang into build/prebuilt/<target>/ and
      writes prebuilt.manifest (default: FREAK_CLANG, else clang)
  python3 tools/prebuilt_runtime.py stamp --out build/prebuilt --cli build/freakc_cli.fk
      stamps the manifest's SHA-256 into the CLI source before it is compiled

The output directory ships as runtime/prebuilt/. The objects are compiled
from the runtime files packaging/distribution-files.manifest installs, and
the manifest records those sources; see src/cli/runtime_prebuilt.fk for how
freak checks it.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = "freak-runtime-prebuilt-v1"
# Unit names match cli_runtime_cache_stem in src/cli/runtime_cache.fk.
UNITS = {
    "llvm": ["freak_llvm_runtime.c"],
    "common": ["freak_runtime.c"],
    "tls": ["freak_tls.c"],
    "tls_core": ["freak_tls_core.c"],
    "tls_extra": ["freak_tls_extra.c"],
}
# std::ui programs link the Win32 backend and an LLVM bridge that calls it.
WINDOWS_UNITS = {
    "llvm_ui": ["freak_llvm_runtime.c", "-DFREAK_HAS_UI"],
    "ui": ["ui/win32_backend.c", "-DFREAK_HAS_UI"],
}
# No debug data: it triples the size and names paths users don't have.
FLAGS = ["-c", "-O2", "-g0", "-w", "-D_CRT_SECURE_NO_WARNINGS"]
# The oldest macOS that runs on Apple silicon; a newer value makes the
# linker warn on every older system.
MACOS_DEPLOYMENT_TARGET = "11.0"
MARKER = 'pilot FREAK_RUNTIME_PREBUILT_SHA256 = "none"'


def target(clang: str) -> str:
    """The canonical name of the platform this Clang links for."""
    triple = subprocess.run([clang, "-dumpmachine"], check=True, capture_output=True, text=True).stdout.strip()
    arch = {"arm64": "aarch64", "amd64": "x86_64"}.get(triple.split("-")[0], triple.split("-")[0])
    for mark, name in (("linux-gnu", "unknown-linux-gnu"), ("darwin", "apple-darwin"),
                       ("windows-msvc", "pc-windows-msvc"), ("windows-gnu", "w64-windows-gnu")):
        if mark in triple:
            return f"{arch}-{name}"
    raise SystemExit(f"prebuilt_runtime: unsupported Clang target {triple}")


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def stage_runtime(root: Path) -> Path:
    """Copies the runtime files a release installs, in installed layout."""
    for line in (ROOT / "packaging/distribution-files.manifest").read_text(encoding="utf-8").splitlines():
        source, _, destination = line.partition("|")
        if destination.startswith("runtime/"):
            path = root / destination
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / source, path)
    return (root / "runtime").resolve()


def compile_unit(clang: str, triple: str, runtime: Path, out: Path, unit: str, command: list[str],
                 scratch: Path) -> list[str]:
    deps = scratch / f"{triple}-{unit}.d"
    env = dict(os.environ)
    flags = list(FLAGS)
    if "darwin" in triple:
        env["MACOSX_DEPLOYMENT_TARGET"] = MACOS_DEPLOYMENT_TARGET
    if "windows" not in triple:
        # Any driver default (PIE or not) can link position-independent code.
        flags.append("-fPIC")
    source, *defines = command
    subprocess.run([clang, *flags, *defines, "-I.", "-MMD", "-MF", str(deps), "-MT", "unit",
                    source, "-o", str(out / f"{unit}.o")], check=True, cwd=runtime, env=env)
    text = deps.read_text(encoding="utf-8").replace("\\\n", " ").split(":", 1)[1]
    inside = set()
    for name in text.split():
        path = (runtime / name.replace("\\", "/")).resolve()
        assert path.is_file() and path.is_relative_to(runtime), f"{unit}: dependency outside runtime/: {name}"
        inside.add(path.relative_to(runtime).as_posix())
    assert source in inside, f"{unit}: dependency list misses its own source"
    return [f"object {unit} {digest(out / f'{unit}.o')}",
            *(f"source {unit} {digest(runtime / name)} {name}" for name in sorted(inside))]


def build(clangs: list[str], out: Path) -> str:
    if out.exists():
        shutil.rmtree(out)
    lines = [SCHEMA]
    with tempfile.TemporaryDirectory() as temporary, ThreadPoolExecutor() as pool:
        scratch = Path(temporary)
        runtime = stage_runtime(scratch)
        for clang in clangs:
            triple = target(clang)
            objects = out.resolve() / triple
            objects.mkdir(parents=True)
            units = {**UNITS, **(WINDOWS_UNITS if "windows" in triple else {})}
            rows = pool.map(lambda unit: compile_unit(clang, triple, runtime, objects, unit, units[unit], scratch), units)
            lines += [f"target {triple}", *(row for unit in rows for row in unit)]
    lines.append("end")
    assert all(re.fullmatch(r"[A-Za-z0-9_./ -]+", line) for line in lines)
    manifest = out / "prebuilt.manifest"
    manifest.write_bytes(("\n".join(lines) + "\n").encode("ascii"))
    return digest(manifest)


def stamp(out: Path, cli: Path) -> str:
    text = cli.read_text(encoding="utf-8")
    if text.count(MARKER) != 1:
        raise SystemExit("prebuilt_runtime: stamp marker not found exactly once")
    sha = digest(out / "prebuilt.manifest")
    cli.write_text(text.replace(MARKER, MARKER.replace("none", sha)), encoding="utf-8", newline="\n")
    return sha


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["build", "stamp"])
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--cli", type=Path)
    parser.add_argument("--clang", action="append")
    args = parser.parse_args()
    if args.command == "build":
        print(build(args.clang or [os.environ.get("FREAK_CLANG") or "clang"], args.out))
        return
    if args.cli is None:
        parser.error("stamp needs --cli")
    print(stamp(args.out, args.cli))


if __name__ == "__main__":
    main()
