# V4 Meiya statement scans in single-block bodies

On 512 independent word bindings, the median time from source to LLVM text fell from **1,126.1 to 159.3 ms** (7.07x). With 256 words consumed in reverse order it fell from **548.9 to 163.5 ms** (3.36x). The slowest candidate samples for those two inputs took 171.8 and 172.6 ms. These are compiler measurements on synthetic inputs. They exclude linking and give no upper bound for other programs.

## Measured work

Meiya checks reads for each owned binding. The Runtime MIR gate separately asks which exits have a live value and, when needed, which have a moved value. On the words fixture each binding previously walked all N initializers plus the return statement three times.

A disposable O0 compiler counted calls to `v4_borrowck_word_stmt_initializes_local`, once per statement transfer inside the state walk. The index preparation cost is shown separately. Timings below use uncounted builds.

| Words | Walks on each side | Old transfers | New transfers | New indexing visits |
|---:|---:|---:|---:|---:|
| 64 | 192 | 12,480 | 192 | 130 |
| 128 | 384 | 49,536 | 384 | 258 |
| 256 | 768 | 197,376 | 768 | 514 |

The walk count remains 3N. Transfers fall from 3N(N+1) to 3N on this fixture, plus two scans of N+1 statements. The indexing column counts the body of the second loop in `v4_borrowck_mention_flat_begin`, subtracting one terminating condition per invocation. It excludes local-head setup and expression traversal.

## How the shortcut works

The first binding query in each immutable Meiya window builds a list of statements per local ID. It uses the existing bounded rvalue and place visitor for both sides of a statement. Scanning backwards and prepending puts each list in execution order. Multiple mentions in one statement link it once. The existing ordered transfer still evaluates every operand, including repeated uses and assignments like `x = take(x)`.

A statement outside the list cannot read, move or initialize that binding. Identical scope spans rule out a scope exit between skipped statements. Entry state, target validation, the work queue, exit predicates, diagnostics and drop decisions stay in the original walk. The lists share the seen array after its two state cells. The queue retains its own handle. Nothing persists in MIR, snapshots or subsequent windows.

Indexing requires one dense block, at least two locals and statements, and a uniform scope. Malformed references, unexpected statement order, implicit captures, scratch allocation failure, visit or depth limits and excessive list growth discard the index. The ordinary walk still reports errors. The size guard allows at most one pair per statement, place and rvalue in total. The check runs after each bounded statement. Many bindings in one large expression can still cause repeated scans of that expression. Multi-block control flow keeps its existing behavior.

## Timings

[Raw samples](samples.csv) include all measured stages, hashes, RSS and native results. Each table entry gives the baseline median followed by the candidate median. The final column counts pairs in which the candidate had lower wall time. RSS is in MiB. The LLVM byte count is common to both sides.

| Fixture | N | Wall ms | CPU ms | Borrow check ms | MIR transform ms | Peak RSS | IR bytes | Wins |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| words | 64 | 53.4 / 32.4 | 23.1 / 9.8 | 12.8 / 4.9 | 11.1 / 1.1 | 8.8 / 8.8 | 26,961 | 8/8 |
| words | 128 | 107.1 / 50.1 | 72.1 / 19.3 | 25.7 / 7.4 | 38.6 / 5.1 | 9.9 / 10.0 | 52,713 | 8/8 |
| words | 256 | 310.3 / 75.8 | 261.8 / 39.7 | 83.1 / 9.4 | 166.0 / 8.8 | 11.2 / 11.5 | 104,681 | 8/8 |
| words | 512 | 1126.1 / 159.3 | 1006.6 / 100.1 | 330.9 / 13.9 | 654.8 / 29.7 | 14.2 / 14.5 | 208,617 | 8/8 |
| transfers | 128 | 207.0 / 75.5 | 136.6 / 43.1 | 51.4 / 8.9 | 51.3 / 4.2 | 10.9 / 10.9 | 47,800 | 8/8 |
| transfers | 256 | 548.9 / 163.5 | 471.6 / 100.2 | 187.6 / 18.1 | 219.0 / 12.8 | 13.2 / 13.0 | 94,264 | 8/8 |
| captures | 32 | 69.3 / 67.3 | 30.1 / 30.5 | 8.3 / 8.2 | 2.1 / 1.9 | 12.4 / 12.3 | 36,145 | 4/8 |
| locals | 256 | 140.7 / 114.8 | 86.2 / 80.5 | 14.9 / 16.5 | 5.0 / 4.9 | 14.3 / 14.3 | 73,699 | 5/8 |
| loops | 128 | 367.8 / 337.5 | 309.7 / 290.3 | 108.9 / 107.1 | 37.5 / 36.1 | 20.5 / 20.5 | 202,689 | 7/8 |
| tasks | 128 | 208.3 / 208.3 | 159.5 / 169.5 | 24.1 / 28.3 | 13.5 / 13.0 | 27.4 / 27.5 | 110,704 | 4/8 |

The words case creates independent word locals. The transfers case consumes each one via a call in reverse order. The captures case copies a scalar into N closures alongside one owned word. The remaining controls exercise scalar locals, sibling loops and separate tasks.

The tasks control had higher median CPU time on the first run. A separate eight-pair recheck showed 193.8 / 191.1 ms CPU and 263.0 / 259.3 ms wall. The locals recheck gave 106.0 / 106.7 ms wall and captures gave 59.9 / 53.5 ms. Both split their pairs 4-4. The data do not establish a general speedup on these controls. The 512-word improvement costs about 0.3 MiB more median peak RSS in this sample.

## Rejected approach and next lead

