#!/usr/bin/env python3
"""Build and run every snippet of docs/v4-migration.md.

The migration guide shows V3.5 programs next to their V4 versions. Each
fenced snippet is preceded by a check comment that says what the V4
compiler does with it, and what V3.5 does, so the guide cannot drift from
the compilers it describes:

    <!-- check: {"v4": {"stdout": ["7", "8"]}, "v35": {"stdout": ["8", "8"]}} -->
    ```fk
    task main() { ... }
    ```

An expectation is an object with any of these keys:

* ``stdout``: the exact lines the program prints (trailing newline ignored).
* ``refuses``: the build must fail, and its output must contain every one
  of these texts (V4 diagnostics are matched by their message text).
* ``exit``: the program's exit status (default 0).
* ``stderr``: texts the program's stderr must contain. Without it, stderr
  must be empty.
* ``flags``: V4: ``--bootstrap-root`` or ``--script-root`` (root modes, as
  ``build_v4.py`` takes them). V3.5: extra ``freak build`` flags such as
  ``--strict-borrow``.
* ``backends`` (V3.5 only): ``["llvm", "c"]`` by default; both must agree.

A check may hold several expectations for one compiler as a list (for
example the default build and ``--bootstrap-root``).

Programs that span files use groups. A fence whose check names a ``group``
(a name or a list of names) and a ``file`` is written to that path in each
group's directory; a ``check-group`` comment, which needs no fence, gives a
group its entry file and its expectations:

    <!-- check: {"group": ["before", "after"], "file": "src/main.fk"} -->
    <!-- check-group: {"group": "after", "entry": "src/main.fk", "v4": {...}} -->

Every ``fk`` / ``freak`` fence must have a check. A fence that is not a whole
program says so with ``{"skip": "why"}``.

V4 checks always run. V3.5 checks run only with ``--v35 PATH``, the
``freak`` CLI to check against (the guide records which build it used);
CI runs the V4 side.

Usage (from the repository root):

    python -u tests/v4_migration_guide.py                  # builds V4 first
    python -u tests/v4_migration_guide.py --v35 build/freak
    python -u tests/v4_migration_guide.py --case eventually --verbose
    python -u tests/v4_migration_guide.py --list

FREAK_V4_COMPILER or --compiler selects a prebuilt V4 compiler, as for
build_v4.py.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import contextlib
import dataclasses
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
GUIDE = ROOT / "docs" / "v4-migration.md"
TOOLS = ROOT / "src" / "compiler" / "v4" / "tools"
WORK_ROOT = ROOT / "build" / "v4_migration_guide"

CHECK_RE = re.compile(r"^<!-- (check|check-group): (\{.*\}) -->$")
FENCE_RE = re.compile(r"^```(\S*)\s*$")
# Fence languages that hold FREAK source; each needs a check.
FREAK_LANGS = ("fk", "freak")
EXPECTATION_KEYS = {"stdout", "refuses", "exit", "stderr", "flags", "backends"}
V4_ROOT_FLAGS = {"--bootstrap-root": "bootstrap", "--script-root": "script"}
V35_BACKENDS = ("llvm", "c")
# A snippet that runs longer than this is broken, not slow.
RUN_TIMEOUT_SECONDS = 60
ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


class GuideError(ValueError):
    """The guide's check comments are malformed."""


@dataclasses.dataclass
class Case:
    name: str
    line: int
    entry: str
    files: dict[str, str]
    v4: list[dict]
    v35: list[dict]


def _expectations(value, where: str) -> list[dict]:
    if value is None:
        return []
    items = value if isinstance(value, list) else [value]
    for item in items:
        if not isinstance(item, dict) or not item:
            raise GuideError(f"{where}: an expectation must be a non-empty object")
        unknown = set(item) - EXPECTATION_KEYS
        if unknown:
            raise GuideError(f"{where}: unknown expectation keys {sorted(unknown)}")
        if "stdout" in item and "refuses" in item:
            raise GuideError(f"{where}: an expectation cannot both print and refuse")
        if "stdout" not in item and "refuses" not in item and "exit" not in item:
            raise GuideError(f"{where}: an expectation needs stdout, refuses or exit")
    return items


