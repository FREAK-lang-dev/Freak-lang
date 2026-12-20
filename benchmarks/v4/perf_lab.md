# V4 compile time against V3.5 -> C

Release checklist, tier 4 parity proof: "Performance lab: V4 within an agreed
factor of V3 -> C on compile time". This report measures how long each
compiler takes to turn a source file into a native program. It does not pick
the factor: that is a maintainer decision. [Candidate factors](#candidate-factors)
lists three and which programs each one passes or fails. (The speed of the
programs themselves is the [runtime report](runtime_vs_v3.md).)

**Result:** on the parity corpus (30 small programs) V4 builds a program in
about a fifth of V3.5 -> C's time (median ratio 0.21x, worst 0.83x). V3.5
pays a fixed 2 to 3 s for Clang -O2 on its C; V4's floor is about 0.45 s.
V4's front end grows faster with program size, though, so on the generated
shapes of 1,800 lines and more, and on the std::json program, V4 is slower:
1.24x to 2.30x with the V4 engine as it ships (its C compiled at -O0), and at
most 1.00x with the same engine compiled at -O2. Over all 38 cases the median
ratio is 0.22x and the worst is 2.30x (`calls800`). On the largest real
program, the V4 compiler itself (95,958 lines), V3.5 -> C takes 73 s and V4
at least 13x that.

## Setup

- One Linux x86_64 host: Intel Xeon @ 2.10GHz, 4 vCPU, Ubuntu Clang 18.1.3,
  measured on branch `claude/rv3-perf` at `ca680822`. Other lanes ran builds
  on the same host (load average 1.0 to 1.9). Every build is timed as a
  process tree, so Clang's work is counted on both sides.
- Routes, each from a `.fk` file to a native binary:
  - **V4**: `build_v4.py SRC -o BIN --compiler V4` (`--bootstrap-root` for
    the parity corpus and the json program, as the parity gate builds them).
    V4 emits an LLVM module, Clang links it at -O2 with the hash-cached
    runtime objects. The compiler is the one `build_v4.bootstrap` builds:
    V3.5's C for the V4 crates compiled at -O0, as `freak bootstrap-v4`
    builds the release engine.
  - **V4, -O2 engine**: the same route with a V4 compiler whose C was
    compiled at -O2 (`build_v4.bootstrap(clang, 2)`). This shows what an -O2
    engine build would buy; it is not what ships.
  - **V3.5 -> C**: `freak build SRC --c -o BIN` with the 0.16.1-dev CLI built
    with the `ci.yml` "Build full CLI" steps. V3.5 emits C, Clang compiles and
    links it at -O2 against the CLI's runtime cache.
  - **Front ends only** (no Clang, no Python): the V4 compiler binary run to
    its LLVM module, as `build_v4.emit_module` does, against
    `freak transpile SRC --c` (V3.5 to C).
- Method: `benchmarks/v4/perf_lab.py`, the pinned method of the
  [superlinear checkpoint](compiler_superlinear_speed.md): per-metric medians
  of ordinary runs on one host, no timing thresholds. One untimed build per
  route fills the runtime caches. Then every case is built three times by
  every route; each round rotates which route goes first. Each build records
  wall time and the user+system CPU time of its process tree (`os.wait4`).
  The tables show CPU medians; per-case wall ratios agree to within 0.09.
  A case counts only when every route builds it in every sample, and all 38
  did. Raw samples, peak RSS and compiler hashes are in the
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
  `tools/build_llvm.fk`, flattened to 95,958 lines. V4 builds it in
  bootstrap mode; V3.5 builds it with the V4 host profile and then Clang -O2
  (the CLI has no flag for that profile, so this row drives `freakc_v35`
  directly).

## Results

CPU seconds, median of three. "front" columns are the compilers alone.

| Case | Lines | V4 | V4 -O2 engine | V3.5 -> C | V4 / V3.5 | -O2 engine / V3.5 | V4 front | V3.5 front |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `suite/01_hello` | 4 | 0.46 | 0.42 | 2.32 | 0.20x | 0.18x | 0.007 | 0.031 |
| `suite/02_arithmetic` | 12 | 0.48 | 0.45 | 2.34 | 0.20x | 0.19x | 0.027 | 0.036 |
| `suite/03_string_interp` | 9 | 0.47 | 0.44 | 2.24 | 0.21x | 0.20x | 0.022 | 0.032 |
| `suite/04_control_flow` | 30 | 0.45 | 0.43 | 2.13 | 0.21x | 0.20x | 0.022 | 0.031 |
| `suite/05_loops` | 23 | 0.46 | 0.43 | 2.20 | 0.21x | 0.20x | 0.031 | 0.030 |
| `suite/06_functions` | 27 | 0.44 | 0.45 | 2.16 | 0.20x | 0.21x | 0.050 | 0.029 |
| `suite/07_math_stdlib` | 10 | 0.62 | 0.49 | 2.15 | 0.29x | 0.23x | 0.206 | 0.032 |
| `suite/08_string_stdlib` | 12 | 1.42 | 0.78 | 2.09 | 0.68x | 0.37x | 0.954 | 0.030 |
| `suite/09_variables` | 22 | 0.43 | 0.42 | 2.00 | 0.21x | 0.21x | 0.029 | 0.032 |
| `suite/10_word_ops` | 18 | 0.46 | 0.44 | 2.16 | 0.21x | 0.20x | 0.032 | 0.030 |
| `suite/11_secure_random` | 38 | 0.69 | 0.52 | 2.24 | 0.31x | 0.23x | 0.248 | 0.032 |
| `suite/12_crypto` | 84 | 0.90 | 0.58 | 2.11 | 0.43x | 0.28x | 0.454 | 0.031 |
| `suite/13_tls` | 521 | 2.83 | 1.32 | 3.40 | 0.83x | 0.39x | 2.298 | 0.041 |
| `suite/test_arithmetic` | 31 | 0.47 | 0.45 | 2.14 | 0.22x | 0.21x | 0.043 | 0.034 |
| `suite/test_boolean` | 39 | 0.46 | 0.46 | 2.23 | 0.20x | 0.20x | 0.019 | 0.033 |
| `suite/test_comparison` | 36 | 0.46 | 0.47 | 2.34 | 0.20x | 0.20x | 0.021 | 0.033 |
| `suite/test_eventually` | 12 | 0.45 | 0.43 | 2.33 | 0.19x | 0.18x | 0.006 | 0.035 |
| `suite/test_hello` | 8 | 0.46 | 0.55 | 2.48 | 0.19x | 0.22x | 0.007 | 0.044 |
| `suite/test_if_else` | 30 | 0.51 | 0.50 | 2.52 | 0.20x | 0.20x | 0.022 | 0.035 |
| `suite/test_impl` | 21 | 0.53 | 0.49 | 2.30 | 0.23x | 0.21x | 0.044 | 0.042 |
| `suite/test_loops` | 22 | 0.51 | 0.47 | 2.34 | 0.22x | 0.20x | 0.025 | 0.031 |
| `suite/test_shapes` | 23 | 0.49 | 0.47 | 2.33 | 0.21x | 0.20x | 0.035 | 0.035 |
| `suite/test_strings` | 13 | 0.47 | 0.46 | 2.31 | 0.20x | 0.20x | 0.021 | 0.031 |
| `suite/test_variables` | 18 | 0.46 | 0.43 | 2.21 | 0.21x | 0.20x | 0.025 | 0.034 |
| `golden/01_core` | 9 | 0.46 | 0.53 | 2.64 | 0.17x | 0.20x | 0.023 | 0.033 |
| `golden/02_control_tasks` | 27 | 0.53 | 0.50 | 2.80 | 0.19x | 0.18x | 0.045 | 0.032 |
| `golden/03_shapes_methods` | 17 | 0.59 | 0.57 | 2.60 | 0.23x | 0.22x | 0.047 | 0.035 |
| `golden/04_words_stdlib` | 10 | 1.82 | 1.06 | 2.95 | 0.62x | 0.36x | 1.386 | 0.042 |
| `golden/05_interpolation` | 17 | 0.60 | 0.56 | 2.60 | 0.23x | 0.21x | 0.040 | 0.031 |
| `golden/06_shape_interpolation` | 16 | 0.56 | 0.55 | 2.64 | 0.21x | 0.21x | 0.051 | 0.046 |
| `shapes/loops16` | 119 | 0.72 | 0.56 | 2.63 | 0.27x | 0.21x | 0.196 | 0.036 |
| `shapes/loops64` | 455 | 1.49 | 0.95 | 2.72 | 0.55x | 0.35x | 0.832 | 0.034 |
| `shapes/loops128` | 903 | 2.65 | 1.34 | 3.04 | 0.87x | 0.44x | 1.925 | 0.045 |
| `shapes/loops256` | 1,799 | 5.81 | 2.51 | 4.47 | 1.30x | 0.56x | 4.938 | 0.059 |
| `shapes/tasks800` | 5,603 | 10.81 | 4.78 | 5.42 | 1.99x | 0.88x | 8.963 | 0.083 |
| `shapes/long800` | 4,131 | 6.24 | 3.12 | 3.32 | 1.88x | 0.94x | 4.696 | 0.071 |
| `shapes/calls800` | 3,227 | 17.93 | 7.77 | 7.80 | 2.30x | 1.00x | 14.926 | 0.101 |
| `real/json` | 43 | 3.07 | 1.57 | 2.47 | 1.24x | 0.64x | 2.298 | 0.041 |

Ratios over the corpus (the large row is reported separately and is not in
these numbers):

| Route | Cases | Median | Worst | Best |
|---|---:|---:|---:|---:|
| V4 / V3.5 -> C, parity | 30 | 0.21x | 0.83x (`13_tls`) | 0.17x |
| V4 / V3.5 -> C, shapes | 7 | 1.30x | 2.30x (`calls800`) | 0.27x |
| V4 / V3.5 -> C, real | 1 | 1.24x | 1.24x | 1.24x |
| **V4 / V3.5 -> C, all** | **38** | **0.22x** | **2.30x** (`calls800`) | **0.17x** |
| -O2 engine / V3.5 -> C, all | 38 | 0.21x | 1.00x (`calls800`) | 0.18x |
| V4 front / V3.5 front, all | 38 | 1.18x | 147x (`calls800`) | 0.15x |

## The largest program: the V4 compiler

One sample on the same host (load average 1.0 to 2.3; the RAILGUN gate ran
beside part of the V4 routes):

| Route | CPU s | Result |
|---|---:|---|
| V3.5 -> C | 72.6 | built: 1.4 s V3.5 to C, 71.7 s Clang -O2 (wall) |
| V4 (shipping -O0 engine) | over 906 | stopped by `build_v4.py`'s 900 s limit on the V4 front end |
| V4 (-O2 engine) | over 911 | stopped by the same limit |
| V4 -O2 engine, front end alone, no limit | 946.7 | module written, 0 diagnostics at every stage, 1.7 GB peak |

So on the one large real program V4 takes at least 13x V3.5 -> C's time
with an -O2 engine (946.7 s for the front end alone, before Clang links a 33
MB module), and more with the shipping -O0 engine, which did not finish its
front end in 900 s. For scale: CI's "V4 self-host" job (nightly run of
2026-12-19 on `main` at `39db7a0f`, a GitHub-hosted runner) reports the -O2
front end on that day's compiler sources (4,822,385 flattened bytes, against
4,835,456 here) as `stage 0 compile: elapsed=335.8s`. That runner is faster
than this host; V3.5 -> C was not timed there.

