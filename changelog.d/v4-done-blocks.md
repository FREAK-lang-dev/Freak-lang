category: v4
---
V4 now closes blocks with `done`, as the bible promises: a `done` at the start
of a line closes the innermost block, and a block header written without `{`
(`task`, `if`, `else`, `repeat`, `for each`, `when`, ...) opens a block that a
`done` at the same indentation closes. A `done` after code on its line is an
error.
