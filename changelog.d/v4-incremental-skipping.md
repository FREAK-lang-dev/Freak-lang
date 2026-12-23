category: v4
---
`build_v4.py --incremental` now skips the whole back half of the compiler for
modules an edit did not touch, not only their object files: their MIR, borrow
check and code generation are reused too. Editing one module of a 21-module,
14,500-line program rebuilds in about a fifth of the time of a clean build.
Any error still comes from a full compile, so no message is lost.
