category: language
issues: 464, 465
---
`int` gains bit-level methods for hashing and crypto code: `wrapping_add`,
`wrapping_sub` and `wrapping_mul` (two's-complement, never trap, unlike
`+ - *`), `shr_logical(n)` (zero-filling right shift) and `rotate_left(n)` /
`rotate_right(n)`. V3.5 only; V4 follows in a later release.
