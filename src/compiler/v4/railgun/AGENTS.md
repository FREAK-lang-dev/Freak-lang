# AGENTS.md — RAILGUN Compiler Backend (Subdirectory Scoped, v4 Canon)

> **Location:** `src/compiler/v4/railgun/AGENTS.md` (the bible's `compiler/railgun/` layout maps to this
> directory). The Master Bible v4 is in `bible/`, the status checklist is `RAILGUN_CHECKLIST.html`.
> This file extends—and does **not** replace—the repository root `AGENTS.md` for FREAK.

---

## 1. Non-Negotiable Hard Laws

1. **Zero Sneaky Fallbacks:** Never route through LLVM, shell out to `clang`/`gcc` for codegen, or emit C code as a shortcut to make a test pass. If an IR op, type, or ABI case is unsupported, emit an explicit diagnostic and fail loudly.
2. **Native FREAK V4 Core:** RAILGUN is written in **FREAK V4**, with targeted x86-64 / AVX2 assembly permitted only on proven hot paths (`MAGNETO` bitset liveness, `MUZZLE` encoding loops, `CONDENSER` BLAKE3 hashing).
3. **V4 Canon Only (No V1 Drift):**
   - **BANNED V1 NAME:** Never use `SABOT` in code, comments, flags, or benchmarks.
   - Use **`APFSDS`** for the `--release` optimizing tier.
   - Use **`MAGNETO`** for register allocation (linear scan + Windmill cycle breaker).
4. **Context Hygiene:** Never load all 14 documents (~164 KB) of Master Bible v4 into one session. Load only this file, the current status in `RAILGUN_CHECKLIST.html` (or target slice), and the **single subsystem spec** for the active task.
5. **One Slice, One Exit Gate:** Do not stub out future ordnance modes (`RODS-FROM-GOD`, `AUTOLOADER`, `BORESIGHT`, etc.) while working on foundational slices.

---

## 2. V4 Pipeline & Subsystem Contract

```text
FREAK V4 Frontend
  -> [ rgir ]       Flat 32-bit handle (u32) SSA arena (target: kill LLVM text bridge)
  -> [ CONDENSER ]  Verifier, BLAKE3 canonicalization, O(V+E) const-fold & DCE
  -> [ BREECH ]     Instruction selection & lowering (rgir -> target VCode)
  -> [ MAGNETO ]    AVX2 liveness, linear scan regalloc, O(M) Windmill cycle breaker
  -> [ RECOIL ]     SysV AMD64 + Win64 ABI framing, stack layout, prologue/epilogue
  -> [ MUZZLE ]     Raw x86-64 binary encoding (ELF64/COFF .o) & SPIR-V emission
  -> [ FUSE ]       Native linker (ELF64/PE32+ executables, zero external toolchain)
```

### Core Tiers
- **`SLAMFIRE` (`--fast`):** Ultra-fast dev builds, minimal passes, direct `MUZZLE` `.o` output.
- **`APFSDS` (`--release`):** Full optimizing pipeline (`CONDENSER` + `MAGNETO` + `BREECH` + `RADAR`).
- **`HEAT-FS` (`--heat-fs`):** GPU compute offload via `SALVO` + `MUZZLE` SPIR-V backend.
- **`HESH` (`--hesh`):** Hardened / code-size optimized builds.

### Support & Advanced Subsystems (Scheduled per Slice)
- **`RANGE`**: Differential testing (RAILGUN vs. LLVM), fuzzing, benchmarks, CI gates.
- **`RADAR`**: Out-of-order CPU pipeline simulator & instruction scheduler.
- **`MAGAZINE`**: BLAKE3 content-addressed P2P build cache swarm.
- **`AUTOLOADER`**: Live hot-patching & incremental function swap.
- **`BORESIGHT`**: Binary-to-`rgir` cross-language LTO lifter.

### Hard Algorithmic Invariants
- **`rgir`**: Flat arena arrays indexed by `u32` handles—zero pointer-chasing graphs.
- **`CONDENSER`**: Constant folding & DCE strictly $O(V + E)$.
- **`MAGNETO`**: Parallel-move resolution strictly $O(M)$ Rideau–Serpette–Leroy **Windmill** with explicit **mixed-stack edge safety** (register cycles, stack cycles, and mixed `reg <-> stack` chains without clobbering live values).
- **`MUZZLE`**: Direct raw x86-64 byte emission into ELF64/COFF `.o` containers—no external `as` once Slice 1 closes.

---

## 3. PR #452 Regression Floor

| Metric | RAILGUN (PR #452) | Clang `-O0` | Clang `-O2` | Primary Bottleneck |
| :--- | :--- | :--- | :--- | :--- |
| V4 Examples | **75 / 75 match LLVM** | Ref | Ref | Zero regressions allowed |
| RAILGUN Fixed Point | **Byte-identical** (15k IR / 45k asm) | — | — | Must stay byte-identical |
| V4 Compiler Self-Host | **677k IR -> matches Clang V4 on 75/75** | Ref | — | 194s vs 186s (~5% slower) |
| Runtime (`fib(32)` + Collatz `1..1M`) | **~1.9 s** | **1.2 s** | **0.95 s** | No regalloc (`MAGNETO`) |
| Compile (69 small examples) | **2.0 s** (+ ~2.0 s `as`) | **2.3 s** | **~4.0 s** | External `as` (`MUZZLE`) |
| Compile (RAILGUN 15k IR) | **0.58–0.70 s** (+ 0.2 s asm/link) | **0.10 s** | **0.83 s** | V4 `word` runtime |
| Compile (V4 677k IR) | **28 s** (+ 5.4 s `as`) | **5.8 s** | — | V4 `word` runtime + text IR |

---

## 4. FREAK V4 Anti-Quadratic Rules

Profiling PR #452 proved V4's `word` runtime dominates compile time (a Clang `-O2`-compiled RAILGUN ran at the exact same speed as a RAILGUN-compiled one).

1. **No Integer-Through-`word` Routing:** Store numeric IDs, offsets, register indices, and immediates as raw unboxed integers.
2. **Byte Offsets Over UTF-8 Scalar Counts:** Never call scalar counting or scalar-indexed slicing in hot loops—use byte offsets and ASCII fast paths. (Known V4 bug: `std/math.fk` end offset `3958` bytes vs `3956` scalars.)
3. **No $O(N^2)$ Scans or Gratuitous Clones:** Use flat `u32` tables, interned IDs, hash maps, or bitsets; pass handles/slices instead of cloning `word` buffers.
4. **Track Separation:** Keep sweeping V4 frontend optimizations (**Overdrive V4**) in separate PRs from RAILGUN backend slices unless a small primitive hook is strictly required.

---

## 5. Before Merging Any RAILGUN Change

`python -B -u src/compiler/v4/railgun/railgun_gate.py` covers 1, 2 and 4 (it is the CI gate);
`python -B -u src/compiler/v4/railgun/railgun_bench.py` prints the timings for 3.

Use the repo's normal PR flow—no special template required—just confirm four things before marking ready:
1. **75 / 75** V4 examples match LLVM output.
2. **Fixed-point self-host** stays byte-for-byte identical.
3. **Before/after timings** reported on `fib(32)` + Collatz and RAILGUN's 15k module.
4. **Zero fallbacks** added (no LLVM passes or C codegen shortcuts).
