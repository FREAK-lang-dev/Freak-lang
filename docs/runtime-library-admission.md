# Standalone runtime ABI-1 native admission

This is the internal native validation layer for the
[standalone compiler command](runtime-library.md) on Linux x86-64 SysV.
`freak runtime compile` executes these same checks, the deterministic GNU `/`
archive builder, and atomic `linkat` publication natively in-process via
`freakc/runtime/freak_r2f_native.inc`, verified byte-for-byte identical
against the reference Python implementation in
`freakc/runtime/runtime2freak/{runtime_library.py,admit.py}` by
`tests/r2f_native_driver_parity.py`.
It checks and publishes already generated relocatable objects; it is not a
general object loader, native-library importer, or release qualification tool.
The compiler coordinator must build trusted sources into a private directory
with the selected producer and derive the manifest's FREAK type information
from that compilation. A native provider would additionally need a reviewed,
typed native contract and an explicitly trusted producer. A hand-written plan,
matching hashes, or successful linking are not evidence of type or ownership
correctness.

## Plan protocol

The compiler coordinator supplies JSON of this shape:

```json
{
  "schema": "runtime2freak-r1.5-plan-v1",
  "target": "x86_64-unknown-linux-gnu",
  "modules": [
    {
      "object": "base.o",
      "exports": {"scalar_base": "i64(i64)"},
      "imports": {}
    },
    {
      "object": "forward.o",
      "exports": {"scalar_forward": "i64(i64)"},
      "imports": {"scalar_base": {"provider": "base.o", "abi": "i64(i64)"}}
    }
  ]
}
```

Fields are closed and duplicate JSON keys are errors. There may be 1–32
modules and 1–32 exports / 0–32 imports per module. A module uses a
short GNU archive basename (1–13 ASCII alphanumerics, underscores or hyphens
before `.o`; no leading hyphen). All symbols are C identifiers of at most
80 ASCII characters. Application startup names and namespaces are reserved.

ABI strings have no whitespace and are `RESULT(ARG,ARG,...)` with zero to six
arguments. R1.5 admits only signed 64-bit values (`i64`) and opaque, nullable
const pointers (`opaque-const*`). The profile fixes the calling convention
to SysV AMD64 and symbol visibility to default. The pointer carries identity,
not ownership transfer or permission to dereference it; the compiler's
standalone profile is responsible for restricting pointer use. The tool does
not infer any of those type, convention, or lifetime facts from ELF.

Each import has an exact provider object basename and ABI. There are no
unqualified, external, weak or fallback providers. The manifest module order
is archive member order. The symbol index groups exports by member with
lexically sorted names within each member.

## Admission and publication

Call `check_objects(plan, objects_by_basename)` to check a mapping of captured
object bytes without writing. `publish_archive(plan, objects_by_basename,
output_path)` adds private staging and publishes a fresh archive.
`publish_object(...)` does the same for an explicitly closed single module
with no imports. A focused, low-level CLI for participating compiler
coordinators and fixtures is also available:

```sh
python3 freakc/runtime/runtime2freak/admit.py \
  --plan plan.json --objects private-build --output libruntime.a
```

Use a fresh `.a` or `.o` name in an existing output directory. Both routes
refuse to overwrite any existing path. They admit byte snapshots first, sync
and verify the candidate in a same-filesystem private directory, and expose
it through one no-clobber atomic filesystem operation. The archive's exact
member bytes, order, deterministic headers, and symbol-index routing are
verified; no object is stripped, patched, or replaced. JSON reported on
success contains the normalized plan digest, output digest, and ordered
object digests and dependencies, with no build paths or timestamps. It is
evidence for the checked bytes, not a provenance signature or a crash-durable
transaction involving other outputs.

Each input must be a bounded native ELF64 relocatable object without an entry
or program headers. Executable content is restricted to `.text`; initialized
data, TLS, init/fini arrays, linker directives, executable stacks and unknown
sections are refused. In the admitted producer profile every `.text`
relocation must be a direct rel32 call/jump (`R_X86_64_PC32` or
`R_X86_64_PLT32`, addend `-4`, opcode `0xE8`/`0xE9`) within a defined
function's span targeting either a global undefined import or an intra-module
global `.text` function export (`binding == 1`, `kind == 2`, same `.text`
section). Every undefined symbol must exactly match the set of imported-symbol
code relocations; local/static helper relocations remain rejected.
Debug and unwind metadata can reference local sections only. Actual symbols
must exactly match their objects' declarations. Duplicate providers and
cycles, including cycles in actual relocations omitted from the declarations,
cause refusal before publication.

This proves closed inter-object symbol dependencies and absence of implicit
ELF startup mechanisms within the admitted profile. It is not complete
instruction decoding, an intra-object call graph, code-effects analysis, or
an attestation of where the object came from. Unsupported profiles include
ordinary application objects, arbitrary external dependencies, LTO, alternate
object formats, dynamic linking and non-x64 or non-Linux publication.

Run the independent scalar fixture and refusal checks with:

```sh
python3 -B tests/r2f_runtime_admission.py -v
```
