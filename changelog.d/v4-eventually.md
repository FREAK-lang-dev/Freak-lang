category: v4
---
V4 now compiles `eventually` blocks: each body runs as its scope exits, newest
first, on falling off the end, `give back` (after the value is computed),
`break` and `continue`, in the same order as V3.5. `eventually if cond { }`
works too. `?` while an eventually body is pending is not supported yet and
says so.
