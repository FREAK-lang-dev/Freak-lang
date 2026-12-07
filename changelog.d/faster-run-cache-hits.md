category: perf
perf: cache-hit `freak run` of a small program on Linux: 5.0 s -> 0.08 s ([measurements](https://github.com/FREAK-lang-dev/Freak-lang/pull/439#issuecomment-7475488763)).
---
`freak run` checks that a cached binary is still fresh much faster. Runtime and
std files are hashed in process instead of starting one `sha256sum` or
`certutil` per file, `PATH` is searched without a shell per entry, and what the
compiler, linker and runtime probes proved is kept between runs and re-checked
by file stamps (`FREAK_RUN_TOOL_FACTS=off` proves it every run instead).
