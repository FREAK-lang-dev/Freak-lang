# Maverick Bootstrap Workspace

Compiler name: **Maverick** | codename: **00-unit**

This directory is the implementation home for Maverick (00-unit), the V4 compiler architecture described in `freakc-v4-00-unit-architecture.md`.

Bootstrap status: complete for the executable 00-Unit architecture slice. This proves the modular, query-backed V4 shape and its tooling protocols; it is not yet a full V3 replacement.

Development V4 also accepts `while condition` and `repeat while condition`.
Both test a bool before every pass and use the existing loop rules for
`break`, `continue`, cleanup and early return. Parse owns reserved keyword and
declaration-name validation; `freak_mir_build` constructs the positive loop
condition using the existing repeat-until MIR representation with opposite
polarity. Persistent MIR facts and snapshot formats remain unchanged.
The active `v35_while_contract_smoke.fk` registers 110 isolated frontend/MIR and
restoration contracts: the original 98 plus twelve newline generic-type
reservation, casing, diagnostic-span, recovery and snapshot cases. All 110 pass
process-isolated native fixture executions on Linux. The added casing controls
cover reservation and recovery; generic-type native lowering remains separate.
Coverage includes
exact lowercase keywords and constructor payload braces in loop headers.
The separate `v35_while_map_header_smoke.fk` registers 32 map-header boundary,
diagnostic, local-map Bool CFG and restoration contracts; native fixture
verification for these additions is pending. Header scanning preserves balanced
map payloads in operand positions and stops before a first-entry statement
boundary; a later typed declaration cannot provide a map-key colon. Inline map-literal indexing still has its
existing type-lowering limit, and local-map Bool controls establish MIR facts,
not successful map LLVM execution.
`v35_native_while_execute_smoke.fk` covers two
actual LLVM programs with zero passes, nested control and short-circuit
conditions. `v35_native_while_casing_execute_smoke.fk` adds three actual LLVM
programs with case-preserving scalar task, alias and local names. Aggregate
constructors and global values retain their existing native lowering limits.
Run their gate with
`python src/compiler/v4/check_v4.py --smoke v35_while_contract --smoke v35_native_while_execute --smoke v35_native_while_casing_execute`.
V3.5's counted forms lower too: `for each i in a..b` (with `..=` and `step`),
`repeat N times with i` and `for (pilot i = 0; cond; step)`. Bounds, counts
and steps evaluate once, in source order; each iteration binds a fresh,
immutable index (writes, `lend mut` and mutable closure captures are named);
a step that is not positive at run time panics with V3.5's message `range
step must be positive`. A range is two touching `.` tokens (and `=` for
`..=`), so the lexer is unchanged. `v35_counted_contract_smoke.fk` holds 29
frontend, scope, Meiya and snapshot cases and
`v35_native_counted_execute_smoke.fk` runs five native programs
(`examples/v35_counted_*`); run them with
`python src/compiler/v4/check_v4.py --smoke v35_counted_contract --smoke v35_native_counted_execute`.
Ungrouped multiline condition continuation remains separate; the frozen
bootstrap source pin is unchanged.

## Bootstrap Completion Marker

The **Bootstrap V4** finish line is considered met when all of the following remain true in the tree:

- `python src/compiler/v4/check_v4.py` passes from the repository root.
- `freak_driver` stays limited to source orchestration, core query access, diagnostics, and restore accessors needed by snapshot restore.
- `freak_editor` owns semantic-at, hover, definition, document-symbol, and completion fact storage plus their query APIs.
- `freak_snapshot` owns snapshot formats, manifests, diffs, health reports, restore coordination, and invalidation contract reporting.
- `freak_lsp` stays transport-facing and wraps compiler results as line-protocol `ok|...` or `error|...` envelopes; `tools/lsp_server.fk` serves the same queries over JSON-RPC.
- `src/compiler/v4/tests` continues to exercise the bootstrap slice end to end, including query invalidation, LSP dispatch, unit snapshot restore/diff/health, and the current typed MIR lowering smoke set.

Anything beyond this marker belongs to the next phase: richer language coverage, deeper Meiya borrow analysis, and backend/codegen integration. Do not push those concerns back into `freak_driver` to move faster; that is how the rewrite loop returns.

## Language server (freak-lsp)

`tools/lsp_server.fk` is a stdio Language Server Protocol server built from
the V4 crates. It speaks JSON-RPC 2.0 with Content-Length framing and answers
from the same incremental queries as the `freak_lsp` facade.

```sh
python src/compiler/v4/build_lsp.py          # writes build/freak-lsp(.exe)
python tests/v4_lsp_server.py                # builds, then runs the contracts
python tests/v4_lsp_server.py build/freak-lsp --compiler path/to/freak
```

Compiler archives containing `v4/freak-lsp` expose it as `freak lsp`. Run
`freak lsp --version` to identify the bundled server without opening an LSP
session. The server reports the same release version in `initialize`.

- Requests: `initialize`, `shutdown`, `textDocument/hover`, `definition`,
  `documentSymbol` and `completion` (trigger characters `.` and `:`).
- Member completion uses compiler type facts for simple local and parameter
  receivers, plus string literals. Set `initializationOptions.languageVersion`
  to `"v4"` to include preview methods and syntax such as named call arguments
  and lifetime names. The default filters these from shipping V3.5 suggestions.
  Both modes currently use V4 analysis, so V3.5-only syntax can limit results.
- Documents: full sync via `didOpen`, `didChange`, `didSave` and `didClose`.
  LSP UTF-16 columns are converted to the crates' byte offsets.
- Diagnostics: `freak check` runs on open and save, as in the Python server.
  Live Maverick diagnostics on every edit are opt-in
  (`maverickDiagnostics: true`), because strict V4 still rejects V3 forms
  such as root statements. `initializationOptions` also accepts the Python
  server's `compilerPath` and `compilerDiagnostics`.
- Memory: the bootstrap runtime does not reclaim words, so a supervisor
  process forwards traffic to an analysis worker and replaces it, replaying
  `initialize` and the open documents, when the worker passes
  `FREAK_LSP_WORKER_MB` (default 1024) or crashes. A request that was in
  flight during a crash receives error -32603.

`textDocument/signatureHelp` shows the declared parameter and return types of
ordinary task calls once both parentheses are present. It highlights the
active positional or named argument using compiler call and type facts.

`tools/lsp_stdio.c` holds the only C: byte-exact framing, JSON string
escapes, URI decoding, `freak check` capture and worker process control.
Protocol logic, JSON navigation and position mapping are FREAK.

## MIR authority and construction boundary

`freak_mir` owns persistent Built-MIR identities, records, local/place/rvalue
accessors, CFG validation, stored diagnostics and the canonical snapshot format.
Its constructors and setters maintain those records; they do not lower source
syntax. Live and detached snapshot validation belong to this authority and
retain the same structural admission rules.

`freak_mir_build` owns HIR/Resolve/TY-to-Built-MIR construction: source expression
and statement lowering, scope and control-flow wiring, construction diagnostics,
and checked compaction before publication. Its transitional syntax dependency
allowlists are exact and shrinking. Moving lowering into the authority would
bypass that boundary, even though bootstrap compilation flattens the crates.

The checker rejects every `v4_lex_`, `v4_parse_`, `v4_expand_`, `v4_hir_`,
`v4_resolve_`, `v4_borrowck_` and `v4_codegen_` reference in `freak_mir`; the
rule includes function-valued references, not only direct calls. It also rejects
references from the authority to builder-owned tasks. TY representation dependencies
remain separately tracked by the TypeId migration; this guard does not claim
that migration is complete.

Meiya owns analysis facts. It now publishes the native drop plan: a sealed
`freak_mir` side table (`v4_mir_drop_plan_*`) for the body being lowered,
holding each owned local and whether it needs a runtime flag, the whole and
partial move of every moving rvalue, and ordered `Drop`, `DropIf` and
`DropSlot` rows per site (before a statement, on replacement, at a return
statement, on a true or false edge, and at a default return). Codegen reads
only that plan to place drops; it no longer asks Meiya per rvalue whether a
local moved. The plan packs into two arrays and Meiya's per-body scratch into three,
so it costs five array handles whatever the program size and lowering keeps
the handle budget that the panic abort admission contract pins. The planned Runtime MIR transform (`freak_mir_transform`) will
turn the same facts into explicit statements and cleanup blocks.
Built, Analysis and Runtime MIR are lifecycle states of one representation;
this contract does not introduce a new persistent IR or Runtime MIR snapshot.

### Runtime MIR contract (architecture lane A4)

This is the target the `freak_mir_transform` stage builds and the input the
backend delivery lane (B1 onward) lowers from. It is written down before the
crate exists so both sides can be checked against it.

**States.** Built MIR is what `freak_mir_build` publishes. Analysis MIR is
Built MIR plus Meiya's side facts for the same MIR revision (borrow result,
drop plan). Runtime MIR is Analysis MIR after `freak_mir_transform` has made
every ownership action explicit. All three live in the one `freak_mir`
storage. Runtime MIR is produced only from an Analysis MIR whose Meiya result
is current and error-free, and it is invalid as soon as that MIR revision
changes.

**Runtime MIR contains:**

- Everything Built MIR has: bodies, locals with their types, places,
  rvalues, statements, terminators, lexical scopes and closure capture locals.
- `Drop(place)` statements for every owned value that dies, at the point it
  dies: before a statement, on replacement by assignment, at a return, on a
  branch edge, and at the default return. Temporaries that own a value are
  ordinary locals with their own drops; codegen creates none.
- `DropIf(place, flag)` only for a local moved on some paths and not others.
  The flag is an ordinary `bool` local; the transform emits the statements
  that set and clear it. A local moved on every path, or never, has no flag.
- `DropSlot(place)` for the old value at a store's target place. A partial
  move nulls the word leaves it took, so the slot needs no separate flag.
- Within one site, drops run in reverse declaration order.
- Cleanup blocks for every early exit (return, `break`, `continue`, `?`
  propagation). Each one runs its drops and then the exit's original
  terminator.
- Moves and copies told apart on every operand that reads an owned place.

**Runtime MIR no longer contains** analysis-only operations: loan-region and
mention scopes, liveness and init sets, and any fact that exists only so
Meiya can reject a program. `Lend` and `LendMut` stay; at runtime they are
address-of rvalues.

**A consumer of Runtime MIR may not ask:**

- Meiya anything. No `v4_borrowck_*` call: no check, no plan validation, no
  drop-plan publication, no drop-kind or move query. Today codegen still
  made these calls (`v4_borrowck_check_mir`, `v4_borrowck_publish_drop_plan`,
  `v4_borrowck_word_local_drop_kind`); they now live in
  `v4_mir_transform_runtime`, and `check_v4.py` rejects any `v4_borrowck_`
  reference in codegen.
- Whether a value is moved, live or needs a drop. The statements say so.
- Where a temporary or a word global is released. Today codegen still places
  those; the transform takes them over.
- HIR, Resolve, the lexer or the parser (guarded, see Crate Boundary Rules).
- A callee, method, operator or generic substitution by name (A3 seals these
  in MIR; codegen's remaining TY name lookups are an exact, shrinking
  allowlist in `check_v4.py`).

**The transform may read** Built MIR, Meiya's sealed queries (is moved, needs
drop, drop mode, flag required, loan set, return-loan origins, cleanup
requirement) and TY layout facts. It references no lexer, parser, HIR,
Resolve or LLVM emission task.

**Validation before codegen.** Every owned value is dropped exactly once or
moved on every path to every exit, including a value dropped by replacement
and the value that replaces it; `DropIf` names a flag local; no
analysis-only operation is left; every cleanup block ends in its exit's
terminator; every block still has exactly one terminator.

**Not in this contract:** a Runtime MIR snapshot (none until a consumer needs
one), panic-path cleanup (waits for unwinding) and generic ownership before
monomorphization.

**Transition.** The sealed drop plan (`v4_mir_drop_plan_*`) already carries
the drop rows above for owned locals. `freak_mir_transform` owns the Meiya
handoff and seals every cleanup site with `v4_mir_runtime_seal`. Nonempty
control-flow edges become Runtime MIR cleanup blocks: an ordered list of
`Drop` and `DropIf` statements and a `Goto` to the original successor. LLVM
emits a block for each conditional cleanup arm and inlines cleanup on
unconditional edges. Returns, statement boundaries, replacements and default
returns become ordered cleanup lists, and the seal rejects a list that cannot
run where it sits: statement cleanup on the first statement of a block,
return cleanup off a `ReturnValue`, replacement cleanup off a store, and
default-return cleanup on a block that does not return. Codegen reads these
lists and the per-local ownership facts only through `v4_mir_runtime_*`
accessors (`check_v4.py` rejects any `v4_mir_drop_` plan read in codegen).
Built MIR retains its original block and statement IDs. Drop flag updates
are Runtime MIR facts too: for each whole store, whole move, sum take or
`?`, and cleanup statement, a `v4_mir_runtime_*_flag` query names the flag
local whose flag it sets or clears, and codegen emits exactly those updates.

`v4_scale_bench.py` reports `transform` at the `v4_mir_transform_runtime`
call in the native build path, where it reuses the already measured Meiya
result. The `codegen` timing excludes that call and its measurement overhead.
Stage rows report current RSS and the cumulative peak within the compiler
process. Older checkouts without the transform and older frozen benchmark
tools still report their original inclusive `codegen` timing.

## Runnable LLVM Scalar Checkpoint

`freak_codegen_llvm` now emits entry-block storage per MIR local identity,
parameter stores, local loads, initializer/assignment stores, computed branch
conditions, and complete scalar bodies. Internal LLVM values use dotted names
so source names cannot collide with block labels or temporaries. Sibling scopes
with the same local name retain separate storage. `break` and `continue` emit
their MIR edges, and explicit void returns emit `ret void`.

`v4_codegen_llvm_module_text(codegen_id, target_spec)` assembles a module using
the validated `freak_target` triple, external declarations, and complete bodies;
definition headers from declaration-plan metadata are not emitted twice.
Bodies, literal globals, entry text, and native contract errors are sealed
together during lowering; a retained codegen handle stays byte identical when
MIR snapshots restore different facts under reused IDs.
Counted loops allocate fresh synthetic MIR locals with explicit identities in
`UseLocal` operations; user names and nesting depth cannot reuse their counters.
Boolean literals use canonical MIR `true`/`false` values. Codegen also normalizes
older restored alias spellings. Structural token readers exclude String and
Char payloads while preserving their raw data for display and literal values.
Native lowering seals named errors for unsupported rvalues, places and type
families before assembling bodies, so aggregate syntax cannot escape as invalid
LLVM. Scalar, raw pointer and task pointer support retains its existing boundary.
Indirect calls keep their callee separate from arguments, including empty
argument lists. Local, returned and grouped task pointers evaluate their target
once; unsupported field callback places receive a native-contract error.
LLVM global names preserve their source or explicit ABI spelling. Qualified
names use LLVM quoted identifiers, so `A::b` and `A_b` remain distinct across
definitions, direct calls, and callback targets, including after MIR restore.
After lowering ordinary bodies and callback trampolines, Codegen rejects an
explicit extern ABI declaration that shares their exact LLVM symbol. The named
error is sealed before module publication and preserves the first native error.
The collision lookup uses one temporary index with exact comparisons, releases
it on every path, and falls back to a declaration-order scan without a handle.
When callbacks add generated definitions, Codegen also rejects repeated body
symbols in sealed body order. That check retains the same exact comparisons,
temporary-handle cleanup and allocation-failure fallback.
Explicit declarations that share a symbol must also share their native
signature and calling convention; compatible aliases emit one declaration.
Literal global names share LLVM's symbol namespace with callable names, so an
extern alias to a generated literal receives a sealed error before publication.
Native C boundaries admit `c_isize`/`isize`, `c_size`/`usize`, `c_float`,
`c_double`, `c_void` and supported raw pointers on the four 64-bit targets.
Other C scalar widths and native C variadics fail by name until B01 lowering
implements their widths, extension rules and promotions. Raw aliases, nested
callback signatures, pointer payloads, local annotations and explicit casts
retain that fence. Pure FREAK scalar types retain their internal representation.
`freak_target` now supplies validated scalar layout descriptors for `c_int`,
`c_uint`, `c_long` and `c_ulong`: C int is 32 bits on all five targets; C long
is 32 bits on Windows and wasm32 and 64 bits on the three LP64 targets. Signedness,
size, alignment and LLVM carrier readers reject unknown descriptors. These
layout facts preserve TargetSpec v1 and do not admit the fenced C types into
native signatures. A header-free Clang oracle checks storage and ordinary C
direct/indirect signatures on all five targets; foreign binaries are not executed.
The guard suite links a real C helper to check signed values and nonzero upper
32 bits, float widths, pointers, void calls and callbacks in both directions.
Quoted-name escaping preserves complete UTF-8 bytes and remains exact when
temporary array handles are exhausted. Native character constants currently
support printable ASCII and the admitted control escapes, including NUL;
non-ASCII and unknown escapes receive a named error instead of silently becoming zero.
This character fence does not change the language's Unicode contract.
Native module publication checks the selected target's canonical calling
convention inventory against sealed declarations, calls, body headers, and
callback trampolines. Unsupported conventions, unknown ABI spellings, or
inconsistent sealed convention metadata receive named errors before LLVM
publication. Target queries do not consult restored MIR or TY identities.
Module and body assembly collect borrowed fragments and join once. Expression
trees append into one shared fragment buffer, so recursive returns do not copy
complete child prefixes. The registered 128 MiB resource fixtures cover 800
four-KiB bodies, a 12,000-statement body, and an expression of depth 2,048.
Invalid targets or codegen IDs yield an empty module. The bootstrap build tool
keeps emission in the backend and uses clang to verify emitted IR and link
native programs for the host:

```sh
python src/compiler/v4/build_v4.py src/compiler/v4/examples/fib_collatz.fk -o build/v4-demo
python src/compiler/v4/build_v4.py src/compiler/v4/examples/fib_collatz.fk --emit-llvm -o build/v4-demo.ll
python src/compiler/v4/check_v4.py --smoke "LLVM module execution"
```

`--compiler-opt 2` optimizes the bootstrapped compiler for faster compilation;
levels 0 through 3 are accepted, with 0 as the default. Optimized compilers use
separate cached artifacts under `build/v4_smoke/compiler_O<level>`. Compiler
flags participate in cache identity. The executable smoke harness keeps its
existing optimization settings.

The executable gate compiles the emitted modules with clang and checks results,
not just LLVM substrings: Fibonacci/Collatz returns 166; storage, sibling scopes,
loop exits, numeric operations, and short-circuit cases return 42. The latter
include an aborting RHS, a third call argument, and exact `A`, `B`, `C`, `D`
line ordering through call arguments and ordinary binary operands. MIR retains
short-circuit ownership and captures earlier operands before a later CFG split.
Numeric emission follows TY's common operand type with widening conversions,
floating comparisons, and unsigned comparison/division/remainder opcodes.
Resolved return, local/assignment, and fixed call-argument types also determine
numeric conversions; contextually floating integer literals use floating LLVM
syntax. MIR snapshots validate and restore before each native program executes,
with byte-identical module output after restoration. Ordered CFG captures keep
the original child IDs as leaves and evaluate later clones, preserving the
snapshot's child-before-parent invariant. Build-tool checks prove warning-only
programs execute and errors stop before the next lowering stage. Native numeric
pointer-write coverage also checks truncation to `tiny` and widening on read.

MIR callable accessors now describe ordinary tasks and declared impl bodies.
TY validates impl method identities; MIR does not reach into HIR to recover
them. LLVM headers, parameter stores, return types, and fixed argument
conversions use these accessors. The native gate executes scalar associated
methods with reordered named arguments and an integer-to-float conversion.
Ordinary signature lookup stays separate for returned-loan contracts. Impl
borrowed returns receive an explicit unsupported-contract diagnostic; generic
facts still describe declared types and do not monomorphize an impl.

This is a partial backend checkpoint. Owned word values have a focused native
path described below. Aggregate layout, generic monomorphization, general
receiver/lend ABI, aggregate drops and compiler-crate self-hosting remain open. Runtime root initialization will use an explicit
bootstrap compatibility mode; normal root scope continues to follow bible
section 17.4. Cross-target module text is available, but only host linking is
exercised here; the existing FFI metadata checks are not a complete native ABI
proof.

Source loading uses the additive bootstrap `fs::read_checked` helper, which
returns the existing C `result<word,word>` representation. Empty regular files
succeed; open, metadata, seek, read and close failures return errors before any
source/query publication. The legacy bootstrap `fs::read` ABI is unchanged.
Size checks use descriptor metadata (`_fstat64` on Windows), retaining complete
read and trailing-byte checks without a 32-bit `long` size limit.
The C bootstrap captures a `check result` expression once for its
four existing scalar/word result layouts, so its status and selected payload
come from the same evaluation. This includes direct checked-read calls when a
file changes during matching. The temporary borrows the result payload and
adds no allocation or automatic release; general native result ownership and
other result layouts remain outside this bootstrap slice.
The command requires a source `main`; public Codegen APIs can still emit library
modules without one. This helper does not complete bible section 7.7's standard
filesystem API or add a native word-result ABI.
Native linking writes LLVM input into a private temporary directory, separate
from the requested executable path even when it ends in `.ll` or `.LL`.
`--emit-llvm` writes the module to the requested output path.
Both output modes reject paths that name the input source, including canonical
path, symlink, hardlink and filesystem case aliases, before bootstrapping. The
identity check repeats after compilation before output creation; an identity
error stops the command. This prevents accidental source replacement without
claiming atomic protection against concurrent filesystem changes.

Diagnostic snapshot restoration stages a copy of the live diagnostic arena,
applies the v1 overlay in wire order, and publishes only after every allocation
and row succeeds. Failed restoration preserves live bytes and releases staged
arrays. Direct replacements release old children. Checked coordinates reject
negative/overflowing IDs and bound sparse expansion to 65,536 slots relative to
current logical sizes or observed payload rows; dense arenas can grow beyond
that size. Repeated restore and allocation-failure fixtures run under the
existing 1,024 live-array ceiling and 64 MiB memory guard.

The measured before/after results, crate diagnostics, and remaining handoff
contracts are tracked in [BACKEND_CHECKPOINT.md](BACKEND_CHECKPOINT.md).

### Explicit native panic checkpoint

`build_v4.py --panic=abort` emits the closed panic intrinsic (identity 201),
borrows its sized word message, writes its exact bytes to stderr, and aborts.
The default `unwind` policy rejects a retained panic before module emission;
a native unwinder remains pending. Unknown policies fail before source or
output access. Ordinary declarations named `panic` keep ordinary call rules.
MIR v8 records the terminal control facts and rejects v7 atomically. Literal
short-circuit edges select the reachable route while both operands retain
source diagnostics; dynamic conditions preserve both routes.

The isolated `94cb533` checkpoint passed 188 compiler cases, 66 O0/O2/O3
native executions, and eight audit/sanitizer controls. The release branch has
353 registered fixtures and separate CLI, platform, and resource integration
gates; those fresh results remain pending. This checkpoint does not complete
the tier-1 preview.

### Owned word checkpoint (W2)

The build tool uses `v4_codegen_llvm_lower_owned_mir_with_borrow` with the
selected panic policy and the Meiya facts its borrowck stage just produced for
the same MIR (other callers of `v4_codegen_llvm_lower_owned_mir_with_panic` get
a fresh check) before sealing a module. This path
carries sized UTF-8/NUL word
values through locals, ordinary value parameters and returns, assignment,
concatenation, equality, display and the closed read-only intrinsic inventory.
Each returned word owns its bytes; observer inputs are borrowed. Ordinary
lender calls currently require an explicit `lend` of a named place. Borrowed
word returns follow the lend calling convention below; externally supplied
words and callback word contracts remain unsupported.

The current MIR snapshot v10 preserves the lexical statement scopes introduced
in v7 and validates their relation
to bindings, body ranges and closed builtin IDs before publication. The
focused semantic fixture covers shadowing, ordered consume/lend events,
atomic snapshot rejection and exhaustion recovery at 64 MiB/1,024 handles.
Parameters and receivers share the callable's outer declaration scope:
redeclaring them there is rejected for scalar and word values. Nested blocks
may shadow them; leaving the block restores the original binding identity.
Three authored native programs exercise embedded NUL, moves, reassignment,
branch/loop exits and temporary returns under ASan/UBSan and both ownership
audits. Checked scratch-allocation failure and recursive-input admission now
have isolated native controls; the preview still requires the remaining tier-1
features and fresh platform CI.
The dedicated generated-word gate is `python tests/v4_owned_word_codegen.py`.

The W4 `.to_lower()` method borrows its receiver and returns a fresh owned
word using Unicode 17 default lowercase, including contextual FinalSigma.
`.to_upper()` (V3.5's surface, MIR 293) is its pair: Unicode 17 default full
uppercase from `freak_v4_unicode_upper_tables.h` (generated by
`tools/generate_v4_unicode_upper.py`; U+00DF becomes `SS`, U+0390 three scalars),
checked against Python's `str.upper()` by `tests/v4_unicode_runtime.py`.
Closed identity 119 was introduced in MIR snapshot v7 and remains in v10.
Restore accepts v10; earlier versions reject atomically.
The dedicated `python tests/v4_word_lower_codegen.py` gate checks exact Unicode
and embedded NUL output at O0/O2/O3 with both ownership audits and mandatory
ASan/UBSan; `--plain` supplies additional platform evidence. Its 54 focused
semantic, restored-call, loan and editor cases retain 64 MiB/1,024 handles.
Private process/filesystem adapters have separate C runtime probes; typed
`process::arg` and `fs::read` still need their language Result ABI.
The centralized `freakc.v4_native_runtime` inventory determines native link
inputs and benchmark provenance. Root initialization uses an explicit per-file
bootstrap compatibility mode (`build_v4.py --bootstrap-root`); strict language
mode remains the default. In that mode root `pilot` globals become module
globals (scalars and words) and root statements run, with the global
initializers, in a synthetic `freak.module.init` body before `main`; a file
with no `main` builds as a script.

### Aggregate calling convention

Every FREAK-to-FREAK call (abi `""`, so direct tasks, impl methods with a
by-value `self`, associated calls and FREAK task values) uses one internal
convention for shapes, tuples, fixed arrays and routes, and it is the same on
every target:

- **Arguments.** The caller stores the argument value in its own entry-block
  copy (`%abi.arg.<body>.<rvalue>.<index>`) and passes a pointer to it. The
  callee's parameter is `ptr noalias align A dereferenceable(S)`, and the
  callee uses that copy as the parameter's storage, so writes to a by-value
  parameter never reach the caller's binding.
- **Results.** A task returning an aggregate returns `void` and takes a first
  `ptr noalias sret(T) align A dereferenceable(S) %ret`. The caller passes its
  own entry-block slot (`%abi.ret.<body>.<rvalue>`) and loads the value back;
  `give back` stores into `%ret`.
- **Layout.** Body text is target neutral: headers carry an ABI marker, and
  module assembly replaces it with `align`/`dereferenceable` from the
  `freak_target` layout queries for the chosen triple (a zero-sized aggregate
  gets only `align`). Each pointer also gets a `; freak.abi @sym %name size=S
  align=A type=T` note. `check_v4_native_shapes` has Clang fold the size and
  ABI alignment of every noted type on all four `freak_target` triples and
  checks the headers against the notes; sizes are never guessed.
- **Scalars and words** keep their existing direct convention (words are
  handles). `lend` and `lend mut` parameters of any of these types follow the
  lend calling convention below. C ABI (extern and `@extern_callback`)
  aggregates stay fenced by name.

Ownership follows Meiya: passing an aggregate moves it (Meiya rejects a later
use), and a returned aggregate transfers ownership to the caller. Aggregates
may now hold words. Drops come from Meiya's drop plan: a forward init
dataflow over the body gives each owned local an unconditional `Drop` where it
is surely live, a `DropIf` with a runtime flag (`%word.N.live`) only where it
is live on some paths, and nothing where it is surely moved. Locals at one
site drop in reverse declaration order. Drop glue runs in place, through
shapes, tuples and arrays; a route loads its tag and releases only the word
leaves of the case it holds. A partial move (`p.name`, `pair.0`, a word
payload binding in `when` or `check route`) nulls the moved leaves in place,
so the aggregate's later drop and a store that repairs the slot release every
leaf exactly once; stores into word slots, and whole replacement through a
`lend mut self`, release the old value first (`DropSlot`). The operand of `?` on a
`maybe` or `result` carrier is moved on both edges: the error edge hands the
error word to the caller and the continuing edge takes the value, so neither
edge drops the carrier. Codegen fails
closed when the plan does not cover an owned local. A discarded value that
is not a call result and whose drop glue reads memory, an aggregate holding
route words or an owned `dyn D` (a route literal, a shape literal holding a
`dyn D`), spills to an entry-block slot (`%discard.B.R`) and drops there;
other discarded word-owning values (a plain `(word, int)` tuple) are
released straight from the SSA value; a scalar slot projected out of a word-owning call result
(`make("x", 4).n`) is read, then the call's result slot releases the whole
temporary (`examples/drops_temporaries_native.fk`). Still refused by name:
projections of word, list or dyn slots out of temporaries and chains through
an element of a temporary (`native projections of temporaries that own words
are not yet supported`; the projection would move out of the temporary),
repeat fills of words (MIR would have to lower them through `Cloneable`),
aggregates owning more than 256 words (drop glue is unrolled per leaf), and
`result<word, word>` carriers inside route payloads. Projections of call results (`f(x).y`, `f(x).0`, `f(x)[i]`) lower
through the sealed MIR `Project` / `ProjectIndex` unary facts with bounds
checks. Program: `examples/agg_abi_native.fk` (exact output, exit 42); the
word-owning subset is also audited by `tests/v4_owned_word_codegen.py` under
ASan, UBSan and both ownership audits. Drops: `examples/drops_native.fk` and
`examples/drops_try_native.fk`
(early return, reassignment, loops, conditional moves, partial moves and
repair, slot stores, lent receivers, route payloads), run by
`check_v4_native_drops` from `check_v4_native_shapes` and by the same
ownership audits.

### C variadic calls and C-width callbacks

The C call plan in `freak_codegen_llvm` covers the calls a FREAK-signature
shim cannot: a direct call to a variadic extern declaration, and any call
through an extern function pointer whose spelled parameters or return use a
C width (`c_int`, `c_uint`, `c_long`, `c_ulong`, `c_short`, `c_ushort`,
`c_char`, `c_uchar`, `c_bool`).

- **Variadic calls** use LLVM's `call RET (FIXED, ...) @f(...)` form, so the
  backend applies each target's vararg convention (Apple arm64 puts varargs
  on the stack; Win64 duplicates floating varargs in integer registers). Each
  `...` argument takes C's default argument promotions, a TY fact
  (`v4_ty_variadic_arg_c_type`): `bool` and `tiny` zero-extend to C `int`,
  `char` passes as `unsigned int`, `float32` extends to `double`; `int`,
  `uint`, `float`/`num` and raw pointers travel as `long long`,
  `unsigned long long`, `double` and pointers. Words, tuples, arrays, shapes
  and routes are rejected by MIR (`variadic call argument is not C vararg
  safe`).
- **Fixed C-width arguments** narrow through `@freak.cabi.narrow.KEY` (the
  same checked helpers as the declaration shims: out of range fails, never
  truncates) and a C-width result widens through `@freak.cabi.widen.KEY` by
  its signedness. Body text stays target neutral: `$T.KEY$`, `$P.KEY$` and
  `$R.KEY$` markers become the target carrier and `signext`/`zeroext` at module
  assembly, which also defines the helpers.
- **Callbacks.** An `@extern_callback` task whose signature spells C widths
  gets a trampoline at the C width that widens each argument, calls the FREAK
  task and narrows the result (checked). Calls through extern function
  pointers (C results, parameters, locals, shape fields, tuple slots, array
  elements, and C-width extern declarations used as task values) take the
  plan above.
- **Still fenced by name:** variadic function pointer types and variadic
  extern task values (`native C variadic function pointers are not yet
  supported`), variadic `@extern_callback` tasks (TY), C widths in FREAK task
  types, behind aliases or as pointees, `wchar`, and aggregates by value.

`check_v4_native_c_abi` (from `check_v4_native_shapes`) links
`examples/c_abi_native.fk` with real C (libc `snprintf`, `va_arg` readers
with 19 stacked varargs, callbacks both ways), checks the narrowing panics,
and compares every declaration, trampoline and C call site with Clang's own
lowering of the same boundary written in C on all four `freak_target` triples.

### Word bytes at a C boundary

A word crosses into C only as a `lend s: word` parameter of an extern block
member (bible section 16.1). It lowers to two C parameters: `const char*` to
the word's own bytes, then their byte length as C `size_t`, whose width is
`v4_target_c_size_carrier` (the pointer width: 64 bits on all four
registered targets, LLP64 Windows included). The declaration's
FREAK-signature shim (`@"freak.cabi.NAME"`, the same shim the C widths use)
takes the word handle, reads the length through `freak_v4_word_bytes` (a
consumed or foreign handle panics) and passes the handle's data pointer, so
nothing is copied, cloned or dropped. The caller keeps the word: Meiya holds
a shared loan for the call, which ends when the call returns, and the call
site writes `lend w` as for FREAK tasks (fields, list elements and a
forwarded `lend` parameter work). The bytes are UTF-8 and are not
NUL-terminated for C, and an embedded NUL is an ordinary byte, so C must use
the length; the pointer is valid only during the call.

Refused by name: by-value `word` parameters (the help names `lend word`),
`lend mut word` (C must not write the bytes a word owns), word returns, words
behind an alias, `lend word` in `@extern_callback` tasks (C would hand the
callback bytes no word owns) and in extern function pointer types,
variadic declarations with a `lend word` parameter (`native lend word
parameters of variadic C declarations are not yet supported`), and such
declarations as task values. `check_v4_native_c_words` (from
`check_v4_native_shapes`) links `examples/c_words_native.fk` with
`examples/c_words_native_helpers.c` (real C that never calls `strlen`),
compares every declaration and C call site with Clang's lowering of the same
boundary on four targets, checks that the shims never build, clone or drop a
word, and runs 12 named rejections; `tests/v4_owned_word_codegen.py` repeats
the run under the ownership audits.

### Native closures

`build_v4.py` lowers closures in ordinary tasks to native code. The build
driver calls `v4_mir_lower_ty_with_closure_bodies`, so MIR Build lowers each
closure body as its own MIR body (def `closure:<task def>@<offset>#<captures>`,
symbol `freak.closure.<task>.<offset>`) while it lowers the creating task.
Editor and analysis queries keep calling `v4_mir_lower_ty` and see no extra
bodies: analysis MIR lowers each closure body into an unpublished scratch MIR
and keeps only its sealed result, a return-disagreement diagnostic and its
effect summary, so analysis, hover and native builds agree on closure types. The closure body reads HIR, generics and annotations through its
task's signature (`v4_mir_body_context_signature_id`). Its parameters come
first, then one local per capture, whose mode is the sealed MIR fact: `lend`
for `CaptureBorrow`, `lend mut` for `CaptureBorrowMut`, and a value for
`CaptureCopy` and `CaptureMove`. Meiya checks the body with those capture
locals initialized on entry. Closures declare no result. TY infers one from
an arrow body or every `give back` of a block body, from facts it owns
(literals, operators, closure and task parameters, annotated locals in brace
scope, task calls, shape literals and fields), and says `unknown` for the
rest. MIR Build lowers the body against an open result and seals it from the
lowered `give back` values (all of them must agree; no value gives `void`);
disagreeing returns are `Yuuko found closure returns that disagree`, from TY
or from MIR when TY could not type a return. Return coverage then runs again on the
sealed result, so a route without `give back` is `missing return`. The
Closure rvalue carries the sealed type.

