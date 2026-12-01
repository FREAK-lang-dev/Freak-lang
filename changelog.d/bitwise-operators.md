category: language
compat: `|` between two expressions is now bitwise or; closures `|x|` and pipes `|>` are unchanged. `&&`, `||` and `!` still get the "spelled `and`/`or`/`not`" error.
---
Bitwise operators `& | ^ ~ << >>` and their compound forms `&= |= ^= <<= >>=`
work on `int`, with Rust's precedence, plus `0x`/`0b` integer literals with
`_` separators. V3.5 only; V4 follows in a later release.
