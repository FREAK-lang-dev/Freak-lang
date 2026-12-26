# FREAK Conformance Audit

**Snapshot:** v0.13.3 "Shiranui" — 2026-04-28
**Reading this today:** the snapshot line dates the original audit. Rows are corrected one at a time as features land, so the totals in the executive summary are April's.
**Bible:** [freak-full-bible.md](freak-full-bible.md) (Alternative-4 Edition)
**Audit scope:** every testable contract in §1–§17 of the bible vs. observable behavior in `freakc/`, `src/compiler/v3/`, `src/cli/`, runtime, stdlib, and tests.
**Verdict policy:** unimplemented features default to a bible amendment tagging them **"Coming in V4"**. Code fixes are reserved for cheap wins (audit CLI wiring, missing operator doctrines, test shims). The V4 self-hosting compiler is the destination for the full bible surface.

**v0.13.x final-patch update (2026-04-28):** the cheap-win triage was executed. All 🛠 items shipped. Native `freak audit-conformance` reports clean. Suite at 14/14, no skips. LB10 minimal DWARF live. Homebrew/Scoop/Winget packaging complete. Remaining v0.13.x scope is empty — the next milestone is V4.

**Locked V4 bootstrap baseline (2026-10-05):** the current native bootstrap
pins the unchanged official V4 sources at `b43127c4`. Earlier V3.5 V4
counted/while language checkpoints below describe the local experiment through
`b8c5e99`; those additions are deferred and are not part of the current locked
V4 source baseline. The native V3 syntax fixes remain present. This draft
checkpoint does not claim wider P0 completion or platform/release readiness.
The four historical experimental V4 loop fixtures and their full executable
expectations remain under `src/compiler/v4/tests/deferred/v35-loops`. The
development while slice below has separate active fixtures; the counted forms
still require their matching semantic implementation.

**Development V4 while slice (2026-10-08):** `while condition` and
`repeat while condition` share condition-first bool checking and the existing
loop CFG, cleanup, break, continue and early-return rules. Lex/Parse own keyword
and declaration-name validation; Built-MIR construction owns the positive
condition branch and reuses the existing repeat-until representation with
opposite polarity. No snapshot format or compiler ownership boundary changes.
The active `v35_while_contract_smoke.fk` registers 110 isolated frontend/MIR and
restoration contracts, retaining the original 98 and adding twelve newline
generic-type reservation and casing cases. All 110 pass process-isolated native
fixture executions on Linux. The added casing controls cover reservation and
recovery; generic-type native lowering remains separate. Only exact lowercase
`while` is reserved; names such as
`While` and `WHILE` keep their spelling in supported declaration positions.
The reservation includes route/variant cases and their nested fields and types;
quoted tokens and comments retain their literal contents.
Loop-header scanning distinguishes registered constructor payload braces from
the loop body, including supported Boolean comparisons against constructors.
The separate `v35_while_map_header_smoke.fk` registers 32 balanced-map header,
body-span, malformed-header diagnostic, local-map Bool CFG and restoration
contracts, including missing-condition assignment/call bodies with a typed
declaration and a following conditional; their native fixture executions are
pending. Inline map-literal
indexing retains its existing unsupported type boundary. Since tier 3 maps, the
local `Map<word, bool>` header modes (13 to 15) publish a native module; the
nested-map mode stays refused.
The existing two native examples retain their zero-pass, nested-control and
short-circuit checks. `v35_native_while_casing_execute_smoke.fk` adds three
actual native programs covering task/local/parameter names, aliases, and
fixed/grounded locals, with exact restored LLVM modules and output. Aggregate
constructor and global-value native lowering retain their existing limits;
two launch-spelling cases are explicitly parser-only. Counted forms, ungrouped
multiline condition continuation, general backend parity and release/platform
acceptance remain separate gates. The frozen bootstrap pin
and its 28-row inventory remain unchanged.

**V3 source binding and ticket-word correctness (2026-10-07):** source package
binding distinguishes declaration roles and preserves source diagnostic names.
Fixed root value/callable collisions and calls through lexical non-callable
values are rejected by both CLI binding and the direct V3 checker. Generated
private names do not provide source-level access to package declarations.
Supported unloaded task/fixed/shape export headers remain narrower than full
validation of unused unsupported declarations. Package externs are admitted
as typed `extern [C, ...]` members whose libraries are declared in the
package's hangar.toml `[native]` table (`tests/v3_ffi.py`); they are not
exportable.
Original names retain builtin type/namespace/callable reservations before
flattening. The public CLI supports forward shape constructors through header
registration; the legacy direct parser's order limitation remains separately
verified alongside public C/LLVM construction and field access.
The established V3 non-fixed root pilot/task contextual lookup remains a legacy
compatibility boundary, without a new namespace or bootstrap-flag exception.
The normative V4 value namespace and mutable-root prohibition in bible §17.4
remain unchanged for user files; full V4 namespace/root-constant conformance
stays partial. The one V4 exception is the standard library itself (bible
§1.14/§17.4, maintainer decision 2026-12-12): std modules keep the V3.5 root
scope (root `pilot mut` pools and root statements, run once in module
initialization before `main`) even under a strict entry, decided per module
(`v4_parse_token_in_std_module`). A strict user root `pilot` is still refused next to
them (`tier4_std_user_root_pilot_strict` in `check_v4_native_std`); the std
examples `std_json_native.fk` and `std_http_native.fk` build strict entries
over those modules (`check_v4_native_std`, `check_v4_native_std_http`).
The second exception is a `script` root mode build (bible §1.14, maintainer
decision 2026-12-13; `build_v4.py --script-root`): the entry file's root
`pilot`s and root statements are the program and run in source order, with or
without `task main`. Imported modules, std included, finish initializing
before the entry's first root statement. Everything else stays strict: no std
prelude, and a root statement in an imported module is still refused at parse.
Fixtures in `check_v4_native_parity_blockers`: `script_entry`,
`script_entry_modules`, `script_entry_std_state` (init order) and the refusal
`tier4_script_entry_module_roots`. Limits: no `freak build` CLI flag yet, and
the std::json fixture is fenced on wasm32 like the other std::json examples
(ByteBuffer is not in the wasm runtime).
Six filesystem/process/JSON/HTTP ticket getters now return independently owned
words that survive ticket release, reuse and table growth. Generic literal
cloning keeps its existing sharing semantics. Focused C/LLVM and sanitizer
proofs do not replace final current-head shipping and native-platform CI.
Windows owned temporary creation explicitly selects the effective caller's
owner SID and a protected, inheritable caller-only DACL, then verifies both on
the held new object. Generic directory creation and strict publication-parent
policy remain unchanged. Native verification must retain the original token
default-owner context; Python fixtures claim only their explicitly fresh
directories before public use.

**V3.5 initial syntax checkpoint (2026-10-05):** native V3 statement lists
accept semicolons, including a trailing separator and bare void return.
`tests/v3_v35_language.py` checks twelve positive/negative C/LLVM cases against
a freshly reconstructed native compiler, including exact diagnostic columns
and stale-output rejection. Newline behavior remains covered. This checkpoint
does not establish the new counted/while forms, checked-result bootstrap,
scoped packages, installed-archive/platform acceptance or a new release.

**V3.5 process/CLI checkpoint (2026-10-05):** both native backends expose
bounded shell-free command tickets with distinct spawn/exit/signal/timeout and
capture-limit states, tree cleanup and owned byte captures. The direct runtime
gate covers O0/O2/O3 and sanitizer controls; the native CLI gate covers literal
argv, cache reuse, child exit status, piped and controlling-terminal input,
and Ctrl-C. Doctor recognizes the declared Clang-15 floor and requires a real
compile/link/execute probe, preserving an explicit missing tool selection.
Windows/macOS/ARM archive evidence and final current-head review remain pending.

**V3.5 native loop checkpoint (2026-10-05):** the C and LLVM emitters
implement both condition-first spellings and all three experimental counted
forms. The fresh compiler gate covers 70 syntax/semantic/error cases at O2;
an O0 two-million-iteration regression checks constant stack use for the
repeat index. It includes scoped indices, single-evaluated bounds, continued
C-style steps, owned early exits and the inclusive maximum-int boundary.
The reviewed semicolon-at-`when`-arm defect is fixed. The V4 while parity
gate passes fourteen isolated frontend, span, error and snapshot cases plus
native LLVM execution covering pretests, owned early return, nesting and
break/continue. The V4 counted gate passes 29 isolated frontend, type, scope,
Meiya and snapshot contracts plus five native LLVM programs. Native cases cover
single-evaluated bounds, inclusive maximum-int termination, continued C-style
steps, owned early exits, and an exact controlled panic for a dynamic nonpositive
range step. Explicit scalar local identities are validated on snapshot restore.
Review regressions cover comparisons inside grouped range bounds, a body brace
on the following line, and unconditional break/return without executing a step.
Counted construction compacts disconnected epilogues after checking header
diagnostics, so an invalid unreachable step still fails compilation.
Fixed-array projection steps are covered through MIR and restore; native
fixed-aggregate lowering remains an existing V4 limitation. The counted forms
remain experimental. Final optimization/platform matrices and installed-archive
proofs remain pending.
**V4 checked integer lowering checkpoint (2026-10-05):** signed-int64 `+`,
`-`, `*` use LLVM overflow intrinsics in internal alwaysinline wrappers. The
failure path reuses the original checked helper and exact diagnostic/exit;
other numeric operations and conversions retain their existing contracts.
Actual candidate `d31c096` passes the original 150-native/141-compiler matrix
in both plain and ASan/UBSan modes, plus 29 dynamic signed, ordered, discarded
and short-circuit cases at O0/O2/O3. Sealed snapshots and reserved intrinsic
identities are checked without new wire fields or handles. The
[matched runtime report](benchmarks/v4/int_checked_speed.md) records a 4.48x
O2 improvement for its live-checksum loop on Linux x86_64. Independent source
and raw-artifact reviews qualify that bounded observation; current-head
platform CI remains a delivery gate. This changes lowering cost, with no
promotion of general native or V3 parity conformance.

**V4 closed scalar Sum checkpoint (2026-10-04):** native `maybe<int>` and
`result<word,word>` have separate tagged carriers, owning construction and
extraction, and Meiya-driven cleanup across calls, replacements, branches and
loops. MIR v9 records their identities; hostile operators, payload aliases and
forged or shadowed system bindings fail before module publication. The isolated
`df5fbe7` source passes 76 compiler cases and ten generated programs at O0/O2/O3,
with six real C/LLVM ownership-audit controls and two mandatory sanitizer
controls. Independent review verifies the completed artifacts. The exact source
is integrated, but current-head/platform proof and the separate typed process/FS
gate remain pending. General Sum payloads, variants, generic monomorphization,
`?` and `or else` are not established by this closed slice.

**V4 owned lowercase checkpoint (2026-10-03):** `.to_lower()` borrows its
sized UTF-8 word receiver and returns a fresh owner using Unicode 17 default
lowercase and FinalSigma. MIR v7 appends closed identity 119; older wire versions
reject atomically. The 54 focused semantic/restored-call/loan/editor cases retain
64 MiB and 1,024 handles. `tests/v4_word_lower_codegen.py` verifies exact Unicode
and embedded NUL at O0/O2/O3 with both ownership audits and mandatory ASan/UBSan.
Linux candidate-source evidence is independently reviewed at `361d110`; fresh
integration/platform execution remains a delivery gate. This checkpoint does
not implement checked maybe parsing, all string methods, or typed OS results.

**V4 token-boundary scaling (2026-10-02):** a derived lexer-owned start/end index
removes repeated full-stream scans from parser, HIR, TY, and MIR construction.
The existing `start >= offset` and `end > offset` contracts, including unordered
and malformed restored spans, are compared with the original linear queries by
`token_boundary_index_smoke.fk`. Snapshot vocabulary and language status are
unchanged; this optimization does not promote backend or ownership conformance.

**V4 runnable scalar backend (2026-10-02):** local-ID allocas, parameter/local
loads and stores, computed branch conditions, loop exits, void returns, numeric
operand widening, and validated-target module assembly now execute through clang
in `codegen_llvm_execute_smoke.fk`. Fibonacci/Collatz returns 166. Short-circuit
checks cover an aborting RHS, ordered call arguments, and exact side-effect
output. TY-owned impl identities now supply MIR callable facts and native scalar
associated methods, including named arguments and numeric conversion. A native
pointer-write check covers narrowing to `tiny` and widening on read; the build
tool stops after a stage with errors while preserving warning-only execution. Generic
monomorphization, receiver/lend ABI, and impl returned-loan contracts remain
open; unsupported impl borrowed returns fail explicitly. The handoff's remaining
word/runtime, global initialization, aggregate, and self-hosting work is not
promoted by this checkpoint. Root
runtime initialization is reserved for an explicit bootstrap compatibility mode;
normal language semantics remain as specified in bible section 17.4.

**V4 literal say / W1 (2026-10-02):** `say` of a static word literal now
executes through the existing runtime with exact `Hello, world!\n` output and
exit zero. HIR owns escape decoding, TY exposes the semantic helper, and MIR
uses a typed compiler-owned Call with one static borrowed word argument. Its
existing snapshot records preserve decoded bytes and reject malformed reserved
call shapes. Native entry initializes arguments before the FREAK main task;
the build command links both runtime C files. The literal and LLVM execution
smokes cover escapes, empty/UTF-8 strings, malformed brace bodies, snapshot
roundtrip, void main, and exact output. NUL, interpolation paths, nonliteral
say, and broader native word values fail explicitly. This narrow backend slice
does not promote general word ownership, interpolation, methods, globals, or
self-hosting conformance; the bible's language semantics are unchanged.

