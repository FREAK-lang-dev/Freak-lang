"""Differential gate for the in-process LLVM route (backend delivery lane, B2).

Every native example is compiled once by V4 to its LLVM text module for the
host. Then, at each optimisation level, the module becomes an object two
ways:

- text route: Clang compiles the .ll (`clang -O<n> -c`), as V4 builds today;
- in-process route: the bridge parses the same .ll, runs default<O<n>> and
  emits the object through its target machine (llvm_bridge/
  freak_lb_text_driver.c, no Clang).

Both objects are linked against the same runtime objects and run with no
arguments and empty stdin. The gate requires the same exit status, stdout
and stderr from both. A program codegen refuses for the host has no module
and is listed, not failed. A program whose text route does not link (it
needs C the gate does not have) is listed too, unless the in-process route
links it, which would be a difference.

The runtime is compiled once, at -O2 as build_v4.py links it, so the two
routes differ only in how the module became an object.

With --sanitize the same comparison runs under AddressSanitizer and
UndefinedBehaviorSanitizer: every function the module defines is marked
sanitize_address (codegen emits no sanitizer attributes, and both Clang and
the bridge instrument only marked functions), Clang compiles it with
-fsanitize=address and the bridge runs AddressSanitizer's pass after its
pipeline, the runtime is built with -fsanitize=address,undefined, and a
sanitizer report from either program is a failure, not only a difference.
UndefinedBehaviorSanitizer is a Clang front-end check, so it covers the
runtime's C, not the module.

With --lld the in-process route also links in process: its objects go to
LLD through the bridge's C++ shim (freak_lb_link_driver, B3) with the
arguments Clang would pass its linker (`clang -###`, so the same C runtime
start files and libraries), instead of to the system linker through Clang.
The text route still links through Clang, so each program is compared
across both the object and the link.

--own-link (with --lld; Linux glibc, macOS arm64) drops `clang -###` too:
the link arguments come from freak's own plan (link_plan.py: on Linux the
system glibc's start files and libraries with compiler-rt's crtbegin/crtend
and builtins from the pinned LLVM; on macOS the SDK's libSystem with
compiler-rt's libclang_rt.osx.a), so no Clang driver takes part in the
in-process route's link.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import threading
import time

import build_llvm_bridge
import build_v4
import link_plan
import check_v4 as checks
import llvm_module_gate
from freakc.v4_native_runtime import SOURCE_NAMES

V4_ROOT = Path(__file__).resolve().parents[1]
WORK = checks.RUNTIME_BUILD_ROOT / "llvm_inprocess_gate"
# Sanitized runs (--sanitize). Frame pointers keep reports readable; leaks
# count, since V4 frees what it allocates; the first UB report ends the run.
# Linux only: the bridge's AddressSanitizer pass is the pinned LLVM's, and
# its instrumentation must match the ASan runtime Clang links. Upstream
# runtimes (Linux) accept it; Apple's clang ships its own ASan ABI (no
# __asan_version_mismatch_check_v8), so macOS runs the plain comparison only.
SANITIZE_COMPILE = ("-fsanitize=address,undefined", "-fno-omit-frame-pointer")
SANITIZE_LINK = ("-fsanitize=address,undefined",)
SANITIZE_ENV = {
    "ASAN_OPTIONS": "detect_leaks=1:abort_on_error=0",
    "UBSAN_OPTIONS": "halt_on_error=1:print_stacktrace=1",
}
SANITIZER_REPORTS = ("ERROR: AddressSanitizer", "ERROR: LeakSanitizer", "runtime error:")


class Mode:
    """Plain or sanitized; set once by main before any comparison."""
    sanitize = False
    work = WORK
    # The LLD link driver when --lld links the in-process route in process.
    lld: Path | None = None
    # --own-link: the in-process route's link arguments come from freak's
    # own plan (link_plan.py) instead of `clang -###`; the LLVM root holding
    # the compiler-rt pieces that plan links.
    own_link_root: Path | None = None
    # --build-driver: freak_lb_build makes each in-process program in one
    # step (module object in process, LLD with freak's own plan in C).
    build_driver: Path | None = None


def sanitized_module(module: str) -> str:
    """The module with sanitize_address on every function it defines.

    Codegen ends each define line with its function attributes and " {"
    (no personality, section or !dbg there), so the attribute goes in
    front of the brace."""
    lines = module.split("\n")
    for index, line in enumerate(lines):
        if line.startswith("define "):
            if not line.endswith(" {"):
                raise RuntimeError(f"define line does not end with its body brace: {line!r}")
            lines[index] = line[:-2] + " sanitize_address {"
    return "\n".join(lines)
# The levels the release builds with (O0 debug, O2 default, O3 --opt=3).
DEFAULT_LEVELS = ("0", "2", "3")
# An example that calls C helpers keeps them next to it as <stem>_helpers.c.
HELPERS_SUFFIX = "_helpers.c"
# The C ABI examples' helpers live in check_v4 (it also compares their
# signatures with Clang's), so the gate takes the same text from there.
EMBEDDED_HELPERS = {
    "c_abi_native.fk": checks.NATIVE_C_ABI_HELPERS,
    "c_widths_native.fk": checks.NATIVE_C_WIDTHS_HELPERS,
}
# Budgets per step. Every example runs in well under a second; the limits
# only stop a miscompiled program that loops or allocates without end.
RUN_TIMEOUT_SECONDS = 60
RUN_MEMORY_LIMIT_MB = 1024
OBJECT_TIMEOUT_SECONDS = 300
OBJECT_MEMORY_LIMIT_MB = 2048


def toolchain_triple(clang: str, triple: str) -> str:
    """The triple both routes compile for, so their objects link with the
    host Clang. V4 targets x86_64-w64-windows-gnu on Windows, but LLVM's
    Windows Clang links MSVC-style (no MinGW `__main`), and `freak build`
    there hands Clang the module, which overrides its triple
    (build_v4.native_link_command). The gate does the same explicitly: the
    two triples share one data layout. Elsewhere the V4 triple is used."""
    if not triple.endswith("-windows-gnu"):
        return triple
    native = subprocess.run([clang, "-print-target-triple"], capture_output=True, text=True, check=False).stdout.strip()
    return native if native.endswith("-windows-msvc") else triple


def exe_name(stem: str) -> str:
    return stem + (".exe" if sys.platform == "win32" else "")


def runtime_objects(clang: str) -> list[Path]:
    """The V4 runtime as objects, built once at -O2 for both routes."""
    extra = SANITIZE_COMPILE if Mode.sanitize else ()
    return build_v4.native_runtime_objects(clang, opt=2, extra_cflags=extra)


def check_sanitizer_link(clang: str) -> None:
    """Fail early, and say why, when Clang cannot link sanitized programs
    (on Debian and Ubuntu the runtimes are libclang-rt-<major>-dev); else
    every program would only be "not linked"."""
    out = Mode.work / "sanitizer-probe"
    out.mkdir(parents=True, exist_ok=True)
    source = out / "probe.c"
    source.write_text("int main(void) { return 0; }\n", encoding="utf-8")
    linked = checks.run_with_heartbeat(
        [clang, *SANITIZE_COMPILE, str(source), "-o", str(out / exe_name("probe"))],
        label="sanitizer link probe", timeout_seconds=OBJECT_TIMEOUT_SECONDS, memory_limit_mb=OBJECT_MEMORY_LIMIT_MB,
    )
    if linked.returncode != 0:
        raise RuntimeError(f"Clang cannot link a sanitized program (are the sanitizer runtimes installed?):\n"
                           f"{linked.stderr[-2000:]}")


def link(clang: str, objects: list[Path], output: Path) -> subprocess.CompletedProcess[str]:
    return checks.run_with_heartbeat(
        [clang, "-w", *(SANITIZE_LINK if Mode.sanitize else ()), *(str(path) for path in objects), "-o", str(output),
         *checks.runtime_platform_final_link_args()],
        label=f"V4 link {output.name}", timeout_seconds=OBJECT_TIMEOUT_SECONDS,
        memory_limit_mb=OBJECT_MEMORY_LIMIT_MB,
    )


# The LLD driver that takes the system linker's place, by host: Clang's
# linker command line is GNU ld's on Linux and Apple ld64's on macOS.
LLD_FLAVOR = {"linux": "ld.lld", "darwin": "ld64.lld"}


def lld_link(clang: str, objects: list[Path], output: Path) -> subprocess.CompletedProcess[str]:
    """Link through LLD in process with the arguments Clang would give its
    linker for the same link (`clang -###` prints them without running)."""
    plan = subprocess.run(
        [clang, "-###", "-w", *(SANITIZE_LINK if Mode.sanitize else ()), *(str(path) for path in objects),
         "-o", str(output), *checks.runtime_platform_final_link_args()],
        capture_output=True, text=True, check=False,
    )
    lines = [line for line in plan.stderr.splitlines() if line.startswith(' "')]
    if plan.returncode != 0 or not lines:
        return subprocess.CompletedProcess(plan.args, plan.returncode or 1, plan.stdout,
                                           f"clang -### printed no linker command:\n{plan.stderr}")
    linker = shlex.split(lines[-1])
    flavor = LLD_FLAVOR[build_llvm_bridge.lld_host()]
    return checks.run_with_heartbeat(
        [str(Mode.lld), flavor, *linker[1:]],
        label=f"V4 link in process {output.name}", timeout_seconds=OBJECT_TIMEOUT_SECONDS,
        memory_limit_mb=OBJECT_MEMORY_LIMIT_MB,
    )


def own_link(clang: str, objects: list[Path], output: Path) -> subprocess.CompletedProcess[str]:
    """Link through LLD in process with freak's own link plan: no Clang
    driver is asked how to link (`clang` stays in the signature to match
    link and lld_link)."""
    del clang
    assert Mode.lld is not None and Mode.own_link_root is not None
    try:
        command = link_plan.host_link_command(Mode.own_link_root, objects, output)
    except link_plan.LinkPlanError as exc:
        return subprocess.CompletedProcess(["link_plan"], 1, "", f"freak's own link plan: {exc}")
    return checks.run_with_heartbeat(
        [str(Mode.lld), *command],
        label=f"V4 link in process {output.name}", timeout_seconds=OBJECT_TIMEOUT_SECONDS,
        memory_limit_mb=OBJECT_MEMORY_LIMIT_MB,
    )


def check_build_driver_plan(root: Path) -> None:
    """freak_lb_build's link line (C) must be link_plan.py's, word for word."""
    assert Mode.build_driver is not None
    probe = [Path("module-object-placeholder.o"), Path("runtime-object-placeholder.o")]
    program = Mode.work / "plan-probe"
    printed = checks.run_with_heartbeat(
        [str(Mode.build_driver), "--print-link", build_v4.host_target(), "2", "module.ll", str(program),
         str(probe[1])],
        label="freak_lb_build --print-link", timeout_seconds=60, memory_limit_mb=1024,
    )
    expected = [link_plan.LLD_FLAVOR, *link_plan.elf_link_arguments(
        root, [Path(f"{program}.module.o"), probe[1]], program, compiler_rt=Mode.build_driver.parent / "compiler-rt")]
    if printed.returncode != 0 or printed.stdout.split() != expected:
        raise RuntimeError("freak_lb_build's link line differs from link_plan.py's:\n"
                           f"  C:      {printed.stdout.strip()}{printed.stderr.strip()}\n  Python: {' '.join(expected)}")


def bridge_linker():
    """How the in-process route links: Clang's driver, LLD in process with
    Clang's planned arguments (--lld), or LLD with freak's own (--own-link)."""
    if Mode.own_link_root is not None:
        return own_link
    return lld_link if Mode.lld else link


def link_label() -> str:
    if Mode.build_driver is not None:
        return " (built by freak_lb_build: no Clang)"
    if Mode.own_link_root is not None:
        return " (linked by LLD in process, freak's own link plan)"
    return " (linked by LLD in process)" if Mode.lld else ""


def outcome(executable: Path) -> tuple[int, str, str]:
    ran = checks.run_with_heartbeat([str(executable)], label=f"run {executable.name}",
                                    timeout_seconds=RUN_TIMEOUT_SECONDS, memory_limit_mb=RUN_MEMORY_LIMIT_MB)
    return ran.returncode, ran.stdout, ran.stderr


def first_difference(name: str, left: str, right: str) -> str:
    for number, (a, b) in enumerate(zip(left.splitlines(), right.splitlines()), start=1):
        if a != b:
            return f"{name} line {number}: text {a!r}, in-process {b!r}"
    return f"{name}: text has {len(left.splitlines())} lines, in-process {len(right.splitlines())}"


class Skipped(Exception):
    """No comparison is possible for this program (listed, not failed)."""


def _std_digest() -> str:
    root = build_v4.std_root()
    sha = hashlib.sha256()
    if root.is_dir():
        for path in sorted(root.rglob("*")):
            if path.is_file():
                sha.update(path.relative_to(root).as_posix().encode("utf-8"))
                sha.update(path.read_bytes())
    return sha.hexdigest()[:24]


def cached_emit_module(compiler: Path, compiler_key: str, source: Path, triple: str) -> str:
    """Reuse an unchanged example's emitted LLVM module across plain/sanitize/lld passes."""
    cache_dir = WORK / "module-cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    mode = llvm_module_gate.root_mode(source)
    key = hashlib.sha256(
        f"{compiler_key}\0{triple}\0{mode}\0{source.name}\0".encode("utf-8") + source.read_bytes()
    ).hexdigest()[:24]
    cached_ll = cache_dir / f"{source.stem}.{key}.ll"
    cached_refusal = cache_dir / f"{source.stem}.{key}.refused"
    if cached_refusal.is_file():
        raise Skipped(cached_refusal.read_text(encoding="utf-8"))
    if cached_ll.is_file():
        return cached_ll.read_text(encoding="utf-8")
    try:
        _, module = llvm_module_gate.run_compiler(compiler, source, triple, mode, check=False)
    except RuntimeError as exc:
        refusal = llvm_module_gate.NATIVE_REFUSAL.search(str(exc))
        if refusal is None:
            raise
        reason = f"{source.name}: refused by codegen: {refusal.group(1)}"
        refusal_tmp = cached_refusal.with_suffix(f".tmp.{os.getpid()}.{threading.get_ident()}")
        refusal_tmp.write_text(reason, encoding="utf-8")
        try:
            os.replace(refusal_tmp, cached_refusal)
        except PermissionError:
            # Another concurrent process cached the identical refusal on Windows.
            refusal_tmp.unlink(missing_ok=True)
        raise Skipped(reason) from exc
    tmp = cached_ll.with_suffix(f".tmp.{os.getpid()}.{threading.get_ident()}")
    tmp.write_text(module, encoding="utf-8")
    try:
        os.replace(tmp, cached_ll)
    except PermissionError:
        # Another concurrent process cached the identical module on Windows.
        tmp.unlink(missing_ok=True)
    return module


