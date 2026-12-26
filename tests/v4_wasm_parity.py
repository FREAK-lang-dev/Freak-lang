"""V4 wasm lane: every runnable V4 example must behave identically as a
native program and as a wasm32-unknown-wasip1 module run under Node's WASI.

For each src/compiler/v4/examples/*.fk with a native build, the lane builds
the host binary and the .wasm with the same V4 compiler, runs both, and
compares exit status, stdout and stderr byte for byte. A generated program
adds number formatting edge cases (the platform layer's own %g), and another
parses numbers through word_to_num (its strtod), and a third reads files
through WASI preopens (fs::read). A C probe linked against the platform
layer alone checks the host services no V4 std surface reaches yet:
environment, clocks and randomness. Examples the
host cannot build are reported and skipped; an example that builds natively
but not as wasm, or that behaves differently, fails the lane.

Needs clang 18+ with wasm-ld (lld) and Node 20+. FREAK_WASM_LANE_SHOW=1
also prints each passing program's stdout. --in-process compiles every
wasm module with the LLVM bridge (the pinned LLVM, in process) instead of
Clang, and links it with LLD's wasm driver in process (the bridge's link
driver, B3) where that is built (Linux and macOS), else with wasm-ld. The
Clang route stays the default.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
V4_ROOT = ROOT / "src" / "compiler" / "v4"
sys.path.insert(0, str(V4_ROOT / "tools"))
sys.path.insert(0, str(ROOT))

import build_v4  # noqa: E402
import check_v4  # noqa: E402
import wasm_target  # noqa: E402

RUNNER = V4_ROOT / "wasm" / "run_wasi.mjs"
WASM = wasm_target.TRIPLE

# Examples whose wasm build must stop with this reason. Each is a boundary
# that is right on the four 64-bit targets and wrong on wasm32, so the lane
# pins the refusal instead of skipping the example.
WASM_FENCED = {
    # c_isize callbacks: ssize_t is 32-bit on wasm32 (Web lane W5).
    "indirect_calls": "pointer-sized C integers at this C boundary are not yet supported on wasm32-unknown-wasip1",
    # Declares runtime helpers that take int64_t as c_isize (ssize_t).
    "literal_say": "function signature mismatch: freak_llvm_process_args_count",
    # V3.5's math:: builtins call libm, which the wasm32 runtime lacks.
    "std_math3d_native": "undefined symbol: freak_v4_math_",
    # V3.5's time::, process:: and fs:: builtins (but process::exit) have no
    # WASI clock, process or file layer yet.
    "std_system_native": "undefined symbol: freak_v4_time_now_ms",
    # V3.5's directory and shell builtins need the same missing layer.
    "std_shell_native": "undefined symbol: freak_v4_fs_make_dir",
    "std_command_native": "undefined symbol: freak_v4_process_command_",
    "std_fs_checked_native": "undefined symbol: freak_v4_fs_",
    "std_tcp_native": "undefined symbol: freak_v4_tcp_",
    # V3.5's json_document:: table and http_server:: event loop live in
    # freak_runtime.c too; the server example's ByteBuffer and TCP client
    # calls fail first (wasm-ld stops listing before the server's).
    "std_json_document_native": "undefined symbol: freak_v4_json_document_",
    "std_http_server_native": "undefined symbol: freak_v4_byte_buffer_",
    # oni stacks and their switches live there as well; wasm32 has neither.
    "oni_native": "undefined symbol: freak_v4_byte_buffer_",
    # V3.5's word_builder:: table lives in freak_runtime.c, which the wasm32
    # runtime does not link.
    "std_algorithm_native": "undefined symbol: freak_v4_word_builder_",
    "std_string_native": "undefined symbol: freak_v4_word_builder_",
    # std::json builds with word_builder:: and ByteBuffer from that file too.
    "std_json_native": "undefined symbol: freak_v4_byte_buffer_",
    "std_json_scale_native": "undefined symbol: freak_v4_byte_buffer_",
    "std_json_nul_native": "undefined symbol: freak_v4_byte_buffer_",
    "script_entry_std_state": "undefined symbol: freak_v4_byte_buffer_",
    # std::http splits responses with ByteBuffer and needs the TCP layer.
    "std_http_native": "undefined symbol: freak_v4_byte_buffer_",
    # V3.5's ByteBuffer table, OS random source and crypto bridges live in
    # freak_runtime.c too (the Web lane's W4 host split brings random).
    "std_bytes_native": "undefined symbol: freak_v4_byte_buffer_",
    "v35_input_bytes_native": "undefined symbol: freak_v4_byte_buffer_",
    "std_random_native": "undefined symbol: freak_os_random_",
    "std_crypto_native": "undefined symbol: freak_crypto_",
}

# W8 size budgets, in bytes of the linked .wasm (stripped, -Oz). The Web
# lane promises hello world in 16 KB (the scoping doc's target; it was 6 KB
# when the gate landed), so runtime growth that drags every module up shows
# here first. Raise a budget only on purpose, with the reason in its PR. The
# kaze counter budget (100 KB raw / 40 KB brotli) joins when kaze exists.
WASM_SIZE_BUDGETS = {
    "hello_world": 16 * 1024,
}

# Output lines that are right to differ: target facts such as pointer size.
# Each entry is (0-based stdout line, native text, wasm32 text); the native
# line must still read as pinned, so a moved line fails instead of hiding.
WASM_TARGET_LINES = {
    # say size_of<*mut Cell>(): 8 on the 64-bit host, 4 on wasm32.
    "raw_alloc_native": [(6, b"8", b"4")],
}

# Programs that only need to compile: the host build must emit and the wasm
# build must stop at the fence. They declare C functions nothing defines, so
# they are never linked or run.
WASM_FENCE_SOURCES = {
    # A C factory returning a function pointer whose own signature uses a
    # pointer-sized alias: the indirect call has no 32-bit shim.
    "ptrsize_fn_pointer_factory": ("""extern [C] {
    task ps_get_counter() -> extern [C] task() -> std::ffi::c_isize
}

