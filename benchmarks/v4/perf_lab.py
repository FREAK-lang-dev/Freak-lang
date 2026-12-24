"""Compile-time performance lab: V4 against V3.5 -> C -> Clang, source to binary.

Every case is built end to end into a native program by each route, three
times by default, and the lab reports medians (pinned method of
``compiler_superlinear_speed.md``: per-metric medians of ordinary runs on one
host, no timing thresholds). Routes:

* ``v4``: ``build_v4.py SRC -o BIN [--bootstrap-root] --compiler V4``, the
  V4 development route: V4 compiles to an LLVM module, Clang links it at -O2
  with the hash-cached runtime objects. ``--v4-compiler`` is the compiler
  ``build_v4.bootstrap`` makes from V3.5's C at the level
  ``freak bootstrap-v4`` builds the release engine with (read from
  ``src/cli/bootstrap.fk``).
* ``v4-o2`` (``--v4-o2-compiler``): the same route with a V4 compiler whose
  C was compiled at -O2 (``build_v4.bootstrap(clang, 2)``): what an -O2
  engine build would buy, not what ships.
* ``v35-c``: ``freak build SRC --c -o BIN`` with the shipping V3.5 CLI
  (``--freak``): V3.5 emits C, Clang compiles and links it at -O2 against
  the CLI's runtime cache.
* ``--frontend`` adds two compiler-only routes, compared with each other:
  ``v4-front`` runs the V4 compiler binary to its LLVM module (as
  ``build_v4.emit_module`` does, without Python or the link) and
  ``v35-front`` runs ``freak transpile SRC --c`` (V3.5 to C, no Clang).

The corpus:

* ``parity``: the "V4 parity with V3" corpus (``tests/v4_parity``): every
  tests/suite program V3.5 accepts plus the V3 golden programs, built by V4
  in bootstrap root mode as that gate builds them.
* ``shapes``: ``v4_scale_bench.py`` generators: sibling loops at 16, 64, 128
  and 256 loops (the #161 shape) and the tasks, long and calls shapes at 800.
* ``real``: ``benchmarks/v4/runtime_vs_v3/json.fk`` (std::json through the
  std prelude, about 1,000 lines after the join).
* ``large`` (``--large``, one sample): the V4 compiler itself, the 22 crates
  plus ``tools/build_llvm.fk`` (about 96,000 lines): V4 in bootstrap mode,
  and V3.5's compiler with the V4 host profile then Clang -O2 (the CLI has
  no flag for that profile, so this row drives ``freakc_v35`` directly).

Each sample records wall time and the user+system CPU time of the build
process tree (``os.wait4``). Rounds rotate which route goes first. A case
counts only when every route builds it in every sample. The report gives
per-case ratios V4/V3.5 and their median and worst case over the corpus.

Run from the repository root (build/freak is the V3.5 CLI built with the
ci.yml "Build full CLI" steps)::

    python -B -u benchmarks/v4/perf_lab.py --freak build/freak \\
        --v4-o2-compiler build/v4_smoke/v35_seed/freak_v4_compiler_O2/freak_v4_compiler_O2 \\
        --json benchmarks/v4/perf_lab.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import signal
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "src" / "compiler" / "v4" / "tools"
BUILD_V4 = TOOLS / "build_v4.py"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests" / "v4_parity"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import v4_scale_bench as scale  # noqa: E402
import run_parity  # noqa: E402
# One stop policy for both benchmark drivers: how long an interrupted build
# gets to close its own process trees.
from runtime_vs_v3 import STOP_GRACE_SECONDS  # noqa: E402

SCHEMA = "freak.v4.perf-lab.v1"
# Characters of a failed build's output the JSON report keeps.
LOG_TAIL = 2000
# The shapes and sizes named in the release checklist row's brief: the
# sibling-loop residual shape across four doublings, and the three linear
# shapes at the size where earlier reports put V3 and V4 near each other.
SHAPE_CASES = (("loops", 16), ("loops", 64), ("loops", 128), ("loops", 256),
               ("tasks", 800), ("long", 800), ("calls", 800))
REAL_PROGRAM = ROOT / "benchmarks" / "v4" / "runtime_vs_v3" / "json.fk"
BUILD_TIMEOUT_SECONDS = 3600
# The exit a build stopped at BUILD_TIMEOUT_SECONDS reports if its wrapper
# still exited 0 (coreutils timeout's convention), so callers count it failed.
TIMEOUT_EXIT = 124
# build_v4.emit_module's module start marker in build_llvm.fk's output.
MODULE_MARKER = re.compile(r"^@@V4-MODULE\r?$", re.MULTILINE)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def clean_env() -> dict[str, str]:
    env = dict(os.environ)
    for key in ("FREAK_HOME", "FREAK_IRBUILDER", "FREAK_IRBUILDER_TRACE", "FREAK_V4_COMPILER",
                "FREAK_TIMINGS", "CFLAGS", "LDFLAGS"):
        env.pop(key, None)
    # The V3.5 CLI looks for Clang in its own order; V4 takes PATH's. One
    # comparison uses one Clang, the one the report names.
    env["FREAK_CLANG"] = shutil.which("clang") or "clang"
    return env


def timed(command: list[str], cwd: Path) -> dict:
    """Wall and process-tree CPU seconds of one build, with its exit and log tail."""
    with tempfile.TemporaryFile() as log:
        started = time.perf_counter()
        # Own session, so stop_tree can signal the wrapper's whole group.
        process = subprocess.Popen(command, cwd=cwd, stdout=log, stderr=subprocess.STDOUT,
                                   stdin=subprocess.DEVNULL, env=clean_env(), start_new_session=True)
        # os.wait4 has no timeout. At the deadline a timer signals the build's
        # group like stop_tree does (SIGINT, then SIGKILL after the grace
        # period) but leaves the reaping to wait4 below.
        finished = threading.Event()
        timed_out = threading.Event()

        def stop_at_deadline() -> None:
            if finished.is_set():
                return
            timed_out.set()
            for signum in (signal.SIGINT, signal.SIGKILL):
                try:
                    os.killpg(process.pid, signum)
                except ProcessLookupError:
                    # The whole group has already exited.
                    return
                if finished.wait(STOP_GRACE_SECONDS):
                    return

        deadline = threading.Timer(BUILD_TIMEOUT_SECONDS, stop_at_deadline)
        deadline.daemon = True
        deadline.start()
        try:
            _, status, usage = os.wait4(process.pid, 0)
        except BaseException:
            finished.set()
            deadline.cancel()
            stop_tree(process)
            raise
        finished.set()
        deadline.cancel()
        process.returncode = os.waitstatus_to_exitcode(status)
        if timed_out.is_set():
            # Children the wrapper left behind in its group.
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                # Nothing of the group is left to kill.
                pass
        wall = time.perf_counter() - started
        log.seek(0)
        output = log.read()
    text = output.decode("utf-8", "replace")
    exit_code = process.returncode
    if timed_out.is_set():
        text += f"\nbuild stopped after {BUILD_TIMEOUT_SECONDS} s"
        exit_code = exit_code or TIMEOUT_EXIT
    return {"wall": wall, "cpu": usage.ru_utime + usage.ru_stime,
            "maxrss_kib": maxrss_kib(usage), "exit": exit_code, "timed_out": timed_out.is_set(),
            "log": text[-LOG_TAIL:], "output": text, "module_markers": len(MODULE_MARKER.findall(text))}


def maxrss_kib(usage) -> int:
    """Peak resident set in KiB: getrusage reports bytes on macOS, KiB elsewhere."""
    return usage.ru_maxrss // 1024 if sys.platform == "darwin" else usage.ru_maxrss


def stop_tree(process: subprocess.Popen) -> None:
    """Stop an interrupted or timed-out build and reap it.

    build_v4.py runs the compiler and Clang through check_v4's ProcessTree,
    which starts each in its own session, so killing the wrapper's process
    group would leave them running. SIGINT lets the wrapper's
    run_with_heartbeat close those trees itself; whatever is left of the
    wrapper's group after STOP_GRACE_SECONDS is killed.
    """
    if process.poll() is None:
        try:
            os.killpg(process.pid, signal.SIGINT)
        except ProcessLookupError:
            # The group already exited between poll() and the signal.
            pass
        try:
            process.wait(timeout=STOP_GRACE_SECONDS)
        except subprocess.TimeoutExpired:
            # The wrapper did not finish its cleanup in time: SIGKILL below.
            pass
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        # Nothing of the group is left to kill.
        pass
    process.wait()


class Case:
    def __init__(self, group: str, name: str, source: Path, bootstrap: bool, lines: int):
        self.group, self.name, self.source, self.bootstrap, self.lines = group, name, source, bootstrap, lines


def parity_cases() -> list[Case]:
    programs = run_parity.load_manifest(run_parity.discover_corpora(),
                                        json.loads(run_parity.MANIFEST.read_text(encoding="utf-8")))
    cases = []
    for program in programs:
        # The bench corpus is runtime benchmarks, timed by runtime_vs_v3.py.
        if program.v35_rejected or program.corpus not in ("suite", "golden"):
            continue
        text = program.path.read_text(encoding="utf-8")
        cases.append(Case("parity", program.ident, program.path, True, text.count("\n")))
    return cases


def shape_cases(scratch: Path) -> list[Case]:
    cases = []
    for shape, size in SHAPE_CASES:
        text, _, _ = scale.GENERATORS[shape](size)
        path = scratch / "shapes" / f"{shape}_{size}.fk"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        cases.append(Case("shapes", f"{shape}{size}", path, False, text.count("\n")))
    return cases


def real_cases() -> list[Case]:
    return [Case("real", "runtime_vs_v3/json", REAL_PROGRAM, True,
                 REAL_PROGRAM.read_text(encoding="utf-8").count("\n"))]


# Each V4 route's ratio is taken against the V3.5 route of the same scope.
BASELINE = {"v4": "v35-c", "v4-o2": "v35-c", "v4-front": "v35-front"}


def route_command(route: str, case: Case, out: Path, args) -> list[str]:
    if route == "v4-front":
        command = [str(args.v4_compiler), str(case.source), args.target]
        if case.bootstrap:
            command += ["unwind", "bootstrap"]
        return command + ["std=" + str(args.std_root)]
    if route == "v35-front":
        return [str(args.freak), "transpile", str(out.parent / case.source.name), "--c"]
    if route in ("v4", "v4-o2"):
        compiler = args.v4_compiler if route == "v4" else args.v4_o2_compiler
        command = [sys.executable, "-B", str(BUILD_V4), str(case.source), "-o", str(out),
                   "--compiler", str(compiler)]
        if case.bootstrap:
            command.append("--bootstrap-root")
        return command
    return [str(args.freak), "build", str(case.source), "--c", "-o", str(out)]


def loadavg() -> list[float]:
    try:
        return [round(value, 2) for value in os.getloadavg()]
    except OSError:
        return []


def cpu_model() -> str:
    try:
        for line in Path("/proc/cpuinfo").read_text(encoding="utf-8").splitlines():
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    except OSError:
        # No /proc/cpuinfo (macOS, Windows): fall back to platform.processor().
        pass
    return platform.processor()


def first_line(command: list[str]) -> str:
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=60, env=clean_env())
        lines = (result.stdout or result.stderr).strip().splitlines()
        return lines[0] if lines else ""
    except (OSError, subprocess.SubprocessError) as exc:
        return f"unavailable: {exc}"


def measure_case(case: Case, routes: list[str], samples: int, work: Path, args) -> dict:
    row = {"group": case.group, "name": case.name, "lines": case.lines,
           "source_sha256": sha256(case.source), "bootstrap_root": case.bootstrap,
           "loadavg_before": loadavg(), "routes": {route: [] for route in routes}}
    for sample in range(samples):
        shift = sample % len(routes)
        for route in routes[shift:] + routes[:shift]:
            directory = work / route / case.group / case.name.replace("/", "_")
            directory.mkdir(parents=True, exist_ok=True)
            out = directory / "program"
            out.unlink(missing_ok=True)
            if route == "v35-front":
                shutil.copyfile(case.source, directory / case.source.name)
                out = directory / (case.source.name + ".c")
                out.unlink(missing_ok=True)
            result = timed(route_command(route, case, out, args), directory)
            # build_llvm.fk exits 0 after printing v4-errors for a rejected
            # source, so a frontend sample counts only with exactly one module
            # (the contract build_v4.emit_module checks).
            produced = result["module_markers"] == 1 if route == "v4-front" else out.is_file()
            ok = result["exit"] == 0 and produced
            entry = {"sample": sample, "wall": round(result["wall"], 4), "cpu": round(result["cpu"], 4),
                     "maxrss_kib": result["maxrss_kib"], "ok": ok}
            if not ok:
                entry["exit"] = result["exit"]
                entry["log"] = result["log"]
            row["routes"][route].append(entry)
    row["loadavg_after"] = loadavg()
    summarize_row(row, routes)
    return row


def summarize_row(row: dict, routes: list[str]) -> None:
    row["ok"] = all(entry["ok"] for route in routes for entry in row["routes"][route])
    if not row["ok"]:
        return
    for route in routes:
        runs = row["routes"][route]
        row[f"{route}_wall"] = round(statistics.median(r["wall"] for r in runs), 4)
        row[f"{route}_cpu"] = round(statistics.median(r["cpu"] for r in runs), 4)
    for route in routes:
        base = BASELINE.get(route)
        if base in routes:
            row[f"{route}_ratio_wall"] = round(row[f"{route}_wall"] / row[f"{base}_wall"], 3)
            row[f"{route}_ratio_cpu"] = round(row[f"{route}_cpu"] / row[f"{base}_cpu"], 3)


def large_row(args, work: Path) -> dict:
    """The V4 compiler built by each compiler, source to binary, one sample."""
    sys.path.insert(0, str(TOOLS))
    import check_v4
    import v35_seed
    clang = shutil.which("clang") or "clang"
    text = v35_seed.tool_source(check_v4.V4_ROOT / "tools" / "build_llvm.fk")
    directory = work / "large"
    directory.mkdir(parents=True, exist_ok=True)
    flat = directory / "freak_v4_compiler.fk"
    flat.write_text(text, encoding="utf-8", newline="\n")
    row = {"group": "large", "name": "v4-compiler", "lines": text.count("\n"),
           "source_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(), "bootstrap_root": True,
           "loadavg_before": loadavg(), "routes": {}}
    v35 = v35_seed.v35_compiler(clang)
    emitted = directory / "freak_v4_compiler.fk.c"
    emitted.unlink(missing_ok=True)
    transpile = timed([str(v35), str(flat), "--c", v35_seed.HOST_PROFILE], directory)
    v35_out = directory / "v35_c_program"
    link = timed([clang, "-O2", *v35_seed.C_FLAGS, str(emitted), str(check_v4.RUNTIME_ROOT / "freak_runtime.c"),
                  f"-I{check_v4.RUNTIME_ROOT}", "-o", str(v35_out),
                  *check_v4.runtime_platform_final_link_args()], directory) if transpile["exit"] == 0 else None
    row["routes"]["v35-c"] = [{"sample": 0, "ok": bool(link and link["exit"] == 0),
                               "wall": round(transpile["wall"] + (link["wall"] if link else 0), 4),
                               "cpu": round(transpile["cpu"] + (link["cpu"] if link else 0), 4),
                               "stages": {"v35_to_c_wall": round(transpile["wall"], 4),
                                          "clang_o2_wall": round(link["wall"], 4) if link else None}}]
    for route in [r for r in args.routes if r in ("v4", "v4-o2")]:
        compiler = args.v4_compiler if route == "v4" else args.v4_o2_compiler
        out = directory / f"{route}_program"
        result = timed([sys.executable, "-B", str(BUILD_V4), str(flat), "-o", str(out),
                        "--bootstrap-root", "--compiler", str(compiler)], directory)
        entry = {"sample": 0, "ok": result["exit"] == 0 and out.is_file(), "wall": round(result["wall"], 4),
                 "cpu": round(result["cpu"], 4), "maxrss_kib": result["maxrss_kib"]}
        if not entry["ok"]:
            entry["log"] = result["log"]
        row["routes"][route] = [entry]
    row["loadavg_after"] = loadavg()
    summarize_row(row, [r for r in args.routes if r in ("v4", "v4-o2", "v35-c")])
    return row


def corpus_summary(rows: list[dict], routes: list[str]) -> dict:
    summary = {}
    for route in routes:
        if route not in BASELINE:
            continue
        for metric in ("wall", "cpu"):
            key = f"{route}_ratio_{metric}"
            groups = {}
            for row in rows:
                if row.get("ok") and key in row and row["group"] != "large":
                    groups.setdefault(row["group"], []).append(row[key])
                    groups.setdefault("all", []).append(row[key])
            for group, ratios in groups.items():
                summary[f"{route}/{metric}/{group}"] = {
                    "cases": len(ratios), "median": round(statistics.median(ratios), 3),
                    "worst": round(max(ratios), 3), "best": round(min(ratios), 3)}
    return summary


def shipping_engine_opt() -> int:
    """The Clang level ``freak bootstrap-v4`` compiles the V4 engine with."""
    source = (ROOT / "src" / "cli" / "bootstrap.fk").read_text(encoding="utf-8")
    levels = re.findall(r'^pilot CLI_BOOTSTRAP_ENGINE_OPT = "([0-3])"\r?$', source, re.MULTILINE)
    if len(levels) != 1:
        raise RuntimeError(f"src/cli/bootstrap.fk names {len(levels)} engine levels, expected one")
    return int(levels[0])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--freak", type=Path, default=ROOT / "build" / "freak", help="the V3.5 CLI")
    parser.add_argument("--v4-compiler", type=Path, default=None)
    parser.add_argument("--v4-o2-compiler", type=Path, default=None)
    parser.add_argument("--groups", nargs="+", choices=("parity", "shapes", "real"),
                        default=["parity", "shapes", "real"])
    parser.add_argument("--case", action="append", default=None, help="only cases whose name contains this")
    parser.add_argument("--large", action="store_true", help="also build the V4 compiler itself (one sample)")
    parser.add_argument("--frontend", action="store_true", help="also time both compilers without Clang")
    parser.add_argument("--samples", type=int, default=3, help="timed builds per route (at least 1)")
    parser.add_argument("--work", type=Path, default=None)
    parser.add_argument("--json", type=Path, default=None)
    args = parser.parse_args()
    if args.samples < 1:
        parser.error(f"--samples must be at least 1, got {args.samples}")

    clang = shutil.which("clang") or "clang"
    args.freak = args.freak.resolve()
    if not args.freak.is_file():
        parser.error(f"V3.5 CLI not found: {args.freak}")
    if args.v4_compiler is None:
        sys.path.insert(0, str(TOOLS))
        import build_v4
        args.v4_compiler = build_v4.bootstrap(clang, shipping_engine_opt(), allow_prebuilt=False)
    args.v4_compiler = args.v4_compiler.resolve()
    args.routes = ["v4", "v35-c"]
    if args.v4_o2_compiler:
        args.v4_o2_compiler = args.v4_o2_compiler.resolve()
        args.routes = ["v4", "v4-o2", "v35-c"]
    if args.frontend:
        args.routes += ["v4-front", "v35-front"]
    sys.path.insert(0, str(TOOLS))
    import build_v4
    args.target = build_v4.host_target()
    # Every build route runs under clean_env(), which drops FREAK_HOME, so
    # build_v4 children read this checkout's std/. The v4-front route
    # names the same root rather than build_v4.std_root(), which would
    # follow an inherited FREAK_HOME.
    args.std_root = ROOT / "std"

    scratch = tempfile.TemporaryDirectory(prefix="freak-perf-lab-") if args.work is None else None
    work = Path(scratch.name) if scratch else args.work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    cases = []
    if "parity" in args.groups:
        cases += parity_cases()
    if "shapes" in args.groups:
        cases += shape_cases(work)
    if "real" in args.groups:
        cases += real_cases()
    if args.case:
        cases = [c for c in cases if any(part in c.name for part in args.case)]

    report = {"schema": SCHEMA, "host": platform.platform(), "cpu": cpu_model(), "cpus": os.cpu_count(),
              "python": platform.python_version(),
              "git_head": first_line(["git", "-C", str(ROOT), "rev-parse", "HEAD"]),
              "clang": first_line([clang, "--version"]),
              "freak": {"path": str(args.freak), "version": first_line([str(args.freak), "--version"]),
                        "sha256": sha256(args.freak)},
              "v4_compiler": {"path": str(args.v4_compiler), "sha256": sha256(args.v4_compiler)},
              "v4_o2_compiler": ({"path": str(args.v4_o2_compiler), "sha256": sha256(args.v4_o2_compiler)}
                                 if args.v4_o2_compiler else None),
              "routes": args.routes, "samples": args.samples, "loadavg_start": loadavg(), "rows": []}
    try:
        # One untimed build per route fills the runtime caches both routes keep.
        warm = Case("warmup", "hello", ROOT / "tests" / "suite" / "01_hello.fk", True, 0)
        warm_row = measure_case(warm, args.routes, 1, work / "warmup", args)
        report["warmup_ok"] = warm_row["ok"]
        if not warm_row["ok"]:
            print_row(warm_row, args.routes)
        header = f"{'case':<28} {'lines':>6} " + " ".join(f"{r + ' s':>9}" for r in args.routes)
        print(header + "  ratios (cpu)", flush=True)
        for case in cases:
            row = measure_case(case, args.routes, args.samples, work, args)
            report["rows"].append(row)
            print_row(row, args.routes)
        if args.large:
            row = large_row(args, work)
            report["rows"].append(row)
            print_row(row, args.routes)
    finally:
        report["loadavg_end"] = loadavg()
        report["summary"] = corpus_summary(report["rows"], args.routes)
        if args.json:
            args.json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        if scratch:
            scratch.cleanup()
    for key, value in report["summary"].items():
        print(f"{key:<26} cases={value['cases']:>3} median={value['median']:.3f} "
              f"worst={value['worst']:.3f} best={value['best']:.3f}")
    failed = [row["name"] for row in report["rows"] if not row.get("ok")]
    if not report.get("warmup_ok", False):
        failed.insert(0, "warmup")
    print(f"perf-lab cases={len(report['rows'])} failed={len(failed)} {' '.join(failed)}")
    return 1 if failed else 0


def print_row(row: dict, routes: list[str]) -> None:
    label = f"{row['group']}/{row['name']}"[:28]
    if not row.get("ok"):
        # A large row measures only the native routes, not the frontend ones.
        bad = {route: [e.get("exit") for e in row["routes"][route] if not e["ok"]]
               for route in routes if route in row["routes"]}
        print(f"{label:<28} {row['lines']:>6} FAILED {bad}", flush=True)
        return
    cells = " ".join(f"{row[route + '_cpu']:>9.3f}" for route in routes if route + "_cpu" in row)
    ratios = " ".join(f"{route}={row[route + '_ratio_cpu']:.2f}x" for route in routes if route + "_ratio_cpu" in row)
    print(f"{label:<28} {row['lines']:>6} {cells}  {ratios}", flush=True)


if __name__ == "__main__":
    sys.exit(main())
