category: v4
---
V4 builds programs that use `std::algorithm` and prints exactly what V3.5
prints for them. V4 now accepts V3.5's bare `extern task f(x: int) -> int`
runtime bridges, V3.5's `array_new`/`array_get`/... word-array handles in
every file, `word_builder::*` and `List.reserve(n)`. The borrow checker no
longer refuses a word declared, used and moved inside one loop when another
loop follows it.
