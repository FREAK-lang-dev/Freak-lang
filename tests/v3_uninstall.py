#!/usr/bin/env python3
"""`freak uninstall` removes FREAK, all of FREAK, and nothing but FREAK.

Every case runs against a throwaway home with a real installer run in it:

    python -u tests/v3_uninstall.py ./build/freak
"""

from __future__ import annotations

import contextlib
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WINDOWS = sys.platform == "win32"
EXE = ".exe" if WINDOWS else ""
sys.path.insert(0, str(ROOT / "tests"))
from v3_install_doctor_upgrade import manifest_entries  # noqa: E402


def snapshot(folder: Path) -> dict[str, bytes | None]:
    return {path.relative_to(folder).as_posix(): path.read_bytes() if path.is_file() else None
            for path in sorted(folder.rglob("*"))}


def write(path: Path, text: str = "mine\n") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode())
    return path


def make_archive(freak: Path, folder: Path) -> Path:
    payload = folder / "payload" / "freak"
    (payload / "bin").mkdir(parents=True)
    for name in ("freak", "hangar"):
        shutil.copy(freak, payload / "bin" / (name + EXE))
    for source, destination in manifest_entries(ROOT):
        target = payload / destination
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / source, target)
    shutil.copy(ROOT / "packaging/distribution-files.manifest", payload)
    if WINDOWS:
        archive = folder / "freak.zip"
        with zipfile.ZipFile(archive, "w") as out:
            for path in sorted(payload.rglob("*")):
                if path.is_file():
                    out.write(path, path.relative_to(payload.parent).as_posix())
    else:
        archive = folder / "freak.tar.gz"
        with tarfile.open(archive, "w:gz") as out:
            out.add(payload, "freak")
    return archive


class Home:
    """A user account that exists only in a temporary folder."""

    def __init__(self, folder: Path, archive: Path) -> None:
        self.path = folder.resolve() / "home with 'quotes' & $pace"
        self.path.mkdir(parents=True)
        self.archive = archive
        self.tools = folder.resolve() / "tools"
        self.tools.mkdir()
        self.temp = folder.resolve() / "temp"
        self.temp.mkdir()
        appdata = self.path / "AppData" / "Roaming"
        local = self.path / "AppData" / "Local"
        for made in (appdata, local):
            made.mkdir(parents=True)
        self.root = appdata / "freak" if WINDOWS else self.path / ".freak"
        self.cache = local / "freak" / "cache" if WINDOWS else (
            self.path / "Library/Caches/freak" if sys.platform == "darwin" else self.path / ".cache" / "freak")
        self.hangar = self.path / ".hangar"
        self.env = {key: value for key, value in os.environ.items()
                    if not key.upper().startswith(("FREAK_", "HANGAR_", "XDG_", "SCOOP"))}
        self.env.update({
            "HOME": str(self.path), "USERPROFILE": str(self.path), "APPDATA": str(appdata),
            "LOCALAPPDATA": str(local), "PATH": str(self.tools) + os.pathsep + os.environ["PATH"],
            "SCOOP": str(self.path / "scoop"), "SCOOP_GLOBAL": str(self.path / "scoop-global"),
            "TMPDIR": str(self.temp),
            # Nothing listens there: signing out must fail fast and not block.
            "HANGAR_REGISTRY": "http://127.0.0.1:9/api/v1", "HANGAR_ALLOW_HTTP": "1",
        })

    def install(self) -> None:
        env = {**self.env, "FREAK_INSTALL_ARCHIVE": str(self.archive), "FREAK_RELEASE_TAG": "vtest"}
        if WINDOWS:
            # The registry is the real account's; user_environment() covers it.
            env["FREAK_SKIP_PATH_UPDATE"] = "1"
            command = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                       str(ROOT / "install.ps1"), "-SkipDeps"]
        else:
            command = ["bash", str(ROOT / "install.sh"), "--skip-deps"]
        done = subprocess.run(command, env=env, capture_output=True, text=True, errors="replace", timeout=300)
        assert done.returncode == 0, done.stdout + done.stderr

    def use(self) -> None:
        """What a build, a sign-in and a std update leave behind."""
        write(self.cache / "runtime-v1" / "abc" / "freak_runtime.o")
        write(self.hangar / "credentials", "session=s\nusername=u\nregistry=http://127.0.0.1:9/api/v1\n")
        write(self.hangar / "std" / "store" / "1.0.0" / "std.toml")
        write(self.hangar / ".auth-123" / "reply")

    def run(self, *arguments: str, binary: Path | None = None, code: int = 0, **env: str) -> str:
        binary = binary or self.root / "bin" / ("freak" + EXE)
        options: dict = {} if WINDOWS else {"start_new_session": True}  # no terminal to ask on
        done = subprocess.run([str(binary), "uninstall", *arguments], env={**self.env, **env}, cwd=self.path,
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace",
                              timeout=300, **options)
        output = done.stdout + done.stderr
        assert done.returncode == code, f"exit {done.returncode}, expected {code}\n{output}"
        return output

    def gone(self, path: Path) -> None:
        # Windows finishes the running freak.exe off after it has exited.
        deadline = time.monotonic() + (60 if WINDOWS else 0)
        while os.path.lexists(path) and time.monotonic() < deadline:
            time.sleep(0.2)
        assert not os.path.lexists(path), f"still there: {path}"


