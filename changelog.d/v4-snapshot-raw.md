category: perf
---
V4 reads raw HIR snapshot fields through the existing runtime reader without
first scanning the same separators in the compiler.
