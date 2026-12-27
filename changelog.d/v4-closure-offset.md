category: perf
---
V4 finds closures by source offset faster in tasks with many sibling
closures. Nested, overlapping and unordered spans retain their original
lookup order.