def parse_guide(text: str) -> list[Case]:
    """Every case of the guide, in order."""
    lines = text.splitlines()
    cases: list[Case] = []
    groups: dict[str, dict[str, str]] = {}
    group_cases: list[tuple[int, dict]] = []
    pending: tuple[int, dict] | None = None
    names: set[str] = set()
    idx = 0
    while idx < len(lines):
        line = lines[idx]
        match = CHECK_RE.match(line)
        if match:
            kind, payload = match.groups()
            try:
                spec = json.loads(payload)
            except json.JSONDecodeError as exc:
                raise GuideError(f"line {idx + 1}: check comment is not JSON: {exc}") from exc
            if kind == "check-group":
                group_cases.append((idx + 1, spec))
            else:
                if pending is not None:
                    raise GuideError(f"line {pending[0]}: check comment without a fence")
                pending = (idx + 1, spec)
            idx += 1
            continue
        fence = FENCE_RE.match(line)
        if fence and fence.group(1):
            lang = fence.group(1)
            start = idx + 1
            end = start
            while end < len(lines) and not lines[end].startswith("```"):
                end += 1
            if end >= len(lines):
                raise GuideError(f"line {idx + 1}: unclosed fence")
            body = "\n".join(lines[start:end]) + "\n"
            if pending is None:
                if lang in FREAK_LANGS:
                    raise GuideError(f"line {idx + 1}: ```{lang} snippet has no check comment")
            else:
                check_line, spec = pending
                pending = None
                if "skip" not in spec:
                    if "group" in spec:
                        if "file" not in spec:
                            raise GuideError(f"line {check_line}: a group member needs a file")
                        members = spec["group"] if isinstance(spec["group"], list) else [spec["group"]]
                        for member in members:
                            groups.setdefault(member, {})[spec["file"]] = body
                    else:
                        name = spec.get("name") or f"line{idx + 1}"
                        if name in names:
                            raise GuideError(f"line {check_line}: duplicate case name {name}")
                        names.add(name)
                        v4 = _expectations(spec.get("v4"), f"line {check_line}")
                        v35 = _expectations(spec.get("v35"), f"line {check_line}")
                        if not v4 and not v35:
                            raise GuideError(f"line {check_line}: a check needs v4 or v35 expectations")
                        cases.append(Case(name, idx + 1, "main.fk", {"main.fk": body}, v4, v35))
            idx = end + 1
            continue
        if pending is not None and line.strip():
            raise GuideError(f"line {pending[0]}: check comment must sit right before its fence")
        idx += 1
    if pending is not None:
        raise GuideError(f"line {pending[0]}: check comment without a fence")
    for check_line, spec in group_cases:
        group = spec.get("group")
        if group not in groups:
            raise GuideError(f"line {check_line}: group {group!r} has no files")
        entry = spec.get("entry")
        if entry not in groups[group]:
            raise GuideError(f"line {check_line}: group {group!r} has no entry {entry!r}")
        if group in names:
            raise GuideError(f"line {check_line}: duplicate case name {group}")
        names.add(group)
        v4 = _expectations(spec.get("v4"), f"line {check_line}")
        v35 = _expectations(spec.get("v35"), f"line {check_line}")
        if not v4 and not v35:
            raise GuideError(f"line {check_line}: a check needs v4 or v35 expectations")
        cases.append(Case(group, check_line, entry, dict(groups[group]), v4, v35))
    return cases


