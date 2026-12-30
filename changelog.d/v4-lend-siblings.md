category: perf
---
V4 avoids repeated lifetime and recursion checks down nested shapes when
consecutive fields have the same type after generic substitution.
