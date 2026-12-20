# V3/V4 differential campaign

The campaign has two stages over one corpus:

- **Frontend** (`run_differential.py`, below): compares the shipping V3
  frontend with the V4 bootstrap frontend and stops after V4 TY. Its V4 probe
  program executes only to ask the compiler crates for diagnostics and phase
  counts; it never emits, links, or executes the source program under test.
- **Execution** (`run_execution.py`, see [Execution stage](#execution-stage)):
  builds and runs every program the campaign holds or generates with V3.5 and
  V4 and compares exit status, stdout and stderr.

Run the complete corpus from the repository root:

```powershell
python -u tests/v4_differential/run_differential.py build/freak.exe
```

Run one case or validate the closed manifest without invoking either compiler:

```powershell
python -u tests/v4_differential/run_differential.py build/freak.exe --case compatible-basic-task
python -u tests/v4_differential/run_differential.py --self-test
python -u -m unittest discover -s tests/v4_differential -p test_run_differential.py
python -u src/compiler/v4/tools/campaign_probe.py --self-test
```

The manifest self-test is compiler-free and exercises rejected schemas. The
unit tests are also compiler-free: fake bounded adapters exercise original-file
edits/deletions, snapshot tampering, byte identity, and source-bound reports. The
probe self-test is executable: it compiles and runs generated probes for an
opaque CRLF/Unicode/control-character source, a syntax negative, and a type
negative. On Windows it prefers `x86_64-w64-mingw32-clang`; an explicit
LLVM-MinGW compiler may be supplied with `--clang`.
The generated program reports both source byte length and the runtime's stable
word checksum; the adapter binds those to the exact requested UTF-8 bytes.

Before either frontend runs, each selected fixture is read exactly once into
an immutable byte buffer and a private, read-only temporary `input.fk`. Both V3
runs and the V4 probe receive that same snapshot, preserving Unicode, CRLF, and
control bytes without text normalization. Later edits or deletion of the
original fixture do not alter the comparison. Each case report includes its
original source label and the SHA-256/byte count of the captured input; V4's
digest, byte count, and checksum are validated against that captured buffer,
never a fresh read of the original fixture.

The harness checks snapshot integrity at adapter boundaries and before/after
each V3 process and the V4 probe process. Missing, replaced-by-nonregular-file,
or changed snapshot bytes are harness errors (exit 2), not expected diagnostics
or compiler mismatches. Read-only files and these checks guard against
accidental writes and persistent tampering; they are not a security sandbox
against a hostile same-user process that swaps and restores input between
checks. The V4 probe itself embeds the captured input once for both of its runs.

Each compiler runs twice. Acceptance, normalized diagnostic class, and its own
phase summary must be stable across the two runs. Phase counts are not compared
numerically between V3 and V4 because their representations differ.
V3 observations require the shipping `check` command's ordered completed-phase
markers and matching terminal success or syntax/type failure, with a consistent
exit status. Empty/no-op output, incomplete or duplicated phases, and generic
tool failures never count as successful compilation or expected syntax errors.
Both glyph and ASCII CLI output modes are accepted; timings are not compared.

Fixture category and compiler relationship are separate strict fields. Every
manifest declares the complete ordered category vocabulary, including phased
categories that do not have a fixture yet:

- Frontend bootstrap: `compatible`, `v4_extension`, and `negative`.
- Semantic expansion: `intentional_divergence`, `ownership`, `closures`,
  `aggregates`, `routes`, and `generics`.
- Native runtime: `control_flow` and `std_smoke`.

An unpopulated phased category must explicitly set `allow_empty` to `true`;
populated categories must set it to `false`. `compatible` accepts on both
frontends, `negative` rejects on both (with the expected diagnostic class), and
the two difference categories require their matching relationship.

Relationships are `equal`, `v3_only`, `v4_extension`, or
`intentional_divergence`. Every non-equal relationship requires a reason.

The declaration corpus adds eight cases to the original four bootstrap cases:

| Family | Cases | Expected frontend result |
|---|---|---|
| Shapes | `aggregates-shape-root-constant`, `aggregates-shape-field-type-mismatch`, `aggregates-shape-missing-field` | Both accept the complete, correctly typed root constructor; both reject the wrong field type and missing field with class `type`. |
| Fieldless routes | `routes-fieldless-legacy-separator`, `routes-repr-discriminant-division` | V3 rejects unsupported declaration syntax; V4 accepts the legacy case separator and represented integer division forms. |
| Invalid discriminant | `routes-repr-zero-divisor` | V3 rejects unsupported parameterized `repr`/variant syntax; V4 rejects the represented zero-divisor expression with class `type`. |
| Generic shapes | `generics-shape-root-constant`, `generics-shape-signature-arity` | V3 rejects generic declaration syntax; V4 accepts the explicit root constructor and rejects a signature supplying only one argument to `Pair<A, B>` with class `type`. |

Shape constructor negatives are root `fixed pilot` initializers so V4 checks
them during TY; ordinary task-body constructor diagnostics may arise later in
MIR and are outside this adapter. The generic arity negative is a signature
contract, and the zero-divisor negative retains `@repr(i32)` to activate the
represented-discriminant validator. V3 rejection classes reflect its shipping
frontend grammar boundary. This compares the acceptance and diagnostic class
of these exact declarations, not general V3/V4 type-semantic parity.

The harness does not inspect the resulting field types, generic substitution
environment, numeric discriminant values, or declaration spans. Those facts
retain their separate V4 semantic smokes. In particular, accepting `A = 4 / 2`
does not by itself prove that its value is `2` or that the following implicit
case has value `3`.

The manifest is closed over every `.fk` file below `cases/`. Runtime fields are
rejected while `capabilities.v4_native` is false: `cases.json` stays the
frontend contract. Exit values, stdout and stderr are compared by the
execution stage, whose own manifest is `execution.json`. Filesystem effects
and ownership/drop observations remain outside both stages.

The harness uses isolated temporary directories and applies per-process time,
process-tree memory, and output ceilings. V4 work must still be serialized with
other V4 compiler checks on the same host. The `V3/V4 frontend differential`
job in V4 CI builds the current V3 CLI in an isolated runner directory, runs
the executable probe contract, the complete frontend campaign, and then the
execution stage with the same V3 CLI.

The runnable fixtures added with the execution stage populate the
`control_flow`, `std_smoke`, `ownership` and `closures` categories and add one
aggregate program. All are accepted by both frontends except
`closures-capture-v4-only` (V3 has no closure grammar: `v4_extension`).

| Family | Cases | Execution result |
|---|---|---|
| Control flow | `control-flow-loops-break-continue`, `control-flow-when-word-and-int-arms`, `control-flow-recursion`, `control-flow-int-division-signs` | Same exit, stdout and stderr on both. The word `when` fixture found the V4 gap fixed with it (word literal arms). |
| Std smoke | `std-smoke-ascii-word-methods`, `std-smoke-interpolation`, `std-smoke-lists` | Same on both. |
| Documented differences | `std-smoke-word-units-non-ascii`, `std-smoke-num-printing`, `std-smoke-index-out-of-bounds` | Listed divergences: only the named streams differ. |
| Aggregates | `aggregates-shape-methods-nested` | Same on both. |
| Ownership | `ownership-move-then-reuse` | V3.5 runs it; V4 refuses the use after a move (bible 4.1), a listed refusal. |
| Closures | `closures-capture-v4-only` | V3 refuses (frontend expects it); V4 runs it. |

## Execution stage

```sh
python -u tests/v4_differential/run_execution.py                  # builds V3.5 freak and V4 first
python -u tests/v4_differential/run_execution.py --v3 path/to/freak
python -u tests/v4_differential/run_execution.py --case generated-007 --verbose
python -u tests/v4_differential/run_execution.py --list
python -u tests/v4_differential/run_execution.py --print-generated 7
python -u -m unittest discover -s tests/v4_differential -p test_run_execution.py
```

The corpus is every program the campaign holds or generates:

- `held`: every `cases.json` fixture;
- `probe`: the sources `campaign_probe.py --self-test` generates
  (`campaign_probe.SELF_TEST_SOURCES`);
- `generated`: deterministic programs from `generate_program()` (seed and
  count in `execution.json`; a fixed LCG, so the corpus never depends on the
  Python version). Each mixes signed integer division and remainder,
  branches, `when` over ints and words, `while`/`for each`/`repeat` loops,
  recursion, a list, a shape method and word building, and returns a
  computed exit status. `--print-generated N` shows one.

V3.5 is the shipping `freak build`: the CLI from
`packaging/cli-sources.manifest`, installed with its runtime and std as a
release lays them out (`--v3`, or `FREAK_DIFFERENTIAL_V3`, or built here from
the current V3.5 sources). V4 is built, given bootstrap root mode and linked
exactly as `tests/v4_parity/run_parity.py` does (its `Runner.build`). Both
programs run under the same time, memory and output bounds.

A program passes when both build it and the runs agree on exit status,
stdout and stderr. Everything else is decided by `execution.json`:

- A refusal is expected when the frontend manifest says that frontend
  rejects the program. Any other refusal needs an `expected_refusals` entry
  (`basis`, a `contains` substring of the refusal, `reason`). Every refusal is
  printed, grouped per compiler and reason.
- A difference needs an `expected_divergences` entry naming its `basis` (the
  bible decision, `row: <text>` from the release checklist, or
  `<document>.md section <n>`; the runner checks that a cited row or numbered
  section is still there) and the `streams` allowed to differ; the other
  streams must still match.
- A program that builds but whose run is stopped by a bound (time, memory or
  output) fails as `stopped`: its streams are incomplete, so nothing is
  compared.
- A build that ends without a diagnostic (a build bound, a compiler crash,
  no module, a failed link, a runner error, or a V3.5 `MISSION FAILED`,
  `LTO BUILD FAILED` or `PAYLOAD RESOLUTION FAILED` banner from the CLI's
  Clang and payload steps) fails as `broken`, even for a program the
  frontend manifest expects to be rejected.
- Both lists can only shrink: a listed divergence that now agrees, or a
  listed refusal that now builds, fails the run.

Current divergences: non-ASCII word units (bible decision 2), `num` printing
(`%g` against `%.10g`) and the index-out-of-bounds failure (V4's panic report
and exit 101). Listed refusals: the reuse-after-move fixture (bible 4.1) and
`v4-extension-named-lifetime`, whose `give back value` MIR refuses because a
borrowed return is written `give back lend value` (bible 4.3).
