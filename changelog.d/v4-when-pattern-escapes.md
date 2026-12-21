category: fixes
---
V4 `when` arms on a `word` decode escapes in the pattern: `"a\nb"` now matches
a newline instead of silently falling through to `_`. An unknown escape or an
`{interpolation}` in a pattern is refused with its own message.