The large row is not in the corpus ratios above: it is one sample, and its
V4 routes did not finish.

## Reading the numbers

- **V3.5's floor is Clang.** `freak transpile --c` takes 0.03 to 0.10 s on
  every case, but `freak build --c` takes 2.0 to 3.0 s on every program
  under 100 lines, hello world included. The rest is Clang -O2 on the
  emitted C and the link. V4's floor is about
  0.45 s: Python `build_v4.py` and the link against cached runtime objects;
  its front end takes under 0.06 s on most parity programs.
- **V4's front end grows faster.** On the shapes, V4's front end takes
  0.2 s at 119 lines and 9.0 s at 5,603 lines (`tasks800`), against 0.04
  and 0.08 s for V3.5's. Sibling loops grow 2.3x to 2.6x per doubling from
  64 to 256 loops (the residual row of tier 1, see
  [sibling_loop_residual.md](sibling_loop_residual.md)). Programs that pull
  in std modules (`07_math_stdlib`, `08_string_stdlib`, `11_secure_random`,
  `12_crypto`, `13_tls`, `04_words_stdlib`, json) also cost V4 0.2 to 2.3 s
  of front-end time at 10 to 521 lines of their own. So the ratio rises with
  program size: below about 1,000 lines V3.5's Clang floor dominates, above
  it V4's front end does.
