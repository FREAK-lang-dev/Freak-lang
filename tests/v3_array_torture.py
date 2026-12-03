#!/usr/bin/env python3
"""Adversarial source-level V3 arrays: diagnostics, checked failure and ownership."""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
from pathlib import Path
import shutil
import sys
import tempfile
from runtime_objects import runtime_objects

from v3_array_rescue import execute_case, require_ok, run

COUNTERS = '''extern task freak_v3_live_arrays() -> int
extern task freak_v3_live_shapes() -> int
extern task freak_v3_live_words() -> int
'''
CHECK_ZERO = '''
task main() {
    work()
    say freak_v3_live_arrays()
    say freak_v3_live_shapes()
    say freak_v3_live_words()
}
'''
READING = '''shape Reading {
    label: word
    value: num
}
'''

OWNERSHIP_CHURN = COUNTERS + READING + '''
task work(index: int) -> int {
    pilot mut records: List<Reading> = [Reading { label: "first" + word_from_int(index), value: 1.0 }]
    records.push(Reading { label: "second" + word_from_int(index), value: 2.0 })
    pilot scratch = array_new()
    array_push(scratch, records[1].label)
    pilot builder = word_builder::new()
    word_builder::append(builder, array_get(scratch, 0))
    pilot stored = word_builder::finish(builder)
    array_release(scratch)
    if stored != records[1].label { panic("manual handle round trip failed") }
    if freak_v3_live_arrays() < 1 or freak_v3_live_shapes() < 1 or freak_v3_live_words() < 1 {
        panic("live allocation counters did not observe owned values")
    }
    if index % 2 == 0 { give back 3 }
    records[0].label = "replacement" + word_from_int(index)
    give back records.length()
}
task main() {
    pilot mut total = 0
    repeat 512 times with index {
        total += work(index)
        if freak_v3_live_arrays() != 0 or freak_v3_live_shapes() != 0 or freak_v3_live_words() != 0 {
            panic("an owned value escaped its task")
        }
    }
    say total
}
'''

# These fixtures are compile rejection checks only; no rejected binary runs.
# The fragments mark the exact identifier columns on the move and use sites.
MOVE_SPANS = {
    "assignment": (
        '''task main() {
    pilot text = "owner"
    pilot other = text
    say text
}
''', (3, 19), (4, 9),
    ),
    "same_line_call": (
        '''task take(value: word) {}
task main() {
    pilot text = "owner"
    take(text); say text
}
''', (4, 10), (4, 21),
    ),
    "live_branch_only": (
        '''task take(value: word) {}
task choose(first: bool) {
    pilot text = "owner"
    if first {
        take(text)
        give back
    } else {
        take(text)
    }
    say text
}
task main() { choose(false) }
''', (8, 14), (10, 9),
    ),
    "loop_exit": (
        '''task take(value: word) {}
task main() {
    pilot text = "owner"
    repeat 1 times {
        take(text)
        break
    }
    say text
}
''', (5, 14), (8, 9),
    ),
}

IMMUTABILITY_DIAGNOSTICS = (
    ('''task main() {
    fixed pilot x: int = 1
    x = "wrong"; x = 2
}
''', 2, "cannot assign word to int"),
    ('''task main() {
    fixed pilot values: List<int> = [1]
    values[0] = 2
}
''', 1, "indexed assignment requires a mutable list binding"),
)


