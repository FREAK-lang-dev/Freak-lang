# Backend delivery lane: evidence

Evidence for the rows of the release checklist's
[Backend delivery lane](../release/RELEASE_CHECKLIST.md#backend-delivery-lane-deferred)
(B0 to B5). Each section names the row it answers.

## B0: the minimum LLVM the text backend supports

**Answer: LLVM / Clang 15** (upstream Clang 15, Apple Clang 15). This closes
open decision 17.

The V4 text backend writes opaque `ptr` types. Clang 15 is the first release
that reads them by default, and LLVM 17 removed typed pointers, so the module
must keep to the syntax LLVM 15 already parses and must never go back to
typed pointers.

Measured on 2026-11-23 with
[`benchmarks/v4/llvm_major_matrix.py`](../../../../../benchmarks/v4/llvm_major_matrix.py)
([receipt](../../../../../benchmarks/v4/llvm_major_matrix.json)): V4 emits a module
for 50 of the 55 programs in `examples/` (the other five are V3.5-only
counted-loop programs that V4 refuses by name). Every one of the 50 compiles
with Clang 15.0.7, 16.0.6, 17.0.6, 18.1.3, 19.1.7 and 20.1.2, and the 48
that link without extra C fixtures produce the same stdout, stderr and exit
status on every release. The older releases are the Clang inside the
`ziglang` wheels (`zig cc` reads `.ll` files); each object is linked with the
host Clang against the V4 runtime. LLVM 14.0.6 (through `llvmlite` 0.42)
rejects the same modules with `ptr type is only supported in
-opaque-pointers mode`.

What keeps it true:

- [`llvm_text_floor.py`](../../tools/llvm_text_floor.py) holds `MIN_LLVM_MAJOR = 15`, a
  list of IR syntax that only newer LLVM parses (`memory(...)`, `zext nneg`,
  `or disjoint`, `trunc nuw`, `getelementptr nuw`, `range(...)`,
  `icmp samesign`, `captures(...)` and others) and a typed-pointer check.
  `build_v4.py` runs it on every module it emits, and the LLVM module smokes
  in `check_v4.py` run it on theirs, so a codegen change that needs a newer
  LLVM fails the gate with the construct and the release it needs.
- `build_v4.py` refuses a Clang whose `--version` names a major below 15.
- `freak doctor` already enforces the same floor
  (`CLI_DOCTOR_MINIMUM_CLANG_MAJOR` and `CLI_DOCTOR_MINIMUM_APPLE_CLANG_MAJOR`
  in `src/cli/doctor.fk`); `check_llvm_text_floor` in `check_v4.py` fails if
  either constant drifts from `MIN_LLVM_MAJOR`.

Raising the floor is a decision, not a side effect: change
`MIN_LLVM_MAJOR`, the doctor constants and this section together.

## B0: how many past backend defects were malformed text

The proposal's first question asks how much a structured module would have
prevented. The corpus is every fixed backend defect whose symptom is on
record: the handoff 6 findings in [BACKEND_CHECKPOINT.md](BACKEND_CHECKPOINT.md),
closed GitHub issues against the LLVM backends, and commits to
`freak_codegen_llvm` (V4) and `src/compiler/v3/emit_llvm.fk` (V3) that state
what went wrong. Review rounds whose commits do not state a symptom are left
out, as are refusals (a named "not yet supported" fence is a scope limit,
not a defect), front-end bugs (such as #130, a route-case splitter in HIR)
and performance work. "Backend" here means MIR lowering and codegen. Counted on 2026-11-23
against `b883830`.

**Malformed text: 10.** Clang or the LLVM verifier rejected the module.

| # | Backend | Where | Defect | Kind |
|---|---|---|---|---|
| 1 | V4 | F04, #136 | A callback's callee SSA value was defined twice and passed to itself | duplicate SSA name |
| 2 | V4 | F06, #136 | `ret i1 yes`: a boolean alias reached the IR as text | bad operand spelling |
| 3 | V4 | F08, #136 | Shape and field code referenced an undefined `%P` layout type | undefined type |
| 4 | V4 | #137, `a21b361e` | Two ordinary methods emitted two `A::value` definitions | duplicate symbol |
| 5 | V4 | #136 | Extern/body and literal-global name collisions, and repeated generated callback definitions | duplicate symbol |
| 6 | V4 | `e100ae51` | LLVM Sum type braces were eaten by string interpolation in the compiler source | quoting |
| 7 | V4 | `18f60ed7` | Modules whose only word owners were aggregates called word drop glue without declaring the word runtime | undefined symbol |
| 8 | V4 | `1dd86175` | A dispatch-only module used a vtable type it never defined | undefined type |
| 9 | V3 | `2978c904` | A field store targeted an undefined SSA register named after the field | undefined value |
| 10 | V3 | `bc093681` | `time::now_ms` was called without a declaration | undefined symbol |

**Valid IR, wrong behaviour: 8.** The module verified and the program did the
wrong thing.

| # | Backend | Where | Defect |
|---|---|---|---|
| 1 | V4 | F02, #136 | Nested counted loops shared a local: three levels returned 8 instead of 24 |
| 2 | V4 | `af1d5aeb` | A field or index store evaluated its value before its target |
| 3 | V4 | `c90fcdf8` | Compound element updates evaluated the index twice (`a[f()] += 1`); `[v; 0]` handling |
| 4 | V4 | `babe566b` | Overloaded `+=` on an indexed place evaluated the index twice |
| 5 | V4 | `40d08324` | A discarded `or else` skipped its fallback on the empty edge |
| 6 | V4 | `2ba1a21f` | Field places did not carry the declared field type, so loads and stores could use the wrong width |
| 7 | V3 | `58dc12bc` | Method dispatch picked the first shape with a matching method name and crashed on the wrong layout |
| 8 | V3 | `2978c904` | User method calls dropped their arguments (`c.add(5)` became `Counter_add(c)`) |

**Runtime and link contract: 2** (`0fbf94a0`, `aa6e4a88`, V3): declarations
and runtime definitions disagreed by name or were defined twice at link
time. The IR was valid; a structured module would not have caught these, the
packaged runtime objects (B3) would.

What it says:

- About half of the recorded backend defects (10 of 20) were malformed text.
  Every one was loud: Clang refused the module, so none shipped as a
  miscompile. A typed module with the B1 structural checks (every operand
  defined, no duplicate symbols, typed constants, a printer that owns
  quoting) would have caught all ten inside the compiler, with a named
  error instead of a Clang message.
- The other half verified and ran wrong. The text backend did not cause
  those and a structured module does not prevent them; MIR facts and native
  gates do.
- So B1 is worth doing for diagnostics and as the step towards B2, but it
  is not a correctness fix for the defects that cost the most to find.

## B0: attributes on runtime helpers

Codegen now tells LLVM what the C runtime promises about its own helpers
(`v4_codegen_llvm_runtime_declare_attributes` in `freak_codegen_llvm`). It
touches only `declare` lines of `@freak_v4_` helpers, after the module's
runtime block is assembled; user declarations, definitions and helpers it
does not know pass through unchanged.

| Promise | Helpers | Why it holds |
|---|---|---|
| `nounwind` | every `@freak_v4_` helper except the panic entry points | The runtime is C built without exceptions; a panic reports and ends the process with `abort` or `_Exit`, it never unwinds. The panic entry points are left alone so a later unwinding panic strategy does not inherit a wrong promise. |
| `readonly` | `word_length`, `word_bytes`, `word_byte_length`, `word_equal`, `word_starts_with`, `word_ends_with`, `word_contains`, `word_checksum`, `word_snapshot_line_count`, `word_snapshot_field_count`, `compiler_array_len` | They read a word or an array and allocate nothing. Their only writes are the runtime's private scalar-count memo and, on a panic, the report written on the way out. The module cannot observe either; the same reading other language runtimes take for memoising accessors. |
| not given: `willreturn` | all | Any of them may panic, and a panic does not return. Without it LLVM still deletes nothing and keeps every panic in order. |
| not given: `nocapture` | `word_parse_int_checked`, `process_arg_checked`, `fs_read` | They compare their two result slots for aliasing. LLVM 21 counts that comparison as an address capture, so the promise would be too strong, and the slots are read back at once anyway. |
| not given: ranges, `memory(...)` | all | `range(...)` and `memory(read, inaccessiblemem: readwrite)` (the exact truth for the readonly group) need LLVM 19 and 16; the floor is 15 and `llvm_text_floor.py` rejects them. Call-site `!range` metadata would need every call emitter changed and is left for B1, where calls are built in one place. |

The spellings are LLVM 15's. LLVM 16 and newer read `readonly` as
`memory(read)`: checked by parsing the attributes with LLVM 22.1.8 (the B2
pin) and by compiling the modules with Clang 15.0.7 to 20.1.2.

### Measured

`benchmarks/v4/runtime_helper_attributes.py` builds each program once,
removes the attributes for the second build, and runs both alternately
(medians of 5, x86-64 Linux, Clang 18.1.3, O2):

| Program | Without | With | Speed-up |
|---|---:|---:|---:|
| `text.length()` in a loop condition (300,000 passes over 72 characters) | 1.856 s | 0.023 s | 80x |
| three queries per pass (3,000,000 passes) | 1.631 s | 1.122 s | 1.45x |
| control: a new word per pass (1,000,000 passes) | 4.063 s | 3.034 s | none (see below) |
| tier 1 hot loop (100,000,000 iterations) | 0.685 s | 0.623 s | none (see below) |

The control and tier 1 loops compile to the same instructions with and
without the attributes (only unwind-table directives differ). Linking the
same two control modules against prebuilt runtime objects instead turns
the gap around (about 3.1 s without, 4.3 s with), so gaps of that size are
the layout of the two binaries, not the attributes. Raw samples:
`benchmarks/v4/runtime_helper_attributes.json`.

What moved and why: when `text.length()` is in a loop condition, LLVM now
asks once per loop instead of every pass, because the helper reads memory
nothing in the loop writes. With several queries in one loop only the first
moves: the first may panic, so LLVM cannot assume the next one is reached
on every pass without `willreturn`. Where the loop also makes a new word,
nothing moves, and nothing should. The tier 1 hot loop calls no helper and
is unchanged, which is the judgement the row asks for: no regression where
there is nothing to gain.

## B1: the typed module

Started 2026-12-05 as additive work, with the architecture lane's agreement:
nothing in codegen's lowering or drop paths changes until A4 settles drop
placement (temporaries, word globals and flag updates are still moving into
Runtime MIR, #412 and after). The module lives at the end of
`freak_codegen_llvm` (`v4_codegen_llvm_mod_*`).

**What it holds.** Types are interned by spelling and decomposed (integer
width, float bits, struct members, array and vector length and element,
named types), so two uses of a type share one id. A module is an ordered
list of items: the target line, comments, named types, globals (flags,
type, initializer, alignment), and functions (prefix words such as linkage
and calling convention, return attributes, return type, parameters with
attributes and names, variadic, function attributes). A definition owns
blocks; a block owns instructions; an instruction has an opcode, a result
name, flags (wrap flags, `inbounds`, predicates, `tail`), up to two types,
an alignment and a list of operands, each a type id and a value. Records
live in append-only columns, so a module owns contiguous ranges and modules
are built one at a time.

**The printer** (`v4_codegen_llvm_mod_print`) is the only producer of text:
`.ll` becomes an export of the module. **The reader**
(`v4_codegen_llvm_mod_read`) turns module text into the same records. Until
lowering builds the module directly, the reader is how codegen's output
reaches it; afterwards it stays for the hand-written runtime helper text
(list, map and raw allocation helpers) that has no reason to become builder
calls. Anything the reader does not recognise (an opcode, a top-level form,
a word before a type) is refused with the line, so a new spelling in
codegen fails the gate instead of slipping through.

**Structural checks** (`v4_codegen_llvm_mod_check`), on the records:
unique symbols and named types; every named type a type body, global,
signature, instruction or operand uses (directly or as a member or element)
is defined; every block non-empty and ended by exactly one terminator;
unique parameters, results and labels per function; every local an
instruction uses is one of them, a block label exactly where the operand is
typed `label`, and a value used at the type it was defined with; every bare
constant spelled for its type (`true`/`false` only for `i1`, `null` only
for `ptr`, integers only for integer types); every `br` taking one label or
an `i1` condition and two labels; every bare `@name` operand typed `ptr`;
each instruction's own operand contract (a `select` with an `i1` condition
and arms of one type, `load`/`store`/`getelementptr` through a `ptr`,
`extractvalue`/`insertvalue` on an aggregate, at most one `ret` value); every `@` name an operand or initializer uses is a symbol of
the module; a direct call's explicit function type, if it spells one,
matches the callee's parameters, and its return type, argument count and
argument types match the callee; a `ret` returns the function's type.
They answer the first problem as text.

**The gate.** The V4 compiler takes a third positional argument after the panic policy and root mode, `module-check`: after
codegen it reads the module text, checks it, prints it, compares the result
with the text inside FREAK, reports `v4-module-check=ok` with counts, and
emits the printed module. [`llvm_module_gate.py`](../../tools/llvm_module_gate.py) runs
that mode for every native example and every V4 target (the four release
targets and `wasm32-unknown-wasip1`) and also compares the printed module
byte for byte with the plain mode's output. Programs codegen refuses for a
target (the two wasm32 C-boundary fences) have no module and are listed.
On 2026-12-05: 283 modules round-trip unchanged and pass the checks.
The smoke fixture `tests/codegen_llvm_typed_module_smoke.fk` (check_v4 smoke
"LLVM typed module") builds a module covering every instruction family,
checks type decomposition, and has each structural check and reader refusal
fire on a broken copy (16 cases).

**Next.** Builder calls beside the reader, then lowering fills the module
from Runtime MIR once A4 settles, then the module goes to LLVM through the
B2 bridge (one builder call per record) instead of through text.

## B2: the LLVM bridge

Started 2026-11-23, ahead of the A4 gate by the maintainer's choice: the
bridge is new code beside codegen and changes nothing the text backend
emits. B1 (the typed module inside `freak_codegen_llvm`) still waits for
tier 3 and A4.

**Pinned LLVM: 22.1.8** ([`llvm.lock`](../../llvm.lock)). 22.1.8 is the last
point release of 22 (checked 2026-11-23: there is no 22.1.9). 23 also
qualifies under decision 16 (it is at 23.1.6), but its point series is still
running; moving to it is a one-line lock change plus checksums. The lock holds one
SHA-256 per host archive; `build_llvm_bridge.py` downloads the official
release archive, checks it, and keeps only the C API headers, `llvm-config`
and the static libraries (313 MB on Linux x86-64, cached in CI by the lock's
hash). The bridge fetches every archive the lock carries: Linux x86-64 and
arm64, macOS arm64 (plus its `libLTO.dylib`) and Windows x64 (`LLVM-C.dll`
only, see "Other hosts" below), the same archives the 0.16.0 V3.5 IRBuilder
uses (`tools/irbuilder_cli.py`).

**The bridge** is [`llvm_bridge/freak_llvm_bridge.c`](../../llvm_bridge/freak_llvm_bridge.c)
over LLVM's C API; its header states the contract:

- A session owns one LLVM context, module, builder, target machine and data
  layout. FREAK holds int64 tickets (kind, session slot, session generation,
  index); no LLVM pointer crosses into FREAK. Releasing a session disposes
  everything and every ticket of it is refused afterwards, even when the
  slot is reused.
- Every call returns an int64: a ticket, 0, or a negative error code with a
  message. Kinds and types are checked before LLVM is called (a type where a
  value belongs, a load from a non-pointer, a second terminator, an argument
  of the wrong type, a duplicate symbol), so misuse is an error result.
- No C++ exception can cross: only the C API is used and no C++ shim has
  been needed yet. LLVM's fatal-error handler is installed to name the
  bridge before LLVM ends the process.
- Names and paths are (bytes, length) pairs, copied. The core is
  independent of FREAK's word ABI; `freak_llvm_bridge_v35.c` adapts V3.5
  `freak_word`s for tools built by `v35_seed.py`. V4 needs no adapter in C:
  a `lend s: word` parameter of an `extern [C]` task lowers to
  `(const char*, size_t)`, pointer first (tier 3 C ABI row, word bytes at a
  C boundary), so V4 declares the bridge's entry points directly and lends
  its words' own bytes, NULs included. Tickets and codes are spelled
  `std::ffi::c_isize` (int64_t on all four release targets). A literal is
  not a place and cannot be lent, so a V4 host wraps the calls it makes with
  literals in tasks that take the word by value and lend it. V4 reads error
  codes; the message text (`freak_lb_error_text`) stays with the V3.5
  adapter until V4 can take C bytes back as a word.
- It covers types (integers, floats, pointers, arrays, named and literal
  structs, function types), functions, parameters, byte-string globals,
  blocks, constants, alloca (always in the entry block), load, store,
  arithmetic, comparisons, casts, select, field and element addresses,
  extract and insert, calls (variadic too), phis, terminators including
  `switch`, calling conventions on functions and calls (C, fast, cold, and
  the x86-64 Win64 and System V ones, refused on other targets), attributes
  on functions and on call sites (plain ones like `nounwind`, integer ones
  like `align` and `dereferenceable`, and type ones like `sret` and `byval`,
  each only through its own entry point and only where it can apply), DWARF
  line tables (one unit per session, a subprogram per function, the
  builder's current location), verification, the `default<O0..O3>` pass
  pipelines, object, assembly and IR text output, and the target's sizes,
  alignments and field offsets.

**The gate** (`build_llvm_bridge.py --check`, CI job "V4 LLVM bridge"):
[`tools/llvm_bridge_probe.fk`](../../tools/llvm_bridge_probe.fk) builds a module
in FREAK (a loop with phis, select, calls between its own functions, a float
conversion, struct field loads, a call to the C library's `puts` on a
private string, a `switch` with line-table locations, a `fastcc` internal
function, a 24-byte struct returned through `sret` as C returns it, and a
struct passed by `byval` copy), refuses 22 kinds of misuse with the exact
error codes, verifies, optimises and emits an object at O0, O1, O2 and O3,
and reports layouts for the four release targets. The gate checks the
report line for line, checks the module text for the attributes, calling
conventions and debug metadata, links each object with a C driver and
checks its output exactly.

With `--v4` (CI runs `--check --v4`) the gate also builds
[`tools/llvm_bridge_v4_probe.fk`](../../tools/llvm_bridge_v4_probe.fk) with V4
itself (`build_v4.py`) and links it with `freak_llvm_bridge.c` alone, no
V3.5 adapter. That probe lends run-time-built names, a path built from its
argument and a 9-byte global holding a NUL to the bridge, builds a loop with
phis, a call and a struct size answered by the target, refuses 5 kinds of
misuse with the exact codes, and emits an object at O0 to O3. The gate
checks its report line for line, finds the names and all 9 bytes in the
module text, and links each object with a C driver that calls both
functions and compares the global byte for byte. It is valgrind clean (no
definite leaks; LLVM keeps 105 KB reachable).

**wasm32** (Web lane, 2026-12-05): the bridge also initialises LLVM's
WebAssembly target, so a session can be opened for `wasm32-unknown-wasip1`.
Such a session's target machine is pinned to CPU `mvp` with exactly
`+sign-ext,+mutable-globals` (`FREAK_LB_WASM_FEATURES`): LLVM 19 and later
turn on bulk-memory, multivalue, reference types and more for `generic`,
while the Web lane's runtime objects are built by Clang 18, whose `generic`
is those two features, and wasm-ld refuses to link objects whose feature
sets disagree. Relocation is static (wasm has no PIC executable model in
this lane). The data layout comes from the target machine like every other
target (`p:32:32`, 16-byte `i128`). `freak_lb_optimize` takes `Os` and `Oz`
as levels 4 and 5 (`FREAK_LB_OPT_S`, `FREAK_LB_OPT_Z`) because the lane
builds wasm at `Oz`. The gate reports the wasm32 layout from the V3.5 probe,
and the V4 probe builds its loop for wasm32, refuses level 6, runs `Oz` and
emits a wasm object; the gate checks the object's magic, that its
`target_features` section is exactly those two features, that the function
is in it, and the module's triple and data layout. The text route stays the
default wasm route until an in-process route passes `tests/v4_wasm_parity.py`.

First measurement for the size row: the probe, which links only the core,
pass pipeline, x86-64 and AArch64 libraries, is 65 MB on Linux x86-64
(53 MB stripped); the V4-built probe is the same, 65 MB (53 MB stripped).
The full compiler with LLD will be larger.

### Codegen's modules in process (2026-12-06)

Before lowering builds LLVM modules through tickets, codegen's own modules
already take the in-process route: `freak_lb_module_from_text` parses the
text backend's `.ll` into a session's still-empty module (the text's triple
must be the session's, the data layout is the target machine's), and
[`llvm_bridge/freak_lb_text_driver.c`](../../llvm_bridge/freak_lb_text_driver.c)
verifies it, runs `default<O0..O3>` (or `Os`, `Oz`) and writes the object,
with no Clang. `build_llvm_bridge.build_text_driver` links it against the
same static LLVM as the probes.

**The differential gate** ([`llvm_inprocess_gate.py`](../../tools/llvm_inprocess_gate.py),
CI job "V4 LLVM bridge") compiles every native example once to its host
module, then at O0, O2 and O3 makes an object of it twice, through
`clang -O<n> -c` and through the driver. Both are linked against the same
runtime objects (built once at `-O2`, as `build_v4.py` links them) and run
with no arguments; exit status, stdout and stderr must be identical. It
also checks that the route refuses text that does not parse, names another
triple or does not verify, with the bridge's codes. First run on Linux
x86-64: 58 examples the same at all three levels, 2 not compared
(`c_abi_native.fk` and `c_widths_native.fk` call C that only `check_v4.py`
builds), 36 s on 4 cores. Since 2026-12-07 the gate writes those two
programs' helpers from the same text `check_v4.py` uses
(`NATIVE_C_ABI_HELPERS`, `NATIVE_C_WIDTHS_HELPERS`) and links them, so
every native example is compared: 69 the same on Linux x86-64, 42 s, and
both are also the same sanitized. Examples that `check_v4.py` builds with
`--bootstrap-root` (the V3-shaped scripts in its parity blocker table) are
compiled in bootstrap mode, by this gate and by `llvm_module_gate.py`.

**Sanitized** (`--sanitize`, a second CI step): codegen emits no sanitizer
attributes, and both Clang and AddressSanitizer's pass instrument only
functions marked `sanitize_address` (Clang does not mark a `.ll` it is
given). So the gate marks every function the module defines, Clang compiles
that text with `-fsanitize=address`, and the bridge runs AddressSanitizer's
module pass after its pipeline (`freak_lb_instrument`, the driver's `asan`
argument), as Clang does at the end of its own. The runtime is built with
`-fsanitize=address,undefined`; UBSan is a front-end check, so it covers the
runtime's C and not the module. Leak checking is on. Any sanitizer report
from either program fails the gate, as well as any difference. 2026-12-06,
Linux x86-64: 60 the same at O0, O2 and O3 sanitized, 2 not compared, 59 s.
Linking sanitized programs needs Clang's sanitizer runtimes
(`libclang-rt-<major>-dev` on Debian and Ubuntu); the gate checks that first
and says so. Sanitized runs are Linux only: the bridge's ASan pass is the
pinned LLVM's, and its instrumentation must match the ASan runtime Clang
links; Apple's clang ships its own ASan ABI (no
`__asan_version_mismatch_check_v8`).

**Other hosts** (2026-12-07, job "V4 LLVM bridge (ubuntu-24.04-arm /
macos-latest / windows-latest)", merge queue, nightly and manual runs only by the
maintainer's decision): the probes and the in-process gate run on Linux
arm64 (60 the same plain and sanitized, about 1 minute each) and macOS arm64
(60 the same plain, 213 s). macOS needed three things: the release
libraries there are LTO bitcode that Apple's ld reads only through the
pinned LLVM's `libLTO.dylib` (kept in the trimmed tree, passed with
`-lto_library`); they reference zstd, which the bridge links as the V3.5
IRBuilder CLI's "unavailable" stubs; and the V3.5 probe handed `puts` a
string without its NUL, which ELF padding had hidden (the adapter's
`freak_lb35_global_cstring` appends it).

Windows x64 (67 the same plain, 2 not compared, 76 s): the release's static
libraries are MSVC objects, so the bridge binds the C API in `LLVM-C.dll` at
run time, as the V3.5 IRBuilder does. `build_llvm_bridge.py` scans the
pinned `llvm-c` headers (plus the per-target initialisers and Core.h's
`LLVMIsA<Subclass>` casts, which macros declare) and writes
`freak_lb_llvm_dynamic.h`: one pointer per LLVM function the bridge calls,
bound with `LoadLibraryExW`/`GetProcAddress` on first use; a session fails
with `E_TARGET` when the DLL cannot be loaded. V4 targets
`x86_64-w64-windows-gnu` there, but the runner's LLVM Clang links
MSVC-style (no MinGW `__main`), and `freak build` already lets Clang
override the module's triple; the gate does the same explicitly for both
routes (`x86_64-pc-windows-msvc`, one data layout).

wasm32 (2026-12-12): `tests/v4_wasm_parity.py --in-process` compiles every
wasm module with the text driver (the pinned LLVM, `Oz`, features
`+sign-ext,+mutable-globals`) instead of `clang -Oz`; wasm-ld links as
before. It gives the Clang route's exact results: 87 the same, 22 fenced,
7 skipped, 0 failed, with the same fences and skips, `hello_world.wasm`
6037 bytes either way; 31 modules differ in size, the largest by 1.2 KB
smaller (`patterns_native`), all 87 together 4.4 KB smaller. It runs in the
"V4 LLVM bridge (ubuntu-latest)" job. Clang stays the default wasm route:
switching `build_v4.py` to the bridge is the wasm lane's call.

### Measurements (2026-12-12)

[`benchmarks/v4/llvm_inprocess_measure.py`](../../../../../benchmarks/v4/llvm_inprocess_measure.py)
times the step B2 changes, module text to object, on both routes: median
wall time, peak resident memory and object size, for every native example
and for any extra module. Both routes parse text; what B1's structured
module would save by skipping the printer and the parse is not measured
until lowering fills the module. The proposal the checklist once cited is
not in the repository, so the row is defined as these four: backend time,
peak memory, object size and the size of the compiler binary.

Linux x86-64 (4 cores, Clang 22.1.8 from the pinned release for the text
route, so both routes run the same LLVM; median of 3 runs for the examples,
1 run for the compiler's module):

| Modules | Level | Text + Clang | In process | Ratio | Peak memory, text / in process | Objects, text / in process |
|---|---|---|---|---|---|---|
| 88 native examples (sum) | O0 | 1.07 s | 0.80 s | 0.75x | 49 / at most 42 MiB | 1,296,632 / 1,286,832 B |
| 88 native examples (sum) | O2 | 2.40 s | 2.27 s | 0.94x | 59 / at most 42 MiB | 763,096 / 755,744 B |
| 88 native examples (sum) | O3 | 2.45 s | 2.29 s | 0.94x | 59 / at most 42 MiB | 774,808 / 767,456 B |
| The compiler's own module (32.9 MB of text) | O0 | 2.19 s | 3.02 s | 1.38x | 312 / 262 MiB | 12,629,112 / 12,611,792 B |
| The compiler's own module | O2 | 19.91 s | 21.48 s | 1.08x | 306 / 253 MiB | 10,088,616 / 10,088,544 B |
| The compiler's own module | O3 | 21.68 s | 23.78 s | 1.10x | 318 / 263 MiB | 10,668,352 / 10,668,280 B |

Small modules are faster in process (no Clang driver start-up); on the
largest module the bridge is 8% to 10% slower at O2 and O3 and 38% at O0,
probably because it runs the LLVM verifier on every module, which a release
Clang skips. It always uses less memory, 16% to 18% less on the compiler's
module. (A child's peak includes the forking Python process's own resident
size, about 42 MiB here, so the in-process peak on the examples is only
known to be at most that.) Objects match within a few hundred bytes; the gates already show
the programs behave the same. Against the system's Clang 18 instead (an
older LLVM), the examples took 0.52x to 0.65x the time in process.

**Binary size.** The V4 compiler binary is 12.0 MB stripped (12.5 MB
unstripped). The text driver, which is the bridge plus every static LLVM
library it pulls in (three targets: X86, AArch64, WebAssembly), is 53.3 MB
stripped (65.7 MB unstripped), 47.8 MB stripped when linked with
`--gc-sections`. So one `freak` binary carrying LLVM would be about
60 MB stripped on Linux x86-64, five times today's compiler, before LLD.
Windows binds `LLVM-C.dll`, whose size the script reports instead.

The other hosts, from the "V4 LLVM bridge (ubuntu-24.04-arm / macos-latest /
windows-latest)" job (2026-12-13, run on PR #512; 94 native examples by then,
1 run each). Their text route uses the runner's Clang (Clang 18 on Linux
arm64, Apple Clang on macOS, Chocolatey's LLVM on Windows), not the pinned
LLVM 22, so the time ratios compare two LLVM versions; the sizes do not
depend on that:

| Host | V4 compiler | Bridge + LLVM | Examples O0 / O2 / O3, in process vs text + Clang |
|---|---|---|---|
| Linux arm64 | 8.5 MB stripped (9.0 unstripped) | 49.8 MB stripped (64.8 unstripped) | 0.52x / 0.69x / 0.69x |
| macOS arm64 | 8.4 MB stripped (8.8 unstripped) | 43.8 MB stripped (53.8 unstripped) | 0.40x / 0.60x / 0.57x |
| Windows x64 | 15.0 MB (not stripped) | `LLVM-C.dll` 71.9 MB, plus a 0.2 MB driver | 0.58x / 0.76x / 0.77x |

Summed object sizes match within 2% on every host. So LLVM adds 40 to 50 MB
stripped to the compiler on the static hosts and 72 MB as `LLVM-C.dll` on
Windows.

**Decision: go** (maintainer, 2026-12-12). One `freak` binary carries LLVM
(and, with B3, LLD); the text route stays as the bootstrap path and the
fallback, as the lane's target shape says.

## B3: LLD in process

LLD has no C API, so the bridge gains its only C++:
[`llvm_bridge/freak_lld_shim.cpp`](../../llvm_bridge/freak_lld_shim.cpp) wraps
`lld::lldMain` behind a C entry point (`freak_lld_shim.h`):
`freak_lld_link(argc, argv, &messages)` takes a linker command line whose
first argument names the flavour (`ld.lld`, `ld64.lld`, `lld-link` or
`wasm-ld`) and answers LLD's exit code, with everything LLD printed handed
back as one C string. No C++ exception crosses it (built with
`-fno-exceptions -fno-rtti`), an unknown or unbuilt flavour is a named
refusal (`FREAK_LLD_E_FLAVOR`), and once LLD reports that a crash it
recovered from may have left its globals corrupt, every later link is
refused (`FREAK_LLD_E_SPENT`). `llvm_bridge/freak_lb_link_driver.c` is the
shim as a program, the way `freak_lb_text_driver` is the bridge's text route
as one, so gates can link with it before `freak` itself carries it.