def check_removes_everything(home: Home) -> None:
    profile = "# my shell\nexport PATH=\"$HOME/bin:$PATH\"\n\n\nalias f=freak\n"
    profiles = [] if WINDOWS else [write(home.path / name, profile) for name in (".zshrc", ".bashrc")]
    project = write(home.path / "code" / "my-game" / "hangar.toml").parent
    write(project / ".freak" / "store" / "dep.fk")
    write(project / "main.fk")
    mine = snapshot(home.path / "code")
    home.install()
    home.use()
    for path in profiles:
        assert str(home.root) in path.read_text(), "the installer did not add its PATH line"

    before = snapshot(home.path)
    listed = home.run("--dry-run")
    assert "nothing was removed" in listed and str(home.root) in listed, listed
    assert "--yes" in home.run(code=1), "without a terminal it must ask for --yes"
    assert snapshot(home.path) == before, "a dry run or a refused run changed something"

    output = home.run("--yes")
    assert "FREAK is uninstalled" in output, output
    for path in (home.root, home.cache, home.hangar):
        home.gone(path)
    for path in profiles:
        assert path.read_text() == profile, path.read_text()
        assert not list(home.path.glob("*.before-freak-uninstall"))
    assert snapshot(home.path / "code") == mine
    assert not list(home.temp.iterdir()) or WINDOWS, list(home.temp.iterdir())


def check_keeps_projects(home: Home) -> None:
    """Projects in the worst places: inside the install folder itself."""
    home.install()
    home.use()
    beside = write(home.root / "my-game" / "main.fk")
    inside = write(home.root / "std" / "my-lib" / "hangar.toml")
    cached = write(home.cache / "clone" / ".git" / "HEAD")
    notes = write(home.hangar / "notes.txt")
    tool = write(home.root / "bin" / "my-tool")
    outside = write(home.path / "elsewhere" / "main.fk")
    link = home.root / "v4"
    if WINDOWS:
        subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(outside.parent)], check=True, capture_output=True)
    else:
        link.symlink_to(outside.parent, target_is_directory=True)

    output = home.run("--yes")
    for path in (beside, inside, cached, notes, tool, outside):
        assert path.read_bytes() == b"mine\n", path
    for path in (link, home.root / "runtime", home.hangar / "credentials", home.root / "bin" / ("freak" + EXE)):
        home.gone(path)
    assert "Kept" in output and "my-game" in output, output


def check_refuses_checkout(home: Home, freak: Path) -> None:
    checkout = home.path / "Freak-lang"
    write(checkout / "bin" / ("freak" + EXE))
    write(checkout / "bin" / ("hangar" + EXE))
    write(checkout / "std" / "math.fk")
    write(checkout / "freakc" / "lexer.py")
    before = snapshot(checkout)
    output = home.run("--yes", binary=freak, FREAK_HOME=str(checkout))
    assert "source checkout" in output and "Nothing to uninstall" in output, output
    assert snapshot(checkout) == before


