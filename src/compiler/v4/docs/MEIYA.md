# Meiya: the V4 borrow checker

Meiya (`crates/freak_borrowck`) is V4's ownership analysis. It runs on MIR,
after MIR Build and before codegen, and it decides three things for every
body: whether the program respects FREAK's ownership rules (bible section 4),
where every owned value dies, and which values need a runtime drop flag. It
then hands those facts to the Runtime MIR stage (`crates/freak_mir_transform`),
so codegen never has to ask an ownership question.

## Where Meiya sits

```text
freak_mir_build --Built MIR--> freak_borrowck (Meiya) --Analysis MIR--> freak_mir_transform --Runtime MIR--> freak_codegen_llvm
                                   |                                        |
                                   +-- diagnostics (the build stops here)   +-- explicit Drop / DropIf / DropSlot,
                                   +-- sealed drop plan                         cleanup blocks, drop flag updates
```

Built, Analysis and Runtime MIR are three states of the one `freak_mir`
representation, not three IRs. The exact contract is "Runtime MIR contract"
below.

## One check, step by step

`v4_borrowck_check_mir(file_id, mir_id)` creates one result per MIR body and
runs, per body:

1. **Preflight.** Owned-word and control-flow plans from MIR must be valid,
   otherwise every body is `blocked` before traversal.
