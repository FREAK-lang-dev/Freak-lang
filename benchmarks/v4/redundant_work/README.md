# V4 compiler audit of redundant work

On Linux x64, the 512-element array took **110.3 ms** from source to LLVM text, down from 855.5 ms. Reversing the fields of a 512-field record took **205.3 ms**, down from 1,058.7 ms. The 1,024-loop program still took **7.32 seconds**. The evidence supports a large gain on wide literals and smaller gains on difficult control flow. It does not support a universal 500 ms build target.

The release was 0.16.2. The baseline was main at `dba0c21b29307601a99bdd43910451d74b4e7e52`. The reviewed candidate was `85a9c00840f129c8b9ac21e7fb9c8c5e6ae2538d`. These numbers compare two builds of the V4 source compiler on the same host. They say nothing about V3.5 release throughput or application execution speed.

## Results

Each pair of numbers reads **baseline / candidate**. Values are medians of three alternating pairs. Each stage has its own median. Stage times cover code generation for fields, backwards and literal, and borrow checking for branches, loops and words. The IR column reports one size because every corresponding module matched byte for byte. RSS is the compiler's high-water mark.

| Fixture | N | Wall ms | CPU ms | Stage ms | Peak MiB | IR bytes |
|---|---:|---:|---:|---:|---:|---:|
| fields | 128 | 66.0 / 52.9 | 31.2 / 23.4 | 18.3 / 10.1 | 9.3 / 9.2 | 11,848 |
| fields | 256 | 230.0 / 108.8 | 148.0 / 57.5 | 103.7 / 20.6 | 10.1 / 10.3 | 23,380 |
| fields | 512 | 882.1 / 198.9 | 816.6 / 144.7 | 743.0 / 48.6 | 11.7 / 11.7 | 46,443 |
| backwards | 128 | 67.7 / 51.0 | 35.0 / 23.3 | 21.8 / 9.5 | 9.5 / 9.2 | 11,848 |
| backwards | 256 | 209.6 / 99.5 | 157.2 / 53.4 | 124.9 / 21.1 | 10.2 / 10.3 | 23,380 |
| backwards | 512 | 1058.7 / 205.3 | 956.1 / 144.0 | 914.7 / 50.0 | 11.8 / 11.6 | 46,443 |
| literal | 128 | 48.5 / 34.3 | 21.2 / 12.2 | 15.6 / 8.2 | 8.8 / 8.5 | 9,313 |
| literal | 256 | 151.4 / 63.3 | 103.9 / 26.5 | 91.4 / 14.0 | 9.0 / 9.1 | 18,297 |
| literal | 512 | 855.5 / 110.3 | 756.9 / 71.9 | 777.7 / 33.8 | 9.6 / 9.5 | 36,263 |
| branches | 256 | 203.0 / 200.1 | 172.2 / 135.2 | 40.6 / 18.4 | 17.4 / 17.2 | 103,390 |
| branches | 512 | 465.9 / 468.2 | 387.1 / 368.5 | 126.9 / 44.6 | 24.7 / 24.5 | 203,889 |
| branches | 1024 | 1260.9 / 817.7 | 1190.6 / 772.8 | 449.1 / 76.9 | 42.9 / 43.0 | 407,341 |
| loops | 256 | 865.6 / 838.1 | 808.3 / 765.4 | 365.8 / 305.4 | 37.7 / 37.7 | 401,891 |
| loops | 512 | 2848.0 / 2396.6 | 2678.8 / 2262.3 | 1501.4 / 1075.7 | 79.1 / 78.9 | 807,256 |
| loops | 1024 | 8575.8 / 7323.3 | 8193.6 / 7042.1 | 4820.4 / 3663.7 | 120.3 / 120.3 | 1,632,088 |
| words | 256 | 297.6 / 310.3 | 264.9 / 264.2 | 90.7 / 80.4 | 11.3 / 11.4 | 104,681 |

- **fields** declares and constructs one wide shape. **backwards** reverses the initializer order. **literal** constructs a nonzero fixed array.
- **branches** declares N independent locals then N sibling conditionals. **loops** uses the repository's sibling-loop workload with a fresh moved word and output on each iteration. **words** creates N owned words in a single block.
- The combined candidate includes both compiler changes. These are whole-candidate comparisons on distinct inputs. No isolated speedups have been added together.

### Controls and regressions

