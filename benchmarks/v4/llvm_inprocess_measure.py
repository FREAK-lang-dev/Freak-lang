"""Measure the in-process LLVM route against text plus Clang (backend lane, B2).

The checklist's B2 measurements row asks what the in-process route costs and
saves before the go or no-go. This script measures the part B2 changes: how
a module V4 has already written becomes an object.

- text route: `clang -c -x ir -O<n>` on the module, as `build_v4.py` does;
- in-process route: `freak_lb_text_driver` (the bridge, LLVM linked in),
  which parses the same text, runs `default<O<n>>` and emits the object.

For every module and level it records the median wall time over --runs,
the largest peak resident memory, and the object size of each route. The
modules are the native examples (`llvm_module_gate.examples()`, compiled for
the host) and any --module given, such as the compiler's own module.

It also records what LLVM adds to a binary: the size of the text driver
(the bridge and the LLVM libraries it pulls in, statically linked; on
Windows the bridge binds LLVM-C.dll, so the DLL's size is reported) next to
the V4 compiler binary that builds without it. `--sizes-only` reports just
those sizes, quickly, for the CI hosts.

Both routes parse text here. The structured module of B1 would skip the
parse and the text printing; that saving is not measured until lowering
fills the module.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parents[2]
V4 = ROOT / "src" / "compiler" / "v4"
sys.path.insert(0, str(V4 / "tools"))
sys.path.insert(0, str(ROOT))

import build_llvm_bridge  # noqa: E402
import build_v4  # noqa: E402
import check_v4 as checks  # noqa: E402
import llvm_inprocess_gate  # noqa: E402
import llvm_module_gate  # noqa: E402

WORK = checks.RUNTIME_BUILD_ROOT / "llvm_inprocess_measure"
DEFAULT_LEVELS = ("0", "2", "3")
DEFAULT_RUNS = 3
# One route on one module may take this long before the measurement fails
# (the compiler's own module takes about a minute at O3 on the dev container).
STEP_TIMEOUT_SECONDS = 1800


def exe_name(stem: str) -> str:
    return stem + (".exe" if sys.platform == "win32" else "")


def peak_rss_bytes(rusage) -> int | None:
    """ru_maxrss is kilobytes on Linux and bytes on macOS."""
    if rusage is None:
        return None
    return rusage.ru_maxrss * (1 if sys.platform == "darwin" else 1024)


def timed(command: list[str]) -> tuple[float, int | None]:
    """(wall seconds, peak resident bytes or None) of one run; raises on failure.

    The peak is the child's ru_maxrss, which on Linux and macOS starts from
    the forking Python process's own resident size; a peak at or below
    harness_floor() therefore only says "no more than this".

    stderr goes to a file, so a chatty backend never blocks on a full pipe.
    Where os.wait4 exists the wait blocks until the child exits (no polling
    tick in the time) and a timer kills the child on timeout; elsewhere
    (Windows) communicate() times out and the child is killed and reaped."""
    with tempfile.TemporaryFile() as errors:
        started = time.perf_counter()
        process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=errors)
        timed_out = threading.Event()

        def expire() -> None:
            timed_out.set()
            process.kill()

        if hasattr(os, "wait4"):
            timer = threading.Timer(STEP_TIMEOUT_SECONDS, expire)
            timer.start()
            try:
                _, status, rusage = os.wait4(process.pid, 0)
            finally:
                timer.cancel()
            elapsed = time.perf_counter() - started
            process.returncode = os.waitstatus_to_exitcode(status)
            peak = peak_rss_bytes(rusage)
        else:
            try:
                process.wait(timeout=STEP_TIMEOUT_SECONDS)
            except subprocess.TimeoutExpired:
                expire()
                process.wait()
            elapsed = time.perf_counter() - started
            peak = None
        if timed_out.is_set():
            raise RuntimeError(f"timed out after {STEP_TIMEOUT_SECONDS} s: {' '.join(command)}")
        if process.returncode != 0:
            errors.seek(0)
            stderr = errors.read().decode("utf-8", "replace")
            raise RuntimeError(f"exit {process.returncode}: {' '.join(command)}\n{stderr[-2000:]}")
    return elapsed, peak


def harness_floor() -> int | None:
    """This process's peak resident size, which every child's ru_maxrss
    inherits through fork."""
    if not hasattr(os, "wait4"):
        return None
    import resource
    return peak_rss_bytes(resource.getrusage(resource.RUSAGE_SELF))


def measure_route(command: list[str], output: Path, runs: int) -> dict:
    times: list[float] = []
    peaks: list[int] = []
    for _ in range(runs):
        output.unlink(missing_ok=True)
        elapsed, peak = timed(command)
        times.append(elapsed)
        if peak is not None:
            peaks.append(peak)
    return {
        "seconds": statistics.median(times),
        "peak_bytes": max(peaks) if peaks else None,
        "floor_bytes": harness_floor(),
        "object_bytes": output.stat().st_size,
    }


def measure_module(clang: str, driver: Path, module: Path, triple: str, levels: tuple[str, ...], runs: int) -> dict:
    work = module.parent
    result: dict = {"module": module.name, "module_bytes": module.stat().st_size, "levels": {}}
    for level in levels:
        text_object = work / f"{module.stem}.text-O{level}.o"
        bridge_object = work / f"{module.stem}.bridge-O{level}.o"
        text = measure_route([clang, f"--target={triple}", "-w", f"-O{level}", "-c", "-x", "ir", str(module),
                              "-o", str(text_object)], text_object, runs)
        bridge = measure_route([str(driver), str(module), triple, level, str(bridge_object)], bridge_object, runs)
        result["levels"][level] = {"text": text, "in_process": bridge}
        text_object.unlink(missing_ok=True)
        bridge_object.unlink(missing_ok=True)
    return result


def example_modules(compiler: Path, triple: str, link_triple: str, work: Path) -> list[Path]:
    modules: list[Path] = []
    for source in llvm_module_gate.examples():
        try:
            _, text = llvm_module_gate.run_compiler(compiler, source, triple, llvm_module_gate.root_mode(source), check=False)
        except RuntimeError as exc:
            if llvm_module_gate.NATIVE_REFUSAL.search(str(exc)) is None:
                raise
            continue
        if link_triple != triple:
            text = text.replace(f'target triple = "{triple}"', f'target triple = "{link_triple}"', 1)
        path = work / (source.stem + ".ll")
        path.write_bytes(text.encode("utf-8"))
        modules.append(path)
    return modules


def strip_copy(clang: str, binary: Path) -> int | None:
    """Size after stripping symbols, with the toolchain's strip if there is one."""
    strip = shutil.which("llvm-strip") or shutil.which("strip")
    if strip is None or sys.platform == "win32":
        return None
    copy = binary.with_name(binary.name + ".stripped")
    shutil.copyfile(binary, copy)
    done = subprocess.run([strip, str(copy)], capture_output=True)
    size = copy.stat().st_size if done.returncode == 0 else None
    copy.unlink(missing_ok=True)
    return size


