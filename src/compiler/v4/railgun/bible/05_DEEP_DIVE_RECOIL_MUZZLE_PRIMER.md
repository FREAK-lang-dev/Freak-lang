# 05 — Deep Dive #3: RECOIL (ABI), MUZZLE (Binary Encoder) & PRIMER (Runtime)

This document defines the bare-metal OS/hardware boundary: calling convention tables and stack frame math (**RECOIL**), raw x86-64 & SPIR-V binary encoding with jump relaxation (**MUZZLE**), freestanding runtime assembly glue (**PRIMER**), and the universal **`ObjectArtifact`** schema shared across the entire toolchain.

---

## 1. RECOIL: Calling Conventions & Exact Stack Frame Layouts

### 1.1 ABI Comparison Matrix

| Property | System V AMD64 (Linux / macOS) | Win64 (Windows x64) | AAPCS64 (ARM64) |
| :--- | :--- | :--- | :--- |
| **Int/Ptr Args** | `rdi, rsi, rdx, rcx, r8, r9` (6) | `rcx, rdx, r8, r9` (4) | `x0..x7` (8) |
| **Float/SIMD Args** | `xmm0..xmm7` (8) | `xmm0..xmm3` (4) *(shared slot index with GPRs!)* | `v0..v7` (8) |
| **Return Regs** | `rax`, `rdx` / `xmm0`, `xmm1` | `rax` / `xmm0` | `x0`, `x1` / `v0`, `v1` |
| **Callee-Saved GPRs** | `rbx, rbp, r12, r13, r14, r15` | `rbx, rbp, rdi, rsi, r12, r13, r14, r15` | `x19..x28, x29(fp), x30(lr)` |
| **Callee-Saved FPRs** | **None** (`xmm0..15` volatile) | **`xmm6..xmm15` (full 128-bit!)** | `d8..d15` (low 64-bit only) |
| **Reserved / Platform** | `rsp`, scratch `r11` / `xmm15` | `rsp`, scratch `r11` / `xmm15`*(must save!)* | `sp`, `x18`(OS reserved!), scratch `x16`/`v31` |
| **Shadow Space** | None (`0` bytes) | **32 bytes** allocated by caller above ret addr | None |
| **Red Zone** | 128 bytes below `rsp` (leaf only) | **FORBIDDEN (`0` bytes)** | None (Linux), 128B (macOS) |
| **Stack Alignment** | 16-byte aligned *before* `call` | 16-byte aligned *before* `call` | **Strictly 16-byte aligned at all times** |
| **Stack Probe** | Optional (`-fstack-clash-protection`) | **Mandatory `__chkstk` if frame > 4096 B** | Optional / Win64 ARM64 `__chkstk` |

> **Win64 Argument Slot Trap:** On Win64, integer and float arguments share positional slots `0..3`. For `fn foo(i64 a, f64 b, i64 c)`: `a → rcx` (slot 0), `b → xmm1` (slot 1, NOT `xmm0`!), `c → r8` (slot 2). Getting this wrong corrupts every mixed-signature Win32/C call!

### 1.2 Exact Stack Frame Layout (x86-64)

At callee entry immediately after `call`, `rsp % 16 == 8` (because `call` pushed the 8-byte return address). Pushing `rbp` restores `rsp % 16 == 0`.

