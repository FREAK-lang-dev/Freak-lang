#!/usr/bin/env python3
"""Build and run every differential program with V3.5 and V4, and compare.

The frontend campaign (``run_differential.py``) stops after V4 TY. This is
its execution stage (tier 4 "Differential conformance campaign ... widened
from frontend to execution", src/compiler/v4/docs/release/RELEASE_CHECKLIST.md).
Every program the campaign holds or generates is built by both compilers and,
where both build it, run; exit status, stdout and stderr must be identical:

* ``held``: every ``cases.json`` fixture (the same files the frontend
  campaign checks).
* ``probe``: the sources ``campaign_probe.py --self-test`` generates
  (``campaign_probe.SELF_TEST_SOURCES``).
* ``generated``: deterministic programs from ``generate_programs()`` (seed
  and count in ``execution.json``), mixing integer arithmetic with negative
  division and remainder, branches, ``when``, loops, recursion, lists, shapes
  and words, so each one prints a different trace.

V3.5 is the shipping ``freak build`` (the CLI built from
``packaging/cli-sources.manifest`` with the current V3.5 compiler, installed
with its runtime and std as a release lays them out). V4 is the bootstrap
compiler, built, linked and given the bootstrap root mode exactly as
``tests/v4_parity/run_parity.py`` does (its ``Runner`` is reused).

Refusals are never skipped silently. A compiler refusing a held fixture is
expected when the frontend manifest says that frontend rejects it; any other
refusal must be listed in ``execution.json`` ``expected_refusals`` with its
reason. Every refusal is reported, grouped per compiler and reason.

Differences in exit status, stdout or stderr fail the run unless the program
is listed in ``expected_divergences``, which names the bible decision or
checklist row behind it and the streams allowed to differ; the other streams
must still match. Both lists can only shrink: a listed divergence that now
agrees, or a listed refusal that now builds, also fails the run.

Usage (from the repository root):

    python -u tests/v4_differential/run_execution.py            # builds both compilers
    python -u tests/v4_differential/run_execution.py --v3 "$FREAK_DIFFERENTIAL_V3"
    python -u tests/v4_differential/run_execution.py --case generated-007 --verbose
    python -u tests/v4_differential/run_execution.py --list
    python -u tests/v4_differential/run_execution.py --print-generated 7
"""
from __future__ import annotations

import argparse
import concurrent.futures
import dataclasses
import json
import os
from pathlib import Path
import re
import shutil
import sys
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
V4_TOOLS = ROOT / "src" / "compiler" / "v4" / "tools"
CHECKLIST = ROOT / "src" / "compiler" / "v4" / "docs" / "release" / "RELEASE_CHECKLIST.md"
CASES_MANIFEST = HERE / "cases.json"
MANIFEST = HERE / "execution.json"
WORK_ROOT = ROOT / "build" / "v4_differential_exec"

SCHEMA = "freak.v4.differential-execution.v1"
ORIGINS = ("held", "probe", "generated")
SIDES = ("v3", "v4")
STREAMS = ("exit", "stdout", "stderr")
STATUSES = ("same", "refused", "divergence-expected", "mismatch",
            "refusal-unexpected", "stale", "stopped", "broken")
# "stopped": a built program hit a run bound (time, memory, output). Its
# streams are incomplete, so nothing can be compared: the run fails.
# "broken": a build that did not finish with a diagnostic (a build bound, a
# compiler crash, no module, a failed link, a runner error). That is not a
# refusal, even for a program the frontend manifest expects to be rejected.
FAILING = frozenset({"mismatch", "refusal-unexpected", "stale", "stopped", "broken"})
# Bounds for running one built program. The generated programs finish in
# milliseconds; the limits only stop a miscompiled loop or a print flood.
RUN_TIMEOUT_SECONDS = 30
RUN_MEMORY_MB = 512
RUN_OUTPUT_MB = 4
# Building one program: V3.5's `freak build` runs Clang on the module and
# links the runtime, so it needs more room than the program itself.
BUILD_TIMEOUT_SECONDS = 300
BUILD_MEMORY_MB = 4096
# The generator's LCG (Knuth's MMIX constants). Spelled out so the corpus
# never changes with the Python version, unlike the random module.
LCG_MULTIPLIER = 6364136223846793005
LCG_INCREMENT = 1442695040888963407
LCG_MASK = (1 << 64) - 1

