# Compiler pipeline

What happens to one source file, stage by stage. The driver of record is
`tools/build_llvm.fk`, the entry tool that becomes the V4 compiler; it calls
each crate once, in order, and prints what each stage found. Crate ownership
and the boundary rules are in [ARCHITECTURE.md](ARCHITECTURE.md). Ownership
analysis is in [MEIYA.md](MEIYA.md) and LLVM lowering in [CODEGEN.md](CODEGEN.md).

## Invoking the compiler

```text
freak-v4-engine <source> <target> [panic] [root-mode] [module-check] std=<std root>
```

- `target` is a canonical `freak_target` triple: `x86_64-unknown-linux-gnu`,
  `aarch64-unknown-linux-gnu`, `aarch64-apple-darwin`,
  `x86_64-w64-windows-gnu` or `wasm32-unknown-wasip1`.
- `panic` is `unwind` (default) or `abort`.
- `root-mode` is `strict` (default; bible 17.4: no root statements) or
  `bootstrap`, the explicit per-file compatibility mode that admits V3-style
  root `pilot` globals and executable root statements. The compiler crates
  and V3 scripts (the parity corpus) build in bootstrap mode.
- `module-check` reads the emitted text back into the typed module (backend
  lane B1), checks it and prints it from the module.
- `std=<root>` names the standard library (`std.toml` and its modules). V4
  cannot read `FREAK_HOME` or its own path, so the build tool says where std
  is. Without it only the `std::mem` and `std::ffi` facades exist.

Nobody types this line by hand. `build_v4.py`, the preview launcher behind
`freak ... --v4`, and the test harnesses build it.

## Stages

| # | Stage | Crate(s) | Input -> output |
| --- | --- | --- | --- |
| 0 | Read | `tools/build_llvm.fk` | `fs::read_checked`; a missing file, a directory or an I/O error stops here (`v4-source-read-error=`) |
| 1 | Module graph | `freak_driver` | entry HIR -> every module its `use` lines reach (user files, `hangar.toml` packages, std rows), joined into one input |
| 2 | Lex | `freak_lex` | text -> lossless token stream with trivia, spans and lexical diagnostics |
| 3 | Parse | `freak_parse` | tokens -> resilient tree; malformed source becomes `ErrorNode` / `IncompleteNode`, not an abort |
| 4 | Expand | `freak_expand` | tree -> `ExpandedFile` carrier with identity provenance (no user macros yet) |
| 5 | HIR | `freak_hir` | expanded tree -> syntax-independent items, def ids, declaration facts (task bodies are not stored yet) |
| 6 | Resolve | `freak_resolve` | HIR -> semantic index, name/def lookup, duplicate diagnostics |
| 7 | TY | `freak_ty` | resolved HIR -> signatures, type facts, generics, doctrines, layouts |
| 8 | MIR | `freak_mir_build` into `freak_mir` | HIR + TY -> Built MIR bodies (CFG, locals, places, rvalues), closure bodies included; loops, `isekai`, `eventually`, pipes and interpolation are desugared here |
| 9 | Meiya | `freak_borrowck` | MIR -> moves, loans, lifetimes, drop facts, ownership diagnostics |
| 10 | Entry | `freak_codegen_llvm` | the native entry contract (`task main`, or a module init body) |
| 11 | Runtime MIR + codegen | `freak_mir_transform`, `freak_codegen_llvm` | Meiya's facts become explicit drops and cleanup; MIR lowers to LLVM bodies |
| 12 | Target check | `freak_codegen_llvm` + `freak_target` | named native-contract errors for the selected target |
| 13 | Module | `freak_codegen_llvm` | `v4_codegen_llvm_module_text`: one LLVM IR module for the target |

The expand stage has no call of its own in the build tool:
`v4_hir_lower_tree` always lowers through the expansion carrier.

After the module, `build_v4.py` (or the preview launcher) checks the text
against the LLVM floor (`llvm_text_floor.py`, LLVM 15), then links it with
Clang against the native runtime ([RUNTIME.md](RUNTIME.md)). The in-process
LLVM bridge and RAILGUN are alternative ways to turn the same module into an
object ([CODEGEN.md](CODEGEN.md)).

## What the compiler prints

The compiler speaks a line protocol on stdout that the build tools parse:

