#!/usr/bin/env python3
"""`freak build|run|check --v4`: the native CLI route through the bundled V4.

Runs an installed `freak` whose V4 bundle (v4/freak-v4 and its engine) is
found through FREAK_HOME, the way release archives lay it out. Checks that
-o, --opt=N, --target=TRIPLE, --emit-llvm, -g and --bootstrap-root reach V4,
that a hangar.toml project builds its declared entry and `freak test --v4`
builds and runs each test with V4,
that V4 diagnostics render as path:line:col with the source line and carets
(exact text), that strict root scope stays the default (bible 17.4), and
that V3-only flags are refused by name.

tests/v3_v4_bootstrap_ci.py calls verify() on the unlocked development
bundle it builds; standalone use:

    FREAK_HOME=/install/root python tests/v4_cli_route.py --cli /install/root/freak --work NEW_DIR
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys

# The four native freak_target triples (src/compiler/v4/crates/freak_target).
# Literal on purpose: the test pins the CLI contract, not the crate's list.
NATIVE_TRIPLES = (
    "x86_64-unknown-linux-gnu",
    "aarch64-unknown-linux-gnu",
    "aarch64-apple-darwin",
    "x86_64-w64-windows-gnu",
)

PROGRAM = """task main() -> int {
    say "V4_ROUTE_OK"
    give back 3
}
"""

# The type error sits on line 10 so the rendered gutter is two columns wide.
BROKEN = "".join(f"-- route fixture line {n}\n" for n in range(1, 8)) + """task main() -> void {
    say "unreached"
\tpilot x: int = "nope"
    say word_from_int(x)
}
"""

BROKEN_RENDERED = """error: local declaration type mismatch
  --> broken.fk:10:2
   |
10 | \tpilot x: int = "nope"
   | \t^^^^^^^^^^^^^^^^^^^^^ x expects int but got word

FREAK V4 preview: 1 error after the mir stage; no program was produced
"""

SCRIPT = """pilot greeting = "V3_SCRIPT_OK"
say greeting
"""

SCRIPT_RENDERED = """error: root pilot needs bootstrap mode
 --> script.fk:1:1
  |
1 | pilot greeting = "V3_SCRIPT_OK"
  | ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ strict root scope allows declarations and fixed pilot constants only (bible 17.4); use fixed pilot, or build this file with bootstrap mode

error: unexpected token at top level
 --> script.fk:2:1
  |
2 | say greeting
  | ^^^^^^^^^^^^ say

note: V4 builds use the strict root scope (bible 17.4): only declarations and fixed pilot constants sit at top level.
      A V3-style script runs root statements; move them into task main(), or pass --bootstrap-root to run them in source order.

