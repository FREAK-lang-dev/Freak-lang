category: v35
---
On native Linux, V3.5 `freak build --parallel-probes` lets the runtime cache query Clang's version, resource directory and target concurrently. Use it with drivers that support simultaneous queries. Sequential queries remain the default.
