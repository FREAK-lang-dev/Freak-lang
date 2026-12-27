"""Bootstrap V4, emit an LLVM module, and optionally link a native program."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time

import check_v4 as checks

from freakc.v4_native_runtime import (
    RUNTIME_INVENTORY,
    SOURCE_NAMES,
    TLS_SOURCE_NAMES,
    UI_LINK_LIBRARIES,
    UI_SOURCE_NAMES,
    module_needs_tls,
    module_needs_ui,
    runtime_file,
)


def v35_seed_module():
    """v35_seed, imported on first use.

    Gates that load this file through a frozen-source importer and never
    build the compiler must not need v35_seed in their closure. Loaders that
    import this file by path may not have its directory on sys.path."""
    if "v35_seed" not in sys.modules:
        here = str(Path(__file__).resolve().parent)
        if here not in sys.path:
            sys.path.insert(0, here)
    import v35_seed
    # Share this file's check_v4, which tests may have loaded under another name.
    v35_seed.checks = checks
    return v35_seed


def wasm_target_module():
    """wasm_target, imported on first use (only wasm32 links need it)."""
    here = str(Path(__file__).resolve().parent)
    if here not in sys.path:
        sys.path.insert(0, here)
    import wasm_target
    return wasm_target


def llvm_text_floor_module():
    """llvm_text_floor, imported on first use for the same reason as v35_seed."""
    here = str(Path(__file__).resolve().parent)
    if here not in sys.path:
        sys.path.insert(0, here)
    import llvm_text_floor
    return llvm_text_floor


def package_graph_module():
    """package_graph, imported on first use for the same reason as v35_seed."""
    here = str(Path(__file__).resolve().parent)
    if here not in sys.path:
        sys.path.insert(0, here)
    import package_graph
    return package_graph


_clang_majors: dict[str, int | None] = {}


def require_supported_clang(clang: str) -> None:
    """Refuse a Clang older than the text backend's LLVM floor (B0).

    A Clang that cannot be asked, or names no recognised version, passes:
    the LLVM verification and link steps still reject a module it cannot
    read. The answer is cached per Clang and is not a build step."""
    floor = llvm_text_floor_module()
    if clang not in _clang_majors:
        try:
            result = subprocess.run([clang, "--version"], capture_output=True, text=True, timeout=30, check=False)
            _clang_majors[clang] = floor.clang_major(result.stdout)
        except (OSError, subprocess.SubprocessError):
            _clang_majors[clang] = None
    major = _clang_majors[clang]
    if major is not None and major < floor.MIN_LLVM_MAJOR:
        raise RuntimeError(
            f"clang {major} is older than the V4 text backend's minimum, LLVM {floor.MIN_LLVM_MAJOR} "
            "(the module uses opaque ptr types)")


# Multi-file builds swap this for a map back to each original source.
annotate_diagnostics = lambda text: text


def require_keep_llvm_path(keep_llvm: Path, protected: list[Path]) -> None:
    """--keep-llvm writes module text: it must not replace a source, a
    --link-input, the program being linked or the compiler doing the build
    (symlinks and hard links included)."""
    for path in protected:
        if path.resolve() == keep_llvm.resolve():
            raise RuntimeError(f"--keep-llvm aliases {path}: {keep_llvm}")
        if path.exists():
            require_distinct_output(path, keep_llvm)


def require_distinct_output(source: Path, output: Path) -> None:
    """Reject canonical-path and physical-file aliases before modifying output."""
    try:
        aliases = source.resolve() == output.resolve()
        source_metadata = source.stat()
        try:
            output_metadata = output.stat()
        except FileNotFoundError:
            output_metadata = None
        if aliases or (output_metadata is not None and os.path.samestat(source_metadata, output_metadata)):
            raise RuntimeError(f"output aliases source file: {output}")
    except OSError as exc:
        raise RuntimeError(f"could not establish source/output identity: {exc}") from exc


_RUNTIME_OBJ_LOCKS_GUARD = threading.Lock()
_RUNTIME_OBJ_LOCKS: dict[str, threading.Lock] = {}


def _runtime_obj_lock(key: str) -> threading.Lock:
    with _RUNTIME_OBJ_LOCKS_GUARD:
        lock = _RUNTIME_OBJ_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _RUNTIME_OBJ_LOCKS[key] = lock
        return lock


def _clang_executable_path(clang: str) -> Path | None:
    resolved = shutil.which(clang) or clang
    path = Path(resolved)
    return path if path.is_file() else None


def native_runtime_objects(
    clang: str,
    *,
    opt: int = 2,
    extra_cflags: tuple[str, ...] = (),
    needs_tls: bool = False,
    needs_ui: bool = False,
) -> list[Path]:
    """Compile and hash-cache V4 native runtime objects once per compiler/flags/source."""
    sources = (*SOURCE_NAMES, *(TLS_SOURCE_NAMES if needs_tls else ()), *(UI_SOURCE_NAMES if needs_ui else ()))
    obj_ext = ".obj" if sys.platform.startswith("win") else ".o"
    header_digest = hashlib.sha256()
    dep_roles = {"header", *(("tls_file",) if needs_tls else ()), *(("ui_file",) if needs_ui else ())}
    for role, name in sorted(RUNTIME_INVENTORY):
        if role not in dep_roles:
            continue
        path = runtime_file(checks.RUNTIME_ROOT, name)
        if path.is_file():
            header_digest.update(name.encode("utf-8"))
            header_digest.update(b"\0")
            header_digest.update(path.read_bytes())
            header_digest.update(b"\0")
    # Include all .inc files under RUNTIME_ROOT (freak_runtime.c includes them).
    for inc in sorted(checks.RUNTIME_ROOT.glob("*.inc")):
        header_digest.update(inc.name.encode("utf-8"))
        header_digest.update(b"\0")
        header_digest.update(inc.read_bytes())
        header_digest.update(b"\0")
    headers_key = header_digest.hexdigest()

    clang_path = _clang_executable_path(clang)
    clang_id = str(clang_path.resolve()) if clang_path is not None else clang
    if clang_path is not None:
        try:
            st = clang_path.stat()
            clang_id += f":{st.st_size}:{st.st_mtime_ns}"
        except OSError:
            # Stat metadata only strengthens cache invalidation; path identity is sufficient if stat fails.
            pass

    cache_root = checks.RUNTIME_BUILD_ROOT / "v4_runtime_objs"
    cache_root.mkdir(parents=True, exist_ok=True)

    plan: list[tuple[Path, Path, Path, str]] = []
    for name in sources:
        src = checks.RUNTIME_ROOT / name
        key = hashlib.sha256(
            "\0".join([
                "v4-runtime-obj-v1",
                clang_id,
                f"-O{opt}",
                *extra_cflags,
                headers_key,
                name,
            ]).encode("utf-8") + src.read_bytes()
        ).hexdigest()[:24]
        stem = name.replace("/", "__").removesuffix(".c")
        obj = cache_root / f"{stem}.{key}{obj_ext}"
        stamp = cache_root / f"{stem}.{key}.sha256"
        plan.append((src, obj, stamp, key))

    def ensure_one(item: tuple[Path, Path, Path, str]) -> Path:
        src, obj, stamp, key = item
        with _runtime_obj_lock(str(obj)):
            if obj.is_file() and stamp.is_file():
                try:
                    if stamp.read_text(encoding="utf-8").strip() == key:
                        return obj
                except OSError:
                    # Treat unreadable stamp files as a cache miss and rebuild the object.
                    pass
            tmp = obj.with_name(f"{obj.name}.tmp.{os.getpid()}.{threading.get_ident()}{obj_ext}")
            cmd = [
                clang, "-w", f"-O{opt}", *extra_cflags,
                "-c", str(src), f"-I{checks.RUNTIME_ROOT}", "-o", str(tmp),
            ]
            result = checks.run_with_heartbeat(
                cmd, label=f"V4 runtime object: {src.name}",
                timeout_seconds=120, memory_limit_mb=1024,
            )
            if result.returncode != 0:
                tmp.unlink(missing_ok=True)
                raise RuntimeError(f"V4 runtime object compile failed for {src.name}:\n{result.stdout}{result.stderr}")
            if not tmp.is_file():
                raise RuntimeError(f"V4 runtime object compiler did not produce {tmp}")
            try:
                os.replace(tmp, obj)
            except PermissionError:
                # Another concurrent process finished populating this content-addressed object on Windows.
                tmp.unlink(missing_ok=True)
                if not obj.is_file():
                    raise
            stamp_tmp = stamp.with_name(f"{stamp.name}.tmp.{os.getpid()}.{threading.get_ident()}")
            stamp_tmp.write_text(key, encoding="utf-8")
            try:
                os.replace(stamp_tmp, stamp)
            except PermissionError:
                # Another concurrent process wrote the identical content-addressed stamp on Windows.
                stamp_tmp.unlink(missing_ok=True)
            return obj

    missing = [item for item in plan if not (item[1].is_file() and item[2].is_file())]
    if len(missing) > 1:
        workers = max(1, min(len(missing), os.cpu_count() or 1, 4))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            list(pool.map(ensure_one, missing))
    return [ensure_one(item) for item in plan]


def debug_link_args(clang: str, extra_cflags: tuple[str, ...]) -> tuple[str, ...]:
    """Linker flags that keep a `-g` module's DWARF in a Windows executable.

    The module carries DWARF, but a Clang that targets MSVC links in PDB mode:
    link.exe cuts the `.debug_*` section names to 8 characters and neither it
    nor lld-link writes the symbol table, so gdb finds no debug information.
    lld-link's `-debug:dwarf` writes both. MinGW Clang needs nothing."""
    if "-g" not in extra_cflags or not sys.platform.startswith("win"):
        return ()
    machine = subprocess.run([clang, "-dumpmachine"], capture_output=True, text=True, check=False, timeout=30)
    if "windows-msvc" not in machine.stdout:
        return ()
    return ("-fuse-ld=lld", "-Wl,-debug:dwarf")