The first set of controls showed slower medians on four workloads. A second run balanced the starting side with eight pairs per workload. The last column counts individual pairs where the candidate finished first. N is 256 except for branches at 512. The three-pair words and branches results are in the first table.

| Fixture | Pairs | Wall ms | CPU ms | Candidate wins |
|---|---:|---:|---:|---:|
| tasks | 3 | 470.1 / 380.9 | 408.2 / 334.6 | 2 |
| long | 3 | 261.9 / 288.8 | 217.3 / 225.6 | 2 |
| calls | 3 | 553.9 / 588.7 | 500.7 / 543.9 | 1 |
| impl | 3 | 1328.4 / 1410.2 | 1260.4 / 1309.5 | 1 |
| say | 3 | 252.4 / 198.8 | 188.7 / 165.0 | 2 |
| mixed | 3 | 550.2 / 629.6 | 493.1 / 479.8 | 1 |
| tasks | 8 | 466.1 / 482.8 | 406.2 / 400.7 | 4 |
| long | 8 | 260.8 / 260.6 | 210.8 / 220.3 | 4 |
| calls | 8 | 669.5 / 660.7 | 593.1 / 597.5 | 3 |
| impl | 8 | 1552.4 / 1637.5 | 1434.0 / 1539.4 | 5 |
| say | 8 | 252.6 / 259.1 | 179.5 / 205.1 | 4 |
| mixed | 8 | 555.8 / 514.6 | 499.5 / 446.2 | 8 |
| words | 8 | 297.1 / 287.9 | 258.0 / 238.2 | 7 |
| branches | 8 | 415.0 / 335.4 | 354.8 / 292.3 | 7 |

**Keep the impl result open.** Its wall median worsened by 6.2% and then 5.5%. On the second run it won five of eight individual pairs. The baseline ranged from 1.362 to 2.053 s and the candidate from 1.336 to 1.843 s. Median CPU also rose on both runs. At 256 shapes the constructor collector was never entered. Both versions executed 98,688 layout memo loop checks. The eight-pair codegen median fell from 1,035 to 1,006 ms, while MIR rose from 133 to 162 ms and borrow checking rose from 164 to 187 ms. These measurements do not identify a cause. Isolate the Meiya patch, collect instruction samples on a quiet machine and repeat with more than one tool build before changing defaults.

The mixed and long cases reversed direction or became effectively tied. Tasks and say were slower in the repeat even though each won four pairs. At 512 branches the original 2.3 ms slowdown became a 79.6 ms improvement, with seven wins. Treat these small or unstable results as inconclusive. The large-literal results also show substantial reductions in CPU and in counted work.

## What changed

### LLVM aggregate construction

The old emitter selected the smallest remaining rvalue ID once per child. Finding each candidate by ordinal restarted a scan of the comma-separated MIR operands. For N distinct children, that was N squared lookups with a growing prefix scan inside each one. The work is cubic in the number of fields when each ID is treated as a fixed-width value. Decimal ID widths add a byte-length factor.

