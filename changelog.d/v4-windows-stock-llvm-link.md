category: v4
issues: 621
---
On Windows, `freak build --v4` hands Clang plain `C:/...` paths. With the stock LLVM and a separate MinGW installed, the linker could not open the `//?/C:/...` form.
