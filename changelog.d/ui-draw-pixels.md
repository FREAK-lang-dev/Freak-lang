category: apis
compat: V3.5 requires the matching runtime with API marker `freak-v3-runtime-api-10`.
---
`ui::draw_pixels(window, x, y, width, height, pixels)` (and `Canvas.draw_pixels`)
copies a block of RGBA bytes from a `ByteBuffer` into the window, clipped like
every other draw call. A package that paints its own antialiased frame can now
show it in a native window, a band at a time if it wants to stay small. V3.5,
Windows backend.
