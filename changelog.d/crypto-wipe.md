category: apis
issues: 463
compat: V3.5 requires the matching runtime with API marker `freak-v3-runtime-api-10`.
---
`crypto_wipe(buffer)` in `std::crypto` zeroes every byte a `ByteBuffer` holds
(its whole capacity) and empties it, with stores the compiler can't optimize
away, so keys, passwords and random bytes don't outlive their use. V3.5.
