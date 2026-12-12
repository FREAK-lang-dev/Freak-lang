# 09 — Master Implementation Plan & Vertical-Slice Checklist (v4)

Use this document as the day-by-day execution tracker to build **RAILGUN** inside the `FREAK-lang` repository without getting lost in premature abstractions.

---

## 1. Recommended Repository Layout (Inside `FREAK-lang`)

```text
compiler/railgun/
├── mod.fk                    # Public entry: compile_module(cfg: Composable CompileConfig / 25 shell presets)
├── rgir/
│   ├── ir.fk                 # Packed handles, Type, Opcode, 32B InstNode, Function arena
│   ├── builder.fk            # Ergonomic IR builder API called by FREAK frontend
│   ├── printer.fk            # Textual .rgir round-trip pretty-printer
│   ├── parser.fk             # Textual .rgir parser (for RANGE tests & SCOPE)
│   └── rgbc.fk               # Binary .rgbc serialization (query cache + HEAT-FS LTO)
├── condenser/
│   ├── cfg.fk                # RPO, loop-contiguous ordering, CHK dominators + Euler timestamps
│   ├── verify.fk             # Full E001-E012 structural, type & dominance verifier
│   ├── hash.fk               # Alpha-normalized BLAKE3 canonical function hasher
│   └── opts.fk               # 4 linear passes: fold, copy/block-arg prune, merge, DCE
├── slamfire/
│   ├── liveness.fk           # Coarse block-level liveness + use counts
│   └── codegen_x64.fk        # Fused 1-pass codegen, 16B ValueAssignment, deferred prologue patch
├── hevt/
│   ├── instrument.fk         # rgir instrumentation: 1:8 shadow checks, redzones, overflow traps
│   └── runtime.fk            # Shadow reservation, quarantine allocator, detonation reporter
├── heatfs/
│   ├── sea_of_nodes.fk       # Floating CFG-skeleton sea-of-nodes (unified GVN/LICM/DCE)
│   ├── eqsat.fk              # Bounded hot-loop equality saturation e-graph rewriter
│   ├── lto.fk                # Cross-module call graph, bottom-up inliner, IPCP, devirt
│   ├── vectorize.fk          # Loop canonicalization, SCEV, SLP + AVX2 inner-loop vectorizer
│   ├── irc_regalloc.fk       # Iterated Register Coalescing (Chaitin-Briggs graph coloring)
│   └── post_sched.fk         # Target latency-aware post-RA list scheduler
├── hesh/
│   ├── size_opts.fk          # Cold-block outlining, shared epilogue thunks, strict rel8 layout
│   └── outliner.fk           # Suffix-array repeated machine-code sequence outliner
├── breech/
│   ├── vcode.fk              # VReg, PReg, OpConstraint, VInst, atomic flag forms
│   └── lower_x64.fk          # Backward intra-block pattern folding -> VCode
├── magneto/
│   ├── liveness.fk           # Padded bitsets calling AVX2 kernel + disjoint LiveRanges
│   ├── linear_scan.fk        # Wimmer-Franz walk, call splits, zero-mutation Edit stream
│   └── windmill.fk           # Lazy critical-edge splitting + O(M) linear Windmill cycle breaker
├── recoil/
│   ├── abi.fk                # System V AMD64, Win64, AAPCS64 register & shadow-space tables
│   └── frame_x64.fk          # Prologue/epilogue, stack alignment, Win64 XMM6-15, __chkstk, .xdata
├── muzzle/
│   ├── x64_enc.fk            # REX/VEX/ModRM/SIB encoder, unchecked cursor, jump relaxation
│   ├── spirv_enc.fk          # Flat u32 SPIR-V word emitter (for SALVO & FREAK GPU kernels)
│   ├── artifact.fk           # Universal ObjectArtifact schema
│   ├── elf_writer.fk         # ELF64 .o serializer
│   └── coff_writer.fk        # Windows PE/COFF .obj serializer
├── salvo/
│   ├── vulkan_rt.fk          # Minimal dynamic Vulkan Compute loader (no SDK build dep)
│   ├── superopt.fk           # GPU enumerative peephole superoptimizer kernel + host driver
│   ├── spgemm_alias.fk       # GPU Boolean SpGEMM whole-program points-to analysis
│   ├── tcn_solver.fk         # GPU parallel TCN/SAT constraint RA/scheduling kernel
│   └── equiv_sweep.fk        # GPU million-vector rewrite equivalence checker (for RANGE)
├── arch/x86_64/
│   ├── primer_linux_x64.s    # _start + SYS_exit_group
│   ├── primer_win64.s        # __chkstk 4KB guard-page prober
│   └── bitset_avx2.s         # AVX2 liveness sweep + BMI1 tzcnt/blsr helpers
├── primer/
│   └── runtime.fk            # i128 math, memcpy/memset, panic printer
├── range/
│   ├── diff_harness.fk       # Differential runner (all 5 shells vs LLVM/C) + ABI sentinels
│   ├── fuzzer.fk             # Pressure/windmill/flags/frame/aliasing/HE-VT fuzzers
│   └── reducer.fk            # Dominance-preserving ddmin IR crash minimizer
├── scope/
│   ├── main.fk               # `scope` CLI (ir, vcode, intervals, disasm, obj)
│   └── disasm_x64.fk         # Table-driven x86-64/SPIR-V disassembler sharing MUZZLE tables
├── fuse/
│   ├── resolve.fk            # Symbol resolution state machine + archive reader + LTO trigger
│   ├── icf.fk                # Safe Identical Code Folding (HESH / HEAT-FS)
│   ├── elf_link.fk           # ELF64 executable emitter + reloc patcher
│   ├── pe_link.fk            # PE32+ executable emitter + .idata IAT/ILT + .pdata/.xdata
│   └── incremental.fk        # 3-mode padding + mmap out.fuse_state + in-place patcher
├── igniter/
│   ├── interp.fk             # Tier 0 sandboxed .rgir interpreter (comptime)
│   └── jit.fk                # Tier 1 W^X executable slab loader
├── autoloader/
│   ├── patcher.fk            # Live process near-slab alloc, thread-safe 5B detour swap
│   └── watcher.fk            # File watcher + BLAKE3 diff driver + struct-layout guard
├── radar/
│   ├── sim.fk                # Cycle-accurate OoO pipeline simulator (ROB/ports/DSB)
│   └── uarch_tables.fk       # Zen 3/4/5, Golden Cove, Neoverse V2 resource models
├── magazine/
│   ├── cas_store.fk          # Local mmap BLAKE3 content-addressed ObjectArtifact store
│   └── p2p_swarm.fk          # UDP Bloom gossip + QUIC/TCP artifact sync + thermobaric RPC
└── boresight/
    ├── lifter_x64.fk         # SCOPE-backed x86-64 -> rgir SSA lifter for leaf C/Rust .o/.a
    └── verify_gate.fk        # CONDENSER + SALVO equivalence check before HEAT-FS LTO
```

