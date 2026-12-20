# V4 runtime against V3.5 runtime

Release checklist, tier 4 parity proof: "Runtime benchmarks: V4 output at
least as fast as V3 output". This report times the programs each compiler
produces, not the compilers (compile time is the [performance lab](perf_lab.md)).

**Result:** V4's output is as fast as or faster than V3.5's on six of nine
programs (calls, ints, nums, lists, shapes, table). It is slower on three
word-heavy programs: `words` 2.5x, `json` 4.2x and `word_append` 25x at
40,000 appends (quadratic). The causes are below. They sit in word ownership
and codegen drop handling, which this lane does not own, so the row stays
open.

## Setup

- One Linux x86_64 host: Intel Xeon @ 2.10GHz, 4 vCPU, Ubuntu Clang 18.1.3,
  measured on branch `claude/rv3-perf` at `7be75805`. Other lanes ran builds
  on the same host (load average 0.8 to 1.5). Every program and every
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
  which another lane's load disturbs less than wall time. Wall medians agree
  to within 2%. Every run has to print the program's `.expected` output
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
| calls | 0.230 (0.223-0.291) | 0.286 (0.264-0.292) | 0.251 (0.220-0.279) | 0.92x |
| ints | 0.524 (0.489-0.575) | 0.508 (0.464-0.543) | 0.569 (0.529-0.594) | 1.03x |
| nums | 0.518 (0.518-0.540) | 0.528 (0.526-0.530) | 0.512 (0.467-0.523) | 1.01x |
| lists | 0.168 (0.162-0.179) | 0.518 (0.471-0.587) | 0.513 (0.489-0.533) | 0.33x |
| shapes | 0.010 (0.009-0.015) | 0.372 (0.365-0.450) | 0.525 (0.524-0.541) | 0.03x |
| table | 0.320 (0.305-0.343) | 0.767 (0.748-1.079) | 0.757 (0.701-0.792) | 0.42x |
| words | 0.703 (0.684-0.755) | 0.281 (0.273-0.288) | 0.276 (0.270-0.299) | 2.54x |
| json | 1.776 (1.656-1.826) | 0.716 (0.701-0.813) | 0.426 (0.421-0.430) | 4.17x |
| word_append | 0.055 (0.048-0.056) | 0.003 (0.002-0.003) | 0.002 (0.002-0.003) | 25x |
| map_native (V4 only) | 0.346 (0.333-0.358) | - | - | - |

`ints`, `nums` and `calls` are within the run-to-run spread (V4 is 3% slower
on ints than V3.5's LLVM route and 8% faster than its C route). `word_append`
grows quadratically on V4: at 200,000 appends V4 takes 2.99 s wall and V3.5's
C route 0.006 s.

## Why V4 is faster

- **shapes:** V3.5 keeps each shape behind a runtime handle. Its loop calls
  `freak_v3_shape_init`, `freak_v3_shape_get`, `freak_v3_shape_retain` and
  `freak_v3_shape_release`. V4 lowers shapes to LLVM aggregates, so the
  optimizer keeps the fields in registers.
- **lists, table:** V3.5 indexes and pushes through `freak_v3_array_get_at`
  and `freak_v3_array_push`. V4 indexes its typed `List<T>` buffers inline
  (`getelementptr`, with a bounds check).
- V4's native `Map` (0.346 s) is as fast as the FREAK-level table on V4
  (0.320 s), and both are about twice as fast as V3.5's table.

## Fixed in this branch

- **Signed int `/` and `%`** went through `freak_v4_int_div` and
  `freak_v4_int_mod`, two out-of-line runtime calls. A constant divisor
  could not become a multiply and shift. V4 codegen now emits
  `freak_v4_int_div_inline` and `freak_v4_int_mod_inline`, internal
  `alwaysinline` wrappers like the existing add/sub/mul ones. A divisor of
  zero, and `INT64_MIN` divided by -1, branch to the original helper with the
  same operands, so the message and exit status are unchanged. Every other
  pair becomes one `sdiv` or `srem`. On `ints` (40M iterations, single
  observations before the full run) the binary went from 0.59 to 0.80 s down
  to 0.26 to 0.30 s, against 0.19 to 0.28 s for V3.5's C route. Pinned by
  `int_inline_codegen_smoke` (both wrapper bodies and the call sites).
- **Word runtime** (`freak_v4_word_runtime.c`):
  - concat stores its result's scalar count (the sum of its operands'
    counts), so bootstrap mode stops rescanning a growing word on every
    concat;
  - `word_from_int` writes its digits directly instead of calling
    `snprintf`, as V3.5's `word_from_int` does;
  - `contains` jumps between candidate starts with `memchr`.

  `words` went from 0.84 to 0.66-0.70 s. Before the count cache, a first
  draft of `words` that also did 200,000 appends took 35.6 s; those appends
  alone take 3.0 s now.

## Open gaps (owned by other lanes; listed, not changed here)

1. **`x = x + y` copies the whole word** (`word_append`, and `make_document`
   style builders in general). V4 codegen lowers the statement to
   `freak_v4_word_concat(x, y)` into a fresh allocation, then drops the old
   `x` (the `word.drop.replace` cleanup row). V3.5's `emit_llvm.fk`
   recognizes `name = name + suffix` and calls `freak_llvm_word_append_owned`,
   which grows the buffer in place when the word is not shared. Matching
   that needs codegen to fuse the concat with the replace drop of the same
   local. That is drop placement, so it belongs to the A4/drop lane. A
   runtime-only fix is not possible, because the old value stays live until
   its drop.
2. **Every word literal is a fresh heap copy.** Each time a `"pilot-"`
   expression runs, V4 calls `freak_v4_word_from_bytes`, which does malloc,
   UTF-8 validation and a registry insert, and later a drop, which does a
   registry remove and a free. V3.5 passes the static literal. In `words`
   (callgrind at 200,000 iterations), `freak_v4_word_from_bytes` and
   `freak_v4_word_drop` are 27% and 24% of instructions. A borrowed or
   static literal needs a change to the owned-word design (codegen and drop
   lane).
3. **Word registry and validation costs.** Each word operation looks up the
   ownership registry (`freak_llvm_word_owned_size`, 12% of `json`) and
   checks the scalar count. Allocator traffic is about 35% of `json`.
4. **Compiler word-array push copies the word.**
   `freak_v4_compiler_array_push_checked` and `set_checked` clone the bytes
   (`v4_array_clone`, 8% of `json`), while `get` already shares.
   Sharing on push measured only 10% on `json`, and
   `tests/v4_compiler_array_runtime_probe.c` pins copy-on-push as the
   contract ("clone-before-replacement"), so this branch leaves it alone.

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
