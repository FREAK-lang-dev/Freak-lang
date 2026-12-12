# 04 — Deep Dive #2: BREECH (`VCode`) & MAGNETO (Linear Scan)

This document specifies RAILGUN's **`APFSDS`** (`--mode=apfsds`) middle/back pipeline—also shared by **`HEAT-FS`**, **`HESH`**, and **`HE-VT`**: **BREECH** (instruction selection into uniform-constraint `VCode` with atomic flags) and **MAGNETO** (AVX2-accelerated liveness, Wimmer–Franz linear scan with lifetime holes, call-crossing splits, and Windmill parallel-move resolution).

---

## 1. BREECH: `VCode` Layout & Uniform Operand Constraints

BREECH enforces a strict separation of concerns borrowed from `regalloc2`: **every ISA register quirk is encoded declaratively as a per-operand `OpConstraint`.** MAGNETO never contains x86-64 `idiv` or `shl` special-case branches.

### 1.1 Packed `VCode` Data Structures

```rust
#[repr(u8)]
enum RegClass { Gpr = 0, Fpr = 1 }

// Bit-packed u32: [ class: 2 bits | index: 30 bits ]
#[repr(transparent)] struct VReg(u32);
// Bit-packed u8:  [ class: 2 bits | hw_encoding: 6 bits ]
#[repr(transparent)] struct PReg(u8);

#[repr(u8)]
enum OpKind { Use = 0, Def = 1, Mod = 2 }

#[repr(u8)]
enum OpPos {
    Early = 0, // Program point 2*i   (before instruction executes)
    Late  = 1, // Program point 2*i+1 (after instruction executes)
}

#[repr(u8)]
enum OpConstraint {
    Any,              // Register OR stack slot (exploits x86 memory operands)
    Reg,              // Any allocatable physical register of vreg.class()
    Fixed(PReg),      // Must occupy this exact physical register
    Reuse(u8),        // Def must share the PReg assigned to operand[idx]
}

// 8 bytes, stored contiguously in VCode.vop_pool
struct VOperand {
    vreg: VReg,
    kind: OpKind,
    pos: OpPos,
    constraint: OpConstraint,
}

struct VInst {
    opcode: TargetOp,        // u16 (x86_64::Op or aarch64::Op)
    ops: PoolSlice,          // slice into VCode.vop_pool
    clobbers: u32,           // bitmask of fixed PRegs overwritten by this inst
    imm_or_aux: u64,         // immediate, displacement, SymbolId, or BranchInfo idx
}

struct VBlock {
    first_inst: u32,         // index into VCode.insts (flat per-block slice)
    inst_len: u32,
    succs: [u32; 2],         // target VBlock indices (NONE_U32 if unused)
    edge_args: [PoolSlice; 2], // parallel (src_vreg -> dst_param_vreg) pairs per edge
    cold_hint: bool,         // propagated from rgir BlockData for HESH/RIFLING
}
```

### 1.2 How Uniform Constraints Model x86-64 Idioms

Every instruction `i` spans two half-points: **Early (`2*i`)** and **Late (`2*i + 1`)**.

| x86-64 Idiom | BREECH Operand Constraints | MAGNETO Automatic Guarantee |
| :--- | :--- | :--- |
| **Two-address `add dst, src`** | `op[0]: Use Early Reg (lhs)`, `op[1]: Use Early Any (rhs)`, `op[2]: Def Late Reuse(0) (dst)` | Coalesces `dst` into `lhs`'s reg if `lhs` dies at `i`; emits a pre-copy if `lhs` stays live. |
| **Variable shift `shl dst, cl`** | `op[0]: Use Early Reg`, `op[1]: Use Early Fixed(RCX)`, `op[2]: Def Late Reuse(0)` | Routes shift count into `rcx`, evicting/saving any conflicting occupant. |
| **Signed divide `idiv rhs`** | `Use Fixed(RAX)`, `Use Fixed(RDX)`, `Use Reg (rhs)`, `Def Fixed(RAX)`, `Def Fixed(RDX)` | Sets up `rdx:rax`, protects divisor from `rax`/`rdx`, captures quotient & remainder. |
| **Macro-op scratch temp** | `Def Early Reg (tmp)` | Live across `[Early, Late]`, guaranteed disjoint from all inputs and outputs. |
| **Function `call`** | Args `Use Early Fixed(abi_reg)`, Ret `Def Late Fixed(RAX)`, `clobbers = CALLER_SAVED` | Places ABI args, collects return, pushes live-across values into callee-saved regs or spills. |