def cached_native_link_command(
    clang: str,
    llvm_path: Path,
    output: Path,
    *,
    opt: int = 2,
    extra_cflags: tuple[str, ...] = (),
    extra_sources: tuple[str, ...] = (),
) -> list[str]:
    """Link an LLVM module using hash-cached precompiled V4 runtime objects.

    Falls back to native_link_command when clang is not a real host executable
    (e.g. unit-test mocks).
    """
    if _clang_executable_path(clang) is None:
        cmd = native_link_command(clang, llvm_path, output)
        if opt != 2:
            cmd[2] = f"-O{opt}"
        if extra_sources:
            idx = cmd.index("-o")
            for src in reversed(extra_sources):
                cmd.insert(idx, src)
        if extra_cflags:
            cmd.extend(extra_cflags)
        return cmd

    module_text = llvm_path.read_text(encoding="utf-8", errors="replace") if llvm_path.is_file() else ""
    needs_ui = module_needs_ui(module_text, host_is_windows())
    runtime_objs = native_runtime_objects(
        clang, opt=opt, extra_cflags=extra_cflags, needs_tls=module_needs_tls(module_text), needs_ui=needs_ui,
    )
    linker_args = ["-fuse-ld=lld"] if (sys.platform.startswith("linux") and shutil.which("ld.lld")) else []
    return [
        clang, "-w", f"-O{opt}", *extra_cflags,
        str(llvm_path), *extra_sources,
        *(str(obj) for obj in runtime_objs),
        f"-I{checks.RUNTIME_ROOT}",
        "-o", str(output),
        *linker_args,
        *debug_link_args(clang, extra_cflags),
        *checks.runtime_platform_final_link_args(),
        *(UI_LINK_LIBRARIES if needs_ui else ()),
    ]


