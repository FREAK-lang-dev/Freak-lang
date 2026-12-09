category: v4
---
V3-shaped scripts built with `--bootstrap-root` can call the std prelude
again: a call to `std_abs`, `int_to_hex`, `ver_compare` or another task of
V3.5's always-loaded std modules, with no `use`, joins that std module, as
V3.5 does. A task the script declares itself wins. Strict V4 files still
import std names with `use std::...`.