### 1.3 Reserved Unallocatable Scratch Registers
* **x86-64:** `r11` (GPR) and `xmm15` (FPR) are excluded from MAGNETO's allocatable pool.
* **AArch64:** `x16` (GPR) and `v31` (FPR) are excluded.
* *(Win64 ABI Note)*: Because `xmm15` is **non-volatile (callee-saved)** on Win64, RECOIL checks `fn.used_scratch_fpr` and emits a 16-byte save/restore of `xmm15` whenever BREECH/MAGNETO/MUZZLE touches it on Windows.

### 1.4 Backward Intra-Block Pattern Folding
BREECH visits blocks in RPO order and instructions **backward** within each block:
1. **Addressing Mode Folding (`[base + index * scale + disp]`):** When lowering `Load`/`Store`, chase `ptr_add` and `shl(..., 1|2|3)` producers within the same block (guarded by purity and no intervening side effects) to fold offset arithmetic into a single ModRM+SIB memory operand.
2. **Immediate Folding:** Fold `ConstInt` fitting in `i32` directly into ALU immediates (`add reg, imm32`) instead of materializing a register.
3. **Edge Staging:** Record `(arg_vreg → target_param_vreg)` pairs on `VBlock.edge_args`—never emit branch-edge moves before register allocation.

---

## 2. Atomic Flags Modeling (Zero `RFLAGS` Clobbers)

`RFLAGS` (x86-64) and `NZCV` (ARM64) are **never** live across two separate `VInst`s. Every `ICmp`/`FCmp` lowers strictly into one of **three atomic fused `VInst` forms** emitted back-to-back by MUZZLE:

| Fused `VInst` | Replaces | Atomic Machine Emission (x86-64) |
| :--- | :--- | :--- |
| **`CmpBranch { cc, lhs, rhs, true_bb, false_bb }`** | `ICmp`/`FCmp` + `CondBr` | `cmp lhs, rhs` (or `ucomisd`) + `j<cc> true_bb` (+ `jmp false_bb` if not fallthrough) |
| **`CmpSet { cc, dst, lhs, rhs }`** | Materialized `i1` | `cmp lhs, rhs; set<cc> dst_b; movzx dst, dst_b` |
| **`CmpSelect { cc, dst, lhs, rhs, t_val, f_val }`** | `ICmp` + diamond select | `cmp lhs, rhs; cmov<cc> dst, t_val` (`dst` reuses `f_val`) |

* **Multi-use `i1` fallback:** Emit `CmpSet` into a normal `VReg`, and lower each consuming `CondBr` as `TestBranch { reg, true_bb, false_bb }` (`test reg, reg; jnz true_bb`).
* **HE-VT Overflow Variant:** `ArithOverflowBranch { op, lhs, rhs, dst, overflow_bb }` atomically emits `add/sub/imul` + `jo overflow_bb` so `OF` can never be clobbered before the trap branch.
* **Flag-safe move invariant:** MUZZLE's move emitter uses `mov` / `movsd` / `lea` exclusively—never `xor reg, reg` inside any move bundle.

---

## 3. MAGNETO: Wimmer–Franz Linear Scan With Lifetime Holes

*(Note: Under **`HEAT-FS`**, MAGNETO swaps this linear scan for Iterated Register Coalescing / Graph Coloring while reusing the exact same `VCode` constraints, `Edit` stream, and Windmill resolver—see Document `10`.)*

### 3.1 Flat Interval Arenas (Zero Linked Lists)

```rust
#[derive(Copy, Clone)]
struct LiveRange {
    start: u32, // inclusive half-point (2*i or 2*i+1)
    end: u32,   // exclusive half-point
}

#[derive(Copy, Clone)]
struct UsePos {
    pos: u32,
    reg_required: bool, // false if OpConstraint::Any
    fixed_reg: u8,      // 0xFF if unconstrained
}

#[derive(Copy, Clone, PartialEq, Eq)]
enum Location {
    Unassigned,
    Reg(PReg),
    Stack(i32), // canonical spill slot index
}

struct LiveInterval {
    vreg: VReg,
    ranges: PoolSlice,     // sorted disjoint LiveRanges (gaps == lifetime holes)
    uses: PoolSlice,       // sorted UsePos entries
    assigned: Location,
    spill_slot: i32,       // shared across all split children of the same VReg
    split_parent: u32,     // u32::MAX if root
    crosses_call: bool,
}
```

### 3.2 Step 1: AVX2-Accelerated Block Liveness & Disjoint Ranges
1. **Padded Bitsets:** Allocate `use`, `def`, `live_in`, `live_out` per `VBlock` padded to 32-byte (256-bit) multiples.
2. **Fixed-Point Loop (AVX2 Kernel `bitset_liveness_step_avx2`):**
   * Process 4 × `u64` words per iteration using `vmovdqu`, `vpandn` (`live_out & ~def`), `vpor` (`use | ...`), `vpxor` + `vptest` to detect changes branchlessly.