- **The engine's own optimization level halves V4's time.** The -O2 engine
  takes 43% to 64% of the -O0 engine's time on every case over 1 s. With it,
  V4 is no slower than V3.5 -> C on every corpus case (worst 0.996x).
- `13_tls` took 19.2 s (V4) and 17.1 s (V3.5) in its first sample and
  under 3.5 s in the other two, on both routes; the median of three is the
  warm time.

## Candidate factors

The checklist row says "V4 within an agreed factor of V3 -> C on compile
time". Each candidate below is a bound on the per-case CPU ratio V4 / V3.5 ->
C, for the engine as it ships (-O0) and for an -O2 engine.

| Factor | Shipping engine (-O0) | -O2 engine |
|---|---|---|
| 1.0x (no slower) | fails 5 of 38: `loops256` 1.30x, `tasks800` 1.99x, `long800` 1.88x, `calls800` 2.30x, json 1.24x | passes 38 of 38 (worst `calls800` 0.996x, within noise of the bound) |
| 1.5x | fails 3 of 38: `tasks800`, `long800`, `calls800` | passes 38 of 38 |
| 2.5x | passes 38 of 38 (worst `calls800` 2.30x) | passes 38 of 38 |

What each would mean:

- **1.0x** is "V4 is never slower to build". It needs the -O2 engine (a
  release build change) or a faster front end, and it sits on the edge at
  `calls800`, so the margin is noise.
