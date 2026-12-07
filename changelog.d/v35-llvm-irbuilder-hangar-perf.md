category: perf
compat: Successful in-process IRBuilder `freak build` runs no longer emit a shadow `.ll` sidecar by default; pass `FREAK_IRBUILDER_SHADOW=1`, `--llvm-text`, or use `freak transpile` when textual `.ll` output is needed.
---
Speed up V3.5 LLVM IR / IRBuilder emission and Hangar multi-package resolution with hash-indexed symbol/shape/declaration tables, typed multi-argument and string-literal IRBuilder calls, on-demand shadow `.ll` output (`FREAK_IRBUILDER_SHADOW=1`), bulk `ByteBuffer` copies, and fast byte-indexed TOML/lockfile/import scanning without changing language semantics or diagnostics.
