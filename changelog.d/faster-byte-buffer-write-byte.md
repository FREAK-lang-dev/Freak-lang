category: perf
perf: Kekkai HMAC-SHA-256 on LLVM -O3 (callgrind instructions): 6.79 M -> 3.41 M, ML-KEM-768 keygen + encaps + decaps 23.4 M -> 19.4 M ([measurements](https://github.com/FREAK-lang-dev/Freak-lang/pull/507)).
---
V3.5 `ByteBuffer.write_byte` stores the byte in place when the buffer has room,
so byte-at-a-time writers (hashes, encoders, protocol framing) run faster on
both backends.
