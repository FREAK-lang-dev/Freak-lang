#!/usr/bin/env python3
"""Verify V3.5 `eventually` runs at scope exit, newest first, on every backend.

Covers block fall-through, early `give back`, several deferred bodies in one
scope (LIFO), `break`/`continue` out of loops, `when` arms, nested deferred
bodies, word locals read by a deferred body after the return value is
computed, and the checker diagnostics for control flow that would leave an
`eventually` body.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path


PROGRAM = '''extern task freak_v3_live_words() -> int

task countdown(seconds: int) -> int {
    say "open"
    eventually { say "close" }
    if seconds <= 0 {
        say "early"
        give back 0
    }
    say "use {seconds}"
    give back seconds
}

task branch(flag: bool) {
    if flag {
        eventually { say "branch close" }
        say "in branch"
    }
    say "after branch"
}

task lifo() {
    eventually { say "defer 1" }
    eventually { say "defer 2" }
    eventually { say "defer 3" }
    say "body"
}

task greet(name: word) -> word {
    pilot message = "hello " + name
    eventually {
        pilot note = "closing " + message
        say note
    }
    if name == "early" {
        pilot inner = "inner " + name
        eventually { say "inner close {inner}" }
        give back inner
    }
    give back message
}

task loops() {
    eventually { say "task close" }
    pilot mut i = 0
    repeat until i >= 5 {
        i = i + 1
        eventually { say "iteration close {i}" }
        if i == 2 {
            eventually { say "break close" }
            break
        }
        say "iteration {i}"
    }
    pilot items = [1, 2]
    for each item in items {
        eventually { say "each close {item}" }
        if item == 1 { continue }
        say "each {item}"
    }
    say "after loops"
}

task pick(n: int) -> int {
    when n {
        1 -> {
            eventually { say "arm close" }
            say "arm one"
        }
        _ -> say "arm other"
    }
    give back n
}

task nested() {
    eventually {
        eventually { say "defer inside defer" }
        say "outer defer body"
    }
    say "nested body"
}

task main() {
    say "== early return"
    say countdown(0)
    say "== normal return"
    say countdown(3)
    say "== branch fall-through"
    branch(true)
    branch(false)
    say "== lifo"
    lifo()
    say "== words"
    say greet("world")
    say greet("early")
    say "== loops"
    loops()
    say "== when"
    say pick(1)
    say pick(2)
    say "== nested"
    nested()
    say freak_v3_live_words()
}
'''

EXPECTED = [
    "== early return", "open", "early", "close", "0",
    "== normal return", "open", "use 3", "close", "3",
    "== branch fall-through", "in branch", "branch close", "after branch", "after branch",
    "== lifo", "body", "defer 3", "defer 2", "defer 1",
    "== words",
    "closing hello world", "hello world",
    "inner close inner early", "closing hello early", "inner early",
    "== loops",
    "iteration 1", "iteration close 1",
    "break close", "iteration close 2",
    "each close 1", "each 2", "each close 2",
    "after loops", "task close",
    "== when", "arm one", "arm close", "1", "arm other", "2",
    "== nested", "nested body", "outer defer body", "defer inside defer",
    "0",
]

SCRIPT = '''say "start"
eventually { say "script close" }
say "end"
'''

SCRIPT_EXPECTED = ["start", "end", "script close"]

DIAGNOSTICS = {
    "task f() -> int {\n    eventually {\n        give back 1\n    }\n    give back 0\n}\n":
        "'give back' cannot leave an eventually block",
    "task f() {\n    repeat 2 times {\n        eventually { break }\n    }\n}\n":
        "'break' cannot leave an eventually block",
    "task f() {\n    repeat 2 times {\n        eventually { continue }\n    }\n}\n":
        "'continue' cannot leave an eventually block",
}

# A loop that lives entirely inside the deferred body may still use break and
# continue.
ACCEPTED = "task f() {\n    eventually {\n        repeat 2 times { continue }\n        repeat 2 times { break }\n    }\n}\ntask main() { f() }\n"


def run(command: list[str], cwd: Path, *, trace: bool = False) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ, NO_COLOR="1")
    if trace:
        env["FREAK_IRBUILDER_TRACE"] = "1"
    return subprocess.run(command, cwd=cwd, env=env, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=300)


def build_and_run(freak: Path, root: Path, name: str, source: str, backend: str, flags: list[str],
                  expected_traces: tuple[str, ...], expected: list[str]) -> None:
    suffix = ".exe" if sys.platform == "win32" else ""
    fixture = root / (name + ".fk")
    fixture.write_text(source, encoding="utf-8")
    binary = root / (name + "-" + backend + suffix)
    built = run([str(freak), "build", fixture.name, "--opt=0", *flags, "-o", str(binary)], root, trace=True)
    output = built.stdout + built.stderr
    assert built.returncode == 0, f"{name}/{backend}: build failed\n{output}"
    if expected_traces:
        assert any(trace in output for trace in expected_traces), (
            f"{name}/{backend}: expected one of {expected_traces!r}\n{output}")
    result = run([str(binary)], root)
    got = result.stdout.splitlines()
    assert (result.returncode, got, result.stderr) == (0, expected, ""), (
        f"{name}/{backend}: unexpected result ({result.returncode})\n"
        f"expected: {expected}\n     got: {got}\n{result.stderr}")


def check_diagnostics(freak: Path, root: Path) -> None:
    fixture = root / "invalid.fk"
    for source, expected in DIAGNOSTICS.items():
        fixture.write_text(source + "task main() { }\n", encoding="utf-8")
        result = run([str(freak), "check", fixture.name], root)
        output = result.stdout + result.stderr
        assert result.returncode != 0 and expected in output, f"expected {expected!r}\n{source}\n{output}"
    fixture.write_text(ACCEPTED, encoding="utf-8")
    result = run([str(freak), "check", fixture.name], root)
    assert result.returncode == 0, f"loop inside eventually body was rejected\n{result.stdout}{result.stderr}"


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
    with tempfile.TemporaryDirectory(prefix="freak-eventually-") as temporary:
        root = Path(temporary)
        for backend, flags, traces in backends:
            build_and_run(freak, root, "eventually", PROGRAM, backend, flags, traces, EXPECTED)
            build_and_run(freak, root, "script", SCRIPT, backend, flags, traces, SCRIPT_EXPECTED)
            print(f"PASS eventually/{backend}", flush=True)
        check_diagnostics(freak, root)
        print(f"PASS eventually/{len(DIAGNOSTICS) + 1} checker cases", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
