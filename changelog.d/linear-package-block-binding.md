category: perf
---
V3.5 package binding now walks each block's statements in one pass. Large
flat blocks no longer repeatedly scan earlier statements during check or build.
