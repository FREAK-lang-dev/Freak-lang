# 01 — RAILGUN Core Architecture & Hybrid Implementation Strategy

## 1. Mission & Positioning

**RAILGUN** (**R**egister **A**llocation & **I**nstruction **L**owering for **G**eneral **U**niversal **N**ative-code) is FREAK-lang's self-hosted native compiler backend and freestanding toolchain ecosystem. It eliminates LLVM's multi-hundred-megabyte C++ dependency footprint and multi-second link/codegen latency while pairing natively with FREAK V4's query-based compilation engine.

---

## 2. Full Ecosystem Subsystem Lineup

### Core Compiler Pipeline (`railgun`)

| Subsystem | Role | Active Modes | Responsibility |
| :--- | :--- | :--- | :--- |
| **Railgun IR (`rgir`)** | Core SSA IR | All | Target-independent, scalar-only SSA IR using block arguments instead of `phi` nodes. |
| **CONDENSER** | Verifier & Light Opts | All | Structural/dominance/type verification (`E001–E012`), alpha-normalized canonical hashing, and $O(V+E)$ passes (RPO loop layout, constant folding, copy/block-arg pruning, DCE). |
| **SLAMFIRE** | Fused Fast Path | `--mode=slamfire` | TPDE-inspired single-pass codegen: fuses lowering, local register assignment, and byte emission directly into MUZZLE with zero `VCode` materialization. |
| **HE-VT Pass** | Proximity Sanitizer | `--mode=he-vt` | Instruments `rgir` loads, stores, stack slots, calls, and arithmetic with 1:8 shadow-memory redzone checks, quarantine poisoning, and integer overflow traps prior to lowering. |
| **HEAT-FS Engine** | Heavy Optimizer | `--mode=heat-fs` | Floating sea-of-nodes + bounded hot-loop equality saturation, whole-program LTO inlining/IPCP, SCEV + AVX2 auto-vectorization, Iterated Register Coalescing, post-RA scheduling. |
| **HESH Engine** | Size Compressor | `--mode=hesh` | Hot/cold outlining, repeated machine-sequence outlining, shared epilogue thunks, strict `rel8` layout, and FUSE Identical Code Folding (ICF). |
| **BREECH** | Instruction Selection | `apfsds`, `heat-fs`, `hesh`, `he-vt` | Lowers `rgir` into flat target-specific `VCode` with uniform per-operand constraints (`Any`/`Reg`/`Fixed`/`Reuse`) and atomic fused flag instructions. |
| **MAGNETO** | Liveness & RegAlloc | `apfsds`, `heat-fs`, `hesh`, `he-vt` | AVX2-accelerated liveness, Wimmer–Franz linear scan (`apfsds`/`hesh`/`he-vt`) or Iterated Register Coalescing (`heat-fs`), zero-mutation `Edit` stream, and Windmill cycle resolution. |
| **RECOIL** | Frame & ABI | `apfsds`, `heat-fs`, `hesh`, `he-vt` | Callee-saved register prologues/epilogues, 16-byte stack alignment, Win64 32-byte shadow space, non-volatile XMM saves, `__chkstk`, and `.pdata`/`.xdata` unwind records. |
| **MUZZLE** | Code & Object Emitter | All | Raw x86-64 / ARM64 / SPIR-V binary encoder with jump relaxation and unchecked byte cursor, emitting assembly text (`.s`, bootstrap) or `ObjectArtifact` (ELF64 / COFF / SPIR-V). |
| **SALVO** | GPU Compute Offload | `heat-fs --gpu`, `range --gpu` | Cross-vendor Vulkan Compute + SPIR-V offload engine for branchless superoptimization, Boolean SpGEMM points-to analysis, parallel constraint solving, and bitvector equivalence sweeps. |

### Parallel Freestanding Toolchain