Each host links only the LLD drivers for the formats it produces: ELF on
Linux, Mach-O on macOS, and wasm everywhere (every host can target
`wasm32-unknown-wasip1`). COFF and MinGW are left out off Windows because
COFF's manifest merging pulls in libxml2; Windows itself binds `LLVM-C.dll`,
which carries no LLD, so it needs its own route (next). `build_llvm_bridge.py`
keeps LLD's static libraries and headers in the trimmed LLVM (trim 4) and
`build_link_driver` builds the driver against them. Trim 5 also keeps
compiler-rt's `clang_rt.crtbegin.o`, `clang_rt.crtend.o` and
`libclang_rt.builtins.a` (and `libclang_rt.osx.a` on macOS) for freak's own
link plan; sanitizer runtimes stay out (the release ships none).

The command line is the one Clang would run: the gates ask `clang -###` for
the linker invocation of the same link (same runtime objects, same platform
flags, sanitizer runtimes included) and hand its arguments to the driver
under LLD's flavour name. So what changes is only who links, not what is
linked.

### freak's own link plan (Linux)

[`tools/link_plan.py`](../../tools/link_plan.py) writes the ELF command line
itself, so no Clang driver plans the link. Decided 2026-12-19: Linux links
the **system glibc** first; a bundled musl for `--static` executables comes
later. The plan is Clang's own line with `--rtlib=compiler-rt`, written out:

