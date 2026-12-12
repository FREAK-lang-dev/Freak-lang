# 02 — Deep Dive #1: `rgir` Memory Layout & CONDENSER

This document locks down the exact in-memory arena structures, SSA invariants, dominance computation, canonical query hashing, verification error catalog, light optimization passes, and textual/binary serialization formats for **Railgun IR (`rgir`)** and **CONDENSER**.

---

## 1. Flat Arena Memory Layout (`rgir`)

Everything inside a RAILGUN `Function` lives in contiguous, arena-allocated arrays indexed by 32-bit opaque handles. No heap-allocated AST nodes, no pointer chasing, and no per-instruction dynamic vectors.

### 1.1 Packed Handles & Scalar-Only Type System

FREAK's frontend lowers structs, tuples, and tagged enums into explicit byte sizes, alignments, and `ptr_add` field offsets before emitting `rgir`. Consequently, `rgir` needs **zero aggregate types** and **no type interner**—every type fits in 1 byte (`u8`):

```rust
// Sentinel for "absent / null handle"
const NONE_U32: u32 = 0xFFFF_FFFF;

#[repr(transparent)] struct BlockId(u32);
#[repr(transparent)] struct InstId(u32);
#[repr(transparent)] struct ValueId(u32);
#[repr(transparent)] struct StackSlotId(u32);
#[repr(transparent)] struct FuncRefId(u32);   // Index into Module.func_sigs
#[repr(transparent)] struct GlobalRefId(u32); // Index into Module.globals

#[repr(u8)]
enum Type {
    Void  = 0,
    I1    = 1,
    I8    = 2,
    I16   = 3,
    I32   = 4,
    I64   = 5,
    F32   = 6,
    F64   = 7,
    Ptr   = 8,  // Target pointer width (64-bit on x86-64 / AArch64)
    V4I32 = 9,  // 128-bit SIMD: 4x i32
    V4F32 = 10, // 128-bit SIMD: 4x f32
    V2F64 = 11, // 128-bit SIMD: 2x f64
    V8I32 = 12, // 256-bit AVX2 SIMD: 8x i32 (used by HEAT-FS auto-vectorizer)
    V8F32 = 13, // 256-bit AVX2 SIMD: 8x f32
    V4F64 = 14, // 256-bit AVX2 SIMD: 4x f64
}
```

### 1.2 Separating `Value` From `Inst`

Every SSA value has **exactly one** definition: either a block parameter or an instruction result. Separating `ValueData` from `InstNode` keeps instructions fixed-size and supports multi-result operations cleanly:

```rust
#[repr(u8)]
enum ValueDefKind {
    BlockParam = 0,
    InstResult = 1,
}

// 12 bytes per SSA value
struct ValueData {
    ty: Type,               // u8
    def_kind: ValueDefKind, // u8
    def_index: u16,         // parameter index or result index (0 for normal ops)
    def_owner: u32,         // BlockId (if BlockParam) or InstId (if InstResult)
    use_count: u32,         // exact use count for O(1) folding/DCE checks
}
```

### 1.3 Fixed 32-Byte `InstNode` + Flat Side Pools

Each `InstNode` is packed to **exactly 32 bytes** (two instructions per 64-byte L1 cache line). Binary/unary operations store operands directly inline (`args: [ValueId; 2]`), covering ~85% of all IR instructions with zero indirection. Variable-length lists (`call` args, branch args, block params) spill into contiguous side pools via a 6-byte `PoolSlice`:

```rust
#[derive(Copy, Clone)]
struct PoolSlice {
    start: u32,
    len: u16,
}

// Exactly 32 bytes (align 4)
struct InstNode {
    opcode: Opcode,       // u8 (offset 0)
    flags: u8,            // u8: SubOp (icmp/fcmp pred), volatile, nowrap, pure (offset 1)
    result_ty: Type,      // u8 (offset 2)
    _pad: u8,             // u8 (offset 3)
    result: ValueId,      // u32 (offset 4)  -- NONE_U32 if void
    args: [ValueId; 2],   // 8B  (offset 8)  -- inline operands 0 and 1
    aux: u32,             // u32 (offset 16) -- pool idx / const idx / stack slot / target
    prev: InstId,         // u32 (offset 20) -- intrusive doubly-linked list inside block
    next: InstId,         // u32 (offset 24)
    block: BlockId,       // u32 (offset 28) -- owning BlockId for O(1) dominance queries
}
```

