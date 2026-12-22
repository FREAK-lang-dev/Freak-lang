category: language
---
V3.5: C can call FREAK. A task marked `@extern_callback("C")` or
`@extern_callback("system")` is a C function pointer when named without a call,
`extern [C] task(...) -> T` is a type for parameters, results, bindings and
shape fields, and a binding that holds one can be called. `ffi::address(f)` and
`ffi::extern_task(p)` move them through C structs. See `docs/native-ffi.md`.
