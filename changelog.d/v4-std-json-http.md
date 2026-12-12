category: v4
---
V4 builds programs that `use std::json` or `use std::http`, including strict
files: standard library modules keep V3.5's root `pilot` state, while your own
files still follow the strict rules. Both modules now count bytes, so JSON with
non-ASCII text and HTTP bodies with UTF-8 (`Content-Length`, chunked replies)
come out the same on V3.5 and V4.
