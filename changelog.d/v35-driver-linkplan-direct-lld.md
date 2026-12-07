category: perf
compat: Windows direct `ld.lld` linking, `linkplan-v1` toolchain caching, and packaged runtime object bundles are opt-out via `FREAK_DIRECT_LINK=off`, `FREAK_TOOLCHAIN_CACHE=off`, and `FREAK_RUNTIME_BUNDLE=off`; console builds on Windows now omit `win32_backend` and Win32 GDI/User libraries unless `std::ui` or `ui::` is referenced.
---
Consolidated V3.5 Clang preflight and IRBuilder target probes into a single `clang -###` pass across Linux, macOS, and Windows, added an authenticated private `linkplan-v1` cache with direct `ld.lld` linking for packaged Windows runtime bundles, added selective Win32 UI linking and optional `-O2`/`noui` bundle selection, and hardened `cli_runtime_link_plan` to respect `runtime_policy` and `runtime_stats`.
