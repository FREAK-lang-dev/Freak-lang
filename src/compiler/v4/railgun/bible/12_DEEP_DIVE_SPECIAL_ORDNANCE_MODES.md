# 12 — Deep Dive #9: Extended Ordnance Rack (`TP`, `ILLUM`, `ATGM`, `CANISTER`, `APCBC`, `SMOKE` & `W48`)

Beyond the five core firing modes (`SLAMFIRE`, `APFSDS`, `HEAT-FS`, `HESH`, `HE-VT`), RAILGUN's extended ammunition rack covers every production, telemetry, security, multi-ISA, and extreme superoptimization workflow under one unified `rgir` / `VCode` / `FUSE` pipeline.

---

## 1. `TP` — Target Practice / Inert Check-Only Mode (`--mode=tp`)

* **Purpose:** Instant type/borrow/IR verification (`cargo check` equivalent) with zero codegen and zero linking.
* **Pipeline:** `FREAK Frontend → rgir → CONDENSER::verify (E001–E012) → Canonical Hash Update → STOP`.
* **Why It Matters:** Powers sub-20 ms IDE diagnostics (`freak-lsp`) and CI syntax/IR gates without allocating `VCode` or touching disk artifacts.

---

## 2. `ILLUM` — Illumination Shell (`--mode=illum` — Coverage & Profile Capture)

* **Purpose:** Instruments basic-block edges and indirect call sites to collect deterministic execution profiles and fuzz-coverage bitmaps.
* **Pipeline Position:** Runs directly on `rgir` immediately after `CONDENSER` (and before `SLAMFIRE` or `APFSDS` lowering).
* **Instrumentation Strategy:**
  1. **Spanning-Tree Edge Profiling (Knuth–Stevenson):** Compute a maximum spanning tree over the CFG and insert `u64` counter increments (`add qword ptr [rip + counter_i], 1`) **only on non-tree edges**—reducing profiling overhead by ~40–60% while reconstructing exact counts for every block and edge offline.
  2. **Value Profiling (Indirect Calls):** Attach a tiny 4-slot top-K target cache on `CallIndirect` sites to record hot callee addresses for `ATGM` devirtualization.
  3. **PRIMER Profile Sink:** On process exit (`atexit` / `_start` epilogue), dumps raw counter arrays plus function `canonical_hash` headers into `railgun.illum` (binary flat file).
  4. **RANGE Integration:** Supports `--illum=afl` mode emitting an 64 KB edge-hash coverage bitmap for coverage-guided fuzzing.

---

## 3. `ATGM` — Gun-Launched Guided Missile (`--mode=atgm=<file.illum|perf.data>` — PGO)

* **Purpose:** Profile-Guided Optimization combining `HEAT-FS` with real execution telemetry from `ILLUM` or hardware Intel LBR / AMD BRS (`perf.data`).
* **Hash-Matched Resilience:** Matches profile records to functions by `(symbol_name, canonical_hash)` first, falling back to fuzzy CFG block-count matching if minor edits occurred since profiling.
* **Four Profile-Guided Overrides:**
  1. **Branch Weights & Block Layout:** Annotates every `CondBr` with exact taken/not-taken probabilities, flipping jump polarity so hot paths are zero-cycle fallthroughs and marking zero-hit blocks `cold_hint = true` (moved to `.text.cold`).
  2. **Hot-Callsite Inlining & Speculative Devirtualization:** Multiplies `HEAT-FS`'s inline threshold by `4×` on hot edges (`count > P95`) and inserts guarded direct calls (`if callee == hot_target { direct_call } else { indirect_call }`) from `ILLUM` value profiles.
  3. **Profile-Weighted Spilling (MAGNETO / IRC):** Replaces static `10^loop_depth` spill heuristics with exact measured execution counts—guaranteeing cold paths absorb all spills.
  4. **Automatic `RIFLING` Handoff:** Passes edge weights directly into FUSE's `.railgun.rifling` metadata for post-link Ext-TSP + HFSort call-graph clustering.

---

## 4. `CANISTER` — Multi-Pellet Fat Dispatch (`--mode=canister`)

