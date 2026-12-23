# V4 compile time against V3.5

Release checklist, tier 4 parity proof: "Performance lab: V4 within an agreed
factor of V3 -> C on compile time". This is the baseline of Operation
Overdrive II (December 2026): later compile-speed work is compared with these
numbers. (The speed of the programs themselves is the
[runtime report](runtime_vs_v3.md).)

**Result:**

- **Clean builds against V3.5 -> C:** V4 is faster on all 37 programs both
  finish (median ratio 0.32x, worst 0.86x), and builds the 38th, which V3.5
  does not. V4 also builds its own compiler
  (97,092 lines) faster: 92 s against 115 s.
- **After an edit:** in a 21-module, 14,542-line program, V4 rebuilds in
  2.6 s. V3.5 takes 10.2 s on its default LLVM route and 17.6 s through C.
- **Where V4 is still slower:** a clean build of that large program takes
  14.5 s, against 10.2 s on V3.5's LLVM route. V4's compiler without
  Clang is slower than V3.5's on nearly every case (last two columns below).

## Setup

- One Linux x86_64 host: Intel Xeon Processor @ 2.10GHz, 4 vCPU, Ubuntu Clang
  18.1.3, at `be66796e`, load average 1.0 to 1.2 (the benchmark itself).
- Clean-build routes, each from a `.fk` file to a native binary:
  - **V4**: `build_v4.py SRC -o BIN --compiler V4` (`--bootstrap-root` for
    the parity corpus and the json program, as the parity gate builds them).
    V4 emits an LLVM module, Clang links it at -O2 with the hash-cached
    runtime objects. The compiler is V3.5's C for the V4 crates compiled at
    -O1, the level `freak bootstrap-v4` builds the release engine with.
  - **V3.5 -> C**: `freak build SRC --c -o BIN` with the 0.16.1-dev CLI,
    which leaves unused std modules out by default.
  - **Front ends only** (no Clang, no Python): the V4 compiler binary run to
    its LLVM module against `freak transpile SRC --c`.
- Method: `perf_lab.py`, the pinned method of the
  [superlinear checkpoint](compiler_superlinear_speed.md): medians of three
  ordinary runs, rotating which route goes first, no timing thresholds. One
  untimed build per route fills the runtime caches. The tables show the CPU
  time of the whole process tree. Raw samples are in the
  [JSON report](perf_lab.json).

## Corpus

