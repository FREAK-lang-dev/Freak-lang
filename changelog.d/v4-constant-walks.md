category: perf
---
V4 checks shared constant dependencies for cycles once per validation pass
when they are acyclic. Cyclic bindings keep their individual diagnostic paths.
