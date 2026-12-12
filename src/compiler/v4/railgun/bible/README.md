# RAILGUN Master Engineering Bible (v4)

> **FREAK-lang Native Compiler Backend, Full Ordnance Rack & Freestanding Toolchain Specification**  
> Architecture: Multi-Mode Hybrid Backend (**FREAK** core + targeted **x86-64 / AVX2** assembly + **SALVO** Vulkan/SPIR-V GPU offload)  
> Target Platforms: x86-64 (Windows PE/COFF, Linux ELF64) first, AArch64 (AAPCS64) second, SPIR-V Compute (Vulkan) for SALVO & GPU kernels.

---

## The RAILGUN Ammunition Rack (25 Compilation Modes — Composable Tier + Flag Architecture)

| CLI Flag | Shell | Backronym / Philosophy | Target Use Case |
| :--- | :--- | :--- | :--- |
| **`--mode=slamfire`** | **SLAMFIRE** | Single-Pass Fused Burst | Sub-millisecond debug builds, `comptime`, IGNITER JIT (10–20× faster than LLVM `-O0`). |
| **`--mode=apfsds`** | **APFSDS** | **A**llocation **P**ass, **F**used **S**election & **D**ense **S**cheduling | Daily-driver release builds: lean linear scan, tight frames, fast compile times. |
| **`--mode=heat-fs`** | **HEAT-FS** | **H**igh-**E**xplosive **A**ggressive **T**ransform — **F**ull **S**pectrum | Max-speed benchmaxxing (`-O3` + LTO): sea-of-nodes, hot-loop equality saturation, auto-vectorization, graph-coloring RA, optional `--gpu` (**SALVO**). |
| **`--mode=hesh`** | **HESH** | **H**igh-**E**xplosive **S**quash **H**ead | Minimum binary footprint (`-Oz`): cold outlining, shared epilogues, strict `rel8` packing, ICF in FUSE. |
| **`--mode=he-vt`** | **HE-VT** | **H**igh-**E**xplosive **V**ariable **T**ime (Proximity Fuse) | Sanitizer builds: shadow-memory bounds/UAF/redzone traps, signed-overflow checks, stack canaries. |
| **`--mode=tp`** | **TP** | Target Practice (Inert Round) | Instant check-only (`rgir` + `CONDENSER::verify`); zero codegen, zero link. |
| **`--mode=illum`** | **ILLUM** | Illumination / Star Shell | Spanning-tree edge coverage & indirect-call profiling instrumentation. |
| **`--mode=atgm`** | **ATGM** | Gun-Launched Guided Missile | Profile-Guided Optimization (PGO) consuming `ILLUM` or LBR telemetry. |
| **`--mode=canister`** | **CANISTER** | M1028 Multi-Pellet Shotgun | Function Multi-Versioning (SSE2 / AVX2 / AVX-512 fat dispatch via `CPUID`). |
| **`--mode=apcbc`** | **APCBC** | Armor-Piercing Capped, Ballistic Capped | Low-overhead production hardening (CET/BTI CFI, stack-clash, canaries, PIE/RELRO). |
| **`--mode=smoke`** | **SMOKE** | White Phosphorus / Smoke Screen | Anti-RE obfuscation (CFG flattening, MBA transforms, encrypted `.rodata` strings). |
| **`--mode=w48`** | **W48** | 155mm Tactical Nuclear Shell | Exhaustive SALVO GPU superopt + SMT proofs + `-march=native` DSB uop-cache tuning. |
| **`--mode=flak`** | **FLAK** | Anti-Air Barrage | Thread Sanitizer (TSan): vector-clock data-race detection. |
| **`--mode=depth-charge`** | **DEPTH-CHARGE** | Anti-Submarine | Heap & memory leak profiler with alloc/free stack deltas. |
| **`--mode=chaff`** | **CHAFF** | Radar Countermeasure | Constant-time branchless crypto lowering (side-channel defense). |
| **`--mode=du`** | **DU** | Depleted Uranium Core | Ring-0 freestanding kernel/bootloader build (`-mcmodel=kernel`, no XMM/redzone). |
| **`--mode=bunker-buster`** | **BUNKER-BUSTER** | GBU-28 Penetrator | Deep static SMT symbolic verifier (proves bounds/null/overflow statically). |
| **`--mode=flechette`** | **FLECHETTE** | Micro-Dart Swarm | WASM32 / eBPF compact sandbox bytecode target. |
| **`--mode=grapeshot`** | **GRAPESHOT** | Scattershot Load | Cosmopolitan-style fat polyglot binary (single ELF64 + PE32+ executable). |
| **`--mode=mirv`** | **MIRV** | Multi-Warhead Reentry | Single-pass frontend → simultaneous multi-target cross-compile matrix. |
| **`--mode=thermobaric`** | **THERMOBARIC** | Fuel-Air Blast | Distributed LAN/mesh cluster compilation powered by `MAGAZINE` + `FUSE`. |
| **`--mode=minefield`** | **MINEFIELD** | Area Denial | Deterministic seed-reproducible chaos fault injection (OOM/`EINTR`/I/O errors). |
| **`--mode=starstreak`** | **STARSTREAK** | Laser-Guided 3-Dart | Deterministic record/replay time-travel debugging hooks. |
| **`--mode=sead`** | **SEAD** | Wild Weasel Interop | Auto-FFI binding emitter (C99 `.h` headers + `.NET`/C# `[LibraryImport]` shims). |
| **`--mode=rods-from-god`** | **RODS-FROM-GOD** | Orbital Kinetic Strike | Sealed hermetic bit-reproducible release + Ed25519/BLAKE3 provenance manifest. |

---

## Archive Manifest (14 Documents)

Read these documents in order—each locks down the binary/memory contracts consumed by the next layer.

| File | Scope | Key Contracts Locked Down |
| :--- | :--- | :--- |
| **`01_CORE_ARCHITECTURE_AND_HYBRID_STRATEGY.md`** | Master Overview | Full 5-shell firing rack, FREAK vs. x86-64/AVX2 vs. SALVO GPU boundaries, subsystem lineup, Stage 0→4 self-hosting bootstrap plan. |
| **`02_DEEP_DIVE_RGIR_AND_CONDENSER.md`** | Deep Dive #1 | Packed `u32` arenas, 32-byte `InstNode`, block-argument SSA invariants, Cooper–Harvey–Kennedy dominance + Euler timestamps, BLAKE3 canonical hashing, `E001–E012` verifier catalog, 4 linear passes, `.rgir` text grammar & `.rgbc` binary wire format. |
| **`03_DEEP_DIVE_SLAMFIRE_FAST_PATH.md`** | Deep Dive #1.5 | TPDE-inspired 3-pass fused single-pass codegen (`--mode=slamfire`), 16-byte `ValueAssignment` array, coarse block liveness, instant two-address reuse, spill-at-merge rules, deferred prologue/epilogue patching, worked `@sum_to` trace. |
| **`04_DEEP_DIVE_BREECH_AND_MAGNETO.md`** | Deep Dive #2 | `VCode` flat structures, uniform `OpConstraint` (`Any`, `Reg`, `Fixed`, `Reuse`), 3 atomic fused flag forms, AVX2+BMI1 liveness kernel, Wimmer–Franz linear scan with lifetime holes & call splits, zero-mutation `Edit` stream, lazy critical-edge splitting, linear-time $O(M)$ Windmill parallel-move cycle breaking. |
| **`05_DEEP_DIVE_RECOIL_MUZZLE_PRIMER.md`** | Deep Dive #3 | Win64 / System V AMD64 / AAPCS64 ABI tables & stack frames, MUZZLE raw x86-64 binary encoding (REX/ModRM/SIB/RIP-rel + jump relaxation + unchecked byte cursor + SPIR-V word emitter), PRIMER freestanding assembly (`_start`, Windows `__chkstk`, `i128` intrinsics, panic hooks), unified `ObjectArtifact` schema. |
| **`06_DEEP_DIVE_RANGE_AND_SCOPE.md`** | Deep Dive #4 | Differential fuzzing harness (RAILGUN vs. FREAK LLVM/C backends), type- and dominance-preserving IR crash reducer, SCOPE inspector (`.rgir` printer, `VCode` + live-interval visualizer, table-driven disassembler, ELF/PE header & relocation dumper). |
| **`07_DEEP_DIVE_FUSE_LINKER.md`** | Deep Dive #5 | Native ELF64 and PE32+/COFF linker pipeline, symbol resolution state machine, exact relocation patching formulas, Windows `.idata` IAT/ILT tables, Identical Code Folding (for HESH), LTO module merge hook (for HEAT-FS), and Wild-inspired 3-mode incremental linking. |
| **`08_DEEP_DIVE_IGNITER_TRACER_RIFLING.md`** | Deep Dive #6 | IGNITER dual-mode engine (`.rgir` interpreter + W^X JIT reusing MUZZLE bytes), TRACER minimal DWARF v5 / CodeView line tables & mandatory Win64 `.pdata`/`.xdata` unwind info, RIFLING post-link profile-guided hot-block layout optimizer. |
| **`09_IMPLEMENTATION_PLAN_AND_CHECKLIST.md`** | Action Plan | Complete vertical-slice build sequence (Slice 0 → Slice 10), FREAK repository module tree, per-slice acceptance tests, and benchmaxxing targets. |
| **`10_DEEP_DIVE_HEAT_FS_HESH_HE_VT.md`** | Deep Dive #7 | Full specs for **HEAT-FS** (floating sea-of-nodes + hot-loop equality saturation, whole-program LTO, SCEV + AVX2 auto-vectorization, Iterated Register Coalescing, post-RA list scheduling), **HESH** (machine outlining, shared epilogues, ICF, strict `rel8` packing), and **HE-VT** (1:8 shadow memory ASan, redzones, quarantine, overflow/alignment/UB traps). |
| **`11_DEEP_DIVE_SALVO_GPU_OFFLOAD.md`** | Deep Dive #8 | **SALVO** Vulkan Compute + SPIR-V offload engine: PCIe/warp-divergence boundary rules, the 4 GPU-accelerated compiler kernels (peephole superoptimizer, Boolean SpGEMM points-to alias analysis, parallel TCN/SAT constraint RA/scheduling, RANGE bitvector equivalence sweeps), plus MUZZLE's self-hosted SPIR-V emitter. |
| **`12_DEEP_DIVE_SPECIAL_ORDNANCE_MODES.md`** | Deep Dive #9 | Full 25-shell catalog & Composable `CompileConfig` (4 base tiers + orthogonal pass flags): **TP**, **ILLUM**, **ATGM**, **CANISTER**, **APCBC**, **SMOKE**, **W48**, plus **FLAK**, **DEPTH-CHARGE**, **CHAFF**, **DU**, **BUNKER-BUSTER**, **FLECHETTE**, **GRAPESHOT**, **MIRV**, **THERMOBARIC**, **MINEFIELD**, **STARSTREAK**, **SEAD**, and **RODS-FROM-GOD**. |
| **`13_DEEP_DIVE_AUTOLOADER_RADAR_MAGAZINE_BORESIGHT.md`** | Deep Dive #10 | Four flagship power subsystems: **AUTOLOADER** (50 ms live native hot-code reloading), **RADAR** (cycle-accurate OoO CPU pipeline simulator & auto-tuner), **MAGAZINE** (content-addressed P2P build cache swarm), and **BORESIGHT** (binary-to-`rgir` cross-language LTO lifter). |

---

## Core Design Principles (Non-Negotiable Invariants)

1. **Flat Arenas Over Pointer Graphs:** Every IR entity (`BlockId`, `InstId`, `ValueId`, `VReg`) is a 32-bit packed index into contiguous arrays. Zero per-node heap allocations.
2. **Right Shell for the Mission:** `SLAMFIRE` owns compile speed, `APFSDS` owns daily release throughput, `HEAT-FS` owns peak runtime speed, `HESH` owns binary size, and `HE-VT` owns memory/UB safety—all sharing one canonical `rgir` representation.
3. **Architecture Beats Hand Assembly & Blind GPU Offload:** ~95% of RAILGUN is written in clean, refactorable **FREAK**; raw **x86-64 / AVX2** assembly lives strictly in `railgun/arch/x86_64/` for PRIMER/bitset/cursor hot kernels; **SALVO** GPU offload fires strictly on branchless, massively parallel workloads inside `HEAT-FS` and `RANGE`.
4. **Correctness via Differential Oracle From Day 1:** FREAK's existing LLVM and C backends serve as ground truth inside **RANGE**. Every optimization, rewrite rule, and vectorizer pass must survive differential fuzzing and automatic crash reduction.
5. **Single Shared Binary Contract (`ObjectArtifact`):** **MUZZLE** produces one uniform in-memory `ObjectArtifact` consumed identically by disk writers (ELF/COFF), **SCOPE**, **FUSE**, and **IGNITER**.
