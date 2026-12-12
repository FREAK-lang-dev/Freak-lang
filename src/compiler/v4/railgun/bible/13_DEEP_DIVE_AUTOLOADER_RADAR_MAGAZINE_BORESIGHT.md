# 13 — Deep Dive #10: `AUTOLOADER`, `RADAR`, `MAGAZINE` & `BORESIGHT`

These four high-leverage subsystems snap directly onto RAILGUN's existing primitives (`CONDENSER` BLAKE3 canonical hashes, `FUSE` padded slots, `MUZZLE` encoders, `SCOPE` decoders, and `HEAT-FS` LTO)—turning RAILGUN from a standalone compiler into a complete live-reloading, cycle-simulated, swarm-cached, cross-language-optimizing platform.

---

## 1. `AUTOLOADER` — Native Live Hot-Code Reloading

Reloads compiled native functions inside a running process in **< 50 ms** with zero restart and zero lost heap/game/UI state (Live++ / Erlang hot-swap semantics for native FREAK binaries).

### 1.1 Compiler Contract (`--pass=hot-patchable`)
* **5-Byte Patchable Prologue Sled:** Every function starts with a 5-byte NOP sled (`0F 1F 44 00 00`) aligned so bytes `0..8` never cross a 64-byte cache line (enabling lock-free atomic 8-byte patch writes on x86-64).
* **Stable Global Anchors:** Global `.data` and `.bss` symbols are pinned to fixed addresses inside the initial process image; hot-reloaded functions always bind global references directly to the live process's existing addresses rather than duplicating static state.
* **Sidecar Live Map:** `FUSE` writes a lightweight live symbol table (`app.autoloader_map`) mapping `(symbol_name → live_rva, canonical_hash[16])`.

### 1.2 Live Patching Protocol (On File Save)
1. **Incremental Hash Diff:** FREAK frontend re-lowers modified files to `rgir`; `CONDENSER` hashes each function. Only functions whose `canonical_hash` changed enter `SLAMFIRE → MUZZLE`.
2. **Near-Code Slab Allocation:** `AUTOLOADER` attaches to the running target PID (or communicates over an embedded local IPC pipe inside `PRIMER`) and allocates a fresh `RW` slab **within ±2 GB** of the original `.text` section (`VirtualAlloc2` with `MEM_ADDRESS_REQUIREMENTS` on Windows / `mmap` hint scan on Linux) so 5-byte `jmp rel32` jumps always reach!
3. **In-Memory Relocate & W^X Flip:** Patch all internal/external relocations in the new function bytes (pointing calls to unchanged functions/globals at their existing live VAs), copy bytes into the slab, and flip permissions to `RX` (`VirtualProtect` / `mprotect` + `FlushInstructionCache`).
4. **Safe Atomic Detour Swap:**
   * Briefly pause target threads (`SuspendThread` on Win64 / signal barrier on Linux) and inspect every thread's `RIP` to confirm no thread is executing inside the 5-byte prologue window being overwritten.
   * Atomically overwrite the old function's 5-byte NOP sled with `E9 <rel32_to_new_fn>` (using a single aligned `u64` store preserving bytes `5..7`).
   * Resume all threads. Next call into that function immediately executes the new code!
5. **Struct Layout Guard:** If a hot edit changes a struct's byte size or field offsets, `AUTOLOADER` detects the layout hash mismatch and warns cleanly ("Data layout changed — full restart required") instead of silently corrupting heap memory.

---

## 2. `RADAR` — Cycle-Accurate CPU Pipeline Simulator & Auto-Tuner

Benchmaxxing without root PMU access or noisy OS jitter. **RADAR** embeds a lightweight `llvm-mca`-style out-of-order CPU pipeline simulator directly inside `railgun` and `SCOPE`.

### 2.1 Microarchitecture Model Tables (`railgun/radar/uarch/`)
Compact declarative tables per CPU family (**AMD Zen 3 / Zen 4 / Zen 5**, **Intel Golden Cove / Lion Cove**, **ARM Neoverse V2**) specifying:
* **Frontend:** Fetch width, DSB uop-cache line size (32B/64B) & entry limits, Decode/Dispatch width (e.g., 6 uops/cycle on Zen 3/4, 8 on Zen 5).
* **Out-of-Order Engine:** ROB size, Integer/FP PRF register counts, Load/Store queue sizes, and unified/split scheduler port masks (`ALU0..3`, `AGU0..2`, `FMA0..1`, `FP_ADD`, `BR`).
* **Per-`VInst` Resource Descriptor:** `(uop_count, latency_cycles, reciprocal_throughput, port_bitmask)` shared directly with `HEAT-FS`'s post-RA list scheduler.

### 2.2 Standalone Inspector (`scope radar`)
Simulates 100 iterations of any `VCode` or disassembled hot loop and outputs:
* **Estimated IPC, Cycles/Iteration, and Bottleneck Diagnosis** (e.g., `Port-Bound on FMA0/1 (98% pressure)` vs. `Latency-Chain Bound on v4` vs. `DSB Front-End Stall`).
* **Per-Cycle Timeline View:**
```text
[0]  D=eER..........  vmovups ymm0, [rdi + rax*4]
[1]  D===eEEEER.....  vfmadd231ps ymm1, ymm0, ymm2
[2]  D=eE-----R.....  add rax, 8
[3]  D==eE----R.....  cmp rax, rdx
[4]  D===eE---R.....  jl .loop
```