POSITIVE = {
    "explicit_parameter_release": (COUNTERS + '''task dispose(items: List<word>) {
    array_release(items)
}
task work() {
    pilot items = ["caller" + " retains"]
    dispose(items)
    say items[0]
}
''' + CHECK_ZERO, ["caller retains", "0", "0", "0"]),
    "filled_owned": (COUNTERS + READING + '''task work() {
    pilot mut words = List::filled("held" + " word", 3)
    words[1] = "changed"
    for each item in words { say item }
    pilot mut shapes = List::filled(Reading { label: "filled", value: 1.25 }, 3)
    shapes[1] = Reading { label: "changed shape", value: 2.5 }
    for each item in shapes { say item.label }
}
''' + CHECK_ZERO, ["held word", "changed", "held word", "filled", "changed shape", "filled", "0", "0", "0"]),
    "owned_control": (COUNTERS + '''task early() -> word {
    for each item in ["first" + " item", "second"] {
        give back item
    }
    give back "empty"
}
task work() {
    pilot mut words = ["a" + "b", "skip", "stop"]
    for each item in words {
        if item == "skip" { continue }
        if item == "stop" { break }
        words[0] = "replaced"
        say item
    }
    say early()
}
''' + CHECK_ZERO, ["ab", "first item", "0", "0", "0"]),
    "shape_compound": (COUNTERS + READING + '''task work() {
    pilot mut values = [Reading { label: "saved" + " label", value: 1.5 }]
    values[0].value += 2
    say values[0].value
    pilot saved = values[0]
    values[0] = Reading { label: "replacement", value: 9.5 }
    say saved.label
    say saved.value
    for each item in values {
        say item.label
        break
    }
}
''' + CHECK_ZERO, ["3.5", "saved label", "3.5", "replacement", "0", "0", "0"]),
    "temporary_projection": (COUNTERS + READING + '''shape Envelope {
    inner: Reading
}
task make() -> List<Reading> {
    give back [Reading { label: "temp" + " word", value: 3.25 }]
}
task box() -> Envelope {
    give back Envelope { inner: Reading { label: "nested", value: 4.5 } }
}
task work() {
    say make()[0].label
    say make()[0].value
    say box().inner.label
    say box().inner.value
}
''' + CHECK_ZERO, ["temp word", "3.25", "nested", "4.5", "0", "0", "0"]),
    "shape_early_return": (COUNTERS + READING + '''task first() -> Reading {
    for each item in [Reading { label: "first", value: 2.5 }] {
        give back item
    }
    give back Reading { label: "fallback", value: 0 }
}
task work() {
    pilot item = first()
    say item.label
    say item.value
}
''' + CHECK_ZERO, ["first", "2.5", "0", "0", "0"]),
    "empty_and_filled": (COUNTERS + '''task work() {
    pilot words = []
    for each word in words { say "unreachable" }
    say words.length()
    pilot numbers = List::filled(2.5, 0)
    for each number in numbers { say "unreachable" }
    say numbers.length()
    pilot flags = List::filled(true, 3)
    for each flag in flags { say flag }
}
''' + CHECK_ZERO, ["0", "0", "true", "true", "true", "0", "0", "0"]),
    "nested_loop_exits": (COUNTERS + '''task work() {
    for each outer in ["a", "b"] {
        for each inner in ["skip", "keep", "stop"] {
            if inner == "skip" { continue }
            if inner == "stop" { break }
            say outer + inner
        }
    }
}
''' + CHECK_ZERO, ["akeep", "bkeep", "0", "0", "0"]),
    "single_evaluation": (COUNTERS + '''pilot mut receivers = 0
pilot mut indices = 0
pilot mut rhs_calls = 0
pilot mut shared = [10]
task receiver() -> List<int> {
    receivers += 1
    give back shared
}
task index() -> int {
    indices += 1
    give back 0
}
task rhs() -> int {
    rhs_calls += 1
    give back 5
}
task main() {
    pilot mut values = receiver()
    values[index()] += rhs()
    say receivers
    say indices
    say rhs_calls
    say shared[0]
}
''', ["1", "1", "1", "15"]),
    "receiver_replacement": ('''pilot mut shared = [10]
task replace_index() -> int {
    shared = [20]
    give back 0
}
task replace_rhs() -> int {
    shared = [30]
    give back 5
}
task main() {
    say shared[replace_index()]
    say shared[0]
    pilot saved = shared
    shared[0] += replace_rhs()
    say saved[0]
    say shared[0]
}
''', ["10", "20", "25", "30"]),
    "receiver_reads_and_length": (COUNTERS + '''pilot mut calls = 0
task create() -> List<int> {
    calls += 1
    give back [5, 6]
}
task work() {
    say create()[0]
    say create().length()
    for each value in create() { say value }
    say calls
}
''' + CHECK_ZERO, ["5", "2", "5", "6", "3", "0", "0", "0"]),
    "legacy_word_alias_release": (COUNTERS + '''task work() {
    pilot mut words = ["before" + " replacement"]
    pilot alias = words
    pilot saved = array_get(words, 0)
    array_set(words, 0, "after")
    array_release(words)
    say saved
    say alias[0]
}
''' + CHECK_ZERO, ["before replacement", "after", "0", "0", "0"]),
}

