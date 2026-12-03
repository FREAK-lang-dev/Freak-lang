category: perf
---
V3.5 no longer recopies the entire LLVM debug metadata section for every definition. Large LLVM builds spend less time generating that section, with the same debug information and source locations.
