category: v4
compat: V4 now refuses two uses it used to accept: writing through a `lend mut` after it was moved to another binding, and rewriting a value in a loop while a loan taken in the previous pass is still read. Take a new loan, or clone what you need out of the old one.
---
V4 can store a loan into a slot that already exists: `holder.0 = lend mut b`, `outer = inner`, a route reassigned to a case that holds a `lend`, array slots in a loop, and `mut` closures that store a loan of one captured value into another. The borrow checker keeps every owner such a slot may lend from frozen while the slot is used.