# Assert meaningful stable diagnostic fragments and no emitted artifact.
NEGATIVE = {
    "temporary_assignment": ('task make() -> List<int> { give back [1] }\nmake()[0] = 2\n', "mutable list binding"),
    "list_shape_field": ('shape Holder { values: List<int> }\n', "V3 owned shape fields do not yet support List values"),
    "num_index": ('pilot values = [1]\nsay values[0.5]\n', "index must have type int"),
    "bool_index": ('pilot values = [1]\nsay values[true]\n', "index must have type int"),
    "word_index": ('pilot values = [1]\nsay values["zero"]\n', "index must have type int"),
    "mixed_literal": ('pilot values = [1, "two"]\n', "list element expects"),
    "bool_numeric_literal": ('pilot values = [true, 1]\n', "list element expects"),
    "wrong_store": ('pilot mut values = [1]\nvalues[0] = "bad"\n', "cannot assign"),
    "narrow_num_store": ('pilot mut values = [1]\nvalues[0] = 2.5\n', "cannot assign"),
    "bool_store": ('pilot mut values = [true]\nvalues[0] = 1\n', "cannot assign"),
    "immutable_store": ('fixed pilot values = [1]\nvalues[0] = 2\n', "mutable list binding"),
    "immutable_compound": ('fixed pilot values = [1]\nvalues[0] += 2\n', "mutable list binding"),
    "filled_num_count": ('pilot values = List::filled(0, 2.5)\n', "expects int"),
    "filled_bool_count": ('pilot values = List::filled(0, true)\n', "expects int"),
    "filled_missing_count": ('pilot values = List::filled(0)\n', "expects 2"),
    "list_widening": ('pilot values: List<num> = [1, 2]\n', "List<int>"),
    "non_list_iteration": ('for each item in 3 { say item }\n', "for each requires a list"),
}

PANIC = {}
for label, offset in (("negative", "-1"), ("at_length", "2"), ("extreme", "9223372036854775807")):
    PANIC[f"read_{label}"] = (f'pilot values = [1, 2]\ntask main() {{\n    say values[{offset}]\n}}\n', "out of bounds")
    PANIC[f"write_{label}"] = (f'pilot mut values = [1, 2]\ntask main() {{\n    values[{offset}] = 9\n}}\n', "out of bounds")
PANIC["empty_read"] = ('pilot values = List::filled(0, 0)\ntask main() {\n    say values[0]\n}\n', "out of bounds")
PANIC["negative_count"] = ('pilot values = List::filled(0, -1)\ntask main() {}\n', "negative or too large")
PANIC["overflow_count"] = ('pilot values = List::filled(0, 9223372036854775807)\ntask main() {}\n', "negative or too large")


def emission(compiler: Path, root: Path, backend: str, name: str, source: str, strict: bool = False):
    fixture = root / f"{name}_{backend}.fk"
    fixture.write_text(source, encoding="utf-8")
    command = [str(compiler), str(fixture), f"--{backend}"]
    if strict:
        command.append("--strict-borrow")
    compiled = run(command, root)
    generated = Path(str(fixture) + (".c" if backend == "c" else ".ll"))
    return compiled, generated


def expect_rejected(compiler: Path, root: Path, backend: str, name: str, source: str, diagnostic: str, strict: bool = False):
    compiled, generated = emission(compiler, root, backend, name, source, strict)
    output = compiled.stdout + compiled.stderr
    assert compiled.returncode != 0, f"{name}/{backend}: invalid source accepted\n{output}"
    assert diagnostic.lower() in output.lower(), f"{name}/{backend}: missing {diagnostic!r}\n{output}"
    assert not generated.exists(), f"{name}/{backend}: emitted invalid artifact {generated}"
    return {"case": name, "backend": backend, "kind": "diagnostic", "strict": strict}


