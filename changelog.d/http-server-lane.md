category: perf
perf: one core, 256 connections: plaintext +43%, single-query db +14%, 16-deep pipelined plaintext 2.8x. Evidence: [benchmarks/v35/http_server_lane_ab.md](benchmarks/v35/http_server_lane_ab.md)
---
`std::http_server` is faster: it parses each request in one pass, batches
the responses to pipelined requests into fewer writes, and reads a declared
request body straight into its buffer. New `http_request_gone(request)` tells
a handler that its client has already hung up.
