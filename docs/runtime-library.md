# Compile a standalone FREAK runtime library

Use this opt-in command on Linux x86-64 (System V). It generates a relocatable
object or a static library without the FREAK application runtime, application
entry point, or initialization code. Ordinary build, run, and transpile
commands do not use this route.

    freak runtime compile -o tag.o tag.fk
    freak runtime compile -O2 -o libtag.a tag.fk forward.fk

The command uses the system Python 3.10+ at /usr/bin/python3. The default C
backend uses the system GCC at /usr/bin/gcc and its assembler. To use the
separate textual LLVM fallback, explicitly choose a trusted Clang executable:

    freak runtime compile --backend llvm-text --llvm-driver /usr/bin/clang \
        -O3 -o libtag.a tag.fk forward.fk

The C backend emits baseline x86-64 ELF, regardless of optional compiler
defaults such as CET markings. This ABI-1 profile does not admit CET-marked
or LTO objects, and these options do not affect ordinary application builds.

A Linux x86-64 compiler explicitly linked with embedded object support also
supports two in-process routes, without a Clang driver at runtime:

    freak runtime compile --backend llvm -o libtag.a tag.fk forward.fk
    freak runtime compile --backend irbuilder -o libtag.a tag.fk forward.fk

The first assembles the compiler's generated LLVM IR inside the embedded
LLVM library. The second lowers checked FREAK directly through LLVM's
IRBuilder. Both use the same ABI preflight and native ELF validation as the
other backends. A compiler built without this capability rejects either
selection, without trying an external driver or another backend.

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
nullable const void pointer). An export returns a pure integer bitwise
expression or makes one direct call to a declared import. The pointer can
only be forwarded unchanged as an original parameter to a matching import.
There are no pointer loads, casts, storage, returns, or ownership transfers.

For example, tag.fk can provide this export:

    task r2f_tag(value: opaque_const_ptr) -> int { give back 42 }

In forward.fk:

    extern task r2f_tag(value: opaque_const_ptr) -> int
    task r2f_forward(value: opaque_const_ptr) -> int { give back r2f_tag(value) }

A foreign caller can declare r2f_forward as int64_t r2f_forward(const void *).
An import needs an exact typed provider within this library. Duplicate symbols,
unresolved imports, initialization code and dependency cycles are rejected.
A separate [native admission check](runtime-library-admission.md) matches
the actual ELF symbols and direct relocations to the plan before publication.
ELF checks do not prove source types, behavior or producer provenance. Only
use trusted compiler and assembler executables.