```text
v4-module id=0 origin=entry start=0 end=812 path=/abs/prog.fk     (multi-module builds)
v4-build-stage=modules diagnostics=0
v4-build-stage=lex diagnostics=0
v4-build-stage=parse diagnostics=1
2|0@120:131|<message>|<help>                (one record per diagnostic)
v4-errors=1
v4-aborted-after=parse
```

A successful build ends with `v4-diagnostics lex=0 parse=0 ...`,
`v4-errors=0`, the marker line `@@V4-MODULE` and the module text.
Diagnostic records are `severity|span|message|help` with byte spans into the
joined input; `build_v4.py` maps each one back to `file:line:col` with the
module table above. Other stop lines are `v4-native-contract-error=...` (a
form or target V4 refuses by name) and `v4-module-rejected`.

**Errors stop the pipeline.** Each stage counts error and fatal diagnostics;
when the count is not zero the compiler prints `v4-aborted-after=<stage>` and
exits without running the next stage. Warnings and notes do not stop it.

## Two ways to run the front end

- **One-shot builds** (`tools/build_llvm.fk`) call each stage directly, once.
  A batch compile gains nothing from memoization.
- **Editor and tool requests** go through `freak_driver`'s cached entry
  points (`v4_lex_text_cached` ... `v4_borrowck_text_cached`), which store
  each stage's id in the query cache under a per-file key. Repeated requests
  for unchanged text reuse every stage. See [QUERY-SYSTEM.md](QUERY-SYSTEM.md).

Both paths call the same crate functions, so a stage behaves the same in
`freak build --v4` and in the language server.

## Adding a language form

A new form is a vertical slice, not a crate-at-a-time job: lexer and parser
accept it, HIR records it as facts, TY types it, MIR Build lowers it, Meiya
checks its ownership, codegen lowers it or refuses it by name, and the editor
and snapshot layers carry its facts. Each step gets a smoke fixture. The
checklist in [CONTRIBUTING.md](CONTRIBUTING.md) lists the files to touch.

The rest of this doc is the record of language contracts V4 implements, as
they landed: loops, the semantic core and its HIR boundaries, the tier 4
language surface, modules and std, and keyword casing.

## Loops: `while` and counted forms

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
`python src/compiler/v4/tools/check_v4.py --smoke v35_while_contract --smoke v35_native_while_execute --smoke v35_native_while_casing_execute`.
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
`python src/compiler/v4/tools/check_v4.py --smoke v35_counted_contract --smoke v35_native_counted_execute`.
Ungrouped multiline condition continuation remains separate; the frozen
bootstrap source pin is unchanged.

## Semantic core and the HIR boundaries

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
`v4_hir_form_compact_text`) to rediscover the declared type. This includes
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
asks HIR's source forms for patterns, initializer boundaries, places, and CFG
construction. Four `v4_ty_type_text` consumers remain allowlisted
(associated-method owners, list constructor owners, route-case expressions, and the
raw-memory type argument); the harness requires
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
lookups use stored name spans; HIR's cursor readers say what the cursor is on.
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
section of CODEGEN.md ("Systems boundary").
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
effect summaries read the lowered body: a mutable closure that stores a loan of
one capture into another marks both captures and Meiya keeps the source on loan
to the target; MIR rejects the stores it cannot follow instead of silently
losing the installed loan, and allows writes to lend-free leaves. Closure parameter editor facts likewise exclude
`.`/`::` member positions. Capture
mode is visible through semantic, hover, definition, completion, LSP, MIR and
borrowck snapshots, and deterministic all-family invalidation/diff reports.
Nested and generic closures are lowered (see "Native closures" in CODEGEN.md);
borrowed-return closure contracts and `Send`/`Sync` remain later slices. Native closure environments are described
under "Native closures" in CODEGEN.md.

## Language surface (tier 4)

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
`float32` have no `.to_num()`; each is refused as a missing method.