- **1.5x** holds for every program up to about 1,800 lines with the shipping
  engine and fails the 3,000 to 5,600 line shapes, where V4's front end
  dominates. With the -O2 engine it holds on the whole corpus with room to
  spare.
- **2.5x** holds today for every corpus case with the shipping engine, but
  the ratio still grows with size.

None of the three holds for the V4 compiler itself (95,958 lines): it needs
at least 13x with an -O2 engine. A per-case factor that includes it is out of
reach until V4's front end scales better; a factor stated for programs up to
a given size (for example the 5,600-line shapes) or on the corpus median
would not need that.

A factor could also be stated as a median over the corpus (0.22x today)
rather than a per-case bound; every candidate above passes on the median.
A bound on the front ends alone (no Clang) would fail broadly: V4's front end
is 1.18x V3.5's at the median and 147x at worst.

## Limits

One host, three samples per case, ordinary load from other lanes. The parity
programs are small, so their ratios mostly compare the two fixed floors.
The shapes are generated and do not use std. The large row is a single
sample, and its V4 routes ran into `build_v4.py`'s 900 s compile limit.

## Reproduce

```sh
# build/freak: the V3.5 CLI from the ci.yml "Build full CLI" steps.
# The -O2 engine: build_v4.bootstrap(clang, 2) from src/compiler/v4/tools.
python -B -u benchmarks/v4/perf_lab.py --freak build/freak --frontend \
    --v4-o2-compiler build/v4_smoke/v35_seed/freak_v4_compiler_O2/freak_v4_compiler_O2 \
    --json /tmp/perf_lab.json
# The large row alone (one sample; the work directory keeps the flat source):
python -B -u benchmarks/v4/perf_lab.py --freak build/freak --large --case none \
    --v4-o2-compiler build/v4_smoke/v35_seed/freak_v4_compiler_O2/freak_v4_compiler_O2 \
    --work /tmp/perf-lab-large-work --json /tmp/perf_lab_large.json
# The -O2 front end on it with no time limit:
build/v4_smoke/v35_seed/freak_v4_compiler_O2/freak_v4_compiler_O2 \
    /tmp/perf-lab-large-work/large/freak_v4_compiler.fk x86_64-unknown-linux-gnu \
    unwind bootstrap std=$PWD/std > /tmp/large.out
```
