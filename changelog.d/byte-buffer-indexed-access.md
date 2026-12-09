category: std
issues: 467
---
`ByteBuffer.byte_at(i)` and `ByteBuffer.set_byte(i, v)` read and overwrite a
byte in place without moving the cursor, bounds-checked through the usual
sticky status. V3.5 only; V4 follows in a later release.
