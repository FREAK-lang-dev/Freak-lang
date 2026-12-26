#!/usr/bin/env python3
"""V3.5's oni programs (tests/v3_oni.py) through V4, with the same output.

The programs keep their counters in root pilots, so they build in bootstrap
root mode. The strict file with every builtin is examples/oni_native.fk, and
the refusals are check_v4.NATIVE_STD_REJECTED's tier4_oni_* rows; both run in
check_v4. FREAK_V4_COMPILER picks a prebuilt V4 compiler, as in build_v4.py.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

import v3_oni  # noqa: E402

BUILD = ROOT / "src" / "compiler" / "v4" / "tools" / "build_v4.py"
EXE = ".exe" if os.name == "nt" else ""

# `me` is a reserved word in V4 (the receiver), so one local is renamed.
SCHEDULER = v3_oni.SCHEDULER.replace("pilot me = oni::current()", "pilot self_id = oni::current()").replace(
    "if me != 0", "if self_id != 0")

PROGRAMS = [
    ("scheduler", SCHEDULER, v3_oni.SCHEDULER_EXPECTED),
    ("waits", v3_oni.WAITS, v3_oni.WAITS_EXPECTED),
    *v3_oni.SOCKETS,
    ("review", v3_oni.REVIEW, v3_oni.REVIEW_EXPECTED),
]

# A module summons its own private task by name while the entry and another
# module have private tasks of the same name; the entry summons an imported
# task by its name and by the name it was imported under.
MODULES = {
    "main.fk": """use crew::alpha::{alpha_start}
use crew::beta::{beta_start, launched, launched as renamed}

task worker(n: int) -> void { say "entry worker {n}" }

task main() -> int {
    oni::summon("worker", 1)
    alpha_start(2)
    beta_start(3)
    oni::summon("launched", 4)
    oni::summon("renamed", 5)
    repeat until oni::live() == 0 { oni::resume(oni::next_ready()) }
    give back 0
}
""",
    "crew/alpha.fk": """task worker(n: int) -> void { say "alpha worker {n}" }
launch task alpha_start(n: int) -> void { oni::summon("worker", n) }
""",
    "crew/beta.fk": """task worker(n: int) -> void { say "beta worker {n}" }
launch task beta_start(n: int) -> void { oni::summon("worker", n) }
launch task launched(n: int) -> void { say "launched {n}" }
""",
}
MODULES_EXPECTED = "entry worker 1\nalpha worker 2\nbeta worker 3\nlaunched 4\nlaunched 5\n"

# The entry cannot reach another module's private task by name.
PRIVATE = {
    "main.fk": """use crew::alpha::{alpha_start}

task main() -> int {
    alpha_start(1)
    oni::summon("hidden", 2)
    give back 0
}
""",
    "crew/alpha.fk": """task hidden(n: int) -> void { say n }
launch task alpha_start(n: int) -> void { oni::summon("hidden", n) }
""",
}
PRIVATE_REASON = "oni::summon: there is no task named 'hidden' to summon"


def build(source: Path, output: Path, *flags: str) -> subprocess.CompletedProcess:
    return v3_oni.run_or_hang([sys.executable, str(BUILD), str(source), "-o", str(output), *flags], 600)


def write_tree(root: Path, files: dict[str, str]) -> Path:
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    return root / "main.fk"


def run_exactly(label: str, source: Path, expected: str, *flags: str) -> str:
    """'' when the program builds, exits 0 and prints exactly `expected`."""
    binary = source.with_suffix(EXE or ".native")
    built = build(source, binary, *flags)
    if built.returncode != 0:
        return f"FAIL {label}: build failed\n{built.stdout}{built.stderr}"
    ran = v3_oni.run_or_hang([str(binary)], 120)
    got = ran.stdout.replace("\r\n", "\n")
    if ran.returncode != 0 or got != expected:
        return f"FAIL {label}: exit {ran.returncode}\n--- expected\n{expected}--- got\n{got}{ran.stderr}"
    return ""


def stops_with(label: str, source: Path, reason: str) -> str:
    """'' when the program builds, then stops by itself with `reason`."""
    binary = source.with_suffix(EXE or ".native")
    built = build(source, binary, "--bootstrap-root")
    if built.returncode != 0:
        return f"FAIL {label}: build failed\n{built.stdout}{built.stderr}"
    ran = v3_oni.run_or_hang([str(binary)], 60)
    if ran.returncode in (0, None) or "unreachable" in ran.stdout or reason not in ran.stderr:
        return f"FAIL {label}: exit {ran.returncode}, wanted {reason!r}\n{ran.stdout}{ran.stderr}"
    return ""


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="freak-v4-oni-") as temp:
        root = Path(temp)
        jobs = []
        for name, program, expected in PROGRAMS:
            source = write_tree(root / name, {"main.fk": program})
            jobs.append((name, lambda n=name, s=source, e=expected: run_exactly(n, s, e, "--bootstrap-root")))
        modules = write_tree(root / "modules", MODULES)
        jobs.append(("modules", lambda: run_exactly("modules", modules, MODULES_EXPECTED)))
        nested = write_tree(root / "nested", {"main.fk": v3_oni.RUNTIME_FAILURE})
        jobs.append(("nested resume", lambda: stops_with(
            "nested resume", nested, "resume is only allowed from the main stack")))
        if os.name != "nt":  # Fibers on Windows: the OS reports the overflow
            overflow = write_tree(root / "overflow", {"main.fk": v3_oni.OVERFLOW})
            jobs.append(("stack overflow", lambda: stops_with(
                "stack overflow", overflow, "stack overflow in an oni (its stack is 64 KiB)")))

        # The first build may build the V4 compiler and the runtime objects;
        # the rest then share both.
        private = write_tree(root / "private", PRIVATE)
        refused = build(private, root / "private.ll", "--emit-llvm")
        failures = 0
        if refused.returncode == 0 or PRIVATE_REASON not in refused.stdout + refused.stderr:
            print(f"FAIL private task: wanted {PRIVATE_REASON!r}\n{refused.stdout}{refused.stderr}")
            failures += 1
        else:
            print("ok   private task")
        # Two at a time: several programs compare times against margins.
        with ThreadPoolExecutor(max_workers=2) as pool:
            for (name, _), problem in zip(jobs, pool.map(lambda job: job[1](), jobs)):
                print(problem or f"ok   {name}", flush=True)
                failures += bool(problem)
    if failures:
        print(f"{failures} V4 oni check(s) failed")
        return 1
    print("V4 oni: all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
