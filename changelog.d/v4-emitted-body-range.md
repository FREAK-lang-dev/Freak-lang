category: perf
---
V4 LLVM lowering reuses the call pass's body traversal to skip repeated
generic template checks when every MIR body is eligible for emission.
