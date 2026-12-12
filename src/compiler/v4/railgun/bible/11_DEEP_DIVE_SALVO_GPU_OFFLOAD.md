# 11 — Deep Dive #8: `SALVO` (Vulkan Compute + SPIR-V GPU Acceleration)

**SALVO** (**S**IMT-**A**ccelerated **L**ockstep **V**ector **O**ffload) is RAILGUN's cross-vendor GPU compute subsystem (`--gpu`), strictly scoped to workloads where thousands of lockstep shader lanes genuinely beat a multi-core CPU by 5×–50×.

---

## 1. The Iron Law of GPU Compiler Acceleration (Where NOT to Use It)

Naive "GPU-accelerated compilers" fail because they ignore two hardware realities:
1. **PCIe / Queue Dispatch Tax (~50–150 µs):** Submitting a Vulkan command buffer, waiting on a fence, and reading back results takes longer than **SLAMFIRE** needs to compile 50 functions on CPU L1 cache.
2. **SIMT Warp/Wavefront Divergence:** Compilers are mostly irregular control flow (`switch` on opcodes, chasing SSA def-use edges, greedy linear-scan intervals). Running divergent pointer-chasing code on a GPU stalls 31/32 (NVIDIA) or 63/64 (AMD RDNA/GCN) lanes in every wavefront.

### Hard Architectural Firewall
* **NEVER invoke `SALVO` in `SLAMFIRE`, `APFSDS`, `HESH`, or `HE-VT`.**
* **ONLY fire `SALVO` inside `HEAT-FS --gpu` and `RANGE --gpu`** when batch sizes cross explicit **break-even thresholds** (auto-falling back cleanly to multi-threaded CPU kernels on small inputs or headless machines without a Vulkan GPU!).

---

## 2. Cross-Vendor Runtime Stack: Zero-SDK Vulkan Compute + SPIR-V

Skip CUDA completely (vendor lock-in + multi-gigabyte proprietary toolchain). **SALVO** targets **Vulkan 1.2+ Compute** exclusively:
* Works identically across **AMD (RADV / Adrenalin)**, **NVIDIA**, and **Intel** GPUs on both **Windows** (`vulkan-1.dll`) and **Linux** (`libvulkan.so.1`).
* **Zero build-time SDK dependency:** `salvo/vulkan_rt.fk` dynamically opens `vulkan-1.dll` / `libvulkan.so.1` via `LoadLibraryA` / `dlopen`, loads ~25 core Vulkan C entry points (`vkCreateInstance`, `vkEnumeratePhysicalDevices`, `vkCreateComputePipelines`, `vkCmdDispatch`, etc.), and requires **zero** graphics swapchain, windowing, or `glslang` dependencies.
* **Persistent Ring Staging Buffers:** Keep one pre-allocated host-visible coherent staging slab (`VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | HOST_COHERENT_BIT`) mapped permanently across the entire compilation session—zero per-dispatch `vkAllocateMemory` overhead!

---

## 3. The 4 GPU Kernels Where SIMT Crushes the CPU

### Kernel 1: `HEAT-FS` Enumerative Peephole Superoptimizer (`salvo/superopt.fk`)
* **Target:** Straight-line pure bit-twiddling / arithmetic blocks (`3–12` instructions, `1–3` live inputs) inside hot inner loops.
* **Break-Even Threshold:** Any hot-loop sequence not already hitting the persistent superopt disk cache (`~/.cache/railgun/superopt.db`).
* **GPU Algorithm:**
  1. Host uploads the target block's truth vector evaluated on 64 carefully chosen 64-bit input vectors (`0, 1, -1, INT_MIN, powers of 2, alternating bit masks, PRNG vectors`) plus a flat table of candidate ISA opcodes (`add, sub, and, or, xor, shl, shr, sar, neg, not, lea, imul, bswap, popcnt, tzcnt, bzhi, andn, blsr`).
  2. Each GPU thread maps its global invocation ID `tid` bijectively to a unique **candidate instruction sequence of length $L \in \{1..5\}$** (encoded in a packed register-index/opcode bitfield—zero pointer chasing, zero divergence!).
  3. Every lane simulates its candidate sequence across the first 4 test vectors in a tight branchless loop; lanes matching all 4 test vectors verify the remaining 60 vectors and atomically write `(cost, encoded_seq)` into a tiny output ring buffer via `atomicMin`.
  4. CPU takes the lowest-cost surviving candidate(s) and verifies **100% mathematical equivalence** via an exact SMT/BDD check before splicing the shorter sequence into `HEAT-FS` and caching the verified rewrite permanently on disk!
* **Speedup:** Evaluates **~10^9 candidate sequences/second** on a midrange RX 6650 XT / RTX 3080-class GPU—50–100× faster than CPU search.

### Kernel 2: Whole-Program Andersen Points-To Alias Analysis via Boolean SpGEMM (`salvo/spgemm_alias.fk`)
* **Target:** Whole-program LTO alias analysis in `HEAT-FS` across large codebases (`> 2,000` pointer variables / allocation sites).
* **Why It Maps Purely to GPU:** Andersen's inclusion-based points-to analysis (`p ⊇ q`, `*p ⊇ q`, `p ⊇ *q`) reduces directly to transitive closure over sparse **Boolean CSR bit-matrices** (`PTS_new = PTS | (COPY_GRAPH × PTS)` + dynamic load/store edge insertion).
* **GPU Algorithm:**
  1. Pack points-to sets as dense 32-bit bitmask rows in CSR (`row_ptr`, `col_chunk_idx`, `bitmask_u32`) in device-local VRAM.
  2. Dispatch lockstep subgroup/wavefront kernels (`subgroupOr` / `atomicOr`) to propagate `PTS` bitmasks along copy edges and resolve dereference edges until a single global `changed_flag` atomic remains `0`.
  3. Read back the compact converged CSR matrix once; `HEAT-FS`'s auto-vectorizer and devirtualizer query `may_alias(p, q)` in $O(1)$ bit-intersection time on CPU!
