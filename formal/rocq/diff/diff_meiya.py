"""Diff the proven Kernel FREAK checker against Meiya on tests/v4_safety.

For every safety case that fk2kernel.py can translate, this runs two
checkers on the same program:

  kernel  formal/rocq/extract/kcheck, the OCaml extraction of
          Checker.check_program (proven sound: check_program_sound)
  Meiya   the V4 compiler, lex through borrowck (codegen is ignored, as
          `expect: check` does in run_safety.py)

and sorts each case into one bucket (--fuzz N does the same for N programs
from gen_programs.py, where any disagreement fails the run):

  agree            both accept, or both reject
  kernel-only      the kernel rejects, Meiya accepts. Either Meiya misses an
                   ownership error (a soundness hole) or the kernel is more
                   conservative than V4 (for example it has no field-level
                   moves). Each one needs a look.
  meiya-borrowck   Meiya's borrow checker rejects, the kernel accepts. Either
                   Meiya is stricter than the proven rules or the translation
                   lost something.
  meiya-other      Meiya rejects before borrowck (types, literals, names):
                   rules the kernel does not model at all.
  crash            the V4 compiler crashed; always a failure.

Every case outside both "agree" and "meiya-other" must be listed in
expected_diffs.list with a one-line reason; an unlisted one fails the run,
and so does a listed one that no longer differs (so the list stays true).

    python -u formal/rocq/diff/diff_meiya.py                 # builds V4 and kcheck if needed
    python -u formal/rocq/diff/diff_meiya.py --compiler PATH --kcheck PATH
    python -u formal/rocq/diff/diff_meiya.py --report diff.md --json diff.json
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

HERE = Path(__file__).resolve().parent
ROCQ = HERE.parent
ROOT = ROCQ.parents[1]
SAFETY = ROOT / "tests" / "v4_safety"
WORK = ROOT / "build" / "rocq_diff"
EXPECTED = HERE / "expected_diffs.list"

sys.path.insert(0, str(HERE))
sys.path.insert(0, str(SAFETY))
import fk2kernel  # noqa: E402
import run_safety  # noqa: E402

# Stages that make up "check" in run_safety.py. Meiya is borrowck; the
# stages before it are where non-ownership rules (types, names) live.
CHECK_STAGES = ("lex", "parse", "hir", "modules", "resolve", "ty", "mir", "entry", "borrowck")


@dataclasses.dataclass
class Row:
    case: str
    expect: str
    kernel: str = ""        # accept / reject / out
    kernel_run: str = ""    # ok / wrong / timeout
    reason: str = ""        # out-of-fragment reason
    meiya: str = ""         # accept / reject
    meiya_stage: str = ""
    meiya_error: str = ""
    bucket: str = ""


def kernel_verdict(kcheck: Path, sexp: str, name: str) -> tuple[str, str]:
    WORK.mkdir(parents=True, exist_ok=True)
    path = WORK / (name.replace("/", "__") + ".sx")
    path.write_text(sexp, encoding="utf-8")
    proc = subprocess.run([str(kcheck), str(path)], capture_output=True, text=True, timeout=60)
    if proc.returncode != 0:
        raise RuntimeError(f"kcheck failed on {name}: {proc.stderr.strip()}")
    fields = dict(part.split("=", 1) for part in proc.stdout.split())
    return fields["check"], fields["run"]


def meiya_verdict(compiler: Path, target: str, case_path: Path) -> tuple[str, str, str]:
    proc = subprocess.run([str(compiler), str(case_path), target], capture_output=True,
                          text=True, encoding="utf-8", errors="replace", timeout=120)
    # A signal is a compiler crash, never a verdict, even after diagnostics.
    if proc.returncode < 0:
        return "crash", "", f"exit {proc.returncode}"
    compiled = run_safety.parse_compiler_output(proc.stdout)
    errors = [d for d in compiled.errors() if d.stage in CHECK_STAGES]
    if errors:
        return "reject", errors[0].stage, errors[0].message
    # A nonzero exit before borrowck reported anything is a crash too
    # (codegen refusals after a clean borrowck still exit nonzero and count
    # as accept).
    if proc.returncode != 0 and "borrowck" not in compiled.stages:
        return "crash", "", f"exit {proc.returncode}"
    return "accept", "", ""


def classify(row: Row) -> str:
    if row.kernel == "out":
        return "out"
    if row.meiya == "crash":
        return "crash"
    if row.kernel == row.meiya:
        return "agree"
    if row.kernel == "reject":
        return "kernel-only"
    if row.meiya_stage == "borrowck":
        return "meiya-borrowck"
    return "meiya-other"


def load_expected() -> dict[str, str]:
    expected = {}
    if EXPECTED.exists():
        for line in EXPECTED.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            case, _, reason = line.partition(" ")
            expected[case] = reason.strip()
    return expected


def build_kcheck() -> Path:
    subprocess.run(["make", "-C", str(ROCQ), "kcheck"], check=True)
    return ROCQ / "extract" / "kcheck"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--compiler", type=Path, default=None, help="prebuilt V4 compiler")
    parser.add_argument("--kcheck", type=Path, default=None, help="prebuilt kcheck")
    parser.add_argument("--case", action="append", default=None, help="only cases containing this")
    parser.add_argument("--report", type=Path, default=None, help="write a Markdown report")
    parser.add_argument("--json", type=Path, default=None, help="write a JSON report")
    parser.add_argument("--jobs", type=int, default=os.cpu_count() or 2)
    parser.add_argument("--fuzz", type=int, default=0, metavar="N",
                        help="instead of the corpus, diff N generated programs")
    parser.add_argument("--seed", type=int, default=0, help="first generator seed for --fuzz")
    args = parser.parse_args(argv)
    if args.fuzz:
        return fuzz(args)

    cases = run_safety.discover(None, args.case)
    rows: list[Row] = []
    todo = []
    for case in cases:
        row = Row(case.ident, case.expect + (f" {case.stage}" if case.stage else ""))
        try:
            sexp = fk2kernel.translate(case.path.read_text(encoding="utf-8"))
        except fk2kernel.OutOfFragment as error:
            row.kernel, row.reason, row.bucket = "out", str(error), "out"
        else:
            todo.append((row, case, sexp))
        rows.append(row)

    if todo:
        kcheck = (args.kcheck or build_kcheck()).resolve()
        clang = os.environ.get("CLANG") or shutil.which("clang") or "clang"
        compiler = run_safety.find_compiler(args.compiler, clang)
        target = run_safety.host_target()

        def work(item):
            row, case, sexp = item
            row.kernel, row.kernel_run = kernel_verdict(kcheck, sexp, case.ident)
            row.meiya, row.meiya_stage, row.meiya_error = meiya_verdict(compiler, target, case.path.resolve())
            row.bucket = classify(row)

        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
            list(pool.map(work, todo))

    # The soundness theorem, checked on every translated case: an accepted
    # kernel program never runs into a Wrong state.
    broken = [r for r in rows if r.kernel == "accept" and r.kernel_run == "wrong"]

    expected = load_expected()
    flagged = [r for r in rows if r.bucket in ("kernel-only", "meiya-borrowck")]
    unexplained = [r for r in flagged if r.case not in expected]
    crashed = [r for r in rows if r.bucket == "crash"]
    stale = sorted(c for c in expected if c not in {r.case for r in flagged})

    counts: dict[str, int] = {}
    for row in rows:
        counts[row.bucket] = counts.get(row.bucket, 0) + 1
    inside = [r for r in rows if r.bucket != "out"]

    print(f"{'case':<58} {'expect':<18} kernel   meiya")
    for row in inside:
        meiya = row.meiya + (f"@{row.meiya_stage}" if row.meiya_stage else "")
        mark = "" if row.bucket == "agree" else f"  <- {row.bucket}"
        print(f"{row.case:<58} {row.expect:<18} {row.kernel:<8} {meiya}{mark}")
    print()
    print("Rocq kernel vs Meiya: " + " ".join(f"{k}={v}" for k, v in sorted(counts.items()))
          + f" translated={len(inside)} of {len(rows)}")
    for row in unexplained:
        print(f"UNEXPLAINED {row.bucket} {row.case}: kernel={row.kernel} meiya={row.meiya}"
              f"@{row.meiya_stage} {row.meiya_error}")
    for case in stale:
        print(f"STALE expected_diffs.list entry {case}: the case no longer differs")
    for row in broken:
        print(f"SOUNDNESS kernel accepted {row.case} but its run went wrong")
    for row in crashed:
        print(f"CRASH the V4 compiler crashed on {row.case}: {row.meiya_error}")

    if args.json:
        args.json.write_text(json.dumps([dataclasses.asdict(r) for r in rows], indent=1) + "\n")
    if args.report:
        args.report.write_text(render_report(rows, counts, expected), encoding="utf-8")
    return 1 if (unexplained or stale or broken or crashed) else 0


def fuzz(args: argparse.Namespace) -> int:
    """Diff generated programs. Every ownership disagreement is saved under
    build/rocq_diff/findings with both verdicts and fails the run, so a
    Meiya change that breaks agreement is caught; triage it by hand."""
    import gen_programs
    kcheck = (args.kcheck or build_kcheck()).resolve()
    clang = os.environ.get("CLANG") or shutil.which("clang") or "clang"
    compiler = run_safety.find_compiler(args.compiler, clang)
    target = run_safety.host_target()
    gen_dir = WORK / "gen"
    findings = WORK / "findings"
    gen_dir.mkdir(parents=True, exist_ok=True)
    findings.mkdir(parents=True, exist_ok=True)

    def work(seed: int) -> Row:
        source = gen_programs.generate(seed)
        path = gen_dir / f"seed_{seed}.fk"
        path.write_text(source, encoding="utf-8")
        row = Row(f"seed {seed}", "generated")
        row.kernel, row.kernel_run = kernel_verdict(kcheck, fk2kernel.translate(source), f"gen/seed_{seed}")
        row.meiya, row.meiya_stage, row.meiya_error = meiya_verdict(compiler, target, path)
        row.bucket = classify(row)
        if row.bucket not in ("agree", "meiya-other"):
            (findings / f"seed_{seed}.fk").write_text(
                f"-- {row.bucket}: kernel={row.kernel} meiya={row.meiya}@{row.meiya_stage} "
                f"{row.meiya_error}\n" + source, encoding="utf-8")
        return row

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
        rows = list(pool.map(work, range(args.seed, args.seed + args.fuzz)))
    counts: dict[str, int] = {}
    for row in rows:
        key = row.bucket if row.bucket != "agree" else f"agree-{row.kernel}"
        counts[key] = counts.get(key, 0) + 1
    broken = [r for r in rows if r.kernel == "accept" and r.kernel_run == "wrong"]
    for row in rows:
        if row.bucket not in ("agree", "meiya-other"):
            print(f"{row.bucket.upper() if row.bucket == 'crash' else row.bucket} {row.case}: "
                  f"kernel={row.kernel} meiya={row.meiya}@{row.meiya_stage} {row.meiya_error}")
    for row in broken:
        print(f"SOUNDNESS kernel accepted {row.case} but its run went wrong")
    print(f"fuzz seeds {args.seed}..{args.seed + args.fuzz - 1}: "
          + " ".join(f"{k}={v}" for k, v in sorted(counts.items())))
    if args.json:
        args.json.write_text(json.dumps([dataclasses.asdict(r) for r in rows], indent=1) + "\n")
    disagreements = [r for r in rows if r.bucket not in ("agree", "meiya-other")]
    return 1 if (broken or disagreements) else 0


def render_report(rows: list[Row], counts: dict[str, int], expected: dict[str, str]) -> str:
    inside = [r for r in rows if r.bucket != "out"]
    out = ["# Rocq kernel vs Meiya on tests/v4_safety", "",
           f"Translated {len(inside)} of {len(rows)} cases. "
           + ", ".join(f"{k}: {v}" for k, v in sorted(counts.items())), "",
           "| case | expect | kernel | Meiya | bucket | note |", "|---|---|---|---|---|---|"]
    for r in inside:
        meiya = r.meiya + (f" @{r.meiya_stage}" if r.meiya_stage else "")
        note = expected.get(r.case, "") or (r.meiya_error if r.bucket == "meiya-other" else "")
        out.append(f"| {r.case} | {r.expect} | {r.kernel} | {meiya} | {r.bucket} | {note} |")
    reasons: dict[str, int] = {}
    for r in rows:
        if r.bucket == "out":
            key = r.reason.split(":")[0]
            reasons[key] = reasons.get(key, 0) + 1
    out += ["", "## Not translated yet", "", "| reason | cases |", "|---|---|"]
    out += [f"| {k} | {v} |" for k, v in sorted(reasons.items(), key=lambda kv: -kv[1])]
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    sys.exit(main())
