category: tooling
---
When another build replaces `freak run`'s output before launch (for example
`freak run x.fk` and `freak run x.fk --c` at the same time), the refusal now names
the output file, explains that both backends share it, and shows the `-o` command
that keeps concurrent builds apart. The safety check itself is unchanged.
