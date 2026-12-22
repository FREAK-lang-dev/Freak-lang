#!/usr/bin/env python3
"""A compile that skips unchanged modules emits the same code as a full one.

`build_v4.py --incremental` tells the V4 compiler which modules it already has
objects for (`reuse=<path>`), and the compiler then neither lowers, borrow
checks nor emits their bodies. For each program and each skipped set, the LLVM
text of every module that was NOT skipped must be the text a compile of the
whole program gives it: same definitions, constants and globals. Only the
numbers the compiler puts in local and private names may move, so both sides
are renumbered by first use inside each entity before they are compared.

    python3 tests/v4_incremental_skip.py --compiler path/to/freak_v4_compiler
"""
from __future__ import annotations

import argparse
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

NUMBERED = re.compile(r'(?:[%@]"?|\b)[A-Za-z$_.]*(?:[A-Za-z]\.?|\.)[0-9]+(?:\.[A-Za-z0-9_]+)*')


def compile_units(compiler: Path, source: Path, mode: str, extra: list[str]) -> tuple[str, str]:
    result = subprocess.run(
        [str(compiler), str(source), TARGET, "unwind", mode, f"std={ROOT / 'std'}", "units=on", *extra],
        capture_output=True, timeout=COMPILE_TIMEOUT_SECONDS, check=False)
    output = result.stdout.decode("utf-8", errors="replace").replace("\r\n", "\n")
    report, marker, module = output.partition("@@V4-MODULE\n")
    if result.returncode != 0 or not marker:
        raise AssertionError(f"{source.name} {extra} did not compile:\n{output[-2000:]}")
    return report, module


def renumbered(text: str) -> str:
    names: dict[str, str] = {}
    return NUMBERED.sub(lambda match: names.setdefault(match.group(0), f"#{len(names)}"), text)


def code(part: str) -> list[str]:
    """The definitions and globals of one module's LLVM text."""
    found = []
    for entity in units.parse_module(part):
        if entity.kind == "define":
            found.append(renumbered(entity.text))
        elif entity.kind == "global":
            found.append(entity.text.split("=", 1)[1])
    return sorted(found)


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
        extra = [f"reuse={module.path}" for module in modules if module.index in skipped] + [f"facts={facts}"]
        report, text = compile_units(compiler, source, mode, extra)
        _, new_edges, new_bodies = units.parse_units(report)
        assert new_edges == edges, f"{source.name}: skipping {skipped} changed the module graph"
        assert units.UNIT_FACTS.search(report).group(1) == facts, f"{source.name}: facts were lost"
        part = units.Splitter(text, new_bodies, modules[0].index)
        for module in modules:
            if module.index in skipped:
                # Its cached object must still fit this program.
                problem = part.skipped_error(module.index, whole.part(module.index)[1], {})
                assert not problem, f"{source.name}: {module.path.name} does not fit: {problem}"
                continue
            expected, actual = code(whole.part(module.index)[0]), code(part.part(module.index)[0])
            if expected != actual:
                missing = [entity for entity in expected if entity not in actual][:1]
                added = [entity for entity in actual if entity not in expected][:1]
                raise AssertionError(f"{source.name}: skipping {skipped} changed {module.path.name}:\n"
                                     f"full build: {missing}\nskipping build: {added}")
            compared += 1
    return len(sets), compared


def check(compiler: Path) -> str:
    compiles = compared = 0
    with tempfile.TemporaryDirectory(prefix="freak-v4-skip-") as temporary:
        programs = [(V4 / "examples" / name, mode) for name, mode in MODULE_PROGRAMS]
        for name, mode in JOINED_PROGRAMS:
            joined = Path(temporary) / name
            text = (V4 / "examples" / name).read_text(encoding="utf-8")
            joined.write_text(JOIN_USE + text + JOIN_TASK, encoding="utf-8")
            programs.append((joined, mode))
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
