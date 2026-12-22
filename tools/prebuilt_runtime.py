#!/usr/bin/env python3
"""Compile FREAK's C runtime ahead of time for a Linux or macOS release.

  python3 tools/prebuilt_runtime.py build --runtime dist/freak/runtime
      compiles runtime/prebuilt/*.o and writes prebuilt.manifest, then
      prints the manifest's SHA-256
  python3 tools/prebuilt_runtime.py stamp --runtime dist/freak/runtime --cli build/freakc_cli.fk
      stamps that SHA-256 into the CLI source before it is compiled

--runtime is an installed-layout runtime directory. The manifest records the
objects and every runtime source they were compiled from; see
src/cli/runtime_prebuilt.fk for how freak checks it.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import platform
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SCHEMA = "freak-runtime-prebuilt-v1"
# Unit names match cli_runtime_cache_stem in src/cli/runtime_cache.fk.
UNITS = {
    "llvm": "freak_llvm_runtime.c",
    "common": "freak_runtime.c",
    "tls": "freak_tls.c",
    "tls_core": "freak_tls_core.c",
    "tls_extra": "freak_tls_extra.c",
}
# Position-independent so any driver default (PIE or not) can link them. No
# debug data: it triples the size and names paths users don't have.
FLAGS = ["-c", "-O2", "-g0", "-fPIC", "-w", "-D_CRT_SECURE_NO_WARNINGS"]
# The oldest macOS that runs on Apple silicon; a newer value makes the
# linker warn on every older system.
MACOS_DEPLOYMENT_TARGET = "11.0"
MARKER = 'pilot FREAK_RUNTIME_PREBUILT_SHA256 = "none"'


def target() -> str:
    machine = platform.machine().lower()
    arch = "aarch64" if machine in ("arm64", "aarch64") else "x86_64"
    if sys.platform.startswith("linux"):
        return f"{arch}-unknown-linux-gnu"
    if sys.platform == "darwin":
        return f"{arch}-apple-darwin"
    raise SystemExit(f"prebuilt_runtime: unsupported host {sys.platform}")


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def compile_unit(clang: str, runtime: Path, out: Path, unit: str, scratch: Path) -> list[str]:
    deps = scratch / f"{unit}.d"
    env = dict(os.environ)
    if sys.platform == "darwin":
        env["MACOSX_DEPLOYMENT_TARGET"] = MACOS_DEPLOYMENT_TARGET
    subprocess.run([clang, *FLAGS, "-I.", "-MD", "-MF", str(deps), "-MT", "unit",
                    UNITS[unit], "-o", str(out / f"{unit}.o")], check=True, cwd=runtime, env=env)
    rows = [f"object {unit} {digest(out / f'{unit}.o')}"]
    text = deps.read_text(encoding="utf-8").replace("\\\n", " ").split(":", 1)[1]
    inside = set()
    for name in text.split():
        path = (runtime / name).resolve()
        if path.is_relative_to(runtime):
            inside.add(path.relative_to(runtime).as_posix())
    assert UNITS[unit] in inside, f"{unit}: dependency list misses its own source"
    return rows + [f"source {unit} {digest(runtime / name)} {name}" for name in sorted(inside)]


def build(clang: str, runtime: Path) -> str:
    runtime = runtime.resolve()
    out = runtime / "prebuilt"
    out.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as scratch, ThreadPoolExecutor() as pool:
        rows = list(pool.map(lambda unit: compile_unit(clang, runtime, out, unit, Path(scratch)), UNITS))
    lines = [SCHEMA, f"target {target()}", *(row for unit in rows for row in unit), "end"]
    assert all(re.fullmatch(r"[A-Za-z0-9_./ -]+", line) for line in lines)
    manifest = out / "prebuilt.manifest"
    manifest.write_bytes(("\n".join(lines) + "\n").encode("ascii"))
    return digest(manifest)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["build", "stamp"])
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--cli", type=Path)
    parser.add_argument("--clang", default=os.environ.get("FREAK_CLANG", "clang"))
    args = parser.parse_args()
    if args.command == "build":
        print(build(args.clang, args.runtime))
        return
    if args.cli is None:
        parser.error("stamp needs --cli")
    text = args.cli.read_text(encoding="utf-8")
    if text.count(MARKER) != 1:
        raise SystemExit("prebuilt_runtime: stamp marker not found exactly once")
    sha = digest(args.runtime / "prebuilt/prebuilt.manifest")
    args.cli.write_text(text.replace(MARKER, MARKER.replace("none", sha)), encoding="utf-8", newline="\n")
    print(sha)


if __name__ == "__main__":
    main()