---

## 2. Vertical-Slice Execution Checklist (Slice 0 → Slice 12)

Complete each slice end-to-end with green acceptance gates before touching the next.

### Slice 0: The Iron Skeleton (`ret 42`)
* [ ] Implement `rgir` packed handles, 32-byte `InstNode`, `Function` arena, and `.rgir` printer.
* [ ] Implement `CONDENSER::verify` (`E001–E012`) and CHK dominance + Euler tour.
* [ ] Implement MUZZLE minimal x86-64 encoder (`mov`, `push`, `pop`, `add`, `sub`, `ret`) + round-trip unit tests covering all 4 x86-64 encoding traps (`rsp/r12` SIB, `rbp/r13` disp8, `spl/bpl` REX `0x40`).
* [ ] Implement `ObjectArtifact` + COFF `.obj` (Windows) / ELF64 `.o` (Linux) disk writer.
* [ ] **Acceptance Gate:** Compile `fn @main() -> i32 { ret 42 }` → emit `.obj`/`.o` → link with system linker → executable returns exit code `42`.

### Slice 1: `SLAMFIRE` Complete Scalar Control Flow (`@sum_to` & Recursion)
* [ ] Implement `CONDENSER` RPO loop-contiguous layout + canonical BLAKE3 hasher.
* [ ] Implement `SLAMFIRE` 16-byte `ValueAssignment`, coarse liveness, two-address reuse, spill-at-merge, and deferred prologue/epilogue patching.
* [ ] Add ALU, bitwise, shifts, signed/unsigned division, `ICmp`+`CondBr`, `StackAddr`/`Load`/`Store`, and `Call` (Win64 32-byte shadow space + SysV ABI).
* [ ] Build **PRIMER** `_start` (Linux) and `__chkstk` (Windows) + ABI clobber sentinel harness.
* [ ] **Acceptance Gate:** `@sum_to(1000)`, recursive `fib(30)`, `quicksort` on a stack array, and external C `printf`/`puts` calls pass identically on Windows & Linux.

