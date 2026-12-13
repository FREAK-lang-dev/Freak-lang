# Contributing to V4

The repository-wide rules (branches, pull requests, commit style, changelog
fragments, hardcoded values) are in the root
[`CONTRIBUTING.md`](../../../../CONTRIBUTING.md) and
[`AGENTS.md`](../../../../AGENTS.md). This page adds what is specific to V4.

## Before you start

1. **Find the row.** Almost every V4 change answers a row in
   [`RELEASE_CHECKLIST.md`](release/RELEASE_CHECKLIST.md) (tiers 0 to 8, or the
   A, B and Web lanes). Read the row: it names the scope, what stays
   refused, and the evidence it expects.
2. **Read the doc that owns the topic** (see the map in the
   [README](../README.md)), including its record section. Most surprises are
   already written down there.
3. **Check the bible.** `freak-full-bible.md` is authoritative, and section
   0.2 says whether a feature is implemented, partial or V4-only. If the code
   and the bible disagree, fix the code or amend the bible on purpose.

## Rules the checker enforces

`check_v4.py` fails the build when any of these break:

- **ASCII only** in crates, smoke fixtures, this README and `docs/*.md`.
- **Crate order and boundaries.** A crate calls only crates before it in
  `crate-sources.manifest`. `freak_mir` does not lower syntax, codegen does
  not call Meiya or read the drop plan, `freak_driver` owns no editor or
  snapshot storage, `freak_lsp` only wraps. Transitional exceptions (direct
  lexer and parser use in `freak_mir_build`, type-name lookups in codegen)
  are exact allowlists in `check_v4.py`: you may remove entries, never add.
- **Every fixture is registered.** A `tests/*.fk` without an
  `EXECUTABLE_SMOKES` entry fails before anything is transpiled.
- **Inventories stay in sync.** Snapshot sections, restore endpoints,
  invalidation report fields and tooling markers must match between the
  crates and these docs.

## Writing crate code

- Write **bootstrap-mode FREAK** that the seed chain can still build
  ([BOOTSTRAP.md](BOOTSTRAP.md)). Prefix every global and task with `v4_`.
- Start a new crate's `lib.fk` with a header comment naming what it owns and
  which crates it depends on. Add it to `crate-sources.manifest` only.
- Stage allocations in locals and publish them only when all succeeded;
  release what you allocated on every path.
- Diagnostic text is ASCII and must not contain `|`: records are
  pipe-separated. Prefer a message that says what is wrong and a help line
  that says what to do.
- **Refuse by name.** A form you are not lowering gets a named diagnostic or
  native-contract error and a line in the matching `*_REJECTED` table, never
  invalid LLVM.
- Mind the compiler's own memory: no character-at-a-time word building and no
  `out = out + part` loops on hot paths (see [RUNTIME.md](RUNTIME.md)).

## Recipes

**A language form.** Work the vertical slice in
[COMPILER-PIPELINE.md](COMPILER-PIPELINE.md): lexer, parser, HIR facts, TY,
MIR Build, Meiya, codegen (or a named refusal), editor and snapshot facts.
Add a smoke per layer you change, a native example under `examples/` when it
runs, and `tests/v4_safety` cases for what it must refuse.

**A smoke fixture.** Add `tests/<name>_smoke.fk`, then its `EXECUTABLE_SMOKES`
entry in `check_v4.py` (fixture, arguments, expected output lines). Run it with
`python src/compiler/v4/tools/check_v4.py --smoke <name>`.

**A native example.** A program in `examples/` is picked up by the module
round-trip, in-process bridge, RAILGUN and wasm gates automatically. Give it an
exact expected output in the `check_v4.py` native program list it belongs to.

**A tool or editor request.** Facts in the owning crate, every line format in
`freak_snapshot`, the method name and wrapper in `freak_lsp`, a smoke fixture.
The full steps are under "Crate boundary rules" in
[ARCHITECTURE.md](ARCHITECTURE.md).

**A runtime function.** Add it to the right `freakc/runtime/freak_v4_*`
source and header, give it a C probe and a driver under `tests/`, and wire the
driver into the "V4 native runtime helpers" CI job. A new runtime file goes
into `native-runtime.manifest`; that file is locked bootstrap metadata, so
update its hash in `bootstrap.lock` in the same change.

## Documenting the change

- Put the contract in the doc that owns the topic, in its record section:
  what is admitted, what stays refused by name, and where the evidence is.
- Tick or update the checklist row with its evidence (example program, gate,
  rejection table, safety cases).
- When a bible row moves from V4 to partial or implemented, update bible
  section 0.2 and `freak-conformance-audit.md` together, and add a check to
  `audit_conformance` in `freakc/auditor.py` so it cannot regress.
- `check_v4.py` and `freak audit-conformance` pin some sentences in these
  docs. `check_v4.py` reads the README and `docs/*.md` as one text;
  `freakc/auditor.py` names the doc each of its needles lives in. If you move
  or reword a pinned sentence, update its needle in the same change.
- User-visible changes add a `changelog.d/` fragment; others take the
  `no-changelog` label.

## Before you push

Run what proves your change ([QUALIFICATION.md](QUALIFICATION.md) has the
table). The usual minimum:

```sh
python src/compiler/v4/tools/check_v4.py --fast
python src/compiler/v4/tools/check_v4.py --smoke <the smokes you touched>
python -m freakc audit-conformance
```

Long runs (the full smoke set, `self_host.py`, the safety and parity suites)
take from minutes to about 20 minutes each. The merge queue runs the full set
on every platform before anything lands on `main`.
