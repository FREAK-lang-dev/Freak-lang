# Code generation

`crates/freak_codegen_llvm` turns Runtime MIR into one LLVM IR module per
build. Everything after that, from IR to a native or wasm binary, belongs to
the backend tools in this directory: Clang today, the in-process LLVM bridge
(backend lane B2) as a checked alternative, and RAILGUN as FREAK's own
experimental backend. Ownership facts come from Meiya through Runtime MIR
([MEIYA.md](MEIYA.md)); the runtime the module links against is in
[RUNTIME.md](RUNTIME.md).

## What codegen reads, and what it may not

Codegen reads:

- **Runtime MIR** through `freak_mir` accessors and, for cleanup, only the
  `v4_mir_runtime_*` accessors: cleanup blocks, ordered cleanup lists,
  per-local ownership facts and drop-flag updates.
- **TY facts** for types, signatures, generic instances and layouts.
  Remaining lookups by type name are an exact allowlist,
  `CODEGEN_TY_NAME_LOOKUPS` in `check_v4.py`, that may only shrink.
- **`freak_target`** for the target triple, pointer width, C data model,
  calling-convention inventory and scalar layout descriptors.

Codegen may not call Meiya (`v4_borrowck_*`), read the drop plan directly
(`v4_mir_drop_*`), or reach the lexer, parser, HIR or Resolve. `check_v4.py`
fails the build when it does.

## What lowering produces

`v4_codegen_llvm_lower_owned_mir_with_borrow` runs the Runtime MIR transform
and lowers every body. The result is sealed: bodies, literal globals, entry
text and native-contract errors are fixed together, so a retained codegen
handle stays byte-identical even if MIR is later restored with different
facts. `v4_codegen_llvm_module_text(codegen, target_spec)` then assembles the
module:

- one `define` per lowered body and generated helper (closure bodies,
  callback trampolines, generic instances, list/map/drop helpers);
- `declare` lines for the runtime and `extern [C]` symbols, deduplicated by
  exact symbol and checked for signature and calling-convention agreement;
- named struct types for aggregates, lists, maps and `Shared<T>` boxes, each
  with a `; freak.layout` note, and `; freak.abi` notes on aggregate and lend
  pointers;
- the native entry: argument setup, then the renamed source task
  `@freak.user.main`.

Internal LLVM values use dotted names, so source names cannot collide with
block labels or temporaries; qualified source names are quoted (`@"A::b"`),
so `A::b` and `A_b` stay distinct.

## Unsupported is named

Every type family, rvalue, place or ABI shape codegen does not lower yet gets a
**named native-contract error** before the module is assembled. Nothing
unsupported is allowed to escape as invalid LLVM. The `*_REJECTED` tables in
`check_v4.py` (for example `NATIVE_LISTS_REJECTED`) list these refusals per
feature and pin each message.

## Targets

| Target | Notes |
| --- | --- |
| `x86_64-unknown-linux-gnu` | primary development and CI host |
| `aarch64-unknown-linux-gnu` | native CI lane on ubuntu-24.04-arm |
| `aarch64-apple-darwin` | native CI lane on macOS; linking needs the macOS SDK |
| `x86_64-w64-windows-gnu` | LLVM-MinGW UCRT toolchain, on Windows and from Linux |
| `wasm32-unknown-wasip1` | Web lane; linked freestanding by `wasm_target.py` with wasm-ld, no wasi-libc; `wasm/run_wasi.mjs` runs it |

Layouts and ABI shapes are checked against Clang itself: the layout and ABI
oracles in `check_v4.py` compile C probes for every target and compare sizes,
alignments and call shapes with what V4 emits.

## The LLVM floor

The text module uses opaque `ptr` types, so it needs **LLVM/Clang 15 or
newer**, and must never use typed pointers or syntax only a newer LLVM parses.
`llvm_text_floor.py` enforces both on every module `build_v4.py` emits;
`freak doctor` checks the same floor. Evidence is in
[BACKEND_DELIVERY.md](contracts/BACKEND_DELIVERY.md) (B0).

## From module to object: three routes

