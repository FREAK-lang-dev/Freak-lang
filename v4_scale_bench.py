#!/usr/bin/env python3
"""V4 scaling benchmark: per-stage time and memory across input shapes and sizes.

Run from the repository root:

    python v4_scale_bench.py                      # default shapes and sizes
    python v4_scale_bench.py --shapes tasks long --sizes 200 800 3200
    python v4_scale_bench.py --json out.json      # keep raw numbers
    python v4_scale_bench.py --check              # also link and run each program

Each shape stresses a different cost:

    tasks   many small tasks                 -> name lookups, per-item scans
    long    few tasks with very long bodies  -> per-body statement/rvalue scans
    calls   many call sites per task         -> signature and symbol lookups
    impl    shapes, impl tasks, aliases      -> alias/shape/type signature lookups
    say     many string literals             -> literal tables, module globals
    mixed   all of the above together
    loops   sibling loops in one body        -> CFG walks in Meiya and cleanup

"Size" is a count of generated units, not lines; the line count is reported.
Every generated program has a known exit code, checked with --check, so the
harness doubles as a correctness guard for scaling changes.

Linux only. Native monotonic-clock stage timings and cumulative Linux VmHWM
peak RSS are captured from a frozen, instrumented bootstrap compiler. Child
jobs use the V4 process-group, time, memory and output guards. Failures exit
nonzero; raw evidence and source/runtime/toolchain provenance are retained.
Codegen time excludes the separately measured Runtime MIR transform. Older
checkouts without the transform and older frozen tools report inclusive codegen.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import json
import os
import hashlib
import math
import re
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

BUILD_STAGES = ["lex", "parse", "hir", "resolve", "ty", "mir", "borrowck", "codegen"]
LEGACY_STAGES = [*BUILD_STAGES, "module"]
STAGES = [*BUILD_STAGES[:-1], "transform", "codegen", "module"]


# ---------------------------------------------------------------- generators
# Each returns (source_text, expected_exit_code, expected_stdout).

def gen_tasks(n: int):
    body = ("task f{i}(a: int, b: int) -> int {{\n    pilot t = a + b\n"
            "    if t > 10 {{\n        give back t - 1\n    }}\n    give back t * 2\n}}\n")
    src = "".join(body.format(i=i) for i in range(n))
    src += "task main() -> int {\n    give back f0(1, 2)\n}\n"
    return src, 6, ""


def gen_long(n: int):
    """A handful of tasks whose bodies grow with n (n statements each)."""
    tasks = 4
    out = []
    for t in range(tasks):
        lines = [f"task long{t}(seed: int) -> int {{", "    pilot acc = seed"]
        for s in range(n):
            if s % 7 == 6:
                lines.append("    if acc > 1000 {")
                lines.append("        acc = acc - 1000")
                lines.append("    }")
            else:
                lines.append(f"    acc = acc + {(s % 5) + 1}")
        lines.append("    give back acc")
        lines.append("}")
        out.append("\n".join(lines) + "\n")

    def run(seed: int) -> int:
        acc = seed
        for s in range(n):
            if s % 7 == 6:
                if acc > 1000:
                    acc -= 1000
            else:
                acc += (s % 5) + 1
        return acc

    src = "".join(out)
    src += "task main() -> int {\n    give back long0(3) % 200\n}\n"
    return src, run(3) % 200, ""


def gen_calls(n: int):
    """n tasks, each making six calls to a small set of leaf helpers."""
    helpers = 8
    out = [f"task leaf{h}(x: int) -> int {{\n    give back x + {h}\n}}\n" for h in range(helpers)]
    for i in range(n):
        calls = " + ".join(f"leaf{(i + k) % helpers}(x)" for k in range(6))
        out.append(f"task caller{i}(x: int) -> int {{\n    pilot total = {calls}\n    give back total\n}}\n")
    src = "".join(out)
    src += "task main() -> int {\n    give back caller0(1) % 200\n}\n"
    expected = sum(1 + ((0 + k) % helpers) for k in range(6)) % 200
    return src, expected, ""


def gen_impl(n: int):
    """n shapes, each with an alias and three associated scalar tasks."""
    out = []
    for i in range(n):
        out.append(
            f"alias Score{i} = int\n"
            f"shape Unit{i} {{\n    marker: int\n}}\n"
            f"impl Unit{i} {{\n"
            f"    task add(left: Score{i}, right: Score{i}) -> Score{i} {{\n        give back left + right\n    }}\n"
            f"    task pick(flag: bool, chosen: int, other: int) -> int {{\n        if flag {{ give back chosen }}\n        give back other\n    }}\n"
            f"    task scale(value: int) -> int {{\n        give back value * {(i % 3) + 1}\n    }}\n"
            f"}}\n")
    src = "".join(out)
    src += ("task main() -> int {\n    pilot sum = Unit0::add(right: 19, left: 23)\n"
            "    give back Unit0::pick(true, Unit0::scale(sum), 0)\n}\n")
    return src, 42, ""


def gen_say(n: int):
    """n tasks holding four literals each; only main prints."""
    out = []
    for i in range(n):
        out.append(
            f"task talk{i}() -> void {{\n"
            f"    say \"unit {i} line one\"\n    say \"unit {i} line two\"\n"
            f"    say \"unit {i} tab\\tquote\\\"\"\n    say \"unit {i} done\"\n}}\n")
    src = "".join(out)
    src += "task main() -> int {\n    say \"bench ok\"\n    give back 7\n}\n"
    return src, 7, "bench ok\n"


def gen_mixed(n: int):
    parts = []
    q = max(1, n // 5)
    t, _, _ = gen_tasks(q)
    parts.append(t.rsplit("task main()", 1)[0])
    l, _, _ = gen_long(max(8, q // 4))
    parts.append(l.rsplit("task main()", 1)[0])
    c, _, _ = gen_calls(q)
    parts.append(c.rsplit("task main()", 1)[0])
    i, _, _ = gen_impl(q)
    parts.append(i.rsplit("task main()", 1)[0])
    s, _, _ = gen_say(q)
    parts.append(s.rsplit("task main()", 1)[0])
    src = "".join(parts)
    src += ("task main() -> int {\n    say \"bench ok\"\n"
            "    give back f0(1, 2) + Unit0::add(left: 1, right: 2)\n}\n")
    return src, 9, "bench ok\n"


def gen_loops(n: int):
    """One body with n sibling loops; each moves a fresh word and prints (#161)."""
    out = ["task eat(w: word) -> int {\n    give back w.length()\n}\n",
           "task main() -> int {\n    pilot t = 0\n"]
    for i in range(n):
        out.append(f"    pilot k{i} = 0\n"
                   f"    training arc until k{i} >= 1 max 2 sessions {{\n"
                   f"        k{i} += 1\n        pilot w{i} = \"ab\"\n"
                   f"        t = t + eat(w{i})\n        say k{i}\n    }}\n")
    out.append("    give back t % 200\n}\n")
    return "".join(out), (2 * n) % 200, "1\n" * n


GENERATORS = {"tasks": gen_tasks, "long": gen_long, "calls": gen_calls,
              "impl": gen_impl, "say": gen_say, "mixed": gen_mixed, "loops": gen_loops}


def load_build(repo: Path):
    sys.path.insert(0, str(repo / "src/compiler/v4/tools"))
    import build_v4
    if build_v4.checks.ROOT.resolve() != repo:
        raise RuntimeError("benchmark imported a different checkout's build tool")
    return build_v4


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def guarded_job(build, command, directory, label, timeout, memory, output=64, runner=None,
                *, executable=None, pass_fds=()):
    """All child jobs share V4's continuously polled, bounded process guard."""
    directory.mkdir(parents=True, exist_ok=True)
    metadata = {"command": command, "timeout": timeout,
                "memory_limit_mib": memory, "output_limit_mib": output}
    execution = {}
    if executable is not None:
        metadata.update(executable=executable, argv0=command[0])
        execution["executable"] = executable
    if pass_fds:
        metadata["pass_fds"] = list(pass_fds)
        execution["pass_fds"] = pass_fds
    save_json(directory / "command.json", metadata)
    try:
        result = (runner or build.checks.run_with_heartbeat)(
            command, label=label, timeout_seconds=timeout,
            memory_limit_mb=memory, output_limit_mb=output,
            **execution,
        )
    except (RuntimeError, subprocess.TimeoutExpired) as error:
        # The shared guard retains bounded tails when a limit is exceeded.
        (directory / "failure.txt").write_text(str(error), encoding="utf-8")
        for name, value in (("stdout.txt", getattr(error, "output", "")),
                            ("stderr.txt", getattr(error, "stderr", ""))):
            if isinstance(value, bytes):
                value = value.decode("utf-8", errors="replace")
            (directory / name).write_text(value or "", encoding="utf-8")
        raise
    (directory / "stdout.txt").write_text(result.stdout, encoding="utf-8")
    (directory / "stderr.txt").write_text(result.stderr, encoding="utf-8")
    return result


def require_success(result, label):
    if result.returncode:
        raise RuntimeError(f"{label}: exit {result.returncode}\n"
                           + (result.stdout + result.stderr)[-4000:])


# The compiler is the V3.5-generated C for the crates plus tools/build_llvm.fk
# (src/compiler/v4/tools/v35_seed.py). Build stages are calls in v4_build_llvm_source.
# The Runtime MIR transform is a call nested inside codegen.
RUNTIME_HEADER = '#include "freak_runtime.h"\n'
SOURCE_ENTRY = "void __freak_user_v4_build_llvm_source(freak_word __freak_param_0, freak_word __freak_param_1) {"
# Checkouts from before the named std root argument (--repo on an older
# merge base) generate the one-argument entry. Any other signature is refused.
SOURCE_ENTRIES = (SOURCE_ENTRY, "void __freak_user_v4_build_llvm_source(freak_word __freak_param_0) {")
RUN_ENTRY = "void __freak_user_v4_build_llvm_run(void) {"
INSTRUMENTATION_POINTS = [
    ("lex", "v4_lex_text", "__freak_user_v4_lex_diag_count(__freak_result)"),
    ("parse", "v4_parse_stream_mode", "__freak_user_v4_parse_diag_count(__freak_result)"),
    ("hir", "v4_hir_lower_tree", "__freak_user_v4_hir_diag_count(__freak_result)"),
    ("resolve", "v4_resolve_lower_hir", "__freak_user_v4_resolve_diag_count(__freak_result)"),
    ("ty", "v4_ty_lower_resolve", "__freak_user_v4_ty_diag_count(__freak_result)"),
    ("mir", "v4_mir_lower_ty_with_closure_bodies", "__freak_user_v4_mir_diag_count(__freak_result)"),
    ("borrowck", "v4_borrowck_check_mir", "__freak_user_v4_borrowck_diag_count(__freak_result)"),
    ("codegen", "v4_codegen_llvm_lower_owned_mir_with_borrow",
     "__freak_user_v4_codegen_llvm_diag_count(__freak_result)"),
    ("module", "v4_codegen_llvm_module_text", "0"),
]


def stage_call(callee: str) -> re.Pattern:
    """V3.5 lowers each call to `T __freak_result = __freak_user_<callee>(args);`."""
    return re.compile(r"(?:int64_t|freak_word) __freak_result = __freak_user_" + callee + r"\([^;]*\);")

NATIVE_MEASUREMENT = r'''
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include <sys/resource.h>
#include <unistd.h>
static double v4_bench_transform_span;
static double v4_bench_clock(void) {
    struct timespec now;
    if (clock_gettime(CLOCK_MONOTONIC, &now)) abort();
    return (double)now.tv_sec + (double)now.tv_nsec / 1000000000.0;
}
static long long v4_bench_peak(void) {
    /* ru_maxrss can retain the Python parent's RSS across fork/exec.
       VmHWM belongs to this post-exec address space. */
    FILE *status = fopen("/proc/self/status", "r");
    if (!status) abort();
    char line[256];
    long long kib = 0;
    while (fgets(line, sizeof(line), status)) {
        if (sscanf(line, "VmHWM: %lld kB", &kib) == 1) {
            fclose(status);
            return kib * 1024;
        }
    }
    fclose(status);
    abort();
}
static void v4_bench_final(void) {
    fprintf(stderr, "V4BENCH final peak_bytes=%lld\n", v4_bench_peak());
}
static void v4_bench_report(const char *stage, double elapsed, long long diagnostics) {
    long pages = 0, resident = 0;
    FILE *statm = fopen("/proc/self/statm", "r");
    if (!statm || fscanf(statm, "%ld %ld", &pages, &resident) != 2) abort();
    fclose(statm);
    fprintf(stderr, "V4BENCH stage=%s seconds=%.9f rss_bytes=%lld peak_bytes=%lld diagnostics=%lld\n",
        stage, elapsed, (long long)resident * sysconf(_SC_PAGESIZE),
        v4_bench_peak(), diagnostics);
    fflush(stderr);
}
'''


def instrument(source: str, *, include_transform: bool = True) -> str:
    entries = [entry for entry in SOURCE_ENTRIES if source.count(entry) == 1]
    if source.count(RUNTIME_HEADER) != 1 or len(entries) != 1 or source.count(RUN_ENTRY) != 1:
        raise RuntimeError("generated C entrypoint changed; update benchmark instrumentation")
    start = source.index(entries[0])
    end = source.index(RUN_ENTRY)
    if end < start:
        raise RuntimeError("generated C entrypoint order changed; update benchmark instrumentation")
    body = source[start:end]
    for stage, callee, diagnostics in INSTRUMENTATION_POINTS:
        matches = stage_call(callee).findall(body)
        if len(matches) != 1:
            raise RuntimeError(f"generated C {stage} boundary changed; update instrumentation")
        reset = ""
        elapsed = f"v4_bench_clock() - v4_bench_{stage}_started"
        if stage == "codegen" and include_transform:
            reset = "v4_bench_transform_span = 0;\n"
            elapsed += " - v4_bench_transform_span"
        body = body.replace(matches[0],
            f"{reset}double v4_bench_{stage}_started = v4_bench_clock();\n{matches[0]}\n"
            f'v4_bench_report("{stage}", {elapsed}, {diagnostics});')
    source = source[:start] + body + source[end:]
    if include_transform:
        matches = stage_call("v4_mir_transform_runtime").findall(source)
        if len(matches) != 1:
            raise RuntimeError("generated C transform boundary changed; update instrumentation")
        call = matches[0]
        source = source.replace(call,
            f"double v4_bench_transform_started = v4_bench_clock();\n{call}\n"
            'v4_bench_report("transform", v4_bench_clock() - v4_bench_transform_started,\n'
            "    __freak_result.length != 0);\n"
            # Exclude the nested call and its memory sampling/reporting from codegen time.
            "v4_bench_transform_span = v4_bench_clock() - v4_bench_transform_started;")
    source = source.replace(RUNTIME_HEADER, RUNTIME_HEADER + NATIVE_MEASUREMENT)
    return source.replace(RUN_ENTRY, RUN_ENTRY + "\n    atexit(v4_bench_final);")


def symbol_file_provenance(path: Path) -> dict:
    """Hash without retaining complete tools or object files in memory."""
    metadata = {"name": path.name[:128]}
    try:
        metadata["size_bytes"] = path.stat().st_size
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            while chunk := stream.read(64 * 1024):
                digest.update(chunk)
        metadata["sha256"] = digest.hexdigest()
    except OSError:
        metadata["unavailable"] = True
    return metadata


def llvm_symbol_tool(build, directory: Path, timeout: float) -> dict:
    """Require LLVM's reader instead of GNU nm's automatic plugin loading."""
    nm = shutil.which("llvm-nm")
    if not nm:
        raise RuntimeError("llvm-nm is required for native symbol collision checks; "
                           "install LLVM tools (for example: apt-get install llvm) "
                           "and put llvm-nm on PATH")
    provenance = {"requested_nm": nm, "selected_nm": nm,
                  "nm_version": "unavailable within unchanged resource limits"}
    try:
        # LLVM multicall tools dispatch by argv[0]. Canonicalize the parent
        # (including Windows short directory names), but preserve that leaf.
        requested = Path(nm)
        selected = requested.parent.resolve(strict=True) / requested.name
        tool = selected.resolve(strict=True)
        provenance.update(selected_nm=str(selected), resolved_nm=str(tool),
                          nm_file=symbol_file_provenance(tool))
        if "sha256" not in provenance["nm_file"]:
            raise RuntimeError("cannot pin llvm-nm executable identity")
        with frozen_symbol_tool_launch(provenance) as launch:
            save_json(directory / "tool-version/image.json", launch["image"])
            version = guarded_job(build, [launch["argv0"], "--version"], directory / "tool-version",
                                  "LLVM symbol tool version", min(timeout, 5), 128, 1,
                                  executable=launch["executable"], pass_fds=launch["pass_fds"])
        require_success(version, "llvm-nm version")
        provenance["nm_version"] = version.stdout[:512]
        if not (version.stdout.startswith("llvm-nm") and
                re.search(r"(?m)^.*\bLLVM version \d", version.stdout)):
            raise RuntimeError("selected llvm-nm does not report an LLVM symbol reader")
        save_json(directory / "provenance.json", provenance)
        return provenance
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
        try:
            save_json(directory / "provenance.json", provenance)
        except OSError:
            provenance["artifact_write_failed"] = True
        raise RuntimeError(f"{error}\nsymbol-tool-provenance="
                           + json.dumps(provenance, ensure_ascii=True, separators=(",", ":"))) from error


def require_frozen_symbol_mapping(provenance: dict) -> str:
    try:
        selected = Path(provenance["selected_nm"])
        tool = Path(provenance["resolved_nm"])
    except KeyError as error:
        raise RuntimeError("frozen LLVM symbol tool provenance lacks selected/resolved identity") from error
    try:
        observed_target = selected.resolve(strict=True)
    except (OSError, RuntimeError) as error:
        raise RuntimeError("frozen LLVM symbol tool alias mapping became unavailable") from error
    if observed_target != tool:
        raise RuntimeError("frozen LLVM symbol tool alias mapping changed")
    return str(selected)


def require_frozen_symbol_tool(provenance: dict) -> str:
    selected = require_frozen_symbol_mapping(provenance)
    tool = Path(provenance["resolved_nm"])
    observed = symbol_file_provenance(tool)
    expected = provenance["nm_file"]
    if ("sha256" not in observed or observed["sha256"] != expected["sha256"]
            or observed["size_bytes"] != expected["size_bytes"]):
        raise RuntimeError("frozen LLVM symbol tool changed or became unavailable")
    return selected


def symbol_origin_expansion(value: str, origin: Path) -> bool:
    if "$" not in value:
        return False
    match = re.fullmatch(r"(?:\$ORIGIN|\$\{ORIGIN\})(/.*)?", value)
    if not match or "$" in (match[1] or ""):
        raise RuntimeError("unsupported LLVM symbol reader ELF origin expansion")
    depth = len(origin.parts) - 1
    for part in (match[1] or "").split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            depth -= 1
            if depth < 0:
                raise RuntimeError("LLVM symbol reader ELF origin path escapes the shadow root")
        elif re.fullmatch(r"[A-Za-z0-9_.+-]+", part):
            depth += 1
        else:
            raise RuntimeError("unsupported LLVM symbol reader ELF origin component")
    return True


def symbol_loader_origin(origin: Path) -> bool:
    used = False
    for name, value in os.environ.items():
        if not name.startswith("LD_") or "$" not in value:
            continue
        if name not in ("LD_LIBRARY_PATH", "LD_PRELOAD", "LD_AUDIT", "LD_ORIGIN_PATH") or len(value) > 4096:
            raise RuntimeError("unsupported LLVM symbol reader loader origin setting")
        for entry in re.split(r"[:\s]", value):
            used = symbol_origin_expansion(entry, origin) or used
    return used


def symbol_elf_origin_paths(stream, size: int, origin: Path, *, origin_evidence=None) -> list[str]:
    """Admit bounded ELF origin paths without changing loader search semantics."""
    def read(offset, count):
        if offset < 0 or count < 0 or offset + count > size:
            raise RuntimeError("LLVM symbol reader ELF range is outside its verified image")
        stream.seek(offset)
        data = stream.read(count)
        if len(data) != count:
            raise RuntimeError("LLVM symbol reader ELF image changed while reading metadata")
        return data

    ident = read(0, min(size, 16))
    if len(ident) != 16 or ident[:4] != b"\x7fELF":
        raise RuntimeError("pinned LLVM symbol reader must be a native ELF image; shebang tools are unsupported")
    if ident[4] not in (1, 2) or ident[5] not in (1, 2) or ident[6] != 1:
        raise RuntimeError("unsupported LLVM symbol reader ELF encoding")
    endian = "<" if ident[5] == 1 else ">"
    wide = ident[4] == 2
    header_format = endian + ("16sHHIQQQIHHHHHH" if wide else "16sHHIIIIIHHHHHH")
    header = struct.unpack(header_format, read(0, struct.calcsize(header_format)))
    entry_format = endian + ("IIQQQQQQ" if wide else "IIIIIIII")
    entry_size = struct.calcsize(entry_format)
    offset, stride, count = header[5], header[9], header[10]
    if header[1] not in (2, 3) or header[3] != 1 or stride != entry_size or count > 128:
        raise RuntimeError("unsupported LLVM symbol reader ELF program headers")
    segments, dynamic = [], []
    for index in range(count):
        row = struct.unpack(entry_format, read(offset + index * stride, entry_size))
        kind, file_offset, address, file_size, memory_size = (
            (row[0], row[2], row[3], row[5], row[6]) if wide else
            (row[0], row[1], row[2], row[4], row[5]))
        if file_size > memory_size or file_offset + file_size > size:
            raise RuntimeError("invalid LLVM symbol reader ELF segment bounds")
        if kind == 1:
            segments.append((address, file_offset, file_size))
        if kind == 2:
            dynamic.append((file_offset, file_size))
    if not dynamic:
        return []
    if len(dynamic) != 1:
        raise RuntimeError("ambiguous LLVM symbol reader ELF dynamic table")
    entry_format = endian + ("qQ" if wide else "iI")
    entry_size = struct.calcsize(entry_format)
    offset, length = dynamic[0]
    if length % entry_size or length > 128 * 1024:
        raise RuntimeError("unsupported LLVM symbol reader ELF dynamic table size")
    tags = []
    for index in range(length // entry_size):
        tag, value = struct.unpack(entry_format, read(offset + index * entry_size, entry_size))
        if tag == 0:
            break
        tags.append((tag, value))
    else:
        raise RuntimeError("unterminated LLVM symbol reader ELF dynamic table")
    paths = [value for tag, value in tags if tag in (15, 29)]
    # Retain explicit origin flags as metadata evidence. Their absence cannot
    # exclude later dlopen origin lookups or a linked library's origin use.
    for wanted, bit, name in ((30, 1, "DT_FLAGS:DF_ORIGIN"),
                              (0x6ffffffb, 0x80, "DT_FLAGS_1:DF_1_ORIGIN")):
        values = [value for tag, value in tags if tag == wanted]
        if len(values) > 1 or any(value > 0xffffffff for value in values):
            raise RuntimeError("unsupported LLVM symbol reader ELF origin flags")
        if values and values[0] & bit and origin_evidence is not None:
            origin_evidence.append(name)
    # Other string-bearing loader-dependency tags need a separate contract;
    # do not misclassify an unmodeled origin source as a no-origin image.
    if any(tag in (0x6ffffefb, 0x6ffffefc, 0x7ffffffd, 0x7fffffff) for tag, _ in tags):
        raise RuntimeError("unsupported LLVM symbol reader ELF loader dependency tag")
    if not paths and not any(tag == 1 for tag, _ in tags):
        return []
    tables = [value for tag, value in tags if tag == 5]
    sizes = [value for tag, value in tags if tag == 10]
    if len(tables) != 1 or len(sizes) != 1 or sizes[0] > 4 * 1024 * 1024:
        raise RuntimeError("unsupported LLVM symbol reader ELF string table")
    locations = [file_offset + tables[0] - address for address, file_offset, file_size in segments
                 if address <= tables[0] and tables[0] + sizes[0] <= address + file_size]
    if len(locations) != 1:
        raise RuntimeError("ambiguous LLVM symbol reader ELF string table range")
    if any(sum(tag == wanted for tag, _ in tags) > 1 for wanted in (15, 29)):
        raise RuntimeError("duplicate LLVM symbol reader ELF origin path")

    def text(index):
        if index >= sizes[0]:
            raise RuntimeError("invalid LLVM symbol reader ELF string offset")
        value = read(locations[0] + index, min(sizes[0] - index, 4097))
        end = value.find(b"\0")
        if end < 0 or end > 4096:
            raise RuntimeError("oversized LLVM symbol reader ELF origin string")
        try:
            return value[:end].decode("ascii")
        except UnicodeDecodeError as error:
            raise RuntimeError("unsupported LLVM symbol reader ELF origin encoding") from error

    def validate(value):
        if symbol_origin_expansion(value, origin) and origin_evidence is not None:
            origin_evidence.append(value)

    result = []
    for value in paths:
        path = text(value)
        for entry in path.split(":"):
            validate(entry)
        result.append(path)
    for tag, value in tags:
        if tag == 1:
            validate(text(value))
    return result


def symbol_shadow_origin(tool: Path, private_root: Path, *, uses_origin=True) -> tuple[Path, int]:
    """Mirror only the canonical ancestor spine; sibling links are not copied."""
    if not tool.is_absolute() or len(tool.parts) > 64:
        raise RuntimeError("unsupported LLVM symbol reader shadow-origin path depth")
    original, shadow = Path(tool.anchor), private_root / "tree"
    shadow.mkdir(mode=0o700)
    shadow.chmod(0o700)
    entries = 0
    for index, component in enumerate(tool.parts[1:]):
        final = index == len(tool.parts) - 2
        # A bounded point-in-time name inventory preserves origin lookup order.
        # Library bytes remain external to the executable identity guarantee.
        # Native reader launch always requests the full bounded mirror: ELF
        # metadata cannot exclude runtime origin use or sidecar library paths.
        for sibling in (original.iterdir() if uses_origin else ()):
            entries += 1
            if entries > 8192:
                raise RuntimeError("LLVM symbol reader shadow-origin entry limit exceeded")
            if sibling.name != component:
                try:
                    (shadow / sibling.name).symlink_to(sibling)
                except FileExistsError as error:
                    raise RuntimeError("LLVM symbol reader shadow-origin slot collision") from error
        if final:
            return shadow / component, entries
        original = original / component
        shadow = shadow / component
        shadow.mkdir(mode=0o700)
        shadow.chmod(0o700)
    raise RuntimeError("invalid LLVM symbol reader shadow-origin image path")


def close_symbol_descriptor(descriptor: int) -> None:
    """One close attempt for this call's launch descriptor, separate from rmtree."""
    os.close(descriptor)


@contextmanager
def symbol_copy_stream(open_stream, stage: str):
    """Acquire inside the protected context and retain the first failure."""
    stream = None
    primary = None
    try:
        stream = open_stream()
        yield stream
    except BaseException as error:
        primary = error
        raise
    finally:
        if stream is not None:
            try:
                stream.close()
            except BaseException as close_error:
                if primary is None:
                    if isinstance(close_error, OSError):
                        raise RuntimeError(f"LLVM symbol reader {stage} stream close failed") from close_error
                    raise
                # A buffered writer can fail while flushing; an original/metadata
                # reader can fail while closing. Never retry a possibly released FD
                # or replace the copy/validation failure with optional attribution.
                try:
                    number = close_error.errno if isinstance(close_error, OSError) else None
                    detail = close_error.strerror if isinstance(close_error, OSError) else type(close_error).__name__
                    detail = detail[:256] if isinstance(detail, str) else "unavailable"
                    BaseException.add_note(primary,
                        f"secondary LLVM symbol reader {stage} stream close failure: errno={number}; {detail}")
                except BaseException:
                    pass


def open_symbol_original(tool: Path):
    """Adopt the opened original or make one raw-descriptor close attempt."""
    original_descriptor = os.open(tool, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        return os.fdopen(original_descriptor, "rb", buffering=0)
    except BaseException as adoption_error:
        # The raw descriptor remains ours until fdopen returns its owner.
        # Wrapper construction can fail even after os.open succeeded.
        try:
            close_symbol_descriptor(original_descriptor)
        except BaseException as close_error:
            # One attempt only: Linux can release the FD before EINTR.
            # Keep allocation failures and cancellation as the first cause.
            try:
                number = close_error.errno if isinstance(close_error, OSError) and isinstance(close_error.errno, int) else None
                detail = close_error.strerror if isinstance(close_error, OSError) else type(close_error).__name__
                detail = detail[:256] if isinstance(detail, str) else "unavailable"
                BaseException.add_note(adoption_error,
                    f"secondary LLVM symbol reader original adoption close failure: errno={number}; {detail}")
            except BaseException:
                pass
        raise


@contextmanager
def frozen_symbol_tool_launch(provenance: dict):
    """Launch a private copy immune to writes/replacement of the selected original.

    This does not seal libraries or defend against deliberate same-UID writes
    to private scratch. All ELF bytes and loader settings remain unchanged.
    """
    if not sys.platform.startswith("linux"):
        raise RuntimeError("pinned LLVM symbol reader execution requires Linux proc-fd support")
    argv0 = require_frozen_symbol_mapping(provenance)
    tool = Path(provenance["resolved_nm"])
    temporary = tempfile.TemporaryDirectory(prefix="freak-llvm-nm-")
    descriptor = None
    primary_error = None
    close_failure = None
    try:
        Path(temporary.name).chmod(0o700)
        with symbol_copy_stream(lambda: open_symbol_original(tool), "original source") as source:
            before = os.fstat(source.fileno())
            if not stat.S_ISREG(before.st_mode):
                raise RuntimeError("pinned LLVM symbol reader must be a regular ELF image")
            if before.st_size > 128 * 1024 * 1024:
                raise RuntimeError("LLVM symbol reader private image exceeds the 128 MiB image limit")
            staged_image = Path(temporary.name) / "image"
            digest = hashlib.sha256()
            source.seek(0)
            copied = 0
            with symbol_copy_stream(lambda: staged_image.open("xb"), "private writer") as writer:
                os.fchmod(writer.fileno(), 0o600)
                while chunk := source.read(64 * 1024):
                    copied += len(chunk)
                    if copied > before.st_size:
                        raise RuntimeError("frozen LLVM symbol tool changed while copying its image")
                    digest.update(chunk)
                    writer.write(chunk)
            after = os.fstat(source.fileno())
            if (before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (
                    after.st_size, after.st_mtime_ns, after.st_ctime_ns):
                raise RuntimeError("frozen LLVM symbol tool changed while pinning its image")
            expected = provenance["nm_file"]
            if copied != expected["size_bytes"] or digest.hexdigest() != expected["sha256"]:
                raise RuntimeError("frozen LLVM symbol tool changed or became unavailable")
            origin_evidence = []
            with symbol_copy_stream(lambda: staged_image.open("rb"), "private metadata") as image_stream:
                origin_paths = symbol_elf_origin_paths(image_stream, copied, tool.parent,
                                                      origin_evidence=origin_evidence)
            symbol_loader_origin(tool.parent)  # Validate the supported loader-token grammar.
            origin_evidence.append("runtime-origin-not-excluded")
            uses_origin = True
            snapshot, shadow_entries = symbol_shadow_origin(tool, Path(temporary.name), uses_origin=uses_origin)
            os.replace(staged_image, snapshot)
            if os.access not in os.supports_effective_ids:
                raise RuntimeError("LLVM symbol reader requires effective-credential execute checks")
            # Check the opened object, including effective credentials and ACLs,
            # rather than a pathname or alias that may now name another inode.
            if not os.access(f"/proc/self/fd/{source.fileno()}", os.X_OK, effective_ids=True):
                raise RuntimeError("selected LLVM symbol reader execute permission was revoked or unavailable")
        # The original reader and the private writer are closed before launch.
        snapshot.chmod(0o500)
        if os.statvfs(snapshot).f_flag & os.ST_NOEXEC:
            raise RuntimeError("LLVM symbol reader private-copy storage is mounted noexec; "
                               "set TMPDIR to a private directory on an exec-permitted filesystem")
        descriptor = os.open(snapshot, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK)
        copied_stat = os.fstat(descriptor)
        copied_digest = hashlib.sha256()
        while chunk := os.read(descriptor, 64 * 1024):
            copied_digest.update(chunk)
        if (copied_stat.st_size != copied or copied_digest.hexdigest() != expected["sha256"]
                or (copied_stat.st_dev, copied_stat.st_ino) == (after.st_dev, after.st_ino)):
            raise RuntimeError("LLVM symbol reader private copy identity mismatch")
        executable = f"/proc/self/fd/{descriptor}"
        try:
            proc_image = os.stat(executable)
        except OSError as error:
            raise RuntimeError("pinned LLVM symbol reader execution requires Linux proc-fd support") from error
        if (proc_image.st_dev, proc_image.st_ino) != (copied_stat.st_dev, copied_stat.st_ino):
            raise RuntimeError("pinned LLVM symbol reader proc-fd identity mismatch")
        os.lseek(descriptor, 0, os.SEEK_SET)
        image = {"resolved_nm": str(tool), "argv0": argv0, "executable": executable,
                 "device": copied_stat.st_dev, "inode": copied_stat.st_ino,
                 "size_bytes": copied_stat.st_size, "sha256": copied_digest.hexdigest(),
                 "private_copy": str(snapshot), "private_root": temporary.name,
                 "private_directory_mode": "0700", "image_mode": "0500",
                 "sealed": False, "shadow_entries": shadow_entries, "origin_paths": origin_paths,
                 "origin_mirror_required": uses_origin,
                 "origin_evidence": origin_evidence,
                 "original_image": {"device": after.st_dev, "inode": after.st_ino,
                                    "size_bytes": after.st_size, "sha256": digest.hexdigest()},
                 "identity_guarantee": "private copy is independent of selected-original writes/replacement; "
                                       "malicious same-UID scratch writes and library contents are not sealed; "
                                       "shadow sibling names are a point-in-time inventory",
                 "descriptor_lifetime": "inherited during this guarded job; closed after completion"}
        yield {"argv0": argv0, "executable": executable,
               "pass_fds": (descriptor,), "image": image}
    except BaseException as error:
        primary_error = error
        raise
    finally:
        try:
            # Linux may already have released this descriptor on close failure.
            # A retry could close a descriptor subsequently reused by the caller.
            if descriptor is not None:
                close_symbol_descriptor(descriptor)
        except BaseException as close_error:
            if primary_error is None:
                if isinstance(close_error, OSError):
                    close_failure = RuntimeError("pinned LLVM symbol reader descriptor close failed")
                    raise close_failure from close_error
                close_failure = close_error
                raise
            # Cleanup attribution must not replace a resource/launch failure,
            # even if adding its bounded secondary note itself fails.
            try:
                number = close_error.errno if isinstance(close_error, OSError) and isinstance(close_error.errno, int) else None
                detail = close_error.strerror if isinstance(close_error, OSError) else type(close_error).__name__
                detail = detail[:256] if isinstance(detail, str) else "unavailable"
                BaseException.add_note(primary_error,
                    f"secondary LLVM symbol reader descriptor close failure: errno={number}; {detail}")
            except BaseException:
                pass
        finally:
            # Only this call's private tree is removed; sibling links are never
            # traversed. Preserve an already attributed launch/close failure.
            active_error = primary_error if primary_error is not None else close_failure
            try:
                temporary.cleanup()
            except BaseException as cleanup_error:
                if active_error is None:
                    if isinstance(cleanup_error, OSError):
                        raise RuntimeError("LLVM symbol reader private-copy cleanup failed") from cleanup_error
                    raise
                try:
                    number = cleanup_error.errno if isinstance(cleanup_error, OSError) and isinstance(cleanup_error.errno, int) else None
                    detail = "" if isinstance(cleanup_error, OSError) else "; " + type(cleanup_error).__name__[:256]
                    BaseException.add_note(active_error,
                        "secondary LLVM symbol reader private-copy cleanup failure: "
                        f"errno={number}{detail}")
                except BaseException:
                    pass


def defined_symbols(build, path: Path, directory: Path, timeout: float,
                    *, symbol_tool: dict | None = None) -> set[str]:
    provenance = {"object": symbol_file_provenance(path)}
    try:
        selected = symbol_tool if symbol_tool is not None else llvm_symbol_tool(build, directory / "tool-selection", timeout)
        provenance.update(selected)
        with frozen_symbol_tool_launch(selected) as launch:
            save_json(directory / "provenance.json", provenance)
            save_json(directory / "image.json", launch["image"])
            result = guarded_job(build, [launch["argv0"], "-g", "--defined-only", str(path)],
                                 directory, "native symbol inventory", timeout, 128, 8,
                                 executable=launch["executable"], pass_fds=launch["pass_fds"])
        require_success(result, "llvm-nm")
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
        # Failed test scratch directories are removed; retain attribution in
        # the exception that the benchmark row and assertion context preserve.
        try:
            save_json(directory / "provenance.json", provenance)
        except OSError:
            provenance["artifact_write_failed"] = True
        raise RuntimeError(f"{error}\nsymbol-inventory-provenance="
                           + json.dumps(provenance, ensure_ascii=True, separators=(",", ":"))) from error
    return {line.split()[-1] for line in result.stdout.splitlines() if len(line.split()) >= 2}


def build_tool(repo, work, profile, timeout, build):
    try:
        head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, text=True,
                                       stderr=subprocess.STDOUT).strip()
    except (OSError, subprocess.CalledProcessError) as error:
        raise RuntimeError(f"cannot record repository head: {error}") from error
    clang = shutil.which("clang")
    if not clang:
        raise RuntimeError("clang is required")
    # Each invocation retains its compiler/runtime evidence independently.
    compiler_dir = work / "compiler" / str(time.time_ns())
    compiler_dir.mkdir(parents=True)
    symbol_tool = llvm_symbol_tool(build, compiler_dir / "symbol-tool", timeout)
    # Bound the existing bootstrap's child compiler, without changing the
    # shared smoke harness or its O0 cache/flags.
    original_runner = build.checks.run_with_heartbeat
    bootstrap_jobs = 0
    def bounded_bootstrap(command, **kwargs):
        nonlocal bootstrap_jobs
        bootstrap_jobs += 1
        return guarded_job(build, command, compiler_dir / f"bootstrap-job-{bootstrap_jobs}",
                           kwargs["label"], kwargs.get("timeout_seconds") or timeout,
                           kwargs.get("memory_limit_mb") or 1024,
                           kwargs.get("output_limit_mb", 64), runner=original_runner)
    build.checks.run_with_heartbeat = bounded_bootstrap
    try:
        try:
            compiler = build.bootstrap(clang)
        except SystemExit as error:
            raise RuntimeError(f"bootstrap failed with exit {error.code}; evidence: {compiler_dir}") from error
    finally:
        build.checks.run_with_heartbeat = original_runner
    # v35_seed keeps the generated C next to the tool it linked.
    original = Path(compiler).with_name(Path(compiler).stem + ".fk.c")
    frozen = compiler_dir / "compiler-original.c"
    frozen.write_bytes(original.read_bytes())
    measured = compiler_dir / "compiler-measured.c"
    # Alternate checkouts can predate the transform. Require its hook on the
    # current checkout and on any alternate checkout that has the crate.
    transform_crate = repo / "src/compiler/v4/airframe/freak_mir_transform/src/lib.fk"
    include_transform = repo == Path(__file__).resolve().parent or transform_crate.is_file()
    measured.write_text(instrument(frozen.read_text(), include_transform=include_transform), encoding="utf-8")
    runtime = compiler_dir / "runtime"
    runtime.mkdir(exist_ok=True)
    from freakc.v4_native_runtime import SOURCE_NAMES, RUNTIME_FILE_NAMES, runtime_file
    for name in RUNTIME_FILE_NAMES:
        destination = runtime / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(runtime_file(repo / "freakc/runtime", name).read_bytes())
    flags = ["-pg", "-O1", "-fno-inline"] if profile else ["-O2"]
    tool = compiler_dir / ("v4c_pg" if profile else "v4c")
    command = [clang, *flags, "-w", str(measured), str(runtime / "freak_runtime.c"),
               f"-I{runtime}", "-lm", "-o", str(tool)]
    require_success(guarded_job(build, command, compiler_dir / "build", "benchmark compiler build",
                               timeout, 1024), "benchmark compiler build")
    version = guarded_job(build, [clang, "--version"], compiler_dir / "toolchain",
                          "clang version", 30, 128, 8)
    require_success(version, "clang version")
    # Native linking retains the shared adapter-before-core platform contract.
    # Audit exports first so its compatibility linker flags cannot hide duplicates.
    runtime_objects = []
    for source_name in SOURCE_NAMES:
        name = Path(source_name).stem
        obj = runtime / f"{name}.o"
        result = guarded_job(build, [clang, "-w", "-O2", "-c", str(runtime / f"{name}.c"),
                             f"-I{runtime}", "-o", str(obj)], compiler_dir / f"build-{name}",
                             f"native {name} build", timeout, 1024)
        require_success(result, name)
        runtime_objects.append(obj)
    symbols = [defined_symbols(build, obj, compiler_dir / f"symbols-{obj.stem}", timeout,
                               symbol_tool=symbol_tool)
               for obj in runtime_objects]
    counts = {}
    for exported in symbols:
        for symbol in exported:
            counts[symbol] = counts.get(symbol, 0) + 1
    duplicates = sorted(symbol for symbol, count in counts.items() if count > 1)
    if duplicates:
        raise RuntimeError(f"unexpected runtime symbol collisions: {duplicates}")
    manifest = {"repository_head": head,
                "generated_c_sha256": sha256(frozen), "instrumented_c_sha256": sha256(measured),
                "tool_sha256": sha256(tool), "tool": str(tool), "clang": clang,
                "clang_version": version.stdout, "compiler_flags": flags, "profile": profile,
                "symbol_tool": symbol_tool,
                "runtime_hashes": {name: sha256(runtime / name) for name in RUNTIME_FILE_NAMES},
                "runtime_objects": [str(obj) for obj in runtime_objects],
                "runtime_object_hashes": {str(obj): sha256(obj) for obj in runtime_objects},
                "runtime_symbols": sorted(counts), "runtime_collisions": duplicates,
                "measurement_stages": STAGES if include_transform else LEGACY_STAGES,
                "stage_peak_scope": "cumulative native Linux VmHWM; current RSS sampled inside compiler"}
    save_json(tool.with_suffix(".manifest.json"), manifest)
    return tool, manifest


def measure(build, tool, source, triple, timeout, memory, output, directory, profile, measurement_stages):
    started = time.perf_counter()
    previous = os.environ.get("GMON_OUT_PREFIX")
    if profile:
        os.environ["GMON_OUT_PREFIX"] = str(directory / "gmon")
    try:
        result = guarded_job(build, [str(tool), str(source), triple], directory / "compile",
                             f"V4 benchmark {directory.name}", timeout, memory, output)
    finally:
        if previous is None:
            os.environ.pop("GMON_OUT_PREFIX", None)
        else:
            os.environ["GMON_OUT_PREFIX"] = previous
    elapsed = time.perf_counter() - started
    stages = {}
    stage_names = []
    pattern = r"^V4BENCH stage=(\w+) seconds=([\d.]+) rss_bytes=(\d+) peak_bytes=(\d+) diagnostics=(\d+)$"
    for match in re.finditer(pattern, result.stderr, re.M):
        name, seconds, rss, peak, diagnostics = match.groups()
        stage_names.append(name)
        stages[name] = {"seconds": float(seconds), "rss_mb": int(rss) / 1024**2,
                        "peak_rss_mb": int(peak) / 1024**2, "diagnostics": int(diagnostics)}
    peaks = re.findall(r"^V4BENCH final peak_bytes=(\d+)$", result.stderr, re.M)
    prefix, marker, module = result.stdout.partition("@@V4-MODULE\n")
    emitted = re.findall(r"^v4-build-stage=(\w+) diagnostics=(\d+)$", prefix, re.M)
    error = ""
    if result.returncode:
        error = f"compiler-exit-{result.returncode}"
    elif any(value["diagnostics"] for value in stages.values()) or any(int(d) for _, d in emitted):
        error = "diagnostics"
    elif stage_names != measurement_stages or [name for name, _ in emitted] != BUILD_STAGES:
        error = "incomplete-or-unordered-stages"
    elif len(peaks) != 1 or not marker or "@@V4-MODULE" in module or not module.startswith("target triple = "):
        error = "invalid-module-or-peak-record"
    elif "v4-errors=0\n" not in prefix:
        error = "missing-zero-error-record"
    row = {"status": error or "ok", "total": elapsed,
           "peak_rss_mb": int(peaks[0]) / 1024**2 if len(peaks) == 1 else None, "stages": stages}
    if not error:
        (directory / "module.ll").write_text(module, encoding="utf-8")
        row["module_sha256"] = sha256(directory / "module.ll")
    return row


def check_program(build, manifest, directory, expect_exit, expect_out, timeout):
    obj, exe = directory / "module.o", directory / "native"
    clang = manifest["clang"]
    result = guarded_job(build, [clang, "-w", "-O2", "-c", str(directory / "module.ll"),
                         "-o", str(obj)], directory / "native-compile", "LLVM native compile", timeout, 1024)
    require_success(result, "LLVM native compile")
    symbols = defined_symbols(build, obj, directory / "native-symbols", timeout,
                              symbol_tool=manifest.get("symbol_tool"))
    collisions = sorted(symbols & set(manifest["runtime_symbols"]))
    save_json(directory / "symbol-collisions.json", collisions)
    if collisions:
        return f"unexpected-symbol-collisions:{collisions}"
    command = [clang, str(obj), *manifest["runtime_objects"], "-o", str(exe),
               *build.checks.runtime_platform_final_link_args()]
    linked = guarded_job(build, command, directory / "native-link", "LLVM native link", timeout, 1024)
    require_success(linked, "LLVM native link")
    ran = guarded_job(build, [str(exe)], directory / "native-run", "LLVM native execute", 60, 128, 8)
    if (ran.returncode, ran.stdout, ran.stderr) != (expect_exit, expect_out, ""):
        return f"native-mismatch:exit={ran.returncode},stdout={ran.stdout!r},stderr={ran.stderr!r}"
    return "pass"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--work", type=Path, help="scratch directory (default build/v4_scale_bench)")
    parser.add_argument("--shapes", nargs="+", choices=list(GENERATORS), default=list(GENERATORS))
    parser.add_argument("--sizes", nargs="+", type=int, default=[200, 400, 800, 1600])
    parser.add_argument("--timeout", type=float, default=300)
    parser.add_argument("--build-timeout", type=float, default=120)
    parser.add_argument("--mem-limit-mb", type=int, default=2048, help="compiler process-group RSS+swap ceiling in MiB")
    parser.add_argument("--output-limit-mb", type=int, default=64, help="per-stream capture ceiling in MiB")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--profile", action="store_true", help="collect whole-run gprof; profile timings are not benchmark timings")
    parser.add_argument("--json", type=Path)
    parser.add_argument("--tool", type=Path, help="reuse a frozen instrumented tool and adjacent manifest")
    args = parser.parse_args()
    if not sys.platform.startswith("linux"):
        parser.error("native RSS measurement currently supports Linux only")
    if (any(size <= 0 for size in args.sizes)
            or not all(math.isfinite(value) for value in (args.timeout, args.build_timeout))
            or min(args.timeout, args.build_timeout, args.mem_limit_mb, args.output_limit_mb) <= 0):
        parser.error("sizes and resource limits must be positive")
    repo = args.repo.resolve()
    os.chdir(repo)
    build = load_build(repo)
    work = (args.work or repo / "build/v4_scale_bench").resolve()
    work.mkdir(parents=True, exist_ok=True)
    results = []
    failed = False
    try:
        if args.tool:
            tool = args.tool.resolve()
            manifest = json.loads(tool.with_suffix(".manifest.json").read_text())
            if sha256(tool) != manifest["tool_sha256"] or bool(args.profile) != manifest["profile"]:
                raise RuntimeError("reused compiler hash/profile mode differs from manifest")
            for path, digest in manifest["runtime_object_hashes"].items():
                if sha256(Path(path)) != digest:
                    raise RuntimeError("frozen native runtime object changed")
        else:
            tool, manifest = build_tool(repo, work, args.profile, args.build_timeout, build)
        measurement_stages = manifest.get("measurement_stages", LEGACY_STAGES)
        if measurement_stages not in (STAGES, LEGACY_STAGES):
            raise RuntimeError("unknown V4 benchmark measurement stages in compiler manifest")
        triple = build.host_target()
        for shape in args.shapes:
            print(f"\n== {shape} ==", flush=True)
            print("  size   lines    total peak MiB " + " ".join(f"{stage:>9}" for stage in measurement_stages) + "  check", flush=True)
            previous = None
            for size in args.sizes:
                directory = work / f"{shape}_{size}_{time.time_ns()}"
                directory.mkdir()
                text, expect_exit, expect_stdout = GENERATORS[shape](size)
                source = directory / "source.fk"
                source.write_text(text, encoding="utf-8")
                row = {"shape": shape, "size": size, "lines": text.count("\n"), "source_sha256": sha256(source),
                       "tool_manifest": str(tool.with_suffix(".manifest.json")),
                       "tool_manifest_sha256": sha256(tool.with_suffix(".manifest.json")),
                       "compiler_head": manifest.get("repository_head"),
                       "compiler_c_sha256": manifest.get("generated_c_sha256"),
                       "tool_sha256": manifest["tool_sha256"], "artifacts": str(directory),
                       "expected_exit": expect_exit, "expected_stdout": expect_stdout, "profile": args.profile}
                try:
                    row.update(measure(build, tool, source, triple, args.timeout, args.mem_limit_mb,
                                       args.output_limit_mb, directory, args.profile, measurement_stages))
                    if row["status"] == "ok" and args.check:
                        row["check"] = check_program(build, manifest, directory, expect_exit, expect_stdout, args.build_timeout)
                        if row["check"] != "pass":
                            row["status"] = "native-check-failed"
                    if args.profile and row["status"] == "ok":
                        gprof = shutil.which("gprof")
                        profiles = list(directory.glob("gmon.*"))
                        if not gprof or len(profiles) != 1:
                            raise RuntimeError("expected exactly one gprof data file and an available gprof")
                        result = guarded_job(build, [gprof, "-b", str(tool), str(profiles[0])],
                                             directory / "gprof", "gprof report", 60, 512, 64)
                        require_success(result, "gprof")
                except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
                    row.update(status="failed", failure=str(error))
                results.append(row)
                save_json(directory / "result.json", row)
                save_json(args.json or work / "results.json", results)
                failed |= row["status"] != "ok"
                cells = " ".join(f"{row.get('stages', {}).get(stage, {}).get('seconds', float('nan')):9.3f}"
                                 for stage in measurement_stages)
                peak = row.get("peak_rss_mb")
                print(f"{size:6} {row['lines']:7} {row.get('total', float('nan')):8.3f} "
                      f"{peak if peak is not None else float('nan'):8.1f} {cells}  {row.get('check', row['status'])}", flush=True)
                if row["status"] != "ok":
                    print(row.get("failure", row["status"]), flush=True)
                    break
                if previous:
                    ratio = row["lines"] / previous["lines"]
                    growth = [f"{row['stages'][stage]['seconds'] / previous['stages'][stage]['seconds']:8.2f}x"
                              if previous["stages"][stage]["seconds"] > 0.02 else "        -"
                              for stage in measurement_stages]
                    print(f"       {ratio:6.2f}x {row['total']/previous['total']:7.2f}x "
                          f"{row['peak_rss_mb']/previous['peak_rss_mb']:7.2f}x " + " ".join(growth), flush=True)
                previous = row
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
        save_json(args.json or work / "results.json", {"status": "build-failed", "failure": str(error), "results": results})
        print(str(error), file=sys.stderr)
        return 1
    print("\nStage peaks are cumulative native Linux VmHWM; stages under 0.02 s are not growth-rated.", flush=True)
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