def judge(expect: dict, built: bool, build_output: str, code: int | None,
          stdout: str, stderr: str) -> str | None:
    """None when the result matches the expectation, else what differed."""
    if "refuses" in expect:
        if built:
            return f"expected a refusal, but it built (stdout={stdout!r})"
        missing = [text for text in expect["refuses"] if text not in build_output]
        if missing:
            return f"refusal does not mention {missing!r}:\n{build_output.strip()}"
        return None
    if not built:
        return f"expected a program, but the build failed:\n{build_output.strip()}"
    want_exit = expect.get("exit", 0)
    if code != want_exit:
        return f"exit {code}, expected {want_exit} (stdout={stdout!r} stderr={stderr!r})"
    if "stdout" in expect and stdout.rstrip("\n").split("\n") != (expect["stdout"] or [""]):
        return f"stdout {stdout.rstrip(chr(10)).split(chr(10))!r}, expected {expect['stdout']!r}"
    if "stderr" in expect:
        missing = [text for text in expect["stderr"] if text not in stderr]
        if missing:
            return f"stderr {stderr!r} does not contain {missing!r}"
    elif stderr:
        return f"unexpected stderr {stderr!r}"
    return None


def write_case(case: Case, work: Path) -> Path:
    if work.exists():
        shutil.rmtree(work)
    for name, body in case.files.items():
        path = work / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
    return work / case.entry


def run_program(exe: Path, cwd: Path) -> tuple[int, str, str]:
    ran = subprocess.run([str(exe)], cwd=cwd, capture_output=True, text=True,
                         encoding="utf-8", errors="replace", timeout=RUN_TIMEOUT_SECONDS)
    return ran.returncode, ran.stdout, ran.stderr


class V4:
    def __init__(self, compiler: Path, clang: str):
        sys.path.insert(0, str(TOOLS))
        import build_v4
        self.build_v4 = build_v4
        self.compiler = compiler
        self.clang = clang
        self.target = build_v4.host_target()

    def check(self, case: Case, expect: dict, work: Path) -> str | None:
        flags = expect.get("flags", [])
        unknown = [flag for flag in flags if flag not in V4_ROOT_FLAGS]
        if unknown:
            return f"unknown V4 flags {unknown!r}"
        root_mode = V4_ROOT_FLAGS[flags[0]] if flags else "strict"
        entry = write_case(case, work)
        exe = work / "program.v4"
        try:
            module = self.build_v4.emit_module(self.compiler, entry, self.target, root_mode=root_mode)
        except RuntimeError as exc:
            return judge(expect, False, str(exc), None, "", "")
        with tempfile.TemporaryDirectory(prefix="freak-guide-link-") as temporary:
            llvm_path = Path(temporary) / "module.ll"
            llvm_path.write_text(module, encoding="utf-8")
            linked = subprocess.run(
                self.build_v4.cached_native_link_command(self.clang, llvm_path, exe),
                capture_output=True, text=True, encoding="utf-8", errors="replace")
        if linked.returncode != 0:
            return judge(expect, False, "native link failed: " + linked.stdout + linked.stderr, None, "", "")
        code, out, err = run_program(exe, entry.parent)
        return judge(expect, True, "", code, out, err)


class V35:
    def __init__(self, freak: Path):
        self.freak = freak

    def check(self, case: Case, expect: dict, work: Path) -> str | None:
        problems = []
        for backend in expect.get("backends", list(V35_BACKENDS)):
            if backend not in V35_BACKENDS:
                return f"unknown V3.5 backend {backend!r}"
            entry = write_case(case, work / backend)
            exe = entry.with_suffix("")
            command = [str(self.freak), "build", entry.name, *expect.get("flags", [])]
            if backend == "c":
                command.append("--c")
            env = dict(os.environ, NO_COLOR="1")
            built = subprocess.run(command, cwd=entry.parent, capture_output=True, text=True,
                                   encoding="utf-8", errors="replace", env=env)
            output = ANSI_RE.sub("", built.stdout + built.stderr)
            ok = built.returncode == 0 and exe.is_file()
            if ok:
                code, out, err = run_program(exe, entry.parent)
                problem = judge(expect, True, output, code, out, err)
            else:
                problem = judge(expect, False, output, None, "", "")
            if problem:
                problems.append(f"[{backend}] {problem}")
        return "\n".join(problems) or None


