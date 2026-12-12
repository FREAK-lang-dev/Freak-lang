# 07 — Deep Dive #5: FUSE (Native ELF64 / PE32+ Linker & Incremental Patching)

**FUSE** is RAILGUN's native linker designed to pair directly with FREAK's query-based incremental compiler. It consumes either in-memory **`ObjectArtifact`** structs directly from MUZZLE (zero disk `.o` serialization overhead!), `.rgbc` IR modules (for **`HEAT-FS`** whole-program LTO), or standard `.o`/`.obj`/`.a`/`.lib` files on disk, emitting runnable Linux **ELF64** and Windows **PE32+ (`.exe` / `.dll`)** executables.

---

## 1. Parallel Phase Pipeline (Inspired by `mold` & `wild`)

Like `wild` and `mold`, FUSE separates immutable read-only parsing from parallel section layout and byte emission so every heavy loop runs lock-free across CPU cores:

1. **Input Ingestion (`mmap` / In-Memory Artifacts):** Map disk `.o`/`.obj`/`.a`/`.lib` files via `mmap` / `MapViewOfFile` (zero copy), alongside in-memory `ObjectArtifact` buffers from MUZZLE.
2. **Optional LTO Merge (`--mode=heat-fs`):** When inputs contain `.rgbc` IR bitcode, FUSE runs symbol resolution first to identify live/exported roots, hands the merged `rgir` module back to **`HEAT-FS`** for cross-module inlining, IPCP, devirtualization, and dead-arg elimination, and receives back final native `ObjectArtifact`s.
3. **Symbol Resolution State Machine:** Build a single flat global symbol table resolving Strong, Weak, Undefined, Import, and Archive members deterministically.
4. **GC-Sections (Reachability Mark):** BFS from entry symbol (`_start` / `mainCRTStartup`) and exported symbols across relocation edges; discard unreferenced COMDAT/dead functions automatically.
5. **Safe Identical Code Folding (`--mode=hesh` / optional `heat-fs`):** Deduplicate read-only sections and `icf_safe` functions whose bytes + normalized relocation targets hash identically (converging in 2–3 iterations of safe-ICF hashing).
6. **Synthetic Section Sizing:** Compute sizes of linker-generated tables (`.got`, `.plt`, `.rela.dyn` on ELF; `.idata` IAT/ILT, `.pdata`/`.xdata`, and `.reloc` base-relocation table on PE).
7. **Virtual Address Layout:** Assign section Virtual Addresses (RVAs on PE, VAs on ELF) respecting page alignment (`4096` bytes) and section permissions (`R`, `RX`, `RW`). Place `TextCold` blocks after hot `.text` to keep hot loops packed in L1i/iTLB.
8. **Parallel Copy & Relocation Patching:** Copy all live section bytes into the `mmap`'d output file buffer in parallel and apply all relocation patches concurrently (disjoint output offsets!).
9. **Header & Directory Commit:** Write final ELF64 Program/Section Headers or PE32+ DOS/COFF/Optional Headers + Data Directories and flush.

---

## 2. Symbol Resolution State Machine

When inserting incoming symbol `New` against existing global table entry `Cur`:

| Existing (`Cur`) \ Incoming (`New`) | **Strong Def** | **Weak Def** | **Undefined Ref** | **DLL Import** |
| :--- | :--- | :--- | :--- | :--- |
| *(Not Present)* | Insert Strong | Insert Weak | Insert Undef | Insert Import |
| **Strong Def** | **ERROR: Duplicate Symbol** | Keep `Cur` | Keep `Cur` | Keep `Cur` (local overrides) |
| **Weak Def** | Replace with `New` (Strong) | Keep `Cur` (first wins) | Keep `Cur` | Keep `Cur` |
| **Undefined Ref** | Resolve → `New` | Resolve → `New` | Keep Undef | Resolve → `New` (mark IAT slot) |
| **DLL Import** | Replace with `New` | Keep `Cur` | Keep `Cur` | Deduplicate (same DLL+name) |

* **Static Archives (`.a` / `.lib`):** Scan archive symbol indices only to satisfy remaining `Undefined` symbols; pull in the defining member object and repeat until no new archive members resolve an undefined symbol.

---

## 3. Exact Relocation Patching Math

Let:
* `S` = final virtual address of resolved symbol,
* `A` = explicit addend (`rela.r_addend` in ELF; in COFF/PE, the implicit addend is read from the existing 32/64-bit value already sitting at the patch site `P`!),
* `P` = final virtual address of the relocation patch site,
* `ImageBase` = PE preferred load address (default `0x0000_0001_4000_0000` for 64-bit `.exe`).

### 3.1 ELF64 (x86-64) Relocation Table

