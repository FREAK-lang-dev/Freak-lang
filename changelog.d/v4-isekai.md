category: v4
---
V4 now compiles `isekai { ... } bringing back { a, b }`: the block starts in a
fresh scope that cannot see the enclosing variables, and the names it brings
back become variables of the enclosing scope. Bringing back something the
block does not declare, or leaving the block with `give back`, `break` or
`continue`, is an error that says so.
