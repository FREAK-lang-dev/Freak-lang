category: v4
---
V4 builds programs that use `std::math`, `std::math3d`, `std::convert` and
`std::version` and prints exactly what V3.5 prints for them. V4 gains V3.5's
`math::sqrt`/`pow`/`sin`/`cos`/`tan`/`floor`/`ceil`, word ordering (`<`, `<=`,
`>`, `>=`, byte by byte), `trim()`, `replace(old, new)` and `repeated(count)`;
other V3.5 builtins such as `time::now_ms` are now refused by name.