### Slice 2: `RANGE` & `SCOPE` Online (Safety Net Locked In)
* [ ] Wire FREAK's existing frontend IR lowering to emit `rgir` alongside LLVM IR.
* [ ] Build **RANGE** differential runner (`LLVM` vs `SLAMFIRE`) + targeted fuzzers.
* [ ] Build **RANGE** dominance-preserving IR reducer (Passes 1–7).
* [ ] Build **SCOPE** (`ir`, `disasm`, `obj` subcommands).
* [ ] **Acceptance Gate:** 10,000 fuzzed scalar/control-flow/ABI programs pass with zero mismatches against LLVM; intentionally injected bug shrinks from 400 lines to <10 lines automatically.

### Slice 3: Floats, SIMD & Stage 1–2 Self-Hosting (`SLAMFIRE`)
* [ ] Add `F32`/`F64` SSE2/AVX ops (`addsd`, `ucomisd`, `cvtsi2sd`, Win64 non-volatile `xmm6..15` saves) and basic 128-bit vector ops (`V4I32`, `V4F32`, `V2F64`).
* [ ] Add `CallIndirect`, `GlobalAddr`, `FuncAddr`, and `.rodata`/`.data`/`.bss` emission in MUZZLE.
* [ ] Run **Stage 0 → Stage 1 → Stage 2** FREAK bootstrap under `--backend=railgun --mode=slamfire`.
* [ ] **Acceptance Gate:** `BLAKE3(freakc_s1) == BLAKE3(freakc_s2)` (bit-identical self-hosting compiler!).

### Slice 4: `IGNITER` Tier 0 & Tier 1 (`comptime` + JIT)
* [ ] Implement IGNITER sandboxed `.rgir` interpreter (with instruction fuel & bounds checking).
* [ ] Implement IGNITER W^X JIT slab loader (`VirtualAlloc`/`mmap` + `mprotect`) executing SLAMFIRE `ObjectArtifact` bytes directly in RAM.
* [ ] **Acceptance Gate:** `comptime` functions execute identically under interpreter and W^X JIT.

### Slice 5: `APFSDS` (`--mode=apfsds`) — CONDENSER Opts + BREECH + MAGNETO + RECOIL
* [ ] Implement CONDENSER's 4 linear passes (fold, copy/block-arg prune, block merge, DCE).
* [ ] Implement **BREECH** (`VCode`, uniform `OpConstraint`, backward address folding, 3 atomic fused flag forms).
* [ ] Implement `bitset_avx2.s` and **MAGNETO** (disjoint `LiveInterval`s, Wimmer–Franz linear scan, call splits, zero-mutation `Edit` stream, lazy critical-edge split, $O(M)$ linear Windmill cycle breaker with `s2s_count` mixed-stack cycle handling).
* [ ] Implement **RECOIL** exact frame calculator + MUZZLE two-phase `rel8`/`rel32` jump relaxation + `scope vcode` / `scope intervals`.
* [ ] **Acceptance Gate:** 50,000 RANGE differential fuzz tests (including Register-Pressure Bomb and Windmill Swap Torture) pass identically vs. LLVM; Stage 3 self-host bit-identical.