1. **Text + Clang** (default). `build_v4.py` passes the `.ll` and the runtime
   sources to Clang at `-O2`; the preview launcher links prebuilt runtime
   objects instead.
2. **In-process LLVM bridge (B2).** `llvm_bridge/` is a small C library over
   LLVM's C API, built against the release pinned in `llvm.lock` by
   `build_llvm_bridge.py`. It parses the module, runs `default<O<n>>` and
   emits the object with no Clang. `llvm_inprocess_gate.py` builds every
   example both ways, at every optimization level, plain and under ASan, and
   requires identical status, stdout and stderr. No LLVM pointer crosses
   into FREAK.
3. **RAILGUN** (`railgun/`). FREAK's own backend, written in FREAK and
   compiled by V4. `railgun.fk` reads the module for x86-64 and writes
   Intel-syntax assembly (System V for Linux, Win64 for Windows), or with
   `-o` the object itself through MUZZLE, its own encoder (ELF64 or COFF,
   no assembler). Its own IR, rgir, sits behind `--import`: CONDENSER
   verifies, hashes and simplifies it, MAGNETO allocates registers, and
   SLAMFIRE encodes it. FUSE (`--fuse`) links Linux executables without a
   system linker. `railgun/railgun_gate.py` requires a self-build fixed
   point, V3.5 rebuilt through it, the same behavior as Clang `-O0` on
   every example and the same loaded bytes as the Clang-assembled route.
   [railgun/README.md](../railgun/README.md) lists every stage and flag.

**Typed module (B1).** `module-check` mode reads the emitted text into a
typed module inside FREAK, checks its structure (unique symbols, defined
types, one terminator per block, defined operands, matching calls and
returns) and prints it back; `llvm_module_gate.py` requires the round trip to
be byte-identical for every example on every target. This is the step toward
lowering into the typed module directly. The B lane plan and evidence are in
[BACKEND_DELIVERY.md](contracts/BACKEND_DELIVERY.md) and
[BACKEND_CHECKPOINT.md](contracts/BACKEND_CHECKPOINT.md).

## Debug line tables (-g)

V3.5 writes minimal DWARF line tables for every LLVM build (LB10:
`emissionKind: LineTablesOnly`, a DISubprogram per function and a `!dbg`
location on each instruction). V4 writes the same kind of tables when a build
asks for them: `build_v4.py -g`, `freak build|run --v4 -g`, and
`freak-v4 emit|build -g` all reach the compiler's named argument
`debug=lines` (`tools/build_llvm.fk`). A task with no parameters and no
statements takes the line of its own declaration.

- **What the module gets.** One `DICompileUnit` (producer `FREAK V4`,
  `DW_LANG_C`, `LineTablesOnly`), the module flags `Dwarf Version` 4 (V3.5's
  value) and `Debug Info Version` 3 (LLVM's metadata version), one `DIFile`
  per source file, one distinct `DISubprogram` per lowered task body (its
  FREAK name, its file, the line of its task header) on the `define` line, and
  a `DILocation` with the statement's line and column on every instruction
  of that body. The prologue (slots, parameter stores) carries the header
  line; drops, terminators and cleanup edges carry the location of the
  statement before them. Runtime helper functions and the C `main` wrapper
  get no debug information, which LLVM allows.
- **Module graph builds.** Spans are offsets into the joined input, so each
  location is mapped to its own module row (`v4_module_at_offset`) and
  counted from that module's first line: an imported module's tasks point
  at its own file, `std/` modules included. A one-file build names the
  entry path. A location in another file than its body's is scoped through
  a `DILexicalBlockFile` (no lowering produces one today).
- **Additive.** Lowering only adds `; freak.dbg` comment markers to a body
  while the mode is on, and `v4_codegen_llvm_debug_attach` turns them into
  metadata after module assembly. Off, no marker is written and the pass does
  not run, so the module is byte for byte what it was; the gate checks that
  a `-g` module with its `!dbg` attachments and metadata removed is exactly
  the plain module.
- **Routes.** Text + Clang: the module keeps its tables, and `-g` also
  reaches Clang's link (the runtime's own tables; on Darwin build_v4.py's
  link runs dsymutil). wasm32: the same tables; a `-g` link drops
  `--strip-all`, so the `.debug_*` sections stay. The in-process bridge (B2)
  parses the text with LLVM's own reader; its gate builds plain modules.
  Named and fenced: the typed module reader (`module-check`) reads no
  metadata yet and refuses `debug=lines` by name; RAILGUN reads plain
  modules only (paused); a byte-verified preview bundle refuses `-g`
  (its engine predates the argument, like `--bootstrap-root`);
  flattened `build_v4.py` inputs (several sources, `--with-crates`) refuse
  `-g` because no file holds their text.
