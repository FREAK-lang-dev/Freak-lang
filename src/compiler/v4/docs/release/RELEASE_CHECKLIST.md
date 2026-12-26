# FREAK V4 release checklist (revision 4.0)

Revision 4.0 records the maintainer's plan of 2026-12-24 and reconciles
status against `main` at `1a379cf4`; see "What changed in revision 4.0"
below.

Revision 3.5 reconciled status on 2026-10-22 against `main` at `10f53f8`;
see "What changed in revision 3.5" below.

Revision 3.4 reconciles status only, on 2026-10-22 against `main` at
`448a81e`; see "What changed in revision 3.4" below.

Revision 3.3 reconciles status only, on 2026-10-13 against `main` at
`525114fc5441c59481eb93067aeec8abee99d9be`; see "What changed in revision
3.3" below. Everything else in this header is the revision 3.2 record.

Revision 3.2 was reconciled on 2026-10-05 against merged `main` at
`2b62e1cb1674336f52c3310a7dbf2e177d566a81`. PR #145 and PR #146 are
merged. PR #146 preserved its 17 commits through rebase merge; its reviewed
head `c3e7d00b9ee26db98f09bf187c3877ff8392357f` has the same tree as this
main checkpoint. PR #143 used a regular merge preserving all 249 original
commits; its reviewed head `4ddde2d47303358d69f34f616fedd7a0827e2ea5`
matched merge `116dae0ddea810252f1ad8af0ac71fddc0594c2f`. Historical
observations below retain their actual source and execution pins.

Sources: `main` itself, PR #143, `BACKEND_CHECKPOINT.md`,
`docs/bootstrap-map.md` (phases A to F), every V4-tagged missing or partial
row in `freak-conformance-audit.md`, the V4 README,
`freakc-v4-00-unit-architecture.md`, the post-HIR architecture roadmap, and
the TY / TIR / MIR split plan.

Sizes are judgment calls: **S** hours, **M** a day or two, **L** about a
week, **XL** more. "Front done" means V4 already carries the feature through
parse, HIR, TY, MIR, Meiya and editor facts, so only native lowering is
missing.

## Delivery target and reconciled evidence

