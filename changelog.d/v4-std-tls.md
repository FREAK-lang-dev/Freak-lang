category: v4
---
`std::tls` works on V4: V4 builds link the TLS runtime (vendored mbedTLS) into programs
whose module declares a `freak_tls_*` symbol, as V3 links it for programs that use
`std::tls`, so they no longer stop at link time with undefined `freak_tls_*` symbols.
The V4 bundle made by `freak bootstrap-v4` ships these units and links them only for
such programs; other programs link exactly as before. All 24 programs of the V3 test
suite's parity contract now pass on V4 (the other 3 are programs V3.5 itself rejects).
