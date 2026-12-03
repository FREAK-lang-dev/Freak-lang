#!/usr/bin/env python3
"""V3 native CLI build-profile, LTO, and cache-freshness contracts."""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from v3_run_freshness import windows_python_driver


ANSI = re.compile(r"\x1b\[[0-9;]*m")


def invoke(
    freak: Path,
    cwd: Path,
    args: list[str],
    env: dict[str, str],
    *,
    timeout: int = 180,
) -> tuple[int, str]:
    completed = subprocess.run(
        [str(freak), *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
    )
    return completed.returncode, ANSI.sub("", completed.stdout + completed.stderr)


def selected_clang(freak: Path, cwd: Path, env: dict[str, str]) -> str:
    code, output = invoke(freak, cwd, ["doctor", "--json"], env)
    assert code == 0, output
    document = json.loads(output)
    clang = document["checks"]["clang"]
    assert clang["ok"] is True, output
    command = clang["executable"]
    resolved = shutil.which(command)
    if resolved:
        return resolved
    assert Path(command).is_file(), command
    return command


def write_recorder(root: Path, real_clang: str) -> tuple[Path, Path]:
    recorder = root / "record_clang.py"
    log = root / "clang-arguments.jsonl"
    recorder.write_text(
        """import json
import os
import subprocess
import sys
from pathlib import Path

args = sys.argv[1:]
with Path(os.environ["FREAK_PROFILE_CLANG_LOG"]).open("a", encoding="utf-8") as stream:
    stream.write(json.dumps(args) + "\\n")
if args == ["-dumpmachine"] and os.environ.get("FREAK_PROFILE_FAKE_TARGET"):
    print(os.environ["FREAK_PROFILE_FAKE_TARGET"])
    raise SystemExit(0)
if os.environ.get("FREAK_PROFILE_REJECT_LTO") == "1" and any(
    arg == "-flto" or arg.startswith("-flto=") for arg in args
):
    print("recording clang: LTO deliberately unsupported", file=sys.stderr)
    raise SystemExit(86)
delegate = [os.environ["FREAK_PROFILE_REAL_CLANG"], *args]
override = os.environ.get("FREAK_PROFILE_LINKER_OVERRIDE")
if override:
    delegate.extend(json.loads(override))
delegate_env = os.environ.copy()
origin = os.environ.get("FREAK_PROFILE_LINKER_ORIGIN")
if origin:
    delegate_env["PATH"] = origin + os.pathsep + delegate_env.get("PATH", "")
raise SystemExit(subprocess.run(delegate, env=delegate_env).returncode)
""",
        encoding="utf-8",
    )
    if sys.platform == "win32":
        wrapper = windows_python_driver(root / "native-profile-recorder", real_clang, recorder)
    else:
        wrapper = root / "record-clang"
        wrapper.write_text(
            f'#!/bin/sh\nexec "{sys.executable}" "{recorder}" "$@"\n',
            encoding="utf-8",
        )
        wrapper.chmod(0o755)
    assert Path(real_clang).is_file(), real_clang
    return wrapper, log


def read_log(log: Path) -> list[list[str]]:
    if not log.exists():
        return []
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]


def clang_codegen_or_link(arguments: list[str]) -> bool:
    """Classify recorded argv without discarding the underlying raw receipt.

    A warm whole-program run may probe or preprocess its current dependency
    closure. It must still emit no object code and perform no fresh link.
    Unknown or mixed invocations conservatively remain compilation entries.
    """
    if arguments in (["--version"], ["-dumpmachine"], ["-print-resource-dir"]):
        return False
    if len(arguments) == 1 and arguments[0].startswith("-print-prog-name="):
        return False
    if arguments[:1] == ["-###"]:
        return False  # The selected Clang driver's dry-run, never execution.
    # Match the complete ordered recipe emitted by runtime_cache_preprocess.
    # Unknown frontend/plugin/config/response options can override -E; such
    # plans must never hide object emission behind the no-codegen warm oracle.
    if len(arguments) >= 15 and arguments[:3] == ["-E", "-MD", "-MF"]:
        def ordinary(value: str, suffix: str = "") -> bool:
            return bool(value) and not value.startswith(("-", "@")) and value.endswith(suffix)
        if (arguments[4:8] == ["-MT", "freak-cache", "-g", "-o"]
                and ordinary(arguments[3], ".d") and ordinary(arguments[8], ".i")
                and ordinary(arguments[9], ".c") and arguments[10] == "-I"
                and ordinary(arguments[11]) and arguments[12] in ("-O0", "-O1", "-O2", "-O3")
                and arguments[13:15] == ["-w", "-D_CRT_SECURE_NO_WARNINGS"]):
            tail = arguments[15:]
            if tail and re.fullmatch(r"--target=[A-Za-z0-9_.-]+", tail[0]):
                tail = tail[1:]
            if len(tail) >= 2 and tail[0] in ("-flto", "-flto=thin") and tail[1] in ("-fuse-ld=ld", "-fuse-ld=lld"):
                tail = tail[2:]
            if tail in ([], ["-DFREAK_HAS_UI"]):
                return False
    return True


