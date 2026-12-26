# V3.5 stack push A/B (2026-12-26)

Before is `main` at `dba0c21b`, after is the stack push branch. Both compilers
were built the same way and only the compiler and runtime differ. Box: 4 vCPU
Xeon 2.3 GHz in a cloud VM, Linux 6.18, clang 18, LLVM 22.1.8 for the in-process builder.
Other machines will give other absolute numbers.

## Programs

[`lists_and_words.fk`](stack_push/lists_and_words.fk) and
[`loops_and_buffers.fk`](stack_push/loops_and_buffers.fk), built like a release
does (`--opt=3`, in-process LLVM builder). One case per process, picked with
`CPU_CASE`, pinned to one core, 15 rounds alternating the two builds. Median
wall time including process start, and peak memory.

| Case | Before | After | Change |
|---|---|---|---|
| `list_word_churn_1m` | 235.9 ms, 147 MB | 55.1 ms, 78 MB | 4.3x |
| `list_bool_mask_1m` | 7.4 ms | 3.8 ms | 1.95x |
| `foreach_bool_ro` | 43.5 ms | 27.4 ms | 1.6x |
| `bufwords` | 38.1 ms | 27.9 ms | 1.4x |
| `words16` | 46.3 ms | 38.9 ms | 1.2x |
| `list_num_dot_1m` | 8.9 ms | 7.7 ms | 1.15x |
| `list_int_fill_sum_1m` | 12.3 ms | 11.4 ms | 1.1x |
| `bytes_endian_roundtrip` | 12.5 ms | 11.8 ms | 1.05x |
| `cpu_integer_10m` | 33.0 ms | 32.9 ms | none |
| `foreach_int` | 72.0 ms | 74.4 ms | none (3% slower here, 1% faster in an earlier run) |

## JSON

A C harness calls the runtime's `freak_json_document_*` functions directly, so
this is the runtime alone. Median of 9 rounds, parse time and peak memory.

| Document | Parse before | Parse after | Change | Memory |
|---|---|---|---|---|
| `rows_4000` | 280.4 ms | 1.94 ms | 144x | 811 to 16 MB |
| `small_strings` | 273.5 ms | 0.66 ms | 416x | 934 to 16 MB |
| `twitter_like` | 188.8 ms | 1.38 ms | 137x | 563 to 16 MB |
| `strings` | 57.0 ms | 0.88 ms | 65x | 155 to 16 MB |
| `numbers` | 1.34 ms | 0.42 ms | 3.2x | |

The large ratios are mostly the old parser's fault: it reserved a large buffer
for every string. Walking a document got 1.4x to 7.5x faster and serializing
1.5x to 8.5x.

Old and new parsers were also compared on 22,590 generated and damaged
documents, with edits after parsing: no difference in result, error or position.

## HTTP

A C handler on the runtime's server functions answers a fixed 13-byte text or a
small JSON object. No router, no FREAK code. 64 keep-alive loopback connections,
every response byte checked, server pinned to cores 0-1 and client to 2-3.
Median of 5 rounds of 1 s.

| Workers | Requests in flight per connection | Route | Before | After | Change |
|---|---|---|---|---|---|
| 1 | 1 | plaintext | 154k/s | 227k/s | 1.5x |
| 1 | 1 | json | 144k/s | 222k/s | 1.55x |
| 1 | 16 | plaintext | 124k/s | 1.41M/s | 11x |
| 1 | 16 | json | 121k/s | 1.31M/s | 11x |
| 2 | 1 | plaintext | 504k/s | 575k/s | 1.1x |
| 2 | 16 | plaintext | 587k/s | 4.40M/s | 7.5x |

The 16-deep rows are HTTP pipelining, which browsers don't use. They are not
what an app does per second: a real app adds its router, handler and database.
Two workers score more than twice one worker in both builds. That is unexplained,
so don't compare rows across worker counts.

## Left out: one listener per worker

The original series also gave each worker its own `SO_REUSEPORT` listener. The
kernel then keeps handing connections to a worker that is busy. With one of two
workers stopped, 34 of 60 new connections were answered within 1.5 s; with the
shared listener all 60 were. Handlers that block on a database would hit this,
and throughput with two workers was the same without it.
