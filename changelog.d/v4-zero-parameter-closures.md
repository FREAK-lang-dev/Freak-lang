category: v4
---
*V4* understands closures without parameters: `|| => n + 1` and `mut || { count += 1 }`, with the same capture checks as every other closure. They used to stop with "V4 cannot read this expression".