def cached_native_objects_link_command(
    clang: str,
    objects: list[Path],
    output: Path,
    *,
    needs_tls: bool,
    needs_ui: bool,
    extra_sources: tuple[str, ...] = (),
) -> list[str]:
    """Link per-module objects (`--incremental`) with the cached runtime objects.

    The same command as cached_native_link_command, with the program's
    objects in place of its one LLVM module; TLS and UI units are linked when
    the whole program needs them."""
    runtime_objs = native_runtime_objects(clang, opt=2, needs_tls=needs_tls, needs_ui=needs_ui)
    linker_args = ["-fuse-ld=lld"] if (sys.platform.startswith("linux") and shutil.which("ld.lld")) else []
    return [
        clang, "-w", "-O2",
        *(str(obj) for obj in objects), *extra_sources,
        *(str(obj) for obj in runtime_objs),
        f"-I{checks.RUNTIME_ROOT}",
        "-o", str(output),
        *linker_args,
        *checks.runtime_platform_final_link_args(),
        *(UI_LINK_LIBRARIES if needs_ui else ()),
    ]


def incremental_module():
    """v4_incremental, imported on first use (only --incremental needs it)."""
    here = str(Path(__file__).resolve().parent)
    if here not in sys.path:
        sys.path.insert(0, here)
    import v4_incremental
    return v4_incremental


def incremental_cache(args: argparse.Namespace) -> Path:
    # Absolute: build steps run in the repository root.
    return (args.incremental_cache or (checks.RUNTIME_BUILD_ROOT / "v4_incremental")).resolve()


def incremental_identity(args: argparse.Namespace, clang: str, compiler: Path, root_mode: str,
                         target: str) -> dict[str, str]:
    """Everything besides module texts that a cached object depends on."""
    incremental = incremental_module()
    return {
        "schema": incremental.SCHEMA,
        "compiler": incremental.file_sha256(compiler),
        "root_mode": root_mode,
        "target": target,
        "panic": args.panic,
        # Objects and the link use -O2, as the whole-module link does.
        "opt": "2",
        "clang": incremental.clang_identity(clang),
    }


