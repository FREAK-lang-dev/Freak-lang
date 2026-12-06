category: v4
---
`freak build --v4` and `freak run --v4` take V3's optimization profile flags (`--lto`, `--flto`,
`--lto=thin|full|off`, `+03`, `--size-sections`), and `freak build --v4 --target=TRIPLE` now links a
native program for that target when Clang has a sysroot for it (for example arm64 Linux from x86-64).
