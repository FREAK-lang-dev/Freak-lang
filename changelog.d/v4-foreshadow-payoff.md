category: v4
---
V4 now compiles `foreshadow pilot x = value` and `payoff x` /
`payoff { a, b }`. A foreshadowed binding works like any `pilot` binding, and
a payoff that names something no foreshadow set up is an error.