**V4 correctness checkpoint (2026-10-02):** counted loops use fresh synthetic
local identities at every depth; boolean aliases and admitted casing normalize
to canonical MIR/LLVM values; literal delimiter/keyword data stays out of
structural token scans. Indirect callbacks keep empty arguments separate from
the callee and evaluate computed targets once. Native Codegen rejects
unsupported aggregate, container,
closure and field/index facts by name before module emission. General aggregate
layout and C-width ABI lowering remain open. LLVM globals preserve exact
qualified and explicit ABI names across definitions, direct calls, callback
targets, and MIR restore; quoted names remain exact without scratch handles.
Explicit extern ABI declarations that share an ordinary body or callback
trampoline's exact LLVM symbol receive a sealed native error before publication.
Collision checks preserve declaration order and the first native error, including
when temporary array handles are exhausted.
All ordinary and generated callback bodies share one exact LLVM definition
namespace. Same-owner methods, repeated impl methods and qualified-task/impl
collisions now receive a named native error before publication, including
modules with no callbacks. Distinct owners remain valid. Four authored-source
fixtures cover all four target plans, MIR restore and sealed publication, and
the build-command gate covers all three rejection shapes. Exact-symbol
collision and scratch-handle fallback checks remain in force.
Incompatible extern aliases and extern/literal-global name collisions likewise
fail before publication; compatible aliases emit one LLVM declaration.
Native C admission currently covers pointer-sized integers, float32/float64,
void and supported raw pointers on the four 64-bit targets. Unsupported C
scalar widths and variadic promotions receive named errors, including through
raw aliases, callback signatures, pointer payloads, local annotations and casts.
Real C-helper guards check negative and greater-than-32-bit values, floating
widths, pointer transport and callbacks. Tier 3 (B01) now lowers `c_int`,
`c_uint`, `c_long`, `c_ulong`, `c_short`, `c_ushort`, `c_char`, `c_uchar` and
`c_bool` on direct extern declarations at the target's C width, with Clang's
sign/zero extension attributes and checked narrowing (`check_v4_native_c_widths`:
real C on the host, Clang signatures on all four targets). The tier 3 C ABI rows extend this to variadic calls (C default argument
promotions, LLVM's variadic call form), `@extern_callback` trampolines and
calls through extern function pointers (`check_v4_native_c_abi`). C widths in
FREAK signatures, locals, pointees and FREAK task types, `wchar` and variadic
function pointers keep their named errors.
The Web lane (W1 to W3) adds `wasm32-unknown-wasip1`, the first 32-bit target
(ILP32: 4-byte pointers, 32-bit `c_long`). There, `c_size`, `c_isize`, `usize`
and `isize` on direct non-variadic extern declarations go through the same
checked C-width shim at 32 bits; the same aliases in `@extern_callback`
signatures, variadic declarations, C function pointer types (at any depth, in
signatures, locals or expressions), behind raw pointers, user aliases or
aggregates (including fields of a shape behind a pointer), as raw memory type arguments (`size_of`/`align_of`), and in non-call references to such a declaration stop with named
"pointer-sized C integers ..." errors.
`tests/v4_wasm_parity.py` (CI "V4 wasm") pins those fences and requires every
runnable example to behave byte-identically natively and under WASI.
Validated target layout descriptors now distinguish signed/unsigned C int32
from LP64 long64 and Windows LLP64 long32, without changing TargetSpec v1.
The four-target header-free Clang IR/object oracle agrees with these storage
facts and ordinary C direct/indirect signature carriers. This prerequisite
does not implement target-bound TY identity, checked 32-bit arithmetic,
pointer storage compatibility or native C-width admission.
Native character constants retain printable ASCII and admitted control escapes,
including NUL, and reject unsupported non-ASCII or unknown escapes by name instead of emitting
zero. This does not promote general native Unicode character lowering.
Native module publication rejects conventions outside the selected target's
canonical inventory using sealed declaration, call, body, and callback facts;
unknown ABI spellings and inconsistent convention metadata fail by name.
Extern symbols retain exact ABI names. A source entry reserves `main` and
`freak.user.main`; conflicting extern declarations fail before publication,
while libraries without an entry may declare an external `main`. This does
not establish general C-width ABI lowering or cross-target linking.
Diagnostic v1 restoration preserves
its overlay/duplicate order through atomic staging and released replacement
storage. Bootstrap checked source reads distinguish empty regular files from
I/O errors without publishing failed sources or query results; the executable
build command requires `main`, while public library Codegen does not. The
build command rejects canonical and physical-file output aliases of its input
before bootstrapping and rechecks after compilation, preserving source bytes in
both native and explicit LLVM output modes.
C bootstrap captures supported result expressions once before
examining their tag and payload, including checked reads across file changes.
The existing word-payload ownership contract is unchanged. These
fixes retain existing wire versions and language semantics; the additive
bootstrap checked-read helper does not promote the full standard filesystem or
native word ownership/result surface.

**V3 process ABI boundary (2026-08-10):** the shipping compiler rejects
`process::args()`; its conversion to the bible-required `List<word>` remains
unimplemented even with typed list storage available. V3 callers use `process::args_count()` and
`process::arg(index)`; raw `argv` is no longer exposed as an integer handle.

**V4 expansion and macro-contract bootstrap checkpoint (2026-08-09):** Maverick now routes every bootstrap frontend query through `parse -> expand -> HIR`. The identity-only `freak_expand` stage forwards syntax unchanged while recording stable ExpandedFile identity and deterministic provenance; its query, invalidation, component snapshot, 00-Unit v3 restore/manifest/diff/health, LSP wrappers, and architecture guards are executable. `freak_macro_api` now separately owns versioned, capability-limited `MacroContext`, read-only view, structured diagnostic, public `ExpansionId`, generated-node provenance, and deterministic non-executing builder contracts. This is an architecture-only checkpoint with no language-semantic change: user-defined syntax rewriting, hygiene, gensyms, third-party execution, and macro hosts remain absent, and the Alternative-4 annotation/macro boundary is unchanged.

**V4 closure checkpoint (2026-07-18):** Maverick now carries resilient default/`copy`/`move`/`mut` closure syntax through HIR, TY, MIR, Meiya, editor/LSP facts, snapshot restore, and deterministic all-family invalidation. Capture discovery is lexical-scope and member-position aware, Callable environments can be copied, and resolved mutable receiver calls require `mut` capture. This is a frontend/query and ownership checkpoint; nested/generic closure inference, borrowed-return closure contracts, and `Send`/`Sync` proof remain open. **Native closures (2026-11-21):** V4 native builds lower non-escaping closures in ordinary tasks to a stack environment struct plus code pointer, with all four capture modes and the three call doctrines (`examples/closures_native.fk`, `check_v4_native_closures`); escaping closures and word moves into environments are refused by name. **Nested closures (2026-11-22):** nested closures, closures capturing closures and word parameters/results run natively (`examples/closures_nested_native.fk`, `check_v4_native_closures_nested`); closure results are inferred in TY and sealed in analysis and native MIR alike; a first closure effect summary allows `mut` writes to lend-free leaves of loan-bearing captures. **Generic closures and aggregate lend slots (2026-11-25):** closures in generic tasks run natively once per monomorphized instance (`examples/closures_generic_native.fk`, `check_v4_native_closures_generic`); tuples, shapes, route payloads and generic instances hold loans natively where they are declared (`examples/lend_slots_native.fk`), so the leaf writes run; storing a loan into existing aggregate storage stays refused by name until Meiya ends loans with their block.

**V4 loop-provenance checkpoint (2026-07-18):** Meiya now computes deterministic least fixed points for returned-loan provenance across loop headers, backedges, and mutually recursive scalar-holder aliases. Concrete owner sets are monotonic and deduplicated; identity cycles converge, source-less or path-growing cycles fail closed, convergence is bounded and queryable, snapshots retain the solved `ReturnLoan` facts, a live source edit proves all-family invalidation/recomputation while shrinking a two-owner loop to one owner, and a solved-memo frontier keeps 256 independent roots linear instead of replaying every earlier memo.

---

## 1. Executive summary

| Metric | Count | Notes |
|---|---|---|
| Bible sections audited | 17 (§1–§17) | + cheatsheet §15 |
| Testable contracts identified | ~445 | derived from Phase-1 exploration |
| Contracts proven on V4 | not counted here | their verdict column says so and each row names its program; `freak audit-conformance` fails when a proof is missing. The counts below describe the v0.13 baseline |
| Contracts ✅ aligned | ~150 (34%) | core syntax, primitives, basic stdlib, audit suite, Phase-1 BC, LB10 line-table DWARF |
| Contracts ⚠️ stubbed | ~120 (27%) | parsed/carried but not yet production-complete (anime layer, V4 semantic-core carriers, first-pass closure captures, partial doctrines including first-pass dyn Doctrine, Phase-1 BC default-off) |
| Contracts ❌ missing | ~175 (39%) | mood/prob/power/causality, squadron, remaining full-BC depth, dyn vtable/codegen dispatch, remaining FFI/runtime surface, error voices |
| Verdict 🛠 fix code | 0 remaining | all 11 cheap fixes shipped (audit cmds, audit-conformance, Ord/Index, freak test, test_maybe + test_pipe, winget, LB10) |
| Verdict 📖 amend bible (V4 tag) | ~140 | bulk of the gaps — bible §0.2 reflects |
| Verdict ✅ already aligned | ~150 | preserved as-is |

**Top 18 divergences** (severity-ordered) — see §3 below.

**Test coverage gap:** ~50% of bible-promised features have zero automated tests. Surfaced as Appendix B; out of scope to fix in this audit but called out so we know what V4 needs to ship with.

---

## 2. Methodology

1. Read [freak-full-bible.md](freak-full-bible.md) end-to-end. Catalog every testable contract by section.
2. Read implementation across layers:
   - Python compiler (v1): [freakc/lexer.py](freakc/lexer.py), [freakc/parser.py](freakc/parser.py), [freakc/checker.py](freakc/checker.py), [freakc/emitter.py](freakc/emitter.py), [freakc/auditor.py](freakc/auditor.py)
   - V3 self-hosting: [src/compiler/v3/](src/compiler/v3)
   - Native CLI: [src/cli/](src/cli), `build/freak.exe` (built by `build_cli.bat` or CI; not committed)
   - Runtime: [freakc/runtime/freak_runtime.c](freakc/runtime/freak_runtime.c), [freakc/runtime/freak_llvm_runtime.c](freakc/runtime/freak_llvm_runtime.c)
   - Stdlib: [std/](std)
3. Run the existing audit commands to capture observable signals (Appendix A).
4. Run [tests/suite/run_tests.py](tests/suite/run_tests.py) for the regression baseline.
5. For each contract: status (✅⚠️❌) + verdict (🛠 fix / 📖 amend / ✅ aligned) + bible/impl line citations.

The bible itself acknowledges (line 12) that "FREAK Lite (the Python → C transpiler) implements a subset of this. The full FREAK compiler (self-hosting, written in FREAK itself) implements all of it." This audit operationalizes that subset.

---

## 3. Top divergences

| # | Bible promise | Reality | Severity | Verdict |
|---|---|---|---|---|
| 1 | `variant` sum types with destructuring patterns | V4 parses `variant` through the route representation, carries payload constructors/patterns through TY/MIR/editor, and now pins alias-backed exhaustiveness diagnostics. Concrete routes whose payloads hold no words now lower natively: a `{ tag, payload }` struct with the payload sized by C union rules from `freak_target`, unit and payload constructors, by-value passing between FREAK tasks, and tag tests for `when`/`check route` arms. Generic routes, word payloads, route constants, payload equality and C-boundary passing still expand | 🟡 | 📖 V4 |
| 2 | `mood`, `prob`, `power`, `causality` types | No layer | 🔴 | 📖 V4 |
| 3 | `prob_when` branching | Not parsed | 🔴 | 📖 V4 |
| 4 | Pattern destructuring in `when` | V4 lowers tuple, fixed-array, and route/variant payload patterns with refutable-pattern and exhaustiveness diagnostics, and runs them natively: nested to any depth, with int/float/bool/char literals, `_`, bindings and `..`, each arm a chain of branch tests (tag first). A nested case pattern no longer counts as covering its outer case. Guards, shape patterns, word payloads and list sources still expand | 🟡 | 📖 V4 |
| 5 | Squadron concurrency: `xm3`, `sortie`, `formation`, `briefing room`, `wingman` | Only `std::thread` | 🔴 | 📖 V4 |
| 6 | Full borrow checker: `lend`/`lend mut`, `'a` lifetimes, `Shared<T>`/`Weak<T>` | v0.13.x has Phase-1 mut/move checking; V4 now carries explicit ordinary-task outlives bounds with reflexive/transitive cycle-safe closure, controlled named/elided mode-compatible multi-source returned loans, bounded cache/resource contracts, body-derived provenance/source discovery through projected-holder reborrows and statically resolved calls, deterministic loop-header/backedge provenance fixed points, recursive nominal lend-substitution rejection plus fail-closed direct nominal impl/operator calls and distinct classifier-exhaustion diagnostics, first-pass default/`copy`/`move`/`mut` closure capture ownership, and task-local fixed-layout lend storage for tuples, fixed arrays, shapes, and route payloads with declaration-keyed provenance, projection-assignment rebinding (including conservative dynamic-index overlap), field-sensitive liveness, mutable exclusivity, snapshot restore, and all-family invalidation. Declaration-order children require `freak-mir-snapshot-v7`; v4/v5/v6 are rejected and restore re-resolves IDs in fresh provenance scratch. Signature-derived lifetime solving beyond declared ordinary-task relations, general lexical region inference, non-ordinary aggregate task boundaries, dynamic and wrapper containers, lend-bearing aliases/doctrines/callbacks, `'static`, general arena reclamation, `maybe`/`result` payloads of Shared boxes (native `Shared<T>`/`Weak<T>` boxes with runtime borrow state now lower, also inside other types and generic instances), closure `Send`/`Sync`, native closure codegen, and aggregate drops plus word-bearing tuple/array/shape lowering remain (scalar tuples, fixed arrays and shapes now lower natively). Method/dynamic/callback/extern/FFI returned-loan forwarding is rejected; closure syntax now exists but borrowed-return closure contracts do not | 🟡 | 📖 split into Phase-1 (current) + V4 sections |
| 7 | `dyn Doctrine` dynamic dispatch | V4 now carries `dyn Doctrine` type text, unknown-doctrine/object-safety diagnostics, concrete and generic coercion checks, MIR method-call facts, and editor facts. Native code lowers `lend` / `lend mut` dyn parameters as `{ data, vtable }` fat pointers over sealed MIR vtables (bible §1.6 layout) and dyn calls as indirect slot calls, and owned boxed dyn values (locals, by-value parameters, results, aggregate slots, `List<dyn D>`, by-value `self` slots) drop through the vtable's drop entry, locals from Meiya's plan and discarded boxed temporaries where codegen places them (`examples/dyn_owned_native.fk`), also in `maybe`/`result`, maps, `for each`, task values, closures and `Shared<dyn D>`; sets, `move` captures and generic doctrines remain fenced by name | 🟡 | 📖 V4 |
| 8 | Operator doctrines `Ord`, `Index`, `IndexMut` | Only Add/Sub/Mul/Div/Neg/Eq wired | 🟡 | 🛠 fix if cheap, else 📖 V4 |
| 9 | `eventually` LIFO deferred execution | V3.5 defers to scope exit, LIFO, on fall-through/`give back`/`break`/`continue` since 0.16.1, and V4 lowers the same (plus `eventually if`); not on panic/exit | 🟢 | 🛠 fixed in V3.5 and V4; panic path V4 |
| 10 | `payoff` strict enforcement, `isekai` export validation | Comments only | 🟡 | 📖 V4 strict mode |
| 11 | Death-flag tiers, `@nakige`/`@experiment` caller-prefix enforcement | Annotations parsed, enforcement absent | 🟡 | 📖 V4 |
| 12 | `tiny`, `uint`, `char`, `big`, `float32`, fixed `[T; N]`, tuples | V4 carries primitive carriers, tuple/fixed-array type text, numeric suffixes, TY/MIR facts, and scalar LLVM type plans for primitive carriers. Tuples and fixed arrays of scalar slots now lower natively with target layouts (literals, repeat fills, slot/index reads and writes, destructuring, checked slot conversions, runtime bounds checks); word-bearing slots, aggregate drops, aggregate operators and C-boundary passing still expand | 🟡 | 📖 V4 |
| 13 | Audit commands in native CLI | The native CLI dispatches all five to `python -m freakc`, so they need Python and a source checkout | 🟢 | 🛠 dispatch fixed; 📖 V4 native port |
| 14 | Error voices (Meiya/Yuuko/Sagiri/Kasumi/Takeru/Mana/Hayase/Sumika/00-Unit) | Mostly generic errors | 🟡 | 📖 V4 |
| 15 | FFI surface: `extern [C]` calling conventions, `@layout`, raw pointer ops | V4 has landed substantial section-16 work; per-landing breakdown lives in [§16 below](#§16-system-boundaries-ffi). Trust-me-gated raw pointer ops, runtime panic-catch in trampoline bodies, and deeper ABI coverage still expand | 🟡 | 📖 V4 |
| 16 | Bible-promised stdlib (`std::thread`, `std::anime`, `std::narrative`, richer `std::test` blocks) | These remain planned; ordinary `std::test` assertion helpers exist in current V3.5 development | 🔴 | 📖 V4 framework |
| 17 | `freak vibe`, `freak test` CLI subcommands | Current V3.5 has native project tests; `freak vibe` and richer test blocks remain planned | 🟡 | 📖 V4 remainder |
| 18 | Test coverage gap (~50% of bible has zero tests) | See Appendix B | 🟡 | Out of scope; surfaced |

Bonus finding from Phase A baseline: **Python parser fails on ~30 files** (V3 self-hosting source, std/algorithm, std/runtime, math3d, several tests). Means Python (v1) and V3 compilers accept different language subsets — V3 is a superset that uses constructs (e.g. `give back` as a field name, certain bare statements) that v1 rejects. **Verdict: 📖 V4** — V3 is the compiler that conforms to bible; v1 is FREAK Lite.

---

## 4. Section-by-section conformance

Status legend: ✅ aligned, ⚠️ stubbed, ❌ missing.
Verdict legend: 🛠 code fix, 📖 amend bible, ✅ already aligned.

### §1 SYNTAX — COMPLETE REFERENCE

#### §1.1 Variables ([freak-full-bible.md:25-40](freak-full-bible.md))

| Contract | Status | Verdict | Notes |
|---|---|---|---|
| `pilot x = value` declares variable, mutable by default | ✅ | ✅ | [freakc/parser.py:900-950](freakc/parser.py); confirmed by `tests/suite/test_variables.fk` |
| `fixed pilot x = value` and contextual `grounded pilot x = value` immutable | ✅ | ✅ V3; ✅ V4 | V3 rejects writes on both backends, including under strict borrow checking. V4 preserves the written prefix in HIR/MIR snapshots, rejects local/projected writes, mutable lends, closure writes and mutable-closure invocation by declaration identity, and keeps mutable roots forbidden. Root projection reads do not imply mutation; their Meiya address/native-storage support and root Const inference remain bounded. Registered prerelease binding, closure-binding, root-projection, tooling and LLVM execution smokes cover the slice. Sources: [bible §1.1](freak-full-bible.md#L113); [V3 assignment validation](src/compiler/v3/checker.fk#L3151); [V3 indexed mutation diagnostics](src/compiler/v3/checker.fk#L2041); [Meiya declaration identity](src/compiler/v4/crates/freak_borrowck/src/lib.fk#L2244); [binding controls](src/compiler/v4/tests/prerelease_grounded_binding_smoke.fk#L243); [contextual boundary controls](src/compiler/v4/tests/prerelease_grounded_boundary_smoke.fk#L43). Evidence: `conformance/variables_run`, `conformance/grounded_pilot_write` |
| Type annotation optional / inferred | ✅ | ✅ | The shipping checker infers unannotated literals. In V4, task-local `pilot` and `fixed pilot` annotations—including tuple and fixed-array annotations used by tuple/list destructuring—are normalized with exact spans into HIR snapshot v12 facts, exposed/canonicalized by TY, and consumed by MIR build without re-reading their type tokens. MIR build still uses body tokens for patterns, initializer boundaries, places, and CFG; six unrelated type-text callers remain guarded, backend representation is unchanged, and symbol-valued annotated locals retain the existing phantom-local-IR limitation. Sources: [bible §1.1](freak-full-bible.md#L113); [HIR annotation lowering](src/compiler/v4/crates/freak_hir/src/lib.fk#L1544); [HIR snapshot validation](src/compiler/v4/crates/freak_hir/src/lib.fk#L2597); [TY annotation facts](src/compiler/v4/crates/freak_ty/src/lib.fk#L764); [annotation controls](src/compiler/v4/tests/mir_local_annotation_semantic_smoke.fk#L289). |
| `pilot mut x = ...` is a silent synonym of mutable-by-default `pilot` | ✅ | ✅ | Strict borrow checking retains ownership checks; ordinary reassignment needs no `mut`. Fixed and contextual grounded bindings stay immutable. Sources: [bible §1.1](freak-full-bible.md#L113); [V3 mutable default and mut synonym](src/compiler/v3/parser.fk#L737); [V3 strict-borrow dispatch](src/compiler/v3/parser.fk#L1219); [V3 mutability controls](tests/v3_v35_literals.py#L14). |

#### §1.2 Functions ([freak-full-bible.md:42-71](freak-full-bible.md))

| Contract | Status | Verdict | Notes |
|---|---|---|---|
| `task name(...) -> type { ... }` | ✅ | ✅ | Core feature. V4 stores ordinary top-level tasks as closed `explicit` / `implicit-block` / `arrow` HIR return-form facts; an explicit `-> T` carries normalized surface text and its exact span through HIR snapshot v12, and TY consumes that declared type/span without token reconstruction. Ordinary-task parameters are likewise stored as ordered HIR name/mode/lifetime/type contracts with exact spans; TY, MIR build, Meiya, and editor consumers use those semantic facts. Impl/doctrine/extern parameter signatures, arrow inference, implicit block returns, other MIR body families, and backend behavior retain their existing semantics and remain separately bounded. Sources: [bible §1.2](freak-full-bible.md#L146); [HIR task return forms](src/compiler/v4/crates/freak_hir/src/lib.fk#L3570); [HIR return snapshot validation](src/compiler/v4/crates/freak_hir/src/lib.fk#L3702); [HIR parameter facts](src/compiler/v4/crates/freak_hir/src/lib.fk#L4114); [TY declared return reader](src/compiler/v4/crates/freak_ty/src/lib.fk#L6161); [task return controls](src/compiler/v4/tests/task_return_semantic_boundary_smoke.fk#L84); [task parameter controls](src/compiler/v4/tests/task_param_semantic_boundary_smoke.fk#L36). Evidence: `conformance/tasks_run` |
| `give back` return keyword | ✅ | ✅ | |
| `say` print keyword always available | ✅ | ✅ | |
| String path interpolation `"{path}"` | ✅ | ✅ | Self-hosted V3 lowers resolved `IDENT(.IDENT)*` paths in every word-expression context on C and LLVM. Since 0.16.1 an expression-like matched body is parsed as an expression (`{n * 2}`, `{f(x)}`, `{p.hp + 1}`) and must give back word, int, num or bool; one that does not parse is rejected (Stronger FIX-05 kept for those). An unclosed such body is rejected if its trimmed text is a valid path or it contains `(`, `+`, `-`, `*`, `/`, or `=`; other unmatched braces remain literal. Escaped braces preserve literal text, including the original literal corpus. Empty/object/JSON-like and other non-expression brace text remain literal. Executable evidence: [tests/v3_interpolation.py](tests/v3_interpolation.py), [tests/v3_v35_literals.py](tests/v3_v35_literals.py), and [tests/v3_legacy_golden.py](tests/v3_legacy_golden.py). V4 lowers the same expression bodies, escapes and unclosed-brace errors natively: `src/compiler/v4/examples/v35_additions_native.fk` in `check_v4_native_v35_additions` (exact output, 13 named rejections) and `tests/v4_safety` diagnostics cases. Evidence: `conformance/interpolation_run` |
| Bitwise operators `& \| ^ ~ << >>`, `0x`/`0b` literals | ✅ | ✅ | V3.5 since 0.16.1 with Rust precedence, compound assignment, masked shift counts; `tests/v3_v35_language.py` case `bitwise_operators`. V4 lowers the same surface natively (`\|>` stays its loosest operator): `src/compiler/v4/examples/bitwise_native.fk` in `check_v4_native_bitwise`, with 12 named rejections. |
| `word.byte_at(i)`, `word.code()`, `chr(code)`, `num.to_fixed(d)`, `io::write` / `io::write_err` | ✅ | ✅ | V3.5 since 0.16.1. V4 lowers them natively with V3.5's results: `src/compiler/v4/examples/v35_additions_native.fk` in `check_v4_native_v35_additions`. V3.5's `fs::result_modified_ms` reads an `fs::stat_checked` result handle; V4 has no fs result handles yet and names the call. |
| Arrow shorthand `task square(x) => x*x` | ✅ | ✅ | parsed and emitted |
| `done` synonym for `}` | ⚠️ | ✅ V4 | Neither the legacy Python `freakc` check nor V3.5 accepted it (V3.5 refuses `done`). V4 closes a block with a line-start `done`, including a brace-less header block at the same indentation (bible 1.2) — [src/compiler/v4/examples/done_blocks_native.fk](src/compiler/v4/examples/done_blocks_native.fk) in `check_v4_native_done_blocks`. Evidence: `check_v4_native_done_blocks` |
| Named parameters at call site `connect(host: "x", port: 80)` | ⚠️ | ✅ V4 | V4 lowers named call-site arguments for task calls, generic calls, instance methods, associated methods, and extern/callback calls, with unknown/duplicate/missing/positional-after-named diagnostics plus editor completion/definition facts. Evidence: `conformance/named_args_run`, `conformance/named_arg_unknown`, `conformance/named_arg_duplicate`, `conformance/named_arg_positional_after` |

#### §1.3 Types — Primitive ([freak-full-bible.md:73-93](freak-full-bible.md))

| Contract | Status | Verdict | Notes |
|---|---|---|---|
| `num` | ✅ | ✅ | |
| `int` | ✅ | ✅ | |
| `uint` | ⚠️ | ✅ V4 | V4 carries `uint` through TY/MIR/LLVM type plans and numeric suffix inference. Evidence: `conformance/uint_run` |
| `tiny` (u8) | ⚠️ | ✅ V4 | V4 carries `tiny` through TY/MIR/LLVM type plans, numeric suffix inference, and FFI scalar checks. Evidence: `conformance/tiny_run` |
| `float` (f64) | ⚠️ | ✅ V4 | V4 carries `float` as distinct surface text with LLVM double mapping. Evidence: `conformance/float_run` |
| `float32` | ⚠️ | ✅ V4 | V4 carries `float32` through TY/MIR/LLVM type plans and variadic promotion checks. Evidence: `conformance/float_run` |
| `big` (arbitrary precision) | ⚠️ | 📖 V4 | V4 carries `big` through TY/MIR/codegen placeholders and numeric suffix inference; arbitrary-precision runtime remains later |
| `word` (UTF-8 string fat pointer) | ✅ | ✅ | runtime fat pointer; |
| `bool` (true/false/yes/no/hai/iie) | ✅ | ✅ | [freakc/lexer.py:130-137](freakc/lexer.py). Evidence: `conformance/bool_words_run` |
| `char` (Unicode scalar 32-bit) | ⚠️ | 📖 V4 | V4 carries char literals and `char` through TY/MIR/LLVM type plans; full Unicode scalar validation/runtime remains later. Evidence: `conformance/char_run` |
| `void` | ✅ | ✅ | |
| `never` (bottom type) | ⚠️ | ✅ V4 | V4 carries the bottom type and compatibility rule in TY. Evidence: `conformance/never_run` |
| `[T; N]` fixed-size array | ⚠️ | ✅ V4 | V4 parses/carries fixed-array type text, literal/repeat-fill MIR facts, const length arithmetic, destructuring, and native LLVM lowering for scalar elements: target layout, literal/repeat-fill construction, dynamic indexing with a runtime bounds panic, element stores and compound updates. Evidence: `conformance/fixed_array_run`, `bounds/array_read_past_end`, `bounds/array_length_mismatch` |
| `(A, B, ...)` tuple | ⚠️ | ✅ V4 | V4 parses/carries tuple type text, tuple literals, slot access, destructuring, TY/MIR/editor facts, and native LLVM lowering for scalar slots (target layout, construction, slot reads/writes, checked slot conversions). Evidence: `conformance/tuple_run`, `bounds/tuple_slot_out_of_range` |
| `*T`, `*const T`, `*mut T` raw pointers | ⚠️ | ✅ V4 | via `extern` plus trust-me-gated deref/read/write/offset/cast/read_unaligned operations; V4 lowers native `alloc` into `*mut T` bindings and `free` at `.pilot` (bible §7.18, §16.4). Evidence: `unsafe/raw_round_trip_run`, `unsafe/raw_deref_outside_trust`, `unsafe/write_through_const_pointer` |

#### §1.4 Types — Compound

| Contract | Status | Verdict | Notes |
|---|---|---|---|
| `maybe<T>` with `some(x)` and `nobody` | ✅ | ✅ | C-backend cast fix landed; `tests/suite/test_maybe.fk` now PASSES. Evidence: `conformance/maybe_run` |
| `result<T, E>` with `ok(x)` and `err(x)` | ✅ | ✅ | Evidence: `conformance/result_run` |
| `?` propagation operator | ✅ | ✅ | parsed and emitted |
| `or else default` fallback | ✅ | ✅ | |

#### §1.5 Shapes ([freak-full-bible.md:~120-200](freak-full-bible.md))

| Contract | Status | Verdict | Notes |
|---|---|---|---|
| `shape Foo { field: type }` declarations | ✅ | ✅ | V4 stores ordered field names, surface types, and exact name/type/segment spans in HIR; TY consumes stored facts without token reconstruction and retains global alias canonicalization. HIR snapshot v12 validates Shape-only owners (including empty Shapes), dense ordinals, counts, source ordering, and contained spans before atomic restore. Malformed-field recovery and unclosed-body behavior remain unchanged. Physical layout remains a separate follow-up slice. Sources: [bible §1.5](freak-full-bible.md#L241); [HIR field lowering](src/compiler/v4/crates/freak_hir/src/lib.fk#L5538); [HIR field snapshot validation](src/compiler/v4/crates/freak_hir/src/lib.fk#L5875); [TY field reader](src/compiler/v4/crates/freak_ty/src/lib.fk#L10444); [shape snapshot controls](src/compiler/v4/tests/shape_field_semantic_boundary_smoke.fk#L13). Evidence: `conformance/shapes_run` |
| `impl Foo { task ... }` method blocks | ✅ | ✅ | |
| Field access `instance.field` | ✅ | ✅ | |
| `Foo { field: value }` instantiation | ✅ | ✅ | |
| Method calls `instance.method()` | ✅ | ✅ | |
| `shape::method(self)` UFCS form | ⚠️ | ✅ V4 | V4 lowers concrete impl UFCS calls like `Pilot::boost(ship, bonus: 3)`, generic-owner `Box<int>::take(box)`, and doctrine-bound calls like `T::score(value, bonus: 2)` into MIR with receiver/value arguments plus arity and receiver-type diagnostics. Doctrine-bound static calls such as `T::baseline()` carry instantiated doctrine arguments through editor facts; body generics outrank same-named global aliases, and overlapping bound methods produce an ambiguity diagnostic instead of declaration-order dispatch. Concrete UFCS calls lower natively, and a `lend self` / `lend mut self` receiver takes an explicit `lend p` / `lend mut p`; a plain value passed to a lend receiver is refused natively by name. Evidence: `conformance/ufcs_run` |

V4 native code now runs concrete impl instance methods on shapes: by-value
`self`, and `lend self` / `lend mut self` receivers passed as a pointer to the
caller's storage (local, field, element or tuple-slot places), so writes
through `lend mut self` are visible afterwards. Method calls auto-lend their
receiver place in MIR, so Meiya sees a loan instead of a move; a temporary
receiver of a lend method is named (`lend receiver must be a place`).
Receivers whose shapes own words now run natively under the aggregate calling
convention (aggregates by pointer to a caller copy, results through sret);
methods of generic impls and doctrine-bound calls lower natively per instance
(`examples/generics_native.fk`; `examples/methods_native.fk`,
`check_v4_native_shapes`). Dyn method calls through `lend w: dyn D` /
`lend mut w: dyn D` parameters lower through sealed vtables
(`examples/dyn_native.fk`, `check_v4_native_dyn`); owned dyn values box their
concrete value and reach by-value `self` slots through shims
(`examples/dyn_owned_native.fk`, `check_v4_native_shapes`).

Ordinary `lend` / `lend mut` parameters use the same pointer convention as
lent receivers: scalars, shapes, tuples, fixed arrays, routes and `lend mut
word` pass the caller place's address (`ptr nonnull`, plus `noalias` for
`lend mut`, with `align`/`dereferenceable` from `freak_target`), and borrowed
returns (`-> lend 'a T`) return the address of the lent place. Meiya ends a
receiver loan once a resolved method call's plain-data result is bound.
Word-slot stores and whole replacement through a loan release the old value
through Meiya's drop plan, as through a lent receiver. Lend parameters across
the C ABI, lend-typed parameters, task value types with lend parameters and
other lend locals stay fenced by name
(`examples/lend_abi_native.fk`, `check_v4_native_shapes`).

Operator doctrines lower the same way: MIR resolves `+ - * /`, unary `-`,
`==`/`!=`, `< <= > >=` (Ord's `compare` and a tag test on its `Order`),
`a[i]` (Index) and `a[i] = x` (IndexMut) on user shapes and routes to one
impl call whose receiver carries the declared `self` / `lend self` /
`lend mut self` mode; built-in operators are unchanged
(`examples/operators_native.fk`, `check_v4_native_shapes`).

The V3 LLVM and C paths execute concrete shape construction, fields, methods,
and owned word/nested-shape cleanup. The typed storage runtime is shared;
`tests/v3_array_rescue.py` and `tests/v3_word_ownership.py` exercise native
parity. This does not claim native C UI support or general collection fields.

#### §1.6 Doctrines (Traits)

| Contract | Status | Verdict | Notes |
|---|---|---|---|
| `doctrine Name { task signatures }` | ✅ | ✅ | parsed |
| `impl Doctrine for Type { ... }` | ✅ | ✅ | |
| Operator overloading: `Add` | ✅ | ✅ | [freakc/emitter.py:1750-1800](freakc/emitter.py). Evidence: `conformance/operators_run` |
| Operator overloading: `Sub`, `Mul`, `Div`, `Neg` | ✅ | ✅ | |
| Operator overloading: `Eq` | ✅ | ✅ | |
| Operator overloading: `Ord` (`<`, `>`, `<=`, `>=`) | ⚠️ | ✅ V4 | 🛠 wired in Python compiler (4 methods: lt/gt/le/ge); V4 native code follows the bible's `compare(self, other: Self) -> Order` and lowers each comparison to a tag test on the returned `Order` (`examples/operators_native.fk`); V3 emitter still missing. Evidence: `conformance/ord_run` |
| Operator overloading: `Index` | ✅ | ✅ wired in Python compiler ([freakc/emitter.py:924-934](freakc/emitter.py)); V4 native code calls `index` with the declared receiver mode on types without built-in elements; V3 emitter still missing |
| Operator overloading: `IndexMut` (`a[i] = x`) | ⚠️ | ✅ V4 | V4 native code lowers `a[i] = x` to `index_mut(lend mut a, i, x)` (bible §1.6 form); compound `a[i] += x` is named, and the Python and V3 compilers still lack it. Evidence: `conformance/index_run` |
| `dyn Doctrine` dynamic dispatch with vtable | ⚠️ | ✅ V4 | V4 carries dyn type positions, coercion checks, MIR call facts, and editor facts. Native lend dyn: MIR Build seals one vtable per (type, doctrine) pair plus each erasure and call slot; codegen emits the §1.6 vtable (type id, size, align, drop, clone, slots in declaration order) with freak_target layout and calls slot `5 + k` with the data pointer first (`examples/dyn_native.fk`, `check_v4_native_dyn`, vtable oracle on four targets). Owned dyn values box their concrete value and drop through the vtable's drop entry: drops of locals come from Meiya's sealed plan, while codegen places the release of a discarded boxed temporary at its expression statement. They reach by-value `self` slots through shims; type-form `lend dyn D` locals hold loans (`examples/dyn_owned_native.fk`). Dyn values in `maybe`/`result`, map values, `for each` items (lent), task values and closures, and `Shared<dyn D>` are native (`examples/dyn_lists_native.fk`, `dyn_carriers_native.fk`, `map_handles_native.fk`, `dyn_task_values_native.fk`, `shared_dyn_native.fk`). Sets of dyn values, `move` captures, dyn loan results, lend-typed dyn parameters and generic doctrines are fenced by name. Evidence: `conformance/dyn_list_run`, `conformance/dyn_without_impl`, `check_v4_native_dyn` |
| Multi-bound generics `T: A + B` | ⚠️ | ✅ V4 | V4 parses top-level `+` bounds and carries them through TY/MIR/editor queries, including generic coercion into `dyn Doctrine`; V4 native builds monomorphize bound generics, resolving bound calls against each instance's concrete impl. Evidence: `conformance/doctrine_bound_run`, `conformance/multi_bound_missing_one` |
| `dyn` object-safety rules | ⚠️ | ✅ V4 | V4 TY/MIR now diagnose unknown dyn doctrines plus first-pass object-safety failures (`Self` in dispatched signatures and no-receiver methods), and validates concrete/generic coercion into dyn slots. Evidence: `conformance/dyn_unsafe_doctrine`, `conformance/dyn_unknown_doctrine` |

#### §1.7 Control Flow

| Contract | Status | Verdict | Notes |
|---|---|---|---|
| `if`/`else` | ✅ | ✅ | V4 terminal else-if chains compact completed joins before publication; same-line following statements retain checking and execution. Closed native and hostile-snapshot contracts preserve strict CFG admission. |
| `when` pattern matching with literal patterns | ⚠️ | ✅ V4 | V4 also lowers tuple, fixed-array, and route/variant payload patterns; terminal `when`/`check route` joins compact before publication using dispatch-reachable paths, so detached duplicate or covered arms cannot keep following code executable. Following source retains diagnostics and ordinary declaration metadata without executable initializers. Live fallthrough, unwired outer branches, loop targets and strict snapshot admission are covered by 77 isolated contracts and three scalar LLVM/native programs; tuple, fixed-array and route payload patterns also run natively (`examples/patterns_native.fk`, `check_v4_native_patterns`); guards and shape patterns are not supported. Evidence: `conformance/when_patterns_run`, `exhaustiveness/when_word_literal_arms_run` |
| `when` pattern destructuring `Variant::Case { field }` | ⚠️ | ✅ V4 | V4 carries payload destructuring, refutable-pattern checks, exhaustive route/variant `when`, and alias-backed duplicate/unreachable diagnostics. Evidence: `conformance/when_variant_run`, `exhaustiveness/when_route_payload_missing` |
| `for each item in list` | ⚠️ | ✅ V4 | The phrase is lexed, but shipping V3 has no executable `for each` statement path. V4 lowers `for each` natively over `List<T>` and over fixed arrays `[T; N]`, including owned temporaries and constant arrays, for copy and `word` elements (other owned elements are refused by name); the loop lends its source (decision 3), and a loop over a global array refuses writes to that global in its body. Sources: `src/compiler/v4/examples/parity_blockers_native.fk`, `tests/v4_safety/cases/borrowck_lends/for_each_array_write_while_lent.fk`. Evidence: `conformance/list_run`, `conformance/counted_loops_run` |
| `repeat N times` | ✅ | ✅ | |
| `repeat until condition` | ✅ | ✅ | |
| `while condition` / `repeat while condition` | ✅ | ✅ V3; ✅ V4 | Development V4 supports condition-first bool loops through existing loop CFG and snapshot contracts. Active frontend/restoration and LLVM execution fixtures cover the bounded slice; V4 also lowers the three counted forms (`v35_counted_contract_smoke`, `v35_native_counted_execute_smoke`); ungrouped multiline condition continuation remains separate. Sources: [bible §1.7](freak-full-bible.md#L410); [Parse keyword validation](src/compiler/v4/crates/freak_parse/src/lib.fk#L1771); [while contracts](src/compiler/v4/tests/v35_while_contract_smoke.fk#L1); [native while execution](src/compiler/v4/tests/v35_native_while_execute_smoke.fk#L1). Evidence: `conformance/control_flow_run` |
| `training arc until cond max N sessions` | ✅ | ✅ | V4 Built-MIR owns the counter, condition-first/re-evaluated cap and shared `continue` increment. Eighteen training programs pass O0/O2/O3 with native ownership and sanitizer controls; an admitted `sessions` local no longer obscures the heading suffix. V3 native evaluates its cap once, an explicit parity difference. |
| `training arc with growth` variant | ⚠️ | ✅ V4 | V4 MIR enforces condition-subject mutation for local and projected places. Evidence: `conformance/training_arc_run`, `conformance/training_arc_without_growth` |
| `prob_when expr { >= 0.9 -> ... }` | ❌ | 📖 V4 | not parsed |
| `break`/`continue` | ✅ | ✅ | |

#### §1.8 Closures

| Contract | Status | Verdict | Notes |
|---|---|---|---|
| `\|x\| => expr` lambda syntax | ✅ | ✅ | [freakc/emitter.py:1339-1424](freakc/emitter.py) |
| Default immutable-borrow capture | ⚠️ | ✅ V4 | V4 MIR emits `CaptureBorrow`; Meiya ties the loan to the stored closure holder and blocks owner rewrites/moves while a later reachable closure use keeps it live. Native builds store a borrow capture as a pointer in a stack environment, nested closures included (`examples/closures_nested_native.fk`); escaping closures remain. Evidence: `conformance/closures_run`, `borrowck_closures/borrow_capture_blocks_write` |
| `copy` closure mode (thread-safe) | ⚠️ | 📖 V4 | V4 MIR emits `CaptureCopy` and rejects non-Copy captured types. Native builds store a supported copy capture by value in the closure environment (`snap` in `src/compiler/v4/examples/closures_native.fk`). Thread-safe `Send`/`Sync` proof remains, so the full thread-safe promise is not yet complete. Evidence: `conformance/closures_run`, `borrowck_closures/copy_capture_word` |
| `move` closure (OneShot) | ⚠️ | ✅ V4 | V4 TY assigns `closure[OneShot,move]`; MIR emits `CaptureMove`; Meiya consumes the closure local on call and rejects a second invocation. The environment owns what it takes: the call hands it to the body and a closure nobody calls releases it. Evidence: `conformance/closures_run`, `borrowck_closures/oneshot_called_twice`, `borrowck_closures/move_capture_conditional_run` |
| `mut` closure (MutCallable) | ⚠️ | ✅ V4 | V4 TY assigns `closure[MutCallable,mut]`; MIR emits `CaptureBorrowMut`; Meiya enforces exclusive capture access and a non-`mut` closure cannot rewrite an outer binding. Evidence: `conformance/closures_run`, `borrowck_closures/mut_capture_blocks_observe` |

#### §1.9 Pipe Operator

| Contract | Status | Verdict | Notes |
|---|---|---|---|
| `expr \|> task` left-to-right pipeline | ✅ | ✅ | desugaring routed through `_emit_call` (gets `freak_` prefix) + pipe-aware arity check; `tests/suite/test_pipe.fk` now PASSES. Evidence: `conformance/pipe_run` |

#### §1.10 Error Handling — see §1.4 (maybe/result)

| Contract | Status | Verdict | Notes |
|---|---|---|---|
| `check val { got x -> ... nobody -> ... }` | ✅ | ✅ | |
| `check result val { ok(x) -> ... err(e) -> ... }` | ✅ | ✅ | |

#### §1.11 Generics

| Contract | Status | Verdict | Notes |
|---|---|---|---|
| `task name<T>(x: T)` parametric type params | ⚠️ | ✅ V4 | parsed; V4 native builds monomorphize generic tasks, generic shapes and routes, and methods of generic impls (one body and one layout per instance, deterministic symbols such as `ident<int>` and `Box<int>::get`, named depth/count/size caps); inferring type arguments from the binding or result, generic task values, and closures inside generic bodies still expand. Evidence: `conformance/generics_run` |
| Trait bounds `T: Doctrine` | ⚠️ | ✅ V4 | V4 enforces doctrine bounds on generic call sites, instance methods, bound static methods, and doctrine-bound UFCS. Instantiated doctrine arguments propagate before alias canonicalization through MIR/editor parameter and return facts, generic names outrank global aliases, and overlapping bound-method names diagnose ambiguity; V4 native instances call bound instance, static and UFCS methods on the concrete impl (`examples/generics_native.fk`). Evidence: `conformance/doctrine_bound_run`, `conformance/generic_bound_missing` |
| Multi-bound `T: A + B` | ⚠️ | ✅ V4 | V4 parses and enforces multiple doctrine bounds across generic calls and bound-method tooling, including associated and UFCS lookup; broader generic depth remains. Evidence: `conformance/doctrine_bound_run`, `conformance/multi_bound_missing_one` |

#### §1.12 Borrow Checker — see §4 below

#### §1.13 Module System — see §6 below

#### §1.14 Variants and Aliases

| Contract | Status | Verdict | Notes |
|---|---|---|---|
| `variant Foo { Case1, Case2 { fields } }` sum types | ⚠️ | ✅ V4 | V4 stores route/variant form, ordered cases, payload presence, and payload-field names/types/spans in HIR. TY and editor declaration readers consume stored facts, retaining generic substitution, alias canonicalization, duplicate-name lookup, and malformed/empty-payload recovery. HIR snapshot v12 validates complete owner/case/field hierarchies, counts, canonical identities, and contained ordered spans before atomic restore. Discriminant evaluation and constructor/pattern syntax remain separate boundaries. Native codegen lowers concrete routes without word payloads to `{ tag, payload }` (tag width from `@repr`, else `i32`/`i64`; payload storage from `freak_target`'s C union layout, checked against Clang on four targets by `check_v4_native_shapes`). Sources: [bible §1.14](freak-full-bible.md#L606); [HIR case lowering](src/compiler/v4/crates/freak_hir/src/lib.fk#L4983); [HIR hierarchy validation](src/compiler/v4/crates/freak_hir/src/lib.fk#L5191); [TY payload reader](src/compiler/v4/crates/freak_ty/src/lib.fk#L10392); [route snapshot controls](src/compiler/v4/tests/route_semantic_boundary_smoke.fk#L13). Evidence: `conformance/when_variant_run`, `conformance/variant_generic_run` |
| Pattern matching on variants exhaustive | ⚠️ | ✅ V4 | V4 diagnoses missing and unreachable route/variant arms, including alias-backed scrutinee types. A nested route case pattern covers its outer case only when its own route has that one case, so `Wrap::One { inner: Shape::Empty }` leaves `Wrap::One` uncovered. Evidence: `exhaustiveness/when_route_missing_case`, `exhaustiveness/when_route_duplicate_arm` |
| Explicit route/variant discriminant division | ⚠️ | 📖 V4 | HIR keeps `/` inside an explicit `=` discriminant expression; TY maps stored case spans to token ranges instead of splitting cases again. Comma, semicolon, newline, or body end terminates the expression; slash-separated cases remain supported before `=`. Arithmetic, malformed nonempty expressions, zero-divisor diagnostics, snapshot round trips and same-length edits are covered by `route discriminant division`. Empty-RHS recovery is not expanded by this fix. Native codegen stores the evaluated discriminants as tag constants in the `@repr` width and rejects, by name, values that do not fit it and duplicate values. |
| `alias Matrix = [[num; 4]; 4]` type aliases | ⚠️ | ✅ V4 | V4 normalizes alias target type text and exact spans at the expanded-AST-to-HIR boundary, snapshots those HIR facts, and makes TY consume them without token reconstruction. Alias canonicalization through TY/MIR, cycle diagnostics, and editor/query facts remain covered; production V3 remains narrower. This is the first bounded No Syntax Past HIR family, not a claim that every type form or MIR body is syntax-free, and it does not make aliases nominal types. Evidence: `conformance/alias_run` |
| `impl Doctrine for Alias` rejected as alias nominality violation | ⚠️ | ✅ V4 | Promoted V4 Semantic Core contract: aliases remain compile-time substitutions, so naming an alias cannot create a fresh doctrine impl slot. Use a nominal `shape` / `variant` when distinct doctrine identity is required. The conformance guard expects `v4_ty_validate_alias_nominality`, `alias-nominality-diagnostics=1`, and `alias nominality` markers. Evidence: `types/alias_cannot_receive_doctrine` |
| Direct recursive shapes/variants rejected unless indirection breaks the value cycle | ⚠️ | ✅ V4 | V4 TY now rejects direct, mutual, alias-mediated, deep-alias, generic-wrapper, import-expanded, and recursive-alias owned recursion for shapes and variants, while allowing recursion through builtin `Shared<T>`, `Weak<T>`, `List<T>`, and raw pointers. Locally declared or imported carrier-name shadows are not trusted as indirection, local type names win over imports, phantom generic alias args are not followed after erasure, recursive generic nominal walks are bounded, and owner-name generic shadows diagnose before recursion walking. The conformance guard expects `v4_ty_validate_direct_type_recursion`, `type-recursion-ty-diagnostics=10`, `type-recursion-import-ty-diagnostics=2`, and `Yuuko infinite shape` / `Yuuko infinite variant` smoke markers. Evidence: `types/infinite_shape`, `types/infinite_variant`, `types/recursion_through_pointer` |
| `fixed pilot NAME: T = const_expr` root-level constants | ⚠️ | ✅ V4 | V4 stores declared surface type and exact type/name spans in HIR; TY reads these facts without token reconstruction, including inferred and recovered declarations. HIR v12 snapshots require a complete, validated Const record set before atomic restoration. Initializer inference/evaluation and cycle analysis remain syntax-facing and unchanged. Cycle detection, integer const chains/arithmetic, tuple/list/repeat-fill plus generic shape/route-constructor type inference, const task calls, constructor payload validation, and declared initializer mismatch diagnostics are in V4; full const-eval remains. Sources: [bible §1.14](freak-full-bible.md#L606); [HIR declared Const facts](src/compiler/v4/crates/freak_hir/src/lib.fk#L1357); [HIR Const snapshot validation](src/compiler/v4/crates/freak_hir/src/lib.fk#L1420); [TY declared Const reader](src/compiler/v4/crates/freak_ty/src/lib.fk#L6202); [Const snapshot controls](src/compiler/v4/tests/const_semantic_boundary_smoke.fk#L11). V4 native code reads root constants of any type: a read TY does not fold lowers the constant's own initializer again as a fresh value of its type, and a constant array literal is checked against its declared element type and length where it is declared ([parity blockers example](src/compiler/v4/examples/parity_blockers_native.fk)). Evidence: `conformance/root_constants_run`, `conformance/root_constant_plain_task`, `types/constant_cycle` |

#### §1.15 Literals

| Contract | Status | Verdict | Notes |
|---|---|---|---|
| `[1, 2, 3]` becomes `List<int>` | ✅ | ✅ | V3 LLVM/C checked indexing, mutable indexed assignment, length, capacity, reserve, clear, push, pop, iteration and `List::filled`/`List::new`/`List::with_capacity`; int/num/bool/word/concrete owned shape elements with context-typed empty (`pilot mut xs: List<num> = []`) and owned word/shape pop/clear cleanup. `tests/v3_array_rescue.py`, `tests/v3_array_torture.py`, `tests/v3_list_methods.py`, `tests/v3_array_review_regressions.py`, `tests/v3_array_runtime.py` and `tests/v3_array_benchmarks.py` guard native behavior and million-element scaling. Unannotated empty literals remain List<word>; nested lists, List-valued shape fields, temporary-root indexed writes and container covariance are diagnosed. Evidence: `conformance/list_run`, `conformance/list_out_of_bounds` |
| `[1, 2, 3]: [int; 3]` fixed array | ⚠️ | ✅ V4 | V4 lowers typed fixed-array literals natively for scalar elements, with target layout. Evidence: `conformance/fixed_array_run` |
| `[0; 100]` repeat-fill literal | ⚠️ | ✅ V4 | V4 lowers repeat-fill with literal and integer const arithmetic counts, including root-const inference/diagnostics. Evidence: `conformance/fixed_array_run`, `bounds/array_repeat_negative` |
| Number suffixes: `42u`, `3.14f`, `42t`, `999b` | ⚠️ | 📖 V4 | V4 lex/type layers carry suffixes; broader const-evaluation surface still expands. Evidence: `conformance/literals_run`, `conformance/uint_run`, `conformance/tiny_run` |

---

### §2 ADVANCED TYPE SYSTEM ([freak-full-bible.md:552-739](freak-full-bible.md))

**Section verdict: 📖 entire section tagged V4.** Nothing in §2 is implemented in v0.13.x.

| §2 contract | Status | Verdict |
|---|---|---|
| §2.1 `power<N>` capability type, `power<over9000>`, `@protagonist` auto-grant | ❌ | 📖 V4 |
| §2.2 `prob[lo..hi]` distribution type, `.resolve()`, `.expected()` | ❌ | 📖 V4 |
| §2.2 `prob[0.3] chance { }` runtime probability gate | ❌ | 📖 V4 |
| §2.3 `causality<T>::new`, `.write()`, `.read()`, `declare was` | ❌ | 📖 V4 |
| §2.4 `mood` enum with 11 variants, compound arithmetic, `.done` terminal | ❌ | 📖 V4 |

---

### §3 CONCURRENCY — FULL MODEL ([freak-full-bible.md:740-834](freak-full-bible.md))

**Section verdict: 📖 entire section tagged V4 except the §3.0 `oni` floor (implemented in V3.5) and the `std::thread` reference.** None of the squadron primitives exist.

| §3 contract | Status | Verdict |
|---|---|---|
| §3.1 `xm3 { branch \|\| branch }` racing concurrency | ❌ | 📖 V4 |
| §3.1 `xm3[timeout: 500.milliseconds]` | ❌ | 📖 V4 |
| §3.1 `xm3 { } fallback { }` | ❌ | 📖 V4 |
| §3.2 `sortie[callsign: "name"] { }` structured spawn | ❌ | 📖 V4 |
| §3.2 `debrief mission` join | ❌ | 📖 V4 |
| §3.2 `formation { name: task() } debrief as` | ❌ | 📖 V4 |
| §3.2 `formation first { } debrief as winner` | ❌ | 📖 V4 |
| §3.2 `Comms::open<T>()`, `Comms::buffered<T>(n)` typed channels | ⚠️ | 📖 V4 (note: `std::sync::Channel` exists in CLAUDE.md examples) |
| §3.2 `BriefingRoom<T>::new`, `enter briefing`, `observe briefing` | ❌ | 📖 V4 |
| §3.2 `wingman ActorName { on msg(...) }` actor model | ❌ | 📖 V4 |
| §3.0 `oni` hook: `oni::summon("task", arg)` stackful green tasks, parking `tcp::socket_*` / `time::sleep` | ✅ | V3.5 floor; ✅ Maverick (V4) native (first release after 0.15.2). [Runtime](freakc/runtime/freak_v35_oni.inc), [guide](docs/oni.md), `tests/v3_oni.py` (LLVM/C, O0/O2/O3, `--strict-borrow`, checker diagnostics) in CI on Linux, macOS and Windows. Squadron syntax stays V4. Maverick (V4): all 19 builtins over the same scheduler ([example](src/compiler/v4/examples/oni_native.fk) in `check_v4_native_std`; every V3.5 program again in `tests/v4_oni.py`); native targets only. |
| `std::thread::spawn` (escape hatch) | ⚠️ | 📖 stub status — currently planned in CLAUDE.md table |

---

### §4 BORROW CHECKER — FULL RULES ([freak-full-bible.md:835-986](freak-full-bible.md))

**Section verdict: 📖 split into §4.0 Phase-1 (v0.13.x current) + §4.1+ Full Rules (V4).**

Phase-1 (currently shipped, behind `--strict-borrow`):

| §4 contract | Status | Verdict | Notes |
|---|---|---|---|
| Single-owner ownership rule | ✅ | ✅ | enforced for word, List, Map, Shapes |
| Move on assignment / function call | ✅ | ✅ | "Shirogane. You gave this away." diagnostic confirmed |
| Primitives are Copy | ✅ | ✅ | int/num/bool/tiny/char/float/float32/big copy |
| `pilot` and `pilot mut` mutable; `fixed pilot` / contextual `grounded pilot` immutable | ✅ | ✅ | Strict/default V3 mutation diagnostics preserve the written modifier; ownership and move rules remain. Sources: [bible §1.1](freak-full-bible.md#L113); [bible §4.1](freak-full-bible.md#L1296); [V3 mutable default and mut synonym](src/compiler/v3/parser.fk#L737); [V3 assignment validation](src/compiler/v3/checker.fk#L3151); [V3 indexed mutation diagnostics](src/compiler/v3/checker.fk#L2041); [V3 strict-borrow dispatch](src/compiler/v3/parser.fk#L1219); [strict/default V3 controls](tests/v3_v35_literals.py#L14). |
| Default mode: leak-everything (no BC) | ✅ | ✅ | bible should make this explicit |

V4 (partially implemented unless marked otherwise):

| §4 contract | Status | Verdict |
|---|---|---|
| `lend p: T` immutable borrow parameter | ⚠️ | ✅ V4 — TY/MIR carry the contract; Meiya rejects immutable-lend writes and moves out of borrowed params. Native code passes the caller place's address (`ptr nonnull`, `freak_target` align/dereferenceable) for scalar, shape, tuple, array and route pointees; a shared word lend is the word handle. C ABI lend parameters are fenced by name. Evidence: `conformance/lend_call_run`, `borrowck_lends/lend_param_write`, `borrowck_lends/move_out_of_lend_param` |
| `lend mut p: T` exclusive mutable borrow | ⚠️ | ✅ V4 — TY/MIR carry the contract; mutable lends may write but still cannot be moved/dropped by the callee; explicit `LoanMut` paths reject overlapping live explicit loans and owner-side observations. Native code passes `ptr noalias nonnull` to the caller's place (including word slots), so writes are visible to the caller. Evidence: `conformance/lend_call_run`, `borrowck_lends/aliased_mut_args` |
| `lend value` / `lend mut value` expressions | ⚠️ | ✅ V4 — MIR lowers explicit borrow rvalues and typed field/index projections through loan holders; Meiya permits writes only through `lend mut`, rejects non-Copy moves out through either holder mode, tracks projected mutable writes for liveness, rejects aliased `lend mut` call arguments and owner reads during live mutable loans, and expires sequential call-only lends at the call boundary. Evidence: `conformance/lend_call_run`, `borrowck_lends/write_through_shared_holder`, `borrowck_lends/two_mut_lends` |
| Borrowed returns `-> lend T` / `-> lend mut T` | ⚠️ | ✅ V4 — TY/MIR carry elided and explicit `-> lend 'a T` / `-> lend mut 'a T` shapes. Ordinary-task named returns deterministically select every mode-compatible parameter whose declared lifetime equals or outlives the return lifetime; elided returns select every mode-compatible borrowed parameter. Shared returns accept `lend` and `lend mut`, while mutable returns accept only `lend mut`. MIR owns the deterministic signature-source-to-call-argument candidate mapping, not owner provenance; Meiya resolves concrete caller paths through projections, scalar holders, projected scalar-holder reborrows, statically resolved ordinary calls, reordered args, acyclic CFG joins, and bounded deterministic loop-header/backedge fixed points, then emits `ReturnLoan` / `ReturnLoanMut`. Those paths keep all candidate owners live through the final reachable holder use and survive snapshots/invalidation. Callee-owned escape, immutable-to-mutable upgrades, missing outlives relations, malformed targets, lend-bearing generic substitutions, `'static`, non-ordinary aggregate task boundaries, and unsupported carriers diagnose. Method/dynamic/callback/extern/FFI forwarding calls are explicitly rejected. Closure expressions now carry capture ownership, but closure types cannot yet express borrowed-return contracts. Native code returns the address of the returned loan's place (a shared word loan returns the handle). Evidence: `borrowck_lifetimes/return_lend_of_param_elided`, `borrowck_lifetimes/return_lend_of_local`, `borrowck_lifetimes/returned_loan_blocks_move` |
| Task-local fixed-layout loan storage | ⚠️ | 📖 V4 — tuples, fixed arrays, shapes, and route payloads may store shared or mutable lends in local values. Tuple/array slots use structural keys; shape/route children are normalized to declaration order and keyed by declared field. Projection assignment redefines only that holder: its old loan ends, its new owner is protected, and siblings survive; aggregate moves into projected destinations retain relative child provenance. Projection-aware provenance gives field-sensitive final-use liveness, conservative whole/dynamic-index unions, and `LoanMut` exclusivity; repeated mutable-lend array fill is rejected. Generic-call, owner-generic, and `Shared<T>::new` checks recursively expand nominal shapes/routes such as `Direct<'a>`. Declaration-order children require `freak-mir-snapshot-v7`; v4/v5/v6 are rejected, restore starts fresh borrowck provenance scratch, and `A -> B -> restore A` re-resolves MIR/borrowck/editor IDs. Ordinary-task fixed-layout aggregate parameters and returns now preserve leaf provenance; non-ordinary aggregate task boundaries, dynamic and wrapper containers, aliases, doctrines, callbacks, general lexical inference, runtime ABI/layout, and backend lowering remain open |
| Borrow-vs-move rules | ⚠️ | 📖 V4 — borrowed-parameter move blocking plus first-pass non-lexical explicit-loan rewrite and owned-move conflicts, including call arguments, all-path CFG repair proof for partial moves, statement-order-aware linear moved-local drop suppression, all-exit CFG drop suppression, and conditional `DropIf` markers for mixed moved/initialized exits with loop backedge state preservation, exist; full region inference still expands |
| Lifetime parameters `'a` | ⚠️ | 📖 V4 — lexer/parser/TY preserve named lifetime binders and explicit ordinary-task `'long: 'short` relations on lend parameters/returns. Declared binders are reflexive, direct edges close transitively, cycles produce mutual reachability, and an iterative worklist handles converging/long graphs without recursive stack growth. Semantic/hover/definition facts cover declarations and outlives-bound references; repeated or forward bound references resolve to the declared binder, and distinct spans survive editor snapshots. Spanned diagnostics and full query invalidation/recomputation are covered. `'_` remains elided and cannot be declared or used as a bound; `'static` ordinary-task borrowed contracts remain reserved. Local fixed-layout storage and body-derived provenance/source discovery through reaching definitions are covered by the preceding rows; signature-derived lifetime solving beyond declared ordinary-task relations, general lexical region inference, and lifetime-bearing non-ordinary aggregate task boundaries remain open |
| Inferred lifetimes / elision | ⚠️ | 📖 V4 — direct/local reloan returns and statically resolved calls use deterministic signature-derived source sets. Elided shared returns collect all `lend`/`lend mut` parameters and elided mutable returns collect only `lend mut` parameters; named returns apply the same mode rule plus reflexive/direct/transitive outlives eligibility. Candidate selection deliberately ignores top-level pointee type. Body-derived provenance/source discovery traces eligible candidates through local aliases, aggregate builds and moves, stored and constructor-direct call results, projection rebinding, acyclic joins, and bounded loop fixed points. Stored elided multi-owner results keep every candidate owner live through final reachable holder use; and source edits that change eligible signature sources, aggregate children, or a loop backedge invalidate and recompute TY/MIR/borrowck/diagnostic/editor queries. Lifetime eligibility remains signature-derived from declared ordinary-task contracts; general lexical region inference, non-ordinary aggregate task boundaries, unsupported carriers, and non-ordinary forwarding remain open |
| `Shared<T>` ref-counted | ⚠️ | 📖 V4 — TY/MIR recognize `Shared<T>`, `Shared<T>::new`, `.clone()`, and `.downgrade()` with receiver operands preserved as read-only call arguments. Native code lowers a handle to a pointer at one counted box `{ strong, weak, borrow, T }` (atomic counts, `freak_v4_shared_*` runtime); clone, downgrade and drops follow Meiya's drop plan and the payload drops once (`examples/shared_native.fk`, valgrind clean). Cycles leak by design. A `maybe` or either side of a `result` may hold a handle beside any owned type, and Meiya refuses moves out of guard and view projections. Handles inside other types and generic instances and `Shared<dyn D>` are native (`examples/shared_fields_native.fk`, `shared_views_native.fk`, `shared_dyn_native.fk`, `map_handles_native.fk`); so are `maybe`/`result` payloads in a box (`shared_sums_native.fk`), except those that hold a handle, `dyn` value or loan themselves |
| `Weak<T>` non-owning observer | ⚠️ | 📖 V4 — TY/MIR recognize `Weak<T>` and `.upgrade()` with receiver operands preserved; direct `.borrow()` / `.borrow_mut()` / `.get_mut()` on `Weak<T>` now diagnose before Meiya trusts a view. Natively a `Weak` keeps the box but not the payload, and `upgrade()` answers `nobody` once the last strong handle is gone |
| `.borrow()` / `.borrow_mut()` / `.get_mut()` | ⚠️ | 📖 V4 — Shared methods lower to `lend T`, `result<SharedMut<T>,BorrowError>`, and `maybe<lend mut T>`; escaping actual `SharedMut<T>` guards are rejected without rejecting `result<SharedMut<T>,BorrowError>` error paths. Native code keeps the borrow state in the box header: views and guards are drop-plan locals whose drop ends the read or write, `borrow_mut` answers `err` on a conflict, `.borrow()` while a guard is live panics (`Shared value is already mutably borrowed`, exit 101), and `get_mut` needs one strong handle and no `Weak` (📖 amended in §4.4). `borrow_mut` takes a shared receiver loan, as §4.4's example on an immutable binding shows. Views are read through their fields only |
| `trust me "reason" on my honor as .level { }` honor levels (cadet/pilot/ace/commander/humanity) | ⚠️ | ✅ V4 — MIR validates the known honor ladder, rejects unknown levels, requires a block at any level around calls to extern tasks and C function pointers (bible §16.1; `std`, bootstrap sources and `alternative-3` packages exempt), permits raw-pointer reads at `.cadet+`, requires `.pilot+` for raw-pointer writes, and requires `.ace+` for pointer offset/cast. The §16.4 honor matrix is complete: `alloc`/`free`/`zeroed<T>()` need `.pilot+`; `.read_unaligned()`, `copy_nonoverlapping`, and `lend *ptr` need `.ace+`; `direct_order` needs `.commander+`; each is refused by name outside `trust me` and below its rank. `.humanity` is logged through `freak audit-trust`. `copy_nonoverlapping`, `lend *ptr`, and `direct_order` pass the rank check and are then refused as not yet supported. Evidence: `unsafe/unknown_honor_level`, `unsafe/cadet_may_not_write`, `unsafe/ace_may_offset_and_cast`, `unsafe/humanity_allows_all` |
| `direct_order [arch] { asm }` inline assembly | ❌ | 📖 V4 — MIR parses the block and gates it at `.commander+` (bible §16.4), then refuses it as `native direct_order inline assembly is not yet supported` |

Contract-region checkpoint (**⚠️ V4 partial**): TY permits outer ordinary-task
lend parameters and borrowed returns plus lend-bearing task-local tuples, fixed
arrays, shapes, and route payloads. This is the complete fixed-layout storage
set for the checkpoint.

MIR assigns tuple slots and array indices structural keys and normalizes shape
or route children into declaration order. Meiya keys provenance by that child
projection. A projected use extends only the selected field's loan; whole-value
and non-constant index uses conservatively union possible children. A dynamic-
index assignment overlaps every fixed slot and cannot launder one child's loan.
Mutable children retain `LoanMut` exclusivity, and repeat-filling multiple array
slots from one mutable lend is rejected.

Projection assignments are first-class holder definitions. Rebinding one field
releases only its prior loan, protects the newly stored owner, and preserves
sibling provenance. Aggregate moves into projected destinations retain their
relative child projections under the destination root.

The boundary remains closed for list/map storage, `some(...)`, `ok(...)`, and
`err(...)`; alias targets; doctrines and methods; callbacks and extern/FFI
forwarding; non-ordinary aggregate task parameters and returns; and lend-bearing generic
task-call substitutions. Generic-call, owner-generic, and `Shared<T>::new`
checks recursively expand nominal shapes/routes such as `Direct<'a>`, so these
cases diagnose before provenance can be erased. Direct nominal impl calls and
overloaded operator dispatch on lend-bearing owners fail closed. Recursive
classification depth exhaustion emits its own diagnostic and remains
conservative for ownership queries.

Declaration-order children require `freak-mir-snapshot-v7`; v4/v5/v6 are rejected
rather than reinterpreted. Component restore, 00-Unit restore, and standalone
`workspace/mirSnapshotRestore` each start a fresh provenance scratch generation.
The fixed-aggregate query smoke proves `A -> B -> restore A` and
re-resolves MIR, borrowck, and editor IDs from restored arenas. Fixed-layout
facts otherwise use the existing MIR/borrowck component snapshots and 00-Unit
restore, manifest, diff, and health protocols. Source edits invalidate
all 18 report fields, comprising 15 concrete query families plus
three aggregate totals (`all`/`query`, `core`, and `editor`); subsequent requests
recompute every
concrete family and refresh the totals. No aggregate-only snapshot section or
LSP method is introduced. The same lane changes a loop-carried returned-loan
set from two owners to one without losing semantic, hover, definition, symbol,
or completion facts. Contract-boundary diagnostics retain normalized source
paths and exact `start:end` byte ranges. Dynamic and wrapper containers remain
out of scope. This checkpoint does not claim a runtime aggregate-loan ABI or
production backend lowering.

MIR maps return leaves to reordered call arguments and source projections. Meiya
seeds aggregate parameter provenance, validates every callee return leaf, and
resolves those mappings to concrete caller owner paths. Call aliases preserve
tuple and shape projections, so unrelated siblings may expire. Fixed-array task
boundaries use `[*]` and remain may-alias. Route guards preserve constructor
identity. Direct, nested, and fieldless constructor cases use exact rvalue or
reaching-definition proof; ambiguous control flow remains conservative. A
guard-filtered `known-empty` result is distinct from unresolved `opaque`
provenance. Source-less signatures and callee-owned aggregate escapes diagnose
independently.

Task-local projection behavior remains field-sensitive. Rebinding one field
retires only its prior loan, protects the new owner, and preserves siblings.
Whole/dynamic-index uses union candidates, dynamic writes overlap every slot,
aggregate moves retain relative child paths, repeated mutable-lend array fill is
rejected, and `LoanMut` remains exclusive.

The boundary remains closed for list/map and `some(...)` / `ok(...)` / `err(...)`
storage; aliases; doctrines and methods; callbacks; closures with borrowed
returns; dynamic dispatch; and extern/FFI calls. Concrete generic fixed carriers are
allowed in ordinary task signatures; unresolved generic function-call and
owner-generic method substitutions still recursively expose nominal lends and fail
closed. Classifier exhaustion remains a distinct fail-closed diagnostic.

The upgraded fixed-aggregate query smoke passes a shape through an ordinary
lifetime-bearing task, edits the returned field use, checks all 18 invalidation
fields against the 00-Unit diff, and restores the original MIR, borrowck,
diagnostics, semantic, hover, definition, symbol, and completion facts. Existing
MIR/borrowck snapshots and 00-Unit restore/manifest/diff/health protocols are
unchanged; no aggregate-only LSP method or snapshot section exists.

Declaration-order children still require `freak-mir-snapshot-v7`; v4/v5/v6 are rejected.
Contract diagnostics retain normalized source paths and exact byte spans.
Body-derived provenance/source discovery through reaching definitions is
implemented. The checkpoint does not claim signature-derived lifetime solving
beyond declared ordinary-task relations, general lexical region inference,
`'static`, non-ordinary aggregate forwarding, dynamic/wrapper storage,
index-sensitive array contracts, a runtime aggregate-loan ABI, or production
backend lowering.
Closure-capture checkpoint (**⚠️ V4 partial**): the resilient parser produces
`ClosureExpr`, `ClosureParam`, and `ClosureBody` nodes and recovers malformed
forms with `IncompleteNode`. HIR normalizes default/`copy`/`move`/`mut`; TY
assigns `Callable`, `MutCallable`, or `OneShot`; MIR stores explicit capture
children with lexical-scope-aware local shadowing and member-token filtering.
Only Callable environments are Copy, and Meiya enforces copy legality,
assignment plus resolved mutable receiver contracts, stored-capture loan
liveness, and OneShot consumption. Capture-aware semantic,
hover, definition, completion, LSP, component snapshot restore, and deterministic
17-field invalidation/diff checks are executable. Nested closure discovery,
generic inference, borrowed-return closure contracts, `Send`/`Sync`, and backend
closure layout remain open.

The resource contract is reuse, not a claim of a complete solver. Lifetime
closure runs on high-water queue/visited scratch. Eligible returned-loan formal
parameter ids use a bounded flat ring keyed by immutable `(ty_id, sig_id)`;
ordered payloads avoid per-signature child arrays, known-empty rows remain
observable, eviction rebuilds deterministically, and TY snapshot restore
invalidates matching rows. Meiya bounds its integer-word, canonical-value, and
exact-input caches as rings and proves eviction/rebuild plus hot-entry reuse.
The bootstrap runtime grows its array-handle table dynamically, while general
append-only arena reclamation remains open. Lifetime eligibility remains
signature-derived from declared ordinary-task contracts; body-derived
provenance/source discovery then resolves concrete returned-loan paths through
reaching definitions. Loop provenance uses iterative
dependency discovery, per-memo reverse dependency adjacency lists, deterministic
changed-memo worklists, monotonic owner-set union, and a solved-memo frontier
that limits later top-level queries to newly added roots. Each source/opacity
phase has a `new_memo_count + 1` bound, with revision-based convergence and
fail-closed opacity for unresolved empty
memos, path-growing cycles, or explicit memo/dependency/work/source-fact/path-byte
budget exhaustion. CFG and holder-alias reachability are cycle-safe iterative
worklists, with a 64-diamond stress fixture. A solver smoke drives 256 independent roots
through one valid MIR loan and pins the result to 512 processed work items.
Exact telemetry is keyed per
borrowck result, stable across repeated generations, and preserved by the
v2 borrowck snapshot together with solved `ReturnLoan` facts. Legacy v1 imports
receive default telemetry; truncated v2 telemetry records fail validation.
A byte-length-stable,
backedge-only edit separately proves all-family invalidation, matching
snapshot-diff health, recomputation, editor coherence, and 00-Unit restore
without changing the task signature.
Signature-derived lifetime solving beyond declared ordinary-task relations,
general lexical region inference, `'static` classification, dynamic and wrapper
container storage, lend-bearing aliases/doctrines/callbacks, non-ordinary
aggregate task boundaries, a runtime aggregate-loan ABI, and production backend
completion remain open.

---

### §5 ANIME LAYER — FULL SPECIFICATION ([freak-full-bible.md:987-1250](freak-full-bible.md))

**Section verdict: split — annotations parsed (📖 V4 for enforcement); narrative debt partially tracked (auditors work).**

#### §5.1 Annotations

| Contract | Status | Verdict |
|---|---|---|
| `@protagonist` parsed; auto power<over9000> + mood.protagonist | ⚠️ | 📖 V4 (parsed; no semantic effect) |
| `@nakige` parsed; caller must use `knowing this will hurt,` / `sadly` prefix | ⚠️ | 📖 V4 (no caller enforcement) |
| `@side_character` parsed; death-flag tier monitoring | ⚠️ | 📖 V4 (no flag analysis) |
| `@experiment` parsed; caller must use `for science,` prefix | ⚠️ | 📖 V4 (no caller enforcement, but `audit-science` lists call sites) |
| Call prefixes `knowing this will hurt,` / `sadly` / `for science,` before a call statement | ⚠️ | ✅ V4 | V3.5 does not accept them. V4 runs the call after a prefix at the start of a statement or when arm and names a prefix anywhere else or before a non-call — [src/compiler/v4/examples/call_prefixes_native.fk](src/compiler/v4/examples/call_prefixes_native.fk) in `check_v4_native_call_prefixes`. Evidence: `check_v4_native_call_prefixes` |
| `@classified` redaction with `--clearance=TOP_SECRET` flag | ❌ | 📖 V4 |
| `@rival(other)` mutual power boost | ❌ | 📖 V4 |
| `@fixed_fate` removes probability/error possibility | ❌ | 📖 V4 |
| `@season_finale` (one per codebase max) | ⚠️ | 📖 V4 (no count enforcement) |
| `@deprecated` | ✅ | ✅ |

#### §5.2 Narrative Debt

| Contract | Status | Verdict |
|---|---|---|
| `foreshadow pilot x = val` | ✅ | ✅ | parsed, comment-emitted by the legacy Python `freakc`; V3.5 does not accept it. V4 declares the binding like `pilot` and marks it — [src/compiler/v4/examples/foreshadow_native.fk](src/compiler/v4/examples/foreshadow_native.fk) in `check_v4_native_foreshadow` |
| `payoff x` | ⚠️ | 📖 V4 (strict enforcement) — parsed, NOT enforced as compile error if missing. V4 accepts `payoff x` and `payoff { a, b }` and names a payoff of a binding no foreshadow set up (`check_v4_native_foreshadow`); a missing payoff is the tier 5 pairing row. Evidence: `conformance/foreshadow_payoff_run`, `conformance/payoff_without_foreshadow` |
| `freak foreshadow-audit` reports unpaid | ✅ | ✅ | [freakc/auditor.py:465-530](freakc/auditor.py) — confirmed: "6 paid, 0 unpaid" |

#### §5.3 Routes

| Contract | Status | Verdict |
|---|---|---|
| `route` keyword in lexer | ✅ | ✅ | [freakc/lexer.py:65](freakc/lexer.py) |
| `route TrueRoute, GoodEnd, NormalEnd, BadEnd` declarations | ❌ | 📖 V4 |
| `check route expr { TrueRoute -> ... }` | ⚠️ | 📖 V4 — V4 lowers `check route` over user routes natively, including bare case names, nested payload patterns and `_`. The built-in `-> route` outcomes (`TrueRoute`, `BadEnd`) are not user routes and are rejected (`check route needs route source`). Evidence: `conformance/check_route_run` |
| `only on TrueRoute from result { }` route-locked scope | ⚠️ | ✅ V4. Evidence: `conformance/only_on_run` |

#### §5.4 Anime Operators

| Contract | Status | Verdict | Notes |
|---|---|---|---|
| `PLUS ULTRA emotion` (b * (1+e²)) | ⚠️ | ✅ V4 | V4 lowers `a * (1 + b * b)` at `+` precedence, left to right; `int`/`num` of one type; refuses a call in the right operand, which is read twice (the left one is read once); gate `check_v4_native_anime_operators`. Evidence: `conformance/anime_operators_run`, `check_v4_native_anime_operators` |
| `NAKAMA power` synergy | ⚠️ | ✅ V4 | V4 lowers `a + b + a * b * 0.1` (`int`: `a * b / 10`) at `+` precedence; `int`/`num` of one type; reads each operand twice, so neither operand may be a call. Evidence: `conformance/anime_operators_run`, `check_v4_native_anime_operators` |
| `FINAL FORM` squaring with build-time pause | ⚠️ | 📖 V4 | V4 lowers postfix `x * x` and prints "...FINAL FORM activating. Please stand by." once per module; the 5-second pause is not taken |
| `TSUNDERE` inverter | ⚠️ | ✅ V4 | V4 lowers postfix `not x` for `bool` and `-x` for `int`/`num`; `examples/anime_operators_native.fk`. Evidence: `conformance/anime_operators_run`, `check_v4_native_anime_operators` |

#### §5.5 deus_ex_machina

| Contract | Status | Verdict |
|---|---|---|
| `deus_ex_machina "monologue ≥20 words" { body }` | ✅ | ✅ | 20-word check enforced; [freakc/parser.py:1011-1022](freakc/parser.py) |
| Suspends all safety checks within block | ⚠️ | 📖 V4 | currently a comment; checks not actually suspended |
| Logged in `freak audit-miracles` | ✅ | ✅ | confirmed: 1 deus_ex_machina found |
| >3 = warning, >10 = error | ❌ | 📖 V4 |

#### §5.6 Training Arc — see §1.7 above

#### §5.7 Isekai and Eventually

| Contract | Status | Verdict |
|---|---|---|
| `isekai { } bringing back { vars }` parsed | ✅ | ✅ | [freakc/parser.py:1024-1041](freakc/parser.py) |
| Isekai exports strictly enforced | ⚠️ | ✅ V4 | V3.5 does not accept `isekai`. V4 hides every enclosing local inside the body (named), moves each brought-back name into a new enclosing local, and names an undeclared, duplicated or already-existing export and a give back, break or continue that would leave the body — [src/compiler/v4/examples/isekai_native.fk](src/compiler/v4/examples/isekai_native.fk) in `check_v4_native_isekai`. Evidence: `conformance/isekai_run`, `check_v4_native_isekai` |
| `eventually { }` parsed | ✅ | ✅ | [freakc/parser.py:1043-1049](freakc/parser.py) |
| `eventually` deferred execution on scope exit (block end, `give back`, `break`, `continue`) | ✅ | ✅ | V3.5 since 0.16.1, C and LLVM — [tests/v3_eventually.py](tests/v3_eventually.py). V4 lowers the same order natively — [src/compiler/v4/examples/eventually_native.fk](src/compiler/v4/examples/eventually_native.fk) in `check_v4_native_eventually`. The legacy Python `freakc` still runs it inline (`tests/suite/test_eventually.fk`) |
| `eventually` runs on panic / `process::exit` | ❌ | 📖 V4 |
| Multiple eventually blocks in LIFO order | ✅ | ✅ | V3.5 since 0.16.1 — [tests/v3_eventually.py](tests/v3_eventually.py); V4 — `check_v4_native_eventually` |
| `eventually if cond { }` conditional cleanup | ⚠️ | ✅ V4 | V4 runs the `if` (with its `else`) at scope exit like any eventually body — `check_v4_native_eventually`; V3.5 parses it with inline-only semantics. Evidence: `conformance/eventually_run`, `check_v4_native_eventually` |

---

### §6 MODULE SYSTEM AND HANGAR ([freak-full-bible.md:1251-1313](freak-full-bible.md))

| Contract | Status | Verdict | Notes |
|---|---|---|---|
| `launch` makes item public | ✅ | ✅ | parsed and respected. V3.5 rejects `launch`; Maverick (V4) parses it and only launched items can be imported across files ([examples/modules_native/](src/compiler/v4/examples/modules_native/main.fk), `check_v4_native_modules`) |
| `launch(package)` package-private visibility | ⚠️ | 📖 V4 | V4 parses `launch(package)` and `launch(universe)`; package-private tasks are importable inside their own Hangar package and get internal linkage; a dependent package that selects one through `[exports]` is refused (`check_v4_native_packages`) |
| Module-private (no launch) default | ⚠️ | 📖 V4 | V4 multi-file builds refuse imports of unlaunched items and names of another module's items without a `use`; items have module scopes (names repeat across modules, `check_v4_native_module_scopes`, `check_v4_native_module_names`) ([tests/v4_safety/cases/modules](tests/v4_safety/cases/modules)) |
| `use module::{names}` | ✅ | ✅ | V4 loads the module file through its module graph |
| `use module::*` glob import | ✅ | ✅ | V4 multi-file builds (glob of a module file); V3.5 has none |
| Module import cycles allowed for declarations (§17.4) | ⚠️ | 📖 V4 | V4 allows them; V3.5's package binder rejects them |
| `hangar.toml` schema (project, dependencies, build mode) | ✅ | ✅ | [src/cli/toml.fk](src/cli/toml.fk) |
| `hangar init` | ✅ | ✅ | [src/cli/hangar.fk](src/cli/hangar.fk) |
| `hangar add`, `hangar remove`, `hangar install` | ✅ legacy; ⚠️ graph-v2 | ✅ legacy; 📖 graph adapter | Legacy commands refuse graph-v2, unknown, malformed or unreadable locks before effects. The graph-aware public adapter remains pending. Sources: [entry admission](src/cli/hangar.fk#L24); [bounded legacy reader](src/cli/lockfile.fk#L242); [native preservation controls](tests/v3_v35_hangar_lock_preservation.py#L1). |
| `hangar search [q]` | ✅ | ✅ | searches the registry (hangar.freaklang.dev unless `HANGAR_REGISTRY` names another) ([src/cli/hangar.fk](src/cli/hangar.fk)) |
| `hangar version` (semver bump) | ✅ | ✅ | |
| `hangar install freak` (download compiler) | ✅ | ✅ | |

---

### §7 STD LIBRARY — COMPLETE REFERENCE ([freak-full-bible.md:1314-1668](freak-full-bible.md))

| Module | Status | Verdict | Notes |
|---|---|---|---|
| Prelude (`say`, `panic`, basic types) | ✅ | ✅ | |
| String methods (`length`, `trim`, `replace`, `substring`, etc.) | ⚠️ | V3 campaign | V3 word methods cover `length`/`checksum`/`trim`/`to_upper`/`to_lower`/`replace`/`char_at`/`substring`/`contains`/`starts_with`/`ends_with`/`repeated`/`split` plus snapshot helpers ([std/string.fk](std/string.fk)). `split(sep)` returns `List<word>`, keeps empty pieces, and treats an empty separator as no split, with C/LLVM parity, ASan/ownership-audit runs and receiver-replacement regressions in [tests/v3_list_equality_word_sharing.py](tests/v3_list_equality_word_sharing.py); `.bytes`/`.slice`/`.trim_start`/`.trim_end`/`.chars()` remain unimplemented. V4 natively lowers `split`, `checksum`, `trim`, `replace`, `repeated`, `to_num() -> maybe<num>` and byte-wise `<`/`<=`/`>`/`>=` between words with V3.5's results (`examples/std_text_native.fk`, `examples/v35_methods_native.fk`, `examples/word_to_num_native.fk`, `tests/v4_safety/cases/types/word_*`). Evidence: `conformance/word_methods_run`, `check_v4_native_v35_methods` |
| V3 `word.repeated` and `word_builder::*` | ✅ | V3 campaign | Native C/LLVM exact construction, checked size, explicit builder consumption and deterministic ownership/work tests in `tests/v3_word_foundation.py`; Python owned-return emission rejected. `word += word` appends through the checked ownership contract with C/LLVM parity (`tests/v3_conversions.py`); this does not establish every common-operation optimization. |
| V3 runtime-owned Word byte lengths | ✅ | V3 campaign | Existing LLVM ownership registry preserves explicit lengths, including dynamic NULs, through tested constructors/transforms/I/O and socket/environment validation. `tests/v3_word_length_parity.py` covers C/LLVM parity and ownership. Unknown foreign pointers remain C strings; ByteBuffer text and builder character restrictions are unchanged. Requires runtime API 3 and std API 1, not a layout ABI revision. |
| V3 checked word parsing (`parse_int`/`parse_num` + `parse_status`) | ✅ | V3 campaign | Strict full-input word methods with a sticky status channel (`0` ok, `1` invalid, `2` out of range) mirroring ByteBuffer `status()`/`clear_status()`; first failure wins until `parse_clear_status()`. `tests/v3_checked_parsing.py` covers malformed, boundary min-max, junk-suffix, and overflow cases with C/LLVM parity, owned-receiver cleanup, checker negatives, and Python bootstrap `format_num` ownership fixtures. Legacy `to_int`/`to_num`/`parse_num` stay lenient and never touch the channel. |
| `std::math` (`sqrt`, `pow`, `sin`, `cos`, `tan`, `floor`, `ceil`) | ⚠️ | V3 campaign | Only these 7 `math::` names are wired in the checker/runtime; `abs`/`min`/`max`/`clamp`/`log`/`exp`/`gcd`/`lcm`/inverse-trig/degree helpers remain planned. V4 lowers the same 7 names natively (num to num, libm) and builds std/math.fk's `std_*` helpers through `use std::math` (`examples/std_math_native.fk`) |
| `std::math3d` | ✅ | ✅ | [std/math3d.fk](std/math3d.fk). V4 builds it through `use std::math3d` with V3.5's exact output, over native `math::sqrt`/`pow`/`sin`/`cos`/`tan`/`floor`/`ceil` (`examples/std_math3d_native.fk`, `check_v4_native_std`) |
| Numeric methods (`int::checked_add`, etc.) | ⚠️ | 📖 V4 | partial; many overflow-safe variants missing. Evidence: `conformance/number_methods_run` |
| `List<T>` / `Map<K,V>` / `Set<T>` operations | ⚠️ | 📖 V4 | V3 List covers literals, `List::filled`/`List::new`/`List::with_capacity`, checked indexing, mutable indexed assignment, `length`/`capacity`/`reserve`/`clear`/`push`/`pop`, iteration, and owned word/shape cleanup (`tests/v3_list_methods.py` C/LLVM parity). Element-wise `==`/`!=`, `contains` and `join` work on lists of `int`/`num`/`bool`/`word` (rejected for shape elements) with C/LLVM parity in [tests/v3_list_equality_word_sharing.py](tests/v3_list_equality_word_sharing.py); Map is Python-bootstrap-only in V3 (literal + handle-based emission, no V3 surface). V4 Maverick tier 3 lowers `Map<K,V>` and `Set<T>` natively: literals, `Map::new`/`Set::new`, `m[k]` (missing key panics), `m[k] = v` as `set`, `get` -> `maybe<V>`, `remove` -> `bool`, `length`, `add`/`contains`, word and integer-like keys, Meiya loans and drops (`examples/maps_native.fk`, bible §7.4 collection rules); `keys`/`values`/`pairs`/`merge`/`get_or`/`Map::from`, set algebra and map iteration remain V4. V4's `List` also has `List::new`/`with_capacity`/`filled`, `clear`, `capacity`, `reserve`, `contains` and `join` (`check_v4_native_v35_methods`); list `==` is refused by name. Lists of `maybe`/`result` values lower natively too (element reads move, `for each` items copy, bible §7.4 collection rules; `examples/lists_sums_native.fk`). Evidence: `conformance/list_run`, `conformance/maps_sets_run`, `conformance/listed_api_check` |
| Shape-list `min_by` and `max_by` | ✅ | ✅ | V3.5 only. Plain string literals select a direct `int` or `num` field at compile time. Each method retains the first winning shape in one pass, skips NaNs when an ordered key exists, returns the first element for all-NaN keys, and panics on an empty list. The V4 selector API is open. [Regression coverage](tests/v3_list_extrema.py) checks C, LLVM text and IRBuilder. |
| `Lineup<T>` FIFO queue | ❌ | 📖 V4 | not in stdlib |
| `.filter` / `.collect` lazy iterators | ❌ | 📖 V4 | List has eager methods only |
| `ask(prompt)` stdin | ✅ | ✅ | runtime |
| `say_err(msg)` stderr | ❌ | 📖 V4 | not in runtime |
| `fs::read`, `fs::write`, `fs::append`, `fs::exists`, `fs::delete` | ✅ | ✅ | C/LLVM runtimes; V3 `fs::delete` is file-only and returns checked success/already-absent status. V4 lowers `fs::write`/`append`/`exists`/`delete` over the same runtime calls (`examples/std_system_native.fk`); its `fs::read` gives back `result<word, word>` |
| `TcpSocket::connect` async | ❌ | 📖 V4 | no promise type |
| V3 managed `tcp::socket_*` | ⚠️ | V3 campaign | Synchronous binary socket floor with status/options and explicit close; Windows C/LLVM TCP and HTTP fixtures pass, including exclusive bind and bounded idle/trickle headers. Linux and clean Hangar graph acceptance remain pending. |
| `time::sleep`, duration literals | ⚠️ | 📖 V4 | sleep works; literals like `500.milliseconds` not parsed |
| `std::time` (`DateTime`, `Duration`, `TimeZone`, `Instant`, `Stopwatch`, `PeriodicTimer`) | ✅ | ✅ | [std/time.fk](std/time.fk), pure FREAK over the scalar clocks: IANA zones with history since 1970, C# format patterns, ISO 8601 and pattern parsing, calendar and elapsed arithmetic, cursed values instead of panics. [tests/v35_std_time.fk](tests/v35_std_time.fk) runs on V3.5 C and LLVM ([tests/v3_std_time.py](tests/v3_std_time.py)) and on V4 (`check_v4_native_std_time`); its expected values come from .NET 8 and Python's zoneinfo. `time::now()`, `time::unix()` and `time::sleep(duration)` spellings remain V4. |
| V3 scalar time/PID/environment | ⚠️ | V3 campaign | Separate epoch milliseconds and monotonic nanoseconds; PID and owned UTF-8 environment snapshots/mutation. C/LLVM probes cover clock edges, lock behavior and concurrent C ownership audit. Python owned `env`/`env_var` results reject; structured process/fs/random campaign work and Linux execution remain pending. |
| `random::rand`, `random::seed` | ⚠️ | 📖 V4 | runtime present, FREAK API unclear |
| `std::crypto` hashing floor | ⚠️ | V3.5 floor | [std/crypto.fk](std/crypto.fk): `crypto_sha256`, `crypto_hmac_sha256`, `crypto_pbkdf2_sha256` over ByteBuffers (runtime `freak_crypto_*`, FIPS 180-4 / RFC 2104 / RFC 8018). Vectors (FIPS, RFC 4231, RFC 7914) in [tests/suite/12_crypto.fk](tests/suite/12_crypto.fk). Ciphers, signatures, constant-time compare remain V4. |
| `random::secure()` (OS entropy) | ⚠️ | V3.5 scalar floor | [std/random.fk](std/random.fk): `random_secure_int`, `random_secure_bits63`, `random_secure_below` (no modulo bias), `random_secure_range`, `random_secure_hex` over `freak_os_random_u64` (BCryptGenRandom / arc4random_buf / getrandom or /dev/urandom, no weak fallback). C/LLVM coverage in [tests/suite/11_secure_random.fk](tests/suite/11_secure_random.fk). The `SecureRng` shape, seeded `Rng`, `rand()` and `pick()` remain V4. |
| `std::tls` (TLS 1.2/1.3) | ⚠️ | V3.5 floor | [std/tls.fk](std/tls.fk): client and server sessions on std TCP sockets over vendored mbedTLS 3.6.8 LTS ([freakc/runtime/third_party/mbedtls](freakc/runtime/third_party/mbedtls), amalgamated by [tools/mbedtls_amalgamate.py](tools/mbedtls_amalgamate.py)); linked only when `use std::tls` is present. Verify modes, system/PEM roots, ALPN, SNI, X25519 via upstream's Everest (HACL*) Curve25519, in-process ticket resumption (TLS 1.2; TLS 1.3 PSK-with-ECDHE only), non-blocking WANT_READ/WANT_WRITE, peer certificate. Loopback coverage in [tests/suite/13_tls.fk](tests/suite/13_tls.fk). Cross-process session resumption, client certificates and OCSP remain V4. |
| `process::run`, `process::exit` | ⚠️ | Partial | Exit is implemented (V4 too, with `time::now_ms`/`monotonic_ns`/`sleep`, `process::pid`/`platform_name`/`env`: `examples/std_system_native.fk`); legacy process helpers do not prove structured argv/capture/stdin/cwd/environment support. Native structured process campaign acceptance remains pending. Evidence: `conformance/system_modules_run` |
| `process::exec_capture` | ✅ | ✅ | runtime |
| `thread::spawn`, `Atomic<T>` | ❌ | 📖 V4 | std::thread Planned per CLAUDE.md |
| `std::anime` (mood/power/etc.) | ❌ | 📖 V4 | depends on §2 types |
| `std::narrative` (death flags, foreshadow logs) | ❌ | 📖 V4 | depends on §5 enforcement |
| `std::test` | ⚠️ | 📖 V4 framework | Ordinary assertion helpers ship with current V3.5 native project tests; V4 builds them through `use std::test` (`examples/std_test_native.fk`). `test "name" { expect ... to be ... }` blocks remain planned; the Python regression harness is a separate developer tool. |
| `Shared::new`, `Weak::upgrade` | ⚠️ | 📖 V4 | `Shared<T>::new` and `Weak::upgrade` lower natively (§4.4 counted box); `Shared::new` without type arguments infers `T` from its destination or its argument |
| `size_of<T>()`, `align_of<T>()`, `null<T>()`, `zeroed<T>()`, `alloc`, `free` | ⚠️ | 📖 V4 | V4 lowers them natively for fixed-layout types that own nothing (scalars, raw pointers, tuples, fixed arrays, nongeneric shapes); sizes and alignments fold per target from LLVM `getelementptr` constants, `alloc` is zeroed `calloc` memory behind a range check, and other types are refused by name ([raw_alloc_native.fk](src/compiler/v4/examples/raw_alloc_native.fk)). C width aliases in type arguments are fenced by name, array lengths there must be non-negative constants, packed `@layout(C, packed=N)` shapes (direct or nested) are refused by name because native records ignore packing, and layout queries in constant contexts (root `fixed pilot`, array lengths, repeat counts) fold in TY when every registered target agrees and are refused by name when the value differs between targets ([layout_consts_native.fk](src/compiler/v4/examples/layout_consts_native.fk)). `copy_nonoverlapping` and `ZeroValid` still expand |
| `std::ffi` C boundary types | ⚠️ | 📖 V4 | V4 normalizes core scalar aliases (`c_int`, `c_size`, `c_double`, `wchar`, etc.) through TY/codegen. Direct extern declarations lower the C integer aliases (plus `c_short`/`c_ushort`) at the target's C width with extension attributes and checked narrowing; other positions, `wchar` and the broader std::ffi surface still expand |
| `std::http` (HTTP/1.1 client) | ✅ | ✅ | [std/http.fk](std/http.fk) |
| `std::http_server` (HTTP/1 event-loop transport) | ✅ | V3.5 bounded floor; ✅ Maverick (V4) native | [Bible §7](freak-full-bible.md#L1849), [public wrappers](std/http_server.fk#L36), [owned parser](freakc/runtime/freak_v35_http.inc#L830) and [response framing](freakc/runtime/freak_v35_http.inc#L1127); [deployment profile](docs/v35-http-floor.md). One event loop per worker process (epoll/kqueue/WSAPoll), keep-alive and pipelining, connection cap, optional worker processes with respawn; strict framing, binary bodies, owned request tickets and application-owned routing. C/LLVM O0/O2/O3 Linux checks (including keep-alive, stalled clients and workers) pass; native platform and exact archive CI remain required. Maverick (V4): every V3.5 `http_server::` builtin (40) is a closed MIR intrinsic over the same runtime calls ([example](src/compiler/v4/examples/std_http_server_native.fk): loopback server and client, keep-alive, query, headers, chunked trailer, `send_bytes`, malformed request, counters; exact V3.5 output in `check_v4_native_std`). On V4, header and path words replace bytes that are not UTF-8 with U+FFFD (`request_header_value_bytes` / `request_body` keep raw bytes); `next_request` parks inside an oni (`tests/v4_oni.py`); fenced on wasm32. |
| `std::json` | ✅ | ✅ | [std/json.fk](std/json.fk) |
| `std::json_document` (handle-based JSON documents) | ✅ | ✅ | [std/json_document.fk](std/json_document.fk). Maverick (V4): every V3.5 `json_document::` builtin (31) is a closed MIR intrinsic over the same runtime calls; [example](src/compiler/v4/examples/std_json_document_native.fk) uses each one with exact V3.5 output in `check_v4_native_std`; fenced on wasm32. |
| `std::bytes` ByteBuffer | ⚠️ | V3 campaign | Native managed handles, explicit release/status, checked growth/cursor/copy, signed 64-bit LE/BE and validated NUL-free UTF-8 conversion have C/LLVM regression coverage. Full unsigned widths, list conversion and borrowed views are not complete; the legacy by-value C struct is not the native managed contract. |
| `std::ui` (window, indexed events, raw drawing) | ⚠️ | 📖 V3 boundary | Frozen V3 executes the low-level Win32/GDI floor only through LLVM on Windows. `Window.poll`/owned event lists, POSIX native UI, executable C UI shapes, and COCKPIT widgets/themes are not shipped V3 surfaces; COCKPIT remains a Maverick source preview. Maverick (V4): every `ui::` builtin (30) is a closed MIR intrinsic over the same runtime calls; [example](src/compiler/v4/examples/std_ui_native.fk) and the COCKPIT package's tests and examples give V3.5's output in `check_v4_native_ui`; a target without a backend stops in the linker, as V3.5's does. |
| `std::version` (semver) | ✅ | ✅ | [std/version.fk](std/version.fk). V4 builds it through `use std::version` with V3.5's exact output (`examples/std_text_native.fk`, `check_v4_native_std`) |
| `std::algorithm` | ✅ | ✅ | [std/algorithm.fk](std/algorithm.fk). V4 builds it through `use std::algorithm` with V3.5's exact output (`examples/std_algorithm_native.fk`, `check_v4_native_std`) over V3.5's word-array handles (builtins in strict V4 files too), `word_builder::*`, `List.reserve` and the bare `extern task freak_word_compare` bridge |
| `std::convert` | ✅ | ✅ | [std/convert.fk](std/convert.fk). V4 builds it through `use std::convert` with V3.5's exact output (`examples/std_text_native.fk`, `check_v4_native_std`) |
| `std::zip` | ✅ | ✅ | [std/zip.fk](std/zip.fk) |

---

### §8 LEXER ([freak-full-bible.md:1669-1740](freak-full-bible.md))

| Contract | Status | Verdict |
|---|---|---|
| All core keywords lexed | ✅ | ✅ |
| Multi-word keywords (`give back`, `for each`, `training arc`, `trust me`, `for science`, `repeat until`, etc.) | ✅ | ✅ |
| Keyword casing and canonical token values | ⚠️ | 📖 V4 — the currently implemented V4 vocabulary requires exact lowercase ordinary keywords without claiming shipping-V3 parity or pre-reserving destination-only words; a table-driven smoke covers `task` acceptance, `Task`/`TASK` recovery, `Pilot`/`Some`/`SOME` identifier preservation, adjacent identifiers, snapshot values, and uppercase-only `NAKAMA`/`TSUNDERE` cases. Evidence: `conformance/keyword_casing`, `conformance/identifier_casing_run` |
| Multi-word operators (`PLUS ULTRA`, `FINAL FORM`, `NAKAMA`, `TSUNDERE`) | ⚠️ | ✅ V4 — V4 lexes each word separately and MIR Build joins the uppercase pairs on one line; mixed-case phrase matching is not done. Evidence: `conformance/anime_operators_run` |
| `--` line comment | ✅ | ✅ |
| `done` block delimiter | ⚠️ | ✅ V4 | V4 lexes a line-start `done` as `}` and opens brace-less header blocks; V3.5 does not (`check_v4_native_done_blocks`). Evidence: `check_v4_native_done_blocks` |
| `\|\|` xm3 branch separator | ❌ | 📖 V4 (lexer treats as logical OR; xm3 not parsed) |
| `@identifier` annotation | ✅ | ✅ |
| `'identifier` lifetime | ⚠️ | 📖 V4 — tokenized and preserved through ordinary-task binders, outlives-bound references, and TY/editor/query contracts; broader region grammar and solving remain |
| `prob[lo..hi]` lex form | ❌ | 📖 V4 |
| V3 generated/native symbol hygiene | ✅ | ✅ — user tasks are mangled away from runtime exports; `__freak_` extern names and task declarations that conflict with compiler builtins fail before C/LLVM emission |
| Number suffixes `42u`, `3.14f`, `42t`, `999b` | ⚠️ | 📖 V4 — lexer/TY/value normalization smokes exist; production backend semantics still expand |

---

### §9 PARSER ([freak-full-bible.md:1741-1943](freak-full-bible.md))

| Contract | Status | Verdict |
|---|---|---|
| Tolerant parsing — `ErrorNode` for invalid tokens | ⚠️ | 📖 V4 — Python parser bails; V3 parser has limited recovery |
| `IncompleteNode` for missing trailing syntax | ❌ | 📖 V4 |
| Recovery boundaries (newline, `}`, `done`, `,`, etc.) | ⚠️ | 📖 V4 |
| Codegen forbidden if ErrorNode reachable | ⚠️ | 📖 V4 — current behavior is to abort on any parse error |
| AST node has `node_id`, `span`, `kind`, `annotations`, `visibility`, `parent` | ⚠️ | 📖 V4 — partial |

Critical Phase-A finding: Python parser fails on **30+ files** including V3 self-hosting source, std/algorithm, math3d, several tests. V1 (Python) and V3 (self-hosting) parsers accept different language subsets. **Verdict: 📖 — bible should explicitly note this divergence.**

---

### §10 TYPE CHECKER — FULL RULES ([freak-full-bible.md:1944-1987](freak-full-bible.md))

| Contract | Status | Verdict |
|---|---|---|
| `power<N>` arithmetic verified | ❌ | 📖 V4 |
| `prob[lo..hi]` range tracking | ❌ | 📖 V4 |
| `causality<T>` write-broadcast tracking | ❌ | 📖 V4 |
| Mood compound arithmetic verification | ❌ | 📖 V4 |
| Route exhaustiveness | ⚠️ | ✅ V4. Evidence: `exhaustiveness/when_route_missing_case`, `exhaustiveness/check_route_missing_case` |
| Foreshadow/payoff pairing (compile-time error if unpaid) | ❌ | 📖 V4 |
| `deus_ex_machina` monologue ≥20 words | ✅ | ✅ |
| Exactly one `@season_finale` per codebase | ❌ | 📖 V4 |
| `@nakige` caller-prefix enforcement | ❌ | 📖 V4 |
| `@experiment` `for science,` prefix enforcement | ❌ | 📖 V4 |
| `@classified` redaction in output | ❌ | 📖 V4 |
| Isekai export validation | ⚠️ | ✅ V4. Evidence: `conformance/isekai_run`, `conformance/isekai_sees_outer_local`, `check_v4_native_isekai` |
| Variant exhaustiveness | ⚠️ | ✅ V4. Evidence: `exhaustiveness/when_route_missing_case`, `conformance/when_variant_run` |
| Type alias expansion | ⚠️ | ✅ V4. Evidence: `conformance/alias_run`, `types/alias_cycle` |
| Alias nominality for doctrine impl targets | ⚠️ | ✅ V4 — V4 TY must reject `impl Doctrine for Alias` instead of giving aliases a fresh nominal identity; broader alias completeness remains tracked by the alias expansion row. Evidence: `types/alias_cannot_receive_doctrine` |
| Root-level `fixed pilot` cycle detection | ✅ | ✅ |
| Fixed array length compile-time constants | ⚠️ | ✅ V4 — literal + integer root-const arithmetic works; broader const-eval remains. Evidence: `conformance/fixed_array_runtime_length`, `conformance/root_constants_run`, `types/const_array_length_mismatch` |
| `dyn` object-safety rules | ⚠️ | ✅ V4 — V4 TY/MIR now diagnose unknown dyn doctrines plus first-pass object-safety failures (`Self` in dispatched signatures and no-receiver methods), and validates concrete/generic coercion into dyn slots. Evidence: `conformance/dyn_unsafe_doctrine`, `conformance/dyn_unknown_doctrine` |
| FFI safety (FFI-safe types only in extern) | ⚠️ | 📖 V4 | V4 now rejects bare `word` / `int` extern boundaries, raw pointers to non-FFI pointees like `*const word` / `*const PlainShape`, and non-FFI-safe `@layout(...)` fields; fieldless `@repr(...)` routes/variants are accepted as FFI-safe boundary types; extern variadics now validate final-slot/ABI contracts plus scalar vararg promotion for `tiny`/`bool`/`char`/`float32`, extern callback values now invoke through MIR/LLVM, and plain task values now diagnose explicitly when they try to cross into foreign callback slots, while trust-me wrappers and panic-boundary callback rules still expand |
| Layout annotations validation | ❌ | 📖 V4 |
| Visibility rules enforcement | ⚠️ | 📖 V4 |

---

### §11 CODE GENERATION ([freak-full-bible.md:1988-2011](freak-full-bible.md))

| Contract | Status | Verdict |
|---|---|---|
| V3.5 LLVM backend builds through LLVM's IRBuilder (0.16.0) | ✅ | 🛠 Release `freak` links LLVM 22.1.8; `tests/v3_irbuilder_differential.py` (CI lane "V3.5 IRBuilder differential") requires identical behavior to `--llvm-text` over the corpus and zero bridge errors (programs whose text build fails or whose text binary times out are skipped; wall-clock/network programs are built both ways but not run; the gate fails if no program was compared at run time) |
| `power<N>` erased at runtime | N/A | 📖 V4 |
| `mood` compiles to uint8_t | ❌ | 📖 V4 |
| Variants → tag + payload | ⚠️ | 📖 V4 — V4 native codegen lowers concrete routes/variants without word payloads to `{ tag, [n x iA] }`, the payload sized and aligned as a C union of the case structs (`; freak.layout` / `; freak.payload` notes, Clang oracle on four targets). Generic routes, word payloads and the C ABI of `@repr` routes still expand |
| `dyn` → fat pointer + vtable | ⚠️ | ✅ V4 — V4 native code emits the `{ data, vtable }` fat pointer and the §1.6 vtable for `lend dyn D` loans and owned boxed `dyn D` values (`examples/dyn_native.fk`, `examples/dyn_owned_native.fk`); dyn values in carriers, map values, `for each`, task values, closures and `Shared<dyn D>` are native too (`examples/dyn_task_values_native.fk` and its neighbours). Evidence: `check_v4_native_dyn` |
| `Shared<T>` ref-count header | ⚠️ | 📖 V4 — V4 native codegen lowers one counted box `{ i64 strong, i64 weak, i64 borrow, T }` per payload type with a `; freak.layout` note the Clang oracle checks on four targets. Handles inside other types and generic instances and `Shared<dyn D>` use the same box; `maybe`/`result` payloads still expand |
| Extern calls emit target ABI | ⚠️ | 📖 V4 |
| `deus_ex_machina` → pragma optimize | ❌ | 📖 V4 (currently plain block) |
| `isekai` → fresh stack frame | ⚠️ | 📖 V4 |
| `@classified` → debug-symbol stripping | ❌ | 📖 V4 |

---

### §12 BUILD MODES ([freak-full-bible.md:2012-2025](freak-full-bible.md))

| Build mode | Status | Verdict |
|---|---|---|
| `slice_of_life` | ❌ | 📖 V4 |
| `mecha` | ❌ | 📖 V4 |
| `shonen_jump` | ❌ | 📖 V4 |
| `final_form` (with build-time pause) | ❌ | 📖 V4 |
| `alternative` | ❌ | 📖 V4 |

Currently only `--opt=0/1/2/3` (LLVM opt levels) and `--c`/`--llvm` backend selection.

---

### §13 COMPILER CLI ([freak-full-bible.md:2026-2051](freak-full-bible.md))

| Subcommand | Status | Verdict | Notes |
|---|---|---|---|
| `freak run file.fk` | ✅ | ✅ | Sidecar covers source, loaded stdlib, resolved compiler/toolchain identity, backend flags, runtime inputs, and output artifact; proof is revalidated immediately before launch. Same-output concurrent writers are not serialized. |
| `freak build file.fk` | ✅ | ✅ | Native Windows builds consume a complete packaged COFF runtime bundle through the selected Clang driver; POSIX, cross-target, and incomplete-bundle builds compile runtime sources. |
| `freak check file.fk` | ✅ | ✅ | |
| `freak transpile file.fk` | ✅ | ✅ | |
| `freak doctor [--fix|--json]` | ✅ | ✅ | Complete runtime/UI and 11-module stdlib inventory, standard-header + native link/run Clang validation, optional dependency bootstrap, full FREAK compile-link-execute probe, exact passive JSON missing-file report, and nonzero required-failure status. |
| `freak upgrade` | ✅ | ✅ | Tagged staged installer preserves the public command; POSIX tracks/reconciles recoverable rollback state, while Windows retains durable pending state and hash-verifies the deferred two-binary transaction after the invoking installer exits. Immutable v0.14.0 POSIX clients need a binary hop plus a second upgrade; immutable Windows clients bootstrap through `install.ps1`. |
| `freak test` | ✅ | ✅ | Installed native project runner for ordinary programs declared in `[tests]`, with existing `std::test` assertions; richer test blocks remain V4 work. The Python regression harness is a separate developer tool. |
| `freak doc file.fk` | ✅ | ✅ | Runs the bundled V4 `freak-doc` (bible §13.1): `---`/`--!` doc comments, intra-doc links, HTML + `doc.json`. Contracts: `tests/v4_doc.py`. Doc tests not run yet. |
| `freak vibe file.fk` | ❌ | 📖 V4 (or remove) |
| `freak audit-science` | ⚠️ | 📖 V4 port | the native CLI dispatches it ([src/cli/main.fk](src/cli/main.fk)) to `python -m freakc` ([src/cli/audit.fk](src/cli/audit.fk)), so it needs Python and a source checkout |
| `freak audit-trust` | ⚠️ | 📖 V4 port | same |
| `freak audit-miracles` | ⚠️ | 📖 V4 port | same |
| `freak foreshadow-audit` | ⚠️ | 📖 V4 port | same |
| `freak audit-conformance` | ⚠️ | 📖 V4 port | same |
| `--voice=[character]` flag | ❌ | 📖 V4 | error voices not implemented |
| `--clearance=TOP_SECRET` flag | ❌ | 📖 V4 | depends on @classified |
| `--build-mode=[mode]` flag | ❌ | 📖 V4 | depends on §12 build modes |
| `-o output_path` flag | ✅ | ✅ | `-o` / `--output` on `freak build` and `freak run` |

---

### §14 ERROR VOICES ([freak-full-bible.md:2052-2069](freak-full-bible.md))

**Section verdict: 📖 entire section tagged V4.** No voice routing implemented; error messages use generic phrasing. The borrow checker has signature anime phrases ("Shirogane. You gave this away.", "This binding was sworn to silence.") but they're not voice-routed by character.

| Voice | Trigger | Status | Verdict |
|---|---|---|---|
| Meiya | borrow errors | ⚠️ | 📖 V4 (Phase-1 BC has anime phrasing but not routed) |
| Yuuko | type mismatch | ❌ | 📖 V4 |
| Sagiri | power level errors | ❌ | 📖 V4 |
| Sumika | route errors / isekai scope | ❌ | 📖 V4 |
| Kasumi | @nakige missing prefix | ❌ | 📖 V4 |
| Takeru T3 | unused foreshadow | ⚠️ | 📖 V4 (foreshadow-audit has Yuuko voice in summary; not character-correct) |
| Mana | syntax errors | ❌ | 📖 V4 |
| Hayase | death-flag tier 3-4 | ❌ | 📖 V4 |
| 00-Unit | causality divergence | ❌ | 📖 V4 |

V3 diagnostic-code foundation with opt-in native CLI presentation: stable codes
E0001 unknown binding, E0002 type mismatch, E0003 use after move, E0004
immutable reassignment, E0005 invalid call, E0006 index out of bounds,
E0007 numeric parse failure, E0008 numeric overflow, E0009 allocation
failure, E0010 unsupported target live in `src/diagnostics/codes.json`
and are never renamed/renumbered/repurposed. Optional cast packs
(FREAK/YUUKO/MEIYA/HANGAR/COCKPIT/MINISTRY/LLVM/LINKER/PLATFORM voices,
exact-invalid-source easter eggs, resource lines) are data-only JSON under
`src/diagnostics/`; `selector.py` adds deterministic SHA-256 selection
(version + code + file + line + column + source + speaker, mod pack count)
with `off` (canonical byte-identical) / `minimal` / `normal` modes.
Data proof: `python -u tests/v3_diagnostic_codes.py`. Native CLI
`--diagnostic-cast=off|minimal|normal` is available for build/run/check/transpile,
default off; it appends from known codes and captured source facts while
preserving canonical blocks and exit status. Current sites cover
E0001–E0005/E0007/E0008; the remaining entries are reserved data.
Compiler facts, native selector and installed CLI have separate final archive
gates. Full category routing and `--voice` remain V4.

---

### §15 COMPLETE SYNTAX CHEATSHEET — derived from §1-§14, no new contracts.

---

### §16 SYSTEM BOUNDARIES — FFI ([freak-full-bible.md:2198-2390](freak-full-bible.md))

**Section verdict: ⚠️ partial in V4.**

**Landed (V3.5 shipping compiler, 0.16.0):**

- `extern [C, link="name"] { ... }` blocks calling prebuilt `.so`/`.dylib`/`.dll` libraries on the LLVM and C backends, with `cdecl`/`system`/native `win64`/`sysv64`, `@link_name`, `@allow_unwinder` and `if target_os`/`if target_arch` conditions
- std::ffi C aliases (`c_int`, `c_uint`, `c_long`, `c_ulong`, `c_short`, `c_ushort`, `c_char`, `c_uchar`, `c_bool`, `c_float`, `c_double`, `c_size`, `c_isize`, `usize`, `isize`) and raw pointers declared at their real C width; FREAK `int`/`num`/`bool`/`word` and other non-FFI types rejected by name
- `load="name"` run-time binding (first-call `dlopen`/`LoadLibrary`, executable directory first, fatal named failure)
- `ffi::cstring`, `ffi::from_cstring`, `ffi::alloc`, `ffi::free`, `ffi::read_*`/`ffi::write_*`, `ffi::open`/`symbol`/`close`/`last_error`
- `freak build`/`freak run` link `link=` libraries, accept `--link=NAME` and `--lib-dir=DIR`, search the source directory and set an rpath for the executable directory
- Evidence: `tests/v3_ffi.py` (real shared library, both backends, link and load, missing library, flags, diagnostics) on Linux, macOS and Windows CI

**Landed (V4):**

- `extern` ABI metadata + calling conventions
- core `std::ffi` alias normalization
- raw-pointer LLVM carriage plus pointee-safety diagnostics
- `link="..."` library metadata
- `@link_name("...")` symbol overrides
- final extern-only `args: ...` variadics with scalar vararg promotion
- `extern [C]/[system] task(...) -> T` callback surface validation with missing-`extern` / bad-ABI / bad-payload diagnostics
- explicit plain-task-to-extern callback boundary diagnostics
- indirect callback call lowering
- `@layout(C)` / `@layout(C, packed=N)` / `@layout(transparent)` validation
- `@extern_callback("ABI")` task export with `nounwind` LLVM trampolines plus bare-reference coercion into FFI callback slots at call-arg and return-site positions
- teaching warning on known stack-unwinder extern imports (`setjmp`/`longjmp`/`_Unwind_*`/`__cxa_*`/`RaiseException`)
- `@allow_unwinder` member-level and block-level opt-out for the stack-unwinder warning
- call-site warning when a FREAK task invokes a known unwinder extern, sharing the same `@allow_unwinder` opt-out
- trust-me-free raw-pointer `.is_null()` method lowered to LLVM `icmp eq ptr %p, null`
- `trust me "reason" on my honor as .level { ... }` block parses (reason and honor clauses optional); body lowers transparently through MIR with malformed-form diagnostics
- `*ptr` raw-pointer deref read: requires `*T`/`*mut T` operand, gated on being inside a trust-me block (bible §16.4), lowers to LLVM `load <pointee>, ptr %op`; diagnoses both wrong-type derefs and outside-trust-me derefs
- `*ptr = value` raw-pointer deref write: requires `*mut T` operand (not `*T`/`*const T`), gated on being inside a trust-me block, lowers to LLVM `store <pointee> <value>, ptr <ptr>`; diagnoses non-pointer LHS, `*const`/`*` mutability mismatch, and outside-trust-me writes
- raw-pointer `.read()` and `.write(value)` method forms: lower to the same LLVM `load`/`store` operations as `*ptr` / `*ptr = value`, preserve `.cadet+` read and `.pilot+` write honor gates, diagnose const-write and arity errors, and stay out of the normal LLVM call index
- native raw allocation: `alloc(bytes)` into a `*mut T` binding (zeroed, `alloc(0)` unique, negative sizes panic), `free(p)`, `null<T>()`, `zeroed<T>()`, `.read_unaligned()`, and target-folded `size_of<T>()` / `align_of<T>()` (in constants too, when every target agrees), gated by the §16.4 honor matrix
- raw-pointer `.offset(n)` and `.cast<U>()` method forms: lower to LLVM `getelementptr`, preserve raw-pointer const/mut shape, require `.ace+` honor, diagnose outside-trust, low-honor, arity, missing target type, and non-integer offset cases, and disambiguate generic method calls before binary `<` / `>` lowering
- fieldless `@repr(u8|u16|u32|u64|i8|i16|i32|i64)` route/variant validation plus FFI-safe boundary acceptance
- word bytes at a C boundary: a `lend s: word` extern block parameter lowers to `(const char*, size_t)` at the target's `size_t` width through the declaration shim, lending the word's own bytes (not NUL-terminated) under a shared Meiya loan for the call; by-value words, `lend mut word`, word returns, aliases, callback and function-pointer word parameters, variadic declarations and task values stay refused by name (`examples/c_words_native.fk`, `check_v4_native_c_words`, `tests/v4_safety/cases/ffi/`)
- `wasm32-unknown-wasip1` (Web lane W1 to W3): the fifth target record and first 32-bit one; pointer-sized `std::ffi` aliases narrow through the checked C-width shim on direct non-variadic extern declarations, and stop with named errors in callbacks, variadic declarations, C function pointer types, raw pointees, user aliases, aggregates, layout queries, non-call references and duplicate `@link_name` declarations that disagree at 32 bits (`tests/v4_wasm_parity.py`)

**Still V4:**

- runtime panic-catch inside the trampoline body
- `copy_nonoverlapping`, lends of raw-pointer referents, and `direct_order` inline assembly (gated at their ranks, refused by name)
- `std::os` platform modules
- error-code translation
- deeper ABI/runtime guarantees

| Contract | Status | Verdict | Notes |
|---|---|---|---|
| FFI-safe types only in extern | ⚠️ | 📖 V4 | V4 rejects bare `word`/`int` extern signatures, raw pointers to non-FFI pointees, validates `extern [C]/[system] task(...) -> T` callback surfaces with explicit missing-`extern`, bad-ABI, and non-FFI callback payload diagnostics, accepts fieldless `@repr(...)` routes/variants as extern params/returns/pointer targets/layout fields, lowers indirect callback calls, rejects non-FFI-safe layout fields, and validates `@extern_callback("ABI")` task signatures against the same FFI-safety rules; the one admitted word form is a `lend s: word` extern block parameter, lowered natively to `(const char*, size_t)` (bible §16.1), while by-value, `lend mut`, returned and callback words are refused by name, but the full section-16 surface is not complete. V3.5's bare `extern task f(x: int) -> int` runtime-bridge form is accepted with V3.5's meaning (`int`/`ByteBuffer` by value, `int`/`ByteBuffer`/`void` results, all i64, no `trust me`; other types refused as `bare extern task type has no runtime bridge`; `tests/v4_safety/cases/ffi/bare_extern_*`) |
| `extern [C]` (and other ABIs) | ⚠️ | partial — V3.5 binds `extern [C]` blocks with `link=`/`load=` to real shared libraries on both backends (`tests/v3_ffi.py`); other calling conventions, variadics and callbacks are V4. Legacy bare `extern task` stays in `tests/extern_test.fk` and `tests/extern_llvm_test.fk` | |
| V4 declared extern-member return ownership | ⚠️ | 📖 V4 | Declared extern-member surface types, exact declaration/member spans and recovery flags are stored in HIR. Direct-member, synthetic-signature, diagnostic and editor-display TY paths consume those facts without declared-type reconstruction; existing canonicalization entry points and explicitly gated arrow-expression recovery are unchanged. Extern-only boundaries exclude top-level semicolon separators, including same-line members, while preserving nested type semicolons and quoted semicolon/bracket tokens. Quoted braces, arrows and keywords remain literal data during member and body scans; real declaration punctuation retains its recovery behavior. Callback-parameter arrow recovery outside open generic type syntax preserves following member boundaries after comparisons; arrows inside open generic types retain conservative declaration recovery, and legacy nested-callback return discovery/inference can leave the enclosing member's return unknown. HIR v12 snapshots validate complete Extern owner/member sets, dense ordinals, canonical flags/counts and contained same-file spans before atomic restore. Extern parameters, ABI/layout rules and backend representation remain separate boundaries. Sources: [bible §16.1](freak-full-bible.md#L3043); [bible §16.2](freak-full-bible.md#L3088); [HIR declared extern returns](src/compiler/v4/crates/freak_hir/src/lib.fk#L1777); [HIR complete snapshot validation](src/compiler/v4/crates/freak_hir/src/lib.fk#L5697); [TY declared extern reader](src/compiler/v4/crates/freak_ty/src/lib.fk#L4299); [extern boundary controls](src/compiler/v4/tests/extern_return_boundary_smoke.fk#L40). |
| Calling conventions: cdecl, stdcall, fastcall, thiscall, vectorcall, win64, sysv64, system | ⚠️ | 📖 V4 | V4 carries and validates the core ABI list plus duplicate/unknown-option diagnostics; final extern variadics now enforce C-compatible ABI selection, callback surface types plus indirect callback calls reuse the same ABI validation, `@extern_callback("ABI")` task exports normalize through the same list, and the executable smoke lane now proves the full matrix through direct extern calls, callback surface types, indirect callback calls, and LLVM calling-convention lowering, while panic-boundary callback rules still expand |
| `std::ffi` C integer widths at extern calls | ⚠️ | ✅ V4 | Direct extern declarations lower `c_int`, `c_uint`, `c_long`, `c_ulong`, `c_short`, `c_ushort`, `c_char`, `c_uchar` and `c_bool` at the target C width (`c_long`/`c_ulong` 32-bit on `x86_64-w64-windows-gnu` and `wasm32-unknown-wasip1`, 64-bit on LP64) with Clang's `signext`/`zeroext` attributes, through an internal shim that narrows with checked runtime helpers (out of range fails, never truncates) and widens the C result by signedness. `check_v4_native_c_widths` runs `examples/c_widths_native.fk` against real C on the host and matches every declaration with Clang's own signatures on all four targets. Since the tier 3 C ABI rows, `@extern_callback` trampolines and calls through extern function pointers (including C-width extern task values) also lower these widths with checked narrowing, and variadic declarations lower theirs at the call site (`check_v4_native_c_abi`). C widths in FREAK signatures, locals, pointees, casts, aliases and FREAK task types and `wchar` keep named errors. Evidence: `check_v4_native_c_widths` |
| `link="name"` library binding | ⚠️ | 📖 V4 | V4 carries library metadata through TY/codegen/query/LSP and diagnoses malformed or duplicate link entries |
| `@link_name("symbol")` | ⚠️ | 📖 V4 | V4 carries per-member symbol overrides through TY/codegen/query/LSP and diagnoses malformed or duplicate attributes |
| Variadic `args: ...` | ⚠️ | ✅ V4 | V4 supports final extern-only `args: ...` signatures through TY/MIR/LLVM with query/LSP/snapshot diagnostics, and native variadic calls: LLVM's `RET (FIXED, ...)` call form with C's default argument promotions (`bool`/`tiny` to `int`, `char` to `unsigned int`, `float32` to `double`; `int`/`uint`/`float` as `long long`/`unsigned long long`/`double`), checked against Clang call sites on four targets and real C `va_arg` readers by `check_v4_native_c_abi`. Variadic function pointers and variadic `@extern_callback` tasks remain named errors. Evidence: `check_v4_native_c_abi`, `ffi/callback_variadic` |
| `@layout(C)`, `@layout(C, packed=N)`, `@layout(transparent)` | ⚠️ | 📖 V4 | V4 parses and carries all three through TY queries; it validates packed positivity, transparent single-field rules, and field-level FFI safety, but deeper ABI-stability checks still expand |
| `@extern_callback("ABI")` task export | ⚠️ | 📖 V4 | V4 validates ABI, FFI-safe parameters/return, and rejects variadics; codegen emits a `nounwind` LLVM trampoline (`@__freak_callback_<task>`) that tail-calls the FREAK body; bare references coerce into matching `extern [ABI] task(...) -> T` slots at call-arg and return-site positions; runtime panic-catch in the trampoline body remains later FFI work |
| Stack-unwinder import diagnostic | ⚠️ | ✅ V4 | V4 TY emits a warning when an extern block declares `setjmp`/`_setjmp`/`sigsetjmp`/`__sigsetjmp`, `longjmp`/`_longjmp`/`siglongjmp`, an Itanium `_Unwind_*` or `__cxa_*` primitive, or Windows `RaiseException` — matched by member name or `@link_name("...")` override; help text points users at C shims that translate to integer error codes; `@allow_unwinder` on the member or the enclosing extern block silences the warning for low-level code (kernels, JITs, coroutine engines) that genuinely needs the primitive. Evidence: `ffi/extern_unwinder_import_warns` |
| Stack-unwinder call-site warning | ⚠️ | 📖 V4 | V4 MIR fires a second warning at every call site that invokes a known unwinder extern, sharing the same `@allow_unwinder` opt-out as the declaration warning; the call-site help text mentions both the C-shim fix and the opt-out attribute |
| `@repr(u32)` discriminant size | ⚠️ | ✅ V4 | V4 now carries `@repr(u8\|u16\|u32\|u64\|i8\|i16\|i32\|i64)` through TY, rejects bad repr kinds, payload cases, and non-constant explicit discriminants, accepts valid fieldless repr routes/variants in FFI-safe type positions, and exposes discriminant text/value plus boundary diagnostics through the smoke/query/tooling lanes. Evidence: `conformance/repr_discriminants_run`, `ffi/repr_variant_with_payload` |
| Raw pointer ops (`*ptr`, `.read()`, `.write(value)`, `.offset()`, `.cast<U>()`, `.is_null()`) | ⚠️ | ✅ V4 | V4 lowers `.is_null()` to LLVM `icmp eq ptr %p, null` outside `trust me` (bible §16.4 explicitly permits null-checks anywhere), `*ptr` and `.read()` reads to LLVM `load <pointee>, ptr %op` gated on a surrounding `.cadet+` `trust me` block (`raw-pointer deref needs trust me block` diagnostic for derefs outside one), `*ptr = value` / `.write(value)` writes to LLVM `store <pointee> <value>, ptr <ptr>` with `.pilot+` honor gating plus `raw-pointer write needs *mut T`, type-mismatch, and method-arity diagnostics, and `.offset(n)` / `.cast<U>()` lower to LLVM `getelementptr` with `.ace+` honor gating plus arity, missing-target, and non-integer-offset diagnostics; `.read_unaligned()` lowers to an `align 1` load at `.ace+`, and native `alloc`/`free` land at `.pilot+` (`check_v4_native_shapes` raw_alloc program, 44 named rejections). Evidence: `unsafe/raw_round_trip_run`, `unsafe/raw_offset_outside_trust`, `unsafe/is_null_outside_trust` |
| `std::os` platform modules | ❌ | 📖 V4 | |
| Error code → `result<T, OsError>` wrapping | ❌ | 📖 V4 | |
| errno/GetLastError preservation | ❌ | 📖 V4 | |

---

### §17 COMPILER INTERNALS AND IDE ([freak-full-bible.md:2391-2565](freak-full-bible.md))

**Section verdict: 📖 entire section tagged V4. The IDE-grade tolerant parser, incremental parsing, and node IDs are V4 work.**

| Contract | Status | Verdict | Notes |
|---|---|---|---|
| Panic infrastructure (PanicInfo, unwind, panic=abort) | ❌ | 📖 V4 |
| `std::panic::catch` | ❌ | 📖 V4 |
| Tolerant parsing → ErrorNode/IncompleteNode | ❌ | 📖 V4 |
| AST node IDs preserved across edits | ❌ | 📖 V4 |
| Module resolution phases 1-7 | ❌ | 📖 V4 |
| Alias cycle detection | ⚠️ | ✅ V4 | direct and generic alias loops are diagnosed in V4 TY; the full phase-5 resolution surface is still in progress. Evidence: `types/alias_cycle` |
| Constant evaluation cycle detection | ⚠️ | ✅ V4 | Evidence: `types/constant_cycle` |
| Visibility levels (module/package/universe) | ⚠️ | 📖 V4 | V4: module-private, `launch(package)` (stops at its Hangar package) and `launch` are enforced on imports (`check_v4_native_modules`, `check_v4_native_packages`); the API exposure rules are not checked yet |
| Cancellable parsing | ❌ | 📖 V4 |
| Deterministic diagnostics | ⚠️ | 📖 V4 |
| Incremental parsing | ❌ | 📖 V4 |
| Autocomplete on incomplete code | ❌ | 📖 V4 |
| Compiler panic in IDE mode → diagnostic | ❌ | 📖 V4 |

---

## 5. Triage list

### 🛠 Code fixes for v0.13.x final patch — SHIPPED

All cheap-win items below landed across commits `035b33e`–`b0a05f9` plus the v0.13.x final-patch run on 2026-04-28. Status in parentheses.

1. **Wire `audit-science` to native CLI** ✅ — [src/cli/audit.fk](src/cli/audit.fk) shells out to Python.
2. **Wire `audit-trust` to native CLI** ✅ — same.
3. **Wire `audit-miracles` to native CLI** ✅ — same.
4. **Wire `foreshadow-audit` to native CLI** ✅ — same.
5. **Add `audit-conformance` Python implementation** ✅ — [freakc/auditor.py](freakc/auditor.py) + [freakc/__main__.py](freakc/__main__.py).
6. **Wire `audit-conformance` to native CLI** ✅ — same pattern.
7. **Wire `Ord` operator doctrine** ✅ — Python emitter; V3 emitter still missing operator-overload codegen entirely (V4).
8. **Index doctrine** ✅ — already wired in Python emitter (audit doc had a small inaccuracy at first pass). `IndexMut` deferred to V4 (lvalue-assignment rewrite).
9. **Add `freak test` shim** ✅ — the v0.13.x implementation wrapped `python tests/suite/run_tests.py`. Current V3.5 development supersedes that shim with the native project runner in [src/cli/test.fk](src/cli/test.fk).
10. **Fix the two SKIP'd suite tests** ✅ — `test_maybe.fk` (compound-literal cast) + `test_pipe.fk` (pipe desugaring + arity check). Suite at 14/14.
11. **Restore winget manifest + dynamic release path** ✅ — `packaging/winget/manifests/F/FREAK/freak/0.13.2/` tracked; `release.yml` derives the path from `$VERSION`.
12. **LB10 minimal DWARF** ✅ — line-tables-only debug info live in V3 emit_llvm.fk. Source-line backtraces work in gdb/lldb.
13. **Add minimal `tiny`/`uint`/`char` type aliases** — DEFERRED to V4. Touching the checker for these would sprawl into the larger numeric-type work that V4 needs to do anyway.
14. **(Optional) Add `say_err`** — DEFERRED to V4. Not blocking; current `freak_say` to stderr workaround exists via `process::exec_capture` + redirect.

**No 🛠 items remain in v0.13.x scope.** The next milestone is V4.

### 📖 Bible amendments (in scope)

Massive — every ❌ in the tables above. Aggregated changes:

A. **Add §0.1 Implementation Status matrix** at top of bible — single-source-of-truth table mapping every section to v0.13.x status (Implemented / Partial / V4).

B. **Add a "Coming in V4" admonition style** — `> **V4:** This feature ships with the V4 self-hosting compiler. v0.13.x parsers may accept the syntax but enforcement is deferred.`

C. **Per-section Status headers** — `**Status (v0.13.3): Implemented | Partial | V4**` at the top of each top-level section (§1–§17).

D. **§3 Concurrency** — wholesale V4 tag, with a small "v0.13.x: only `std::thread::spawn` available" callout.

E. **§4 Borrow Checker** — split into:
   - §4.0 Phase-1 (v0.13.x): mut + move + Copy/Move types under `--strict-borrow`
   - §4.1+ Full Rules (V4): lend, lifetimes, Shared/Weak, honor levels, direct_order

F. **§5 Anime Layer** — per-feature status; `foreshadow-audit`/`audit-miracles`/`audit-trust`/`audit-science` are ✅; everything else 📖 V4.

G. **§7 Stdlib** — confirm planned modules (`std::thread`, `std::anime`, `std::narrative`) and richer test blocks as Planned. Ordinary `std::test` assertion helpers are available in current V3.5 development. Note shipped modules (`std::math`, `std::string`, `std::convert`, `std::algorithm`, `std::json`, `std::http`, `std::fs`, `std::time`, `std::bytes`, `std::math3d`, `std::version`, `std::zip`; `std::process`, `std::random`, `std::crypto`, `std::tls` and `std::ui` partial).

H. **§13 CLI** — keep `freak vibe`, `--voice`, `--clearance`, and `--build-mode` marked V4. Current V3.5 development supports build/run `-o`/`--output`; `audit-conformance` is implemented.

I. **§14 Error Voices** — wholesale V4 tag.

J. **§16 FFI** — wholesale V4 tag with note that minimal `extern` works.

K. **§17 Internals/IDE** — wholesale V4 tag.

### Out-of-scope (V4 work, surfaced for tracking)

Variants, mood/prob/power/causality, prob_when, pattern destructuring, squadron concurrency, full borrow checker, dyn dispatch, FFI surface, error voice routing, eventually-as-truly-deferred, payoff strict enforcement, isekai export validation, death-flag tiers, missing numeric types (`tiny`/`uint`/`char`/`big`/`float32`/fixed `[T;N]`), `std::thread`, `std::anime`, `std::narrative`, richer `std::test` blocks, build modes, named call-site arguments, glob imports, package-private visibility, lifetime annotations, raw pointer allocation/freeing, broader layout-stability enforcement, panic infrastructure, IDE-grade tolerant parser.

---

## 6. Appendix A — Phase-A baseline output

### `python -m freakc audit-science .`
```
Found 4 'for science' call site(s):
  .claude\worktrees\nice-booth\tests\anime.fk:26: for science
  .claude\worktrees\nice-booth\tests\audit_demo.fk:40: for science
  tests\anime.fk:26: for science
  tests\audit_demo.fk:40: for science
```
(2 unique sites; worktree dupes.)

### `python -m freakc audit-trust .`
```
Found 6 'trust me' block(s):
  ... muvluv.fk:181: (.commander) — "for humanity"
  ... anime.fk:11: (.pilot) — "dirct memory access"
  ... audit_demo.fk:29: (.cadet) — "raw pointer needed for legacy C interop"
```
(3 unique sites; worktree dupes.)

### `python -m freakc audit-miracles .`
```
Found 2 deus_ex_machina block(s):
  ... audit_demo.fk:44: (38 words) — "I know this is impossible..."
```
(1 unique site; worktree dupe.)

### `python -m freakc foreshadow-audit .`
```
Foreshadow audit: 6 total, 6 paid, 0 unpaid
✓ All foreshadows paid off. (Yuuko voice: "Good. Loose ends are for lesser writers.")
```
PLUS ~30 PARSE ERRORS from V3 source files, std/, and several tests — Python parser cannot accept what V3 parser does. See findings note in §3.

### `python tests/suite/run_tests.py`
```
14 passed, 0 failed / 14 total
```
Both previously-SKIP'd tests (`test_maybe.fk`, `test_pipe.fk`) now PASS after the v0.13.x cast + pipe-arity fixes landed in `freakc/emitter.py` and `freakc/type_checker.py`.

### `build\freak.exe build tests/hello.fk`
Both LLVM (default) and `--c` backends built `tests/hello.exe` successfully.
Note: this run predates the `-o`/`--output` flag, which `freak build` and `freak run` now have.

### `build\freakc_v3.exe tests/borrow_move_basic.fk --strict-borrow --c`
```
[3/4] Borrow checking...
borrowck: Shirogane. You gave this away. It no longer belongs to you. 'ship' (line 19)
aborting: 1 error(s) found
```
Phase-1 BC working as advertised.

---

## 7. Appendix B — Bible contracts with no automated test

This is where V4 will need test coverage. **Out of scope for this audit; surfaced for V4 milestone planning.**

- §1.6 doctrines: 0 standalone tests
- §1.11 generics: V4 TY/MIR/editor smokes now cover generic calls, constructors, alias-backed shapes/routes, multi-bound doctrine constraints, doctrine-bound static/UFCS dispatch with instantiated doctrine arguments, and generic coercion into `dyn Doctrine`; V4 native monomorphization runs `examples/generics_native.fk` from `check_v4_native_shapes`
- §1.13 module imports: 0 tests
- §1.14 variants/aliases: V4 smokes now cover route-family variants, payload patterns, alias cycles, alias-backed exhaustiveness, direct recursive shape/variant rejection, editor facts, and alias nominality; backend layout still expands
- §2.1 power<N>: 0 tests
- §2.2 prob[lo..hi]: 0 tests
- §2.3 causality<T>: 0 tests
- §2.4 mood: 0 tests
- §3.1 xm3: 0 tests
- §3.2 squadron: 0 tests
- §1.8 closures: V4 smokes now cover resilient malformed-syntax recovery; default/`copy`/`move`/`mut` HIR/TY/MIR identities; capture ownership and mutation diagnostics; OneShot repeat-call rejection; stored shared/exclusive capture conflicts; capture-aware editor/LSP facts; MIR/borrowck/editor snapshot restore; and all-family invalidation/diff agreement. Borrowed-return contracts, `Send`/`Sync`, and closures that leave their frame remain
- §4 borrow checker: registered V4 contract-region smokes cover repeated-source named/elided sets; iterative explicit/reflexive/transitive/cyclic outlives closure with converging-graph and long-chain stress on high-water scratch; bounded flat per-`(ty_id,sig_id)` returned-source caching with known-empty, eviction, and restore rebuild contracts; shared/mutable mode filtering; MIR candidate mappings versus Meiya-owned `ReturnLoan` paths; body-derived projection/scalar-holder/projected-reborrow/statically resolved call/reordered-argument/acyclic-join provenance with exact rebinding and join path oracles; bounded deterministic loop-header/backedge fixed points with mutual alias cycles, deduplication, fail-closed ownership rejection, telemetry/resource reuse, snapshot restore, two-owner-to-one-owner source edits, and 256 independent roots pinned to linear fixed-point work; task-local tuple/fixed-array/shape/route lend storage with declaration-keyed children, projected field-sensitive liveness, conservative whole/dynamic-index unions, and mutable exclusivity; generic lend-substitution and nested signature-storage rejection; retained construction-time list/map/`some`/`ok`/`err` rejection; generation-local provenance scratch plus bounded integer/canonical cache churn and rebuild; stable diagnostic source paths/ranges; explicit method/dynamic/callback/extern/FFI forwarding rejection; closure capture ownership and liveness; and snapshot restore plus invalidation/recomputation assertions covering all 18 report fields (15 concrete query families and three aggregate totals: `all`/`query`, `core`, and `editor`) for outlives-bound references, source-set edits, aggregate-child edits, loop-backedge edits, and closure mode edits. Remaining gaps include signature-derived lifetime solving beyond declared ordinary-task relations, general lexical region inference, dynamic/wrapper containers, lend-bearing aliases/doctrines/callbacks, non-ordinary aggregate task boundaries, borrowed-return closure contracts, `'static`, general arena reclamation, runtime ownership depth, closure `Send`/`Sync`, fixed-aggregate backend lowering, and production backend completion
- §5.2 foreshadow: only `audit_demo.fk`, no error cases
- §5.3 routes: V4 smokes now cover route/variant constructors, exhaustive `when`, `check route`, alias-backed diagnostics, and route-locked `only on`; full visual-novel route semantics still expand
- §5.4 anime operators: `tests/anime.fk` only
- §5.5 deus_ex_machina: only `audit_demo.fk`
- §5.7 isekai/eventually: 2 files, no error cases
- §6.1 module visibility: 0 tests
- §6.2-3 hangar: manual smoke only
- §7.1-9 stdlib: piecemeal coverage
- §16 FFI: `extern_test.fk` and `extern_llvm_test.fk` (both fail Python parser per Phase A)
- §14 error voices: 0 tests
- §17 IDE/parser tolerance: 0 tests

Roughly half of bible-promised features have zero automated tests — V4 will need to ship these alongside the implementations.

---

*"It was always going to end this way."*
*— freak-ui mono_no_aware theme, on program exit*