### 2.3 Closed-Loop `HEAT-FS` / `W48` Auto-Tuning Hook
Instead of relying on static magic-number heuristics for loop unroll factors (`2×` vs `4×` vs `8×`) or post-RA scheduler priority weights, **`HEAT-FS`** and **`W48`** evaluate 3–5 candidate schedules of an inner hot loop directly through **RADAR** (~200 µs on CPU!) and pick the exact variant with the lowest simulated cycles-per-iteration!

---

## 3. `MAGAZINE` — Content-Addressed P2P Build Cache & Swarm Engine

Because `CONDENSER` produces an **alpha-normalized 128-bit BLAKE3 canonical hash** for every function (invariant to comments, formatting, line numbers, and local variable renaming), compiled machine code becomes globally deduplicatable across branches, projects, and machines.

### 3.1 Content Address Key
```text
ArtifactKey = BLAKE3(
    fn_canonical_hash[16]
    || target_triple
    || cpu_feature_mask
    || compile_config_bits
    || railgun_abi_version
)
```

### 3.2 Two-Tier Lookup & Zero-Config P2P Swarm
1. **Tier 1 — Local Disk CAS (`~/.cache/railgun/magazine/`):** Flat mmap-indexed LMDB/custom slot store (`O(1)` lookup, LRU eviction capped at user-configured GB limit). Switching git branches back and forth skips codegen completely with near-100% hit rates.
2. **Tier 2 — LAN / Mesh P2P Swarm (Powers `--mode=thermobaric`):**
   * Peers on the same LAN or Tailscale mesh announce themselves via lightweight mDNS or static peer list (`~/.config/railgun/peers.toml`).
   * Each peer periodically broadcasts a compact **16 KB Bloom Filter** of its cached `ArtifactKey`s over UDP.
   * Before compiling a cold function under `HEAT-FS` or `W48`, `freakc` checks peer Bloom filters in nanoseconds; on a probable hit, fetches the pre-compiled `ObjectArtifact` fragment over TCP/QUIC in `< 1 ms` and verifies its integrity hash.
   * On a miss under `--mode=thermobaric`, `MAGAZINE` acts as a work-stealing RPC scheduler: dispatches serialized `.rgbc` function chunks to idle peers (like a home server or teammate's workstation), caches returned `ObjectArtifact`s into every node's `MAGAZINE`, and streams them straight into `FUSE`.

---

## 4. `BORESIGHT` — Binary-to-`rgir` Cross-Language Lifter (Zero-Clang LTO)

Traditional cross-language LTO between FREAK and C/Rust static libraries (`zlib.a`, `sqlite3.lib`, custom C math libs) forces you to compile those C libraries with the exact same version of Clang/LLVM bitcode. **BORESIGHT** eliminates that dependency by lifting hot external native functions **directly from compiled `.o`/`.a`/`.lib` machine code into `rgir`**.

### 4.1 Strictly Scoped Lifting Domain (High Reliability, Zero Disassembly Fragility)
Full-program binary decompilation is undecidable; **BORESIGHT** avoids all fragile heuristics by strictly lifting **small, well-behaved, symbol-bounded functions** (`size <= 2 KB`, explicit symbol size from ELF/COFF, clean standard prologue/epilogue, no indirect jump tables or inline syscalls):
* Covers ~85% of high-frequency FFI bottlenecks (math kernels, hash functions, small parsers, memory helpers, compression inner loops).
* Any external function failing any structural check stays as a normal unmodified native object call—**zero correctness risk**.

### 4.2 Lifting Pipeline (`railgun/boresight/`)
1. **Decode via `SCOPE`:** Reuses `SCOPE`'s exact table-driven x86-64 decoder to decode the external symbol's bytes into a basic-block CFG (relocation entries in the `.o`/`.obj` file give exact call/data targets with 100% precision!).
2. **SSA State Lifting:**
   * Models architectural GPRs/XMMs (`rax..r15`, `xmm0..15`) and stack frame offsets `[rbp - off]` / `[rsp + off]` as explicit `rgir` values/stack slots, then runs standard **mem2reg / SSA promotion** via `CONDENSER`.
   * Lowers implicit x86-64 `RFLAGS` producers (`cmp`, `test`, `sub`, `add`) + consumers (`jcc`, `cmov`, `setcc`) directly into clean `rgir` `ICmp` / `CondBr` instructions, stripping dead flag computations via `CONDENSER` DCE.
   * Binds incoming ABI argument registers (`rdi/rsi/...` or `rcx/rdx/...`) and return register (`rax`/`xmm0`) directly to the declared FREAK `extern fn` signature.
3. **Verification Gate:**
   * Runs `CONDENSER::verify()` to guarantee well-typed, dominating SSA.
   * *(Optional Safety Lock under `--boresight-verify`)*: Runs **SALVO**'s bitvector equivalence sweep (or **IGNITER** interpreter vs. native call) across 1,000 test vectors to verify the lifted `rgir` matches the original machine code bit-for-bit!
4. **Cross-FFI `HEAT-FS` Fusion:** Hands the lifted `rgir` function into `HEAT-FS`'s LTO module—allowing RAILGUN to **inline C/Rust library functions straight into FREAK loops**, eliminate FFI call/callee-save overhead, fold constant parameters, and auto-vectorize right across the language boundary.