| ELF Type | ID | Formula | Width | Overflow Check |
| :--- | :---: | :--- | :---: | :--- |
| `R_X86_64_64` | `1` | `S + A` | `u64` | None (also emit `R_X86_64_RELATIVE` if PIE) |
| `R_X86_64_PC32` | `2` | `S + A - P` | `i32` | Signed 32-bit range |
| `R_X86_64_PLT32` | `4` | `(PLT(S) or S) + A - P` | `i32` | Signed 32-bit range (direct `S` if local!) |
| `R_X86_64_GOTPCREL` | `9` | `GOT_ENTRY(S) + A - P` | `i32` | Signed 32-bit range |
| `R_X86_64_32` | `10` | `S + A` | `u32` | Unsigned 32-bit range |
| `R_X86_64_32S` | `11` | `S + A` | `i32` | Signed 32-bit range |
| `R_X86_64_GOTPCRELX` / `REX_` | `41`/`42` | `GOT_ENTRY(S) + A - P` | `i32` | Optional relaxation: `mov reg, [rip+got]` → `lea reg, [rip+S]` |

### 3.2 PE32+ / COFF (Windows x64) Relocation Table

| COFF Type | ID | Formula (Remember: `A` = existing value at `*P`) | Width |
| :--- | :---: | :--- | :---: |
| `IMAGE_REL_AMD64_ABSOLUTE` | `0x0000` | No-op (ignored) | — |
| `IMAGE_REL_AMD64_ADDR64` | `0x0001` | `S + A` *(also record in `.reloc` DIR64 for ASLR!)* | `u64` |
| `IMAGE_REL_AMD64_ADDR32NB` | `0x0003` | `(S - ImageBase) + A` *(32-bit RVA!)* | `u32` |
| `IMAGE_REL_AMD64_REL32` | `0x0004` | `S - (P + 4) + A` | `i32` |
| `IMAGE_REL_AMD64_REL32_1..5` | `0x0005..0x0009` | `S - (P + 4 + k) + A` *(for `k=1..5` trailing imm bytes)* | `i32` |

### 3.3 Windows PE `.idata` (DLL Imports: `kernel32.dll`, etc.)
Even a minimal freestanding Windows executable calls `ExitProcess` / `WriteFile` from `kernel32.dll` (Windows syscalls are unstable across builds—Win32 DLLs are the official ABI). FUSE synthesizes `.idata` cleanly:
1. Group all resolved `Import` symbols by DLL name (e.g., `kernel32.dll`).
2. Emit one `IMAGE_IMPORT_DESCRIPTOR` (20 bytes) per DLL + 20-byte null terminator.
3. For each DLL, emit two identical null-terminated `u64` RVA arrays pointing to `IMAGE_IMPORT_BY_NAME { hint: u16, name: cstr }`:
   * **ILT** (Import Lookup Table — read-only template), and
   * **IAT** (Import Address Table — overwritten by Windows loader at startup with real DLL function pointers).
4. For every call to an imported symbol `foo`:
   * If code calls `__imp_foo` directly: patch `call qword ptr [rip + rel32]` to point straight at `foo`'s IAT slot.
   * If code calls `foo` directly: FUSE synthesizes a 6-byte import thunk `jmp qword ptr [rip + iat_rel32]` (`FF 25 rel32`) in `.text` and resolves `foo` to the thunk!

---

## 4. Three-Mode Incremental Linking Architecture (Wild-Inspired)

Full relinking on every 1-line edit wastes milliseconds copying unchanged `.text` and `.rodata`. Because FREAK already caches per-function `canonical_hash` values, FUSE implements a **3-mode incremental design**:

| Mode | Trigger | Behavior |
| :--- | :--- | :--- |
| **Mode 0: `NonIncremental`** | `apfsds`, `heat-fs`, `hesh` | Tightly packed sections, zero growth padding, minimal binary size, full GC-sections + ICF. |
| **Mode 1: `InitialIncremental`** | First `slamfire` / `he-vt` build (or fallback) | Allocates every function with **growth padding** (`max(align_up(size * 1.5, 64), size + 64)` filled with `0xCC` `int3` traps), reserves spare slots in `.got`/`.idata`, and writes a flat `mmap`-able sidecar state file (`out.fuse_state`). |
| **Mode 2: `IncrementalUpdate`** | Subsequent `slamfire` / `he-vt` edits | Diffs incoming `ObjectArtifact` function hashes against `out.fuse_state`, **patches only modified functions in-place** directly inside the existing output executable via `mmap`, and re-patches only relocations referencing moved symbols! |

### Incremental State Sidecar (`out.fuse_state`)
Flat binary structs mapped directly into memory (zero JSON/serde parsing):
* **Function Slot Table:** `(symbol_hash, canonical_hash[16], file_offset, virtual_addr, allocated_capacity, current_size)`.
* **Reverse Relocation Index:** Maps `target_symbol_id → [patch_sites]` so if function `foo` overflows its padded slot and relocates to the end-of-`.text` overflow arena, FUSE updates **only** the exact call sites pointing at `foo` instead of scanning the entire binary.
* **Automatic Fallback Rule:** If the overflow arena fills up, section count changes, or an imported DLL set exceeds reserved `.idata` slots, FUSE silently falls back to **Mode 1 (`InitialIncremental`)** cleanly—never producing a broken binary.
