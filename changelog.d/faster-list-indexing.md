category: perf
perf: Kekkai on LLVM -O3 (callgrind instructions): Argon2id (1 MiB, 1 pass) 218 M -> 104 M, ML-KEM-768 keygen + encaps + decaps 32.0 M -> 23.9 M; C backend alike ([measurements](https://github.com/FREAK-lang-dev/Freak-lang/pull/503#issuecomment-7673717519)).
---
V3.5 list indexing is cheaper. `xs[i]` and `xs[i] = v` (and `xs[i] += v`)
on a list binding, with an index and value built only from int/bool
literals, bindings, built-in operators and other such reads, no longer
take and drop a reference to the list around the access: one runtime
call instead of three, on both backends. Stores into `List<int>` and
`List<num>` (and `push`) also skip the element copy and drop.
