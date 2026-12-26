category: perf
perf: 4.3x on filling and dropping lists of short words with half the memory, 1.95x on boolean masks, 1.2x to 1.4x on short words and byte buffers ([benchmarks/v35/stack_push.md](https://github.com/FREAK-lang-dev/Freak-lang/blob/main/benchmarks/v35/stack_push.md)).
---
Short words, lists of numbers and booleans, and turning integers into words are
faster in V3.5. `List<bool>` now takes one byte per element instead of eight. The
short-word part is Linux x86-64 only.
