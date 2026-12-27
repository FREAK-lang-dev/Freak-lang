category: perf
---
V4 reuses local name and initializer lookups when emitting closures in
the same task, avoiding repeated scans of unrelated statements and locals.
