category: perf
---
V4 finds the generic substitution marker once per MIR callable query and
reuses its position to read both the source definition and the environment.
