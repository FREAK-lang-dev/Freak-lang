category: perf
---
V3.5 `freak build --selective-stdlib` experimentally omits unreachable tasks from implicitly loaded standard modules after full type checking in stock installations with the packaged payload beside the executable. Explicit `FREAK_HOME` overrides and updated std bundles keep full lowering. The install-layout check does not authenticate payload files.