```text
High Addresses
  +-----------------------------------------+
  | Incoming stack args (arg 5+ Win64 / 7+) |  [rbp + 48] (Win64) / [rbp + 16] (SysV)
  +-----------------------------------------+
  | Caller Shadow Space (Win64 ONLY: 32 B)  |  [rbp + 16 .. rbp + 47]
  +-----------------------------------------+
  | Return Address (pushed by `call`)       |  [rbp + 8]
  +-----------------------------------------+
  | Saved rbp (pushed by prologue)          |  <-- rbp (16-byte aligned!)
  +-----------------------------------------+
  | Saved Callee-Saved GPRs (8 B each)      |  [rbp - 8*N]
  +-----------------------------------------+
  | Alignment Padding (0 or 8 B)            |  (ensures 16B alignment for XMM saves)
  +-----------------------------------------+
  | Saved Callee-Saved XMMs (Win64: 16 B ea)|  movdqa [rbp - off], xmm6..15
  +-----------------------------------------+
  | HE-VT Stack Canary (if --mode=he-vt)    |  8B guard checked before `ret`
  +-----------------------------------------+
  | User Stack Slots (+ HE-VT Redzones)     |  aligned to slot.align
  +-----------------------------------------+
  | MAGNETO Spill Slots + Emergency Slot    |  8B (GPR) / 16B (FPR)
  +-----------------------------------------+
  | Outgoing Stack Args (for calls > regs)  |  [rsp + 32..] (Win64) / [rsp + 0..] (SysV)
  +-----------------------------------------+
  | Outgoing Shadow Space (Win64 ONLY: 32 B)|  [rsp + 0 .. rsp + 31]
  +-----------------------------------------+  <-- rsp (MUST be 16-byte aligned!)
Low Addresses
```

### 1.3 Frame Alignment Formula
Let `callee_gpr_bytes = 8 * popcnt(used_callee_gprs)`.  
Let `body_bytes = xmm_save_bytes + canary_bytes + user_slots_bytes + spill_bytes + outgoing_args_bytes + shadow_bytes`.  
Round `total = callee_gpr_bytes + body_bytes` up to a multiple of 16:  
`sub_rsp_amount = align_up(total, 16) - callee_gpr_bytes`.  
Because `push rbp` already brought `rsp % 16 == 0`, pushing `callee_gpr_bytes` followed by `sub rsp, sub_rsp_amount` guarantees `rsp % 16 == 0` at every outgoing `call`.

---

## 2. MUZZLE: Raw x86-64 Binary Encoding, Jump Relaxation & SPIR-V

### 2.1 Instruction Layout & Byte Formulas

An x86-64 instruction consists of: `[Legacy Prefixes] [REX / VEX] [Opcode 1-3B] [ModRM] [SIB] [Disp 0/1/4B] [Imm 0/1/2/4/8B]` (max 15 bytes).

* **REX Prefix:** `0x40 | (W << 3) | (R << 2) | (X << 1) | B`
  * `W = 1` → 64-bit operand size.
  * `R = 1` → high bit of `ModRM.reg` (selects `r8..r15` / `xmm8..xmm15`).
  * `X = 1` → high bit of `SIB.index`.
  * `B = 1` → high bit of `ModRM.rm`, `SIB.base`, or opcode `+rd`.
* **VEX Prefix (for AVX2 / BMI1 in `HEAT-FS`):**
  * 2-byte `C5`: `[0xC5, (~R<<7) | (~vvvv<<3) | (L<<2) | pp]` (for `0F` map with `W=0, X=0, B=0`).
  * 3-byte `C4`: `[0xC4, (~R<<7)|(~X<<6)|(~B<<5)|mmmmm, (W<<7)|(~vvvv<<3)|(L<<2)|pp]` (`L=1` selects 256-bit `ymm0..15`).
* **ModRM Byte:** `(mod << 6) | ((reg & 7) << 3) | (rm & 7)`
* **SIB Byte:** `(scale_log2 << 6) | ((index & 7) << 3) | (base & 7)`

### 2.2 The Four Classic x86-64 Encoding Traps (Enforce in Unit Tests!)

