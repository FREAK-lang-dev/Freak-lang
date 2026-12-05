category: v4
---
`freak build`, `freak run` and `freak check` take `--v4` to compile one file with the bundled V4
compiler, passing `-o`, `--opt=N`, `--target=TRIPLE` and `--emit-llvm` through; V4 errors now print
as `file:line:col` with the source line and carets. V4 keeps the strict root scope (bible 17.4):
a V3-style script with top-level statements gets a note pointing at `task main()` or `--bootstrap-root`.
