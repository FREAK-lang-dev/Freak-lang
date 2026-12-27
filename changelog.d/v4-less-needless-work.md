category: v4
perf: 21 to 39% fewer instructions per program, measured in [benchmarks/v4/needless_work.md](../benchmarks/v4/needless_work.md)
---
The V4 compiler does 21 to 39% less work for the same output: it checks a
finished program once, reads source by byte, and looks names, types and
layouts up in hash tables instead of lists.