3. **Backward Range Construction:** Walk blocks in reverse RPO:
   * For every `v` in `block.live_out`, add `[block.first_pos, block.last_pos + 2)`.
   * Walk `VInst`s backward:
     * **Def** at `pos`: clip start of `v`'s current range to `pos`.
     * **Use** at `pos`: add/extend `[block.first_pos, pos)` and push `UsePos`.
   * Coalesce adjacent ranges `[a, b) + [b, c) → [a, c)`; preserve gaps as **lifetime holes**.
4. **Fixed Blocker Intervals:** Populate one fixed interval per `PReg` containing `[2*i, 2*i+1)` for every `OpConstraint::Fixed(p)` and every set bit in `VInst.clobbers`.

### 3.3 Step 2: Linear Scan Walk & Call-Crossing Splits
Sort intervals by `first_start()` into flat `unhandled`. Keep tiny flat `active` and `inactive` vectors (at most ~32 entries total—100% L1-resident):

1. **Advance to `cur.start`:**
   * Expire finished intervals (`end <= cur.start`) from `active` → `handled`.
   * Move intervals currently inside a **lifetime hole** from `active` → `inactive` (temporarily freeing their `PReg`).
   * Re-activate `inactive` intervals whose next range starts at or before `cur.start`.
2. **Callee- vs. Caller-Saved Heuristic:**
   * Compute `free_until[p]` = earliest intersection against `active`, `inactive` (checking future hole re-entries!), and `fixed_blockers[p]`.
   * If `cur.crosses_call`, scan **callee-saved registers first**; otherwise scan **caller-saved registers first** (avoiding prologue save/restore cost).
3. **Allocation Outcomes:**
   * **Full fit (`free_until[best] >= cur.end`):** Assign `best`.
   * **Partial fit (`cur.start < free_until[best] < cur.end`):** Assign `best` to `cur`, **split `cur` at `split_pos`** (just before the blocker/call), and insert tail child `[split_pos, cur.end)` into `unhandled`.
   * **Blocked (`free_until[best] <= cur.start`):** Pick active interval with the furthest `next_reg_use`:
     * If `cur`'s first use is further away: spill `cur` to `cur.spill_slot`, and if `cur` has a later `reg_required` use at `u`, split right before `u` so it reloads only when needed.
     * Else: evict and split the furthest active interval at `cur.start`, spill its tail, and assign its `PReg` to `cur`.
4. **Loop-Hoist Split Invariant:** If a chosen `split_pos` falls inside a natural loop and no use occurs between loop entry and `split_pos`, hoist the spill point immediately before the loop header so spill stores execute once outside the loop.

### 3.4 Step 3: Zero-Mutation `Edit` Stream
MAGNETO never mutates `VCode.insts`. All spills, reloads, fixed-reg moves, and `Reuse(idx)` pre-copies append to a flat `Vec<Edit>`:

```rust
struct Edit {
    pos: u32,       // exact half-point (2*i = before inst, 2*i+1 = after inst)
    from: Location,
    to: Location,
    class: RegClass,
}
```
Sort `edits` once by `pos` at the end of MAGNETO; MUZZLE zips `VInst[i]` with `edits` in one streaming pass.

---

## 4. Edge Resolution & Windmill Parallel-Move Cycle Breaking

Across every CFG edge `(A → B)`, collect parallel moves `M = { (src_k → dst_k) }` combining:
* Block-argument bindings (`edge_args`), and
* Split-interval reconciliations (where a live value occupies `Loc_A` at end of `A` and `Loc_B` at start of `B`).

### 4.1 Lazy Critical-Edge Splitting
* `M.is_empty()` → emit **nothing**.
* `A` has 1 successor → place moves at end of `A` (before `jmp B`).
* `B` has 1 predecessor → place moves at start of `B`.
* Critical edge (`A.succs == 2 && B.preds >= 2 && !M.is_empty()`) → allocate trampoline `VBlock T`, retarget `A → T → B`, and emit moves in `T`.

### 4.2 Linear-Time $O(M)$ Rideau–Serpette–Leroy ("Windmill") Serialization

Because every destination in a valid SSA/split edge is unique, every `Location` (`PReg` or `StackSlot`) maps to a dense flat ID (`0..32` for physical registers, `32 + slot` for stack slots) inside reusable scratch arrays on `CompilerCtx`:
* `writer[loc_id]` — index of the unique move writing to `loc_id` (or `NONE`).
* `src_count[loc_id]` — active move count currently reading from `loc_id`.

Draining all moves whose destination has `src_count == 0` via a ready stack eliminates every acyclic tree/chain in strictly $O(M)$ time. Every remaining unvisited move is mathematically guaranteed to belong to a disjoint simple cycle (in-degree 1, out-degree 1).