- **Paths.** A relative source path keeps its spelling and records the build
  directory beside it (`debugdir=`, passed by the preview launcher), so a
  debugger opened elsewhere finds the file; `build_v4.py` passes absolute
  paths. The launcher links in a staging directory and, on Darwin, moves the
  `.dSYM` Clang writes there next to the published program.
- **Differences from V3.5.** V3.5 writes the tables for every build with
  column 1; V4 writes them on request, with real columns. Neither writes
  variables or types (`LineTablesOnly`), so debuggers show lines and
  backtraces, not locals.

Evidence: `check_v4_native_debug_lines` (in `check_v4_native_shapes`)
builds `examples/debug_lines_native.fk` and `examples/modules_native/` with
`-g`, checks the module is the plain module plus metadata, verifies it
(`opt -passes=verify`, `llvm-as`), checks Clang's line program for pinned
tasks (declaration line, statement lines, nothing in another file;
`tactics.fk`, `logistics/supply.fk` and `std/math.fk` tasks included), runs
the programs, and, where the tools exist, reads the unit and file list with
`llvm-dwarfdump`, places launched imported tasks with `llvm-addr2line`, and
stops `gdb` in `engage` and `std_gcd` with the caller's line in the
backtrace; the wasm32 object carries `.debug_line`. `tests/v4_cli_route.py`
covers `-g` on the `--v4` route.

## Panic policy

`--panic=unwind` (default) and `--panic=abort` select the runtime entry a
panic calls; see [RUNTIME.md](RUNTIME.md) for what each does. Landing pads,
and with them `catch`, `eventually` on the panic path and panic-path drops,
are not implemented yet.

The rest of this doc is the codegen record, feature by feature: the scalar
checkpoint, owned words, the aggregate and lend calling conventions, C
variadics and widths, closures, generics, `dyn`, lists, maps and sets,
`Shared` / `Weak`, wasm32, interpolation, checked numerics, the retained
literal-only API, and the systems boundary (raw pointers, `std::mem`, FFI
callbacks).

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
python src/compiler/v4/tools/build_v4.py src/compiler/v4/examples/fib_collatz.fk -o build/v4-demo
python src/compiler/v4/tools/build_v4.py src/compiler/v4/examples/fib_collatz.fk --emit-llvm -o build/v4-demo.ll
python src/compiler/v4/tools/check_v4.py --smoke "LLVM module execution"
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
contracts are tracked in [BACKEND_CHECKPOINT.md](contracts/BACKEND_CHECKPOINT.md).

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
temporary (`examples/drops_temporaries_native.fk`). Any other part of a
temporary (`make().name`, `trio(5)[i].1`, `make().tags[0]`, `P { x: w }.x`,
`XS[1]` of a list constant) and a method that borrows one (`make().tags.length()`,
`P { x: 1 }.peek()`) read a hidden local: MIR stores the value in `_tmp`
right before the statement that reads it (`v4_mir_temporary_place`), so Meiya
checks its moves and loans and plans its drop at the end of the enclosing
block, like any other local's (`examples/temporaries_native.fk`,
`examples/temporaries_order_native.fk`). Aggregates owning more than 1024
words stay refused by name (drop glue is unrolled per leaf); a list holds any
number.

Projections of call results (`f(x).y`, `f(x).0`, `f(x)[i]`) lower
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

### Shared libraries

`kind=shared` (build_llvm.fk; `freak build --v4 --shared`, `build_v4.py
--shared`) emits a library's module instead of a program's:

