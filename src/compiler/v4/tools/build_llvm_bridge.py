"""Build the B2 LLVM bridge probe: FREAK driving LLVM in process.

The pinned LLVM comes from llvm.lock. Pass --llvm-root to use an extracted
release instead (FREAK_LLVM_ROOT works too); otherwise the archive is
downloaded into build/llvm/, its SHA-256 checked, and only the C API
headers, llvm-config and the static libraries the bridge links are kept.

The probe (tools/llvm_bridge_probe.fk) is compiled to C by V3.5 like every
other V4 tool (v35_seed.py) and linked with llvm_bridge/*.c and LLVM's
static libraries for the core, the pass pipeline and the x86-64 and AArch64
targets. No LLVM pointer crosses into FREAK; see BACKEND_DELIVERY.md.

--v4 also builds tools/llvm_bridge_v4_probe.fk with V4 itself (build_v4.py):
V4 declares the bridge's entry points directly, with `lend word` parameters
lowered to (const char*, size_t), so it links freak_llvm_bridge.c without the
V3.5 word adapter.

    python src/compiler/v4/tools/build_llvm_bridge.py -o build/llvm_bridge_probe
    python src/compiler/v4/tools/build_llvm_bridge.py --check --v4
"""
from __future__ import annotations

import argparse
import hashlib
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import urllib.request
from pathlib import Path

import check_v4 as checks
import v35_seed

V4 = checks.V4_ROOT
LOCK = V4 / "llvm.lock"
BRIDGE = V4 / "llvm_bridge"
PROBE = V4 / "tools" / "llvm_bridge_probe.fk"
V4_PROBE = V4 / "tools" / "llvm_bridge_v4_probe.fk"
BRIDGE_SOURCES = (BRIDGE / "freak_llvm_bridge.c", BRIDGE / "freak_llvm_bridge_v35.c")
BRIDGE_HEADERS = (BRIDGE / "freak_llvm_bridge.h", BRIDGE / "freak_llvm_bridge_v35.h")
COMPONENTS = ("core", "analysis", "passes", "target", "x86", "aarch64", "webassembly")
ROOT_ENV = "FREAK_LLVM_ROOT"


def read_lock() -> tuple[str, dict[str, tuple[str, str]], str]:
    lines = LOCK.read_text(encoding="utf-8").splitlines()
    if not lines or lines[0] != "FREAK-V4-LLVM-LOCK-1":
        raise RuntimeError("llvm.lock has no FREAK-V4-LLVM-LOCK-1 header")
    version, url, assets = "", "", {}
    for line in lines[1:]:
        if not line.strip() or line.startswith("#"):
            continue
        fields = line.split()
        if fields[0] == "version" and len(fields) == 2:
            version = fields[1]
        elif fields[0] == "asset" and len(fields) == 4:
            assets[fields[1]] = (fields[2], fields[3])
        elif fields[0] == "url" and len(fields) == 2:
            url = fields[1]
        else:
            raise RuntimeError(f"llvm.lock: malformed line: {line}")
    if not version or not url or not assets:
        raise RuntimeError("llvm.lock needs version, url and at least one asset")
    for asset, _ in assets.values():
        if version not in asset:
            raise RuntimeError(f"llvm.lock: asset {asset} does not name version {version}")
    return version, assets, url


def host_key() -> str:
    machine = platform.machine().lower()
    arch = {"amd64": "x86_64", "x86_64": "x86_64", "arm64": "aarch64", "aarch64": "aarch64"}.get(machine, machine)
    system = {"linux": "linux", "darwin": "macos", "win32": "windows"}.get(sys.platform, sys.platform)
    return f"{system}-{arch}"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


# The trimmed tree's layout version, recorded in the stamp next to the
# archive's checksum: bump it whenever kept_member keeps something new, so a
# cached tree trimmed by the older rule is extracted again.
TRIM_VERSION = "trim-5"


# The LLVM C++ header directories the LLD shim's includes reach.
LLD_SHIM_HEADER_DIRS = ("ADT", "Support", "Demangle")


def kept_member(name: str) -> bool:
    """Headers, llvm-config, static libraries (LLVM's and LLD's), macOS's
    libLTO and Windows's LLVM-C.dll; nothing else is extracted."""
    parts = name.split("/", 1)
    if len(parts) != 2:
        return False
    rest = parts[1]
    return (rest.startswith("include/llvm-c/") or rest.startswith("include/llvm/Config/")
            or rest in ("bin/llvm-config", "bin/llvm-config.exe")
            # The macOS release libraries are LTO bitcode, which Apple's ld
            # reads only through the matching libLTO (as tools/irbuilder_cli.py).
            or rest == "lib/libLTO.dylib"
            # The Windows release ships MSVC static libraries, which the MinGW
            # toolchain cannot link; the bridge binds the C API DLL instead.
            or rest == "bin/LLVM-C.dll"
            or (rest.startswith("lib/libLLVM") and rest.endswith(".a"))
            # LLD's drivers and their headers, for linking in process (B3).
            # LLD has no C API: its shim is C++ against lld/Common/Driver.h,
            # which needs LLVM's ADT and Support headers (and what they include).
            or rest.startswith("include/lld/")
            or rest.startswith(tuple(f"include/llvm/{part}/" for part in LLD_SHIM_HEADER_DIRS))
            or (rest.startswith("lib/liblld") and rest.endswith(".a"))
            # LLD's LTO path (libLLVMLTO) calls into Polly where the release
            # links Polly statically (the Linux archive does).
            or (rest.startswith("lib/libPolly") and rest.endswith(".a"))
            # compiler-rt's start and end objects and builtins library, which
            # freak's own link plan (link_plan.py) puts around a program in
            # place of the ones Clang's driver would pick.
            or COMPILER_RT_MEMBER.fullmatch(rest) is not None)


