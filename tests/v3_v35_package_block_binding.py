#!/usr/bin/env python3
"""Exercise V3.5 package binding with nested scopes and long statement lists.

Pass the staged public CLI, with its normal runtime/standard-library setup.
The large checks deliberately assert behavior rather than elapsed time.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from v3_v35_package_binding import write_project


def block_program(groups: int, *, nested: bool) -> str:
    """Give the same ordered shape/local work a flat or grouped scope layout."""
    lines = ["shape Cell { label: word, score: int }", "", "task main() {"]
    lines.append("    pilot mut total: int = 0")
    for i in range(groups):
        if nested and i % 16 == 0:
            lines.extend(["    if true {", "        if true {"])
        indent = "            " if nested else "    "
        lines.extend(
            indent + line for line in (
                f'pilot owner_{i} = Cell {{ label: "ready", score: {i} }}',
                f"pilot moved_{i} = owner_{i}",
                f"total += moved_{i}.score",
            )
        )
        if nested and ((i + 1) % 16 == 0 or i + 1 == groups):
            lines.extend(["        }", "    }"])
    lines.extend(["    say total", "}"])
    return "\n".join(lines) + "\n"


SCOPES = """use numbers::{read as measure}
task empty() { }
task main() {
    pilot mut ordered: int = 1
    { ; ;
        pilot measure: int = 2
        { ordered = ordered * 10 + measure; }
        ordered = ordered * 10 + measure
    }
    if false { } else { ordered = ordered * 10 + measure() }
    empty()
    { }
    say ordered
}
"""


def run(command: list[str], cwd: Path, *, trace: bool = False) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "NO_COLOR": "1"}
    if trace:
        env["FREAK_IRBUILDER_TRACE"] = "1"
    return subprocess.run(
        command, cwd=cwd, env=env, capture_output=True,
        encoding="utf-8", errors="replace", timeout=180, check=False,
    )


def require_ok(result: subprocess.CompletedProcess[str]) -> None:
    assert result.returncode == 0, (result.args, result.stdout, result.stderr)


def build_and_run(compiler: str, root: Path, source: str, backend: str, expected: str) -> None:
    suffix = ".exe" if sys.platform == "win32" else ""
    output = root / ("probe-" + backend + suffix)
    output.unlink(missing_ok=True)
    flags = [] if backend == "irbuilder" else ["--" + backend]
    built = run([compiler, "build", source, *flags, "--O0", "--output=" + str(output)],
                root, trace=backend == "irbuilder")
    require_ok(built)
    if backend == "irbuilder":
        assert "irbuilder: irbuilder" in built.stdout + built.stderr, built
    assert output.is_file(), f"missing {backend} executable"
    executed = run([str(output)], root)
    require_ok(executed)
    assert executed.stdout == expected and not executed.stderr, executed


def check_rejected(compiler: str, root: Path, source: str, message: str, span: str) -> None:
    result = run([compiler, "check", source], root)
    diagnostics = result.stdout + result.stderr
    assert result.returncode != 0 and message in diagnostics and span in diagnostics, diagnostics


def check_project(compiler: str, root: Path, backends: tuple[str, ...]) -> None:
    write_project(root / "numbers", "numbers", {"src/number.fk": (
        "task private_number() -> int { give back 7 }\n"
        "task read() -> int { give back private_number() }\n"
    )}, modules={"number": "src/number.fk"}, exports={"read": "number::read"})
    app = root / "consumer"
    entry = "src/main.fk"
    write_project(app, "consumer", {entry: SCOPES}, entry=entry,
                  dependencies={"numbers": "../numbers"})
    require_ok(run([compiler, "check", entry], app))
    for backend in backends:
        build_and_run(compiler, app, entry, backend, "1227\n")
    (app / entry).write_text(
        SCOPES.replace("ordered = ordered * 10 + measure;", "say measure();"), encoding="utf-8",
    )
    check_rejected(compiler, app, entry, "unknown callable 'measure': local value shadows this name", "main.fk:7:15")
    (app / entry).write_text(
        "use numbers as dep\ntask main() {\n    { say dep::private_number() }\n}\n", encoding="utf-8",
    )
    check_rejected(compiler, app, entry, "missing or unimported public export", "main.fk:3:11")
    (app / entry).write_text("task main() {\n    if true {\n        say 1\n", encoding="utf-8")
    check_rejected(compiler, app, entry, "missing '}'", "main.fk:2:13")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    parser.add_argument("--size", type=int, action="append", help="group count (repeatable)")
    parser.add_argument("--backend", choices=("c", "llvm-text", "irbuilder"), action="append")
    parser.add_argument("--checks-only", action="store_true", help="skip native linking and run checks")
    args = parser.parse_args()
    compiler = str(args.compiler.resolve(strict=True))
    backends = tuple(args.backend or ("c", "llvm-text"))
    sizes = args.size or [0, 128, 512, 1024, 2048]
    if any(n < 0 for n in sizes):
        parser.error("--size must be nonnegative")
    with tempfile.TemporaryDirectory(prefix="freak-v35-package-block-") as work:
        root = Path(work)
        for nested in (False, True):
            for groups in sizes:
                program = root / ("nested.fk" if nested else "flat.fk")
                program.write_text(block_program(groups, nested=nested), encoding="utf-8")
                require_ok(run([compiler, "check", program.name], root))
                if not args.checks_only and groups == 128:
                    expected = f"{groups * (groups - 1) // 2}\n"
                    for backend in backends:
                        build_and_run(compiler, root, program.name, backend, expected)
        check_project(compiler, root, () if args.checks_only else backends)
    print("V3.5 flat/nested package block binding: PASS")


if __name__ == "__main__":
    main()