```
ld.lld -z relro --hash-style=gnu --build-id --eh-frame-hdr -m <emulation> -pie
       -dynamic-linker <glibc loader> -o <program>
       Scrt1.o crti.o clang_rt.crtbegin.o -L<system library dirs>
       <objects> -lm -z muldefs libclang_rt.builtins.a -lc libclang_rt.builtins.a
       clang_rt.crtend.o crtn.o
```

- glibc's start files (`Scrt1.o`, `crti.o`, `crtn.o`), `libc.so` and
  `libm.so` come from the system: the C library's development files
  (`libc6-dev` on Debian and Ubuntu, `glibc-devel` on Fedora and SUSE),
  which the error names when they are missing. Directories are searched
  in GCC's order: multiarch, then `lib64`, then `lib`.
- compiler-rt's crtbegin/crtend and builtins come from the pinned LLVM, in
  place of GCC's `crtbeginS.o`/`crtendS.o` and `libgcc`, so a host needs no
  GCC either. freak's runtime is C with no unwinding, so no `libgcc_s`.
- x86-64 (`elf_x86_64`, `/lib64/ld-linux-x86-64.so.2`) and arm64
  (`aarch64linux`, `/lib/ld-linux-aarch64.so.1`): ABI facts, one table entry
  per architecture.
