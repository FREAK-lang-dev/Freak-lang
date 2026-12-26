# Native runtime

A V4 program is the LLVM module codegen emits plus a small C runtime. The
runtime lives in `freakc/runtime/` next to the V3.5 runtimes, because V4 still
shares part of the V3 runtime. This doc covers what the runtime contains, the
compiler-private ABI between generated code and the runtime, and how the
runtime is packaged and tested.

## Inventory

`src/compiler/v4/native-runtime.manifest` is the closed list of runtime files.
`freakc/v4_native_runtime.py` reads it (and rejects unsafe or duplicate paths);
`build_v4.py`, the test harnesses, the V3 CLI installer and `freak
bootstrap-v4` all take their file list from it. Each row has a role:

| Role | Meaning |
| --- | --- |
| `source` | C file compiled and linked into every V4 program, in manifest order |
| `header` | include file the sources need (shipped, not compiled on its own) |
| `asset` | vendor license and provenance files shipped with the runtime |
| `marker` | ABI and runtime-API marker files the installer checks |
| `tls_source` | `std::tls` C unit (`freak_tls*.c`), linked only into a module that declares a `freak_tls_*` symbol |
| `tls_file` | what the TLS units include or ship with (vendored mbedTLS, pinned by its SHA256SUMS) |

The sources, in link order:

| Source | Provides |
| --- | --- |
| `freak_llvm_runtime.c` | the LLVM-backend runtime V3.5 LLVM builds also link: libc wrappers, its array pool, time, process capture |
| `freak_v4_word_runtime.c` | owned words: construction, clone, drop, concat, compare, slices, `say` / `say_err`, parsing, snapshot codec primitives |
| `freak_v4_compiler_array_runtime.c` | compiler-private arrays of owned words (tickets) |
| `freak_v4_numeric_runtime.c` | checked `int` / `uint` arithmetic and conversions |
| `freak_v4_unicode_runtime.c` | Unicode 17 full lowercase for `word.to_lower()` |
| `freak_v4_system_runtime.c` | process arguments and commands, environment, files and directories, time, TCP, oni green tasks, word builders, byte buffers, math |
| `freak_v4_panic_runtime.c` | the two panic entries (below) |
| `freak_runtime.c` | the V3 runtime monolith: string methods, V3 arrays and the std bindings (`.inc` files for process, fs, JSON, HTTP and the oni hook) that bootstrap-mode code still calls |

`freak_v4_c_integer_runtime.c` (checked 32-bit C integer helpers) exists and
is tested by its own gate, but is not in the inventory yet: C widths are not
admitted into native signatures (see "C variadic calls and C-width callbacks"
in [CODEGEN.md](CODEGEN.md)).

The TLS units are separate on purpose: V3.5 links them only for programs
that use `std::tls`, and V4 does the same (`build_v4.native_link_command`,
the parity runner and the bundle's launcher check the module for a
`freak_tls_*` declaration). The release ships them in
`runtime-sha256.manifest`, and the launcher compiles them from source only
for a module that needs them.

Lists, maps and `Shared<T>` boxes are not runtime code: codegen emits their
helpers into the module, over libc `realloc` / `free`.

## The compiler-private ABI

These interfaces exist only between V4 codegen and the runtime. They are not a
public C ABI for FREAK values.

- **Words.** A `word` is an `i64` data pointer; its exact byte length lives in
  the runtime's owned-word registry. Every word-returning call gives a fresh,
  independently owned value. Inputs are borrowed, except `drop`, which
  consumes one owner. The compiler implements single-owner moves; `clone`
  (and, in bootstrap mode only, `v1_share`) are the only calls that add an
  owner. `0` is the consumed sentinel: `drop(0)` is legal, observing it is not.
  Embedded NUL bytes are valid.
- **Results through out-slots.** Calls that can fail (process arguments, file
  reads) write a tag and a payload into two distinct caller slots instead of
  returning a C struct.
- **Checked arithmetic.** `freak_v4_int_*` / `freak_v4_uint_*` fail on
  overflow or division by zero at every optimization level: one fixed message
  on stderr, exit status 1.
- **Entry.** The native `main` snapshots `argc` / `argv` (the Unicode command
  line on Windows) before the source `main` runs, and releases it at exit.

