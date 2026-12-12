# 10 — Deep Dive #7: `HEAT-FS`, `HESH` & `HE-VT` (Specialized Ordnance Modes)

While **`SLAMFIRE`** owns compile latency and **`APFSDS`** owns daily release builds, the remaining three shells in RAILGUN's ammunition rack push three orthogonal extremes: **peak runtime speed (`HEAT-FS`)**, **minimum binary footprint (`HESH`)**, and **instant memory/UB bug detonation (`HE-VT`)**. All three operate on the exact same `rgir` and `VCode` arenas.

---

## 1. `HEAT-FS`: High-Explosive Aggressive Transform — Full Spectrum (`--mode=heat-fs`)

`HEAT-FS` lifts `CONDENSER`'s compile-speed firewall to compete directly against **LLVM `-O3` + LTO**. It executes in five heavy stages before handing off to **RECOIL → MUZZLE**.

### Stage 1: Whole-Program LTO Merge (Coupled With `FUSE`)
Instead of compiling functions in isolation:
1. FREAK emits `.rgbc` modules directly into **FUSE**, which resolves cross-module symbols and marks external exports + entry points.
2. **Whole-Program Call Graph:** Build SCCs (Strongly Connected Components) in bottom-up topological order.
3. **Aggressive Cost-Model Inlining:** Inline small functions, single-callsite static functions (zero code-size bloat!), and hot-loop callees directly at the `rgir` level.
4. **IPCP & Devirtualization:** Propagate constant arguments across function boundaries (cloning specialized functions when a constant unlocks branch folding or loop trip-count discovery), strip dead parameters/returns, and replace indirect `CallIndirect` sites with direct `Call` when whole-program points-to analysis proves a single target.

### Stage 2: CFG-Skeleton + Floating Sea-of-Nodes & Hot-Loop Equality Saturation
Inspired by Cliff Click's Sea-of-Nodes and Chris Fallin's 2026 retrospective on Cranelift's `aegraph`:

* **Global Pass — Floating Sea-of-Nodes (Fast, High-ROI):**
  * Keep control flow (`BlockData`, `Br`, `CondBr`, side-effecting `Load`/`Store`/`Call`/`Trap`) pinned to the explicit CFG skeleton.
  * Lift all **pure** SSA instructions off basic blocks into a hash-consed value graph keyed by `(opcode, flags, result_ty, canonical_operands)`.
  * **Scoped Elaboration (Re-Scheduling):** Walk the dominator tree once, placing each floating value at the **shallowest dominating block** that still avoids hoisting into loops or unnecessarily stretching live ranges.
  * **Payoff:** A single pass simultaneously delivers **GVN (Global Value Numbering), LICM (Loop-Invariant Code Motion), DCE, constant folding, and algebraic simplification** without maintaining 6 separate brittle passes!
* **Inner Hot Loops Only — Bounded Equality Saturation (`eqsat`):**
  * Pure directional rewrites miss multi-step identities involving associativity, distributivity, and bit-twiddling (`(a & b) + (a | b) == a + b`, rotate idioms, strength-reduced multiply-shifts).
  * Because global e-graphs hurt compile time for tiny ~0.1% gains outside hot loops, `HEAT-FS` runs **bounded e-graph equality saturation** (capped at e.g. 500 e-nodes / 4 iterations per loop body) strictly on innermost loops, extracting the lowest-cost schedule for the target ISA.
  * When `--gpu` is active, `HEAT-FS` additionally queries **SALVO**'s enumerative superoptimizer cache/kernel for straight-line bit-twiddling blocks (Document `11`).

### Stage 3: Alias Analysis & Fin-Stabilized Auto-Vectorization (`-FS`)
1. **Whole-Program Alias Analysis:** Run Andersen's inclusion-based points-to analysis (offloaded to **SALVO**'s Boolean SpGEMM GPU kernel on large LTO graphs, or sparse CPU bitsets on small modules) plus local `StackSlot` non-escape tracking (`NoAlias`, `MayAlias`, `MustAlias`).
2. **Loop Canonicalization & SCEV (Scalar Evolution):**
   * Convert natural loops into canonical form (single preheader, single latch, explicit induction variable `%iv = block_param(0, %iv + %step)`).
   * Compute symbolic trip counts and prove affine pointer stride expressions (`base + stride * %iv`).