sys.path.insert(0, str(ROOT / "tests" / "v4_parity"))
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(V4_TOOLS))
import run_parity  # noqa: E402  (V4 build pieces shared with the parity gate)
from campaign_probe import SELF_TEST_SOURCES, run_bounded  # noqa: E402
from run_differential import (  # noqa: E402
    ManifestError,
    copy_adjacent_distribution,
    load_manifest as load_cases_manifest,
)

ANSI_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
V3_ERROR_RE = re.compile(r"^\s*(?:[a-z/]+ )?error(?:\[[^\]]*\])?: (.*)$", re.IGNORECASE)


# ---------------------------------------------------------------------------
# Corpus


@dataclasses.dataclass
class Program:
    ident: str
    origin: str
    source: bytes
    label: str                       # where the bytes came from
    # Whether each frontend is expected to accept it (from cases.json for
    # held fixtures, from the probe table for probe sources).
    accepts: dict[str, bool]
    divergence: dict | None = None   # expected_divergences entry
    refusals: dict[str, dict] = dataclasses.field(default_factory=dict)


class _Lcg:
    def __init__(self, seed: int):
        self.state = seed & LCG_MASK

    def below(self, bound: int) -> int:
        self.state = (self.state * LCG_MULTIPLIER + LCG_INCREMENT) & LCG_MASK
        return (self.state >> 33) % bound

    def pick(self, options):
        return options[self.below(len(options))]

    def between(self, low: int, high: int) -> int:
        return low + self.below(high - low + 1)


def _signed(rng: _Lcg, low: int, high: int) -> str:
    value = rng.between(low, high)
    return f"(0 - {-value})" if value < 0 else str(value)


def generate_program(seed: int, index: int) -> str:
    """One deterministic program in the subset V3.5 and V4 both build.

    Values stay far from int overflow (both compilers check it, with
    different messages: docs/v4-migration.md section 11); divisors are
    nonzero by construction but may be negative, so truncating division and
    the remainder's sign are compared."""
    rng = _Lcg(seed * 1_000_003 + index)
    lines: list[str] = [f"-- generated differential program {index} (seed {seed})"]
    shape_fields = rng.between(2, 3)
    names = ("left", "right", "depth")[:shape_fields]
    lines.append("shape Cell {")
    lines += [f"    {name}: int" for name in names]
    lines.append("}")
    lines.append("")
    lines.append("impl Cell {")
    lines.append("    task weight(self) -> int {")
    lines.append("        give back " + " + ".join(f"self.{name} * {rng.between(1, 9)}" for name in names))
    lines.append("    }")
    lines.append("}")
    lines.append("")
    # A pure arithmetic helper with negative operands for / and %.
    divisor = rng.pick((-7, -5, -3, -2, 2, 3, 4, 6, 9))
    lines.append("task mix(a: int, b: int) -> int {")
    lines.append(f"    pilot q = a / {_signed_literal(divisor)}")
    lines.append(f"    pilot r = a % {_signed_literal(divisor)}")
    op = rng.pick(("+", "-", "*"))
    lines.append(f"    if q > b {{")
    lines.append(f"        give back q {op} r")
    lines.append("    }")
    lines.append(f"    give back b - q * {rng.between(1, 5)} + r")
    lines.append("}")
    lines.append("")
    depth = rng.between(4, 12)
    lines.append("task climb(n: int) -> int {")
    lines.append("    if n <= 1 {")
    lines.append(f"        give back {rng.between(1, 4)}")
    lines.append("    }")
    lines.append(f"    give back climb(n - 1) + n % {rng.between(2, 5)}")
    lines.append("}")
    lines.append("")
    lines.append("task label(n: int) -> word {")
    lines.append(f"    when n % {rng.between(3, 5)} {{")
    words = ("alpha", "bravo", "charlie", "delta")
    for case_value in range(3):
        lines.append(f"        {case_value} -> give back \"{words[(case_value + index) % len(words)]}\"")
    lines.append("        _ -> give back \"other\"")
    lines.append("    }")
    lines.append("}")
    lines.append("")
    lines.append("task main() -> int {")
    start = _signed(rng, -40, 40)
    lines.append(f"    pilot mut total = {start}")
    lines.append(f"    pilot mut i = 0")
    bound = rng.between(3, 9)
    lines.append(f"    while i < {bound} {{")
    lines.append(f"        total = total + mix(total + i * {rng.between(1, 7)}, {_signed(rng, -9, 9)})")
    lines.append(f"        if total > {rng.between(50, 400)} {{")
    lines.append(f"            total = total % {rng.between(17, 97)}")
    lines.append("        }")
    lines.append(f"        if total < (0 - {rng.between(50, 400)}) {{")
    lines.append(f"            total = total / {rng.between(2, 9)}")
    lines.append("        }")
    lines.append("        i += 1")
    lines.append("    }")
    lines.append("    say \"total=\" + word_from_int(total)")
    values = [_signed(rng, -30, 30) for _ in range(rng.between(3, 6))]
    lines.append(f"    pilot values = [{', '.join(values)}]")
    lines.append("    pilot mut folded = 0")
    lines.append("    for each v in values {")
    lines.append(f"        folded = folded * {rng.between(2, 3)} + mix(v, {_signed(rng, -5, 5)})")
    lines.append("    }")
    lines.append("    say \"folded=\" + word_from_int(folded) + \" count=\" + word_from_int(values.length())")
    field_values = ", ".join(f"{name}: {_signed(rng, -12, 12)}" for name in names)
    lines.append(f"    pilot cell = Cell {{ {field_values} }}")
    lines.append("    say \"weight=\" + word_from_int(cell.weight())")
    lines.append(f"    pilot mut steps = \"\"")
    lines.append(f"    repeat {rng.between(2, 5)} times {{")
    lines.append(f"        steps = steps + label(total + folded + steps.length())")
    lines.append("        steps = steps + \",\"")
    lines.append("    }")
    lines.append("    say \"steps=\" + steps + \" len=\" + word_from_int(steps.length())")
    lines.append("    when label(folded) {")
    lines.append(f"        \"{words[index % len(words)]}\" -> say \"label-hit\"")
    lines.append("        \"other\" -> say \"label-other\"")
    lines.append("        _ -> say \"label-miss\"")
    lines.append("    }")
    lines.append(f"    pilot peak = climb({depth})")
    lines.append(f"    say \"climb={depth}:\" + word_from_int(peak)")
    lines.append(f"    if folded % 2 == 0 and peak > {rng.between(5, 30)} {{")
    lines.append("        say \"even-high\"")
    lines.append(f"    }} else if not (total == {rng.between(0, 20)}) {{")
    lines.append("        say \"other\"")
    lines.append("    } else {")
    lines.append("        say \"match\"")
    lines.append("    }")
    # Exit statuses are compared too; keep them in 0..63.
    lines.append("    pilot code = (total + folded + peak) % 64")
    lines.append("    if code < 0 {")
    lines.append("        give back 0 - code")
    lines.append("    }")
    lines.append("    give back code")
    lines.append("}")
    return "\n".join(lines) + "\n"


