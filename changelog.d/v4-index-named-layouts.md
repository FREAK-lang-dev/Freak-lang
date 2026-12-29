category: perf
---
V4 finds named LLVM types through a record index and reuses their target
layouts by row, reducing repeated name scans in modules with many shapes.
