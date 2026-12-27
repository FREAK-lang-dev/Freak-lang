"""Where `freak-v4 build` must work: every folder a user can write.

The launcher used to publish the finished program only into a folder that the
user owned and nobody else could write, and to open its own home without
following links. V3.5 asks neither, and both are ordinary places:

- a second Windows drive (folders there grant "Authenticated Users: Modify")
- a folder of another owner (a container's bind mount, a GitHub runner's D:)
- a folder reached through a link (macOS /tmp)
- an install reached through a link (Scoop's `current`, a Homebrew prefix)

On Windows it also builds with a Clang that is only on PATH, and with the
stock LLVM and the separate MinGW that GitHub's runners have.
"""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import sys

PROGRAM = 'task main() -> int {\n    say "PLACE_OK"\n    give back 5\n}\n'
SUFFIX = ".exe" if os.name == "nt" else ""


def icacls(path: Path, *arguments: str) -> None:
    subprocess.run(["icacls", str(path), *arguments], check=True, capture_output=True)


def share(path: Path) -> None:
    if os.name == "nt":
        # Authenticated Users, inherited by children, like the root of D:\.
        icacls(path, "/grant", "*S-1-5-11:(OI)(CI)M")
    else:
        path.chmod(0o777)


def give_away(path: Path) -> bool:
    """Make another account the owner. False when this user may not."""
    try:
        if os.name == "nt":
            icacls(path, "/setowner", "*S-1-5-32-544")  # Administrators
        else:
            os.chown(path, 65534, -1)
    except (PermissionError, subprocess.CalledProcessError):
        return False
    return True


def link(at: Path, target: Path) -> None:
    if os.name == "nt":
        import _winapi

        _winapi.CreateJunction(str(target), str(at))
    else:
        at.symlink_to(target, target_is_directory=True)


def unlink(at: Path) -> None:
    """Remove the link, never what is behind it."""
    at.rmdir() if os.name == "nt" else at.unlink()


# A Clang that, once the program is linked, puts a link to somebody's private
# folder where the staging directory was: what any account that can write the
# output's folder could do before the launcher moves the program out.
SWAPPING_CLANG = """#!/bin/sh
"$REAL_CLANG" "$@" || exit
for stage in "$SHARED"/.freak-v4-work*; do
    if [ -e "$stage/program" ]; then
        mv "$stage" "$SHARED/aside" && ln -s "$PRIVATE" "$stage"
    fi
done
"""


# A file system without a no-replace rename, such as an older ZFS or 9p.
NO_REPLACE = """#include <errno.h>
#include <stdarg.h>
#include <sys/syscall.h>
#include <dlfcn.h>
long syscall(long number, ...) {
    long a[6];
    va_list list;
    va_start(list, number);
    for (int i = 0; i < 6; i++) a[i] = va_arg(list, long);
    va_end(list);
    if (number == SYS_renameat2) { errno = EINVAL; return -1; }
    long (*real)(long, ...) = (long (*)(long, ...))dlsym(RTLD_NEXT, "syscall");
    return real(number, a[0], a[1], a[2], a[3], a[4], a[5]);
}
"""


def without_no_replace(env: dict[str, str], work: Path) -> dict[str, str]:
    source, library = work / "no-replace.c", work / "no-replace.so"
    source.write_text(NO_REPLACE, encoding="utf-8")
    # Not FREAK_CLANG: a test may name a wrapper that takes freak's commands only.
    compiler = shutil.which("clang") or shutil.which("cc")
    assert compiler, "no C compiler on PATH"
    subprocess.run([compiler, "-D_GNU_SOURCE", "-shared", "-fPIC", str(source), "-o", str(library), "-ldl"], check=True)
    return {**env, "LD_PRELOAD": str(library)}


def swapped_stage(launcher: Path, env: dict[str, str], source: Path, work: Path) -> None:
    work.mkdir()
    shared, private = work / "swapped", work / "private"
    shared.mkdir()
    share(shared)
    private.mkdir(mode=0o700)
    (private / "program").write_text("private\n", encoding="utf-8")
    clang = work / "swapping-clang"
    clang.write_text(SWAPPING_CLANG, encoding="utf-8")
    clang.chmod(0o755)
    real = env.get("FREAK_CLANG") or shutil.which("clang", path=env.get("PATH"))
    assert real, "no Clang to wrap"
    built = subprocess.run([str(launcher), "build", str(source), f"--output={shared / 'place'}"], cwd=work,
                           env={**env, "FREAK_CLANG": str(clang), "REAL_CLANG": str(real), "SHARED": str(shared),
                                "PRIVATE": str(private)}, capture_output=True, timeout=300)
    assert (shared / "aside").is_dir(), ("the staging directory was not swapped", built)
    assert built.returncode != 0 and not (shared / "place").exists(), built
    assert [path.name for path in private.iterdir()] == ["program"], list(private.iterdir())
    assert (private / "program").read_text(encoding="utf-8") == "private\n"


