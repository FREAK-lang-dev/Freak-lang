category: v4
---
*V4* reports broken syntax where it is: a missing `}`, `)` or `]`, a missing right side, `xs[]`, `a ? b : c`, `i++` and `let x = 3` each get their own error and line. A missing final `}` no longer compiles. One mistake now gives one error, without the extra "say value has no supported display contract".
