category: v4
---
`std::tls` works on V4: `freak build --v4` links the TLS runtime
(vendored mbedTLS) into programs that use `std::tls`, as V3 does, so they no longer
stop at link time with undefined `freak_tls_*` symbols. Other programs link exactly
as before. The V3 test suite now passes on V4 in full.