# The compiler-rt files link_plan.py links from the pinned release: under
# lib/clang/<major>/lib/<target triple or "darwin">/.
COMPILER_RT_MEMBER = re.compile(
    r"lib/clang/[0-9]+/lib/[^/]+/(clang_rt\.crtbegin\.o|clang_rt\.crtend\.o|libclang_rt\.builtins\.a"
    r"|libclang_rt\.osx\.a)")


def fetch_llvm(work: Path) -> Path:
    version, assets, url = read_lock()
    key = host_key()
    if key not in assets:
        raise RuntimeError(f"llvm.lock pins no LLVM {version} archive for {key}; pass --llvm-root")
    asset, expected = assets[key]
    root = work / f"llvm-{version}-{key}"
    stamp = root / ".freak-llvm-sha256"
    stamped = f"{expected} {TRIM_VERSION}"
    if stamp.is_file() and stamp.read_text(encoding="utf-8").strip() == stamped:
        return root
    work.mkdir(parents=True, exist_ok=True)
    archive = work / asset
    if not archive.is_file() or sha256_file(archive) != expected:
        source = url.format(version=version, asset=asset)
        print(f"downloading {source}")
        partial = archive.with_suffix(archive.suffix + ".part")
        with urllib.request.urlopen(source, timeout=600) as response, partial.open("wb") as out:
            shutil.copyfileobj(response, out, 1 << 20)
        partial.replace(archive)
    actual = sha256_file(archive)
    if actual != expected:
        raise RuntimeError(f"LLVM archive checksum mismatch for {asset}: expected {expected}, got {actual}")
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True)
    with tarfile.open(archive, "r:*") as tar:
        for member in tar:
            if not kept_member(member.name) or not (member.isfile() or member.isdir()):
                continue
            relative = Path(member.name.split("/", 1)[1])
            if relative.is_absolute() or ".." in relative.parts:
                raise RuntimeError(f"unsafe path in LLVM archive: {member.name}")
            target = root / relative
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with tar.extractfile(member) as data, target.open("wb") as out:
                shutil.copyfileobj(data, out, 1 << 20)
            if relative.parts[0] == "bin":
                target.chmod(0o755)
    stamp.write_text(stamped + "\n", encoding="utf-8")
    return root


