category: compiler
---
V4: a zero-filled fixed array with more than 256 slots, such as
`[0; 65536]`, no longer crashes Clang at `-O0`. V4 now writes these fills
as a single memset.
