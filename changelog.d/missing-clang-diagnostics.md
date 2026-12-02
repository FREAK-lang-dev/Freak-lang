category: tooling
---
`freak run`, `freak build` and `freak doctor` now check Clang before building and say
the same thing about it: not found, `FREAK_CLANG` pointing nowhere, not runnable,
not reporting a Clang version, or too old, each with the install command for your
platform. `freak run` without Clang no longer fails with "process command: empty or
NUL-containing OS argument". FREAK still never installs Clang unless you run
`freak doctor --fix`.