- Every `launch`ed, non-generic `@extern_callback` task of the entry file is
  exported. Its C-ABI trampoline takes the task's own name and the FREAK body
  moves to `freak.user.NAME`, as `main` does, so calls between tasks and
  callbacks passed to C are unchanged. Imported modules export nothing.
- No `@main` is emitted and none is required; a `task main` is an ordinary
  body. `freak.library.load`, the module's one `@llvm.global_ctors` entry,
  does what `@main` does before user code: root values and std state. Globals
  are not released.
- `$DLLEXPORT$` on a trampoline becomes `dllexport` for Windows and nothing
  for ELF. A `; freak.export NAME` line per export lets the linking tool write
  the ELF version script, which hides everything else: two FREAK libraries in
  one process each keep their own runtime.
- Refused by name: a library with no exports, names C cannot spell, and names
  the C library or the runtime uses. The launcher refuses targets other than
  Linux and Windows.

On ELF the runtime is compiled with `-fPIC`; the packaged runtime objects are
a program's. `tests/v4_shared_library.py` builds
`examples/shared_library/plugin.fk` and calls it from Python and from C#
(`Host.cs`). How to use it: [docs/shared-libraries.md](../../../../docs/shared-libraries.md).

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
  storage), and a copy or move capture's slot holds the value. A `move`
  closure's environment starts with one more `ptr`: its release. Each env type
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
  owner keeps and drops the word; a `mut` capture writes that slot like a
  `lend mut` parameter, so a store releases the old word in place. Word and
  word-owning aggregate parameters cross like a task's: the closure body owns
  them and its drop plan releases them, and a result is the caller's.
- **Owned environments.** `move` moves words, lists, maps, sums, boxes,
  `Shared` handles and other `move` closures into the environment. Its first
  word points at `freak.closure.env.drop.<task>.<offset>`, which releases
  every slot, or is null when no slot owns anything. The one call hands the
  slots to the body, whose capture locals arrive live and drop from its own
  plan. A closure value that dies uncalled is dropped like any owned local:
  `freak.closure.release` calls the first word of its environment. The rules
  are in MEIYA.md ("Ownership contract"). `copy` captures of owned values are
  refused.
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
  borrowed `T` capture cannot be given back by value.
- **Effect summaries.** A `mut` closure writing loan-bearing captured storage
  is checked against its lowered body (`v4_mir_closure_capture_loan_effect`).
  A write to a lend-free leaf, and a mutating method on a part that holds no
  loan, installs nothing. A store of `lend x` / `lend mut x` (alone or in an
  aggregate literal) of another capture's own storage transfers a loan: the
  summary marks the target and source captures of the creating frame
  (`v4_mir_capture_takes_loan`, `v4_mir_capture_gives_loan`), and Meiya keeps
  the source on loan to the target from the closure's creation on
  (`v4_borrowck_closure_transfer_live`), however often it is called. The body
  runs any number of times, so a source must appear nowhere else in it and a
  `lend mut` source once. Everything else is refused by name (`Meiya cannot
  follow this closure write into loan-bearing captured storage`): a loan of
  the closure's own local, of a capture that itself holds loans, or copied out
  of another holder, a store through an index or a loan, `lend mut` of the
  capture, and a nested `mut` capture of it. A method on a loan-bearing
  receiver stays refused inside closures as outside them.
- **Also named:** parameters without declared types, closures whose parameters keep a C ABI (C aliases,
  task function types; no body is lowered), value captures of other owned
  carriers, and closure types inside other types. Meiya also refuses two
  calls of the visible OneShot binding in a single statement, and a call
  in a loop of a OneShot bound outside it. A visible closure
  binding shadows a task of the same name at call sites. Closures inside impl
  methods do not reach codegen yet: MIR finds no TY closure type for a body
  without an ordinary signature and reports the call's arity instead.

