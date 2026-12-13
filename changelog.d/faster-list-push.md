category: perf
perf: Kekkai ML-KEM-768 keygen + encaps + decaps on LLVM -O3 (callgrind instructions, net of the driver): 17.2 M -> 15.7 M; C backend alike ([measurements](https://github.com/FREAK-lang-dev/Freak-lang/pull/503#issuecomment-7673717519)).
---
V3.5 `xs.push(v)` on a list binding with a plain value no longer takes and
drops a reference to the list around the push: one runtime call instead of
three, on both backends. "Plain" (for pushes, `xs[i]` and `xs[i] = v`) now
also covers the int bit methods (`wrapping_add`, `shr_logical`,
`rotate_left`, ...) on plain operands and ByteBuffer reads on a ByteBuffer
binding (`read_byte`, `read_int`, `byte_at`, `length`, ...).

Fixed on LLVM: `xs.push(f())` where `f` rebinds `xs` stopped with "invalid
or released container handle"; it now behaves like the C backend (the push
goes to the list `xs` named when the call started).
