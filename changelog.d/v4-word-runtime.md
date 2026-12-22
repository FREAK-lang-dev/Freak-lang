category: v4
---
Programs built with V4 that work on words run much faster. Short words no
longer need their own allocation, string literals and single ASCII characters
are never copied, and `a = a + b` (also on a shape's field) grows the word in
place. The benchmarks went from 0.59 s to 0.15 s for word processing and from
1.6 s to 0.27 s for JSON, level with V3.5 or ahead of it.