**Why an intrusive `u32` doubly-linked list inside `Vec<InstNode>`:**
* **O(1) insert, delete, and block splice** during CONDENSER, HE-VT, and HEAT-FS without shifting elements or allocating per-block vectors.
* **Tombstones:** Deleted instructions are unlinked and marked `Opcode::Dead`; memory frees in bulk when the arena resets.

### 1.4 Function Arena & Side Pools

```rust
struct BranchEdge {
    target: BlockId,
    args: PoolSlice,      // slice into Function.value_pool
}

struct CallPayload {
    callee: FuncRefId,    // or NONE_U32 for indirect call (callee ptr in args[0])
    sig: SigId,
    args: PoolSlice,      // slice into Function.value_pool
}

struct StackSlot {
    size: u32,
    align: u32,           // must be power of two >= 1
    flags: u8,            // e.g., NO_REDZONE (for HE-VT internal slots)
}

struct BlockData {
    params: PoolSlice,    // slice into Function.value_pool (blocks[0].params == fn params)
    first_inst: InstId,
    last_inst: InstId,    // MUST be a terminator opcode
    preds: PoolSlice,     // slice into Function.pred_pool (rebuilt by CFG analysis)
    cold_hint: bool,      // true for panic/error/HE-VT trap blocks (used by HESH & RIFLING)
}

struct Function {
    name: SymbolId,
    sig: SigId,
    call_conv: CallConv,  // Fast | SysV | Win64 | Aapcs64 | SpirvKernel

    blocks: Vec<BlockData>,
    insts: Vec<InstNode>,
    inst_locs: Vec<SrcLoc>, // Parallel side array for TRACER (never bloats InstNode!)
    values: Vec<ValueData>,

    // Contiguous side pools
    value_pool: Vec<ValueId>,
    const_pool: Vec<u64>,       // exact 64-bit bits for int/float constants
    branch_pool: Vec<BranchEdge>,
    call_pool: Vec<CallPayload>,
    stack_slots: Vec<StackSlot>,
    pred_pool: Vec<BlockId>,

    // Cached analysis (populated by CONDENSER)
    rpo: Vec<BlockId>,
    rpo_num: Vec<u32>,
    idom: Vec<u32>,
    dom_in: Vec<u32>,
    dom_out: Vec<u32>,
    canonical_hash: [u8; 16],   // 128-bit BLAKE3 digest
}
```

---

## 2. Complete Core Opcode Table (`rgir` v0.1)

| Category | Opcode | Inline Args / Aux | Result Type | Semantics |
| :--- | :--- | :--- | :--- | :--- |
| **Meta** | `Dead` | — | `Void` | Tombstone (unlinked) |
| **Const** | `ConstInt` | `aux = const_pool idx` | `I1..I64` | Integer immediate |
| | `ConstFloat` | `aux = const_pool idx` | `F32 / F64` | IEEE-754 bit pattern |
| | `ConstNull` | — | `Ptr` | Null pointer `0` |
| | `GlobalAddr` | `aux = GlobalRefId` | `Ptr` | Address of module static/string |
| | `FuncAddr` | `aux = FuncRefId` | `Ptr` | Function pointer address |
| | `Copy` | `args[0] = val` | `ty(val)` | Explicit value copy hint |
| **Int ALU** | `Add`, `Sub`, `Mul` | `args[0..2]` | `ty(a)` | Two's complement wrapping (flags: `nsw`/`nuw` hints) |
| | `SDiv`, `UDiv`, `SRem`, `URem` | `args[0..2]` | `ty(a)` | Traps on div-by-zero / `INT_MIN / -1` |
| | `And`, `Or`, `Xor` | `args[0..2]` | `ty(a)` | Bitwise logical |
| | `Shl`, `AShr`, `LShr` | `args[0..2]` | `ty(a)` | Shift amount masked to `bitwidth - 1` |
| **Float ALU** | `FAdd`, `FSub`, `FMul`, `FDiv` | `args[0..2]` | `F32 / F64` | IEEE-754 round-to-nearest-even |
| | `FNeg` | `args[0]` | `F32 / F64` | Sign-bit flip (bitwise XOR) |
| **SIMD** | `Splat` | `args[0] = scalar` | `V*` | Broadcast scalar to all vector lanes |
| | `ExtractLane`, `InsertLane` | `args[0..2]`, `aux = lane` | scalar / `V*` | Lane read/write |
| | `VAdd`, `VSub`, `VMul`, `VFma` | `args[0..2]` (`VFma`: pool) | `V*` | Packed lane arithmetic |
| **Compare** | `ICmp` | `args[0..2]`, `flags = ICmpCC` | `I1` | `eq, ne, slt, sle, sgt, sge, ult, ule, ugt, uge` |
| | `FCmp` | `args[0..2]`, `flags = FCmpCC` | `I1` | `oeq, olt, ole, ogt, oge, one, ord, uno` |
| **Casts** | `SExt`, `ZExt`, `Trunc` | `args[0]` | `result_ty` | Integer width conversion |
| | `SIToFP`, `UIToFP` | `args[0]` | `F32 / F64` | Int → Float |
| | `FPToSI`, `FPToUI` | `args[0]` | `I8..I64` | Float → Int (truncating toward zero) |
| | `FPExt`, `FPTrunc` | `args[0]` | `F64 / F32` | Float width conversion |
| | `Bitcast` | `args[0]` | `result_ty` | Equal-bitwidth raw reinterpretation |
| | `IntToPtr`, `PtrToInt` | `args[0]` | `Ptr / I64` | Pointer/integer bit conversion |
| **Memory** | `StackAddr` | `aux = StackSlotId` | `Ptr` | Recomputable address of stack slot |
| | `PtrAdd` | `args[0] = ptr`, `args[1] = i64` | `Ptr` | Byte-offset pointer arithmetic |
| | `Load` | `args[0] = ptr`, `aux = align` | `result_ty` | Load scalar/vector (`flags`: volatile, non-temporal) |
| | `Store` | `args[0] = val`, `args[1] = ptr`, `aux = align` | `Void` | Store scalar/vector (`flags`: volatile) |
| **Control** | `Call` | `aux = call_pool idx` | `sig.ret` | Direct function call |
| | `CallIndirect` | `args[0] = fn_ptr`, `aux = call_pool idx` | `sig.ret` | Indirect function pointer call |
| | `Br` | `aux = branch_pool idx` | `Void` | Unconditional branch with block args |
| | `CondBr` | `args[0] = i1`, `aux = branch_pool idx` (`[t, f]`) | `Void` | Conditional branch (`branch_pool[aux]` = true, `[aux+1]` = false) |
| | `Ret` | `args[0] = val` (or `NONE` if void) | `Void` | Return from function |
| | `Trap` | `aux = trap_code` | `Void` | Unconditional hardware trap (`ud2` / `brk #1`) |

