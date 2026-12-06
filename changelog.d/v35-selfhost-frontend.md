category: perf
---
Accelerated the V3.5 lexer, parser, type checker, and C emitter with borrowed byte-indexed scanning, binary-search source-map lookup, lazy AST label/span arrays, memoized expression typing, hash-indexed global tables, and linearized builtin/statement dispatch.