`word.to_int()` and `word.to_num()` (bible 7.2) are the checked parsers: MIR
120 and 461 over a lent word, giving back `maybe<int>` / `maybe<num>` through
`freak_v4_word_parse_int_checked` / `_num_checked`, which write a tag and a
payload into two entry-block slots. Evidence: `examples/word_to_num_native.fk`.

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
python -B -u src/compiler/v4/tools/check_v4.py --smoke v35_when_terminal_contract
```

The two compiler fixtures have 33 process-isolated contracts under the
original 60-second/64-MiB/1024-handle limits. The native gate runs 26 programs
at O0/O2/O3, seven adverse contracts and both ownership audits. Default mode
requires real ASan/UBSan controls. It retains source, sealed/restored LLVM,
compiler images, commands, raw outputs and a report in a fresh work directory.

```powershell
python -B -u src/compiler/v4/tools/check_v4.py --smoke mir_training_cap_contract --smoke mir_if_terminal_contract
python -B -u tests/v4_training_if_native.py --plain --work build/training-if-plain
python -B -u tests/v4_training_if_native.py --work build/training-if-sanitized
```

Hosted CI runs plain mode on Linux/macOS/Windows and mandatory sanitizer mode
on Linux, preserving each evidence directory even on failure. This checkpoint
does not complete default unwind or the Runtime MIR ownership transform.

## Modules and the standard library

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
name. Evidence: `check_v4_native_module_scopes`
(`examples/modules_scopes/`, exact output, symbol linkage, 7 rejections) and
the `scoped_*` safety cases.

**Module scopes for types, constants and globals, and `m::x`**
(`v4_resolve_bind_item_scopes`). HIR stores type texts, so these names are
bound in the token stream right after the first HIR lowering, and
`v4_module_graph_lower_joined` then parses and lowers the joined input once
more; a build that needs no such scope keeps its first lowering. An item gets
the scoped name `<module>__<name>` (`ops__alpha__Ship`; std modules
`std_<module>__`, the entry `entry__`) when another module declares the name
too, when a module that does not import it has a local of that name, or when a
use reaches it under another name or through its module. The entry keeps its
names where only another module declares one too. Tasks reached through a
module take the task scopes above. `use a::b` and `use a::b as x` record a
namespace (`v4_module_import_set_namespace`) instead of selecting items;
`b::item` then becomes the one identifier its item has, in code, types and
interpolations. Diagnostics and LLVM type names show the scoped name. Fields,
labels, route cases, parameters and pattern names keep their spelling
(`v4_resolve_walk_*`). Named refusals: a private or missing item behind a
module path, `two uses bind one namespace`, `two uses select one name` (also
for aliases), `name is imported from two modules`, `local reuses a
module-scoped name`, a scoped name spelled in source, and `item declared in
two modules` for an extern task, whose name is its C symbol. Evidence:
`check_v4_native_module_names` (`examples/modules_names/`, exact output, type
names, per-module globals, 13 rejections) and the `own_shape_run`,
`alias_shape_run`, `namespace_*` and `local_shadow_run` safety cases.

**Hangar packages** (`freak_driver`, V3.5's `src/cli/package_*.fk` layout).
The entry's project is the nearest enclosing directory with a `hangar.toml`
(V3.5's `package_prepare_project_sources` walk, depth limit 256). Its
`[modules]` name project modules (`use self::report::{show}` or
`use report::{show}`; anything else falls back to the file beside the
entry), and its `[dependencies]` name packages. A dashed name imports with underscores (`geo-kit` as `geo_kit`). Each package
is one Hangar unit (`v4_package_*`, `v4_module_package`); its modules are
module rows of origin `package` named `<alias>::<module>`, and a module of a
package resolves `use m::...` against that package only. A dependent selects
items through the package's `[exports]` (`public = "module::item"`), as in
V3.5: `use geo_kit::{area, perimeter as edge}`, or names the package with
`use geo_kit` or `use geo_kit as geo` and writes `geo::area`, which loads every
exported module; resolve checks each export
against its module (`v4_module_export_*` rows). A `launch(package)` item is
importable by every module of its own unit and refused to dependents
(`imported item is package-private`, bible 17.5). Named refusals: glob
and inner-module imports of a package (`package imports need a
selected list`), `package does not export this item`, `package export names
an undeclared module`, `dependency package not found`. V3.5 has no
glob import either.

Resolution, fetching and verification are Hangar's, not V4's. The build tool
prepares the project's package graph and hands the compiler two named
arguments: `graph=FILE`, a lock schema 2 snapshot (`hangar.lock`'s format),
and `project=DIR`, the project's directory spelled like the entry's path.
Manifest facts, dependency edges and package roots then all come from the
snapshot (`v4_module_graph_load_lock`): a local package from its place
relative to the project, a Git or registry package from
`.freak/store/<tree sha256>/`, which Hangar fills. The compiler hashes
nothing; it never reads the store without a snapshot. With no `graph=` it
reads path dependencies from their manifests and refuses the others by name
(`dependency needs Hangar's package graph`).