| Subsystem | LLVM Equivalent | Build Priority | Responsibility |
| :--- | :--- | :--- | :--- |
| **PRIMER** | `compiler-rt` / `crt0` | **Phase 1 (Immediate)** | Bare-metal `_start`, Windows `__chkstk` 4 KB stack prober, `i128` software intrinsics, `memcpy`/`memset`, panic hooks, and `he-vt` shadow-memory runtime. |
| **RANGE** | `llvm-reduce` + Fuzzer | **Phase 1 (Immediate)** | Differential test harness (RAILGUN vs. FREAK LLVM/C backends), dominance-preserving IR crash minimizer, and SALVO rewrite equivalence verifier. |
| **SCOPE** | `llvm-objdump` / `llvm-dis` | **Phase 2 (Early)** | `.rgir` pretty-printer, `VCode` + live-interval visualizer, table-driven x86-64/ARM64/SPIR-V disassembler, ELF/PE header & relocation inspector. |
| **FUSE** | `lld` / `wild` / `mold` | **Phase 3 (Mid)** | Native ELF64 and PE32+/COFF linker with symbol resolution, relocation patching, Windows `.idata`, ICF (for HESH), LTO merge (for HEAT-FS), and 3-mode incremental patching. |
| **IGNITER** | `lli` / ORC JIT | **Phase 3 (Mid)** | Dual-mode in-memory execution: `.rgir` interpreter for `comptime`/macros and W^X JIT reusing MUZZLE bytes. |
| **TRACER** | `lldb` + DWARF/PDB | **Phase 4 (Late)** | Minimal DWARF v5 and CodeView line tables + `.eh_frame`/`.pdata` for stock debuggers (`gdb`/`lldb`/VS Code) plus optional DAP server. |
| **RIFLING** | `BOLT` | **Phase 5 (Endgame)** | Post-link binary layout rewriter using hardware perf/LBR profiles to colocate hot basic blocks in L1i cache. |
| **AUTOLOADER** | Live++ / Erlang Hot-Swap | **Phase 4 (Power)** | Live native hot-code reloader patching changed functions via 5-byte NOP sleds & near-slab `jmp rel32` in <50 ms. |
| **RADAR** | `llvm-mca` + Auto-Tuner | **Phase 4 (Power)** | Cycle-accurate out-of-order CPU pipeline simulator (Zen/Golden Cove/Neoverse) feeding `SCOPE`, `HEAT-FS`, and `W48`. |
| **MAGAZINE** | `sccache` / Bazel CAS | **Phase 4 (Power)** | Content-addressed BLAKE3 disk + P2P mesh build cache swarm powering instant branch switches and `--mode=thermobaric`. |
| **BORESIGHT** | Cross-Lang ThinLTO | **Phase 5 (Endgame)** | Binary-to-`rgir` lifter decoding hot leaf C/Rust `.o`/`.a` functions into `HEAT-FS` for zero-Clang cross-FFI inlining. |

---

## 3. Core Five-Shell Firing Pipeline *(+ 20 Composable Extended Shells in Doc 12)*

```text
                       FREAK V4 Frontend (Query Engine)
                                      │
                                      ▼
                            [ Railgun IR (rgir) ]
                                      │
                                      ▼
                          [ CONDENSER: Verify + Hash ]
                             (Skip if Query Cache Hit)
                                      │
        ┌───────────────┬─────────────┼──────────────┬───────────────┐
        │ --slamfire    │ --he-vt     │ --apfsds     │ --hesh        │ --heat-fs
        ▼               ▼             ▼              ▼               ▼
   [ SLAMFIRE ]   [ HE-VT Instr ] [ CONDENSER ] [ CONDENSER ]  [ FUSE LTO Merge ]
   1. Coarse Live  Shadow Checks   4 Linear Opts Size-Safe Opts      │
   2. Fused 1-Pass Overflow Traps       │            │               ▼
   3. Patch Frame       │               │            │       [ HEAT-FS Engine ]
        │               └───────┬───────┴─────┬──────┘        Sea-of-Nodes + EqSat
        │                       │             │               SCEV + AVX2 Vectorize
        │                       ▼             │               (Optional SALVO GPU)
        │              [ BREECH -> VCode ] ◄──┴──────────────────────┘
        │                       │
        │                       ▼
        │          [ MAGNETO (Lin. Scan / IRC) ]
        │             (HESH: Machine Outliner)
        │             (HEAT-FS: Post-RA Sched)
        │                       │
        │                       ▼
        │             [ RECOIL (ABI Frame) ]
        │                       │
        └───────────┬───────────┘
                    ▼
       [ MUZZLE: x86-64 / ARM64 / SPIR-V ]
                    │
                    ▼
           [ ObjectArtifact ]
     ┌──────────────┼──────────────┐
     ▼              ▼              ▼
[ FUSE Linker ] [ IGNITER ]   [ SCOPE ]
```

---

## 4. The Speed-Demon Hybrid Split (FREAK + Assembly + Vulkan/SPIR-V)

RAILGUN allocates each compute tier strictly to the hardware it dominates:

### Tier A: ~94% Pure FREAK (Core Compiler & Linker)
* All `rgir` arenas, `CONDENSER`, `SLAMFIRE`, `BREECH`, `MAGNETO`, `RECOIL`, `HEAT-FS` high-level transforms, `HESH`, `HE-VT`, `FUSE`, `IGNITER`, `RANGE`, and `SCOPE`.
* **Zero-allocation arena discipline:** Reuse scratch buffers across functions in a per-thread `CompilerCtx` (`ctx.clear_for_next_fn()`) so compiling 10,000 functions performs near-zero OS heap allocations.

### Tier B: ~3% Raw x86-64 / AVX2 Assembly (`railgun/arch/x86_64/`)
Strictly isolated behind thin, pure, unit-testable `extern` kernels:
1. **`primer_linux_x64.s` & `primer_win64.s`:** Linux `_start`, Windows `__chkstk` 4 KB guard-page prober, raw syscall stubs, and panic trap handlers.
2. **`bitset_avx2.s`:** 256-bit AVX2 liveness fixed-point sweep (`vmovdqu` / `vpandn` / `vpor` / `vptest`) plus BMI1 scalar register-bank masks (`tzcnt` / `blsr` / `popcnt`).
3. **MUZZLE Unchecked Byte Cursor:** Pre-reserves `block.inst_count * 15` bytes once per block so the inner emission loop writes bytes through raw pointers with zero per-byte bounds checks.

### Tier C: ~3% Vulkan Compute / SPIR-V (`SALVO` GPU Offload)
**(Also drives `--mode=w48` exhaustive superoptimization — see Docs 11 & 12.)**
* **NEVER invoked in `SLAMFIRE`, `APFSDS`, `HESH`, or `HE-VT`** (PCIe dispatch latency of 50–150 µs exceeds entire CPU function compile times!).
* **Strictly gated behind `HEAT-FS --gpu` and `RANGE --gpu`** for four branchless, throughput-bound workloads: enumerative peephole superoptimization, Boolean SpGEMM whole-program points-to analysis, parallel TCN/SAT register-allocation/scheduling search, and million-vector rewrite equivalence verification.
* Eventually **self-compiled from FREAK source** via MUZZLE's SPIR-V backend—zero CUDA, zero GLSL toolchain.

---

## 5. Self-Hosting Bootstrap Plan (FREAK V4 → RAILGUN)

Because FREAK V4 already possesses a working LLVM `IRBuilder` backend (and C backend), RAILGUN bootstraps cleanly with **RANGE** as an automatic correctness oracle at every stage:

| Stage | Compiler Used | Backend Flag | Output Artifact | Verification Gate |
| :--- | :--- | :--- | :--- | :--- |
| **Stage 0** | Existing `freakc` (LLVM) | `--backend=llvm` | `freakc_s0` | Unit tests for `rgir`, CONDENSER, MUZZLE x86-64 traps pass. |
| **Stage 1** | `freakc_s0` | `--backend=railgun --mode=slamfire` | `freakc_s1` | **RANGE** diffs `freakc_s0` vs `freakc_s1` across entire FREAK test suite. |
| **Stage 2** | `freakc_s1` | `--backend=railgun --mode=slamfire` | `freakc_s2` | **Determinism Lock:** `BLAKE3(freakc_s1) == BLAKE3(freakc_s2)`. |
| **Stage 3** | `freakc_s2` | `--backend=railgun --mode=apfsds` | `freakc_s3` | `freakc_s3` self-hosts bit-identically; benchmark vs. LLVM `-O2`. |
| **Stage 4** | `freakc_s3` | `--backend=railgun --mode=apfsds --linker=fuse` | Zero-LLVM Toolchain | Self-host `freakc` with zero LLVM and zero system linker. |
| **Stage 5** | `freakc_s4` | `--backend=railgun --mode=heat-fs --gpu` | Peak Benchmaxx Binary | Self-host under `HEAT-FS` + `SALVO` verified by `HE-VT` and `RANGE`. |

---

## 6. Cross-Cutting Invariants (Every Subsystem Must Obey)

1. **Deterministic Output Always:** Never iterate over randomized hash maps when emitting symbols, relocations, sections, or blocks. Always iterate over dense arena indices or RPO arrays so Stage 1 == Stage 2 bit-for-bit.
2. **Thread-Safe Per-Function Compilation:** Every function's `Function`, `VCode`, and `MuzzleBuf` arenas are independent after frontend lowering, compiling in parallel across CPU cores before merging into `ObjectArtifact`.
3. **Reserved Scratch Registers:** `r11` / `xmm15` (x86-64) and `x16` / `v31` (AArch64) are permanently excluded from MAGNETO's allocatable set. (On Win64, RECOIL saves/restores `xmm15` in the prologue/epilogue whenever any instruction or move touches `xmm15`.)