def _signed_literal(value: int) -> str:
    return f"(0 - {-value})" if value < 0 else str(value)


def generate_programs(seed: int, count: int) -> list[Program]:
    return [Program(f"generated-{index:03d}", "generated",
                    generate_program(seed, index).encode("utf-8"),
                    f"generate_program(seed={seed}, index={index})",
                    {"v3": True, "v4": True})
            for index in range(count)]


def held_programs(cases_manifest: Path = CASES_MANIFEST) -> list[Program]:
    document = load_cases_manifest(cases_manifest)
    programs = []
    for case in document["cases"]:
        expect = case["expect"]
        programs.append(Program(str(case["id"]), "held", case["source_path"].read_bytes(),
                                f"tests/v4_differential/cases/{case['source']}",
                                {"v3": bool(expect["v3"]["accepted"]),
                                 "v4": bool(expect["v4"]["accepted"])}))
    return programs


def probe_programs() -> list[Program]:
    programs = []
    for filename, (data, accepted, _diagnostic) in SELF_TEST_SOURCES.items():
        stem = filename.removesuffix(".fk")
        programs.append(Program(f"probe-{stem}", "probe", data,
                                f"campaign_probe.SELF_TEST_SOURCES[{filename!r}]",
                                {"v3": accepted, "v4": accepted}))
    return programs


