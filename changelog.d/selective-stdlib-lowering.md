category: perf
---
V3.5 `freak build --selective-stdlib` can omit unreachable tasks from automatically loaded bundled standard modules after checking the whole program. Explicitly imported modules, updated bundles, initialization, and native linking keep their existing behavior.
