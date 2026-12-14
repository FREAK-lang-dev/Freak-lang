category: std
---
`std::http` and `std::json` no longer drop the character that follows a
malformed UTF-8 byte: `\xc3AZ` now reads as U+FFFD, `A`, `Z` instead of
U+FFFD, `Z`.