The maintainer selected **Preview first (Tier 1), then V3 replacement**.
Revision 3.1 adds A0, A1 and A4 to the replacement prerequisites. Revision
3.2 adds the separate V3.5 and deferred backend delivery lanes. Capability
and architecture work proceed in bounded lanes; strict root scope remains
the default and compiler initialization requires explicit per-file bootstrap
compatibility. Integer overflow produces a runtime error at every optimization
level; Word indexing and slicing use character semantics. The public release
is `0.15.0` "Maverick" (2026-10-12, PR #172), built and shipped by the V3
toolchain; it is the V3.5 delivery, not a V4 line. No V4 version bump or
release tag is authorized by this checklist.

All [20 V4 jobs](https://github.com/FREAK-lang-dev/Freak-lang/actions/runs/37239273024)
and [six shipping jobs](https://github.com/FREAK-lang-dev/Freak-lang/actions/runs/37239273042)
passed at `4ddde2d`, including Linux, macOS and Windows. Independent source,
current-head CI and actual postmerge history reviews are CLEAR. All twelve
review threads were resolved. These are reviewed-head hosted checks plus an
identical-tree merge proof, not a separately executed postmerge workflow.
Earlier Word715@`4e3847c`, Sum76/native30@`2ece941`, typed439@`376e477` and
focused19@`bea7372` receipts retain their actual revisions and qualified input
transfers. Green gates do not prove renewed speed or asymptotic growth rates.

Checked capability rows below cover the admitted owned-Word and closed scalar
Sum slices. General aggregates, panic-path cleanup (landing pads),
self-hosting, full V3 parity and distribution remain open.
The private C panic-context proof establishes only its helper ABI scope.

Revision 3.1 first batch landed in merged PR #145:

1. A0: the registered guard enforces the documented `freak_mir`
   authority/construction boundary.
2. Training-session caps use condition-first tests, a distinct counter and an
   increment epilogue used by `continue`; existing diagnostics are preserved.
3. Fully returning ordinary conditional chains close before MIR publication.
   Later source retains its diagnostics, and same-line return/call statements
   following a chain are processed separately.

The native gate runs 26 programs at O0/O2/O3: 78 executions in each of the
plain and mandatory ASan/UBSan modes. Seven adverse compiler/snapshot contracts
and six ownership-audit controls pass; the sanitizer run additionally proves
both sanitizer diagnostics. Plain `9fa1827` used 247 guarded jobs; sanitized
`0909760` used 250, each conserving 44 input hashes. Independent raw-output,
physical-artifact and source reviews are CLEAR. Local MIR coverage is 83 fixtures
and 144 process cases: 62 unchanged prefix cases at `0909760`, then 82 passing
cases at `bee80ac` after correcting three removed-join metadata expectations.
The original run retains its failure receipt for those stale expectations; the exact
source/registration transfer and disjoint coverage are independently verified.
PR #145 completed its registered Linux/macOS/Windows checks before merge.
PR #146 completed all [20 V4 jobs](https://github.com/FREAK-lang-dev/Freak-lang/actions/runs/37336872913)
and [six shipping jobs](https://github.com/FREAK-lang-dev/Freak-lang/actions/runs/37336873287)
at reviewed head `c3e7d00b`, with no unresolved review finding. Its local
181-case affected gate ran at `d4bd6779`; independent review qualified the
four-file documentation delta to `c3e7d00b`. The identical-tree rebase merge
qualifies those inputs to `2b62e1cb`; it is not a new postmerge execution.
These results do not complete the preview or the release checklist.

The remaining correctness rows and A4 Runtime MIR transform stay separately
tracked. The reviewed U0 unwind plan must integrate with A4 ownership facts;
new cleanup policy must not be added to codegen.

## What changed in revision 4.0

Plan and status reconciliation; seven rows added, no tier or line changes.
Checked on `main` at `1a379cf4` (2026-12-24).

- **The remaining work has an order** (maintainer plan, 2026-12-24). It is
  the table under "Order of the remaining work".
- **Seven rows are new.** `oni` green tasks and a conformance audit rebuilt
  for V4, which 1.0 depends on (tier 5), the snapshot code
  (tier 6), editor errors from V4 (tier 7), closing the security review's
  "Before the claim" list and `trust me` around `extern` calls (tier 8), and
  the check that stops type-name reads from growing (A2).
- **Decided by the maintainer.** V4 replaces V3 at New Year as 0.17.0
  "Takemikazuchi". The safety holes are fixed before anything says "memory
  safe". The `compiler-v3-final` tag waits until V3.5 is sealed, around
  March 2027. A2 does not block the replacement (decision 8 closed).
- **Settled by the bible.** Compiler annotations and `xm3` follow the bible
  where the original V4 spec says otherwise.
- **Since 3.5, tiers 1 to 4 and A4 are finished.** A1 has one row left, for
  after New Year. The checklist went from 80 of 334 rows done to 240 of 372.
  The Replaces V3 line has 8 rows open, 7 in tier 8 and 1 in A1. Two of
  them wait until after the switch.

## What changed in revision 3.5

Status reconciliation; one tier 1 row added, no tier or line changes.
Checked on `main` at `10f53f8` (2026-10-22).

- **All five tier 1 rows open at 3.4 are closed.** PR #220: `main` follows
  V3 (no parameters; int, void or never return), and the error is named on main's
  span before codegen. The tier 4 surface sweep built 27 V3 forms and found
  no silent miscompile. The parser now names the 14 forms V4 does not lower
  yet. PR #222: default `panic` ends the main sortie (exact `PANIC:` report,
  output flushed, exit 101), and landing pads move to the tier 5 panic row
  (maintainer decision, 2026-10-22). PR #221: compile time is within 15% of
  V3 at about 1,000 lines and 2.4x to 6x faster above 3,227 lines. The #161
  sibling-loop pattern drops from over 300 s to 0.65 s at 64 loops. TY
  grows 1.9x to 2.3x per doubling (0.437 s at 22,403 lines).
- **One tier 1 row remains**, added by #221: sibling-loop bodies are still
  5x to 6.5x slower than V3 (owned Word locals × CFG edges).
- **Pipe precedence is settled** as loosest. The maintainer confirmed it on
  2026-10-22, and this revision drops the "switch if preferred" note.

## What changed in revision 3.4

Status reconciliation only; no scope, tier or line changes. Checked on
`main` at `448a81e` (2026-10-22), 55 commits after `525114f`.

- **Tier 1 decisions landed.** PR #217 names `0xFF`, other non-decimal
  literals and unknown names/tasks with spans. PR #218 carries the
  maintainer's 2026-10-21 decisions: a task with no return type is
  `-> void` (decision 13 closed), `|>` lowers to a call (decision 9 closed),
  and num never narrows to an integer implicitly; `.to_int()`, `.to_uint()`
  and `.to_tiny()` convert explicitly. Narrowing is rejected in every TY
  compatibility path, including shape fields and generic matching. Five
  tier 1 rows remain open: compile-time overhead, the tier 4 surface sweep,
  TY scaling, `main` with parameters, and panic unwind.
- **Pipe precedence** is loosest (`1 + 2 |> f` is `f(3)`, and
  `m or else 0 |> f` pipes the whole fallback). V3's postfix parse read the
  first as `1 + f(2)`. The migration note records it.
- **0.15.1 released** on 2026-10-18 (V3.5 lane, Windows registry fixes,
  registry Hangar). #177 stays open for what 0.15.1 did not finish.
- **freak-lsp** (tier 7) is on `main` (`9db1476`, `dfc9bec`) as the row
  already recorded. It is still not packaged in release archives.
- **PR #149 merged** (`286f522`), closing #148. #124 and #169 are closed too.
  New V4-relevant issues are in the tracked-issues table.
- **Committed build outputs**: six remain, at different paths from the ones
  the tier 8 row named. The row now lists them.

## What changed in revision 3.3

Status reconciliation only; no scope, tier or line changes. Checked on
`main` at `525114f` (2026-10-13), where shipping
[CI](https://github.com/FREAK-lang-dev/Freak-lang/actions/runs/38386499688),
[V4 CI](https://github.com/FREAK-lang-dev/Freak-lang/actions/runs/38386499768)
and the [locked V4 bootstrap](https://github.com/FREAK-lang-dev/Freak-lang/actions/runs/38386500074)
all passed. Merged since revision 3.2: #147 (checked integer speed, already
recorded above), #150 (native V3 builds the locked V4 preview), #155 and #159
(V3.5 prerelease semantics, V4 binding immutability), #162 (V4 `while` and
`repeat while`), #172 (release 0.15.0) and the 0.15.0 release-recovery CI
fixes #174, #176 and #181.

The open tier 1 correctness rows were re-run with `build_v4.py` at `525114f`
(Linux x86_64, Clang 18):

| Repro | Result at `525114f` | Row |
|---|---|---|
| `fixed pilot fuel = 50` then `fuel = 75` | rejected: `fixed pilot cannot be modified` | ticked |
| inner-block `pilot x` shadowing an outer `x` | builds; inner prints 2, outer returns 1 | ticked |
| `pilot x = 1` then `x = 5` | builds, exits 5 (pilots mutable by default) | decision 14 closed |
| `check result r { ok(v) -> ... err(e) -> ... }` | builds and runs | V3.5 row ticked |
| `repeat while` and bare `while` | build and run | V3.5 row split and ticked |
| `3 \|> inc \|> dbl` | `native rvalue not yet supported: Unknown` | still open |
| `pilot n: int = 2.5` | builds, exits 2 (silent truncation) | still open |
| `0xFF` | `native rvalue not yet supported: Unknown` (no longer read as 0) | still open, text updated |
| unknown name, unknown task call | `native type not yet supported: unknown`, no span | still open |
| `task greet() { ... }` | `native type not yet supported: unknown` | still open |
| `task main(args: List<word>)` | `native type not yet supported: List<word>` | still open |
| `for each i in 0..4`, `repeat 4 times with i`, C-style `for` | rejected (Meiya resource error, or unknown native type) | V3.5 row ticked (December) |

Other changes: the tier 8 CI row is ticked; decisions 12 and 14 are closed
by the maintainer-approved V3.5 semantics in #155 (confirm on review); a
"Tracked issues" section maps open GitHub issues to rows. The 0.15.1 tracker
#177 is V3 work and moves no V4 row; it ranks the V4-only issues separately.

## What changed in revision 3.2

The incoming revision used repository `8ffb3895` and observed PR #146 at
`c3e7d00b` while it was open. It has since merged at `2b62e1cb`. The
historical measurements remain below; completed rows are reconciled against
the final pinned report and merge evidence above. Four planning changes:

- **Backend delivery lane (B0 to B5) added**, from the in-memory LLVM
  proposal and the maintainer's direction on it: one `freak` binary with
  LLVM and LLD built in, Clang removed from user builds where the platform
  allows, the text backend kept as the bootstrap and reference path. The lane
  is deferred behind A4 and self-hosting, except B0, which is small and can
  start any time. It is in none of the release lines below.
- **Tier 1 speed rows re-measured at `8ffb3895`** while the workers are on
  them: generated code is 3.4x slower than before the Word merge on a hot
  integer loop, and MIR Build is super-linear on long bodies as well as Meiya
  and codegen (new row).

- **PR #146 checked** (compile-time scaling). On its head, long bodies at
  8,243 lines take 3.1 s against 13.1 s on `main`, growth for 4x the lines
  is 4.1x, emitted LLVM is byte-identical for three large fixtures, and 48
  programs behave identically. The measured scan repairs are now ticked after
  merge; the broader compile-time/V3 comparison remains open. The final
  [three-run report](../../../../../benchmarks/v4/compiler_superlinear_speed.md)
  records 13.011 -> 2.922 s and exact module/native equivalence across 33
  measured pairs. PR #146 does not change generated-code speed.
- **V3.5 lane added** as a pointer to its own plan
  (`freak-v3.5-bootstrap-packages-http-plan.md`), with the three things it
  obliges V4 to do.

Why the lane is deferred, measured at `8ffb3895`: LLVM parses the text V4
emits in 0.10 to 0.15 s (1.1 to 2.7 MB of `.ll`, 8,243 to 22,403 source
lines), against 12 to 20 s inside V4 for the same programs. Removing the
reparse would recover about 1% of a build. The case for the lane is
structure, target knowledge, debug information and packaging. At that
historical pin, `freak_mir_transform` does not exist and codegen calls Meiya
nine times. The referenced V3.5 and in-memory LLVM proposal files were not
present at the reconciled repository checkpoint; their new lane pointers are
retained as planning inputs, not implementation evidence.

The bounded Tier 1 signed-int64 speed batch is implemented on this branch,
with actual local execution at `d31c096` recorded in the
[matched runtime report](../../../../../benchmarks/v4/int_checked_speed.md).
The original numerical gate passes 150 native executions and 141 compiler
contracts per plain/sanitized mode. The new gate proves dynamic boundaries,
ordered effects, short circuit, real helper negatives and retained optimized
loops; five 100M samples give 4.48x at O2 and 4.75x at O3 against the checked
V4 baseline. These guarded wall times include startup/capture/logging and are
specific to this loop/host. Its checked rows mean implemented and locally
qualified; current-head Linux/macOS/Windows CI and review remain delivery
gates before PR readiness. B1 to B5 stay gated behind A4 and self-hosting.

## What changed in revision 3.1

Corrections found while writing Part I of The Freak Book, where every V4
statement is a program run at a pinned commit. Checked on `main` at
`7c9a1f3c` (11 commits after the revision 3 baseline; the code involved is
unchanged between the two) and on PR #143 at its current head `44f63bc4`.
Those are the incoming document's historical pins. The reconciled dispositions
above use the final reviewed head `4ddde2d` and merged `116dae0` instead.

- **A tier 0 tick was wrong.** `training arc ... max N sessions` runs
  natively, but the session cap is never enforced. The tick is split and
  the cap is a tier 1 correctness item.
- Eight more tier 1 correctness items. The one that will bite first: an
  `if` / `else if` / `else` chain in which every branch gives back does not
  build. The others: a num silently truncated into an int, `0xFF` read as 0,
  `fixed pilot` not enforced, unknown names reported only by codegen, tasks
  without a return type, `sessions` as a pilot name, and inner-block
  shadowing.
- One tier 4 item: the scalar conversion methods (`to_num()` and the rest).
- `with growth` (tier 3) is ticked: it runs natively and its mutation check
  rejects a stalled body.
- Three open decisions added (12 to 14) and one migration note (tier 8).

## What changed in revision 3

- The TY / TIR / MIR split plan is folded into the architecture lane:
  a `freak_mir` guard (A0), `freak_mir_transform` (A4), an ephemeral TIR
  view (A2), and `freak_ty_build` deferred behind a decision (A5).
- **A1 was undercounted.** Revision 2 counted syntax reads in MIR Build
  only. `freak_ty` also sits past HIR and reads tokens. The corrected total
  is 323 token reads (200 in MIR Build, 123 in TY), plus 42 stream and tree
  identity checks, 41 of them in TY.
- The architecture lane now has an order, and `freak_mir_transform` is
  first in it, because PR #143 put drop placement inside codegen.
- Tier 1 carries the PR #143 merge blockers from handoff 7 and marks which
  word items already run on that branch.
- Corrected a claim from revision 2: Meiya is super-linear on long bodies
  on `main`, not only TY.

Revision 2 (2026-10-04, `59a27d4`) added the architecture lane, moved tier 1
scaling to done, and recorded the `|>` finding.

## Where the release line could sit

| Line | Tiers | What you can honestly call it |
|---|---|---|
| Preview | 1 | V4 runs real programs that compute and print |
| Self-hosted | 1, 2 | V4 compiles V4 |
| Replaces V3 | 1 to 4, 8, A0, A1, A4 | "V4 release": everything V3 ships today, on the new compiler |
| Bible-complete | 1 to 8, A0 to A4 | The 1.0 the audit describes |
| V3.5 (on the V3 toolchain) | its own plan | V3 builds V4 natively, real packages, loops, an HTTP floor. Shipped as 0.15.0 on 2026-10-12 and 0.15.1 on 2026-10-18; unfinished promises stay tracked in #177. Gates no V4 line; adds the V3.5 rows below |
| Self-contained toolchain | B0 to B4 | One binary with LLVM and LLD; no Clang for users where the platform allows. After Replaces V3; gates no other line |

The replacement line follows `docs/bootstrap-map.md`: self-hosting, shipped-V3
language/runtime/tooling parity and preservation tests must hold. It does not
require the concurrency and advanced bible features V3 never shipped. One
thing V3.5 ships is excepted and does not gate the line: `oni` green tasks
(TeRiRi, 2026-12-24; tier 5, native since 2026-12-26). Phases
A to F describe the broader bible-complete target.

## Two lanes

The roadmap orders all architecture work before any new capability.
Followed literally, V4 would compile no program it cannot compile today for
that whole stretch. This checklist runs them as two lanes instead:

- **Capability lane**: tiers 1 to 4, in order. Each step makes a new
  program compile and run.
- **Architecture lane**: A0 to A5 below, in bounded slices, in parallel.

One rule joins them: **every new native capability lands with its sealed
MIR fact and its Meiya fact. Codegen never infers meaning or ownership.**
The merged Word slice still places drops in codegen and has eight direct
Meiya call sites at `116dae0`; A4 repays this ownership boundary debt.

How the two planning documents map onto this checklist:

| Roadmap | Split plan | Here |
|---|---|---|
| | Phase A, M1: formalize the MIR split | A0 |
| M1 No syntax past HIR | Phase C, M3 | A1 |
| M2 No type text past TY | Phase D and E, M4 and M5 | A2 |
| M3 Seal MIR semantics | Phase G, M6 | A3, plus the lane rule |
| M4 Meiya ownership contracts | Phase H, I, J; M7 and M8 | A4 |
| | Phase B, M2: `freak_ty_build` | A5 (deferred) |
| | M9 inference and solver split, M10 persistent TIR | not planned |
| M5 Aggregate and word backend | | Tier 1 words, tier 3 aggregates |
| M6 ABI completion | | Tier 3 "C ABI" |
| M7 Monomorphization | | Tier 3 "Methods and generics" |
| M8 Self-hosting | | Tier 2 |

Both documents' anti-rewrite rule stands: no new persistent IR unless the
existing chain provably cannot express the fact. TIR stays a view.

## Order of the remaining work (maintainer plan, 2026-12-24)

The tiers say what belongs together. This table says what comes when; each
entry has its row in the section named.

| When | What | Row |
|---|---|---|
| Before V4 replaces V3 at New Year | The Replaces V3 rows that gate the switch, with the safety fixes and `trust me` around `extern` calls. The last A1 row and the `compiler-v3-final` tag come later | Tier 8 |
| Before New Year | Editor errors come from V4 once it is the default | Tier 7 |
| After Christmas (done) | `oni` green tasks | Tier 5 |
| After `oni` | Annotations as the bible has them, and `xm3` | Tiers 5 and 6 |
| After those | Snapshot code: disk cache or trim | Tier 6 |
| After New Year | Overdrive V4 edition, TeRiRi's own: `TypeId`, real arenas and interning, no numbers packed into text | A2 and tier 6 |
| After the bible review (starts the week after Christmas) | Rebuild the conformance audit for V4, one tested row per bible rule; 1.0 depends on it | Tier 5 |
| Around March 2027 | Seal V3.5, then the `compiler-v3-final` tag | Tier 8 |

## Tier 0: done

- [x] Lexer, resilient parser, HIR, resolve, TY, MIR, Meiya, editor, snapshot, LSP facade (22 crates, 58,712 lines, 318 smokes)
- [x] Token-boundary index (HIR 1060x, TY 138x, MIR build 488x at 1,403 lines)
- [x] Scalar locals, mutation, compound assignment, scoped bindings, control flow
- [x] Short-circuit `and` / `or` with ordered evaluation
- [x] Numeric conversions, float and unsigned arithmetic
- [x] Scalar associated impl methods with named arguments
- [x] Raw-pointer read/write coercions
- [x] LLVM module assembly, `build_v4.py`, native link on Linux x86_64
- [x] Literal `say` with escapes and UTF-8; C entry wrapper and argument setup
- [x] FFI surface checks: calling conventions, `@layout`, `@repr`, variadics, callbacks, `link=`, `@link_name`
- [x] Module assembly memory: collected pieces joined once
- [x] Per-body line concatenation in codegen
- [x] Name indexes for TY signature lookups (alias, route, shape, type)
- [x] Indexes for HIR task-param owner and record lookups
- [x] Index for resolve symbol lookup
- [x] Scaling guard: benchmark lane in CI; 22,403 lines complete in 6.3 s at 597 MiB
- [x] `--compiler-opt 0|1|2|3` for the V4 tool build in `build_v4.py`
- [x] Handoff 6 correctness: nested counted loops, literal delimiters, zero-argument callbacks, bool synonyms, diagnostic restore, empty-file reads
- [x] Named errors for every unsupported native rvalue, place and type (no invalid LLVM published)
- [x] Duplicate LLVM body symbols rejected before publication, with and without callbacks
- [x] Extern symbol collisions with bodies, literals and `main` rejected by name
- [x] C boundary fence: only pointer-sized integers, floats, void and raw pointers admitted; other C widths fail by name (tier 3 now admits the C integer widths on extern declarations, variadic calls, `@extern_callback` signatures and extern function pointer types; FREAK-side positions keep this fence)
- [x] Build refuses an output path that names the input source
- [x] Extern-member return types as HIR facts (HIR snapshot v10)
- [x] `repeat N times` on scalars, native
- [x] `training arc until cond max N sessions` on scalars, native; the cap and shared `continue` increment are verified in the revision 3.1 batch
- [x] `when` on integer literals, native
- [x] `fix/v4-backend-scaling` merged to `main`
- [x] `freak_mir` holds no lowering code and no forbidden upstream/later-stage references; A0's registered guard is implemented

## Architecture lane

Unless qualified below, historical progress numbers are from `9d6270c5`.
The A1 source-text inventory was refreshed against merged `116dae0`; its
syntax-facing helper calls are counted separately from identity checks.
Performance observations retain their original source pins.

Order:

1. PR #143 is merged at `116dae0`; its 249 original commits are preserved.
   New crate work starts from this actual merged baseline.
2. A0, the `freak_mir` guard. Hours.
3. A4, starting with `freak_mir_transform`.
4. A1, counting TY as well as MIR Build.
5. A2, then the TIR view on top of it.
6. A5 decision.

A3 has no slot of its own; the lane rule finishes it as capabilities land.

### A0: `freak_mir` is an authority, not a lowering engine (split plan phase A)

`freak_mir` makes no lexer, parser, expansion, HIR or Resolve calls and defines
no lowering tasks. The registered A0 guard now keeps that boundary enforced.

- [x] **S** Exact guard in `check_v4.py`: `freak_mir` may not reference `v4_lex_`, `v4_parse_`, `v4_expand_`, `v4_hir_`, `v4_resolve_`, `v4_borrowck_` or `v4_codegen_`; builder-owned task references are rejected as well. Registered boundary checks and adverse direct/function-valued controls pass
- [x] **S** Document the `freak_mir` / `freak_mir_build` contract in the V4 README (who owns ids, records, snapshots; who owns lowering)

### A1: no syntax past HIR (roadmap M1, split plan phase C)

No crate past HIR reads a token any more. MIR Build, TY, MIR, Meiya and
codegen name no lexer, parser, token-kind or expansion helper, and
`check_v4.py` holds each of those lists at empty.

| Crate | Lexer, parser, token-kind and expansion references before | Now | Questions put to HIR instead |
|---|---|---|---|
| `freak_mir_build` | 652 | 0 | 739 |
| `freak_ty` | 233 | 0 | 223 |
| `freak_editor` | 172 | 15 (the text cache and its query key only) | 116 |

"Before" is `d48e12e4`; each number counts every reference outside comments,
so it is larger than the call-only counts earlier revisions quoted.

How it works: `freak_hir` owns how source reads. Its source forms
(`v4_hir_form_*`, `_ctor_*`, `_expr_*`, `_call_*`, `_place_*`, `_stmt_*`,
`_loop_*`, `_arc_*`, `_pattern_*`, `_literal_*` and `_closure_*`) take a
stream and a pair of positions and answer a question about that region: where
a call's arguments open, what a constructor head names, which member a place
ends in. The scans that search for literal text (`v4_hir_form_scan_*`) are
private to HIR, and the cursor and doc-comment readers (`v4_hir_cursor_*`,
`v4_hir_doc_*`) are for the editor alone; `check_v4.py`
(`source_form_violations`) rejects either anywhere else. Readers of stored
declaration facts may not fall back to a source form.

What this does not do: the forms are worked out when asked. Expression and
statement facts are not stored in HIR or in its snapshot, and MIR Build still
holds source positions and steps from one to the next (`v4_hir_form_next`, 85
calls). That departs from the migration rule below, which wanted stored facts.
The compiled output is the same either way, and restoring a HIR snapshot
already needs its token stream. Storing them is the open row at the end of
this section.

The driver, session, snapshot and LSP crates also call the lexer and parser.
Those are source-facing by design and are not counted here.

The migration rule for declaration facts: pick one bounded family, store
normalized facts in HIR, snapshot and restore them, expose accessors, make
the consumer use them, add a guard, remove one allowlist entry.

- [x] **S** Add an exact, shrinking allowlist for `freak_ty`, like the one MIR Build has (`TY_TRANSITIONAL_DIRECT_DEPENDENCIES` in `check_v4.py`; adverse controls in `tests/v4_review_guards/test_architecture_lane_guards.py`)
- [x] **M** Impl return declarations as HIR facts. HIR lowers the `task` members of every impl and doctrine body into method facts (name, segment span, return form, declared return type and span; `v4_hir_method_*`), snapshotted as `hir-method-owner`/`hir-method` records (format `freak-hir-snapshot-v13`). TY's impl method count, bounds, name and return read them, and its method-bounds cache no longer walks the body. Only arrow shorthand still infers a return from the expression after `=>` (`v4_ty_hir_method_arrow_return_fallback`). `check_v4.py` rejects a TY method reader that walks member tokens or rebuilds a declared type.
- [x] **M** Doctrine return declarations as HIR facts. Same method facts as impls: TY's doctrine method count, bounds, name, return type and return span read HIR. Both method rows left the task-return token fallback allowlist in `check_v4.py`.
- [x] **M** Non-ordinary parameter signatures as HIR facts. Extern members: HIR lowers each member's parameters (name, mode, lifetime, surface type, and the type, segment and name spans; `v4_hir_extern_param_*`) and snapshots them as `hir-extern-param` records (format v14). The token fallback is gone: HIR adds a parameter owner for every parsed task (empty, with a diagnostic, for a malformed list), so no signature reached it (probed across the whole `--fast` fixture set), and a signature with neither HIR arm now has no parameters. `check_v4.py` rejects any token read in the `v4_ty_signature_param_*` readers and any `v4_ty_nonordinary_signature_param_*` task
- [x] **M** Extern-member attributes and ABI options as HIR facts (TY reads their token ranges directly). HIR answers whether an ABI option value and a member attribute argument are string literals, and gives the attribute span (`v4_hir_extern_abi_option_value_is_string`, `v4_hir_extern_member_attribute_arg_is_string`, `v4_hir_extern_member_attribute_span`); the parser owns the token walk. TY lost four parser helpers and five token-walking tasks. Like the neighbouring extern attribute name and argument, these are read through expansion and are not in the HIR snapshot; storing them there is part of "Store body source facts in HIR"
- [x] **M** Method type arguments. HIR pairs every `<` and `>` of a file once, within one statement (a `>` with nothing open is skipped, as before; a `<` still open at a statement end, `{` or `}` stays unclosed, so comparisons never pair across statements; bounds in `tests/hir_method_type_arg_scaling_smoke.fk`) and keeps a row for each list written right after `.name` or `::name`: separator, method and bracket spans, whether the method token is a name, and the type text between the brackets (`v4_hir_method_type_arg_*`, bisected by method and by `>`), snapshotted as `hir-method-type-arg` records (format `freak-hir-snapshot-v15`; validation rejects rows out of order, in the wrong file, or that are not one bracket matching). MIR Build's generic-method `>` skip in binary operators, the generic instance call shape, `method_type_arg_open` and the "method takes no type arguments" message read those rows instead of walking angle brackets or spelling the list with `v4_ty_type_text`. `check_v4.py` (`mir_build_method_type_arg_violations`) rejects token reads in those readers and a reader that skips the lowered-HIR-file check; facts and snapshot rejections in `tests/hir_method_type_arg_smoke.fk`
- [x] **M** Raw-pointer instance-method and associated-method type facts. The `hir-method-type-arg` rows also carry what the brackets hold (`empty`, `type`, `other`) and the span after `>` (`v4_hir_method_type_arg_inner`, `_after_close_span`; records now 11 fields), and `.cast<T>()` reads its close, target text and "starts like a type" from them instead of walking tokens (`mir_build_method_type_arg_violations` rejects the old walk). `v4_mir_try_lower_associated_method_call` asks HIR where the owner type ends and how it is spelled
- [x] **M** Shape and route constructor heads: `v4_hir_ctor_*` finds the head, its name, its braces or payload and each field or argument
- [x] **M** Route-case expression facts: HIR says whether the region is a route path and how it is spelled; MIR Build resolves the route and case from that spelling
- [x] **L** Pattern facts needed by MIR Build: `v4_hir_pattern_*` and `v4_hir_form_binder` give a pattern's head, kind, payload and binders; `v4_hir_stmt_arrow_at` and `_arm_end` bound its arm
- [x] **M** Initializer-boundary facts: `v4_hir_stmt_*` gives a declaration's name, annotation and where its value starts and ends
- [x] **M** Place facts: `v4_hir_place_*` splits a place into base, member and index
- [x] **M** CFG-relevant structural facts currently rediscovered from tokens: `v4_hir_stmt_*`, `v4_hir_loop_*` and `v4_hir_arc_*` answer for `if` / `when` / `check` arms, loop headers and bodies, call prefixes and training arc growth
- [x] **M** Remaining token-facing type families in TY: arrow return inference, signature lookup by position, generic segments, closures and const initializers read HIR
- [x] **S** Put TY's identity and revision checks behind one reviewed shim (now `v4_hir_source_*` in `freak_hir`, guarded by `HIR_SOURCE_IDENTITY_SHIM`)
- [x] **S** Remove the stray `v4_lex_is_digit` call in codegen; codegen now may not reference lexer, parser, token-kind, expansion, HIR or Resolve helpers (`CRATE_BOUNDARY_FORBIDDEN`)
- [x] **M** Editor token-at-cursor helpers moved to semantic owners: `freak_hir` answers what the cursor is on (`v4_hir_cursor_*`), what a literal or call is written as, and which doc comment sits above a line; the editor keeps only the lexer's text cache and query key (`EDITOR_LEXER_ENTRY_POINTS`)
- [x] **S** Finish: lexer and parser families are empty in both allowlists, and so are token kinds and expansion
- [ ] **L** Store body source facts in HIR: expression, statement, pattern and place facts, plus the extern ABI and attribute facts, become HIR rows with snapshot records, and MIR Build stops holding source positions. Split out of the rows above, whose facts are worked out on demand. No program behaves differently without it. Does not gate Replaces V3: it comes after the switch (TeRiRi, 2026-12-23)

### A2: no type text past TY (roadmap M2, split plan phases D and E)

Bigger than either document suggests. Types cross every later boundary as
words: `v4_mir_local_ty`, `v4_mir_place_ty` and `v4_mir_rvalue_ty` all
return `word`, and Meiya and codegen read them at **108 call sites** and
compare type spellings against string literals **36 times** (34 in
codegen). PR #143 raised the reads to 162, and tier 3 to 328 at `b883830`
(see the inventory row below). Replacing this with `TypeId`
changes the stored representation in MIR, Meiya, codegen and the snapshot
formats that carry them. It overlaps the tier 6 item "replace encoded-word
internals".

This lane is part of Overdrive V4 edition, which TeRiRi owns, after New Year.
A profile on 2026-12-24 put about 46% of V4's instructions in copying text and
in converting numbers packed as text (one generated 1,412-line program, -O1).

- [x] **S** Size it: inventory every type-word read past TY, grouped by what question it asks. [`A2_TYPE_TEXT_INVENTORY.md`](../contracts/A2_TYPE_TEXT_INVENTORY.md), regenerated by `tools/type_text_inventory.py`: 535 MIR type-accessor reads and 582 TY word type-accessor reads past TY at `b883830`, 328 of the MIR reads in Meiya and codegen
- [ ] **M** `TypeId` table owned by TY, with snapshot, restore and validation, on a real hashed `freak_intern` (today a 57-line linear-scan placeholder with no callers)
- [ ] **M** Semantic accessors beside the textual ones: expression type, call callee, call signature, substitution, region, coercion
- [ ] **L** MIR stores `TypeId` for locals, places, rvalues, signatures
- [ ] **M** Meiya asks typed questions (is Copy, is lend, element type) instead of parsing spellings
- [ ] **M** Codegen selects LLVM types from `TypeId`, not from `ty == "float"`
- [ ] **S** Remove the six `v4_ty_type_text` call sites in MIR Build
- [ ] **M** Remove the remaining type-text helpers past TY (about 25 call sites: function return text, fixed-array length text, integer-literal text, signature display)
- [ ] **S** Guard: no `-> word` type accessor is reachable from MIR, Meiya or codegen
- [ ] **S** Until that guard can hold: a check that fails when Meiya and codegen read more type names as text than before. Count the calls to `v4_mir_local_ty`, `v4_mir_place_ty` and `v4_mir_rvalue_ty` in both crates: 386 at `1a379cf4`, up from 8 in May. The number may only go down

Ephemeral TIR (only after the accessors above exist):

- [ ] **M** Typed-expression view built per lowering request from HIR, Resolve and TY: callee, signature, receiver, argument types, result type, substitutions, coercions, all as ids
- [ ] **L** MIR Build lowers from the view instead of making repeated TY lookups
- [ ] **S** Guard: the view has no snapshot, no restore, no query family and no editor facts

Promote TIR to a persistent IR only on evidence: a measured incremental
win, an editor need for typed-expression identity, or more than one
consumer of the same typed graph.

### A3: no unresolved semantics past MIR (roadmap M3, split plan phase G)

Enforced by the lane rule as capabilities land. Standing items:

- [ ] **M** Sealed symbol identity: each callable body gets its canonical LLVM identity in MIR, so codegen receives it instead of detecting collisions after lowering. Generic instances have it: the instance body name is its symbol (`@"ident<int>"`, `@"Box<int>::get"`), deterministic in first-request order, and `check_v4_native_shapes` checks each one is defined once and that no template is emitted. Other bodies still get their symbol from codegen
- [ ] **M** Exact callee, method, associated-task and operator identity on every call
- [ ] **M** Explicit coercion and conversion rvalues (no implicit widening decided in codegen)
- [ ] **M** Named-argument order resolved before MIR
- [x] **M** Generic substitutions recorded per call (prerequisite for monomorphization). Native MIR Build lowers each generic call to one instance body whose def seals the substitution (`generic:<generic def> with T=int|U=word`, in the signature's type-generic order, or the impl target's for a method). A generic task call's op names the instance (`ident<int>`); a method call keeps its `Box<int>.get` op, which codegen reads as `Box<int>::get`. The fact survives compaction because it lives in the op and the body def, not in a side table keyed by rvalue id. Accessors: `v4_mir_rvalue_generic_instance_body`, `v4_mir_rvalue_generic_env`, `v4_mir_body_generic_env`, `v4_mir_body_generic_type` (README "Generic instances"). The analysis MIR (`v4_mir_lower_ty`) does not build instances, so editor queries still see the generic call
- [ ] **M** Closure capture modes and route discriminant values as MIR facts. Closure capture modes are done: each lowered closure body has one capture local per capture with its mode (`v4_mir_body_closure_capture_local`, `v4_mir_closure_capture_local`), and codegen reads them. Route discriminants are open
- [ ] **S** Guard: codegen makes no HIR calls (it makes none today; keep it so) and no TY name lookups. Progress: the HIR, Resolve, expansion, lexer and parser half is guarded; codegen's TY name lookups (9 helpers: task, shape, route, route case, route field, const, type and doctrine by name, plus alias lookup) are an exact, shrinking allowlist (`CODEGEN_TY_NAME_LOOKUPS`). Open: drive that list to empty as the A3 identity rows land

### A4: no ownership ambiguity past Runtime MIR (roadmap M4, split plan phases H to J)

MIR has three lifecycle states that share one storage: Built (from MIR
Build), Analysis (Built plus Meiya's side facts), and Runtime (after
`freak_mir_transform`, with every drop explicit). They are states, not
three serialized formats.

`freak_mir_transform`, the new stage between Meiya and LLVM. Do this first
in the lane:

- [x] **S** Runtime MIR contract written down: what it contains, what it may no longer ask (V4 README, "Runtime MIR contract")
- [x] **L** `freak_mir_transform` crate: turn Meiya's drop facts into explicit `Drop` and `DropIf` statements and cleanup blocks. The transform owns the Meiya handoff and now seals cleanup blocks for control-flow edges. Each nonempty edge has ordered drop statements and a validated `Goto` successor. LLVM lowers these blocks through Runtime MIR accessors. Explicit and default return cleanup, statement boundaries and replacement drops are sealed the same way (`v4_mir_runtime_seal`) as ordered cleanup lists, each checked against the statement or block it sits on, and codegen reads them only through `v4_mir_runtime_*` accessors (`check_v4.py` forbids `v4_mir_drop_` plan reads in codegen; smoke `runtime_mir_cleanup_edges_smoke.fk`). Drop flag updates are Runtime MIR facts as well: `v4_mir_runtime_store_sets_flag`, `_move_clears_flag`, `_take_clears_flag` and `_cleanup_clears_flag` name the flag each store, whole move, take and cleanup statement updates, and `check_v4.py` requires codegen to lower exactly those.
- [x] **M** Move word drop placement out of codegen (drops at return, on reassignment, of temporaries); codegen's calls into Meiya go to zero. Progress: drops of owned locals at returns, scope exits and reassignment come from Meiya's drop plan, and codegen's per-rvalue move query (`v4_borrowck_rvalue_word_local_move_count`) is gone. Codegen no longer calls Meiya at all: checking the body, validating the borrow plan and publishing the drop plan moved into `freak_mir_transform`, and `check_v4.py` rejects any `v4_borrowck_` reference in codegen. Word globals are no longer placed by codegen: `v4_mir_runtime_store_releases_global` and `v4_mir_runtime_exit_releases_global` name the store that releases a word global's old value and the globals main's normal return releases (required codegen needles in `check_v4.py`). Which `Lend` operands are released after their observer is a Runtime MIR fact as well (`v4_mir_runtime_lend_releases_operand`). Which rvalues yield a fresh value the reader owns is a Runtime MIR fact too (`v4_mir_runtime_rvalue_is_fresh_value` for words and sums, `_is_fresh_result` for `Shared<T>` handles, `_is_fresh_aggregate` for word-owning aggregates); codegen only picks the release glue by type. Whether an expression statement releases the value it discards is recorded by Meiya in the drop plan and read through `v4_mir_runtime_discard_releases_value` (IR byte-identical on all 108 V4 examples and 52 safety run cases). A projection of a call result observed in place (`make().count`) releases the rest of that temporary when Meiya's plan says so, read through `v4_mir_runtime_projection_releases_rest`; codegen keeps only the result slot and the glue (IR byte-identical on the 104 single-file V4 examples and 223 safety cases). Aggregate globals holding owned storage are flagged by Meiya too: `v4_mir_runtime_store_releases_global_leaves` and `v4_mir_runtime_global_releases_leaves` name the store and the exit release of their leaves (IR byte-identical on the same modules and `tests/suite/test_shapes.fk`). Codegen keeps only the release glue for each type and the slot it runs on
- [x] **M** Runtime drop flags for values moved on only some paths. Meiya's forward init dataflow (two bits per owned local, joined at block entries, run to a fixpoint over loops) marks a drop `DropIf` only where the local is live on some paths and not others, and only those locals get a `%word.N.live` flag; a local moved on every path or never moved has none. Native codegen only, through the drop plan below; see the tier 3 drop order row for evidence
- [x] **S** Runtime MIR validation; analysis-only pseudo operations are gone before codegen. `v4_mir_runtime_seal` rejects a block without a known terminator or with a successor outside its body, a statement outside its body's blocks or naming a missing place or value, and any cleanup list that cannot run where it sits; the drop plan seal already rejects `DropIf` without a flag and drops of locals that own nothing. On failure nothing is published. Meiya's loan, liveness and init facts never reach codegen: it calls no `v4_borrowck_` task and no `v4_mir_drop_` plan read (`check_v4.py`). That every owned value is dropped once stays Meiya's proof, which the transform requires clean (smoke `runtime_mir_cleanup_edges_smoke.fk`)
- [x] **S** The stage is reported by `v4_scale_bench.py` and stays linear on the `long` shape. On Linux x86-64 with Clang 19.1.7 and the compiler sources at `5b3c9f3e`, three checked runs of `--shapes long --sizes 400 800 1600 3200 --check` gave median transform times of 41, 85, 176 and 353 ms at 2,075, 4,131, 8,243 and 16,475 lines. Time grew 2.09×, 2.07× and 2.01× as the input roughly doubled. CI does not re-check this (the instrumentation job only tests the harness), so a regression shows up only on a manual bench run.
- [x] **S** Guard: the crate references no lexer, parser, HIR, Resolve or LLVM emission (`CRATE_BOUNDARY_FORBIDDEN["freak_mir_transform"]` in `check_v4.py`, which also pins the crate order `freak_borrowck < freak_mir_transform < freak_codegen_llvm`; adverse controls in `tests/v4_review_guards/test_architecture_lane_guards.py`)
- [x] **S** No Runtime MIR snapshot until a consumer needs one. Nothing needs one: the plan is recomputed from Built MIR. `tests/v4_review_guards/test_ownership_contract.py` fails if snapshot, editor, query or LSP code names `v4_mir_runtime_` or `v4_mir_drop_plan_`

Meiya, remaining:

- [x] **M** Sealed queries for the transform: is moved, needs drop, drop mode, drop flag required, loan set, return-loan origins, cleanup requirement. Progress: `freak_mir_transform` reads Meiya only through an exact list of sealed queries (`MIR_TRANSFORM_MEIYA_QUERIES` in `check_v4.py`, adverse controls in `tests/v4_review_guards/test_architecture_lane_guards.py`). Is moved, needs drop, drop mode, flag required and cleanup requirement reach it sealed in Meiya's published drop plan. A body's loan set and return-loan origins are Meiya's path rows (`Loan`, `LoanMut`, `ReturnLoan`, `ReturnLoanMut`), read through `v4_borrowck_result_path_count` and `v4_borrowck_path_kind` while `v4_borrowck_result_is_current` holds (`tests/contract_region_*_smoke.fk`). Runtime MIR carries no loans, so the transform reads neither; they join its list with their first consumer (docs/MEIYA.md, "Ownership contract")
- [x] **L** Aggregate-aware ownership, including partial move and drop interaction. Whole and partial moves, repairs, joins, slot stores, parts of temporaries and `when` / `check` arms are one rule set in docs/MEIYA.md ("Ownership contract", Aggregates), each with its safety cases and native programs; `tests/v4_review_guards/test_ownership_contract.py` keeps every named case real
- [x] **M** Closure-environment ownership contract (docs/MEIYA.md, "Ownership contract"). Borrow and `mut` captures leave the value with its owner; `move` moves it into the environment, whose first word is its release: the one call hands the values to the body, and a closure nobody calls releases them itself, under a flag when only some paths call it. `mut` captures of words, lists and sums, word-owning aggregate parameters and results, and closure bodies with scalar sums and system builtins run too. Closures that leave their frame stay refused by name, since task values are Copy and cannot own an environment. Evidence: `examples/closures_owned_native.fk` in `check_v4_native_closures_owned` (exact output, releases matched to environments on every layout target, 6 rejections), valgrind and ASan clean in `tests/v4_owned_word_codegen.py`, `tests/v4_safety` `borrowck_closures/`
- [x] **M** Receiver and lend ABI ownership rules: the signature decides (by value the callee drops, a lend never does, a whole store through `lend mut` releases the old value, a returned loan owns nothing, a temporary receiver is the caller's). Written with evidence in docs/MEIYA.md ("Ownership contract"); the address convention is in docs/CODEGEN.md ("Lend calling convention")
- [x] **L** Generic ownership after monomorphization. Meiya checks the template for every type argument and each instance with its concrete types, each instance has its own drop plan and closures, and no template reaches codegen (docs/MEIYA.md, "Ownership contract"; `borrowck_moves/generic_instances_own_run`, `examples/generics_native.fk`, `examples/generics_lists_native.fk`)
- [x] **M** Panic-path ownership facts for the policy that ships: a panic ends the process without unwinding a frame, so no value is dropped on that path, no cleanup names one, and codegen emits no landing pad (docs/MEIYA.md, "Ownership contract"; `borrowck_moves/panic_leaves_owners_alone`, guard in `tests/v4_review_guards/test_ownership_contract.py`). The cleanup facts for unwinding are part of the tier 5 panic row
- [x] **S** Guard: codegen performs no borrow, move or liveness analysis. Which locals own storage, which moves and takes clear a flag, which drops run where, and which values a reader owns all come from Runtime MIR (`v4_mir_runtime_*`); codegen's own type-based ownership test (`v4_codegen_llvm_word_local_is_owned`) is gone, and the closure capture refusal reads `v4_mir_runtime_local_owned` once the plan is sealed. `check_v4.py` forbids `v4_borrowck_` calls, `v4_mir_drop_` plan reads and `_local_is_owned(` / `_rvalue_is_owned` helpers in `freak_codegen_llvm` (adverse controls in `tests/v4_review_guards/test_architecture_lane_guards.py`). Codegen keeps only the release glue for each type and admission refusals by name (IR byte-identical on the 104 single-file V4 examples, 223 safety cases and `tests/suite/test_shapes.fk`)

### A5: `freak_ty_build` (split plan phase B, deferred)

`freak_ty` is 13,701 lines and 794 tasks, and mixes construction with
storage. Splitting it is a file move plus a guard: all crates are flattened
into one file before compiling, so the split buys no compile boundary and
no capability, and it touches most open branches. After A1 removes TY's
token reads the builder half is smaller and the line between the halves is
obvious.

- [ ] **S** Decision, after A1: split `freak_ty` or leave it whole
- [ ] **L** If split: move construction families one at a time, keeping ids, accessors and snapshots in `freak_ty`, with a guard per move

Not planned: `freak_ty_infer` and `freak_ty_solve` sub-crates, and a
persistent TIR. Both documents make them conditional on evidence that does
not exist yet.

## V3.5 lane (separate plan)

V3.5 is work on the V3 toolchain and is tracked in
`freak-v3.5-bootstrap-packages-http-plan.md`, not here. What it changes for
V4:

- [x] **S** `repeat while` and bare `while`, condition-first, through the existing loop representation (#162). Follow-up: #167 (`while` reservation after grouped multiline member separators)
- [x] **M** Accept, with the same meaning, the remaining syntax V3.5 adds: `for each i in a..b` (with `..=` and `step`), `repeat N times with i`, and the C-style `for (init; cond; step)`. All three lower in MIR Build (razvan's October counted-loop work, ported to current main): bounds, counts and steps evaluate once in source order, each iteration binds a fresh immutable index, a non-positive step panics with V3.5's message, a body may open on the next line and a statement may follow a body's closing brace on the same line. Named: non-int bounds and steps, a literal non-positive step, writes / `lend mut` / mutable captures of the index, malformed headers. Evidence: `v35_counted_contract_smoke` (29 cases) and `v35_native_counted_execute_smoke` (five `examples/v35_counted_*` programs, same output as V3.5 0.16 except the panic exit status, 101 in V4); tests/suite 11 passes in the V4 parity gate. Related request: #123
- [x] **S** `check result NAME { ok(v) -> ... err(e) -> ... }` compiles and runs on V4 at `525114f` (closed `result<word,word>` slice)
- [ ] **M** Move the V4 bootstrap off the Python compiler. Done for the locked preview: native V3 builds it with `freak bootstrap-v4 --locked`, pinned to `b43127c4` (#150, CI lane `v4-locked-bootstrap.yml`). Still open for development V4: `build_v4.py` and `check_v4.py` still transpile through the Python compiler; keep the Python route as a comparison until both agree on the pinned corpus

Measured starting point for that plan (released 0.14.2 on the flattened V4
source, 66,878 lines): the parser rejects exactly two things, 267 semicolons
and the 11 `check result` sites. What the checker and emitters reject is not
yet known.

## Backend delivery lane (deferred)

Source: `freak-v4-rust-style-in-memory-llvm-proposal.md` (never committed) and the maintainer's
direction of 2026-10-05. Target shape:

```
Runtime MIR -> structured LLVM module (FREAK data, IDs not text)
            -> LLVM in process: verify, optimise, emit object
            -> LLD in process: link
```

One `freak` binary carries LLVM and LLD. The text backend stays as the
bootstrap path and the reference the new path is compared against.
`--emit-llvm` stays. No backend-neutral codegen layer is planned until a
second backend is real.

**Gates for B1 onward:** A4 complete (Runtime MIR exists and codegen makes no
ownership decision) and Tier 2 complete (V4 compiles V4). B0 has no gate.

**Go or no-go** is taken after B2's measurements (taken 2026-12-12: go). **Rollback:** delete B2 onward; B1 and every semantic layer are
unaffected.

### B0: no-regret work on the text backend (any time)

- [x] **S** State the minimum Clang / LLVM major the text backend supports, and have `freak doctor` check it. The floor is 15 (upstream and Apple Clang): all 50 example modules compile on Clang 15.0.7 to 20.1.2 and the 48 runnable programs behave identically; LLVM 14 rejects opaque `ptr`. `llvm_text_floor.py` rejects newer-than-15 syntax and typed pointers on every module `build_v4.py` and the LLVM module smokes emit; `build_v4.py` refuses an older Clang; `freak doctor`'s constants are checked against it. Evidence: [BACKEND_DELIVERY.md](../contracts/BACKEND_DELIVERY.md#b0-the-minimum-llvm-the-text-backend-supports), `benchmarks/v4/llvm_major_matrix.py`
- [x] **M** Attributes on runtime helper declarations and on values (does not unwind, does not capture, memory effects, non-null, ranges) so stock LLVM optimises around the runtime; judge it with the tier 1 runtime benchmark. Every `@freak_v4_` runtime helper except the panic entry points is declared `nounwind`, and the eleven word and array queries that allocate nothing are `readonly` (LLVM 15 spellings). `willreturn`, `nocapture`, ranges and `memory(...)` are not promised, each for a stated reason (helpers may panic; the out-slot helpers compare their slots; ranges and `memory(...)` are above the floor). `text.length()` in a loop condition runs 80x faster; the tier 1 hot loop and a control loop compile to the same instructions. Evidence: [BACKEND_DELIVERY.md](../contracts/BACKEND_DELIVERY.md#b0-attributes-on-runtime-helpers), `benchmarks/v4/runtime_helper_attributes.py`
- [x] **S** Evidence for the proposal's question 1: count past backend defects that were malformed-text defects (duplicate SSA names, bad labels, quoting, signature mismatches). 10 of the 20 recorded backend defects were malformed text (duplicate SSA names and symbols, undefined values, types and symbols, a bad operand spelling, quoting); every one was rejected by Clang, none shipped as a miscompile. The other 8 verified and ran wrong, plus 2 runtime link-contract mismatches. Evidence: [BACKEND_DELIVERY.md](../contracts/BACKEND_DELIVERY.md#b0-how-many-past-backend-defects-were-malformed-text)

### B1: a structured LLVM module in FREAK

- [ ] **L** Typed in-memory module in `freak_codegen_llvm`: functions, blocks, instructions, types and globals as IDs. Lowering fills it from Runtime MIR; a printer produces the `.ll`. The existing gate must pass with byte-identical output. Progress: the module, its printer and a reader exist (`v4_codegen_llvm_mod_*`, additive until A4 settles drop placement); codegen's text round-trips through it byte for byte for every native example on all five targets (`llvm_module_gate.py`, CI job "V4 LLVM bridge"). Lowering does not fill it yet. See [BACKEND_DELIVERY.md](../contracts/BACKEND_DELIVERY.md#b1-the-typed-module)
- [ ] **M** Structural checks before printing: one terminator per block, every operand defined, call sites match callee types, no duplicate symbols. Progress: implemented on the typed module (also returns against the function, labels and globals defined) and run by the compiler's `module-check` mode over every native example; not yet on the default build path
- [ ] **S** `--emit-llvm` unchanged for users; LLVM text becomes an export of the module, not the transport

### B2: LLVM in process

- [ ] **S** Pin one LLVM major. CI builds or fetches static LLVM and LLD for Linux x86-64 and arm64, macOS arm64 and Windows x64, cached. Progress: LLVM 22.1.8 pinned in `llvm.lock` with a checksum per archive; Linux x86-64, Linux arm64, macOS arm64 and Windows x64 are fetched, trimmed to headers and static libraries (macOS also keeps libLTO; Windows keeps only `LLVM-C.dll`, which the bridge binds at run time), and cached in CI (jobs "V4 LLVM bridge"). The trim keeps LLD's static libraries and headers too (B3); Windows' LLD remains. See [BACKEND_DELIVERY.md](../contracts/BACKEND_DELIVERY.md#b2-the-llvm-bridge)
- [x] **L** FFI bridge: LLVM C API first, a narrow C++ shim only where the C API is missing something. Opaque handles, documented ownership, no C++ exception crosses the boundary, every failure an explicit result. Progress: `llvm_bridge/freak_llvm_bridge.c` (C API only, no shim needed yet) with session-scoped int64 tickets, checked kinds and types, explicit error results and a V3.5 word adapter; `tools/llvm_bridge_probe.fk` builds, verifies, optimises and emits a module from FREAK, refuses twelve kinds of misuse, and its objects link and run at O0 to O3. It also covers switch, calling conventions on functions and calls, plain, integer and type attributes (sret, byval, align, dereferenceable) on functions and call sites, and DWARF line tables; the probe returns a 24-byte struct through sret to a C caller and refuses 22 kinds of misuse. V4-native word adapter: none is needed in C. A `lend word` extern parameter lowers to `(const char*, size_t)` (tier 3 C ABI row, word bytes at a C boundary), the pair the bridge's name and byte entry points take, so `tools/llvm_bridge_v4_probe.fk` declares them directly (`std::ffi::c_isize` for the int64 tickets), is built by V4 itself and links with `freak_llvm_bridge.c` alone; it lends run-time-built names, a path and bytes holding a NUL, refuses 5 kinds of misuse, and its objects link and run at O0 to O3 (`build_llvm_bridge.py --check --v4`, CI job "V4 LLVM bridge", valgrind clean). Named: V4 reads error codes, not the message text (`freak_lb_error_text` answers C bytes, and word results stay refused at the C boundary), and literals are lent through owned-word wrapper tasks because a literal is not a place
- [ ] **M** Two-stage bootstrap: stage 1 is built by the previous compiler and uses the text backend and Clang; stage 2 links LLVM. Clang becomes a build-from-source dependency
- [ ] **M** Structured module to LLVM module, verified in process. Decision inside the item: builder calls, or a bitcode writer in FREAK
- [ ] **M** Optimisation pipeline for O0 to O3 through the shim; `--emit-llvm-before-opt` and `--emit-llvm-after-opt`. Progress: codegen's modules run `default<O0..O3>` in process through the bridge (`freak_lb_module_from_text`, `llvm_bridge/freak_lb_text_driver.c`) and match text plus Clang in the differential gate; the two flags remain
- [ ] **M** Object emission through a target machine; sizes, alignments and data layout asked of the target instead of hard-coded. Progress: the bridge emits objects through the session's target machine and answers sizes, alignments and field offsets from its data layout for all four release targets and `wasm32-unknown-wasip1` (features pinned to the Web lane's `+sign-ext,+mutable-globals`, `Os`/`Oz` pipelines, wasm objects checked by the gate). Codegen's host modules are emitted as objects through it in the differential gate, and its wasm32 modules in the wasm parity lane (`tests/v4_wasm_parity.py --in-process`: same results as Clang, 87 same, 22 fenced); `freak build` does not use it yet, and codegen still hard-codes its layouts
- [x] **M** Differential gate: text plus Clang against in-process, every native gate program at O0, O2 and O3, plain and sanitized, comparing exit status, stdout and stderr. Done 2026-12-07: Linux x86-64 and arm64 plain and sanitized, macOS arm64 and Windows x64 plain: `llvm_inprocess_gate.py` and `--sanitize` (CI jobs "V4 LLVM bridge"; arm64, macOS and Windows in the merge queue and nightly) compare every native example at O0, O2 and O3 (69 on Linux x86-64, none skipped; the two C ABI examples link the helpers `check_v4.py` keeps); sanitized runs instrument the module with AddressSanitizer in both routes and the runtime with ASan and UBSan, and any report fails. Sanitized runs stay on Linux, where Clang links the upstream ASan runtime the pinned LLVM's pass targets (Apple's has its own ABI; Windows is not tried). See [BACKEND_DELIVERY.md](../contracts/BACKEND_DELIVERY.md#codegens-modules-in-process-2026-12-06)
- [x] **M** Measurements: backend time, peak memory and object size of both routes, plus compiler binary size per platform; go or no-go recorded here. Done 2026-12-13: `benchmarks/v4/llvm_inprocess_measure.py` measured Linux x86-64 on the same LLVM: module text to object in process takes 0.75x to 0.94x of text plus Clang on the 88 native examples and 1.08x to 1.38x on the compiler's own 32.9 MB module, with 16% to 18% less peak memory; LLVM adds about 48 MB stripped to a 12 MB compiler. **Go** (maintainer, 2026-12-12): LLVM goes inside the `freak` binary, and the text plus Clang route stays as the bootstrap and fallback. Linux arm64, macOS arm64 and Windows x64 report from the bridge hosts job: LLVM adds 40 to 50 MB stripped to an 8.5 MB compiler on the arm64 hosts, and Windows binds a 72 MB `LLVM-C.dll`. See [BACKEND_DELIVERY.md](../contracts/BACKEND_DELIVERY.md#measurements-2026-12-12)

### B3: linking without Clang

- [ ] **M** LLD in process through a shim: ELF, COFF and Mach-O. Progress: `llvm_bridge/freak_lld_shim.cpp` runs `lld::lldMain` behind a C entry point (named refusals for an unknown flavour and after an unrecoverable crash, no exception crosses it), built per host with only the formats it produces. ELF and wasm work on Linux (x86-64 and arm64), Mach-O on macOS arm64: `llvm_inprocess_gate.py --lld` links every native example by LLD in process at O0, O2 and O3 (88 same as text plus Clang on Linux x86-64; 94 on Linux arm64 and on macOS, where `ld64.lld` takes Apple Clang's planned `ld` arguments), and `tests/v4_wasm_parity.py --in-process` links every wasm module with LLD's wasm driver (87 same, 22 fenced). On Linux and macOS the arguments now come from freak's own plan (`tools/link_plan.py`: system glibc plus compiler-rt from the pinned LLVM on Linux, the SDK's libSystem plus compiler-rt's osx builtins on macOS; `--lld --own-link`, 96 same on Linux x86-64, macOS in the merge queue job). COFF (Windows, where the bridge binds `LLVM-C.dll`, which carries no LLD) remains. See [BACKEND_DELIVERY.md](../contracts/BACKEND_DELIVERY.md#b3-lld-in-process)
- [ ] **M** Link against the packaged runtime objects (tier 8 row is the prerequisite), no C compile during a user build. Progress: CI-only build (decided 2026-12-19, not shipped): with `FREAK_V4_BUILD_DRIVER` set, `freak build --v4` hands the module and the eight packaged runtime objects to `freak_lb_build`, which makes the object in process and links with LLD and freak's own Linux plan; no C compile and no Clang (checked with a Clang stand-in that fails if called). Only the default profile (host, `-O2`, no LTO, no `--size-sections`, no `std::tls`) so far; shipping waits on trimming the driver (B4). See [BACKEND_DELIVERY.md](../contracts/BACKEND_DELIVERY.md#freak-build---v4-without-clang-ci-only-build)
- [ ] **M** Windows: bundle the MinGW runtime libraries; a user needs no other toolchain
- [ ] **M** Linux: decide between the system C library (needs its development files) and a bundled musl for static executables, then implement. Progress: decided 2026-12-19, system glibc first, bundled musl for `--static` later (decision 19). The system-glibc plan is `tools/link_plan.py`, linking every native example in the gate (`llvm_inprocess_gate.py --lld --own-link`); `freak build` using it and the musl bundle remain. See [BACKEND_DELIVERY.md](../contracts/BACKEND_DELIVERY.md#freaks-own-link-plan-linux)
- [ ] **S** macOS: link against the system SDK from Apple's command-line tools; document that requirement

### B4: packaging and release schedule

- [ ] **M** One `freak` binary per platform with LLVM and LLD inside; installers, Homebrew, Scoop and Winget updated; size recorded per platform
- [ ] **S** Release policy: every release names its LLVM version; the LLVM major changes at most twice a year and only after that major has had point releases; patch releases may take LLVM point releases
- [ ] **S** `freak doctor` reports the bundled LLVM and LLD; Clang is no longer required on Windows
- [ ] **S** Clang kept in CI as the comparison oracle; text backend kept as bootstrap and reference

### B5: what the lane unlocks (optional, each decided separately)

- [ ] **L** FREAK-specific passes compiled in: redundant overflow, bounds and divide checks; paired word retain and release. Only for what Runtime MIR optimisation cannot reach
- [ ] **L** Full debug information through LLVM's builder (extends the tier 4 line-table row)
- [ ] **L** JIT for `freak run`, a REPL and test runners

## Web lane (wasm32, non-blocking)

Source: the wasm target scoping doc (2026-11-25) and its W0 spike. One
flavour, `wasm32-unknown-wasip1`, for WASI hosts and browsers alike: the V4
core runtime on FREAK's own platform layer over WASI preview 1 imports (no
wasi-libc), with browsers running modules through a small WASI shim. The lane
blocks no tier; it exists so kamishibai can grow client (kaze) and hybrid
(musubi) modes once V4 runs it.

Milestone 1 (pre-1.0):

- [x] **S** W0 spike: V4 IR to wasm32 under Node WASI and headless Chromium
- [x] **M** W1 target record: fifth `freak_target` record (ilp32, pointer width 32, `.wasm`, `wasm-ld-wasip1`, `wasi-start`); `c_long` 32-bit; list helpers reach `realloc` through a checked `size_t` helper and extern declarations spelling `c_size`/`c_isize`/`usize`/`isize` get a narrowing shim on 32-bit targets (callbacks and variadic positions with them fail closed); layout, aggregate ABI and C width oracles on all five triples
- [x] **M** W2 runtime split: `freakc/runtime/wasi` (platform layer with glibc-exact `%g`, freestanding headers that keep runtime libc names away from user tasks) plus the V4-facing V3 parts extracted at build time by `wasm_target.py`; the native runtime and `native-runtime.manifest` are unchanged
- [x] **M** W3 driver and CI: `build_v4.py --target wasm32-unknown-wasip1 -o x.wasm`; CI job "V4 wasm" (`tests/v4_wasm_parity.py`) builds every example natively and as wasm and requires identical exit status, stdout and stderr under Node
- [ ] **S** `freak doctor` and `freak build --target wasm32-unknown-wasip1` once the V4 CLI replaces V3 (tier 4)

Milestone 2, gated on tier 4 std, V4 Hangar loading and kamishibai on V4:

- [ ] **M** W4 std host split: WASI preopens for `std::fs`, clocks, random, environment. Runtime half done: the wasm platform layer reads files through preopens (`fs::read` matches native in the parity lane), and has `getenv`, `clock_gettime`/`time` and `getentropy` over WASI (pinned by the platform probe). Left: the `std::fs`/time/random/env surfaces themselves, with tier 4 std.
- [ ] **L** W5 JS bridge: `extern [js]` imports, `@export`, pointer-sized aliases with a target-width carrier in the C call plan and callbacks
- [ ] **L** W6 kaze (client-side kamishibai)
- [ ] **L** W7 musubi (hybrid server plus client)
- [ ] **S** W8 size budget gate: hello 16 KB, kaze counter 100 KB raw / 40 KB brotli. Hello half done: the "V4 wasm" lane fails when `hello_world.wasm` passes 16 KB (6 KB today, `WASM_SIZE_BUDGETS` in `tests/v4_wasm_parity.py`). Left: the kaze counter budget, once kaze exists.

## Tier 1: programs that compute and print

Historical "on #143" annotations refer to earlier branch observations.
The completed rows here are reconciled to the merged checkpoint and its
qualified evidence above; incomplete contracts remain unticked.

PR #143 handoff-7 dispositions and remaining performance work:

- [x] **M** Resolve the four handoff-7 Meiya smoke failures with exact ownership and diagnostic proofs. False LocalID/PlaceID collisions are removed; genuine repeated-loop-consumption and borrowed-return errors retain their messages, help, spans and drop facts
- [x] **S** Raw-pointer write range behavior: checked failure; exact legacy native/variadic-promotion proofs migrated, including the named int-to-tiny out-of-range native control. Wider native C variadic admission remains fenced
- [x] **S** Repair six stale smoke proofs for canonical LocalID/PlaceID facts, ordered short circuit, wire/native graph and literal/general say; preserve the semantic contracts and exact diagnostics
- [x] **M** Inline checked signed-int64 `+`, `-`, `*` with LLVM overflow intrinsics, preserving evaluation and exact failure diagnostics. The [matched report](../../../../../benchmarks/v4/int_checked_speed.md) records 4.48x at O2 and 4.75x at O3 for the 100M live-checksum loop against actual checked baseline `2b62e1cb`. The historical `8ffb3895` 3.0 s / pre-Word 0.88 s observation is a different workload. Uint/tiny, negation, division, remainder and broad V3 runtime parity remain follow-up work.
- [x] **S** Register the exact native hot-loop benchmark and genuine executable helper-call negative in the gate at O0/O2/O3. Linux/macOS/Windows plain runs retain timings and original source/tool/runtime/binary identities; Linux additionally requires sanitizer and ownership controls. Structural/live-work oracles reject helper regressions, with no flaky wall-time threshold; workflow execution on the current PR head remains required.
- [x] **M** Remaining compile-time overhead relative to V3 and unmeasured scaling families (numeric-loop emission: #161). The [sibling-loop report](../../../../../benchmarks/v4/sibling_loop_scaling.md) compares source to LLVM IR text on the tasks/long/calls shapes. V4 is within 15% of V3 at about 1,000 lines, and 2.4x to 6x faster from 3,227 lines up; this supersedes the historical handoff-7 figure of 1.7x to 2.6x slower. Pinned three-run medians are 8% to 25% faster than `2cee868`, with identical modules. Sibling `training arc` loops that move words (the #161 pattern) took over 300 s at 16 loops; 64 loops now take 0.65 s. Meiya's exponential repair walk and the quadratic drop, reach and Word-cleanup scans are gone (#221)
- [x] **M** Sibling-loop bodies were 5x to 6.5x slower than V3 (2.2 s at 128 loops) and grew about 3.3x per doubling. The [residual report](../../../../../benchmarks/v4/sibling_loop_residual.md) measures 1.80x V3 at 128 loops (0.508 s) and 1.16x at 256 (was 7.25x). V4 now grows 2.5x to 2.6x per doubling against V3's 3.6x to 4.1x. The changes: direct decimal parse and format in the runtime, root-bucketed Meiya pair checks, shared walk tables with a cached block skeleton, one drop walk per local, a body name index, and per-body parsed scopes for codegen cleanup. Modules are byte-identical on all four shapes
- [x] **M** Remove the four measured repeated compiler scans: Parse closure children, MIR CFG predecessors, Meiya ordered loan candidates and MIR Never presence. The [pinned scaling report](../../../../../benchmarks/v4/compiler_superlinear_speed.md) records long1600 at 13.011 -> 2.922 seconds (three-run medians), exact module/native equivalence and actual-work regression guards. The broader compile-time/V3 comparison above remains open; smaller-workload costs and conservative spanning-loan work remain explicit.
- [x] **M** Repair measured MIR Build long-body growth (merged PR #146). The final three-run long1600 median falls from 3.116 to 0.650 s through predecessor counts and the Never presence summary. Historical revision-3.2 observations at `8ffb3895` and `c3e7d00b` remain separate from this [pinned report](../../../../../benchmarks/v4/compiler_superlinear_speed.md); unmeasured shapes are not covered.
- [x] **S** Integrate current main, resolve merge conflicts and complete all current-head gates; regular merge delivered with the original history preserved

Correctness:

- [x] **M** `|>`: the pre-Word baseline silently dropped it (`3 |> inc |> dbl` returned 3 with zero diagnostics). Decision 9: lowered. `a |> f(b)` is `f(a, b)`; pipes bind loosest and chain left, a line that starts with `|>` continues the one above, and a target that is not a task is reported by name. Evidence: `prerelease_tier1_decisions_smoke.fk`
- [x] **S** `training arc ... max N sessions`: the ignored-cap bug at merged `116dae0` is fixed. Built-MIR owns a distinct typed counter, a condition-first/re-evaluated-cap branch and a shared increment for normal completion and `continue`. The checklist repro now exits 3; never-true, zero/negative, early exit, nested/sibling, changing/effectful/numeric caps and owned-Word loops pass the 18-program native matrix at O0/O2/O3 with both ownership audits and ASan/UBSan
- [x] **M** An `if` / `else if` / `else` chain with every branch giving back builds and publishes a canonical module. Checked construction compaction removes only the completed join/diagnostic continuation; strict CFG and snapshot/native admission remain. Eight native programs cover long/nested chains, mixed live exits, loop exits, Word returns and same-line tails; seven adverse contracts preserve later source errors, missing-return/condition diagnostics and atomic hostile-endpoint rejection
- [x] **S** A num was accepted where an int is required (initialiser, assignment, argument, return value) and the fraction was dropped with no diagnostic. Decided 2026-10-21: rejected by name like V3, with help naming the explicit conversion. `num.to_int()`, `.to_uint()` and `.to_tiny()` truncate toward zero and trap when the value does not fit (MIR `NumConvert`). `checked_numeric_execute_smoke.fk` cases 24 to 39, 43, 45 and 46 and `examples/checked_numerics.fk` now convert explicitly. Evidence: `prerelease_tier1_decisions_smoke.fk`, checked numerical native gate
- [x] **S** `0xFF` was read as `0` with no diagnostic, then rejected only as `native rvalue not yet supported: Unknown`. The lexer now rejects it by name (`hexadecimal literals are not part of FREAK: 0xFF`), with binary, octal and letter-glued forms (`0b101`, `12abc`) named too and the whole literal as the span. Evidence: `prerelease_tier1_named_diagnostics_smoke.fk`
- [x] **S** `fixed pilot` reassignment is rejected by name (`fixed pilot cannot be modified`, at `525114f`); `grounded pilot` is immutable too. The authored immutable prefix is carried through HIR, MIR, diagnostics and snapshots (#155, #159)
- [x] **S** An unknown name was reported only by codegen, as `native type not yet supported: unknown`, with no span and no name; same for a call to an unknown task. MIR Build now reports `unknown name: x` and `unknown task: f` on the identifier's own span before codegen. Evidence: `prerelease_tier1_named_diagnostics_smoke.fk`. Moving the check into Resolve is A1/A3 work
- [x] **S** A task with no return type (`task greet() { ... }`, and `task main()`, which exits 0) failed with that same codegen message. Decision 13: it is `-> void`, like V3; `give back 3` inside one is a named return type mismatch. Evidence: `prerelease_tier1_decisions_smoke.fk`, `task_return_semantic_boundary_smoke.fk`
- [x] **S** `sessions` remains an admitted V4 pilot name: the heading matches its final suffix and the binary operand scanner recognizes the binding. `until sessions >= 3 max 10 sessions` executes with exit 3 at O0/O2/O3. V3 reserves the word; this fix follows the checklist's right-matching alternative
- [x] **S** A `pilot` in an inner block may shadow an outer pilot, as V3 allows (decision 12). At `525114f` the shadow builds and each scope sees its own value. Parameters and the callable's outer body share one scope, so redeclaring a parameter there is still rejected (#155)
- [x] **S** Same-line statements after an ordinary conditional chain are retained, including `}give back` adjacency. The completed-chain range stops before a following statement or semicolon, attaches only the immediate `else`, and keeps malformed-header recovery bounded. Original mixed-return/live-tail and discarded-call sources remain regression cases; a wrong later call is still diagnosed
- [x] **S** Sweep the remaining tier 4 surface forms for the same failure (accepted, no diagnostic, wrong code). The `training arc` cap above was found this way. The 2026-10-22 sweep built 27 V3 surface repros with `build_v4.py`: none miscompiled. `training arc`, `repeat N times`, `when`, `hai`/`iie`, `trust me` and top-level `@annotation` tasks run correctly; the rest were rejected, most with misleading messages (an unknown shape for `eventually`, an unknown name for `isekai` exports, codegen's `native rvalue not yet supported: Unknown` for statement prefixes and anime operators). The parser now names each unlowered form on its own tokens (`eventually blocks are not supported by V4 yet`): `eventually`, `isekai`, `foreshadow`, `payoff`, `sadly`, `for science,`, `knowing this will hurt,`, `deus_ex_machina`, `launch`, `PLUS ULTRA`, `FINAL FORM`, `NAKAMA`, `TSUNDERE` and annotations on local bindings. Lowering them stays in tier 4/5. Evidence: `prerelease_tier1_surface_sweep_smoke.fk`

Scaling (residual, on `main`):

- [x] **M** TY grows 3.2x to 3.6x per doubling at the largest benchmark sizes; 0.78 s at 22,403 lines. Re-measured with the pinned method in the [sibling-loop report](../../../../../benchmarks/v4/sibling_loop_scaling.md): TY now grows 1.9x to 2.3x per doubling (0.048, 0.094, 0.194 and 0.437 s for tasks400 to tasks3200) and takes 0.437 s at 22,403 lines. The baseline `2cee868` already measured 0.400 s, so earlier `main` work closed this row; #221 does not change TY
- [x] **M** Repair the measured same-block loan-candidate scan (merged PR #146). The final three-run long1600 median falls from 4.226 to 0.545 s with exact first-conflict diagnostics. General spanning loans retain conservative global work and remain an open scaling boundary in the [pinned report](../../../../../benchmarks/v4/compiler_superlinear_speed.md).

Words (checkpoint W2 to W4):

- [x] **L** Word locals, parameters, returns, assignment with nonCopy transfer rules
- [x] **M** Borrowed-input contracts for read-only word intrinsics so Meiya does not move a receiver
- [x] **M** `say` of a word value
- [x] **M** `say` of an int, bool or num value; explicitly typed `float` retains its named native fence
- [x] **M** Word `==` / `!=`, concatenation
- [x] **M** `word_from_int`, `word_to_int`, `word_from_bool`, display conversions for `say`
- [x] **L** Owned-word cleanup: release calls from Meiya drop and `DropIf` facts; currently placed by codegen from Meiya facts; extraction to the Runtime MIR transform remains A4
- [x] **M** Sanitizer lane for leaks and double release in generated code
- [x] **M** Sized storage for embedded NUL
- [x] **L** Interpolation: packed HIR plan, snapshot version bump, `say "x = {x}"`
- [x] **M** Interpolation coverage: unmatched braces, shadowing, invalid paths, restore, invalidation
- [x] **M** Word methods: `length`, `char_at`, `substring`, `starts_with`, `ends_with`, `contains`, `to_lower`
- [x] **S** Decision: character semantics for index and slice, as the bible says
- [x] **S** `say_err` (stderr)

Entry and build:

- [x] **S** Source `main` with parameters. Decided 2026-10-22 to match V3: `main` takes no parameters and returns int or void (or never). `main must not declare parameters` and `main must return int or void, got T` are reported on main's span before codegen, with help naming `process::args_count()` and `process::arg(i)`, which already read arguments; the codegen fence stays as a backstop. Evidence: `prerelease_tier1_entry_smoke.fk`, the build-command check in `codegen_llvm_execute_smoke`
- [x] **M** `process::arg`, `process::args_count`, `fs::read` as typed intrinsics
- [x] **M** Default panic policy. Decided 2026-10-22 (maintainer): tier 1 unwinds the main sortie only. A default build now accepts `panic(...)`: `freak_v4_panic_unwind` writes the same exact `PANIC: ` report, flushes every output stream so earlier `say` output survives, and exits with status 101 without atexit handlers or leak checks; `--panic=abort` keeps the reviewed abort helper (SIGABRT, Windows status 3). Tier 1 programs have no `catch`, `eventually`, sorties or user destructors, so an unwind would only release memory just before exit. Landing pads, cleanup of owned values on the panic path and `trust me` runtime honor failures move to the tier 5 panic rows and A4. No frame is unwound, so nothing crosses a foreign boundary; a panic inside an `@extern_callback` body also ends the process with 101 rather than abort until the tier 5 trampoline row lands. Evidence: the default-panic case in `codegen_llvm_execute_smoke`'s build-command check, `panic_abort_semantic_smoke.fk`, `panic_abort_short_circuit_smoke.fk`, `v35_while_contract_smoke.fk` case 37
- [x] **M** Integer overflow, divide-by-zero, and bounds behavior defined and tested in native code

## Tier 2: V4 compiles V4

- [x] **L** Root `pilot` globals with distinct HIR/TY/MIR identity (about 700 in the crates). In bootstrap mode a root `pilot` lowers to a HIR `Global` item, a TY `global-signature` (sharing the const name index, so resolve and cycle checks see it) and a MIR `Global` place. Codegen emits `@"freak.global.<name>"` as an internal zero-initialized global; reads load it (words clone), writes store it (words drop the old value first), and Meiya treats a global place as an escape sink. Word globals are released after `main`, so the ownership audit stays clean. Supported types: int, uint, num, float, float32, tiny, char, bool, word; other types are named at MIR (`root pilot type is not supported yet`). A `fixed pilot` that reads a global is named at TY (`constant reads a runtime global`)
- [x] **L** Root statements and synthetic module-init body, run once before `main`. Global initializers and root statements lower in source order into one void MIR body, `freak.module.init`, built from HIR `Global` and `RootStatement` items. Native entry calls it before `main`; a bootstrap file with no `main` builds as a script whose entry runs only the init. Strict files never get a module init. Checks: `check_v4_build_command` builds three bootstrap programs (int globals, word globals, script), confirms strict mode rejects each, and runs them for exact output and exit code
- [x] **M** Explicit per-file bootstrap mode; strict mode stays default (bible 17.4). `v4_parse_stream_mode` takes `strict` or `bootstrap`; a bootstrap tree carries a `BootstrapMode` marker as node 1, so the mode travels in parse snapshots. Bootstrap mode parses root `pilot` as `RootPilotDecl` and root statements as `RootStmt`; HIR lowers them to `Global` and `RootStatement` items (rows above). Strict mode names a root `pilot` (`root pilot needs bootstrap mode`). Only the uncached build pipeline selects it (`build_v4.py --bootstrap-root`); driver and editor queries stay strict. Smoke: `prerelease_tier2_bootstrap_mode_smoke.fk`
- [x] **M** Mode and global facts in versioned snapshots. A bootstrap file's `BootstrapMode` marker (parse), `Global`/`RootStatement` items and global annotations (HIR v12), `global-signature` rows (TY v1), and `Global` places plus the `freak.module.init` body (MIR) all restore and re-snapshot byte-identical. Formats keep their names: these are new values inside existing records, and older readers reject them. HIR validation pairs the binding prefix with the item kind (`pilot` only on a global, never on a const). Smoke: `prerelease_tier2_bootstrap_snapshot_smoke.fk`
- [x] **L** Array-handle builtins: `array_new`, `push`, `get`, `set`, `len`, `release` (about 4,700 call sites; the crates use exactly these six). In bootstrap mode they are word intrinsics (`builtin::word::array_*`) over the private compiler-array runtime (`freak_v4_compiler_array_runtime.c`, now in the native runtime inventory): tickets are `int`, stored words are borrowed and copied in, `array_get` returns a fresh owner. Native entry calls `freak_v4_compiler_array_shutdown` after `main` when a module uses them, so the ownership audit stays clean. Strict files still reject the names, with a help line that points at bootstrap mode
- [x] **M** `word_join` and the `word.snapshot_*` primitives. `word_join(ticket)` maps to the compiler-array join (consumes its ticket, as V1 does); `snapshot_lines` returns a ticket of rows; `snapshot_escape`, `snapshot_unescape`, `snapshot_line_count`, `snapshot_line`, `snapshot_field_count` and `snapshot_field_raw` are new V4 word runtime helpers with V1's semantics. Bootstrap-only, like the array builtins. Checks: `check_v4_build_command` runs a program using every builtin for exact output and exit code
- [x] **M** Multi-file build: flatten in `CRATE_ORDER` or real module loading. `build_v4.py` takes several sources and flattens them in the given order; `--with-crates` prepends the crates in `CRATE_ORDER` and implies bootstrap mode. Every diagnostic gets a `--> file:line:col` line naming the original source. Real module loading stays later work. Check: `check_v4_build_command` builds a two-file program and maps an error to `llvm_multi_b.fk:3:30`
- [x] **M** Re-run the 22-crate baseline once words and root init land; record diagnostics per crate. `build_v4.py tools/build_llvm.fk --with-crates` (22 crates plus the build tool, 3.3 MB) had 0 diagnostics through TY and 99 in MIR: 65 were `::` inside string literals read as route paths, the rest V1 builtins (`chr`, `word.checksum`, `word_to_num`, word-shaped `process::arg` / `fs::read`, `fs::read_checked`) and one-line multi-statement blocks. All are fixed: every stage, borrowck and codegen included, now reports 0 (rows below)
- [x] **L** Meiya on error-heavy input: bounded time and memory. Each of the 22 crates, compiled alone in strict mode (2 to 2,374 Meiya diagnostics each), now finishes Meiya under a 2 GiB limit and a 60 s timeout; the slowest is `freak_ty` at 13.9 s and 496 MiB. Partial-move checks now walk the CFG once per move instead of once per move/use pair: `freak_mir` Meiya went from 29.2 s to 6.7 s, and a task that moves one word 800 times finishes in 19 s at 334 MiB (before: 200 moves took 56 s, 400 timed out). Bench: `benchmarks/v4/meiya_error_heavy.md`
- [x] **M** `freak_ty` (13,701 lines) through MIR without exceeding memory. The whole flattened compiler, `freak_ty` included, completes MIR at 1.6 GB peak (about 30 s)
- [x] **L** Each crate to zero diagnostics, in dependency order. The flattened compiler (22 crates plus `tools/build_llvm.fk`) reports 0 in lex, parse, HIR, resolve, TY, MIR, borrowck and codegen. The last fixes were crate-source ones (locals named `alias`, a V4 keyword; run-on one-line statements that V4 MIR mislowered) plus a borrowck fix (a scalar return no longer keeps a loan alive)
- [x] **L** Stage 1: V4 (built by Python) compiles all crates to one native V4. The Python-built tool emits a 35 MB module (229 s, 5.7 GB peak) that links with the ordinary native runtime into `freak_v4_stage1`. Bootstrap reads of a word share one refcounted handle (`freak_v4_word_v1_share`; an append copies only a shared word), words cache their scalar count with an ASCII fast path, and bootstrap `char_at`/`substring` keep V1's lenient rules. Without the first two, stage 1 was quadratic (every read copied the 3.3 MB source; `length()` and `char_at` were O(n)). Check: `check_v4_build_command` case `bootstrap_word_share_v1_index`
- [x] **M** Stage 2: that V4 compiles itself; outputs match (fixed point). `self_host.py` runs all three steps: stage 1 compiles the same flattened sources with 0 diagnostics in 985 s at 1.9 GB peak, and its module is byte-identical to the stage 0 module (sha256 `b29dd67c…036d` on 2026-10-25), so a stage 2 binary is the stage 1 binary. Stage 1 is about 4x slower than the Python-built tool and close to the 2 GB guard; both are open performance work, not correctness
- [x] **M** `check_v4.py` smokes run on the self-built compiler. Scope (decided 2026-10-25, maintainer): the V4 build-command checks, the programs `check_v4.py` compiles with the V4 tool, now run on the self-built stage 1 compiler. `build_v4.py --compiler` / `FREAK_V4_COMPILER` replace the Python-built tool, and `self_host.py --check-build` reaches the fixed point and then runs `check_v4_build_command` on stage 1 (CI lane `V4 self-host`). The first run found a stage 1 bug: codegen sized non-ASCII string literals with `length()`, which counts bytes on V1 but scalars on V4, so `"h\u00e9llo"` got `[6 x i8]`. Bootstrap `word.byte_length()` (both compilers) now sizes them. Stage 1 also got faster (985 s to 679 s for the whole compiler): the MIR callee lookup uses the TY name index instead of scanning every signature, and compiler-array reads share the stored word instead of copying it. The 390 fixture smokes (crates used as a library) still compile through Python; running them on stage 1 needs bundling and is later work
- [x] **M** Retire the Python compiler from the V4 build path. `v35_seed.py` builds every V4 tool with native V3.5: the committed seed C (`build/freakc_v3.fk.c`) builds current V3.5 in two generations, which compiles the crates plus the tool entry to C in the V4 host profile. `build_v4.py` (and so every `check_v4` build check), `self_host.py` stage 0, `build_lsp.py` and the Meiya bench use it. The V3.5-built compiler emits a whole-compiler module byte-identical to the old Python-built one (sha256 `e4754251…3e62`), the build checks run in 2 min, all freak-lsp contracts pass. Python freakc stays only as the host for the crate unit-test fixtures in `check_v4.py`

## Tier 3: native lowering for what the front end already has

Aggregates:

- [x] **L** Target layout queries in `freak_target` (size, align, field offsets); never guessed. `v4_target_carrier_size` / `_align` answer per target for every scalar carrier codegen emits, and `v4_target_struct_layout` places fields by C struct rules. Codegen emits one `; freak.layout` note per shape from these queries, and `check_v4_native_shapes` has Clang fold the same offsets, sizes and alignments from its own DataLayout on all four `freak_target` triples (76 probes agree)
- [x] **L** Shapes: struct types, construction, field read/write (front done). A concrete shape lowers to a named LLVM struct in declaration order; `Construct` evaluates its fields in source order and assembles them with `insertvalue`; field reads and writes walk the MIR field chain with one `getelementptr` per step (`v4_mir_place_shape_field_slot` is the sealed slot fact), including nested shapes, shape locals, parameters and returns. Fields that own words are native since the aggregate calling convention row, and partial word moves and word slot stores since the drop order row; concrete generic shape instances are native since the monomorphization row; shape operators lower through their doctrine impls (operator overloading row). Program: `examples/shapes_native.fk`, run by `check_v4_native_shapes`
- [x] **M** Tuples: literal, slot access, destructuring (front done). A tuple lowers to a literal LLVM struct `{ A, B }`; literals assemble with `insertvalue`, `.0`/`.1` places use the same `getelementptr` chain as shape fields (the slot is the tuple position), and destructuring reads the `_tuple_unpack` slots. A tuple literal converts slot by slot where the checker narrowed it (`(2, 0.5)` into `(tiny, float32)`). Tuples nest in shapes and arrays and cross FREAK calls by value. The unit literal `()` is still unsupported in MIR. Program: `examples/aggregates_native.fk`
- [x] **M** Fixed arrays `[T; N]`: literal, repeat-fill, index, destructuring (front done). An array lowers to `[N x T]`. A repeat fill `[v; N]` evaluates `v` once; a fill of `0` or `false` is `zeroinitializer` at any length, and other literals are capped at 256 slots with a named error. Index reads and writes use `getelementptr` with a bounds check (`icmp ult`, then a panic with V3's wording `index 7 out of bounds (len 4)`, exit 101); a literal index already in range skips the check. Nested arrays, arrays of shapes, and array fields work. `check_v4_native_shapes` runs the program, its out-of-bounds panic, and the layout oracle (140 probes on four targets now, with tuple and array fields)
- [x] **L** Routes and variants: tag plus payload, constructors (front done). A concrete route lowers to a named struct `{ tag, payload }`; each payload case is a literal struct of its fields in declaration order and the payload member is `[n x iA]` storage whose size and alignment are `v4_target_union_layout` (C union rules) over the case structs, so a fieldless route is just `{ tag }`. Unit cases are `insertvalue` of the tag; payload constructors evaluate their fields in source order, then store tag and case struct into a zeroed entry-block slot and load the route back. Routes pass and return by value between FREAK tasks and nest in shapes, tuples, arrays and other routes' payloads (scalar, tuple, array, shape and route payloads). `==`/`!=` compare tags, which is MIR's case test, so `when` and `check route` arms work, payload bindings included (a payload field place carries the case its pattern named; see the patterns row). Word payloads (words, and shapes, tuples, arrays and routes holding words) are native since the drop order row; a `result<word, word>` carrier payload stays named (`native route payload fields that own words are not yet supported`). Concrete generic route instances are native since the monomorphization row. Named rejections: payload equality, route constants, and C boundaries (`native route C ABI is not yet supported`). `check_v4_native_shapes` runs `examples/routes_native.fk`, six route rejections, and the layout oracle, which also has Clang fold each case struct and the tag and checks the payload against the C union rule (284 probes on four targets)
- [x] **M** `@repr` discriminants and explicit discriminant values in codegen. The tag is the `@repr` integer width (`i32` without `@repr`, `i64` when a discriminant needs it) and holds the TY discriminant of each case (explicit `= expr` values and the implicit +1 runs), emitted as signed constants in that width (`@repr(u8)` 200 is `i8 -56`). Values that do not fit the width and duplicate values are rejected by name. Passing a `@repr` route across a C boundary as its integer is the C ABI work and stays fenced
- [x] **L** `when`: tuple, array, and payload patterns; exhaustiveness already checked. Tuple, fixed-array and route payload patterns run natively, nested to any depth (routes in tuples, arrays in payloads, routes in payloads), with int, float, bool and char literals, `_`, bindings and a trailing `..` in payload patterns. An arm's tests lower to a chain of MIR branches, tag first, so no test reads payload bytes of a case it has not matched, and every test stays a branch read for Meiya. A payload binding is a MIR field place named `Case::field` (`v4_mir_place_route_payload_case` / `_field` are the sealed facts), so codegen reads the exact case and fields shared by cases at different offsets now work; a binding copies or moves the field exactly as Meiya says (a word payload binding is a partial move, see the drop order row), and the `when` subject copy moves a Move scrutinee, so a later use of it is a Meiya error. Exhaustiveness fix: a nested case pattern covers its outer case only when its own route has one case (`Wrap::One { inner: Shape::Empty }` used to cover `Wrap::One` and the next arm took the leftovers). Named rejections: guards and shape patterns (`unsupported when arm pattern`), rest not last, and the uncovered or covered nested cases. Program: `examples/patterns_native.fk` (exact output, exit 7), run by `check_v4_native_patterns` (from `check_v4_native_shapes`) on four layout targets with eight rejections
- [x] **M** `check` / `check route`. `check route` over user routes runs natively with bare or qualified case names, nested payload patterns, `..` and `_`, through the same branch chains and payload facts as `when`; a route completed by its arms needs no catch-all. The built-in `-> route` outcomes (`TrueRoute`, `BadEnd`) are not user routes and are rejected (`check route needs route source`). Plain `check` over `maybe`/`result` is the General `maybe<T>` / `result<T, E>` rows below; their closed slices are unchanged
- [x] **L** Aggregate calling convention: by-value params and returns. Every FREAK-to-FREAK call (tasks, by-value `self` methods, task values) passes a shape, tuple, fixed array or route argument as a pointer to a caller-owned entry-block copy (`ptr noalias align A dereferenceable(S)`) and returns one through a caller slot passed as `ptr noalias sret(T)`; `align`/`dereferenceable` come from `freak_target` at module assembly, one `; freak.abi` note per pointer. Aggregates may hold words: moves follow Meiya, results transfer ownership, and drop flags release each word leaf once. Call results project in place (`f(x).y`, `f(x)[i]`) through sealed MIR `Project`/`ProjectIndex` facts. Named: projections of word-owning slots out of temporaries (a scalar slot is native since the drops row) and C ABI aggregates (`lend` aggregate params moved to the lend ABI row). Documented in the V4 README. Evidence: `examples/agg_abi_native.fk` (exact output, exit 42) and the ABI oracle in `check_v4_native_shapes` (392 Clang probes on four targets with the operators and drops programs, 38 rejections); `examples/owned_word_aggregates.fk` in `tests/v4_owned_word_codegen.py`
- [x] **M** General `maybe<T>`: `some`, `nobody`, `check`, `or else`; the closed `maybe<int>` slice is implemented. freak_ty admits every scalar, `word`, nongeneric tuple, fixed array, shape and route payload as a native carrier (kind `Maybe`), on the same Sum representation as the closed slice: `Some`/`Nobody` constructors, `Check` (`HasSome`) and a proven `SumTake` per `got` arm (destructuring arms bind from the taken payload), all checked by the MIR sum proof with exact payload types. `maybe<T>` lowers to a named `%"freak.sum.maybe<T>" = type { i1, T }` with a freak_target `; freak.layout` note; an inactive payload is zero. `or else` is lazy: a tag branch, the fallback evaluated only on the empty edge, and a `phi` (Meiya's transfer facts move the source and the fallback). `?` out of a task returning `maybe` is the take on the continuing edge, including inside `check`, `check result`, `check route` and `when` subjects; a discarded `or else` still runs its fallback on the empty edge. Lifetime-generic tasks carry them; an aggregate payload that owns words is released through its carrier, so nothing is released twice. Carriers cross FREAK calls as first-class values, not through the pointer/sret aggregate ABI; the maybe/result check runs the ABI oracle on every target and rejects a carrier behind a `; freak.abi` note or `sret`. A `word` payload is owned by its carrier and released through the carrier's drop flag. Carriers pass and return by value between FREAK tasks. Payloads may own storage, be generic or be carriers themselves, and a carrier may sit in any aggregate slot. Named rejections: sum equality, lend sum storage, impl-method sum calls, `or else` fallbacks with control flow, C boundaries. Program: `examples/maybe_result_native.fk`, run by `check_v4_native_maybe_result` (exact output and exit 17, the layout oracle on four targets, 12 rejections)
- [x] **M** General `result<T, E>`: `ok`, `err`, `?`, `or else`; the closed `result<word,word>` slice is implemented. Same carrier family (kind `Result`): `%"freak.sum.result<T,E>" = type { i1, T, E }`, or `{ i1, T }` when `T` and `E` are the same type (sharing only on equal types keeps a word field from holding a non-word). `check result` arms take `Ok`/`Err`; `?` out of a task returning `result` takes the error with a sealed `TakeErr` and rebuilds it in the caller's carrier, so an error word moves exactly once; `or else` releases an error word the carrier still owns on the empty edge. Same program, oracle and rejections as the maybe row

C ABI (roadmap M6; fenced by name today, blocker B01):

- [x] **L** C scalar widths: `c_int`, `c_long`, `c_short`, `c_char` and unsigned forms lowered at target width, not `i64`. A direct extern declaration whose parameters or return use `c_int`, `c_uint`, `c_long`, `c_ulong`, `c_short`, `c_ushort`, `c_char`, `c_uchar` or `c_bool` is declared at the C width from `freak_target` (`v4_target_c_scalar_carrier`: `c_long` is i32 on `x86_64-w64-windows-gnu`, i64 on the LP64 targets) and gets an internal `freak.cabi.*` shim with the FREAK signature (TY keeps these aliases as int/uint/tiny/bool). The shim narrows through checked runtime helpers (`freak_v4_cabi_check_int32` and friends: an out-of-range value fails with `int to C int32 conversion out of range`, exit 1, like the other checked conversions) and widens the C result by its signedness. `c_short`/`c_ushort` are new `std::ffi` aliases. Still fenced by name: C widths in FREAK task signatures, locals, pointees, casts, aliases, callbacks and function types (`native C scalar ABI not yet supported: ...`), `wchar`, and (until the rows below) extern task values, callbacks and variadics. Program: `examples/c_widths_native.fk`, linked with real C by `check_v4_native_c_widths`, which also matches every declaration against Clang's own signatures on all four `freak_target` triples. Progress, word bytes at a C boundary: a `lend s: word` parameter of an extern block member (TY admits only this word form, bible section 16.1) lowers to two C parameters, `const char*` to the word's own bytes and their byte length as `size_t` at the target's C width (`v4_target_c_size_carrier`, the pointer width: i64 on all four targets). The declaration's `freak.cabi.*` shim takes the word handle, reads its length through `freak_v4_word_bytes` and passes the handle's data pointer, so nothing is copied or dropped; the caller keeps the word and Meiya holds a shared loan for the call (no MIR or Meiya change: extern parameters already carry their `lend` mode). The bytes are not NUL-terminated for C and may hold NUL bytes. Named: by-value `word` (the help names `lend word`), `lend mut word`, word returns, words behind aliases, `lend word` in `@extern_callback` tasks and extern function pointer types (TY), variadic declarations with a `lend word` parameter and such declarations as task values (codegen). Evidence: `examples/c_words_native.fk` with `examples/c_words_native_helpers.c` (real C that only uses the length; `valgrind` clean), run exactly by `check_v4_native_c_words`, which compares its 8 declarations and 8 C call shapes with Clang on four targets (64 facts), checks that no shim builds, clones or drops a word, and runs 12 rejections; also in `tests/v4_owned_word_codegen.py`, plus nine `tests/v4_safety/cases/ffi/` cases (libc `strnlen` over lent words, loans ending with the call, missing `lend`, use after move, rewrite while lent, and the refused forms)
- [x] **M** Sign and zero extension attributes and default argument promotions. Extension attributes done with the C widths row: `v4_target_c_scalar_extension` puts `signext`/`zeroext` on i1/i8/i16 parameters and returns where Clang does (x86_64 Linux and Apple arm64 extend all three, Windows x64 only `_Bool`, AArch64 Linux none), now also on variadic declarations, calls through extern function pointers and `@extern_callback` trampolines. Default argument promotions: a `...` argument becomes the C type TY names (`v4_ty_variadic_arg_c_type`): `bool` and `tiny` zero-extend to C `int`, `char` passes as `unsigned int`, `float32` extends to `double`, and `int`, `uint`, `float`/`num` and raw pointers travel as `long long`, `unsigned long long`, `double` and pointers; codegen emits exactly that (`zext ... to i32`, `fpext float ... to double`) with no FREAK-level conversion first. Evidence: `check_v4_native_c_abi` compares every variadic call site in `examples/c_abi_native.fk` with Clang's lowering of the same call in C on all four targets, and C reads the promoted values back with `va_arg`
- [x] **M** Native C variadic calls. A direct call to a variadic extern declaration uses LLVM's `call RET (FIXED, ...) @f(...)` form and the declaration is `declare RET @f(FIXED, ...)`, so LLVM applies each target's own vararg convention (Apple arm64 varargs on the stack, Win64 floating varargs duplicated in integer registers); fixed C-width parameters narrow through the checked `@freak.cabi.narrow.KEY` helpers and a C-width result widens through `@freak.cabi.widen.KEY` (module assembly resolves the target-neutral `$T`/`$P`/`$R` markers and defines the helpers). No shim can forward `...`, so variadic declarations have none. Named rejections: variadic function pointer types and variadic extern task values (`native C variadic function pointers are not yet supported`), variadic `@extern_callback` tasks (TY: `@extern_callback tasks cannot be variadic`), word and aggregate varargs (MIR: `variadic call argument is not C vararg safe`). Program: `examples/c_abi_native.fk` calls libc `snprintf` and C helpers that read 8 mixed and 19 stacked varargs with `va_arg`; `check_v4_native_c_abi` runs it exactly, matches declarations and call sites with Clang on four targets and assembles each module
- [x] **M** Callback ABI details in both directions for the widened set. An `@extern_callback` task whose signature spells `c_int`, `c_uint`, `c_long`, `c_ulong`, `c_short`, `c_ushort`, `c_char`, `c_uchar` or `c_bool` gets a trampoline declared at the C width with Clang's extension attributes; it widens each argument by signedness, calls the FREAK task (which sees int/uint/tiny/bool) and narrows the result with the checked helpers, so a FREAK result that does not fit fails (`int to C int16 conversion out of range`, exit 1) instead of truncating. FREAK calls through extern function pointers with C widths (returned or passed by C, locals, shape fields, tuple slots, array elements, and C-width extern declarations used as task values, which are now the real C symbol) narrow checked and widen the same way. TY still rejects a callback whose spelled widths differ from the pointer type (`callback value must use extern ABI`). Named: C widths in FREAK task types, behind aliases and as pointees (`native C scalar ABI not yet supported: ...`), `wchar`, FREAK `bool` in C callback types, aggregates by value. Evidence: `examples/c_abi_native.fk` (C calls seven FREAK callbacks, FREAK calls C pointers, a stored FREAK callback round-trips through C, both narrowing panics checked) and the Clang comparison of trampoline definitions and indirect call sites on four targets (192 facts, 11 rejections); `tests/v4_review_guards/test_native_c_abi.py` repeats the round trip with real C. Note: Meiya moves a task value when it is called, so a pointer is called once per binding

Methods and generics:

- [x] **M** Impl methods with `self`, `lend self`, `lend mut self` receivers. An instance call `p.m(...)` resolves to the concrete impl body `T::m`; a by-value `self` passes the shape value, and `lend self` / `lend mut self` pass a pointer to the receiver's storage (a local, a field or element place, a tuple slot, or a lent `self` again), whose slot in the callee holds that pointer, so writes through `lend mut self` (fields or the whole `self`) reach the caller. MIR wraps the receiver of a lend method in a `Lend`/`LendMut` rvalue, so Meiya checks a loan, not a move; a temporary receiver is named at MIR (`lend receiver must be a place`), and concrete UFCS accepts an explicit `lend p` / `lend mut p` receiver. Chained calls, methods returning shapes, and calls between methods work. Receivers whose shapes own words work since the aggregate calling convention row; writes to their word slots and whole replacement through `lend mut self` release the old value since the drop order row. Generic impl methods and doctrine-bound calls are native through the monomorphization row, and dyn calls lower through vtables (the `dyn Doctrine` row). Named: lend locals other than loan bindings (the `lend` ABI row), a value passed to a lend receiver (`unsupported native conversion: P to lend P`). An impl method without `->` still has an `unknown` return type in TY and is refused natively, so void methods spell `-> void`. Program: `examples/methods_native.fk`, run by `check_v4_native_shapes` with six rejection cases
- [x] **XL** Generic monomorphization for tasks, shapes, routes (needs the A3 substitution facts). One MIR body per instance (callee plus concrete type arguments) for generic tasks and for methods of generic impls (receiver, operator, associated and UFCS calls on a concrete owner such as `Box<int>`), lowered after the source bodies with the substitution applied to parameters, annotations, associated owners and constructor heads. Meiya checks each instance with its concrete types, drops come from the instance's drop plan, and the templates stay in MIR but are never emitted. Closures inside generic tasks are lowered per instance (the nested and generic closures row). Instances work over scalars, words, shapes, tuples, fixed arrays, `maybe<T>` results, `lend` / `lend mut` parameters, `List<T>` values (a list literal in an instance lowers against the substituted `List<T>`, so its elements are checked with the concrete element type; push, `for each` and length run per element type) and recursion. Generic shape and route instances get their own named LLVM type and `; freak.layout` (and `; freak.payload`) note from the substituted fields, which the layout oracle checks on four targets; they nest (`Box<Box<int>>`) and hold words. Caps, named: depth 24 (`native generic instances nest too deeply`), 1024 instances per module (`native generic instance limit reached`, once), and 512 characters of type arguments (`native generic instance types grow too large`, which stops doubling polymorphic recursion). Also named: type arguments that cannot be inferred from the call's arguments (TY does not infer them from the binding or result yet), generic task values, generic C callbacks (TY's FFI check), associated calls on an uninstantiated owner (`Box::make(7)`, which TY does not resolve), impls that do not match their owner exactly, generic tasks on a C boundary, generic `never` tasks, a generic `main`, an inherent and a doctrine method of one generic owner sharing a name (`native body symbol has multiple definitions`, as for concrete owners), calls on impls over lifetime-parameter owners (`native shapes and routes with lifetime parameters are not yet supported: Holder<'static>::get`), and `Shared`/`Weak`/`SharedMut` arguments (`native Shared handles inside other types are not yet supported: Shared<int>`, the Shared row). A call with a `never` argument requests no instance and infers nothing, and `*mut never` is a concrete type argument (`Box<*mut never>`, `discard<never>`). Dyn erasure inside a generic task checks only the instances, and a vtable that only an uncalled template erases through is not emitted (`never_hop` in `examples/dyn_native.fk`); an uncalled template naming `List<T>` does not pull in the list runtime (`unused_list`). MIR snapshots restore instance bodies (`tests/generic_instance_snapshot_smoke.fk`, with forged headers, formals and call targets rejected). Program: `examples/generics_native.fk` (exact output and exit 22, `valgrind` clean), run by `check_v4_native_shapes` with `NATIVE_GENERICS_SYMBOLS`, `NATIVE_GENERICS_LAYOUTS` and 17 `NATIVE_GENERICS_REJECTED` cases (a list element that drifts from its instance's element type among them; a list field of a generic shape instance became native with the nested lists row), and `examples/generics_lists_native.fk` (exact output, exit 6, `NATIVE_GENERICS_LISTS_SYMBOLS`, valgrind clean)
- [x] **M** Doctrine-bound calls `T::method()` and UFCS in native code (front done). Through monomorphization: in an instance, `a.score()` with `T: Scored`, `T::score(a)`, a static `T::zero()` and a `Self` result resolve against the concrete type's impl (`Point::score`, `int::bump`), and UFCS on a generic impl owner (`Box<int>::size(lend b)`) calls its instance. Evidence: `best`, `best_ufcs`, `fresh` and `bumped` in `examples/generics_native.fk`. `dyn Doctrine` calls are the dyn dispatch row
- [x] **L** `dyn Doctrine`: fat pointer plus vtable (front done). First slice, lend dyn: a `lend w: dyn D` / `lend mut w: dyn D` parameter is `{ ptr data, ptr vtable }`. MIR Build seals one constant vtable per (concrete type, doctrine) pair erased and the vtable of each erasing `Lend`/`LendMut` (`v4_mir_dyn_vtable_*`, `v4_mir_dyn_erase_vtable`), and a dyn call stays a MIR `Call` (`dyn D.m`) with a sealed slot (`v4_mir_dyn_call_slot`), so codegen never looks up an impl. The vtable is the bible §1.6 layout: type id, size, align, drop (drop glue in place), clone (null), then one slot per doctrine method in declaration order; size and align come from freak_target at module assembly. A call loads slot `5 + k` and calls it with the data pointer first, which is the lend ABI of the impl's `lend self` / `lend mut self` body, so word results, aggregate arguments and `sret` results work unchanged. Erasure takes a local, field or element place of a shape, route, tuple, fixed array or scalar, and a dyn parameter forwards its own pair. MIR refuses a by-value `self` method through a loan (`dyn method takes self by value`) and `lend mut self` through a shared loan (`dyn method needs a lend mut receiver`); generic methods are not object safe in TY. Owned dyn values, type-form `lend dyn D` locals, owned dyn results, dyn values in aggregate slots and by-value `self` slots became native with the next row. Named: type-form `w: lend dyn D` parameters (as the lend ABI row fences type-form parameters), dyn loan results, the C ABI, generic doctrines, erasure of globals or of values holding loans, and erasure of generic shape and route instances (`native dyn erasure of generic shape and route instances is not yet supported: Box<NoFoo>`, until generic impls build their vtable slots per instance; a concrete type lent as dyn inside a generic task instance works, `hop_any` in `examples/dyn_native.fk`). Program: `examples/dyn_native.fk` (exact output, exit 234, `NATIVE_DYN_EXPECTED`), run by `check_v4_native_dyn` from `check_v4_native_shapes` with the layout oracle and a vtable oracle (note, constant and Clang agree on size and align, slot order matches the doctrine, tampered vtables fail), Clang assembly on four targets, a dispatch-only module (vtable type, no constants), five formerly refused programs that now run (`NATIVE_DYN_NOW_NATIVE`) and 17 rejection cases (a `lend mut` erasure through a shared `lend` parameter or a `lend`-typed local and the reserved `freak.dyn.` / `freak.vtable.` symbols among them)
- [x] **L** Owned and boxed `dyn Doctrine` values (`dyn D` locals and by-value parameters, `Box<dyn D>`, `List<dyn D>`, dyn results): drop through the vtable's drop entry from Meiya's plan, by-value `self` slots, type-form `lend dyn D` locals. An owned `dyn D` is the same `{ ptr data, ptr vtable }` pair as a loan whose data points at a heap box the value owns: MIR Build makes each owned erasure an explicit `DynBox` rvalue (`v4_mir_unary_dyn_box`) at every coercion site (local init, assignment, call and method arguments, returns, shape and route fields, list literal elements and `push`) and seals its vtable from MIR content (`v4_mir_dyn_erase_vtable`), so Meiya sees the concrete operand move into the box. Meiya treats owned dyn values and aggregates holding them as owned storage, so its sealed plan places every move, the local drops (`Drop`, `DropIf` under a runtime flag), replacement drops, `DropSlot` stores into dyn fields and list elements, and partial moves out of dyn fields. A discarded `DynBox` temporary has no local drop row: codegen places its cleanup at the expression statement. Codegen allocates the box with the concrete type's size (`@freak.dyn.alloc`, libc `realloc`; a failed allocation panics with `dyn allocation failed`), and a drop is `@freak.dyn.release`: skip a null (moved-out) box, call the vtable's drop entry (header slot 3) on the box, free it. Module assembly defines the allocator and the release only when the emitted code called them, as recorded while bodies, vtable drop entries and list helpers are generated, and generates vtable drop entries before the list runtime gate. So a module that only lends a type holding owned dyn values, directly or through lists, nested shapes and route payloads, defines the release and every list drop helper its vtable drop entry reaches (`NATIVE_DYN_LEND_ONLY` in `check_v4_native_dyn`, six programs assembled on four targets). Owned dyn values live in locals, by-value parameters, results, shape, tuple, fixed array and route payload slots, `List<dyn D>` elements and generic instances; the bible has no `Box`, so `Box<dyn D>` is a user generic shape holding an owned dyn (the owned dyn is itself the box). A by-value `self` doctrine method's slot is a private shim `freak.dyn.self.T::m(ptr data, ...)` that hands the boxed value to the impl (by address for aggregates, loaded for scalars) and frees the box; MIR still refuses it through a loan. The shim calls libc `free` and module assembly declares it when no other runtime has, so a module that only borrows dyn values of such a doctrine links (`NATIVE_DYN_BORROWED_CONSUMING` in `check_v4_native_dyn`), and such a module may not declare `free` itself (`native dyn runtime symbol conflict: @free`). Owned dyn locals, dyn fields and dyn list elements lend onward as the pair itself (`lend a`, `lend mut h.u`, `xs[i].m()`), and type-form `pilot w: lend dyn D = lend a` / `lend mut dyn D` locals hold a loan. Moved to the row below, by name: `for each` over `List<dyn D>` (items are copies and the vtable's clone is null), by-value reads of list elements (`native reads of dyn values out of list elements are not yet supported; lend the element`), dyn values in `maybe`/`result` carriers, maps and sets, task values and closures; `Shared<dyn D>` stays with the Shared row. A discarded aggregate literal holding dyn values is native with the drops row. Still named from the lend slice: type-form `w: lend dyn D` parameters (as the lend ABI row fences type-form parameters), dyn loan results, the C ABI, generic doctrines, erasure of generic shape and route instances. Program: `examples/dyn_owned_native.fk` (exact output, exit 0, valgrind clean), run by `check_v4_native_shapes` with the layout and ABI oracles, the vtable oracle (shim slots checked, a by-value slot pointed at the impl fails) and Clang assembly on four targets, 11 `NATIVE_DYN_OWNED_REJECTED` cases; `check_v4_native_dyn` now builds and runs five formerly refused programs (`NATIVE_DYN_NOW_NATIVE`); `tests/v4_owned_word_codegen.py` pins it; 36 cases in `tests/v4_safety/cases/dyn`
- [x] **M** Owned dyn values beyond lists and aggregates: `for each` over `List<dyn D>` (a lending loop item, since dyn values have no clone), moving an element out of a `List<dyn D>`, dyn values in `maybe`/`result` carriers, `Map`/`Set` values, task values and closures. A `for each` item of any element or fixed array slot that owns a dyn value is `lend xs[i]` through the loop's own loan (`v4_mir_type_has_no_clone`), so Meiya refuses to move it out, to change the list under it or to keep it past the list. `xs[i]` moves a whole dyn element out and leaves a null pair: Meiya refuses every later use it can see, and the same computed index taken again by the next pass of a loop panics (`list element was moved out; store a new one`) before the null vtable is read. `maybe<dyn D>` and `result<dyn D, E>` hold the box in `Some` or `Ok` beside a word or an error that owns nothing; `some(..)`, `ok(..)` and `or else` box concrete values, and the carrier's drop releases the box and the error word. A map entry owns its dyn value or a shape holding one: literals, `set` and `m[k] = v` box and drop the old value, `remove` and the map's drop release it. Task values (`task(u: dyn D) -> dyn E`, now Copy) and closures take and give a dyn value as a direct call does, and a closure captures one by borrow or by `mut` (the slot is the address of the owner's pair, nested closures included). By design: no sets or map keys of dyn values (not hashable) and no `Map.get` of them (it answers a copy; lend `m[k]`). Named neighbours that stay refused with their own rows, because no owned value of that kind is native there either: `move` captures (`native closure captures that move words are not yet supported`: an environment has no drop, A4 closure-environment ownership row), lists of carriers of dyn values, carriers and closure parameters that are aggregates holding one, a result error that owns more than a word, moves out of a map entry, and by-value reads of a list element that only holds one (lend it). Programs, exact output, exit 0, valgrind clean, in `check_v4_native_shapes` and `tests/v4_owned_word_codegen.py`: `examples/dyn_lists_native.fk`, `dyn_carriers_native.fk`, `map_handles_native.fk`, `dyn_task_values_native.fk`; refusals in `NATIVE_DYN_OWNED_REJECTED`; `tests/v4_safety/cases/dyn` (`loop_item*`, `list_element_*`, `carrier_*`, `map_*`, `task_value_*`) and `cases/borrowck_closures/dyn_*`
- [x] **M** Operator overloading in codegen: `Add` through `Neg`, `Eq`, `Ord`, `Index`. MIR resolves each operator on a user shape or route to one `Call` of the impl method (`V.add`, `V.equals`, `V.neg`, `Ver.compare`, `Grid.index`), so codegen only lowers calls, loans and tag tests and never resolves an operator. The left operand (the indexed base for `a[i]`) is the receiver and passes with the mode the impl declares: a `lend self` / `lend mut self` operator wraps it in `Lend` / `LendMut`, so Meiya checks a loan and writes through `lend mut self` reach the caller; route receivers now lend as pointers too. `!=` is `not equals`. `Ord` follows the bible's `compare(self, other: Self) -> Order`: `a < b` is `compare == Order::Less`, `>` is `== Greater`, `<=` is `!= Greater`, `>=` is `!= Less`, MIR's route tag test; `compare` must give back a route with unit cases `Less`, `Equal`, `Greater` (`Ord compare must give back Order`). `a[i]` calls `index` only on types without built-in elements, its operand lowered against the declared index type (`g[2]` narrows to `uint`), and an overloaded `a[i]` is a value, not a place (`overloaded index is not a place` for projection or `lend`). Built-in operators on scalars, words, arrays, lists and maps are unchanged; `Ord` is consulted only where the built-in comparison is invalid, so even `impl Ord for int` leaves `<` on ints alone. Operators work as call arguments and returns, in conditions and `while` headers, in compound `+=` (an indexed target such as `a[f()] += v` evaluates its index once; a lend-receiver compound on an indexed target works since the lend ABI row, whose plain-result rule ends the receiver loan), over field, element and tuple-slot operands, and on word-owning shapes (aggregate calling convention row). Named: an operator impl whose return type TY leaves unknown, as an arrow body does (`operator impl needs a declared return type`; for `compare` also `Ord compare must give back Order`), a temporary receiver of a lend operator (`lend receiver must be a place`, bind it with `pilot`), and lend operands (`other: lend Self`, Meiya's aggregate provenance). Operators on generic shape instances call the impl instance (monomorphization row). MIR facts: `mir_operator_overload_smoke`. Program: `examples/operators_native.fk` (exact output and exit code), run by `check_v4_native_shapes` with 15 operator rejections
- [x] **M** `IndexMut` (`a[i] = x`). On a type whose base has an IndexMut impl and no built-in elements, `a[i] = x` lowers to one statement call `T.index_mut(lend mut a, i, x)` (doctrine form `task index_mut(lend mut self, i: uint, value: T) -> void`, recorded in bible §1.6); the receiver loan, the index and the value evaluate in that order, as a place store evaluates its target first, and the base may be a local, a field or element place, or a lent `self`. Named: an `index_mut` that does not take `lend mut self`, a wrong arity, compound `a[i] += x` (`compound assignment through IndexMut is not yet supported`), a store into a type with only `Index`, a `fixed pilot` base, and a value that reads the base while the receiver loan is live (Meiya's overlapping mutable lend, as `g[0] = g[1]`; bind the value first). Program and rejections as above

Ownership in generated code (consumes A4 facts):

- [x] **L** Drops for all owned types from Meiya facts, including `DropIf` runtime flags. Every owned local (words, `result<word, word>`, and shapes, tuples, fixed arrays and routes holding words) now drops from Meiya's sealed drop plan (`v4_borrowck_publish_drop_plan`, read through `v4_mir_drop_plan_*`): `Drop` where Meiya's init dataflow says surely live, `DropIf` with a runtime flag only where live on some paths, nothing where surely moved; codegen fails closed when the plan misses an owned local. Discarded non-call values whose drop glue reads memory, aggregates holding route words or owned dyn values (a route literal `Msg::Text { body: w }`, `Order::Batch { ids: [1] }`, a shape literal holding a `dyn D`) spill to an entry-block slot (`%discard.B.R`) and drop there through the same glue as a local; a scalar slot projected out of a word-owning call result (`make("x", 4).n`, `make().n`) is read, then the call's result slot releases the whole temporary (`NATIVE_DROPS_NOW_NATIVE`, five programs, and `examples/drops_temporaries_native.fk`, exact output, valgrind clean, pinned in `tests/v4_owned_word_codegen.py`). Which reads own a value and which temporaries need a slot come from Runtime MIR (`v4_mir_runtime_*`), not from codegen. Any other part of a temporary (`make().name`, `trio(5)[i].1`, `XS[1]`) and a method that borrows one read a hidden local that MIR stores right before the reading statement, so Meiya checks its moves and loans and plans its drop (`examples/temporaries_native.fk`, `examples/temporaries_order_native.fk`, exact output, valgrind clean; `tests/v4_safety` `borrowck_moves/temporary_*`). Fills clone through the word and list helpers or the program's own `Cloneable` impl (`examples/fill_cloneable_native.fk`), and `maybe`/`result` values own any payload in any slot, route payloads included. Drop glue is unrolled per word leaf, so one aggregate may own at most 1024 words by value (`types/large_literal_limit`, `shared/payload_word_budget`); a list holds any number. Lists, maps, sets and `Shared<T>` handles, views and guards drop from the same plan
- [x] **M** Drop order and partial-move repair in native code. Owned locals at one drop site release in reverse declaration order. Drop glue runs in place on the slot and recurses through shapes, tuples and arrays; a route loads its tag and releases only the leaves of the case it holds. A partial move (a field, tuple slot or element place moved out, a word payload binding in `when` or `check route`) is a Meiya partial-move fact; codegen nulls the moved word leaves in place, so the aggregate's later drop releases the rest once and a store that repairs the slot needs no flag. Stores into word slots and whole replacement through `lend mut self` release the old value first (a `DropSlot` row). The operand of `?` on a `maybe` or `result` carrier is moved on both edges, so neither the error edge nor the continuing edge drops it. Programs: `examples/drops_native.fk` (exact output, exit 0; early return, reassignment, loops, conditional and partial moves, repair, slot stores, lent receivers, route payloads) and `examples/drops_try_native.fk` (`?` on result and maybe word carriers held in locals and parameters, in a loop and on a branch), clean under valgrind and both ownership audits and in `tests/v4_owned_word_codegen.py`; `check_v4_native_drops` (from `check_v4_native_shapes`) checks the site order, flags, partial-move nulls and `?` moves in the IR, with two rejections
- [x] **L** `lend` / `lend mut` native ABI (pointers), borrowed returns. FREAK-to-FREAK `lend` / `lend mut` parameters of scalar (`int`, `uint`, `tiny`, `num`, `float`, `float32`, `bool`, `char`), shape, tuple, fixed array and route type, and `lend mut word`, pass the address of the caller's named place; the callee uses it as the parameter's storage, so writes through `lend mut` reach the caller and nothing is copied or dropped (a shared `lend word` stays the word handle). Headers are `ptr nonnull align A dereferenceable(S)` for `lend` and `ptr noalias nonnull ...` for `lend mut`, sized from `freak_target`, with a `pass=lend` / `pass=lend_mut` note that the ABI oracle checks against each pointer's `noalias`/`nonnull`. Borrowed returns (`-> lend 'a T`, `-> lend mut T`) return the address of the place the returned loan names, and a local holding a loan (a borrowed result or `lend q`) is that address too. Meiya: a resolved method call whose declared result is plain data (scalars, or aggregates of them) carries no loan, so its receiver's loan ends once the result is bound, including a `lend mut self` method returning an aggregate by value and a lend-receiver operator compound on an indexed target (`slots[k] += v`). Named: lend parameters across the C ABI (extern, `@extern_callback`) other than `lend word` on extern declarations (C scalar widths row, word bytes at a C boundary), lend-typed parameters written as a type, task value types with lend parameters (indirect calls), other lend locals, `lend mut` of a module global, other pointee types. Word-slot stores and whole replacement through any loan release the old value first, through the drop plan's `DropSlot` row (drop order row). Documented in the V4 README (Lend calling convention). Evidence: `examples/lend_abi_native.fk` (exact output, exit 0) in `check_v4_native_shapes` (nine programs, 908 layout and 648 ABI probes on four targets, 44 rejections, ten of them for this row; an eleventh, an exclusive lend of a shared lend parameter, landed with the lists row) and in `tests/v4_owned_word_codegen.py`
- [x] **L** `Shared<T>` / `Weak<T>`: ref-count header, clone, downgrade, upgrade. A handle (`Shared<T>`, `Weak<T>`, `SharedMut<T>`) is one `ptr` to a counted box `%"freak.shared.box.T" = type { i64, i64, i64, T }` (strong, weak, borrow, payload; a `; freak.layout` note per payload the oracle checks on four targets) from the native runtime's `freak_v4_shared_*` helpers in `freak_llvm_runtime.c`, with atomic counts because bible §7.18 calls `Shared<T>` atomic. Strong counts handles plus live views and guards; weak counts `Weak` handles plus one reference all strong ones share. `Shared<T>::new` moves the payload in (allocation failure panics with `Shared allocation failed`), `clone` and `downgrade` add a reference, `upgrade` adds one only while strong is above 0 and answers `maybe<Shared<T>>`, and drops come from Meiya's sealed drop plan (handles are Move types; `Drop`, `DropIf` and reassignment release the old reference): the payload's drop glue runs once when strong reaches 0 and the box is freed when weak does. One private helper per payload type releases a strong reference. Meiya gives the results of `clone`, `downgrade`, `upgrade` and `borrow_mut` no loan on the receiver. Cycles of `Shared` leak by design (§4.4); nothing detects them. Handles cross FREAK calls by value and as `lend` / `lend mut` and ride in `maybe` / `result` carriers; a carrier drop releases only its `Some` or `Ok` handle, so a handle in a result's `Err` and a handle in `Ok` beside an owned error are named. Named: payloads owning more than 256 words (the drop helper releases each one; large scalar payloads stay valid), handles inside other types (shape fields, list elements, nested `Shared<Shared<T>>`, generic arguments such as `Box<Shared<int>>`), Shared values inside generic instances, `maybe`/`result` payloads in a box, and user declarations of the runtime entry points. Program: `examples/shared_native.fk` (exact output, exit 0, valgrind clean) in `check_v4_native_shapes`, also audited by `tests/v4_owned_word_codegen.py`, with 19 `NATIVE_SHARED_REJECTED` cases and run cases in `tests/v4_safety/cases/shared`
- [x] **M** `.borrow()` / `.borrow_mut()` / `.get_mut()` runtime borrow state. The box header holds the borrow state: the number of live readers, or -1 for one writer. `pilot v = s.borrow()` is a `lend T` at the payload that begins a read and holds a strong reference; a view while a `SharedMut` guard is live is a runtime panic, `Shared value is already mutably borrowed` (exit 101), because `.borrow()` has no error arm. `borrow_mut()` answers `err(BorrowError)` on any live read or write, else a guard that projects to the payload (`g.hp = 1`, word fields released once on store). `get_mut()` answers a `lend mut T` only when strong and weak are both 1 and nothing is borrowed: bible §4.4 amended so that a `Weak` that could upgrade during the loan also blocks it. Views and guards are owned locals in Meiya's drop plan (`v4_mir_local_is_shared_view` for a view binding), so their drop ends the read or write and releases the strong reference; codegen never infers a guard. `borrow_mut` now lends its receiver shared (the runtime guard carries exclusivity, as §4.4's example on an immutable binding shows), and `get_mut` keeps `lend mut`. Known gap: a view's loan stays live to the end of its task, which is conservative. Guard and view projections are borrowed storage: Meiya refuses to move a field out of a guard (`Meiya refuses to move out of a SharedMut guard`) or a view (a lend holder), so the box's slot is never left consumed. Interpolation reads fields through a guard and a view (`"{g.name}"`). Named: views of a payload whose loan is not an address (`Shared<word>`, whose loan is the word handle), loans of a guard, whole reads of a view (read through its fields), and a borrow not bound by its own `pilot`. Evidence: the `shared_native.fk` panic run in `check_v4_native_shapes`, and `tests/v4_safety/cases/shared` (`borrow_while_guard_panics`, `borrow_mut_busy_err`, `guard_released_on_drop`, `counts_run`, `weak_upgrade_run`, `get_mut_needs_lend_mut`, `borrow_mut_shared_receiver`, `guard_field_move`, `guard_field_return`, `view_field_move`, `guard_field_store_run`, `carrier_cleanup_run`, `result_err_handle`, `result_owned_error`, `word_view_refused`, `payload_word_budget`, `payload_scalar_array_build`, `guard_interpolation_run`)
- [x] **M** `Shared<T>` inside other types and generic instances (shape fields, list elements, nested handles, `maybe`/`result` payloads in a box), `Shared<dyn D>`, and `Shared::new` without type arguments. All native. A `Shared` or `Weak` handle is one owned slot of a shape, tuple, fixed array, route payload, list element, map value, generic instance or another handle's box, and a handle is indirection (`shape Node { kids: List<Shared<Node>> }` is finite); drop glue releases it once, a `for each` item and `m.get(k)` count one more reference, and the list and handle helpers that name each other are generated to one common fixpoint. A view or guard used whole names its payload place: it is lent, called on, indexed and walked, `g = v` replaces the value in the box, and Meiya ends those loans with the view or guard and refuses moves out of it. `Shared<dyn D>` and `Weak<dyn D>` are `{ ptr box, ptr vtable }` over the concrete handle's own box (`SharedDyn`, `v4_mir_unary_shared_dyn`), with views and guards that are `lend dyn D` pairs. `Shared::new(v)` takes `T` from its destination, or else from `v`; void and diverging arguments are named. Handles also cross task values and closures, and sit in `Ok` beside a word error. A `maybe` or `result` in a box is read through a view or guard as a copy (`v4_mir_place_is_boxed_carrier`; the one owned word is cloned), so `check`, `or else` and `?` keep working on carrier values and no tag is tested through a pointer; `g = some(v)` replaces the value and the box glue releases the active payload. Named neighbours: a carrier that itself holds a handle, `dyn` value or loan in a box, lists of carriers of handles, a handle in a result's `Err` or beside an owned error other than a word, `Shared::new` of a value that is already an owned `dyn D`, whole stores through an erased guard, moves out of a map entry (clone the handle), `move` captures, `SharedMut` guards in any type. Programs, exact output, exit 0, valgrind clean, in `check_v4_native_shapes` and `tests/v4_owned_word_codegen.py`: `examples/shared_fields_native.fk`, `shared_views_native.fk`, `shared_dyn_native.fk`, `shared_sums_native.fk`, `map_handles_native.fk`; refusals in `NATIVE_SHARED_REJECTED`; `tests/v4_safety/cases/shared` and `cases/borrowck_moves/loop_move_*`
- [x] **M** Raw allocation and free; remaining honor-rank operation matrix. The std::mem names are builtins wherever the program declares none of its own. `alloc(bytes)` initializes a `*mut T` binding (the binding names T; typed allocation of N elements is `alloc(size_of<T>() * n)`) with zeroed memory from an internal `@freak.raw.alloc` helper over `calloc`: `alloc(0)` is a unique pointer that still needs `free`, a negative size panics with `alloc size out of range` and a failed allocation with `raw allocation failed` (exit 101). `free(p)` takes a `*mut T` and calls `@free`; `@free`, `@calloc` and the `freak.raw.` prefix are reserved by name. `zeroed<T>()` is `freeze T zeroinitializer`; `p.read_unaligned()` is an `align 1` load; `null<T>()` takes its pointer type from the destination. `size_of<T>()` and `align_of<T>()` are never spelled as numbers: they are `ptrtoint` of `getelementptr` constants that LLVM folds per target. Layout types are scalars, raw pointers, tuples and fixed arrays of them and nongeneric shapes of them; generic, owning and unsized types are refused by name. A type argument keeps its spelled surface for the C width fence (`size_of<c_int>()` is refused by name), its array lengths must be non-negative constants, and a shape with a packed layout (`@layout(C, packed=N)`, bible 16.3), directly or nested, is refused by name because native records do not honor packing yet. Layout queries in constant contexts (root `fixed pilot`, array lengths, repeat counts) are refused as `layout queries in constant expressions are not yet supported`, because TY constants are target independent; the row below keeps that open. Honor matrix (bible 16.4): none for `null`, `size_of`, `align_of`, `is_null`; `.cadet` reads; `.pilot` writes, `alloc`, `free`, `zeroed`; `.ace` `offset`, `cast`, `read_unaligned`, `copy_nonoverlapping`, `lend *p`; `.commander` `direct_order`; each is refused by name outside `trust me` and below its rank. `copy_nonoverlapping`, `lend *p` and `direct_order` pass the rank check and are then refused as not yet supported. Evidence: `examples/raw_alloc_native.fk` in `check_v4_native_shapes` (twenty-one programs, exact output, the negative-size panic, a per-target module check on four triples) and in `tests/v4_owned_word_codegen.py`; valgrind clean; `NATIVE_RAW_ALLOC_REJECTED` (44 named rejections, rejection sum 187); twenty-three `tests/v4_safety/cases/unsafe` cases
- [x] **S** Layout queries in constant contexts: `size_of<T>()` / `align_of<T>()` in root `fixed pilot` constants, array lengths (locals, parameters, shape fields) and repeat counts. A V4 constant has one value on every target (TY runs before a target is chosen and a fixed array type must mean the same thing everywhere), so TY evaluates each query on every registered `freak_target` (`v4_target_spec_at`, carriers and C struct rules from `v4_target_carrier_size` / `v4_target_struct_layout`, the same answers as the codegen layout notes) and folds it only when all of them agree (`v4_ty_const_layout_query_scan`, called from the integer constant evaluator, so MIR repeat counts and canonical array types see the value too); pinned in bible 7.18. Layout types are the in-body set: scalars, raw pointers, tuples, fixed arrays and nongeneric shapes of them. Named: a value that differs between targets (`constant layout query differs between targets: size_of<*mutint>() is 8 on x86_64-unknown-linux-gnu and 4 on wasm32-unknown-wasip1`; it still folds per target in a task body), types that own something or are generic parameters, C width aliases and packed shapes, and queries outside integer arithmetic. A read of a root `fixed pilot` whose value TY folds (int, uint or tiny, layout queries included, or a `true`/`false` literal) now lowers in MIR to that literal (`v4_mir_root_const_literal_read`), so native code reads it; before this every root constant read stopped at codegen (`native symbol values currently support only task pointers`), which other constant types still do. Evidence: `examples/layout_consts_native.fk` (exact output, exit 0, valgrind clean) in `check_v4_native_shapes`, whose module check finds the same folded records and parameter types on every layout target, 9 constant cases in `NATIVE_RAW_ALLOC_REJECTED`, and `tests/v4_safety/cases/unsafe/layout_query_*` (a run case plus the array length and root constant refusals)

Collections and loops:

- [x] **L** `List<T>`: literal, push, get, length, typed storage. A list is an owned header `%"freak.list.header" = type { ptr, i64, i64 }` (data, length, capacity; a named record with a `; freak.layout` note the oracle checks on four targets) over a buffer typed per element type (scalars, words, task and raw pointers, shapes, tuples, fixed arrays, routes), from libc `realloc`/`free` through private module helpers. MIR seals `push`/`length` as builtin list calls (`builtin::list::push` 401, `builtin::list::length` 402) over a `lend mut` / `lend` of the receiver; `get(i)`, `xs[i]` and `xs[i] = v` are one checked `Index` place that panics with V3's `index i out of bounds (len n)` (exit 101). `push` moves its item in and doubles the capacity from 4 with overflow checks; a typed destination gives `[]` its type. Lists are Move types in Meiya's drop plan: each element type gets one drop helper (element words, then the buffer), and lists cross FREAK calls by value (aggregate convention) and as `lend` / `lend mut`. Meiya now refuses an exclusive loan rooted at a shared `lend` parameter (it let `push` on a lent list, and `lend mut p.x` passed on, through). Named: lists of `maybe`/`result`, list operators, moved list captures, user `realloc`/`free` declarations (lists inside other types landed with the row below); `task main(args: List<word>)` stays refused (`main must not declare parameters`, the V3 entry contract). Documented in the V4 README (Native lists). Evidence: `examples/lists_native.fk` (exact output, exit 0, out-of-bounds panic run) in `check_v4_native_shapes` (twenty-one programs with the generics, nested lists, list sums, maps, Shared, raw allocation and lend slot rows; 15 list rejections in `NATIVE_LISTS_REJECTED`, which held 19 before the nested lists row lifted three and the list sums row one) and in `tests/v4_owned_word_codegen.py`; valgrind-clean on Linux x86_64
- [x] **M** `List<T>` inside other types (shape fields, tuple and array slots, nested `List<List<T>>`), lists of `maybe`/`result` values, and list items of routes that own words. All three are native. A list is a shape field, tuple or fixed-array slot, route payload field, list element (to depth 32) and field of a generic shape instance (`Bag<int>`), and types may hold lists of themselves, directly or mutually (`shape Dir { subs: List<Dir> }`, `route Tree`, generic `Node<T>`, `shape Party { members: List<Member> }` with `shape Member { sub: Party }`: a list is indirection, bible 1.5, and by-value cycle tracking restarts at each list boundary, so shapes holding each other by value stay refused); its header is one owned slot whose layout the `; freak.layout` / `; freak.payload` notes carry, places reach it through field and checked index projections (`b.items.push`, `g[i].push`, `g[i][j]`, `lend mut pair.0`), a move out nulls the slot, and the aggregate's glue from Meiya's sealed drop plan calls the element helper, so inner lists (and their words) are released before the outer `free`. Meiya projects loans of `b.items` and `g[i]` onto the owner: a push on, store into, exclusive loan of, or walk that mutates the owner while the inner loan lives is refused (11 `tests/v4_safety` borrowck_lends cases, 2 moves cases, and `types/recursive_through_list_runs.fk`). A for-each item holding lists or route words is a deep copy through a private `@"freak.list.clone.T"` helper (fresh buffer per list, route leaves cloned for the tagged case), which lifts the route word item fence; a discarded aggregate temporary releases its list leaves; dyn vtable drop entries are emitted before the list helpers they call; a tuple destination types a `[]` slot, through nested tuples too; a shape whose list field no emitted body uses still gets the header type and layout, with no list runtime (`examples/lists_unused_shape_native.fk`, which checks both). A `maybe`/`result` carrier is an element by value (bible 7.4): the MIR sum proof admits it in an `Index` place over a list of exactly that carrier, a `UsePlace` read of one, a `LoopItem` over a shared list loan, the item `push` moves in, and a `lend` / `lend mut` list argument of a checked call; a read moves the element out (a carrier is not Copy) and Meiya refuses the list afterwards, the element drop helper releases the carrier's one word field before `free`, a for-each copy clones that field only when nonzero, `xs[i] = v` releases the old word through Meiya's `DropSlot`, and a carrier reached only through a list still gets its type definition. Program: `examples/lists_sums_native.fk` (exact output, exit 0, valgrind clean) in `check_v4_native_shapes` with `NATIVE_LIST_SUMS_LAYOUTS`, `NATIVE_LIST_SUMS_HELPERS` (each defined once, word fields addressed, drops release before `free`, clones skip empty fields) and 9 `NATIVE_LIST_SUMS_REJECTED` cases, 8 `tests/v4_safety` cases (moves, lends, option_result, bounds) and `tests/v4_owned_word_codegen.py`. Native lists have no `pop`, so there is no carrier pop to lower. `[v; N]` over a word, a list, or a fixed array or tuple of them moves v into slot 0 and clones it into the rest (bible 1.15), and task values, alone or in other types, take and give back lists with the direct call ABI (`examples/lists_fill_native.fk`, exact output, valgrind and ownership-audit clean; `tests/v4_safety` `list_fill_*` and `task_value_list_*` cases). A fill of a value with its own `Cloneable` impl calls that impl for every later slot (`examples/fill_cloneable_native.fk`), and a carrier element's payload may be a word-owning aggregate, another carrier, a list or a `Shared` handle; a loan payload stays named. `==` between lists, and between values that hold one, is not in V4 and is refused by name (`docs/v4-migration.md` section 17). Program: `examples/lists_nested_native.fk` (exact output, exit 0, valgrind clean) in `check_v4_native_shapes` with `NATIVE_NESTED_LISTS_LAYOUTS`, `NATIVE_NESTED_LISTS_HELPERS` (each defined once; outer drop helpers call the inner helper before `free`) and 14 `NATIVE_NESTED_LISTS_REJECTED` cases (one lifted by the list sums work) (a type holding a list of a type whose check is still in progress is memoized only once that check succeeds), and in `tests/v4_owned_word_codegen.py`
- [x] **L** `Map<K, V>`: literal, access, mutation. A map is an owned header `%"freak.map.header" = type { ptr, i64, i64, ptr, i64 }` (entries, length, capacity, index, slots; a named record with a `; freak.layout` note the oracle checks on four targets) over an dense entry buffer `{ K, V }` and an open-addressed index (linear probing, at least twice the length, from 8 slots), from libc `realloc`/`free` and the list growth helpers. Removal moves the last entry into the freed one and closes the index slot by backward shift (one probe cluster, no rebuild). Keys are `word` (FNV-1a over the bytes, compared by content), `int`, `uint`, `tiny`, `char` and `bool`; values are scalars, words, shapes, tuples, fixed arrays and routes. MIR seals `Map::new()`, `set`, `get`, `remove` and `length` as builtin map calls (`builtin::map::*`, codes 403 to 407) over a `lend mut` / `lend` of the receiver; a typed destination gives `{}` and `Map::new()` their type, and a later duplicate literal key wins. Semantics pinned in bible 7.4 (native slice): `m[k]` is a checked `Index` place that panics `map key not found` (exit 101) and `m[k] += v` / `m[k].f = v` update it in place; `m[k] = v` is `m.set(k, v)` (insert or replace, key and value move in, the old value is dropped); `get(k)` gives back `maybe<V>` holding a fresh copy (words cloned); `remove(k)` gives back `bool` and leaves the map untouched for a missing key; lookups lend their word key. A lend of `m[k]` is a loan of the map, so Meiya refuses `set`, `remove`, `m[k] = v` and moves of the map while it lives, and an entry store whose right side lends the map exclusively. Maps are Move types in Meiya's drop plan (one drop helper per map type releases key and value words, then both buffers) and cross FREAK calls by value and as `lend` / `lend mut`, also through generic instances. `for each` over a map is refused by name (the bible gives Map no iteration order). Named: maps inside other types, `num`/`float`/shape/tuple keys, `maybe`/`result` and collection values, `get` of aggregates that own words, map operators, maps and sets at a C boundary (also nested in an extern function pointer type), user declarations of the map helpers and memmove/memset intrinsics. `keys`/`values`/`pairs`/`merge`/`get_or`/`Map::from` stay refused as missing methods. Literal keys and values may hold `and` / `or` and `?`, typed or inferred, wired by MIR like list elements (lookups, `set` arguments and entry stores refuse control flow by name). Evidence: `examples/maps_native.fk` (exact output, exit 0, missing-key panic run, valgrind clean) and `examples/maps_control_native.fk` (each probe prints when it runs) in `check_v4_native_shapes` (twenty-one programs with the nested lists, list sums, Shared, raw allocation and lend slot rows, 27 map and set rejections) and in `tests/v4_owned_word_codegen.py`; `tests/v4_safety` map cases in borrowck_lends, borrowck_moves, bounds, mutability and option_result. Documented in the V4 README (Native maps and sets)
- [x] **M** `Set<T>`. A set is the map representation with `{ T }` entries: `Set::new()`, `add` (a duplicate is dropped), `contains`, `remove` (both `bool`) and `length`, sealed as `builtin::set::*` (codes 408 to 412), with the map key types and the same loans, drops and named refusals. Sets are not iterable (`for each needs iterable source`); `union`/`intersect`/`difference`/`subset_of` stay refused as missing methods. Evidence: the set half of `examples/maps_native.fk` in `check_v4_native_shapes`
- [x] **M** `for each` over lists, with pattern bindings (front done). Per decision 3 the loop lends its source: MIR lowers it to a shared loan `_for_each_source`, an `int` index local and a `LoopItem` over both (a sealed list loop item; codegen reads it as a checked element copy, word leaves cloned), so pushing to, storing into or `lend mut` of the source in the body is a Meiya error. A temporary source is owned by the loop. Tuple and sequence patterns bind from the item; `break`, `continue` and early returns drop exactly the live items. Other iterables keep the opaque `LoopItem` and stay refused natively. Evidence: `examples/lists_native.fk` (words, tuples, shapes, `[w, h]` over `List<[int; 2]>`, a temporary source, a `lend mut` list walked then pushed), the `mir_for_each_*` smokes pinned to the new shape, and three Meiya rejections in `check_v4_native_shapes`
- [x] **S** Decision: does `for each x in xs` consume `xs`? Closed 2026-10-25 (maintainer): no, the loop lends `xs`, as V3 does; Meiya's move rule changes with the `for each` row above
- [x] **S** `with growth` loop form: runs natively, and a body that does not change the condition's pilot is rejected (`training arc with growth must mutate condition subject`)
- [x] **M** Map and list destructuring. List half: a `when` arm `[a, b]` over a list matches exactly that length and `[]` an empty list (MIR tests `length() == N` through a shared loan before any element read; before this, list arms were tested as always true and read elements past a shorter list's end into a bounds panic), nested in route payloads and lists too; `pilot [a, b] = xs` and `for each [a, b] in rows` read the first elements through checked index places. Evidence: `examples/lists_nested_native.fk`, `tests/v4_safety/cases/bounds/nested_list_pattern_length.fk`. Map half: out of scope, decided by the project owner 2026-11-25: the bible defines no map pattern (bible 1.7 now says so plainly); maps are read with `m[k]` / `m.get(k)`

Closures:

- [x] **L** Closure environment struct plus function pointer (front done for captures). A closure value is `{ ptr code, ptr env }`; the env is `%"freak.closure.env.<task>.<offset>"` with one slot per capture (`ptr` for borrow and mut captures, the value for copy and move), an entry-block `alloca` per closure expression in the creating frame, and a `; freak.layout` note. MIR Build lowers each closure body (native build driver only), and its capture locals and modes are the sealed MIR facts codegen reads. The env stays on the stack because codegen accepts a closure value only as a local's initializer and as a callee. Named: reassignment, storage in other types, immediately called closures, `copy` captures of owned values. Word parameters and results, nested closures and closures capturing closures now run (rows below), and environments own what `move` takes (A4 closure row). Escaping closures (heap env plus drop) are the follow-up. Evidence: `examples/closures_native.fk` (exact output, 23 closure bodies) in `check_v4_native_closures`, 284 layout probes on four targets and 14 rejections
- [x] **M** `Callable` / `MutCallable` / `OneShot` call paths. All three extract the code and env pointers and call with the env first (after an sret slot); arguments use the FREAK aggregate convention. Meiya enforces each doctrine: shared borrows, exclusive `mut` access, OneShot consumed on its first call. Evidence: `examples/closures_native.fk` calls each kind (a `mut` closure writes an `int` and a shape field through to its owner); the OneShot-twice and rewrite-on-loan cases are refused by Meiya in `check_v4_native_closures`
- [x] **M** Closure return-type inference. MIR Build seals the result from the lowered body's `give back` values and re-runs return coverage, in native builds and now in analysis MIR too (`v4_mir_lower_ty` lowers each closure body into an unpublished scratch MIR and keeps only the sealed type, a disagreement diagnostic and the effect summary), so the Closure rvalue, its local, its calls and editor hover carry it. TY infers the result from an arrow body or every `give back` of a block body (skipping nested closures) using facts TY owns: literals, operators, closure and task parameters, annotated `pilot` locals in brace scope, task calls, shape literals and fields; it says `unknown` (provisional) for forms it cannot type, and MIR's seal is what consumers see. Disagreeing returns are `Yuuko found closure returns that disagree: int and word`, from TY or, when TY could not type a return, from MIR. Evidence: `closure_capture_smoke` checks TY, analysis MIR and the native seal agree on all seven closures (`->bool` where TY used to say `->unknown`), `closure_capture_editor_smoke` checks hover and LSP hover on a closure binding show `(value:int)->bool`, and `check_v4_native_closures_nested` names both disagreement paths
- [x] **M** Nested and generic closures. Nested is done natively: Parse records closures nested in closure bodies, HIR returns the innermost closure at an offset, MIR Build lowers a closure inside a closure body through its task's context signature (symbol `freak.closure.<task>.<outer>.<inner>`, env allocated in the outer closure body's frame), and the capture scan lets a nested closure's parameters shadow outer names. Closures capturing closures run by borrow, copy (Callable is Copy), `mut` (a MutCallable) and `move` (a OneShot into a OneShot); Meiya refuses a MutCallable call through an immutable lend and a OneShot call through a borrow, and keeps a captured closure's loans live through its holder. Evidence: `examples/closures_nested_native.fk` (exact output, 28 closure bodies, 7 nested, `valgrind` clean) in `check_v4_native_closures_nested`, 328 layout probes on four targets and 7 rejections. Generic closures are done natively: a closure in a generic task is lowered once per instance, inside that instance's body and under its substitution (TY's closure type with the env applied, so every parameter, capture, local and result is concrete; symbol `freak.closure.<instance>.<offset>`, such as `freak.closure.apply<int>.541`, nested ones extending it). The template's closures are never emitted (codegen keeps `native generic closures need a monomorphized task body` for a template body), and a generic task nobody calls emits no closure. Meiya checks the template for every type argument (a borrowed `T` capture cannot be given back by value even when the only instance is `keep<int>`) and each instance with its concrete types, so an instance whose `T` is `word` meets the same word fences as a nongeneric closure. Evidence: `examples/closures_generic_native.fk` (exact output, 22 closure bodies over 17 instances and one nongeneric task, parameters, move, mut, borrow and nested captures, generic shapes and tuples, closures calling generic tasks, `valgrind` clean) in `check_v4_native_closures_generic`, 252 layout probes and 36 ABI probes on four targets and 7 `NATIVE_CLOSURES_GENERIC_REJECTED` cases, plus `tests/v4_safety/cases/borrowck_closures/generic_closure_*`. Still named, as for concrete owners: closures in impl methods, generic impls included (`native closures are lowered only in ordinary tasks`)
- [x] **M** Closure effect summaries so mutable writes through captures are allowed safely. MIR Build reads each lowered closure body (native or analysis scratch) for a per-capture effect, `v4_mir_closure_capture_loan_effect`. A write to a lend-free leaf of loan-bearing captured storage (the `int` slot beside a lend, a field written through the lend) and a mutating method on a part that holds no loan install nothing and run. A store of `lend x` or `lend mut x` of another capture (alone or in an aggregate literal: `holder.0 = lend mut b`, `p = Peek { r: lend c, n: k }`) transfers a loan: the summary marks the target and source captures in the creating frame (`v4_mir_capture_takes_loan` / `v4_mir_capture_gives_loan`) and Meiya keeps the source on loan to the target from the closure's creation on, for owner writes, moves, overlapping lends, the end of the owner's block, the next pass of a loop and returned holders. The closure runs any number of times, so a source appears nowhere else in its body and a `lend mut` source once. Refused by name (`Meiya cannot follow this closure write into loan-bearing captured storage`): loans of the closure's own locals or of captures that hold loans themselves, loans copied out of another holder, stores through an index or a loan, `lend mut` or a nested `mut` capture of the target. A method on a loan-bearing receiver is refused in and out of closures (`Meiya cannot carry a lend-bearing aggregate across a method call yet`). Outside closures a loan is now stored into existing aggregate storage natively too (`outer = inner`, a route reassigned, array slots in a loop), since Meiya ends a loan with its owner's block (#324), follows it through holder moves, treats a write through a moved `lend mut` as a use of the moved value, and refuses an owner write that meets the loan of a loop's last pass; a store of a loan into storage a parameter lends, or through any loan (`h.r = lend t`, in closures too), stays named (`native writes that store a loan into storage the task borrows are not yet supported`), because tasks have no effect summary and Meiya follows such a store only by the loan's own text. Word, list, map and dyn loans in slots and collections whose elements hold loans stay named with the lend slots of the lend ABI row. Programs, exact output, `valgrind` clean, in `check_v4_native_shapes` with layout checks and 14 `NATIVE_LEND_SLOTS_REJECTED` cases and in `tests/v4_owned_word_codegen.py`: `examples/lend_slots_native.fk`, `examples/lend_slot_stores_native.fk`; four `tier3_closure_installs_*` refusals in `check_v4_native_closures_nested`; `contract_region_conditional_alias_smoke`; `tests/v4_safety/cases/borrowck_closures/closure_*` and `cases/borrowck_lends/lend_slot_*`, `loop_rewrite_*`, `moved_loan_*'

V3 parity blockers (found by the tier 4 parity run, `tests/v4_parity/run_parity.py`; each was a compile-time refusal of a V3 program, never a miscompile):

- [x] **M** Bootstrap root pilot type inference. Repro: `pilot a = 1` then `pilot b = a + 2` at file root stopped at MIR with `root pilot type is unknown` (4 parity programs: suite `03_string_interp`, `test_arithmetic`, `test_comparison`, `test_strings`). MIR Build now lowers the module init before every other body and types an unannotated global whose initializer TY's constant typing cannot read (`a + 2`, word concatenation, comparisons, `g.length()`, method calls) from the lowered initializer, as V3 infers it; the type lives on the module init's Global place (`v4_mir_module_init_global_ty`), so `v4_mir_global_ty`, task bodies and restored snapshots read the same type with no new table. An initializer with no type (a `void` call) stays named (`root pilot type is not supported yet`). Evidence: `examples/bootstrap_roots_native.fk` (bootstrap root mode, exact output, valgrind and ownership-audit clean), run by `check_v4_native_parity_blockers` and pinned in `tests/v4_owned_word_codegen.py`; build command cases `bootstrap_global_expr_infer` and `bootstrap_shape_global` in `check_v4_build_command`; the four parity programs pass
- [x] **M** Shape-typed root pilots. Repro: `pilot p = Point { x: 3, y: 4 }` at root stopped with `root pilot type is not supported yet` (2 parity programs: suite `test_impl`, `test_shapes`). Done: shape, tuple and fixed array globals whose every leaf is a scalar copy bits (reads, field reads in interpolation, by-value `self` calls, field writes, whole replacement), so `test_impl` passes. Globals whose owned leaves are words are native too: Meiya does not track globals, so codegen keeps them safe by value. A read deep-copies the global (the list clone helper), a read of one field or slot (`pilot n = hero.name`) copies that part (Meiya sees a copy, not a move), and a field store, slot store or whole replacement drops the old words first (Runtime MIR marks global-rooted places as replace-dropping). After main returns, the global releases its words, as word globals do (the ownership audit sees none left). `test_shapes` passes. Globals holding lists, maps or handles stay named (`root pilot type is not supported yet`; `NATIVE_PARITY_BLOCKER_REJECTED` has a List<word> shape and a list global). Evidence: `examples/bootstrap_roots_native.fk` (scalars) and `examples/owned_roots_native.fk` (words) run exactly and valgrind-clean in `check_v4_native_parity_blockers` and the owned word test.
- [x] **M** Root `fixed pilot` constants of any type. Repro: a word, float, char, tuple, shape, route or array constant read stopped at codegen with `native symbol values currently support only task pointers`. A constant has no storage, so a read TY does not fold now lowers the constant's own initializer again as a fresh value of the constant's type (`v4_mir_root_const_inline_read`; word literals read their plans from the constant's HIR item, a chain of constants is bounded at 32); an unannotated constant TY's constant typing cannot read (`"a" + "b"`) takes its initializer's type. Projections rooted at a constant (`PAIR.0`, `GRID[1]`) read that temporary like a call result, word interpolation reads such constants, and an array literal against a declared `[T; N]` is checked by MIR (`array length mismatch`) instead of being typed as `List<T>`. Named: projections of word-owning slots out of a constant (`native projections of temporaries that own words are not yet supported`, as for call results), `lend` / `lend mut` of a constant (`lend source must be a place`). Evidence: `examples/parity_blockers_native.fk` (exact output, valgrind and ownership-audit clean), run by `check_v4_native_parity_blockers` with 10 `NATIVE_PARITY_BLOCKER_REJECTED` cases; `tests/v4_safety/cases/types/const_word_shape_reads_run.fk`, `const_array_length_mismatch.fk`
- [x] **S** `for each` over a fixed array. Repro: `for each x in xs` with `xs: [int; 4]` stopped at codegen with `native rvalue not yet supported: LoopItem`. The loop has the list loop's shape and decision 3: it lends the array (or an owned temporary, so `for each y in make()` and constant arrays work), tests the index against N, reads `_for_each_source[_for_each_index]` into the item and steps the index before the body, so `continue` works; Copy elements (scalars, tuples, nested arrays of them) are read as they are and a word element is cloned from a borrow of its slot. A write to the array inside the loop is a Meiya error; elements that own other storage (shapes, lists) are named (`for each over a fixed array of owned elements is not yet supported`). Evidence: `examples/parity_blockers_native.fk` and the bootstrap roots example; safety cases `for_each_array_words_run`, `for_each_array_owned_items`, `for_each_array_write_while_lent`
- [x] **S** Meiya: `say h.m()` when `m` takes `self` by value. Repro: `pilot h: H = H { n: "a" }` then `say h.s()` was refused (`Meiya refuses this move while the value is borrowed`; golden `06_shape_interpolation`). The word say lends is the call's own temporary result, so its loan names no place (`v4_borrowck_lend_of_literal` now covers a call's owned word result) and no longer overlaps the moved receiver; the call's moves and returned loans are still collected from the call. Evidence: the parity blockers example, safety cases `say_by_value_self_word_run` and `say_by_value_self_then_use` (h stays moved), refusal `tier3_parity_moved_receiver`; golden `06_shape_interpolation` passes
- [x] **S** Meiya: a loan taken to compute a fresh value. Repro: in a task, `pilot m = g.length() + 1` then `g = g + x` on a global word was refused (`g stays on loan`). A binary result (arithmetic, comparison, concatenation; never a loan type) holds no loan, so the operands' loans end with the statement for the liveness test at a later write, as for a bare call; it is still not an explicit loan for same-statement exclusivity (`poke(lend mut a) + poke(lend mut a)` stays legal). Evidence: both example programs; safety cases `binary_result_loan_ends_run` and `binary_result_keeps_named_loan` (a named loan used after the rewrite still refuses it), refusal `tier3_parity_named_loan_live`

## Tier 4: everything V3 ships (the "replaces V3" line)

Language surface V3 has:

- [x] **M** `|>` pipe (lowered in tier 1, decision 9)
- [x] **M** `eventually`: decided (open decision 4, closed 2026-12-05): blocks run at scope exit, newest first, as V3.5 does since PR #365. MIR Build lowers a copy of each pending body at every exit of its scope (fall-through, `give back` after the value, `break`, `continue`), plus `eventually if`; leaving a body and `?` under a pending body are named. Panic and `process::exit` stay with tier 5. Evidence: `examples/eventually_native.fk` in `check_v4_native_eventually` (V3.5's expected lines, 7 rejections), `tests/v4_safety` `eventually_*` cases
- [x] **M** `isekai` blocks (bible 5.7). MIR Build lowers the body as a fresh scope: locals declared before it are hidden inside its source range (`an isekai body cannot see x from the world it left`), and at its closing brace each `bringing back` name moves into a new local of the enclosing scope, declared at its name in the list. An undeclared, repeated or already-existing export, a malformed list and `give back` / `break` / `continue` leaving the body are named. V3.5 does not accept `isekai`. Evidence: `examples/isekai_native.fk` in `check_v4_native_isekai` (exact output, valgrind clean, 8 rejections), `tests/v4_safety` `isekai_*` cases
- [x] **M** `foreshadow` / `payoff` (bible 5.2). `foreshadow pilot x = value` (also `pilot mut`) declares x as `pilot` does and marks it; `payoff x` and `payoff { a, b }` must name marked bindings in scope and lower to nothing. A foreshadow of anything but one pilot binding, a payoff of an unmarked or unknown name and a malformed list are named. Requiring the payoff is the tier 5 pairing row. V3.5 accepts neither. Evidence: `examples/foreshadow_native.fk` in `check_v4_native_foreshadow` (exact output, valgrind clean, 5 rejections), `tests/v4_safety` `foreshadow_*` / `payoff_*` cases
- [x] **S** `knowing this will hurt,` / `sadly` / `for science,` prefixes. Native at the start of a call statement or when arm (the call runs as it would bare); before a non-call or inside an expression each is named. V3.5 accepts none of them; caller enforcement is the tier 5 row. Evidence: `examples/call_prefixes_native.fk` in `check_v4_native_call_prefixes` (exact output, 6 rejections), `prerelease_tier1_surface_sweep_smoke.fk` misplaced modes, `tests/v4_safety` `call_prefix_*` cases
- [x] **M** Anime operators `PLUS ULTRA`, `NAKAMA`, `FINAL FORM`, `TSUNDERE` (bible 5.4). Decided 2026-12-06 (maintainer): bible semantics, not V3.5's prefix forms. MIR Build lowers binary `a PLUS ULTRA b` = a * (1 + b * b) and `a NAKAMA b` = a + b + a * b * 0.1 (int: a * b / 10, as V3.5, so `10 NAKAMA 20` is 50), left to right at `+` precedence, and postfix `x FINAL FORM` = x * x and `x TSUNDERE` (-x for int or num, `not x` for bool), tighter than prefix operators. Operands are int or num of one type; operands read twice (both of NAKAMA, the right of PLUS ULTRA, FINAL FORM's) must not call anything, and each refusal is named. A build that uses FINAL FORM prints the bible's "...FINAL FORM activating. Please stand by." as a warning; the 5-second pause is not taken. V3.5's prefix `PLUS ULTRA x` / `FINAL FORM x` / `TSUNDERE x` do not parse in V4 (migration guide). Evidence: `examples/anime_operators_native.fk`, `check_v4_native_anime_operators` (exact run, announcement, 5 refusals), `prerelease_tier1_surface_sweep_smoke.fk`
- [x] **M** Bitwise operators V3.5 gained after 0.16.0: `&`, `|`, `^`, `~`, `<<`, `>>` on int (Rust precedence: shifts below `+`/`-`, then `&`, `^`, `|`, all above comparisons; shift counts use the low six bits; `>>` is arithmetic), `&=` `|=` `^=` `<<=` `>>=`, and `0x` / `0b` integer literals with `_` separators. Infix `|` must not collide with closure pipes or `|>`, and `&&` / `||` keep the 'spelled and / or' diagnostic. V3.5 reference: `tests/v3_v35_language.py` case `bitwise_operators`. Native: the lexer reads the operators and compound forms (`>>` stays two `>` tokens, so `List<List<int>>` still closes, and MIR Build reads two touching `>` as one shift); `0x` / `0b` tokens carry their decimal value as V3.5's do; a `|` right after an operand is bitwise OR and any other `|` still opens a closure. MIR Build splits nine Rust-order tiers into the binary kinds `BitAnd`, `BitOr`, `BitXor`, `Shl`, `Shr` and the unary `BitNot` (int on both sides, int result); codegen emits `and`/`or`/`xor`/`shl`/`ashr` with the count masked to its low six bits, so no shift is poison. `|>` stays V4's loosest operator (`1 | 2 |> f()` pipes the whole OR, bible 1.16). Named: non-int operands (`bitwise operators work on int values`, once, on the operator), malformed and out-of-range radix literals, octal, `&&`, `||`. Evidence: `examples/bitwise_native.fk` (V3.5's `bitwise_operators` and `bitwise_operand_order_and_pipe` lines plus compound list/field writes, closures, sign-keeping shifts; exact output, valgrind clean) in `check_v4_native_bitwise` (masked shifts checked in the module, 12 `NATIVE_BITWISE_REJECTED` cases), `prerelease_tier1_named_diagnostics_smoke` (hex and binary values, `hex-digits`, `hex-range`) and 3 `tests/v4_safety` numeric cases. Documented in the V4 README (Bitwise operators and scalar conversions)
- [x] **S** Other V3.5 additions after 0.16.0: `{expr}` interpolation, `word.byte_at(i)`, `word.code()`, `chr(code)`, `word.clone()`, `num.to_fixed(d)`, `io::write` / `io::write_err`, `fs::result_modified_ms`, and the "'x' is a FREAK keyword" diagnostic. All native; `fs::result_modified_ms` came with V3.5's fs result handles (`examples/std_fs_checked_native.fk`, std row below). A code-like brace body is lexed at its source offset (HIR) and lowered as one expression (MIR) with V3.5's rules: `\{` / `\}` escapes, object-like text stays text, unclosed code is `unterminated interpolation expression`; `byte_at`, `code`, `chr` (U+FFFD outside bootstrap), `clone`, `to_fixed` and `io::write` / `io::write_err` are word intrinsics with V3.5's runtime results; a lone keyword in braces and the statement keywords as binding names get V3.5's keyword error. Named: bad operand types and counts, non-displayable values, strings with braces inside an interpolation, while `fs::stat_checked` / `fs::result_*` are typed result handles now (a word where the handle int belongs is an argument type mismatch). Evidence: `examples/v35_additions_native.fk` (V3.5's exact output, valgrind clean) in `check_v4_native_v35_additions` (13 `NATIVE_V35_ADDITIONS_REJECTED` cases) and 4 `tests/v4_safety` cases
- [x] **M** V3.5 methods V4 lacked, a gap no row covered (found by writing the migration guide and by building every method bible section 7 lists on both compilers): `List::new` / `with_capacity` / `filled`, `.capacity()`, `.clear()`, `.contains(v)`, `.join(sep)` and a real `.reserve(n)`; `word.split(sep)`, `word.checksum()` and `word.to_num()` as bible 7.2's `maybe<num>`; `int`'s `wrapping_*`, `shr_logical` and `rotate_*`; `ByteBuffer.byte_at` / `set_byte`; the prelude's `ask`. All native with V3.5's output for the calls V3.5 has. Not in V4, with a replacement in `docs/v4-migration.md` section 17: `parse_int` / `parse_num` / `parse_status` (use the `maybe` parsers), `min_by` / `max_by` (V3.5's own literal selector, bible 7.4) and list `==`. Evidence: `examples/v35_methods_native.fk`, `v35_input_bytes_native.fk` and `word_to_num_native.fk` in `check_v4_native_v35_methods` (14 named refusals) and `check_v4_native_parity_blockers`, their word programs clean under ASan in `tests/v4_owned_word_codegen.py`, and seven `tests/v4_safety` cases
- [x] **M** `use module::{items}`, glob imports across files. A build starts at the entry file and the module graph (`v4_module_graph_build` in freak_driver, rows in freak_session's `v4_module_*`) loads every file the top-level imports reach, once each, so modules may import each other (bible 17.4; V3.5's binder rejects cycles): `use a::b::{x, y as z}` and `use a::b::*` are `a/b.fk` beside the entry file, `use a::x` is item `x` of `a.fk`, `self::` is V3.5's spelling of the same root, and `use std::m` is the file std.toml names for `m` under the standard library root build_v4.py passes (FREAK_HOME/std, else the checkout's std/). The files are joined into one input; freak_resolve checks each selected item against its module (declared there, launched unless the module is std) and binds task aliases, and build_v4.py maps diagnostics back to each file. Named: `module not found` (no file and no file-local `a::` items), `unknown standard module`, `module declares no such item`, `imported item is private`, `module imports need a selected list` (`use tactics` of a user module), nested std paths, aliases of non-task items, and the shared namespace fences of the module graph row. `std::mem` and `std::ffi` stay compiler facades. Program: `examples/modules_native/` (main.fk, tactics.fk and logistics/supply.fk importing each other, plus std/math.fk; exact output, valgrind clean), run by `check_v4_native_modules` from `check_v4_native_shapes` with 13 `NATIVE_MODULES_REJECTED` cases (each checks the file:line:col it points at), and 19 cases in `tests/v4_safety/cases/modules`
- [x] **M** `launch` visibility in generated symbols. `launch`, `launch(universe)` and `launch(package)` parse before a task, shape, route, variant, alias, doctrine or fixed pilot as one Visibility child of the item (`v4_hir_item_visibility`); `launch use` re-exports, `launch impl`/`extern` and unknown scopes are refused by name. In a multi-file build only launched (universe) tasks keep external linkage; module-private and `launch(package)` tasks, std tasks included, are `define internal` (freak_resolve records them, codegen reads `v4_module_symbol_is_private`). One-file builds load no module graph and keep their historical linkage. Evidence: `NATIVE_MODULES_EXTERNAL` / `NATIVE_MODULES_INTERNAL` and the one-file linkage case in `check_v4_native_modules`, `launch-use` in the tier 1 surface sweep smoke
- [x] **M** Annotations carried to codegen where V3 does. V3.5's parser skips every annotation except an extern member's `@link_name("symbol")`, which names the C symbol; V4 links the same symbol natively and keeps item annotations (`@deprecated`, `@protagonist` on tasks). A local binding's annotation, which V3.5 skips, stays named in V4 because its bible meaning (5.1) is the tier 5 rows. Evidence: `examples/annotations_native.fk` in `check_v4_native_annotations` (exact output, the `@abs` declaration and call in the module, valgrind clean, 2 rejections)
- [x] **S** `done` as block terminator (bible 1.2): a `done` that starts its line closes a block; one after code on its line is refused (whether `say 1 done` should close is an open bible question). The lexer reads a `done` that starts its line as `}`; when the file has one, a first pass finds block header lines without `{` (task, if, else, repeat, for each, when, eventually, ...) that a `done` at the same indentation closes, and the real pass puts an empty-span `{` at the end of each. A `done` after code on its line is named. V3.5 accepts neither form. Evidence: `examples/done_blocks_native.fk` in `check_v4_native_done_blocks` (exact output, 2 rejections), `tests/v4_safety` `done_*` cases
- [x] **M** Scalar conversion methods V3 has: `to_num()`, `to_int()`, `to_word()` on int, num and bool (`int offers no method to_num` was #143). Native: `.to_int()`, `.to_uint()`, `.to_tiny()` and `.to_num()` convert between `int`, `uint`, `tiny` and `num` (V3's `int <-> num` cross conversions, bible 7.3) through MIR's `NumConvert` and the checked numeric runtime, so a value that does not fit traps; a conversion to the receiver's own type gives the value back; int/bool/num `.to_word()` was already native. Named as missing methods: `bool.to_int()` / `bool.to_num()` (V3 has neither), `big`, `float` and `float32` `.to_num()`, and `word.to_num()` (bible 7.2's `maybe<num>`, not native yet); arguments and type arguments are refused by name. Evidence: `examples/scalar_conversions_native.fk` (exact output, three trap runs, valgrind clean) in `check_v4_native_scalar_conversions` (7 `NATIVE_SCALAR_CONVERSIONS_REJECTED` cases) and 2 `tests/v4_safety` numeric cases

Modules and packages:

- [x] **L** Module graph query; real resolver beyond file-local. The module graph query and cross-file import resolution landed with the `use module::{items}` row. Tasks now have module scopes: resolve renames every private task of a user module and every non-entry task another module also declares to `<module>::<name>` (std: `std_<module>::`) in the HIR item and in each identifier that binds to it through its module or a use, as V3.5's binder renames AST names, so TY, MIR Build and codegen read no new tokens and the name is the (mangled) LLVM symbol. Private helpers repeat across modules, locals may reuse another module's private task name, two modules may launch one name. Named: `local reuses a module-scoped task name`, `imported name is declared by this module too`, `two uses select one name`, `name is imported from two modules`, private calls, `item spells a module-scoped task name`. Evidence: `examples/modules_scopes/` (exact output, valgrind clean) in `check_v4_native_module_scopes` (10 symbol pins, 7 rejections), safety `scoped_task_run`/`scoped_param`. Types, constants and globals have module scopes too: before HIR stores type texts, `v4_resolve_bind_item_scopes` renames an item another module also names (or a local of a module that does not import it, or an alias or `m::x` path reaches) to `<module>__<name>` in the token stream, and the joined input is read once more, so every later stage sees one name per item. `use a::b` and `use a::b as x` name a module whose launched items are `b::item`, in types, expressions and interpolations, and any item can come in under another name. Named: `local reuses a module-scoped name`, `two uses bind one namespace`, a module path to a private or missing item, a spelled scoped name, an extern task two modules declare. Evidence: `examples/modules_names/` (exact output, valgrind clean) and a globals build in `check_v4_native_module_names` (4 type pins, 13 rejections), safety `own_shape_run`/`alias_shape_run`/`namespace_run`/`local_shadow_run`. Not covered, refused by name: `launch use` re-exports, and a local shadowing an imported module-scoped name in an inner scope (bible 17.4)
- [x] **L** Hangar package loading in V4 builds. The entry's enclosing `hangar.toml` (V3.5's upward walk) names project `[modules]` and `[dependencies]`; path, Git and registry dependencies load as Hangar units, and dependents select items through `[exports]` (`use geo_kit::{area, perimeter as edge}`). `use dep` and `use dep as d` name the package, whose exports are `d::item`. `freak build|run|check|test --v4` prepares the package graph with V3.5's own code (`package_prepare_project_sources`: resolution, fetching, `hangar.lock` and `.freak/store/` verification, `--locked`/`--offline`/`--frozen`) and gives the compiler the verified lock snapshot (`graph=`, `project=`), which names every package root, edge and manifest fact; `build_v4.py` (`tools/package_graph.py`) verifies what Hangar left and never fetches. A manifest project builds only a source declared by `project.entry`, `[modules]`, `[tests]` or the default `tests/*_test.fk`. Named: glob and inner-module package imports (V3.5 has neither), missing exports, undeclared export modules, `dependency package not found`, `dependency needs Hangar's package graph` (a build tool that prepares none: `freak v4`, `freak doc`), `source is not declared by its project`, and V3.5's words for a missing, stale, legacy or altered lock and a missing or altered store package. Evidence: `examples/packages_native/` in `check_v4_native_packages` (exact output, 5 modules from 3 units, 12 package trees, 10 import and 6 lock/store rejections); `tests/v4_package_route.py` in `tests/v4_cli_route.py` (offline fixture Git repository and loopback registry: V3.5, `--v4` and `build_v4.py` print the same lines, and V3.5 and V4 refuse 14 faults with the same words). Looser than V3.5: the project's own code may import a file beside the entry that `[modules]` does not name
- [x] **M** `launch(package)` package-private visibility. `launch(package)` items are importable by every module of their Hangar unit (the entry's project, or one loaded package) and get internal linkage; a dependent package selecting one through `[exports]` is refused (`imported item is package-private`), and a package's modules resolve `use` only inside their package, so no other path crosses the border. Evidence: `examples/packages_native/` (geo_kit's `launch(package)` helpers used by its shapes module) and `tier4_packages_package_private` in `check_v4_native_packages`; one-unit builds keep `package_run` in the modules safety cases. The bible 17.5 exposure rules (public APIs naming package-private types) are not checked yet
- [x] **M** Per-module incremental invalidation. `build_v4.py --incremental` (opt-in; default builds are unchanged) links a multi-module program from one native object per module, and the compiler no longer lowers, borrow checks or emits the bodies of modules an edit does not reach: before the compile `plan_reuse` in `tools/v4_incremental.py` names them from the previous build's record (`reuse=<path>`, `facts=`), and after it every key and every symbol a skipped module defines or needs is checked against the program just compiled. Any mismatch, and any error, compiles the whole program again, so diagnostics always come from a full compile. Reading, lexing, resolve and TY still cover the whole program. Each module is keyed by the SHA-256 of its text and its package's `hangar.toml`, those of every module it reaches through its uses (transitively; package exports and prelude pairs count, and each std module reaches every other std module of the build because std files write no `use`), the module-scoped names those modules declare (another module declaring the same name changes them) and the build identity (compiler binary hash, root mode, target, panic policy, optimization level, Clang, tool schema). The compiler reports the graph with the named argument `units=on` (`v4_module_edges` in freak_session, `v4_module_body_module` in freak_driver: `v4-unit-edge`, `v4-unit-scope` and `v4-unit-body` lines); `tools/v4_incremental.py` splits the program's LLVM module into one module per source module (own bodies with hidden linkage, private helpers and constants copied, generic instances as `linkonce_odr` copies, mutable globals defined once in the entry's object), reuses an object only when its key and its link interface (defined and declared symbols) both match, and reports every module's state and reason (`new`, `unchanged`, `text`, `dependency`, `interface`, `compiler`, `root-mode`, ...). Named fallbacks (`v4-incremental=off reason=...`) link the whole module: one module, debug info, an unknown LLVM line, a body with no source module; wasm and `--emit-llvm` builds do not split. Measured ([perf_lab.md](../../../../../benchmarks/v4/perf_lab.md), `edit_lab.py`): a 21-module, 14,542-line program rebuilds in 2.6 s after an edit to one module and 2.0 s with no edit, against 14.5 s for a clean build. Follow-up: `freak build --v4` does not offer it yet. Evidence: `examples/incremental_native/` in `check_v4_native_incremental` (9 steps: cold; unchanged reuses all; editing b compiles b, a and main and reuses c and std::math; editing c compiles c and main; a module-scope rename compiles a and b by interface; another root mode, then another compiler binary, compiles every module; an entry global named like b's compiles b and a; exact output and the same output as a clean build at every step, valgrind clean); the existing module, scope and package examples build and run identically with `--incremental`; `tests/v4_incremental_skip.py` compares the code of every module that was not skipped with a full compile (11 programs, 41 skipping compiles); `tests/v4_review_guards/test_incremental_reuse_plan.py` pins the plan, the mid-build edit and the lost-object cases

Standard library through V4:

- [x] **L** `std::fs`, `std::process`, `std::time`, `std::math`, `std::random`. Progress: `std::math` is native: `use std::math::{...}` joins `std/math.fk` and every task runs with V3.5's exact output (`examples/std_math_native.fk`, `check_v4_native_std`, valgrind clean). V3.5's `time::now_ms`, `time::monotonic_ns`, `time::sleep`, `process::pid`, `process::exit`, `process::platform_name`, `process::env`, `fs::write`, `fs::append`, `fs::exists` and `fs::delete` lower as closed intrinsics (MIR identities 141 to 151) over the runtime calls V3.5's LLVM backend makes (`freak_v4_system_runtime.c`; word results are fresh owners): `examples/std_system_native.fk` runs with V3.5's exact output and exit status 3, and `std::test` (which exits through `process::exit`) builds (`examples/std_test_native.fk`, exit 1). The rest of V3.5's system builtins are refused by name in MIR (`V3.5 system builtin is not native in V4 yet`) instead of typing as unknown and failing in codegen with `native rvalue not yet supported: Unknown`; a program's own `time`/`fs` item keeps its meaning (`tests/v4_safety/cases/types/system_*`). V3.5's directory and shell builtins `fs::make_dir`, `fs::list_dir`, `process::exec`, `exec_capture`, `set_env`, `input`, `executable_path`, `stdout_is_terminal` and `platform_is_windows` are closed intrinsics too (MIR 187 to 195; words lent in, fresh owners out; the shell calls flush output first): `examples/std_shell_native.fk` makes, lists and removes a directory and runs commands that mean the same to sh and cmd.exe (exact output, valgrind clean, in `check_v4_native_std` and `tests/v4_owned_word_codegen.py`, fenced on wasm32). V3.5's shell-free command tickets (`process::command_new` ... `command_release`, 25 builtins, MIR 196 to 220) run through V3.5's generation-checked table: `examples/std_command_native.fk` runs itself as the child (captured, piped stdin, inherited, missing executable; exact output, valgrind clean, in `check_v4_native_std` and `tests/v4_owned_word_codegen.py`, fenced on wasm32). V3.5's checked file system surface (56 builtins, MIR 221 to 276: `fs::*_checked`, `fs::*_ticket`, the `fs::result_*` readers and `fs::sha256_bytes`) runs over V3.5's generation-checked result handles and directory tickets, typed from one table of V3.5's checker rows: `examples/std_fs_checked_native.fk` writes, reads (text and bytes), stats, lists, renames and removes through handles and a directory ticket (exact output, valgrind clean, in `check_v4_native_std` and `tests/v4_owned_word_codegen.py`, fenced on wasm32). `fs::read_checked` is V4's `fs::read` result in every file that does not declare or import its own `fs::read` (such a file is refused with `fs::read_checked needs the built-in fs::read`; V3.5 only lets `check result` take its `CheckedReadResult` apart). The `fs::read` shape follows the bible (7.7, `result<word, word>`; `process::arg` the same), bootstrap root mode keeps V3.5's words, and the migration guide (section 13) shows the change. `std::random` runs unchanged (`examples/std_random_native.fk`: secure ints, ranges, bits, fill and hex over the OS source, exact output); tests/suite 11 passes in the V4 parity gate
- [x] **L** `std::json`, `std::http`, TCP. Progress: TCP is native: V3.5's legacy `tcp::connect` / `send` / `recv` / `recv_all` / `close` (also bare, `tcp_connect` ..., as `std/http.fk` spells them) and the managed `tcp::socket_*` handles (listen, accept, connect, status, eof, local port, timeouts, ByteBuffer send/receive, close) are closed intrinsics typed from V3.5's checker rows (MIR 277 to 292): `examples/std_tcp_native.fk` talks to itself over loopback (exact output, valgrind clean, in `check_v4_native_std` and `tests/v4_owned_word_codegen.py`, fenced on wasm32). `std::json` and `std::http` build from strict files too: std modules keep V3.5's root scope (TeRiRi's decision, 2026-12-12; per-module root mode in parse), V4 gained `word.to_upper()` (Unicode 17, MIR 293), `List.pop()` (MIR 414) and V3.5's `to_num` / `char_to_word` in std, and both modules now count in bytes so V3.5 and V4 agree. Evidence: `examples/std_json_native.fk` (output recorded from V3.5, in `check_v4_native_std`) and `check_v4_native_std_http` (strict `examples/std_http_native.fk` plus V3.5's `tests/v35_std_http_client.fk` fixture against the loopback server: exact stdout and request bytes). Both fenced on wasm32 at their ByteBuffer symbols.
- [x] **M** `ByteBuffer`. V3.5's surface runs natively with V3.5's exact output: `ByteBuffer::new()`, `with_capacity(n)` and the 21 methods (status, capacity, cursor, LE/BE ints, words, slices, release) lower as closed intrinsics (MIR 164 to 186) over V3.5's generation-checked buffer table (`freak_v4_byte_buffer_*` in `freak_v4_system_runtime.c`). A ByteBuffer is a Copy i64 handle, so copies name one buffer as in V3.5; `write_word` lends, `read_word`/`to_word` give back fresh owners; runtime declares are emitted only when used. It is a type of its own: an int where a ByteBuffer is expected, a wrong argument count or type and an unknown method are named. Also `w.byte_length()` (UTF-8 bytes) and a MIR snapshot code for `List.reserve` (413). Evidence: `examples/std_bytes_native.fk` in `check_v4_native_std` (9 programs, 17 `NATIVE_STD_REJECTED` cases) and `tests/v4_owned_word_codegen.py`, fenced in `tests/v4_wasm_parity.py` (no buffer table on wasm32); `tests/v4_safety/cases/types/byte_buffer_*`
- [x] **M** `std::algorithm`, `math3d`. Both are native with V3.5's exact output. `std::math3d`: `use std::math3d::{...}` joins `std/math3d.fk` and vectors, cross/dot, normalize, matrices, rotation, perspective and transforms run (`examples/std_math3d_native.fk`) over V3.5's `math::sqrt`, `pow`, `sin`, `cos`, `tan`, `floor` and `ceil` (num to num, libm, MIR identities 134 to 140); `math3d_mat4` takes its sixteen parameters on one line because V4 does not continue a task header over lines (surface gap). `std::algorithm`: `std/algorithm.fk` runs unchanged (`examples/std_algorithm_native.fk`: int and word merge sorts, binary search, find/contains/count/unique/reverse/copy/join, sum/max/min, `list_sort_int`/`list_sort_word`). Decision: V3.5's word-array handles stay builtins in strict V4 files (they are std::algorithm's public API; generation-checked tickets of `freak_v4_compiler_array_runtime.c`, a program's own task of the same name wins). It also needed V3.5's bare `extern task` form (a runtime bridge: int and ByteBuffer as i64, no trust me; `freak_word_compare` lowers to V4's word compare, MIR 152), `word_builder::*` (MIR 153 to 163, V3.5's builder table) and `List.reserve(n)` (a capacity hint), and a Meiya fix: a word declared in one loop, used and moved, was refused whenever a sibling loop followed. Named: bare extern word or other non-int types (`bare extern task type has no runtime bridge`), unknown `word_builder::` members, wrong builder and reserve argument types. Evidence: both programs in `check_v4_native_std` (6 programs, 13 `NATIVE_STD_REJECTED` cases), valgrind clean, `std_algorithm_native` in `tests/v4_owned_word_codegen.py` and fenced in `tests/v4_wasm_parity.py` (no builder table on wasm32); `tests/v4_safety/cases/ffi/bare_extern_*`, `types/array_handle*`, `types/list_reserve_*`, `borrowck_moves/*sibling_loop*`
- [x] **M** `std::convert`, `std::version` and the V3.5 word surface they build on. `use std::convert::{...}` / `use std::version::{...}` join `std/convert.fk` and `std/version.fk` unchanged and run with V3.5's exact output. V4 gains V3.5's word operations as closed word intrinsics (MIR identities 127 to 133, `freak_v4_word_runtime.c`): `<`, `<=`, `>`, `>=` between words (memcmp over the UTF-8 bytes, then the shorter word first, as V3.5's `freak_word_compare`; both operands are lent), `trim()` (ASCII whitespace), `replace(old, new)` (non-overlapping, left to right; empty `old` copies) and `repeated(n)`; results are fresh owned words. Named: a word ordered against another type (`invalid binary operation`), wrong argument counts and types (`word intrinsic argument count mismatch` / `type mismatch`). Evidence: `examples/std_text_native.fk` (31 lines, exact, valgrind clean) with the other std programs in `check_v4_native_std` (7 `NATIVE_STD_REJECTED` cases), pinned in `tests/v4_owned_word_codegen.py`; `tests/v4_safety/cases/types/word_*`
- [x] **M** Std prelude. V3.5's CLI pastes the `always` modules of `std.toml` (math, string, convert, algorithm, json, version) into every build, so V3 programs call `std_abs`, `string_reverse` or `json_parse` without `use`. Decided (TeRiRi, 2026-12-09): on demand in bootstrap root mode only. A `--bootstrap-root` entry that calls a task it neither declares nor imports gets the `always` module that declares it joined and seen whole (module graph `v4_module_graph_prelude`, resolve through `v4_module_prelude_imports`); the program's own task of that name wins (module scopes keep the std one apart), and strict files still write `use std::...` (`unknown task: std_abs`, pinned as `tier4_std_prelude_strict`). Evidence: `examples/std_prelude_native.fk` (math, convert, version and an own `std_min`, exact output, valgrind clean, in `check_v4_native_parity_blockers`); `tests/suite/07_math_stdlib` passes the parity runner. Suite 08 and golden 04 waited on the `std::string` row (byte escapes), now ticked
- [x] **L** `std::string`. Native: `use std::string::{...}` joins `std/string.fk`, and every task builds and runs on V4 with V3.5's output wherever the two compilers' word units agree (ASCII text, and any text for `string_reverse` / `string_char_count`). Lengths, pad widths and offsets count each compiler's word units, V3.5 bytes and V4 scalars (migration guide section 3), so `string_pad_left("é", 2, "0")` is `"0é"` on V4 and `"é"` on V3.5. The byte-wise UTF-8 scans of `string_reverse` and `string_char_count` read byte values (`byte_at`, `byte_length`, both compilers count bytes there) instead of `"\x80"`-style byte-escape literals, which V4 words (valid UTF-8 only) cannot hold. `string_reverse` walks a byte cursor and appends each decoded scalar with `word_builder::append_char`, so it stays linear on V4 (a `char_at` per scalar rescans the word there); V3.5's output is unchanged, malformed input and NUL bytes included. `string_reverse`'s counter `back` (a V4 keyword binding that died in codegen) is now `walked`. `word_builder::*` is native since #449. Evidence: `examples/std_string_native.fk` in `check_v4_native_std` (UTF-8 reversals, char counts, trims, offsets, a 100,000-scalar reversal inside the gate's 10 s limit, identical to V3.5's C route); tests/suite `08_string_stdlib` and golden `04_words_stdlib` pass the parity runner; the bootstrap prelude reaches `string_reverse` (`examples/std_prelude_native.fk`).
- [x] **M** `std::tls`. Native: `use std::tls::{...}` joins `std/tls.fk` unchanged (bare `extern task`, `ByteBuffer` and the `tcp::` socket builtins are native), and V4 links the TLS runtime units (`freak_tls*.c` over the vendored mbedTLS) into exactly the programs whose module declares a `freak_tls_*` symbol, as V3.5 links them only for programs that use `std::tls`. The units are `tls_source`/`tls_file` rows of `native-runtime.manifest`: `build_v4.native_link_command` and the parity runner add them per module, and `freak bootstrap-v4` snapshots and ships them in the bundle (`runtime-sha256.manifest`) without adding them to the inventory every build checks; the launcher checks, copies and links them only for a std::tls module (always from source, like V3.5). Evidence: tests/suite `13_tls` (loopback client and server: TLS 1.3, ALPN, verification, backpressure, close, error paths) passes the V4 parity gate and builds and runs through the unlocked development bundle (`tests/v3_v4_bootstrap_ci.py`, the release path; the launcher passes the install's std root, `FREAK_HOME/std` else the `std/` beside the bundle)
- [x] **S** `std::crypto` (SHA-256, HMAC, PBKDF2). `std/crypto.fk` runs unchanged over `ByteBuffer` and the bare extern bridges: `examples/std_crypto_native.fk` (the tests/suite 12 vectors: SHA-256, HMAC-SHA256, PBKDF2, constant-time compare) in `check_v4_native_std` with V3.5's exact output, and tests/suite 12 now passes in the V4 parity gate (`tests/v4_parity`)
- [x] **L** COCKPIT UI facade. Native: `use std::ui::*` joins `std/ui/window.fk` unchanged, its 30 `ui::` builtins are closed intrinsics over V3.5's Win32 runtime, linked only into Windows programs that draw (from the checkout and from the bundled launcher), and `packages/cockpit` builds through V4 from one source both compilers accept, because the modules of an `alternative-3` unit keep V3.5's module rules. Evidence: `check_v4_native_ui`: every builtin, the package's six examples and its test suites give V3.5's trace over a recording platform layer; the Windows modules call the symbols the linked units define; a target with no backend fails in the linker by name, as V3.5's does. On Windows the same programs run over the recording layer, and `std_ui`, `mission_control` and `sortie` also link the real backend (V4 CI run 51295637750, `linked=yes`)
- [x] **M** `std/` files borrow-clean under Meiya. A `use std::<m>::*` probe joins each std module whole, so Meiya checks every task; all 18 modules (`std.toml`'s rows plus `std/path.fk`, listed in a scratch copy because no row names it) reach codegen with no diagnostic, except `std::runtime` (V3.5's LLVM backend glue, word pointers as ints: refused by name, `std::runtime is V3.5 backend glue`); `std::http_server` and `std::json_document` were Meiya clean and stopped in codegen until their builtins became native (row below). Std modules parse as bootstrap files, so they keep V3.5's word `fs::read` / `process::arg` and get the std prelude (`std/zip.fk` calls `json_parse` without `use`). Evidence: `check_v4_native_std_meiya` (modules=18 clean=17 refused=1), which fails when a module gains a Meiya diagnostic or an exception starts to pass
- [x] **M** `std::http_server` and `std::json_document` through V4. Native: `use std::json_document::*` / `use std::http_server::*` join `std/json_document.fk` and `std/http_server.fk` unchanged, and every builtin V3.5's checker types under those roots (31 `json_document::`, 40 `http_server::`, the live/retained counters included) is a closed intrinsic, MIR identities 301 to 371, typed from V3.5's checker rows (`v4_ty_json_document_signature`, `v4_ty_http_server_signature`) and bridged in `freak_v4_system_runtime.c` to the same `freak_runtime.c` functions V3.5's LLVM wrappers call (strict document table; llhttp and the event loop). Tickets are ints; word and ByteBuffer arguments are lent (`send_bytes` too), word and ByteBuffer answers fresh owners. V4 restriction: a request word reads each byte that does not start a whole UTF-8 scalar as U+FFFD (obs-text header values); `request_header_value_bytes` / `request_body` keep the raw bytes. Named: an unknown member (`V3.5 system builtin is not native in V4 yet|http_server::serve has no V4 contract`), argument counts and types (`word intrinsic argument count mismatch` / `type mismatch`), the private `@freak_v4_json_document_` / `@freak_v4_http_server_` symbols; wasm32 is fenced (native targets only). Evidence: `examples/std_json_document_native.fk` (every json_document builtin, facade and direct) and `examples/std_http_server_native.fk` (a loopback server and a `tcp::socket_*` client in one process: keep-alive, query, headers, a chunked trailer, `send_bytes`, `http_send_json`, a missing `send_file`, a malformed request, the counters after close), exact output recorded from V3.5's LLVM backend, valgrind clean, in `check_v4_native_std` (7 new `NATIVE_STD_REJECTED` cases) and pinned in `tests/v4_owned_word_codegen.py`; `check_v4_native_std_meiya` (modules=18 clean=17 refused=1)

Toolchain:

- [x] **L** `freak build` / `freak run` / `freak test` routed through V4 in the native CLI. `freak build|run|check [FILE.fk] --v4` sends one source through the bundled preview launcher (`cli_v4_route` in `src/cli/v4_forward.fk`); with no file it builds the `hangar.toml` entry found as V3 finds it (walking up, or `--manifest-path=PATH`). `run` executes the program with its exit status and the arguments after `--`. `freak test --v4` discovers tests as V3 does and builds each with `freak build SOURCE --v4` (pass, failed exit, and `build_failed` with the rendered V4 diagnostic; `--json` too). Named and fenced: V3.5 stays the default until the parity rows pass; a project's packages load as V3.5 loads them (the Hangar package loading row above). Evidence: `tests/v4_cli_route.py` (11 checks), run on the unlocked development bundle by `tests/v3_v4_bootstrap_ci.py`
- [x] **M** `-o`, `--opt=N`, `--target=TRIPLE`, `--emit-llvm` on the `--v4` route. `-o`/`--output` (relative to the working directory), `--opt=N`/`--ON` (Clang level of the native link; default 2, as V3), `--target=TRIPLE` or a V3 alias (`linux-arm64` and so on; native links follow it, see the cross-compilation row), and `--emit-llvm` (V4 module text, default `FILE.ll`) reach the launcher; `--emit-llvm` with a link option (`--opt`, `--lto`, `+03`, `--size-sections`) is refused by name, as are V3-only flags (`--c`, `--strict-borrow`, ...). Evidence: `tests/v4_cli_route.py` records the Clang argv (`-O2`, `-O3`, `-O1`) and checks each output
- [x] **M** Optimization pipeline and LTO flags V3 exposes. The `--v4` route takes V3's whole build profile surface with V3's rules (`cli_parse_flags`): `--opt=N`/`--ON`, `--lto`/`--tlto` (thin), `--flto` (full), `--lto=thin|full|off`, `+03` (-O3 with thin LTO), `--size-sections` (`-ffunction-sections -fdata-sections -Wl,--gc-sections`). The launcher passes them to the Clang link that optimizes the V4 module with the runtime, LTO linking with LLD, or Apple's ld on Darwin, as V3 does. Named refusals as V3: `+03` with `--opt` or `--lto=off`, LTO with `--target`, `--size-sections` off native Linux or with LTO; plus `--emit-llvm` with any link option. `+03`'s V3 runtime-library cache policy has no V4 counterpart (V4 compiles the runtime sources into each link). Evidence: `tests/v4_cli_route.py` records the Clang argv for six profiles and runs each program
- [x] **M** DWARF line tables (V3 has LB10 minimal). Native: `-g` (`freak build|run --v4 -g`, `--emit-llvm -g`, `freak-v4 emit|build -g`, `build_v4.py -g`) reaches the compiler's named `debug=lines`, and codegen writes the kind of tables V3.5's LB10 writes (`LineTablesOnly`): one compile unit (producer `FREAK V4`, DWARF 4 as V3.5), a `DIFile` per source file, a `DISubprogram` per lowered task (its FREAK name and task header line) and a `DILocation` (line and column) on every instruction of it; runtime helpers and the C entry carry none. Module graph builds map each joined-input offset to its own module row, so tasks of imported modules and `std/` point at their own files and lines. Additive: lowering only adds comment markers while the mode is on and one pass after module assembly numbers the metadata, so without `-g` the module is byte for byte unchanged (the gate checks that a `-g` module minus its debug metadata is the plain module); `-g` also reaches Clang's link, and wasm32 `-g` links keep their DWARF sections (no `--strip-all`). Named and fenced: `module-check` (the typed module reader, B1) refuses `debug=lines` by name and `llvm_module_gate.py` round-trips plain modules; the in-process bridge gate (B2) and RAILGUN build plain modules; a byte-verified preview bundle refuses `-g` (its engine predates the argument); flattened `build_v4.py` inputs, `freak check --v4 -g` and unknown debug modes are refused; a Darwin build through the launcher publishes its `.dSYM` beside the program. V3.5 writes the tables for every build with column 1, V4 on request with real columns; neither writes variables or types. Evidence: `examples/debug_lines_native.fk` and `examples/modules_native/` in `check_v4_native_debug_lines` (`opt -passes=verify` and `llvm-as` clean; Clang's line program pins the declaration and statement lines of 11 tasks across main.fk, tactics.fk, logistics/supply.fk and std/math.fk; exact output; llvm-dwarfdump reads the unit and every module file; addr2line places `engage` and `ration`; gdb stops in `engage` at tactics.fk:26 and `std_gcd` at math.fk:59 with the caller's main.fk line in the backtrace; the wasm32 object carries `.debug_line`; 2 named rejections), and the `-g` cases in `tests/v4_cli_route.py` (development bundle)
- [x] **M** Diagnostics rendered with spans and source snippets on the CLI. The preview launcher renders every V4 diagnostic record (all stages) as V3 does: `error: MESSAGE`, `--> path:line:col`, the source line, carets under the span (tab-aligned, gutter sized to the line number) and the help text, then a one-line summary (`1 error after the mir stage; no program was produced`); warnings of a successful build render too. Strict root scope (bible 17.4) stays the default; root-statement errors add a note naming `task main()` and `--bootstrap-root`. Evidence: exact text pinned in `tests/v4_cli_route.py`
- [x] **L** Windows x64 native linking for the admitted backend/runtime gates, with exact current-head CI; broader V3 parity remains open
- [x] **M** macOS arm64 native linking for the admitted backend/runtime gates, with exact current-head CI; broader V3 parity remains open
- [x] **M** Linux arm64 native link verified. `freak build --v4 --target=aarch64-unknown-linux-gnu` links natively wherever Clang has an arm64 Linux sysroot, and the program runs under qemu (`tests/v4_cli_route.py`, cross section, local and in the Linux locked-bootstrap job); the new `v4-native-linux-arm64` job in `v4-ci.yml` runs the native backend smokes and `freak build|run|check|test --v4` on an `ubuntu-24.04-arm` runner (`tests/v3_v4_bootstrap_ci.py --development-only`). Evidence: that job is green on pull requests, for example [#562's run](https://github.com/FREAK-lang-dev/Freak-lang/actions/runs/50955389345/job/157305035963)
- [x] **M** Cross-compilation for the four `freak_target` triples. `freak build --v4 --emit-llvm --target=T` emits a module for each of the four triples and Clang compiles each to an object; `freak build --v4 --target=T` now links natively for T as V3 `--target` does (Clang's own sysroot lookup; `-lws2_32` and `.exe` naming follow the target, not the host). `tests/v4_cli_route.py` probes each triple (runtime sources compile and a C program links for it): with a toolchain the V4 program must link with the right ELF/PE/Mach-O header and run under qemu where one exists; without one the build must fail with Clang's report and publish nothing. Linked and run: x86_64 and aarch64 Linux both ways (CI x86_64 and arm64 lanes). Linked from Linux: x86_64-w64-windows-gnu, with the pinned LLVM-MinGW UCRT Linux build (`.github/workflows/v4-locked-bootstrap.yml`, Linux job; Debian's MinGW is msvcrt and the runtime needs UCRT; `FREAK_V4_WINDOWS_CROSS_CLANG` makes the link required there). Limit, the same as V3's: aarch64-apple-darwin needs Apple's macOS SDK, so from another host `--emit-llvm` gives its module and the link fails with Clang's report; it links on a Mac (row above)

Parity proof:

- [x] **L** `tests/suite` passing on V4. `tests/v4_parity/run_parity.py` (CI job "V4 parity with V3") builds all 27 suite programs with V4 in bootstrap root mode and compares exit, stderr and stdout with the V3 expectations: all 24 in the contract pass and `tests/v4_parity/parity.json` lists no failure; 3 (`test_functions`, `test_maybe`, `test_pipe`) are outside the contract because V3.5 itself rejects them. An unexpected pass or a new failure fails the job
- [x] **L** V3 legacy golden corpus passing on V4 (compatibility oracle). The same runner builds the 6 `tests/v3_legacy/golden` cases with V4 in bootstrap root mode and all 6 match V3 (exit, stderr, stdout); none is listed in `tests/v4_parity/parity.json`, so a regression fails the "V4 parity with V3" job. `04_words_stdlib` came through with the `std::string` row
- [x] **M** Differential conformance campaign (`tests/v4_differential`) widened from frontend to execution. Done 2026-12-19: `tests/v4_differential/run_execution.py` (CI job "V3/V4 frontend differential", after the frontend campaign) builds every program the campaign holds or generates with V3.5's shipping `freak build` and with V4 (bootstrap root mode, built and linked by the parity runner's `Runner.build`), runs both under the same bounds and compares exit status, stdout and stderr. 76 programs: the 25 `cases.json` fixtures (13 new runnable ones populate `control_flow`, `std_smoke`, `ownership` and `closures`, plus one aggregate program; all 25 also pass the frontend campaign), the 3 `campaign_probe.py` self-test sources, and 48 generated programs (fixed seed and LCG in `execution.json`: signed division and remainder, branches, int and word `when`, loops, recursion, lists, a shape method, word building, a computed exit status). 62 run on both: 59 identical and 3 listed in `execution.json` `expected_divergences`, each naming its basis and the only streams allowed to differ (non-ASCII word units, bible decision 2; `num` printing, `%g` against `%.10g`; index out of bounds, the default panic policy's report and exit 101). 14 programs are refused by one or both compilers and reported per compiler and reason: 12 are the frontend manifest's own rejections (4 of them V3-only syntax that V4 builds and runs) and 2 are listed `expected_refusals` (reuse after a move, which V3.5 runs and Meiya refuses, bible 4.1; `give back value` from a `lend 'a` task, which MIR refuses for the `give back lend value` form, bible 4.3). An unlisted difference or refusal, or a listed one that no longer happens, fails the job; the stage takes about 2 minutes on 4 cores. The campaign found V4 refusing `when` over a word with string literal arms, fixed with `tests/v4_safety/cases/exhaustiveness/when_word_literal_arms_run.fk`. See [tests/v4_differential/README.md](../../../../../tests/v4_differential/README.md#execution-stage)
- [x] **M** Performance lab: V4 within an agreed factor of V3 -> C on compile time. [perf_lab.md](../../../../../benchmarks/v4/perf_lab.md) (`benchmarks/v4/perf_lab.py`) times source to native binary, V4 (`build_v4.py`, the -O1 release engine) against V3.5 `freak build --c`, on 38 cases (the parity corpus, the scale shapes, the std::json program): V4 is faster on all 37 both finish (median CPU ratio 0.32x, worst 0.86x at `calls800`), so it meets the strictest factor that was on the table (1.0x). V3.5's Clang does not finish the 38th (`long800`) within its 120 s limit. V4 also builds the V4 compiler itself (97,092 lines) in 92 s against 115 s. Not covered by this row: V3.5's default LLVM route is still faster than V4 on a clean build of a 14,542-line program (10.2 s against 14.5 s)
- [x] **M** Runtime benchmarks: V4 output at least as fast as V3 output. [runtime_vs_v3.md](../../../../../benchmarks/v4/runtime_vs_v3.md) (`benchmarks/v4/runtime_vs_v3.py`, nine programs, CPU medians against the faster of V3.5's LLVM and C routes): V4 is level within the run-to-run spread on `calls` (1.05x), `ints`, `nums` and the 2 ms `word_append`, and faster on `words` (0.89x), `json` (0.73x), `table` (0.51x), `lists` (0.37x) and `shapes` (0.06x). Short words live inside their record, literals and single characters are never copied, and `a = a + b` grows in place. The programs are the `bench` corpus of the "V4 parity with V3" gate (output only, no timing threshold)
- [x] **M** Conformance audit rows promoted with executable evidence; bible section 0.2 in sync. Every contract the audit marks as done on V4 names its proof: a safety case (`tests/v4_safety/cases/conformance` has one program per contract), a `check_v4_native_*` gate or a file. `freak audit-conformance` (V4 CI) fails when a promoted row has no proof, when a proof is gone, and when a conformance case proves no row; `tests/v4_safety/test_conformance_evidence.py` covers that check

## Tier 5: bible features tagged "V4" that V3 never had

Concurrency (phase D):

- [x] **L** `oni` green tasks (`oni::summon` and the rest of the V3.5 hook, bible 3.0). All 19 `oni::` builtins are native over V3.5's scheduler (`freak_v35_oni.inc`), from strict files too (`examples/oni_native.fk`). `tests/v4_oni.py` (CI job "V4 parity with V3") runs every program of V3.5's own `tests/v3_oni.py` with the same output: sleeps, wakes, cancels and curfews, 200 echo clients, an `http_server` whose handlers overlap, nested resume and stack overflow messages. A module summons its own private tasks by name, and each wrong name, signature or argument is refused by name. Native targets only, as V3.5's
- [ ] **XL** `xm3 { a || b }`, timeout, fallback: a race where the first success wins (bible 3.1, which wins over the manifesto's wait-for-all scope). After `oni`
- [ ] **L** `sortie[callsign] { }` and `debrief`
- [ ] **L** `formation { }` and `formation first { }`
- [ ] **M** `Comms::open<T>()`, `Comms::buffered<T>(n)` (partial)
- [ ] **L** `BriefingRoom<T>`
- [ ] **L** `wingman` actors
- [ ] **L** `Send` / `Sync` proof for captures and `Shared`
- [ ] **M** `thread::spawn`, `Atomic<T>`, LLVM atomics
- [ ] **L** Cross-thread capture rejection in Meiya
- [ ] **M** Panic, unwind and cancellation semantics across tasks, including landing pads that run cleanup on the panic path, with their ownership facts from Meiya's drop plan (moved from tier 1 on 2026-10-22; tier 1 ends the main sortie without unwinding frames)

Advanced types (phase E, nothing started):

- [ ] **L** `mood` (11 variants, compound arithmetic, `.done`), compiles to `uint8`
- [ ] **L** `prob[lo..hi]`, `.resolve()`, `.expected()`, `prob[p] chance { }`, lexer form
- [ ] **M** `prob_when`
- [ ] **L** `power<N>`, `power<over9000>`, arithmetic checks
- [ ] **L** `causality<T>`, `.write()`, `.read()`, `declare was`
- [ ] **M** `big` arbitrary precision runtime
- [ ] **M** `char` full Unicode scalar validation
- [ ] **M** `never` divergence and control-flow inference
- [ ] **M** `uint`, `tiny`, `float32` complete runtime semantics

Borrow checker completion (phase B):

- [ ] **L** General region inference beyond declared relations
- [ ] **M** `'static` binders and global-storage provenance
- [ ] **L** Lends inside lists, maps, `some` / `ok` / `err`
- [ ] **L** Lend forwarding through methods, `dyn`, callbacks, closures
- [ ] **M** Non-ordinary aggregate task parameters and returns
- [ ] **M** Alias-target, doctrine and method lend contracts
- [ ] **L** `direct_order [arch] { asm }` inline assembly

Anime layer enforcement:

- [ ] **M** `@protagonist` auto power and mood
- [ ] **M** `@nakige` and `@experiment` caller-prefix enforcement
- [ ] **M** `@side_character` death-flag tiers
- [ ] **M** `@classified` redaction, `--clearance`, debug-symbol stripping
- [ ] **S** `@rival`, `@fixed_fate`
- [ ] **S** Exactly one `@season_finale`
- [ ] **M** Narrative routes: `route TrueRoute...`, `check route`, `only on ... from result`
- [ ] **M** Foreshadow/payoff pairing as a compile error
- [ ] **M** Isekai export validation
- [ ] **M** `eventually` true LIFO on return, panic, break; `eventually if`
- [ ] **S** `trust me` count limits (more than 3 warns, more than 10 errors)
- [ ] **M** `deus_ex_machina` lowering

Error voices:

- [ ] **L** Yuuko, Sagiri, Sumika, Kasumi, Mana, Hayase, 00-Unit; finish Meiya and Takeru
- [ ] **S** `--voice=[character]`

Build modes and CLI:

- [ ] **M** `slice_of_life`, `mecha`, `shonen_jump`, `final_form`, `alternative`; `--build-mode`
- [ ] **S** `freak vibe file.fk`

Standard library additions:

- [ ] **L** `std::test`: `test "name" { expect X to be Y }`
- [ ] **M** `std::anime`, `std::narrative`
- [ ] **L** `std::os` platform modules; `result<T, OsError>`; errno / GetLastError preservation
- [ ] **L** `std::panic`: PanicInfo, unwind, `panic=abort`, `catch`
- [ ] **M** `std::regex`
- [ ] **M** `Lineup<T>`, lazy iterators `.filter` / `.collect`
- [ ] **M** `size_of<T>()`, numeric `checked_*` methods
- [ ] **M** Async `TcpSocket::connect`
- [x] **S** `hangar search`: the native CLI queries the registry; `tests/v3_v35_registry_install.py` runs it

FFI completion (phase C):

- [ ] **M** Runtime panic-catch inside callback trampolines; panic-abort guarantee
- [ ] **M** Symbol-valued annotated locals (the phantom-local-IR limitation)
- [ ] **M** Layout annotation validation against target ABI tests
- [ ] **L** Complete cross-platform FFI ABI behavior

Proof that V4 is bible complete:

- [ ] **XL** Rebuild the conformance audit for V4: one row per bible rule, each tied to a test, so it cannot go stale. Decided by TeRiRi, 2026-12-24. `freak-conformance-audit.md` still has its v0.13.3 title and is updated by hand, and `freak audit-conformance` mostly guards the v0.13 baseline. Starts after the bible review, once it is settled which rules stay. 1.0 depends on it, because 1.0 needs V4 to be bible complete

## Tier 6: architecture the manifesto promises

- [ ] **XL** Annotation expansion for the compiler's own annotations, with hygiene and gensyms (`freak_expand` is identity-only). No user-defined syntax-rewriting macros: bible 5.1.1 wins over the manifesto. After `oni`
- [ ] **M** Annotations follow bible 5.1.1: built-ins reserved and recognized in one place, namespaced `@tool::name` kept as metadata, unknown unnamespaced ones a warning in dev builds and an error in release builds
- [ ] **L** Type-aware lint plugins
- [ ] **XL** Replace encoded-word and parallel-array internals with real shapes and arenas (possible since tier 2; overlaps A2). Part of Overdrive V4 edition: a real `freak_arena` (today a 96-line placeholder with no callers) holding typed records, and no numbers packed into words, starting with spans and blocks
- [ ] **L** Word arena reclamation in the bootstrap runtime
- [ ] **L** Persistent query cache across runs
- [ ] **M** Snapshot code (about 13,700 lines, 16 text formats, used only by tests and the line-protocol facade): turn it into the persistent cache above or trim it. Do not grow it before then
- [ ] **L** Build daemon reusing HIR/MIR/codegen artifacts
- [ ] **XL** XM3 parallel query execution
- [ ] **M** Language mode in query cache keys
- [ ] **L** Incremental and cancellable parsing; stable AST node ids across edits
- [ ] **M** `IncompleteNode` coverage; autocomplete on incomplete code
- [ ] **M** Compiler panic in IDE mode becomes a diagnostic
- [ ] **L** JIT (`freak run` via OrcJIT, LB7)
- [ ] **XL** No-C-runtime path: `std::sys` with direct OS bindings (phase V4-H)
- [ ] **M** Decide the fate of `feat/v4-runtime-core` (runtime profiles and link plans)

## Tier 7: editor and IDE

- [x] **L** `freak_lsp` over real JSON-RPC: `tools/lsp_server.fk` (`freak-lsp`) serves hover, definition, symbols, completion and diagnostics over stdio; not yet packaged in releases
- [ ] **S** Editor errors come from V4 once V4 is the default compiler. Today `freak-lsp` gets them on open and save from `freak check` (V3.5), and V4's own are behind `maverickDiagnostics`
- [ ] **M** References, rename, signature help
- [ ] **M** Diagnostics push on edit without full rebuild
- [ ] **L** VS Code extension (Sortie IDE phase 1)
- [ ] **M** HFML lexer and parser (MH0 to MH3)

## Tier 8: release engineering

- [x] **S** CI green on Linux, macOS and Windows: shipping CI, V4 CI and the locked V4 bootstrap all passed at `525114f` (links in revision 3.3 notes)
- [x] **M** V4 native execution lane in CI: macOS, Windows and Linux arm64 (generic Linux arm64 only; on-device Termux is separate, #114). `v4-native-linux-arm64` in `v4-ci.yml` (pull requests, merge queue, nightly) runs the macOS/Windows native backend smoke list plus `tests/v3_v4_bootstrap_ci.py --development-only` (CLI, development V4 bundle, `tests/v4_cli_route.py`, x86-64 cross link run under qemu) on `ubuntu-24.04-arm`. Evidence: green on pull requests, for example [#562's run](https://github.com/FREAK-lang-dev/Freak-lang/actions/runs/50955389345/job/157305035963)
- [x] **M** Installers (`install.sh`, `install.ps1`) ship the V4 compiler. Both install the release archive's whole `v4/` bundle (launcher, private engine, runtime sources, packaged runtime objects, `freak-lsp`) beside `bin/`, where `freak v4`, `freak lsp` and `freak build|run|check|test --v4` find it; V3.5 stays the default compiler until the parity rows pass. The release gate (`tests/v3_final_release_gate.py`, run on every release archive) now lists the packaged objects in the archive closure and, after installing with the platform installer, runs `freak build --v4`, `freak run --v4` and `freak check --v4` from the installed layout (build and run on POSIX; Windows verifies the bundle through `freak v4 --version` and `check`, as before). Evidence: the gate's V4 path run on a development bundle (`create_release_archive` + `install.sh` + `assert_installed_v4_preview`)
- [ ] **M** Homebrew, Scoop, Winget packages updated. Progress: Scoop (`extract_dir: freak`, `FREAK_HOME=$dir`) and WinGet (portable zip) extract the whole archive, so they carry `v4/`. The Homebrew formula now installs `templates/`, `v4/` and the distribution manifest, its paths are relative to the archive's `freak/` root (Homebrew changes into an archive's single top-level directory; the old `freak/bin/freak` paths would not resolve), and `brew test` builds and runs a program with `--v4`. Open: no CI runs `brew install`/`brew test`, Scoop or WinGet; Linuxbrew may patch ELF interpreters, which would trip the engine hash check (the formula test would show it)
- [x] **M** Packaged runtime objects for the V4 link path. `bootstrap-v4` compiles each of the eight runtime sources once for the host target at `-O2` (`runtime/objects/*.o`, `CLI_BOOTSTRAP_RUNTIME_OBJECT_OPT` in `src/cli/bootstrap.fk`) and adds every object to the hashed runtime inventory the launcher verifies on each command; `release.yml` ships exactly that inventory, so release archives carry the objects. A default `freak build --v4` (host, `-O2`, no LTO, no `--size-sections`) links module + objects with no C compile (about 0.6 s instead of 7 s for a small program on the dev container); any other profile compiles the sources with its own flags. Clang is still the linker (B3 tracks linking without it). Evidence: `tests/v4_cli_route.py` pins both argv shapes (eight `runtime/objects/` objects and no `.c`; eight `.c` at `-O3`) and runs each program
- [ ] **S** Version bump and name for the V4 release: 0.17.0 "Takemikazuchi" (decided 2026-12-23; the bump itself is open); `tools/release_version.py check`. The 0.15.0 "Maverick" bump was the V3.5 release and does not count
- [x] **M** Migration guide: what changes for V3 programs. [docs/v4-migration.md](../../../../../docs/v4-migration.md) covers every difference a V3.5 program meets on `main`, each with a before/after snippet: strict root scope with `task main()`, `--bootstrap-root` and `--script-root` as the fixes (bible 17.4); `|>` precedence; word length, offsets and `std::string` pad widths in scalars against V3.5's bytes (decision 2), with `byte_length` / `byte_at` for bytes; `num` printing; `eventually` at scope exit; bitwise operators and `0x`/`0b`; explicit scalar conversions and `word.to_int()` giving back `maybe<int>`; keyword-named bindings (checked against `freak_lex`: `alias`, `back`, `dyn`, `give`, `trust`, `variant` ... are V4 keywords that V3.5 accepts as names); `{expr}` interpolation; `launch` for module imports, module scopes, `launch(package)` and Hangar packages; runtime failure exit statuses; anime operators per bible 5.4 (maintainer decision 2026-12-06); `fs::read` / `process::arg` results in strict files and words in bootstrap files and std modules; use after move refused by Meiya by default (V3.5 only under `--strict-borrow`), with the exact V4 and V3.5 diagnostics; `use std::...` in strict files with the prelude in bootstrap root mode only (decision 2026-12-09); explicit `lend` at the parameter, the call and `give back`; and the V3.5 methods V4 lacks (`word.split`, `int.wrapping_*`, `ByteBuffer.byte_at`/`set_byte`). Re-checked items that no longer differ (`-> void`, implicit narrowing, `TRUE`/`Yes`, semicolons, `pilot mut`, mutability and shadowing, counted loops, word helpers) are under "What did not change". Evidence: every snippet carries a check comment, and `tests/v4_migration_guide.py` builds and runs it on V4 (in the "V4 parity with V3" job, after `tests/test_v4_migration_guide.py`) and, with `--v35`, on V3.5's LLVM and C backends: 53 cases, 112 expectations pass at `5e1baf97`
- [x] **M** README, bible section 0.2, conformance audit, V4 README all in sync (bible 7.x implemented-versus-planned API scope: #116). Bible 7.1 to 7.12 say which listed APIs each compiler has, from compiling every one on both; `conformance/listed_api_check` keeps the V4 lists true. The README and `docs/hangar-authoring.md` describe the V4 preview and the `.freak/store` package layout
- [ ] **S** `compiler-v3-final` tag after V3's Last Sortie gates. Waits until V3.5 is sealed, around March 2027, so it does not hold back the Replaces V3 line
- [ ] **M** Security review of generated-code memory safety claims before the README says "memory safe". Progress: [docs/v4-memory-safety-review.md](../../../../../docs/v4-memory-safety-review.md) lists every claim (README, bible §4 and §16, `freak help`, WinGet manifests, AGENTS/CLAUDE, freaklang.dev), maps each to Meiya, drop plans, bounds/overflow/conversion checks and `trust me` gating with their evidence (855 safety cases, no failure, run again under sanitizers in CI), and lists the holes with repros, all closed now. It recommends interim README wording and the list to close before the claim. Decided by TeRiRi (2026-12-24): fix the holes first, then say "memory safe". The sign-off waits for the two rows below
- [x] **L** Close the review's "Before the claim" list: #245 (definite initialization), #248 and #326 fixed in the checker and not only fenced in codegen, no known case left in the `borrowck_*`, `init` and `bounds` areas except wording, and a safety case for each fix. #249 and #250 are fixed too, and V4 CI runs the corpus programs under AddressSanitizer, LeakSanitizer and UBSan. The list's remaining item, V4 as the default compiler, is the Replaces V3 line itself
- [x] **M** `trust me` required around calls to `extern` tasks, unless a standard-library API wraps them (bible 16.1, decided by TeRiRi 2026-12-24). Includes making the bible's own 16.1 examples consistent, a migration guide section, and `freak audit-trust` listing the calls. Any honor level will do; `std`, bootstrap sources and packages of edition `alternative-3` are exempt. Packages that call C need edits when they move to V4. Evidence: `tests/v4_safety/cases/ffi/extern_call_*`, `tests/v4_review_guards/test_trust_audit.py`, migration guide section 19
- [ ] **S** Rename `crates/` if you are going to (cheapest before release)
- [x] **S** Remove committed build outputs: the six at revision 3.4 (`build/freak.exe`, `build/hangar.exe`, `hello.exe`, and `muvluv.exe`/`.ilk`/`.pdb` under `packages/muvluv/src/`) are deleted. Nothing used the committed copies: every script, CI step and test that names `build/freak.exe` or `build/hangar.exe` (`build_cli.bat`, `tests/suite/run_tests.ps1`, the Windows suite steps in `ci.yml`, `freak audit-conformance`, which only warns when the CLI is not built) builds or expects a fresh binary, and no packaging manifest, Hangar package or doc used `hello.exe` or the muvluv binaries (the conformance audit's link to the binary is now plain text). `.gitignore` already ignored `*.exe`, `*.ilk` and `*.pdb`; it now also ignores the extensionless `build/freak`, `build/hangar`, `build/freakc`, `build/freakc_v3` and `build/freakc_v3_stage2` that CI builds on Linux and macOS. Evidence: `git ls-files | grep -E '\.(exe|ilk|pdb|o|obj|dll|so|dylib|a)$'` is empty, and `file` finds no ELF, Mach-O or PE file among tracked files

## Open decisions only the maintainers can make

1. Closed for delivery order: Preview first, then V3 replacement (table at the top).
2. Closed: Word indexing and slicing use character semantics, as the bible specifies.
3. Closed (2026-10-25): `for each` lends its source, as V3 does; it does not consume it.
4. Closed (2026-12-05): `eventually` blocks run at scope exit, newest first, as V3.5 does since PR #365; V4 does the same.
5. Revive or drop `feat/v4-runtime-core`.
6. Whether V4 keeps any C backend for compatibility (manifesto says optional).
7. Which tier 5 features are release blockers and which ship later.
8. Closed (2026-12-24): A2 does not block V4 replacing V3. It lands after New Year with the tier 6 internals rewrite, as Overdrive V4 edition.
9. Closed (2026-10-21): `|>` is lowered now.
10. Closed for the admitted scalar write path: checked range failure, with exact native regressions; broader ABI admission remains separate.
11. Whether to split `freak_ty` into builder and authority (A5), decided after A1.
12. Closed (V3.5 semantics, #155): inner blocks may shadow an outer pilot, as V3 allows; a callable's parameters and outer body share one scope.
13. Closed (2026-10-21): a task with no return type is `-> void`, as in V3.
14. Closed (V3.5 semantics, #155): ordinary `pilot` is mutable under both borrow modes, as bible §1.1 says; `pilot mut` is a synonym; `fixed pilot` and contextual `grounded pilot` are immutable. V4 matches at `525114f`. The §4 borrow-checker note describing V3's strict rule needs the same update.
15. Closed for direction (2026-10-05): the long-term toolchain is one `freak` binary with LLVM and LLD built in, accepting the larger download. Timing stays deferred (backend delivery lane).
16. Closed for direction: one LLVM major per release, changed at most twice a year, never the newest major before it has point releases.
17. Closed (2026-11-23, measured): the text backend supports Clang / LLVM 15 and newer (B0).
18. B2: build the LLVM module through builder calls, or write bitcode from FREAK.
19. Closed (2026-12-19): Linux links the system glibc first (its development files are a requirement, like macOS's SDK); a bundled musl for static executables (`--static`) comes later. B3.
20. Whether any part of B5 (compiled-in passes, full debug information, JIT) is wanted, each on its own.

## Tracked issues

Open GitHub issues at revision 3.4 and the rows they belong to. The 0.15.1
tracker #177 is V3 shipping work; it names the V4-only issues below as
separately ranked and moves no row here.

| Issue | What | Row |
|---|---|---|
| #139 | MIR snapshot restore exhausts array handles on valid multi-task input (repair `80520d5` reviewed, not on `main`) | Tier 2 Meiya and `freak_ty` memory rows |
| #163 | Alias-route MIR snapshots fail validation for a clean program | Tier 3 routes |
| #161 | Numeric-loop emission scaling under the resource limit (sibling-loop pattern fixed in #221) | Tier 1 sibling-loop residual |
| #167 | `while` reservation after grouped multiline member separators | V3.5 lane `while` row |
| #209, #210, #211 | Historical benchmark flags, artifact rehash, archive device names | Tier 4 performance lab |
| #160 | Toolchain-manager dispatchers in the native Clang alias witness | Tier 8 (test tooling) |
| #123 | Index `for` loops | V3.5 lane remaining syntax |
| #104 | Enum-style surface for finite named values (needs design) | No row; candidate for decision 7 |
| #116 | Bible 7.x API listings: implemented versus planned | Tier 8 docs sync |
| #114 | Validate shipping V3 on Android Termux | Not a V4 row; keep distinct from tier 8 Linux arm64 |
| #190 | Pin CI and release actions to immutable commits | Tier 8 CI row |

## Appendix: re-measuring the progress numbers

Run from the repository root.

```sh
# A1: lexer, parser, token-kind and expansion references left past HIR
# (MIR Build and TY print 0; the editor prints its text cache calls)
for c in freak_mir_build freak_ty freak_editor; do
  sed 's/--.*//' src/compiler/v4/crates/$c/src/lib.fk | grep -oE '\bv4_(lex|parse|tok|expand)_[a-z0-9_]+' | wc -l
done

# A0 and A4: what freak_mir and codegen reach into (both should print 0)
grep -cE 'v4_(lex|parse|expand|hir|resolve|borrowck|codegen)_' src/compiler/v4/crates/freak_mir/src/lib.fk
grep -cE 'v4_borrowck_' src/compiler/v4/crates/freak_codegen_llvm/src/lib.fk

# A2: type-word reads and spelling comparisons in Meiya and codegen
grep -oE 'v4_mir_[a-z_]*(_ty|type)[a-z_]*\(' src/compiler/v4/crates/freak_borrowck/src/lib.fk src/compiler/v4/crates/freak_codegen_llvm/src/lib.fk | wc -l
grep -oE '(ty|type)[a-z_]* (==|!=) "' src/compiler/v4/crates/freak_borrowck/src/lib.fk src/compiler/v4/crates/freak_codegen_llvm/src/lib.fk | wc -l

# Gate, and scaling with correctness checks
python src/compiler/v4/tools/check_v4.py
python v4_scale_bench.py --check
```

The `training arc` cap repro (expected exit 3; merged `116dae0` gave 11, and the verified revision 3.1 batch gives 3):

```
task main() -> int {
    pilot drills = 0
    training arc until drills > 10 max 3 sessions { drills += 1 }
    give back drills
}
```

The `|>` repro:

```
task inc(x: int) -> int { give back x + 1 }
task dbl(x: int) -> int { give back x * 2 }
task main() -> int { give back 3 |> inc |> dbl }
```

Expected exit code 8. `main` reports zero diagnostics and the program
exits 3. PR #143 rejects it with a generic unsupported-rvalue error.

## Retained historical gate provenance

The following checkpoint observations were retained from the previous working
checklist. Their pending/failure statements belong to their named historical
revisions and are superseded for PR #143 readiness by the reconciled merged
evidence above. They are not current-head executions or release completion.

The maintainer selected **Preview first (tier 1), then continue toward V3
replacement (tiers 1–4 and 8)** on 2026-10-03. A preview is complete only when
all tier-1 behavioral gates below have executable evidence. A V3 replacement
requires the later parity and bootstrap gates; this checklist does not label
the current scalar checkpoint a release.

Checked items reflect implementation and evidence, not the estimates in the
original handoff. The merged baseline already includes the scaling joins and
indexes described in [BACKEND_CHECKPOINT.md](../contracts/BACKEND_CHECKPOINT.md#handoff-4-whole-module-memory-and-lookup-scaling).
`build_v4.py --compiler-opt 2` selects an optimized bootstrap compiler and
keeps its cache separate from the default smoke build. The historical large
input measurements retain their original compiler pins. The refreshed scalar
resource proof at `47f9354a0ddb434099d55a82e6dbf27a97d6dd9c` compiles all
22,403 lines / 3,200 tasks in 6.09 seconds with a native VmHWM of 596 MiB
under the unchanged 2 GiB process-tree guard, zero diagnostics in all nine
stages, real LLVM link/execute and expected exit 6. The byte-identical merged
baseline's 800-body resource fixture passed at 15.3 MiB against its fixed
128 MiB ceiling; the long-body fixture passed at 35.2 MiB.
[Refreshed scalar report](../../../../../benchmarks/v4/release_preview_scaling.json)
records compiler/source/module hashes. Reverify affected resource contracts
after the owned-word changes; this single size does not measure growth.

PR [#136](https://github.com/FREAK-lang-dev/Freak-lang/pull/136) merged after
[V4 CI](https://github.com/FREAK-lang-dev/Freak-lang/actions/runs/37122646691)
passed 17 jobs and [shipping CI](https://github.com/FREAK-lang-dev/Freak-lang/actions/runs/37122646705)
passed 6 jobs at `3f201b11a9cad00f9f807dc3eb73fcc792e9005b`.
Linux executed all 314 fixtures exactly once; macOS and Windows each executed
33 focused fixtures and 16 native programs, including exact CLI Hello World
and 12 negative contracts. Each platform's fast lane passed 122 guards and
transpiled all 314 fixtures exactly once. These results belong to that head;
new compiler changes require fresh verification.

The confirmed ordinary-method symbol collision merged in
[PR #138](https://github.com/FREAK-lang-dev/Freak-lang/pull/138) at
`59a27d4c30c452b0005936346d2ab55111e9692e`. Its 23 CI jobs passed at
`56e6840a4b66554d191df391d46b127aa0e798a0`, including macOS, Windows and
the guarded benchmark. Four authored collision fixtures pass at
64 MiB / 1,024 handles. The subsequent automatic review identified a
conditional optional-diagnostic cleanup failure; the independently reviewed
fix is in [PR #140](https://github.com/FREAK-lang-dev/Freak-lang/pull/140).
PR #140 merged at `af1d10b` after all 23 CI jobs passed at `807ecff`.
The follow-up [PR #142](https://github.com/FREAK-lang-dev/Freak-lang/pull/142)
passed all 23 jobs at `4a48fd7`. Reviewed successor `2424c7f` fixes subsequent
tool-image, missing-identity and cleanup-evidence findings and the confirmed HIR
memory failure. Its complete 38-method Linux benchmark passes; the 125 registered
HIR expectations passed separately at `51d960d` on unchanged compiler/runtime
sources. Current-head Mac and Windows native-backend jobs pass, while complete CI
and a new mutable-inode image finding remain pending. CodeRabbit's incremental
review was rate limited; its earlier review belongs to `51d960d`.
The earlier real parent/descendant cleanup control passes.

The integration harness now executes the three owned-word fixture groups as
13 independent resource cases, preserving 64 MiB / 1,024 handles and exact
MIR restoration/sealed-module/native outputs. Six runtime objects and all 12
source/header inputs are frozen, hashed and collision-checked by the benchmark;
its ten regressions and a real one-task LLVM link/execute pass. These are
integration checkpoints, not preview completion. The reviewed numeric emitter
`1b8e221` and repository driver `13a0991` now pass 141 compiler contracts,
147 native executions at O0/O2/O3 and eight real sanitizer/audit capability
controls. The registered numeric/restore gate adds 61 process-isolated cases
at the original limits. The long-body checked-helper fixture passes at
84.8 MiB against 128 MiB.

The repair for [#139](https://github.com/FREAK-lang-dev/Freak-lang/issues/139)
is implemented in reviewed `80520d5`: checked transactional admission precedes
retirement, repeated 13-body restores conserve handles, and malformed/pressure
failures preserve retained raw facts and sealed modules. The original numeric
snapshot now restores and produces an identical fresh module at 64 MiB and
1,024 handles. The issue remains open pending delivery and broader integration.

Interpolation's reviewed `67598fe` milestone has packed HIR v11 plans, targeted
component diagnostics and exact NUL/UTF-8 native output at O0/O2 with sanitizers
and both audits. Seven editor cases pass at `6b60100`, including first-field
navigation when tolerant recovery admits duplicate declarations. The `e492ef1`
resource fixture passes 24 restores, 42-handle growth/shrink/regrowth, decoder
conservation and transitive editor invalidation at 9.0 MiB under 64 MiB.
Nine existing HIR fixtures pass 257 expectations at `b080c64`, including v10
atomic rejection and v11 storage reuse. Reviewed transactional cold query,
expansion and HIR admission fixes are integrated. All 335 fixtures transpiled
at `55678bc`, where native HIR snapshot scaling reached 66.8 MiB against its
unchanged 64 MiB ceiling. The reviewed allocation-free scalar/prefix reads at
`ea1ebe8` preserve HIR v11 and all 122 original scaling assertions. Four exact
field-equivalence controls, the original plain scaling fixture and its complete
instrumented run pass at 64 MiB / 1,024 handles; the maximum recorded VmHWM is
65,597,440 bytes (62.56 MiB), distinct from the lower final-row value. Original
failed attempts and their stale failure-file disposition remain preserved as
historical evidence. One differential fixture is registered (342 total).
At `678fea7`, all four selected HIR/target fixtures pass their 190 registered
expectations, including the original 122-row HIR scaling fixture at its unchanged
64 MiB / 1,024-handle ceiling. The complete inventory and hosted platform gates
remain pending. At `5608f27`, all
80 selected merged word/cold/interpolation/resource/legacy-MIR cases pass,
and 129 cold-query/expansion case executions cover 42 allocation-fault positions
and one bootstrap-row failure scenario over three recovery cycles under the original
limits. This verifies the selected contracts, rather
than the complete runtime inventory or the failing HIR scaling fixture.
The W4 lowercase slice adds five registrations (340 total) and 54 focused
contracts. Its reviewed `361d110` candidate and fresh integrated `5608f27`
both pass O0/O2/O3; the integrated run includes mandatory ASan/UBSan, a
separate plain matrix and both ownership audits. Whole-inventory and platform
gates remain pending. Native aggregate fields and typed OS Result wiring remain fenced.
The explicit panic-abort compiler slice is imported with MIR v8, sealed
policy/never/CFG facts, borrowed sized messages, ordered loan validation, and
literal/dynamic short-circuit coverage. The isolated `94cb533` checkpoint
passed 188 compiler cases, 66 native executions at O0/O2/O3, and eight real
audit/sanitizer controls. Root registers 353 fixtures and links seven runtime
objects with 14 source/header inputs. Earlier six-object and fixture-count
reports above retain their historical scope. Fresh root CLI, full inventory,
resource and hosted-platform gates remain pending; default native unwinding
and runtime `trust me` honor failures remain pending.
The reviewed checked integer parser prerequisite (`433270a`) borrows a sized
UTF-8 word without allocation or legacy status mutation. Strict ASCII signed
decimal text must consume the full input and fit int64; invalid text or range
returns a private none/zero pair. Historical Linux sanitized and separate plain
O0/O2/O3 runs on source-identical committed bytes each pass six matrices, 234
semantic rows and 180 named private-boundary failures, with real ownership and
capability controls. All 1,678 retained artifact records and eight input hashes
passed independent review; these runs do not establish a fresh integrated-head
or hosted-platform result. Fifteen process-free oracle methods pass. All-OS plain
and Linux sanitizer gates are wired; public `word.to_int() -> maybe<int>` typing,
ownership, snapshot and native lowering remain pending.
The reviewed target C integer prerequisite (`2c91aa4`) exposes validated
int32/LP64-long64/Windows-long32 layout descriptors and agrees with four actual
Clang IR/object pairs. Its strengthened oracle rejects commented calls and
non-C conventions. Its fixture joins the current 342-fixture inventory. At
`678fea7`, all 64 registered target expectations and nine mandatory Clang
identity/IR/object commands pass for the four explicit targets; no foreign
binary is executed. Distinct per-target/type output keys preserve the exact
unique-output gate, and impossible unique-output registrations fail before
compilation. All-OS oracle CI is wired; hosted platform checks remain pending.
B01 native C-width admission remains fenced until target-bound typing and
lowering are complete.

Broader native words retain the owned/borrowed contracts and cleanup described
in the V4 README.
Unicode character indexing follows the bible. Root initialization is planned
as an explicit bootstrap compatibility mode with strict language mode as the default.
The maintainer selected checked native integer arithmetic at every optimization
level: overflow and division by zero report runtime errors. Checked arithmetic
and conversion native boundaries are covered; the combined row remains open
for the remaining bounds and complete compiler/platform integration gates.

`docs/bootstrap-map.md` distinguishes V3 parity from its broader A–F
bible-conformance sequence. Concurrency and advanced features that V3 never
shipped remain later gates; V3 parity does not mark A–F complete.
Release version, public tags and distribution changes wait for their executable
gates and the maintainer's release choice.
