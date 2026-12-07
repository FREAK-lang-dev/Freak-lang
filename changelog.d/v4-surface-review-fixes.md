category: v4
---
V4 fixes from review of the surface features. A sign after `NAKAMA` or
`PLUS ULTRA` now belongs to the right operand (`3 PLUS ULTRA -2` is 15).
`PLUS ULTRA` accepts a call on its left. Anime operators that read an operand
twice nest at most 8 deep, with a named error instead of a very long compile.
`eventually` bodies keep a given-back word field readable, stop at a body
that panics, and give a closure each exit's own copy of the body's locals.
A binding named `each` and a program's own `fs::result_*` task compile again.
