# V3.5 codegen lane A/B (2026-12-22)

Same showdown app (akuma 0.10.1 + hyakki 0.2.0 + zou 0.5.1, Postgres 16),
built twice: once with a compiler and runtime built from `origin/main`
(71d41ea6), and once from this branch. Both compilers were built the same
way (V3 seed -> stage 2 -> CLI, `-O2`), so the textual LLVM path ran for
both. Only the compiler and runtime differ.

Box: 1 server core (cpu0, `FREAK_HTTP_WORKERS=1`), Postgres on cpus 1-2,
wrk on cpu3 with 1 thread and 256 connections. 4 s warmup, then 8 s per
test, two rounds alternating main and branch.

| Test | main (round 1 / 2) | branch (round 1 / 2) | Change |
|---|---|---|---|
| plaintext | 54.7k / 66.5k | 72.3k / 76.5k | +23% |
| json | 62.9k / 62.6k | 71.9k / 69.5k | +13% |
| db (1 query) | 32.2k / 31.9k | 34.2k / 35.0k | +8% |
| fortunes | 19.3k / 19.7k | 20.5k / 19.3k | +2% (noise) |

Change = ratio of the two-round means. The box drifts about 10% between
runs; the fortunes row is inside that.

The branch build passes the showdown parity check. Local gates on the
branch: `tests/v3_array_runtime.py --sanitize`, `v3_array_rescue`,
`v3_array_torture`, `v3_array_review_regressions`, `v3_word_ownership`,
`v3_word_concat` (append chains stay linear) and the regression suite
(13/13).
