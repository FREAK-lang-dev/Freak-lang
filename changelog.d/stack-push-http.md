category: perf
perf: On one core, 1.5x the requests a second without pipelining and 11x with 16 requests in flight per connection ([benchmarks/v35/stack_push.md](https://github.com/FREAK-lang-dev/Freak-lang/blob/main/benchmarks/v35/stack_push.md)).
---
`std::http_server` does less work per request, and answers to pipelined requests
go out together.
