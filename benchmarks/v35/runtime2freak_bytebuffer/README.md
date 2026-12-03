# Runtime2Freak R1.5 ByteBuffer leaf qualification

This fixture is specific to the experimental Linux x86-64 System V route.
The normal C runtime uses its original inlined implementation. In a separately
built experimental runtime, `-DFREAK_RUNTIME2FREAK_BYTEBUFFER=1` opts into one
strong, private symbol: `int64_t r2f_bb_bswap64(int64_t)`. Link the admitted
standalone FREAK object or archive after the C core. A selected runtime without
the leaf fails to link. This does not select or qualify a runtime pack on its
own and does not change any release defaults.

Only the opposite-host-order 64-bit byte transformation moved. Handles,
input validation, byte order selection, unaligned I/O, allocation, status,
cursor and ownership are unchanged C. The signed ABI carries arbitrary bits
with two C `memcpy` bitcasts; the FREAK leaf masks the result of arithmetic
right shifts to discard sign fill.

From the repository root, against a **previously admitted** output of the
experimental standalone producer:

```sh
python3 -B benchmarks/v35/runtime2freak_bytebuffer/run.py \
  --leaf /path/to/bytebuffer.a --output /fresh/r15-bytebuffer-O2 \
  --opt 2 --benchmark --repeats 9
```

Use the producer module name `bytebuffer` and source
`freakc/runtime/experimental/bytebuffer_swap64.fk`. The output directory must
not exist yet. Match the fixture's `--opt` to the artifact that was admitted.
The fixture is not itself an admission tool; never substitute an arbitrary
object for the qualified artifact.

- The native consumer checks 4,170 patterns against independent LE/BE wire
  bytes (edge cases, each one-bit value, and fixed pseudorandom input), in both
  directions and unaligned. It checks lengths, cursor, growth, failure and
  clear-status behavior. All audited C consumers must report the same exact
  allocation, copy, growth and release counters.
- The unwrapped consumer proves that the selected C core directly calls the
  linked strong export. A second consumer uses a test-only GNU ld `--wrap`
  edge to invoke the actual FREAK leaf and count its calls. The counter must
  remain unchanged for native-order operations and sticky/failed operations.
  The checked C core must fail to link without the leaf, and an explicitly
  disabled core must be byte-identical to one compiled with the switch unset.
- The performance lane never wraps calls or enables audit counters. It compares
  the default GCC runtime (inlined swap) with the selected GCC runtime plus
  the admitted leaf, using the same optimize level, no LTO and CPU affinity.
  The clock excludes process launch. It records LE and BE nanoseconds per
  public read/write operation over 50,331,648 operations per sample, plus a
  separate touched 16 MiB BE working set for process peak RSS. The directly
  linked ELF executable size and .text sizes are recorded, not inferred from
  archives. This C harness measures the app-side API boundary; a final FREAK
  application and pack verification must use the experimental app entry point.
- The dependent leaf loop isolates calls. The inline C reference models the
  boundary-free built-in; a separate-TU C reference with the same signed ABI
  pays the same opaque call boundary as the FREAK leaf. The result is neither
  a claim about a FREAK application's total time nor a reason to compare two
  artificially forced no-inline production paths.

The report contains raw rotated samples and medians, exact artifact hash and
compiler flags; keep CPU background load in mind. RSS is Linux's process
VmHWM, not a ByteBuffer heap allocation counter. Big-endian hosts, other
targets, and the rest of the runtime are outside this fixture.