def incremental_link(args: argparse.Namespace, clang: str, module: str, compiler_output: str,
                     identity: dict[str, str], reuse, compiled_ns: int) -> bool:
    """Link through per-module objects; False when the build cannot be split
    (the caller then links the whole module, as without --incremental).
    v4_incremental.Skipped passes through: the compiler skipped a module
    (`reuse`) whose object does not fit."""
    incremental = incremental_module()
    cache = incremental_cache(args)

    # The text of a program with skipped modules lacks their declarations.
    needs_tls = module_needs_tls(module) or reuse.tls
    needs_ui = module_needs_ui(module, host_is_windows()) or reuse.ui

    def run(command: list[str], label: str):
        return checks.run_with_heartbeat(command, label=label, timeout_seconds=120, memory_limit_mb=1024)

    try:
        result = incremental.build_objects(
            clang=clang, module_text=module, compiler_output=compiler_output, cache=cache,
            identity=identity, output=args.output, opt=2, run=run, display=display_path,
            compiled_ns=compiled_ns, tls=needs_tls, ui=needs_ui, reuse=reuse)
    except incremental.Fallback as reason:
        if reuse.keys:
            raise incremental.Skipped(str(reason)) from None
        print(f"v4-incremental=off reason={reason}")
        return False
    for line in result.lines:
        print(line)
    command = cached_native_objects_link_command(clang, result.objects, args.output, needs_tls=needs_tls, needs_ui=needs_ui,
                                                 extra_sources=tuple(str(path) for path in args.link_input))
    started = time.perf_counter()
    linked = checks.run_with_heartbeat(command, label="V4 native link (incremental)",
                                       timeout_seconds=120, memory_limit_mb=1024)
    if linked.returncode != 0:
        raise RuntimeError(f"LLVM native link failed:\n{linked.stdout}{linked.stderr}")
    print(f"v4-incremental link_ms={(time.perf_counter() - started) * 1000:.0f}")
    return True


def native_link_command(clang: str, llvm_path: Path, output: Path, extra: tuple[Path, ...] = ()) -> list[str]:
    # Compiler-private V4 helpers supplement the existing adapter/core runtime.
    # std::tls programs also link the TLS units, and Windows std::ui programs
    # the UI units, as V3.5 does.
    # A module that doesn't exist yet links the base runtime only (callers
    # that just build the command line); clang reports the missing input.
    module_text = llvm_path.read_text(encoding="utf-8", errors="replace") if llvm_path.is_file() else ""
    needs_ui = module_needs_ui(module_text, host_is_windows())
    sources = (*SOURCE_NAMES, *(TLS_SOURCE_NAMES if module_needs_tls(module_text) else ()),
               *(UI_SOURCE_NAMES if needs_ui else ()))
    return [clang, "-w", "-O2", str(llvm_path),
            *(str(checks.RUNTIME_ROOT / name) for name in sources),
            *(str(path) for path in extra),
            f"-I{checks.RUNTIME_ROOT}", "-o", str(output),
            *checks.runtime_platform_final_link_args(),
            *(UI_LINK_LIBRARIES if needs_ui else ())]


EXPORT_NOTE = "; freak.export "


def shared_link_command(clang: str, llvm_path: Path, output: Path, extra: tuple[Path, ...] = ()) -> list[str]:
    """Link the module as a DLL or .so, as preview_launcher.fk does: on ELF a
    version script shows only the exported tasks; Windows reads dllexport."""
    command = native_link_command(clang, llvm_path, output, extra)
    if host_is_windows():
        return [*command, "-shared"]
    names = [line.removeprefix(EXPORT_NOTE) for line in llvm_path.read_text(encoding="utf-8").splitlines()
             if line.startswith(EXPORT_NOTE)]
    script = llvm_path.with_suffix(".map")
    script.write_text("{ global: " + "".join(f"{name}; " for name in names) + "local: *; };\n", encoding="utf-8")
    return [*command, "-shared", "-fPIC", "-Wl,-z,defs", "-Wl,-Bsymbolic",
            "-Xlinker", f"--version-script={script}"]


def host_is_windows() -> bool:
    return sys.platform.startswith("win")


def host_target() -> str:
    machine = platform.machine().lower()
    if sys.platform == "linux" and machine in ("x86_64", "amd64"):
        return "x86_64-unknown-linux-gnu"
    if sys.platform == "linux" and machine in ("aarch64", "arm64"):
        return "aarch64-unknown-linux-gnu"
    if sys.platform == "darwin" and machine in ("aarch64", "arm64"):
        return "aarch64-apple-darwin"
    if sys.platform == "win32" and machine in ("x86_64", "amd64"):
        return "x86_64-w64-windows-gnu"
    raise RuntimeError(f"no V4 TargetSpec for {sys.platform}/{machine}")


# A prebuilt V4 compiler (for example the self-built stage 1 from
# self_host.py) replaces the V3.5-built one for every build and check.
COMPILER_ENV = "FREAK_V4_COMPILER"


def prebuilt_compiler() -> Path | None:
    value = os.environ.get(COMPILER_ENV, "")
    if not value:
        return None
    path = Path(value).resolve()
    if not path.is_file() or not os.access(path, os.X_OK):
        raise RuntimeError(f"{COMPILER_ENV} is not an executable file: {value}")
    return path


def bootstrap(clang: str, compiler_opt: int = 0, allow_prebuilt: bool = True) -> Path:
    """The V4 compiler: the prebuilt one when set, else built by V3.5.

    V3.5 is itself built from the committed seed C (see v35_seed.py), so no
    Python compiler is involved. allow_prebuilt=False always builds it
    (self_host.py's stage 0)."""
    prebuilt = prebuilt_compiler() if allow_prebuilt else None
    if prebuilt is not None:
        return prebuilt
    entry = checks.V4_ROOT / "tools" / "build_llvm.fk"
    name = f"freak_v4_compiler_O{compiler_opt}" if compiler_opt else "freak_v4_compiler"
    return v35_seed_module().build_tool(clang, entry, name, opt=compiler_opt)


