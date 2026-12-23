category: perf
perf: one core, 256 connections, showdown app: plaintext +23%, json +13%, single-query db +8%. Evidence: [benchmarks/v35/codegen_lane_ab.md](benchmarks/v35/codegen_lane_ab.md)
---
Programs built by V3.5 copy fewer words: lists, maps and copies share a word
instead of cloning it, string literals are never released, `a + b + c`
chains append into one growing word, and shape constructors fill their
fields in batches.
