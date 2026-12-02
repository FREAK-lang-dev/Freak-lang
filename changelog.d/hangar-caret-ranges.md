category: hangar
issues: 205, 206
compat: A bare dependency version on a 0.x package (`"0.2.0"`) now stays below 0.3.0, like `^0.2.0` always did. Shortened carets read omitted parts as wildcards, so `^0` and `^0.0` match more versions than before.
---
Version constraints follow Cargo and npm for 0.x packages: a bare version
means the same as a caret, and shortened carets treat missing parts as
wildcards (`^0` is `<1.0.0`, `^0.0` is `<0.1.0`, `^1.4` is `<2.0.0`).
