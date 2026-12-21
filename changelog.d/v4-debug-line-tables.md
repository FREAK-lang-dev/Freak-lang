category: v4
---
V4 writes DWARF line tables on request: `freak build --v4 -g` (also `freak run --v4 -g`
and `--emit-llvm -g`) gives every task a subprogram and every instruction its source
file, line and column, imported modules and `std/` included, so `gdb`, `lldb` and
`addr2line` show FREAK lines and backtraces. On macOS the `.dSYM` is
written beside the program. Builds without `-g` are unchanged.