- `freak build|run|check|test --v4` (`cli_v4_prepare_graph` in
  `src/cli/v4_forward.fk`) runs V3.5's own `package_prepare_project_sources`
  before the compiler, so it fetches, renews `hangar.lock` and refuses in the
  same cases and words as `freak build`, including `--locked`, `--offline`,
  `--frozen` and `--manifest-path`. The launcher takes the result as
  `--graph=` and `--project=`.
- `build_v4.py` (`tools/package_graph.py`) neither fetches nor writes package
  state. It accepts what `hangar install` or `hangar update` left, as
  `--locked --offline` would: a stale, legacy or unprepared lock and a
  missing or altered store package are `V4 package error: ...` before the
  compiler starts. A project with only path dependencies needs no lock there.
- `freak v4 ...` and `freak doc` pass no graph.

A project builds only a source its manifest declares: `project.entry`, a
`[modules]` or `[tests]` row, or, with no `[tests]` table, a
`tests/<name>_test.fk` (`source is not declared by its project`; the CLI says
it in V3.5's words). `freak_doc` reads any file.

Evidence: `check_v4_native_packages` (`examples/packages_native/`: a path
dependency, a store package, a project module, exact output; 12 package
trees, 10 import refusals, 6 lock and store refusals) and
`tests/v4_package_route.py`, run by `tests/v4_cli_route.py`: one project with
Git, in-repository, registry and path packages prints the same lines through
V3.5, `freak build --v4` and `build_v4.py`, and V3.5 and V4 refuse the same
14 faults with the same words.

**Per-module incremental objects** (`build_v4.py --incremental`, tier 4
"Per-module incremental invalidation"). The compiler reads and type checks
the joined program in one pass; what is per module is everything after
that (MIR, Meiya, codegen) and the native object. With
the named argument `units=on`, a multi-module build prints one
`v4-unit-edge <importer> <target>` line per dependency the graph recorded
(`v4_module_edges` in freak_session: uses, items selected through a
package's `[exports]`, prelude pairs) and one
`v4-unit-body module=<id> kind=task|instance|init symbol=<symbol>` line per
emitted body (`v4_module_body_module` in freak_driver: the item that
declares the task or impl method, a closure's own position, the generic of
an instance, the entry for the module initializer), after one
`v4-unit-facts` line (below). One-file builds and
builds without `units=on` print neither. `tools/v4_incremental.py` then:

1. keys each module on the SHA-256 of its text, the texts of every module
   it reaches through those edges (transitively, so cycles are fine; each
   std module also reaches every other std module of the build, because
   std files write no `use`) and the build identity: the compiler binary's
   hash, root mode, target, panic policy, optimization level, Clang and the
   tool's schema;
2. splits the program's LLVM module into one LLVM module per source
   module: its own bodies (hidden linkage: module scopes already make every
   task name unique in the program), copies of the private helpers and
   constants they use, generic instances as `linkonce_odr` copies in each
   module that calls them, mutable globals defined once in the entry's
   object and declared `external` elsewhere, and declarations for
   everything else;
3. reuses the cached object of each module whose key is unchanged and whose
   fresh split declares and defines the same symbols as when it was cached
   (its link interface), compiles the others with Clang, and links all
   objects with the runtime.

**Skipping unchanged modules.** MIR, Meiya and codegen are 85 to 90% of a
compile, so step 3 alone would leave most of a build's time in place.
Before the compile, `plan_reuse` reads the previous build's manifest and
predicts the modules whose key will not change; each is passed as
`reuse=<path>`. MIR Build (`v4_mir_build_reuse_range`) gives every task and
method of such a module its signature and one block that jumps to itself:
callers check against the same signature, and there is no body to borrow
check or emit. Generic templates are read from tokens, so an instance another
module asks for is still lowered. The entry's setup and exit calls depend on
what the whole program uses, so the manifest keeps the `v4-unit-facts` line
(`words`, `process`, `arrays`) and the next compile gets it back as
`facts=`.

The plan is never trusted. After the compile the keys are computed again
from the graph the compiler reported, and the cached interface of each
skipped module is compared with the program: each symbol it defines must
have the header this program gives it, each symbol it needs must be declared
the same way, and no two objects may define one symbol. If anything
differs the build says `v4-incremental skip=off reason=...` and compiles
every body. It also does so to report errors, and after a build with
warnings, so messages are always those of a clean build.
`tests/v4_incremental_skip.py` compares the code of every module that is not
skipped with the code a full compile gives it.

The interface check covers the whole-program facts a source key cannot
see: a task name that another module starts to declare renames both tasks
(`b::b_strength`), which recompiles the modules whose symbols changed even
though no file they reach changed. Every build reports each module as
`v4-incremental module=<path> state=compiled|reused reason=<why>` with
`new`, `unchanged`, `text`, `dependency`, `interface`, `missing`,
`compiler`, `root-mode`, `target`, `panic`, `opt`, `clang` or `schema`
(against the previous build of the same output), then the totals. A build
that cannot be split (one module, debug info, an LLVM line the splitter
does not know, a body with no source module) says
`v4-incremental=off reason=...` and links the whole module as before; wasm
and `--emit-llvm` builds do not split. Objects are content addressed under
`build/v4_smoke/v4_incremental/` (or `--incremental-cache DIR`), so two
programs share the object of a std module they both reach unchanged.
Evidence: `check_v4_native_incremental` (`examples/incremental_native/`:
main imports a and c, a imports b; editing b compiles b, a and main and
reuses c and std::math, editing c compiles c and main, a module-scope
rename compiles a and b by interface, and another root mode or compiler
binary compiles every module; each step runs exactly and like a clean
build). Next: `freak build --v4` does not use any of this yet, and lexing to type
checking still covers the whole program on every build.

### Standard library through V4 (tier 4 std lane)

A program reaches std through the module graph: `use std::math::{std_gcd}`
joins `std/math.fk` (the file `std.toml` lists) after the user modules. V4
compiles the same std sources V3.5 ships, so a std file changes only in ways
V3.5 still accepts (`tests/v3_std_library.py` keeps V3.5 honest).

Std modules parse as bootstrap files in every build (decided 2026-12-12):
they keep V3.5's root scope, its lenient `word.to_num()`, its word-returning
`fs::read` and `process::arg`, and the std prelude (a std module that calls
an `always` module's task without importing it sees that module, so
`std/zip.fk` calls `json_parse` as V3.5's pasted std did).

Meiya over std (`check_v4_native_std_meiya`): a `use std::<m>::*` probe joins
each module whole, so the borrow checker sees every task of it. All 18
modules (`std.toml`'s rows plus `std/path.fk`, which no row lists and V3.5's
CLI does not load either) pass Meiya with no diagnostic, except
`std::runtime` (V3.5's LLVM backend glue, whose wrappers take word pointers
as ints), which is refused by name in the module graph.

`std::ui` and the COCKPIT package (`check_v4_native_ui`, `tools/ui_gate.py`):
the 30 `ui::` builtins are closed intrinsics (MIR identities 420 to 449) over
`freak_v4_ui_runtime.c`, whose bridges call V3.5's Win32 backend. Windows is the
only target with a backend, in V3.5 as here: a Windows build links the
`ui_source` rows of `native-runtime.manifest` when its module declares a
`freak_v4_ui_*` symbol, and a build for another target stops in the linker,
which names that symbol. The gate links both compilers' programs with a
recording platform layer and requires equal traces, for
`examples/std_ui_native.fk` (every builtin) and the package's examples; the
package's tests must print what `tests/v3_v35_cockpit_package.py` holds V3.5
to. The modules of an `alternative-3` Hangar unit keep V3.5's module rules (root
`pilot` state, word-typed `fs::read` / `process::arg`, a bare `self` that
borrows), as std modules do; the entry file keeps the build's root mode.

Native today, with V3.5's exact output (`check_v4_native_std`):
`std::math` (`examples/std_math_native.fk`), `std::math3d`
(`examples/std_math3d_native.fk`), `std::convert` and `std::version`
(`examples/std_text_native.fk`), `std::test` (`examples/std_test_native.fk`),
`std::algorithm` (`examples/std_algorithm_native.fk`), `std::string`
(`examples/std_string_native.fk`), `std::json_document`
(`examples/std_json_document_native.fk`), `std::http_server`
(`examples/std_http_server_native.fk`), `std::time` (`tests/v35_std_time.fk`,
strict, in `check_v4_native_std_time`) and V3.5's system
builtins (`examples/std_system_native.fk`, `examples/std_shell_native.fk`,
`examples/std_command_native.fk`, `examples/std_fs_checked_native.fk`,
`examples/std_tcp_native.fk`) and `oni::` (`examples/oni_native.fk`).
They rest on V3.5 builtins added as closed intrinsics (MIR identities 127 to
293, 301 to 371, 420 to 449 for `ui::`, and 470 to 489 for `oni::`):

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
  `fs::read` keeps its `result<word, word>` (V3.5 gives back the word), except
  in std modules, which keep V3.5's word.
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
- V3.5's `List` constructors and methods, `word.split`, `int`'s bit methods
  (`wrapping_add` / `_sub` / `_mul`, `shr_logical`, `rotate_left` / `_right`:
  MIR 450 to 455, private `alwaysinline` definitions with no trap and counts
  masked to six bits), `word.checksum()` and the prelude's `ask` (MIR 458,
  `freak_v4_ask`: the prompt is lent, the answer is a fresh owner, `""` at end
  of input). Lists are in `CODEGEN.md`. Evidence:
  `check_v4_native_v35_methods`.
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
  (MIR 164 to 186), `byte_at(i)` and `set_byte(i, v)` (MIR 456 and 457). A ByteBuffer is a Copy i64 handle into V3.5's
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
- `std::json_document` (MIR 301 to 331;
  `examples/std_json_document_native.fk`): `use std::json_document::*`
  joins `std/json_document.fk` unchanged, and every `json_document::`
  builtin V3.5's checker types (31: `new`, `parse`, `parse_bytes`, `ok`,
  `error`, `error_position`, `root`, `set_root`, `release`, `kind`,
  `count`, `array_get`, `object_get`, `object_get_bytes`,
  `object_key_bytes`, `bool_value`, `number_text`, `string_word`,
  `string_bytes`, the `make_*` constructors, `array_append`,
  `object_insert`, `object_insert_bytes`, `serialize_word`,
  `serialize_bytes`) is a closed intrinsic over V3.5's strict document
  table in `freak_runtime.c` (`v4_ty_json_document_signature`, one row per
  V3.5 checker row). Documents and nodes are int tickets, so a stale or
  foreign ticket ends the program with V3.5's `JSON document:` message;
  word and ByteBuffer arguments are lent (the facade's `*_bytes` tasks
  release theirs, as in V3.5), word and ByteBuffer answers are fresh
  owners that outlive the document. JSON text is strict UTF-8, so its
  words need no V4 restriction.