task main() -> int {
    trust me "never linked" {
        pilot counter = ps_get_counter()
        give back counter()
    }
    give back 0
}
""", "pointer-sized C integers in a C function pointer type are not yet supported on wasm32-unknown-wasip1"),
    # The same pointer as a parameter of an ordinary FREAK task.
    "ptrsize_fn_pointer_param": ("""task call_it(cb: extern [C] task(n: std::ffi::c_size) -> int) -> int {
    trust me "never linked" { give back cb(3) }
    give back 0
}

task main() -> int {
    give back 0
}
""", "pointer-sized C integers in a C function pointer type are not yet supported on wasm32-unknown-wasip1: call_it"),
    # A user alias of c_size at a C boundary: the shim reads the spelled
    # surface, so the alias would keep the 64-bit carrier.
    "ptrsize_user_alias": ("""alias Size = std::ffi::c_size

extern [C] {
    task ps_alloc(n: Size) -> *mut tiny
}

task main() -> int {
    trust me "never linked" { pilot p = ps_alloc(8) }
    give back 0
}
""", "pointer-sized C integers behind a pointer, alias or aggregate are not yet supported on wasm32-unknown-wasip1: std::ffi::c_size"),
    # A raw pointer to C size_t storage would load and store 8 bytes.
    "ptrsize_raw_pointee": ("""extern [C] {
    task ps_sizes() -> *mut std::ffi::c_size
}

task main() -> int {
    trust me "never linked" { pilot p = ps_sizes() }
    give back 0
}
""", "pointer-sized C integers behind a pointer, alias or aggregate are not yet supported on wasm32-unknown-wasip1: std::ffi::c_size"),
    "ptrsize_shape_behind_pointer": ("""@layout(C)
shape Buf {
    n: std::ffi::c_size
}

extern [C] {
    task ps_fill(b: *mut Buf) -> void
}

task main() -> int {
    give back 0
}
""", "pointer-sized C integers behind a pointer, alias or aggregate are not yet supported on wasm32-unknown-wasip1: std::ffi::c_size"),
    # Both spellings are i64 on the host, so only wasm32 sees the clash:
    # one shared shim cannot widen a c_size and a c_isize return.
    "ptrsize_duplicate_symbol": ("""extern [C] {
    @link_name("ps_count")
    task ps_count_signed() -> std::ffi::c_isize
    @link_name("ps_count")
    task ps_count_size() -> std::ffi::c_size
}