- **Value.** A closure value is `{ ptr, ptr }`: the code pointer, then the
  environment pointer. The environment is
  `%"freak.closure.env.<task>.<offset>"`, one slot per capture in capture
  order. A borrow or mut capture's slot is `ptr` (the address of the captured
  storage), and a copy or move capture's slot holds the value. Each env type
  gets a `; freak.layout` note, which `check_v4_native_closures` checks against
  Clang on all five targets.
- **Placement.** The environment is an entry-block `alloca` per closure
  expression in the creating frame, filled where the closure is created. That
  is sound only because the value never leaves the frame: codegen accepts a
  closure value only as a local's initializer (a closure expression or another
  closure local) and as the callee of a call. Reassigning a closure local,
  storing a closure in a tuple, array, shape or route, passing or returning
  one, and calling a closure expression directly are refused by name. A heap
  environment with a drop is the follow-up for escaping closures.
- **Calls.** `Callable`, `MutCallable` and `OneShot` calls share one path:
  extract the two pointers and call the code with the environment first
  (after an sret slot), then the arguments in the FREAK aggregate convention.
  Meiya enforces the doctrine (shared borrows, exclusive `mut` access, OneShot
  consumed on its first call); codegen does not re-check it.
- **Words.** A borrowed word capture is a pointer to the owner's slot, and the
  owner keeps and drops the word. A word parameter crosses like a task's: the
  closure body owns it and its drop plan releases it; a word result is the
  caller's. Moving or copying a word into an environment, `mut` captures of
  word-owning values, and word-bearing aggregate parameters or results are
  refused by name until the closure-environment ownership contract can drop
  them.
- **Nested closures.** Parse records closures nested in a closure body, HIR
  returns the innermost closure at an offset, and MIR Build lowers a nested
  closure through its task's context signature: its symbol extends the outer
  one (`freak.closure.<task>.<outer>.<inner>`) and its environment is an
  `alloca` in the outer closure body's frame. A nested closure's parameters
  shadow outer names in the outer closure's capture scan. A closure may
  capture a closure by borrow, copy (Callable is Copy), `mut` or `move`;
  Meiya refuses a MutCallable call through an immutable lend and keeps a
  captured closure's loans live through its holder.
- **Generic closures.** A closure in a generic task is lowered once per
  instance, inside that instance's body: TY's closure type gets the
  instance's substitution, and the body is lowered under it, so every
  parameter, capture, local and result is concrete. The symbol names the
  instance (`freak.closure.apply<int>.541`; nested ones extend it). The
  template's closures are never emitted (codegen keeps `native generic
  closures need a monomorphized task body` for a template body), and a
  generic task nobody calls emits no closure. Meiya checks the template for
  every type argument and each instance with its concrete types, so a
  borrowed `T` capture cannot be given back by value, and an instance whose
  `T` is `word` meets the word fences above.
- **Effect summaries.** A `mut` closure writing loan-bearing captured storage
  is checked against its lowered body (`v4_mir_closure_capture_installs_loan`):
  a write that can install a loan (a loan-bearing place rooted at the capture,
  `lend mut` of one, a nested `mut` capture) is refused; a write to a
  lend-free leaf is allowed, and runs natively now that aggregates hold
  loans (see "Aggregate lend slots"). Mutating receiver calls on such
  captures stay refused, and no summary yet transfers an installed loan to
  the caller's borrow state.
- **Also named:** parameters without declared types, closures whose parameters keep a C ABI (C aliases,
  task function types; no body is lowered), value captures of other owned
  carriers such as scalar sums, closure bodies that use scalar sums or system
  intrinsics, and closure types inside other types. Meiya also refuses two
  calls of the visible OneShot binding in a single statement, and a call
  in a loop of a OneShot bound outside it. A visible closure
  binding shadows a task of the same name at call sites. Closures inside impl
  methods do not reach codegen yet: MIR finds no TY closure type for a body
  without an ordinary signature and reports the call's arity instead.

Programs: `examples/closures_native.fk` (exact output, 23 closure bodies,
`valgrind` clean), `examples/closures_nested_native.fk` (exact output, 28
closure bodies, 7 nested, word parameters and results, `valgrind` clean) and
`examples/closures_generic_native.fk` (exact output, 22 closure bodies over
17 instances, `valgrind` clean). `check_v4_native_closures`,
`check_v4_native_closures_nested` and `check_v4_native_closures_generic` (run
by `check_v4_native_shapes`) build and run them, check every environment
layout and the aggregate ABI notes on five targets, check each nested
environment sits in its outer closure's frame, check that each generic
closure is named by a defined instance and that no template closure is
emitted, and check 18, 7 and 7 rejected cases.

### Aggregate lend slots

A loan stored in a tuple, shape field, route payload or generic instance
slot (`(lend mut ship, 0)`, `Slot { r: lend mut ship }`, `Box<lend mut
Ship>`) over a scalar or a fixed layout (shape, tuple, fixed array, route) is
a `ptr` in the aggregate's LLVM type and layout note, like a lend local. It
is read and written through, passed and destructured with its aggregate,
and never dropped: the aggregate does not own the loan's storage, even when
that storage owns words. The pointer is indirection (bible 17.4), so a type
may hold a loan of itself (`route Chain { End, Link { next: lend Chain } }`);
codegen restarts its by-value cycle check at the loan, as it does at a list
element. Meiya proves each loan. A loan enters an aggregate
only where the aggregate is declared, so its source is visible there and
outlives the aggregate. Storing a loan into existing aggregate storage
(`holder.0 = lend mut b`, `outer = inner`, a route reassigned) is refused by
name (`native writes that store a loan into existing aggregate storage are
not yet supported`), because Meiya does not yet end a loan with its source's
block. Word, list, map and dyn loans in slots, and lists and maps whose
elements hold loans, stay named. Program: `examples/lend_slots_native.fk`
(exact output, `valgrind` clean, also audited by
`tests/v4_owned_word_codegen.py`), run by `check_v4_native_shapes` with 12
`NATIVE_LEND_SLOTS_REJECTED` cases.

### Generic instances (monomorphization)

Native builds lower one MIR body per generic instance. MIR Build requests an
instance when it lowers a generic call from a non-template body: a generic
task call with its inferred type arguments, or a receiver, operator,
associated or UFCS call whose concrete owner (`Box<int>`) matches a generic
impl (`impl Box<T>`). Instances are queued, then lowered after the source
bodies with the substitution applied to parameters, annotations, associated
owners and constructor heads, so their locals, places and rvalues hold
concrete types. Meiya checks each instance with those types, and drops come
from the drop plan of the instance body. The MIR fact API (freak_mir):

- **Identity.** def `generic:<generic def> with <env>`, env `T=int|U=word`
  in the signature's type-generic order (the impl target's order for a
  method; lifetimes erased). The body name is the LLVM symbol:
  `ident<int>` for a task, `Box<int>::get` for a method.
- **Per call.** A generic task call's op is the instance name; a method call
  keeps its `Box<int>.get` op, which codegen reads as `Box<int>::get`. So the
  substitution survives compaction and snapshots.
  `v4_mir_rvalue_generic_instance_body` and `v4_mir_rvalue_generic_env` read
  it back for a call.
- **Per body.** `v4_mir_body_is_generic_instance`, `v4_mir_body_generic_def`,
  `v4_mir_body_generic_env`, `v4_mir_body_generic_signature_id` (-1 for a
  method instance) and `v4_mir_body_generic_type` (a type of the generic
  signature with the env applied). The `v4_mir_body_callable_*` accessors
  answer with the env applied.
- **Templates.** `v4_mir_body_is_generic_template` is true for a generic task,
  a method of a generic impl, and closures lowered inside either. Templates
  stay in MIR for diagnostics and Meiya; `v4_codegen_llvm_next_emitted_body`
  skips them, so native code emits only instances.
- **Aggregates.** `v4_mir_shape_signature` accepts a concrete generic shape
  instance (`v4_mir_type_is_concrete`), and `v4_mir_shape_field_count` /
  `v4_mir_shape_field_type` give its substituted fields. Each shape and route
  instance gets its own named type (`%"freak.shape.Box<int>"`) and
  `; freak.layout` note, which the layout oracle checks.

Instance generation is linear in the instances requested: each is lowered
once, and repeat requests find it by def. Caps, all named: instance depth 24
(`native generic instances nest too deeply`), 1024 instances per module
(`native generic instance limit reached`, reported once), and 512 characters
of type arguments (`native generic instance types grow too large`, which
stops doubling polymorphic recursion). Also named: a call whose type
arguments cannot all be inferred from its arguments, generic task values,
generic C callbacks (TY's FFI check), and `maybe`/`result` with generic
aggregate payloads. Closures inside generic tasks are lowered per instance
(see "Native closures").

Program: `examples/generics_native.fk` (exact output and exit 22, `valgrind`
clean), run by `check_v4_native_shapes`, which also checks that every
instance symbol in `NATIVE_GENERICS_SYMBOLS` is defined once, that no
template is emitted, and that every instance layout reaches the oracle on
five targets, plus the `NATIVE_GENERICS_REJECTED` cases.

### Lend calling convention

`lend` and `lend mut` parameters of FREAK-to-FREAK calls (abi `""`) pass the
address of the caller's place, on every target:

- **Pointees.** Scalars (`int`, `uint`, `tiny`, `num`, `float`, `float32`,
  `bool`, `char`), shapes, tuples, fixed arrays and routes. A shared `lend`
  of a `word` keeps the word handle convention (the handle is the loan); a
  `lend mut` word is the address of the caller's word slot.
- **Arguments.** The caller passes the address of the named place it lent
  (`lend mut r.size`, `lend xs[i]` with its bounds check, a lent parameter
  forwarded onward). Nothing is copied, and the callee uses that address as
  the parameter's storage, so every write through `lend mut` lands in the
  caller's place. Lent receivers (`lend self` / `lend mut self`) are the same
  pointer.
- **Attributes.** `ptr nonnull align A dereferenceable(S)` for `lend` and
  `ptr noalias nonnull align A dereferenceable(S)` for `lend mut`, from the
  same ABI marker as aggregates. The note gains `pass=lend` or
  `pass=lend_mut`, and `check_v4_native_shapes` checks that each pointer's
  `noalias`/`nonnull` agree with the note (a by-value or `sret` pointer has
  `noalias` and no `nonnull`; a shared loan never has `noalias`).
- **Borrowed returns.** `-> lend 'a T` and `-> lend mut T` return the
  address of the place the returned loan names (`give back lend a`,
  `give back lend mut r.origin`); a returned shared word loan is the handle.
  A local bound to such a result, or to `lend q`, is that address too, so
  reads, field writes and onward lends go through it.
