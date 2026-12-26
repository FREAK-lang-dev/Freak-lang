"""Which compiler `freak build|run|check|test` uses when the command names none.

V3.5 is the default today. FREAK_DEFAULT_COMPILER=v4 plays the day V4 is:
then V4 takes single files and projects whose hangar.toml, and that of every
package they use, says edition = "alternative-4". Everything else keeps V3.5
and says why on stderr. --v4 and --v3.5 always win.

tests/v4_cli_route.py runs verify() against a real V4 bundle.
"""
from __future__ import annotations

import os
from pathlib import Path
import re
import subprocess

# Printed by the V4 launcher's check, never by V3.5.
V4_MARK = "FREAK V4 preview:"
NOTE = "note: using V3.5: "
SUFFIX = ".exe" if os.name == "nt" else ""

# Both compilers take this program; each language takes one of the others.
BOTH = 'task main() {\n    say "CHOICE_OK"\n}\n'
V35_ONLY = 'say "SCRIPT_OK"\n'
V4_ONLY = """task total(lend scores: List<int>) -> int {
    give back scores.length()
}

task main() {
    pilot scores = [1, 2]
    if total(lend scores) == 2 { say "LEND_OK" }
}
"""

LIBRARY = '[project]\nname = "ballast"\nversion = "0.1.0"\nkind = "lib"\n%s\n[modules]\ncore = "src/lib.fk"\n\n[exports]\nweight = "core::weight"\n'
PROJECT = '[project]\nname = "carrier"\nversion = "0.1.0"\nkind = "app"\nentry = "src/main.fk"\n%s\n[tests]\nunit = "tests/unit.fk"\n%s'
READY = 'edition = "alternative-4"\n'
OLD = 'edition = "alternative-3"\n'


def write(root: Path, files: dict[str, str]) -> Path:
    for relative, body in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
    return root


def project(root: Path, edition: str, package: str | None = None) -> Path:
    # The project's test passes with one compiler only, so its result names it.
    files = {"src/main.fk": BOTH, "tests/unit.fk": V4_ONLY if edition == READY and package in (None, READY) else V35_ONLY}
    dependency = ""
    if package is not None:
        dependency = '\n[dependencies]\nballast = { path = "../%s-ballast" }\n' % root.name
        write(root.parent / f"{root.name}-ballast",
              {"hangar.toml": LIBRARY % package, "src/lib.fk": "launch task weight() -> int {\n    give back 7\n}\n"})
        # V3.5 has no launch on tasks a package keeps for V3.5 projects.
        if package != READY:
            write(root.parent / f"{root.name}-ballast", {"src/lib.fk": "task weight() -> int {\n    give back 7\n}\n"})
        files["src/main.fk"] = 'use ballast::{weight}\n\ntask main() {\n    if weight() == 7 { say "CHOICE_OK" }\n}\n'
    return write(root, {**files, "hangar.toml": PROJECT % (edition, dependency)})


def flag_lists_agree(repo: Path) -> None:
    """cli_v4_takes_flag names exactly the flags cli_v4_route reads."""
    text = (repo / "src/cli/v4_forward.fk").read_text(encoding="utf-8")

    def flags(task: str, until: str) -> set[str]:
        start = text.index(f"task {task}(")
        body = text[start:text.index(until, start)]
        return set(re.findall(r'flag(?: == |\.starts_with\()"([-+][^"]+)"', body))

    takes = flags("cli_v4_takes_flag", "\n}\n")
    reads = flags("cli_v4_route", "\n    -- With --graph-snapshot") - {"-", "--", "--v4"}
    assert takes - {"-"} == reads, (sorted(takes ^ reads),)


