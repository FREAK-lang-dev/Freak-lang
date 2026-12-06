category: v4
compat: In V4, a `{...}` body that reads like code is now an expression instead of literal text (`"{n * 2}"` prints 6), and an unclosed one before code is an error; write `\{` and `\}` for literal braces, as in V3.5.
---
V4 now takes V3.5's 0.16.1 additions: `{expr}` interpolation, `word.byte_at(i)`,
`word.code()`, `chr(code)`, `num.to_fixed(digits)`, `io::write` and
`io::write_err`, with V3.5's results. Using a word that V3.5
reserves (such as `back`, `done` or `eventually`) as a value or
binding name gets V3.5's "'x' is a FREAK keyword" error.