Programs: `examples/closures_native.fk` (exact output, 23 closure bodies,
`valgrind` clean), `examples/closures_nested_native.fk` (exact output, 28
closure bodies, 7 nested, word parameters and results, `valgrind` clean),
`examples/closures_generic_native.fk` (exact output, 22 closure bodies over
17 instances, `valgrind` clean) and `examples/closures_owned_native.fk`
(exact output, owned captures called, dropped, nested and called on one path
only, `valgrind` clean). `check_v4_native_closures`,
`check_v4_native_closures_nested`, `check_v4_native_closures_generic` and
`check_v4_native_closures_owned` (run by `check_v4_native_shapes`) build and
run them, check every environment layout and the aggregate ABI notes on five
targets, check each nested environment sits in its outer closure's frame,
check that each generic closure is named by a defined instance and that no
template closure is emitted, match every release to the environment that
names it, and check 14, 10, 6 and 6 rejected cases.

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
element. Meiya proves each loan. A loan is stored where the
aggregate is declared or later, into any slot, element, whole aggregate or
route (`holder.0 = lend mut b`, `outer = inner`): a pointer store. Meiya
ends each loan with its owner's block, follows it when the holder moves, and
treats a write through a moved `lend mut` as a use of the moved value. The
slot must be the task's own storage: a store into what a parameter lends
(`lend mut self` included) or through any loan (`h.r = lend t` with `h` a
`lend mut`, or a loan inside a by-value parameter, a moved holder or a route
payload) would leave the owner holding a loan nobody ties to it (`native
writes that store a loan into storage the task borrows are not yet
supported`). Word, list, map and dyn loans in slots, and lists and maps whose
elements hold loans, stay named. Programs: `examples/lend_slots_native.fk`
and `examples/lend_slot_stores_native.fk` (exact output, `valgrind` clean,
also audited by `tests/v4_owned_word_codegen.py`), run by
`check_v4_native_shapes` with 14 `NATIVE_LEND_SLOTS_REJECTED` cases.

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
  and route fields, list literal elements and `push`, `some(..)`, `ok(..)`
  and `or else` payloads, and map values. Its vtable is sealed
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

- **Lists.** An erased value has no clone, so a `for each` item of a
  `List<dyn D>` (or of any element or fixed array slot that holds one) is a
  loan of the element, `lend xs[i]` through the loop's own loan of the list
  (`v4_mir_type_has_no_clone`): the body calls and lends it, and Meiya
  refuses to move it out, to change the list while it lives or to keep it
  past the list. `pilot u = xs[i]` moves a whole dyn element out and leaves a
  null pair. Meiya refuses every later use of the list it can see; the one
  it cannot (the same computed index again on the next pass of a loop) meets
  `@freak.dyn.present`, which panics with `list element was moved out; store
  a new one` before the null vtable is read.
- **Carriers.** `maybe<dyn D>` and `result<dyn D, E>` hold the pair as their
  payload, on either side of a result and beside any owned type, and so do
  aggregates inside a carrier and lists of carriers; the carrier's drop
  releases the active payload. `check`, `?`, `or else` and reassignment move the box like a word.
- **Maps.** A `Map<K, dyn D>` value, or a shape that holds one, belongs to
  its entry: `m[k] = v`, `set` and a repeated literal key drop the old box,
  and so do `remove` and the map's own drop. `m[k].f()` and `lend m[k]` lend
  the entry. An entry is never moved out: Meiya knows it by its key text, so
  `m[j]` could reach the hole.
- **Task values and closures.** `task(u: dyn D) -> dyn E` and a closure with
  such parameters or result pass the pair as a direct call does: the callee
  owns its parameter, the caller the result. A task value is a code address
  and Copy (`v4_ty_is_copy_type`), so only the arguments move. A closure
  captures an owned dyn value or a dyn parameter by borrow or by `mut`; the
  capture slot is the address of the owner's pair, so the body reads it as it
  reads a `lend dyn D` parameter.

