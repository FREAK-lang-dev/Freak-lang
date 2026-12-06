category: v4
---
V4 now builds more V3-shaped scripts: unannotated root pilots take their
initializer's type (`pilot b = a + 2`), root pilots may hold shapes, tuples
and fixed arrays of plain values, `fixed pilot` constants of any type can be
read, and `for each` walks fixed arrays. `say h.m()` with a by-value `self`
method and rewriting a word right after `w.length() + 1` are no longer
refused by Meiya.
