category: v4
---
V4 builds programs that use `ByteBuffer`, `std::random` and `std::crypto`
and prints exactly what V3.5 prints for them. `ByteBuffer::new()`,
`ByteBuffer::with_capacity(n)` and every V3.5 buffer method work, copies of a
buffer name the same buffer as in V3.5, and `w.byte_length()` counts a
word's UTF-8 bytes.