The detailed contracts and their evidence are in this directory:
[COMPILER_ARRAY_RUNTIME_CONTRACT.md](contracts/COMPILER_ARRAY_RUNTIME_CONTRACT.md),
[C_INTEGER_RUNTIME_CONTRACT.md](contracts/C_INTEGER_RUNTIME_CONTRACT.md),
[FS_READ_BRIDGE_CONTRACT.md](contracts/FS_READ_BRIDGE_CONTRACT.md) and
[TYPED_OS_ENTRY_CONTRACT.md](contracts/TYPED_OS_ENTRY_CONTRACT.md).

## Panics

| Policy | Entry | Behavior |
| --- | --- | --- |
| `unwind` (default) | `freak_v4_panic_unwind` | writes `PANIC: <message>`, flushes every stream, exits with status 101 without `atexit` handlers |
| `abort` | `freak_v4_panic_abort` | writes `PANIC: <message>`, flushes, calls `abort()` |

The default policy does not unwind frames yet. That is sound today because a
program reaching it has no `catch`, no panic-path `eventually`, no sorties and
no user destructors to run; landing pads replace it when those land. Bounds
failures (`index i out of bounds (len n)`, `map key not found`) go through the
same entry.

### Panic sites

A failed check also reports where it happened: file, line and column, the
source line with carets, the values, and the task. `build_llvm.fk` turns this
on for every build with `v4_codegen_llvm_panic_sites_enable`; without it the
module text has no sites and only the first line is printed.

Codegen passes a site as two arguments: a constant holding
`file\nline\ntask\nsource` (one per source line that can fail) and an integer
packing the column and the byte length of the expression. They are only used
on the failure edge:

- an index or `pop()` calls `freak_v4_panic_index_*` / `freak_v4_panic_pop_*`;
- checked numbers call an always-inlined `@freak_v4_<kind>_<op>_at` wrapper,
  which names the operands and then calls the numeric helper that fails;
- word requests that can fail are preceded by `freak_v4_panic_word_at`;
- `panic(...)`, a missing map key and a busy `Shared` call
  `freak_v4_panic_at` before the panic entry.

The first line and the exit status are the runtime's, with or without sites.

## The compiler's own runtime

The V4 compiler is itself a bootstrap-mode FREAK program, so it runs on the
older runtime paths: V3 arrays addressed by integer handles and V3 words.
Those words are not reclaimed while the compiler runs. Two consequences
shape the code base:

- Hot paths must avoid building words a character at a time and repeated
  `out = out + part` concatenation; snapshot serializers collect parts and
  `word_join` once ("Snapshot codec resource contract" in
  [QUERY-SYSTEM.md](QUERY-SYSTEM.md)).
- Long-lived processes such as `freak-lsp` run analysis in a worker that a
  supervisor replaces when it passes a memory limit.

## Packaging

`freak bootstrap-v4` and release builds copy every inventory file into the
preview's private runtime, compile one object per source for the host at
`-O2` (`runtime/objects/`), and record every file's SHA-256 in
`runtime-sha256.manifest`. The launcher verifies those hashes before each
command; a default `freak-v4 build` links the prebuilt objects and compiles
no C. See [BOOTSTRAP.md](BOOTSTRAP.md).

For wasm32, `wasm_target.py` links the same core sources (without the V3
monolith), FREAK's own WASI preview 1 platform layer (`freakc/runtime/wasi`),
and the few V3 runtime parts V4 still calls, extracted from
`freak_runtime.c` / `freak_llvm_runtime.c` at build time so the targets
cannot drift.

## Testing the runtime

Each helper has a direct C probe and a Python driver under `tests/`
(`v4_word_runtime.py`, `v4_compiler_array_runtime.py`,
`v4_numeric_runtime.py`, `v4_unicode_runtime.py`, `v4_system_runtime.py`,
`v4_panic_runtime.py`, `v4_fs_read_bridge.py`, `v4_c_integer_runtime.py`, ...).
CI's "V4 native runtime helpers" job runs them plain and, on Linux, under
ASan and UBSan; pull requests and the merge queue run it on Linux, the nightly
and manual runs on Linux, macOS and Windows. Codegen-facing gates
(`v4_owned_word_codegen.py`, `v4_word_bounds_codegen.py`,
`v4_panic_abort_codegen.py`, ...) compile real FREAK programs against the
runtime in the same job.

The rest of this doc is the record of the explicit panic checkpoint. It
predates the default `unwind` entry: where it says `unwind` rejects a panic
before module emission, the table above is what codegen does today.

## Explicit native panic checkpoint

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
