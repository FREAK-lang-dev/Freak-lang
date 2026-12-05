category: v4
compat: In V4, `0x` / `0b` literals are now accepted instead of refused, and a `|` right after an operand is bitwise or; closures `|x|` and pipes `|>` are unchanged.
---
V4 compiles the bitwise operators `& | ^ ~ << >>`, their compound forms and
`0x` / `0b` literals natively, with V3.5's results (shift counts use their low
six bits; `|>` stays V4's loosest operator). `.to_num()`, `.to_int()`,
`.to_uint()` and `.to_tiny()` now convert between `int`, `uint`, `tiny` and
`num` in V4, trapping when a value does not fit.