- Sanitized links stay on Clang's plan: they need sanitizer runtimes.
- `tools/experimental/uncoupling/elf_planner.py` is a separate, stricter
  experiment (authenticated, staged inputs with GCC's start files) for the
  V3.5 no-Clang lab; this plan is the V4 bridge's.

Linux x86-64, 2026-12-19: `llvm_inprocess_gate.py --lld --own-link` links
every native example by LLD in process with this plan at O0, O2 and O3:
96 same as text plus Clang, 0 failed (196 s). `tests/v4_link_plan.py`
checks the order and the errors on fake system trees. CI: job "V4 LLVM
bridge (ubuntu-latest)" on every PR, Linux arm64 in the merge queue and
nightly. Windows (COFF) is next.

### freak's own link plan (macOS)

The same module writes the Mach-O line for macOS arm64, again Clang's own
line written out:

```
ld64.lld -demangle -dynamic -arch arm64
         -platform_version macos <deployment target> <SDK version>
         -syslibroot <SDK> -o <program> <objects> -lSystem libclang_rt.osx.a
```

- The SDK holds `usr/lib/libSystem.tbd`, which every program links. It is
  `$SDKROOT` when set, else what `xcrun --sdk macosx --show-sdk-path`
  prints: the Command Line Tools' SDK locator, not a Clang driver. Its
  version comes from the SDK's `SDKSettings.json`, the file Clang reads.
- The deployment target is `$MACOSX_DEPLOYMENT_TARGET` when set, else the
  SDK's version: Clang's own default, so the runtime objects Clang compiled
  carry the same minimum and LLD has nothing to warn about.
- No start files: dyld calls `main` through `LC_MAIN`. compiler-rt's
  `libclang_rt.osx.a` comes from the pinned LLVM (kept by trim-5).
- arm64 only, like the release; x86-64 joins its table when the release
  ships it.

macOS arm64, 2026-12-20 (job "V4 LLVM bridge (macos-latest)", run by hand
on the branch): `llvm_inprocess_gate.py --lld --own-link` links every native
example at O0, O2 and O3 with this plan: 96 same as text plus Clang, 0
failed (72 s). CI: that step in the merge queue and nightly.
`freak_lb_build` (below) stays Linux glibc only.

### `freak build --v4` without Clang (CI-only build)

Decided 2026-12-19: the path is built and tested in CI first and not
shipped, so the release's size does not change until the link driver is
trimmed (B4). Three pieces:

- [`llvm_bridge/freak_lb_build_driver.c`](../../llvm_bridge/freak_lb_build_driver.c)
  (`freak_lb_build <triple> <level> <module.ll> <program> [object...]`)
  makes a program alone: the module's text becomes an object in process (the
  bridge) and LLD links it in process with freak's own Linux plan, written
  in C. `--print-link` prints the line; the gate checks it equals
  `link_plan.py`'s word for word. compiler-rt's three pieces sit in a
  `compiler-rt/` directory beside it, as a shipped layout would carry them
  (`build_llvm_bridge.py --build-driver PROGRAM` builds both).
