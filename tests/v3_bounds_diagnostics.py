#!/usr/bin/env python3
"""Array bounds failures name their source site, identically on every backend.

Builds one program through the C backend and the LLVM backend (the in-process
IRBuilder when this freak has it, plus the --llvm-text fallback) at --opt=0
and --opt=3, runs each failing access, and compares stderr with the exact
expected report. Any difference between backends or optimization levels is a
failure, as is any change to the success path's output.

    python tests/v3_bounds_diagnostics.py ./build/freak
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path


PROGRAM = '''shape Point {
    x: int
}

impl Point {
    task pick(self, values: List<int>, at: int) -> int {
        give back values[at] + self.x
    }
}

task solve(mode: int) -> int {
    pilot counts = [1, 2, 3]
    pilot mut names: List<word> = ["a", "b"]
    pilot order = [0, 7]
    pilot points = [Point { x: 1 }, Point { x: 2 }]
    pilot empty: List<int> = []
    pilot i = 3
    if mode == 1 {
        pilot x = counts[i]
        give back x
    }
    if mode == 2 { names[5] = "z" }
    if mode == 3 { give back counts[order[1]] }
    if mode == 4 { give back counts[0 - 1] }
    if mode == 5 { give back empty[0] }
    if mode == 6 { names[2] += "q" }
    if mode == 7 {
        pilot p = Point { x: 4 }
        give back p.pick(counts, 4)
    }
    if mode == 8 { pilot w = "héllo ⌘" + names[9] }
    if mode == 9 { give back points[2].x }
    if mode == 10 { give back order[order[0] + 5] }
    give back counts[2] + order[1] + points[1].x
}

task main() {
    pilot mode = process::arg(1).to_int()
    say "start {mode}"
    pilot r = solve(mode)
    say "got {r}"
}
'''

SCRIPT = '''pilot mut totals = [10, 20]
say "script"
totals[2] = 30
'''


def report(location: str, line: int, source: str, caret: str, details: list[str]) -> str:
    gutter = " " * len(str(line))
    lines = [
        "Runtime error: array index out of bounds",
        "",
        f"{gutter}--> {location}",
        f"{gutter} |",
        f"{line} | {source}",
        f"{gutter} | {caret}",
        f"{gutter} |",
    ]
    lines += [f"{gutter} = {detail}" for detail in details]
    return "\n".join(lines) + "\n"


def valid(length: int) -> str:
    return f"Valid indices: 0..{length - 1}" if length else "Valid indices: none (the array is empty)"


SOLVE = "Task: solve()"
NEGATIVE = "Note: negative indices do not count from the end"

EXPECTED = {
    "1": report("src/main.fk:19:19", 19, "pilot x = counts[i]", "          ^^^^^^^^^",
                ["Array: counts", "Index: 3", "Length: 3", valid(3), SOLVE]),
    "2": report("src/main.fk:22:20", 22, 'if mode == 2 { names[5] = "z" }', "               ^^^^^^^^",
                ["Array: names", "Index: 5", "Length: 2", valid(2), SOLVE]),
    # Nested: the outer access fails; its index is itself an array read.
    "3": report("src/main.fk:23:30", 23, "if mode == 3 { give back counts[order[1]] }",
                "                         ^^^^^^^^^^^^^^^^",
                ["Array: counts", "Index: 7", "Length: 3", valid(3), SOLVE]),
    "4": report("src/main.fk:24:30", 24, "if mode == 4 { give back counts[0 - 1] }",
                "                         ^^^^^^^^^^^^^",
                ["Array: counts", "Index: -1", "Length: 3", valid(3), NEGATIVE, SOLVE]),
    "5": report("src/main.fk:25:30", 25, "if mode == 5 { give back empty[0] }", "                         ^^^^^^^^",
                ["Array: empty", "Index: 0", "Length: 0", valid(0), SOLVE]),
    # Compound assignment reads and writes through the same site.
    "6": report("src/main.fk:26:20", 26, 'if mode == 6 { names[2] += "q" }', "               ^^^^^^^^",
                ["Array: names", "Index: 2", "Length: 2", valid(2), SOLVE]),
    "7": report("src/main.fk:7:19", 7, "give back values[at] + self.x", "          ^^^^^^^^^^",
                ["Array: values", "Index: 4", "Length: 3", valid(3), "Task: Point.pick()"]),
    # Columns arrive in bytes; the report counts characters.
    "8": report("src/main.fk:31:42", 31, 'if mode == 8 { pilot w = "héllo ⌘" + names[9] }',
                "                                     ^^^^^^^^",
                ["Array: names", "Index: 9", "Length: 2", valid(2), SOLVE]),
    "9": report("src/main.fk:32:30", 32, "if mode == 9 { give back points[2].x }", "                         ^^^^^^^^^",
                ["Array: points", "Index: 2", "Length: 2", valid(2), SOLVE]),
    "10": report("src/main.fk:33:31", 33, "if mode == 10 { give back order[order[0] + 5] }",
                 "                          ^^^^^^^^^^^^^^^^^^^",
                 ["Array: order", "Index: 5", "Length: 2", valid(2), SOLVE]),
}

SCRIPT_EXPECTED = report("src/script.fk:3:1", 3, "totals[2] = 30", "^^^^^^^^^",
                         ["Array: totals", "Index: 2", "Length: 2", valid(2), "Task: (top level)"])


def run(command: list[str], cwd: Path, timeout: int = 300) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=timeout, check=False)


def normalize(text: str) -> str:
    """Line endings and the location's path separator are platform details."""
    lines = text.replace("\r\n", "\n").split("\n")
    return "\n".join(line.replace("\\", "/") if "--> " in line else line for line in lines)


