category: perf
---
V4 incremental builds now collect LLVM references in first-use order without
scanning earlier names and index module ownership once for splitting and
cached object validation.
