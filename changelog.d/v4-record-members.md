category: perf
---
V4 walks LLVM record fields in order during layout and emission, avoiding
repeated scans of earlier fields in wide shapes and routes.
