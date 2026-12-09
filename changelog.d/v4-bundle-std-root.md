category: v4
---
`freak build --v4` finds the standard library: the bundled V4 compiler now reads `use
std::...` modules from `FREAK_HOME/std`, else from the `std/` of the install it ships
in, as V3 does. Before, every `use std::...` stopped at `unknown standard module`.
