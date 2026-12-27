#!/usr/bin/env python3
"""Final release-shaped acceptance gate for the frozen self-hosted V3 compiler."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
import platform
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import zipfile
from pathlib import Path

from v3_v35_acceptance import run_command
import v4_compiler_choice

_CHILD_PRINT_LOCK = threading.Lock()
# Longest-running child gates scheduled first so 4-core execution avoids
# tail stragglers without skipping or weakening any child check.
_HEAVY_CHILD_PRIORITY = {
    "installed runtime object reuse": 0,
    "installed optimization and LTO aliases": 1,
    "Word embedded-NUL parity": 2,
    "managed TCP sockets": 3,
    "installed HTTP transport floor": 4,
    "ordinary FREAK installed HTTP consumer": 5,
    "installed V3.5 templates": 6,
    "word repetition and builder": 7,
    "concat scaling suite": 8,
    "word ownership suite": 9,
}


def run(
    command: list[str],
    cwd: Path,
    env: dict[str, str],
    *,
    timeout: int = 240,
) -> subprocess.CompletedProcess[str]:
    """
    Run a subprocess with captured, decoded output.

    Parameters:
        command (list[str]): Command and arguments to execute.
        cwd (Path): Working directory for the subprocess.
        env (dict[str, str]): Environment variables for the subprocess.
        timeout (int): Maximum execution time in seconds.

    Returns:
        subprocess.CompletedProcess[str]: Completed process details, including standard output, standard error, and return code.
    """
    return subprocess.run(
        command,
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
    )


def show_output(result: subprocess.CompletedProcess[str]) -> str:
    """
    Combine a completed subprocess's standard output and standard error.

    Parameters:
        result (subprocess.CompletedProcess[str]): The completed subprocess result.

    Returns:
        str: The concatenated standard output and standard error.
    """
    return (result.stdout or "") + (result.stderr or "")


def require_ok(result: subprocess.CompletedProcess[str], label: str) -> None:
    """
    Assert that a subprocess completed successfully.

    Parameters:
        result (subprocess.CompletedProcess[str]): The completed subprocess result to check.
        label (str): A descriptive label used in failure messages.
    """
    assert result.returncode == 0, (
        f"{label} failed ({result.returncode})\n{show_output(result)}"
    )


def manifest_entries(repo: Path) -> list[tuple[Path, str]]:
    """
    Parse and validate the distribution manifest.

    Returns:
        list[tuple[Path, str]]: Source file paths and their archive destinations.
    """
    manifest = repo / "packaging" / "distribution-files.manifest"
    entries: list[tuple[Path, str]] = []
    seen: set[str] = set()
    for raw_line in manifest.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        source_text, separator, destination = line.partition("|")
        assert separator and source_text and destination, raw_line
        source_text = source_text.replace("\\", "/")
        destination = destination.replace("\\", "/")
        for value in (source_text, destination):
            parts = value.split("/")
            assert not value.startswith("/"), value
            assert not (len(value) >= 2 and value[0].isalpha() and value[1] == ":"), value
            assert all(part not in ("", ".", "..") for part in parts), value
        if source_text.startswith("freakc/runtime/"):
            assert destination == "runtime/" + source_text.removeprefix(
                "freakc/runtime/"
            ), (source_text, destination)
        elif source_text.startswith("third_party/llhttp/"):
            assert destination == "runtime/" + source_text, (source_text, destination)
        elif source_text == "src/compiler/v4/native-runtime.manifest":
            assert destination == "runtime/v4-native.manifest", (source_text, destination)
        else:
            assert source_text.startswith(("std/", "templates/v35/", "templates/v4/")), source_text
            assert destination == source_text, (source_text, destination)
        source = (repo / source_text).resolve()
        source.relative_to(repo.resolve())
        assert source.is_file(), source
        assert destination not in seen, destination
        seen.add(destination)
        entries.append((source, destination))
    assert entries, "distribution manifest is empty"
    return entries


def v4_bundle_files(repo: Path) -> list[str]:
    """
    List the bundled V4 preview payload, relative to the ``freak/`` root.

    Release archives ship the launcher, its private engine, the bootstrap
    provenance report, the exact private runtime snapshot named by
    ``src/compiler/v4/native-runtime.manifest`` and one packaged object per
    runtime source (``runtime/objects/NAME.o``, compiled by bootstrap-v4).
    """
    extension = ".exe" if sys.platform == "win32" else ""
    names = [
        f"v4/freak-v4{extension}",
        f"v4/freak-v4-engine{extension}",
        "v4/bootstrap-report.json",
    ]
    manifest = repo / "src" / "compiler" / "v4" / "native-runtime.manifest"
    for raw_line in manifest.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        role, separator, relative = line.partition(" ")
        assert separator and role in ("source", "header", "asset", "marker", "tls_source", "tls_file", "ui_source", "ui_file"), raw_line
        parts = relative.split("/")
        assert all(part not in ("", ".", "..") for part in parts), raw_line
        names.append(f"v4/runtime/{relative}")
        if role == "source":
            names.append(f"v4/runtime/objects/{relative.removesuffix('.c')}.o")
    assert len(names) == len(set(names)), "duplicate V4 bundle entries"
    return names


def assert_v4_bundle_contract(files: dict[str, bytes], repo: Path) -> None:
    """
    Verify the bundled V4 preview's bytes against its own provenance report.

    The runtime snapshot must be byte-identical to the archive's runtime, and
    the report must bind the shipped launcher, engine and builder (the
    archive's own freak binary) by SHA-256.
    """
    extension = ".exe" if sys.platform == "win32" else ""
    for name in v4_bundle_files(repo):
        # Packaged objects are compiled; the launcher verifies their hashes.
        if name.startswith("v4/runtime/") and not name.startswith("v4/runtime/objects/"):
            relative = name.removeprefix("v4/runtime/")
            assert files[f"freak/{name}"] == files[f"freak/runtime/{relative}"], (
                f"bundled V4 runtime snapshot differs from the archive runtime: {relative}"
            )
    report = json.loads(files["freak/v4/bootstrap-report.json"].decode("utf-8"))
    assert report["status"] == "verified", report
    assert report["compiler_capability"] == "native-v4-bootstrap-v1", report
    sha = lambda name: hashlib.sha256(files[name]).hexdigest()
    assert report["launcher_sha256"] == sha(f"freak/v4/freak-v4{extension}"), report
    assert report["engine_sha256"] == sha(f"freak/v4/freak-v4-engine{extension}"), report
    assert report["builder_sha256"] == sha(f"freak/bin/freak{extension}"), (
        "bundled V4 preview was not built by this archive's freak binary"
    )


def compile_windows_runtime_objects(repo: Path, destination: Path, env: dict[str, str]) -> None:
    """
    Compile the Windows runtime C sources into optimized object files.

    Parameters:
        repo (Path): Repository root containing the runtime sources.
        destination (Path): Directory where the compiled object files are written.
        env (dict[str, str]): Environment variables used to select the Clang executable.

    Raises:
        AssertionError: If Clang is unavailable or compilation fails.
    """
    configured = env.get("FREAK_CLANG", "clang")
    clang = shutil.which(configured)
    assert clang, f"Clang not found for Windows release objects: {configured}"
    commands = (
        (
            repo / "freakc" / "runtime" / "freak_runtime.c",
            repo / "freakc" / "runtime",
            destination / "freak_runtime.obj",
            [],
        ),
        (
            repo / "freakc" / "runtime" / "freak_llvm_runtime.c",
            repo / "freakc" / "runtime",
            destination / "freak_llvm_runtime.obj",
            ["-DFREAK_HAS_UI"],
        ),
        (
            repo / "freakc" / "runtime" / "ui" / "win32_backend.c",
            repo / "freakc" / "runtime" / "ui",
            destination / "freak_ui_win32.obj",
            [],
        ),
    )
    for source, include, output, extra in commands:
        command = [
            clang,
            "-c",
            str(source),
            "-I",
            str(include),
            "-O2",
            "-w",
            "-D_CRT_SECURE_NO_WARNINGS",
            *extra,
            "-o",
            str(output),
        ]
        require_ok(run(command, repo, env), f"compile {output.name}")


def prebuilt_runtime_files() -> list[str]:
    """Names every packaged runtime object of this host's release archive."""
    units = ["llvm", "common", "tls", "tls_core", "tls_extra"]
    machine = "aarch64" if platform.machine().lower() in ("arm64", "aarch64") else "x86_64"
    if sys.platform == "win32":
        units += ["llvm_ui", "ui"]
        targets = [f"{machine}-w64-windows-gnu", f"{machine}-pc-windows-msvc"]
    elif sys.platform == "darwin":
        targets = [f"{machine}-apple-darwin"]
    else:
        targets = [f"{machine}-unknown-linux-gnu"]
    return ["prebuilt.manifest", *(f"{target}/{unit}.o" for target in targets for unit in units)]


def create_release_archive(
    *,
    repo: Path,
    root: Path,
    freak: Path,
    hangar: Path,
    entries: list[tuple[Path, str]],
    env: dict[str, str],
    v4_bundle: Path | None = None,
) -> Path:
    """
    Create a platform-specific release archive containing the compiler payload.

    When ``v4_bundle`` names a ``freak bootstrap-v4`` output directory, its
    release subset is shipped as ``freak/v4/`` exactly as the release job does.

    Parameters:
        repo (Path): Repository root containing packaging files and Windows runtime sources.
        root (Path): Directory used for staging the payload and writing the archive.
        freak (Path): Path to the compiler executable.
        hangar (Path): Path to the Hangar executable.
        entries (list[tuple[Path, str]]): Distribution files and their destination paths within the archive.
        env (dict[str, str]): Environment variables used when compiling Windows runtime objects.

    Returns:
        Path: The created release archive.
    """
    extension = ".exe" if sys.platform == "win32" else ""
    payload = root / "package" / "freak"
    bin_dir = payload / "bin"
    bin_dir.mkdir(parents=True)
    shutil.copy2(freak, bin_dir / f"freak{extension}")
    shutil.copy2(hangar, bin_dir / f"hangar{extension}")
    for source, destination in entries:
        target = payload / destination
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    shutil.copy2(
        repo / "packaging" / "distribution-files.manifest",
        payload / "distribution-files.manifest",
    )
    if v4_bundle is not None:
        for name in v4_bundle_files(repo):
            target = payload / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(v4_bundle / name.removeprefix("v4/"), target)

    if sys.platform == "win32":
        runtime = payload / "runtime"
        runtime.mkdir(exist_ok=True)
        compile_windows_runtime_objects(repo, runtime, env)
        archive = root / "freak-windows-x64.zip"
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as output:
            for path in sorted(payload.rglob("*")):
                if path.is_file():
                    output.write(path, path.relative_to(payload.parent))
    else:
        machine = platform.machine().lower()
        arch = "arm64" if machine in ("arm64", "aarch64") else "x64"
        target = "macos" if sys.platform == "darwin" else "linux"
        archive = root / f"freak-{target}-{arch}.tar.gz"
        if target == "linux":
            require_ok(run([sys.executable, "-u", str(repo / "packaging/create_release_tar.py"),
                            str(payload), str(archive)], repo, env), "package Linux release TAR")
        else:
            with tarfile.open(archive, "w:gz") as output:
                output.add(payload, arcname="freak")
    assert archive.is_file() and archive.stat().st_size > 0, archive
    return archive


def normalized_archive_member(raw_name: str) -> str:
    """
    Normalize an archive member path and verify that it is safe for use.

    Parameters:
        raw_name (str): The archive member path to normalize.

    Returns:
        str: The normalized relative path.
    """
    name = raw_name.replace("\\", "/")
    while name.startswith("./"):
        name = name[2:]
    name = name.rstrip("/")
    assert name and not name.startswith("/"), raw_name
    assert not (len(name) >= 2 and name[0].isalpha() and name[1] == ":"), raw_name
    assert all(part not in ("", ".", "..") for part in name.split("/")), raw_name
    return name


def archive_files(archive: Path) -> tuple[dict[str, bytes], set[str]]:
    """
    Read a ZIP or gzip-compressed tar archive and collect its files and directories.

    Parameters:
        archive (Path): Archive to inspect.

    Returns:
        tuple[dict[str, bytes], set[str]]: File contents keyed by normalized path and the set of normalized directory paths.
    """
    files: dict[str, bytes] = {}
    directories: set[str] = set()
    if archive.suffix.lower() == ".zip":
        with zipfile.ZipFile(archive) as source:
            for info in source.infolist():
                name = normalized_archive_member(info.filename)
                mode = (info.external_attr >> 16) & 0o170000
                assert not stat.S_ISLNK(mode), (
                    f"release archive contains a symlink: {name}"
                )
                if info.is_dir():
                    assert name not in directories and name not in files, name
                    directories.add(name)
                    continue
                assert name not in files, name
                assert name not in directories, name
                files[name] = source.read(info)
    else:
        with tarfile.open(archive, "r:gz") as source:
            for member in source.getmembers():
                name = normalized_archive_member(member.name)
                if member.isdir():
                    assert name not in directories and name not in files, name
                    directories.add(name)
                    continue
                assert name not in files, name
                assert name not in directories, name
                if member.islnk():
                    # Check the literal names and copy the already validated
                    # bytes. Never let tarfile resolve a link on our behalf.
                    assert member.name == "freak/bin/hangar", name
                    assert member.linkname == "freak/bin/freak", member.linkname
                    assert member.linkname in files and member.size == 0, name
                    files[name] = files[member.linkname]
                else:
                    assert member.isfile(), f"release archive contains non-file member: {name}"
                    handle = source.extractfile(member)
                    assert handle is not None, name
                    files[name] = handle.read()
    return files, directories


def expected_archive_directories(files: set[str]) -> set[str]:
    """
    Compute the directory paths implied by archive file paths.

    Parameters:
        files (set[str]): Archive file paths whose parent directories should be derived.

    Returns:
        set[str]: Directory paths required to contain the specified files.
    """
    result: set[str] = set()
    for name in files:
        parts = name.split("/")
        for depth in range(1, len(parts)):
            result.add("/".join(parts[:depth]))
    return result


def assert_archive_directory_closure(
    directories: set[str], files: set[str]
) -> None:
    """
    Ensure every archive directory is implied by a file path.

    Parameters:
        directories (set[str]): Directory paths present in the archive.
        files (set[str]): File paths present in the archive.
    """
    allowed = expected_archive_directories(files)
    assert directories <= allowed, (
        f"release archive has unexpected directories: "
        f"{sorted(directories - allowed)}"
    )


def assert_archive_safety_controls(root: Path, repo: Path, env: dict[str, str]) -> None:
    """
    Verify that archive safety checks reject traversal paths and unexpected directories.
    """
    traversal = root / "unsafe-directory-traversal.zip"
    with zipfile.ZipFile(traversal, "w") as output:
        output.writestr("../escape/", b"")
    try:
        archive_files(traversal)
    except AssertionError:
        pass
    else:
        raise AssertionError("archive traversal directory was accepted")

    unexpected = root / "unexpected-empty-directory.zip"
    with zipfile.ZipFile(unexpected, "w") as output:
        output.writestr("freak/extra/", b"")
    _, directories = archive_files(unexpected)
    try:
        assert_archive_directory_closure(directories, {"freak/bin/freak"})
    except AssertionError:
        pass
    else:
        raise AssertionError("unexpected archive directory was accepted")

    if sys.platform == "win32":
        return
    compiler, hangar = "freak/bin/freak", "freak/bin/hangar"
    for label, alias_name, target, forward, duplicate in (
        ("unexpected-link", "freak/bin/extra", compiler, False, False),
        ("wrong-target", hangar, "freak/bin/other", False, False),
        ("parent-target", hangar, "../freak/bin/freak", False, False),
        ("absolute-target", hangar, "/freak/bin/freak", False, False),
        ("target-suffix", hangar, f"{hangar} link to {compiler}", False, False),
        ("forward-link", hangar, compiler, True, False),
        ("duplicate-target", hangar, compiler, False, True),
    ):
        archive = root / f"{label}.tar.gz"
        alias = tarfile.TarInfo(alias_name)
        alias.type, alias.linkname = tarfile.LNKTYPE, target
        member = tarfile.TarInfo(compiler)
        with tarfile.open(archive, "w:gz") as output:
            for entry in ([alias, member] if forward else [member, alias]):
                output.addfile(entry)
            if duplicate:
                output.addfile(member)
        try:
            archive_files(archive)
        except AssertionError:
            pass
        else:
            raise AssertionError(f"release gate accepted {label}")
        home = root / "unsafe-archive-home"
        rejected = run(installer_command(repo), root, {
            **env, "FREAK_HOME": str(home), "FREAK_INSTALL_ARCHIVE": str(archive),
            "FREAK_RELEASE_TAG": "vunsafe", "FREAK_INSTALL_DEPS": "0", "FREAK_SKIP_PATH_UPDATE": "1",
        })
        assert rejected.returncode != 0 and "unsafe distribution" in show_output(rejected), (
            label, show_output(rejected))
        assert not (home / "bin/freak").exists(), label


def assert_archive_contract(
    archive: Path, entries: list[tuple[Path, str]], repo: Path, *, expect_v4: bool,
    release: bool = False,
) -> dict[str, bytes]:
    """
    Validate that a release archive contains exactly the expected payload and byte contents.

    Parameters:
        archive (Path): Release archive to validate.
        entries (list[tuple[Path, str]]): Source files and their archive destinations.
        repo (Path): Repository containing the current distribution manifest.
        expect_v4 (bool): Whether the bundled V4 preview (``freak/v4/``) is required.
        release (bool): Whether this is a published release archive, which must
            carry ``runtime/LLVM-C.dll`` on Windows.

    Returns:
        dict[str, bytes]: Archive file paths mapped to their contents.
    """
    extension = ".exe" if sys.platform == "win32" else ""
    expected = {
        f"freak/bin/freak{extension}",
        f"freak/bin/hangar{extension}",
        "freak/distribution-files.manifest",
        *(f"freak/{destination}" for _, destination in entries),
    }
    if sys.platform == "win32":
        expected.update(
            {
                "freak/runtime/freak_runtime.obj",
                "freak/runtime/freak_llvm_runtime.obj",
                "freak/runtime/freak_ui_win32.obj",
            }
        )
    if expect_v4:
        expected.update(f"freak/{name}" for name in v4_bundle_files(repo))
    files, directories = archive_files(archive)
    # 0.16.2: release archives carry the C runtime compiled ahead of time
    # (tools/prebuilt_runtime.py). A PR-built, unstamped CLI has no use for it.
    if release or "freak/runtime/prebuilt/prebuilt.manifest" in files:
        expected.update(f"freak/runtime/prebuilt/{name}" for name in prebuilt_runtime_files())
    if sys.platform.startswith("linux") and archive.suffix == ".gz":
        with tarfile.open(archive, "r:gz") as source:
            hangar = source.getmember("freak/bin/hangar")
            assert hangar.islnk() and hangar.linkname == "freak/bin/freak", "Linux release alias is absent"
    # 0.16.0: the Windows IRBuilder binds runtime/LLVM-C.dll at run time.
    # Release archives must carry it; a PR-built CLI without LLVM may not.
    if sys.platform == "win32" and (release or "freak/runtime/LLVM-C.dll" in files):
        expected.add("freak/runtime/LLVM-C.dll")
    # 0.16.1: release archives ship the freak-lsp language server next to the
    # V4 preview (run as `freak lsp`). PR-built bundles may not carry it.
    lsp = f"freak/v4/freak-lsp{extension}"
    if expect_v4 and (release or lsp in files):
        expected.add(lsp)
    # Release archives ship freak-doc beside it (run as `freak doc`).
    doc_tool = f"freak/v4/freak-doc{extension}"
    if expect_v4 and (release or doc_tool in files):
        expected.add(doc_tool)
    assert set(files) == expected, (
        f"release archive closure mismatch: missing={sorted(expected - set(files))} "
        f"extra={sorted(set(files) - expected)}"
    )
    assert_archive_directory_closure(directories, expected)
    assert all(files[name] for name in files), "release archive contains an empty file"
    assert files["freak/distribution-files.manifest"] == (
        repo / "packaging" / "distribution-files.manifest"
    ).read_bytes(), "release archive contains a stale distribution manifest"
    for source, destination in entries:
        assert files[f"freak/{destination}"] == source.read_bytes(), destination
    if expect_v4:
        assert_v4_bundle_contract(files, repo)
    return files


def installer_command(repo: Path) -> list[str]:
    """
    Select the platform-specific installer command for the repository.

    Parameters:
        repo (Path): Repository containing the installer script.

    Returns:
        list[str]: Command and arguments for running the installer with dependency installation disabled.
    """
    if sys.platform == "win32":
        return [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(repo / "install.ps1"),
            "-SkipDeps",
        ]
    return ["bash", str(repo / "install.sh"), "--skip-deps"]


def install_archive(
    *, repo: Path, root: Path, archive: Path, env: dict[str, str]
) -> tuple[Path, dict[str, str]]:
    """
    Install the specified release archive into an isolated installation directory.

    Parameters:
        repo (Path): Repository containing the platform-specific installer.
        root (Path): Temporary root directory for the installation.
        archive (Path): Release archive to install.
        env (dict[str, str]): Base environment variables for the installer.

    Returns:
        tuple[Path, dict[str, str]]: The installation directory and environment used for installation.
    """
    install_home = root / "installed"
    install_env = env.copy()
    install_env.update(
        {
            "FREAK_HOME": str(install_home),
            "FREAK_INSTALL_ARCHIVE": str(archive),
            "FREAK_RELEASE_TAG": "vfinal-release-gate",
            "FREAK_INSTALL_DEPS": "0",
            "FREAK_SKIP_PATH_UPDATE": "1",
            "NO_COLOR": "1",
        }
    )
    installed = run(installer_command(repo), root, install_env, timeout=300)
    require_ok(installed, "install exact release archive")
    return install_home, install_env


def assert_installed_payload(
    *,
    archive_files_by_name: dict[str, bytes],
    install_home: Path,
    entries: list[tuple[Path, str]],
) -> tuple[Path, Path]:
    """
    Verify that the installed payload exactly matches the archive contents.

    Parameters:
        archive_files_by_name (dict[str, bytes]): Archive files keyed by their paths.
        install_home (Path): Root directory of the installed payload.
        entries (list[tuple[Path, str]]): Distribution manifest entries and their installation destinations.

    Returns:
        tuple[Path, Path]: Paths to the installed `freak` and `hangar` executables.
    """
    extension = ".exe" if sys.platform == "win32" else ""
    freak = install_home / "bin" / f"freak{extension}"
    hangar = install_home / "bin" / f"hangar{extension}"
    assert freak.read_bytes() == archive_files_by_name[f"freak/bin/freak{extension}"]
    assert hangar.read_bytes() == archive_files_by_name[f"freak/bin/hangar{extension}"]
    if sys.platform != "win32":
        assert not freak.samefile(hangar), "the installed commands must remain independent files"
    assert (install_home / "distribution-files.manifest").read_bytes() == (
        archive_files_by_name["freak/distribution-files.manifest"]
    )
    for _, destination in entries:
        assert (install_home / destination).read_bytes() == (
            archive_files_by_name[f"freak/{destination}"]
        )
    if sys.platform == "win32":
        for name in (
            "freak_runtime.obj",
            "freak_llvm_runtime.obj",
            "freak_ui_win32.obj",
        ):
            assert (install_home / "runtime" / name).read_bytes() == (
                archive_files_by_name[f"freak/runtime/{name}"]
            )
    expected = archive_payload_fingerprint(archive_files_by_name)
    actual = payload_fingerprint(install_home)
    assert actual == expected, (
        "installed payload closure mismatch: "
        f"missing={sorted(set(expected) - set(actual))} "
        f"extra={sorted(set(actual) - set(expected))}"
    )
    return freak, hangar


def isolated_runtime_env(root: Path, inherited: dict[str, str]) -> dict[str, str]:
    """
    Create an isolated environment for runtime discovery tests.

    Parameters:
        root (Path): Directory in which to create empty user and system locations.
        inherited (dict[str, str]): Base environment variables to copy and modify.

    Returns:
        dict[str, str]: Environment variables with isolated user locations, color output disabled, and `FREAK_HOME` removed.
    """
    env = inherited.copy()
    env.pop("FREAK_HOME", None)
    env["NO_COLOR"] = "1"
    # What a user gets: CI pins V3.5 for the V3 lanes, this gate must not.
    env.pop("FREAK_DEFAULT_COMPILER", None)
    for name in ("HOME", "APPDATA", "LOCALAPPDATA", "USERPROFILE"):
        location = root / f"empty-{name.lower()}"
        location.mkdir(exist_ok=True)
        env[name] = str(location)
    if sys.platform == "win32":
        for name in ("ProgramFiles", "ProgramFiles(x86)"):
            location = root / f"empty-{name.lower().replace('(', '-').replace(')', '')}"
            location.mkdir(exist_ok=True)
            env[name] = str(location)
    return env


def assert_exact_installed_discovery(
    *, freak: Path, hangar: Path, install_home: Path, root: Path, env: dict[str, str]
) -> None:
    """
    Verify that installed runtime and standard-library discovery uses the installation
    directory when invoked from a repository-shaped working directory.

    Parameters:
        freak (Path): Path to the installed compiler executable.
        hangar (Path): Path to the installed Hangar executable.
        install_home (Path): Installation directory whose runtime and standard library
            should be discovered.
        root (Path): Temporary root used to create the hostile working directory.
        env (dict[str, str]): Environment variables for subprocess execution.
    """
    hostile = root / "hostile-repo-shaped-cwd"
    for directory in (
        hostile / "runtime",
        hostile / "std",
        hostile / "src" / "compiler" / "v3",
    ):
        directory.mkdir(parents=True, exist_ok=True)
    (hostile / "runtime" / "freak_abi").write_text("hostile-runtime\n", encoding="utf-8")
    (hostile / "std" / "freak_abi").write_text("hostile-stdlib\n", encoding="utf-8")
    (hostile / "std" / "math.fk").write_text("say )\n", encoding="utf-8")
    (hostile / "src" / "compiler" / "v3" / "main.fk").write_text(
        "say )\n", encoding="utf-8"
    )

    doctor_json = run([str(freak), "doctor", "--json"], hostile, env, timeout=300)
    require_ok(doctor_json, "installed doctor JSON")
    report = json.loads(doctor_json.stdout)
    assert report["status"] == "ok", report
    assert Path(report["checks"]["runtime"]["path"]).resolve() == (
        install_home / "runtime"
    ).resolve()
    assert Path(report["checks"]["stdlib"]["path"]).resolve() == (
        install_home / "std"
    ).resolve()
    doctor = run([str(freak), "doctor"], hostile, env, timeout=300)
    require_ok(doctor, "installed doctor full pipeline")
    assert "compile, link, and execution work" in doctor.stdout

    hello = hostile / "installed_hello.fk"
    hello.write_text(
        'task main() { say "FINAL_RELEASE_INSTALLED_OK" }\n', encoding="utf-8"
    )
    trace_env = {**env, "FREAK_RUNTIME_CACHE_TRACE": "1"}
    built = run([str(freak), "build", str(hello), "--v3.5"], hostile, trace_env, timeout=300)
    require_ok(built, "installed compiler build")
    # A release archive ships hash-checked objects for every platform, and they
    # go before the older Windows bundle that PR-built archives still link.
    if (install_home / "runtime/prebuilt/prebuilt.manifest").is_file():
        assert "FREAK_RUNTIME_CACHE prebuilt runtime " in built.stdout, built.stdout
    elif sys.platform == "win32":
        assert "Linking packaged Windows runtime objects" in built.stdout, built.stdout
    binary = hello.with_suffix(".exe" if sys.platform == "win32" else "")
    executed = run([str(binary)], hostile, env)
    require_ok(executed, "installed compiler executable")
    assert executed.stdout.strip() == "FINAL_RELEASE_INSTALLED_OK"

    compiler_version = run([str(freak), "version"], hostile, env)
    hangar_version = run([str(hangar), "--version"], hostile, env)
    require_ok(compiler_version, "installed compiler version")
    require_ok(hangar_version, "installed Hangar version")
    assert compiler_version.stdout.strip() == hangar_version.stdout.strip()
    print("PASS exact installed binary + executable-adjacent Doctor discovery")


FIRST_HOUR_HELLO = 'task main() {\n    say "Hello, FREAK!"\n}\n'

FIRST_HOUR_LIST = """task total(xs: List<int>) -> int {
    pilot mut sum = 0
    for each x in xs {
        sum += x
    }
    give back sum
}

task main() {
    pilot mut squad: List<int> = [3, 4, 5]
    squad.push(7)
    say "kills: {total(squad)}"
}
"""

FIRST_HOUR_KEYWORD = 'task main() {\n    pilot result = 1\n    say "{result}"\n}\n'


def assert_installed_first_hour(
    *, freak: Path, hangar: Path, root: Path, env: dict[str, str]
) -> None:
    """
    Walk the first hour a new user has with the installed archive: the
    documented hello world through ``freak run``, a Hangar starter project, a
    small typed-list program, one representative diagnostic, and a missing
    toolchain. Each step reuses the installed payload; nothing is rebuilt.
    """
    work = root / "first hour"
    work.mkdir()
    (work / "hello.fk").write_text(FIRST_HOUR_HELLO, encoding="utf-8")
    hello = run([str(freak), "run", "hello.fk"], work, env, timeout=300)
    require_ok(hello, "first hour: freak run hello.fk")
    assert "Hello, FREAK!" in hello.stdout, show_output(hello)

    scaffold = run([str(hangar), "init", "starter"], work, env)
    require_ok(scaffold, "first hour: hangar init")
    starter = run([str(freak), "run", "src/main.fk"], work / "starter", env, timeout=300)
    require_ok(starter, "first hour: freak run the Hangar starter")

    (work / "squad.fk").write_text(FIRST_HOUR_LIST, encoding="utf-8")
    for backend in ("--llvm", "--c"):
        squad = run([str(freak), "run", "squad.fk", backend], work, env, timeout=300)
        require_ok(squad, f"first hour: typed list {backend}")
        assert "kills: 19" in squad.stdout, show_output(squad)

    (work / "keyword.fk").write_text(FIRST_HOUR_KEYWORD, encoding="utf-8")
    keyword = run([str(freak), "check", "keyword.fk"], work, env)
    output = show_output(keyword)
    assert keyword.returncode != 0, output
    assert output.count("'result' is a FREAK keyword") == 1, output
    assert "unsupported interpolation expression" not in output, output

    missing_env = {**env, "FREAK_CLANG": str(work / "no clang here")}
    missing = run([str(freak), "run", "hello.fk"], work, missing_env)
    output = show_output(missing)
    assert missing.returncode != 0, output
    assert "FREAK_CLANG is set to" in output and "Install Clang:" in output, output
    assert "process command:" not in output, output
    print("PASS first hour: run, Hangar starter, typed list, diagnostic, missing Clang")


V4_SMOKE_PROGRAM = """shape Pilot { name: word, kills: int }

task total(lend xs: List<int>) -> int {
    pilot acc = 0
    for each x in xs {
        acc += x
    }
    give back acc
}

task main() -> int {
    pilot ace = Pilot { name: "FINAL_RELEASE_V4_OK", kills: 7 }
    pilot kills: List<int> = [3, 4, 5]
    kills.push(ace.kills)
    say ace.name
    say word_from_int(total(lend kills))
    give back 0
}
"""


def assert_installed_v4_preview(
    *, freak: Path, install_home: Path, root: Path, env: dict[str, str], expect_v4: bool
) -> None:
    """
    Verify ``freak v4`` against the installed payload.

    With a bundle, the installed launcher must report the installed builder and
    check, build and run a program, and the installed CLI must pick the right
    compiler for files, projects and new projects. Without one, ``freak v4``
    must fail with the bootstrap hint instead of launching anything.
    """
    extension = ".exe" if sys.platform == "win32" else ""
    work = root / "v4-preview"
    work.mkdir(mode=0o700)
    if not expect_v4:
        assert not (install_home / "v4").exists()
        missing = run([str(freak), "v4", "--version"], work, env)
        assert missing.returncode == 1, show_output(missing)
        assert "bootstrap-v4" in missing.stdout, show_output(missing)
        print("PASS freak v4 reports a missing bundle with the bootstrap hint")
        return
    builder = hashlib.sha256(freak.read_bytes()).hexdigest()
    version = run([str(freak), "v4", "--version"], work, env)
    require_ok(version, "installed freak v4 --version")
    assert "FREAK V4 native compiler" in version.stdout, version.stdout
    assert builder in version.stdout, version.stdout
    source = work / "v4_smoke.fk"
    source.write_text(V4_SMOKE_PROGRAM, encoding="utf-8")
    checked = run([str(freak), "v4", "check", str(source)], work, env, timeout=300)
    require_ok(checked, "installed freak v4 check")
    assert "FREAK V4: checked" in checked.stdout, checked.stdout
    rejected = run([str(freak), "v4", "check", str(work / "missing.fk")], work, env, timeout=300)
    assert rejected.returncode == 1, show_output(rejected)
    binary = work / f"v4_smoke{extension}"
    built = run(
        [str(freak), "v4", "build", str(source), f"--output={binary}"], work, env, timeout=300
    )
    require_ok(built, "installed freak v4 build")
    executed = run([str(binary)], work, env)
    require_ok(executed, "installed freak v4 program")
    assert executed.stdout.split() == ["FINAL_RELEASE_V4_OK", "19"], executed.stdout
    # The installed CLI routes its own build/run/check through the
    # installed V4 bundle (default profile: packaged runtime objects).
    routed = work / f"v4_routed{extension}"
    built = run([str(freak), "build", str(source), "--v4", "-o", str(routed)], work, env, timeout=300)
    require_ok(built, "installed freak build --v4")
    executed = run([str(routed)], work, env)
    require_ok(executed, "installed freak build --v4 program")
    assert executed.stdout.split() == ["FINAL_RELEASE_V4_OK", "19"], executed.stdout
    ran = run([str(freak), "run", str(source), "--v4"], work, env, timeout=300)
    require_ok(ran, "installed freak run --v4")
    assert ran.stdout.split() == ["FINAL_RELEASE_V4_OK", "19"], ran.stdout
    checked = run([str(freak), "check", str(source), "--v4"], work, env, timeout=300)
    require_ok(checked, "installed freak check --v4")
    for check in v4_compiler_choice.verify(freak, env, work / "choice"):
        print("PASS " + check)
    print("PASS installed bundled V4 through freak v4 and freak build/run/check --v4")


def assert_installed_abi_mismatch(
    *, freak: Path, install_home: Path, root: Path, env: dict[str, str]
) -> None:
    """
    Verify that installed runtime and standard-library ABI mismatches fail closed for C and LLVM builds and are reported by Doctor.
    """
    source = root / "abi_mismatch.fk"
    source.write_text('task main() { say "must not compile" }\n', encoding="utf-8")
    binary = source.with_suffix(".exe" if sys.platform == "win32" else "")
    outputs = (
        Path(str(source) + ".c"),
        Path(str(source) + ".ll"),
        binary,
        Path(str(binary) + ".freak-run-cache"),
    )
    for component in ("runtime", "std"):
        bad_home = root / f"abi-mismatch-{component}"
        shutil.copytree(install_home / "runtime", bad_home / "runtime")
        shutil.copytree(install_home / "std", bad_home / "std")
        (bad_home / component / "freak_abi").write_text(
            "freak-v3-abi-stale\n", encoding="utf-8"
        )
        bad_env = env.copy()
        bad_env["FREAK_HOME"] = str(bad_home)
        for backend in ("--c", "--llvm"):
            for output_path in outputs:
                output_path.unlink(missing_ok=True)
            rejected = run([str(freak), "build", str(source), backend], root, bad_env)
            output = show_output(rejected)
            assert rejected.returncode != 0, output
            assert "abi mismatch" in output.lower(), output
            assert not any(path.exists() for path in outputs), outputs
        doctor = run([str(freak), "doctor", "--json"], root, bad_env)
        assert doctor.returncode != 0, show_output(doctor)
        assert json.loads(doctor.stdout)["status"] == "issues"
    print("PASS installed runtime/std ABI mismatch fail-closed gates")


def payload_fingerprint(root: Path) -> dict[str, str]:
    """
    Create a recursive fingerprint of the payload rooted at a directory.

    Parameters:
        root (Path): Directory whose contents should be fingerprinted.

    Returns:
        dict[str, str]: Mapping of relative paths to directory markers, symlink
        targets, SHA-256 file digests, or special-file type markers.
    """
    result: dict[str, str] = {}

    def visit(directory: Path, prefix: str = "") -> None:
        """
        Record a recursive fingerprint of a directory's entries.

        Parameters:
            directory (Path): Directory whose contents are recorded.
            prefix (str): Relative path prefix for entries in the directory.
        """
        for entry in sorted(os.scandir(directory), key=lambda item: item.name):
            relative = f"{prefix}/{entry.name}" if prefix else entry.name
            if entry.is_symlink():
                result[relative] = f"symlink:{os.readlink(entry.path)}"
            elif entry.is_dir(follow_symlinks=False):
                result[relative] = "directory"
                visit(Path(entry.path), relative)
            elif entry.is_file(follow_symlinks=False):
                digest = hashlib.sha256(Path(entry.path).read_bytes()).hexdigest()
                result[relative] = f"file:{digest}"
            else:
                result[relative] = f"special:{stat.S_IFMT(os.lstat(entry.path).st_mode)}"

    visit(root)
    return result


def archive_payload_fingerprint(files: dict[str, bytes]) -> dict[str, str]:
    """
    Build an expected payload fingerprint from archive file contents.

    Parameters:
        files (dict[str, bytes]): Archive members and their byte contents, rooted under ``freak/``.

    Returns:
        dict[str, str]: Relative payload paths mapped to directory markers or SHA-256 file fingerprints.
    """
    result: dict[str, str] = {}
    for archive_name, data in sorted(files.items()):
        assert archive_name.startswith("freak/"), archive_name
        relative = archive_name.removeprefix("freak/")
        parts = relative.split("/")
        for depth in range(1, len(parts)):
            result["/".join(parts[:depth])] = "directory"
        result[relative] = f"file:{hashlib.sha256(data).hexdigest()}"
    return result


def assert_exact_archive_upgrade(
    *,
    repo: Path,
    freak: Path,
    install_home: Path,
    archive: Path,
    archive_payload: dict[str, bytes],
    entries: list[tuple[Path, str]],
    root: Path,
    env: dict[str, str],
) -> None:
    """
    Validate exact-archive upgrade rollback, replacement, cleanup, and post-upgrade health.

    Parameters:
        archive_payload (dict[str, bytes]): Expected archive files and their contents.
        entries (list[tuple[Path, str]]): Distribution manifest entries used to verify the installed payload.
    """
    upgrade_env = env.copy()
    upgrade_env.update(
        {
            "FREAK_HOME": str(install_home),
            "FREAK_INSTALL_ARCHIVE": str(archive),
            "FREAK_RELEASE_TAG": "vfinal-release-gate",
            "FREAK_INSTALL_DEPS": "0",
            "FREAK_SKIP_PATH_UPDATE": "1",
            "FREAK_UPGRADE_SCRIPT": str(
                repo / ("install.ps1" if sys.platform == "win32" else "install.sh")
            ),
        }
    )
    rollback_sentinel = install_home / "std" / "rollback-sentinel.fk"
    rollback_sentinel.write_text("preserve rollback state\n", encoding="utf-8")
    before = payload_fingerprint(install_home)
    failed_env = upgrade_env.copy()
    failed_env["FREAK_INSTALL_TEST_FAIL_APPLY"] = "1"
    failed = run([str(freak), "upgrade"], root, failed_env, timeout=300)
    failed_output = show_output(failed)
    assert failed.returncode != 0, failed_output
    assert "restored" in failed_output.lower() or "upgrade failed" in failed_output.lower(), (
        failed_output
    )
    assert payload_fingerprint(install_home) == before, (
        "failed exact-archive upgrade did not restore the previous payload"
    )

    extension = ".exe" if sys.platform == "win32" else ""
    installed_hangar = install_home / "bin" / f"hangar{extension}"
    installed_hangar.write_bytes(
        installed_hangar.read_bytes() + b"\nFREAK_FINAL_GATE_STALE_HANGAR\n"
    )
    assert installed_hangar.read_bytes() != archive_payload[
        f"freak/bin/hangar{extension}"
    ], "successful-upgrade binary replacement precondition was not established"

    if sys.platform == "win32":
        retry_observed = root / "windows-upgrade-retry-observed.txt"
        pending_cleanup_ready = root / "windows-upgrade-pending-cleanup-ready.txt"
        pending_cleanup_release = root / "windows-upgrade-pending-cleanup-release.txt"
        upgrade_env["FREAK_INSTALL_TEST_HELPER_START_DELAY_MS"] = "1500"
        upgrade_env["FREAK_INSTALL_TEST_RETIRED_CLEANUP_FAILURES"] = "205"
        upgrade_env["FREAK_INSTALL_TEST_TERMINAL_CLEANUP_FAILURES"] = "205"
        upgrade_env["FREAK_INSTALL_TEST_RETRY_OBSERVED"] = str(retry_observed)
        upgrade_env["FREAK_INSTALL_TEST_PENDING_CLEANUP_READY"] = str(
            pending_cleanup_ready
        )
        upgrade_env["FREAK_INSTALL_TEST_PENDING_CLEANUP_RELEASE"] = str(
            pending_cleanup_release
        )
    succeeded = run([str(freak), "upgrade"], root, upgrade_env, timeout=300)
    require_ok(succeeded, "successful exact-archive upgrade")
    assert "Upgrade payload staged successfully" in succeeded.stdout

    bin_dir = install_home / "bin"
    pending = bin_dir / ".freak-upgrade-pending"
    if sys.platform == "win32":
        try:
            ready_deadline = time.monotonic() + 120
            while (
                not pending_cleanup_ready.exists()
                and time.monotonic() < ready_deadline
            ):
                time.sleep(0.1)
            assert pending_cleanup_ready.exists(), (
                "deferred helper never reached the terminal shared-lock window"
            )
            assert pending.exists(), "terminal shared-lock window did not retain pending"
            assert not (bin_dir / ".freak-upgrade-helper.lock").exists(), (
                "terminal shared-lock barrier fired before helper-lock cleanup"
            )
            assert not (bin_dir / ".freak-upgrade-helper.ready").exists(), (
                "terminal shared-lock barrier fired before helper-ready cleanup"
            )
            contender = run([str(freak), "upgrade"], root, upgrade_env, timeout=120)
        finally:
            pending_cleanup_release.write_text("release\n", encoding="utf-8")
        contender_output = show_output(contender).lower()
        assert contender.returncode != 0, contender_output
        assert "another freak installer" in contender_output, contender_output
    if pending.exists():
        guarded = run([str(freak), "doctor", "--json"], root, upgrade_env)
        guarded_report = json.loads(guarded.stdout)
        if guarded.returncode == 0:
            assert not pending.exists(), (
                "Doctor accepted an upgrade that was still durably pending"
            )
        else:
            assert guarded_report["checks"]["upgrade"]["pending"] is True
    deadline = time.monotonic() + 180
    durable_state = (
        pending,
        bin_dir / ".freak-upgrade-failed",
        bin_dir / ".freak-upgrade-helper.lock",
        bin_dir / ".freak-upgrade-helper.ready",
        bin_dir / "freak.exe.next",
        bin_dir / "hangar.exe.next",
    )
    while any(path.exists() for path in durable_state) and time.monotonic() < deadline:
        time.sleep(0.25)
    assert not [path for path in durable_state if path.exists()], durable_state
    if sys.platform == "win32":
        observed = retry_observed.read_text(encoding="utf-8-sig")
        assert "retired binary cleanup did not complete" in observed, observed
        assert "terminal transaction cleanup did not complete" in observed, observed
    assert not rollback_sentinel.exists(), "successful upgrade retained stale std payload"
    assert_installed_payload(
        archive_files_by_name=archive_payload,
        install_home=install_home,
        entries=entries,
    )
    healthy = run([str(freak), "doctor", "--json"], root, upgrade_env, timeout=300)
    require_ok(healthy, "post-upgrade installed Doctor")
    assert json.loads(healthy.stdout)["status"] == "ok"
    print("PASS exact-archive rollback + public upgrade routing")


def run_child_gate(
    *, label: str, command: list[str], repo: Path, cwd: Path, env: dict[str, str], timeout: int,
    evidence_dir: Path,
) -> None:
    """
    Run a subordinate acceptance-gate command and report its successful completion.

    Parameters:
        label (str): Name used to identify the component in status messages.
        command (list[str]): Command and arguments to execute.
        repo (Path): Repository path associated with the gate.
        cwd (Path): Working directory for the command.
        env (dict[str, str]): Environment variables for the command.
        timeout (int): Maximum execution time in seconds.
        evidence_dir (Path): Retained component records and separate raw channels.
    """
    directory = evidence_dir / "components"
    directory.mkdir(parents=True, exist_ok=True)
    name = "".join(char.lower() if char.isascii() and char.isalnum() else "-" for char in label)
    prefix = directory / name
    records: list[dict] = []
    previous_report: Path | None = None
    report: Path | None = None
    if "--report" in command:
        report = Path(command[command.index("--report") + 1])
    elif "--evidence-dir" in command:
        report = Path(command[command.index("--evidence-dir") + 1]) / "report.json"
    if report is not None:
        try:
            report.lstat()
        except FileNotFoundError:
            pass
        else:
            prior = Path(tempfile.mkdtemp(prefix=name + "-prior-report-", dir=directory))
            previous_report = report.replace(prior / "report.json")

    def checkpoint(_=None) -> None:
        if previous_report is not None:
            records[-1]["previous_child_report"] = {
                "path": str(previous_report), "scope": "preceding run; moved before launch",
            }
        if report is not None:
            snapshot = {"path": str(report)}
            try:
                data = report.read_bytes()
                snapshot["sha256"] = hashlib.sha256(data).hexdigest()
                value = json.loads(data)
                if not isinstance(value, dict) or not isinstance(value.get("matrices", []), list):
                    raise ValueError("component report is not an object with a matrix list")
                snapshot.update(progress=value.get("progress"),
                                completed_matrices=len(value.get("matrices", [])))
            except (OSError, ValueError, TypeError) as error:
                snapshot["unavailable"] = type(error).__name__
            records[-1]["child_report"] = snapshot
        destination = prefix.with_suffix(".json")
        temporary = destination.with_suffix(".json.tmp")
        temporary.write_text(json.dumps({"component": label, "records": records}, indent=2) + "\n",
                             encoding="utf-8")
        temporary.replace(destination)

    result = run_command(command, cwd=cwd, env=env, label=label, prefix=prefix,
                         records=records, timeout=timeout, expected=None, on_record=checkpoint)
    output = (result.stdout + result.stderr).decode("utf-8", errors="replace").strip()
    assert result.returncode == 0, f"{label} failed ({result.returncode})\n{output}"
    with _CHILD_PRINT_LOCK:
        if output:
            print(output)
        print(f"PASS final component [{label}]", flush=True)


def main() -> int:
    """
    Run the complete V3 final release acceptance gate.

    Validates the release archive, installed payload, runtime discovery, ABI compatibility, compiler acceptance suites, and upgrade behavior. Accepts either compiler and Hangar binaries for local archive creation or a prebuilt archive with its standalone binaries, and optionally records the archive SHA-256.

    Returns:
        int: 0 after all acceptance checks pass.
    """
    parser = argparse.ArgumentParser()
    parser.add_argument("freak", nargs="?", type=Path)
    parser.add_argument("hangar", nargs="?", type=Path)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--freakc", required=True, type=Path)
    parser.add_argument("--standalone-freak", type=Path)
    parser.add_argument("--standalone-hangar", type=Path)
    parser.add_argument("--tested-sha256", type=Path)
    parser.add_argument("--evidence-dir", type=Path)
    parser.add_argument(
        "--v4-bundle",
        type=Path,
        help="local mode: freak bootstrap-v4 output to ship as freak/v4/ "
        "(release archives always require it)",
    )
    args = parser.parse_args()

    repo = Path(__file__).resolve().parents[1]
    direct = args.freakc.resolve()
    assert direct.is_file(), f"current direct V3 compiler is required: {direct}"
    if args.archive is not None:
        assert args.freak is None and args.hangar is None
        supplied_archive = args.archive.resolve()
        assert supplied_archive.is_file(), supplied_archive
        assert args.standalone_freak is not None
        assert args.standalone_hangar is not None
        standalone_freak = args.standalone_freak.resolve()
        standalone_hangar = args.standalone_hangar.resolve()
        assert standalone_freak.is_file(), standalone_freak
        assert standalone_hangar.is_file(), standalone_hangar
        assert args.tested_sha256 is not None
        assert args.v4_bundle is None, "a supplied archive already carries its V4 bundle"
    else:
        assert args.freak is not None and args.hangar is not None
        freak = args.freak.resolve()
        hangar = args.hangar.resolve()
        assert freak.is_file(), freak
        assert hangar.is_file(), hangar
        supplied_archive = None
        standalone_freak = freak
        standalone_hangar = hangar

    v4_bundle = args.v4_bundle.resolve(strict=True) if args.v4_bundle else None
    # Release archives must ship the V4 preview; PR-built local archives only
    # carry it when a bundle is supplied.
    expect_v4 = supplied_archive is not None or v4_bundle is not None
    entries = manifest_entries(repo)
    base_env = os.environ.copy()
    base_env["NO_COLOR"] = "1"
    with tempfile.TemporaryDirectory(prefix="freak-v3-final-release-") as temporary:
        root = Path(temporary).resolve(strict=True)
        evidence = args.evidence_dir.resolve() if args.evidence_dir else root / "http-evidence"
        evidence.mkdir(parents=True, exist_ok=True)
        assert_archive_safety_controls(root, repo, base_env)
        archive = supplied_archive or create_release_archive(
            repo=repo,
            root=root,
            freak=freak,
            hangar=hangar,
            entries=entries,
            env=base_env,
            v4_bundle=v4_bundle,
        )
        archive_hash = hashlib.sha256(archive.read_bytes()).hexdigest()
        archive_payload = assert_archive_contract(
            archive, entries, repo, expect_v4=expect_v4, release=supplied_archive is not None
        )
        extension = ".exe" if sys.platform == "win32" else ""
        assert archive_payload[f"freak/bin/freak{extension}"] == (
            standalone_freak.read_bytes()
        )
        assert archive_payload[f"freak/bin/hangar{extension}"] == (
            standalone_hangar.read_bytes()
        )
        install_home, install_env = install_archive(
            repo=repo, root=root, archive=archive, env=base_env
        )
        installed_freak, installed_hangar = assert_installed_payload(
            archive_files_by_name=archive_payload,
            install_home=install_home,
            entries=entries,
        )
        assert hashlib.sha256(archive.read_bytes()).hexdigest() == archive_hash

        isolated_env = isolated_runtime_env(root, install_env)
        configured_clang = isolated_env.get("FREAK_CLANG", "clang")
        diagnostic_clang = shutil.which(
            configured_clang, path=isolated_env.get("PATH")
        )
        assert diagnostic_clang, f"Clang not found for diagnostic CLI gate: {configured_clang}"
        diagnostic_clang = str(Path(diagnostic_clang).resolve(strict=True))
        assert_exact_installed_discovery(
            freak=installed_freak,
            hangar=installed_hangar,
            install_home=install_home,
            root=root,
            env=isolated_env,
        )
        assert_installed_first_hour(
            freak=installed_freak,
            hangar=installed_hangar,
            root=root,
            env=isolated_env,
        )
        assert_installed_v4_preview(
            freak=installed_freak,
            install_home=install_home,
            root=root,
            env=isolated_env,
            expect_v4=expect_v4,
        )
        assert_installed_abi_mismatch(
            freak=installed_freak,
            install_home=install_home,
            root=root,
            env=isolated_env,
        )

        python = sys.executable
        golden_poison = root / "golden-inherited-poison"
        golden_poison.mkdir()
        golden_env = isolated_env.copy()
        golden_env["FREAK_HOME"] = str(golden_poison)
        run_child_gate(
            label="legacy golden corpus",
            command=[
                python,
                "-u",
                str(repo / "tests" / "v3_legacy_golden.py"),
                str(installed_freak),
                "--internal-child",
                "--expected-poison",
                str(golden_poison),
            ],
            repo=repo,
            cwd=root / "hostile-repo-shaped-cwd",
            env=golden_env,
            timeout=900,
            evidence_dir=evidence,
        )
        selected_clang = shutil.which(
            isolated_env.get("FREAK_CLANG", "clang"), path=isolated_env.get("PATH")
        )
        assert selected_clang, "selected Clang is required for public test acceptance"
        selected_clang = str(Path(selected_clang).resolve(strict=True))
        children = (
            (
                "negative parser/type corpus",
                [
                    python,
                    "-u",
                    str(repo / "tests" / "v3_codegen_error_gate.py"),
                    str(installed_freak),
                    "--freakc",
                    str(direct),
                ],
                1800,
            ),
            (
                "word ownership suite",
                [
                    python,
                    "-u",
                    str(repo / "tests" / "v3_word_ownership.py"),
                    str(installed_freak),
                    "--runtime-root",
                    str(install_home / "runtime"),
                ],
                1800,
            ),
            (
                "concat scaling suite",
                [
                    python,
                    "-u",
                    str(repo / "tests" / "v3_word_concat.py"),
                    str(installed_freak),
                    "--runtime-root",
                    str(install_home / "runtime"),
                ],
                1200,
            ),
        )
        children += tuple(
            (
                label,
                [
                    python, "-u", str(repo / "tests" / script),
                    str(installed_freak), "--runtime-root",
                    str(install_home / "runtime"),
                ],
                1200,
            )
            for label, script in (
                ("word repetition and builder", "v3_word_foundation.py"),
                ("Word embedded-NUL parity", "v3_word_length_parity.py"),
                ("strict builtin handle borrows", "v3_strict_handle_borrows.py"),
                ("bounded benchmark inputs", "v3_benchmark_bounds.py"),
                ("managed ByteBuffer", "v3_byte_buffer_foundation.py"),
                ("system runtime", "v3_system_runtime_foundation.py"),
                ("managed TCP sockets", "v3_tcp_socket_foundation.py"),
                ("HTTP server Ordnance", "v3_http_server_ordnance.py"),
                ("UI clipping mechanisms", "v3_ui_clipping.py"),
                ("UI pixel upload", "v3_ui_pixels.py"),
                ("COCKPIT widgets and native lifecycle", "v3_cockpit_compat.py"),
                ("Ordnance import hygiene", "v3_ordnance_import_hygiene.py"),
                ("standard-library capability", "v3_std_capability.py"),
            )
        )
        children += (
            (
                "diagnostic code data contracts",
                [python, "-u", str(repo / "tests" / "v3_diagnostic_codes.py")],
                240,
            ),
            (
                "compiler diagnostic source facts",
                [python, "-u", str(repo / "tests" / "v3_v35_diagnostic_facts.py"),
                 "--compiler", str(direct), "--runtime", str(install_home / "runtime"),
                 "--clang", diagnostic_clang,
                 "--report", str(evidence / "diagnostic-facts.json")],
                1200,
            ),
            (
                "native diagnostic cast selector",
                [python, "-u", str(repo / "tests" / "v3_v35_diagnostic_cast.py"),
                 "--compiler", str(direct), "--runtime-root", str(install_home / "runtime"),
                 "--report", str(evidence / "diagnostic-selector.json")],
                1200,
            ),
            (
                "installed diagnostic cast CLI",
                [python, "-u", str(repo / "tests" / "v3_v35_diagnostic_cast_cli.py"),
                 "--freak", str(installed_freak), "--payload-home", str(install_home),
                 "--clang", diagnostic_clang,
                 "--report", str(evidence / "diagnostic-cli.json")],
                1200,
            ),
            (
                "HTTP parser input provenance",
                [python, "-u", str(repo / "tests" / "test_v3_v35_http_inputs.py")],
                240,
            ),
            (
                "pinned llhttp source parser",
                [python, "-u", str(repo / "tests" / "v3_v35_llhttp.py")],
                240,
            ),
            (
                "HTTP builtin compiler ABI",
                [python, "-u", str(repo / "tests" / "v3_v35_http_builtins.py"),
                 "--compiler", str(direct)],
                1200,
            ),
            (
                "installed HTTP transport floor",
                [python, "-u", str(repo / "tests" / "v3_v35_http.py"),
                 "--runtime-root", str(install_home / "runtime"),
                 "--report", str(evidence / "http-floor.json")],
                1200,
            ),
            (
                "ordinary FREAK installed HTTP consumer",
                [python, "-u", str(repo / "tests" / "v3_v35_http_language.py"),
                 "--compiler", str(direct), "--runtime-root", str(install_home / "runtime"),
                 "--std-root", str(install_home / "std"),
                 "--report", str(evidence / "http-language.json")],
                1200,
            ),
            (
                "installed V3.5 templates",
                [python, "-u", str(repo / "tests" / "v3_v35_templates.py"),
                 "--compiler", str(direct), "--runtime-root", str(install_home / "runtime"),
                 "--templates-root", str(install_home / "templates" / "v35"),
                 "--cli", str(installed_freak), "--payload-home", str(install_home),
                 "--report", str(evidence / "templates.json")],
                1200,
            ),
        )
        children += (
            (
                "installed optimization and LTO aliases",
                [python, "-B", "-u", str(repo / "tests" / "v3_v35_cli_flag_aliases.py"),
                 "--freak", str(installed_freak), "--payload-home", str(install_home),
                 "--clang", selected_clang, "--report", str(evidence / "cli-flag-aliases.json")],
                1200,
            ),
            (
                "public system temporary parent admission",
                [python, "-B", "-u", str(repo / "tests" / "v3_v35_test_temp.py"),
                 str(installed_freak), "--payload-home", str(install_home),
                 "--clang", selected_clang, "--evidence-dir", str(evidence / "test-temp")],
                1200,
            ),
        )
        if sys.platform.startswith("linux"):
            children += (
                (
                    "installed runtime object reuse",
                    [python, "-B", "-u", str(repo / "tests" / "v3_v35_runtime_cache.py"),
                     "--freak", str(installed_freak), "--payload", str(install_home),
                     "--clang", selected_clang, "--evidence-dir", str(evidence / "runtime-cache")],
                    1200,
                ),
            )
        hostile_cwd = root / "hostile-repo-shaped-cwd"
        # Several child suites compile with `freak build --llvm` and then read or
        # relink the generated .ll. IRBuilder builds only write that text when
        # FREAK_IRBUILDER_SHADOW=1, so the children ask for it explicitly.
        # Share one atomic test runtime-object cache across the parallel children
        # while giving each child its own isolated HOME/APPDATA/LOCALAPPDATA dirs.
        shared_obj_cache = root / "v3-test-obj-cache"
        shared_obj_cache.mkdir(exist_ok=True)
        scheduled_children = sorted(
            enumerate(children),
            key=lambda item: (_HEAVY_CHILD_PRIORITY.get(item[1][0], 50), item[0]),
        )

        def execute_child(indexed: tuple[int, tuple[str, list[str], int]]) -> None:
            index, (label, command, timeout) = indexed
            child_root = root / f"child-env-{index}"
            child_root.mkdir(exist_ok=True)
            child_env = isolated_runtime_env(child_root, install_env)
            child_env["FREAK_IRBUILDER_SHADOW"] = "1"
            # The children are the V3.5 suites, run on the installed payload.
            child_env["FREAK_DEFAULT_COMPILER"] = "v3.5"
            child_env["FREAK_V3_TEST_OBJ_CACHE"] = str(shared_obj_cache)
            run_child_gate(
                label=label,
                command=command,
                repo=repo,
                cwd=hostile_cwd,
                env=child_env,
                timeout=timeout,
                evidence_dir=evidence,
            )

        workers = max(1, min(len(scheduled_children), os.cpu_count() or 1, 4))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            list(pool.map(execute_child, scheduled_children))
        assert_exact_archive_upgrade(
            repo=repo,
            freak=installed_freak,
            install_home=install_home,
            archive=archive,
            archive_payload=archive_payload,
            entries=entries,
            root=root,
            env=isolated_env,
        )
        assert hashlib.sha256(archive.read_bytes()).hexdigest() == archive_hash

        if args.tested_sha256 is not None:
            tested_sha = args.tested_sha256.resolve()
            tested_sha.parent.mkdir(parents=True, exist_ok=True)
            tested_sha.write_text(
                f"{archive_hash}  {archive.name}\n", encoding="utf-8"
            )

    print("V3 FINAL RELEASE GATE: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
