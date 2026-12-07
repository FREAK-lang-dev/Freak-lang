#!/usr/bin/env python3
"""Check V3.5 debug definition order, sidecar parity, and executable behavior."""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import tempfile
from pathlib import Path


SOURCE = """\
extern task freak_int_add_checked(a: int, b: int) -> int
task answer(x: int) -> int {
    pilot shifted = x + 1
    give back freak_int_add_checked(shifted, 1)
}
task main() {
    say answer(40)
}
"""
DEFINITION = re.compile(rb"^!(\d+) = (.*)$", re.MULTILINE)


def build(compiler: Path, source: Path, opt: str, *, text: bool, dwarf: bool) -> bytes:
    binary = source.with_suffix(".exe" if os.name == "nt" else "")
    sidecar = Path(f"{source}.ll")
    binary.unlink(missing_ok=True)
    sidecar.unlink(missing_ok=True)
    env = dict(os.environ, FREAK_IRBUILDER_TRACE="1", FREAK_IRBUILDER_SHADOW="1", NO_COLOR="1")
    env.pop("FREAK_IRBUILDER", None)
    flags = ["--llvm-text"] if text else []
    done = subprocess.run(
        [str(compiler), "build", str(source), f"--O{opt}", *flags],
        cwd=source.parent, env=env, capture_output=True, timeout=180, check=False,
    )
    log = done.stdout + done.stderr
    assert done.returncode == 0 and binary.is_file() and sidecar.is_file(), log
    routes = (b"text (--llvm-text)", b"text (IRBuilder not linked)") if text else (b"irbuilder",)
    trace = re.search(rb"^[ \t]*irbuilder: (.*)$", log, re.MULTILINE)
    assert trace and trace[1].rstrip() in routes, log

    run = subprocess.run([str(binary)], cwd=source.parent, capture_output=True, timeout=20, check=False)
    assert (run.returncode, run.stdout.splitlines(), run.stderr) == (0, [b"42"], b""), run

    if dwarf:
        decoded = subprocess.check_output(["readelf", "--debug-dump=decodedline", str(binary)])
        lines = set(re.findall(rb"^metadata_probe\.fk\s+(\d+)\s+0x", decoded, re.MULTILINE))
        # The return and print call remain in both unoptimized and optimized output.
        assert {b"4", b"7"} <= lines, f"missing debugger locations: {lines}"

    return sidecar.read_bytes()


def check_definitions(ir: bytes) -> None:
    definitions = DEFINITION.findall(ir)
    assert len(definitions) >= 6, "incomplete debug definitions"
    assert [int(identifier) for identifier, _ in definitions] == list(range(len(definitions)))
    assert b'!DIFile(filename: "metadata_probe.fk",' in definitions[0][1]
    assert b"distinct !DICompileUnit(" in definitions[1][1]
    assert re.search(rb"^!llvm\.dbg\.cu = !\{!1\}\r?$", ir, re.MULTILINE)
    assert definitions[-2][1].rstrip() == b'!{i32 7, !"Dwarf Version", i32 4}'
    assert definitions[-1][1].rstrip() == b'!{i32 2, !"Debug Info Version", i32 3}'
    flags = b"!llvm.module.flags = !{!%s, !%s}" % (definitions[-2][0], definitions[-1][0])
    assert flags in ir.splitlines()

    answer_scopes = [identifier for identifier, payload in definitions
                     if re.match(rb'distinct !DISubprogram\(name: "(?:pkg_[0-9a-f]+_)?answer",', payload)
                     and b", line: 2," in payload]
    main_scopes = [identifier for identifier, payload in definitions
                   if payload.startswith(b'distinct !DISubprogram(name: "main",') and b", line: 6," in payload]
    assert len(answer_scopes) == len(main_scopes) == 1, (answer_scopes, main_scopes)
    for line, scope in ((3, answer_scopes[0]), (4, answer_scopes[0]), (7, main_scopes[0])):
        location = b"!DILocation(line: %d, column: 1, scope: !%s)" % (line, scope)
        matches = [identifier for identifier, payload in definitions if payload.rstrip() == location]
        assert matches and any(re.search(rb", !dbg !" + identifier + rb"\r?$", ir, re.MULTILINE)
                               for identifier in matches), (line, scope)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("freak", type=Path)
    parser.add_argument("--baseline", type=Path, help="compare every byte against an unchanged compiler")
    parser.add_argument("--require-irbuilder", action="store_true", help="also require native IRBuilder")
    parser.add_argument("--check-dwarf", action="store_true", help="require decoded line tables via readelf")
    parser.add_argument("--opt", choices=("0", "2", "3"), action="append", default=[])
    args = parser.parse_args()
    compiler = args.freak.resolve(strict=True)
    baseline = args.baseline.resolve(strict=True) if args.baseline else None
    with tempfile.TemporaryDirectory(prefix="freak-llvm-debug-") as temporary:
        source = Path(temporary).resolve() / "metadata_probe.fk"
        source.write_text(SOURCE, encoding="utf-8", newline="\n")
        for opt in args.opt or ["0"]:
            ir = build(compiler, source, opt, text=True, dwarf=args.check_dwarf)
            check_definitions(ir)
            if baseline:
                assert ir == build(baseline, source, opt, text=True, dwarf=args.check_dwarf)
            if args.require_irbuilder:
                shadow = build(compiler, source, opt, text=False, dwarf=args.check_dwarf)
                assert shadow == ir, "IRBuilder shadow changed the textual debug definitions"
            else:
                assert ir == build(compiler, source, opt, text=True, dwarf=False), "nondeterministic LLVM IR"
            print(f"V3.5 LLVM debugger metadata O{opt}: OK")


if __name__ == "__main__":
    main()