def load_manifest(document: dict, programs_by_origin: dict[str, list[Program]] | None = None,
                  ) -> tuple[dict, list[Program]]:
    """Validate execution.json and attach it to the corpus.

    programs_by_origin defaults to the real corpus; tests pass their own."""
    if not isinstance(document, dict) or document.get("schema") != SCHEMA:
        raise ManifestError(f"execution.json schema must be {SCHEMA}")
    known = {"schema", "generated", "expected_divergences", "expected_refusals"}
    if set(document) != known:
        raise ManifestError(f"execution.json keys differ: missing={sorted(known - set(document))} "
                            f"extra={sorted(set(document) - known)}")
    generated = document["generated"]
    if (not isinstance(generated, dict) or set(generated) != {"seed", "count", "reason"}
            or type(generated["seed"]) is not int or type(generated["count"]) is not int
            or generated["count"] <= 0 or not generated["reason"]):
        raise ManifestError("generated needs an int seed, a positive int count and a reason")
    if programs_by_origin is None:
        programs_by_origin = {
            "held": held_programs(),
            "probe": probe_programs(),
            "generated": generate_programs(generated["seed"], generated["count"]),
        }
    programs = [p for origin in ORIGINS for p in programs_by_origin.get(origin, [])]
    by_ident: dict[str, Program] = {}
    for p in programs:
        if p.ident in by_ident:
            raise ManifestError(f"duplicate program id {p.ident!r}")
        by_ident[p.ident] = p

    def target(ident: str, section: str) -> Program:
        if ident not in by_ident:
            raise ManifestError(f"{section} names {ident!r}, which the corpus does not hold")
        return by_ident[ident]

    divergences = document["expected_divergences"]
    if not isinstance(divergences, dict):
        raise ManifestError("expected_divergences must be an object")
    for ident, entry in divergences.items():
        if not isinstance(entry, dict) or set(entry) != {"basis", "streams", "reason"}:
            raise ManifestError(f"expected_divergences {ident}: needs exactly basis, streams and reason")
        if not isinstance(entry["basis"], str) or not entry["basis"].strip():
            raise ManifestError(f"expected_divergences {ident}: basis must name the bible decision or checklist row")
        if not isinstance(entry["reason"], str) or not entry["reason"].strip():
            raise ManifestError(f"expected_divergences {ident}: reason must be non-empty")
        streams = entry["streams"]
        if (not isinstance(streams, list) or not streams or len(set(streams)) != len(streams)
                or any(s not in STREAMS for s in streams)):
            raise ManifestError(f"expected_divergences {ident}: streams must be a non-empty subset of {STREAMS}")
        program = target(ident, "expected_divergences")
        if not all(program.accepts.values()):
            raise ManifestError(f"expected_divergences {ident}: a frontend rejects it, so nothing runs on both")
        program.divergence = entry
    refusals = document["expected_refusals"]
    if not isinstance(refusals, dict):
        raise ManifestError("expected_refusals must be an object")
    for ident, sides in refusals.items():
        program = target(ident, "expected_refusals")
        if not isinstance(sides, dict) or not sides or set(sides) - set(SIDES):
            raise ManifestError(f"expected_refusals {ident}: keys must be v3 and/or v4")
        for side, entry in sides.items():
            if not isinstance(entry, dict) or set(entry) != {"basis", "contains", "reason"}:
                raise ManifestError(f"expected_refusals {ident}.{side}: needs exactly basis, contains and reason")
            if not all(isinstance(entry[k], str) and entry[k].strip() for k in entry):
                raise ManifestError(f"expected_refusals {ident}.{side}: basis, contains and reason must be non-empty")
            if not program.accepts[side]:
                raise ManifestError(f"expected_refusals {ident}.{side}: the frontend manifest already "
                                    "expects this rejection; drop the entry")
            program.refusals[side] = entry
        if program.divergence and len(program.refusals) > 0:
            raise ManifestError(f"{ident}: listed both as a divergence and as a refusal")
    return document, programs


# A basis citing a numbered section of a repository document, e.g.
# "docs/v4-migration.md section 4 (...)": the document must still have a
# "## 4. " heading.
DOC_SECTION_BASIS_RE = re.compile(r"^((?:docs|src|tests)/[\w./-]+\.md) section (\d+)\b")


def stale_bases(programs: list[Program], checklist: str, root: Path = ROOT) -> list[str]:
    """Entries citing a checklist row ("row: <text>") or a document section that is gone."""
    notes = []
    for p in programs:
        entries = ([p.divergence] if p.divergence else []) + list(p.refusals.values())
        for entry in entries:
            basis = entry["basis"]
            if basis.startswith("row: ") and basis[len("row: "):] not in checklist:
                notes.append(f"{p.ident}: basis {basis!r} is not in RELEASE_CHECKLIST.md")
            cited = DOC_SECTION_BASIS_RE.match(basis)
            if cited:
                document = root / cited.group(1)
                heading = f"## {cited.group(2)}. "
                text = document.read_text(encoding="utf-8") if document.is_file() else ""
                if not any(line.startswith(heading) for line in text.splitlines()):
                    notes.append(f"{p.ident}: basis {basis!r} names no such section")
    return notes


# ---------------------------------------------------------------------------
# Judging