task main() -> int {
    trust me "never linked" {
        pilot a = ps_count_signed()
        pilot b = ps_count_size()
    }
    give back 0
}
""", "native declaration symbol has incompatible signatures on wasm32-unknown-wasip1: @ps_count"),
    "ptrsize_size_of_shape": ("""@layout(C)
shape Buf {
    n: std::ffi::c_size
}

task main() -> int {
    say size_of<Buf>()
    give back 0
}
""", "pointer-sized C integers as a raw memory type argument are not yet supported on wasm32-unknown-wasip1: std::ffi::c_size"),
    "ptrsize_size_of": ("""task main() -> int {
    say size_of<std::ffi::c_size>()
    give back 0
}
""", "pointer-sized C integers as a raw memory type argument are not yet supported on wasm32-unknown-wasip1: std::ffi::c_size"),
    "ptrsize_align_of": ("""task main() -> int {
    say align_of<std::ffi::c_isize>()
    give back 0
}
""", "pointer-sized C integers as a raw memory type argument are not yet supported on wasm32-unknown-wasip1: std::ffi::c_isize"),
}

# word_to_num in bootstrap root mode: the extracted freak_word_to_num over
# the platform layer's strtod must parse exactly like glibc (round-half-even
# on the decimal value, subnormals, overflow, inf/nan, partial parses).
WORD_TO_NUM_SOURCE = """task main() -> int {
    say word_to_num("2.5") + 1.0
    say word_to_num("0.1")
    say word_to_num("123.456")
    say word_to_num("  -7.25e3")
    say word_to_num("1e23")
    say word_to_num("9007199254740993")
    say word_to_num("2.2250738585072011e-308")
    say word_to_num("4.9406564584124654e-324")
    say word_to_num("2.4703282292062327e-324")
    say word_to_num("2.4703282292062328e-324")
    say word_to_num("1.7976931348623157e308")
    say word_to_num("1.7976931348623159e308")
    say word_to_num("0.000000000000000000000000000001234567890123456789")
    say word_to_num("123456789012345678901234567890")
    say word_to_num("3.14159265358979323846264338327950288419716939937510582097494459")
    say word_to_num("1e-400")
    say word_to_num("12abc")
    say word_to_num("1e")
    say word_to_num(".5")
    say word_to_num("abc")
    say word_to_num("-abc")
    say word_to_num("-.")
    say word_to_num("-")
    say word_to_num("-0")
    say word_to_num("inf")
    say word_to_num("-Infinity")
    -- Bit-exact: the compiler parses each literal with the host's strtod
    -- (V4 literals have no exponent, so they are spelled out).
    say word_to_num("0.1") == 0.1
    say word_to_num("0.3") == 0.3
    say word_to_num("2.675") == 2.675
    say word_to_num("123.456") == 123.456
    say word_to_num("1e23") == 100000000000000000000000.0
    say word_to_num("8.98846567431158e307") == 89884656743115800000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000.0
    say word_to_num("9007199254740993") == 9007199254740993.0
    say word_to_num("2.2250738585072011e-308") == 0.000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000022250738585072011
    say word_to_num("2.2250738585072014e-308") == 0.000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000022250738585072014
    say word_to_num("4.9406564584124654e-324") == 0.0000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000049406564584124654
    say word_to_num("1.7976931348623157e308") == 179769313486231570000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000.0
    say word_to_num("1.23456789012345678e-200") == 0.0000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000123456789012345678
    say word_to_num("6.02214076e23") == 602214076000000000000000.0
    say word_to_num("3.14159265358979323846264338327950288419716939937510582097494459") == 3.14159265358979323846264338327950288419716939937510582097494459
    say word_to_num("1.234567890123456789e-30") == 0.000000000000000000000000000001234567890123456789
    -- Hexadecimal floats, as glibc reads them (round-half-even).
    say word_to_num("0x1p0") == 1.0
    say word_to_num("0x1.8p1") == 3.0
    say word_to_num("-0X.8p-1") == -0.25
    say word_to_num("0x1fffffffffffffp0") == 9007199254740991.0
    say word_to_num("0x1.fffffffffffff8p0") == 2.0
    say word_to_num("0x1.00000000000008p0") == 1.0
    say word_to_num("0x1.000000000000081p0") == 1.0000000000000002220446049250313080847263336181640625
    say word_to_num("0x1p-1074") == 0.000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000004940656458412465441765687928682213723650598026143247644255856825006755072702087518652998363616359923797965646954457177309266567103559397963987747960107818781263007131903114045278458171678489821036887186360569987307230500063874091535649843873124733972731696151400317153853980741262385655911710266585566867681870395603106249319452715914924553293054565444011274801297099995419319894090804165633245247571478690147267801593552386115501348035264934720193790268107107491703332226844753335720832431936092382893458368060106011506169809753078342277318329247904982524730776375927247874656084778203734469699533647017972677717585125660551199131504891101451037862738167250955837389733598993664809941164205702637090279242767544565229087538682506419718265533447265625
    say word_to_num("0x1p-1075") == 0.0
    say word_to_num("0x1.8p-1075") == 0.000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000004940656458412465441765687928682213723650598026143247644255856825006755072702087518652998363616359923797965646954457177309266567103559397963987747960107818781263007131903114045278458171678489821036887186360569987307230500063874091535649843873124733972731696151400317153853980741262385655911710266585566867681870395603106249319452715914924553293054565444011274801297099995419319894090804165633245247571478690147267801593552386115501348035264934720193790268107107491703332226844753335720832431936092382893458368060106011506169809753078342277318329247904982524730776375927247874656084778203734469699533647017972677717585125660551199131504891101451037862738167250955837389733598993664809941164205702637090279242767544565229087538682506419718265533447265625
    say word_to_num("0x1.fffffffffffffp1023") == 179769313486231570814527423731704356798070567525844996598917476803157260780028538760589558632766878171540458953514382464234321326889464182768467546703537516986049910576551282076245490090389328944075868508455133942304583236903222948165808559332123348274797826204144723168738177180919299881250404026184124858368.0
    say word_to_num("0x123456789abcdef0123p-40") == 4886718345.67111110687255859375
    say word_to_num("0xA.Bp4") == 171.0
    say word_to_num("0x1p0")
    say word_to_num("0x")
    say word_to_num("0xg")
    say word_to_num("0x1p")
    say word_to_num("0x1p99999")
    say word_to_num("0x1p-99999")
    -- A long fraction cancelled by a large exponent (131072 zeros).
    pilot mut zeros = "0"
    repeat 17 times {
        zeros = zeros + zeros
    }
    say word_to_num("0." + zeros + "1e131073") == 1.0
    say word_to_num("1" + zeros + "e-131072") == 1.0
    give back 0
}
"""

# A FREAK task that spells pointer-sized aliases is not a C boundary: it
# keeps its own plan on wasm32 and may be used as a task value.
PTRSIZE_TASK_VALUE_SOURCE = """task echo(n: std::ffi::c_size) -> std::ffi::c_size {
    give back n + 1
}

