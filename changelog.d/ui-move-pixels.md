category: apis
---
`ui::move_pixels(window, x, y, width, height, dx, dy)` (and `Canvas.move_pixels`)
moves what the window already shows in a rectangle. The frame keeps its pixels
between frames, so a scrolled view can move its content and repaint only the
strip that scrolled in. Overlap-safe, clipped like every other draw call.
V3.5, Windows backend.
