# V3 performance workloads

Run the quick C/LLVM matrix with an exact compiler and Clang:

```text
python -u tools/v3_performance_lab.py --cli <freak> --clang <clang> --quick --profile O2 --backend c --backend llvm --output quick.json
python -u tools/v3_performance_lab.py --validate-output quick.json --cli <freak>
```

The compiler must have its matching runtime and standard library in its normal
installed or checkout location. The lab intentionally discards inherited
`FREAK_HOME`, compiler flags, and unrelated environment variables.

Omit `--quick` for the sizes below. Select a case explicitly for large runs, for
example `--case word_repeated_100m --samples 1 --warmups 0 --timeout 120`.
Without case/profile filters the lab runs every workload and supported profile.
Full-size runs require available memory and a deliberate resource budget;
`bytes_copy_1gb` alone needs about 2 GB of live payload storage plus runtime,
allocator, compiler and operating-system headroom. A decimal GB means
1,000,000,000 bytes here.

| Case | Default size | Quick size | Comparison class |
|---|---:|---:|---|
| word_dynamic_append | 1,000,000 appends | 1,000 | same-work |
| word_dynamic_append_100m | 100,000,000 appends | 4,096 | same-work |
| word_repeated_100m | 100,000,000 bytes | 4,096 | idiomatic-fast |
| word_builder_known_capacity | 100,000,000 one-byte appends, reserved | 4,096 | idiomatic-fast |
| word_builder_unknown_capacity | 100,000,000 one-byte appends, geometric growth | 4,096 | idiomatic-fast |
| bytes_write_100m | 100,000,000 byte writes, unreserved | 4,096 | same-work |
| bytes_copy_1gb | one independent 1,000,000,000-byte slice copy | 65,536 | idiomatic-fast |
| bytes_sequential_write | 100,000,000 bytes in signed int64 records | 4,096 | same-work |
| bytes_sequential_read | four reads of 100,000,000 bytes in int64 records | 4 × 4,096 | same-work |
| bytes_endian_roundtrip | 1,000,000 signed LE/BE pairs, 16 MB | 256 pairs | same-work |
| list_int_fill_sum_1m | 1,000,000 pushes, indexed + iterated sums | 1,000 | same-work |
| list_num_dot_1m | 1,000,000-element dot product | 1,000 | same-work |
| list_bool_mask_1m | 1,000,000 pushes, mask count | 1,000 | same-work |
| list_word_churn_1m | 1,000,000 pushes, pop-all length sum | 1,000 | same-work |

The original CPU, startup and compile fixtures remain registered. The manifest
is the authority for arguments, source hashes, exact output and mode metadata.
No schema change is needed: comparison class, declared call counts and byte
counts are scalar workload parameters preserved in existing result evidence.

Every timing covers the entire process, including setup, content verification
and cleanup. For example, the copy fixture constructs its input and checks every
copied byte through the word checksum; it does not report isolated memcpy
throughput. The sequential-read case includes a write setup and four read
passes. Report those scopes when comparing languages or APIs.

Word checksums use FNV-1a 64-bit with the sign bit masked. Byte writes use an
ordered polynomial checksum (base 131, modulus 1,000,000,007). Sequential int64
work uses an independently calculated sum of the modulo-65,521 pattern. Endian
pairs validate every decoded value, then report their sum. These are deterministic
correctness oracles, not cryptographic authenticity claims. Output remains small
even for full-size inputs; lengths, final cursors and successful buffer statuses
are checked where applicable. The copy fixture releases the original before
checking copied contents, exercising independent ownership.

Call/byte counts in workload parameters describe the requested algorithm; they
are not measured allocation counters. Runtime counters remain explicitly
unavailable unless the runtime stats sentinel is emitted. Existing ownership and
growth-complexity tests belong to the foundation regression suites. This patch
does not claim allocation measurements or performance wins from quick runs.

Further categories remain to be added: common word operations, collections,
JSON, filesystem/process workloads, TCP and HTTP. External language comparisons
must preserve the distinction between same-work algorithms and idiomatic APIs.

## Compiler scalability report (Linux)