@dataclasses.dataclass
class SideResult:
    refused: str = ""     # refusal reason ("" when it built)
    detail: str = ""
    exit: int | None = None
    stdout: str = ""
    stderr: str = ""
    stopped: str = ""     # why a bounded run was stopped ("" when it finished)
    broken: str = ""      # why a build did not finish with a diagnostic

    @property
    def built(self) -> bool:
        return not self.refused and not self.broken


@dataclasses.dataclass
class Outcome:
    program: Program
    status: str
    note: str
    v3: SideResult
    v4: SideResult
    differing: tuple[str, ...] = ()
    seconds: float = 0.0


def differing_streams(v3: SideResult, v4: SideResult) -> tuple[str, ...]:
    return tuple(s for s in STREAMS if getattr(v3, s) != getattr(v4, s))


def judge(program: Program, v3: SideResult, v4: SideResult) -> tuple[str, str, tuple[str, ...]]:
    """(status, note, differing streams) for one program's two results."""
    broken = [f"{side} {result.broken}" for side, result in (("v3", v3), ("v4", v4)) if result.broken]
    if broken:
        return "broken", "build did not finish: " + "; ".join(broken), ()
    problems = []
    refused_notes = []
    for side, result in (("v3", v3), ("v4", v4)):
        listed = program.refusals.get(side)
        if result.built:
            if not program.accepts[side]:
                problems.append(f"{side} built a program its frontend is expected to reject")
            elif listed:
                problems.append(f"{side} now builds; delete its expected_refusals entry")
            continue
        if not program.accepts[side]:
            refused_notes.append(f"{side} refused as its frontend expects")
        elif listed and listed["contains"] in result.refused:
            refused_notes.append(f"{side} refused as listed ({listed['basis']})")
        elif listed:
            problems.append(f"{side} refused with {result.refused!r}, listed as containing {listed['contains']!r}")
        else:
            problems.append(f"{side} refused unexpectedly: {result.refused}")
    if problems:
        stale = all("now builds" in p for p in problems)
        return ("stale" if stale else "refusal-unexpected"), "; ".join(problems), ()
    stopped = [f"{side} {result.stopped}" for side, result in (("v3", v3), ("v4", v4))
               if result.built and result.stopped]
    if stopped:
        return "stopped", "run did not finish: " + "; ".join(stopped), ()
    if not (v3.built and v4.built):
        return "refused", "; ".join(refused_notes), ()
    differing = differing_streams(v3, v4)
    listed = program.divergence
    if not differing:
        if listed:
            return "stale", "both agree now; delete its expected_divergences entry", ()
        return "same", "", ()
    if listed is None:
        return "mismatch", "differs in " + ", ".join(differing), differing
    unexpected = [s for s in differing if s not in listed["streams"]]
    if unexpected:
        return "mismatch", ("differs in " + ", ".join(unexpected)
                            + f" beyond the listed {', '.join(listed['streams'])}"), differing
    return "divergence-expected", listed["basis"], differing


# ---------------------------------------------------------------------------
# Compilers


# Banners src/cli/build.fk prints only when the toolchain or the CLI's own
# payload fails (a Clang or link step, an LTO link, runtime payload lookup),
# never for a diagnostic in the program. A rejected program prints its error
# lines and then the general "BUILD FAILED" summary, which is not listed.
V3_TOOLCHAIN_FAILURE_MARKERS = ("MISSION FAILED", "LTO BUILD FAILED", "PAYLOAD RESOLUTION FAILED")


def v3_refusal_reason(output: str) -> str:
    """The first error message of a failed V3.5 `freak build`, or a
    "build failed: " reason when the toolchain, not the program, failed."""
    lines = ANSI_RE.sub("", output).splitlines()
    for raw in lines:
        if any(marker in raw for marker in V3_TOOLCHAIN_FAILURE_MARKERS):
            return "build failed: " + raw.strip()
    for raw in lines:
        match = V3_ERROR_RE.match(raw)
        if match:
            return re.sub(r"\s*\(line \d+\)\s*$", "", raw.strip())
    return "build failed without an error line"


# V3Builder.build's reasons when the build did not end in a diagnostic.
V3_BROKEN_PREFIXES = ("build stopped: ", "build failed: ", "build failed without an error line")
# run_parity.Runner.build's failure kinds that are not V4 diagnostics.
V4_BROKEN_PREFIXES = ("compiler ", "no module emitted", "link failed")


# Windows reports a crash as an NTSTATUS error code (severity bits 11, e.g.
# 0xC0000005 access violation); POSIX reports a signal as a negative status.
WINDOWS_CRASH_STATUS_MIN = 0xC0000000


