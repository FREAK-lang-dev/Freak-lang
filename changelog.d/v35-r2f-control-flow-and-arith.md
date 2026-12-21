category: runtime
---
Expanded the standalone Linux x86-64 `freak runtime compile` (R2F ABI-1) subset
across the `c`, `llvm-text`, `llvm`, and `irbuilder` backends to support full
wrapping/guarded 64-bit integer arithmetic, comparisons, short-circuit booleans,
typed `int`/`bool` locals, structured control flow (`if`/`else if`/`else`,
`repeat while`/`until`/`N times`/`with`, `break`, `continue`), and acyclic
intra-module helper calls, plus experimental pure-FREAK scalar and UTF-8 modules
under `freakc/runtime/experimental/`.
