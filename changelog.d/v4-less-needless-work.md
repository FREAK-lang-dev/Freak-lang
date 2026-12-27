category: v4
perf: 19 to 38% fewer instructions per program, measured in [benchmarks/v4/needless_work.md](../benchmarks/v4/needless_work.md)
---
The V4 compiler does 19 to 38% less work for the same output: it checks a
finished program once, reads source by byte, and looks names, types and
layouts up in hash tables instead of lists.
