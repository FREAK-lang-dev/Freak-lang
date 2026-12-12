category: v35
---
On native Linux, V3.5 `freak build --no-clang-debug` uses Clang `-g0` for generated C and runtime sources. This reduces debugger and source-level stack trace detail. FREAK still emits its usual LLVM metadata and leaves debug data in supplied objects alone.
