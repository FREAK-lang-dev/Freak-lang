category: perf
compat: Bundled stock V3.5 builds, runs, checks, and transpiles now strip unreferenced auto-loaded stdlib modules and uncalled tasks automatically; pass `--full-stdlib` or set `FREAK_STD_LOAD_ALL=1` to restore full stdlib loading and emission.
---
The V3.5 CLI now performs automatic two-tier demand-driven stdlib stripping by default for bundled payloads (`build`, `run`, `check`, and `transpile`), dynamically indexing top-level exports from the active std manifest before lexing and enabling per-task selective lowering on admitted modules without needing `--selective-stdlib`. Programs using `FREAK_HOME`, updated `hangar std` bundles, `--link`/`--lib-dir`, `use std::ffi`, `extern`, or dynamic `oni::summon(...)` names conservatively retain full stdlib lowering.
