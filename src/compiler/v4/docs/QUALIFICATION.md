# Qualification

What proves that V4 works, which command or CI lane runs each proof, and what
a change has to pass before it lands. A row in
[`RELEASE_CHECKLIST.md`](release/RELEASE_CHECKLIST.md) is ticked only with
evidence from these gates.

## The gates

| Gate | Command | Proves |
| --- | --- | --- |
| Structure and boundaries | `check_v4.py --fast` | crates exist in order, ASCII, every crate and fixture parses, the flattened crates type-check, crate boundaries and allowlists, snapshot and tooling inventories, every fixture transpiles |
| Executable smokes | `check_v4.py` (or `--smoke`, `--smoke-shard`) | each `tests/*.fk` fixture, linked with the crates, prints exactly its expected lines: per-stage facts, diagnostics, snapshots, invalidation, native programs |
| Guard regressions | `python -m unittest discover -s tests/v4_review_guards` | the checker's own guards still reject what they must |
| Conformance | `python -m freakc audit-conformance` | the bible, the audit doc and these docs still carry every pinned contract |
| Safety corpus | `tests/v4_safety/run_safety.py` | what V4 must accept, refuse with which diagnostic, or trap on (Meiya, bounds, numerics, FFI, `trust me`, ...) |
| Parity with V3 | `tests/v4_parity/run_parity.py` | `tests/suite` and the V3 legacy golden corpus build and run on V4 with V3.5's output; `parity.json` `expected_failures` can only shrink |
| Frontend differential | `tests/v4_differential/run_differential.py` | V3 and the V4 front end (through TY) agree on the shared corpus |
| Differential execution | `tests/v4_differential/run_execution.py` | every program the differential campaign holds or generates builds and runs with V3.5 (`freak build`) and V4 with the same exit status, stdout and stderr; `execution.json` divergences and refusals are reasoned and can only shrink |
| Self-host | `self_host.py --check-build` | stage 2 module byte-identical to stage 0; build checks pass on the stage 1 compiler |
| Typed module (B1) | `llvm_module_gate.py` | every example's module round-trips through the typed module byte for byte, on every target |
| In-process LLVM (B2) | `build_llvm_bridge.py --check --v4`, `llvm_inprocess_gate.py [--sanitize]` | bridge and Clang objects behave identically at O0 to O3, plain and under ASan |
| RAILGUN | `railgun/railgun_gate.py` | RAILGUN self-build fixed point, V3.5 rebuilt through it, every example matches Clang -O0 |
| wasm32 | `tests/v4_wasm_parity.py` | every example gives the same result natively and as wasm32 |
| Runtime helpers | `tests/v4_*_runtime.py`, `tests/v4_*_codegen.py` | runtime contracts and generated-code ownership, plain and sanitized |
| Language server | `tests/v4_lsp_server.py` | `freak-lsp` JSON-RPC contracts |
| Scaling | `v4_scale_bench.py --check` | task-count and long-body scaling stays inside its bounds |
| Locked bootstrap | `tests/v3_v35_bootstrap_native.py` via the "Locked V4 bootstrap" workflow | `freak bootstrap-v4 --locked` rebuilds the preview from the frozen source on all three platforms |
| Release bundle | `tests/v3_v4_bootstrap_ci.py --development-only` | the unlocked bundle the release ships builds, and `freak build/run/check --v4` work through it |

All commands run from the repository root; V4 scripts live in
`src/compiler/v4/`.

## What CI runs, and when

V4 CI is `.github/workflows/v4-ci.yml`, plus
`.github/workflows/v4-locked-bootstrap.yml` for the locked bootstrap.

- **Pull requests** run the Linux lanes: V4 fast, safety, parity, wasm, the
  frontend differential (with its execution stage), native arm64, the LLVM
  bridge (with RAILGUN), runtime helpers, the language server, benchmark
  instrumentation, self-host and the six
  executable smoke shards plus the three unit-snapshot lanes.
- **The merge queue** tests the exact commit that lands. It adds the
  macOS and Windows V4 fast lanes and the bridge on other hosts.
- **Nightly and manual runs** add everything else on macOS and Windows: the
  native backend lanes, runtime helpers, the language server and the Windows
  smoke lane.

`main` is protected and fed by a rebase merge queue; a change lands only when
its queue run is green. Required checks are set on the repository, not in
these files.

## When a change is done

- The gates that cover the touched code pass locally or in CI, at the PR
  head, on the platforms they run on.
- Every newly admitted form has an example or smoke with exact output, and
  every form that stays out is refused by name in a rejection table.
- Safety cases pin what the change must refuse.
- The owning doc and the checklist row say what landed, what stays refused
  and where the evidence is ([CONTRIBUTING.md](CONTRIBUTING.md)).

A green gate is evidence for what it ran, at the revision it ran. Speed and
memory claims need their own measurement (`benchmarks/v4/`), and a sanitizer
or platform result counts only for the head it ran on.

The rest of this doc is the record for `check_v4.py` itself.

## The check_v4.py harness

Run the V4 bootstrap checks from the repository root:

```powershell
python src/compiler/v4/tools/check_v4.py
```

The harness verifies crate existence/order, ASCII source, individual parser acceptance, flattened-crate type checking, and transpilation of every `src/compiler/v4/tests/*.fk` smoke fixture.

The bootstrap contract is now stricter: every `src/compiler/v4/tests/*.fk`
fixture must also appear in `EXECUTABLE_SMOKES` inside
`src/compiler/v4/tools/check_v4.py`. If a fixture exists without a runtime smoke
entry, the harness fails before transpilation.

The harness also machine-checks the 00-Unit crate boundaries: `freak_driver`
must stay out of snapshot/editor ownership, `freak_snapshot` must own the
wire formats and invalidation reports, and `freak_lsp` must remain a transport
wrapper instead of growing compiler fact storage.

It also locks the public 00-Unit inventories: the fixed snapshot section set,
the fixed invalidation report-field set and concrete-family/aggregate
classification, and the documented section restore endpoints must all stay in
sync with the implementation.

For faster local iteration, the harness also supports:

```powershell
python src/compiler/v4/tools/check_v4.py --fast
python src/compiler/v4/tools/check_v4.py --smoke "query invalidation"
python src/compiler/v4/tools/check_v4.py --smoke extern --smoke module
python src/compiler/v4/tools/check_v4.py --smoke-shard 1/6
python src/compiler/v4/tools/check_v4.py --smoke unit_snapshot_smoke
python src/compiler/v4/tools/check_v4.py --smoke unit_snapshot_const_smoke
python src/compiler/v4/tools/check_v4.py --smoke unit_snapshot_diff_smoke
python src/compiler/v4/tools/check_v4.py --smoke-exclude unit_snapshot --smoke-shard 1/6
```

- `--fast` keeps the full front-end and fixture-transpile coverage, but skips runtime executable smokes.
- `--smoke` narrows execution to matching runtime smokes by name, fixture file, or fixture stem.
- `--smoke-exclude` removes matching runtime smokes before shard selection; CI uses this to keep the unit-snapshot, unit-snapshot-const, and unit-snapshot-diff lanes out of the general shard matrix.
- `--smoke-shard INDEX/TOTAL` deterministically partitions the selected runtime smokes; CI uses it to fan the executable lane out without changing what each smoke proves.
- Full mode still remains the bootstrap gate; the harness now reuses runtime smoke transpiles and skips unchanged `clang` rebuilds when the generated C and runtime shim are identical.