def native_run(repo: Path, root: Path, backend: str, name: str, generated: Path,
               *, ownership_audit: bool = False):
    assert generated.is_file(), f"missing generated artifact {generated}"
    binary = root / (name + "_" + backend + (".exe" if sys.platform == "win32" else ""))
    runtime = repo / "freakc/runtime"
    clang = shutil.which(os.environ.get("FREAK_CLANG", "clang"))
    assert clang, "Clang is required"
    flags = ["-O2", "-I", str(runtime)]
    if ownership_audit:
        audit = "FREAK_RUNTIME_OWNERSHIP_AUDIT" if backend == "llvm" else "FREAK_C_RUNTIME_OWNERSHIP_AUDIT"
        flags.extend(["-g", f"-D{audit}=1"])
    flags += ["-D_CRT_SECURE_NO_WARNINGS"] if sys.platform == "win32" else ["-fsanitize=address", "-fno-omit-frame-pointer"]
    sources = [runtime / "freak_runtime.c"] + ([runtime / "freak_llvm_runtime.c"] if backend == "llvm" else [])
    command = [clang, *flags, str(generated), *runtime_objects(clang, sources, flags, root), "-o", str(binary)]
    command += ["-lws2_32"] if sys.platform == "win32" else ["-lm"]
    require_ok(run(command, root, 120), f"{name}/{backend} native link")
    if not ownership_audit:
        return run([str(binary)], root)
    env = os.environ.copy()
    if sys.platform.startswith("linux"):
        env["ASAN_OPTIONS"] = "detect_leaks=1:halt_on_error=1:exitcode=86"
        env["LSAN_OPTIONS"] = "exitcode=87"
    return subprocess.run([str(binary)], cwd=root, env=env, text=True, encoding="utf-8",
                          capture_output=True, timeout=60)


def expect_panic(compiler: Path, repo: Path, root: Path, backend: str, name: str, source: str, diagnostic: str):
    compiled, generated = emission(compiler, root, backend, name, source)
    require_ok(compiled, f"{name}/{backend} emission")
    executed = native_run(repo, root, backend, name, generated)
    output = executed.stdout + executed.stderr
    assert executed.returncode == 1, f"{name}/{backend}: expected controlled exit 1, got {executed.returncode}\n{output}"
    assert diagnostic in output, f"{name}/{backend}: missing panic {diagnostic!r}\n{output}"
    assert "ERROR: AddressSanitizer" not in output, f"{name}/{backend}: memory safety failure\n{output}"
    return {"case": name, "backend": backend, "kind": "checked-panic"}


def ownership_churn(compiler: Path, repo: Path, root: Path, backend: str, strict: bool) -> dict:
    name = "ownership_churn_strict" if strict else "ownership_churn_default"
    compiled, generated = emission(compiler, root, backend, name, OWNERSHIP_CHURN, strict)
    require_ok(compiled, f"{name}/{backend} emission")
    executed = native_run(repo, root, backend, name, generated, ownership_audit=True)
    require_ok(executed, f"{name}/{backend} execution")
    assert executed.stdout.splitlines() == ["1280"] and not executed.stderr, executed
    return {"case": name, "backend": backend, "kind": "allocation-counters", "strict": strict,
            "address_sanitizer": sys.platform != "win32", "leak_sanitizer": sys.platform.startswith("linux")}