* **Purpose:** Automatic Function Multi-Versioning (FMV) inside a single portable executable—shipping scalar compatibility and AVX2/AVX-512 peak speed simultaneously without breaking older CPUs.
* **Trigger:** Functions annotated `@multiversion` or loops vectorized by `HEAT-FS` auto-vectorization.
* **Mechanism:**
  1. Compiles the target function once per requested ISA pellet (e.g., `foo__v1` baseline SSE2, `foo__v3` AVX2+FMA+BMI2, `foo__v4` AVX-512F/BW/VL).
  2. **FUSE Dispatch Table (`IFUNC` / Init Resolver):**
     * **Linux ELF64:** Emits a standard `STT_GNU_IFUNC` resolver (or `.init_array` function pointer table for static musl/freestanding binaries) querying `cpuid` + `xgetbv` (verifying OS `XCR0` YMM/ZMM save state!) once at startup.
     * **Windows PE32+:** Emits a `.CRT$XCU` early constructor populating a read-mostly jump pointer table (`jmp qword ptr [rip + __canister_slot_foo]`), patched once before `freak_main`.
  3. **Zero per-call branching overhead** after startup initialization (single indirect jump or direct GOT slot call).

---

## 5. `APCBC` — Armor-Piercing Capped, Ballistic Capped (`--mode=apcbc` — Production Hardening)

* **Purpose:** Low-overhead (<3–5%) production exploit mitigation—designed for shipped binaries (unlike dev-only `HE-VT`, which carries ~2× shadow-memory overhead).
* **Hardening Layers:**
  1. **Hardware Control-Flow Integrity (CFI):** Emits `endbr64` (`F3 0F 1E FA`) landing pads at every address-taken function entry and indirect branch target (Intel CET / AMD Shadow Stack compatible), plus ARM64 `bti c` + Pointer Authentication (`paciasp` / `autiasp`).
  2. **Strict Stack-Clash Protection:** Inserts 4 KB touch probes on *both* Linux and Windows whenever any static or dynamic stack allocation exceeds `4096` bytes.
  3. **Randomized Stack Canaries (Selective):** Protects every function with addressable stack buffers or indirect stores using a per-process TLS guard (`fs:[0x28]` Linux / `__security_cookie` Win64).
  4. **Register Zeroing on Return (`--zero-caller-regs`):** Zeroes volatile GPRs/XMMs before `ret` on `@secret` / crypto functions to kill ROP gadgets and stack/register secret leakage.
  5. **FUSE Hardened Link Defaults:** Forces PIE / ASLR (`DYNAMIC_BASE | HIGH_ENTROPY_VA`), `NX_COMPAT` / `PT_GNU_STACK (RW)`, `BIND_NOW` + full `RELRO`, and strips local symbol tables.

---

## 6. `SMOKE` — Smoke Screen (`--mode=smoke` — Obfuscation & Anti-RE)

* **Purpose:** Optional anti-tamper / anti-reverse-engineering compilation pass for DRM, anti-cheat, or proprietary binaries.
* **IR & VCode Transforms (Gated Strictly to `--mode=smoke`):**
  1. **Control-Flow Flattening (CFF):** Converts CFG blocks of annotated `@obscure` functions into a single state-machine dispatcher loop driven by an encrypted state register (`state = state ^ key_i`), obscuring natural loop/if structure in decompilers.
  2. **Mixed Boolean-Arithmetic (MBA) Substitution:** Replaces simple linear identities (`a + b`, `a ^ b`) with algebraically equivalent non-linear MBA expressions verified against `RANGE` (e.g., `a + b = (a ^ b) + 2*(a & b)`).
  3. **Compile-Time `.rodata` String Encryption:** XOR/ChaCha-encrypts static string literals at compile time and injects tiny inline stack-decryption stubs at first use (wiped immediately after scope exit).
  4. **Symbol & Metadata Stripping:** Strips all internal symbol names, `.debug_line`, and `.railgun.rifling` metadata in FUSE, replacing internal exports with opaque hashes.

---

## 7. `W48` — Tactical Nuclear Artillery Shell (`--mode=w48 --i-know-what-im-doing`)