1. **`rsp` / `r12` (`rm & 7 == 4`) as memory base:** ALWAYS requires a SIB byte! Emit `ModRM.rm = 4` + `SIB = 0x24` (`scale=0, index=4 (none), base=4 (rsp/r12)`).
2. **`rbp` / `r13` (`rm & 7 == 5`) with `disp == 0`:** `mod = 0b00, rm = 5` encodes **RIP-relative** `[rip + disp32]`, NOT `[rbp]`! To encode `[rbp]` or `[r13]`, force `mod = 0b01` with `disp8 = 0x00`.
3. **`rsp` cannot be a SIB index:** `REX.X = 0, SIB.index = 4` means "no index register". (`r12` with `REX.X = 1, SIB.index = 4` *is* a legal index!)
4. **8-bit uniform registers (`spl`, `bpl`, `sil`, `dil`):** Accessing low 8 bits of `rsp/rbp/rsi/rdi` REQUIRES an explicit `REX = 0x40` prefix; without REX, encodings `4..7` map to `ah/ch/dh/bh`!

### 2.3 Unchecked Byte Cursor (Hot-Loop Optimization)
Before encoding each basic block of `K` instructions:
```rust
buf.reserve(K * 15 + 32); // 15 bytes = architectural max x86-64 instruction size
let mut ptr = buf.as_mut_ptr().add(buf.len());
// Inside block loop: raw pointer writes (*ptr = byte; ptr += 1) with ZERO bounds checks!
buf.set_len(ptr.offset_from(buf.as_ptr()) as usize);
```

### 2.4 Two-Phase Jump Relaxation (`rel8` vs `rel32`)
* **`SLAMFIRE`:** Always emit 32-bit relative jumps (`E9 rel32`, `0F 8x rel32`) and patch in one O(1) pass.
* **`APFSDS` / `HEAT-FS` / `HESH`:** Record every branch site in `Fixup { inst_offset, target_block, kind }`. Optimistically size intra-function jumps as 2-byte `rel8` (`EB rel8` / `7x rel8`). Run a fast fixed-point loop widening any branch whose `|target_off - next_pc| > 127` to `rel32` (converges in 1–2 passes), then emit final bytes. (`HESH` runs an extra pass reordering cold blocks to maximize `rel8` hits.)

### 2.5 MUZZLE SPIR-V Word Emitter (For `SALVO` & FREAK GPU Kernels)
SPIR-V is a flat little-endian stream of `u32` words (5-word header + `(word_count << 16) | opcode` instructions) operating directly on SSA IDs—making it ~4× simpler to emit than x86-64 because it skips BREECH/MAGNETO/RECOIL entirely and lowers `rgir` (with `CallConv::SpirvKernel`) straight to `.spv` words! See Document `11` for exact SPIR-V lowering rules.

---

## 3. PRIMER: Bare-Metal Runtime & Assembly Glue

PRIMER (`railgun/primer/`) is linked automatically into every RAILGUN binary so FREAK needs zero `libc` or `compiler-rt` dependencies to boot.

### 3.1 Linux x86-64 `_start` (`primer_linux_x64.s`)
```asm
.global _start
.extern freak_main
_start:
    xor     rbp, rbp               ; ABI: mark deepest stack frame for unwinders
    mov     rdi, [rsp]             ; argc
    lea     rsi, [rsp + 8]         ; argv
    lea     rdx, [rsi + rdi*8 + 8] ; envp
    and     rsp, -16               ; enforce strict 16-byte stack alignment
    call    freak_main             ; returns i32 exit code in eax
    mov     edi, eax
    mov     eax, 231               ; SYS_exit_group
    syscall
    ud2
```

### 3.2 Windows x64 `__chkstk` 4 KB Guard-Page Prober (`primer_win64.s`)
On Windows, virtual stack pages commit lazily via a single 4 KB guard page. Subtracting >4,096 bytes from `rsp` without touching intermediate pages jumps *over* the guard page and triggers an instant `STATUS_ACCESS_VIOLATION` crash.

