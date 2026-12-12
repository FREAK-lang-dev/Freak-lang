category: v4
---
`freak build --v4` finds the standard library: the bundled V4 compiler reads `use
std::...` modules from `FREAK_HOME/std` when it has a `std.toml`, else from the `std/` of
the install it ships in. Before, every file-backed std module (all but the `std::mem`
and `std::ffi` facades) stopped at `unknown standard module`.