The initial index at `c165545` resolved every implicit capture while collecting mentions. The resolver searches the statement prefix for the initializing declaration and scans locals backwards. With 64 copied closures, this increased calls to `v4_mir_closure_capture_local` from 192 to 320 and combined loop-condition evaluations from 13,248 to 22,080. The final code falls back before the first such lookup in the index. The final and baseline builds agree at 64, 128 and 256 closures, with 192, 384 and 768 calls and 13,248, 51,072 and 200,448 combined loop conditions respectively.

The original capture lookup cost remains a separate target. A future index must preserve the binding visible when the initializer was evaluated, including shadowing and duplicated cleanup paths. A name-only map is insufficient.

## Validation

- 104 timed pairs including rechecks plus 22 separate native pairs. Every pair had byte-identical LLVM. All 44 native executions on Linux x64 matched the expected exit code, stdout and stderr.
- LLVM verification on the harness's order fixture covered x64 and arm64 Linux, arm64 macOS, x64 Windows and WASI. This verifies IR for the other targets without executing it there. Two standard prelude programs and a named import matched. Exact diagnostics matched for a repeated move, overlapping mutable lends, a missing field and the pre-existing glob import conflict.
- 63 focused smoke executions passed across nine fixtures. These include indexed versus cold walks, typed places, moves, reinitialization, partial table rejection, mixed scopes, capture fallback, scratch exhaustion and recovery. The closure test lives in the existing capture fixture. Adding a separate closure body to the resource-constrained word fixture interfered with its deep-expression test, so that experiment was discarded.
- ASan and UBSan at O0 with leak detection disabled matched the ordinary output of both changed fixtures. Use the runner's 1,024-array cap for the owned-word fixture and the default runtime for the closure fixture. Accidentally imposing the cap on both disrupted closure snapshots identically with and without sanitizers.
- The release version check passed. The conformance audit reported no failures and warned that the native CLI was absent.

Tool SHA-256 values were `172c323539511611f38cb8162f09e5d4ab9da9e721bd5279c8c4366fc6260aa5` (baseline) and `ec33c98305969737f8fd0d36d24b4c1f1dd5522f4aaa2915296aa416ef1af688` (candidate).

The baseline compiler was built from `dba0c21b29307601a99bdd43910451d74b4e7e52`. The branch starts at `c23c4ccacd03f0cdf7b8608bcb7a8ee4370e3d41`. Only documentation changed in between. The measured candidate is `e74e4c61593d6d497f31d4f4ca38a494afeec523`. Neither compiler includes the optimizations in [PR 626](https://github.com/FREAK-lang-dev/Freak-lang/pull/626).

Linux x86_64 on AMD EPYC 9V74, two CPU equivalents and an 8 GiB cgroup. Both stage-instrumented V4 compilers used the same V3.5 seed, Debian Clang 19.1.7 at O2, runtime and target. Eight alternating pairs per fixture ran pinned to logical CPU 1. Each sample starts a new process on the same input path with no incremental cache or standard library root. OS caches were left warm. Wall time includes guarded compiler execution and output capture. CPU is child user plus system time. Native compilation, linking and execution are separate correctness checks.

## Reproduce

Use Python 3, Git, Clang, llvm-nm and opt on PATH. Start in the candidate checkout with the full baseline history. Choose an allowed CPU, several GiB of scratch space and a trusted toolchain. Only the measurement scripts are taken from the pinned audit commit. Unset the compiler override so both worktrees bootstrap their own compiler.

```bash
set -eu
unset FREAK_V4_COMPILER
W=$(mktemp -d)
D=benchmarks/v4/word_walks
CPU=1
AUDIT=f21c3ec2cbdb31be998d5a0ca476583b234f8d28
git fetch origin refs/pull/626/head
git archive "$AUDIT" benchmarks/v4/redundant_work | tar -x -C "$W"
export PYTHONPATH="$W/benchmarks/v4/redundant_work"
git worktree add --detach "$W/before" dba0c21b29307601a99bdd43910451d74b4e7e52
python3 -u v4_scale_bench.py --repo "$W/before" --build-timeout 480 \
  --work "$W/base" --shapes loops --sizes 64 --check --json "$W/base.json"
python3 -u v4_scale_bench.py --build-timeout 480 \
  --work "$W/after" --shapes loops --sizes 64 --check --json "$W/after.json"
A=$(find "$W/base/compiler" -name v4c -type f)
B=$(find "$W/after/compiler" -name v4c -type f)
for suite in repeat native verify recheck
do
  taskset -c "$CPU" python3 -u "$D/bench.py" "$A" "$B" "$W/$suite" "$suite"
done
python3 -u "$PYTHONPATH/parity.py" "$A" "$B" "$W/parity"
python3 -u "$D/bench.py" count "$(dirname "$A")" "$W/before-count" words captures
python3 -u "$D/bench.py" count "$(dirname "$B")" "$W/after-count" words captures
python3 -u src/compiler/v4/tools/check_v4.py \
  --smoke owned_word_semantics_smoke --smoke owned_word_contract_smoke \
  --smoke closure_capture_smoke --smoke closure_capture_negative_smoke \
  --smoke owned_word_execute_smoke --smoke borrowck_typed_place_word_smoke \
  --smoke borrowck_cfg_scaling_smoke --smoke lend_contract_smoke \
  --smoke borrowck_word_call_lifetime_smoke
```

Each suite writes `rows.json` in its output directory. The CSV converts seconds to milliseconds and labels side 0 as baseline and side 1 as candidate. Only the repeat suite supplies the main table. The recheck uses separate input paths and a different order. To inspect the discarded approach, build `c165545` in a third worktree and run the same count command with its compiler directory.