def check_package_manager(home: Home, freak: Path) -> None:
    """The package manager removes its own copy; its files are not ours."""
    log = home.path / "manager.log"
    if WINDOWS:
        kept = write(home.path / "scoop" / "apps" / "freak" / "current" / "bin" / "freak.exe")
        write(home.tools / "scoop.cmd", f'@echo %*>>"%USERPROFILE%\\manager.log"\r\n')
        root = kept.parent.parent
        expected = "uninstall freak"
    else:
        kept = write(home.path / "brew" / "Cellar" / "freak" / "1.0" / "lib" / "freak" / "bin" / "freak")
        brew = write(home.tools / "brew", '#!/bin/sh\nif [ "$1" = --cellar ]; then echo "$HOME/brew/Cellar"; '
                                         'else echo "$*" >> "$HOME/manager.log"; fi\n')
        brew.chmod(0o755)
        root = kept.parent.parent
        expected = "uninstall --formula freak"
    home.use()
    home.run("--dry-run", binary=freak, FREAK_HOME=str(root))
    assert not log.exists()
    home.run("--yes", binary=freak, FREAK_HOME=str(root))
    assert log.read_text().strip() == expected, log.read_text()
    assert kept.is_file(), "deleted a file that belongs to the package manager"
    home.gone(home.cache)
    home.gone(home.hangar)


@contextlib.contextmanager
def user_environment():
    """Lend the test the real account's PATH, and put it back whatever happens."""
    import winreg

    def read(key, name):
        try:
            return winreg.QueryValueEx(key, name)
        except FileNotFoundError:
            return None

    access = winreg.KEY_READ | winreg.KEY_WRITE
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, access) as key:
        saved = {name: read(key, name) for name in ("Path", "FREAK_CLANG", "FREAK_HOME")}
        try:
            yield winreg, key, read
        finally:
            for name, value in saved.items():
                if value is not None:
                    winreg.SetValueEx(key, name, 0, value[1], value[0])
                elif read(key, name) is not None:
                    winreg.DeleteValue(key, name)


def check_windows_environment(home: Home) -> None:
    home.install()
    with user_environment() as (winreg, key, read):
        others = r"%USERPROFILE%\go\bin;C:\freak\bin2"
        winreg.SetValueEx(key, "Path", 0, winreg.REG_EXPAND_SZ, f"{home.root}\\bin;{others}")
        winreg.SetValueEx(key, "FREAK_CLANG", 0, winreg.REG_SZ, r"C:\llvm\clang.exe")
        winreg.SetValueEx(key, "FREAK_HOME", 0, winreg.REG_SZ, str(home.root))
        home.run("--yes")
        assert read(key, "Path") == (others, winreg.REG_EXPAND_SZ), read(key, "Path")
        assert read(key, "FREAK_CLANG") is None and read(key, "FREAK_HOME") is None
    home.gone(home.root)


def main() -> int:
    freak = Path(sys.argv[1]).resolve()
    subprocess.run([sys.executable, str(ROOT / "tools/embed_uninstallers.py"), "--check"], check=True)
    shown = subprocess.run([str(freak), "uninstall", "--show-script"], capture_output=True, check=True).stdout
    source = (ROOT / ("uninstall.ps1" if WINDOWS else "uninstall.sh")).read_bytes()
    assert shown.replace(b"\r\n", b"\n") == source.replace(b"\r\n", b"\n"), "the built-in script differs from its source"

    cases = [("removes everything", check_removes_everything), ("keeps projects", check_keeps_projects),
             ("refuses a checkout", lambda home: check_refuses_checkout(home, freak)),
             ("leaves packages to their manager", lambda home: check_package_manager(home, freak))]
    if WINDOWS:
        cases.append(("user environment", check_windows_environment))
    with tempfile.TemporaryDirectory(prefix="freak-uninstall-", ignore_cleanup_errors=True) as scratch:
        folder = Path(scratch).resolve()
        archive = make_archive(freak, folder)
        homes = []
        for index in range(len(cases)):
            place = folder / str(index)
            place.mkdir()
            homes.append(Home(place, archive))
        # Every case has its own home, so they can share the wait.
        with ThreadPoolExecutor() as pool:
            running = [(name, pool.submit(case, home)) for (name, case), home in zip(cases, homes)]
            for name, result in running:
                result.result()
                print(f"ok: {name}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
