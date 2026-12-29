category: perf
---
V4 folds identical integer operands once per binary expression when the
first fold succeeds, reducing repeated work in chains of named constants.