FREAK V4 preview: 2 errors after the parse stage; no program was produced
"""


# A hangar.toml project: `freak build|run|check --v4` with no source builds the
# declared entry; `freak test --v4` builds every tests/*_test.fk with V4.
PROJECT_MANIFEST = """[project]
name = "v4-route-project"
version = "0.1.0"
kind = "app"
entry = "src/main.fk"
"""

PROJECT_TESTS = {
    "adds_test.fk": """task main() -> int {
    pilot total = 2 + 3
    if total != 5 { give back 1 }
    say "ADDS_OK"
    give back 0
}
""",
    "exit_test.fk": """task main() -> int {
    say "EXIT_SEEN"
    give back 4
}
""",
    "typo_test.fk": """task main() -> int {
    pilot x: int = "nope"
    give back x
}
""",
}


def text(data: bytes) -> str:
    return data.decode("utf-8").replace("\r\n", "\n")


def verify(cli: Path, env: dict[str, str], work: Path, clang: str) -> dict:
    work.mkdir(parents=True, exist_ok=False)
    suffix = ".exe" if os.name == "nt" else ""
    (work / "ok.fk").write_text(PROGRAM, encoding="utf-8")
    (work / "broken.fk").write_text(BROKEN, encoding="utf-8")
    (work / "script.fk").write_text(SCRIPT, encoding="utf-8")
    # Record the Clang argv the launcher uses, then run the real Clang.
    record = work / "clang-argv.log"
    wrapper = work / "clang-wrapper.sh"
    wrapper.write_text(
        f'#!/bin/sh\nprintf "%s\\n" "$*" >> "{record}"\n'
        'if [ "$1" != "--version" ]; then printf "%s\\n" "V4_CLANG_STDERR" >&2; fi\n'
        # One Clang rarely has every sysroot: the Windows target may have its own.
        + (f'for argument in "$@"; do [ "$argument" != "--target={WINDOWS_TRIPLE}" ] || exec "{windows_clang(clang)}" "$@"; done\n'
           if windows_clang(clang) != clang else "")
        + f'exec "{clang}" "$@"\n',
        encoding="utf-8",
    )
    wrapper.chmod(wrapper.stat().st_mode | stat.S_IXUSR)
    env = {**env, "FREAK_CLANG": str(wrapper), "NO_COLOR": "1"}
    checks: list[str] = []

    def freak(*args: str, expect: int = 0) -> subprocess.CompletedProcess[bytes]:
        result = subprocess.run([str(cli), *args], cwd=work, env=env, capture_output=True, timeout=600)
        assert result.returncode == expect, (args, result.returncode, text(result.stdout)[-3000:], text(result.stderr)[-3000:])
        return result

    def links() -> list[str]:
        lines = [line for line in record.read_text(encoding="utf-8").splitlines() if line != "--version"]
        record.unlink()
        return lines

    # build: default output beside the source, default -O2 like V3 `freak build`.
    freak("build", "ok.fk", "--v4")
    binary = work / ("ok" + suffix)
    ran = subprocess.run([str(binary)], cwd=work, capture_output=True, timeout=60)
    assert ran.returncode == 3 and text(ran.stdout) == "V4_ROUTE_OK\n", ran
    argv = links()
    assert [line.split()[0] for line in argv] == ["-O2"]
    # The default profile links the packaged runtime objects bootstrap-v4
    # compiled (eight, one per runtime source) and compiles no C.
    objects = [token for token in argv[0].split() if token.endswith(".o")]
    assert len(objects) == 8 and all("/runtime/objects/" in token for token in objects), argv
    assert not [token for token in argv[0].split() if token.endswith(".c")], argv
    checks.append("build --v4: default output, -O2, packaged runtime objects (no C compile), program runs")

    # -o (relative to the working directory) and --opt=N reach the link.
    (work / "out").mkdir()
    freak("build", "--v4", "ok.fk", "-o", "out/fast" + suffix, "--opt=3")
    ran = subprocess.run([str(work / "out" / ("fast" + suffix))], capture_output=True, timeout=60)
    assert ran.returncode == 3 and text(ran.stdout) == "V4_ROUTE_OK\n", ran
    argv = links()
    assert [line.split()[0] for line in argv] == ["-O3"]
    # Any other profile compiles the eight runtime sources with its own flags.
    assert len([token for token in argv[0].split() if token.endswith(".c")]) == 8, argv
    assert not [token for token in argv[0].split() if token.endswith(".o")], argv
    checks.append("-o relative path and --opt=3 reach Clang (runtime sources compiled at -O3)")

    # run: exit status and stdout are the program's; arguments after -- are not flags.
    result = freak("run", "ok.fk", "--v4", "--O1", "--", "--lto", expect=3)
    assert text(result.stdout) == "V4_ROUTE_OK\n", result
    assert "V4_CLANG_STDERR" in text(result.stderr).splitlines(), result
    assert [line.split()[0] for line in links()] == ["-O1"]
    checks.append("run --v4: program stdout and exit status, -- ends flags")

    # The V3 optimization profile flags: --lto/--tlto (thin), --flto (full),
    # --lto=MODE, +03 (-O3 with thin LTO) and --size-sections reach Clang as
    # V3 passes them (LTO links with LLD, or Apple's ld on Darwin).
    lto_linker = "-fuse-ld=ld" if sys.platform == "darwin" else "-fuse-ld=lld"
    profiles = [
        (("--lto",), ["-O2", "-flto=thin", lto_linker]),
        (("--flto", "--opt=1"), ["-O1", "-flto", lto_linker]),
        (("--lto=full",), ["-O2", "-flto", lto_linker]),
        (("+03",), ["-O3", "-flto=thin", lto_linker]),
        (("--lto=off", "--O3"), ["-O3"]),
    ]
    if sys.platform.startswith("linux"):
        profiles.append((("--size-sections",), ["-O2", "-ffunction-sections", "-fdata-sections", "-Wl,--gc-sections"]))
    link_flags = ("-flto", "-flto=thin", "-fuse-ld=ld", "-fuse-ld=lld", "-ffunction-sections", "-fdata-sections", "-Wl,--gc-sections")
    for flags, expected in profiles:
        freak("build", "ok.fk", "--v4", *flags, "-o", "profile" + suffix)
        ran = subprocess.run([str(work / ("profile" + suffix))], capture_output=True, timeout=60)
        assert ran.returncode == 3 and text(ran.stdout) == "V4_ROUTE_OK\n", (flags, ran)
        argv = links()
        assert len(argv) == 1, (flags, argv)
        seen = [token for token in argv[0].split() if token.startswith("-O") or token in link_flags]
        assert seen == expected, (flags, seen)
    checks.append(f"{len(profiles)} V3 optimization profiles (--lto, --flto, --lto=MODE, +03, --size-sections) reach Clang; each program runs")

    # -g: DWARF line tables (V3.5's LB10) in the module, Clang -g on the link.
    freak("build", "ok.fk", "--v4", "--emit-llvm", "-g", "-o", "debug.ll")
    debug_module = (work / "debug.ll").read_text(encoding="utf-8")
    assert "emissionKind: LineTablesOnly" in debug_module and ", !dbg !" in debug_module, debug_module[-2000:]
    freak("build", "ok.fk", "--v4", "-g", "-o", "debug" + suffix)
    ran = subprocess.run([str(work / ("debug" + suffix))], capture_output=True, timeout=60)
    assert ran.returncode == 3 and text(ran.stdout) == "V4_ROUTE_OK\n", ran
    argv = links()
    assert len(argv) == 1 and "-g" in argv[0].split(), argv
    # ok.fk is a relative path: the tables also carry the directory it starts
    # from, or a debugger opened elsewhere cannot find the source.
    files = re.findall(r'!DIFile\(filename: "ok\.fk", directory: "([^"]*)"\)', debug_module)
    recorded = [name.replace("\\5C", "\\") for name in files]
    assert recorded and all(os.path.isabs(name) and os.path.samefile(name, work) for name in recorded), files
    if sys.platform == "darwin":
        # The program is linked in a staging directory; its .dSYM must follow
        # it, replace an older one and describe this very program (same UUID).
        bundle = work / "debug.dSYM" / "Contents"
        (work / "ok.fk").write_text(PROGRAM + "\n", encoding="utf-8")
        freak("build", "ok.fk", "--v4", "-g", "-o", "debug")
        links()
        (work / "ok.fk").write_text(PROGRAM, encoding="utf-8")
        tables = bundle / "Resources" / "DWARF" / "debug"
        assert (bundle / "Info.plist").is_file() and tables.is_file(), sorted(work.rglob("*.dSYM/**/*"))
        uuids = [re.findall(r"UUID: (\S+)", text(subprocess.run(
            ["xcrun", "dwarfdump", "--uuid", str(path)], capture_output=True, timeout=60).stdout))
            for path in (work / "debug", tables)]
        assert uuids[0] and uuids[0] == uuids[1], uuids
        lines = text(subprocess.run(["xcrun", "dwarfdump", "--debug-line", str(tables)], capture_output=True, timeout=60).stdout)
        assert '"ok.fk"' in lines, lines[-2000:]
        checks.append("-g on Darwin: the .dSYM is published beside the program and matches its UUID")
    checks.append("-g: line tables in the emitted module and Clang -g on the link; the program runs")

    # check: frontend only, no output written.
    result = freak("check", "ok.fk", "--v4")
    assert text(result.stdout) == "FREAK V4 preview: checked ok.fk\n", result
    checks.append("check --v4")

    # --emit-llvm: default .ll name, then one module per native target triple
    # (and the linux-arm64 alias), each compiled to an object by Clang.
    freak("build", "ok.fk", "--v4", "--emit-llvm")
    assert (work / "ok.ll").read_text(encoding="utf-8").startswith('target triple = "')
    # Without -g the module carries no debug metadata.
    assert "!dbg" not in (work / "ok.ll").read_text(encoding="utf-8")
    for triple in (*NATIVE_TRIPLES, "linux-arm64"):
        module = work / f"cross-{triple}.ll"
        freak("build", "ok.fk", "--v4", "--emit-llvm", f"--target={triple}", "-o", module.name)
        canonical = "aarch64-unknown-linux-gnu" if triple == "linux-arm64" else triple
        assert module.read_text(encoding="utf-8").startswith(f'target triple = "{canonical}"\n'), triple
        compiled = subprocess.run([clang, f"--target={canonical}", "-w", "-c", "-x", "ir", str(module),
                                   "-o", str(module.with_suffix(".o"))], capture_output=True, timeout=120)
        assert compiled.returncode == 0 and (module.with_suffix(".o")).stat().st_size > 0, (triple, compiled.stderr)
    checks.append(f"--emit-llvm --target for {len(NATIVE_TRIPLES)} triples plus an alias; Clang compiles each module")

    # Diagnostics: exact rendering, nonzero exit, and no program published.
    result = freak("build", "broken.fk", "--v4", expect=1)
    assert text(result.stdout) == BROKEN_RENDERED, text(result.stdout)
    assert not (work / ("broken" + suffix)).exists()
    checks.append("rendered type diagnostic (exact text, tab-aligned caret, two-digit gutter)")

    # Root scope: strict by default (bible 17.4); --bootstrap-root opts in.
    result = freak("build", "script.fk", "--v4", expect=1)
    assert text(result.stdout) == SCRIPT_RENDERED, text(result.stdout)
    result = freak("run", "script.fk", "--v4", "--bootstrap-root")
    assert text(result.stdout) == "V3_SCRIPT_OK\n", result
    links()
    checks.append("strict root scope by default with a fix-it note; --bootstrap-root runs the V3 script")

    # Projects: no source builds the hangar.toml entry, as V3 does.
    project = work / "project"
    (project / "src").mkdir(parents=True)
    (project / "tests").mkdir()
    (project / "hangar.toml").write_text(PROJECT_MANIFEST, encoding="utf-8")
    (project / "src" / "main.fk").write_text(PROGRAM.replace("V4_ROUTE_OK", "V4_PROJECT_OK"), encoding="utf-8")
    for name, body in PROJECT_TESTS.items():
        (project / "tests" / name).write_text(body, encoding="utf-8")

    def project_freak(*args: str, expect: int = 0, cwd: Path = project) -> subprocess.CompletedProcess[bytes]:
        result = subprocess.run([str(cli), *args], cwd=cwd, env=env, capture_output=True, timeout=900)
        assert result.returncode == expect, (args, result.returncode, text(result.stdout)[-3000:], text(result.stderr)[-3000:])
        return result

    project_freak("build", "--v4")
    ran = subprocess.run([str(project / "src" / ("main" + suffix))], capture_output=True, timeout=60)
    assert ran.returncode == 3 and text(ran.stdout) == "V4_PROJECT_OK\n", ran
    assert [line.split()[0] for line in links()] == ["-O2"]
    result = project_freak("run", "--v4", expect=3, cwd=project / "src")
    assert text(result.stdout) == "V4_PROJECT_OK\n", result
    links()
    result = project_freak("check", "--v4", f"--manifest-path={project / 'hangar.toml'}", cwd=work)
    assert text(result.stdout) == f"FREAK V4 preview: checked {project.resolve() / 'src' / 'main.fk'}\n", text(result.stdout)
    checks.append("project build/run/check --v4 use the hangar.toml entry (from a subdirectory and with --manifest-path)")

    # freak test --v4: each test is built by `freak build SOURCE --v4` and run;
    # a nonzero exit fails the test and a V4 diagnostic fails its build.
    result = project_freak("test", "--v4", expect=1)
    report = text(result.stdout)
    assert "TEST adds_test [tests/adds_test.fk]: passed" in report and "ADDS_OK" in report, report
    assert "TEST exit_test [tests/exit_test.fk]: failed" in report and ", exit 4" in report, report
    assert "TEST typo_test [tests/typo_test.fk]: build_failed" in report, report
    assert "error: local declaration type mismatch" in report and "typo_test.fk:2:5" in report, report
    assert "1 passed, 2 failed (3 tests)" in report, report
    assert len(links()) == 2  # two test programs linked; the typo never reached Clang
    result = project_freak("test", "--v4", "--json", expect=1)
    summary = json.loads(text(result.stdout).replace("\n", ""))
    assert summary["summary"] == {"total": 3, "passed": 1, "failed": 2}, summary
    assert [case["status"] for case in summary["cases"]] == ["passed", "failed", "build_failed"], summary
    links()
    checks.append("freak test --v4: passed, failed (exit 4) and build_failed (rendered V4 diagnostic); --json summary")

    # Its child builds check the sources against the prepared graph snapshot,
    # as the C and LLVM test builds do: an edit since preparation fails.
    snapshots = sorted((project / ".freak" / "graphs").rglob("*"), key=lambda path: path.stat().st_mtime)
    snapshot = [path for path in snapshots if path.is_file()][-1]
    child = ("build", "tests/adds_test.fk", "--v4", f"--graph-snapshot={snapshot}", "-o", "snapshot_child" + suffix)
    project_freak(*child)
    links()
    main_source = project / "src" / "main.fk"
    original = main_source.read_bytes()
    main_source.write_bytes(original + b"\n")
    result = project_freak(*child, expect=1)
    assert "package graph snapshot check failed" in text(result.stdout), text(result.stdout)
    main_source.write_bytes(original)
    # A custom-named manifest with no hangar.toml enclosing the project: the
    # children verify the snapshot against the selected manifest.
    (project / "hangar.toml").rename(project / "custom.toml")
    result = project_freak("test", "--v4", "--manifest-path=custom.toml", expect=1)
    assert "1 passed, 2 failed (3 tests)" in text(result.stdout), text(result.stdout)
    links()
    (project / "custom.toml").rename(project / "hangar.toml")
    checks.append("freak test --v4 child builds verify the prepared graph snapshot (also for a custom-named manifest)")

    # Package dependencies are not loaded by V4 builds yet: refused by name.
    (project / "hangar.toml").write_text(PROJECT_MANIFEST + '\n[dependencies]\nmuvluv = { path = "../muvluv" }\n', encoding="utf-8")
    result = project_freak("build", "--v4", expect=1)
    assert "declares 1 package dependencies; Hangar packages are not loaded by V4 builds yet" in text(result.stdout), text(result.stdout)
    # freak test --v4 refuses before graph preparation: the dependency does
    # not even exist, and neither hangar.lock nor .freak/ change.
    def package_state() -> list[tuple[str, bytes]]:
        paths = [project / "hangar.lock", *sorted((project / ".freak").rglob("*"))]
        return [(str(path), path.read_bytes() if path.is_file() else b"") for path in paths if path.exists()]
    before = package_state()
    result = project_freak("test", "--v4", expect=1)
    assert "Test error: this project declares package dependencies; Hangar packages are not loaded by V4 builds yet" in text(result.stdout), text(result.stdout)
    assert package_state() == before, (before, package_state())
    (project / "hangar.toml").write_text(PROJECT_MANIFEST, encoding="utf-8")
    checks.append("projects with package dependencies are refused by name")

    # Named refusals: nothing V3-only is silently ignored on the V4 route.
    refusals = (
        (("build", "ok.fk", "--v4", "--strict-borrow"), "--strict-borrow is not available with --v4 yet"),
        (("build", "ok.fk", "--v4", "--c"), "--c is not available with --v4 yet"),
        (("build", "ok.fk", "--v4", "--emit-llvm", "--opt=2"), "--emit-llvm writes the unoptimized V4 module"),
        (("build", "ok.fk", "--v4", "--emit-llvm", "--lto"), "--emit-llvm writes the unoptimized V4 module"),
        (("build", "ok.fk", "--v4", "+03", "--opt=2"), "+03 cannot be combined with --opt"),
        (("build", "ok.fk", "--v4", "+03", "--lto=off"), "+03 cannot disable LTO"),
        (("build", "ok.fk", "--v4", "--lto=fast"), "--lto must be thin, full, or off"),
        (("build", "ok.fk", "--v4", "--lto", "--target=x86_64-w64-windows-gnu"), "LTO is not supported with --target; use --lto=off"),
        (("build", "ok.fk", "--v4", "--size-sections", "--lto"), "--size-sections requires"),
        (("check", "ok.fk", "--v4", "--lto"), "--lto is only valid for build and run"),
        (("check", "ok.fk", "--v4", "-g"), "-g is only valid for build and run"),
        (("run", "ok.fk", "--v4", "--emit-llvm"), "--emit-llvm is only valid for freak build --v4"),
        (("run", "ok.fk", "--v4", "--target=x86_64-w64-windows-gnu"), "freak run --v4 executes host programs only"),
        (("check", "ok.fk", "--v4", "-o", "x"), "--output is only valid for build and run"),
        (("build", "--v4"), "needs a source file or a project entry: no enclosing project manifest"),
        (("build", "ok.fk", "--v4", "--manifest-path=hangar.toml"), "pass a source file or a manifest, not both"),
    )
    for args, message in refusals:
        result = freak(*args, expect=1)
        assert message in text(result.stdout), (args, text(result.stdout))
    checks.append(f"{len(refusals)} named refusals")
    checks.append(cross_links(freak, links, work, clang, Path(env["FREAK_HOME"]) / "v4" / "runtime"))
    return {"status": "pass", "checks": checks}


# Executable header for each native triple: magic bytes, then a check of the
# machine field. ELF e_machine sits at offset 18 (EM_X86_64 62, EM_AARCH64
# 183); PE starts with "MZ"; a 64-bit arm64 Mach-O is 0xfeedfacf, CPU_TYPE_ARM64.
def binary_matches(triple: str, data: bytes) -> bool:
    if triple.endswith("-linux-gnu"):
        machine = {"x86_64": 62, "aarch64": 183}[triple.split("-")[0]]
        return data[:4] == b"\x7fELF" and int.from_bytes(data[18:20], "little") == machine
    if triple.endswith("-windows-gnu"):
        return data[:2] == b"MZ"
    return data[:4] == bytes.fromhex("cffaedfe") and int.from_bytes(data[4:8], "little") == 0x0100000C


# User-mode emulators for running a cross-linked Linux program on another
# Linux architecture, with the cross sysroot Debian/Ubuntu install for it.
# Comma-separated triples a CI job provisions (cross toolchain + qemu);
# cross_links must link and run each of them.
REQUIRED_CROSS_ENV = "FREAK_V4_REQUIRED_CROSS_TARGETS"

# An LLVM-MinGW Clang, whose sysroot has the UCRT the runtime needs (Debian's
# MinGW has msvcrt). A user selects it the same way, with FREAK_CLANG. When it
# is set the Windows link is required too; running it is the Windows lane's.
WINDOWS_TRIPLE = "x86_64-w64-windows-gnu"
WINDOWS_CLANG_ENV = "FREAK_V4_WINDOWS_CROSS_CLANG"


def windows_clang(clang: str) -> str:
    return os.environ.get(WINDOWS_CLANG_ENV) or clang

LINUX_EMULATORS = {
    "aarch64-unknown-linux-gnu": ("qemu-aarch64", "/usr/aarch64-linux-gnu"),
    "x86_64-unknown-linux-gnu": ("qemu-x86_64", "/usr/x86_64-linux-gnu"),
}


def cross_links(freak, links, work: Path, clang: str, runtime: Path) -> str:
    """`freak build --v4 --target=T` links natively for every triple whose
    toolchain the selected Clang has, exactly as V3 `freak build --target`
    does. The probe decides whether one is installed: the bundled runtime's
    C sources must compile for T (Windows needs a UCRT C library) and a C
    program must link for T. With one, V4 must link a program for T (checked
    by its header) and, where an emulator exists, run it; without one, V4
    must fail with Clang's report and publish nothing."""
    probe = work / "cross-probe.c"
    probe.write_text("int main(void) { return 0; }\n", encoding="utf-8")
    runtime_sources = sorted(str(path) for path in runtime.glob("*.c"))
    assert runtime_sources, runtime
    host = (work / "ok.ll").read_text(encoding="utf-8").split('"')[1]
    linked: list[str] = []
    executed: list[str] = []
    missing: list[str] = []
    for triple in NATIVE_TRIPLES:
        suffix = ".exe" if triple.endswith("-windows-gnu") else ""
        output = work / f"cross-{triple}{suffix}"
        cc = windows_clang(clang) if triple == WINDOWS_TRIPLE else clang
        available = subprocess.run([cc, f"--target={triple}", "-w", "-fsyntax-only", "-I", str(runtime), *runtime_sources],
                                   capture_output=True, timeout=300).returncode == 0
        available = available and subprocess.run([cc, f"--target={triple}", "-w", str(probe), "-o", str(work / f"probe-{triple}{suffix}")],
                                                  capture_output=True, timeout=120).returncode == 0
        if not available:
            result = freak("build", "ok.fk", "--v4", f"--target={triple}", "-o", output.name, expect=1)
            assert "native Clang compile/link failed" in text(result.stdout), (triple, text(result.stdout))
            assert not output.exists(), triple
            links()
            missing.append(triple)
            continue
        freak("build", "ok.fk", "--v4", f"--target={triple}", "-o", output.name)
        argv = links()
        assert len(argv) == 1 and f"--target={triple}" in argv[0].split(), (triple, argv)
        assert ("-lws2_32" in argv[0].split()) == triple.endswith("-windows-gnu"), (triple, argv)
        assert binary_matches(triple, output.read_bytes()), triple
        if suffix != (".exe" if os.name == "nt" else ""):
            # Without -o the program is named for its target, not the host.
            default = work / f"ok{suffix}"
            default.unlink(missing_ok=True)
            freak("build", "ok.fk", "--v4", f"--target={triple}")
            links()
            assert default.is_file() and binary_matches(triple, default.read_bytes()), (triple, default)
            default.unlink()
        linked.append(triple)
        runner: list[str] = []
        if triple == host:
            runner = [str(output)]
        elif triple in LINUX_EMULATORS and host.endswith("-linux-gnu"):
            emulator, sysroot = LINUX_EMULATORS[triple]
            if shutil.which(emulator) and Path(sysroot).is_dir():
                runner = [emulator, "-L", sysroot, str(output)]
        if runner:
            ran = subprocess.run(runner, capture_output=True, timeout=120)
            assert ran.returncode == 3 and text(ran.stdout) == "V4_ROUTE_OK\n", (triple, ran)
            executed.append(triple)
    assert host in linked and host in executed, (host, linked, executed)
    # CI jobs that install a cross toolchain and qemu name those triples in
    # REQUIRED_CROSS_ENV, so a broken install fails instead of silently
    # dropping that target's coverage. Other triples stay optional.
    for triple in filter(None, os.environ.get(REQUIRED_CROSS_ENV, "").split(",")):
        assert triple in NATIVE_TRIPLES, (REQUIRED_CROSS_ENV, triple)
        assert triple in linked and triple in executed, (REQUIRED_CROSS_ENV, triple, linked, executed)
    if os.environ.get(WINDOWS_CLANG_ENV):
        assert WINDOWS_TRIPLE in linked, (WINDOWS_CLANG_ENV, linked)
    return (f"--target native links: linked {', '.join(linked)}; ran {', '.join(executed)}"
            + (f"; no toolchain (named Clang failure) for {', '.join(missing)}" if missing else ""))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--cli", type=Path, required=True, help="installed freak with a v4/ bundle under FREAK_HOME")
    parser.add_argument("--work", type=Path, required=True, help="new directory for fixtures and outputs")
    parser.add_argument("--clang", default="clang")
    args = parser.parse_args()
    if os.name == "nt":
        print("v4_cli_route: POSIX only (the Clang argv recorder is a shell script)")
        return 0
    clang = shutil.which(args.clang) or args.clang
    report = verify(args.cli.resolve(strict=True), dict(os.environ), args.work.resolve(), clang)
    for check in report["checks"]:
        print("ok  " + check)
    print(f"v4_cli_route: {len(report['checks'])} checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
