category: perf
compat: Debuggers show no source lines inside FREAK's own C runtime when the packaged objects are used; build with `FREAK_RUNTIME_BUNDLE=off` to get them back. Your program's own lines are unaffected.
perf: First `freak build` of hello: 11.4 s to 0.15 s on Linux x64, 8.1 s to 0.5 s on macOS (later macOS builds 4.7 s to 0.35 s), measured on GitHub runners ([run 51129782544](https://github.com/FREAK-lang-dev/Freak-lang/actions/runs/51129782544)).
---
Release archives now ship FREAK's C runtime already compiled for Linux, macOS
and Windows (MinGW and MSVC Clang), so the first build of a program no longer
waits for Clang to compile the runtime. `std::tls` programs gain the most.
