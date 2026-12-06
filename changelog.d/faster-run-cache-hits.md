category: perf
perf: cache-hit `freak run` of a small program on Linux: 4.8 s -> 2.6 s (see the PR body).
---
`freak run` checks that a cached binary is still fresh much faster. Runtime and
std files are hashed in process instead of starting one `sha256sum` or
`certutil` per file, and the compiler's own libraries are hashed once per run
instead of at every check.
