category: v4
---
`launch(package)` now stops at its package in V4: every module of the package
can import the item, and a dependent that selects it through the package's
`[exports]` is refused (`imported item is package-private`).
