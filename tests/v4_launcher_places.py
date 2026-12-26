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
