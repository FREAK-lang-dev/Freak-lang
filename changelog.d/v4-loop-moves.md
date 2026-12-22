category: v4
compat: V4 now refuses a loop that would move the same shape, handle, `dyn` value or field again on its next pass. Clone or lend it, or store a new value before the pass ends.
---
V4's borrow checker now catches a value moved again by the next pass of a loop. Such programs compiled before and used an emptied value. `x = f(x)` in a loop stays valid, and a task stored in a variable can be called any number of times.
