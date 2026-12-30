category: perf
---
V4 compares bytes directly in single-character searches when byte and
character offsets coincide. The Python bootstrap now accepts the existing
word.byte_at integer read used by the compiler.