def compare(clang: str, compiler: Path, compiler_key: str, driver: Path, runtime: list[Path], source: Path,
            triple: str, link_triple: str, levels: tuple[str, ...]) -> str:
    module = cached_emit_module(compiler, compiler_key, source, triple)
    work = Mode.work / source.stem
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    module_path = work / "module.ll"
    if link_triple != triple:
        module = module.replace(f'target triple = "{triple}"', f'target triple = "{link_triple}"', 1)
    module_path.write_bytes((sanitized_module(module) if Mode.sanitize else module).encode("utf-8"))
    extra: list[Path] = []
    helpers = source.with_name(source.stem + HELPERS_SUFFIX)
    if source.name in EMBEDDED_HELPERS:
        helpers = work / (source.stem + HELPERS_SUFFIX)
        helpers.write_text(EMBEDDED_HELPERS[source.name], encoding="utf-8")
    if helpers.exists():
        helper_object = work / "helpers.o"
        built = checks.run_with_heartbeat(
            [clang, "-w", "-O2", *(SANITIZE_COMPILE if Mode.sanitize else ()), "-c", str(helpers), "-o", str(helper_object)],
            label=f"helpers {helpers.name}", timeout_seconds=OBJECT_TIMEOUT_SECONDS,
            memory_limit_mb=OBJECT_MEMORY_LIMIT_MB,
        )
        if built.returncode != 0:
            raise RuntimeError(f"{source.name}: helpers did not compile:\n{built.stderr}")
        extra.append(helper_object)
    for level in levels:
        text_object = work / f"text-O{level}.o"
        bridge_object = work / f"bridge-O{level}.o"
        made = checks.run_with_heartbeat(
            [clang, f"--target={link_triple}", "-w", f"-O{level}", *(("-fsanitize=address",) if Mode.sanitize else ()),
             "-c", "-x", "ir", str(module_path), "-o", str(text_object)],
            label=f"text route {source.name} O{level}", timeout_seconds=OBJECT_TIMEOUT_SECONDS,
            memory_limit_mb=OBJECT_MEMORY_LIMIT_MB,
        )
        if made.returncode != 0:
            raise RuntimeError(f"{source.name} O{level}: Clang refused the module:\n{made.stderr[-2000:]}")
        text_exe = work / exe_name(f"text-O{level}")
        bridge_exe = work / exe_name(f"bridge-O{level}")
        if Mode.build_driver is not None:
            # One step: module object and link, both in process.
            bridge_link = checks.run_with_heartbeat(
                [str(Mode.build_driver), link_triple, level, str(module_path), str(bridge_exe),
                 *(str(path) for path in (*extra, *runtime))],
                label=f"in-process build {source.name} O{level}", timeout_seconds=OBJECT_TIMEOUT_SECONDS,
                memory_limit_mb=OBJECT_MEMORY_LIMIT_MB,
            )
            if bridge_link.returncode != 0 and "freak-lb-build: link:" not in bridge_link.stderr:
                raise RuntimeError(f"{source.name} O{level}: freak_lb_build refused the module:\n"
                                   f"{bridge_link.stderr[-2000:]}")
        else:
            made = checks.run_with_heartbeat(
                [str(driver), str(module_path), link_triple, level, str(bridge_object),
                 *(("asan",) if Mode.sanitize else ())],
                label=f"in-process route {source.name} O{level}", timeout_seconds=OBJECT_TIMEOUT_SECONDS,
                memory_limit_mb=OBJECT_MEMORY_LIMIT_MB,
            )
            if made.returncode != 0:
                raise RuntimeError(f"{source.name} O{level}: the in-process route refused the module:\n"
                                   f"{made.stderr[-2000:]}")
            bridge_link = bridge_linker()(clang, [bridge_object, *extra, *runtime], bridge_exe)
        text_link = link(clang, [text_object, *extra, *runtime], text_exe)
        if text_link.returncode != 0 and bridge_link.returncode != 0:
            reason = next((line for line in text_link.stderr.splitlines() if line.strip()), "")
            raise Skipped(f"{source.name}: neither route links (needs C the gate does not build): {reason[-200:]}")
        if text_link.returncode != 0 or bridge_link.returncode != 0:
            which, failed = ("text", text_link) if text_link.returncode else ("in-process", bridge_link)
            raise RuntimeError(f"{source.name} O{level}: only the {which} route failed to link:\n{failed.stderr[-2000:]}")
        text_run, bridge_run = outcome(text_exe), outcome(bridge_exe)
        if Mode.sanitize:
            for route, run in (("text", text_run), ("in-process", bridge_run)):
                report = next((marker for marker in SANITIZER_REPORTS if marker in run[2]), None)
                if report is not None:
                    raise RuntimeError(f"{source.name} O{level}: sanitizer report from the {route} route:\n{run[2][-3000:]}")
        if text_run != bridge_run:
            if text_run[0] != bridge_run[0]:
                raise RuntimeError(f"{source.name} O{level}: exit status text {text_run[0]}, in-process {bridge_run[0]}")
            if text_run[1] != bridge_run[1]:
                raise RuntimeError(f"{source.name} O{level}: {first_difference('stdout', text_run[1], bridge_run[1])}")
            raise RuntimeError(f"{source.name} O{level}: {first_difference('stderr', text_run[2], bridge_run[2])}")
    shutil.rmtree(work, ignore_errors=True)
    return (f"{source.name}: same at O{', O'.join(levels)}{' (sanitized)' if Mode.sanitize else ''}"
            f"{link_label()}")


