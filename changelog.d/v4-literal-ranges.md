category: v4
issues: 249
compat: A whole number that doesn't fit its type, such as `pilot t: tiny = 300`, and an index that is not `int` or `uint` are now compile errors. They used to fail when the program ran, or not build at all.
---
*V4* refuses numbers that can't fit while compiling: `300` for a `tiny`, `-1` for a `uint`, `9223372036854775808` for an `int`, and values worked out from constants. A list index has to be `int` or `uint`. A number compared with a `uint` counts as a `uint`, so `wide > 5` works above `int`'s range.