3. **Inner-Loop Auto-Vectorizer (AVX2 256-bit / SSE2 128-bit):**
   * Verify loop-carried dependencies (distance ≥ vector factor `VF = 8` for `I32`/`F32`, `VF = 4` for `I64`/`F64`).
   * Emit runtime alias-check guard block if two pointer parameters `MayAlias` (`ptr_a + len <= ptr_b || ptr_b + len <= ptr_a`), jumping to a scalar fallback loop if overlapped.
   * Widen scalar ops into `V8I32` / `V8F32` / `V4F64` (emitting 3-byte `VEX` AVX2 instructions + `vfmadd231ps`/`pd` FMA fusion in BREECH/MUZZLE), plus **scalar epilogue tail loop** for `N % VF` remainder iterations.
4. **SLP (Superword-Level Parallelism) Vectorizer:** Pack isomorphic straight-line scalar operations on adjacent memory addresses (e.g., 4D vector math, RGBA pixels, struct copies) into `V4F32` / `V4I32` instructions even outside loops.
5. **Loop Unrolling:** Unroll tight constant-trip or inner vectorized loops by `2×`–`4×` to expose instruction-level parallelism across out-of-order execution ports.

### Stage 4: Iterated Register Coalescing (Chaitin–Briggs Graph Coloring)
Replaces MAGNETO's linear scan while consuming the exact same `VCode` + `OpConstraint` + Windmill edge resolver:
1. Build an explicit interference bit-matrix per register class (`VReg × VReg` + `VReg × FixedPReg`), plus move-affinity edges for `Copy`, `Reuse(idx)`, and block-argument edges.
2. Iterate George/Briggs conservative coalescing + Simplification stack (`degree < K`).
3. When spilling is unavoidable, choose the spill candidate minimizing `spill_cost / degree` where `spill_cost = sum(10^loop_depth)` for every use/def—keeping spills strictly outside hot inner loops.
4. Select colors greedily popping the stack (biased toward callee-saved regs for call-crossing live ranges and move-related neighbors to eliminate copies).

### Stage 5: Post-RA Latency-Aware List Scheduling
After physical registers are assigned (so true/anti/output register dependencies are exact):
* Build a per-block DAG of `VInst`s with target latency weights (e.g., L1 load = 4 cycles, `imul` = 3 cycles, `vfmadd` = 4 cycles, simple ALU = 1 cycle, `div` = 14–25 cycles).
* Run priority list scheduling (critical-path height first) to hoist high-latency loads and break dependency chains across independent CPU execution ports without changing register pressure.

---

## 2. `HESH`: High-Explosive Squash Head (`--mode=hesh` — Minimum Binary Size)

`HESH` minimizes total executable byte footprint (equivalent to `-Oz`) for embedded targets, tiny CLI tools, WASM/bootstraps, and minimal distribution artifacts.

### 2.1 Five Size-Compression Mechanisms

| Stage | Pass | How It Crushes Binary Size |
| :--- | :--- | :--- |
| **IR (`rgir`)** | **Zero-Bloat Inlining & Cold Splitting** | Inline **only** if callee body size < call-site setup bytes (or `call_count == 1`). Split `cold_hint` blocks (panics, error formatting) out of hot functions into `.text.cold` so hot loops stay tiny and fit inside 2-byte `rel8` jumps. |
| **BREECH (`VCode`)** | **Compact x86-64 Instruction Selection** | Prefer shortest encodings: `xor eax, eax` (2B) over `mov rax, 0` (7B); `push imm8; pop r64` (3B) for small cold constants; `test reg, reg` (3B) over `cmp reg, 0` (4B); 32-bit `mov/add` whenever zero-extension semantics match (drops REX.W byte!). |
| **MAGNETO / Post-RA** | **Suffix-Array Machine Outliner** | Hash every `VInst` (normalized by opcode + register + immediate) across the module, build a suffix array over all functions, and extract any repeated sequence of ≥4 instructions (net savings > 5-byte `call` + 1-byte `ret`) into a shared synthetic helper function! |
| **RECOIL (Frames)** | **Shared Prologue / Epilogue Thunks** | When multiple functions save the same callee-saved register set (`rbx, r12, r13, r14, r15`), jump to a single shared `__railgun_epilogue_r15_r12` thunk instead of repeating 12 bytes of `pop`s at every return site! |
| **MUZZLE & FUSE** | **Strict `rel8` Layout + Safe ICF + Strip** | Disable loop alignment NOP padding (`align 1` instead of `align 16`), run aggressive jump relaxation, enable **FUSE Safe Identical Code Folding (ICF)** across all `icf_safe` functions and `.rodata` string tail-merging (suffix sharing: `"bar\0"` shares the tail of `"foobar\0"`!). |