def configurations(freak: Path, root: Path) -> list[tuple[str, list[str]]]:
    configs = [("c-O0", ["--c", "--opt=0"]), ("c-O3", ["--c", "--opt=3"]),
               ("llvm-text-O0", ["--llvm-text", "--opt=0"]), ("llvm-text-O3", ["--llvm-text", "--opt=3"])]
    traced = subprocess.run([str(freak), "build", "src/main.fk", "-o", str(root / "probe")], cwd=root,
                            capture_output=True, text=True, encoding="utf-8", errors="replace",
                            env=dict(os.environ, FREAK_IRBUILDER_TRACE="1"), timeout=300, check=False)
    assert traced.returncode == 0, traced.stdout + traced.stderr
    # The default LLVM path is the IRBuilder when this freak links it.
    if "irbuilder: irbuilder" in traced.stdout + traced.stderr:
        configs += [("irbuilder-O0", ["--opt=0"]), ("irbuilder-O3", ["--opt=3"])]
    return configs


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("freak", type=Path)
    parser.add_argument("--require-irbuilder", action="store_true",
                        help="fail unless this freak lowers through the in-process IRBuilder")
    args = parser.parse_args()
    freak = args.freak.resolve(strict=True)
    suffix = ".exe" if sys.platform == "win32" else ""
    with tempfile.TemporaryDirectory(prefix="freak-bounds-") as directory:
        root = Path(directory)
        (root / "src").mkdir()
        (root / "src/main.fk").write_text(PROGRAM, encoding="utf-8", newline="\n")
        (root / "src/script.fk").write_text(SCRIPT, encoding="utf-8", newline="\n")
        configs = configurations(freak, root)
        names = [name for name, _ in configs]
        if args.require_irbuilder:
            assert "irbuilder-O0" in names, "this freak does not lower through the IRBuilder"
        for name, flags in configs:
            binary = root / f"main-{name}{suffix}"
            built = run([str(freak), "build", "src/main.fk", *flags, "-o", str(binary)], root)
            assert built.returncode == 0, f"{name}: build failed\n{built.stdout}{built.stderr}"
            ok = run([str(binary), "0"], root, 60)
            assert ok.returncode == 0 and ok.stdout.replace("\r\n", "\n") == "start 0\ngot 12\n" and not ok.stderr, (
                f"{name}: success path changed ({ok.returncode})\n{ok.stdout}{ok.stderr}")
            for mode, expected in EXPECTED.items():
                failed = run([str(binary), mode], root, 60)
                assert failed.returncode == 1, f"{name} mode {mode}: exit {failed.returncode}\n{failed.stderr}"
                assert failed.stdout.replace("\r\n", "\n") == f"start {mode}\n", f"{name} mode {mode}: {failed.stdout!r}"
                actual = normalize(failed.stderr)
                assert actual == expected, f"{name} mode {mode}: report differs\n--- expected\n{expected}--- actual\n{actual}"
            script = root / f"script-{name}{suffix}"
            built = run([str(freak), "build", "src/script.fk", *flags, "-o", str(script)], root)
            assert built.returncode == 0, f"{name}: script build failed\n{built.stdout}{built.stderr}"
            failed = run([str(script)], root, 60)
            assert failed.returncode == 1 and failed.stdout.replace("\r\n", "\n") == "script\n", (
                f"{name} script: exit {failed.returncode}\n{failed.stdout}{failed.stderr}")
            actual = normalize(failed.stderr)
            assert actual == SCRIPT_EXPECTED, f"{name} script: report differs\n--- expected\n{SCRIPT_EXPECTED}--- actual\n{actual}"
            print(f"{name}: {len(EXPECTED) + 1} bounds reports match")
    print(f"bounds diagnostics: {len(names)} configurations agree ({', '.join(names)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
