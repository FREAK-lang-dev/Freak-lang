"""Which compiler `freak build|run|check|test` uses when the command names none.

V4 is the default. It takes single files and projects whose hangar.toml, and
that of every package they use, says edition = "alternative-4". Everything else
keeps V3.5 and says why on stderr. FREAK_DEFAULT_COMPILER=v3.5 makes V3.5 the
default again, and --v4 and --v3.5 always win.

The V4 CLI route test runs verify() against a real V4 bundle on Linux and
macOS, tests/v3_v4_bootstrap_ci.py on Windows, and the release gate against
every release archive.
"""
from __future__ import annotations

import os
from pathlib import Path
import re
import subprocess

# Printed by the V4 launcher's check, never by V3.5.
V4_MARK = "FREAK V4:"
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


def own(path: Path) -> None:
    """A CI token makes Administrators the owner of what it creates on Windows,
    and Hangar writes a lock file only into a project the user owns."""
    if os.name == "nt":
        user = subprocess.check_output(["whoami"], text=True).strip()
        subprocess.run(["icacls", str(path), "/setowner", user, "/T", "/Q"], check=True, capture_output=True)


def write(root: Path, files: dict[str, str]) -> Path:
    for relative, body in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
    own(root)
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
    reads = flags("cli_v4_read_flags", "\n    -- With --graph-snapshot") - {"-", "--", "--v4"}
    assert takes - {"-"} == reads, (sorted(takes ^ reads),)


