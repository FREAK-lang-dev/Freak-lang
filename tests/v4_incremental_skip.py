#!/usr/bin/env python3
"""A compile that skips unchanged modules emits the same code as a full one.

`build_v4.py --incremental` tells the V4 compiler which modules it already has
objects for (`reuse=<path>`), and the compiler then neither lowers, borrow
checks nor emits their bodies. For each program and each skipped set, the LLVM
text of every module that was NOT skipped must be the text a compile of the
whole program gives it: same definitions, constants and globals. Only the
numbers the compiler puts in local and private names may move, so `code`
replaces those before the two sides are compared.

    python3 tests/v4_incremental_skip.py --compiler path/to/freak_v4_compiler
"""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
V4 = ROOT / "src" / "compiler" / "v4"
sys.path.insert(0, str(V4 / "tools"))

import v4_incremental as units  # noqa: E402

TARGET = "x86_64-unknown-linux-gnu"
# Per compile. The slowest program takes about a second; a hang must not
# hold the whole check.
COMPILE_TIMEOUT_SECONDS = 120

# Programs that are modules already: (entry under examples/, root mode).
MODULE_PROGRAMS = (
    ("incremental_native/main.fk", "strict"),
    ("modules_native/main.fk", "strict"),
    ("modules_scopes/main.fk", "strict"),
    ("std_json_native.fk", "strict"),
    ("std_text_native.fk", "strict"),
)
# One-file programs joined with std::math, so the entry module holds every
# body form that has whole-program facts: closures, dyn vtables, generic
# instances, owned words, compiler arrays, panics.
JOINED_PROGRAMS = (
    ("closures_generic_native.fk", "strict"),
    ("closures_nested_native.fk", "strict"),
    ("dyn_owned_native.fk", "strict"),
    ("generics_lists_native.fk", "strict"),
    ("word_append_native.fk", "bootstrap"),
)
JOIN_USE = "use std::math::{std_gcd}\n"
JOIN_TASK = "\ntask incremental_skip_probe() -> int {\n    give back std_gcd(4, 6)\n}\n"

LOCAL = re.compile(r'%(?:"[^"]*"|[-A-Za-z0-9$._]+)|^[-A-Za-z0-9$._]+(?=:)', re.MULTILINE)
METADATA_NUMBER = re.compile(r"![0-9]+")


# Every process builtin is in the imported module, so with that module skipped
# only the facts= argument tells the entry to declare and call the argv setup.
PROCESS_MODULES = {
    "main.fk": "use argv::{argv_count}\n\ntask main() -> int {\n    say argv_count()\n    give back 0\n}\n",
    "argv.fk": "launch task argv_count() -> int {\n    give back process::args_count()\n}\n",
}


def compile_units(compiler: Path, source: Path, mode: str, extra: list[str]) -> tuple[str, str]:
    result = subprocess.run(
        [str(compiler), str(source), TARGET, "unwind", mode, f"std={ROOT / 'std'}", "units=on", *extra],
        capture_output=True, timeout=COMPILE_TIMEOUT_SECONDS, check=False)
    output = result.stdout.decode("utf-8", errors="replace").replace("\r\n", "\n")
    report, marker, module = output.partition("@@V4-MODULE\n")
    if result.returncode != 0 or not marker:
        raise AssertionError(f"{source.name} {extra} did not compile:\n{output[-2000:]}")
    return report, module


def is_private(entity: units.Entity) -> bool:
    words = entity.text.split("{", 1)[0].split()
    return "private" in words or "internal" in words


def code(part: str) -> list[str]:
    """The definitions and globals of one module's LLVM text, one line of
    text each, independent of how the compiler numbered private symbols.

    A private symbol (a string constant, a drop helper, a closure body) is
    named by what it holds, not by its number, so two references that trade
    places are a difference. Bodies can refer to each other in cycles, so the
    names are refined from the text without names until no more symbols split."""
    parsed = units.parse_module(part)
    entities = [entity for entity in parsed if entity.kind in ("define", "global")]
    # Named types are spelled out, so neither their numbers nor a change of
    # their fields can hide behind the renumbering of locals. An LLVM struct
    # cannot contain itself by value, so this ends.
    types = dict(line.text.split(" = type ", 1) for line in parsed if line.kind == "type")

    def spelled(match: re.Match) -> str:
        name = match.group(0)
        return LOCAL.sub(spelled, types[name]) if name in types else name

    private = {entity.name for entity in entities if is_private(entity)}
    texts = {}
    for entity in entities:
        locals_seen: dict[str, str] = {}

        def local(match: re.Match) -> str:
            name = match.group(0)
            if name in types:
                return spelled(match)
            key = name if name.startswith("%") else "%" + name
            return locals_seen.setdefault(key, f"%{len(locals_seen)}")

        text = LOCAL.sub(spelled, entity.text) if entity.kind == "global" else LOCAL.sub(local, entity.text)
        texts[entity.name] = METADATA_NUMBER.sub("!", text)
    labels = {name: "private" for name in private}
    split = 0
    while True:
        def symbol(match: re.Match) -> str:
            return "@<" + labels[match.group(0)] + ">" if match.group(0) in labels else match.group(0)

        named = {name: units.SYMBOL.sub(symbol, text) for name, text in texts.items()}
        labels = {name: hashlib.sha256(named[name].encode("utf-8")).hexdigest()[:16] for name in private}
        if len(set(labels.values())) <= split:
            return sorted(named.values())
        split = len(set(labels.values()))