def build_crashed(returncode: int) -> bool:
    """Did the V3.5 CLI die (signal or Windows exception) rather than exit?"""
    if returncode < 0:
        return True
    return sys.platform == "win32" and returncode >= WINDOWS_CRASH_STATUS_MIN


def build_broken(side: str, reason: str) -> bool:
    """Is a failed build a harness or toolchain failure rather than a refusal?"""
    return reason.startswith(V3_BROKEN_PREFIXES if side == "v3" else V4_BROKEN_PREFIXES)


def run_program(exe: Path, cwd: Path) -> SideResult:
    try:
        ran = run_bounded([str(exe)], cwd=cwd, env=_program_env(),
                          timeout_seconds=RUN_TIMEOUT_SECONDS,
                          memory_limit_mb=RUN_MEMORY_MB, output_limit_mb=RUN_OUTPUT_MB)
    except RuntimeError as error:
        # A timeout or flood leaves no complete streams to compare; judge()
        # fails the program instead of comparing what is left.
        first = str(error).splitlines()[0]
        return SideResult(exit=None, stopped=first.split(": ", 1)[-1])
    return SideResult(exit=ran.returncode, stdout=stream_text(ran.stdout_bytes),
                      stderr=stream_text(ran.stderr_bytes))


def stream_text(data: bytes) -> str:
    """A program's output as comparable text that keeps every byte: invalid
    UTF-8 decodes to lone surrogates (surrogateescape), never to U+FFFD, so
    two programs printing different invalid bytes, or one printing U+FFFD
    itself, never compare equal."""
    return data.decode("utf-8", errors="surrogateescape").replace("\r\n", "\n")


def _program_env() -> dict[str, str]:
    env = os.environ.copy()
    env["NO_COLOR"] = "1"
    return env


class V3Builder:
    """The shipping `freak build`, installed with its runtime and std."""

    def __init__(self, installed: Path, cache: Path, clang: str):
        self.installed = installed
        self.env = os.environ.copy()
        self.env.pop("FREAK_HOME", None)
        self.env["NO_COLOR"] = "1"
        # The CLI links with FREAK_CLANG (one executable path) when set: give
        # it the campaign's Clang, so V3.5 and V4 use the same toolchain.
        self.env["FREAK_CLANG"] = shutil.which(clang) or clang
        # Runtime objects are cached per user (runtime_cache.fk); keep the
        # campaign's cache private and shared by its own builds. The CLI does
        # not create the cache's parent, so make it here.
        cache.mkdir(parents=True, exist_ok=True)
        self.env["XDG_CACHE_HOME"] = str(cache)

    def build(self, source: bytes, work: Path, stem: str) -> tuple[Path | None, str, str]:
        work.mkdir(parents=True, exist_ok=True)
        path = work / f"{stem}.fk"
        path.write_bytes(source)
        exe = work / (f"{stem}.exe" if sys.platform == "win32" else stem)
        exe.unlink(missing_ok=True)
        try:
            built = run_bounded([str(self.installed), "build", path.name, "-o", exe.name],
                                cwd=work, env=self.env, timeout_seconds=BUILD_TIMEOUT_SECONDS,
                                memory_limit_mb=BUILD_MEMORY_MB, output_limit_mb=RUN_OUTPUT_MB)
        except RuntimeError as error:
            return None, "build stopped: " + str(error).splitlines()[0], str(error)[-1500:]
        output = built.stdout + built.stderr
        if build_crashed(built.returncode):
            # A crash after a diagnostic is still a crash, not a refusal.
            return None, f"build failed: CLI ended abnormally (status {built.returncode})", \
                ANSI_RE.sub("", output)[-1500:]
        if built.returncode != 0 or not exe.is_file():
            return None, v3_refusal_reason(output), ANSI_RE.sub("", output)[-1500:]
        return exe, "", ""


def build_v3_cli(clang: str) -> Path:
    """`freak` from packaging/cli-sources.manifest, compiled by the current
    V3.5 (v35_seed.py), as the CI frontend job builds it. Cached by input."""
    import v35_seed
    compiler = v35_seed.v35_compiler(clang)
    work = WORK_ROOT / "v3-cli"
    work.mkdir(parents=True, exist_ok=True)
    sources = [ROOT / line.strip() for line in
               (ROOT / "packaging" / "cli-sources.manifest").read_text(encoding="utf-8").splitlines()
               if line.strip() and not line.startswith("#")]
    text = b"".join(path.read_bytes() for path in sources)
    key = v35_seed._digest("diffexec-v3-cli-v1", compiler.read_bytes(), text, v35_seed._runtime_key(),
                           v35_seed._clang_cache_id(clang))
    exe = work / f"freak{v35_seed.EXE}"
    stamp = work / "freak.sha256"
    if v35_seed._cached(stamp, exe, key):
        return exe
    flat = work / "freakc_cli.fk"
    flat.write_bytes(text)
    emitted = work / "freakc_cli.fk.c"
    emitted.unlink(missing_ok=True)
    v35_seed._run([str(compiler), str(flat), "--c"], "V3.5 transpile: CLI")
    v35_seed._clang_c(clang, [emitted, v35_seed._runtime_c()], exe, 0, "V3.5 CLI compile")
    stamp.write_text(key, encoding="utf-8")
    return exe


