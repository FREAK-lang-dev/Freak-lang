category: v4
issues: 324
compat: V4 now refuses a loan that is used after the block that declared the lent value has ended. Declare the value outside that block, or clone what you need out of it.
---
V4's borrow checker now refuses a `lend` that outlives the block of the value it points to, and no longer loses track of a loan or a move when an inner binding reuses the same name. It also refuses to replace a value that the previous pass of a loop still lends, and to write through a `lend mut` that moved. Such programs compiled before and could read dead or freed memory, or stop with a word panic.