Refused by name: by-value reads of list elements that only hold a dyn value
(a borrower of the element could not see the hole), moves out of map entries,
`Map.get` of dyn values (it answers a copy), sets and map keys of dyn values
(they are not hashable), `move` captures (a closure environment owns nothing
yet), and lists or aggregates holding dyn values as closure parameters.
A discarded aggregate literal holding dyn values spills to a slot
and drops like a local. Programs: `examples/dyn_owned_native.fk`,
`dyn_lists_native.fk`, `dyn_carriers_native.fk`, `map_handles_native.fk` and
`dyn_task_values_native.fk` (exact output, exit 0, valgrind clean), run by
`check_v4_native_shapes` with the layout, ABI and vtable oracles (shim slots
included), Clang assembly on four targets and the
`NATIVE_DYN_OWNED_REJECTED` refusals; they are also pinned by
`tests/v4_owned_word_codegen.py`, with safety cases in
`tests/v4_safety/cases/dyn` and `cases/borrowck_closures/dyn_*`.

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
  empty list panics with `pop from an empty list`. Two pops of one
  list in one statement are two overlapping exclusive loans, which Meiya
  refuses. Evidence: `examples/list_pop_native.fk`.
- **V3.5's other list built-ins.** `List<T>::new()`, `with_capacity(n)` and
  `filled(v, n)` make a list (MIR 418, 419, 459 beside their call's list type);
  `filled` moves `v` into the first slot, clones it into the rest through the
  same clone glue as `[v; N]`, and drops it when `n` is 0. A negative or
  overflowing size panics with `container length is negative or too large`.
  `capacity()` reads the header, `reserve(n)` grows the buffer to at least `n`
  slots, `clear()` runs the element drop helper over the live elements and
  sets the length to 0 (both take a `lend mut`). `contains(v)` compares words
  and scalars in order and lends `v`; `join(sep)` writes each word, int, num
  or bool as `to_word()` does. `word.split(sep)` (MIR 460) counts its pieces,
  allocates that many slots and fills them with fresh owners; an empty
  separator gives the whole word. Evidence: `examples/v35_methods_native.fk`.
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
  element drop helper releases a carrier's active payload (an inactive
  payload is zero), a `for each` copy clones it, and `xs[i] = v` releases the old word through `DropSlot`. A
  carrier type reached only through a list (`List<result<char, word>>`
  with no carrier value in any body) still gets its type definition.

`[v; N]` over a word, a list, or a fixed array or tuple of them (parts that are
Copy or cloned the same way, `v4_ty_type_has_builtin_clone`) moves v into slot
0 and clones it into the others (bible 1.15): a word through the word clone, the
rest through `@"freak.list.clone.T"` over the fill's entry-block slot. A value
whose type has its own `Cloneable` impl is cloned by that impl's `clone`, through
the private shim `@"freak.clone.impl.T"` (`examples/fill_cloneable_native.fk`).
A non-zero literal or fill holds at most 4096 slots
(`v4_codegen_llvm_literal_slot_limit`; each is one insert). A task
value, alone or in another type, takes and gives back lists with the direct
call ABI: the callee owns its
parameter, the caller the result. Program: `examples/lists_fill_native.fk`.

