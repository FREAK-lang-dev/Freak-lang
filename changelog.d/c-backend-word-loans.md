category: perf
---
C backend builds no longer copy a word each time it is passed to a task. The
call lends the caller's bytes, and only a task that keeps the word copies it.
`word_to_int(array_get(..))` reads a cached value instead of parsing the digits
again. Programs that pass long words around run much faster.