2. **Bounds.** The place-address graph must fit the resource budget;
   otherwise the body is refused ("Meiya cannot prove the place address plan
   within available resources") instead of being half-checked.
3. **Paths.** `collect_body_paths` records every `Write`, `Copy`, `Move`,
   `Loan`, `LoanMut`, `Drop`, `DropIf`, `Return`, `ReturnLoan` and
   `ReturnLoanMut` over places.
4. **Checks**, each its own pass: fixed (immutable) bindings, `lend`
   contracts, returned lends against declared lifetimes, `Shared<T>` guard
   escapes, stored call results that carry loans, lends erased into `dyn`,
   lends in dynamic storage, loan-capturing closures in aggregates, repeated
   `lend mut` in one aggregate, mutable exclusivity, exclusive loans, reads
   under a mutable loan, explicit moves of loans, loans that outlive the block
   of their source, partial moves, and uses of moved word bindings.

   Checks compare paths as text. In a body where two locals share a name, each
   place, use and capture is spelled with its own local id, so an inner binding
   never stands in for the outer one; diagnostics still print the source name.
5. **Counts.** Loans, moves and drops per body go into the result, and
   provenance telemetry is stored for the snapshot.

A body is `clean` or `blocked`. Any error stops the build after the
`borrowck` stage.

## What Meiya knows

- **Moves.** Non-copy values (`word`, lists, maps, shapes that own them,
  owned `dyn`, closures that capture owners) move on assignment, call and
  return. Use after move is an error, also later in the same statement, and
  a move the next pass of a loop would repeat is one too, unless the value is
  filled again first (`x = f(x)`). A task value is a code address and Copy. A value moved on some paths only gets a
  drop flag.
- **Loans.** `lend` is shared, `lend mut` is exclusive. Loans are tracked
  through locals, aggregate fields (projection-aware holders), closure
  captures, method receivers and stored call results.
- **Lifetimes.** Borrowed returns (`-> lend 'a T`) are checked against
  declared, signature-derived contracts: each returned origin must come from
  a parameter that honors the lifetime. This is a contract-region source-set
  and non-lexical liveness analysis, not full region inference.
- **Drops.** For each owned local: where it dies, whether it needs a flag,
  the whole and partial moves of every moving rvalue, and ordered `Drop`,
  `DropIf` and `DropSlot` rows at each site (before a statement, on
  replacement, at a return, on a branch edge, at the default return).
- **`Shared<T>` guards.** A `.borrow()` / `.borrow_mut()` guard may not
  escape. The `trust me` honor ladder and the raw-pointer surface are carried
  in MIR alongside these facts (see the record below).

## Ownership contract

What owns a value, who drops it, and where each rule is proven. Evidence
names are `tests/v4_safety/cases/` files unless they start with `examples/`
or `tests/`; `tests/v4_review_guards/test_ownership_contract.py` checks that
every one exists.

**Aggregates.** A shape, tuple, fixed array, route, `maybe` or `result` owns
the owned values in its slots; a list, map or set owns its elements.

- Moving a whole aggregate moves every part. Moving one part (`p.name`,
  `t.1[0]`) leaves the others with the owner: the part cannot be read again,
  the whole cannot be used, and the rest still drops at the owner's end. A
  store to the part repairs it.
  Evidence: `borrowck_moves/partial_move_sibling_fields`,
  `borrowck_moves/partial_move_then_whole_use`,
  `borrowck_moves/partial_move_repaired`,
  `borrowck_moves/partial_move_repaired_one_branch`,
  `examples/drops_native.fk`.
- A part moved on some paths only is empty at the join, and its release of an
  empty part does nothing; a whole aggregate moved on some paths only has a
  drop flag. An element moved out of a list leaves a hole that a later read
  refuses. Evidence: `borrowck_moves/branch_reinit_only_one_arm`,
  `dyn/list_element_hole_panics`, `examples/lists_nested_native.fk`.
- A store into a slot releases the slot's old value after the new one is
  built. Evidence: `borrowck_moves/move_into_own_reassignment`,
  `borrowck_moves/self_store_shadowed`, `examples/drops_try_native.fk`.
- A part read off a temporary keeps that part and releases the rest at the
  end of the statement's block. Evidence:
  `borrowck_moves/temporary_part_use_after_move`,
  `examples/temporaries_native.fk`.
- A `when` or `check` arm takes only the part it binds. Evidence:
  `borrowck_moves/when_payload_move_then_use`,
  `examples/when_places_native.fk`.

**Closure environments.** The environment lives in the frame that creates the
closure.

- A borrow or `mut` capture is the address of the owner's storage. The owner
  keeps the value and drops it; a store through a `mut` capture releases the
  old value in place. A `copy` capture is refused for owned values.
  Evidence: `borrowck_closures/mut_capture_blocks_observe`,
  `borrowck_closures/mut_closure_result_twice_run`,
  `borrowck_closures/copy_capture_word`.
- `move` moves the value into the environment, whose first word is its
  release. The one call hands every captured value to the body, which drops
  what it does not move on; a closure that is never called releases the
  environment where it goes out of scope, under a flag when only some paths
  call it. Evidence: `borrowck_closures/move_capture_conditional_run`,
  `borrowck_closures/generic_closure_word_move_capture`,
  `borrowck_closures/dyn_capture_moved_in`,
  `examples/closures_owned_native.fk`.
- An owning closure is one owner: it moves on assignment, and a second call
  is a use after move. It never leaves its frame. Returning it, passing it as
  a task value or storing it in another value is refused by name, because a
  task value is a Copy pair of pointers that cannot own an environment.
  Evidence: `borrowck_closures/oneshot_called_twice`,
  `borrowck_closures/move_capture_then_use`, and the refusals in
  `check_v4_native_closures_owned`.

**Receivers and lends.** The mode in the signature decides, not the call
site.

- A by-value parameter or `self` is the callee's: it moves in at the call and
  the callee drops it. Evidence: `borrowck_moves/method_value_self_consumes`,
  `borrowck_moves/say_by_value_self_word_run`.
- `lend` / `lend mut` (and `lend self` / `lend mut self`) is the address of
  the caller's place. The callee never drops it and cannot move out of it; a
  whole store through `lend mut` releases the caller's old value. Evidence:
  `borrowck_lends/move_out_of_lend_param`,
  `borrowck_lends/method_lend_self_write`,
  `borrowck_moves/method_lend_mut_self_reuse`, `examples/lend_abi_native.fk`.
- A returned loan owns nothing and keeps its arguments on loan while it is
  used; a plain result ends the call's loans. Evidence:
  `borrowck_lends/binary_result_loan_ends_run`,
  `borrowck_lends/loan_local_reborrow_outlives`,
  `borrowck_closures/mut_closure_result_twice_run`.
- A receiver that is a temporary is stored first and dropped by the caller.
  Evidence: `examples/temporaries_order_native.fk`.
- A C boundary owns nothing: owned values cross only as `lend word` bytes.
  Evidence: `examples/c_words_native.fk`.

**Generics.** Ownership is decided per instance, after substitution. The
template is checked for every type argument (a `T` moves unless it is known
to be Copy), then each instance gets its own Meiya check, its own drop plan
and its own closures, so `T = int` drops nothing where `T = List<word>` drops
a list. No template reaches codegen. Evidence:
`borrowck_moves/generic_instances_own_run`,
`borrowck_moves/statement_generic_instance_moves_twice`,
`borrowck_closures/generic_closure_word_move_capture`,
`examples/generics_native.fk`, `examples/generics_lists_native.fk`,
`tests/generic_instance_snapshot_smoke.fk`.

**Panic path.** A panic ends the process: it reports, flushes and exits
(status 101) or aborts, and unwinds no frame. No value is dropped on that
path, no cleanup list names one, and codegen emits no landing pad, so a value
that is half moved when the panic happens is never released twice. Unwinding
(tier 5) replaces this rule with cleanup blocks from the same drop plan.
Evidence: `borrowck_moves/panic_leaves_owners_alone`,
`borrowck_moves/eventually_panic_ends_exit_path`,
`numeric/trap_uses_panic_status`.

**What Runtime MIR reads.** Whether a value is moved, needs a drop, its drop
mode, whether it needs a flag and where cleanup runs are sealed in the drop
plan. A body's loan set and its return-loan origins are Meiya facts too
(`v4_borrowck_result_path_count` with `v4_borrowck_path_kind` rows `Loan`,
`LoanMut`, `ReturnLoan` and `ReturnLoanMut`), valid while
`v4_borrowck_result_is_current` holds. Runtime MIR carries no loans, so the
transform reads neither, and a Runtime MIR snapshot does not exist: the plan
is recomputed from Built MIR, and no snapshot code names it.

## What Meiya refuses by name

When a program is outside what Meiya can prove sound yet, it says so instead
of guessing, for example: storing a loan-capturing closure in dynamic or fixed
aggregate storage, erasing a lend-bearing value into a `dyn` doctrine, or a
`MutCallable` call through an immutable lend. These are named diagnostics
that `tests/v4_safety` pins, and each one is a later checklist row.

## Testing Meiya

- `tests/v4_safety/` holds the safety corpus: small programs whose leading
  `--` directives say whether V4 must accept, refuse (with which diagnostic)
  or trap. Areas include `borrowck_lends`, `borrowck_moves`, `mutability`,
  `bounds` and `option_result`. Run `python -u tests/v4_safety/run_safety.py`.
- `src/compiler/v4/tests/borrowck_*` smokes pin Meiya's facts, snapshot
  format (`freak-borrowck-snapshot-v2`, v1 still importable) and resource
  bounds through `check_v4.py`.
- `docs/v4-memory-safety-review.md` (repository docs) maps every "memory
  safe" claim to the Meiya check, drop plan or runtime check behind it, and
  lists the open holes.

The rest of this doc is the record: the MIR authority split, the Runtime MIR
contract, and the borrow checker landings (lends, borrowed returns, lifetimes,
`Shared<T>` / `Weak<T>`, honor levels) as they arrived.

## MIR authority and construction boundary

`freak_mir` owns persistent Built-MIR identities, records, local/place/rvalue
accessors, CFG validation, stored diagnostics and the canonical snapshot format.
Its constructors and setters maintain those records; they do not lower source
syntax. Live and detached snapshot validation belong to this authority and
retain the same structural admission rules.

`freak_mir_build` owns HIR/Resolve/TY-to-Built-MIR construction: source expression
and statement lowering, scope and control-flow wiring, construction diagnostics,
and checked compaction before publication. It reads no token itself: `freak_hir`'s
source forms say how a region is written, and the syntax allowlists are empty. Moving lowering into the authority would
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
- Where a temporary or a word global is released. Word global releases, loan
  temporaries and which rvalues yield a fresh owned value are Runtime MIR
  facts (`v4_mir_runtime_*_releases_*`, `v4_mir_runtime_rvalue_is_fresh_*`),
  and so is whether an expression statement releases the value it discards
  (Meiya records it in the drop plan's per-rvalue discard cell; codegen asks
  `v4_mir_runtime_discard_releases_value`), and whether a projection of a
  call result observed in place releases the rest of that temporary (the
  per-rvalue rest cell, read through
  `v4_mir_runtime_projection_releases_rest`). Codegen only picks the glue by
  type and runs it at the call's result slot. Aggregate globals holding
  owned storage carry a plan flag as well
  (`v4_mir_runtime_store_releases_global_leaves`,
  `v4_mir_runtime_global_releases_leaves`); main's exit lines are placed
  while the plan is sealed.
- HIR, Resolve, the lexer or the parser (guarded, see Crate Boundary Rules in ARCHITECTURE.md).
- A callee, method, operator or generic substitution by name (A3 seals these
  in MIR; codegen's remaining TY name lookups are an exact, shrinking
  allowlist in `check_v4.py`).

**The transform may read** Built MIR, Meiya's sealed queries (is moved, needs
drop, drop mode, flag required, loan set, return-loan origins, cleanup
requirement) and TY layout facts. It references no lexer, parser, HIR,
Resolve or LLVM emission task. Today it asks Meiya only to run or reuse a
check, read that check's diagnostics and per-body results, validate each
local's drop fact, and publish the drop plan; whether a value is moved,
needs a drop, its drop mode, whether it needs a flag and where cleanup runs
arrive sealed inside that plan. `check_v4.py` holds the exact list
(`MIR_TRANSFORM_MEIYA_QUERIES`). Loan sets and return-loan origins are not
read, because Runtime MIR carries no loans; they join the list with their
first Runtime MIR consumer.