class Campaign:
    def __init__(self, v3: V3Builder, v4: run_parity.Runner, work: Path, keep: bool):
        self.v3 = v3
        self.v4 = v4
        self.work = work
        self.keep = keep

    def side(self, side: str, program: Program) -> SideResult:
        work = self.work / "programs" / program.ident / side
        if side == "v3":
            exe, refused, detail = self.v3.build(program.source, work, "program")
        else:
            work.mkdir(parents=True, exist_ok=True)
            source = work / "program.fk"
            source.write_bytes(program.source)
            exe, refused, detail = self.v4.build(source, work, "program")
        if exe is None:
            if build_broken(side, refused):
                return SideResult(broken=refused, detail=detail)
            return SideResult(refused=refused, detail=detail)
        try:
            return run_program(exe, work)
        finally:
            if not self.keep:
                shutil.rmtree(work, ignore_errors=True)

    def run(self, program: Program) -> Outcome:
        started = time.monotonic()
        results = {}
        for side in SIDES:
            try:
                results[side] = self.side(side, program)
            except Exception as error:  # report, keep going
                results[side] = SideResult(broken=f"runner error: {error!r}")
        status, note, differing = judge(program, results["v3"], results["v4"])
        return Outcome(program, status, note, results["v3"], results["v4"], differing,
                       time.monotonic() - started)


# ---------------------------------------------------------------------------
# Reporting


def refusal_table(outcomes: list[Outcome]) -> dict[tuple[str, str], list[str]]:
    table: dict[tuple[str, str], list[str]] = {}
    for o in outcomes:
        for side in SIDES:
            result = getattr(o, side)
            if result.refused:
                table.setdefault((side, result.refused), []).append(o.program.ident)
    return table