def run_case(case: Case, v4: V4, v35: V35 | None, work_root: Path) -> list[str]:
    failures = []
    for number, expect in enumerate(case.v4):
        label = f"v4#{number}" + (" " + " ".join(expect["flags"]) if expect.get("flags") else "")
        problem = v4.check(case, expect, work_root / case.name / f"v4_{number}")
        if problem:
            failures.append(f"{label}: {problem}")
    if v35 is not None:
        for number, expect in enumerate(case.v35):
            label = f"v35#{number}" + (" " + " ".join(expect["flags"]) if expect.get("flags") else "")
            problem = v35.check(case, expect, work_root / case.name / f"v35_{number}")
            if problem:
                failures.append(f"{label}: {problem}")
    return failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--guide", type=Path, default=GUIDE)
    parser.add_argument("--compiler", type=Path, help="prebuilt V4 compiler (else FREAK_V4_COMPILER, else built)")
    parser.add_argument("--v35", type=Path, help="also check the V3.5 expectations with this freak CLI")
    parser.add_argument("--case", action="append", default=[], help="only cases whose name contains this")
    parser.add_argument("--list", action="store_true", help="list the cases and exit")
    parser.add_argument("--jobs", type=int, default=min(4, os.cpu_count() or 1))
    parser.add_argument("--json", type=Path, help="write the results here")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args(argv)

    cases = parse_guide(args.guide.read_text(encoding="utf-8"))
    if args.case:
        cases = [case for case in cases if any(part in case.name for part in args.case)]
    if args.list:
        for case in cases:
            print(f"{case.name}  (line {case.line}, v4={len(case.v4)}, v35={len(case.v35)})")
        return 0
    if not cases:
        print("no cases selected", file=sys.stderr)
        return 1

    clang = os.environ.get("FREAK_CLANG") or shutil.which("clang")
    if not clang:
        print("clang not found", file=sys.stderr)
        return 1
    sys.path.insert(0, str(TOOLS))
    import build_v4
    compiler = args.compiler.resolve() if args.compiler else build_v4.bootstrap(clang)
    v4 = V4(compiler, clang)
    # Compile the runtime objects once before the builds share them.
    build_v4.native_runtime_objects(clang)
    v35 = V35(args.v35.resolve()) if args.v35 else None

    results: dict[str, list[str]] = {}
    # build_v4 prints each module's diagnostic summary; keep it unless asked.
    quiet = contextlib.nullcontext() if args.verbose else contextlib.redirect_stdout(io.StringIO())
    with quiet, concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
        futures = {pool.submit(run_case, case, v4, v35, WORK_ROOT): case for case in cases}
        for future in concurrent.futures.as_completed(futures):
            case = futures[future]
            try:
                results[case.name] = future.result()
            except Exception as exc:  # a crashed check is a failure, not a hang
                results[case.name] = [f"harness error: {exc!r}"]
    failed = 0
    for case in cases:
        problems = results[case.name]
        if problems:
            failed += 1
            print(f"FAIL {case.name} (docs/v4-migration.md:{case.line})")
            for problem in problems:
                print("  " + problem.replace("\n", "\n    "))
        else:
            print(f"ok   {case.name}")
    checked = sum(len(case.v4) + (len(case.v35) if v35 else 0) for case in cases)
    print(f"migration guide: {len(cases) - failed}/{len(cases)} cases pass, {checked} expectations"
          f" ({'V4 and V3.5' if v35 else 'V4 only'})")
    if args.json:
        args.json.write_text(json.dumps({"cases": {name: problems for name, problems in results.items()}},
                                        indent=2) + "\n", encoding="utf-8")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
