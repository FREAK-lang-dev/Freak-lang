category: v4
---
V4 now folds `size_of<T>()` and `align_of<T>()` in root `fixed pilot`
constants, array lengths and repeat counts when every supported target gives
the same answer, and refuses a target-dependent one (anything holding a raw
pointer) by name. Native V4 programs can also read integer and `true`/`false`
root constants, which used to stop at code generation.