- **Ownership.** A loan owns nothing: the callee never drops a lent place.
  Assigning a whole `lend mut word` releases the caller's old word first.
  Meiya tracks the loan a borrowed return carries back to its arguments. A
  resolved method call whose declared result is plain data (scalars, or
  shapes, tuples, arrays and routes of them) carries no loan, so its
  receiver's loan ends when the result is bound; other calls keep their
  signature proof.

Refused by name: lend parameters across the C ABI (`extern`,
`@extern_callback`, `native lend parameters across the C ABI are not yet
supported`) other than `lend word` on extern declarations (word bytes at a C
boundary, above), lend-typed parameters written as a type rather than a mode,
lend locals other than value bindings of a loan, task value types with
lend parameters (`native task values with lend parameters are not yet
supported`), `lend mut` of a module global and other lend pointee types. Meiya refuses an exclusive loan rooted at a shared `lend` parameter
(`lend mut p.x` passed on, or `push` on a lent list).
Word-slot stores and whole replacement through any loan release the old
value first, through the drop plan's `DropSlot` row. A borrowed return never takes a temporary as its source: MIR names `lend
make_word()` (`lend source must be a place`). Program:
`examples/lend_abi_native.fk` (exact output, exit 0), also audited by
`tests/v4_owned_word_codegen.py`; eleven named rejections are in
`check_v4_native_shapes`.

### Dyn doctrines (lend slice)

A `lend w: dyn D` / `lend mut w: dyn D` parameter of a FREAK task is a fat
pointer `{ ptr data, ptr vtable }`, on every target:

- **Vtables.** MIR Build seals one constant vtable per (concrete type,
  doctrine) pair a module erases (`v4_mir_dyn_vtable_*`), the coercion
  point of each erasure (`v4_mir_dyn_erase_vtable`), and each doctrine a
  vtable or a dyn call uses (`v4_mir_dyn_doctrine_*`), so a module that only
  dispatches still defines the vtable type. Codegen never looks up
  an impl. The layout is the bible's (section 1.6): `i64 type_id, i64 size, i64
  align, ptr drop, ptr clone`, then one `ptr` slot per doctrine method in
  declaration order. Size and alignment come from freak_target at module
  assembly (target-neutral `$freak.dyn.layout T$` markers). `drop` runs the
  type's drop glue in place, and `clone` is null. Each vtable carries a
  `; freak.vtable @sym type=T size=S align=A type_id=N` note, and its struct
  type carries the usual `; freak.layout` note.
- **Erasure.** `lend p`, `lend mut r.size` or `lend xs[i]` passed for a dyn
  parameter pairs the place's address (the lend ABI's address) with the
  vtable symbol. Shapes, routes, tuples, fixed arrays and scalars can be
  erased if they hold no loans. A dyn parameter forwarded onward
  (`report(lend u)`) passes its own pair. A `lend mut` erasure of a shared
  `lend` parameter, or of a field or element of one, is refused (`native dyn
  erasure cannot lend mut through a shared lend`).
- **Calls.** A dyn method call is a MIR `Call` whose op is `dyn D.m`, with a
  sealed slot fact (`v4_mir_dyn_call_slot`). It lowers to an `extractvalue`
  of data and vtable, a `getelementptr` to slot `5 + k` and an indirect call
  with the data pointer first. That is exactly what the impl's `lend self` /
  `lend mut self` body takes, so the lend ABI, word results, aggregate
  arguments and `sret` results all apply unchanged. MIR checks the doctrine
  method's receiver mode against the loan: `dyn method takes self by value`
  and `dyn method needs a lend mut receiver`.

Refused by name: lend-typed dyn parameters (`w: lend dyn D`, as the lend
ABI row refuses type-form parameters; type-form `lend dyn D` locals are
native), dyn loan results, dyn across the C ABI, generic doctrines, erasure
of module globals or of values that hold loans. Generic methods make a
doctrine non-object-safe in TY. Program: `examples/dyn_native.fk` (exact
output, exit 234), run by `check_v4_native_dyn` from `check_v4_native_shapes`
with the layout oracle, the vtable oracle (note, constant and Clang agree;
tampered sizes, slot orders and foreign impl slots fail) and Clang assembly
on five targets, a dispatch-only module, five formerly refused programs
that now run, and 17 named rejections. The `freak.dyn.` and `freak.vtable.`
symbol prefixes are reserved.

### Owned dyn values

An owned `dyn D` is the same `{ ptr data, ptr vtable }` pair, but its data
points at a heap box the value owns:

- **Boxing.** MIR Build wraps each owned erasure in an explicit `DynBox`
  rvalue (`v4_mir_unary_dyn_box`) wherever a concrete value meets a `dyn D`
  slot: local init, assignment, call and method arguments, returns, shape
  and route fields, list literal elements and `push`. Its vtable is sealed
  from MIR content like a lend erasure's. Codegen evaluates the operand,
  allocates a box of the concrete type's size (`@freak.dyn.alloc`, libc
  `realloc`; failure panics with `dyn allocation failed`) and moves the
  value in.
- **Moves and drops.** Meiya treats owned dyn values, and shapes, tuples,
  arrays, routes and lists that hold them, as owned storage. The sealed
  drop plan places local drops (`Drop`, `DropIf` under a runtime flag),
  replacement drops and `DropSlot` stores into dyn fields and list
  elements. A discarded `DynBox` temporary has no local drop row; codegen
  places its cleanup at the expression statement. A drop calls
  `@freak.dyn.release`, which skips a null box, calls the vtable's drop
  entry (header slot 3) on the box and frees it. Module assembly defines
  the allocator and the release only when emitted code called them, as
  recorded while bodies, vtable drop entries and list helpers are
  generated. So a module that only lends a type holding owned dyn values,
  directly or through lists, still defines the release and the list drop
  helpers its vtable drop entry reaches. A partial move out of a dyn field
  nulls the pair in place.
- **Where they live.** Locals, by-value parameters, results, shape, tuple,
  fixed array and route payload slots, `List<dyn D>` elements and generic
  instances. The bible has no `Box`: an owned dyn is itself the box, and a
  user `shape Box<T>` instance `Box<dyn D>` holds one like any field.
- **By-value `self`.** The vtable slot of a by-value `self` method is a
  private shim `freak.dyn.self.T::m(ptr data, ...)`: it hands the boxed
  value to the impl (by address for aggregates, loaded for scalars) and
  frees the box. MIR refuses such a call through a loan. The shim calls
  libc `free`; module assembly declares it when no other runtime of the
  module already has, so a module that only borrows dyn values of such a
  doctrine still links, and may not declare `free` of its own.
- **Loans.** An owned dyn local, field or list element lends onward as the
  pair itself (`lend a`, `lend mut h.u`, `xs[i].m()`), and type-form
  `pilot w: lend dyn D = lend a` locals hold the loan.

Refused by name: `for each` over `List<dyn D>` (items are copies, and the
vtable's clone is null), by-value reads of list elements, dyn values in
`maybe`/`result` carriers, maps and sets, `Shared<dyn D>`, task values and
closures. A discarded aggregate literal holding dyn values spills to a slot
and drops like a local. Program:
`examples/dyn_owned_native.fk` (exact output, exit 0, valgrind clean), run by
`check_v4_native_shapes` with the layout, ABI and vtable oracles (shim slots
included) and Clang assembly on four targets plus 11 named rejections; it is
also pinned by `tests/v4_owned_word_codegen.py`, and
`tests/v4_safety/cases/dyn` holds 36 safety cases.

### Native lists

`List<T>` is an owned heap value. Every list is one header,
`%"freak.list.header" = type { ptr, i64, i64 }` (data, length, capacity),
emitted as a named record with a `; freak.layout` note that the layout
oracle checks on all five targets. Elements are stored by value in a
buffer typed per element type (`getelementptr T`), with no boxing and no
type-erased pool:

- **Elements.** Scalars, words, task and raw pointers, lists, and native
  shapes, tuples, fixed arrays and routes (including ones that own words
  or lists).
- **Lists inside other types.** A list is also a shape field, a tuple or
  fixed-array slot, a route payload field, a list element
  (`List<List<T>>`, nested to depth 32) and a field of a generic shape
  instance (`Bag<int>` with `items: List<T>`). Its header is one owned slot
  of the aggregate: `b.items.push(v)`, `g[i].push(v)`, `g[i][j]` and
  `lend mut pair.0` reach it through the ordinary field and checked index
  places, a move out of a field or element nulls the slot (an empty
  header), and the aggregate's drop glue calls the list's element helper,
  so inner lists and their words are released before the outer buffer is
  freed. Meiya projects a loan of `b.items` or `g[0]` onto its owner, so a
  push on, store into or exclusive loan of the owner (or an overlapping
  element) waits for it. A tuple destination gives a `[]` slot its type,
  through nested tuples too (`(([], 1), 2)`). A shape whose list field no
  emitted body touches still gets the list header type and its layout;
  only the list runtime waits for executable list use.
  A list is indirection (bible 1.5), so a type may hold a list of itself
  (`shape Dir { subs: List<Dir> }`, `route Tree { Node { kids:
  List<Tree> } }`, generic `Node<T>`), directly or through another type
  (`shape Party { members: List<Member> }` with `shape Member { sub:
  Party }`): the native type check leaves a type whose check is in
  progress to that check, restarts by-value cycle tracking at each list
  boundary (shapes that hold each other by value stay refused), and every
  drop and clone helper recurses through its list's own helper.
- **Operations.** A literal allocates exactly its length (`[]` is the empty
  header; a typed destination gives `[]` its type and narrows numeric
  elements). `xs.push(v)` takes a `lend mut` of `xs` and moves `v` into the
  slot `@freak.list.push_slot` opens, doubling the capacity from 4 with
  overflow checks. `xs[i]`, `xs.get(i)` and `xs[i] = v` are one checked
  `Index` place: past the length they panic with V3's wording,
  `index i out of bounds (len n)` (exit 101). `xs.length()` and
  `xs.length` read the header through a shared loan. Indexing a `word`
  element moves it out (the slot is nulled, as for fixed arrays), and a
  store releases the old element first (`DropSlot`). `xs[i] = rhs` forms
  the checked element address before `rhs` runs, so Meiya refuses an `rhs`
  that lends `xs` exclusively or moves it (a push could reallocate the
  buffer under the store); `xs[i] += v` reuses the read's checked address.
  `xs.pop()` (MIR list identity 414, V3.5's surface) takes a `lend mut`,
  shortens the length by one and moves the last element out (no clone); an
  empty list panics with `index -1 out of bounds (len 0)`. Two pops of one
  list in one statement are two overlapping exclusive loans, which Meiya
  refuses. Evidence: `examples/list_pop_native.fk`.
- **`for each`.** The loop lends its source (decision 3): MIR lowers
  `for each x in xs` to a shared loan `_for_each_source`, an index local
  and a `LoopItem` over both, so a body that pushes, stores into, or lends
  `xs` mutably is a Meiya error. A temporary source is owned by the loop
  and dropped after it. Each item is the walker's own copy: word leaves
  are cloned by path, and an element holding lists or route words is
  copied by a private helper, `@"freak.list.clone.T"(ptr)`, which gives a
  list a fresh buffer of copied elements and clones a route's leaves for
  the case its tag names. Tuple and sequence patterns bind from the item.
- **Sequence patterns.** A `when` arm `[a, b]` over a list matches a list
  of exactly that length (`[]` matches an empty one): MIR tests
  `length() == N` through the same shared loan as `xs.length()` before
  any element read, so a list of another length falls through to the
  next arm. A `pilot [a, b] = xs` or `for each [a, b] in rows` destructure
  reads the first elements through checked index places (a shorter list
  panics).
- **Ownership.** Lists are Move types in Meiya's drop plan. Their drop glue
  is one private helper per element type, `@"freak.list.drop.T"(data,
  len)`, which releases each element's words and then frees the buffer.
  Lists cross FREAK calls by value (the aggregate convention: a caller copy
  the callee owns, `sret` results) and as `lend` / `lend mut` (the caller's
  header). The buffer comes from libc `realloc`/`free`, the allocator the
  native runtime itself uses; allocation failure panics with
  `list allocation failed`.

- **`maybe`/`result` elements.** A carrier is an element by value, as a
  carrier local is (bible 7.4). The MIR sum proof admits it in exactly
  four list positions: an `Index` place over a list of exactly that
  carrier, a `UsePlace` read of one, a `LoopItem` over a shared list loan,
  and the item `push` moves in; a call it checks may also take a `lend` /
  `lend mut` list argument. Reading `xs[i]` moves the element out (a
  carrier is not Copy, even `maybe<int>`) and leaves the zero carrier, so
  the list's drop skips it and Meiya refuses the list afterwards. The
  element drop helper releases a carrier's one word field (an inactive
  payload is zero), a `for each` copy clones that field only when it holds
  a word, and `xs[i] = v` releases the old word through `DropSlot`. A
  carrier type reached only through a list (`List<result<char, word>>`
  with no carrier value in any body) still gets its type definition.

Refused by name: list operators (including equality of aggregates that
hold lists, and carrier element equality), moved list captures, task
values with list parameters or results, repeat fills of lists (bible 1.15
asks `Cloneable` of a non-Copy repeat value, and V4 gives `List` no
`Cloneable`), carrier elements whose payload is an aggregate owning words,
another carrier, a Shared handle or a loan (element glue has no handle
retain or release), and user declarations of `realloc`/`free` in a module
that uses lists. Programs: `examples/lists_native.fk` (exact
output, exit 0, and an out-of-bounds panic run; fifteen named rejections)
and `examples/lists_nested_native.fk` (exact output, exit 0; the layout
oracle sees the list-holding shapes and route, each clone and drop helper
is defined once, and an outer drop helper calls its element's helper
before `free`; `NATIVE_NESTED_LISTS_REJECTED`), both in
`check_v4_native_shapes` and audited by `tests/v4_owned_word_codegen.py`,
`examples/lists_unused_shape_native.fk` (a list field with no list
use: the header layout is present and no `freak.list.` runtime symbol is
defined or declared), and `examples/lists_sums_native.fk` (exact output,
exit 0; carrier layouts on four targets, each element drop helper
releases the carrier's word field before `free` and each clone helper
skips an empty one; `NATIVE_LIST_SUMS_REJECTED`).
MIR also
refuses control flow inside any index operand (`xs[f()?]`,
`xs[pick(a and b)]`) until index operands are wired (#274).

### Native maps and sets

`Map<K, V>` and `Set<T>` are owned heap values with one header,
`%"freak.map.header" = type { ptr, i64, i64, ptr, i64 }` (entries, length,
capacity, index, slots), emitted as a named record with a `; freak.layout`
note that the layout oracle checks on all five targets. Entries are stored
by value in a dense buffer (`{ K, V }`, or `{ T }` for a set) behind an
open-addressed index of entry numbers with linear probing, kept at least
twice the length (8 slots at first). Entry growth reuses the list helpers.
Removal moves the last entry into the freed one and closes the freed index
slot by backward-shift deletion, so it costs one probe cluster, never an
index rebuild; the buffer order is not insertion order after a removal,
which no operation exposes.

- **Keys and values.** Keys are `word` (hashed with FNV-1a over the bytes,
  compared by content), `int`, `uint`, `tiny`, `char` and `bool`. Values are
  scalars, words, and native shapes, tuples, fixed arrays and routes.
- **Operations.** `Map::new()`, `Set::new()` and `{}` need a typed
  destination; in a literal a later duplicate key wins. `m[k]` is a checked
  `Index` place: a missing key panics with `map key not found` (exit 101),
  and `m[k] += v` or `m[k].f = v` update the entry in place. `m[k] = v` is
  `m.set(k, v)`: insert or replace, moving key and value in and dropping the
  old value. `m.get(k)` gives back `maybe<V>` holding a fresh copy (words
  are cloned). `m.remove(k)` gives back `bool`; a missing key leaves the
  map untouched. `length()` and `.length` read the header. A set has
  `add` (a duplicate is dropped), `contains`, `remove` and `length`.
- **Control flow.** Literal keys and values may hold `and` / `or` and `?`,
  typed or inferred: MIR wires them like list elements, so entries run in
  order, a skipped operand never runs and a `?` that propagates stops the
  entries after it. Lookup keys, `set` / `add` arguments and `m[k] = v`
  values still refuse control flow by name (`control flow inside a map key
  is not yet supported`); codegen refuses an and/or entry MIR did not wire.
- **Loans.** A lookup lends its word key. `set`, `add` and `remove` take a
  `lend mut` of the receiver and the reads a `lend`, so a lend of `m[k]` is
  a loan of the map: Meiya refuses an insert, a remove or a move of the map
  while it lives, and an entry store whose right side lends the map
  exclusively (`Meiya refuses to change a map while one of its entries is
  assigned`).
- **Ownership.** Maps and sets are Move types in Meiya's drop plan. One
  private helper per map type, `@"freak.map.drop.Map<K,V>"`, releases the
  key and value words and then both buffers. They cross FREAK calls by value
  and as `lend` / `lend mut`, also through generic instances.

`for each` over a map is refused by name: the bible gives `Map` no
iteration order. Also refused by name: maps and sets inside other types,
`num`, `float`, shape and tuple keys, `maybe`/`result`, list, map and set
values, `get` of aggregates that own words, map and set operators, maps and
sets at a C boundary (codegen's C surface walker fences them by name, also
inside an extern function pointer type), and user declarations of
`freak.map.` helpers or the memmove and memset intrinsics.
`keys`, `values`, `pairs`, `merge`, `get_or`, `Map::from` and the set
algebra stay missing methods. Program: `examples/maps_native.fk` (exact
output, exit 0, and a missing-key panic run) and
`examples/maps_control_native.fk` (each probe prints when it runs) in
`check_v4_native_shapes`, both also audited by
`tests/v4_owned_word_codegen.py`; 27 named rejections.

### Native Shared and Weak

`Shared<T>`, `Weak<T>` and the `SharedMut<T>` guard are each one `ptr` to a
counted box, `%"freak.shared.box.T" = type { i64, i64, i64, T }` (strong,
weak, borrow, payload), with a `; freak.layout` note per payload type that
the layout oracle checks on all five targets. The counts live in the native
runtime (`freak_v4_shared_*` in `freakc/runtime/freak_llvm_runtime.c`) and
are atomic, because bible 7.18 calls `Shared<T>` atomic:

- **Counts.** strong counts `Shared` handles plus live views and guards;
  weak counts `Weak` handles plus one reference held by all strong ones.
  `Shared<T>::new(v)` allocates the box with strong 1 and weak 1 and moves
  `v` in; `clone` adds a strong reference and `downgrade` a weak one. When
  strong reaches 0 the payload's drop glue runs once in place and the
  implicit weak reference goes; when weak reaches 0 the box is freed.
  `upgrade` adds a strong reference only while strong is above 0, so it
  answers `maybe<Shared<T>>`. Cycles of `Shared` leak by design (bible 4.4).
- **Borrow state.** borrow is the number of live readers, or -1 for one
  writer. `pilot v = s.borrow()` is a `lend T` at the payload: it begins a
  read (a runtime panic, `Shared value is already mutably borrowed`, exit
  101, if a guard is live) and holds a strong reference. `borrow_mut()`
  answers `err` on any live read or write, else a guard; a guard projects
  to the payload (`g.hp = 1`). `get_mut()` answers a `lend mut T` only when
  strong and weak are both 1 and nothing is borrowed (no other owner and no
  `Weak` that could upgrade during the loan, amended in bible 4.4).
- **Meiya.** Handles are Move types in the drop plan; a view binding and a
  guard are owned there too, so their drop ends the read or the write and
  releases their strong reference. Results of `clone`, `downgrade`,
  `upgrade` and `borrow_mut` keep no loan on the receiver. `borrow_mut`
  lends its receiver shared (the runtime guard carries the exclusivity, as
  in bible 4.4's example on an immutable binding); `get_mut` lends it `lend mut`.
  A view's loan is conservative: it stays live to the end of the task, so
  examples take views in small helper tasks.

Handles cross FREAK calls by value and as `lend` / `lend mut`, and ride in
`maybe` / `result` carriers (`upgrade`, `or else`, user returns). A carrier
drop releases only its `Some` or `Ok` handle, so a result holds a handle
only in `Ok`, beside an error that owns nothing. Guard and view projections
are borrowed storage inside the box: Meiya refuses to move a field out of a
guard (`Meiya refuses to move out of a SharedMut guard`) or out of a view
(a lend holder); copy, lend or store a replacement instead. Refused by
name: handles in a result's `Err`, a handle in `Ok` beside an owned error,
views of a payload whose loan is not an address (`Shared<word>`), payloads
owning more than 256 words (the drop helper releases each one), handles inside other types (shape fields, list elements,
`Shared<Shared<T>>`, generic arguments such as `Box<Shared<int>>`), Shared
values inside generic instances, `maybe`/`result` payloads in a box, loans
of a guard, whole reads of a view (read it through its fields), a borrow
not bound by its own `pilot`, and user declarations of the runtime entry
points. Program: `examples/shared_native.fk` (exact output, exit 0, and a
panic run) in `check_v4_native_shapes`, also audited by
`tests/v4_owned_word_codegen.py`; nineteen named rejections and the
`shared` area of `tests/v4_safety`.

### wasm32 target (Web lane W1 to W3)

`wasm32-unknown-wasip1` is the fifth `freak_target` record and the first
32-bit one: pointers are 4 bytes, `c_long` is 32 bits, and `i64` and `double`
keep 8-byte alignment. FREAK's own types do not change: `int` stays `i64` and
words stay `i64` handles, so the same Runtime MIR lowers to both widths. Two
places meet C's `size_t` and get target-specific lowering on a 32-bit target:
list helpers call `realloc` through `@freak.libc.realloc` and raw `alloc`
calls `calloc` through `@freak.libc.calloc`, which answer null (the
out-of-memory panic) for a request `size_t` cannot hold, and extern
declarations that spell `c_size`, `c_isize`, `usize` or `isize` get the
ordinary C-width shim with checked narrowing (a FREAK task spelling them is no
C boundary and keeps its own plan). Pointer-width facts are sealed with the
plan, so module queries never consult MIR or TY. Callbacks and variadic calls
with those aliases, C function pointer types that spell them at any depth
(in a signature, a local or an expression), the aliases behind a raw
pointer, a user alias, an aggregate or a field of a shape behind a pointer
(TY would load and store them as 8 bytes), the aliases as a raw memory type argument (`size_of`, `align_of`,
`zeroed`, `null`: TY's carrier would answer 8), and references to such a declaration that are not direct calls,
fail closed by name until the JS bridge row.

```
python src/compiler/v4/build_v4.py hello.fk -o hello.wasm --target wasm32-unknown-wasip1
node --no-warnings src/compiler/v4/wasm/run_wasi.mjs hello.wasm
```

The module links the V4 core runtime with `freakc/runtime/wasi`, a
freestanding platform layer over WASI preview 1 imports: a size-class allocator on linear
memory, stdio with buffered stdout and a printf subset whose `%g` is exact
(round-half-even on the binary value, like glibc), a correctly rounded
decimal and hexadecimal `strtod` (for bootstrap `word_to_num`), `exit`/`atexit`, and
argument setup from `_start`. No wasi-libc or sysroot is involved; the
headers in `wasi/include` rename every libc function except the allocator
and `mem*` to `freak_pal_*`, so a FREAK `task open` cannot replace the
runtime's own file calls. Files go through WASI preopens (W4 runtime
half): a path resolves against the granted directory with the longest
matching prefix, a relative path against the `.` grant, and a path no grant
covers fails like a missing file, so `fs::read` behaves as it does natively
inside the grant. Files open read-only, the one mode the V4 runtime uses.
`getenv`, `clock_gettime`/`time` and `getentropy` read the WASI environment,
clocks and `random_get`; no V4 std surface reaches them yet (tier 4 std).
`run_wasi.mjs` grants nothing by default: `--dir PATH[::GUEST]` preopens a
directory and `--env NAME=VALUE` sets a variable. The parts of the V3 runtime that V4 code still calls (the
owned-word registry, byte words, `freak_word_to_int`, `freak_word_to_num`, Shared boxes) are
extracted from `freak_runtime.c` and `freak_llvm_runtime.c` at build time by
`wasm_target.py`, so they cannot drift from the native copies, and the
native runtime inventory is untouched. Clang 18+ with `wasm-ld` (lld) is
required; the link uses `--fatal-warnings`, so a C declaration whose
signature disagrees with the runtime fails to link instead of trapping.

`tests/v4_wasm_parity.py` (CI job "V4 wasm") builds every example natively
and as wasm and requires the same exit status, stdout and stderr under Node,
plus generated number-formatting, `word_to_num` (decimal and hex), FREAK task value and `fs::read`-through-preopens programs (the last run in a
fixture directory, granted `.` and its absolute path), and a C probe linked against the platform layer alone that pins the
environment, clock, entropy and file behaviour; `indirect_calls` and
`literal_say` are pinned fences (ssize_t callbacks, runtime helpers declared
as `c_isize`), and nine compile-only programs pin the function pointer, user alias, raw pointee, shape field, layout query (`size_of`/`align_of` of `c_size`/`c_isize` and of a shape holding one) and duplicate `@link_name` (`c_isize` vs `c_size`, one symbol) fences; a pinned output line covers the one
right difference, `size_of` of a pointer in `raw_alloc_native`. The lane also holds the W8 size budget: `hello_world.wasm` must stay within 16 KB. The layout and ABI oracles ask Clang about wasm32 on every
host whose Clang has the WebAssembly backend (all but Apple's).

### Persisted interpolation checkpoint (W3)

Expanded-AST-to-HIR lowering decodes each word once into a packed plan. Literal
pieces retain sized UTF-8/NUL bytes; `IDENT(.IDENT)*` display pieces retain exact
component spans. Unmatched or non-path braces remain literal. HIR snapshot v12
adds four closed record families and rejects v10 payloads. TY exposes the stored
plan, and MIR resolves the actual visible binding before lowering borrowed word
and int/num/bool display through balanced owned concatenation.

The three registered interpolation fixtures cover metadata and lexer recovery,
shuffled detached restore, malformed-record atomicity, exhausted-handle recovery,
shadowing, ordered observation/moves and exact diagnostic spans at 64 MiB and
1,024 handles. `word_interpolation.fk` passed O0/O2 with exact 103-byte output,
including NUL, ASan/UBSan and both ownership audits at the reviewed `67598fe`
checkpoint. The generated-word CI gate also includes this program. Seven editor
cases cover component selection, lexical token provenance, binding identities,
generic/nested field definitions, duplicate-field recovery, snapshots and source
invalidation at the same limits. The dedicated resource fixture covers 24
restores, 42-handle growth/shrink/regrowth, constructor boundaries, decoder
conservation and transitive editor invalidation at 9.0 MiB under 64 MiB.
These focused proofs are local; integrated platform checks and cold query/expand
admission repairs remain pending. Native aggregate field layout remains
unsupported, so the complete W3 release row stays open.

### Checked numeric checkpoint

Signed-int64 addition, subtraction and multiplication use internal alwaysinline
LLVM overflow wrappers at every optimization level. Their failure arms call the
original checked helpers with unchanged operands. Other integer operations and
conversions retain checked helpers. Overflow and division by zero produce named runtime errors;
float-to-integer conversions validate range before conversion. The repository
gate `python tests/v4_checked_numeric_codegen.py --snapshot-control` requires
sanitizers and both ownership audits. Its reviewed `13a0991` run covers 141
compiler contracts, 147 native executions at O0/O2/O3 and eight real sanitizer
or ownership capability controls. Fourteen adversarial oracle tests guard exact
outputs, failure status and complete coverage. `--plain` is a separate portability
run; the workflow keeps both modes' work directories and result JSON separate.

The [checked integer runtime report](../../../benchmarks/v4/int_checked_speed.md)
records the actual `d31c096` candidate: the original gate passes 150 native
executions and 141 compiler contracts in each plain/sanitized mode. The new
`tests/v4_int_inline_runtime_bench.py` gate proves 29 dynamic signed and ordered
cases at O0/O2/O3, live hot-loop checksums, real helper-call negatives, optimizer
loop retention and both ownership audits. Plain Linux/macOS/Windows CI retains
matched timings; mandatory Linux ASan/UBSan publishes none. Five local 100M
samples give 4.48x at O2 and 4.75x at O3 against the same checked V4 baseline;
these include guarded process startup/capture/logging and establish only this
workload. Other numeric helpers and overall V3 parity remain open.

MIR restore now reserves checked positive arena growth before retiring replaced
raw children. The reviewed `80520d5` transaction retains malformed/pressure
atomicity, repeated 13-body handle conservation, omitted-file preservation and
sealed-module stability. The numeric gate restores its original 13-body snapshot
at 64 MiB/1,024 handles and verifies the freshly emitted module byte-for-byte.
Hosted integration and platform results remain pending.

### Bitwise operators and scalar conversions (tier 4)

V4 lowers the bitwise surface V3.5 gained in 0.16.1 (bible 1.16) natively.
The lexer reads `&`, `|`, `^`, `~`, `<<` and the compound forms `&=`, `|=`,
`^=`, `<<=`, `>>=` as tokens; `>>` stays two `>` tokens, so nested type
arguments such as `List<List<int>>` still close, and MIR Build reads two
touching `>` as one shift. `0x` / `0b` literals with `_` separators carry
their decimal value in the token (as V3.5's do), must fit in `int`, and are
named when they hold a wrong digit (`malformed number literal: 0xFG`) or do
not fit (`int literal out of range: ...`); `0b` with nothing glued to it is
still zero with the big suffix, and octal stays refused by name. A `|` right
after an operand (a name, a literal, `)`, `]` or `?`) is bitwise OR; a `|`
anywhere else still opens a closure, and `||` / `&&` keep their "spelled
`or` / `and`" diagnostics.

MIR Build splits binary expressions in nine tiers with Rust's order: `or`,
`and`, comparisons, `|`, `^`, `&`, shifts, `+ -`, `* / %`, so `x & 1 == 0` is
`(x & 1) == 0`; `|>` stays V4's loosest operator, so `1 | 2 |> f()` pipes
the whole OR (V3.5 binds the pipe tighter, bible 1.16). The operators are
MIR binary kinds `BitAnd`, `BitOr`, `BitXor`, `Shl`, `Shr` and the unary
`BitNot`; they take `int` on both sides and give back `int`, and any other
operand is named once (`bitwise operators work on int values`). Codegen
emits `and`, `or`, `xor`, `shl`, `ashr` and `xor ..., -1`; a shift count is
masked to its low six bits first (`1 << 65` is 2), so no shift is poison.

The explicit scalar conversions `.to_int()`, `.to_uint()`, `.to_tiny()` and
`.to_num()` convert between `int`, `uint`, `tiny` and `num` (V3's
`int <-> num` cross conversions, bible 7.3), through MIR's `NumConvert` and
the checked numeric runtime: a value that does not fit traps. A conversion to
the receiver's own type gives the value back. `bool`, `big`, `float` and
`float32` have no `.to_num()`, and `word.to_num()` (bible 7.2's
`maybe<num>`) is not native yet; each is refused as a missing method.

Evidence: `examples/bitwise_native.fk` and
`examples/scalar_conversions_native.fk` (exact output, conversion traps,
valgrind clean) in `check_v4_native_bitwise` (masked shifts checked in the
module, 12 `NATIVE_BITWISE_REJECTED` cases) and
`check_v4_native_scalar_conversions` (7 `NATIVE_SCALAR_CONVERSIONS_REJECTED`
cases), both run by `check_v4_native_shapes`; `tests/v4_safety` numeric
cases for masked shift counts, int-only operands, literal range and the
checked `.to_uint()` trap.

### V3.5 0.16.1 additions (tier 4)

`{expr}` interpolation follows V3.5 (bible 1.2): HIR still plans
`IDENT(.IDENT)*` display paths, and MIR Build reads each literal piece's raw
source for a brace body that reads like code (it starts with a name, digit,
`(`, `+`, `-`, `!` or `~`, and every `:` is a `::` between names). HIR lexes
that body on its own token stream at the body's source offset
(`v4_hir_word_expr_stream`), so spans, scopes and moves are the file's, and
MIR lowers it as one expression whose word, int, num or bool value is
displayed like a path. `\{` and `\}` spell literal braces, object-like text
such as `{a: 1}` stays text, an inner string takes the ordinary escapes but
no braces, and an unclosed brace before code is `unterminated interpolation
expression`. A reserved word alone in the braces, and the statement keywords
`done`, `eventually`, `isekai`, `foreshadow`, `payoff`, `sadly`,
`deus_ex_machina`, `NAKAMA`, `TSUNDERE` and `bringing` after `pilot`,
`pilot mut`, `for each` or `task`, get V3.5's "'x' is a FREAK keyword"
error; other keyword-shaped names V4 always admitted stay admitted.

`word.byte_at(i)` (a byte, or -1 outside), `word.code()` (the first scalar,
-1 for ""), `chr(code)` (U+FFFD for a value that is not a scalar; bootstrap
files keep their panicking `chr`), `num.to_fixed(digits)` (digits clamped to
0..20) and `io::write` / `io::write_err` (no newline, flushed) are word
intrinsics with V3.5's runtime results. V3.5's `fs::result_modified_ms` reads
an `fs::stat_checked` result handle, which V4 does not have; it and the other
`fs::result_*` readers are named.

Evidence: `examples/v35_additions_native.fk` (V3.5's output for the same
program, valgrind clean) in `check_v4_native_v35_additions` (exact stdout and
stderr, 13 `NATIVE_V35_ADDITIONS_REJECTED` cases) and four `tests/v4_safety`
cases (diagnostics, bounds).

### `eventually` (tier 4)

`eventually { body }` follows V3.5 (bible 5.7, decision 4);
`eventually if condition { body }` is a V4 addition with no V3.5
counterpart and defers the whole `if` (with its `else` chain). MIR Build registers the body with the scope it
appears in and lowers a copy of it at every exit of that scope, newest
first: falling off the end, `give back` (after the value is computed and
held), `break` and `continue` (the bodies of the scopes they leave). A body
reads names as they are at that exit, and the borrow checker sees each copy
on its own path, so a word the scope gave away is still refused there. Each
copy declares its own locals (`v4_mir_set_relower_window` hides an earlier
copy's). `give back`, `break` or `continue` that would leave a body are
refused as in V3.5; a loop wholly inside a body may use them. `?` while an
eventually body is pending is named (`? under a pending eventually block is
not supported by V4 yet`), and a panic or `process::exit` does not run the
bodies (tier 5, with landing pads).

Evidence: `examples/eventually_native.fk` (the lines `tests/v3_eventually.py`
expects from V3.5, plus `eventually if`; valgrind clean) in
`check_v4_native_eventually` (exact stdout, 7 `NATIVE_EVENTUALLY_REJECTED`
cases) and three `tests/v4_safety` cases.

### Call prefixes (tier 4)

`knowing this will hurt,` (comma optional), `sadly` and `for science,`
(bible 5.1) acknowledge a call. At the start of a statement or a when arm
MIR Build skips the prefix and lowers the call statement after it (`say ...`,
or an expression statement that is a call, not an assignment), so the call
runs exactly as it would bare. Before anything else the prefix is `the X
prefix needs a call after it`; inside an expression the parser names it (`the
X prefix goes at the start of a call statement`). V3.5 accepts none of them.
Requiring a prefix on `@nakige` / `@experiment` callers is tier 5.

Evidence: `examples/call_prefixes_native.fk` in `check_v4_native_call_prefixes`
(exact stdout, 6 `NATIVE_CALL_PREFIXES_REJECTED` cases, valgrind clean),
three misplaced-prefix modes of `prerelease_tier1_surface_sweep_smoke.fk`
and two `tests/v4_safety` diagnostics cases.

### `done` blocks (tier 4)

`{}` and `done` are identical block delimiters (bible 1.2). The lexer emits a
`done` that starts its line as a `}` token over the word, so every later
stage sees an ordinary close. When a file has such a `done`,
`v4_lex_done_header_opens` first walks a scratch token stream with a stack of
open blocks: a line that starts (after any closers) with a header word
(`task`, `if`, `else`, `repeat`, `while`, `for each`, `when`, `training`,
`eventually`, `isekai`, `shape`, `impl`, `doctrine`, `route`, `check`,
`trust`, `deus_ex_machina`), holds no `{` or `=>` and ends outside brackets is
a candidate header. A `done` closes the innermost candidate at its own
indentation, or else the innermost `{`; a `}` forgets candidates above its
brace. The file is then lexed again with an empty-span `{` before the newline
of every closed header. A `done` after code on its line stays a keyword and
the parser names it (`done closes a block only at the start of a line`).

Evidence: `examples/done_blocks_native.fk` in `check_v4_native_done_blocks`
(exact output, 2 `NATIVE_DONE_BLOCKS_REJECTED` cases) and two
`tests/v4_safety` diagnostics cases.

### `isekai` (tier 4)

`isekai { body } bringing back { a, b }` (bible 5.7) starts a fresh world.
MIR Build lowers the body in its own scope with an isekai window
(`v4_mir_set_isekai_window`): locals declared before the block are hidden
from lookups inside its source range, and reading one is `an isekai body
cannot see x from the world it left`. At the body's closing brace, before
its own eventually blocks run, each brought-back name moves into a new local
of the enclosing scope whose definition is its token in the list, so it is
visible from there on. `bringing back` may be left out. An export the body
does not declare, a repeated one, one that already exists outside, a list
that is not a braced name list, and a `give back`, `break` or `continue`
that would leave the body are named; loops wholly inside the body may break.
Closure bodies written inside one are their own bodies and see their
captures as usual.

Evidence: `examples/isekai_native.fk` in `check_v4_native_isekai` (exact
stdout, valgrind clean, 8 `NATIVE_ISEKAI_REJECTED` cases) and two
`tests/v4_safety` cases.

### `foreshadow` / `payoff` (tier 4)

`foreshadow pilot x = value` (bible 5.2) is lowered as the `pilot` statement
after the keyword, and MIR Build marks the new local as set up
(`v4_mir_foreshadowed`, per body). `payoff x` and `payoff { a, b }` check that
each name is a marked binding visible there and lower to nothing. A
foreshadow of anything but one pilot binding, a payoff of an unmarked or
unknown name and a malformed list are named. The compile error for a
foreshadow without a payoff is the tier 5 pairing row; `freak
foreshadow-audit` still reports unpaid debt.

Evidence: `examples/foreshadow_native.fk` in `check_v4_native_foreshadow`
(exact stdout, valgrind clean, 5 `NATIVE_FORESHADOW_REJECTED` cases) and two
`tests/v4_safety` diagnostics cases.

### Annotations in codegen (tier 4)

V3.5 skips every annotation except an extern member's `@link_name("symbol")`,
the only one it carries to codegen. V4 declares and calls that symbol
natively (through the usual C ABI wrapper) and keeps item annotations such
as `@deprecated` and `@protagonist` on tasks. A local binding's annotation,
which V3.5 skips, stays named (`annotations on local bindings are not
supported by V4 yet`): its bible meaning (5.1) is tier 5 work.

Evidence: `examples/annotations_native.fk` in `check_v4_native_annotations`
(exact stdout, the `@abs` declaration and call in the module, valgrind
clean, 2 `NATIVE_ANNOTATIONS_REJECTED` cases).

### Training caps and completed conditional chains

Built-MIR construction gives each training arc a distinct typed session
counter. It evaluates the until condition first and reevaluates the cap only
on the false edge. Normal completion and `continue` share an increment
epilogue; `break` and return keep their terminal exits. The heading suffix is
matched from the right, and an admitted local named `sessions` remains a
binary operand. Existing numeric-cap admission and growth diagnostics remain.

Ordinary fully returning if/else-if/else chains use checked construction
compaction before publication. Later source is checked through a private
diagnostic continuation. Conditional statement ranges also preserve same-line
tail statements, quoted tokens, nested branches and malformed-header recovery.
The strict live, detached snapshot and native CFG validators remain active.
Other source forms retain their existing statement-boundary behavior.

Completed `when` and `check route` arms close joins using paths reachable from
the dispatch block. A detached duplicate or covered arm cannot keep an otherwise
terminal continuation executable. Following source retains private diagnostic
checking and ordinary declaration metadata without executable initializers.
Real fallthrough, nested loop targets, coverage, ownership and strict snapshot
admission remain active; malformed construction or scratch failure conservatively
keeps the continuation live.
`v35_when_terminal_contract_smoke.fk` registers 77 isolated semantic contracts
and three scalar LLVM/native examples under the generated fixture's original
64-MiB/60-second/1024-handle ceiling. The native helper retains its existing
128-MiB/10-second execution limits. Aggregate frontend/snapshot acceptance does
not extend aggregate native lowering; semicolon-separated arms retain their
existing syntax boundary.

```powershell
python -B -u src/compiler/v4/check_v4.py --smoke v35_when_terminal_contract
```

The two compiler fixtures have 33 process-isolated contracts under the
original 60-second/64-MiB/1024-handle limits. The native gate runs 26 programs
at O0/O2/O3, seven adverse contracts and both ownership audits. Default mode
requires real ASan/UBSan controls. It retains source, sealed/restored LLVM,
compiler images, commands, raw outputs and a report in a fresh work directory.

```powershell
python -B -u src/compiler/v4/check_v4.py --smoke mir_training_cap_contract --smoke mir_if_terminal_contract
python -B -u tests/v4_training_if_native.py --plain --work build/training-if-plain
python -B -u tests/v4_training_if_native.py --work build/training-if-sanitized
```

Hosted CI runs plain mode on Linux/macOS/Windows and mandatory sanitizer mode
on Linux, preserving each evidence directory even on failure. This checkpoint
does not complete default unwind or the Runtime MIR ownership transform.

### Retained literal-only API (W1)

The retained legacy `v4_codegen_llvm_lower_mir` entrypoint supports `say` of one static string literal:

```freak
task main() -> int {
    say "Hello, world!"
    give back 0
}
```

```sh
python src/compiler/v4/build_v4.py src/compiler/v4/examples/hello_world.fk -o build/hello-world-v4
./build/hello-world-v4
```

HIR owns escape validation/decoding through a TY facade. MIR stores the decoded
bytes in a `ConstWord` argument to the compiler-owned `#SayLiteral` Call, with
one static borrowed `word` argument and a `void` result. LLVM emits a private
null-terminated global and passes its pointer as the runtime's private `i64`
handle. Native entry initializes argc/argv, then calls the renamed source task
`@freak.user.main`; zero-argument `int` and `void` entries are supported. Source
calls and callback targets retain the FREAK task ABI. Native linking includes
both `freak_llvm_runtime.c` and `freak_runtime.c`, as the shipping CLI does.
Explicit extern ABI symbols retain their exact names, including `main`.
When a source entry exists, extern declarations colliding with `main` or
`freak.user.main` receive a named error before module publication. A library
without a source entry may still declare and call an external `main`.
All actual ordinary and generated body definitions must have unique LLVM
symbols. Same-owner duplicate methods, repeated impl methods and a qualified
task colliding with an impl method receive a named error before publication,
including modules without callbacks. Distinct owners remain valid; sealed
plans keep the verdict across MIR restore.
This is a fixed bootstrap link command, without new runtime-profile facts.
Compatible explicit runtime extern declarations (including link-name aliases)
share the generated declaration; incompatible contracts receive a diagnostic.

The literal slice supports UTF-8 bytes, empty strings, escaped newline/carriage
return/tab/quote/backslash, and literal malformed or unmatched brace bodies.
Embedded NUL, unsupported escapes, valid interpolation paths, and nonliteral
`say` operands receive explicit diagnostics. Module assembly also rejects word
locals, parameters, returns, and other word rvalues until ownership cleanup
lands. Existing broader plan-only codegen facts remain available.
The bootstrap literal decoder returns validated plain bytes directly and joins
decoded escape output once. If no scratch handle is available, it preserves
exact decoding through the existing slower concatenation fallback.

The MIR wire vocabulary and version stay unchanged: this uses existing
`ConstWord` and `Call` records, and escaped text survives restoration. The
reserved intrinsic's exact shape is validated before restore. The registered
`literal_say_smoke.fk` and LLVM execution gate cover these boundaries, snapshot
roundtrip, exact hello-world output, runtime argument setup, and the void entry.
`codegen_llvm_module_epoch_smoke.fk` covers retained/fresh plans across edited
MIR restore and native rejection of imported NUL text.
These restrictions describe the retained literal-only API. The build tool uses
the owned W2/W3 path above. Character-indexed method completion (W4) and explicit
bootstrap root initialization remain follow-ups.

### Module graph (tier 4 modules lane)

A build starts at its entry file. `v4_module_graph_build` (freak_driver)
lexes, parses and lowers each file alone, reads its top-level `use` items
from HIR, and adds every module file they name once, in discovery order, so
import cycles end where they began (bible 17.4). Paths:

| Import | File |
|---|---|
| `use a::b::{x, y as z}`, `use a::b::*` | `a/b.fk` beside the entry file |
| `use a::x` | item `x` of `a.fk` (a module path alone, `use a`, is refused) |
| `use self::a::...` | the same as `use a::...` (V3.5's project spelling) |
| `use std::m`, `use std::m::{x}` | the file `std.toml` lists for `m` under the std root |
| `use std::mem`, `use std::ffi` | compiler facades, no file |

`tools/build_llvm.fk` takes the std root as a named `std=<root>` argument
after the target, so a default build still spells no panic policy or root
mode (V4 cannot read FREAK_HOME or its own path, so the caller names it);
`build_v4.py` passes `FREAK_HOME/std` when FREAK_HOME is set, else this
checkout's `std/` (V3.5's `cli_find_std_dir` order); the bundle's launcher
(`freak build --v4`) passes `FREAK_HOME/std` when it has a `std.toml`, else the `std/` of the install
the bundle sits in (`<home>/v4` beside `<home>/std`). Without it only the
`std::mem` and `std::ffi` facades exist. A path with no file stays allowed only when the importing file
declares file-local `a::` items, as before.

The files are joined into one compilation input, each after one newline,
and freak_session keeps one row per module (`v4_module_*`: path, module
path, origin entry/user/std, byte range) and one per resolved import
(`v4_module_import_target`). A multi-file build prints the rows as
`v4-module id=... origin=... start=... end=... path=...` lines before
`v4-build-stage=modules`, and `build_v4.py` follows each diagnostic with
the module file, line and column it points into. One-file builds print
neither and are byte-for-byte unchanged.

freak_resolve does the cross-file checks on the joined HIR: a selected item
must be declared by its module and launched (standard modules are V3.5's
ambient payload, so all their items are public); task aliases bind the alias
name; and every identifier a user module spells that names another module's
item (not a member after `.` or `::`, not a `label:`) needs a `use` selecting
it or a glob of its module. In a multi-file build every task that no `launch`
publishes, std tasks included, is emitted with internal linkage. Evidence:
`check_v4_native_modules` (`examples/modules_native/`) and
`tests/v4_safety/cases/modules`.

**Module scopes for tasks** (`v4_resolve_bind_module_scopes`). Before any
symbol is recorded, resolve gives a module scope to every private task of a
user module and to every non-entry task whose name another module also gives
a task: it becomes `<module>::<name>` (`ops::alpha::helper`; std modules
`std_<module>::<name>`, so std_math's `std_abs` and an entry `std_abs`
coexist). The entry keeps its names. The HIR item and every identifier token
that binds to the task, in its own module or through a selection, glob or
whole std module import, are renamed in place, the way V3.5's package binding
renames AST names; TY, MIR Build and codegen read no new tokens and see one
unambiguous name, which is also the LLVM symbol (`@"ops::alpha::helper"`).
So private helpers may repeat across modules, a local may reuse another
module's private task name, and two modules may launch one name. Members
(`.x`), path segments and `label:` fields keep their spelling. Named
refusals: a local or parameter reusing a name its module binds to a scoped
task (`local reuses a module-scoped task name`), a use selecting a name the
module declares (`imported name is declared by this module too`), two uses
selecting one name (`two uses select one name`, bible 17.4) or a use of a
name two globs bring in (`name is imported from two modules`), a call to a
task private to another module, and an item that already spells a scoped
name. Types, constants and globals still share one namespace (`item declared
in two modules`). Evidence: `check_v4_native_module_scopes`
(`examples/modules_scopes/`, exact output, symbol linkage, 7 rejections) and
the `scoped_*` safety cases.

**Hangar packages** (`freak_driver`, V3.5's `src/cli/package_*.fk` layout).
The entry's project is the nearest enclosing directory with a `hangar.toml`
(V3.5's `package_prepare_project_sources` walk, depth limit 256). Its
`[modules]` name project modules (`use self::report::{show}` or
`use report::{show}`; anything else falls back to the file beside the
entry), and its `[dependencies]` name packages: a `path` dependency is read
beside the requesting package, any other (Git, registry) from the project's
`hangar_modules/<name>/`, where V3.5's `hangar install` lays packages out.
A dashed name imports with underscores (`geo-kit` as `geo_kit`). Each package
is one Hangar unit (`v4_package_*`, `v4_module_package`); its modules are
module rows of origin `package` named `<alias>::<module>`, and a module of a
package resolves `use m::...` against that package only. A dependent selects
items through the package's `[exports]` (`public = "module::item"`), as in
V3.5: `use geo_kit::{area, perimeter as edge}`; resolve checks each export
against its module (`v4_module_export_*` rows). A `launch(package)` item is
importable by every module of its own unit and refused to dependents
(`imported item is package-private`, bible 17.5). Named refusals: namespace,
glob and inner-module imports of a package (`package imports need a
selected list`), `package does not export this item`, `package export names
an undeclared module`, `dependency package not found` (Git and registry
sources in Hangar's private store, and lock verification, are not read by V4
yet). Evidence: `check_v4_native_packages` (`examples/packages_native/`:
a path dependency, an installed package, a project module, exact output).

### Standard library through V4 (tier 4 std lane)

A program reaches std through the module graph: `use std::math::{std_gcd}`
joins `std/math.fk` (the file `std.toml` lists) after the user modules. V4
compiles the same std sources V3.5 ships, so a std file changes only in ways
V3.5 still accepts (`tests/v3_std_library.py` keeps V3.5 honest).

Native today, with V3.5's exact output (`check_v4_native_std`):
`std::math` (`examples/std_math_native.fk`), `std::math3d`
(`examples/std_math3d_native.fk`), `std::convert` and `std::version`
(`examples/std_text_native.fk`), `std::test` (`examples/std_test_native.fk`),
`std::algorithm` (`examples/std_algorithm_native.fk`), `std::string`
(`examples/std_string_native.fk`) and V3.5's system
builtins (`examples/std_system_native.fk`, `examples/std_shell_native.fk`,
`examples/std_command_native.fk`, `examples/std_fs_checked_native.fk`,
`examples/std_tcp_native.fk`).
They rest on V3.5 builtins added as closed intrinsics (MIR identities 127 to
292):

- `math::sqrt`, `pow`, `sin`, `cos`, `tan`, `floor`, `ceil`: num in, num
  out, the C library's functions (`freak_v4_system_runtime.c`). Native
  targets only: wasm32 has no libm yet, so a wasm build that calls one
  fails at link (`std_math3d_native` is pinned in `tests/v4_wasm_parity.py`).
- `time::now_ms()`, `time::monotonic_ns()`, `time::sleep(ms)`,
  `process::pid()`, `process::exit(code)`, `process::platform_name()`,
  `process::env(name)` (`""` when unset), `fs::write(path, text)`,
  `fs::append(path, text)`, `fs::exists(path)`, `fs::delete(path)`: the
  runtime calls V3.5's LLVM backend makes, wrapped in
  `freak_v4_system_runtime.c` so word results are fresh V4 owners. On
  wasm32 only `process::exit` links (through the WASI layer's `exit`); the
  others fail at link until the Web lane adds a WASI clock and file layer
  (`std_system_native` is pinned in `tests/v4_wasm_parity.py`). V4's
  `fs::read` keeps its `result<word, word>` (V3.5 gives back the word).
- `word_builder::new()`, `with_capacity(n)`, `reserve(b, n)`,
  `capacity(b)`, `length(b)`, `clear(b)`, `append(b, w)`,
  `append_char(b, scalar)`, `append_int(b, n)`, `finish(b)`, `discard(b)`
  (MIR 153 to 163): int handles into V3.5's generation-checked builder table
  in `freak_runtime.c`; `append` lends the word, `finish` consumes the
  builder and gives back a fresh owner, and a stale handle or bad scalar ends
  the program with V3.5's message. Native targets only
  (`std_algorithm_native` and `std_string_native` are pinned in
  `tests/v4_wasm_parity.py`).
- V3.5's word-array handles `array_new()`, `array_len(h)`,
  `array_push(h, w)`, `array_get(h, i)`, `array_set(h, i, w)`,
  `array_release(h)` are builtins of strict files too (they were bootstrap
  mode only): the generation-checked tickets of
  `freak_v4_compiler_array_runtime.c`, where a store copies a lent word, a
  get gives back a fresh owner, a released handle reads as empty and an
  out-of-range set exits 1. A program's own task of the same name wins.
  `word_join`, `chr` and the snapshot helpers stay bootstrap-only.
- `xs.reserve(n)` on a `List<T>`: V3.5's capacity hint (a `lend mut` loan and
  an int); V4 lists grow on push, so it emits nothing.
- V3.5's bare `extern task f(x: int) -> int` (bible 16, V3.5 note): parsed
  as a one-member extern block with no ABI list, it names a runtime bridge.
  Parameters are `int` or `ByteBuffer` by value and the result `int`,
  `ByteBuffer` or `void`, all passed as i64 with the C convention, and calls
  need no `trust me`, as in V3.5. `freak_word_compare(a: word, b: word)` (the
  one V3.5 bridge std declares over words) lowers to V4's own
  `freak_v4_word_compare` (MIR 152). Any other type is refused in TY as
  `bare extern task type has no runtime bridge`; the bible's
  `extern [C] { ... }` blocks keep their own rules.
- `ByteBuffer` (bible 7.14, V3.5's surface): `ByteBuffer::new()`,
  `ByteBuffer::with_capacity(n)` and the methods `release`, `status`,
  `clear_status`, `reserve(n)`, `capacity`, `length`, `position`,
  `remaining`, `clear`, `truncate(n)`, `seek(n)`, `write_byte(b)`,
  `write_int(n)`, `write_int_be(n)`, `write_word(w)`, `read_byte`,
  `read_int`, `read_int_be`, `read_word(n)`, `slice(at, n)`, `to_word`
  (MIR 164 to 186). A ByteBuffer is a Copy i64 handle into V3.5's
  generation-checked buffer table in `freak_runtime.c`, so a copy names the
  same buffer, as in V3.5; `release` frees it, a stale handle ends the
  program with V3.5's message, and a read past the end sets the sticky
  status. `write_word` lends the word; `read_word` and `to_word` give
  back fresh owners. A ByteBuffer is not an int (`take(5)` for a ByteBuffer
  parameter is a call argument type mismatch). `std::random` and
  `std::crypto` run unchanged on it. `w.byte_length()` counts a word's
  UTF-8 bytes (`length()` counts scalars). Native targets only
  (`std_bytes_native`, `std_random_native`, `std_crypto_native` are pinned
  in `tests/v4_wasm_parity.py`).
- `fs::make_dir(path)`, `fs::list_dir(path)` (the entry names joined by
  `|`, in the directory's own order, `""` when it cannot be read),
  `process::exec(command)` (the shell's exit status, 128 plus the signal
  when a signal ended it), `process::exec_capture(command)` (the shell's
  standard output), `process::set_env(name, value)`, `process::input()` (one
  line of standard input, `""` at its end), `process::executable_path()`,
  `process::stdout_is_terminal()` and `process::platform_is_windows()`
  (MIR 187 to 195; `examples/std_shell_native.fk`): V3.5's calls, wrapped
  in `freak_v4_system_runtime.c`. Words are lent in and come back as fresh
  owners; `exec`, `exec_capture` and `input` flush standard output and
  error first, so a child's output follows what the program printed.
  Native targets only (`std_shell_native` is pinned in
  `tests/v4_wasm_parity.py`).
- V3.5's checked file system surface (MIR 221 to 276;
  `examples/std_fs_checked_native.fk`): the `fs::*_checked` calls
  (`write_checked`, `append_checked`, `rename_checked`, `mkdir_checked`,
  `rmdir_checked`, `stat_checked`, `list_dir_checked`, ...),
  `fs::exclusive_create`, `fs::temp_dir`, `fs::canonical_path`, the
  `fs::*_ticket` reads and directory tickets with their relative
  (openat-style) calls, the `fs::result_*` readers (`ok`, `word`, `error`,
  `bytes`, `kind`, `size`, `mode`, `modified_ms`, `changed_ms`,
  `executable`, `count`, `entry`, `completed`, `missing`, `release`) and
  `fs::sha256_bytes`. TY types them from one table of V3.5's checker rows
  (`v4_ty_fs_ticket_signature`): result handles and tickets are ints into
  V3.5's generation-checked tables in `freak_runtime.c`, so reading an
  unsuccessful result or a released handle ends the program with V3.5's
  message; words are lent in, `result_word`, `result_error`,
  `result_entry` and `sha256_bytes` give back fresh owners and
  `result_bytes` a fresh ByteBuffer. Native targets only
  (`std_fs_checked_native` is pinned in `tests/v4_wasm_parity.py`).
  `fs::read_checked` lowers as V4's `fs::read` (`result<word, word>`), which
  is the contract V3.5's `CheckedReadResult` has under `check result`
  (a task the file declares as `fs::read_checked` keeps its own call; a
  file that shadows `fs::read` itself is refused by name, since the alias
  is the built-in `fs::read`).
  V4 restriction: V3.5's `read_source_ticket` and
  `read_source_relative_ticket` keep any bytes, but a V4 word holds UTF-8
  only, so a source file that is not UTF-8 answers the strict text read's
  failure (`not NUL-free UTF-8; use binary I/O`) instead of a word.
- V3.5's TCP calls (MIR 277 to 292; `examples/std_tcp_native.fk`): the
  legacy `tcp::connect(host, port)`, `tcp::send(socket, w)`,
  `tcp::recv(socket, max)`, `tcp::recv_all(socket, max)` and
  `tcp::close(socket)` over socket numbers, also spelled bare
  (`tcp_connect` ...) as `std/http.fk` calls them, and the managed
  `tcp::socket_listen(host, port, backlog)`, `socket_accept`,
  `socket_connect`, `socket_status`, `socket_eof`, `socket_local_port`,
  `socket_set_timeout(s, receive_ms, send_ms)`, `socket_send(s, buffer,
  at, n)`, `socket_send_all`, `socket_receive(s, buffer, max)` and
  `socket_close` handles from V3.5's generation-checked socket table. TY
  types them from the same kind of table as the file system calls
  (`v4_ty_tcp_signature`); hosts and sent words are lent, received words
  are fresh owners. V4 restriction: V3.5's legacy receives answer raw
  bytes, but a V4 word holds UTF-8 only and TCP can split a scalar, so
  `tcp::recv` / `recv_all` keep an incomplete scalar that ends a receive
  (at most 3 bytes) for the next receive on that socket (`tcp::close`
  drops it). A receive that would answer nothing but held bytes receives
  again for just the bytes that finish the held scalar, so finishing a
  held scalar reads at most 3 bytes past `max`. Separately, each byte that
  can never be UTF-8 becomes U+FFFD (3 bytes), so a word may hold up to
  3 bytes per received byte. V3.5 answers `""` for EOF and for a receive
  error alike, so held bytes are kept there rather than given up (a later
  receive can still finish the scalar).
  Binary data goes through the managed `socket_*` calls and ByteBuffer.
  Native targets only (`std_tcp_native` is pinned in
  `tests/v4_wasm_parity.py`).
- V3.5's shell-free command tickets (MIR 196 to 220;
  `examples/std_command_native.fk`, which runs itself as the child):
  `process::command_new(executable)`, `command_arg(c, w)`,
  `command_cwd(c, dir)`, `command_env(c, name, value)`,
  `command_unset_env(c, name)`, `command_spawn(c, timeout_ms,
  stdout_limit, stderr_limit)`, `command_run(...)` (spawn and wait),
  `command_spawn_inherit(c, timeout_ms)`, `command_run_inherit(...)`,
  `command_wait`, `command_poll`, `command_terminate`, `command_status`,
  `command_exit_code`, `command_signal`, `command_error`, `command_stdout`,
  `command_stderr`, `command_stdout_bytes`, `command_stderr_bytes`,
  `command_stdin_pipe`, `command_write(c, text)`, `command_stdin_pending`,
  `command_close_stdin` and `command_release`. Tickets are ints into V3.5's
  generation-checked command table in `freak_runtime.c` (a stale ticket
  ends the program with V3.5's message); words are lent in, the word
  getters give back fresh owners and the byte getters fresh ByteBuffers. The
  inherit variants flush standard output and error first. Native targets
  only (`std_command_native` is pinned in `tests/v4_wasm_parity.py`).
- `std::tls`: `std/tls.fk` runs unchanged over the native `tcp::` socket
  calls and its bare `freak_tls_*` externs. The TLS runtime units
  (`freak_tls.c`, `freak_tls_core.c`, `freak_tls_extra.c` over the vendored
  mbedTLS) are the `tls_source`/`tls_file` rows of `native-runtime.manifest`
  and link only into a module that declares a `freak_tls_*` symbol, as
  V3.5 links them only for programs that use `std::tls`
  (`build_v4.native_link_command`, the parity runner, and the bundle's
  launcher, which compiles them from source like V3.5). tests/suite
  `13_tls` passes. Native targets only.
- the word surface (`freak_v4_word_runtime.c`):

| Source | Meaning |
|---|---|
| `a < b`, `<=`, `>`, `>=` on two words | `freak_v4_word_compare`: memcmp over the UTF-8 bytes, then the shorter word first (V3.5's `freak_word_compare`); both operands are lent |
| `w.trim()` | drops ASCII whitespace (space, tab, LF, VT, FF, CR) at both ends, as V3.5 |
| `w.replace(old, new)` | every non-overlapping match, left to right; an empty `old` gives a copy |
| `w.repeated(n)` | `n` copies; `""` for an empty pattern or `n <= 0`; overflow panics |

Results are fresh owned words. A word compared with anything else stays
`invalid binary operation`; wrong argument counts and types are the named
word intrinsic errors. A word passed by value to a std task moves, as for any
task, so V3.5 callers that reuse an argument pass a copy (`v + ""`), as std
itself does.

Not native yet, by module (first V4 error):

| Module | Blocker |
|---|---|
| `std::zip` | its root `pilot mut` state now parses (std modules keep bootstrap root mode, see below), but `fs::read(path).trim()` stops in MIR: V4's `fs::read` gives back `result<word, word>`, V3.5's the word |
| `std::json_document`, `std::http_server` | their `json_document::` and `http_server::` runtime builtins have no V4 contract yet |
| `fs::`, `time::`, `process::`, `tcp::`, `math::` builtins not listed above | refused in MIR as `V3.5 system builtin is not native in V4 yet` (for example `fs::copy`, `math::cbrt`) |

`std/math3d.fk` now writes `math3d_mat4`'s sixteen parameters on one line:
V4 does not continue a task header over several lines yet (parse: `expected
body for task`), while calls and literals may span lines.

V3.5 itself refuses `a + b` on two `Vector2` values imported from std (the
`impl Add` lives in std/math3d.fk; `operator '+' does not accept Vector2 and
Vector2`), so the example calls `a.add(b)`.

Std prelude: V3.5's CLI pastes the `always` modules into every build, so
`say std_abs(0 - 5)` works there without `use`. V4 keeps that for a
bootstrap root mode entry only (TeRiRi's decision, 2026-12-09; strict files
stay explicit like bible 17.4's imports). After discovery, the module graph
collects the names the entry calls (`name(`, not a member or path segment,
in code or inside an interpolation hole) that the entry does not bind (its
own items, its selections and aliases, a plain path's leaf, every name of a
globbed or whole std module; a helper's private task does not count), and
joins each `always` module whose
file declares one of them (`task name(` at a line start), in `std.toml`
order. The entry then sees that module whole, as a `use std::m` would
(`v4_module_prelude_add` / `v4_module_prelude_imports` in freak_session,
consulted by resolve's import checks). A task the entry declares is never a
candidate, so the program's own name wins; modules the script does not call
are not joined. Calls inside interpolation holes count only in bodies MIR
lowers as code (`v4_mir_interp_expression_like`). Once a module is joined, an alias that spells one of its
tasks is a duplicate definition, as with an explicit `use std::m`. A strict
file still gets `unknown task: std_abs`.
Evidence: `examples/std_prelude_native.fk` (math, convert, version and string, an
own `std_min`), `examples/std_prelude_imports/` (an alias, a helper's
private task, an explicit selection next to the prelude, a call in an
interpolation hole), `examples/std_prelude_holes.fk` (a module joined from
a hole alone, a tab before `(`, a `{value: ...}` body that MIR keeps as
text and so joins nothing) and the strict refusal `tier4_std_prelude_strict` in
`check_v4_native_parity_blockers`; `tests/suite/07_math_stdlib` passes the
parity runner, and `string_reverse` comes through std::string the same way.
Prelude calls into `std::json` work the same way now that it builds.

Std modules keep V3.5's root scope in strict builds (TeRiRi's decision,
2026-12-12): `std::json` and `std::http` hold their pools in root
`pilot mut` state, which bible 1.14 and 17.4 refuse in a strict file. The
module graph joins every module into one text, so the parser asks which
module a root token belongs to (`v4_parse_token_in_std_module`, over
`v4_module_offset_is_std` in freak_session) and parses root pilots and root
statements of a std module as bootstrap mode does, whatever the entry's mode.
The user's own files stay strict: a strict entry with a root `pilot` is still
refused. Inside a std module `word.to_num()` keeps V3.5's surface too
(MIR 300's `to_num`), and a strict file that reads a std word global clones
it with `freak_v4_word_clone`.

`std::json` and `std::http` count in bytes, so V3.5 and V4 agree: V4's
`length`, `char_at` and `substring` count Unicode scalars and panic out of
range, V3.5's LLVM route counts bytes. `std/json.fk` walks its input with
`byte_length` / `byte_at`, decodes a scalar where it needs one and copies
runs through a `ByteBuffer`. `std/http.fk` sends `Content-Length` as
`byte_length()` and splits headers and chunks with a byte cursor that also
counts word units (`same_units` when the response is ASCII), so its
`substring` calls are right on both compilers. Evidence:
`examples/std_json_native.fk` (strict, output recorded from V3.5's C route,
in `check_v4_native_std`) and `check_v4_native_std_http`, which builds the
strict `examples/std_http_native.fk` (chunked and UTF-8 chunked bodies,
CRLF bodies, a POST of a UTF-8 body, `options`, a 300 KB body) and V3.5's own
`tests/v35_std_http_client.fk` fixture in bootstrap mode, runs both against
`tests/v3_std_library.py`'s loopback server and checks stdout and the exact
request bytes.
Known gap: `http_send` receives through the legacy `tcp_recv_all`, which on
V4 gives back a UTF-8 word, so a scalar split across two chunks of a chunked
reply reads as U+FFFD (V3.5 keeps the raw bytes). Closing it means receiving
into a `ByteBuffer` and dechunking bytes before the body becomes a word.

## Post-Bootstrap Sequencing

After the bootstrap slice, V4 work advances by dependency strata rather than by
bible chapter order or by isolated crate ownership:

1. Semantic Core: stabilize value shapes, variants/routes, aliases, tuple/array
   type forms, and generic propagation as vertical slices across
   `lex -> parse -> expand -> HIR -> TY -> MIR -> editor/snapshot/LSP -> smokes`.
2. Borrow Checker: finish Meiya only after the semantic surface is stable enough
   that new value forms are no longer reopening ownership analysis every week.
3. FFI And Systems Boundary: extend ABI, layout, raw-pointer, and LLVM carriage
   once TY/MIR contracts are settled.
4. Concurrency: land `xm3`, `sortie`, `formation`, `briefing room`, and
   `wingman` only after ownership semantics are coherent.
5. Advanced And Anime Surface: enforce `mood`, `prob`, `power`, `causality`,
   narrative strictness, and richer error voices on top of the stabilized core.

The anti-rewrite rule is simple: do not try to "finish borrowck first" while
Semantic Core forms are still moving. Each new source form must become a full
vertical slice before the next dependency gate opens.

Current Phase 1 landings already cover routes/variants, alias-backed pattern
surfaces, exhaustive route/variant `when` and `check route` diagnostics through
alias-backed scrutinee types, direct recursive shape/variant rejection unless
the cycle crosses a real builtin indirection carrier, import-expanded recursion
checks with local/imported carrier shadows, local-name import precedence,
phantom generic alias erasure, and bounded recursive generic walks, tuple and fixed-array local/editor facts, module/glob import call
resolution, root `fixed pilot` constants with cycle diagnostics plus composite
tuple/list/repeat-fill inference, generic shape/route constructor inference,
constructor-payload validation, const-task-call type inference plus
diagnostics, and declared-initializer mismatch diagnostics, fixed-array
compile-time lengths with root-constant integer arithmetic,
generic doctrine bounds plus multi-bound method/editor enforcement, first-pass
`dyn Doctrine` type positions with object-safety/coercion diagnostics and
MIR/editor method facts, named call-site arguments across task calls plus
instance/associated method calls, and concrete impl UFCS lowering for
`Type::method(receiver, ...)`. Doctrine-bound generic owners now support both
static calls such as `T::baseline()` and UFCS calls such as
`T::score(value, bonus: 2)`, preserving instantiated doctrine arguments through
MIR parameter/return typing and editor hover, definition, and completion facts.
Doctrine substitution runs before alias canonicalization, body generics outrank
same-named global aliases, and overlapping bound methods diagnose ambiguity
instead of selecting whichever doctrine Yuuko happened to inspect first.
The first **No Syntax Past HIR** boundary is intentionally narrower than those
semantic slices: alias target type text and its exact source span are normalized
once at the expanded-AST-to-HIR boundary, stored and snapshotted by `freak_hir`,
and consumed by `freak_ty` without reconstructing the declaration from token
ranges. A harness guard rejects any return of alias-target token scraping in TY.
The next bounded boundary covers task-local declaration annotations. `freak_hir`
stores each `pilot`, `pilot mut`, task-local `fixed pilot`, and `grounded pilot`
statement span, normalized surface type, and exact type span. HIR and MIR keep
the declaration span anchored at `pilot`; the authored immutability prefix is
a separate MIR fact. `freak_ty` exposes and canonicalizes those semantic
facts; and `freak_mir_build` consumes them in `v4_mir_lower_pilot_stmt` without
calling `v4_ty_type_text` (directly or through
`v4_mir_compact_type_text`) to rediscover the declared type. This includes
tuple and fixed-array annotations used by tuple/list destructuring. MIR build
preserves ordinary task generic scope when resolving those annotations.
Contextual `grounded pilot` permits only spaces or tabs between its words.
Parser, HIR local discovery, MIR statement lowering and closure capture scanning
share that predicate; LF, CRLF, bare CR and comments do not fuse declarations.
Construction readers reach the parser-owned predicate through expansion and HIR
source views, preserving the existing direct parser-access guards.
Ordinary identifiers named `grounded` retain their declaration and annotation
identity. The established `fixed` trivia and recovery behavior is unchanged.
Concrete impl methods read the same stored HIR facts through an exact synthetic
method identity and source-offset bridge, without adding ordinary task signature
rows. Method boundary discovery retains the existing nonordinary signature
fallback; generic impl scoping is not expanded by this repair. MIR build
still reads body tokens for patterns, initializer boundaries, places, and CFG
construction. Six unrelated `v4_ty_type_text` consumers remain allowlisted for
method type arguments, raw-pointer instance methods, associated methods,
shape/route constructor heads, and route-case expressions; the harness requires
that exact set and prevents local declaration lowering from returning to it.
The third bounded boundary covers declared returns on ordinary top-level tasks.
`freak_hir` stores one closed `explicit` / `implicit-block` / `arrow` record per
task, including normalized surface type and exact contained span only for an
explicit `-> T`; HIR snapshot v12 validates that vocabulary, task-only ownership,
canonical spans, contiguous slots, and declared counts before restore. TY reads
explicit return types and spans only through those HIR facts. Arrow inference,
implicit block returns, and non-ordinary impl/doctrine signatures remain
separately named fallbacks and keep their existing semantics. The fourth
bounded boundary covers parameters on those same ordinary tasks. HIR owns one
ordered parameter-count record per task, including zero, plus normalized name,
`value` / `lend` / `lend mut` mode, optional named lifetime, surface type, and
their exact contained spans. TY's public ordinary-task parameter APIs consume
only those records; MIR build uses the semantic segment span and editor
definitions use the semantic name span. HIR snapshot v12 validates exact record
widths, Task-only ownership, contiguous ordinals and counts, identifier and
mode vocabulary, source ordering, and atomic restore. Parameter snapshot linkage
uses four passes over the shared native line index, seventeen released scratch
arrays sized from observed records, and cached scalar parent bounds. It requires
owner records even for zero-parameter Tasks; arbitrary wire ordering is accepted.
Canonical decimal/span checks avoid reconstructed words, record kinds reuse
exact delimited protocol literals, and unescaped fields avoid a second copy.
The combined snapshot scaling fixture preserves its 96 validation and 32 restore
iterations under the 64 MB / 1,024-handle limits and checks decoder equivalence.
The fifth bounded boundary covers shape fields. HIR stores ordered field names,
normalized surface types, and exact name/type/segment spans once during lowering.
TY reads direct item/ordinal slots, retaining its existing global alias
canonicalization. Missing-colon and empty-type recovery still reports unknown
with the full segment as its type span; quoted recovery tokens retain their
actual token spans even when their normalized text is empty. Unclosed bodies
expose zero fields.
HIR snapshot v12 adds a count owner even for empty Shapes and dense field records;
validation rejects mismatched counts, noncanonical identities, wrong owners, and
invalid span ordering before restoration, while allowing shuffled wire records.
Three per-file arrays hold starts, counts, and packed field values. Validation
caches parent spans before visiting children; the resource fixture validates
512 fields with a long parent name and 64 owners under unchanged limits. Accessor
call-closure guards reject token reconstruction and lazy mutation, including
helper-indirected fallbacks. This does not change physical field layout.
The sixth bounded boundary covers root Const declaration facts. HIR stores the
declared surface type and exact type/name spans once during construction; TY
reads those slots without tokens or lazy reconstruction. Surface text retains
the parser's existing non-trivia concatenation, including recovery behavior:
missing `=` yields no declared type, while a quoted empty type can retain a real
span. Missing names retain the existing item-span fallback. HIR snapshot v12
requires one seven-field `hir-const-annotation` record for every Const, including
inferred and malformed declarations; canonical owners, contained spans, counts,
and completeness are checked before any restore mutation. A packed per-file
array adds one child handle. The final field preserves the written `fixed pilot`
or `grounded pilot` prefix. Initializer text, inference, evaluation, cycles,
and mismatch diagnostic locations remain unchanged and may still use syntax.
Root constant navigation retains the full declaration range; its exact HIR
name span remains a separate fact.
Root-constant mutation checks belong to assignment and mutable-lend lowering.
Constructing a place for a field, tuple-slot or indexed read does not itself
modify the root. Root projected storage still has conservative Meiya address
and native-codegen boundaries; this check does not introduce root storage.
The seventh bounded boundary covers route/variant declaration facts. HIR stores
the original declaration form, ordered case names and name/segment spans,
payload presence independently of field count, and ordered payload-field names,
surface types, and name/type/segment spans. TY reads stored facts, retaining its
existing generic substitution and alias canonicalization. Editor declaration
lookups use stored name spans; token-at-cursor discovery is still syntax-facing.
Empty payloads remain distinct from fieldless cases. Duplicate names preserve
source ordinals and first-match lookup; quoted-empty and malformed fields retain
their existing recovery text and spans. Unclosed bodies expose zero cases.
HIR snapshot v12 requires a five-field `hir-route-owner` for every Route, a
nine-field `hir-route-case` for every case, and ten-field `hir-route-field`
records. Validation reconciles the three declared totals, dense ownership and
ordinals, source order, canonical form/payload flags, and nested same-file spans
before mutation; wire records may be shuffled. Three packed per-file arrays
hold owner triples, case sextuples, and field quintuples. Discriminant expression
token ranges are bounded by these stored case spans, not a second TY case
splitter. After a case's top-level `=`, `/` is constant-expression division;
comma, semicolon, newline, or body end terminates the case. Slash still separates
cases before `=`. Discriminant extraction/evaluation, constructor and pattern syntax, generic declaration
syntax, and physical layout are not promoted by this slice.
The eighth bounded boundary covers declared extern-member returns. HIR stores
ordered member spans, normalized declared surface types and exact type spans,
plus an explicit arrow-recovery flag. TY's direct-member, synthetic-signature,
display and return-span paths consume those stored facts. Direct-member and
synthetic-signature canonicalization retain their existing distinct entry points.
Extern-only member boundaries exclude top-level semicolon separators, including
multiple declarations on one line. Semicolons inside nested type forms and quoted
semicolon/bracket tokens do not split members; ordinary task parsing is unchanged.
Quoted braces, arrows and keywords remain literal data during member and body
scans; real declaration punctuation retains its recovery behavior.
Callback-parameter arrow recovery outside open generic type syntax preserves
following member boundaries after comparisons. Arrows inside open generic types
retain conservative declaration recovery. Legacy nested-callback return
discovery/inference can still leave the enclosing member's return unknown;
this boundary repair does not expand callback type semantics.
The separator and nested-arrow regressions run in separate bounded native
fixtures. Their combined 29 required oracles retain the original 96-member
same-line workload and nested recovery cases without extending runner limits.
Missing declarations remain unknown, not implicit `void`; empty quoted types
may retain their declaration span. The separately named arrow-recovery helper
can infer the existing arrow expression only when the stored flag permits it;
it cannot reconstruct a declared type. Parameters, ABI options, attributes and
callback semantics are unchanged. HIR snapshot v12 requires one four-field
`hir-extern-return-owner` per Extern (including empty owners), eight-field
`hir-extern-return` records with dense ordinals, canonical flags/counts and
same-file contained spans. Validation and capacity preflight precede mutation.
Two packed per-file arrays store owner pairs and member quadruples; detached
declared-return reads do not consult lexer, parser or expansion state.
Impl/doctrine return declarations remain an explicitly named token-facing
fallback. Task parameter signatures have none left: HIR adds a parameter owner
for every parsed task (an empty one for a malformed list, with its diagnostic),
extern members read their own HIR facts, and a signature with neither arm has
no parameters. Other non-ordinary signatures, the
remaining MIR body families, and all other type families remain explicit
follow-up slices. These boundaries change fact ownership, not language
semantics or backend representation. Symbol-valued annotated locals still
retain the pre-existing phantom-local-IR limitation described in the FFI
section below.
Closures now form a complete first-pass frontend/query slice. The resilient
parser records arrow and block forms as `ClosureExpr` trees and leaves
`IncompleteNode` recovery facts for missing pipes, body markers, expressions,
or parameter names. HIR normalizes default/`copy`/`move`/`mut`; TY assigns
`Callable`, `MutCallable`, or `OneShot` closure identities; and MIR lowers a
`Closure` aggregate with explicit `CaptureBorrow`, `CaptureBorrowMut`,
`CaptureCopy`, or `CaptureMove` children. Capture discovery tracks declaration
order and nested block scope, excludes member-name tokens, and treats only
`Callable` closure environments as Copy. Meiya keeps stored borrow captures
live through the closure holder's final reachable use, recognizes assignment
and resolved `lend mut self`/Shared mutable receiver calls, requires exclusive
access for mutable captures, and consumes OneShot closures on call. Closure
invocation also respects the callee's binding: invoking a stored `MutCallable`
through a `fixed pilot` or `grounded pilot` reports the written prefix.
Meiya follows the callee's declaration identity through projections
and restored MIR; mutable shadows retain their own permission. Read-only
and OneShot calls keep their existing borrow and move rules. The registered
prerelease closure-binding smoke covers fresh and restored callees. Closure
effect summaries are a first slice: MIR rejects mutable closure writes that
can install a loan into captured storage instead of silently losing the
installed loan at invocation, and allows writes to lend-free leaves. Closure parameter editor facts likewise exclude
`.`/`::` member positions. Capture
mode is visible through semantic, hover, definition, completion, LSP, MIR and
borrowck snapshots, and deterministic all-family invalidation/diff reports.
Nested and generic closures are lowered (see "Native closures");
borrowed-return closure contracts and `Send`/`Sync` remain later slices. Native closure environments are described
under "Native closures" above.
The Borrow Checker gate has now started with `lend` / `lend mut` parameter
contracts and explicit `lend value` / `lend mut value` expressions carried
through TY and MIR into Meiya: immutable lends cannot be written, borrowed
params cannot be moved out of, borrowed params are not dropped by the callee,
and explicit borrow expressions create loan paths. Explicit loans bound to a
local now block later rewrites and ownership moves only while that local has a
later reachable use; owned call arguments participate in move checking, while
call-only loans expire at the call boundary. Mutable explicit loans now retain
their `LoanMut` identity and cannot overlap another live explicit loan,
including aliased arguments in one call; a call-only mutable loan remains
exclusive during that call. A live `LoanMut` also blocks reading the original
owner, including Copy-valued call arguments and reads in successor blocks,
until the loan holder's final reachable use. Loan holders can now project
typed shape fields and indexed elements: Copy-valued reads stay usable,
`lend mut` holders may write through their projections, and neither kind of
holder may move a non-Copy projected value out of its owner. A later projected
mutable write keeps the exclusive loan live against earlier owner
observations. Partial moves now recognize repair writes across CFG branches
only when every route to the later whole-owner use restores the moved field;
one unrepaired branch remains blocked. Linear bodies now get first static
drop flags: a full-local move removes that local from final drop tracking
until an exact local reassignment reinitializes it, including same-statement
move-and-reassign forms that evaluate the RHS before the destination write.
Multi-block bodies now suppress final drops only when every real CFG exit
has moved the local without reinitializing it; loop backedges and unreachable
checker tails are no-exit edges. Mixed exits now produce `DropIf` paths,
marking the runtime drop-flag site for locals moved on only some branches;
loop re-entry preserves the incoming drop state instead of replaying one-time
header declarations. Borrowck snapshots preserve those `DropIf` path
records through restore, so editor and 00-Unit tooling keep the same
conditional-drop metadata that Meiya computed.
Borrowed return types now carry through TY/MIR. Ordinary tasks may write
`lend 'a value: T`, `lend mut 'a value: T`, `-> lend 'a U`, and
`-> lend mut 'a U`. Ordinary-task generic lists also carry explicit outlives
relations: `'long: 'short` means that `'long` may supply a loan returned for
`'short`. Every declared lifetime is reflexively reachable from itself, direct
edges close transitively, and relation cycles make their members mutually
reachable. TY computes this closure with an iterative, cycle-safe worklist, so
converging relation graphs and long chains use constant call-stack space. Its
queue/visited arrays are high-water scratch: each traversal resets the
active prefix and reuses capacity without growing for repeated same-sized work. `'_`
keeps elision semantics but cannot be declared or used
as a bound. Declaring `'static` binders or using `'static` lend
parameters/returns remains blocked until global-storage provenance exists.

TY builds deterministic, controlled, mode-compatible returned-loan source sets.
A named
return admits every borrowed parameter whose lifetime equals or outlives the
return lifetime; an elided return admits every mode-compatible borrowed
parameter. Shared `lend` returns accept `lend` and `lend mut` sources, while
`lend mut` returns accept only `lend mut` sources. Candidate selection is
independent of top-level pointee type because a valid return may project a
field from its source. The returned-loan source set of eligible formal
parameter ids is built lazily once per immutable `(ty_id, sig_id)` and shared
by count and indexed lookups. The cache is a bounded flat ring with encoded,
ordered parameter-id payloads, so a source set does not allocate a child arena
and a known-empty set remains distinct from a cache miss. Eviction causes a
deterministic rebuild. A TY file or signature restore invalidates its matching
rows before the restored contract can be queried again.

Meiya verifies that each returned origin honors the declared lifetime, then
follows that origin through field projections, scalar local holders, nested
statically resolved ordinary calls, reordered named arguments, and CFG joins,
including loop headers and backedges. An explicit reborrow through a scalar lend holder preserves its projection
suffix, so `lend view.ship` resolves to the holder's concrete owner path rather
than becoming opaque. MIR erases a callee's binder spelling from the caller-local result type
while preserving a deterministic signature-source-to-call-argument candidate
mapping on the call rvalue. MIR does not own the resulting loan paths: Meiya
resolves those candidates to caller-local owners and emits each concrete path as
a queryable `ReturnLoan` / `ReturnLoanMut` fact.
Stored named or elided ordinary-call results and copied scalar holder aliases
keep all candidate owners live through the holder's final reachable use. Local rebinding kills
only that holder's provenance, exact self-assignment preserves it, and restoring
from a descendant alias establishes a new tracked state. Provenance expansion
is memoized by MIR/body/use location/rvalue within each borrowck generation.
Recursive lookups form an implicit dependency graph. Meiya discovers that graph
with an iterative memo worklist, records reverse dependency edges in per-memo
adjacency lists, and schedules only dependants of changed memos in deterministic
waves, so a long acyclic holder chain cannot consume the native call stack or
force an all-memo replay. A solved-memo frontier also seeds later top-level
queries from only the newly discovered roots; queued-state cleanup and empty-memo
finalization walk that same frontier instead of every memo accumulated so far.
Generation-stamped per-body memo chains keep each root lookup local to its MIR
body rather than scanning every previously solved body in the file.
One bounded phase propagates concrete owner paths, every unresolved empty memo
(including a source-less strongly connected component) is then made opaque, and
a second bounded phase propagates that opacity. Each phase is limited to
`new_memo_count + 1` rounds and a monotonic revision counter detects convergence
without rescanning all provenance states.
An identity cycle is stable, while a projected self-cycle that would grow an
owner path remains opaque. Failure to converge fails closed by making the
generation opaque. The generation also fails closed when it exceeds 4,096 memo
entries, 16,384 dependency edges, 65,536 work items, 1,024 concrete source
facts, or a 1,024-byte canonical owner path. Rounds, limits, solve counts,
convergence, resource exhaustion, and work-item counts are keyed by borrowck
result, persisted in borrowck snapshot v2, and pinned by executable restore and
budget smokes. Legacy v1 snapshots remain importable with conservative default
telemetry, while truncated v2 telemetry records are rejected. CFG block
reachability, holder liveness, and holder-alias expansion use explicit
cycle-safe worklists; a 64-diamond CFG
smoke proves forward/reverse reachability without recursive stack growth.
A 256-root solver smoke drives one valid MIR loan through distinct top-level
use-site keys and pins 256 solves to 512 processed work items, crossing the old
cumulative-replay failure threshold without unrelated global symbol-table stress.
Active scratch counts reset at generation boundaries and are bounded by the
active generation's visited provenance graph. State, source-row, and memo arrays
reuse high-water capacity across recomputation without historical growth, while
source-less or path-growing provenance cycles remain conservatively opaque. Meiya's integer-word,
canonical-value, and exact-input caches are bounded rings; evicted values rebuild
to the same canonical owner path, while hot entries reuse their existing row.
The bootstrap C runtime now grows its array-handle table dynamically instead of
imposing the former 256-handle ceiling. That removes a test-only capacity illusion,
but the words displaced by cache eviction still live in append-only bootstrap
arenas: general arena reclamation remains separate work.
Semantic, hover, and definition queries resolve repeated and forward
outlives-bound references to the declared binder; distinct definition records
and spans survive editor snapshot restore. Document-symbol and completion
requests participate in the same editor query lifecycle. Source edits invalidate
and explicit requests prove recomputation across all 18 report fields: 15
concrete query families (syntax, lex, parse, expand, HIR, resolve, TY, MIR, borrowck,
diagnostics, semantic-at, hover, definition-at, document symbols, and
completion) plus three refreshed aggregate totals (`all`/`query`, `core`, and
`editor`). This includes an elided result changing from multiple candidate
owners to one and an isolated, byte-length-stable loop-backedge edit shrinking
a fixed point from two concrete owners to one without changing its signature.
The backedge fixture proves positive recomputation for every concrete family and
re-queries syntax, diagnostics, semantic, hover, definition, symbols, and
completion after 00-Unit restore.

The current sound boundary is deliberately narrow. Named or elided lends may be
outer ordinary-task parameter and borrowed-return contracts, and their results
may flow through scalar holders or task-local fixed-layout aggregates. The
local aggregate vocabulary is exactly tuples, fixed arrays, shapes, and route
payloads. Tuple slots and array indices are structural keys; MIR normalizes
shape and route constructor children into declaration order, so reordered
source fields cannot relabel a loan after lowering.

Meiya carries those keys through local aggregate holder aliases and projection-aware
provenance queries. A use of `.0`, `.field`, or a constant `[index]` extends the
loan stored in that child without making unrelated siblings live. Projection
chains may cross lend-valued fixed-layout slots; each indirection is resolved
at its defining statement before the final write is matched to the original
holder. Prefix selection canonicalizes indexed paths once after its bounded
scan and resolves reused local names at the statement where the projection is
used. Whole-value uses and non-constant fixed-array projections include every
possible child. A dynamic-index assignment overlaps every fixed slot, so it
cannot retire or launder only one child's loan. `LoanMut` remains exclusive
while its projected holder is live, and repeat-filling more than one fixed-array
slot with the same mutable lend is rejected instead of duplicating one
exclusive loan.

Moving a lend-valued child out of an owned aggregate transfers that loan and
uses the ordinary partial-move repair rules. Moving a child through an aggregate
that is itself held behind `lend` or `lend mut` remains rejected.

Dynamic containers remain outside closure-loan provenance. Meiya rejects both
container construction and later indexed writes when the stored closure still
captures a live loan.

Projection assignments are first-class holder definitions. Rebinding one field
retires only that field's previous loan, protects the newly stored owner through
the field's final use, and leaves sibling provenance unchanged. Moving an
aggregate into a projected destination rebases its children under that
destination while preserving each relative `.N`, `.field`, or `[N]` path.

This is local storage, not an aggregate calling convention. Ordinary-task
fixed-layout aggregate parameters and returns now preserve leaf provenance
across the boundary. TY still rejects named and elided lends nested inside
non-ordinary task parameter or return types.
Generic-call, owner-generic, and `Shared<T>::new` substitution checks recursively
expand nominal shapes and routes, so a type such as `Direct<'a>` cannot hide its
`lend 'a` field behind a nominal name. Direct nominal impl calls and overloaded
operator dispatch on lend-bearing aggregate owners fail closed at this boundary
instead of manufacturing a result type. The recursive storage classifier has a
bounded depth budget: exhaustion emits its own diagnostic, strict validators
reject it, and conservative Meiya queries treat it as possibly lend-bearing.
MIR continues to reject lend storage in list and map values plus the
`some(...)`, `ok(...)`, and `err(...)` wrapper constructors. Alias targets,
doctrine and method contracts, callbacks, extern/FFI boundaries, and
non-ordinary aggregate task parameters or returns remain outside fixed-layout provenance.
Malformed `lend 'a` and doubled-lifetime types receive spanned diagnostics.
Contract-boundary smokes also pin normalized source paths and exact `start:end`
byte ranges for signature-storage and unsupported-forwarding failures.
Method, dynamic, callback, extern, and FFI returned-loan forwarding calls are
explicitly rejected rather than silently accepted. Closure expressions now
carry capture ownership, but their types cannot yet express borrowed-return
contracts, so closure returned-loan forwarding remains unsupported. Lifetime
eligibility remains signature-derived from declared ordinary-task contracts.
Body-derived provenance/source discovery through reaching definitions is
implemented for local aliases, aggregate builds and moves, stored and
constructor-direct statically resolved call results, projection rebinding,
acyclic joins, and bounded loop fixed points. Signature-derived lifetime solving
beyond declared relations and general lexical region inference remain open.
Fixed-layout editor facts, MIR/borrowck snapshots, restore, and
source-change invalidation use the existing query families and 00-Unit
protocols; no aggregate-specific LSP endpoint or snapshot section is added.
Declaration-order aggregate children were introduced in snapshot v7. Current
restore requires `freak-mir-snapshot-v10`; v4 through v9 are rejected rather than
reinterpreted. Component restore, 00-Unit restore, and the
standalone `workspace/mirSnapshotRestore` path each start a fresh borrowck
provenance scratch generation. The query smoke proves `A -> B -> restore A` with
MIR, borrowck, and editor IDs re-resolved from restored arenas instead of reused.
This is a contract-region source-set and non-lexical liveness slice. It is not full region inference.
These TY/MIR/Meiya/editor facts do not imply a completed
production backend or runtime aggregate-loan ABI. Dynamic and wrapper-container
storage remains outside this slice.
The first `Shared<T>` / `Weak<T>` ownership surface now exists in TY/MIR:
`Shared<T>::new`, `.clone()`, `.downgrade()`, `.borrow()`, `.borrow_mut()`,
`.get_mut()`, and `Weak<T>.upgrade()` lower to stable wrapper types, while
direct `Weak<T>.borrow()` and escaping `SharedMut<T>` guards produce targeted
diagnostics. Guard escape checks are value-sensitive: an actual
`SharedMut<T>` return is blocked, while `result<SharedMut<T>, BorrowError>`
failure paths are not rejected just because the success arm could carry a
guard. Runtime reference counters, borrow-state guards, `Send`/`Sync`, and
backend allocation layout remain later slices.
`trust me "..." on my honor as .level` now carries the honor ladder in MIR:
`.cadet`, `.pilot`, `.ace`, `.commander`, and `.humanity` are validated,
unknown levels diagnose, raw-pointer reads require at least `.cadet`, and
raw-pointer writes require at least `.pilot`. The method forms `.read()` and
`.write(value)` now lower through MIR/LLVM as the same load/store operations as
`*ptr` and `*ptr = value`, including arity, mutability, and honor diagnostics.
Pointer arithmetic and raw retyping are now opened through `.offset(n)` and
`.cast<U>()`, lowering to LLVM `getelementptr` with preserved `*const`/`*mut`
shape and `.ace+` honor diagnostics. Native raw allocation completes the
bible 16.4 honor matrix (`examples/raw_alloc_native.fk`): `alloc(bytes)`
initializes a `*mut T` binding with zeroed memory from an internal
`@freak.raw.alloc` helper over `calloc` (`alloc(0)` is unique, a negative size
panics with `alloc size out of range`), and `free(p)` releases it, both at
`.pilot+`; `zeroed<T>()` is a `freeze T zeroinitializer` at `.pilot+`;
`.read_unaligned()` is an `align 1` load at `.ace+`; `null<T>()`,
`size_of<T>()` and `align_of<T>()` need no trust and fold per target from
`getelementptr` constants. Layout types are scalars, raw pointers, tuples and
fixed arrays of them, and nongeneric shapes of them; others are refused by
name. `copy_nonoverlapping` and `lend *ptr` (`.ace+`) and `direct_order`
(`.commander+`) are gated at their rank and then refused as not yet supported.
The std::mem names are builtins wherever the program declares none of its own.
A type argument keeps its spelled surface for the C width fence
(`size_of<c_int>()` is refused by name, not answered with the int width), its
array lengths must be non-negative constants, a packed `@layout` shape is refused
by name (native records ignore packing). In a constant context (root
`fixed pilot`, array lengths, repeat counts) TY folds `size_of<T>()` and
`align_of<T>()` itself (`examples/layout_consts_native.fk`): a V4 constant
has one value on every target, so TY lays `T` out on every registered
`freak_target` with the same carrier and C struct rules as codegen's layout
notes and folds only when all agree (`size_of<Cell>()` is 24 everywhere). A
value that differs between targets (anything holding a raw pointer, 4 bytes
on wasm32) is refused by name (`constant layout query differs between
targets: ...`), as are types that are not layout types, C width aliases and
packed shapes; in a task body the same query still folds per target. A read
of a root `fixed pilot` whose value TY folds, an int, uint or tiny constant
(layout queries included) or a `true`/`false` constant, lowers in MIR to that
literal, so native code reads constants without storage; other constant
types are still refused at codegen.
The FFI/type lane also carries `std::ffi` alias normalization, raw-pointer LLVM
carriage, `@layout(C)`, `@layout(C, packed=N)`, `@layout(transparent)`, and
fieldless route/variant `@repr(u8|u16|u32|u64|i8|i16|i32|i64)` contracts
through TY queries with boundary-safety diagnostics for non-FFI extern types,
raw-pointer pointee targets, non-FFI layout fields, bad repr kinds, payload
cases under repr, and non-constant explicit discriminants. Fieldless
`@repr(...)` routes and variants are now accepted as FFI-safe extern
parameters, returns, raw-pointer targets, and `@layout(C)` fields; payload or
unrepr'd variants stop with route-specific diagnostics. Extern blocks also carry `link="..."` library
metadata, member-level `@link_name("...")` symbol overrides, and final
extern-only `args: ...` variadics through TY, MIR, LLVM declaration/call
plans, scalar vararg promotion for `tiny`/`bool`/`char`/`float32` tails, query
diagnostics, snapshot restore, and LSP. Extern callback surface types like
`extern [C] task(...) -> T` and `extern [system] task(...) -> T` now validate
through TY as FFI-safe function pointers, now diagnose missing `extern`,
invalid callback ABI lists, and non-FFI callback parameter payloads including
raw-pointer pointees through query/snapshot/LSP, lower to LLVM `ptr`, and now call through MIR/LLVM as
indirect FFI calls from locals, returned callback values, and `@layout(C)`
field places. Plain FREAK task values now stop at that fence with dedicated
callback-boundary diagnostics instead of silently flowing into foreign
callback slots. Foreign LLVM declarations and call sites now carry `nounwind`
as groundwork for the extern/callback panic-boundary contract. The inbound
callback surface is now opened via `@extern_callback("C")` /
`@extern_callback("system")` on FREAK tasks: TY validates the ABI, FFI-safe
parameters/return, rejects variadics, and diagnoses missing/extra/invalid ABI
arguments, while codegen emits a `nounwind` LLVM trampoline
(`@__freak_callback_<task>`) that tail-calls the FREAK body. Bare references
to those tasks now type as the matching `extern [ABI] task(...) -> T`
function pointer, so they coerce into FFI callback slots at both call-arg
and return-site positions, and codegen rewrites the use-symbol to the
trampoline (so a `give back my_hook` from a function returning
`extern [C] task(...) -> T` emits `ret ptr @__freak_callback_my_hook`).
ABI/signature mismatches between the FREAK task and the callback slot
still trip the boundary-bridge `callback value must use extern ABI`
diagnostic. Coercion through intermediate `pilot slot: extern [ABI]... = my_hook`
let-bindings still hits a pre-existing V4 phantom-local-IR issue that
applies to any `pilot x: T = some_symbol`, so that surface is handled by
a follow-up rather than the FFI lane. The runtime panic-catch inside the
trampoline body remains later FFI work. Full panic-abort guarantees across
callback boundaries remain later FFI work.
The current smoke lane now also proves the full core calling-convention matrix
(`fastcall`, `thiscall`, `vectorcall`, `win64`, `sysv64`, plus the existing
`C`/`cdecl`/`stdcall`/`system`) through direct extern calls, indirect callback
calls, and LLVM declaration/call lowering.

The first landing is intentionally small and isolated from the V3 compiler:

```text
crates/
  freak_span/      source ids, spans, line/column helpers
  freak_diag/      diagnostic encoding and severity helpers
  freak_macro_api/ versioned, capability-limited read views, diagnostics, and non-executing builders
  freak_arena/     append-only word arenas for early compiler storage
  freak_intern/    string interning table
  freak_session/   source database and revision tracking
  freak_target/    canonical release-target identity and policy metadata
  freak_lex/       lossless token streams with trivia and diagnostics
  freak_parse/     resilient top-level syntax tree and recovery nodes
  freak_expand/    identity ExpandedFile/provenance forwarding into HIR
  freak_hir/       top-level item lowering, normalized alias-target type facts, and stable def ids
  freak_resolve/   file-local semantic index and duplicate diagnostics
  freak_ty/        item-level signatures and primitive type helpers
  freak_mir/       persistent Built-MIR bodies, CFG/storage accessors, validation, diagnostics, snapshots
  freak_mir_build/ stateless HIR+TY to Built-MIR construction and request-scoped lowering scratch
  freak_borrowck/  Meiya borrow-check paths and result scaffold over MIR bodies
  freak_mir_transform/ Runtime MIR stage: owns the Meiya handoff codegen lowers from
  freak_codegen_llvm/ LLVM-facing declaration and call-plan lowering over MIR/TY
  freak_query/     memoized query cache prototype
  freak_driver/    early driver facade over the V4 services
  freak_editor/    semantic-at, hover, definition, symbols, and completion analysis
  freak_snapshot/  00-Unit workspace snapshots, manifests, diffs, health, restore
  freak_lsp/       transport-facing LSP facade over editor analysis and diagnostics
```

Current FREAK compilation still works best with concatenated source files, so these crates use globally unique `v4_` names and a dependency order that can be flattened by a later bootstrap script:

```text
freak_span -> freak_diag -> freak_macro_api -> freak_arena -> freak_intern -> freak_session -> freak_target -> freak_lex -> freak_parse -> freak_expand -> freak_hir -> freak_resolve -> freak_ty -> freak_mir -> freak_mir_build -> freak_borrowck -> freak_mir_transform -> freak_codegen_llvm -> freak_query -> freak_driver -> freak_editor -> freak_snapshot -> freak_lsp
```

`crate-sources.manifest` is this development order; `check_v4.py`,
`build_v4.py` and the stage 1 self-host build read it. The locked public
bootstrap keeps its own `bootstrap-sources.manifest`, whose hash
`bootstrap.lock` pins together with the frozen source commit, so a new crate
(such as `freak_mir_transform`) is added to `crate-sources.manifest` only.
The boundary check requires the frozen list to remain an ordered subsequence
of the development list.

The boundary shape follows the architecture manifesto even though the initial code uses simple arrays and encoded words. That is deliberate: the first goal is to make the 00-Unit data model executable before replacing the internals with richer shapes, arenas, and persistent caches.

Token-boundary lookup uses a lexer-owned derived index of decoded start/end
offsets. Each column records its ordering during token construction, so ordinary
streams use binary search while unordered or malformed restored spans preserve
the first matching token in original order. Parser queries retain `end > offset`;
HIR, TY, and MIR construction retain `start >= offset`, including trivia and
zero-width EOF. Missing index storage falls back to the original span query.
Append and stream-slot restore maintain the index; restore releases the replaced
index array. It is derived storage, not an additional snapshot field or a new
TY/MIR token-facing dependency. `token_boundary_index_smoke.fk` compares both
contracts against their original linear queries over live, empty, malformed,
unordered, restored, appended, and reused streams.

`freak_target` is the host-independent authority for the four current release
target identities and their canonical metadata: architecture, OS/environment,
pointer width, endianness, C data model, object format, symbolic link/entry
policies, artifact suffixes, and the deliberately conservative
calling-convention acceptance matrix. It does not probe the host or toolchain,
calculate physical type layout, lower function ABI signatures, or select LLVM
calling-convention spellings. Those later subsystems must consume this target
identity rather than create parallel target tables.
The v1 record admission budget is 512 bytes, larger than every canonical
record. Validation and raw framed-field readers reject oversized input before
parsing, bounding bootstrap word-scanning work on malformed records.

`freak_mir` owns the persistent Built-MIR representation: stable file/body and
node identities, CFG/local/place/rvalue storage, validation, diagnostics, and
the byte-stable MIR snapshot v10 protocol. `freak_mir_build` is the stateless
construction policy layer over HIR and TY. It keeps only request-scoped loop,
scope, and trust-lowering scratch and preserves `v4_mir_lower_ty` as the public
driver entrypoint. Meiya, codegen, query, and snapshot code consume the
representation directly; Meiya and LLVM own their TY-backed interpretation of
stored call spellings through canonical TY queries and never call construction
tasks. Return-loan source mapping remains Meiya-owned interpretation of
Built-MIR plus TY facts; persisting that derived policy would require an
explicitly versioned semantic/snapshot slice rather than this mechanical move.
The builder still
calls `freak_span`, `freak_diag`, `freak_lex`, and `freak_parse` directly while
the remaining token-based lowering families move behind semantic HIR/TY facts.
`check_v4.py` pins every direct span, diagnostic, lexer, parser, token-kind, and
span-sentinel symbol in an exact shrinking allowlist: additions fail, and
removals require the list to shrink in the same patch. The editor's existing
token-facing MIR helper calls resolve through `freak_mir_build` in this
mechanical slice; moving those source views to their eventual semantic owner
remains a separate tooling boundary slice and does not move editor facts or
storage into the builder.

`freak_expand` is currently an identity-only architecture stage. Its internal
ExpandedFile arena records an internal arena id, source file, forwarded parse
tree, and deterministic `identity:fileN:treeN` provenance. HIR always lowers
that carrier, including through its compatibility tree entrypoint. The public
`ExpansionId` and generated-node provenance value contracts live only in
`freak_macro_api`; expansion exposes narrow delegating bridges instead of
defining competing types. This bootstrap does not define user macros, attribute
rewriting, hygiene, gensyms, or execution hooks, and preserves all existing
frontend semantics.

### Keyword Casing Contract

`freak_lex` owns keyword classification for the currently implemented V4
vocabulary. Ordinary keyword words use their exact lowercase spelling and are
emitted as `keyword` tokens with that canonical value. Noncanonical forms such
as `Task`, `TASK`, and `ShApE` remain identifiers; when used where a declaration
keyword is required, `freak_parse` produces its normal targeted recovery
diagnostic. This preserves valid identifier spellings such as `Pilot`, `Some`,
and `SOME` instead of silently rewriting them.

This contract is V4-only: it neither changes shipping V3 behavior nor
pre-reserves bible destination vocabulary whose parser and semantic slices have
not landed. Concurrency and caller-prefix words therefore stay with their
future vertical slices instead of becoming lexer-only promises in this slice.

The single-word anime operators `NAKAMA` and `TSUNDERE` are intentionally
uppercase-only and retain those uppercase token values; mixed- or lowercase
spellings remain identifiers. The lexer emits `PLUS ULTRA` and `FINAL FORM`
as two identifiers each; MIR Build joins the uppercase pair when both words
sit on one line. Mixed-case phrase matching is not done yet.

All four anime operators lower natively with the bible 5.4 formulas
(`examples/anime_operators_native.fk`, gate
`check_v4_native_anime_operators`):

- `a PLUS ULTRA b` is `a * (1 + b * b)` and `a NAKAMA b` is
  `a + b + a * b * 0.1` (`a * b / 10` on `int`). Both sit at `+` precedence
  and associate left to right.
- `x FINAL FORM` is `x * x` and `x TSUNDERE` is `-x` (`not x` on `bool`).
  Both are postfix and bind tighter than prefix operators.
- Operands are `int` or `num` of one type (`TSUNDERE` also takes `bool`).
  `NAKAMA` reads both operands twice, `PLUS ULTRA` its right operand and
  `FINAL FORM` its operand, so those operands may not call anything; V4
  refuses them instead of spilling them. `PLUS ULTRA`'s left operand and
  `TSUNDERE`'s operand are read once and may call. Operators that re-read an
  operand nest at most 8 deep.
- A module that uses `FINAL FORM` prints "...FINAL FORM activating. Please
  stand by." once at build time. The bible's 5-second pause is not taken.

The
`keyword casing matrix` smoke fixes the canonical and identifier spellings,
adjacent identifier boundaries, parser dispatch, snapshot token values, and
noncanonical-keyword recovery diagnostic in one table-driven contract.

## Public Tooling Protocols

V4 tools speak small line protocols. Every transport-facing method is wrapped by `freak_lsp` as either:

```text
ok|<method>
<body>
```

or:

```text
error|<method>|<json-rpc-code>|<message>
```

Snapshot payloads are newline-delimited records. Fields are pipe-separated. Any field that can contain source text, snapshots, diagnostics, paths, or arbitrary payload bytes must be encoded by the snapshot helpers before it is placed on a line. Do not hand-roll escaping in transport code.

### Snapshot codec resource contract

Snapshot escaping, unescaping, line lookup, and field lookup must use the shared `word.snapshot_*` runtime primitives. Those primitives scan their input linearly and allocate each returned word at most once. A snapshot codec must never rebuild an escaped payload one character at a time with `char_at` plus concatenation: the bootstrap word runtime does not yet reclaim those intermediate heap words, so that pattern turns a small checkpoint into quadratic retained memory.

Record serializers must collect complete records in a temporary word array and finish with `word_join(parts)`. Repeatedly assigning `out = out + record` copies every prior record and retains every copied prefix. The native join computes the final byte count first, materializes the payload with one allocation, and consumes the temporary array. Its slot is returned to the runtime free list with a new generation on reuse, so repeated LSP snapshot requests cannot exhaust the LLVM array pool and a stale alias cannot address the replacement array.

Source validation records canonical IDs and paths while it performs the forward envelope scan. It must not reparse every earlier source line to detect duplicates. Manifest, diff-detail, and health serializers use the same join contract, while source diffs index source lines once before comparing paths. The `unit_snapshot_multisource_resource_smoke.fk` fixture exercises 192 source records through validate, manifest, diff, and health under a 64 MB process-tree ceiling.

HIR validation and restore index physical lines with `word.snapshot_lines()`:
the native C and LLVM implementations scan bytes and copy records linearly,
without per-byte `char_at` or per-record substring length rescans. The returned
scratch array owns the line words; `array_release` releases both. Empty input
produces an empty array, while blank/trailing lines and carriage returns are
preserved. Allocation failure returns a negative handle without partial data;
restore acquires the index before changing its live arena. The V3-to-LLVM native
pipeline regression runs the production HIR index helper. Owner and
child slots use bounded arrays sized from observed records, never untrusted
maximum IDs or declared counts. Duplicate, gapped, noncanonical, and orphan
slots fail validation before restore; wire order may place children before
owners. Local annotations use the same physical index with bounded owner/item
metadata and dense per-owner annotation slots; parent span bounds are decoded
once rather than reparsed for every annotation. File-slot reset owns and reuses
all forty-two child arrays, including the four derived semantic lookup indexes
and three shape-field storage arrays, one packed Const-fact array, three
packed route declaration arrays, two packed extern-return arrays, and one packed interpolation-plan array.
Cold initialization owns 45 outer handles;
each new file owns 42 child handles, and both failure cleanup and slot reuse
cover the complete set. The wire
format is v12: semantic lookup
indexes are rebuilt from validated stored facts,
not serialized as additional authority. Annotation ordinals preserve physical
record order within each item; a separate sorted offset index supports exact
declaration-start lookup in logarithmic work, while ordinal/count and task-return
lookups use direct item indexes. Construction helpers invalidate indexes;
completed lowering and whole-snapshot restoration finalize them before exposing
semantic queries. Lookup paths do not rebuild indexes or reconstruct syntax.
Parse publishes a derived closure-child index behind its existing count and
ordinal readers. It preserves physical child order for ClosureExpr,
ClosureParam and ClosureBody; other kinds and invalid parent keys retain the
original scanner. A closure-free tree owns a four-cell known-empty header.
A nonempty tree owns `4 + 6N + C` cells for N stored nodes and C indexed
children. One new outer registry retains at most one child per published tree.
Construction and supported node mutations advance the Parse revision; readers
stay cold until explicit publication after parsing or complete restore.
Replacement publication releases the previous derived child. Unavailable
storage retains authoritative scans and adds no snapshot fields.
MIR CFG validation counts predecessor edges once per body using one released
scratch child. Both If arms count, including equal targets; unavailable scratch
retains the original scanner and diagnostic order.
MIR body-control queries use an exact Never count in the existing statement-link
child: four summary cells precede its physical statement links. The block index
and Never summary have independent readiness. Append, type setters and slot
overwrites maintain the count; body replacement and successful compaction
invalidate it. Explicit lookup finalization rebuilds a cold summary, while
unavailable storage retains the allocation-free authoritative scan. Same-size
direct type-column edits must explicitly invalidate the summary; handle and
length changes are detected automatically. This adds no handles or snapshot
fields and preserves the existing control traversal limits.
Meiya mutable-exclusivity checking uses one request-owned candidate child for
large bodies. Loans proven to have no cross-block holder remain in their own
block's physical-order chain; expression, explicit, complex and malformed loans
remain conservative global candidates. Merging both chains preserves the first
physical conflict. It caches no holder or provenance result, retains every
conflict predicate, and releases scratch after checking. Small requests or
unavailable scratch use the original scan. Many genuinely spanning loans can
still require quadratic comparisons.
The [compiler scaling checkpoint](../../../benchmarks/v4/compiler_superlinear_speed.md)
records pinned before/after measurements, complete output equivalence and
remaining workload costs. Regression guards count actual getter/work activity;
CI also retains checked task-count and long-body timing measurements.

Task-parameter owner and `(item, ordinal)` lookups use stable sorted physical
record IDs and lower-bound search, preserving the first physical duplicate.
Partial construction and direct slot mutation retain linear first-match lookup
until finalization; parameters remain visible before their owner record exists.
HIR also retains ascending physical Impl candidates. A file with no Impl items
answers a completed candidate walk without inspecting ordinary items. MIR's
method and operator searches consume that walk through TY and preserve the
existing doctrine, target, instance and first-method predicates; numeric types
can still match user impls. This index occupies one packed child per HIR file.
TY retains one derived hash table per file for signature names, kind families,
the combined type family, and definition identities. Exact stored keys and
ascending physical IDs preserve first-match behavior across duplicate kinds.
Owner creation and ordinary appends maintain ready tables; direct slot
overwrites invalidate them, and complete lowering/restoration rebuilds from
active rows. Lookups read ready tables or fall back to authoritative linear
facts. Explicit owner finalization can recover after handle pressure clears.
Retained capacity never
adds inactive signatures to the lookup result or snapshot vocabulary.
Resolve retains one packed array containing name and name/kind hash tables.
Appends preserve the first physical symbol and update the tables incrementally.
Direct row restores invalidate them; complete loose-v1 restoration rebuilds
from final stored slots, including reordered, repeated and sparse rows.
Exact-key comparisons handle collisions, and unavailable index storage retains
linear lookup. Both name indexes remain derived and absent from snapshots.
The token-facing Impl compatibility boundary additionally uses a TY-owned
packed cache per observed HIR file: item start/end tokens and ordered Impl
method start/end tokens and ascending physical IDs for qualified Impl owners.
Its logical size is `9 + 6I + 2M + Q` cells for I items, M methods and Q
qualified Impl owners, with one retained child and no scratch handles.
Doctrine-method lookup walks this qualified list while retaining the existing
doctrine, owner and method matching rules. Publication
captures HIR, Parse and Lex owner revisions plus tree/stream identities;
same-size edits and restored/reused owners make reads cold until explicit
publication. Supported raw token/node edits call `v4_lex_note_stream_mutation`
or `v4_parse_note_tree_mutation`; token edits discard Lex offsets, which can
be republished with `v4_lex_rebuild_boundaries`. An unavailable revision array
keeps TY cold while Lex's original span scanner remains correct. These epochs
and token caches add no snapshot fields and do not persist method semantics.
MIR retains independent body-definition and body-name hash tables in one
file-local packed child (`3 + 2C` cells for bucket capacity C), plus two packed
children per body for block summaries and physical statement links. Definition
and name matches each retain the first physical body; literal `say` variadic
promotion also uses the name index for its common miss. Construction
maintains counts/links during live lowering; direct restores invalidate them,
and complete restoration republishes them. First return/condition ordering
and cold scans remain unchanged. Added costs are three global registries,
three file children and two body children, with no per-block handles.
Meiya retains one packed statement-to-path table per result, after its four
authoritative path columns, and one registry child per file. Numeric keys
include negative and sparse statement IDs; allocation follows observed path
count. Appends maintain physical path order, direct restores stay cold, and
whole restoration rebuilds. The block consumers use MIR's first/next walk.
Mutable exclusivity first inspects actual path kinds once. Files without
`Loan`/`LoanMut` rows skip write-by-path comparisons; stored loan summaries
cannot justify that shortcut. Loan-bearing comparisons and diagnostic order
retain their existing behavior.
These lookup readers never allocate or publish derived indexes, and derived
replacement children are released. Existing authoritative MIR/Meiya restore
storage retains its separate lifetime policy; bounded derived storage does
not imply bounded repeated whole-component restoration.
The annotation and return records require their exact field widths, and
duplicate annotation declaration starts within one file/item are rejected
before restoration. Capacity preflight preserves live facts when the extra
file-slot and index-scratch handle budget is unavailable.
Recoverable HIR allocation failure is not a semantic result: driver and editor
queries propagate failure without caching it or publishing empty downstream
facts. Retrying the same source after releasing handles recomputes the missing
facts. An invalid HIR handle is never reported as `hir-ok`.
Task returns also use bounded owner/item indexes
and require exactly one fact per ordinary Task, including when the payload
declares zero returns. `hir_snapshot_scaling_smoke.fk` covers 64/512 aliases,
512 annotations, 512 task returns, 512 parameters/tasks, 64 owners, long parent
records, malformed records, and repeated scratch-capacity
checks under a 1,024-handle limit and 64 MB process-tree ceiling.

Temporary graph, worklist, seen-set, and serializer arrays are request-scoped resources. Every path that allocates one must either consume it with `word_join` or release it with `array_release`, including failure exits. `mir_snapshot_resource_smoke.fk` repeatedly validates accepted and cyclic MIR graphs, and `query_invalidation_resource_smoke.fk` combines 96 `didChange` requests with 600 direct dependency invalidations. These C-backed resource fixtures are compiled with a test-only 1,024-live-handle limit matching the LLVM runtime pool; the production C runtime remains dynamically sized. Each fixture measures all remaining handle capacity before and after its workload and ends with a fresh-array probe under a 64 MB ceiling, so even one leaked handle fails instead of hiding behind low RSS or spare C table capacity.

Executable smoke runs report peak process-tree memory and have a 512 MB default ceiling. Every snapshot-named fixture uses a tighter 128 MB ceiling, and generated-C compilation is capped at 1 GB. Windows children start suspended, are assigned to a kill-on-close Job Object with an aggregate commit limit, and resume only after assignment, making that ceiling OS-enforced for the complete tree. POSIX runs use a fresh process group with group-wide RSS and swap monitoring; this is a sampled ceiling rather than a hard kernel allocation limit on hosts without an available cgroup controller. Stdout and stderr are drained by bounded readers with an 8 MB ceiling per stream, so a noisy descendant cannot move the same failure into Python's memory or a giant log file. Crossing a monitored ceiling terminates the entire process tree and fails the gate before sustained growth can expand the host pagefile.

The Python check coordinator streams generated C one fixture at a time. It never keeps a workspace-sized artifact dictionary: each C program is compiled or validated, released, and collected before the next fixture. Post-collection checkpoints enforce a 256 MB retained-memory ceiling and print the observed peak at the end of the run. The sample is current private usage on Windows, current RSS plus swap on Linux, and current RSS from `proc_pidinfo` on macOS; it is not a process-lifetime high-water mark. The checker self-tests this sampler before doing expensive work and fails closed if sampling is unavailable on Windows, Linux, or macOS. This ceiling covers the coordinator; the child-process ceilings above independently cover Clang and executable smokes.

The bootstrap `word` runtime still uses process-lifetime storage for completed word values. The 80-snapshot soak therefore measures and gates bounded linear retention under the 128 MB ceiling; request-scoped word arenas or full word reclamation remain runtime work beyond this bootstrap guard. The codec contract above removes the catastrophic quadratic copies and handle exhaustion, but it does not claim general-purpose garbage collection.

### `workspace/unitSnapshot`

Produces the current 00-Unit workspace snapshot. The method does not require a text payload.

```text
00-unit-snapshot|format=freak-00-unit-snapshot-v3|sources=<count>|sections=15|identity=<escaped-checkpoint-identity>
unit-source|<file-id>|<escaped-path>|<revision>|<escaped-fingerprint>|<escaped-text>
unit-section|<section-name>|<escaped-checkpoint-identity>|<escaped-section-payload>
end|freak-00-unit-snapshot-v3
```

The source records describe the current `freak_session` source database. The checkpoint identity folds the source identity and content digests for all 15 sections in canonical order, including identity expansion between parse and HIR, so a section cannot be transplanted from a different checkpoint even when source text is unchanged. This is an integrity checksum, not an authentication primitive. Section records are owned by `freak_snapshot`; each section is allowed to change internally only when its format helper and validator change together. Standalone expansion- and HIR-component restore dirty their cached query families and transitive dependents before arena-slot reuse; full prevalidated 00-Unit restore instead keeps both component restores raw before installing the checkpoint's saved query section. HIR v12 validation requires canonical alias-target, local-annotation, ordinary-task declared-return/parameter, Const, shape-field, and route-case/field spans; exact child ownership/slot identity; closed return-form and parameter-mode vocabularies; exact declared counts; and validation-before-mutation restore. Adding the expansion section changes the complete checkpoint format from v2 to v3; v2 payloads are rejected rather than reinterpreted.

Standalone component restore accepts structurally validated, detached records;
it does not authenticate the payload or prove that its file/expansion IDs match
the caller's live source context. Treat these payloads as trusted compiler state.
Callers must serialize arena mutation and supply matching source/parse/expansion
provenance before combining independently restored components with syntax-backed
queries. The full 00-Unit envelope provides checkpoint integrity/linkage checks,
not authentication or concurrent-restore safety.

### `workspace/unitSnapshotManifest`

Validates and summarizes a 00-Unit snapshot. With no text payload, it summarizes the current workspace snapshot. With a text payload, the payload must be a `freak-00-unit-snapshot-v3` document.

```text
00-unit-manifest|format=freak-00-unit-manifest-v1|ok=<0-or-1>|payload-format=<format>|payload-bytes=<bytes>|payload-lines=<lines>|sources=<count>|declared-sources=<count>|sections=<count>|declared-sections=<count>|malformed=<count>|validation=<escaped-message>
source|<file-id>|path=<escaped-path>|revision=<revision>|fingerprint-bytes=<bytes>|text-bytes=<bytes>
section|<section-name>|bytes=<bytes>|lines=<lines>|records=<records>|ok=<0-or-1>|validation=<escaped-message>
end|freak-00-unit-manifest-v1
```

Use this endpoint for import validation when a caller does not want to mutate compiler state. Validation can run in a fresh process: TY records receive detached structural validation, then `freak_snapshot` installs only the serialized source/lex/parse/expand/HIR/resolve context, runs strict TY linkage checks, and rolls the parent arenas back before returning. There is no public `workspace/unitSnapshotImport` endpoint yet; validation-only imports are modeled as manifest or health requests.

Temporary parent-context probes use raw component restores, not publication
wrappers. They preserve live query bytes, generations, dirtiness, invalidation
counters, and telemetry, and restore the semantic/per-slot expansion generations
alongside the parent arenas. Existing public expansion IDs therefore remain
valid after accepted, rejected, or repeated validation. Actual component and
full-unit restores still refresh provenance identities. The
`unit_snapshot_validation_query_purity_smoke.fk` fixture guards both behaviors.

### `workspace/unitSnapshotDiff`

Compares two complete unit snapshots. The text payload must be a diff input envelope:

```text
00-unit-diff-input|format=freak-00-unit-snapshot-diff-input-v1
before|<escaped-before-snapshot>
after|<escaped-after-snapshot>
end|freak-00-unit-snapshot-diff-input-v1
```

For in-process tooling and smoke runners, the same envelope also accepts snapshot refs:

```text
00-unit-diff-input|format=freak-00-unit-snapshot-diff-input-v1
before-ref|<escaped-before-ref>
after-ref|<escaped-after-ref>
end|freak-00-unit-snapshot-diff-input-v1
```

The response starts with a summary record, then optional detail records, then the terminator:

```text
00-unit-diff|format=freak-00-unit-snapshot-diff-v1|ok=<0-or-1>|before-ok=<0-or-1>|after-ok=<0-or-1>|before-manifest-bytes=<bytes>|after-manifest-bytes=<bytes>|before-manifest-lines=<lines>|after-manifest-lines=<lines>|sources-added=<count>|sources-changed=<count>|sources-removed=<count>|sources-unchanged=<count>|sections-added=<count>|sections-changed=<count>|sections-removed=<count>|sections-unchanged=<count>|query-invalidations-added=<count>|core-invalidations-added=<count>|syntax-invalidations-added=<count>|lex-invalidations-added=<count>|parse-invalidations-added=<count>|expand-invalidations-added=<count>|hir-invalidations-added=<count>|resolve-invalidations-added=<count>|ty-invalidations-added=<count>|mir-invalidations-added=<count>|borrowck-invalidations-added=<count>|diagnostics-invalidations-added=<count>|editor-invalidations-added=<count>|semantic-at-invalidations-added=<count>|hover-invalidations-added=<count>|definition-at-invalidations-added=<count>|document-symbols-invalidations-added=<count>|completion-invalidations-added=<count>|query-entries-added=<count>|query-entries-changed=<count>|query-entries-removed=<count>|before-validation=<escaped-message>|after-validation=<escaped-message>
source-diff|...
section-diff|...
query-invalidation-diff|...
query-entry-diff|...
end|freak-00-unit-snapshot-diff-v1
```

The invalidation counters are the public contract for source-change reporting. `textDocument/didChange` summaries and 00-Unit diff health must agree on all 18 report-field names and their classification into 15 concrete query families plus the three aggregate totals (`all`/`query`, `core`, and `editor`).

### `workspace/unitSnapshotHealth`

Runs health checks against a snapshot or a snapshot diff input. With no text payload, it checks the current workspace snapshot. With a snapshot payload, it checks that snapshot. With a diff input payload, it checks both snapshots and appends a `health-diff` record.

The diff-input form accepted here is the same `00-unit-diff-input` envelope documented under `workspace/unitSnapshotDiff`, including the `before-ref` / `after-ref` variant for in-process tooling.

```text
00-unit-health|format=freak-00-unit-health-v1|ok=<0-or-1>|snapshot-ok=<0-or-1>|snapshot-bytes=<bytes>|manifest-bytes=<bytes>|manifest-lines=<lines>|sources=<count>|sections-ok=<count>|sections-bad=<count>|query-entries=<count>|query-dirty=<count>|query-invalidations=<count>|query-hits=<count>|query-misses=<count>|query-stores=<count>|validation=<escaped-message>
health-query|ok=<0-or-1>|generation=<id>|generations=<count>|entries=<count>|dirty=<count>|edges=<count>|invalidations=<count>|telemetry=<count>|hits=<count>|misses=<count>|stores=<count>|validation=<escaped-message>
health-section|name=<section-name>|ok=<0-or-1>|bytes=<bytes>|records=<records>|validation=<escaped-message>
health-diff|ok=<0-or-1>|sources-added=<count>|sources-changed=<count>|sources-removed=<count>|sections-added=<count>|sections-changed=<count>|sections-removed=<count>|query-invalidations-added=<count>|core-invalidations-added=<count>|syntax-invalidations-added=<count>|lex-invalidations-added=<count>|parse-invalidations-added=<count>|expand-invalidations-added=<count>|hir-invalidations-added=<count>|resolve-invalidations-added=<count>|ty-invalidations-added=<count>|mir-invalidations-added=<count>|borrowck-invalidations-added=<count>|diagnostics-invalidations-added=<count>|editor-invalidations-added=<count>|semantic-at-invalidations-added=<count>|hover-invalidations-added=<count>|definition-at-invalidations-added=<count>|document-symbols-invalidations-added=<count>|completion-invalidations-added=<count>|query-entries-added=<count>|query-entries-changed=<count>|query-entries-removed=<count>
end|freak-00-unit-health-v1
```

`health-diff` is optional and appears only for diff input payloads.

### Restore And Import Paths

`workspace/unitSnapshotRestore` mutates compiler state from a complete 00-Unit snapshot payload:

```text
ok|workspace/unitSnapshotRestore
00-unit-snapshot-restore ok=<0-or-1> ...
```

Per-section restore endpoints accept a section snapshot payload and return the section restore report:

```text
workspace/lexSnapshotRestore
workspace/parseSnapshotRestore
workspace/expandSnapshotRestore
workspace/hirSnapshotRestore
workspace/resolveSnapshotRestore
workspace/tySnapshotRestore
workspace/mirSnapshotRestore
workspace/borrowckSnapshotRestore
workspace/diagnosticsSnapshotRestore
workspace/semanticSnapshotRestore
workspace/hoverSnapshotRestore
workspace/definitionSnapshotRestore
workspace/documentSymbolsSnapshotRestore
workspace/completionSnapshotRestore
```

Requests without the required text payload return `error|<method>|-32602|method requires snapshot text`.

Query cache import and restore are separate because the query engine is allowed to validate cache payloads without installing them:

```text
workspace/querySnapshotImport
workspace/querySnapshotRestore
workspace/querySnapshotConfirm
```

## Crate Boundary Rules

`freak_macro_api` is the single public ownership boundary for future macro
contracts. It owns `ExpansionId`, generated-node provenance, `MacroContext`,
immutable source/AST/node/span view handles, and structured macro diagnostics.
Its v1 capability set is closed to read-only views, diagnostic submission, and
syntax builders; unknown capabilities fail closed. Filesystem, network,
environment, clock, randomness, and process access are not capabilities.
Span views are canonical and bounded by their source metadata. Structured
diagnostics preserve their own length-prefixed fields; conversion to the
bootstrap pipe-delimited compiler diagnostic fails closed when a field cannot
be represented without corruption. A diagnostic span must name the same source
as its expansion identity in both construction and validation. Builder node
spans must likewise belong to the builder context's expansion source; a valid
span from a different source is an invalid contract, not an unsupported one.
Node views require their AST and span handles to name the exact same immutable
source view, including revision. Expansion identities use canonical numeric
fields and carry the owning ExpandedFile slot's semantic restore generation so
restored or reused arena slots cannot impersonate stale macro contexts.

The bootstrap exposes no macro host and executes no built-in or third-party
macro. Diagnostic submission and builder operations return deterministic
`unsupported` results without mutating compiler state. The major API version is
an exact compatibility boundary; hosts may accept only supported minor versions
within that major. Canonical contexts retain their encoded supported minor
version rather than requiring the host's newest minor. Future expansion code
consumes these public identities, while
dependency guards reject parser/query/TY/MIR/backend internals in the API crate
and reserved macro implementation internals in later compiler crates.

Future V4 work must preserve the split that 00-Unit exists to prove:

```text
storage/query owner -> freak_snapshot formats -> freak_lsp transport wrapper
```

- `freak_driver` orchestrates source setup, core compiler queries, and diagnostics. It must not own snapshot serializers, editor-facing arenas, hover data, completion data, definition records, or document-symbol records.
- `freak_editor` owns editor analysis: semantic-at, hover, definition, document-symbol, and completion arenas plus their query APIs.
- `freak_snapshot` owns all snapshot wire formats, validators, manifests, diffs, health reports, restore coordination, and invalidation contract reports.
- `freak_lsp` owns request dispatch and response envelopes only. It should call compiler APIs and wrap the result as `ok|` or `error|`; it should not store compiler facts or define snapshot formats.

When adding a new V4 tool endpoint:

1. Put the fact storage and query computation in the crate that owns the domain.
2. Put every line format, validator, restore helper, manifest field, diff field, and health field in `freak_snapshot`.
3. Add only the transport method name and wrapper in `freak_lsp`.
4. Add a smoke fixture under `src/compiler/v4/tests`.
5. Run `python src/compiler/v4/check_v4.py`.

## Checks

Run the V4 bootstrap checks from the repository root:

```powershell
python src/compiler/v4/check_v4.py
```

The harness verifies crate existence/order, ASCII source, individual parser acceptance, flattened-crate type checking, and transpilation of every `src/compiler/v4/tests/*.fk` smoke fixture.

The bootstrap contract is now stricter: every `src/compiler/v4/tests/*.fk`
fixture must also appear in `EXECUTABLE_SMOKES` inside
`src/compiler/v4/check_v4.py`. If a fixture exists without a runtime smoke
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
python src/compiler/v4/check_v4.py --fast
python src/compiler/v4/check_v4.py --smoke "query invalidation"
python src/compiler/v4/check_v4.py --smoke extern --smoke module
python src/compiler/v4/check_v4.py --smoke-shard 1/6
python src/compiler/v4/check_v4.py --smoke unit_snapshot_smoke
python src/compiler/v4/check_v4.py --smoke unit_snapshot_const_smoke
python src/compiler/v4/check_v4.py --smoke unit_snapshot_diff_smoke
python src/compiler/v4/check_v4.py --smoke-exclude unit_snapshot --smoke-shard 1/6
```

- `--fast` keeps the full front-end and fixture-transpile coverage, but skips runtime executable smokes.
- `--smoke` narrows execution to matching runtime smokes by name, fixture file, or fixture stem.
- `--smoke-exclude` removes matching runtime smokes before shard selection; CI uses this to keep the unit-snapshot, unit-snapshot-const, and unit-snapshot-diff lanes out of the general shard matrix.
- `--smoke-shard INDEX/TOTAL` deterministically partitions the selected runtime smokes; CI uses it to fan the executable lane out without changing what each smoke proves.
- Full mode still remains the bootstrap gate; the harness now reuses runtime smoke transpiles and skips unchanged `clang` rebuilds when the generated C and runtime shim are identical.
