category: v4
issues: 352
compat: `pop()` on an empty list now panics with `pop from an empty list` instead of `index -1 out of bounds (len 0)`.
---
*V4* crashes now say what went wrong and where. An index out of range, a failed number operation or conversion, a missing map key, a word request past the end and `panic(...)` all print the file, line, source, values and task, for example `Array: scores`, `Index: 3`, `Valid indices: 0..2`.
