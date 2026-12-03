category: v35
---
V3.5 move errors now point to both the invalid use and an earlier transfer
on a path that reaches it. An immutable assignment that the type checker
already rejected is no longer repeated by the strict borrow checker.