# --std-root: a standard library folder this build reads instead (gates that
# check a scratch std copy, such as check_v4's std Meiya gate, set it).
STD_ROOT_OVERRIDE: Path | None = None


def std_root() -> Path:
    """The standard library the module graph reads `use std::m` from.

    --std-root wins; then an explicit FREAK_HOME is authoritative, as in
    V3.5's CLI (cli_find_std_dir); otherwise this checkout's std/."""
    if STD_ROOT_OVERRIDE is not None:
        return STD_ROOT_OVERRIDE
    home = os.environ.get("FREAK_HOME", "")
    if home:
        return Path(home) / "std"
    return checks.repo_root() / "std"


class ModuleMap:
    """Byte ranges of each module the V4 compiler joined (`v4-module` lines)."""

    LINE = re.compile(r"^v4-module id=\d+ origin=\S+ start=(\d+) end=(\d+) path=(.*?)\r?$", re.MULTILINE)

    def __init__(self, output: str):
        self.rows = [(int(start), int(end), Path(path)) for start, end, path in self.LINE.findall(output)]
        self.texts: dict[Path, bytes] = {}

    def locate(self, offset: int) -> str | None:
        for start, end, path in self.rows:
            if start <= offset <= end:
                if path not in self.texts:
                    try:
                        self.texts[path] = path.read_bytes()
                    except OSError:
                        return None
                text = self.texts[path][:offset - start]
                line = text.count(b"\n") + 1
                column = offset - start - (text.rfind(b"\n") + 1) + 1
                return f"{display_path(path)}:{line}:{column}"
        return None

    def annotate(self, output: str) -> str:
        """Follow every diagnostic record with its module file:line:col."""
        lines = []
        for line in output.splitlines():
            lines.append(line)
            match = re.match(r"^\d+\|\d+@(\d+):\d+\|", line)
            location = self.locate(int(match.group(1))) if match else None
            if location:
                lines.append("  --> " + location)
        return "\n".join(lines) + ("\n" if output.endswith("\n") else "")


def annotate_output(text: str) -> str:
    """Map diagnostics of a module build to their files, else of a flattened build."""
    modules = ModuleMap(text)
    # Rows are printed for a module build, or a graph error of any build.
    if modules.rows:
        return modules.annotate(text)
    return annotate_diagnostics(text)


# The compiler's named argument for DWARF line tables (build_llvm.fk); a
# build without it emits no debug metadata and its module is unchanged.
DEBUG_LINES_ARGUMENT = "debug=lines"


def emit_module(compiler: Path, source: Path, target: str, panic: str = "unwind",
                root_mode: str = "strict", debug_lines: bool = False, shared: bool = False) -> str:
    return emit_module_output(compiler, source, target, panic, root_mode, debug_lines=debug_lines, shared=shared)[0]


# Lines `units=on` adds for incremental builds; they are build-tool input,
# not output for the person running the build.
UNIT_LINE = re.compile(r"^v4-unit-(?:edge|scope|body|facts|skipped) .*(?:\r?\n|$)", re.MULTILINE)


# Budgets for one compile, sized for the largest program V4 builds: its own
# compiler, whose module is 31 MB of text and needs 1.9 GB (December 2026).
# They stop a runaway compiler, so they leave room above that; raise them if
# the compiler's own build comes near.
COMPILE_MEMORY_LIMIT_MB = 4096
COMPILE_OUTPUT_LIMIT_MB = 256


