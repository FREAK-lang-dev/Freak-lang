# Compile a standalone FREAK runtime library

Use this opt-in command on Linux x86-64 (System V). It generates a relocatable
object or a static library without the FREAK application runtime, application
entry point, or initialization code. Ordinary build, run, and transpile
commands do not use this route.

    freak runtime compile -o tag.o tag.fk
    freak runtime compile -O2 -o libtag.a tag.fk forward.fk

The command runs natively in-process inside `freak` on Linux x86-64 with no
system Python subprocess at compile time (`freakc/runtime/freak_r2f_native.inc`).
Each module is lexed, parsed, type-checked, borrow-checked, and lowered in a
single pass, then validated against the typed ABI-1 plan before any backend
optimization or external driver launch. The reference Python coordinator
(`freakc/runtime/runtime2freak/runtime_library.py` and `admit.py`) remains
shipped and tested for byte-for-byte parity. The default C backend uses the
system GCC at /usr/bin/gcc and its assembler in parallel across available cores.
To use the separate textual LLVM fallback, explicitly choose a trusted Clang
executable:

    freak runtime compile --backend llvm-text --llvm-driver /usr/bin/clang \
        -O3 -o libtag.a tag.fk forward.fk

To compile the emitted textual LLVM IR with an explicit RAILGUN executable
instead of GCC, Clang, or embedded LLVM (no `PATH` lookup or fallback):

    freak runtime compile --backend railgun --railgun-driver /abs/path/to/railgun \
        -O2 -o libtag.a tag.fk forward.fk

With `--backend railgun`, `-O0` lowers through SLAMFIRE + MUZZLE (`--import`)
and `-O2`/`-O3` lower through APFSDS + MUZZLE (`--import --release`), emitting
standalone ELF64 objects that pass the same strict ABI-1 admission checks as
every other backend.

The C backend emits baseline x86-64 ELF, regardless of optional compiler
defaults such as CET markings. This ABI-1 profile does not admit CET-marked
or LTO objects, and these options do not affect ordinary application builds.

A Linux x86-64 compiler explicitly linked with embedded object support also
supports two in-process routes, without a Clang driver at runtime:

    freak runtime compile --backend llvm -o libtag.a tag.fk forward.fk
    freak runtime compile --backend irbuilder -o libtag.a tag.fk forward.fk

The first assembles the compiler's generated LLVM IR inside the embedded
LLVM library across a worker pool sized to `min(modules, nproc)` with
per-thread target machines and zero child processes. The second lowers checked
FREAK directly through LLVM's IRBuilder into detached per-module contexts and
emits objects across the same parallel worker pool. Both use the same ABI
preflight and native ELF validation as the other backends. A compiler built
without this capability rejects either selection, without trying an external
driver or another backend.

To opt in when building the compiler, use the normal V3 CLI C build step,
then fetch the pinned SDK and link with the additional flag:

    python3 tools/irbuilder_cli.py fetch --dest .llvm-irbuilder
    python3 tools/irbuilder_cli.py link --llvm .llvm-irbuilder \
        --cli-c build/freakc_cli.fk.c --out build/freak --embedded-object

Supported optimization levels are -O0, -O2 (default) and -O3. All inputs
must be regular .fk files with unique module names: 1 to 12 lowercase ASCII
letters, digits or underscores, starting with a letter. A library may include
up to 32 modules. A standalone .o must be a single self-contained module.
The output directory must already exist and support hard links. An existing
output path, including a symlink, is never replaced. Intermediate code,
module objects and ABI facts are written to private staging, not alongside
the source files. Pass --report for a JSON ABI plan and native admission
receipt on stdout after publication.

## The ABI-1 subset

A module contains top-level task exports and bare extern task imports, using
r2f_ names. Every callable returns an int (signed 64-bit) and accepts at most
six fixed parameters. Parameters can be int or opaque_const_ptr (a borrowed,
nullable const void pointer).

Inside an export body, the standalone subset supports:

- Integer arithmetic and bitwise expressions (`+`, `-`, `*`, `/`, `%`, `&`, `|`,
  `^`, `<<`, `>>`, unary `-`, `~`, and `INT64_MIN`). `+`, `-`, `*`, and unary
  `-` use wrapping two's-complement 64-bit semantics without C signed-overflow
  UB; shifts mask the count to 6 bits with arithmetic right shift; `/` and `%`
  are guarded with no traps (`x / 0 == 0`, `x % 0 == 0`, `INT64_MIN / -1 ==
  INT64_MIN`, `INT64_MIN % -1 == 0`).
- Comparisons (`==`, `!=`, `<`, `<=`, `>`, `>=`), `true`/`false`, `not`, and
  short-circuit `and`/`or`. `bool` is an internal expression/local type only and
  cannot be returned from an `-> int` export or compared against `int` or
  `opaque_const_ptr`.
- Local `int` and `bool` variables (`pilot`, `pilot mut`, `fixed pilot`,
  `grounded pilot`), nested `{ ... }` blocks, and assignments (`=`, `+=`, `-=`,
  `*=`, `/=`, `%=`, plus parser-desugared bitwise compound assignments), up to
  64 slots per task (including hidden counter/limit/binder slots for
  `repeat N times`). Tasks with zero locals keep pure-SSA LLVM output with no
  `alloca`, `load`, or `store`.
- Structured control flow: `if`/`else if`/`else`, `repeat while`,
  `repeat until`, `repeat N times` (with optional immutable `with` binder;
  negative `N` runs 0 iterations), `break`, `continue`, and multiple
  `give back` statements with definite-return checking on every path.
- Direct calls to declared bare `extern task` imports and acyclic intra-module
  `task` exports inside expressions or as standalone call statements (return
  value discarded). Self-recursion and mutual recursion within a module are
  rejected.

The opaque pointer can only be forwarded unchanged as an unshadowed original
parameter to a matching import or intra-module export parameter. There are no
pointer loads, casts, comparisons, storage, returns, or ownership transfers.
Experimental pure-FREAK scalar kernels live under
`freakc/runtime/experimental/` (`bytebuffer_swap64.fk`, `scalar_ops.fk`,
`utf8_scalar.fk`).

For example, tag.fk can provide this export:

    task r2f_tag(value: opaque_const_ptr) -> int { give back 42 }

In forward.fk:

    extern task r2f_tag(value: opaque_const_ptr) -> int
    task r2f_forward(value: opaque_const_ptr) -> int { give back r2f_tag(value) }

A foreign caller can declare r2f_forward as int64_t r2f_forward(const void *).
An import needs an exact typed provider within this library. Duplicate symbols,
unresolved imports, initialization code and dependency cycles (both intra-module
and cross-module) are rejected.
A separate [native admission check](runtime-library-admission.md) matches
the actual ELF symbols and direct relocations to the plan before publication.
ELF checks do not prove source types, behavior or producer provenance. Only
use trusted compiler and assembler executables.