* **Purpose:** Maximum theoretical machine-code optimality with zero regard for compile time, power consumption, or CPU portability. Built strictly for microbenchmarking, crypto/math kernel discovery, and bragging rights.
* **Requirements:** Active Vulkan GPU (**SALVO**), local SMT solver hook (`z3` / internal bitvector solver), and host-native CPU target (`-march=native`).
* **Pipeline:**
  1. Runs full **`HEAT-FS`** + **`ATGM`** (if profile provided) + **`SALVO`** Boolean SpGEMM alias analysis.
  2. **Unbounded Superoptimization:** Feeds *every* pure basic-block slice (not just hot inner loops) into **SALVO**'s GPU enumerative superoptimizer up to depth $L = 6$, proving every winning rewrite mathematically via SMT equivalence before splicing.
  3. **Exact Optimal RegAlloc & Scheduling:** Runs **SALVO**'s parallel TCN/SAT constraint solver with extended iteration budget on every loop nest to reach provably minimal spill/copy cost.
  4. **Micro-Architecture Native Tuning:** Locks `-march=native` (exact host AVX2/AVX-512/BMI2/ADX/FMA extensions), aligns hot loop headers to exact decoded-stream-buffer (DSB / uop-cache) 32-byte/64-byte boundaries, and avoids JCC erratum 32-byte boundary crossings.
* **Safety Disclaimer:** Binaries emitted by `W48` embed a startup `CPUID` feature-mask assertion in `PRIMER` so they exit with a clear `"Compiled with W48 for <Host CPU>; missing ISA flags"` error instead of a cryptic `SIGILL` if copied to another machine.


---

## 8. Composable Pipeline Architecture (Zero Combinatorial Bloat)

Internally, RAILGUN **never** implements 25 separate copy-pasted compiler pipelines. Every `--mode=<shell>` flag is a validated CLI preset that desugars into a single flat **`CompileConfig`** struct composed of **1 Base Backend Tier + Orthogonal Pass Flags**:

```rust
enum BaseTier { CheckOnly, Slamfire, Apfsds, HeatFs, Hesh }

bitflags! {
    struct PassFlags: u32 {
        const HE_VT         = 1 << 0;  // 1:8 shadow ASan + overflow traps
        const FLAK          = 1 << 1;  // Vector-clock ThreadSanitizer (TSan)
        const DEPTH_CHARGE  = 1 << 2;  // Heap alloc/free leak tracker
        const ILLUM         = 1 << 3;  // Spanning-tree edge + value profiling
        const ATGM          = 1 << 4;  // PGO profile consumer (ILLUM / LBR)
        const CANISTER      = 1 << 5;  // CPUID / IFUNC / .CRT$XCU multi-versioning
        const APCBC         = 1 << 6;  // Prod CFI (endbr64/bti), stack-clash, PIE/RELRO
        const CHAFF         = 1 << 7;  // Constant-time branchless crypto lowering
        const SMOKE         = 1 << 8;  // CFF, MBA, encrypted .rodata, symbol strip
        const DU_KERNEL     = 1 << 9;  // Ring-0 freestanding (-mcmodel=kernel, no redzone/XMM)
        const BUNKER_BUSTER = 1 << 10; // Static SMT call-graph bounds/null verification
        const MINEFIELD     = 1 << 11; // Deterministic chaos fault injection (OOM/EINTR/IO)
        const STARSTREAK    = 1 << 12; // Deterministic replay hooks (rdtsc/rng/thread sched)
        const SEAD_FFI      = 1 << 13; // Auto-emit C headers + .NET/PInvoke FFI shims
        const RODS_HERMETIC = 1 << 14; // Strip host paths/timestamps + BLAKE3 provenance
        const SALVO_GPU     = 1 << 15; // Enable Vulkan Compute GPU offload
        const W48_NUCLEAR   = 1 << 16; // Exhaustive GPU superopt + SMT + -march=native DSB
        const HOT_PATCHABLE = 1 << 17; // 5-byte AUTOLOADER prologue sleds
        const BORESIGHT_LTO = 1 << 18; // Lift external C/Rust .o/.a leaf fns into rgir LTO
    }
}

enum TargetMatrix { NativeSingle, FlechetteWasmEbpf, GrapeshotPolyglotElfPe, MirvAllTargets }
enum BuildTransport { Local, MagazineCache, ThermobaricCluster }
```

Users can either fire a named preset (`--mode=apcbc`) or compose flags directly (`--tier=heat-fs --pass=canister,apcbc,sead`) with automatic conflict checking (e.g., rejecting `DU_KERNEL + HE_VT` or `CHAFF + SMOKE`).

---

## 9. Extended Ordnance Shells (#13 – #25)

