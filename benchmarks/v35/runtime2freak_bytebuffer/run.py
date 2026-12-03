#!/usr/bin/env python3
"""Check or measure an admitted R1.5 ByteBuffer leaf from native C."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import statistics
import subprocess

HERE = Path(__file__).resolve().parent
RUNTIME = HERE.parents[2] / "freakc" / "runtime"
CC = "/usr/bin/gcc"
NM = "/usr/bin/nm"
OBJDUMP = "/usr/bin/objdump"
SIZE = "/usr/bin/size"
TASKSET = "/usr/bin/taskset"
SYMBOL = "r2f_bb_bswap64"
ENV = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "LANG": "C"}
PINNED_FLAGS = ("-g0", "-m64", "-march=x86-64", "-mtune=generic", "-fPIC")
SELECT = "-DFREAK_RUNTIME2FREAK_BYTEBUFFER=1"
AUDIT = ("-DFREAK_WORD_FOUNDATION_AUDIT=1", "-DFREAK_C_RUNTIME_OWNERSHIP_AUDIT=1")


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def run(*argv, check=True):
    done = subprocess.run(argv, env=ENV, text=True, capture_output=True, timeout=120)
    if check and done.returncode:
        raise RuntimeError(f"{argv!r}: exit {done.returncode}\n{done.stdout}{done.stderr}")
    return done


def compile_c(source, out, level, *flags):
    run(CC, f"-O{level}", *PINNED_FLAGS, "-I", RUNTIME, *flags, "-c", source, "-o", out)


def native_runtime(out, level, *flags):
    compile_c(RUNTIME / "freak_runtime.c", out, level, *flags)


def link(output, *inputs, check=True):
    return run(CC, "-m64", *inputs, "-lm", "-o", output, check=check)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(out, leaf, level):
    base = out / "audit-base.o"
    zero = out / "audit-zero.o"
    selected = out / "audit-selected.o"
    invalid = run(CC, "-E", "-DFREAK_RUNTIME2FREAK_BYTEBUFFER=2", RUNTIME / "freak_runtime.c",
                  "-o", os.devnull, check=False)
    require(invalid.returncode != 0 and "FREAK_RUNTIME2FREAK_BYTEBUFFER must be 0 or 1" in invalid.stderr,
            "invalid selector silently chose a runtime")
    native_runtime(base, level, *AUDIT)
    native_runtime(zero, level, *AUDIT, "-DFREAK_RUNTIME2FREAK_BYTEBUFFER=0")
    native_runtime(selected, level, *AUDIT, SELECT)
    require(base.read_bytes() == zero.read_bytes(), "unset and explicitly disabled runtime differ")
    base_undef = set(run(NM, "-u", base).stdout.split())
    selected_undef = set(run(NM, "-u", selected).stdout.split())
    require(SYMBOL not in base_undef and selected_undef - base_undef == {SYMBOL} and
            base_undef <= selected_undef, "unexpected unbound runtime symbol change")
    names = run(NM, "-g", "--defined-only", leaf).stdout.splitlines()
    exports = [line.split()[-1] for line in names if re.fullmatch(r"[a-fA-F0-9]+\s+T\s+\w+", line)]
    require(exports == [SYMBOL], "leaf does not provide exactly the expected strong text symbol")

    driver = out / "check.o"
    compile_c(HERE / "check.c", driver, 2, "-Wall", "-Wextra", "-Werror")
    missing = link(out / "missing", driver, selected, check=False)
    require(missing.returncode != 0 and SYMBOL in missing.stderr and not (out / "missing").exists(),
            "selected runtime linked without its FREAK leaf or failed for another reason")
    (out / "missing.log").write_text(missing.stderr)
    link(out / "base", driver, base)
    link(out / "selected-direct", driver, selected, leaf)
    asm = run(OBJDUMP, "-d", out / "selected-direct").stdout
    direct_calls = [line.strip() for line in asm.splitlines() if
                    re.search(r"\bcallq?\s+[a-fA-F0-9]+\s+<" + SYMBOL + r">", line)]
    # O0 preserves one shared native swap wrapper; O2 can inline that wrapper.
    require(direct_calls, "unwrapped runtime does not call the linked FREAK leaf")
    (out / "linked-calls.txt").write_text("\n".join(direct_calls) + "\n")

    driver_counted = out / "check-counted.o"
    compile_c(HERE / "check.c", driver_counted, 2, "-Wall", "-Wextra", "-Werror",
              "-DCHECK_FREAK_PROVIDER=1")
    link(out / "selected-counted", driver_counted, selected, leaf, f"-Wl,--wrap={SYMBOL}")
    observed = {}
    fixtures = ("base", "selected-direct", "selected-counted")
    cases = 4170
    expected = {"creations": 2 * cases, "allocations": 4 * cases, "growths": 2 * cases,
                "copied_bytes": 45 * cases, "releases": 2 * cases}
    for lane in fixtures:
        result = run(out / lane)
        marker = f"cases={cases}"
        if lane == "selected-counted":
            marker += f" swap_calls={2 * cases}"
        require(result.stdout.strip() == marker, f"{lane}: unexpected compatibility result")
        prefix = "FREAK_RUNTIME_STATS "
        require(result.stderr.startswith(prefix), f"{lane}: no runtime audit")
        audit = json.loads(result.stderr[len(prefix):])
        require(audit["schema"] == "freak-v3-runtime-stats-v1" and
                all(audit["counters"][f"byte_buffer_{key}"] == count for key, count in expected.items()),
                f"{lane}: incorrect resource counters")
        observed[lane] = {"result": marker, "counters": audit["counters"]}
    require(len({json.dumps(x["counters"], sort_keys=True) for x in observed.values()}) == 1,
            "audit counters differ across native C consumers")
    return {"profile": f"O{level}", "leaf_sha256": digest(leaf),
            "direct_calls": direct_calls, "lanes": observed}


def sections(path):
    size_text = run(SIZE, "-A", path).stdout
    text_size = re.search(r"^\.text\s+(\d+)", size_text, re.M)
    require(text_size is not None, f"missing .text: {path}")
    return {"file_bytes": path.stat().st_size, "text_bytes": int(text_size.group(1)),
            "sha256": digest(path)}


def measure(out, leaf, level, cpu, repeats):
    core_base = out / "deploy-base.o"
    core_freak = out / "deploy-freak.o"
    native_runtime(core_base, level)
    native_runtime(core_freak, level, SELECT)
    driver = out / "measure-runtime.o"
    compile_c(HERE / "measure.c", driver, level, "-DMEASURE_BYTEBUFFER=1")
    link(out / "runtime-base", driver, core_base)
    link(out / "runtime-freak", driver, core_freak, leaf)

    driver = out / "measure-leaf-external.o"
    compile_c(HERE / "measure.c", driver, level)
    inline_driver = out / "measure-leaf-inline.o"
    compile_c(HERE / "measure.c", inline_driver, level, "-DLEAF_INLINE_CONTROL=1")
    c_leaf = out / "reference-call.o"
    compile_c(HERE / "reference_swap64.c", c_leaf, level)
    link(out / "leaf-inline", inline_driver)
    link(out / "leaf-c-call", driver, c_leaf)
    link(out / "leaf-freak-call", driver, leaf)
    observed = {}
    suites = (("be", ("runtime-base", "runtime-freak")),
              ("le", ("runtime-base", "runtime-freak")),
              ("memory", ("runtime-base", "runtime-freak")),
              ("leaf", ("leaf-inline", "leaf-c-call", "leaf-freak-call")))
    for mode, lanes in suites:
        observed[mode] = {lane: [] for lane in lanes}
        wanted_checksum = None

        def sample(lane):
            args = [] if mode == "leaf" else [mode]
            result = run(TASKSET, "-c", str(cpu), out / lane, *args)
            fields = result.stdout.split()
            require(len(fields) == (3 if mode == "leaf" else 4) and
                    fields[0] == ("LEAF" if mode == "leaf" else "LE" if mode == "le" else "BE"),
                    f"{lane}/{mode}: unexpected sample: {result.stdout}")
            return {"ns_per_operation": float(fields[1]), "checksum": fields[2],
                    **({"peak_rss_kib": int(fields[3])} if mode != "leaf" else {})}

        for lane in lanes:  # discard one warm-up per mode and variant
            sample(lane)
        for turn in range(repeats):
            # Rotate every repetition, not all C runs then all FREAK runs.
            offset = turn % len(lanes)
            for lane in lanes[offset:] + lanes[:offset]:
                stats = sample(lane)
                if wanted_checksum is None:
                    wanted_checksum = stats["checksum"]
                require(stats["checksum"] == wanted_checksum, f"{lane}/{mode}: checksum mismatch")
                observed[mode][lane].append(stats)
    return {
        "profile": f"O{level}", "cpu": cpu, "repetitions": repeats,
        "clock": "CLOCK_MONOTONIC", "peak_rss_source": "/proc/self/status VmHWM",
        "toolchain": run(CC, "--version").stdout.splitlines()[0],
        "build_flags": [f"-O{level}", *PINNED_FLAGS],
        "leaf_artifact_bytes": leaf.stat().st_size, "leaf_sha256": digest(leaf),
        "footprint": {name: sections(out / name) for name in
                      ("deploy-base.o", "deploy-freak.o", "runtime-base", "runtime-freak")},
        "samples": observed,
        "median": {mode: {lane: {
            key: statistics.median(sample[key] for sample in samples)
            for key in ("ns_per_operation", "peak_rss_kib") if key in samples[0]}
            for lane, samples in lanes.items()} for mode, lanes in observed.items()},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--leaf", type=Path, required=True, help="already-admitted .o or .a")
    parser.add_argument("--output", type=Path, required=True, help="new evidence directory")
    parser.add_argument("--opt", choices=(0, 2, 3), type=int, default=2)
    parser.add_argument("--benchmark", action="store_true")
    parser.add_argument("--cpu", type=int)
    parser.add_argument("--repeats", type=int, default=9)
    args = parser.parse_args()
    require(platform.system() == "Linux" and platform.machine() == "x86_64", "requires Linux x86-64")
    require(args.leaf.suffix in (".a", ".o"), "expected standalone archive or object")
    require(args.repeats >= 3, "use at least three repetitions")
    leaf = args.leaf.resolve(strict=True)
    out = args.output.resolve()
    out.mkdir()
    report = verify(out, leaf, args.opt)
    print(json.dumps(report, indent=2), flush=True)
    (out / "check.json").write_text(json.dumps(report, indent=2) + "\n")
    if args.benchmark:
        affinity = os.sched_getaffinity(0)
        cpu = args.cpu if args.cpu is not None else min(affinity)
        require(cpu in affinity, "requested CPU is not available")
        report = measure(out, leaf, args.opt, cpu, args.repeats)
        (out / "bench.json").write_text(json.dumps(report, indent=2) + "\n")
        print(json.dumps(report["median"], indent=2))


if __name__ == "__main__":
    main()
