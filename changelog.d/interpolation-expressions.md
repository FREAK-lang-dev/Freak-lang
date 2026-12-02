category: language
issues: 171, 280
compat: A `{...}` body that reads like an expression but doesn't parse is now an error instead of literal text; write `\{` and `\}` for literal braces. Object-like text such as `{a: 1}` stays literal.
---
String interpolation takes expressions, not just names: `"{n * 2}"`,
`"{xs[0]}"`, `"{process::args_count() > 0}"`. Parse errors inside a brace
point at the exact column in the string; type errors point at the line. V3.5.
