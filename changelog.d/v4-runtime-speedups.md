category: v4
perf: signed `int` `/` and `%` loops 2x to 3x faster at -O2 (the `ints` program, 40M iterations); the `words` program 0.84 s to 0.66-0.70 s; concat-heavy bootstrap code no longer rescans the growing word. Evidence: [benchmarks/v4/runtime_vs_v3.md](benchmarks/v4/runtime_vs_v3.md)
---
Programs built by V4 run faster on integer division and on words. `int` `/`
and `%` compile to a plain divide when the divisor is not 0 or -1 (a constant
divisor becomes a multiply and shift), with the same error and exit status
as before for division by zero and overflow. Joining words, `to_word` on an
`int` and `contains` are faster in the V4 runtime.