**Validation before codegen.** Every owned value is dropped exactly once or
moved on every path to every exit, including a value dropped by replacement
and the value that replaces it; `DropIf` names a flag local; no
analysis-only operation is left; every cleanup block ends in its exit's
terminator; every block still has exactly one terminator.

**Not in this contract:** a Runtime MIR snapshot (none until a consumer needs
one) and panic-path cleanup (waits for unwinding).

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
Word globals are named the same way: which `Assign` releases a word
global's old value, and which globals main's normal return releases. Owned
temporaries are still placed by codegen during this transition.

`v4_scale_bench.py` reports `transform` at the `v4_mir_transform_runtime`
call in the native build path, where it reuses the already measured Meiya
result. The `codegen` timing excludes that call and its measurement overhead.
Stage rows report current RSS and the cumulative peak within the compiler
process. Older checkouts without the transform and older frozen benchmark
tools still report their original inclusive `codegen` timing.

## Borrow checker landings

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
guard. Runtime counters, borrow-state guards and the box layout are native
(see CODEGEN.md, "Native Shared and Weak"); `Send`/`Sync` remains a later
slice.
`trust me "..." on my honor as .level` now carries the honor ladder in MIR:
`.cadet`, `.pilot`, `.ace`, `.commander`, and `.humanity` are validated,
unknown levels diagnose, raw-pointer reads require at least `.cadet`, and
raw-pointer writes require at least `.pilot`. The method forms `.read()` and
`.write(value)` now lower through MIR/LLVM as the same load/store operations as
`*ptr` and `*ptr = value`, including arity, mutability, and honor diagnostics.