def show_side(name: str, result: SideResult) -> list[str]:
    if result.broken:
        return [f"    {name}: build did not finish: {result.broken}"]
    if not result.built:
        return [f"    {name}: refused: {result.refused}"]
    return [f"    {name}: exit {result.exit}",
            f"    {name} stdout: {result.stdout[-1200:]!r}",
            f"    {name} stderr: {result.stderr[-600:]!r}"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--v3", type=Path, default=None,
                        help="V3.5 freak CLI (default: FREAK_DIFFERENTIAL_V3, else built from source)")
    parser.add_argument("--compiler", type=Path, default=None, help="prebuilt V4 compiler binary")
    parser.add_argument("--clang", default=None)
    parser.add_argument("--case", action="append", default=None, help="only programs whose id contains this")
    parser.add_argument("--origin", choices=ORIGINS, action="append", default=None)
    parser.add_argument("--jobs", type=int, default=min(4, os.cpu_count() or 1))
    parser.add_argument("--list", action="store_true", help="validate the corpus and execution.json, then list")
    parser.add_argument("--print-generated", type=int, default=None, metavar="INDEX",
                        help="print one generated program and exit")
    parser.add_argument("--keep", action="store_true", help="keep sources and programs under build/v4_differential_exec")
    parser.add_argument("--json", type=Path, default=None, help="write a JSON report")
    parser.add_argument("--verbose", action="store_true", help="print every program")
    args = parser.parse_args(argv)

    try:
        document = json.loads(MANIFEST.read_text(encoding="utf-8"))
        manifest, programs = load_manifest(document)
    except (ManifestError, json.JSONDecodeError, OSError) as error:
        print(f"malformed differential execution corpus or manifest: {error}")
        return 2
    if args.print_generated is not None:
        sys.stdout.write(generate_program(manifest["generated"]["seed"], args.print_generated))
        return 0
    for note in stale_bases(programs, CHECKLIST.read_text(encoding="utf-8")):
        print(f"note: {note}")
    selected = [p for p in programs
                if (not args.origin or p.origin in args.origin)
                and (not args.case or any(c in p.ident for c in args.case))]
    if not selected:
        print("no programs selected")
        return 2
    if args.list:
        for p in selected:
            tags = []
            if not all(p.accepts.values()):
                tags.append("frontend-rejects=" + ",".join(s for s in SIDES if not p.accepts[s]))
            if p.refusals:
                tags.append("refusal-listed=" + ",".join(p.refusals))
            if p.divergence:
                tags.append("divergence-listed=" + ",".join(p.divergence["streams"]))
            print(f"{p.ident}: {p.origin} {p.label}" + (f" [{'; '.join(tags)}]" if tags else ""))
        print(f"{len(selected)} programs")
        return 0

    clang = args.clang or os.environ.get("CLANG") or shutil.which("clang") or "clang"
    v3_cli = args.v3 or (Path(os.environ["FREAK_DIFFERENTIAL_V3"]) if os.environ.get("FREAK_DIFFERENTIAL_V3") else None)
    if v3_cli is None:
        v3_cli = build_v3_cli(clang)
    if not v3_cli.resolve().is_file():
        print(f"V3.5 freak not found: {v3_cli}")
        return 2
    compiler = run_parity.find_compiler(args.compiler, clang)
    import build_v4
    WORK_ROOT.mkdir(parents=True, exist_ok=True)
    install = WORK_ROOT / "v3-install"
    shutil.rmtree(install, ignore_errors=True)
    installed = copy_adjacent_distribution(v3_cli.resolve(), install)
    shutil.rmtree(WORK_ROOT / "programs", ignore_errors=True)
    v4 = run_parity.Runner(compiler, clang, build_v4.host_target(), "bootstrap", keep=args.keep,
                           work_root=WORK_ROOT / "v4")
    v4.prepare_runtime()
    campaign = Campaign(V3Builder(installed, WORK_ROOT / "cache", clang), v4, WORK_ROOT, args.keep)

    started = time.monotonic()
    # One program first, alone: it fills V3.5's runtime object cache that
    # every later build then shares.
    outcomes = [campaign.run(selected[0])]
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
        outcomes += list(pool.map(campaign.run, selected[1:]))
    elapsed = time.monotonic() - started

    for o in outcomes:
        if o.status in FAILING or args.verbose:
            print(f"{o.status.upper()} {o.program.ident} ({o.program.label})" + (f": {o.note}" if o.note else ""))
            if o.status in FAILING or (args.verbose and o.status != "same"):
                for line in show_side("v3", o.v3) + show_side("v4", o.v4):
                    print(line)
                for side in SIDES:
                    detail = getattr(o, side).detail
                    if detail and o.status in FAILING:
                        for line in detail.rstrip().splitlines()[:12]:
                            print(f"    {side} | {line}")
    print()
    print("refusals (compiler, reason: programs):")
    table = refusal_table(outcomes)
    for (side, reason), idents in sorted(table.items()):
        print(f"  {side} {reason}: {len(idents)} ({', '.join(idents)})")
    if not table:
        print("  none")
    print("expected divergences (program: streams, basis):")
    listed = [o for o in outcomes if o.status == "divergence-expected"]
    for o in listed:
        print(f"  {o.program.ident}: {', '.join(o.differing)}; {o.program.divergence['basis']}")
    if not listed:
        print("  none")
    print()
    counts = {status: sum(o.status == status for o in outcomes) for status in STATUSES}
    for origin in ORIGINS:
        subset = [o for o in outcomes if o.program.origin == origin]
        if subset:
            print(f"{origin:<9} programs={len(subset)} " + " ".join(
                f"{status}={sum(o.status == status for o in subset)}" for status in STATUSES))
    ran_both = sum(o.v3.built and o.v4.built for o in outcomes)
    ran_v4_only = sum(o.v4.built and not o.v3.built for o in outcomes)
    print(f"V3.5/V4 differential execution: programs={len(outcomes)} ran-on-both={ran_both} "
          f"ran-v4-only={ran_v4_only} "
          + " ".join(f"{status}={counts[status]}" for status in STATUSES)
          + f" elapsed={elapsed:.1f}s")
    if args.json:
        args.json.write_text(json.dumps([{
            "program": o.program.ident, "origin": o.program.origin, "status": o.status,
            "note": o.note, "differing": list(o.differing), "seconds": round(o.seconds, 3),
            **{side: dataclasses.asdict(getattr(o, side)) for side in SIDES},
        } for o in outcomes], indent=2), encoding="utf-8")
    return 1 if any(counts[s] for s in FAILING) else 0


if __name__ == "__main__":
    sys.exit(main())
