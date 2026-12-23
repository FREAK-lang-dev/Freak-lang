# V4 runtime against V3.5 runtime

Release checklist, tier 4 parity proof: "Runtime benchmarks: V4 output at
least as fast as V3 output". This report times the programs each compiler
produces, not the compilers (compile time is the [performance lab](perf_lab.md)).

**Result:** V4's output is as fast as or faster than V3.5's on all nine
programs, against whichever V3.5 route is faster. `calls`, `ints` and `nums`
are level (within the run-to-run spread), and so is `word_append`, which takes
2 ms on both. The other five are faster: `words` 0.89x, `json` 0.73x, `table`
0.51x, `lists` 0.37x and `shapes` 0.06x.

## Setup

- One Linux x86_64 host: Intel Xeon @ 2.10GHz, 4 vCPU, Ubuntu Clang 18.1.3,
  measured on top of the V3.5 word-sharing change (`changelog.d/v35-word-sharing.md`)
  with nothing else running. Every program and every
  measurement is single-threaded.
- V4: `build_v4.py SRC -o BIN --bootstrap-root`, with the V4 compiler that
  `build_v4.bootstrap` builds (its C compiled at -O0). V3 programs are
  scripts, so they build in bootstrap root mode, as the parity gate builds
  them. Clang links the module at -O2.
- V3.5: `build/freak`, the 0.16.1-dev CLI built with the `ci.yml` "Build
  full CLI" steps (V3.5 compiler, then the CLI). `v35-llvm` is `freak build`
  (its default LLVM route). This CLI was linked without the LLVM IRBuilder,
  so it took the textual LLVM path; `tests/v3_irbuilder_differential.py`
  gates that the two paths behave the same. `v35-c` is `freak build --c`.
  Both routes use Clang -O2, as V4 does.
- Method: `benchmarks/v4/runtime_vs_v3.py`. For each binary there is one
  warmup run, then 15 rounds (`--samples 15`), and each round runs every route once,
  rotating which route goes first. Each run records wall time and the
  child's user+system CPU time (`os.wait4`). The table shows CPU medians,
  which other load disturbs less than wall time. Every run has to print the program's `.expected` output
  (recorded from V3.5) and exit 0. Raw samples, ranges, peak RSS and binary
  hashes are in the [JSON report](runtime_vs_v3.json).

## Programs

`benchmarks/v4/runtime_vs_v3/`. Each program reads `process::args_count()`,
so the optimizer cannot fold the trip count, and prints only integers:

| Program | Work |
|---|---|
| `calls` | naive `fib(38)` and `tak(28, 20, 10)` |
| `ints` | 100M iterations of int `*`, `+`, `/`, `%` and branches |
| `nums` | Mandelbrot escape loop over 1800x1800 points (num) |
| `words` | 2M fresh words: concat, `to_word`, `length`, `contains`, `substring`, `==` |
| `word_append` | `text = text + "ab"`, 40,000 times |
| `lists` | `List<bool>` sieve to 8M, `List<int>` push, indexed and for-each sums |
| `shapes` | 1,000 shapes in a `List`, 4,000 rounds of an impl method returning a new shape |
| `table` | open-addressing hash table over `List<int>`, 2M inserts, 6M probes |
| `json` | `json_parse` (std prelude) of a 400-row document, 240 times, then walks it |
| `v4_only/map_native` | the `table` workload on V4's native `Map<int, int>` (V3.5 has no `Map`) |

## Results

CPU seconds, median of 15, with the range in parentheses:

| Program | V4 | V3.5 LLVM | V3.5 C | V4 / best V3.5 |
|---|---:|---:|---:|---:|
| calls | 0.281 (0.234-0.304) | 0.313 (0.273-0.341) | 0.268 (0.232-0.280) | 1.05x |
| ints | 0.517 (0.486-0.603) | 0.535 (0.506-0.624) | 0.558 (0.513-0.614) | 0.97x |
| nums | 0.555 (0.527-0.605) | 0.553 (0.530-0.607) | 0.554 (0.527-0.628) | 1.00x |
| lists | 0.174 (0.156-0.185) | 0.469 (0.421-0.598) | 0.572 (0.428-0.622) | 0.37x |
| shapes | 0.013 (0.009-0.015) | 0.231 (0.200-0.355) | 0.428 (0.355-0.576) | 0.06x |
| table | 0.361 (0.296-0.422) | 0.713 (0.569-0.930) | 0.736 (0.555-0.887) | 0.51x |
| words | 0.263 (0.194-0.309) | 0.296 (0.235-0.362) | 0.330 (0.281-0.345) | 0.89x |
| json | 0.383 (0.312-0.560) | 0.915 (0.829-1.440) | 0.523 (0.379-0.667) | 0.73x |
| word_append | 0.002 (0.002-0.002) | 0.002 (0.002-0.002) | 0.002 (0.002-0.002) | 1.12x |
| map_native (V4 only) | 0.451 (0.353-0.676) | - | - | - |

An earlier run of the same programs, before that V3.5 change and on a
2.30GHz machine gave 0.71x on `words`, 0.84x on `json` and 0.98x to 1.06x on
the three level programs.

## Why V4 is faster

- **shapes:** V3.5 keeps each shape behind a runtime handle. Its loop calls
  `freak_v3_shape_init`, `freak_v3_shape_get`, `freak_v3_shape_retain` and
  `freak_v3_shape_release`. V4 lowers shapes to LLVM aggregates, so the
  optimizer keeps the fields in registers.
- **lists, table:** V3.5 indexes and pushes through `freak_v3_array_get_at`
  and `freak_v3_array_push`. V4 indexes its typed `List<T>` buffers inline
  (`getelementptr`, with a bounds check).
- V4's native `Map` (`map_native`) does the `table` workload somewhat slower
  than the FREAK-level table does on V4, with a wide spread. Both are faster
  than V3.5's table.
- **words, json, word_append:** these were 2.5x, 4.2x and 25x slower than V3.5
  on 2026-12-20. What closed the gap:
  - words shorter than 40 bytes live inside their ownership record, so they
    need no allocation of their own;
  - a string literal is a constant, and each single ASCII character is one
    shared word, so neither is copied when it is used;
  - `a = a + b`, also on a shape's field, grows the word in place when nothing
    else holds it (it used to copy the whole word each time, which made a loop
    of appends quadratic);
  - the word arrays std::json is built on share a pushed word instead of
    copying it, and keep integers as integers.
- **ints:** int `/` and `%` compile to one machine division behind an inline
  check. Zero and `INT64_MIN / -1` still reach the runtime helper, so messages
  and exit status are unchanged.

## Structural check (CI)

The programs are the `bench` corpus of `tests/v4_parity/run_parity.py`
(CI job "V4 parity with V3"): each one must build on V4 and print its
V3.5-recorded `.expected` output. The gate has no timing threshold.
`runtime_vs_v3.py --check` does the same on all three routes locally.

## Reproduce

```sh
# V3.5 CLI: the ci.yml "Build full CLI" steps, with the V3.5 compiler from
# src/compiler/v4/tools/v35_seed.py (build/v4_smoke/v35_seed/v3/freakc_v35)
python -B -u benchmarks/v4/runtime_vs_v3.py --freak build/freak \
    --samples 15 --json /tmp/runtime_vs_v3.json
python -B -u benchmarks/v4/runtime_vs_v3.py --freak build/freak --check
```