def emit_module_output(compiler: Path, source: Path, target: str, panic: str = "unwind",
                       root_mode: str = "strict", units: bool = False,
                       debug_lines: bool = False, reuse: tuple[str, ...] = (),
                       shared: bool = False) -> tuple[str, str]:
    """The emitted LLVM module and the compiler's output before it. `reuse`
    holds the arguments that skip unchanged modules (v4_incremental.Reuse)."""
    if panic not in ("unwind", "abort"):
        raise RuntimeError(f"unsupported V4 panic policy: {panic}")
    if root_mode not in ("strict", "bootstrap", "script"):
        raise RuntimeError(f"unsupported V4 root mode: {root_mode}")
    # Panic policy and root mode stay positional and are spelled only when
    # they differ from the compiler's defaults. The std root is a named
    # argument because the compiler has no default for it: V4 cannot read
    # FREAK_HOME or its own path, so the build tool says where std is.
    command = [str(compiler), str(source.resolve()), target]
    if panic != "unwind" or root_mode != "strict":
        command.append(panic)
    if root_mode != "strict":
        command.append(root_mode)
    command.append("std=" + str(std_root()))
    if units:
        command.append("units=on")
    if shared:
        command.append("kind=shared")
    if debug_lines:
        command.append(DEBUG_LINES_ARGUMENT)
    command.extend(reuse)
    command += package_graph_module().compiler_arguments(source)
    result = checks.run_with_heartbeat(
        command,
        label=f"V4 compile: {source.name}", timeout_seconds=900,
        memory_limit_mb=COMPILE_MEMORY_LIMIT_MB, output_limit_mb=COMPILE_OUTPUT_LIMIT_MB,
    )
    markers = list(re.finditer(r"^@@V4-MODULE\r?\n", result.stdout, re.MULTILINE))
    if result.returncode != 0 or len(markers) != 1:
        raise RuntimeError(f"V4 compilation failed:\n{annotate_output(result.stdout)}{result.stderr}")
    marker = markers[0]
    prefix = result.stdout[:marker.start()]
    module = result.stdout[marker.end():]
    print(annotate_output(UNIT_LINE.sub("", prefix).strip()))
    llvm_text_floor_module().require_text_floor(module, f"V4 compile: {source.name}")
    return module, prefix


class FlattenedSource:
    """Several sources joined in order, with a byte map back to each file."""

    def __init__(self, paths: list[Path]):
        self.paths = paths
        self.starts: list[int] = []
        self.texts: list[bytes] = []
        parts: list[bytes] = []
        offset = 0
        for path in paths:
            data = path.read_bytes()
            if not data.endswith(b"\n"):
                data += b"\n"
            self.starts.append(offset)
            self.texts.append(data)
            parts.append(data)
            offset += len(data)
        self.data = b"".join(parts)

    def locate(self, offset: int) -> str:
        index = 0
        while index + 1 < len(self.starts) and self.starts[index + 1] <= offset:
            index += 1
        local = offset - self.starts[index]
        text = self.texts[index][:local]
        line = text.count(b"\n") + 1
        column = local - (text.rfind(b"\n") + 1) + 1
        return f"{display_path(self.paths[index])}:{line}:{column}"

    def annotate(self, output: str) -> str:
        """Follow every diagnostic record with its original file:line:col."""
        lines = []
        for line in output.splitlines():
            lines.append(line)
            match = re.match(r"^\d+\|\d+@(\d+):\d+\|", line)
            if match:
                lines.append("  --> " + self.locate(int(match.group(1))))
        return "\n".join(lines) + ("\n" if output.endswith("\n") else "")


def display_path(path: Path) -> str:
    try:
        return path.resolve().relative_to(checks.repo_root()).as_posix()
    except ValueError:
        return str(path)


