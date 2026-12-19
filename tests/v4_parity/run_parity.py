#!/usr/bin/env python3
"""Run the V3 parity corpora through V4 and compare with the V3 expectations.

Two corpora are the "replaces V3" parity proof (tier 4 of
src/compiler/v4/docs/release/RELEASE_CHECKLIST.md):

* ``suite``: every ``tests/suite`` program. ``NN_*.fk`` programs compare
  with their ``.expected`` file (what ``run_tests.sh`` checks against the
  shipping V3.5 ``freak``); ``test_*.fk`` programs compare with their
  ``-- EXPECT:`` header lines.
* ``golden``: the V3 legacy golden corpus, ``tests/v3_legacy/golden``
  (``cases.json`` and each case's ``.stdout``).
* ``bench``: the runtime benchmark programs of
  ``benchmarks/v4/runtime_vs_v3/`` (``runtime_vs_v3.py`` times them). Each
  ``NAME.fk`` compares with its ``NAME.expected``, recorded from V3.5 (its C
  and LLVM routes print the same). This keeps every benchmark building and
  printing V3.5's output on V4 without any timing threshold.

V3.5 is the behaviour reference. Where V3.5 differs from a recorded
expectation, ``parity.json`` says so explicitly: ``v35_oracle`` replaces a
header the Python bootstrap wrote (for example ``eventually`` order), and
``v35_rejected`` lists programs V3.5 itself refuses to build. Those are
outside the parity contract: V4 still builds them and the result is shown,
but it never decides the run.

A program passes when V4 builds it in bootstrap root mode (V3 programs are
scripts with root statements; strict root scope is bible 17.4), links it the
way ``build_v4.py`` does, and the program exits 0 with empty stderr and the
expected stdout (trailing newlines ignored, as both V3 runners do).

``parity.json`` ``expected_failures`` is the checked-in failure list. Each
entry names its checklist row and owner lane. The list can only shrink: a
listed program that passes (XPASS) and an unlisted program that fails both
fail the run. When a fix lands, delete the entry in the same PR.

Usage (from the repository root):

    python -u tests/v4_parity/run_parity.py                 # builds V4 first
    python -u tests/v4_parity/run_parity.py --compiler build/v4_smoke/v35_seed/freak_v4_compiler/freak_v4_compiler
    python -u tests/v4_parity/run_parity.py --case suite/05_loops --verbose
    python -u tests/v4_parity/run_parity.py --list

FREAK_V4_COMPILER also selects a prebuilt compiler, as for build_v4.py.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import dataclasses
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
V4_ROOT = ROOT / "src" / "compiler" / "v4"
RUNTIME_ROOT = ROOT / "freakc" / "runtime"
SUITE_ROOT = ROOT / "tests" / "suite"
GOLDEN_ROOT = ROOT / "tests" / "v3_legacy" / "golden"
BENCH_ROOT = ROOT / "benchmarks" / "v4" / "runtime_vs_v3"
CHECKLIST = V4_ROOT / "docs" / "release" / "RELEASE_CHECKLIST.md"
MANIFEST = HERE / "parity.json"
WORK_ROOT = ROOT / "build" / "v4_parity"

SCHEMA = "freak.v4.parity.v1"
GOLDEN_SCHEMA = "freak.v3.legacy-golden.v2"
CORPORA = ("suite", "golden", "bench")
# Owner lanes of the "replaces V3" push; "no-row" marks a gap no checklist
# row covers yet. Closed so a typo cannot hide a failure from its lane.
LANES = ("surface", "modules", "std", "toolchain", "t3", "architecture", "no-row")
# V3 corpus programs are scripts (root pilots and root statements): bible
# 17.4 strict root scope rejects them, so parity is measured in the
# bootstrap compatibility mode build_v4.py --bootstrap-root selects.
ROOT_MODES = ("bootstrap", "strict")
# Same optimization level build_v4.py's native link uses.
LINK_OPT = "-O2"

sys.path.insert(0, str(ROOT / "tests" / "v4_safety"))
import run_safety  # noqa: E402  (shared V4 compiler-output parser)


class ManifestError(ValueError):
    """A malformed parity.json or corpus."""


@dataclasses.dataclass
class Program:
    ident: str          # "<corpus>/<stem>"
    corpus: str
    path: Path
    stdout: list[str]   # expected stdout lines
    oracle: str         # where the expectation came from
    v35_rejected: str | None = None
    expected_failure: dict | None = None


@dataclasses.dataclass
class Outcome:
    program: Program
    status: str          # pass, fail, xfail, xpass, v3-rejected
    kind: str = ""       # first failure kind, "" on pass
    detail: str = ""
    seconds: float = 0.0


def header_expectations(path: Path) -> list[str] | None:
    """The ``-- EXPECT:`` lines of a tests/suite test_*.fk, or None."""
    lines = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        stripped = raw.strip()
        if stripped.startswith("-- EXPECT_COMPILE_ERROR:") or stripped.startswith("-- SKIP:"):
            return None
        if stripped.startswith("-- EXPECT:"):
            lines.append(stripped[len("-- EXPECT:"):].strip())
    return lines or None


def expected_lines(text: str) -> list[str]:
    return text.replace("\r\n", "\n").rstrip("\n").split("\n")


def discover_corpora() -> list[Program]:
    programs: list[Program] = []
    for path in sorted(SUITE_ROOT.glob("[0-9]*.fk")):
        expected = path.with_suffix(".expected")
        if not expected.is_file():
            raise ManifestError(f"{path}: numbered suite program has no .expected file")
        programs.append(Program(f"suite/{path.stem}", "suite", path,
                                expected_lines(expected.read_text(encoding="utf-8")), "suite .expected"))
    for path in sorted(SUITE_ROOT.glob("test_*.fk")):
        lines = header_expectations(path)
        if lines is None:
            raise ManifestError(f"{path}: suite test has no runnable EXPECT header")
        programs.append(Program(f"suite/{path.stem}", "suite", path, lines, "EXPECT header"))
    document = json.loads((GOLDEN_ROOT / "cases.json").read_text(encoding="utf-8"))
    if document.get("schema") != GOLDEN_SCHEMA:
        raise ManifestError(f"golden corpus schema is {document.get('schema')!r}, expected {GOLDEN_SCHEMA}")
    for case in document["cases"]:
        path = GOLDEN_ROOT / case["source"]
        stdout = GOLDEN_ROOT / case["stdout"]
        if not path.is_file() or not stdout.is_file():
            raise ManifestError(f"golden case {case.get('name')!r} names a missing file")
        programs.append(Program(f"golden/{path.stem}", "golden", path,
                                expected_lines(stdout.read_text(encoding="utf-8")), "golden .stdout"))
    for path in sorted(BENCH_ROOT.glob("*.fk")):
        expected = path.with_suffix(".expected")
        if not expected.is_file():
            raise ManifestError(f"{path}: benchmark program has no .expected file")
        programs.append(Program(f"bench/{path.stem}", "bench", path,
                                expected_lines(expected.read_text(encoding="utf-8")), "V3.5 .expected"))
    return programs


def load_manifest(programs: list[Program], manifest: dict) -> list[Program]:
    """Attach parity.json to the corpora; reject stale or malformed entries."""
    if manifest.get("schema") != SCHEMA:
        raise ManifestError(f"parity.json schema must be {SCHEMA}")
    known = {"schema", "v35_oracle", "v35_rejected", "expected_failures"}
    if set(manifest) - known:
        raise ManifestError(f"parity.json has unknown keys: {sorted(set(manifest) - known)}")
    by_ident = {p.ident: p for p in programs}

    def program(ident: str, section: str) -> Program:
        if ident not in by_ident:
            raise ManifestError(f"parity.json {section} names {ident!r}, which no corpus has")
        return by_ident[ident]

    for ident, entry in manifest.get("v35_oracle", {}).items():
        if set(entry) != {"stdout", "reason"} or not isinstance(entry["stdout"], list) or not entry["reason"]:
            raise ManifestError(f"v35_oracle {ident}: needs stdout (list) and reason")
        target = program(ident, "v35_oracle")
        if target.stdout == entry["stdout"]:
            raise ManifestError(f"v35_oracle {ident}: same as the recorded expectation; drop it")
        target.stdout = list(entry["stdout"])
        target.oracle = "V3.5 (parity.json)"
    for ident, reason in manifest.get("v35_rejected", {}).items():
        if not isinstance(reason, str) or not reason:
            raise ManifestError(f"v35_rejected {ident}: needs a reason")
        program(ident, "v35_rejected").v35_rejected = reason
    for ident, entry in manifest.get("expected_failures", {}).items():
        target = program(ident, "expected_failures")
        if target.v35_rejected:
            raise ManifestError(f"expected_failures {ident}: V3.5 rejects it; it cannot also be a parity failure")
        if set(entry) != {"lane", "row", "kind"}:
            raise ManifestError(f"expected_failures {ident}: needs exactly lane, row and kind")
        if entry["lane"] not in LANES:
            raise ManifestError(f"expected_failures {ident}: lane must be one of {', '.join(LANES)}")
        if not entry["row"] or not entry["kind"]:
            raise ManifestError(f"expected_failures {ident}: row and kind must be non-empty")
        target.expected_failure = entry
    return programs


def stale_rows(programs: list[Program], checklist: str) -> list[str]:
    """Entries whose row text no longer appears in the checklist (lane no-row excepted)."""
    stale = []
    for p in programs:
        entry = p.expected_failure
        if entry and entry["lane"] != "no-row" and entry["row"] not in checklist:
            stale.append(f"{p.ident}: row {entry['row']!r} not found in RELEASE_CHECKLIST.md")
    return stale


def runtime_tree_mtime(root: Path) -> float:
    """Newest modification time of any file under the runtime tree."""
    return max(path.stat().st_mtime for path in root.rglob("*") if path.is_file())


def std_root() -> Path:
    """The std root build_v4.py gives the compiler (FREAK_HOME/std or this
    checkout's std/): V4 has no default for it."""
    sys.path.insert(0, str(V4_ROOT / "tools"))
    import build_v4
    return build_v4.std_root()


def object_is_stale(obj: Path, newest_input: float) -> bool:
    return not obj.exists() or obj.stat().st_mtime < newest_input


def record_compiler_exit(compiled: run_safety.Compiled, returncode: int,
                         stderr: str) -> run_safety.Compiled:
    """A nonzero compiler exit is a crash even when a module was emitted,
    as build_v4.emit_module() treats it."""
    if returncode != 0:
        if not (compiled.aborted_after or "").startswith("crash"):
            compiled.aborted_after = f"crash(exit={returncode})"
        compiled.raw += stderr
    return compiled


def classify_compile(compiled: run_safety.Compiled) -> str | None:
    """The failure kind of a V4 compile, or None when it produced a module."""
    if compiled.aborted_after and compiled.aborted_after.startswith("crash"):
        return f"compiler {compiled.aborted_after}"
    errors = compiled.errors()
    if errors:
        first = errors[0]
        return f"{compiled.aborted_after or first.stage}: {first.message}"
    if compiled.module is None:
        return "no module emitted"
    return None


def compare_run(program: Program, code: int, out: str, err: str) -> tuple[str, str] | None:
    """(kind, detail) when a run differs from the V3 expectation, else None."""
    got = expected_lines(out)
    if out == "":
        got = []
    want = program.stdout
    detail = f"exit {code}\nstdout: {out[-1500:]!r}\nstderr: {err[-800:]!r}\nexpected ({program.oracle}): {want!r}"
    if code != 0:
        return f"exit {code}", detail
    if err:
        return "stderr output", detail
    if got != want:
        index = next((i for i, (a, b) in enumerate(zip(got, want)) if a != b), min(len(got), len(want)))
        return f"stdout differs at line {index + 1}", detail
    return None


def judge_status(program: Program, failure: str | None) -> str:
    if program.v35_rejected:
        return "v3-rejected"
    if program.expected_failure:
        return "xpass" if failure is None else "xfail"
    return "pass" if failure is None else "fail"


class Runner:
    def __init__(self, compiler: Path, clang: str, target: str, root_mode: str,
                 timeout: float = 120.0, keep: bool = False, work_root: Path = WORK_ROOT):
        self.compiler = compiler
        # tests/v4_differential/run_execution.py reuses this runner with its
        # own scratch root, so the two gates never share build products.
        self.work_root = work_root
        self.clang = clang
        self.target = target
        self.root_mode = root_mode
        self.timeout = timeout
        self.keep = keep
        self.objects: list[Path] = []
        self.tls_objects: list[Path] = []
        self.tls_lock = threading.Lock()  # --jobs runs judge() on threads
        self.link_args: tuple[str, ...] = ()

    def prepare_runtime(self) -> None:
        """Compile the native runtime once, as build_v4.py links it."""
        sys.path.insert(0, str(V4_ROOT / "tools"))
        sys.path.insert(0, str(ROOT))
        import check_v4
        from freakc.v4_native_runtime import SOURCE_NAMES
        self.objects = self.runtime_objects(SOURCE_NAMES)
        self.link_args = tuple(check_v4.runtime_platform_final_link_args())

    def runtime_objects(self, names: tuple[str, ...]) -> list[Path]:
        out_dir = self.work_root / "runtime"
        out_dir.mkdir(parents=True, exist_ok=True)
        # Runtime sources include headers and *.inc implementations, so a cached
        # object is stale when anything under the runtime tree is newer than it.
        newest_input = runtime_tree_mtime(RUNTIME_ROOT)
        objects = []
        for name in names:
            obj = out_dir / (Path(name).stem + ".o")
            source = RUNTIME_ROOT / name
            if object_is_stale(obj, newest_input):
                subprocess.run([self.clang, "-w", LINK_OPT, "-c", str(source), f"-I{RUNTIME_ROOT}",
                                "-o", str(obj)], check=True)
            objects.append(obj)
        return objects

    def link_objects(self, module: str) -> list[Path]:
        """The runtime objects a module links: std::tls programs also take the
        TLS units (compiled on first use), as build_v4.native_link_command does."""
        from freakc.v4_native_runtime import TLS_SOURCE_NAMES, module_needs_tls
        if not module_needs_tls(module):
            return self.objects
        with self.tls_lock:
            if not self.tls_objects:
                self.tls_objects = self.runtime_objects(TLS_SOURCE_NAMES)
        return [*self.objects, *self.tls_objects]

    def compile(self, source: Path) -> run_safety.Compiled:
        command = [str(self.compiler), str(source.resolve()), self.target]
        if self.root_mode != "strict":
            command += ["unwind", self.root_mode]
        # Programs that `use std::...` need the std root, as build_v4 passes it.
        command.append("std=" + str(std_root()))
        proc = subprocess.run(command, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=self.timeout)
        return record_compiler_exit(run_safety.parse_compiler_output(proc.stdout),
                                    proc.returncode, proc.stderr)

    def build(self, source: Path, work: Path, stem: str) -> tuple[Path | None, str, str]:
        """Compile and link one program as build_v4.py does.

        (executable, "", "") on success, else (None, failure kind, detail).
        The .ll is removed unless keep is set; the caller owns the executable."""
        compiled = self.compile(source)
        kind = classify_compile(compiled)
        if kind is not None:
            detail = run_safety.describe(compiled, source.read_bytes())
            if kind.startswith("compiler"):
                detail += "\n" + compiled.raw[-600:]
            return None, kind, detail
        work.mkdir(parents=True, exist_ok=True)
        ll = work / f"{stem}.ll"
        exe = work / (f"{stem}.exe" if sys.platform == "win32" else stem)
        ll.write_text(compiled.module, encoding="utf-8")
        exe.unlink(missing_ok=True)
        try:
            linked = subprocess.run([self.clang, "-w", LINK_OPT, str(ll),
                                     *map(str, self.link_objects(compiled.module)),
                                     "-o", str(exe), *self.link_args],
                                    capture_output=True, text=True, timeout=self.timeout)
        finally:
            if not self.keep:
                ll.unlink(missing_ok=True)
        if linked.returncode != 0:
            return None, "link failed", (linked.stdout + linked.stderr)[-1500:]
        return exe, "", ""

    def judge(self, program: Program) -> tuple[str | None, str]:
        """(failure kind or None, detail)."""
        work = self.work_root / self.root_mode / program.corpus
        exe, kind, detail = self.build(program.path, work, program.path.stem)
        if exe is None:
            return kind, detail
        try:
            ran = subprocess.run([str(exe)], cwd=work, capture_output=True, text=True,
                                 encoding="utf-8", errors="replace", timeout=self.timeout)
        except subprocess.TimeoutExpired:
            return "run timed out", ""
        finally:
            if not self.keep:
                exe.unlink(missing_ok=True)
        verdict = compare_run(program, ran.returncode, ran.stdout.replace("\r\n", "\n"), ran.stderr)
        if verdict is None:
            return None, ""
        return verdict

    def run_program(self, program: Program) -> Outcome:
        started = time.monotonic()
        try:
            kind, detail = self.judge(program)
        except subprocess.TimeoutExpired:
            kind, detail = "compiler timed out", ""
        except Exception as exc:  # report, keep going
            kind, detail = "runner error", repr(exc)
        status = judge_status(program, kind)
        return Outcome(program, status, kind or "", detail, time.monotonic() - started)


def find_compiler(explicit: Path | None, clang: str) -> Path:
    if explicit:
        return explicit.resolve()
    if os.environ.get("FREAK_V4_COMPILER"):
        return Path(os.environ["FREAK_V4_COMPILER"]).resolve()
    sys.path.insert(0, str(V4_ROOT / "tools"))
    sys.path.insert(0, str(ROOT))
    import build_v4
    return build_v4.bootstrap(clang)


def summarize(outcomes: list[Outcome]) -> dict[str, dict[str, int]]:
    table: dict[str, dict[str, int]] = {}
    for o in outcomes:
        counts = table.setdefault(o.program.corpus, dict.fromkeys(
            ("pass", "fail", "xfail", "xpass", "v3-rejected"), 0))
        counts[o.status] += 1
    return table


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--compiler", type=Path, default=None, help="prebuilt V4 compiler binary")
    parser.add_argument("--clang", default=None)
    parser.add_argument("--corpus", choices=CORPORA, action="append", default=None)
    parser.add_argument("--case", action="append", default=None, help="only programs whose id contains this")
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--root-mode", choices=ROOT_MODES, default="bootstrap",
                        help="bootstrap (the parity gate) or strict (inventory only; never gates)")
    parser.add_argument("--list", action="store_true", help="validate the corpora and parity.json, then list")
    parser.add_argument("--keep", action="store_true", help="keep .ll and programs under build/v4_parity")
    parser.add_argument("--json", type=Path, default=None, help="write a JSON report")
    parser.add_argument("--verbose", action="store_true", help="print every program")
    args = parser.parse_args(argv)

    try:
        programs = load_manifest(discover_corpora(), json.loads(MANIFEST.read_text(encoding="utf-8")))
    except (ManifestError, KeyError, json.JSONDecodeError) as error:
        print(f"malformed parity corpus or manifest: {error}")
        return 2
    for warning in stale_rows(programs, CHECKLIST.read_text(encoding="utf-8")):
        print(f"note: {warning}")
    selected = [p for p in programs
                if (not args.corpus or p.corpus in args.corpus)
                and (not args.case or any(c in p.ident for c in args.case))]
    if not selected:
        print("no programs selected")
        return 2
    if args.list:
        for p in selected:
            tag = (" v3-rejected" if p.v35_rejected else
                   f" expected-failure [{p.expected_failure['lane']}]" if p.expected_failure else "")
            print(f"{p.ident}: {p.oracle}{tag}")
        print(f"{len(selected)} programs")
        return 0

    clang = args.clang or os.environ.get("CLANG") or shutil.which("clang") or "clang"
    compiler = find_compiler(args.compiler, clang)
    sys.path.insert(0, str(V4_ROOT / "tools"))
    sys.path.insert(0, str(ROOT))
    import build_v4
    runner = Runner(compiler, clang, build_v4.host_target(), args.root_mode, keep=args.keep)
    runner.prepare_runtime()

    started = time.monotonic()
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
        outcomes = list(pool.map(runner.run_program, selected))
    elapsed = time.monotonic() - started

    gating = args.root_mode == "bootstrap"
    for o in outcomes:
        listed = o.program.expected_failure
        if o.status in ("fail", "xpass") or args.verbose:
            print(f"{o.status.upper()} {o.program.ident}" + (f": {o.kind}" if o.kind else ""))
            if o.status == "xpass":
                print(f"    listed for row {listed['row']!r} ({listed['lane']}); "
                      "delete the parity.json entry")
            elif o.detail and o.status in ("fail", "xfail") and (args.verbose or o.status == "fail"):
                for line in o.detail.rstrip().splitlines()[:30]:
                    print(f"    {line}")
        if o.status == "xfail" and listed["kind"] != o.kind:
            print(f"note: {o.program.ident} now fails with {o.kind!r} (listed: {listed['kind']!r})")
    print()
    table = summarize(outcomes)
    for corpus, counts in table.items():
        print(f"{corpus:<7} pass={counts['pass']} expected-fail={counts['xfail']} fail={counts['fail']} "
              f"xpass={counts['xpass']} v3-rejected={counts['v3-rejected']}")
    totals = {k: sum(c[k] for c in table.values()) for k in ("pass", "fail", "xfail", "xpass")}
    print(f"V4 parity ({args.root_mode} root mode): programs={len(outcomes)} pass={totals['pass']} "
          f"expected-fail={totals['xfail']} fail={totals['fail']} xpass={totals['xpass']} "
          f"elapsed={elapsed:.1f}s")
    if args.json:
        args.json.write_text(json.dumps([{
            "program": o.program.ident, "status": o.status, "kind": o.kind,
            "lane": (o.program.expected_failure or {}).get("lane"),
            "row": (o.program.expected_failure or {}).get("row"),
            "detail": o.detail, "seconds": round(o.seconds, 3),
        } for o in outcomes], indent=2), encoding="utf-8")
    if not gating:
        return 0
    return 1 if totals["fail"] or totals["xpass"] else 0


if __name__ == "__main__":
    sys.exit(main())
