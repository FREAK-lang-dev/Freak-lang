# R1.5: typed standalone pointer ABI smoke

Run from the repository root with a V3.5 compiler built from the R1.5
integration tree and a usable native GCC and Clang 19 (with its runtime shared
libraries available when using a staged toolchain):

```sh
python3 -Bu tests/r2f_runtime_pointer_abi.py --compiler /path/to/freakc --clang /path/to/clang
```

The smoke invokes the actual opt-in compiler executable twice, so it checks
both C and textual LLVM emission. It compiles each output at O0 and O2, links
with a separately compiled native consumer/provider, and checks actual null
and two distinct live addresses in all nine ordered pairs, mixed with exact
signed 64-bit arguments. No FREAK application runtime is linked. The C
prototype is checked against an independently authored header; textual LLVM
must pass and receive these operands as `ptr` without doing memory operations
or converting to an integer. The separate one-shot check and emit stages
publish without replacement. Rejected options, repeat invocations, and
rejected language inputs must not overwrite previous output or ABI facts,
publish a new emit generation, or leave a temporary stage behind.

`opaque_const_ptr` is a private ABI-1 parameter carrier, not a new general
memory type. On Linux x86-64 SysV its C type is `const void *` and its LLVM
type is `ptr`. Null is an ordinary input. The FREAK code makes no nonnull,
pointee type, size or alignment assumption. An original parameter may be
forwarded as-is to a declared import of the exact type during the call, or
ignored. It cannot be returned, locally stored, compared, dereferenced, cast,
constructed or transferred. Native callers retain ownership, must preserve
the pointed-to object's lifetime during the call, and must only supply
providers that honor the same borrowed contract. The object format does not
prove what a native provider does with its arguments.

This smoke tests compiler lowering and native calls, not object-graph
admission, archive construction, other targets, normal FFI, or LLVM IRBuilder.