Refused by name: list operators (including equality of aggregates that
hold lists, and carrier element equality), moved list captures, repeat
fills of zero slots, carrier elements whose payload is a loan, and user declarations of `realloc`/`free` in a module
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
Index operands are wired like call arguments (#274): `xs[f()?]` and
`xs[pick(a and b)]` evaluate from the root outwards, in reads, loans and the
targets of stores, and a store evaluates them before its value
(`examples/operand_flow_native.fk`).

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
  keys and values are wired the same way; codegen refuses an and/or entry
  MIR did not wire.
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
values (`Shared` and `Weak` handles, dyn values and shapes holding them are
native values), `get` of aggregates that own words, map and set operators, maps and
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
  A view's loan ends at its last use, and never outlives the block of the
  view (`v4_borrowck_check_scope_loans`).
- **Inside other types.** A `Shared` or `Weak` handle is one owned slot of a
  shape, tuple, fixed array, route payload, list element, map value, generic
  instance or another handle's box; a handle is indirection, so
  `shape Node { kids: List<Shared<Node>> }` is finite. Drop glue releases the
  slot, a `for each` item or `m.get(k)` copy counts one more reference, and
  list and handle helpers that name each other are generated to one common
  fixpoint (`v4_codegen_llvm_glue_helper_lines`). A `SharedMut` guard may not
  leave its scope, so no type holds one.
- **Whole payloads.** A guard or a view used whole names its payload place
  (`v4_mir_payload_field`): `lend g`, `g.hit(1)`, `g[i]`, `for each x in v`
  and `g = value` borrow, walk or replace the `T` in the box. Each read of a
  view is a fresh loan that ends with the view.
- **`Shared<dyn D>`.** A concrete handle meets a `Shared<dyn D>` or
  `Weak<dyn D>` slot as a `SharedDyn` rvalue: the counts stay and the sealed
  vtable of `T` for `D` joins the pointer, `{ ptr box, ptr vtable }`. Handles
  of the concrete and the erased type share one box; the last one releases
  the payload through the vtable's drop entry, found at the vtable's
  alignment past the counts. A view or guard of an erased handle is the
  `lend dyn D` pair its calls take.
- **`Shared::new(v)`** without type arguments takes `T` from the expected
  type (`pilot s: Shared<num>`, a field, a parameter, a result) or, without
  one, from `v`.

Handles cross FREAK calls by value and as `lend` / `lend mut`, and ride in
`maybe` / `result` carriers (`upgrade`, `or else`, user returns), task values
and closures. A carrier drop releases the active payload,
and either side of a result may hold one, beside any owned type. Guard and view projections
are borrowed storage inside the box: Meiya refuses to move a field out of a
guard (`Meiya refuses to move out of a SharedMut guard`) or out of a view
(a lend holder); copy, lend or store a replacement instead. Refused by
name: `maybe`/`result` payloads in a box when they hold a guard, `dyn` value
or loan, views of a payload whose loan
is not an address (`Shared<word>`), payloads owning more than 1024 words (the
drop helper releases each one), `Shared::new` of a value that is already an
owned `dyn D` (share the concrete value), whole stores through an erased
guard, moves out of map entries, `move` captures, a borrow not bound by its
own `pilot`, and user declarations of the runtime entry points. A
`maybe` or `result` in a box is a by-value carrier like any other: reading it
through a view or guard copies it (its one owned word is cloned), so `check`,
`or else` and `?` work on the copy, a guard replaces the whole value, and the
box's drop glue releases the active payload (`shared_sums_native.fk`).
Programs: `examples/shared_native.fk` (with a panic run),
`shared_fields_native.fk`, `shared_views_native.fk`, `shared_dyn_native.fk` and `map_handles_native.fk`
(exact output, exit 0) in `check_v4_native_shapes`, also audited by
`tests/v4_owned_word_codegen.py`; the `NATIVE_SHARED_REJECTED` refusals and
the `shared` area of `tests/v4_safety`.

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
python src/compiler/v4/tools/build_v4.py hello.fk -o hello.wasm --target wasm32-unknown-wasip1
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
original checked helpers with unchanged operands. Signed-int64 division and
remainder use alwaysinline wrappers too: divisor zero and `INT64_MIN` by -1
branch to the original helper (same operands, same message and exit status),
every other pair is one `sdiv`/`srem`, so a constant divisor folds to a
multiply and shift (`benchmarks/v4/runtime_vs_v3.md`). Negation, unsigned and
tiny operations and conversions retain checked helpers. Overflow and division by zero produce named runtime errors;
float-to-integer conversions validate range before conversion. The repository
gate `python tests/v4_checked_numeric_codegen.py --snapshot-control` requires
sanitizers and both ownership audits. Its reviewed `13a0991` run covers 141
compiler contracts, 147 native executions at O0/O2/O3 and eight real sanitizer
or ownership capability controls. Fourteen adversarial oracle tests guard exact
outputs, failure status and complete coverage. `--plain` is a separate portability
run; the workflow keeps both modes' work directories and result JSON separate.

The [checked integer runtime report](../../../../benchmarks/v4/int_checked_speed.md)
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

### Retained literal-only API (W1)

The retained legacy `v4_codegen_llvm_lower_mir` entrypoint supports `say` of one static string literal:

```freak
task main() -> int {
    say "Hello, world!"
    give back 0
}
```

```sh
python src/compiler/v4/tools/build_v4.py src/compiler/v4/examples/hello_world.fk -o build/hello-world-v4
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

## Systems boundary: raw pointers, std::mem and FFI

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
