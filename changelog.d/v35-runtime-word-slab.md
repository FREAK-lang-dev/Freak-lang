category: perf
---
Accelerated the V3.5 C runtime with a 4-class refcounted small-word slab on 64-bit native hosts, a static `[0, 65536)` integer-word cache, 4x growth for large dynamic arrays, a 512 KiB compiler output staging buffer, and Windows CNG SHA-256 for payloads >= 4 KiB while preserving strict ownership audits and atomic output publication.