- **parity** (30 cases): the "V4 parity with V3" corpus
  (`tests/v4_parity`): every `tests/suite` program V3.5 accepts and the six V3
  golden programs. The `bench` corpus is left out (it is the runtime
  report's).
- **shapes** (7 cases): `v4_scale_bench.py` generators. Sibling loops at 16,
  64, 128 and 256 loops (the #161 shape), and the `tasks`, `long` and `calls`
  shapes at size 800.
- **real** (1 case): `benchmarks/v4/runtime_vs_v3/json.fk`, std::json through
  the std prelude (43 lines of its own, about 1,000 after the join).
- **large** (1 case, one sample): the V4 compiler itself, the 22 crates plus
  `tools/build_llvm.fk`, flattened to 97,092 lines. V4 builds it in
  bootstrap mode; V3.5 builds it with the V4 host profile and then Clang -O2
  (the CLI has no flag for that profile, so this row drives `freakc_v35`
  directly).

## Clean builds

CPU seconds, median of three. "Front" columns are the compilers alone.

| Case | Lines | V4 | V3.5 -> C | V4 / V3.5 | V4 front | V3.5 front |
|---|---:|---:|---:|---:|---:|---:|
| `suite/01_hello` | 4 | 0.26 | 0.87 | 0.29x | 0.004 | 0.003 |
| `suite/02_arithmetic` | 12 | 0.28 | 0.91 | 0.30x | 0.008 | 0.003 |
| `suite/03_string_interp` | 9 | 0.27 | 0.93 | 0.30x | 0.006 | 0.004 |
| `suite/04_control_flow` | 30 | 0.27 | 0.90 | 0.30x | 0.006 | 0.003 |
| `suite/05_loops` | 23 | 0.29 | 0.92 | 0.31x | 0.007 | 0.003 |
| `suite/06_functions` | 27 | 0.30 | 0.91 | 0.33x | 0.009 | 0.004 |
| `suite/07_math_stdlib` | 10 | 0.32 | 0.95 | 0.34x | 0.028 | 0.005 |
| `suite/08_string_stdlib` | 12 | 0.53 | 0.99 | 0.53x | 0.143 | 0.007 |
| `suite/09_variables` | 22 | 0.25 | 0.80 | 0.32x | 0.007 | 0.003 |
| `suite/10_word_ops` | 18 | 0.24 | 0.77 | 0.32x | 0.007 | 0.003 |
| `suite/11_secure_random` | 38 | 0.30 | 0.83 | 0.36x | 0.037 | 0.004 |
| `suite/12_crypto` | 84 | 0.32 | 0.87 | 0.37x | 0.050 | 0.005 |
| `suite/13_tls` | 521 | 0.66 | 1.95 | 0.34x | 0.249 | 0.013 |
| `suite/test_arithmetic` | 31 | 0.25 | 0.78 | 0.32x | 0.007 | 0.003 |
| `suite/test_boolean` | 39 | 0.24 | 0.79 | 0.30x | 0.006 | 0.003 |
| `suite/test_comparison` | 36 | 0.24 | 0.77 | 0.31x | 0.005 | 0.003 |
| `suite/test_eventually` | 12 | 0.24 | 0.78 | 0.31x | 0.003 | 0.003 |
| `suite/test_hello` | 8 | 0.23 | 0.79 | 0.29x | 0.003 | 0.002 |
| `suite/test_if_else` | 30 | 0.23 | 0.77 | 0.30x | 0.005 | 0.003 |
| `suite/test_impl` | 21 | 0.23 | 0.78 | 0.30x | 0.009 | 0.003 |
| `suite/test_loops` | 22 | 0.24 | 0.77 | 0.31x | 0.006 | 0.003 |
| `suite/test_shapes` | 23 | 0.24 | 0.77 | 0.31x | 0.006 | 0.003 |
| `suite/test_strings` | 13 | 0.27 | 0.82 | 0.33x | 0.006 | 0.003 |
| `suite/test_variables` | 18 | 0.26 | 0.85 | 0.31x | 0.006 | 0.003 |
| `golden/01_core` | 9 | 0.25 | 0.79 | 0.31x | 0.005 | 0.003 |
| `golden/02_control_tasks` | 27 | 0.26 | 0.81 | 0.32x | 0.008 | 0.004 |
| `golden/03_shapes_methods` | 17 | 0.27 | 0.82 | 0.32x | 0.009 | 0.004 |
| `golden/04_words_stdlib` | 10 | 0.51 | 0.94 | 0.55x | 0.155 | 0.007 |
| `golden/05_interpolation` | 17 | 0.25 | 0.80 | 0.31x | 0.008 | 0.003 |
| `golden/06_shape_interpolation` | 16 | 0.24 | 0.79 | 0.30x | 0.008 | 0.003 |
| `shapes/loops16` | 119 | 0.28 | 0.82 | 0.34x | 0.029 | 0.003 |
| `shapes/loops64` | 455 | 0.43 | 0.97 | 0.45x | 0.119 | 0.006 |
| `shapes/loops128` | 903 | 0.72 | 1.26 | 0.57x | 0.277 | 0.009 |
| `shapes/loops256` | 1,799 | 1.55 | 2.05 | 0.75x | 0.730 | 0.016 |
| `shapes/tasks800` | 5,603 | 2.50 | 2.92 | 0.86x | 0.924 | 0.043 |
| `shapes/long800` | 4,131 | 2.37 | over 120 (stopped) | - | 0.653 | 0.038 |
| `shapes/calls800` | 3,227 | 4.57 | 5.33 | 0.86x | 1.606 | 0.059 |
| `real/json` | 43 | 1.04 | 1.27 | 0.82x | 0.387 | 0.013 |

`long800` has no ratio: V3.5's build was stopped by its own 120 s Clang
deadline in all three samples. V3.5 compiles its C with `-g`, and Clang 18's
debug-value work on that program's long straight-line tasks does not finish
now that the std tasks are left out of the file. `freak build --c
--full-stdlib` still builds it, in 4.3 s (one sample).

| V4 / V3.5 -> C | Cases | Median | Worst | Best |
|---|---:|---:|---:|---:|
| parity | 30 | 0.31x | 0.55x | 0.29x |
| shapes | 6 | 0.66x | 0.86x | 0.34x |
| real | 1 | 0.82x | 0.82x | 0.82x |
| **all** | 37 | 0.32x | 0.86x | 0.29x |

The V4 compiler itself, one sample: V4 92.4 s (1.9 GB peak), V3.5 -> C
114.9 s, of which 1.5 s is V3.5 and the rest Clang -O2.

## After an edit

`edit_lab.py` times whole build commands around an edit, from the start of
the command to a finished native program, in the foreground and with no
daemon. Every edit writes a constant no earlier build saw, and every program
built is run and its output compared with the value computed in Python, so a
stale object fails the lab. V3.5 has no source modules, so it builds the same
tasks as one file. Wall seconds; percentiles are nearest-rank, so with 20
samples p99 is the slowest one. Raw samples: [JSON report](edit_lab.json).

6 modules, 640 lines:

| Build | Samples | p50 | p95 | p99 | CPU p50 |
|---|---:|---:|---:|---:|---:|
| V4, clean build | 5 | 0.86 | 0.92 | 0.92 | 0.83 |
| V4 `--incremental`, empty cache | 5 | 0.83 | 0.91 | 0.91 | 1.12 |
| V4 `--incremental`, nothing edited | 20 | 0.41 | 0.45 | 0.47 | 0.37 |
| V4 `--incremental`, one module edited | 20 | 0.57 | 0.61 | 0.62 | 0.56 |
| V4 `--incremental`, a module four others reach edited | 20 | 0.84 | 0.94 | 0.98 | 1.12 |
| V3.5 `--c`, after the edit | 5 | 1.66 | 1.72 | 1.72 | 1.63 |
| V3.5 LLVM (its default), after the edit | 5 | 1.42 | 1.47 | 1.47 | 1.36 |

21 modules, 14,542 lines:

| Build | Samples | p50 | p95 | p99 | CPU p50 |
|---|---:|---:|---:|---:|---:|
| V4, clean build | 5 | 14.46 | 16.53 | 16.53 | 14.57 |
| V4 `--incremental`, empty cache | 5 | 10.08 | 11.10 | 11.10 | 15.51 |
| V4 `--incremental`, nothing edited | 20 | 2.00 | 2.36 | 2.50 | 1.96 |
| V4 `--incremental`, one module edited | 20 | 2.60 | 3.09 | 3.18 | 2.66 |
| V4 `--incremental`, a module four others reach edited | 20 | 4.16 | 4.75 | 4.77 | 5.35 |
| V3.5 `--c`, after the edit | 5 | 17.62 | 20.21 | 20.21 | 17.57 |
| V3.5 LLVM (its default), after the edit | 5 | 10.23 | 11.12 | 11.12 | 10.30 |

With nothing edited, the large program still takes 2.0 s: the compiler reads,
lexes, resolves and type checks the whole program on every build.

## What to improve next

- Code generation is the largest stage of a V4 compile (about half on the
  large program), then Clang -O2 on the module.
- `--incremental` is an option of `build_v4.py`; `freak build --v4` does not
  pass it yet.
- Rebuilds pay for reading and type checking every module.

## Before Overdrive II

On 2026-12-20 (`ca680822`), with the release engine's C compiled at -O0, the
same lab gave a median of 0.22x and a worst case of 2.30x (`calls800`), and
the V4 compiler could not build itself inside the 900 s limit. Those ratios
are against a V3.5 that still compiled all of std into every program; its
fixed cost was 2 to 3 s then and is under 1 s now. That report is in this
file's history.

## Limits

One host and three samples per clean case. The parity programs are small, so
their ratios mostly compare the two fixed costs. The shapes and the edited
program are generated and do not use std. Seconds change with the host: an
earlier run on a 2.30GHz machine built the large program in 9.6 s and rebuilt
it in 1.7 s. Compare ratios, or measure both sides on one machine.

## Reproduce

```sh
# build/freak: the V3.5 CLI from the ci.yml "Build full CLI" steps.
python -B -u benchmarks/v4/perf_lab.py --freak build/freak --frontend --large \
    --json benchmarks/v4/perf_lab.json
python -B -u benchmarks/v4/edit_lab.py --freak build/freak \
    --json benchmarks/v4/edit_lab.json
```