### Slice 6: `FUSE` Native Linker (ELF64 + PE32+ + Incremental Patching)
* [ ] Implement FUSE symbol resolution state machine, GC-sections, and static archive (`.a`/`.lib`) extraction.
* [ ] Implement ELF64 executable writer + relocation patcher (x86-64).
* [ ] Implement PE32+ `.exe` writer + `.idata` IAT/ILT + `.pdata`/`.xdata` unwind tables + COFF relocation patcher.
* [ ] Implement 3-mode incremental linking (`out.fuse_state` + padded function slots + in-place patching).
* [ ] **Acceptance Gate:** Stage 4 self-host of `freakc` with **zero LLVM and zero external linker**; single-function edit relinks in <5 ms.

### Slice 7: `TRACER`, `HE-VT` & `HESH` (Debuggability, Safety & Size Shells)
* [ ] Emit DWARF v5 `.debug_line` + `.eh_frame` (Linux) and CodeView `DEBUG_S_LINES` (Windows) in **TRACER**.
* [ ] Implement **`HE-VT`** (`rgir` shadow-memory/redzone/overflow instrumentation + `primer_hevt.fk` runtime + stack canary in RECOIL).
* [ ] Implement **`HESH`** (cold-block outlining, shared epilogue thunks, suffix-array machine outliner, and FUSE safe-ICF).
* [ ] **Acceptance Gate:** `HE-VT` catches 100% of synthetic OOB/UAF/overflow detonation tests with exact `.fk:line` backtraces; `HESH` shrinks `freakc` binary size by ≥20% vs. `APFSDS`.

### Slice 8: `HEAT-FS` (`--mode=heat-fs` — Full-Spectrum Optimizer)
* [ ] Implement floating CFG-skeleton sea-of-nodes (unified GVN, LICM, rematerialization, algebraic simplification) + bounded hot-loop equality saturation.
* [ ] Wire **FUSE** `.rgbc` LTO merge into `HEAT-FS` bottom-up inliner, IPCP, and devirtualizer.
* [ ] Implement SCEV + SLP + AVX2 inner-loop auto-vectorizer (`V8I32`, `V8F32`, `V4F64`, VEX encoder in MUZZLE).
* [ ] Implement Iterated Register Coalescing (graph coloring) + latency-aware post-RA list scheduler.
* [ ] **Acceptance Gate:** 100,000 RANGE differential fuzz tests (including Vectorization & Aliasing Torture) pass with zero mismatches; matches or beats LLVM `-O3` on core FREAK microbenchmarks.

### Slice 9: `SALVO` GPU Compute Offload (`--gpu`) & MUZZLE SPIR-V
* [ ] Build minimal dynamic Vulkan Compute loader (`salvo/vulkan_rt.fk`) with zero SDK build dependency.
* [ ] Implement MUZZLE's flat `u32` SPIR-V emitter (`muzzle/spirv_enc.fk`) so FREAK compiles compute kernels natively.
* [ ] Implement the 4 **SALVO** GPU kernels: RANGE bitvector equivalence sweeps, `HEAT-FS` enumerative peephole superoptimizer, Boolean SpGEMM points-to alias analysis, and parallel TCN/SAT RA/scheduling solver.
* [ ] **Acceptance Gate:** SALVO compiles its own SPIR-V kernels from FREAK source; superoptimizer & SpGEMM pass CPU-vs-GPU bit-exact verification tests and beat multi-core CPU wall-clock time on large modules.

### Slice 10: AArch64 (`AAPCS64`) & `RIFLING` (Endgame)
* [ ] Add AArch64 BREECH/MUZZLE/PRIMER backend reusing `rgir`, CONDENSER, MAGNETO, `HEAT-FS`, `HESH`, and `HE-VT` unchanged.
* [ ] Add `--emit-rifling-meta` to FUSE and implement **RIFLING** Ext-TSP hot/cold block layout + call-graph function clustering from perf/LBR profiles.

---