def llvm_config(root: Path, *arguments: str) -> list[str]:
    tool = root / "bin" / ("llvm-config.exe" if sys.platform == "win32" else "llvm-config")
    result = subprocess.run([str(tool), *arguments], capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(f"llvm-config {' '.join(arguments)} failed:\n{result.stderr}")
    return result.stdout.split()


# The macOS release libraries also want zstd, which LLVM only uses for
# compressed debug sections and profiles; the bridge never asks for either.
# Link the same "unavailable" entry points the V3.5 IRBuilder CLI links
# (tools/irbuilder_cli.py) instead of depending on a zstd install.
ZSTD_STUBS = checks.ROOT / "src" / "compiler" / "v3" / "llvm_builder" / "zstd_unavailable.c"


def zstd_stub_object() -> Path:
    out = checks.RUNTIME_BUILD_ROOT / "llvm_bridge_zstd_unavailable.o"
    if out.exists() and out.stat().st_mtime >= ZSTD_STUBS.stat().st_mtime:
        return out
    clang = shutil.which("clang")
    if clang is None:
        raise RuntimeError("clang is required")
    out.parent.mkdir(parents=True, exist_ok=True)
    built = subprocess.run([clang, "-c", "-O2", "-w", str(ZSTD_STUBS), "-o", str(out)],
                           capture_output=True, text=True, check=False)
    if built.returncode != 0:
        raise RuntimeError(f"the zstd stubs did not compile:\n{built.stderr}")
    return out


def system_libraries(root: Path) -> list[str]:
    """What LLVM's static libraries need from the system, by host."""
    if sys.platform == "darwin":
        lto = root / "lib" / "libLTO.dylib"
        if not lto.is_file():
            raise RuntimeError(f"{lto} is missing; fetch the pinned LLVM again")
        # Reuse compiled ThinLTO code between links; see tools/irbuilder_cli.py.
        cache = os.environ.get("FREAK_LTO_CACHE")
        cached = [f"-Wl,-cache_path_lto,{Path(cache).resolve()}"] if cache else []
        return ["-lz", "-lc++", f"-Wl,-lto_library,{lto}", *cached, str(zstd_stub_object())]
    if sys.platform == "win32":
        return ["-lpsapi", "-lshell32", "-lole32", "-luuid", "-ladvapi32", "-lntdll", "-lws2_32", "-lstdc++"]
    libraries = ["-lrt", "-ldl", "-lpthread", "-lm", "-lz", "-lstdc++"]
    # The release archive is built with zstd; link the shared one when no
    # development symlink is installed.
    for candidate in ("/usr/lib/x86_64-linux-gnu/libzstd.so", "/usr/lib/aarch64-linux-gnu/libzstd.so"):
        for path in (candidate, candidate + ".1"):
            if os.path.exists(path):
                return [*libraries, path]
    return [*libraries, "-lzstd"]


def link_libraries(root: Path) -> tuple[str, ...]:
    """LLVM's static libraries for the bridge's components, then the system's.
    None on Windows, where the bridge binds LLVM-C.dll at run time."""
    if sys.platform == "win32":
        return ()
    return (*llvm_config(root, "--libfiles", *COMPONENTS, "--link-static"), *system_libraries(root))


# Declared in llvm-c/Target.h through a per-target macro, so the header scan
# below cannot see them; these are the targets lb_init initialises.
TARGET_INITIALIZERS = [
    f"LLVMInitialize{target}{part}"
    for target in ("X86", "AArch64", "WebAssembly")
    for part in ("TargetInfo", "Target", "TargetMC", "AsmPrinter")
]
DYNAMIC_HEADER = "freak_lb_llvm_dynamic.h"


def write_dynamic_header(include: Path, out: Path) -> None:
    """Windows: bind every LLVM C function the bridge calls through
    LoadLibrary/GetProcAddress (the V3.5 IRBuilder's approach in
    tools/irbuilder_cli.py), as freak_lb_p_<name> pointers that the
    bridge's calls are redirected to."""
    declared = set(TARGET_INITIALIZERS)
    for header in (include / "llvm-c").rglob("*.h"):
        declared.update(re.findall(r"\b(LLVM[A-Z][A-Za-z0-9]*)\s*\((?!\s*\*)",
                                   header.read_text(encoding="utf-8", errors="replace")))
    # Core.h declares the LLVMIsA<Subclass> casts through
    # LLVM_FOR_EACH_VALUE_SUBCLASS: one macro(<Subclass>) line each.
    core = (include / "llvm-c" / "Core.h").read_text(encoding="utf-8", errors="replace")
    declared.update(f"LLVMIsA{name}" for name in re.findall(r"^\s*macro\((\w+)\)", core, re.M))
    used = set(re.findall(r"\b(LLVM[A-Z][A-Za-z0-9]*)\b", (BRIDGE / "freak_llvm_bridge.c").read_text(encoding="utf-8")))
    names = sorted(used & declared)
    lines = [
        "/* Generated by build_llvm_bridge.py: LLVM-C.dll bindings for freak_llvm_bridge.c. */",
        "#define WIN32_LEAN_AND_MEAN",
        "#define NOMINMAX",
        "#include <windows.h>",
        "",
        *(f"static __typeof__({name}) *freak_lb_p_{name};" for name in names),
        "",
        "static int freak_lb_dynamic_bind(const char *utf8_path) {",
        "    wchar_t wide[4096];",
        "    if (!MultiByteToWideChar(CP_UTF8, 0, utf8_path, -1, wide, 4096)) return 0;",
        "    HMODULE library = LoadLibraryExW(wide, NULL, LOAD_WITH_ALTERED_SEARCH_PATH);",
        "    if (!library) return 0;",
    ]
    for name in names:
        lines.append(f"    freak_lb_p_{name} = (__typeof__({name}) *)(void *)GetProcAddress(library, \"{name}\");")
        lines.append(f"    if (!freak_lb_p_{name}) return 0;")
    lines += ["    return 1;", "}", "", *(f"#define {name} (*freak_lb_p_{name})" for name in names)]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")


def bridge_compile_flags(root: Path) -> tuple[str, ...]:
    """What compiling freak_llvm_bridge.c needs: its headers, LLVM's and the
    pinned major; on Windows also the generated DLL bindings and the DLL's
    path."""
    include = llvm_config(root, "--includedir")[0]
    major = read_lock()[0].split(".")[0]
    flags = [f"-I{BRIDGE}", f"-I{include}", f"-DFREAK_LB_LLVM_MAJOR={major}"]
    if sys.platform == "win32":
        generated = checks.RUNTIME_BUILD_ROOT / "llvm_bridge_dynamic"
        write_dynamic_header(Path(include), generated / DYNAMIC_HEADER)
        dll = (root / "bin" / "LLVM-C.dll").resolve().as_posix()
        flags += ["-DFREAK_LB_DYNAMIC", f"-I{generated}", f'-DFREAK_LB_LLVM_DLL="{dll}"']
    return tuple(flags)


def check_llvm_version(root: Path) -> None:
    version, _, _ = read_lock()
    actual = llvm_config(root, "--version")
    if actual != [version]:
        raise RuntimeError(f"LLVM at {root} is {' '.join(actual)}, llvm.lock pins {version}")


def build(clang: str, root: Path, output: Path, opt: int) -> Path:
    check_llvm_version(root)
    libraries = link_libraries(root)
    built = v35_seed.build_tool(
        clang, PROBE, "llvm_bridge_probe", opt=opt,
        extra=("-include", str(BRIDGE / "freak_llvm_bridge_v35.h"), *bridge_compile_flags(root)),
        extra_sources=BRIDGE_SOURCES, key_files=(*BRIDGE_HEADERS, LOCK),
        libraries=libraries, source=PROBE.read_text(encoding="utf-8"),
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    if built.resolve() != output.resolve():
        shutil.copy2(built, output)
    return output


# Exact probe report, in order. Layout lines are the targets' own answers.
PROBE_EXPECTED = [
    "lb-probe llvm-major={major}",
    "lb-probe refused=second debug unit code -10",
    "lb-probe refused=duplicate switch case code -4",
    "lb-probe refused=non-constant switch case code -3",
    "lb-probe refused=debug location without debug info code -10",
    "lb-probe refused=unknown calling convention code -4",
    "lb-probe refused=calling convention on a value code -3",
    "lb-probe refused=type attribute without a type code -4",
    "lb-probe refused=alignment not a power of two code -4",
    "lb-probe refused=type attribute on a non-pointer code -3",
    "lb-probe refused=type ticket as value code -3",
    "lb-probe refused=load from a non-pointer code -3",
    "lb-probe refused=second terminator code -10",
    "lb-probe refused=mixed operand types code -3",
    "lb-probe refused=duplicate symbol code -4",
    "lb-probe refused=forged ticket code -2",
    "lb-probe refused=call argument type code -3",
    "lb-probe refused=call with too few arguments code -4",
    "lb-probe refused=unknown attribute code -4",
    "lb-probe verify=0",
    "lb-probe refused=debug function after verify code -10",
    "lb-probe optimize=0",
    "lb-probe object=0",
    "lb-probe ir=0",
    "lb-probe refused=released session code -1",
    "lb-probe refused=unterminated block code -7",
    "lb-probe refused=unknown triple code -6",
    "lb-probe layout x86_64-unknown-linux-gnu=size=16 align=8 offset1=8 ptr=8 i128-align=16",
    "lb-probe layout aarch64-unknown-linux-gnu=size=16 align=8 offset1=8 ptr=8 i128-align=16",
    "lb-probe layout aarch64-apple-darwin=size=16 align=8 offset1=8 ptr=8 i128-align=16",
    "lb-probe layout x86_64-w64-windows-gnu=size=16 align=8 offset1=8 ptr=8 i128-align=16",
    "lb-probe layout wasm32-unknown-wasip1=size=16 align=8 offset1=8 ptr=4 i128-align=16",
    "lb-probe live-sessions=0",
    "lb-probe failures=0",
]

# Calls every function the probe built; the object is linked into this.
DRIVER_C = r"""
#include <stdint.h>
#include <stdio.h>
int64_t probe_sum(int64_t);
int64_t probe_max(int64_t, int64_t);
int64_t probe_call(int64_t);
double probe_scale(int64_t);
int64_t probe_pair_sum(const int64_t*);
int64_t probe_hello(void);
int64_t probe_classify(int64_t);
int64_t probe_twice(int64_t);
int64_t probe_byval_outer(int64_t, int64_t);
struct probe_triple { int64_t a, b, c; };
struct probe_triple probe_make_triple(int64_t);
int main(void) {
    int64_t pair[2] = { 40, 2 };
    struct probe_triple triple = probe_make_triple(7);
    printf("sum %lld %lld %lld\n", (long long)probe_sum(10), (long long)probe_sum(1), (long long)probe_sum(-5));
    printf("max %lld %lld\n", (long long)probe_max(-3, 4), (long long)probe_max(9, 2));
    printf("call %lld\n", (long long)probe_call(4));
    printf("scale %.2f\n", probe_scale(3));
    printf("pair %lld\n", (long long)probe_pair_sum(pair));
    printf("classify %lld %lld %lld %lld\n", (long long)probe_classify(1), (long long)probe_classify(2),
           (long long)probe_classify(5), (long long)probe_classify(3));
    printf("twice %lld\n", (long long)probe_twice(5));
    printf("byval %lld\n", (long long)probe_byval_outer(40, 2));
    printf("triple %lld %lld %lld\n", (long long)triple.a, (long long)triple.b, (long long)triple.c);
    fflush(stdout);
    printf("hello %lld\n", (long long)probe_hello());
    return 0;
}
"""
DRIVER_EXPECTED = ("sum 55 1 1\nmax 4 9\ncall 14\nscale 7.50\npair 42\nclassify 10 20 50 -1\ntwice 30\n"
                   "byval 42\ntriple 7 14 21\nhello from the LLVM bridge\nhello 7\n")


def check(clang: str, probe: Path) -> None:
    """Run the probe at O0..O3 on the host and link and run its object."""
    from build_v4 import host_target

    major = read_lock()[0].split(".")[0]
    expected = [line.format(major=major) for line in PROBE_EXPECTED]
    triple = host_target()
    work = checks.RUNTIME_BUILD_ROOT / "llvm_bridge"
    work.mkdir(parents=True, exist_ok=True)
    driver = work / "driver.c"
    driver.write_text(DRIVER_C, encoding="utf-8")
    for level in range(4):
        out = work / f"O{level}"
        if out.exists():
            shutil.rmtree(out)
        out.mkdir()
        ran = checks.run_with_heartbeat([str(probe), str(out), triple, str(level)],
                                        label=f"LLVM bridge probe O{level}", timeout_seconds=120, memory_limit_mb=1024)
        lines = ran.stdout.splitlines()
        if ran.returncode != 0 or lines != expected or ran.stderr:
            raise RuntimeError(f"LLVM bridge probe O{level} report differs:\n{ran.stdout}{ran.stderr}")
        executable = out / ("driver.exe" if sys.platform == "win32" else "driver")
        linked = checks.run_with_heartbeat([clang, "-w", str(driver), str(out / "probe.o"), "-o", str(executable)],
                                           label=f"LLVM bridge object link O{level}", timeout_seconds=120, memory_limit_mb=512)
        if linked.returncode != 0:
            raise RuntimeError(f"LLVM bridge object did not link at O{level}:\n{linked.stdout}{linked.stderr}")
        executed = checks.run_with_heartbeat([str(executable)], label=f"LLVM bridge object run O{level}",
                                             timeout_seconds=30, memory_limit_mb=128)
        if executed.returncode != 0 or executed.stdout.replace("\r\n", "\n") != DRIVER_EXPECTED:
            raise RuntimeError(f"LLVM bridge object misbehaved at O{level}:\n{executed.stdout}{executed.stderr}")
        module = (out / "probe.ll").read_text(encoding="utf-8")
        if f'target triple = "{triple}"' not in module or "@probe_sum" not in module:
            raise RuntimeError(f"LLVM bridge module text at O{level} lacks its triple or functions")
        wanted = ['!DISubprogram(name: "probe_classify"', '"Debug Info Version"', "emissionKind: LineTablesOnly",
                  "sret(%freak.probe.Triple)", "dereferenceable(16)"]
        if level == 0:  # before inlining and switch lowering
            wanted += ["switch i64", "fastcc", "byval(%freak.probe.Pair)", "!DILocation(line: 44, column: 9"]
        missing = [text for text in wanted if text not in module]
        if missing:
            raise RuntimeError(f"LLVM bridge module text at O{level} lacks {missing}")
        print(f"LLVM bridge: O{level} probe report exact, object links and runs on {triple}")


def build_v4_probe(clang: str, root: Path, output: Path) -> Path:
    """Build the V4 probe with V4 and link it with the bridge, no V3.5 adapter."""
    from build_v4 import native_link_command

    check_llvm_version(root)
    libraries = link_libraries(root)
    output.parent.mkdir(parents=True, exist_ok=True)
    module = output.with_suffix(".ll")
    module.unlink(missing_ok=True)
    emitted = checks.run_with_heartbeat(
        [sys.executable, str(V4 / "tools" / "build_v4.py"), str(V4_PROBE), "-o", str(module), "--emit-llvm"],
        label="V4 LLVM bridge probe module", timeout_seconds=1800, memory_limit_mb=2048,
    )
    if emitted.returncode != 0 or not module.exists():
        raise RuntimeError(f"V4 could not build the LLVM bridge probe:\n{emitted.stdout}{emitted.stderr}")
    command = native_link_command(clang, module, output)
    at = command.index("-o")
    command[at:at] = [str(BRIDGE / "freak_llvm_bridge.c"), *bridge_compile_flags(root)]
    command += libraries
    linked = checks.run_with_heartbeat(command, label="V4 LLVM bridge probe link", timeout_seconds=600,
                                       memory_limit_mb=2048)
    if linked.returncode != 0 or not output.exists():
        raise RuntimeError(f"V4 LLVM bridge probe did not link:\n{linked.stdout}{linked.stderr}")
    return output


# Exact V4 probe report, in order.
V4_PROBE_EXPECTED = [
    "lb-v4 llvm-major={major}",
    "lb-v4 struct-size=24",
    "lb-v4 banner-bytes=9",
    "lb-v4 refused=duplicate symbol code -4",
    "lb-v4 refused=unknown attribute code -4",
    "lb-v4 refused=forged ticket code -2",
    "lb-v4 verify=0",
    "lb-v4 optimize=0",
    "lb-v4 object=0",
    "lb-v4 ir=0",
    "lb-v4 refused=released session code -1",
    "lb-v4 wasm-ptr=4",
    "lb-v4 refused=unknown optimisation level code -4",
    "lb-v4 wasm-optimize-oz=0",
    "lb-v4 wasm-object=0",
    "lb-v4 refused=unknown triple code -6",
    "lb-v4 live-sessions=0",
    "lb-v4 failures=0",
]

V4_DRIVER_C = r"""
#include <stdint.h>
#include <stdio.h>
#include <string.h>
int64_t v4_triangle(int64_t);
int64_t v4_scaled(int64_t);
extern const char v4_banner[];
int main(void) {
    printf("triangle %lld %lld %lld\n", (long long)v4_triangle(10), (long long)v4_triangle(0),
           (long long)v4_triangle(-3));
    printf("scaled %lld\n", (long long)v4_scaled(4));
    printf("banner %d\n", memcmp(v4_banner, "V4\0bridge", 9) == 0);
    return 0;
}
"""
V4_DRIVER_EXPECTED = "triangle 55 0 0\nscaled 240\nbanner 1\n"


TEXT_DRIVER = BRIDGE / "freak_lb_text_driver.c"


def build_text_driver(clang: str, root: Path, output: Path) -> Path:
    """The in-process route's driver (.ll in, object out), plain C on the bridge.

    Rebuilt only when it is older than its sources, the bridge headers or
    llvm.lock, or was built with other flags (another LLVM root; on Windows
    the flags carry the DLL's absolute path), since linking static LLVM
    takes a while."""
    check_llvm_version(root)
    command = [clang, "-O1", "-w", *bridge_compile_flags(root),
               str(TEXT_DRIVER), str(BRIDGE / "freak_llvm_bridge.c"), *link_libraries(root), "-o", str(output)]
    identity = output.with_name(output.name + ".command")
    inputs = (TEXT_DRIVER, BRIDGE / "freak_llvm_bridge.c", BRIDGE / "freak_llvm_bridge.h", LOCK)
    if (output.exists() and identity.is_file() and identity.read_text(encoding="utf-8") == "\n".join(command)
            and all(path.stat().st_mtime <= output.stat().st_mtime for path in inputs)):
        return output
    output.parent.mkdir(parents=True, exist_ok=True)
    identity.unlink(missing_ok=True)
    built = checks.run_with_heartbeat(
        command,
        label="LLVM bridge text driver", timeout_seconds=600, memory_limit_mb=4096,
    )
    if built.returncode != 0:
        raise RuntimeError(f"the LLVM bridge text driver did not build:\n{built.stdout}{built.stderr}")
    identity.write_text("\n".join(command), encoding="utf-8")
    return output


LLD_SHIM = BRIDGE / "freak_lld_shim.cpp"
LINK_DRIVER = BRIDGE / "freak_lb_link_driver.c"

# The LLD drivers each host links (freak_lld_shim.cpp's FREAK_LLD_* macros)
# and their libraries: a host links the format it produces natively plus
# wasm. COFF also needs libxml2 off Windows, so it waits for the Windows
# host, where the release's libraries are MSVC objects (see link_libraries).
LLD_HOST_DRIVERS = {
    "linux": (("FREAK_LLD_ELF",), ("lldELF", "lldWasm", "lldCommon")),
    "darwin": (("FREAK_LLD_MACHO",), ("lldMachO", "lldWasm", "lldCommon")),
}


# Resource envelope for each of build_link_driver's three steps (shim
# compile, driver compile, static link). The link dominates: on Linux x86-64
# (4 cores, system linker through Clang) it took 11 s and 0.8 GiB peak while
# linking every static LLVM library into a 140 MB program. The budget is
# about 80x that time and 7x that memory so a cold, slower CI runner (or a
# linker hungrier than the one measured, such as ld64 on macOS) still fits on
# a 16 GiB GitHub runner; raise them only if a host's measured link needs it.
LLD_DRIVER_BUILD_TIMEOUT_SECONDS = 900
LLD_DRIVER_BUILD_MEMORY_MIB = 6144


def lld_host() -> str:
    host = "darwin" if sys.platform == "darwin" else ("linux" if sys.platform.startswith("linux") else sys.platform)
    if host not in LLD_HOST_DRIVERS:
        raise RuntimeError(f"LLD in process is not built on {sys.platform} yet (B3)")
    return host


def build_link_driver(clang: str, root: Path, output: Path) -> Path:
    """LLD in process as a command (`freak_lb_link_driver <ld.lld|ld64.lld|
    wasm-ld> args...`): the C++ shim over lld::lldMain, the host's LLD
    drivers and every static LLVM library they reach (LLD's LTO path pulls in
    most of LLVM). Rebuilt like the text driver."""
    return _build_lld_program(clang, root, output, LINK_DRIVER, with_bridge=False, label="LLD link driver")


BUILD_DRIVER = BRIDGE / "freak_lb_build_driver.c"


def build_build_driver(clang: str, root: Path, output: Path) -> Path:
    """`freak_lb_build <triple> <level> <module.ll> <program> [object...]`:
    the module made an object in process (the bridge) and the program linked
    by LLD in process with freak's own link plan, so no Clang takes part
    (B3, CI-only build of freak build --v4). Next to the program, put a
    compiler-rt/ directory with compiler-rt's crtbegin, crtend and builtins
    (install_compiler_rt), or set FREAK_LB_COMPILER_RT. Linux glibc only."""
    return _build_lld_program(clang, root, output, BUILD_DRIVER, with_bridge=True, label="LLVM build driver")


def install_compiler_rt(root: Path, program: Path) -> Path:
    """Copy the host's compiler-rt crtbegin, crtend and builtins from the
    pinned LLVM to compiler-rt/ next to `program` (where freak_lb_build looks
    for them, as a shipped layout would carry them)."""
    import link_plan  # sibling tool; imported here so this module loads without it
    source = link_plan.compiler_rt_dir(root, link_plan.host_elf_target())
    destination = program.parent / "compiler-rt"
    destination.mkdir(parents=True, exist_ok=True)
    for name in (link_plan.CRT_BEGIN, link_plan.CRT_END, link_plan.BUILTINS):
        shutil.copy2(source / name, destination / name)
    return destination


def _build_lld_program(clang: str, root: Path, output: Path, main_source: Path, *, with_bridge: bool,
                       label: str) -> Path:
    """A C program over the LLD shim (and, with_bridge, the LLVM bridge):
    the host's LLD drivers and every static LLVM library they reach. Rebuilt
    only when its sources, headers or llvm.lock are newer, or its commands
    changed."""
    check_llvm_version(root)
    macros, lld_libraries = LLD_HOST_DRIVERS[lld_host()]
    include = llvm_config(root, "--includedir")[0]
    libdir = Path(llvm_config(root, "--libdir")[0])
    # llvm-config lists every library the release was built with; the trimmed
    # tree keeps the static ones, so skip any that is not there.
    llvm_libraries = [path for path in llvm_config(root, "--libfiles", "all", "--link-static") if Path(path).is_file()]
    work = output.parent / (output.stem + "-objects")
    shim_object = work / "freak_lld_shim.o"
    main_object = work / (main_source.stem + ".o")
    bridge_object = work / "freak_llvm_bridge.o"
    c_flags = [*bridge_compile_flags(root)] if with_bridge else [f"-I{BRIDGE}"]
    commands = [
        [clang, "--driver-mode=g++", "-c", "-O1", "-w", "-std=c++17", "-fno-exceptions", "-fno-rtti",
         *(f"-D{macro}" for macro in macros), f"-I{BRIDGE}", f"-I{include}", str(LLD_SHIM), "-o", str(shim_object)],
        [clang, "-c", "-O1", "-w", *c_flags, str(main_source), "-o", str(main_object)],
    ]
    objects = [main_object]
    if with_bridge:
        commands.append([clang, "-c", "-O1", "-w", *c_flags, str(BRIDGE / "freak_llvm_bridge.c"), "-o",
                         str(bridge_object)])
        objects.append(bridge_object)
    commands.append([clang, "--driver-mode=g++", *(str(path) for path in objects), str(shim_object),
                     *(str(libdir / f"lib{name}.a") for name in lld_libraries), *llvm_libraries,
                     *system_libraries(root), "-o", str(output)])
    identity = output.with_name(output.name + ".command")
    signature = "\n\n".join("\n".join(command) for command in commands)
    inputs = (LLD_SHIM, BRIDGE / "freak_lld_shim.h", main_source, LOCK,
              *((BRIDGE / "freak_llvm_bridge.c", BRIDGE / "freak_llvm_bridge.h") if with_bridge else ()))
    if (output.exists() and identity.is_file() and identity.read_text(encoding="utf-8") == signature
            and all(path.stat().st_mtime <= output.stat().st_mtime for path in inputs)):
        return output
    work.mkdir(parents=True, exist_ok=True)
    identity.unlink(missing_ok=True)
    for step, command in enumerate(commands):
        step_label = f"{label} (step {step + 1} of {len(commands)})"
        built = checks.run_with_heartbeat(command, label=step_label, timeout_seconds=LLD_DRIVER_BUILD_TIMEOUT_SECONDS,
                                          memory_limit_mb=LLD_DRIVER_BUILD_MEMORY_MIB)
        if built.returncode != 0:
            raise RuntimeError(f"the {step_label} did not build:\n{built.stdout}{built.stderr[-4000:]}")
    identity.write_text(signature, encoding="utf-8")
    return output


# What the wasm runtime objects are built with (wasm_target.runtime_objects:
# Clang 18's generic CPU). The bridge must match them exactly, or wasm-ld
# --fatal-warnings refuses the link.
WASM_FEATURES = {"+mutable-globals", "+sign-ext"}


def wasm_uleb(data: bytes, at: int) -> tuple[int, int]:
    value = shift = 0
    while True:
        byte = data[at]
        at += 1
        value |= (byte & 0x7F) << shift
        shift += 7
        if byte < 0x80:
            return value, at


def wasm_custom_section(data: bytes, wanted: str) -> bytes | None:
    """The payload of the named custom section of a wasm object, if any."""
    at = 8
    while at < len(data):
        section, at = data[at], at + 1
        size, at = wasm_uleb(data, at)
        end = at + size
        if section == 0:
            length, name_at = wasm_uleb(data, at)
            if data[name_at:name_at + length] == wanted.encode():
                return data[name_at + length:end]
        at = end
    return None


def check_wasm_object(path: Path, module: str) -> None:
    """A wasm32 object with exactly the runtime's features and a target data layout."""
    data = path.read_bytes()
    if data[:8] != b"\0asm\x01\0\0\0":
        raise RuntimeError(f"{path} is not a wasm object")
    payload = wasm_custom_section(data, "target_features")
    if payload is None:
        raise RuntimeError(f"{path} has no target_features section")
    count, at = wasm_uleb(payload, 0)
    features = set()
    for _ in range(count):
        prefix = chr(payload[at])
        length, at = wasm_uleb(payload, at + 1)
        features.add(prefix + payload[at:at + length].decode())
        at += length
    if features != WASM_FEATURES:
        raise RuntimeError(f"{path} target_features {sorted(features)}, the runtime objects use {sorted(WASM_FEATURES)}")
    if b"v4_triangle" not in data:
        raise RuntimeError(f"{path} does not define v4_triangle")
    if 'target triple = "wasm32-unknown-wasip1"' not in module or 'target datalayout = "e-m:e-p:32:32' not in module:
        raise RuntimeError("wasm32 module text lacks its triple or the target's data layout")


def check_v4(clang: str, probe: Path) -> None:
    """Run the V4-built probe at O0..O3 and link and run its object."""
    from build_v4 import host_target

    major = read_lock()[0].split(".")[0]
    expected = [line.format(major=major) for line in V4_PROBE_EXPECTED]
    triple = host_target()
    work = checks.RUNTIME_BUILD_ROOT / "llvm_bridge_v4"
    work.mkdir(parents=True, exist_ok=True)
    driver = work / "driver.c"
    driver.write_text(V4_DRIVER_C, encoding="utf-8")
    for level in range(4):
        out = work / f"O{level}"
        if out.exists():
            shutil.rmtree(out)
        out.mkdir()
        ran = checks.run_with_heartbeat([str(probe), str(out), triple, str(level)],
                                        label=f"V4 LLVM bridge probe O{level}", timeout_seconds=120,
                                        memory_limit_mb=1024)
        if ran.returncode != 0 or ran.stdout.replace("\r\n", "\n").splitlines() != expected or ran.stderr:
            raise RuntimeError(f"V4 LLVM bridge probe O{level} report differs:\n{ran.stdout}{ran.stderr}")
        executable = out / ("driver.exe" if sys.platform == "win32" else "driver")
        linked = checks.run_with_heartbeat([clang, "-w", str(driver), str(out / "v4_probe.o"), "-o", str(executable)],
                                           label=f"V4 LLVM bridge object link O{level}", timeout_seconds=120,
                                           memory_limit_mb=512)
        if linked.returncode != 0:
            raise RuntimeError(f"V4 LLVM bridge object did not link at O{level}:\n{linked.stdout}{linked.stderr}")
        executed = checks.run_with_heartbeat([str(executable)], label=f"V4 LLVM bridge object run O{level}",
                                             timeout_seconds=30, memory_limit_mb=128)
        if executed.returncode != 0 or executed.stdout.replace("\r\n", "\n") != V4_DRIVER_EXPECTED:
            raise RuntimeError(f"V4 LLVM bridge object misbehaved at O{level}:\n{executed.stdout}{executed.stderr}")
        module = (out / "v4_probe.ll").read_text(encoding="utf-8")
        # Names and the NUL-holding bytes arrive exactly as V4 lent them.
        wanted = [f'target triple = "{triple}"', "@v4_triangle", "@v4_scaled",
                  "@v4_banner = ", 'constant [9 x i8] c"V4\\00bridge"', 'source_filename = "freak_bridge_v4_probe"']
        if level == 0:
            wanted.append("phi i64")
        missing = [text for text in wanted if text not in module]
        if missing:
            raise RuntimeError(f"V4 LLVM bridge module text at O{level} lacks {missing}")
        check_wasm_object(out / "v4_probe.wasm.o", (out / "v4_probe.wasm.ll").read_text(encoding="utf-8"))
        print(f"LLVM bridge: V4 probe O{level} report exact, object links and runs on {triple}; wasm32 object checked")


def resolve_root(argument: Path | None) -> Path:
    if argument is not None:
        return argument.resolve()
    if os.environ.get(ROOT_ENV):
        return Path(os.environ[ROOT_ENV]).resolve()
    return fetch_llvm(checks.ROOT / "build" / "llvm")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("-o", "--output", type=Path, default=checks.ROOT / "build" / "llvm_bridge_probe")
    parser.add_argument("--llvm-root", type=Path, default=None,
                        help=f"an extracted LLVM release matching llvm.lock (or set {ROOT_ENV})")
    parser.add_argument("--opt", type=int, choices=(0, 1, 2, 3), default=0,
                        help="C optimization level for the probe (default: 0)")
    parser.add_argument("--fetch-only", action="store_true", help="download and trim LLVM, then stop")
    parser.add_argument("--trim-version", action="store_true",
                        help="print what the trimmed tree's stamp records besides the checksum (CI cache keys), then stop")
    parser.add_argument("--check", action="store_true",
                        help="also run the probe at O0..O3 and link and run its object (the B2 gate)")
    parser.add_argument("--v4", action="store_true",
                        help="also build the V4-native probe with V4 (and run it with --check)")
    parser.add_argument("--v4-output", type=Path, default=checks.ROOT / "build" / "llvm_bridge_v4_probe")
    parser.add_argument("--build-driver", type=Path, default=None, metavar="PROGRAM",
                        help="build freak_lb_build (compile and link a V4 program with no Clang) at PROGRAM, with "
                             "compiler-rt/ beside it, then stop (Linux glibc)")
    args = parser.parse_args()
    if args.trim_version:
        print(TRIM_VERSION)
        return 0
    clang = shutil.which("clang")
    if clang is None:
        parser.error("clang is required")
    try:
        root = resolve_root(args.llvm_root)
        if args.fetch_only:
            print(f"llvm {root}")
            return 0
        if args.build_driver is not None:
            program = build_build_driver(clang, root, args.build_driver.resolve())
            install_compiler_rt(root, program)
            print(f"built {program}")
            return 0
        build(clang, root, args.output, args.opt)
        if args.check:
            check(clang, args.output)
        if args.v4:
            build_v4_probe(clang, root, args.v4_output)
            if args.check:
                check_v4(clang, args.v4_output)
            print(f"built {args.v4_output}")
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(f"built {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