def verify(cli: Path, env: dict[str, str], work: Path) -> list[str]:
    flag_lists_agree(Path(__file__).resolve().parents[1])
    work.mkdir(parents=True)
    work = work.resolve()
    today = {**env, "NO_COLOR": "1"}
    today.pop("FREAK_DEFAULT_COMPILER", None)
    switched = {**today, "FREAK_DEFAULT_COMPILER": "v4"}

    def run(cwd: Path, environment: dict[str, str], *args: str, expect: int = 0) -> tuple[str, str]:
        done = subprocess.run([str(cli), *args], cwd=cwd, env=environment, stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
        assert done.returncode == expect, (args, done.returncode, done.stdout[-3000:], done.stderr[-3000:])
        return done.stdout, done.stderr

    def uses(cwd: Path, environment: dict[str, str], v4: bool, *args: str, note: str = "") -> None:
        out, err = run(cwd, environment, *args)
        assert (V4_MARK in out + err) == v4, (args, cwd.name, out[-2000:], err[-2000:])
        if note:
            assert f"{NOTE}{note}. --v4 uses V4 anyway, --v3.5 hides this note." in err and NOTE not in out, (args, out, err)
        else:
            assert NOTE not in out + err, (args, out, err)

    single = write(work / "single", {"both.fk": BOTH, "script.fk": V35_ONLY, "lend.fk": V4_ONLY})
    ready = project(work / "ready", READY)
    plain = project(work / "plain", "")
    ready_package = project(work / "ready-package", READY, READY)
    old_package = project(work / "old-package", READY, OLD)
    bare_package = project(work / "bare-package", READY, "")
    unmarked = 'this project\'s hangar.toml doesn\'t say edition = "alternative-4"'
    waiting = "the package ballast isn't ready for V4 yet"

    # Today: V3.5 unless --v4 asks, whatever the edition, and no note.
    for folder, args in ((single, ("check", "both.fk")), (ready, ("check",)), (old_package, ("check",))):
        uses(folder, today, False, *args)
        uses(folder, today, False, *args, "--v3.5")
        uses(folder, today, True, *args, "--v4")
    uses(single, today, False, "run", "script.fk")

    # The day V4 is the default.
    uses(single, switched, True, "check", "both.fk")
    out, _ = run(single, switched, "run", "lend.fk", "-o", "lend" + SUFFIX, "--opt=1")
    assert out.split() == ["LEND_OK"], out
    uses(ready, switched, True, "check")
    uses(ready_package, switched, True, "check")
    uses(plain, switched, False, "check", note=unmarked)
    uses(old_package, switched, False, "check", note=waiting)
    uses(bare_package, switched, False, "check", note=waiting)
    uses(work, switched, False, "check", f"--manifest-path={old_package / 'hangar.toml'}", note=waiting)
    # The program's own output stays clean, and V3.5 really built it.
    out, err = run(old_package, switched, "run")
    assert "CHOICE_OK" in out and NOTE in err, (out, err)
    # Either flag settles it; so does asking for a V3.5 backend or option.
    uses(plain, switched, True, "check", "--v4")
    for args in (("--v3.5",), ("--c",), ("--llvm-text",), ("--strict-borrow",)):
        uses(plain, switched, False, "check", *args)
    uses(single, switched, False, "run", "script.fk", "--v3.5")
    # A program's arguments are its own.
    uses(single, today, False, "run", "both.fk", "--", "--v4")
    for command in ("build", "run", "check"):
        out, err = run(single, today, command, "both.fk", "--v4", "--v3.5", expect=1)
        assert "--v4 and --v3.5 name two compilers; pass one" in out + err, (out, err)

    # freak test: the same rule, once for the whole project. Each fixture's
    # test passes with one compiler and is refused by the other.
    for folder, environment, flags, passes, note in (
            (ready, switched, (), True, ""), (ready, switched, ("--v3.5",), False, ""),
            (ready, switched, ("--c",), False, ""), (ready, switched, ("--backend=llvm",), False, ""),
            (ready, today, (), False, ""), (ready, today, ("--v4",), True, ""),
            (old_package, switched, (), True, waiting), (old_package, switched, ("--v4",), False, "")):
        out, err = run(folder, environment, "test", *flags, expect=0 if passes else 1)
        assert (f"{NOTE}{note}." in err) if note else NOTE not in out + err, (flags, out, err)
    out, err = run(ready, switched, "test", "--v3.5", "--v4", expect=1)
    assert "--v4 and --v3.5 name two compilers; pass one" in out + err, (out, err)
    return ["no compiler named: V3.5 today; with V4 as the default, single files and alternative-4 projects "
            "build with V4, everything else keeps V3.5 and says why on stderr; --v4 and --v3.5 always win"]


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    arguments = parser.parse_args()
    print("\n".join(verify(arguments.cli.resolve(), dict(os.environ), arguments.work)))
