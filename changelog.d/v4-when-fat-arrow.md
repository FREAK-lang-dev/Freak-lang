category: v4
compat: A `when` or `check` arm written `pattern => result` is now an error in V4; write `pattern -> result`. It used to compile and match nothing.
---
V4 now names a `when` or `check` arm spelled with `=>` instead of `->`.
Before, such a `when` compiled with no diagnostic and silently matched
nothing, `_` included. Closures (`|x| => x + 1`) keep their `=>`.
