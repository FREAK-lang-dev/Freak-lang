category: v4
---
`std::string` builds on V4 with the same output as V3.5: `use std::string::{string_reverse}`
and the other `string_*` tasks no longer stop at `unsupported word literal escape`.
`string_reverse` and `string_char_count` now read byte values instead of `"\x80"`
byte-escape literals, so the same std file serves both compilers; V3.5's results,
malformed UTF-8 included, are unchanged.
