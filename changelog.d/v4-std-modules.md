category: v4
---
V4 builds programs that use `std::math`, `std::math3d`, `std::convert`,
`std::version` and `std::test` and prints exactly what V3.5 prints for them.
V4 gains V3.5's `math::sqrt`/`pow`/`sin`/`cos`/`tan`/`floor`/`ceil`, word
ordering (`<`, `<=`, `>`, `>=`, byte by byte), `trim()`, `replace(old, new)`,
`repeated(count)`, `time::now_ms`/`monotonic_ns`/`sleep`, `process::pid`/`exit`/`platform_name`/`env`
and `fs::write`/`append`/`exists`/`delete`. Other
V3.5 builtins such as `fs::list_dir` are refused by name.