def compiler_sources(entry: Path) -> list[Path]:
    """The V4 crates in CRATE_ORDER, then the entry tool (self-hosting input)."""
    return [*checks.crate_paths(), entry]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, nargs="+",
                        help="one source, or several flattened in the given order")
    parser.add_argument("-o", "--output", type=Path, required=True)
    parser.add_argument("--emit-llvm", action="store_true", help="write .ll without linking")
    parser.add_argument("--keep-llvm", type=Path, default=None,
                        help="when linking, also write the module's .ll here, so a caller that needs "
                             "both the program and its module runs the front end once (RAILGUN's gate)")
    parser.add_argument("--target", default=None, help="canonical freak_target triple")
    parser.add_argument("--compiler-opt", type=int, choices=(0, 1, 2, 3), default=0,
                        help="bootstrap compiler optimization level (default: 0)")
    parser.add_argument("--compiler", type=Path, default=None,
                        help=f"use this prebuilt V4 compiler instead of building one with Python "
                             f"(same as setting {COMPILER_ENV})")
    parser.add_argument("--panic", choices=("unwind", "abort"), default="unwind",
                        help="program panic policy (default: unwind, which ends main as panicked with exit status 101; abort raises SIGABRT)")
    parser.add_argument("--bootstrap-root", action="store_true",
                        help="parse this file in bootstrap compatibility mode: V3 root pilot "
                             "globals and root statements (default: strict root scope, bible 17.4)")
    parser.add_argument("--link-input", type=Path, action="append", default=[],
                        help="an extra assembly, C or object file to link into the native program "
                             "(repeatable; RAILGUN's AVX2 kernels)")
    parser.add_argument("--script-root", action="store_true",
                        help="build this file as a script: its root statements and root pilots "
                             "are the program, run in order (V3 script entries, bible 1.1); "
                             "imported modules keep strict root scope")
    parser.add_argument("--incremental", action="store_true",
                        help="link a multi-module program from one cached native object per module: "
                             "only modules whose text, or the text of a module they import (transitively), "
                             "or the build identity changed are lowered, borrow checked and compiled again "
                             "(the V4 compiler still reads and type checks the joined program)")
    parser.add_argument("--incremental-cache", type=Path, default=None,
                        help="directory of the --incremental object cache (default: build/v4_smoke/v4_incremental)")
    parser.add_argument("-g", "--debug-lines", action="store_true",
                        help="emit DWARF line tables (V3.5's LB10: a DISubprogram per task and a "
                             "file:line:column on every instruction, imported modules included)")
    parser.add_argument("--shared", action="store_true",
                        help="build a DLL (Windows) or .so (Linux) that exports the source's launched "
                             "@extern_callback tasks, instead of a program")
    parser.add_argument("--with-crates", action="store_true",
                        help="prepend the V4 crates in CRATE_ORDER (crate-sources.manifest) "
                             "to the sources; implies --bootstrap-root")
    parser.add_argument("--std-root", type=Path, default=None,
                        help="read `use std::...` modules from this folder (default: FREAK_HOME/std, "
                             "else this checkout's std/)")
    args = parser.parse_args()
    if args.std_root is not None:
        global STD_ROOT_OVERRIDE
        STD_ROOT_OVERRIDE = args.std_root.resolve()
    if args.script_root and (args.bootstrap_root or args.with_crates):
        parser.error("--script-root cannot be combined with --bootstrap-root or --with-crates")
    if args.incremental and args.emit_llvm:
        parser.error("--incremental links native objects; it cannot be combined with --emit-llvm")
    if args.debug_lines and (len(args.source) > 1 or args.with_crates):
        # Line tables name the files of one entry's module graph; a flattened
        # input is a temporary file with no source to point back at.
        parser.error("-g needs one entry source: flattened sources (several paths, --with-crates) have no file for line tables")
    if args.shared and args.incremental:
        parser.error("--shared cannot be combined with --incremental: cached objects are not position independent")
    if args.shared and not any(name in (args.target or host_target()) for name in ("-linux", "-windows")):
        parser.error("--shared builds a DLL for Windows or a .so for Linux")
    if args.incremental and args.debug_lines:
        # Cached module objects carry no record of debug metadata; keep the
        # two apart until the cache key names it.
        parser.error("-g cannot be combined with --incremental")
    if args.compiler is not None:
        os.environ[COMPILER_ENV] = str(args.compiler)
    clang = shutil.which("clang")
    if clang is None:
        parser.error("clang is required")
    for source in args.source:
        if not source.is_file():
            parser.error(f"source file does not exist: {source}")
    for link_input in args.link_input:
        if not link_input.is_file():
            parser.error(f"link input does not exist: {link_input}")
    sources = list(args.source)
    if args.with_crates:
        sources = [*checks.crate_paths(), *sources]
        args.bootstrap_root = True
    try:
        # Every original source, not only the build input, must survive the build.
        for source in sources:
            require_distinct_output(source, args.output)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    flattened = None
    if len(sources) > 1:
        # Real module loading is later work; until then the build input is
        # one file, and diagnostics map back to each original source. Each
        # build gets its own flat file, so concurrent builds never share one.
        flattened = FlattenedSource(sources)
        flat_root = checks.RUNTIME_BUILD_ROOT / "flatten"
        flat_root.mkdir(parents=True, exist_ok=True)
        handle, flat_name = tempfile.mkstemp(prefix=args.output.name + ".", suffix=".flat.fk", dir=flat_root)
        args.source = Path(flat_name)
        with os.fdopen(handle, "wb") as flat_file:
            flat_file.write(flattened.data)
        global annotate_diagnostics
        annotate_diagnostics = flattened.annotate
        print(f"v4-flattened sources={len(sources)} bytes={len(flattened.data)} input={args.source}")
    else:
        args.source = sources[0]
    try:
        return build(args, parser, clang, flattened, sources)
    finally:
        if flattened is not None and not os.environ.get("FREAK_V4_KEEP_FLAT"):
            args.source.unlink(missing_ok=True)