- The V4 launcher (`tools/preview_launcher.fk`) hands the module and the
  eight packaged runtime objects to it when `FREAK_V4_BUILD_DRIVER` names
  it (absolute path). Only the profile those objects serve (host, `-O2`, no
  LTO, no `--size-sections`, no `std::tls`) goes that way; any other build
  with the variable set is refused by name, never sent to Clang.
- Evidence: `llvm_inprocess_gate.py --build-driver` makes every example's
  in-process program with `freak_lb_build` alone (96 same, 0 failed, 106 s
  on Linux x86-64). `tests/v3_v4_bootstrap_ci.py --development-only
  --build-driver PROGRAM` bootstraps the development bundle and runs
  `freak build --v4` and `freak run --v4` through it with `FREAK_CLANG`
  pointing at a stand-in that fails if called. CI: both in "V4 LLVM bridge
  (ubuntu-latest)" on every PR.

Left before it can ship: trimming the driver (B4), the other profiles
(runtime objects per profile or LTO through LLD), `std::tls` units as
objects, macOS and Windows plans.

Linux x86-64, 2026-12-13:

- `llvm_inprocess_gate.py --lld`: every native example at O0, O2 and O3,
  module made an object in process and the program linked by LLD in process,
  against text plus Clang: 88 same, 0 failed (113 s; each link starts the
  driver binary). CI: job "V4 LLVM bridge (ubuntu-latest)" on every PR,
  Linux arm64 in the merge queue and nightly.
- `tests/v4_wasm_parity.py --in-process` now also links every wasm module
  with LLD's wasm driver in process: 87 same, 22 fenced, 7 skipped (the same
  native-side skips as the Clang route), 0 failed.
- macOS arm64 (2026-12-13, PR #512): the same gate links every native
  example with LLD's Mach-O driver (`ld64.lld`) in process, given the
  arguments Apple Clang plans for its own `ld`: 94 same, 0 failed (458 s on
  the runner). Linux arm64: 94 same, 0 failed (53 s). Both run in the
  "V4 LLVM bridge" hosts job (merge queue and nightly).
- The link driver is 140.5 MB unstripped, 122.2 MB stripped: it links every
  static LLVM library `llvm-config` lists, since LLD's LTO pulls in all
  registered targets and Polly. Cutting it to the release targets is
  packaging work (B4).
