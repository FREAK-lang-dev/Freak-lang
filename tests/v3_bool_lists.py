#!/usr/bin/env python3
"""V3.5 List<bool>: byte-sized storage and the counting loop.

List<bool> keeps one byte per element, and `for each x in xs { if x { n += 1 } }`
becomes one runtime call. Neither may be visible: pushes, literals, indexing,
equality, changing a list while looping over it, and overflow all have to behave
as they did with one 8-byte slot per element. Runs on C and textual LLVM under
the ownership audit and ASan, and on the in-process LLVM builder when a CLI that
has it is given.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

from v3_array_rescue import execute_case

BEHAVIOR = """pilot g_flags: List<bool> = []
pilot g_n = 0
task fresh() -> List<bool> { pilot r: List<bool> = []
    give back r }
task lits() -> List<bool> { give back [true, false, 1 < 2] }
task add(xs: List<bool>) -> void { xs.push(true) }
task noisy(x: bool) -> bool { g_n += 1
    give back not x }
task count(xs: List<bool>) -> int {
    pilot mut n = 0
    for each f in xs { if f { n += 1 } }
    give back n
}
task work() {
    pilot a = fresh()
    a.push(true)
    a.push(false)
    say a.join(",")
    pilot mut c: List<bool> = [true, false, true]
    c = fresh()
    c.push(noisy(false))
    c.push(noisy(true) or c[0])
    say c.join(",")
    say count(a)
    say count(lits())
    say count(fresh())
    add(a)
    g_flags.push(false)
    g_flags.push(true)
    for each x in g_flags { if x { g_n += 1 } }
    say g_n
    say a.contains(false)
    say a == [true, false, true]
    say a == c
    pilot f = List::filled(true, 5)
    f[2] = false
    say f.join(" ")
    say f[2]
    say f.pop()
    say f.length()
    pilot mut k = 0
    for each x in f { if not x { k += 1 } }
    say k
    pilot mut seen = 0
    for each x in f { seen += 1
        if seen < 3 { f.push(false) } }
    say seen
    pilot mut last = false
    pilot mut t = 1.5
    for each x in f { last = x
        if x and not last { t += 2.0 } else { t = t * 1.5 } }
    say last
    say t
    pilot nums = [1, 2, 3]
    pilot mut s = 0
    for each n in nums { if n < 3 { nums.push(n * 10) }
        s += n }
    say s
    pilot ds = [1.5, 2.5]
    pilot mut dsum = 0.0
    for each d in ds { dsum += d }
    say dsum
    pilot z = f[0]
    say "{z}"
    pilot mut outer = 0
    for each x in a { for each y in a { if y { outer += 1 } } }
    say outer
    pilot mut brk = 0
    for each x in f { if not x { break }
        brk += 1 }
    say brk
    f.reserve(1000)
    f.clear()
    say f.length()
    for each x in f { if x { k += 1 } }
    say k
    pilot ws: List<word> = []
    pilot w = "hey"
    ws.push(w)
    ws.push(word_from_int(12))
    ws.push(k.to_word())
    ws.push(z.to_word())
    say ws.join("/")
    say w
}

task main() {
    work()
}
"""
EXPECTED = ['true,false', 'true,true', '1', '2', '0', '3', 'true', 'true', 'false', 'true true false true true', 'false', 'true', '4', '1', '6', 'false', '17.0859375', '36', '4', 'true', '6', '2', '0', '1', 'hey/12/1/true', 'hey']

# The count is added in one step, so the check has to fire for the sum as it
# did for the increment that crossed the limit.
OVERFLOW = """task main() {
    pilot xs: List<bool> = List::with_capacity(4)
    repeat 100 times { xs.push(true) }
    pilot mut n = 9223372036854775800
    for each f in xs { if f { n += 1 } }
    say n
}
"""
EDGE = OVERFLOW.replace("repeat 100 times", "repeat 7 times")


def run_cli(freak: Path, root: Path, name: str, source: str) -> subprocess.CompletedProcess:
    fixture = root / f"{name}.fk"
    fixture.write_text(source, encoding="utf-8")
    built = subprocess.run([str(freak), "build", str(fixture), "--no-animation"], cwd=root,
                           capture_output=True, text=True, encoding="utf-8", timeout=180)
    if built.returncode:
        raise AssertionError(f"{name}: build failed\n{built.stdout}\n{built.stderr}")
    binary = root / (name + (".exe" if sys.platform == "win32" else ""))
    return subprocess.run([str(binary)], cwd=root, capture_output=True, text=True, encoding="utf-8", timeout=60)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path, help="fresh self-hosted V3 standalone compiler")
    parser.add_argument("--freak", type=Path, help="CLI, for its default backend and the overflow case")
    args = parser.parse_args()
    repo = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix="freak-v3-bool-lists-") as temporary:
        root = Path(temporary)
        for backend in ("c", "llvm"):
            execute_case(args.compiler.resolve(), repo, root, backend, "behavior", BEHAVIOR, EXPECTED)
            execute_case(args.compiler.resolve(), repo, root, backend, "edge", EDGE, ["9223372036854775807"])
            print(f"PASS behavior/{backend}", flush=True)
        if args.freak:
            freak = args.freak.resolve()
            for name, source, expected in (("behavior_cli", BEHAVIOR, EXPECTED),
                                           ("edge_cli", EDGE, ["9223372036854775807"])):
                ran = run_cli(freak, root, name, source)
                assert ran.returncode == 0 and ran.stdout.splitlines() == expected, (name, ran)
            ran = run_cli(freak, root, "overflow_cli", OVERFLOW)
            assert ran.returncode != 0 and "integer overflow" in ran.stdout + ran.stderr, ran
            print("PASS behavior/cli, overflow/cli", flush=True)
    print("V3 bool lists: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
