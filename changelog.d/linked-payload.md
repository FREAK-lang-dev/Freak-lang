category: tooling
---
`freak build` and `freak init` work again when the install is reached through
a link, as Scoop (`current`) and some Homebrew setups do; 0.16.1 stopped with
"STDLIB API MISMATCH". On Windows, `freak build --v4` now finds the LLVM-MinGW
that WinGet or Scoop installed with FREAK.