def undeclared(part: str) -> set[str]:
    """The symbols a module's LLVM text uses without declaring them."""
    entities = units.parse_module(part)
    known = {entity.name for entity in entities if entity.name}
    return {name for entity in entities if entity.kind in ("define", "global") for name in entity.refs} - known


def skipped_sets(modules: list[units.Module]) -> list[set[int]]:
    """Every module (nothing changed), and every module but one, for each."""
    every = {module.index for module in modules}
    return [every, *(every - {module.index} for module in modules)]


def check_program(compiler: Path, source: Path, mode: str) -> tuple[int, int]:
    report, text = compile_units(compiler, source, mode, [])
    modules, edges, bodies = units.parse_units(report)
    assert len(modules) > 1, f"{source.name} is one module"
    facts = units.UNIT_FACTS.search(report).group(1)
    whole = units.Splitter(text, bodies, modules[0].index)
    compared = 0
    sets = skipped_sets(modules)
    for skipped in sets:
        extra = [f"reuse={module.spelling}" for module in modules if module.index in skipped] + [f"facts={facts}"]
        report, text = compile_units(compiler, source, mode, extra)
        _, new_edges, new_bodies = units.parse_units(report)
        reported = {int(module) for module in units.UNIT_SKIPPED.findall(report)}
        assert reported == skipped, f"{source.name}: asked to skip {skipped}, skipped {reported}"
        assert new_edges == edges, f"{source.name}: skipping {skipped} changed the module graph"
        assert units.UNIT_FACTS.search(report).group(1) == facts, f"{source.name}: facts were lost"
        part = units.Splitter(text, new_bodies, modules[0].index)
        for module in modules:
            if module.index in skipped:
                # Its cached object must still fit this program.
                problem = part.skipped_error(module.index, whole.part(module.index)[1], {})
                assert not problem, f"{source.name}: {module.path.name} does not fit: {problem}"
                continue
            missing = undeclared(part.part(module.index)[0])
            assert not missing, f"{source.name}: skipping {skipped} left {sorted(missing)} undeclared"
            expected, actual = code(whole.part(module.index)[0]), code(part.part(module.index)[0])
            if expected != actual:
                missing = [entity for entity in expected if entity not in actual][:1]
                added = [entity for entity in actual if entity not in expected][:1]
                raise AssertionError(f"{source.name}: skipping {skipped} changed {module.path.name}:\n"
                                     f"full build: {missing}\nskipping build: {added}")
            compared += 1
    return len(sets), compared


def check_comparison() -> None:
    """`code` ignores numbering and nothing else."""
    text = ('@.str.1 = private constant [2 x i8] c"a\\00"\n@.str.2 = private constant [2 x i8] c"b\\00"\n'
            "define void @show() {\nentry.3:\n  %v.4 = load i8, ptr @.str.1\n  %v.5 = load i8, ptr @.str.2\n"
            "  ret void\n}\n")
    moved = text.replace(".str.1", ".str.7").replace(".str.2", ".str.1").replace("%v.4", "%v.9")
    swapped = text.replace("ptr @.str.1", "ptr @.str.0").replace("ptr @.str.2", "ptr @.str.1").replace(
        "ptr @.str.0", "ptr @.str.2")
    assert code(moved) == code(text), "renumbered names were taken for a difference"
    assert code(swapped) != code(text), "two swapped constants were not noticed"
    typed = ("%A = type { i64, i64 }\n%B = type { [4 x i64], i64 }\ndefine void @field(ptr %p) {\n"
             "  %f = getelementptr %A, ptr %p, i32 0, i32 1\n  ret void\n}\n")
    renamed = typed.replace("%A", "%C").replace("%B", "%A").replace("%C", "%B")
    assert code(renamed) == code(typed), "renamed types were taken for a difference"
    assert code(typed.replace("getelementptr %A", "getelementptr %B")) != code(typed), "another type was not noticed"
    assert code(typed.replace("%A = type { i64,", "%A = type { i8,")) != code(typed), "a changed field was not noticed"


def check(compiler: Path) -> str:
    check_comparison()
    compiles = compared = 0
    with tempfile.TemporaryDirectory(prefix="freak-v4-skip-") as temporary:
        programs = [(V4 / "examples" / name, mode) for name, mode in MODULE_PROGRAMS]
        for name, mode in JOINED_PROGRAMS:
            joined = Path(temporary) / name
            text = (V4 / "examples" / name).read_text(encoding="utf-8")
            joined.write_text(JOIN_USE + text + JOIN_TASK, encoding="utf-8")
            programs.append((joined, mode))
        for name, text in PROCESS_MODULES.items():
            (Path(temporary) / name).write_text(text, encoding="utf-8")
        programs.append((Path(temporary) / "main.fk", "strict"))
        for source, mode in programs:
            sets, modules = check_program(compiler, source, mode)
            compiles += sets
            compared += modules
    return f"programs={len(programs)} skipping-compiles={compiles} modules={compared} code=identical"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path, required=True)
    print("V4 incremental skip:", check(parser.parse_args().compiler.resolve()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
