"""Edit-to-program latency lab: how long a developer waits after a save.

``perf_lab.py`` times clean builds. This lab times the builds around an edit
of a multi-module program, from the start of the build command to a finished
native program, in the foreground and without a daemon. It is the baseline a
background or speculative compiler has to beat.

The program is generated: ``modules`` source modules in chains of five (each
module of a chain calls the one before it) and an entry that calls them all.
Scenarios, each a complete ``build_v4.py`` command:

* ``v4-clean``: no incremental cache at all, one whole-program build.
* ``v4-cold``: ``--incremental`` with an empty cache.
* ``v4-unchanged``: ``--incremental`` again with nothing edited.
* ``v4-edit-leaf``: one constant edited in a module only the entry imports.
* ``v4-edit-base``: one constant edited in the module four others reach.
* ``v35-c`` and ``v35-llvm``: ``freak build`` with and without ``--c``, after
  the same leaf edit. V3.5 has no source modules, so it builds the same tasks
  as one file, and an edit there is always a whole build.

Every edit writes a constant no earlier build saw, so no cache can hold the
answer. Every program built is run and its output compared with the value
computed in Python from the same constants: a stale object fails the lab.

Percentiles are nearest-rank, so p99 of fewer than 100 samples is the slowest
sample. No scenario has a timing threshold.

Run from the repository root::

    python -B -u benchmarks/v4/edit_lab.py --freak build/freak \\
        --json benchmarks/v4/edit_lab.json
"""
from __future__ import annotations

import argparse
import json
import math
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import perf_lab  # noqa: E402

SCHEMA = "freak.v4.edit-lab.v1"
# Modules per import chain: an edit to a chain's first module invalidates the
# whole chain and the entry, an edit to its last only itself and the entry.
CHAIN = 5
# name, modules (a multiple of CHAIN), tasks per module.
SIZES = (("small", 5, 10), ("large", 20, 60))
# The task whose constant the edits change; the entry calls it in every module.
EDITED_TASK = 1
# Edited constants start here, above every constant the generator writes.
FIRST_EDIT = 1000
RUN_TIMEOUT_SECONDS = 60


class Program:
    """The generated program and what it must print."""

    def __init__(self, modules: int, tasks: int):
        self.modules, self.tasks = modules, tasks
        self.constants = [[task for task in range(tasks)] for _ in range(modules)]

    def calls_previous(self, module: int, task: int) -> bool:
        return module % CHAIN != 0 and task == 0

    def value(self, module: int, task: int, seed: int) -> int:
        size = seed + self.constants[module][task]
        total = sum(i if i % 3 == 0 else -1 for i in range(size))
        result = total + len(f"m{module}t{task}:{total}")
        if self.calls_previous(module, task):
            result += self.value(module - 1, 0, 1)
        return result

    def expected(self) -> str:
        total = sum(self.value(m, EDITED_TASK, m + 4) + self.value(m, 0, 3) for m in range(self.modules))
        return f"sum {total}\n"

    def module_items(self, module: int) -> str:
        text = f"shape Row{module} {{\n    name: word\n    size: int\n}}\n"
        for task in range(self.tasks):
            chained = f" + m{module - 1}_task0(1)" if self.calls_previous(module, task) else ""
            text += f"""
launch task m{module}_task{task}(seed: int) -> int {{
    pilot row = Row{module} {{ name: "m{module}t{task}", size: seed + {self.constants[module][task]} }}
    pilot total = 0
    pilot i = 0
    repeat until i >= row.size {{
        if i % 3 == 0 {{ total += i }} else {{ total -= 1 }}
        i += 1
    }}
    pilot label = row.name + ":" + total.to_word()
    give back total + label.length(){chained}
}}
"""
        return text

    def entry(self) -> str:
        calls = "".join(f"    sum += m{m}_task{EDITED_TASK}({m + 4}) + m{m}_task0(3)\n"
                        for m in range(self.modules))
        return f'task main() -> int {{\n    pilot sum = 0\n{calls}    say "sum {{sum}}"\n    give back 0\n}}\n'

    def write_modules(self, directory: Path) -> int:
        """One file per module plus main.fk, for V4. Returns the line count."""
        lines = 0
        files = {}
        for module in range(self.modules):
            uses = f"use m{module - 1}::{{m{module - 1}_task0}}\n" if module % CHAIN else ""
            files[f"m{module}.fk"] = uses + self.module_items(module)
        uses = "".join(f"use m{m}::{{m{m}_task{EDITED_TASK}, m{m}_task0}}\n" for m in range(self.modules))
        files["main.fk"] = uses + "\n" + self.entry()
        for name, text in files.items():
            (directory / name).write_text(text, encoding="utf-8")
            lines += text.count("\n")
        return lines

    def write_flat(self, path: Path) -> None:
        """The same tasks as one file, for V3.5 (which has no `launch`)."""
        text = "\n".join(self.module_items(m) for m in range(self.modules)).replace("launch task", "task")
        path.write_text(text + "\n" + self.entry(), encoding="utf-8")


def percentile(values: list[float], rank: int) -> float:
    ordered = sorted(values)
    return ordered[max(0, math.ceil(rank / 100 * len(ordered)) - 1)]


def summarize(samples: list[dict]) -> dict:
    walls = [sample["wall"] for sample in samples]
    return {"samples": len(samples),
            **{f"wall_p{rank}": round(percentile(walls, rank), 4) for rank in (50, 95, 99)},
            "cpu_p50": round(percentile([sample["cpu"] for sample in samples], 50), 4)}


