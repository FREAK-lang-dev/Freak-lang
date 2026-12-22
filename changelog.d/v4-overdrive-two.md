category: v4
---
V4 compiles 4 to 13 times faster than before on programs of a thousand lines
and more, and it no longer slows down on very large files: compiling its own
96,000 lines went from over 15 minutes to under one. The packaged V4 engine is
now built with optimization on, so `freak bootstrap-v4` takes about a minute
longer.
