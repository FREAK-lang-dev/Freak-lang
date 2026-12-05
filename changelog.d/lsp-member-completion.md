category: editors
---
`freak-lsp` now suggests typed fields and methods as you type after a dot on
a local, parameter, or string literal. Set `initializationOptions.languageVersion`
to `"v4"` to include preview completions such as `List.get` and named arguments.
Shipping V3.5 mode includes `word.trim`, `split` and `replace`, and scalar
`List.contains` and `join`. Partial member names narrow the suggestions.