### Slice 11: Extended Ordnance Rack (`TP`, `ILLUM`, `ATGM`, `CANISTER`, `APCBC`, `SMOKE`, `W48`)
* [ ] Wire **`TP`** (`--mode=tp`) early-exit check mode right after `CONDENSER::verify`.
* [ ] Implement **`ILLUM`** spanning-tree edge profiler + **`ATGM`** PGO weight consumer feeding `HEAT-FS` and `RIFLING`.
* [ ] Implement **`CANISTER`** CPUID/IFUNC/`.CRT$XCU` fat multi-versioning dispatch in BREECH + FUSE.
* [ ] Implement **`APCBC`** production hardening (`endbr64`/`bti`, stack-clash, selective canaries, PIE/RELRO) and **`SMOKE`** obfuscation (`CFF`, MBA, encrypted `.rodata`).
* [ ] Wire **`W48`** (`--mode=w48 --i-know-what-im-doing`) exhaustive SALVO GPU superopt + SMT equivalence prover + `-march=native` DSB loop alignment.
* [ ] **Acceptance Gate:** `ILLUM` → `ATGM` yields measurable speedup over plain `HEAT-FS` on `freakc` self-host; `CANISTER` dispatches cleanly across AVX2 and SSE2 fallback; `APCBC` passes `checksec`/CET audit; `W48` passes RANGE bit-exact differential suite.

---

### Slice 12: Flagship Power Subsystems (`AUTOLOADER`, `RADAR`, `MAGAZINE`, `BORESIGHT`) & Full 25-Shell Rack
* [ ] Implement composable `CompileConfig` (4 base tiers + `PassFlags` bitset) and remaining presets (`FLAK`, `DEPTH-CHARGE`, `CHAFF`, `DU`, `BUNKER-BUSTER`, `FLECHETTE`, `GRAPESHOT`, `MIRV`, `THERMOBARIC`, `MINEFIELD`, `STARSTREAK`, `SEAD`, `RODS-FROM-GOD`).
* [ ] Implement **`AUTOLOADER`** 5-byte NOP sleds, near-slab allocator, thread-safe atomic detour patching, and struct-layout guard.
* [ ] Implement **`RADAR`** cycle-accurate OoO CPU simulator (`scope radar`) and wire closed-loop schedule scoring into `HEAT-FS` / `W48`.
* [ ] Implement **`MAGAZINE`** local BLAKE3 CAS store + UDP Bloom-filter P2P LAN/mesh sync + `--mode=thermobaric` worker pool.
* [ ] Implement **`BORESIGHT`** external `.o`/`.a` leaf-function lifter into `rgir` + equivalence verification gate feeding `HEAT-FS` LTO.
* [ ] **Acceptance Gate:** `AUTOLOADER` hot-patches a running 60 FPS loop in <50 ms without dropping a frame; `RADAR` IPC predictions track real Zen/Intel hardware counters within ±10%; `MAGAZINE` hits >95% cache reuse on branch switch; `BORESIGHT` inlines a C static library helper directly into a vectorized FREAK loop.

---

## 3. Benchmaxxing Targets (How We Measure Victory)

| Metric | Target | Reference Baseline |
| :--- | :--- | :--- |
| **`SLAMFIRE` Compile Throughput** | **≥ 10× faster** than LLVM `-O0` | TPDE-LLVM benchmark (10–20×) |
| **`APFSDS` Compile Throughput** | **≥ 3–5× faster** than LLVM `-O2` | Cranelift / QBE tier |
| **`APFSDS` Runtime Performance** | Within **1.05–1.20×** of LLVM `-O2` | Self-hosted `freakc` compile benchmark |
| **`HEAT-FS` Runtime Performance** | **0.95–1.05×** of LLVM `-O3` (wins on hot loops) | Tight scalar/AVX2 benchmarks + Stage 5 self-host |
| **`HESH` Binary Size** | **≥ 20–30% smaller** than `APFSDS` | `-Oz` / embedded footprint target |
| **`HE-VT` Runtime Overhead** | **≤ 2.0×** runtime, **≤ 1.5×** RAM vs. `APFSDS` | ASan/UBSan parity with better diagnostics |
| **`FUSE` Incremental Relink (1 fn edit)** | **< 5 ms** end-to-end (compile + patch) | Wild / mold interactive target |
| **Toolchain Binary Size** | **< 12 MB** single freestanding `freakc` binary | vs. >200 MB LLVM static libs |