**ABI contract:** Input size in `rax`. Must NOT modify `rsp`, `rax`, or any non-volatile register (only `r10`, `r11`, and `RFLAGS` may be clobbered):
```asm
.global __chkstk
__chkstk:
    sub     rsp, 16
    mov     [rsp], r10
    mov     [rsp + 8], r11
    lea     r10, [rsp + 24]     ; caller's rsp before `call __chkstk`
    sub     r10, rax            ; target bottom of new stack frame
    cmovb   r10, rax            ; clamp underflow
    mov     r11, gs:[0x10]      ; TEB->StackLimit (current committed bottom)
    cmp     r10, r11
    jae     .done               ; already committed!
    and     r10, -4096          ; page-align target downward
.probe_loop:
    sub     r11, 4096
    test    byte ptr [r11], 0   ; touch guard page to commit it!
    cmp     r10, r11
    jb      .probe_loop
.done:
    mov     r10, [rsp]
    mov     r11, [rsp + 8]
    add     rsp, 16
    ret
```

### 3.3 Core PRIMER Intrinsics (Written in FREAK)
* **128-bit Math:** `__udivti3`, `__divti3`, `__umodti3`, `__modti3` (binary long division / Knuth D).
* **Bulk Memory:** `freak_memcpy`, `freak_memmove`, `freak_memset`, `freak_memcmp` (`rep movsb` / ERMS or AVX2 unrolled loops).
* **Panic / Trap Handler:** Prints file/line/message to `fd 2` (`SYS_write` / `WriteFile`) and exits cleanly.
* **HE-VT Runtime Hook (`primer_hevt.fk`):** Linked ONLY under `--mode=he-vt`; maps the 1:8 shadow memory reservation (`mmap(PROT_NONE)` / `VirtualAlloc(MEM_RESERVE)`), manages quarantined freed heap blocks, and prints rich diagnostic detonation reports (access address, shadow byte legend, allocation/free stack traces).

---

## 4. Universal `ObjectArtifact` Schema

**MUZZLE** produces one canonical in-memory `ObjectArtifact` consumed by disk writers (`ELF64`/`COFF`/`SPIR-V`), **FUSE**, **IGNITER**, and **SCOPE**:

```rust
#[repr(u8)]
enum SectionKind { Text, TextCold, Rodata, Data, Bss, DebugLine, UnwindPdata, UnwindXdata, RelocMeta, Spirv }

#[repr(u8)]
enum SymbolBind { Local, Global, Weak, Import }

#[repr(u8)]
enum RelocKind {
    Abs64,        // 64-bit absolute VA: S + A  (ELF R_X86_64_64 / COFF ADDR64)
    Rel32,        // 32-bit PC-relative: S + A - P (ELF PC32/PLT32 / COFF REL32)
    Rel32Disp(u8),// COFF REL32_1..5 (trailing imm bytes after disp)
    GotPcRel32,   // GOT PC-relative load (ELF GOTPCRELX)
    ImageRel32,   // 32-bit RVA without image base (COFF ADDR32NB)
    Arm64Call26,  // AArch64 BL 26-bit PC-rel
    Arm64Adrp21,  // AArch64 ADRP page offset
    Arm64Add12,   // AArch64 ADD low 12-bit page offset
}

struct ArtifactSection {
    name: String,
    kind: SectionKind,
    align: u32,
    bytes: Vec<u8>,       // empty for Bss (uses `bss_size`)
    bss_size: u64,
    relocs: Vec<ArtifactReloc>,
}

struct ArtifactSymbol {
    name: String,
    bind: SymbolBind,
    section: u32,         // NONE_U32 if Undefined / Import
    offset: u64,
    size: u64,
    icf_safe: bool,       // true if address never taken (enables HESH Identical Code Folding!)
    canonical_hash: [u8; 16], // Carried from CONDENSER for FUSE incremental patching
    line_map: PoolSlice,      // (code_offset, src_file, line, col) for TRACER
}

struct ArtifactReloc {
    offset: u64,          // byte offset inside owning ArtifactSection
    symbol: u32,          // index into ObjectArtifact.symbols
    kind: RelocKind,
    addend: i64,
}

struct ObjectArtifact {
    target_arch: Arch,    // X86_64 | AArch64 | Spirv32
    target_os: Os,        // Linux | Windows | MacOs | Vulkan
    sections: Vec<ArtifactSection>,
    symbols: Vec<ArtifactSymbol>,
}
```