---

## 3. SSA Invariants, Block Arguments & Dominance

### 3.1 Block-Argument Rules
1. **Entry Owns Function Parameters:** `blocks[0].params` *are* the function's incoming parameters. `blocks[0]` MUST NOT have any incoming predecessor edges. (If the source language loops back to the entry block, emit a zero-instruction preheader `entry` that branches to `loop`.)
2. **Strict Edge Signature Match:** Every `BranchEdge { target, args }` MUST satisfy `args.len == blocks[target].params.len` and `values[args[k]].ty == values[target_params[k]].ty` for all `k`.
3. **Simultaneous Parallel Semantics:** On `br target(%a, %b)`, all arguments are evaluated simultaneously before writing target parameters. `br loop(%b, %a)` swaps values cleanly without IR temporaries.
4. **Critical Edges Legal in `rgir`:** Because edge arguments attach to the edge rather than the target block, critical edges are valid in `rgir`. BREECH/MAGNETO split critical edges lazily only when non-empty register moves must be emitted.

### 3.2 Cooper–Harvey–Kennedy (CHK) Iterative Dominators + Euler Timestamps

Skip Lengauer–Tarjan. CHK operates on a single flat `Vec<u32>`, takes ~35 lines of code, converges in 2 passes on reducible CFGs, and wins on wall-clock time due to L1 cache locality.

1. **Compute RPO:** Iterative DFS from `blocks[0]` pushing blocks to `postorder` after visiting successors (`true` edge before `false` edge for determinism). Reverse to build `rpo[0..N]` and `rpo_num[BlockId]`. Unreachable blocks have `rpo_num == NONE_U32`.
2. **Compute `idom` (indexed by RPO number):**
```rust
fn compute_dominators(rpo: &[BlockId], preds_rpo: &[Vec<u32>]) -> Vec<u32> {
    let n = rpo.len();
    let mut idom = vec![NONE_U32; n];
    idom[0] = 0;

    let intersect = |mut b1: u32, mut b2: u32, idom: &[u32]| -> u32 {
        while b1 != b2 {
            while b1 > b2 { b1 = idom[b1 as usize]; }
            while b2 > b1 { b2 = idom[b2 as usize]; }
        }
        b1
    };

    let mut changed = true;
    while changed {
        changed = false;
        for b in 1..n {
            let mut new_idom = NONE_U32;
            for &p in &preds_rpo[b] {
                if idom[p as usize] != NONE_U32 {
                    new_idom = if new_idom == NONE_U32 {
                        p
                    } else {
                        intersect(p, new_idom, &idom)
                    };
                }
            }
            if idom[b] != new_idom {
                idom[b] = new_idom;
                changed = true;
            }
        }
    }
    idom
}
```
3. **O(1) Dominance Queries via Euler Tour:** Build dominator-tree child lists from `idom`, run one DFS recording `(dom_in[b], dom_out[b])`. Then:
```rust
#[inline]
fn dominates(a_rpo: u32, b_rpo: u32, dom_in: &[u32], dom_out: &[u32]) -> bool {
    dom_in[a_rpo as usize] <= dom_in[b_rpo as usize]
        && dom_out[b_rpo as usize] <= dom_out[a_rpo as usize]
}
```

