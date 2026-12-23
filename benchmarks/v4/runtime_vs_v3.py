"""Time the same FREAK programs compiled by V4 and by V3.5 (program runtime).

The programs live in ``benchmarks/v4/runtime_vs_v3/``: ints, nums, calls,
words, word_append, lists, shapes, table (a hash table over List<int>) and
json (std::json through the std prelude). Each one reads
``process::args_count()`` so its trip count is opaque to the optimizer, and
prints integers only, so number formatting never decides the output. Each
``NAME.fk`` has a ``NAME.expected`` file recorded from V3.5; every route must
print exactly that and exit 0. ``v4_only/`` holds V4-only references (V3.5
has no ``Map``); they are timed on V4 alone.

Routes (each builds the program at Clang -O2, the default of both):

* ``v4``: ``build_v4.py SRC -o BIN --bootstrap-root`` (V3 programs are
  scripts; parity builds them the same way), with ``--v4-compiler`` or the
  compiler ``build_v4.bootstrap`` makes.
* ``v35-llvm``: ``freak build SRC -o BIN`` with the V3.5 CLI (``--freak``),
  its default LLVM route. A CLI linked without the LLVM IRBuilder takes the
  textual LLVM path; the report records which one ran.
* ``v35-c``: ``freak build SRC --c -o BIN``.

Timing: one warmup run per binary, then ``--samples`` rounds; each round runs
every route once, rotating which route goes first. Each run records wall time
and the child's user+system CPU time (``os.wait4``); the CPU time is less
sensitive to other load on a shared host. Medians are per metric.

``--check`` builds every program on every route and compares the output
with the ``.expected`` file, without timing (no wall-time thresholds).

Run from the repository root::

    python -B -u benchmarks/v4/runtime_vs_v3.py --freak build/freak \\
        --json benchmarks/v4/runtime_vs_v3.json
    python -B -u benchmarks/v4/runtime_vs_v3.py --freak build/freak --check
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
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
BENCH_ROOT = ROOT / "benchmarks" / "v4" / "runtime_vs_v3"
V4_ONLY_ROOT = BENCH_ROOT / "v4_only"
BUILD_V4 = ROOT / "src" / "compiler" / "v4" / "tools" / "build_v4.py"
ROUTES = ("v4", "v35-llvm", "v35-c")
SCHEMA = "freak.v4.runtime-vs-v3.v1"
# Generous: word_append on a copying lowering is quadratic by design.
RUN_TIMEOUT_SECONDS = 600
BUILD_TIMEOUT_SECONDS = 900
# How long an interrupted build gets to close its own process trees.
STOP_GRACE_SECONDS = 30


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def programs(selected: list[str] | None) -> list[tuple[str, Path, bool]]:
    """(name, source, v4_only) for every benchmark, in name order."""
    rows = [(p.stem, p, False) for p in sorted(BENCH_ROOT.glob("*.fk"))]
    rows += [(p.stem, p, True) for p in sorted(V4_ONLY_ROOT.glob("*.fk"))]
    if selected:
        rows = [row for row in rows if row[0] in selected]
    return rows


def expected_output(source: Path) -> str:
    return source.with_suffix(".expected").read_text(encoding="utf-8")


def clean_env() -> dict[str, str]:
    """The caller's environment minus settings that change how either
    compiler builds (FREAK_HOME picks another std; the IRBuilder switch
    picks another V3.5 lowering)."""
    env = dict(os.environ)
    for key in ("FREAK_HOME", "FREAK_IRBUILDER", "FREAK_IRBUILDER_TRACE", "FREAK_V4_COMPILER",
                "FREAK_TIMINGS", "CFLAGS", "LDFLAGS"):
        env.pop(key, None)
    # The V3.5 CLI looks for Clang in its own order; V4 takes PATH's. One
    # comparison uses one Clang, the one the report names. Without a plain
    # `clang` on PATH the CLI finds a versioned one itself.
    env.pop("FREAK_CLANG", None)
    clang = shutil.which("clang")
    if clang:
        env["FREAK_CLANG"] = clang
    return env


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

def build(route: str, source: Path, out: Path, freak: Path, v4_compiler: Path) -> tuple[bool, str, float]:
    if route == "v4":
        command = [sys.executable, "-B", str(BUILD_V4), str(source), "-o", str(out),
                   "--bootstrap-root", "--compiler", str(v4_compiler)]
    elif route == "v35-llvm":
        command = [str(freak), "build", str(source), "-o", str(out)]
    else:
        command = [str(freak), "build", str(source), "--c", "-o", str(out)]
    started = time.perf_counter()
    with tempfile.TemporaryFile() as log:
        # Own session, so stop_tree can signal the wrapper's whole group.
        process = subprocess.Popen(command, cwd=out.parent, stdout=log, stderr=subprocess.STDOUT,
                                   stdin=subprocess.DEVNULL, env=clean_env(), start_new_session=True)
        try:
            returncode = process.wait(timeout=BUILD_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            stop_tree(process)
            returncode = None
        except BaseException:
            stop_tree(process)
            raise
        elapsed = time.perf_counter() - started
        log.seek(0)
        text = log.read().decode("utf-8", "replace")
    if returncode is None:
        text += f"\nbuild stopped after {BUILD_TIMEOUT_SECONDS} s"
    ok = returncode == 0 and out.is_file()
    return ok, text[-3000:], elapsed


def maxrss_kib(usage) -> int:
    """Peak resident set in KiB: getrusage reports bytes on macOS, KiB elsewhere."""
    return usage.ru_maxrss // 1024 if sys.platform == "darwin" else usage.ru_maxrss


def run_once(binary: Path) -> dict:
    """One run: wall seconds, child CPU seconds, exit status and stdout.

    os.wait4 has no timeout, so a timer kills the program once it has run
    RUN_TIMEOUT_SECONDS; the run then reports timed_out and a nonzero exit.
    """
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        started = time.perf_counter()
        process = subprocess.Popen([str(binary)], cwd=binary.parent, stdout=out, stderr=err,
                                   stdin=subprocess.DEVNULL)
        timed_out = threading.Event()
        finished = threading.Event()

        def stop_at_deadline() -> None:
            # wait4 below is the only reaper: os.kill, unlike Popen.kill,
            # never polls (and so never reaps) the child itself.
            if finished.is_set():
                return
            timed_out.set()
            try:
                os.kill(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                # The program exited on its own just before the deadline.
                pass

        deadline = threading.Timer(RUN_TIMEOUT_SECONDS, stop_at_deadline)
        deadline.daemon = True
        deadline.start()
        try:
            _, status, usage = os.wait4(process.pid, 0)
        except BaseException:
            finished.set()
            deadline.cancel()
            # The benchmark program starts no children: kill and reap it.
            process.kill()
            process.wait()
            raise
        finished.set()
        deadline.cancel()
        wall = time.perf_counter() - started
        process.returncode = os.waitstatus_to_exitcode(status)
        # A timer that fires just as the program exits on its own kills nothing.
        stopped = timed_out.is_set() and process.returncode < 0
        out.seek(0)
        err.seek(0)
        stderr = err.read().decode("utf-8", "replace")
        if stopped:
            stderr += f"\nstopped after {RUN_TIMEOUT_SECONDS} s"
        return {"wall": wall, "cpu": usage.ru_utime + usage.ru_stime,
                "maxrss_kib": maxrss_kib(usage), "exit": process.returncode,
                "timed_out": stopped,
                "stdout": out.read().decode("utf-8", "replace"),
                "stderr": stderr}


def run_problem(run: dict, want: str) -> str | None:
    """Why a run fails the output oracle, or None when it passes.

    Every run (probe, warmup, sample) must exit 0 with the expected stdout
    and empty stderr, as runtime_vs_v3.md states.
    """
    if run["timed_out"]:
        return f"stopped after {RUN_TIMEOUT_SECONDS} s"
    if run["exit"] != 0:
        return f"exit {run['exit']}"
    if run["stdout"] != want:
        return "stdout differs"
    if run["stderr"] != "":
        return "stderr not empty"
    return None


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


def tool_version(command: list[str]) -> str:
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=60, env=clean_env())
    except (OSError, subprocess.SubprocessError) as exc:
        return f"unavailable: {exc}"
    text = (result.stdout or result.stderr).strip().splitlines()
    return text[0] if text else ""


def git_head() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True,
                              timeout=30).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def default_v4_compiler(clang: str) -> Path:
    sys.path.insert(0, str(BUILD_V4.parent))
    import build_v4
    return build_v4.bootstrap(clang, allow_prebuilt=False)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--freak", type=Path, default=ROOT / "build" / "freak", help="the V3.5 CLI")
    parser.add_argument("--v4-compiler", type=Path, default=None,
                        help="a built V4 compiler (default: build_v4.bootstrap)")
    parser.add_argument("--routes", nargs="+", choices=ROUTES, default=list(ROUTES))
    parser.add_argument("--bench", nargs="+", default=None, help="only these programs (by stem)")
    parser.add_argument("--samples", type=int, default=3, help="timed runs per route (at least 1)")
    parser.add_argument("--warmups", type=int, default=1)
    parser.add_argument("--check", action="store_true", help="build and compare output only; no timing")
    parser.add_argument("--work", type=Path, default=None, help="keep binaries here (default: a temp dir)")
    parser.add_argument("--json", type=Path, default=None)
    args = parser.parse_args()
    if not args.check and args.samples < 1:
        parser.error(f"--samples must be at least 1 when timing, got {args.samples}")

    clang = shutil.which("clang") or "clang"
    freak = args.freak.resolve()
    selected = programs(args.bench)
    if not selected:
        parser.error("no benchmark programs selected")
    # V4-only programs run on the v4 route whatever --routes says.
    effective = {route for _, _, v4_only in selected for route in (["v4"] if v4_only else args.routes)}
    if any(route.startswith("v35") for route in effective) and not freak.is_file():
        parser.error(f"V3.5 CLI not found: {freak} (build it with the ci.yml 'Build full CLI' steps)")
    v4_compiler = (args.v4_compiler or default_v4_compiler(clang)).resolve() if "v4" in effective else None

    report = {
        "schema": SCHEMA, "mode": "check" if args.check else "timing",
        "host": platform.platform(), "cpu": cpu_model(), "cpus": os.cpu_count(),
        "python": platform.python_version(), "git_head": git_head(),
        "clang": tool_version([clang, "--version"]),
        "freak": {"path": str(freak), "version": tool_version([str(freak), "--version"]),
                  "sha256": sha256(freak) if freak.is_file() else ""},
        "v4_compiler": {"path": str(v4_compiler), "sha256": sha256(v4_compiler)} if v4_compiler else None,
        "samples": args.samples, "warmups": args.warmups,
        "loadavg_start": loadavg(), "benchmarks": [],
    }
    failures = []
    scratch = tempfile.TemporaryDirectory(prefix="freak-v4-runtime-") if args.work is None else None
    work = Path(scratch.name) if scratch else args.work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    try:
        for name, source, v4_only in selected:
            want = expected_output(source)
            routes = ["v4"] if v4_only else [route for route in args.routes]
            row = {"name": name, "source": str(source.relative_to(ROOT)), "source_sha256": sha256(source),
                   "v4_only": v4_only, "expected_sha256": hashlib.sha256(want.encode("utf-8")).hexdigest(),
                   "routes": {}}
            binaries = {}
            for route in routes:
                directory = work / name / route
                directory.mkdir(parents=True, exist_ok=True)
                local = directory / source.name
                shutil.copyfile(source, local)
                binary = directory / name
                binary.unlink(missing_ok=True)
                ok, log, seconds = build(route, local, binary, freak, v4_compiler)
                entry = {"build_ok": ok, "build_seconds": round(seconds, 3)}
                if not ok:
                    entry["build_log"] = log
                    failures.append(f"{name}/{route}: build failed")
                    print(f"{name:<12} {route:<9} BUILD FAILED\n{log}", flush=True)
                else:
                    entry["binary_sha256"] = sha256(binary)
                    probe = run_once(binary)
                    entry["output_ok"] = run_problem(probe, want) is None
                    if not entry["output_ok"]:
                        entry["observed"] = {k: probe[k] for k in ("exit", "stdout", "stderr")}
                        failures.append(f"{name}/{route}: output differs from {source.with_suffix('.expected').name}")
                        print(f"{name:<12} {route:<9} OUTPUT DIFFERS exit={probe['exit']} "
                              f"stdout={probe['stdout'][:200]!r} stderr={probe['stderr'][:200]!r}", flush=True)
                    else:
                        binaries[route] = binary
                row["routes"][route] = entry
            if not args.check and binaries:
                # A route with any failed warmup or sample gets no timing
                # summary: its samples are not valid measurements.
                runs_ok = {route: True for route in binaries}
                for route, binary in binaries.items():
                    row["routes"][route]["samples"] = []
                    for warmup in range(args.warmups):
                        problem = run_problem(run_once(binary), want)
                        if problem:
                            runs_ok[route] = False
                            failures.append(f"{name}/{route}: warmup {warmup}: {problem}")
                order = list(binaries)
                for sample in range(args.samples):
                    rotated = order[sample % len(order):] + order[:sample % len(order)]
                    for route in rotated:
                        run = run_once(binaries[route])
                        problem = run_problem(run, want)
                        if problem:
                            runs_ok[route] = False
                            failures.append(f"{name}/{route}: sample {sample}: {problem}")
                        row["routes"][route]["samples"].append(
                            {"sample": sample, "position": rotated.index(route), "wall": round(run["wall"], 4),
                             "cpu": round(run["cpu"], 4), "maxrss_kib": run["maxrss_kib"], "ok": problem is None})
                for route in binaries:
                    entry = row["routes"][route]
                    entry["runs_ok"] = runs_ok[route]
                    if not runs_ok[route]:
                        continue
                    walls = [s["wall"] for s in entry["samples"]]
                    cpus = [s["cpu"] for s in entry["samples"]]
                    entry["wall_median"] = round(statistics.median(walls), 4)
                    entry["wall_range"] = [min(walls), max(walls)]
                    entry["cpu_median"] = round(statistics.median(cpus), 4)
                    entry["cpu_range"] = [min(cpus), max(cpus)]
                    entry["maxrss_kib_median"] = statistics.median(s["maxrss_kib"] for s in entry["samples"])
                cells = []
                for route in routes:
                    entry = row["routes"].get(route, {})
                    cells.append(f"{route}={entry['cpu_median']:.3f}s" if "cpu_median" in entry else f"{route}=-")
                v4 = row["routes"].get("v4", {}).get("cpu_median")
                base = [row["routes"][r]["cpu_median"] for r in ("v35-llvm", "v35-c")
                        if "cpu_median" in row["routes"].get(r, {})]
                ratio = f" v4/best-v3.5={v4 / min(base):.2f}x" if v4 and base and min(base) > 0 else ""
                print(f"{name:<12} cpu " + " ".join(cells) + ratio, flush=True)
            elif args.check:
                states = " ".join(f"{route}={'ok' if row['routes'][route].get('output_ok') else 'FAIL'}"
                                  for route in routes)
                print(f"{name:<12} {states}", flush=True)
            report["benchmarks"].append(row)
    finally:
        report["loadavg_end"] = loadavg()
        report["failures"] = failures
        if args.json:
            args.json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        if scratch:
            scratch.cleanup()
    print(f"runtime-vs-v3 mode={report['mode']} programs={len(selected)} failures={len(failures)}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
