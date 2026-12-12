# 08 — Deep Dive #6: IGNITER (JIT/Interp), TRACER (Debug Info) & RIFLING (PGO Layout)

This document specifies the late-stage execution, debugging, and post-link optimization subsystems that complete the freestanding FREAK + RAILGUN toolchain.

---

## 1. IGNITER: Dual-Mode In-Memory Execution (`comptime` + JIT)

IGNITER executes `rgir` directly inside the `freakc` process for compile-time evaluation (`comptime`), procedural macros, interactive REPLs, and fast test execution without touching disk.

### 1.1 Tier 0: `.rgir` Direct Interpreter (Build First — Portable & Sandboxed)
* **Zero host-architecture dependency:** Runs identically on Windows, Linux, x86-64, and ARM64 (critical for cross-compiling `comptime` code!).
* **Execution State:**
  * Flat `regs: Vec<u64>` indexed directly by `ValueId` (128/256-bit SIMD values use 2/4 adjacent slots).
  * Sandboxed linear `stack_mem: Vec<u8>` for `StackSlot` allocations—catching out-of-bounds reads, use-after-return, and unaligned accesses deterministically at compile time!
  * Instruction-budget fuel counter (default `10_000_000` steps) to cleanly report infinite loops in `comptime` instead of hanging the compiler.
* **Block-Argument Execution:** On `Br` / `CondBr`, copy edge argument values into a tiny scratch buffer first, then write them into the target block's `ValueId` slots (preserving simultaneous parallel-copy semantics).

### 1.2 Tier 1: W^X Native JIT (Reusing SLAMFIRE + MUZZLE)
For hot `comptime` loops, REPL benchmarks, or embedded scripting, IGNITER invokes **SLAMFIRE → MUZZLE** to obtain an `ObjectArtifact` in memory and links it directly into executable RAM:

1. **Allocate Read-Write Pages:**
   * Linux: `mmap(NULL, size, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0)`
   * Windows: `VirtualAlloc(NULL, size, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE)`
2. **Copy & Relocate In-Memory:**
   * Copy `.text`, `.rodata`, `.data` into the mapped slab (keeping code and writable data on separate 4 KB pages).
   * Resolve internal symbols to slab addresses and external host symbols (`dlsym` / `GetProcAddress` or explicit allowlist).
   * Apply FUSE's exact relocation patching routines (`Rel32`, `Abs64`; emit a small veneer/trampoline table inside the slab if a host symbol is >2 GB away from the JIT slab!).
3. **Flip Permissions to Strict W^X (Read-Execute):**
   * Linux: `mprotect(code_ptr, code_len, PROT_READ | PROT_EXEC)`
   * Windows: `VirtualProtect(code_ptr, code_len, PAGE_EXECUTE_READ, &old)` + `FlushInstructionCache(GetCurrentProcess(), code_ptr, code_len)` (and `__builtin___clear_cache` on ARM64!).
4. **Invoke:** Cast entry symbol address to native function pointer and call directly.

---

## 2. TRACER: Debug Info (DWARF v5 / CodeView) & DAP Roadmap

Writing a full standalone debugger is a multi-year distraction. **TRACER** delivers 90% of real debugging value in a tiny footprint by emitting standard line-number and unwind tables so **GDB, LLDB, WinDbg, and VS Code** step cleanly through FREAK source files right away.

### 2.1 Minimal Viable Debug Info (Ship First)
Carry one compact `SrcLoc { file_id: u16, line: u32, col: u16 }` per `rgir` instruction in `Function.inst_locs` (never bloating the 32-byte `InstNode`!). MUZZLE records `(code_offset, SrcLoc)` transitions inside `ArtifactSymbol.line_map`.

