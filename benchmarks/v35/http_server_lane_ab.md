# HTTP server lane A/B (2026-12-22)

Same showdown app (akuma 0.10.1 + hyakki 0.2.0 + zou 0.5.1, Postgres 16),
built twice with the 0.16.1 release compiler: once with `origin/main`'s
`freakc/runtime` (71d41ea6) and once with this branch's runtime. Only the
runtime files differ.

Box: 1 server core (cpu0, `FREAK_HTTP_WORKERS=1`), Postgres on cpus 1-2, wrk
on cpu3 with 1 thread and 256 connections. 4 s warmup, then 8 s per test, two
rounds alternating main and branch. Pipelined = wrk with a 16-deep pipeline
script on `/plaintext`.

| Test | main (round 1 / 2) | branch (round 1 / 2) | Change |
|---|---|---|---|
| plaintext | 86.5k / 94.9k | 140.0k / 117.6k | +43% |
| db (1 query) | 41.3k / 43.4k | 50.4k / 46.4k | +14% |
| plaintext, 16 deep pipeline | 54.3k / 55.8k | 156.7k / 151.0k | 2.8x |

Change = ratio of the two-round means. The box drifts about 10% between
runs, so read the plaintext and db rows as "clearly faster", not as exact
figures. The pipelined row is the batching change: main answers a pipelined
burst one response per write, the branch batches them.

The app passes the showdown parity check (every endpoint byte-compared
against the spec) on the branch build, and `tests/v3_http_hardround.py
--quick` passes on LLVM and C.
