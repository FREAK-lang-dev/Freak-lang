category: perf
---
On Linux, V3.5 native builds can hash Clang's shared libraries during code generation. The runtime object cache still checks the current libraries before reusing a result.
