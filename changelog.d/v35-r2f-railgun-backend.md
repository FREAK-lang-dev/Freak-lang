category: runtime
---
Added explicit `--backend railgun --railgun-driver /abs/path/to/railgun` support
to standalone Linux x86-64 `freak runtime compile` in both the native in-process
driver (`freakc/runtime/freak_r2f_native.inc`) and reference Python coordinator
(`freakc/runtime/runtime2freak/runtime_library.py`), lowering `-O0` through
SLAMFIRE + MUZZLE (`--import`) and `-O2`/`-O3` through APFSDS + MUZZLE
(`--import --release`) with parallel `posix_spawn` execution, strict `PATH`-free
driver validation, and zero fallback to GCC, Clang, or embedded LLVM. Updated
MUZZLE's ELF64 writer (`src/compiler/v4/railgun/muzzle.fk`) to omit empty
optional sections and unused `STT_SECTION` symbols so RAILGUN objects pass
unchanged ABI-1 admission.