def verify(launcher: Path, env: dict[str, str], work: Path) -> list[str]:
    work.mkdir()
    source = work / "place.fk"
    source.write_text(PROGRAM, encoding="utf-8")
    checks: list[str] = []

    def builds(name: str, folder: Path, tool: Path = launcher, env: dict[str, str] = env) -> None:
        # Twice: the second build replaces the first one's program.
        for _ in range(2):
            program = folder / ("place" + SUFFIX)
            built = subprocess.run([str(tool), "build", str(source), f"--output={program}"],
                                   cwd=work, env=env, capture_output=True, timeout=300)
            assert built.returncode == 0, (name, built.stdout[-3000:], built.stderr[-3000:])
            ran = subprocess.run([str(program)], capture_output=True, timeout=60)
            assert ran.returncode == 5 and ran.stdout.split() == [b"PLACE_OK"], (name, ran)
        left = sorted(path.name for path in folder.iterdir())
        assert left == ["place" + SUFFIX], (name, left)
        checks.append(name)

    shared = work / "shared"
    shared.mkdir()
    share(shared)
    builds("freak-v4 build into a folder other accounts may write", shared)

    foreign = work / "foreign"
    foreign.mkdir()
    share(foreign)
    if give_away(foreign):
        builds("freak-v4 build into a folder another account owns", foreign)

    real = work / "real"
    real.mkdir()
    link(work / "linked", real)
    try:
        builds("freak-v4 build into a folder reached through a link", work / "linked")
    finally:
        unlink(work / "linked")

    home = work / "current"
    plain = work / "plain"
    plain.mkdir()
    link(home, launcher.parent)
    try:
        builds("freak-v4 started through a link to its install", plain, home / launcher.name)
    finally:
        unlink(home)

    if os.name != "nt":
        swapped_stage(launcher, env, source, work / "swap")
        checks.append("freak-v4 build moves nothing from behind a swapped staging directory")
    if sys.platform.startswith("linux"):
        old = without_no_replace(env, work)
        folder = work / "no-replace"
        folder.mkdir()
        builds("freak-v4 build on a file system without a no-replace rename", folder, env=old)
        private = folder / "private"
        built = subprocess.run([str(launcher), "build", str(source), f"--output={private}"], cwd=work, env=old,
                               capture_output=True, timeout=300, umask=0o077)
        assert built.returncode == 0, built
        assert private.stat().st_mode & 0o777 == 0o700, oct(private.stat().st_mode)
        checks.append("the copy keeps the permissions of the user's umask")
        swapped_stage(launcher, old, source, work / "swap-no-replace")
        checks.append("the same swap on a file system without a no-replace rename")

    if os.name == "nt":
        no_choice = {key: value for key, value in env.items() if key.upper() != "FREAK_CLANG"}
        path = next(value for key, value in env.items() if key.upper() == "PATH")
        if shutil.which("clang", path=path):
            folder = work / "path-clang"
            folder.mkdir()
            builds("freak-v4 build with a Clang that is only on PATH", folder, env=no_choice)
        stock = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "LLVM/bin/clang.exe"
        # GNU ld comes with a MinGW GCC; LLVM-MinGW has only its own lld.
        entries = [entry for entry in path.split(os.pathsep)
                   if entry and not (Path(entry) / "x86_64-w64-mingw32-clang.exe").exists()]
        if stock.exists() and shutil.which("gcc", path=os.pathsep.join(entries)):
            folder = work / "stock-llvm"
            folder.mkdir()
            builds("freak-v4 build with the stock LLVM and a separate MinGW", folder,
                   env={**{key: value for key, value in no_choice.items() if key.upper() != "PATH"},
                        "PATH": os.pathsep.join(entries), "FREAK_CLANG": str(stock)})
    return checks