def build(command: list[str], directory: Path, out: Path, expected: str) -> dict:
    out.unlink(missing_ok=True)
    result = perf_lab.timed(command, directory)
    sample = {"wall": round(result["wall"], 4), "cpu": round(result["cpu"], 4),
              "maxrss_kib": result["maxrss_kib"]}
    if result["exit"] != 0 or not out.is_file():
        raise RuntimeError(f"build failed ({result['exit']}): {' '.join(command)}\n{result['log']}")
    if "--incremental" in command:
        counts = [line for line in result["output"].splitlines() if line.startswith("v4-incremental modules=")]
        # A build that fell back to the whole module is not the scenario.
        if len(counts) != 1 or "v4-incremental skip=off" in result["output"]:
            raise RuntimeError(f"not an incremental build:\n{result['log']}")
        fields = dict(field.split("=", 1) for field in counts[0].split()[1:])
        sample.update({key: int(fields[key]) for key in ("compiled", "reused", "skipped")})
    run = subprocess.run([str(out)], capture_output=True, text=True, timeout=RUN_TIMEOUT_SECONDS)
    if run.returncode != 0 or run.stdout != expected:
        raise RuntimeError(f"wrong program: exit {run.returncode}, printed {run.stdout!r}, expected {expected!r}")
    return sample


def measure_size(name: str, modules: int, tasks: int, args, work: Path) -> dict:
    directory = work / name
    directory.mkdir(parents=True)
    program = Program(modules, tasks)
    lines = program.write_modules(directory)
    out, cache, flat = directory / "program", directory / "cache", directory / "flat.fk"
    base = [sys.executable, "-B", str(perf_lab.BUILD_V4), str(directory / "main.fk"), "-o", str(out),
            "--compiler", str(args.v4_compiler)]
    incremental = base + ["--incremental", "--incremental-cache", str(cache)]
    v35 = [str(args.freak), "build", str(flat), "-o", str(out)]
    scenarios: dict[str, list[dict]] = {key: [] for key in (
        "v4-clean", "v4-cold", "v4-unchanged", "v4-edit-leaf", "v4-edit-base", "v35-c", "v35-llvm")}
    next_edit = FIRST_EDIT

    def edit(module: int) -> None:
        nonlocal next_edit
        program.constants[module][EDITED_TASK] = next_edit
        next_edit += 1
        program.write_modules(directory)
        program.write_flat(flat)

    leaf, first = modules - 1, 0
    # One untimed build per route fills the runtime caches both routes keep.
    program.write_flat(flat)
    build(base, directory, out, program.expected())
    for command in (v35 + ["--c"], v35):
        build(command, directory, out, program.expected())
    for sample in range(args.samples):
        if sample < args.clean_samples:
            edit(leaf)
            expected = program.expected()
            scenarios["v4-clean"].append(build(base, directory, out, expected))
            scenarios["v35-c"].append(build(v35 + ["--c"], directory, out, expected))
            scenarios["v35-llvm"].append(build(v35, directory, out, expected))
            shutil.rmtree(cache, ignore_errors=True)
            scenarios["v4-cold"].append(build(incremental, directory, out, expected))
        scenarios["v4-unchanged"].append(build(incremental, directory, out, program.expected()))
        for scenario, module in (("v4-edit-leaf", leaf), ("v4-edit-base", first)):
            edit(module)
            scenarios[scenario].append(build(incremental, directory, out, program.expected()))
    summary = {key: summarize(samples) for key, samples in scenarios.items()}
    print(f"{name}: {modules + 1} modules, {lines} lines", flush=True)
    for key, row in summary.items():
        counts = scenarios[key][-1]
        detail = f" compiled={counts['compiled']} skipped={counts['skipped']}" if "compiled" in counts else ""
        print(f"  {key:<14} n={row['samples']:>3} p50={row['wall_p50']:.3f} p95={row['wall_p95']:.3f} "
              f"p99={row['wall_p99']:.3f} cpu={row['cpu_p50']:.3f}{detail}", flush=True)
    return {"name": name, "modules": modules + 1, "lines": lines, "summary": summary, "scenarios": scenarios}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--freak", type=Path, default=ROOT / "build" / "freak", help="the V3.5 CLI")
    parser.add_argument("--v4-compiler", type=Path, default=None)
    parser.add_argument("--samples", type=int, default=20, help="builds per incremental scenario")
    parser.add_argument("--clean-samples", type=int, default=5, help="builds per whole-program scenario")
    parser.add_argument("--json", type=Path, default=None)
    args = parser.parse_args()
    if not 1 <= args.clean_samples <= args.samples:
        parser.error("need 1 <= --clean-samples <= --samples")
    args.freak = args.freak.resolve()
    if not args.freak.is_file():
        parser.error(f"V3.5 CLI not found: {args.freak}")
    clang = shutil.which("clang") or "clang"
    if args.v4_compiler is None:
        sys.path.insert(0, str(perf_lab.TOOLS))
        import build_v4
        args.v4_compiler = build_v4.bootstrap(clang, perf_lab.shipping_engine_opt(), allow_prebuilt=False)
    args.v4_compiler = args.v4_compiler.resolve()
    report = {"schema": SCHEMA, "host": platform.platform(), "cpu": perf_lab.cpu_model(), "cpus": os.cpu_count(),
              "git_head": perf_lab.first_line(["git", "-C", str(ROOT), "rev-parse", "HEAD"]),
              "clang": perf_lab.first_line([clang, "--version"]),
              "freak_sha256": perf_lab.sha256(args.freak),
              "v4_compiler_sha256": perf_lab.sha256(args.v4_compiler),
              "loadavg_start": perf_lab.loadavg()}
    with tempfile.TemporaryDirectory(prefix="freak-edit-lab-") as scratch:
        report["sizes"] = [measure_size(*size, args, Path(scratch)) for size in SIZES]
    report["loadavg_end"] = perf_lab.loadavg()
    if args.json:
        args.json.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
