# 03 — Deep Dive #1.5: SLAMFIRE (TPDE-Inspired Single-Pass Fast Path)

**SLAMFIRE** (`--mode=slamfire`) is RAILGUN's ultra-fast debug/JIT firing mode used for `freak run`, `freak test`, `comptime` evaluation, and **IGNITER** JIT compilation. Modeled directly on the **TPDE** compiler backend architecture (which compiles 10–20× faster than LLVM `-O0` and ~4× faster than Cranelift), SLAMFIRE skips `VCode` completely and fuses instruction selection, local register allocation, and raw byte emission into **one forward pass** over `rgir`.

---

## 1. The 3-Pass Total Budget

Unlike multi-pass optimizing backends, SLAMFIRE touches each instruction at most **three times**:

| Pass | Complexity | Job |
| :--- | :--- | :--- |
| **Pass 1: Prep & RPO Layout** | $O(V + E)$ | Compute loop-contiguous RPO block order (reusing CONDENSER's `rpo`), count `use_count` per `ValueId`, and assign `StackSlot` fixed offsets below `rbp`. |
| **Pass 2: Coarse Block Liveness** | $O(V + E)$ | Record `(first_block_rpo, last_block_rpo, ends_at_boundary, crosses_call)` per `ValueId` in one flat array—no per-instruction bitsets! |
| **Pass 3: Fused Codegen + Patch** | $O(I)$ | Walk RPO blocks forward once, emitting raw x86-64/ARM64 bytes straight into **MUZZLE**'s unchecked cursor, then back-patch the reserved prologue/epilogue windows and branch displacements. |

---

## 2. Core Data Structure: The 16-Byte `ValueAssignment` Table

Every `ValueId` in the function maps directly (`assignments[val.0]`) to a single **16-byte struct** (4 entries per L1 cache line). Zero hash maps, zero linked lists.

```rust
// Flags byte bit layout
const VA_IN_REG: u8       = 1 << 0; // Currently resident in `phys_reg`
const VA_STACK_VALID: u8  = 1 << 1; // Stack slot already holds up-to-date value (skip spill writeback!)
const VA_LOCKED: u8       = 1 << 2; // Pinned for current instruction (eviction forbidden)
const VA_RECOMPUTABLE: u8 = 1 << 3; // StackAddr or small ConstInt: never spill, rematerialize!
const VA_FIXED_SLOT: u8   = 1 << 4; // Cross-block value with permanent canonical stack slot

// Exactly 16 bytes
struct ValueAssignment {
    remaining_uses: u32,  // Decremented on every operand read; 0 == value is dead!
    stack_off: i32,       // Negative offset from rbp (0 == unassigned)
    last_block: u16,      // Highest RPO block index where value is still live
    phys_reg: u8,         // Physical PReg encoding (valid iff VA_IN_REG)
    flags: u8,            // VA_* bitflags
    reg_class: u8,        // RegClass::Gpr (0) or RegClass::Fpr (1)
    _pad: [u8; 3],
}
```

### Register Bank State (Fits in 2 CPU Registers)

```rust
struct RegBank {
    allocatable_mask: u32,  // All allocatable GPRs (excludes rsp, rbp, r11)
    free_mask: u32,         // 1 = register is currently free
    locked_mask: u32,       // 1 = pinned for current instruction
    callee_used_mask: u32,  // Cumulative mask of callee-saved regs dirtied in this fn
    owner: [ValueId; 16],   // Which ValueId currently occupies PReg `r`
}
```

* **Grab a free register (1 cycle via BMI1):** `let reg = tzcnt(bank.free_mask); bank.free_mask &= !(1 << reg);`
* **Eviction when `free_mask == 0`:** Pick any register in `allocatable_mask & !locked_mask` (preferring one whose owner already has `VA_STACK_VALID` set so eviction emits **zero store instructions**!). Otherwise allocate a lazy `stack_off`, emit `mov [rbp - off], reg`, set `VA_STACK_VALID`, clear `VA_IN_REG`, and hand `reg` to the requester.

---

## 3. Five Key SLAMFIRE Mechanics

### 3.1 Operand Locking (Zero Self-Eviction Bugs)
When lowering a multi-operand instruction like `add %dst, %a, %b`:
1. Materialize `%a` into a register `rA` and set `locked_mask |= (1 << rA)`.
2. Materialize `%b` into `rB` (or keep `[rbp - off]` as a direct x86 memory operand!). Because `rA` is locked, loading `%b` can **never** evict `%a`.
3. Decrement `remaining_uses` for `%a` and `%b`.

### 3.2 Instant Two-Address Register Reuse
On x86-64, ALU ops overwrite their first operand (`add rA, rB`).
* **Fast path:** If `%a.remaining_uses == 0` (i.e., `%a` dies at this instruction) AND `%a` is in `rA`, immediately transfer ownership of `rA` to `%dst`! Emit `add rA, rB` with **zero copy instructions**.
* **Fallback:** If `%a` is still live (`remaining_uses > 0`), allocate a fresh register `rD`, emit `mov rD, rA; add rD, rB`, and keep `%a` untouched in `rA`.

### 3.3 Rematerialization Over Spilling
Values flagged `VA_RECOMPUTABLE` (`ConstInt` fitting in 32 bits, `StackAddr`) are **never** spilled to a stack slot. If evicted from a register, SLAMFIRE simply clears `VA_IN_REG`; the next use re-emits `mov reg, imm` or `lea reg, [rbp - slot_off]` directly.

### 3.4 Spill-at-Merge Canonicalization (Cross-Block Simplicity)
To avoid cross-block dataflow fixpoints while keeping straight-line code fast:
* Any `ValueId` live across a basic block boundary (or declared as a `BlockParam`) gets a permanent `VA_FIXED_SLOT` stack offset assigned lazily on first spill or branch.
* **Single-predecessor fallthrough (`br B` where `B.preds.len == 1` and `B` is next in RPO):** Do **not** flush! Keep all live values hot in registers straight into `B`, renaming block args directly in `owner[]`.
* **Multi-predecessor merges & backedges:** Before emitting `jmp`/`jcc`, flush any dirty live-out registers (`!VA_STACK_VALID`) to their fixed stack slots and write each block-argument value into the target block parameter's canonical stack slot (using `r11` for slot-to-slot copies). At entry to a multi-predecessor block, `free_mask = allocatable_mask`—every live value loads lazily from its canonical slot on first use.

### 3.5 Deferred Prologue & Epilogue Patching
Because SLAMFIRE emits machine bytes *before* knowing the final spill frame size or which callee-saved registers get touched:
1. **Always establish a frame pointer (`rbp`)** so every `[rbp - off]` stack offset is valid immediately during emission.
2. At function start, reserve a **fixed-size prologue window** (40 bytes on SysV, 64 bytes on Win64 to accommodate non-volatile XMM saves + optional `__chkstk` call):
   ```asm
   push rbp
   mov  rbp, rsp
   ; [RESERVED WINDOW: callee-saved pushes + sub rsp, aligned_frame_size + __chkstk]
   ```
3. Emit the entire function body in one forward pass, recording the offset of every `ret` epilogue window and every forward branch patch site.
4. Once the final `max_stack_off` and `callee_used_mask` are known:
   * Align `frame_size` to 16 bytes (including Win64 32-byte outgoing call shadow space if `has_calls`).
   * Patch the prologue window with the exact `push <callee_reg>` sequence + `sub rsp, frame_size` (and `call __chkstk` if Win64 and `frame_size > 4096`), filling leftover bytes with optimal multi-byte x86-64 NOPs (`0F 1F ...`).
   * Patch each recorded epilogue window identically (`lea rsp, [rbp - callee_bytes]`, `pop <callee_regs>`, `pop rbp`, `ret`).
   * Patch all forward `jmp`/`jcc` `rel32` displacements directly in the byte buffer.

---

## 4. Worked Trace on `@sum_to` (System V x86-64)

Input `rgir` from Deep Dive #1:
```text
fn sysv @sum_to(i64 %n) -> i64 {
entry(%n: i64):
  %c0 = const.i64 0; %c1 = const.i64 1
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

**SLAMFIRE Single-Pass Execution:**
1. **`entry`:** `%n` arrives in `rdi` (assigned permanent slot `[rbp - 8]` since it crosses into `loop`). `%c0`, `%c1` marked `VA_RECOMPUTABLE`. Before `br loop(%c0, %c0)` (multi-pred target), spill `%n` (`mov [rbp - 8], rdi`) and initialize `loop` param slots: `mov qword [rbp - 16], 0` (`%i`) and `mov qword [rbp - 24], 0` (`%acc`). Fall through directly into `loop` (zero `jmp` emitted!).
2. **`loop`:** Load `%i` into `rax`, fuse `icmp.sle` + `cond_br` directly into `cmp rax, [rbp - 8]; jg .exit` (memory operand for `%n`—zero wasted register!). Because `body` is a single-predecessor fallthrough, keep `%i` live in `rax` and rename `%i2 → rax` with zero stack reload!
3. **`body`:** Load `%acc2` into `rcx`, emit `add rcx, rax` (`%next_acc` reuses `rcx`), emit `add rax, 1` (`%next_i` reuses `rax` via rematerialized imm `1`). Write back loop params (`mov [rbp - 16], rax; mov [rbp - 24], rcx`) and emit `jmp .loop`.
4. **`exit`:** `mov rax, [rbp - 24]`, emit epilogue window (`mov rsp, rbp; pop rbp; ret`).
5. **Back-patch:** Zero callee-saved regs dirtied, frame size = 32 bytes (16-byte aligned). Patch `.exit` `rel32` and `.loop` `rel32`.

**Result:** Compiled in **microseconds** with zero `VCode` allocation, zero graph building, and clean, debuggable x86-64 machine code. When tighter loops or smaller binaries are needed, switch to **`APFSDS`**, **`HEAT-FS`**, or **`HESH`**.