def verify(cli: Path, env: dict[str, str], work: Path) -> list[str]:
    flag_lists_agree(Path(__file__).resolve().parents[1])
    work.mkdir(parents=True)
    work = work.resolve()
    own(work)
    default = {**env, "NO_COLOR": "1"}
    default.pop("FREAK_DEFAULT_COMPILER", None)
    pinned = {**default, "FREAK_DEFAULT_COMPILER": "v3.5"}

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

    single = write(work / "single", {"both.fk": BOTH, "script.fk": V35_ONLY, "lend.fk": V4_ONLY,
                                     "sort.fk": BOTH})
    ready = project(work / "ready", READY)
    plain = project(work / "plain", "")
    ready_package = project(work / "ready-package", READY, READY)
    old_package = project(work / "old-package", READY, OLD)
    bare_package = project(work / "bare-package", READY, "")
    unmarked = 'this project\'s hangar.toml doesn\'t say edition = "alternative-4"'
    waiting = "the package ballast isn't ready for V4 yet"

    # Pinned to V3.5: V3.5 unless --v4 asks, whatever the edition, and no note.
    for folder, args in ((single, ("check", "both.fk")), (ready, ("check",)), (old_package, ("check",))):
        uses(folder, pinned, False, *args)
        uses(folder, pinned, False, *args, "--v3.5")
        uses(folder, pinned, True, *args, "--v4")
    uses(single, pinned, False, "run", "script.fk")

    # V4 is the default.
    uses(single, default, True, "check", "both.fk")
    out, _ = run(single, default, "run", "lend.fk", "-o", "lend" + SUFFIX, "--opt=1")
    assert out.split() == ["LEND_OK"], out
    uses(ready, default, True, "check")
    uses(ready_package, default, True, "check")
    uses(plain, default, False, "check", note=unmarked)
    uses(old_package, default, False, "check", note=waiting)
    uses(bare_package, default, False, "check", note=waiting)
    uses(work, default, False, "check", f"--manifest-path={old_package / 'hangar.toml'}", note=waiting)
    # The program's own output stays clean, and V3.5 really built it.
    out, err = run(old_package, default, "run")
    assert "CHOICE_OK" in out and NOTE in err, (out, err)
    # Either flag settles it; so does asking for a V3.5 backend or option.
    uses(plain, default, True, "check", "--v4")
    for args in (("--v3.5",), ("--c",), ("--llvm-text",), ("--strict-borrow",)):
        uses(plain, default, False, "check", *args)
    uses(single, default, False, "run", "script.fk", "--v3.5")
    # A program's arguments are its own.
    uses(single, pinned, False, "run", "both.fk", "--", "--v4")
    for command in ("build", "run", "check"):
        out, err = run(single, pinned, command, "both.fk", "--v4", "--v3.5", expect=1)
        assert "--v4 and --v3.5 name two compilers; pass one" in out + err, (out, err)

    # A flag may stand before the file, and a command both compilers refuse
    # stops before it writes a lock file.
    out, _ = run(single, default, "run", "--O1", "lend.fk", "-o", "lend" + SUFFIX)
    assert out.split() == ["LEND_OK"], out
    # Windows has a sort.exe of its own on PATH.
    for flags in (("--v4",), ("--v3.5",)):
        out, _ = run(single, default, "run", "sort.fk", *flags)
        assert "CHOICE_OK" in out, (flags, out)
    fresh = project(work / "fresh", READY)
    out, err = run(fresh, default, "build", "--opt=9", expect=1)
    assert "--opt must be exactly 0, 1, 2, or 3" in out + err, (out, err)
    assert sorted(path.name for path in fresh.iterdir()) == ["hangar.toml", "src", "tests"], list(fresh.iterdir())
    # V4 refuses --graph-snapshot on a check and V3.5 takes it: the project
    # must still be read as the flags say, frozen and against that snapshot.
    for folder in (plain, fresh):
        before = {path: path.read_bytes() for path in folder.rglob("*") if path.is_file()}
        run(folder, default, "check", "src/main.fk", "--graph-snapshot=" + str(work / "missing.lock"), "--frozen", expect=1)
        assert before == {path: path.read_bytes() for path in folder.rglob("*") if path.is_file()}, folder

    # A single file V4 refuses may be V3.5 source, so the refusal says how to
    # build it with V3.5. Whoever asked for V4 doesn't need telling.
    hint = "--v3.5 builds this file with V3.5"
    for flags, told in (((), True), (("--v4",), False)):
        out, err = run(single, default, "check", "script.fk", *flags, expect=1)
        assert (hint in err) == told and hint not in out, (flags, out, err)
    # Without Clang, V4 gives the same install help as V3.5.
    lost = {**default, "FREAK_CLANG": str(work / "no-clang")}
    out, err = run(single, lost, "run", "both.fk", expect=1)
    assert "FREAK_CLANG is set to" in out and "Install Clang:" in out and hint not in err, (out, err)

    # New projects are written for the compiler that will build them.
    for template in ("cli", "lib", "http"):
        for name, environment, flags in (("new", default, ()), ("asked", pinned, ("--v4",)),
                                         ("old", default, ("--v3.5",)), ("kept", pinned, ())):
            made = f"{name}-{template}"
            run(work, environment, "init", made, f"--template={template}", *flags)
            manifest = (work / made / "hangar.toml").read_text(encoding="utf-8")
            assert (READY in manifest) == (name in ("new", "asked")), (made, manifest)
        run(work / f"new-{template}", default, "test")
        run(work / f"old-{template}", default, "test")
        built = work / f"new-{template}" / ("examples/consumer" if template == "lib" else ".")
        own(built)  # the template's folders below the project are Administrators' too
        uses(built, default, True, "check")
    out, _ = run(work / "new-cli", default, "run", "--", "Ada")
    assert out.strip() == "Hello, Ada!", out
    out, _ = run(work / "new-lib" / "examples/consumer", default, "run")
    assert out.strip() == "Hello, consumer!", out
    for name, environment, ready_edition in (("hangar-new", default, True), ("hangar-old", pinned, False)):
        run(work, environment, "hangar", "init", name)
        assert ("alternative-4" in (work / name / "hangar.toml").read_text(encoding="utf-8")) == ready_edition
        out, _ = run(work / name, environment, "run")
        assert f"Hello from {name}!" in out, out
    # Source that was there first keeps the compiler it was written for.
    kept = write(work / "hangar-kept", {"src/main.fk": V35_ONLY})
    run(kept, default, "hangar", "init")
    out, err = run(kept, default, "run")
    assert "SCRIPT_OK" in out and NOTE + unmarked in err, (out, err)

    # freak test: the same rule, once for the whole project. Each fixture's
    # test passes with one compiler and is refused by the other.
    for folder, environment, flags, passes, note in (
            (ready, default, (), True, ""), (ready, default, ("--v3.5",), False, ""),
            (ready, default, ("--c",), False, ""), (ready, default, ("--backend=llvm",), False, ""),
            (ready, pinned, (), False, ""), (ready, pinned, ("--v4",), True, ""),
            (old_package, default, (), True, waiting), (old_package, default, ("--v4",), False, "")):
        out, err = run(folder, environment, "test", *flags, expect=0 if passes else 1)
        assert (f"{NOTE}{note}." in err) if note else NOTE not in out + err, (flags, out, err)
    out, err = run(ready, default, "test", "--v3.5", "--v4", expect=1)
    assert "--v4 and --v3.5 name two compilers; pass one" in out + err, (out, err)
    return ["no compiler named: single files and alternative-4 projects build with V4, everything else keeps "
            "V3.5 and says why on stderr; --v4, --v3.5 and FREAK_DEFAULT_COMPILER win; new projects are V4's"]


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    arguments = parser.parse_args()
    print("\n".join(verify(arguments.cli.resolve(), dict(os.environ), arguments.work)))