| # | CLI Preset | Underlying `CompileConfig` | Core Technical Mechanism |
| :-: | :--- | :--- | :--- |
| **13** | **`--mode=flak`** | `Apfsds + FLAK` | **Thread Sanitizer (TSan):** Instruments atomic/non-atomic memory accesses with per-thread vector clocks and shadow state cells to catch data races deterministically. |
| **14** | **`--mode=depth-charge`** | `Slamfire + DEPTH_CHARGE` | **Heap & Leak Profiler:** Wraps PRIMER allocator hooks with lock-free stack-trace capture and exit-time live-allocation delta reports. |
| **15** | **`--mode=chaff`** | `Apfsds + CHAFF` | **Constant-Time Crypto Mode:** Bans secret-dependent branches/table lookups (`@secret` taint tracking in `rgir`), lowers all conditional selects strictly to branchless `cmov`/bitwise masks, and disables timing-leaking div/early-exit optimizations. |
| **16** | **`--mode=du`** | `Apfsds + DU_KERNEL` | **Ring-0 Kernel / Bootloader Build:** Disables OS CRT (`PRIMER` minimal only), disables SSE/AVX/XMM implicitly (preserving kernel FPU state), bans Red Zone, supports `-mcmodel=kernel` high-half virtual addressing and inline interrupt/CSR intrinsics. |
| **17** | **`--mode=bunker-buster`** | `CheckOnly + BUNKER_BUSTER` | **Deep Static Symbolic Verifier:** Translates `rgir` functions into bounded bitvector SMT queries along call graphs to mathematically prove array bounds, non-null dereferences, and zero signed overflow before emitting native code. |
| **18** | **`--mode=flechette`** | `Apfsds + FlechetteWasmEbpf` | **WASM32 / eBPF Sandbox Target:** Alternate MUZZLE emitters lowering structured `rgir` directly into compact WebAssembly (`.wasm`) or verified Linux eBPF bytecode. |
| **19** | **`--mode=grapeshot`** | `Apfsds + GrapeshotPolyglotElfPe` | **Fat Polyglot Binary (Cosmopolitan-Style):** FUSE emits a single self-bootstrapping executable header valid as both a Windows PE32+ `.exe` and a Linux ELF64 binary (via stubbed `MZ` header / shell bootstrap + dual-ABI PRIMER dispatch table). |
| **20** | **`--mode=mirv`** | `Apfsds + MirvAllTargets` | **Single-Pass Cross-Compile Matrix:** Runs frontend parsing, borrow checking, and `CONDENSER` **once**, then fans the shared `rgir` out concurrently to x86-64 Linux, x86-64 Windows, AArch64, and SPIR-V backends in one invocation. |
| **21** | **`--mode=thermobaric`** | `HeatFs + ThermobaricCluster` | **LAN Distributed Compilation:** Streams content-addressed `.rgbc` functions across idle worker nodes via **`MAGAZINE`**'s P2P mesh, collects returned `ObjectArtifact`s, and links locally in `FUSE`. |
| **22** | **`--mode=minefield`** | `Slamfire + MINEFIELD` | **Chaos Fault-Injection Build:** Injects deterministic PRNG-seeded failure gates into allocator, file I/O, and syscall wrappers (OOM, `EINTR`, short reads/writes) reproducible via a single `--seed=0x...` flag. |
| **23** | **`--mode=starstreak`** | `Slamfire + STARSTREAK` | **Deterministic Record/Replay:** Intercepts `rdtsc`, OS RNG, clock syscalls, and thread lock acquisitions into a ring log for bit-exact time-travel debugging in `TRACER`. |
| **24** | **`--mode=sead`** | `Apfsds + SEAD_FFI` | **Auto-FFI Binding Emitter:** Inspects exported `rgir` module signatures and ABI layouts to automatically emit clean C99 `.h` headers and zero-boilerplate C# / `.NET` `[LibraryImport]` P/Invoke bindings alongside the compiled `.dll`/`.so`. |
| **25** | **`--mode=rods-from-god`** | `HeatFs + RODS_HERMETIC` | **Sealed Hermetic Release:** Scrubs absolute source paths, build timestamps, and host env metadata; enforces deterministic section/symbol ordering; emits an Ed25519-signed BLAKE3 provenance manifest alongside the bit-reproducible binary. |