def binary_sizes(clang: str, root: Path, driver: Path, compiler: Path) -> dict:
    sizes = {
        "v4_compiler": {"path": compiler.name, "bytes": compiler.stat().st_size, "stripped": strip_copy(clang, compiler)},
        "bridge_driver": {"path": driver.name, "bytes": driver.stat().st_size, "stripped": strip_copy(clang, driver)},
    }
    dll = root / "bin" / "LLVM-C.dll"
    if sys.platform == "win32" and dll.is_file():
        sizes["llvm_c_dll"] = {"path": dll.name, "bytes": dll.stat().st_size, "stripped": None}
    return sizes


def mib(value: int | None) -> str:
    return "-" if value is None else f"{value / (1024 * 1024):.1f} MiB"


def report(result: dict) -> str:
    lines = [f"host {result['host']} ({result['triple']}), clang {result['clang']}, {result['runs']} runs, median wall time", ""]
    lines.append("Binary sizes (bytes, stripped where a strip tool exists):")
    for name, size in result["sizes"].items():
        stripped = f", stripped {size['stripped']:,}" if size["stripped"] else ""
        lines.append(f"  {name}: {size['bytes']:,}{stripped}")
    if not result["modules"]:
        return "\n".join(lines)
    lines.append("")
    examples = [module for module in result["modules"] if module["example"]]
    others = [module for module in result["modules"] if not module["example"]]
    header = "| modules | level | text + Clang | in process | ratio | peak text | peak in process | object text | object in process |"
    lines += [header, "|---|---|---|---|---|---|---|---|---|"]

    def row(label: str, modules: list[dict], level: str) -> str:
        text = sum(module["levels"][level]["text"]["seconds"] for module in modules)
        bridge = sum(module["levels"][level]["in_process"]["seconds"] for module in modules)
        def peak(route: str) -> str:
            measured = [module["levels"][level][route] for module in modules]
            value = max((entry["peak_bytes"] or 0) for entry in measured)
            floor = max((entry["floor_bytes"] or 0) for entry in measured)
            if not value:
                return "-"
            return f"<= {mib(floor)}" if value <= floor else mib(value)
        object_text = sum(module["levels"][level]["text"]["object_bytes"] for module in modules)
        object_bridge = sum(module["levels"][level]["in_process"]["object_bytes"] for module in modules)
        return (f"| {label} | O{level} | {text:.2f} s | {bridge:.2f} s | {bridge / text:.2f}x | {peak('text')} | {peak('in_process')} | {object_text:,} | {object_bridge:,} |")

    for level in result["levels"]:
        if examples:
            lines.append(row(f"{len(examples)} examples (sum)", examples, level))
        for module in others:
            lines.append(row(f"{module['module']} ({module['module_bytes']:,} bytes)", [module], level))
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--levels", default=",".join(DEFAULT_LEVELS), help="comma-separated levels (default 0,2,3)")
    parser.add_argument("--runs", type=int, default=DEFAULT_RUNS, help="runs per route, module and level (median)")
    parser.add_argument("--module", action="append", type=Path, default=[],
                        help="also measure this LLVM text module (for the host); repeatable")
    parser.add_argument("--no-examples", action="store_true", help="measure only the --module modules")
    parser.add_argument("--sizes-only", action="store_true", help="report binary sizes only")
    parser.add_argument("--text-clang", default=None,
                        help="Clang for the text route (default: clang on PATH); the pinned LLVM's own Clang "
                             "compares the two routes on the same LLVM")
    parser.add_argument("--llvm-root", type=Path, default=None)
    parser.add_argument("--json", type=Path, default=None, help="also write the results here")
    args = parser.parse_args()
    levels = tuple(level.strip() for level in args.levels.split(",") if level.strip())
    if not levels or any(level not in ("0", "1", "2", "3", "s", "z") for level in levels) or args.runs < 1:
        parser.error("levels are 0, 1, 2, 3, s or z, and --runs is at least 1")
    clang = shutil.which("clang")
    if clang is None:
        parser.error("clang is required")
    WORK.mkdir(parents=True, exist_ok=True)
    triple = build_v4.host_target()
    link_triple = llvm_inprocess_gate.toolchain_triple(clang, triple)
    try:
        root = build_llvm_bridge.resolve_root(args.llvm_root)
        driver = build_llvm_bridge.build_text_driver(clang, root, WORK / exe_name("freak_lb_text_driver"))
        compiler = build_v4.bootstrap(clang)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    text_clang = args.text_clang or clang
    version = subprocess.run([text_clang, "--version"], capture_output=True, text=True).stdout.splitlines()[0]
    result: dict = {
        "host": f"{platform.system()} {platform.machine()}", "triple": link_triple, "clang": version,
        "runs": args.runs, "levels": list(levels), "sizes": binary_sizes(clang, root, driver, compiler), "modules": [],
    }
    if not args.sizes_only:
        modules: list[tuple[Path, bool]] = []
        if not args.no_examples:
            modules += [(path, True) for path in example_modules(compiler, triple, link_triple, WORK)]
        # Each supplied module gets its own directory, so two modules with
        # one file name, or one named like an example, never overwrite each other.
        for index, extra in enumerate(args.module):
            copy = WORK / "modules" / str(index) / extra.name
            copy.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(extra, copy)
            modules.append((copy, False))
        try:
            for path, example in modules:
                measured = measure_module(text_clang, driver, path, link_triple, levels, args.runs)
                measured["example"] = example
                result["modules"].append(measured)
                print(f"measured {path.name}", flush=True)
        except RuntimeError as exc:
            print(f"llvm-inprocess-measure FAILED {exc}", file=sys.stderr)
            return 1
    print(report(result))
    if args.json is not None:
        args.json.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