#### Linux ELF64: `.debug_line` (DWARF v5) + `.eh_frame`
* **`.debug_line`:** Emit a single DWARF v5 Line Number Program header (directory table + file table) followed by standard state-machine opcodes (`DW_LNE_set_address`, `DW_LNS_advance_pc`, `DW_LNS_advance_line`, `DW_LNS_copy`, `DW_LNE_end_sequence`). Even without `.debug_info` variable DIEs, GDB/LLDB and **HE-VT** stack-trace symbolizers immediately display exact `file.fk:line` frames!
* **`.eh_frame` (CIE + FDE):** Emit minimal Call Frame Information describing `push rbp; mov rbp, rsp` (`DW_CFA_def_cfa_offset 16`, `DW_CFA_offset rbp, -16`, `DW_CFA_def_cfa_register rbp`).

#### Windows PE32+: `.pdata`/`.xdata` + Minimal CodeView (`.debug$S` / PDB)
* **Mandatory Win64 Unwind Tables (`.pdata` & `.xdata`):** Windows x64 requires `RUNTIME_FUNCTION { begin_rva, end_rva, unwind_info_rva }` entries in `.pdata` pointing to `UNWIND_INFO` structs in `.xdata` describing every prologue stack push/sub. Without `.pdata`, Windows SEH, **HE-VT** stack walkers, and debuggers cannot unwind past RAILGUN frames! **RECOIL emits `.xdata` records directly from its exact prologue metadata.**
* **Line Info:** Emit CodeView `DEBUG_S_LINES` (`0xF2`) + `DEBUG_S_FILECHKSMS` (`0xF4`) subsections inside COFF `.debug$S` sections (or a minimal MSF/PDB stream in FUSE) so Visual Studio, VS Code (`cppvsdbg`), and WinDbg map RIP addresses to `.fk` lines.

### 2.2 Phase 2: Local Variable Locations & Lightweight DAP
* Extend TRACER to emit DWARF `.debug_info` variable DIEs using MAGNETO's `LiveInterval` location lists (mapping `[pc_start, pc_end) → PReg | [rbp - off]`), and optionally wrap LLDB/ptrace behind a minimal **Debug Adapter Protocol (DAP)** binary for native FREAK IDE integration.

---

## 3. RIFLING: Post-Link Profile-Guided Layout Optimizer (Endgame)

**RIFLING** is RAILGUN's lightweight `BOLT`-inspired post-link optimizer. Even with `HEAT-FS` register allocation and vectorization, large binaries stall CPU frontends on L1 instruction-cache (L1i) misses and iTLB misses when hot loops are scattered across cold error-handling blocks.

### 3.1 Prerequisites Built Into FUSE Early
Binary rewriting fails on stripped executables because jump tables and indirect calls lose relocation metadata. To make RIFLING clean without fragile disassembly heuristics:
* Add a `--emit-rifling-meta` flag to **FUSE** that appends a non-allocatable `.railgun.rifling` section storing:
  1. Function boundaries `(addr, size, symbol_id)`,
  2. Basic-block boundaries and intra-function branch edges, and
  3. All relocation records targeting `.text` (especially jump tables and function pointers).

### 3.2 Optimization Pipeline
1. **Profile Collection:** Run the binary under hardware **Intel LBR / AMD BRS** sampling (`perf record -e cycles:u -j any,u`) and export branch-edge counts `(from_pc → to_pc, weight)`.
2. **CFG Reconstruction & Weight Attribution:** Map LBR samples onto exact basic-block edges using `.railgun.rifling` metadata.
3. **Hot/Cold Block Splitting (Ext-TSP Layout):**
   * Reorder blocks within every hot function using **Extended TSP (Ext-TSP)** chain merging so taken hot branches become zero-cycle fallthroughs and cold panic/error blocks move into `.text.cold`.
4. **Function Clustering (Call-Graph Layout):**
   * Cluster frequently co-calling functions (`HFSort` / `C3` algorithm) contiguously inside `.text.hot` so the hot working set packs into as few 4 KB / 2 MB iTLB pages as possible.
5. **Re-Emit & Re-Patch:** Rewrite `.text.hot` / `.text.cold`, invert conditional jumps where fallthrough polarity flipped, re-apply all preserved relocations from `.railgun.rifling`, and emit the tuned binary.
