category: perf
---
V3.5 `freak build --selective-stdlib` can omit unreachable tasks from automatically loaded standard modules in an adjacent packaged installation after checking the whole program. Explicitly imported modules, updated bundles, custom runtimes, initialization, and native linking keep their existing behavior.