task main() -> int {
    pilot f = echo
    say "f=" + word_from_int(f(41))
    say "echo=" + word_from_int(echo(1))
    give back 0
}
"""

# fs::read through WASI preopens. Both builds run in the same fixture
# directory with its absolute path as argument 1; the wasm build is granted
# "." and that absolute directory, so every outcome (contents, a missing
# file, a directory, a FIFO, bad UTF-8, a path outside the grant) must match.
FS_READ_SOURCE = """task show(path: word) {
    check result fs::read(path) {
        ok(text) -> say "ok " + word_from_int(text.length()) + ": " + text
        err(reason) -> say "err: " + reason
    }
}

task main() -> int {
    show("fixture.txt")
    show("./sub/inner.txt")
    show("sub/../fixture.txt")
    show("empty.txt")
    show("missing.txt")
    show("sub")
    show("bad_utf8.txt")
    show("../outside.txt")
    show("")
    show("fifo")
    check result process::arg(1) {
        ok(dir) -> {
            show(dir + "/sub/inner.txt")
            show(dir + "/missing.txt")
        }
        err(reason) -> say "no argument: " + reason
    }
    check result fs::read("large.txt") {
        ok(text) -> say "large " + word_from_int(text.length())
        err(reason) -> say "err: " + reason
    }
    give back 0
}
"""

# Fixture files for FS_READ_SOURCE. large.txt is 300 KiB so the read loop
# crosses many host read chunks.
FS_FIXTURES = {
    "fixture.txt": b"hello from a preopen\n",
    "sub/inner.txt": b"inner \xe3\x81\x8a\xe3\x81\xaf\xe3\x82\x88\xe3\x81\x86",
    "empty.txt": b"",
    "bad_utf8.txt": b"bad \xff byte",
    "large.txt": b"0123456789abcdef" * (300 * 64),
}

# Generated programs, with the root mode each one is compiled in.
GENERATED_SOURCES = {
    "wasm_num_format": "strict",
    "wasm_word_to_num": "bootstrap",
    "wasm_ptrsize_task_value": "strict",
    "wasm_fs_read": "strict",
}

# The platform-layer probe (src/compiler/v4/wasm/pal_probe.c), its pinned
# environment and its expected output. Clock and entropy lines print ok/bad,
# so the transcript is deterministic; errno values are WASI's (EINVAL 28,
# EIO 29, ENOENT 44, ENOTCAPABLE 76). {dir} is the fixture directory.
PAL_PROBE = V4_ROOT / "wasm" / "pal_probe.c"
PAL_PROBE_ENV = ("FREAK_PROBE=hai", "FREAK_PROBE_EMPTY=")
PAL_PROBE_EXPECTED = """env FREAK_PROBE: "hai"
env FREAK_PROBE_EMPTY: ""
env FREAK_PROBE_MISSING: (unset)
env FREAK_PROBE=: (unset)
env FREAK_PROB: (unset)
monotonic: ok
realtime: ok
bad clock: -1 errno 28
entropy: ok
entropy 257: -1 errno 29
read fixture.txt: 21 bytes eof=1 error=0 "hello from a preopen
"
read ./sub/inner.txt: 18 bytes eof=1 error=0 "inner \u304a\u306f\u3088\u3046"
open missing.txt: errno 44
open ../outside.txt: errno 76
open /nowhere/file.txt: errno 76
read {dir}/fixture.txt: 21 bytes eof=1 error=0 "hello from a preopen
"
dir: fd=ok regular=0 dir=1
write mode: -1 errno 28
"""

# Number formatting the platform layer must print exactly like glibc %g:
# rounding ties, exponent switches, denormals, huge values and signed zero.
NUM_FORMAT_SOURCE = """task main() -> int {
    say 0.1 + 0.2
    say 1.0 / 3.0
    say 2.0 / 3.0
    say 123456.5
    say 1234565.0
    say 1234575.0
    say 999999.5
    say 9999995.0
    say 0.000123456789
    say 0.0001
    say 0.00001
    say 100000.0
    say 1000000.0
    say 2.5
    say 0.5
    say 0.0 - 1.5
    pilot mut big = 1.0
    pilot mut i = 0
    repeat until i >= 308 {
        big = big * 10.0
        i += 1
    }
    say big
    say big * 1.7976
    pilot mut small = 1.0
    i = 0
    repeat until i >= 320 {
        small = small / 10.0
        i += 1
    }
    say small
    say small / 100000.0
    pilot mut third = 1.0
    i = 0
    repeat until i >= 40 {
        third = third / 3.0
        i += 1
    }
    say third
    say 0.0 - 0.0
    give back 0
}
"""


def run(command: list[str], timeout: int = 60, cwd: Path | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(command, capture_output=True, timeout=timeout, cwd=cwd)


def write_fixture(work: Path) -> Path:
    fixture = work / "fs_fixture"
    for name, data in FS_FIXTURES.items():
        (fixture / name).parent.mkdir(parents=True, exist_ok=True)
        (fixture / name).write_bytes(data)
    # A FIFO with no writer: fs::read must open it nonblocking and refuse it
    # as not a regular file instead of hanging (POSIX hosts; elsewhere both
    # builds report the missing file).
    if hasattr(os, "mkfifo"):
        os.mkfifo(fixture / "fifo")
    return fixture


def probe_case(clang: str, node: list[str], objects: list[Path], work: Path, fixture: Path) -> dict:
    """Link the platform-layer probe alone and check its transcript."""
    case = {"name": "wasm_pal_probe"}
    probe_object = work / "pal_probe.o"
    probe_wasm = work / "pal_probe.wasm"
    pal = [path for path in objects if path.name == "freak_v4_pal_wasi.o"]
    try:
        wasm_target.compile_c(clang, PAL_PROBE, probe_object, "wasm probe compile")
        wasm_target._run(wasm_target.link_command(clang, probe_object, pal, probe_wasm), "wasm probe link")
    except RuntimeError as exc:
        case["fail"] = str(exc).strip()[-2000:]
        return case
    grants = ["--dir", ".", "--dir", str(fixture)]
    for pair in PAL_PROBE_ENV:
        grants += ["--env", pair]
    result = run([*node, *grants, str(probe_wasm), str(fixture / "fixture.txt")], cwd=fixture)
    expected = PAL_PROBE_EXPECTED.replace("{dir}", str(fixture)).encode()
    case["native"] = (result.returncode, result.stdout, result.stderr)
    case["bytes"] = probe_wasm.stat().st_size
    if (result.returncode, result.stdout, result.stderr) != (0, expected, b""):
        case["fail"] = f"exit={result.returncode} stdout={result.stdout[-1200:]!r} stderr={result.stderr[-400:]!r}"
    return case


# Script entries (check_v4's parity rows in root mode "script") build in that
# mode here too: they are the shape of a Freak Academy lesson, which runs as
# wasm in the browser. Bootstrap rows stay strict, so they are skipped.
SCRIPT_ENTRY_EXAMPLES = {file_name: mode for _, file_name, _, _, mode in check_v4.NATIVE_PARITY_BLOCKER_PROGRAMS
                         if mode == "script"}


def node_command() -> list[str]:
    node = shutil.which("node")
    if node is None:
        raise SystemExit("the V4 wasm lane needs Node 20+ (node not found)")
    return [node, "--no-warnings", str(RUNNER)]


def build_case(compiler: Path, clang: str, source: Path, work: Path, driver: Path | None = None,
               linker: Path | None = None) -> dict:
    case = {"name": source.stem}
    root_mode = GENERATED_SOURCES.get(source.stem, SCRIPT_ENTRY_EXAMPLES.get(source.name, "strict"))
    native_bin = work / (source.stem + (".exe" if sys.platform == "win32" else ".native"))
    try:
        native_ll = work / (source.stem + ".native.ll")
        native_ll.write_text(build_v4.emit_module(compiler, source, build_v4.host_target(), root_mode=root_mode), encoding="utf-8")
    except RuntimeError as exc:
        reason = "no native build: " + str(exc).strip().splitlines()[-1][:160]
        # The lane's own programs must always build; only examples may skip.
        case["fail" if source.stem in GENERATED_SOURCES else "skip"] = reason
        return case
    linked = run(build_v4.cached_native_link_command(clang, native_ll, native_bin), timeout=180)
    if linked.returncode != 0:
        diagnostic = (linked.stderr or linked.stdout or b"").decode(errors="replace").strip()
        lines = diagnostic.splitlines()
        reason = "native link failed: " + (lines[-1][:160] if lines else f"exit {linked.returncode}")
        case["fail" if source.stem in GENERATED_SOURCES else "skip"] = reason
        return case
    started = time.monotonic()
    try:
        wasm_ll = work / (source.stem + ".wasm.ll")
        wasm_ll.write_text(build_v4.emit_module(compiler, source, WASM, root_mode=root_mode), encoding="utf-8")
        wasm_target.link(clang, wasm_ll, work / (source.stem + ".wasm"), check_v4.RUNTIME_BUILD_ROOT / "wasm_runtime", driver,
                         linker)
    except RuntimeError as exc:
        reason = WASM_FENCED.get(source.stem)
        if reason and reason in str(exc):
            case["fenced"] = reason
        else:
            case["fail"] = "wasm build failed: " + str(exc).strip()[-2000:]
        return case
    if source.stem in WASM_FENCED:
        case["fail"] = "wasm build passed a pinned fence: " + WASM_FENCED[source.stem]
        return case
    case["wasm_build_s"] = time.monotonic() - started
    case["native_bin"] = native_bin
    case["wasm"] = work / (source.stem + ".wasm")
    return case


def fence_case(compiler: Path, name: str, source_text: str, reason: str, work: Path) -> dict:
    case = {"name": name}
    source = work / (name + ".fk")
    source.write_text(source_text, encoding="utf-8")
    try:
        build_v4.emit_module(compiler, source, build_v4.host_target())
    except RuntimeError as exc:
        case["fail"] = "host emit failed: " + str(exc).strip()[-400:]
        return case
    try:
        build_v4.emit_module(compiler, source, WASM)
    except RuntimeError as exc:
        if reason in str(exc):
            case["fenced"] = reason
        else:
            case["fail"] = "wasm emit stopped for another reason: " + str(exc).strip()[-400:]
        return case
    case["fail"] = "wasm emit passed a pinned fence: " + reason
    return case


def compare(case: dict, node: list[str], fixture: Path | None = None) -> dict:
    if "skip" in case or "fail" in case or "fenced" in case:
        return case
    cwd, args, grants = None, [], []
    if case["name"] == "wasm_fs_read":
        cwd, args, grants = fixture, [str(fixture)], ["--dir", ".", "--dir", str(fixture)]
    try:
        native = run([str(case["native_bin"]), *args], cwd=cwd)
        wasm = run([*node, *grants, str(case["wasm"]), *args], cwd=cwd)
    except subprocess.TimeoutExpired as exc:
        case["fail"] = f"timed out after {exc.timeout} s: {' '.join(map(str, exc.cmd))[:300]}"
        return case
    expected_stdout = native.stdout
    for line, native_text, wasm_text in WASM_TARGET_LINES.get(case["name"], []):
        lines = expected_stdout.split(b"\n")
        if line >= len(lines) or lines[line] != native_text:
            case["fail"] = f"pinned target line {line} moved: native stdout={native.stdout[:400]!r}"
            return case
        lines[line] = wasm_text
        expected_stdout = b"\n".join(lines)
    case["native"] = (native.returncode, expected_stdout, native.stderr)
    case["wasm_result"] = (wasm.returncode, wasm.stdout, wasm.stderr)
    case["bytes"] = case["wasm"].stat().st_size
    budget = WASM_SIZE_BUDGETS.get(case["name"])
    if budget is not None and case["bytes"] > budget:
        case["fail"] = f"wasm size {case['bytes']}B is over its {budget}B budget"
        return case
    if case["native"] != case["wasm_result"]:
        diffs = []
        if native.returncode != wasm.returncode:
            diffs.append(f"exit native={native.returncode} wasm={wasm.returncode}")
        if expected_stdout != wasm.stdout:
            diffs.append(f"stdout native={expected_stdout[:400]!r} wasm={wasm.stdout[:400]!r}")
        if native.stderr != wasm.stderr:
            diffs.append(f"stderr native={native.stderr[:400]!r} wasm={wasm.stderr[:400]!r}")
        case["fail"] = "; ".join(diffs)
    return case


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("examples", nargs="*", help="example or generated program stems to run (default: all)")
    parser.add_argument("--jobs", type=int, default=min(8, os.cpu_count() or 2))
    parser.add_argument("--in-process", action="store_true",
                        help="compile the wasm modules with the LLVM bridge instead of Clang (B2) "
                             "and link them with LLD in process where it is built (B3)")
    args = parser.parse_args(argv)
    clang = shutil.which("clang")
    if clang is None:
        raise SystemExit("clang is required")
    error = wasm_target.linker_error(clang)
    if error:
        raise SystemExit(error)
    node = node_command()
    probe = run([node[0], "--version"])
    print(f"V4 wasm lane: {wasm_target._clang_identity(clang)}; node {probe.stdout.decode().strip()}")
    build_v4.require_supported_clang(clang)
    compiler = build_v4.bootstrap(clang, 2)
    driver = linker = None
    if args.in_process:
        import build_llvm_bridge  # noqa: E402 - only this route needs the pinned LLVM

        driver = build_llvm_bridge.build_text_driver(
            clang, build_llvm_bridge.resolve_root(None),
            check_v4.RUNTIME_BUILD_ROOT / ("freak_lb_text_driver" + (".exe" if sys.platform == "win32" else "")))
        print(f"V4 wasm lane: modules compiled in process by {driver.name}")
        try:
            build_llvm_bridge.lld_host()
        except RuntimeError as exc:
            # LLD in process is not built on every host yet (B3): link with
            # the system's wasm-ld there and say so. On a host where it is
            # built, a failed build of the link driver fails the run.
            print(f"V4 wasm lane: linked by the system's wasm-ld ({exc})")
        else:
            linker = build_llvm_bridge.build_link_driver(
                clang, build_llvm_bridge.resolve_root(None), check_v4.RUNTIME_BUILD_ROOT / "freak_lb_link_driver")
            print(f"V4 wasm lane: linked in process by {linker.name} (LLD's wasm driver)")

    sources = sorted((V4_ROOT / "examples").glob("*.fk"))
    if args.examples:
        wanted = set(args.examples)
        sources = [path for path in sources if path.stem in wanted]
    check_v4.RUNTIME_BUILD_ROOT.mkdir(parents=True, exist_ok=True)
    objects = wasm_target.runtime_objects(clang, check_v4.RUNTIME_BUILD_ROOT / "wasm_runtime")
    with tempfile.TemporaryDirectory(prefix="freak-v4-wasm-", dir=check_v4.RUNTIME_BUILD_ROOT) as temporary:
        work = Path(temporary)
        fixture = write_fixture(work)
        for name, text in (("wasm_num_format", NUM_FORMAT_SOURCE), ("wasm_word_to_num", WORD_TO_NUM_SOURCE),
                           ("wasm_ptrsize_task_value", PTRSIZE_TASK_VALUE_SOURCE),
                           ("wasm_fs_read", FS_READ_SOURCE)):
            if args.examples and name not in args.examples:
                continue
            generated = work / (name + ".fk")
            generated.write_text(text, encoding="utf-8")
            sources.append(generated)
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
            built = list(pool.map(lambda source: build_case(compiler, clang, source, work, driver, linker), sources))
            results = list(pool.map(lambda case: compare(case, node, fixture), built))
            if not args.examples or "wasm_pal_probe" in args.examples:
                results.append(probe_case(clang, node, objects, work, fixture))
            if not args.examples:
                results += list(pool.map(lambda item: fence_case(compiler, item[0], *item[1], work),
                                         WASM_FENCE_SOURCES.items()))

    for name, budget in WASM_SIZE_BUDGETS.items():
        if args.examples and name not in args.examples:
            continue
        sized = [case for case in results if case["name"] == name and "bytes" in case]
        if sized:
            print(f"size budget {name}: {sized[0]['bytes']}B of {budget}B")
        elif not any(case["name"] == name and "fail" in case for case in results):
            # A skipped, fenced or renamed program must not leave its budget unchecked.
            results.append({"name": name, "fail": f"size budget {budget}B was never measured"})
    passed = [case for case in results if not ({"fail", "skip", "fenced"} & case.keys())]
    fenced = [case for case in results if "fenced" in case]
    skipped = [case for case in results if "skip" in case]
    failed = [case for case in results if "fail" in case]
    for case in passed:
        rc, out, err = case["native"]
        print(f"  same  {case['name']}: exit={rc} stdout={len(out)}B stderr={len(err)}B wasm={case['bytes']}B")
        if os.environ.get("FREAK_WASM_LANE_SHOW"):
            print(out.decode(errors="replace"))
    for case in fenced:
        print(f"  fence {case['name']}: {case['fenced']}")
    for case in skipped:
        print(f"  skip  {case['name']}: {case['skip']}")
    for case in failed:
        print(f"  FAIL  {case['name']}: {case['fail']}")
    sizes = sorted(case["bytes"] for case in passed)
    if sizes:
        print(f"wasm sizes: min={sizes[0]}B median={sizes[len(sizes) // 2]}B max={sizes[-1]}B")
    print(f"V4 wasm lane: same={len(passed)} fenced={len(fenced)} skipped={len(skipped)} failed={len(failed)}")
    if not passed:
        print("V4 wasm lane ran no programs")
        return 1
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