- `std::http_server` (MIR 332 to 371; `examples/std_http_server_native.fk`,
  a loopback server and a `tcp::socket_*` client in one process):
  `use std::http_server::*` joins `std/http_server.fk` unchanged, and every
  `http_server::` builtin V3.5's checker types (40: `open`, `bind`, the
  `set_*` limits, timeouts, keep-alive, connection and worker settings,
  `worker_index`, `status`, `error`, `local_port`, `next_request`, the
  `request_*` readers, `response_status`, `response_header`, `send_text`,
  `send_bytes`, `send_file`, `request_release`, `stop`, `close`,
  `live_servers`, `live_requests`, `live_sockets`, `retained_bytes`) is a
  closed intrinsic over V3.5's server (llhttp and the event loop in
  `freak_runtime.c`; `v4_ty_http_server_signature`). Servers and requests
  are int tickets; words and ByteBuffers are lent (`send_bytes` too, so
  its caller keeps release responsibility, as V3.5 documents), request
  words and ByteBuffers are fresh owners. V4 restriction: a V3.5 request
  word holds the raw bytes (an obs-text header value may carry 0x80 to
  0xff), but a V4 word holds UTF-8 only, so each byte that does not start
  a whole UTF-8 scalar reads as U+FFFD, as for the legacy TCP receives;
  `request_header_value_bytes` and `request_body` keep the raw bytes.
  `next_request` parks inside an oni and blocks the process outside one.
  Both modules are native targets only (`std_json_document_native` and
  `std_http_server_native` are pinned in `tests/v4_wasm_parity.py`); a
  member V4 has no row for is refused in MIR as `V3.5 system builtin is
  not native in V4 yet`, and the bridges' `@freak_v4_json_document_` /
  `@freak_v4_http_server_` symbols are private.