def compile_entries(log: Path) -> list[list[str]]:
    return [arguments for arguments in read_log(log) if clang_codegen_or_link(arguments)]


def binary_path(source: Path) -> Path:
    return source.with_suffix(".exe" if sys.platform == "win32" else "")


def assert_binary(binary: Path, marker: str) -> None:
    completed = subprocess.run(
        [str(binary.resolve())],
        cwd=binary.parent,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        check=False,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert marker in completed.stdout, completed.stdout + completed.stderr


def check_static_contract(repo: Path) -> None:
    main = (repo / "src" / "cli" / "main.fk").read_text(encoding="utf-8")
    build = (repo / "src" / "cli" / "build.fk").read_text(encoding="utf-8")
    run = (repo / "src" / "cli" / "run.fk").read_text(encoding="utf-8")
    help_text = (repo / "src" / "cli" / "version.fk").read_text(encoding="utf-8")

    for needle in (
        'profile = "plus03"',
        'opt = "3"',
        'runtime_policy = "plus03"',
        'if lto_seen == "" { lto = "thin" }',
        'cli_flag_error("unknown or malformed flag " + flag)',
        'cli_flag_error("+03 cannot be combined with --opt")',
        'cli_flag_error("+03 cannot disable LTO")',
        'cli_flag_error("LTO is not supported with --target; use --lto=off")',
    ):
        assert needle in main, f"profile parser missing {needle}"
    for needle in (
        'give back " -flto=thin"',
        'give back " -flto=full"',
        'give back " -fuse-ld=lld"',
        'give back " -fuse-ld=ld"',
        "task cli_clang_target_triple",
        "task cli_linker_command_from_trace",
        "task cli_selected_linker_command",
        'lto == "off" and runtime_obj_ext != ""',
        'profile_label = "+03 — FINAL FORM"',
        "No non-LTO fallback was attempted",
    ):
        assert needle in build, f"build profile contract missing {needle}"
    signature = "task cli_selected_linker_trace(executable: word, lto: word, cross: word) -> word {"
    assert build.count(signature) == 1, "selected linker trace helper must be unambiguous"
    trace = build.split(signature, 1)[1].split("\ntask ", 1)[0]
    for needle in (
        'if executable == "" or not cli_cross_target_is_safe(cross) { give back "" }',
        'pilot null_input = "/dev/null"',
        'pilot null_output = "/dev/null"',
        'if cli_is_windows() {\n        null_input = "nul"\n        null_output = "nul"\n    }',
    ):
        assert needle in trace, f"selected linker trace missing {needle}"
    ordered = (
        "pilot command = process::command_new(executable)",
        'process::command_arg(command, "-###")',
        'process::command_arg(command, "-x")',
        'process::command_arg(command, "c")',
        "process::command_arg(command, null_input)",
        'process::command_arg(command, "-o")',
        "process::command_arg(command, null_output)",
        "cli_build_lto_args(command, lto)",
        'if cross != "" { process::command_arg(command, "--target=" + cross) }',
        "give back cli_tool_capture(command, true)",
    )
    positions = []
    for needle in ordered:
        assert trace.count(needle) == 1, f"selected linker trace missing unique {needle}"
        positions.append(trace.index(needle))
    assert positions == sorted(positions), "selected linker trace arguments are out of order"
    raw_signature = "task cli_selected_linker_executable(executable: word, lto: word, cross: word) -> word {"
    assert build.count(raw_signature) == 1
    raw_selector = build.split(raw_signature, 1)[1].split("\ntask ", 1)[0]
    assert "give back cli_linker_executable_from_trace(cli_selected_linker_trace(executable, lto, cross))" in raw_selector
    compat_signature = "task cli_selected_linker_command(clang_cmd: word, lto: word, cross: word) -> word {"
    assert build.count(compat_signature) == 1
    compatibility = build.split(compat_signature, 1)[1].split("\ntask ", 1)[0]
    assert "pilot executable = cli_find_clang_executable()" in compatibility
    assert "give back cli_linker_command_from_trace(cli_selected_linker_trace(executable, lto, cross))" in compatibility
    assert "pilot linker_cmd = cli_selected_linker_executable(clang_cmd, lto, cross)" in run
    lto_signature = "task cli_build_lto_args(command: int, lto: word) -> void {"
    assert build.count(lto_signature) == 1
    lto_args = build.split(lto_signature, 1)[1].split("\ntask ", 1)[0]
    for needle in (
        'if lto == "off" { give back }',
        'if lto == "thin" { process::command_arg(command, "-flto=thin") }',
        'if lto == "full" { process::command_arg(command, "-flto") }',
        'if cli_is_macos() { process::command_arg(command, "-fuse-ld=ld") } else { process::command_arg(command, "-fuse-ld=lld") }',
    ):
        assert needle in lto_args, f"native LTO arguments missing {needle}"
    for forbidden in ("-Ofast", "-ffast-math", "-march=native"):
        assert forbidden not in build, f"unsafe optimization flag present: {forbidden}"
    for needle in (
        'CLI_RUN_CACHE_SCHEMA = "freak-run-cache-v8"',
        "task cli_run_file_sha256",
        'give back path + ":sha256=" + digest',
        '"|target=" + target + "|profile=" + profile + "|clang-opt=" + opt + "|lto=" + lto',
        '"|runtime-policy=" + runtime_policy + "|runtime-stats=" + runtime_stats',
        '"|linker=" + cli_run_linker_identity',
        '"|link-plan=" + link_plan',
    ):
        assert needle in run, f"run cache contract missing {needle}"
    assert "+03 — FINAL FORM" in help_text
    assert "--lto[=MODE]" in help_text


def assert_invalid_preserves_artifacts(
    freak: Path,
    root: Path,
    source: Path,
    flags: list[str],
    env: dict[str, str],
    *,
    command: str = "build",
) -> None:
    artifacts = [
        binary_path(source),
        Path(str(source) + ".c"),
        Path(str(source) + ".ll"),
        source.with_suffix(".obj"),
        Path(str(binary_path(source)) + ".freak-run-cache"),
    ]
    expected: dict[Path, bytes] = {}
    for index, artifact in enumerate(artifacts):
        payload = f"sentinel-{command}-{index}\n".encode()
        artifact.write_bytes(payload)
        expected[artifact] = payload
    code, output = invoke(freak, root, [command, str(source), *flags], env)
    assert code != 0, output
    if "+03" in flags and any(flag.startswith("--target=") for flag in flags):
        assert "+03 is not supported with --target" in output, output
        assert "use --lto=off" not in output, output
    for artifact, payload in expected.items():
        assert artifact.read_bytes() == payload, (
            f"invalid flags mutated {artifact} for {command} {' '.join(flags)}\n{output}"
        )


def build_and_record(
    freak: Path,
    root: Path,
    source: Path,
    flags: list[str],
    env: dict[str, str],
    log: Path,
) -> tuple[str, list[list[str]]]:
    log.unlink(missing_ok=True)
    code, output = invoke(freak, root, ["build", str(source), *flags], env)
    assert code == 0, output
    assert_binary(binary_path(source), "PROFILE_MATRIX_OK")
    entries = compile_entries(log)
    assert entries, f"recording Clang saw no compilation for {' '.join(flags)}\n{output}"
    flattened = [arg for entry in entries for arg in entry]
    for forbidden in ("-Ofast", "-ffast-math", "-march=native"):
        assert forbidden not in flattened, (forbidden, entries)
    return output, entries


def check_real_profile_matrix(
    freak: Path,
    root: Path,
    env: dict[str, str],
    log: Path,
    native_target: str,
) -> None:
    source = root / "profile-matrix.fk"
    source.write_text('task main() { say "PROFILE_MATRIX_OK"; }\n', encoding="utf-8")
    for backend in ("--c", "--llvm"):
        for level in range(4):
            output, entries = build_and_record(
                freak,
                root,
                source,
                [backend, f"--opt={level}", "--lto=off"],
                env,
                log,
            )
            assert f"Profile: O{level}" in output, output
            flattened = [arg for entry in entries for arg in entry]
            assert f"-O{level}" in flattened, entries
            assert not any(arg == "-flto" or arg.startswith("-flto=") for arg in flattened), entries

        output, entries = build_and_record(
            freak, root, source, [backend, "+03"], env, log
        )
        flattened = [arg for entry in entries for arg in entry]
        assert "+03 — FINAL FORM" in output, output
        assert "-O3" in flattened and "-flto=thin" in flattened, entries
        assert any(arg.endswith("freak_runtime.c") for arg in flattened), entries
        if backend == "--llvm":
            assert any(arg.endswith("freak_llvm_runtime.c") for arg in flattened), entries

        _, alias_entries = build_and_record(
            freak, root, source, [backend, "--opt=3", "--lto"], env, log
        )
        alias_flat = [arg for entry in alias_entries for arg in entry]
        assert "-flto=thin" in alias_flat, alias_entries

        _, full_entries = build_and_record(
            freak, root, source, [backend, "--opt=3", "--lto=full"], env, log
        )
        full_flat = [arg for entry in full_entries for arg in entry]
        assert "-O3" in full_flat and {
            arg for arg in full_flat if arg.startswith("-flto")
        } == {"-flto"}, full_entries

    _, cross_off_entries = build_and_record(
        freak,
        root,
        source,
        ["--c", "--opt=2", "--lto=off", f"--target={native_target}"],
        env,
        log,
    )
    cross_off_flat = [arg for entry in cross_off_entries for arg in entry]
    assert f"--target={native_target}" in cross_off_flat, cross_off_entries
    assert not any(arg == "-flto" or arg.startswith("-flto=") for arg in cross_off_flat), cross_off_entries


def check_invalid_flags(
    freak: Path, root: Path, env: dict[str, str]
) -> None:
    source = root / "invalid-profile.fk"
    source.write_text('say "INVALID_MUST_NOT_RUN"\n', encoding="utf-8")
    invalid_builds = (
        ["--unknown"],
        ["--opt="],
        ["--opt=30"],
        ["--opt=4"],
        ["--opt=2", "--opt=3"],
        ["--c", "--llvm"],
        ["--lto=wat"],
        ["+03", "--opt=3"],
        ["+03", "--lto=off"],
        ["--target="],
        ["--target=x86_64;bad"],
        ["--c", "--unknown"],
        ["--llvm", "--unknown"],
        ["+03", "--target=x86_64-unknown-linux-gnu"],
        ["--lto", "--target=x86_64-unknown-linux-gnu"],
        ["--lto=full", "--target=x86_64-unknown-linux-gnu"],
    )
    for flags in invalid_builds:
        assert_invalid_preserves_artifacts(freak, root, source, list(flags), env)
    for command in ("check", "transpile"):
        for flags in (["+03"], ["--opt=3"], ["--lto"]):
            assert_invalid_preserves_artifacts(
                freak, root, source, list(flags), env, command=command
            )
    assert_invalid_preserves_artifacts(
        freak,
        root,
        source,
        ["+03", "--target=x86_64-unknown-linux-gnu"],
        env,
        command="run",
    )


def check_strict_transpile_compatibility(
    freak: Path, root: Path, env: dict[str, str]
) -> None:
    source = root / "strict-transpile.fk"
    source.write_text(
        "task main() -> int {\n"
        "    fixed pilot counter = 0\n"
        "    counter = counter + 1\n"
        "    give back counter\n"
        "}\n",
        encoding="utf-8",
    )
    generated = Path(str(source) + ".c")
    invocations = (
        ["transpile", str(source), "--strict-borrow", "--c"],
        [str(source), "--strict-borrow", "--c"],
    )
    for args in invocations:
        generated.write_bytes(b"stale generated C\n")
        code, output = invoke(freak, root, args, env)
        assert code != 0, output
        assert "only valid for build" not in output, output
        assert output.lower().count("fixed pilot cannot be modified") == 1, output
        assert "sworn to silence" not in output.lower(), output
        assert not generated.exists(), (args, output)


def check_unsupported_lto(
    freak: Path,
    root: Path,
    env: dict[str, str],
    log: Path,
) -> None:
    source = root / "unsupported-lto.fk"
    source.write_text('task main() { say "NO_LTO_FALLBACK"; }\n', encoding="utf-8")
    binary = binary_path(source)
    binary.write_bytes(b"stale executable\n")
    log.unlink(missing_ok=True)
    rejecting_env = env.copy()
    rejecting_env["FREAK_PROFILE_REJECT_LTO"] = "1"
    code, output = invoke(
        freak, root, ["build", str(source), "--c", "+03"], rejecting_env
    )
    assert code != 0, output
    assert "LTO BUILD FAILED" in output and "No non-LTO fallback was attempted" in output
    assert not binary.exists(), "a rejected valid rebuild must not leave the stale binary"
    compiles = compile_entries(log)
    assert len(compiles) == 1, compiles
    assert "-flto=thin" in compiles[0], compiles


def assert_run_cache(
    freak: Path,
    root: Path,
    source: Path,
    flags: list[str],
    env: dict[str, str],
    *,
    hit: bool,
) -> None:
    code, output = invoke(freak, root, ["run", str(source), "--c", *flags], env)
    assert code == 0 and "CACHE_PROFILE_OK" in output, output
    assert ("run cache hit" in output) is hit, output


def check_cache_separation(
    freak: Path, root: Path, env: dict[str, str]
) -> None:
    source = root / "profile-cache.fk"
    source.write_text('task main() { say "CACHE_PROFILE_OK"; }\n', encoding="utf-8")
    binary = binary_path(source)

    assert_run_cache(freak, root, source, [], env, hit=False)
    assert_run_cache(freak, root, source, [], env, hit=True)
    binary.write_bytes(binary.read_bytes() + b"\x00stale-tail")
    assert_run_cache(freak, root, source, [], env, hit=False)
    assert_run_cache(freak, root, source, ["--opt=3"], env, hit=False)
    assert_run_cache(freak, root, source, ["--opt=3"], env, hit=True)
    assert_run_cache(freak, root, source, ["--opt=3", "--lto"], env, hit=False)
    assert_run_cache(
        freak, root, source, ["--opt=3", "--lto=thin"], env, hit=True
    )
    assert_run_cache(freak, root, source, ["+03"], env, hit=False)
    assert_run_cache(freak, root, source, ["+03"], env, hit=True)
    assert_run_cache(freak, root, source, ["+03", "--lto=full"], env, hit=False)


def is_linker_name(name: str) -> bool:
    lower = name.lower()
    exact = {
        "ld",
        "ld.exe",
        "link",
        "link.exe",
        "ld.lld",
        "ld.lld.exe",
        "lld-link",
        "lld-link.exe",
        "ld64",
        "ld64.lld",
        "mold",
        "mold.exe",
        "ld.bfd",
        "ld.gold",
    }
    return lower in exact or lower.endswith("-ld") or lower.endswith("-ld.exe")


def clang_display_token(line: str) -> tuple[str, str] | None:
    """Decode one Clang display token and retain its immediate argument tail."""
    line = line.lstrip(" \t")
    if not line:
        return "", ""
    quoted = line.startswith('"')
    index = 1 if quoted else 0
    token: list[str] = []
    while index < len(line):
        ch = line[index]
        if quoted and ch == '"':
            if index + 1 < len(line) and line[index + 1] not in " \t":
                return None
            return "".join(token), line[index + 1:]
        if not quoted and ch in " \t":
            return "".join(token), line[index + 1:]
        if quoted and ch == "\\":
            index += 1
            if index >= len(line) or line[index] not in '\\"$':
                return None
            ch = line[index]
        elif not quoted and ch == '"':
            return None
        token.append(ch)
        index += 1
    if quoted:
        return None
    return "".join(token), ""


def linker_from_trace(output: str) -> Path:
    for raw_line in output.splitlines():
        executable = clang_display_token(raw_line)
        if executable is None:
            continue
        token, tail = executable
        argument = clang_display_token(tail)
        if argument is None or argument[0] in {"-cc1", "-cc1as"}:
            continue
        candidate = Path(token)
        if not is_linker_name(candidate.name):
            continue
        if sys.platform == "win32" and not candidate.exists():
            executable = Path(str(candidate) + ".exe")
            if executable.exists():
                candidate = executable
        assert candidate.is_file(), (candidate, output)
        # Preserve the driver's lexical alias: /usr/bin/ld may resolve to
        # x86_64-linux-gnu-ld.bfd, and LLVM multicall tools use argv[0].
        return candidate.absolute()
    raise AssertionError(f"Clang -### did not expose a linker command:\n{output}")


def trace_linker(
    real_clang: str,
    flags: list[str],
    *,
    linker_path: Path | None = None,
    original_dir: Path | None = None,
) -> Path:
    command = [real_clang]
    command.extend(["-###", "-x", "c", os.devnull, "-o", os.devnull, *flags])
    if linker_path is not None:
        command.extend(linker_override_arguments(linker_path))
    child_env = os.environ.copy()
    if original_dir is not None:
        child_env["PATH"] = str(original_dir) + os.pathsep + child_env.get("PATH", "")
    completed = subprocess.run(
        command,
        env=child_env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        check=False,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    return linker_from_trace(completed.stdout + completed.stderr)


def linker_override_arguments(path: Path) -> list[str]:
    # Generic ToolChain::GetLinkerPath preserves -fuse-ld's flavor while
    # --ld-path chooses the executable. MSVC's linker implementation bypasses
    # that helper: LLVM 20 GetProgramPath expects a basename, not an absolute
    # -fuse-ld path. Its -B directory scan precedes target-prefixed/PATH lookup.
    # link.exe bypasses the special "link" VS-discovery branch; lld-link keeps
    # the LLD-specific argument branch (Windows can_execute adds .exe).
    # Keep these arguments last in both discovery and the recording driver.
    msvc = sys.platform == "win32" and path.name.lower() in {"link.exe", "lld-link.exe"}
    if msvc:
        name = "lld-link" if path.name.lower() == "lld-link.exe" else "link.exe"
        return ["-B" + str(path.absolute().parent), "-fuse-ld=" + name]
    return ["--ld-path=" + str(path.absolute())]


def stage_msvc_linker_dependencies(actual: Path, destination: Path) -> None:
    # MSVC loads PDB helpers relative to link.exe; PATH alone is insufficient.
    # Preserve the matching PDB/object/runtime set from this exact tool bin,
    # including the PDB server, without copying compiler DLLs or walking SDKs.
    families = ("mspdb", "msobj", "vcruntime", "msvcp", "concrt")
    for companion in actual.parent.iterdir():
        name = companion.name.lower()
        wanted = name == "mspdbsrv.exe" or (
            name.endswith(".dll") and name.startswith(families)
        )
        if wanted and companion.is_file():
            shutil.copy2(companion, destination.parent / companion.name)


def controlled_linkers(root: Path, real_clang: str) -> dict[str, tuple[Path, Path]]:
    linker_dir = root / "driver-selected-linkers"
    linker_dir.mkdir()
    lto_linker = "-fuse-ld=ld" if sys.platform == "darwin" else "-fuse-ld=lld"
    scenarios = {
        "off": [],
        "thin": ["-flto=thin", lto_linker],
    }
    selected: dict[str, tuple[Path, Path]] = {}
    for name, flags in scenarios.items():
        actual = trace_linker(real_clang, flags)
        # Separate roles even when both use the same basename (Apple ld).
        role_dir = linker_dir / name
        role_dir.mkdir()
        destination = role_dir / actual.name
        if sys.platform == "win32":
            shutil.copy2(actual, destination)
            if actual.name.lower() == "link.exe":
                stage_msvc_linker_dependencies(actual, destination)
        else:
            # Do not relocate Xcode ld: its @rpath/libtapi dependency belongs
            # beside the original executable. The wrapper is the selected,
            # mutable cache identity but forwards every argument unchanged.
            destination.write_text(
                f'#!/bin/sh\nexec {shlex.quote(str(actual))} "$@"\n', encoding="utf-8"
            )
            destination.chmod(0o755)
        traced = trace_linker(real_clang, flags, linker_path=destination,
                              original_dir=actual.parent)
        assert traced == destination.absolute(), (
            "Clang ignored the controlled linker executable override",
            flags,
            traced,
            destination,
        )
        selected[name] = (destination, actual)
    return selected


def mutate_fake_linker(path: Path, marker: str) -> None:
    with path.open("ab") as stream:
        prefix = "" if sys.platform == "win32" else "# "
        stream.write(f"\n{prefix}FREAK-LINKER-{marker}\n".encode())


def linker_version_identity(path: Path, env: dict[str, str]) -> tuple[int, bytes, bytes]:
    completed = subprocess.run([str(path), "--version"], env=env,
                               capture_output=True, timeout=30, check=False)
    # Some native linkers report an unsupported-option error for --version.
    # Preserve that exact observable result too; byte mutation, not a changed
    # version response, must be what invalidates the warm cache below.
    return completed.returncode, completed.stdout, completed.stderr


def check_linker_identity_selection(
    freak: Path,
    root: Path,
    env: dict[str, str],
    log: Path,
    real_clang: str,
) -> None:
    source = root / "linker-cache.fk"
    source.write_text('task main() { say "CACHE_PROFILE_OK"; }\n', encoding="utf-8")
    programs = controlled_linkers(root, real_clang)
    scenarios = (([], "off"), (["--lto=thin"], "thin"))
    controlled_env = env.copy()
    controlled_env.pop("FREAK_PROFILE_FAKE_TARGET", None)
    for index, (flags, selected_role) in enumerate(scenarios):
        selected, original = programs[selected_role]
        controlled_env["FREAK_PROFILE_LINKER_OVERRIDE"] = json.dumps(linker_override_arguments(selected))
        controlled_env["FREAK_PROFILE_LINKER_ORIGIN"] = str(original.parent)
        # CLI fingerprints execute the selected linker directly for version
        # text too, outside the recording driver. Keep Windows companion DLLs
        # and tools reachable for both that path and real link invocations.
        controlled_env["PATH"] = str(original.parent) + os.pathsep + env.get("PATH", "")
        log.unlink(missing_ok=True)
        assert_run_cache(freak, root, source, flags, controlled_env, hit=False)
        assert_run_cache(freak, root, source, flags, controlled_env, hit=True)
        previous_bytes = selected.read_bytes()
        previous_version = linker_version_identity(selected, controlled_env)
        mutate_fake_linker(selected, f"selected-{index}")
        assert selected.read_bytes() != previous_bytes, "selected linker mutation was ineffective"
        assert linker_version_identity(selected, controlled_env) == previous_version, (
            "linker fixture mutation changed its version response instead of only its bytes", selected
        )
        assert_run_cache(freak, root, source, flags, controlled_env, hit=False)
        assert any("-###" in args for args in read_log(log)), read_log(log)


def clang_target(real_clang: str) -> str:
    completed = subprocess.run(
        [real_clang, "-dumpmachine"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        check=False,
    )
    target = completed.stdout.strip()
    assert completed.returncode == 0 and re.fullmatch(r"[A-Za-z0-9_.-]+", target), (
        completed.stdout + completed.stderr
    )
    return target


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("freak", type=Path)
    parser.add_argument("--clang", type=Path)
    args = parser.parse_args()

    repo = Path(__file__).resolve().parents[1]
    freak = args.freak.resolve()
    assert freak.is_file(), f"FREAK CLI not found: {freak}"
    check_static_contract(repo)

    with tempfile.TemporaryDirectory(prefix="freak-v3-build-profiles-") as tmp:
        root = Path(tmp)
        base_env = os.environ.copy()
        real_clang = (
            str(args.clang.resolve())
            if args.clang is not None
            else selected_clang(freak, root, base_env)
        )
        wrapper, log = write_recorder(root, real_clang)
        env = base_env.copy()
        env["FREAK_CLANG"] = str(wrapper)
        env["FREAK_PROFILE_REAL_CLANG"] = real_clang
        env["FREAK_PROFILE_CLANG_LOG"] = str(log)

        check_invalid_flags(freak, root, env)
        check_strict_transpile_compatibility(freak, root, env)
        check_real_profile_matrix(freak, root, env, log, clang_target(real_clang))
        check_unsupported_lto(freak, root, env, log)
        check_cache_separation(freak, root, env)
        check_linker_identity_selection(freak, root, env, log, real_clang)

    print("v3_build_profiles: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