**Mixed Multi-Stack Cycle Rule (`s2s_count`):**
Counting `Stack -> Stack` edges inside each cycle handles every hardware constraint cleanly without wasting a second scratch register:
* `s2s_count == 0`: Break with `scratch_reg` (`r11` / `xmm15`), zero extra memory traffic.
* `s2s_count == 1`: Pivot on that exact `Stack -> Stack` move using `scratch_reg` (turns it into one load before the cycle + one store after; no inner move touches `scratch_reg`).
* `s2s_count >= 2`: Break with `emergency_slot` (single 8B/16B stack slot), leaving `scratch_reg` free for every `Stack -> Stack` transfer inside the cycle.

```rust
const NONE: u32 = 0xFFFF_FFFF;

struct WindmillScratch {
    writer: Vec<u32>,    // pre-filled with NONE; sized to num_pregs + max_spill_slots
    src_count: Vec<u32>, // pre-filled with 0
    ready: Vec<u32>,     // stack of ready move indices
    done: Vec<bool>,     // per-move completion flags
}

fn resolve_parallel_moves_linear(
    moves: &[(Location, Location)], // (src, dst)
    scratch_reg: PReg,              // r11 (GPR) or xmm15 (FPR)
    emergency_slot: Location,       // 8B/16B slot for cycles with >=2 Stack->Stack moves
    ctx: &mut WindmillScratch,
    out: &mut Vec<MoveOp>,
) {
    let m = moves.len();
    ctx.done.clear();
    ctx.done.resize(m, false);
    ctx.ready.clear();

    // 1. O(M) indexing pass
    for (i, &(s, d)) in moves.iter().enumerate() {
        if s == d {
            ctx.done[i] = true;
            continue;
        }
        ctx.writer[d.flat_id()] = i as u32;
        ctx.src_count[s.flat_id()] += 1;
    }

    // 2. Seed all initially unblocked moves (dst is not read by any move)
    for (i, &(_, d)) in moves.iter().enumerate() {
        if !ctx.done[i] && ctx.src_count[d.flat_id()] == 0 {
            ctx.ready.push(i as u32);
        }
    }

    // 3. Phase 1: O(M) drain of acyclic chains & trees
    while let Some(i) = ctx.ready.pop() {
        let (s, d) = moves[i as usize];
        ctx.done[i as usize] = true;
        ctx.writer[d.flat_id()] = NONE;
        emit_move(s, d, scratch_reg, out);

        let sid = s.flat_id();
        ctx.src_count[sid] -= 1;
        if ctx.src_count[sid] == 0 {
            let pred = ctx.writer[sid];
            if pred != NONE {
                ctx.ready.push(pred);
            }
        }
    }

    // 4. Phase 2: O(M) drain of remaining disjoint simple cycles
    for start in 0..m {
        if ctx.done[start] {
            continue;
        }

        // Fast path: 2-element GPR swap -> single x86-64 `xchg`
        let (s0, d0) = moves[start];
        let prev0 = ctx.writer[s0.flat_id()] as usize;
        if prev0 != start && moves[prev0].0 == d0 {
            if let (Location::Reg(ra), Location::Reg(rb)) = (s0, d0) {
                if ra.class() == RegClass::Gpr {
                    out.push(MoveOp::Xchg(ra, rb));
                    ctx.done[start] = true;
                    ctx.done[prev0] = true;
                    continue;
                }
            }
        }

        // Count Stack->Stack edges and choose optimal pivot
        let mut s2s_count = 0u32;
        let mut pivot = start;
        let mut cur = start;
        loop {
            let (s, d) = moves[cur];
            if s.is_stack() && d.is_stack() {
                s2s_count += 1;
                pivot = cur;
            }
            cur = ctx.writer[s.flat_id()] as usize;
            if cur == start {
                break;
            }
        }

        let temp = if s2s_count >= 2 {
            emergency_slot
        } else {
            Location::Reg(scratch_reg)
        };

        // Break cycle at pivot, drain backward, close cycle
        let (p_src, p_dst) = moves[pivot];
        emit_move(p_src, temp, scratch_reg, out);
        ctx.done[pivot] = true;

        let mut cur = ctx.writer[p_src.flat_id()] as usize;
        while cur != pivot {
            let (s, d) = moves[cur];
            emit_move(s, d, scratch_reg, out);
            ctx.done[cur] = true;
            cur = ctx.writer[s.flat_id()] as usize;
        }

        emit_move(temp, p_dst, scratch_reg, out);
    }

    // 5. O(M) cleanup (touch only used slots; never memset full scratch buffer)
    for &(s, d) in moves {
        ctx.src_count[s.flat_id()] = 0;
        ctx.writer[d.flat_id()] = NONE;
    }
}
```
