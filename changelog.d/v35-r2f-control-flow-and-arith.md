category: runtime
---
Expanded the standalone Linux x86-64 `freak runtime compile` (R2F ABI-1) subset
across the `c`, `llvm-text`, `llvm`, and `irbuilder` backends to support full
wrapping/guarded 64-bit integer arithmetic, comparisons, short-circuit booleans,
typed `int`/`bool` locals, structured control flow (`if`/`else if`/`else`,
`repeat while`/`until`/`N times`/`with`, `break`, `continue`), and acyclic
intra-module helper calls, plus experimental pure-FREAK scalar and UTF-8 modules
under `freakc/runtime/experimental/`. Replaced the multi-process Python driver
for `freak runtime compile` with a native in-process single-pass driver
(`freakc/runtime/freak_r2f_native.inc`) and parallel multi-threaded LLVM /
`posix_spawn` backend pools, keeping byte-for-byte identical `.o`/`.a` outputs
and JSON `--report` receipts (**14.38x–37.63x** faster on embedded
`irbuilder`/`llvm` across 1/16/32-module builds with zero child processes,
**9.37x–14.88x** on 3-module builds, and **10.61x–15.03x** on 16/32-module
external `c`/`llvm-text` builds).
