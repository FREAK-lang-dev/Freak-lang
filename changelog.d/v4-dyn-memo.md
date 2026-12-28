category: perf
---
V4 indexes ownership checks for types containing dyn boxes during LLVM
emission. Repeated checks reuse both positive and negative answers for
the current compilation.