---

## 4. Alpha-Normalized Canonical Hashing (FREAK Query Cache)

Raw arena hashing breaks whenever dead instructions or allocation order shift `ValueId`/`BlockId` indices. CONDENSER computes a 128-bit **BLAKE3** canonical hash in **one linear forward pass** that produces identical digests for any two alpha-equivalent functions:

1. **Hash Header:** Feed `(call_conv, sig.ret, sig.params[..])`.
2. **Pre-assign `canon_block[b] = rpo_num[b]`** for all reachable blocks (ignoring unreachable dead blocks).
3. **Dense On-the-Fly Renumbering:**
   * `canon_val: Vec<u32>` assigns `0, 1, 2, ...` to each `ValueId` at its definition site (block params first, then each live instruction result in linked-list order).
   * `canon_slot: Vec<u32>` assigns `0, 1, 2, ...` to each `StackSlotId` on first reference and hashes its `(size, align)` at that moment (unused stack slots are ignored).
4. **Stream Each Reachable Block in RPO Order:**
   * Hash block marker + `params.len` + parameter types.
   * For each live instruction in linked-list order:
     * Hash `(opcode, flags, result_ty)`.
     * Hash each operand's `canon_val[op]` (SSA dominance guarantees every operand—including values passed along backedges—is already defined and numbered before this instruction is reached!).
     * Hash constants as exact raw `u64` bits (preserves `-0.0` vs `+0.0`).
     * For `Call` / `GlobalAddr` / `FuncAddr`, hash the **symbol name UTF-8 bytes + signature**, never the local module index.
     * For terminators, hash `canon_block[edge.target]` + `canon_val[arg]` for each edge (`true` before `false`).

---

## 5. CONDENSER Verifier Error Catalog (`rgir-verify`)

Runs automatically in debug builds and inside **RANGE**'s crash reducer to reject malformed IR mutants immediately.

| Error Code | Category | Invariant Enforced |
| :--- | :--- | :--- |
| **`E001`** | CFG | Function has 0 blocks, or `blocks[0]` (entry) has incoming predecessors. |
| **`E002`** | CFG | Basic block is empty or `last_inst` is not a terminator (`Br`, `CondBr`, `Ret`, `Trap`). |
| **`E003`** | CFG | A terminator instruction appears before `last_inst` inside a block. |
| **`E004`** | Arena | Dangling `BlockId`/`ValueId`/`StackSlotId`/`FuncRefId` or out-of-bounds `PoolSlice`. |
| **`E005`** | Type | Operand type violates opcode contract (e.g., `FAdd` on `I64`, mismatched binary widths, non-`I1` `CondBr`). |
| **`E006`** | Type | `Ret` value type disagrees with function return type. |
| **`E007`** | Type | `Load`/`Store` address is not `Ptr`, or `PtrAdd` offset is not `I64`. |
| **`E008`** | Block Args | Edge argument count or type disagrees with target block `params`. |
| **`E009`** | Dominance | Value used before its definition within the same block. |
| **`E010`** | Dominance | Value defined in block `D` used in block `U` where `D` does not dominate `U`. |
| **`E011`** | Alignment | `StackSlot`, `Load`, or `Store` alignment is `0` or not a power of two. |
| **`E012`** | Call ABI | `Call` / `CallIndirect` argument count, argument types, or result type disagree with `Sig`. |

---

## 6. CONDENSER's 4 High-ROI Linear Passes (`apfsds` / `hesh` / pre-`heat-fs`)

Every pass runs in strictly $O(V + E)$ time with zero unbounded fixpoint loops.

