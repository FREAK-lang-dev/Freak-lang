#!/usr/bin/env python3
"""Verify V3.5 shape-list extrema, ownership, and native backend parity."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path


PROGRAM = '''extern task freak_v3_live_arrays() -> int
extern task freak_v3_live_shapes() -> int
extern task freak_v3_live_words() -> int

shape Reading { name: word, score: int, distance: num }
pilot calls = 0

task readings() -> List<Reading> {
    calls += 1
    pilot nan = math::sqrt(-1.0)
    give back [
        Reading { name: "unordered start", score: 0, distance: nan },
        Reading { name: "first" + " low", score: -9223372036854775808, distance: -1.5 },
        Reading { name: "second low", score: -9223372036854775808, distance: -1.5 },
        Reading { name: "first" + " high", score: 9223372036854775807, distance: 2.5 },
        Reading { name: "second high", score: 9223372036854775807, distance: 2.5 },
        Reading { name: "unordered end", score: 0, distance: nan }
    ]
}

task select() -> Reading {
    pilot rows = readings()
    pilot lowest: Reading = rows.min_by("score")
    pilot farthest = rows.max_by("distance")
    say rows.max_by("score").name
    say rows.min_by("distance").name
    say rows.length()
    rows.clear()
    say lowest.name
    give back farthest
}

task check_num_edges() {
    pilot nan = math::sqrt(-1.0)
    fixed pilot unordered = [
        Reading { name: "first NaN", score: 3, distance: nan },
        Reading { name: "second NaN", score: 5, distance: nan }
    ]
    say unordered.min_by("distance").name
    say unordered.max_by("distance").name
    fixed pilot zeroes = [
        Reading { name: "negative zero", score: 0, distance: -0.0 },
        Reading { name: "positive zero", score: 0, distance: 0.0 }
    ]
    say zeroes.min_by("distance").name
    say zeroes.max_by("distance").name
    fixed pilot singleton = [Reading { name: "only reading", score: 7, distance: -0.25 }]
    say singleton.min_by("score").name
    say singleton.max_by("distance").name
}

task main() {
    if process::args_count() > 1 {
        pilot empty: List<Reading> = []
        if process::arg(1) == "min_by" { say empty.min_by("score").name }
        say empty.max_by("distance").name
    }
    say select().name
    say readings().max_by("score").name
    say calls
    check_num_edges()
    say freak_v3_live_arrays()
    say freak_v3_live_shapes()
    say freak_v3_live_words()
}
'''

EXPECTED = [
    "first high", "first low", "6", "first low", "first high", "first high", "2",
    "first NaN", "first NaN", "negative zero", "negative zero",
    "only reading", "only reading", "0", "0", "0",
]

DIAGNOSTICS = {
    'rows.min_by()': "expects 1 argument, got 0",
    'rows.max_by("score", "score")': "expects 1 argument, got 2",
    'rows.min_by(field_name)': "needs a field name as a plain string literal",
    'rows.max_by("{field_name}")': "needs a field name as a plain string literal",
    'rows.min_by(0)': "needs a field name as a plain string literal",
    'rows.max_by("missing")': "shape 'Reading' has no field 'missing'",
    'rows.min_by("name")': "requires an int or num field, got 'word'",
    'rows.max_by("valid")': "requires an int or num field, got 'bool'",
    'rows.max_by("metric.value")': "shape 'Reading' has no field 'metric.value'",
    '[1].max_by("score")': "requires a list of shapes",
}


def run(command: list[str], cwd: Path, *, trace: bool = False) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ, NO_COLOR="1")
    if trace:
        env["FREAK_IRBUILDER_TRACE"] = "1"
    return subprocess.run(command, cwd=cwd, env=env, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=300)


def check_runtime(binary: Path) -> None:
    result = run([str(binary)], binary.parent)
    assert (result.returncode, result.stdout.splitlines(), result.stderr) == (0, EXPECTED, ""), (
        f"{binary.name}: unexpected result ({result.returncode})\n{result.stdout}{result.stderr}")
    for method in ("min_by", "max_by"):
        result = run([str(binary), method], binary.parent)
        assert (result.returncode, result.stdout, result.stderr) == (1, "", f"FREAK: {method} on an empty list\n"), (
            f"{binary.name}: {method} empty-list result ({result.returncode})\n{result.stdout}{result.stderr}")


def check_diagnostics(freak: Path, root: Path) -> None:
    fixture = root / "invalid.fk"
    for expression, expected in DIAGNOSTICS.items():
        fixture.write_text(f'''shape Reading {{ name: word, score: int, valid: bool }}
task main() {{
    pilot rows: List<Reading> = []
    pilot field_name = "score"
    pilot selected = {expression}
}}
''', encoding="utf-8")
        result = run([str(freak), "check", fixture.name], root)
        output = result.stdout + result.stderr
        assert result.returncode != 0 and expected in output, f"{expression}: expected {expected!r}\n{output}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("freak", type=Path)
    parser.add_argument("--require-irbuilder", action="store_true")
    args = parser.parse_args()
    freak = args.freak.resolve(strict=True)
    backends = [
        ("c", ["--c"], ()),
        ("llvm-text", ["--llvm-text"], ("irbuilder: text (--llvm-text)", "irbuilder: text (IRBuilder not linked)")),
    ]
    if args.require_irbuilder:
        backends.append(("irbuilder", [], ("irbuilder: irbuilder",)))
    suffix = ".exe" if sys.platform == "win32" else ""
    with tempfile.TemporaryDirectory(prefix="freak-list-extrema-") as temporary:
        root = Path(temporary)
        fixture = root / "extrema.fk"
        fixture.write_text(PROGRAM, encoding="utf-8")
        for backend, flags, expected_traces in backends:
            binary = root / (backend + suffix)
            built = run([str(freak), "build", fixture.name, "--strict-borrow", *flags, "-o", str(binary)],
                        root, trace=True)
            output = built.stdout + built.stderr
            assert built.returncode == 0, f"{backend}: build failed\n{output}"
            if expected_traces:
                assert any(trace in output for trace in expected_traces), f"{backend}: expected one of {expected_traces!r}\n{output}"
            check_runtime(binary)
            print(f"PASS list extrema/{backend}", flush=True)
        check_diagnostics(freak, root)
        print(f"PASS list extrema/{len(DIAGNOSTICS)} diagnostics", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
