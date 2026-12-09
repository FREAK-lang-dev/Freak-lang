category: v4
---
`std::string` builds on V4: `use std::string::{string_reverse}` and the other
`string_*` tasks no longer stop at `unsupported word literal escape`. Output matches
V3.5's, except that lengths, pad widths and offsets count V4 word units (scalars).
`string_reverse` and `string_char_count` now read byte values instead of `"\x80"`
byte-escape literals, so the same std file serves both compilers; V3.5's results,
malformed UTF-8 included, are unchanged.
