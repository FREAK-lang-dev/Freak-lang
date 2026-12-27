# Wide fixed-argument calls in V4

MIR Build used to serialize the whole plan on every assignment, finding
each slot by scanning from the start. Filling N slots rebuilt N lists of
N ranges, with another prefix scan for each range. The fixed slots now
hold token ranges by parameter position. One join releases the scratch
handle before recursive lowering. A forward cursor consumes all slots,
including missing arguments. Duplicate detection and variadic eligibility
still happen before lowering.

The name-to-parameter search and the downstream comma-separated MIR
payload still cost work. Zero and one parameter use the word path, which
also handles a refused scratch allocation. The latter can still be slow.

## Reproduction

Use two clean checkouts at `53e6d2a022a398a617f64bcd926d8fecdfa762d1`
and this branch. From each root, unset `FREAK_V4_COMPILER` and run the
following with a different fresh absolute WORK directory per checkout.

```sh
python3 -u v4_scale_bench.py --build-timeout 540 --work "$WORK" \
  --shapes loops --sizes 64 --check --json "$WORK.json"
```

Generate each input with this Python function. The controls are
`v4_scale_bench.gen_tasks(64)` and `v4_scale_bench.gen_mixed(64)`.

```python
def arguments(n, named):
    params = ", ".join(f"p{i}: int" for i in range(n))
    if named:
        args = ", ".join(f"p{i}: {i % 71}" for i in reversed(range(n)))
    else:
        args = ", ".join(str(i % 71) for i in range(n))
    return (f"task pick({params}) -> int {{ give back p0 * 2 + p{n - 1} }}\n"
            f"task main() -> int {{ give back pick({args}) }}\n")
```

Use the two `$WORK/compiler/*/v4c` executables with their original
manifests. Call `v4_scale_bench.measure` with the same input path and
host target, separate output directories, 120 s, 1536 MiB, 64 MiB output,
profiling disabled and the manifest's measurement stages. Alternate
which build runs first for six pairs on one CPU. Check module.ll bytes
across all repetitions, then run `check_program` once per side with the
corresponding manifest. For generated calls expect exit code
`(n - 1) % 71` and empty stdout. For each control pass the exit code
and stdout returned by its generator.

## Observations

Median guarded compiler wall time in ms on Linux x86-64, Clang 19.1.7
at -O2. Each sample starts a new process. Native checks run outside the
timing interval. All IR comparisons and native checks passed.

| Input | Base | Indexed |
|---|---:|---:|
| Positional 32 | 25.27 | 26.93 |
| Positional 64 | 40.88 | 42.90 |
| Positional 128 | 99.57 | 66.17 |
| Reversed named 32 | 27.90 | 29.40 |
| Reversed named 64 | 46.13 | 42.61 |
| Reversed named 128 | 126.98 | 74.95 |
| Tasks 64 | 124.34 | 124.62 |
| Mixed 64 | 177.71 | 176.74 |

The shorter positional calls and 32 named arguments regressed in this
sample. The largest gains were at 128. Separately, counting loop tests
in a disposable -O0 compiler showed 7,926,720 checks inside
`v4_mir_call_arg_segment_payload_at` for the reversed 128 case. The new
path made zero such checks and 128 calls to `v4_mir_call_arg_slot_next`.

These measurements precede recovery of the branch after a workspace
outage. The compiler source matches the measured blob
`d50997d9669ec4a4fe3b00e9b440e1481a959c01`. The test was reconstructed
separately. Raw per-run samples were unavailable during recovery.