* **Speedup:** 5–20× on large whole-program LTO graphs (10k+ functions) where CPU alias analysis becomes a multi-second bottleneck.

### Kernel 3: Parallel Constraint-Based RegAlloc & Instruction Scheduling (`salvo/tcn_solver.fk`)
* **Target:** Extreme high-pressure inner loops (`> 24` simultaneously live `VReg`s) where heuristic Chaitin–Briggs still inserts inner-loop spills.
* **GPU Algorithm:**
  1. Encode the single hot loop's `VCode` interference, fixed-register, `Reuse`, and latency constraints into a compact **Ternary Constraint Network / Parallel Portfolio SAT** instance (~200–2,000 variables).
  2. Launch thousands of independent GPU workgroups running **parallel randomized walk / conflict-directed domain propagation + simulated annealing** over the spill-cost objective function (`sum(spill_weight + copy_weight)`), sharing the best upper-bound cost via a single device atomic.
  3. First workgroup proving a zero-spill (or strictly lower-cost) valid coloring writes the physical register assignment vector back to the host; CPU verifies all `VOperand` constraints in microseconds and accepts the assignment!

### Kernel 4: `RANGE` Lockstep Bitvector Rewrite Verifier (`salvo/equiv_sweep.fk`)
* **Target:** Developer & CI verification of every algebraic, e-graph, and SIMD rewrite rule in `CONDENSER` and `HEAT-FS`.
* **GPU Algorithm:**
  1. Compile both the `LHS` (original IR pattern) and `RHS` (rewritten IR pattern) into tiny flat bytecode arrays (or direct SPIR-V functions).
  2. Dispatch `16,777,216` threads—each testing boundary combinations (`0, ±1, INT_MIN, INT_MAX, NaN, ±Inf, -0.0, denormals`) plus Philox-PRNG 64-bit vectors.
  3. Any lane observing `eval(LHS, x) != eval(RHS, x)` (exact bit equality!) atomically records the counterexample `x` and aborts immediately.
* **Payoff:** Catches 99.9% of unsound compiler rewrite rules (sign-extension edge cases, signed zero, NaN payload propagation, shift-overflow bugs) in **< 2 milliseconds**, before you ever spend seconds spinning up an SMT solver.

---

## 4. The Ultimate Self-Hosting Flex: MUZZLE SPIR-V Emitter (`muzzle/spirv_enc.fk`)

Instead of writing SALVO's 4 GPU kernels in GLSL or HLSL and bundling `glslangValidator` / `shaderc`, **MUZZLE compiles `rgir` directly into valid SPIR-V 1.5 binary modules (`.spv`)!**

### Why SPIR-V Is Easier Than x86-64
SPIR-V is **already SSA with infinite virtual IDs**—it completely bypasses **BREECH**, **MAGNETO**, and **RECOIL**:

```text
  FREAK GPU Kernel (@kernel fn superopt_lane(...))
          │
          ▼
     [ rgir (CallConv::SpirvKernel) ]
          │
          ▼
     [ CONDENSER: Verify + 4 Linear Opts ]
          │
          ▼
     [ MUZZLE: spirv_enc.fk ]  (Direct 1-to-1 SSA -> u32 SPIR-V words!)
          │
          ▼
     [ ObjectArtifact (SectionKind::Spirv) ]  ──► vkCreateShaderModule()
```

### Exact `rgir` → SPIR-V Mapping Contract
1. **Header (5 `u32` words):** `[0x07230203 (Magic), 0x00010500 (v1.5), 0x5247_0001 (RAILGUN GenID), bound_id, 0]`.
2. **Capabilities & Memory Model:** `OpCapability Shader`, `OpCapability Int64`, `OpMemoryModel Logical GLSL450`, `OpEntryPoint GLCompute %main "main" %gl_GlobalInvocationID`, `OpExecutionMode %main LocalSize 64 1 1`.
3. **Storage Buffers (Zero Pointer Hacks):** Kernel buffer arguments lower to `StorageBuffer` descriptor bindings (`DescriptorSet 0, Binding k`) accessed via `OpAccessChain` + `OpLoad`/`OpStore`.
4. **Block Arguments → `OpPhi`:** Because SPIR-V uses `OpPhi` instead of block arguments, `spirv_enc.fk` runs a trivial 20-line translation: for each `BlockParam %p` at index `k` of block `B`, emit `OpPhi %ty %p (%edge0_arg_k %pred0) (%edge1_arg_k %pred1) ...` at the top of `B`!
5. **Structured Control Flow (`OpSelectionMerge` / `OpLoopMerge`):** Reuses CONDENSER's existing `idom` + post-dominator merge point to emit valid structured merge hints required by Vulkan drivers.
6. **Zero-Dependency Self-Hosting:** During `freakc` Stage 5 build, RAILGUN compiles `salvo/*.fk` kernels straight into embedded `.spv` byte arrays linked into `freakc.exe`—giving FREAK **native cross-vendor GPU compute programming** as a first-class language feature while powering RAILGUN's own `HEAT-FS` GPU offload!