### Pass 1: Reachability & Loop-Contiguous RPO Layout
* Drop unreachable blocks from `rpo`.
* Detect natural loop headers via backedges `(u → h)` where `dominates(h, u)`.
* Order blocks so loop body blocks sit contiguously right after header `h`, pushing loop exits and `cold_hint` blocks after the loop.
* **Payoff:** Prevents MAGNETO's linear scan from stretching live intervals across unrelated cold blocks, eliminating false register spills.

### Pass 2: Forward Constant Folding & Local Algebraic Identities
Single RPO forward pass maintaining `const_val[ValueId]`:
* Fold constant integer/float arithmetic, shifts, casts, `ICmp`, and `FCmp`.
* Fold `CondBr` with constant `I1` condition into unconditional `Br` (triggering a quick reachability prune if any branch folded).
* Apply zero-cost local algebraic identities:
  * `add x, 0 → x`, `sub x, 0 → x`, `sub x, x → 0`
  * `mul x, 1 → x`, `mul x, 0 → 0`, `mul x, 2^k → shl x, k`
  * `udiv x, 2^k → lshr x, k`, `urem x, 2^k → and x, (2^k - 1)`
  * `and x, 0 → 0`, `and x, -1 → x`, `or x, 0 → x`, `xor x, x → 0`

### Pass 3: Copy Propagation, Trivial Block-Arg Pruning & Block Merging
* Maintain a redirect table `resolve[ValueId]`; elide every `Copy` instruction on the fly.
* **Trivial block param:** If every incoming edge argument for parameter `%p` is either `%p` itself (self-loop) or one unique value `%v`, replace `%p` with `%v` and delete `%p` from `B.params` and all incoming edges.
* **Single-predecessor block merge:** If `A` ends in `Br B(args)` and `B` has `preds.len == 1` (`B != A`), map `B.params → args`, splice `B`'s instruction list onto `A`, and remove `B`.

### Pass 4: Backward Dead Code & Dead Block-Arg Elimination
* Seed a worklist with effectful roots: `Store`, `Call`/`CallIndirect` (unless flagged `pure`), `Ret`, `Trap`, `Br`, `CondBr`, and volatile `Load`.
* Pop live instructions and mark operand definitions live.
* When a block parameter `%p` at index `k` of block `B` is marked live, mark incoming edge argument `k` on every predecessor edge of `B` live.
* Unlink unmarked instructions (`Opcode::Dead`) and strip unmarked block parameters from both `B.params` and all incoming edges.

### Explicit Non-Goals for CONDENSER (The `APFSDS` Compile-Speed Firewall)
GVN, `MemorySSA`, LICM, loop unrolling, auto-vectorization, and interprocedural LTO inlining stay **strictly out** of CONDENSER so `APFSDS` builds remain fast. Those heavy transforms live exclusively inside **`HEAT-FS`** (Document `10`).

---

## 7. Textual `.rgir` Grammar & Binary `.rgbc` Wire Format

### 7.1 Textual `.rgir` Syntax (Round-Trip Exact)
Used by **SCOPE** dumps, **RANGE** crash reproducers, and golden compiler tests:

```text
; Module header
module "math_utils"

global @g_table: align 8 = [0x01, 0x00, 0x00, 0x00]

fn sysv @sum_to(i64 %n) -> i64 {
  slot %s0: size 16, align 8

entry(%n: i64):
  %c0 = const.i64 0
  %c1 = const.i64 1
  br loop(%c0, %c0)

loop(%i: i64, %acc: i64):
  %cond = icmp.sle %i, %n
  cond_br %cond, body(%i, %acc), exit(%acc)

body(%i2: i64, %acc2: i64):
  %next_acc = add %acc2, %i2
  %next_i = add %i2, %c1
  br loop(%next_i, %next_acc)

exit(%res: i64):
  ret %res
}
```

### 7.2 Binary `.rgbc` Cache & LTO Wire Format (Zero-Copy Friendly)
Used both when FREAK persists compiled query artifacts to disk and when **FUSE** merges modules for **`HEAT-FS`** whole-program LTO:
* **Magic & Version (8 bytes):** `b"RGBC\x01\x00\x00\x00"`
* **String/Symbol Table:** Length-prefixed UTF-8 blob.
* **Function Directory:** Array of `(symbol_id, canonical_hash[16], byte_offset, byte_len)` enabling random-access loading of a single changed function without parsing the rest of the module.
* **Per-Function Payload:** Flat dumps of compacted `blocks`, `insts` (stripped of tombstones), `values`, `value_pool`, `const_pool`, `branch_pool`, `call_pool`, and `stack_slots`—deserializable via direct slice copies with bounds validation.
