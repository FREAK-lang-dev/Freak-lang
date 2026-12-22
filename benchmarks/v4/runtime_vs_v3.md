# V4 runtime against V3.5 runtime

Release checklist, tier 4 parity proof: "Runtime benchmarks: V4 output at
least as fast as V3 output". This report times the programs each compiler
produces, not the compilers (compile time is the [performance lab](perf_lab.md)).

**Result:** V4's output is as fast as or faster than V3.5's on all nine
programs, against whichever V3.5 route is faster. `calls`, `ints` and `nums`
are level (within the run-to-run spread), and so is `word_append`, which takes
2 ms on both. The other five are faster: `words` 0.89x, `json` 0.83x, `table`
0.45x, `lists` 0.36x and `shapes` 0.03x.

## Setup

- One Linux x86_64 host: Intel Xeon @ 2.10GHz, 4 vCPU, Ubuntu Clang 18.1.3,
  measured at `be66796e` with nothing else running. Every program and every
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
  warmup run, then three rounds, and each round runs every route once,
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

CPU seconds, median of three, with the range in parentheses:

| Program | V4 | V3.5 LLVM | V3.5 C | V4 / best V3.5 |
|---|---:|---:|---:|---:|
| calls | 0.322 (0.288-0.332) | 0.380 (0.332-0.389) | 0.313 (0.291-0.316) | 1.03x |
| ints | 0.605 (0.561-0.654) | 0.643 (0.639-0.750) | 0.709 (0.606-0.746) | 0.94x |
| nums | 0.654 (0.652-0.663) | 0.705 (0.660-0.746) | 0.684 (0.649-0.713) | 0.96x |
| lists | 0.186 (0.185-0.187) | 0.519 (0.454-0.754) | 0.663 (0.607-0.839) | 0.36x |
| shapes | 0.015 (0.011-0.017) | 0.610 (0.598-0.743) | 1.098 (0.904-1.295) | 0.03x |
| table | 0.299 (0.244-0.310) | 0.668 (0.609-0.830) | 0.748 (0.729-0.801) | 0.45x |
| words | 0.339 (0.335-0.347) | 0.562 (0.560-0.577) | 0.379 (0.329-0.417) | 0.89x |
| json | 0.429 (0.415-0.433) | 0.867 (0.826-0.918) | 0.515 (0.471-0.539) | 0.83x |
| word_append | 0.002 (0.002-0.002) | 0.003 (0.002-0.003) | 0.002 (0.002-0.002) | 1.14x |
| map_native (V4 only) | 0.255 (0.254-0.356) | - | - | - |

An earlier run of the same programs on a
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
- V4's native `Map` (`map_native`) is about as fast as the FREAK-level table on
  V4, and both are more than twice as fast as V3.5's table.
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
    --json /tmp/runtime_vs_v3.json
python -B -u benchmarks/v4/runtime_vs_v3.py --freak build/freak --check
```