The new [MIR cursor](../../../src/compiler/v4/crates/freak_mir/src/lib.fk#L3418) advances from one delimiter to the next. The [LLVM emitter](../../../src/compiler/v4/crates/freak_codegen_llvm/src/lib.fk#L7127) checks monotonicity before emitting any expression. In-order operands require a constant number of forward scans. Reordered operands use a heap sort over N actual IDs, with O(N log N) comparisons and O(N) slots. A sparse or large ID cannot drive allocation size. Equal IDs emit once. Assembly reads the original declaration order and preserves repeat fills, including evaluation for zero slots. The conversion check also advances sequentially.

Independent review found a pressure bug in the first draft. Holding the optional sorting array during recursion could deprive an inner call of its last argument collector. Commit `8b763a4` consumes the sorting array via word_join before emitting a child. Without scratch, the fallback selects the next ID with one forward pass per distinct operand. That fallback remains quadratic in operand count at fixed ID width. The tests cover zero free handles, one free handle with a real nested call, repeated noncontiguous IDs and exact ordered instructions.

### Meiya borrow checking

[Exclusive loan pairs](../../../src/compiler/v4/crates/freak_borrowck/src/lib.fk#L8134) can conflict only if at least one path is a mutable loan. The checker now finds the first mutable path once. It returns immediately if none exists and otherwise skips only impossible pairs before that path. The original conflict test, both directions, and diagnostic order remain intact. An early mutable loan can still leave quadratic work.

[Exit state analysis](../../../src/compiler/v4/crates/freak_borrowck/src/lib.fk#L7673) uses the already computed final effect of each block. Block zero runs on every path. Start with its last effect if present, or the initial state otherwise. If every recorded effect agrees, induction over successors gives that same state along every path. A separate reachability fact distinguishes an unreachable exit. Any disagreement, including a bypassable write that changes this state, triggers the original graph walk. No borrow checks or ownership diagnostics were removed.

## Evidence from operation counts

The following numbers count loop **condition evaluations**, including termination checks. They come from separate profiling binaries. Prefixes below refer to the full task names in the indicated crate. A zero means the loop was never entered or tested.

| Input | Task or loop | Baseline at 64 / 128 / 256 | Candidate at 256 |
|---|---|---:|---:|
| fields | MIR call_args_payload_at | 423,503 / 3,327,777 / 28,948,385 | 867,352 |
| backwards | MIR call_args_payload_at | 464,067 / 3,881,253 / 33,770,917 | 1,011,832 |
| literal | MIR call_args_payload_at | 423,513 / 3,327,787 / 28,948,395 | 867,362 |
| loops | Meiya exclusive inner pair scan | 70,530 / 280,322 / 1,117,698 | 0 |
| loops | Meiya drop exit queue | 62,146 / 247,170 / 985,858 | 653,820 |
| branches | Meiya exclusive inner pair scan | 10,528 / 41,536 / 164,992 | 0 |
| branches | Meiya drop exit queue | 8,450 / 33,282 / 132,098 | 0 |

At 256 fields the former inner selection loop alone tested its condition 65,792 times. The ordered child collector now makes 257 checks in its emission loop. Other passes still walk operand prefixes. The improvement does not make the entire compiler linear.

## Remaining work, in priority order

1. **Owned-word analysis.** In [word_local_state_walk](../../../src/compiler/v4/crates/freak_borrowck/src/lib.fk#L9927), 64 / 128 / 256 owned words produced 12,672 / 49,920 / 198,144 statement-loop checks on both builds. At 256 this is exactly three passes per local over 258 loop checks. Read validation and the separate alive and moved queries in word_local_drop_kind explain the repetition. Start with a combined exit summary. Index ordered mentions only with fallbacks for unknown operands, scope exits, budget failures and same-statement moves followed by reinitialization. Retain evaluation order and the first diagnostic.
2. **CFG and local lookup.** At 256 sibling loops, the baseline MIR block parser tested 10,320,351 characters or delimiters. Visible-local search had 891,012 loop checks, cached reachability row construction had 328,192 and predecessor counting had 164,992. The 1,024-loop candidate still spent 3.66 s in borrow checking, 1.52 s in transform and 1.20 s in MIR. Profile typed block access and reusable predecessor lists with cold equivalence and memory limits.
3. **Layout lookup.** The [LLVM layout memo](../../../src/compiler/v4/crates/freak_codegen_llvm/src/lib.fk#L4714) did 6,240 / 24,768 / 98,688 name probes on impl, exactly 3*N*(N+1)/2. Record lookup did 2,080 / 8,256 / 32,896. A request-local name index must still validate target, record identity, missing entries, malformed inputs and first-match order. The counts establish a growth problem but do not establish its share of latency.
4. **Serialized MIR.** On the candidate at 256 nonzero array elements, payload_count still tested 1,896,574 characters and snapshot_comma_part tested 867,364. Hoist loop-invariant counts and test forward cursors separately in validation and compaction. Preserve malformed and trailing-field behavior. Native target validation also occurs in the driver and again at the module text boundary. Direct API callers require that second boundary, so removing it requires an invalidation proof.
5. **Driver and std discovery.** See the reproducer below. Resolve binding correctness before caching this data.

### A binding bug with a performance cost

[Module discovery](../../../src/compiler/v4/crates/freak_driver/src/lib.fk#L1949) appends `module_id|name` rows to a growing word. The generated C for the first append preserves the old value and copies the prefix. For gen_tasks with 2,000 / 4,000 / 8,000 tasks plus main, summing the previous prefix length per row gives **14,294,496 / 60,084,496 / 247,664,496 bytes**. Those are calculated copy volumes, not RSS or elapsed time. Without a std root the prelude consumers never run. The ordinary CLI does supply a root. Optimizing only the no-std benchmark would misstate the common user benefit.

The consumer [module_names](../../../src/compiler/v4/crates/freak_driver/src/lib.fk#L1977) searches for a multibyte marker such as newline, zero and pipe. [v4_index_of_from](../../../src/compiler/v4/crates/freak_span/src/lib.fk#L33) compares one char_at byte with the entire needle. It cannot match that marker. On both revisions in bootstrap mode, this helper and entry reproduce the issue.

```freak
-- helper.fk
launch task int_to_hex(n: int) -> int { give back 42 }
```

```freak
-- main.fk
use helper::*
say int_to_hex(1)
```

The glob brings in std/convert.fk as well, then resolution rejects int_to_hex at bytes 18..28. With `use helper::{int_to_hex}` the program compiles. The parity script checks this existing failure as a characterization. No visibility policy was changed. A fix should distinguish private from exported names, selection aliases, globs and whole std imports before replacing the flat word with per-module facts.

On the baseline, strace counted five opens each of math, string, convert, algorithm, json and version for std_prelude_native.fk. For std_prelude_imports/main.fk it counted three opens of math and two of each other module. The glob repro opened each twice, and the named variant opened none of these six. Consider graph-local reuse of successfully read text and declared task lists, retaining manifest order, importer-specific bindings and read-failure behavior.

## Verification and limitations

- [Raw sample CSV](samples.csv) contains 308 compiler invocations, including 260 timed invocations in 130 pairs and 48 separate native checks in 24 pairs. Every pair had the same source digest, byte-identical LLVM text, and zero compiler diagnostics. The native suites compiled and linked the IR with Clang, checked runtime symbol collisions, and compared stdout, stderr and exit code. They covered every stock generator, ordered side effects, nested aggregate conversion, routes, clone fills, drops and the five 512-size cases. There are no native latency, application speed or release size claims here.
- The [parity check](parity.py) compared compiler stdout including source locations for moved-word use, overlapping mutable lends and a missing field. All rejected without a module. It also compared both std prelude programs, the named import, and the known glob conflict. LLVM opt verified identical IR for side-effecting reordered fields on Linux x64 and arm64, macOS arm64, Windows x64 and WASI wasm32. Only Linux x64 native programs ran.
- Nine focused smoke fixtures passed, comprising 29 executable smoke cases. Both changed fixtures also passed Clang 19 ASan and UBSan at O0 with the 1,024-handle limit. Leak detection was disabled because these compiler fixtures retain process-lifetime data. The checks do not claim leak freedom. The version invariant passed. The conformance audit had one warning about the unbuilt native CLI.
- The independent source review of the final code at `85a9c00` cleared the earlier handle-lifetime finding and test gaps. The review did not execute tests. The broad V4 gate, remote CI and cross-platform native execution remain unverified.

### Failures and controls

The first benchmark build lacked llvm-nm on PATH. The next Clang O2 build hit the 120 s limit. Adding the installed LLVM tools and allowing 360 or 420 s for the same compiler build resolved these setup issues. Bootstrap time is outside the timings.

The first pressure test ran in an unlimited array environment and hit the smoke runner's 128 MiB memory guard. It now uses check_v4.py's 1,024-handle runtime and a bounded test loop at the original memory limit. The final body smoke peaked at 91.7 MiB. The alternate C transpiler required explicit word temporaries for two array_get expressions. An extra full body in the CFG fixture exhausted the handle budget and replaced the intended moved-word diagnostic with a resource error. The final fixture keeps the original body coverage and directly exercises sparse exit facts before the pipeline. A reserved identifier in that test was renamed.

An earlier codegen_llvm_execute_smoke run on `e6994e2` passed the 48-program shape suite, 7,555 layout and 2,135 ABI probes, then hit SIGBUS in std_command_native.fk. These earlier checks do not count as final-candidate passes. On this host the filesystem under /tmp reported zero available bytes. A separate Python process reproduced SIGBUS by writing the first byte of a 131,088-byte shared mapping there. The same operation succeeded on tmpfs. The command runtime uses a hard-coded /tmp path in freakc/runtime/freak_v35_process.inc. On both the baseline and final candidate the unmodified runtime failed after printing "ready 0". The module SHA-256 was identical, `6c82efc64cc4b3196f3688d4b23b0939270af3f32ce5ed9828b51fbe3e053a10`. Rebuilding only a disposable copy of the runtime with that path redirected to /dev/shm gave the exact expected output and exit 0 on both. This diagnostic control does not clear the original gate. Rerun the broad check on a host with writable backing storage before release.

## Method and reproduction

Linux x86_64 on an AMD EPYC 9V74, two CPU equivalents and an 8 GiB cgroup. Both stage-instrumented V4 compilers used the same V3.5 seed, Debian Clang 19.1.7, O2, runtime sources and target. The timings used one pinned logical CPU. Each sample starts a new compiler process on the same path for both sides, with no incremental reuse, no std root and no forced OS page-cache eviction. Pair order alternates by repetition and case. The stock scale harness measures guarded wall time through compiler output capture. CPU is the child user plus system delta. Stage values are instrumented in-process wall time. Module generation, driver work and startup need not sum to the stage medians. Compiler construction, native linking and execution are outside the timed interval.

The baseline tool SHA-256 is `172c323539511611f38cb8162f09e5d4ab9da9e721bd5279c8c4366fc6260aa5`. The candidate tool SHA-256 is `3c077a05ac1b2cf3e1449e5217d0ee3c5f5fdf2c45629ec18f7c6da53c1f28fd`. The candidate build began before the code was committed. Its raw manifest records the parent `e6994e2`. After committing, the concatenated V4 source matched the build input byte for byte, the generated C matched the frozen compiler-original.c, and applying the harness instrumentation reproduced compiler-measured.c exactly. Flattened SHA-256 is `97ea0ead009b1caf7124f9f7fda902139950425e6bf59dced00a99df9d1c9d7a`.

Run from the checkout containing these scripts with Python 3, Git, Clang, llvm-nm and opt on PATH. These commands build and run local source. Use trusted worktrees and trusted compiler directories. Select an allowed CPU for your host. Reserve several GiB for disposable outputs. The two build commands run sequentially.

```bash
set -eu
unset FREAK_V4_COMPILER
D=benchmarks/v4/redundant_work
V=src/compiler/v4
W=$(mktemp -d)
CPU=1
git worktree add --detach "$W/before" dba0c21b29307601a99bdd43910451d74b4e7e52
python3 -u v4_scale_bench.py --repo "$W/before" --build-timeout 420 \
  --work "$W/base" --sizes 128 256 512 1024 --json "$W/exploration.json"
python3 -u v4_scale_bench.py --build-timeout 420 --work "$W/after" \
  --shapes loops --sizes 64 --check --json "$W/check.json"
A=$(find "$W/base/compiler" -name v4c -type f)
B=$(find "$W/after/compiler" -name v4c -type f)
for suite in wide flow verify controls native repeat
do
  taskset -c "$CPU" python3 -u "$D/paired.py" "$A" "$B" "$W/$suite" "$suite"
done
python3 -u "$D/parity.py" "$A" "$B" "$W/parity"
python3 -u "$D/count.py" "$(dirname "$A")" "$W/counts" \
  tasks calls impl say loops long mixed locals words branches reverse shapes names manywords fields backwards literal
python3 -u "$D/count.py" "$(dirname "$B")" "$W/finalcounts" \
  fields backwards literal branches loops words impl say mixed long tasks calls
python3 -u "$V/tools/check_v4.py" \
  --smoke codegen_llvm_body_resource_smoke --smoke mir_shape_ctor_smoke \
  --smoke borrowck_cfg_scaling_smoke --smoke borrowck_candidate_scaling_smoke \
  --smoke borrowck_mut_exclusive_smoke --smoke borrowck_drop_order_smoke \
  --smoke borrowck_loan_range_smoke --smoke borrowck_typed_place_word_smoke \
  --smoke owned_word_semantics_smoke
python3 -u tools/release_version.py check
python3 -u -m freakc audit-conformance
git diff --check dba0c21..HEAD
```

[Counter instrumentation](count.py) inserts counters into temporary C at matching V4 function entries and while conditions. It numbers the emitted loops per task, starting at one. Use the actual function body to match loops across versions. For example, the old exclusive inner loop was #2, while insertion of a preliminary scan makes the new inner loop #3. The drop queue is #3 on both revisions. The counters use O0 and should never supply timing samples. Paths differ between the counter runs, so path-length-dependent utility counts are unsuitable for comparing small deltas.

For Linux file-open evidence, run the following separately from timings.

```bash
strace -qq -e trace=openat -o "$W/opens" "$A" \
  "$PWD/src/compiler/v4/examples/std_prelude_native.fk" \
  x86_64-unknown-linux-gnu unwind bootstrap "std=$PWD/std" >"$W/prelude.out"
grep '/std/.*\.fk"' "$W/opens" | cut -d '"' -f 2 | sort | uniq -c
```