# Modules the in-process route must refuse, with the stage and bridge code
# it reports (FREAK_LB_E_VERIFY -7 for a parse error, FREAK_LB_E_TARGET -6).
DRIVER_REFUSALS = (
    ("not LLVM", "this is not a module\n", "parse: code -7: module text did not parse"),
    ("another triple", 'target triple = "riscv64-unknown-linux-gnu"\n',
     "parse: code -6: module text names another target triple"),
    ("unverifiable", "define i64 @f() {\nentry:\n  ret i32 0\n}\n", "parse: code -7"),
)


def check_driver_refusals(driver: Path, triple: str) -> None:
    out = Mode.work / "refusals"
    out.mkdir(parents=True, exist_ok=True)
    for name, text, wanted in DRIVER_REFUSALS:
        module = out / "module.ll"
        module.write_text(text, encoding="utf-8")
        ran = checks.run_with_heartbeat([str(driver), str(module), triple, "2", str(out / "module.o")],
                                        label=f"in-process refusal: {name}", timeout_seconds=60, memory_limit_mb=512)
        if ran.returncode != 1 or not ran.stderr.startswith("freak-lb-driver: " + wanted):
            raise RuntimeError(f"in-process route did not refuse {name} as expected:\n{ran.stdout}{ran.stderr}")
    print(f"llvm-inprocess-gate refusals: {len(DRIVER_REFUSALS)} refused as expected")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--levels", default=",".join(DEFAULT_LEVELS),
                        help="comma-separated optimisation levels, from 0 1 2 3 s z (default: 0,2,3)")
    parser.add_argument("--only", action="append", default=[], help="compare only this example (file name); repeatable")
    parser.add_argument("--llvm-root", type=Path, default=None,
                        help=f"an extracted LLVM release matching llvm.lock (or set {build_llvm_bridge.ROOT_ENV})")
    parser.add_argument("--sanitize", action="store_true",
                        help="compare under AddressSanitizer and UndefinedBehaviorSanitizer (Linux only)")
    parser.add_argument("--lld", action="store_true",
                        help="link the in-process route through LLD in process too (Linux and macOS)")
    parser.add_argument("--own-link", action="store_true",
                        help="with --lld: take the link arguments from freak's own plan (link_plan.py), "
                             "not `clang -###` (Linux glibc, macOS arm64)")
    parser.add_argument("--build-driver", action="store_true",
                        help="make each in-process program with freak_lb_build (module object and LLD link with "
                             "freak's own plan, one tool, no Clang; Linux glibc)")
    parser.add_argument("--jobs", type=int, default=max(1, min(4, os.cpu_count() or 1)))
    args = parser.parse_args()
    levels = tuple(level.strip() for level in args.levels.split(",") if level.strip())
    if not levels or any(level not in ("0", "1", "2", "3", "s", "z") for level in levels):
        parser.error("levels are 0, 1, 2, 3, s or z")
    clang = shutil.which("clang")
    if clang is None:
        parser.error("clang is required")
    if args.own_link:
        if not args.lld:
            parser.error("--own-link links through LLD in process: pass --lld too")
        if args.sanitize:
            parser.error("--own-link does not link sanitizer runtimes (the pinned release ships none); "
                         "sanitized links stay on Clang's plan")
        if not link_plan.supported_host():
            parser.error("--own-link covers Linux glibc (x86-64, arm64) and macOS arm64 so far")
    if args.build_driver and (args.sanitize or args.lld or args.own_link or not link_plan.elf_host()):
        parser.error("--build-driver stands alone (no --lld, --own-link or --sanitize) and covers Linux glibc "
                     "on x86-64 and arm64 so far")
    if args.sanitize:
        if not sys.platform.startswith("linux"):
            parser.error("--sanitize runs on Linux only: the bridge's ASan pass must match the linked ASan runtime, "
                         "and Apple's clang and MinGW do not ship the upstream one")
        Mode.sanitize = True
        Mode.work = WORK / "sanitized"
        os.environ.update(SANITIZE_ENV)
    started = time.monotonic()
    triple = build_v4.host_target()
    link_triple = toolchain_triple(clang, triple)
    try:
        root = build_llvm_bridge.resolve_root(args.llvm_root)
        driver = build_llvm_bridge.build_text_driver(clang, root, WORK / exe_name("freak_lb_text_driver"))
        if args.lld:
            Mode.lld = build_llvm_bridge.build_link_driver(clang, root, WORK / exe_name("freak_lb_link_driver"))
        if args.own_link:
            Mode.own_link_root = root
        if args.build_driver:
            Mode.build_driver = build_llvm_bridge.build_build_driver(clang, root, WORK / exe_name("freak_lb_build"))
            build_llvm_bridge.install_compiler_rt(root, Mode.build_driver)
            check_build_driver_plan(root)
        compiler = build_v4.bootstrap(clang, 2)
        compiler_key = hashlib.sha256(compiler.read_bytes()).hexdigest()[:24] + ":" + _std_digest()
        if Mode.sanitize:
            check_sanitizer_link(clang)
        runtime = runtime_objects(clang)
        check_driver_refusals(driver, link_triple)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    sources = llvm_module_gate.examples()
    if args.only:
        sources = [source for source in sources if source.name in args.only]
        if len(sources) != len(set(args.only)):
            parser.error("--only names an example that does not exist")
    reports: list[str] = []
    skipped: list[str] = []
    failures: list[str] = []

    def one(source: Path) -> None:
        try:
            reports.append(compare(clang, compiler, compiler_key, driver, runtime, source, triple, link_triple, levels))
        except Skipped as exc:
            skipped.append(str(exc))
        except RuntimeError as exc:
            failures.append(str(exc))

    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        list(pool.map(one, sources))
    for line in sorted(reports):
        print(f"llvm-inprocess-gate {line}")
    for line in sorted(skipped):
        print(f"llvm-inprocess-gate not compared: {line}")
    for failure in failures:
        print(f"llvm-inprocess-gate FAILED {failure}", file=sys.stderr)
    elapsed = time.monotonic() - started
    objects = f" (objects for {link_triple})" if link_triple != triple else ""
    print(f"llvm-inprocess-gate {triple}{objects}{' sanitized' if Mode.sanitize else ''}"
          f"{' linked by LLD in process' if Mode.lld else ''}"
          f"{' (own link plan)' if Mode.own_link_root is not None else ''}"
          f"{' built by freak_lb_build' if Mode.build_driver is not None else ''}: {len(reports)} same, {len(skipped)} not compared, "
          f"{len(failures)} failed, {elapsed:.0f} s")
    if not reports and not failures:
        print("llvm-inprocess-gate FAILED nothing was compared", file=sys.stderr)
        return 1
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