def build(args: argparse.Namespace, parser: argparse.ArgumentParser, clang: str, flattened: FlattenedSource | None,
          sources: list[Path]) -> int:
    target = args.target or host_target()
    wasm = target == "wasm32-unknown-wasip1"
    if not args.emit_llvm and target != host_target() and not wasm:
        parser.error("native linking currently supports the host TargetSpec and wasm32-unknown-wasip1; "
                     "use --emit-llvm for other cross targets")
    if wasm and not args.emit_llvm:
        wasm_error = wasm_target_module().linker_error(clang)
        if wasm_error:
            parser.error(wasm_error)
    try:
        require_distinct_output(args.source, args.output)
        require_supported_clang(clang)
        # A prebuilt compiler must survive the build too.
        prebuilt = prebuilt_compiler()
        if prebuilt is not None:
            require_distinct_output(prebuilt, args.output)
        compiler = bootstrap(clang, args.compiler_opt)
        root_mode = "bootstrap" if args.bootstrap_root else ("script" if args.script_root else "strict")
        incremental = getattr(args, "incremental", False) and not args.emit_llvm and not wasm
        compiler_output = ""
        if incremental:
            incremental_tool = incremental_module()
            identity = incremental_identity(args, clang, compiler, root_mode, target)
            # --keep-llvm asks for the whole program's text.
            reuse = incremental_tool.Reuse() if args.keep_llvm is not None else incremental_tool.plan_reuse(
                incremental_cache(args), args.output, identity)

            compiled_ns = 0

            def compile_units(planned) -> tuple[str, str]:
                nonlocal compiled_ns
                compiled_ns = time.time_ns()
                return emit_module_output(compiler, args.source, target, args.panic, root_mode=root_mode,
                                          units=flattened is None, reuse=tuple(planned.arguments()))

            try:
                module, compiler_output = compile_units(reuse)
            except RuntimeError:
                if not reuse.keys:
                    raise
                # Report errors from a compile of every body, as a clean build does.
                reuse = incremental_tool.Reuse()
                module, compiler_output = compile_units(reuse)
        elif args.shared:
            module = emit_module(compiler, args.source, target, args.panic, root_mode=root_mode,
                                 debug_lines=args.debug_lines, shared=True)
        elif args.debug_lines:
            module = emit_module(compiler, args.source, target, args.panic, root_mode=root_mode, debug_lines=True)
        elif root_mode != "strict":
            module = emit_module(compiler, args.source, target, args.panic, root_mode=root_mode)
        elif args.panic == "unwind":
            module = emit_module(compiler, args.source, target)
        else:
            module = emit_module(compiler, args.source, target, args.panic)
        # Compilation can take time; recheck an output that changed after the
        # initial preflight before creating directories, writing or linking.
        require_distinct_output(args.source, args.output)
        for source in sources:
            require_distinct_output(source, args.output)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        if args.keep_llvm is not None:
            require_keep_llvm_path(args.keep_llvm, [args.source, *sources, *args.link_input, args.output, compiler])
            args.keep_llvm.parent.mkdir(parents=True, exist_ok=True)
            args.keep_llvm.write_bytes(module.encode("utf-8"))
        if args.emit_llvm:
            llvm_path = args.output
            llvm_path.write_bytes(module.encode("utf-8"))
            with tempfile.TemporaryDirectory(prefix="freak-v4-verify-") as temporary:
                result = checks.run_with_heartbeat(
                    [clang, "--target=" + target, "-x", "ir", "-c", str(llvm_path),
                     "-o", str(Path(temporary) / "module.o")],
                    label="V4 LLVM verification", timeout_seconds=120, memory_limit_mb=1024,
                )
                if result.returncode != 0:
                    raise RuntimeError(f"LLVM verification failed:\n{result.stdout}{result.stderr}")
        if not args.emit_llvm:
            # Keep linker input separate from every requested output name,
            # including .ll and .LL executable paths on Windows.
            with tempfile.TemporaryDirectory(prefix="freak-v4-link-") as temporary:
                llvm_path = Path(temporary) / "module.ll"
                llvm_path.write_bytes(module.encode("utf-8"))
                linked = False
                if incremental:
                    try:
                        linked = incremental_link(args, clang, module, compiler_output, identity, reuse, compiled_ns)
                    except incremental_tool.Skipped as reason:
                        print(f"v4-incremental skip=off reason={reason}")
                        reuse = incremental_tool.Reuse()
                        module, compiler_output = compile_units(reuse)
                        llvm_path.write_bytes(module.encode("utf-8"))
                        linked = incremental_link(args, clang, module, compiler_output, identity, reuse, compiled_ns)
                if linked:
                    result = None
                elif wasm:
                    # One self-contained module: V4 core runtime plus FREAK's
                    # own WASI platform layer, no wasi-libc (wasm_target.py).
                    wasm_target_module().link(clang, llvm_path, args.output,
                                              checks.RUNTIME_BUILD_ROOT / "wasm_runtime",
                                              keep_debug=args.debug_lines)
                    result = None
                else:
                    # -g also reaches Clang: the runtime gets its own line
                    # tables, and on Darwin the driver keeps the module's
                    # (dsymutil) instead of dropping them with the object.
                    # A library compiles the runtime itself: the cached objects
                    # are a program's, not position independent.
                    result = checks.run_with_heartbeat(
                        [*shared_link_command(clang, llvm_path, args.output, tuple(args.link_input)),
                         *(("-g",) if args.debug_lines else ())] if args.shared else cached_native_link_command(
                            clang, llvm_path, args.output,
                            extra_cflags=("-g",) if args.debug_lines else (),
                            extra_sources=tuple(str(path) for path in args.link_input),
                        ),
                        label="V4 native link", timeout_seconds=120, memory_limit_mb=1024,
                    )
            if result is not None and result.returncode != 0:
                raise RuntimeError(f"LLVM native link failed:\n{result.stdout}{result.stderr}")
        print(f"built {args.output}")
    except RuntimeError as exc:
        message = str(exc)
        if flattened is not None:
            message = flattened.annotate(message)
        print(message, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