- V3.5's `oni` green tasks (MIR 470 to 489; `examples/oni_native.fk`,
  `tests/v4_oni.py`; bible 3.0 and [docs/oni.md](../../../../docs/oni.md)):
  all 19 `oni::` builtins (`v4_ty_oni_signature`) over V3.5's scheduler in
  `freak_v35_oni.inc`, so `time::sleep`, `tcp::socket_*` and
  `http_server::next_request` park inside an oni with no V4 code of their
  own. `oni::summon("task", arg)` names its task in a literal: MIR Build
  lexes the name where it stands and binds it through the module scope, as
  it does an interpolation body, and lowers it to a `UseSymbol` task value.
  A `(int) -> void` task becomes `oni_summon` and a `(int) -> int` task
  `oni_summon_int`; no source spelling reaches the second kind. The entry is
  the only pointer in the table's declarations. An oni takes and gives back
  ints, so no loan or owner crosses between two oni; what an oni owns lives
  on its own stack and drops there. An oni that never finishes never drops
  it. Native targets only, and `@freak_v4_oni_` symbols are private.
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
| `fs::`, `time::`, `process::`, `tcp::`, `math::`, `json_document::`, `http_server::` builtins not listed above | refused in MIR as `V3.5 system builtin is not native in V4 yet` (for example `fs::copy`, `math::cbrt`) |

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
lowers as code (`v4_hir_word_interp_expression_like`). Once a module is joined, an alias that spells one of its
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
2026-12-12; bible 1.14 and 17.4 record the std exception): `std::json` and
`std::http` hold their pools in root `pilot mut` state, which a strict user
file may not. The module graph joins every module into one text, so the
parser asks which module a root token belongs to
(`v4_parse_token_in_std_module`, over `v4_module_offset_is_std` in
freak_session) and parses root pilots and root statements of a std module as
bootstrap mode does, whatever the entry's mode. The user's own files stay
strict: a strict entry with a root `pilot` is still refused
(`tier4_std_user_root_pilot_strict`). Inside a std module `word.to_num()`
keeps V3.5's lenient `num` result (MIR 300's `to_num`), and a strict file that reads a
std word global clones it with `freak_v4_word_clone`.

