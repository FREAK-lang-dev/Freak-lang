category: fixes
---
V4 no longer refuses `time::now_ms() - started` (a `module::call()` followed by
an operator and a name) as an unknown route constructor.
