category: runtime
---
V3.5: an out-of-bounds array or `List` index now reports where it happened:
file, line and column, the source line with the access underlined, the array's
name, the index, the length and valid range, and the task, the same on the C
and LLVM backends at every `--opt` level. Successful accesses cost one extra
instruction and no allocations. Thanks to our primary human developer, whose
report about untraceable failures in programs with several arrays started it.
