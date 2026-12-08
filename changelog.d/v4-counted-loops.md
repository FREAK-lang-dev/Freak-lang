category: v4
---
V4 builds V3.5's counted loops: `for each i in a..b` (with `..=` and
`step`), `repeat N times with i` and C-style `for (pilot i = 0; i < n; i += 1)`.
They behave as in V3.5: bounds evaluate once, the index cannot be
reassigned, and a step that is not positive stops the program with
`range step must be positive`.