def ownership_diagnostics(compiler: Path, root: Path, backend: str) -> list[dict]:
    records = []
    for case, (source, move, use) in MOVE_SPANS.items():
        name = "ownership_" + case
        compiled, generated = emission(compiler, root, backend, name, source, True)
        output = compiled.stdout + compiled.stderr
        anchors = re.findall(r"^ --> (.+):(\d+):(\d+)\r?$", output, re.M)
        assert all(Path(file).name == f"{name}_{backend}.fk" for file, _, _ in anchors), (name, output)
        locations = [(int(line), int(column)) for _, line, column in anchors]
        assert compiled.returncode == 1 and not generated.exists(), (name, output)
        assert output.count("Shirogane. You gave this away.") == 1, (name, output)
        assert output.count("note: ownership of 'text' was transferred here on a path") == 1, (name, output)
        assert locations == [use, move], (name, locations, output)
        frames = re.findall(r"^([0-9]+ \| [^\r\n]*)\r?\n( +\| [ 	]*\^)\r?$", output, re.M)
        assert len(frames) == len(locations), (name, output)
        for (frame, caret), (_, column) in zip(frames, locations):
            assert caret.index("^") == frame.index("|") + 1 + column, (name, output)
        records.append({"case": name, "backend": backend, "kind": "move-spans", "strict": True})
    for strict in (False, True):
        for index, (source, count, other) in enumerate(IMMUTABILITY_DIAGNOSTICS):
            name = f"ownership_immutable_{index}_{strict}"
            compiled, generated = emission(compiler, root, backend, name, source, strict)
            output = compiled.stdout + compiled.stderr
            assert compiled.returncode == 1 and not generated.exists(), (name, output)
            assert output.count("fixed pilot cannot be modified") == count and "sworn to silence" not in output, (name, output)
            assert other in output, (name, output)
            records.append({"case": name, "backend": backend, "kind": "deduplicated-immutable", "strict": strict})
    return records


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    parser.add_argument("--backend", choices=("c", "llvm"))
    parser.add_argument("--case", choices=sorted(POSITIVE | NEGATIVE | PANIC | {
        "strict_immutable": None, "strict_primitive": None, "ownership_churn": None, "ownership_diagnostics": None,
    }))
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    compiler = args.compiler.resolve()
    repo = Path(__file__).resolve().parents[1]
    records = []
    with tempfile.TemporaryDirectory(prefix="freak-v3-array-torture-") as temporary:
        root = Path(temporary)
        for backend in ([args.backend] if args.backend else ["c", "llvm"]):
            if not args.case or args.case == "ownership_diagnostics":
                records.extend(ownership_diagnostics(compiler, root, backend))
                print(f"PASS ownership_diagnostics/{backend}", flush=True)
            if not args.case or args.case == "ownership_churn":
                for strict in (False, True):
                    records.append(ownership_churn(compiler, repo, root, backend, strict))
                print(f"PASS ownership_churn/{backend}: default and strict", flush=True)
            for name, (source, expected) in POSITIVE.items():
                if args.case and args.case != name:
                    continue
                print(f"RUN {name}/{backend}", flush=True)
                records.append(execute_case(compiler, repo, root, backend, name, source, expected))
                print(f"PASS {name}/{backend}", flush=True)
            for name, (source, diagnostic) in NEGATIVE.items():
                if args.case and args.case != name:
                    continue
                records.append(expect_rejected(compiler, root, backend, name, source, diagnostic))
                print(f"PASS {name}/{backend}", flush=True)
            for name, (source, diagnostic) in PANIC.items():
                if args.case and args.case != name:
                    continue
                records.append(expect_panic(compiler, repo, root, backend, name, source, diagnostic))
                print(f"PASS {name}/{backend}", flush=True)
            if not args.case or args.case == "strict_primitive":
                source = "pilot mut values = [1, 2]\ntask main() {\n    values[0] += 3\n    for each value in values { say value }\n}\n"
                compiled, generated = emission(compiler, root, backend, "strict_primitive", source, True)
                require_ok(compiled, f"strict_primitive/{backend} emission")
                executed = native_run(repo, root, backend, "strict_primitive", generated)
                require_ok(executed, f"strict_primitive/{backend} execution")
                assert executed.stdout.splitlines() == ["4", "2"], executed.stdout + executed.stderr
                records.append({"case": "strict_primitive", "backend": backend, "kind": "strict-native"})
                print(f"PASS strict_primitive/{backend}", flush=True)
            if not args.case or args.case == "strict_immutable":
                source, diagnostic = NEGATIVE["immutable_store"]
                records.append(expect_rejected(compiler, root, backend, "strict_immutable", source, diagnostic, True))
                print(f"PASS strict_immutable/{backend}", flush=True)
    if args.report:
        args.report.write_text(json.dumps(records, indent=2) + "\n", encoding="utf-8")
    print(f"V3 array torture: PASS ({len(records)} contracts)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