The runtime/provenance lab above is intentionally separate from the
compiler-scaling report. The latter does not wrap Clang in the invocation
recorder or include executable verification in compile time. Use a V3.5 CLI
built with the repository's pinned LLVM bridge (`tools/irbuilder_cli.py`; the
[report workflow](../../.github/workflows/compiler-performance.yml) shows the
full bootstrap) and its matching runtime and stdlib. A textual-only compiler
cannot supply an IRBuilder result. To use an installed compiler rather than a
checkout-relative CLI, pass its exact `--freak-home` if needed.

```sh
python -B -u -m unittest discover -s tests -p test_v3_compile_scaling.py -v
taskset -c <available-cpu> python -B -u tools/v3_compile_scaling.py \
  --cli build/freak-performance --clang "$(command -v clang)" \
  --out /tmp/freak-scale-smoke --smoke --samples 1
```

Remove `--smoke` for the scheduled matrix (three samples per lane by default).
Repeat `--lane` to select exact rows, for example `--lane flat-1024-check
--lane tasks-512-irbuilder-O0`. The output directory must be new. For the
optional self-host row, pass both `--stage2` and `--stage2-reference-c` from the
same bootstrap. The reference is the generated C used to link stage2, not the
repository's bootstrap seed. Compare separate runs only with the same fixture
hashes, toolchain, optimization level, runtime payload and CPU allocation.

| Workload | Comparison |
|---|---|
| Empty and Hello | C, forced LLVM text and verified native IRBuilder; O0 |
| Flat and nested shape move/read blocks | 128, 512, 1024 and 2048 groups; CLI `check`, plus C executable checks at 128 |
| Typed nested `if`/`else` return analysis | 12, 16 and 20 levels; CLI `check` |
| Tasks / LLVM debug metadata | 128, 512 and 1024 tasks; both LLVM paths at O0, plus O2/O3 at 128 |
| Shapes | 128, 512 and 1024 distinct declarations and uses; C and LLVM text at O0 |
| Multi-file Hangar graph | Local-only source dependency, private helper and imported alias; `check`, C and LLVM text at O0 |
| Ordnance HTTP package | In-tree real application; C O0, LLVM text and IRBuilder O2; exact one-request HTTP 200 on an ephemeral loopback port |
| Compiler self-host | Timed stage2 compiler-source-to-C emission, checked byte-for-byte against the generated reference; no native link or phase timers in this row |

Each trial shuffles a fixed matrix and runs commands serially with fresh work
and output directories, bundled std, isolated home and the runtime cache
explicitly disabled. This is a fresh-output, runtime-cache-off measurement,
not a claim about a cold OS page cache or normal cache warm-up. Source generation,
program verification and fixture/measurement storage are outside compile time.
A `check` row verifies the frontend only and must not create code. Build rows
require a fresh executable, exact output or HTTP response and a successful
exit. Native LLVM rows require the compiler trace to confirm actual IRBuilder
use, not fallback.

The GNU `timeout` launcher is included in external monotonic wall and CPU time.
Linux `wait4` counts the command and its reaped descendants; RSS is the largest
reported process peak, not the sum of concurrent processes. Native CLI
`--timings=json` rows preserve raw nested intervals. `summary.json` aggregates
only depth-zero intervals by label; do not add nested intervals again or treat
internal phase sums as external wall time. The CLI's `Parsing` bucket includes
package AST binding; `Emit LLVM IR` includes more than debug metadata.

`context.json` records toolchain and compiler identities, revision, runner
image, affinity and cache conditions. `samples.jsonl` holds per-command raw
metrics, input hashes/size, exact route trace and phase reports. `fixtures/`
preserves the source and manifests; `logs/` preserves compiler and executable
outputs, including unsuccessful samples. `summary.json` includes medians and
full observed spread by lane; `summary.md` is also in the workflow job summary.
No executables, SDK files, or linked runtime objects are uploaded.

The standalone report workflow runs weekly and on manual dispatch, not on
ordinary PRs or the merge queue. It preserves counterpart failures as evidence
and exits nonzero only for correctness, setup or evidence failures. It does not
compare timings to limits. Accumulate several complete runs on the same runner
image and stratify variance by case, route and optimization level before
considering blocking thresholds. Use separately reviewed deterministic
operation-count assertions when compiler internals expose stable counters.
