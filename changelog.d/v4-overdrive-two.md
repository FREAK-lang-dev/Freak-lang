category: v4
---
V4's compiler front end is about 9 to 13 times faster on programs of a thousand
lines and more, and no longer slows down on very large files: on its own 96,000
lines it went from over 15 minutes to under one. The packaged V4 engine is now
built with optimization on, so `freak bootstrap-v4` takes about a minute longer.