---

## 3. `HE-VT`: Proximity-Fuse Sanitizer Build (`--mode=he-vt`)

`HE-VT` instruments `rgir` immediately after **CONDENSER** verification (and before BREECH/SLAMFIRE lowering) so memory corruption, use-after-free, buffer overflows, and integer overflows detonate the exact nanosecond they occur—with zero false positives and exact source locations via **TRACER**.

### 3.1 Memory Safety: 1:8 Shadow Memory Architecture (ASan-Style)

Every **8 aligned bytes** of application memory map to **1 shadow byte** via a single shift + add:

```text
shadow_addr = (app_addr >> 3) + SHADOW_OFFSET
```
*(Fixed constant `SHADOW_OFFSET`, e.g., `0x0000_7FFF_8000` on Linux x86-64 or dynamically reserved base in a global/register on Win64.)*

#### Shadow Byte Legend

| Shadow Value (`u8`) | Meaning |
| :---: | :--- |
| **`0x00`** | All 8 bytes in this aligned qword are **valid / addressable**. |
| **`0x01..0x07`** | Only the first `k` bytes (`1..7`) are addressable; bytes `k..7` are poisoned! |
| **`0xF1`** | Stack **left redzone** (32 bytes before every stack slot). |
| **`0xF2`** | Stack **mid redzone** (32 bytes between adjacent stack slots). |
| **`0xF3`** | Stack **right redzone** (32 bytes after last stack slot). |
| **`0xF5`** | Stack **use-after-return / out-of-scope** poisoned slot. |
| **`0xFA`** | Heap **redzone** (buffer overflow / underflow guard around heap allocations). |
| **`0xFD`** | Heap **freed / quarantine** (catches use-after-free & double-free!). |

### 3.2 Fast Inline Check Emitted Before Every `Load` / `Store`

For an 8-byte access at `addr`:
```text
%s_ptr = ptr_add @SHADOW_BASE, (lshr (ptr_to_int %addr), 3)
%s_val = load i8, %s_ptr, align 1
%bad   = icmp.ne %s_val, 0
cond_br %bad, trap_oob(%addr, %size, %is_write), ok()
```
For sub-8-byte accesses (`i8`, `i16`, `i32` of size `S`), if `%s_val != 0`, check the exact slow-path condition `((addr & 7) + S - 1) >= s_val` inside an out-of-line cold block (`cold_hint = true`) so the hot path stays **3 instructions** (`shr`, `cmp byte [reg + off], 0`, `jne .cold_check`)!

### 3.3 Full Detonation Coverage Checklist

1. **Stack Buffer Overflows & Underflows:** RECOIL pads every user `StackSlot` with 32-byte left/right redzones and poisons their shadow bytes (`0xF1`/`0xF2`/`0xF3`) in the prologue, unpoisoning them (`0x00`) in the epilogue.
2. **Heap Overflows, Use-After-Free & Double-Free:** `primer_hevt.fk` wraps FREAK's allocator—surrounding every allocation with `0xFA` redzones and placing freed blocks into a FIFO **quarantine ring buffer** poisoned with `0xFD` before recycling memory.
3. **Stack Smashing Canaries:** RECOIL inserts a random per-process 8-byte canary between saved registers and local stack slots, verifying it right before `ret` (detonating `__hevt_stack_smash` on mismatch).
4. **Integer Overflow & UB Proximity Traps:**
   * `Add`/`Sub`/`Mul` marked `nsw`/`nuw` lower to atomic `ArithOverflowBranch` (`add/sub/imul` + `jo/jc .trap_overflow`).
   * `SDiv`/`UDiv`/`SRem`/`URem` insert explicit `divisor == 0` and `lhs == INT_MIN && rhs == -1` checks.
   * `Shl`/`AShr`/`LShr` check `shift_amt >= bitwidth`.
   * `Load`/`Store` check `ptr != 0` and `(ptr & (align - 1)) == 0`.
5. **Rich Detonation Report (`primer_hevt.fk`):** On trap, prints exact failure class (e.g., `HE-VT DETONATION: Heap Use-After-Free (READ of size 8 at 0x...)`), nearby shadow memory map hex dump, and symbolized stack trace via **TRACER** `.debug_line`/`.pdata`.
