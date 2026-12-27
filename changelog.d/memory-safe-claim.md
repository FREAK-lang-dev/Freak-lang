category: v4
---
FREAK calls itself memory-safe again, and this time V4 checks it: code outside `trust me` blocks and outside C cannot use freed memory, free twice, read out of bounds or read a variable that has no value. The README says what backs this up. Builds with `--v3.5` do not get it.