`std::json` and `std::http` count in bytes, so V3.5 and V4 agree: V4's
`length`, `char_at` and `substring` count Unicode scalars and panic out of
range, V3.5's LLVM route counts bytes. `std/json.fk` walks its input with
`byte_length` / `byte_at`, decodes a scalar where it needs one and copies
runs through `ByteBuffer` slices. `std/http.fk` sends `Content-Length` as
`byte_length()`, splits headers with a byte cursor that also counts word
units (`same_units` when the response is ASCII), and dechunks a chunked body
into one payload `ByteBuffer` that becomes the word once. Evidence:
`examples/std_json_native.fk` (strict, output recorded from V3.5's C route,
in `check_v4_native_std`) and `check_v4_native_std_http`, which builds the
strict `examples/std_http_native.fk` (chunked and UTF-8 chunked bodies,
80,000-chunk bodies with and without NUL or a cut scalar, a scalar split
across two one-byte chunks, CRLF bodies, a POST of a UTF-8 body, `options`,
a 300 KB body) and V3.5's own `tests/v35_std_http_client.fk` fixture in
bootstrap mode, runs both against `tests/v3_std_library.py`'s loopback server
and checks stdout and the exact request bytes.
On V4 `http_send` receives the whole response into a `ByteBuffer` through the
managed `tcp::socket_*` calls (`http_client_send_bytes`), splits it and
dechunks it as bytes, and builds each word once: the legacy `tcp_recv_all`
gives back a UTF-8 word, which would read a scalar split across two chunks as
U+FFFD.
V3.5 keeps `tcp_recv_all`, whose words hold the raw bytes; `http_send` tells
the two apart at run time (`char_to_word(233).length()` is 1 only on V4).

## Keyword Casing Contract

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
