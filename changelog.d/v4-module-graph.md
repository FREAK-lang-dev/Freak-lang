category: v4
compat: V4 now names a `use` of a module that has no file (`module not found`) and a `use std::m` that std.toml does not list (`unknown standard module`); both used to be accepted silently. `std::mem` and `std::ffi` are unchanged.
---
V4 builds programs that span several files: `use tactics::{engage, Formation}`,
`use tactics::*`, `use util::math::{double}` and `use std::math` load the
module's file (beside the entry file, or under std/), and modules may import
each other. `launch`, `launch(universe)` and `launch(package)` parse; only
launched items can be imported, and unlaunched tasks of a multi-file build get
internal linkage. Modules still share one namespace, and Hangar packages are not
loaded yet: both are refused by name.
