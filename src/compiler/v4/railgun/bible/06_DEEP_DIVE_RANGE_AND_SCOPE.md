# 06 — Deep Dive #4: RANGE (Differential Fuzzer & Reducer) & SCOPE (Inspector)

Writing a register allocator, aggressive vectorizer, and raw binary encoder without automated differential testing and IR minimization guarantees multi-day hex-dump debugging sessions. **RANGE** and **SCOPE** are built alongside Slice 1 so every miscompilation reduces to a 5-line reproducer automatically.

---

## 1. RANGE: Differential Testing Oracle

Because FREAK V4 already compiles to **LLVM** and **C**, RANGE treats `LLVM` as the ground-truth oracle and executes identical programs across every firing mode:

```text
  [ Random / Corpus FREAK Program or .rgir ]
          │
          ├──► Compile via LLVM (--backend=llvm)      ──► Run ──► (exit_0, stdout_0, hash_0)
          ├──► Compile via SLAMFIRE (--mode=slamfire) ──► Run ──► (exit_1, stdout_1, hash_1)
          ├──► Compile via APFSDS   (--mode=apfsds)   ──► Run ──► (exit_2, stdout_2, hash_2)
          ├──► Compile via HEAT-FS  (--mode=heat-fs)  ──► Run ──► (exit_3, stdout_3, hash_3)
          └──► Compile via HESH     (--mode=hesh)     ──► Run ──► (exit_4, stdout_4, hash_4)
                                                                            │
                                      Mismatch or Crash? ◄──────────────────┘
                                              │
                                              ▼
                                 [ RANGE Automatic Reducer ]
                                              │
                                              ▼
                                 6-line minimal .rgir repro
```

### 1.1 Differential Checks Performed
1. **Exit Code Equality:** Exact match on process return status (`0..255`).
2. **Stdout & Checksum Equality:** Every generated fuzz program computes a deterministic FNV-1a / CRC32 rolling checksum over all live variables and prints it before exit, catching silent register corruption that wouldn't crash.
3. **ABI Clobber Sentinel Harness:** Before calling a fuzzed function, RANGE's assembly test harness loads magic sentinels (`0xDEAD_BEEF_CAFE_0001..`) into every **callee-saved GPR and XMM register** (plus checks `rsp` before/after). Any callee-saved leak or stack-pointer drift trips immediately on the exact offending register!
4. **HE-VT Detonation Verification:** Separate negative test suite containing intentional 1-byte stack buffer overflows, heap use-after-frees, signed integer overflows, and null dereferences—asserting `--mode=he-vt` detonates with the exact expected trap code and file:line!
5. **SALVO Bitvector Rewrite Verification (`range --gpu`):** Before any new algebraic or SIMD rewrite rule enters `HEAT-FS`, RANGE blasts it on the GPU across millions of edge-case vectors (`0, 1, -1, INT_MIN, INT_MAX, NaN, -0.0, subnormals, random`) to catch subtle signedness/overflow unsoundness in milliseconds (see Document `11`).
6. **Timeout & UB Guard:** Fuzz generator prevents signed division by zero, `INT_MIN / -1`, shifts `>= bitwidth`, and infinite loops (injecting monotonic step bounds) so every mismatch is a **true compiler bug**, never UB.

### 1.2 Targeted Fuzz Generators (High Bug Yield)
* **Register-Pressure Bomb:** 25+ simultaneously live integers and floats across nested `call` instructions to stress MAGNETO eviction, call-crossing splits, IRC coalescing, and Win64 `xmm6..15` saves.
* **Windmill Swap Torture:** Loops with 6–12 block parameters that permute cyclically (`br loop(%b, %c, %d, %a)`) plus forced spills to trigger register cycles, 2-cycles (`xchg`), and pure stack-to-stack cycles.
* **Flags & Branch Diamond Generator:** Interleaved `icmp`/`fcmp`, signed/unsigned boundary values, and critical edges.
* **Stack-Frame Size Sweep:** Functions allocating `0, 16, 200, 4095, 4096, 4097, 16384` bytes on the stack to stress RECOIL alignment and Windows `__chkstk`.
* **Vectorization & Aliasing Torture (for `HEAT-FS`):** Tight strided array loops with overlapping pointers, odd trip counts (`0, 1, 7, 15, 17, 1001`), and mixed signed/unsigned induction variables.

---

## 2. RANGE: Type- and Dominance-Preserving IR Reducer

When RANGE catches a miscompilation or backend panic on a 500-line `.rgir` module, the reducer shrinks it automatically using delta-debugging (`ddmin`) over **strictly valid IR transformations**. After every candidate mutation, RANGE runs **`CONDENSER::verify()`** first (rejecting malformed IR in microseconds) and then runs the **interestingness predicate**.

### Ordered Reduction Passes (Coarsest → Finest)

| Order | Pass Name | Transformation | Why It Preserves Validity |
| :--- | :--- | :--- | :--- |
| **1** | **Function Deletion** | Delete non-entry functions not referenced (or stub calls with `const 0`). | Shrinks multi-function modules to 1–2 functions immediately. |
| **2** | **Unreachable & Dead-Arm Pruning** | Replace `cond_br %c, A(argsA), B(argsB)` with unconditional `br A(argsA)` (try `A`, then `B`), then run reachability DCE. | Deletes entire branches/loops while keeping CFG valid. |
| **3** | **Block-Parameter Pruning** | Drop parameter `k` from block `B` (replacing uses with `const 0`) and remove arg `k` from all incoming edges. | Simplifies parallel-move edges and shrinks loop state. |
| **4** | **Instruction Constant Replacement** | Replace any non-terminator instruction result with `const 0` (or `const.null` / `const 0.0`) of identical type, then run DCE. | Preserves exact types and dominance while deleting arbitrary computation trees! |
| **5** | **Operand Simplification** | Replace an instruction operand with an earlier dominating `ValueId` of the same type (or constant `0`/`1`). | Shortens live ranges to isolate exact interference bugs. |
| **6** | **Stack Slot Shrinking** | Shrink `StackSlot.size` toward minimum accessed offset and drop unused slots. | Isolates frame layout vs. spill bugs. |
| **7** | **Canonical Renumbering** | Run final alpha-renumbering pass so the output reproducer has clean `%v0, %v1, ...` names ready to commit to `tests/regressions/`. | Keeps regression tests human-readable. |

**Chunked Binary Search Acceleration:** Passes 1, 3, and 4 attempt deleting `N/2` items at once before falling back to smaller chunks—shrinking a 2,000-instruction function down to 10 instructions in ~40–80 predicate evaluations.

---

## 3. SCOPE: Visual Inspector & Disassembler (`railgun-scope`)

SCOPE is a single CLI binary (`scope`) inspecting every representation in the RAILGUN stack without needing `objdump`, `readelf`, `dumpbin`, or `spirv-dis`.

### 3.1 CLI Commands

| Command | Input | Output |
| :--- | :--- | :--- |
| `scope ir <file.rgbc\|.rgir>` | IR module | Colorized `.rgir` with block dominance annotations (`idom`), loop depth, and canonical BLAKE3 hash. |
| `scope vcode <file> --fn <name>` | Compiled fn | Side-by-side `VCode` listing with exact half-point coordinates (`2*i`, `2*i+1`), operand constraints, and injected `Edit` lines. |
| `scope intervals <file> --fn <name>` | Compiled fn | ASCII timeline chart showing every `LiveInterval`, lifetime holes (`...`), call barriers (`|CALL|`), split points (`*`), and assigned `PReg`/`StackSlot`. |
| `scope disasm <file.o\|.exe\|.spv>` | Object/Binary/SPIR-V | Disassembled x86-64/AArch64/SPIR-V instructions interleaved with hex bytes, symbol labels, and inline relocation annotations (`<R_X86_64_PC32: puts-4>`). |
| `scope obj <file.o\|.obj\|.exe>` | Object/Binary | Section table, symbol table (with bindings/sizes/ICF flags), relocation list, and Windows PE Import/Export/Unwind directories. |

### 3.2 Example `scope intervals` Output
```text
FN @sum_to (APFSDS) | 00  02  04  06  08  10  12  14  16  18
--------------------+----------------------------------------
v0 (%n)   -> rdi    | [==================================]
v1 (%i)   -> rcx    |     [==============================]
v2 (%acc) -> rax    |     [======|.......|==============]  <-- lifetime hole!
v3 (tmp)  -> rdx    |             [======]
FIXED:rax (ret)     |                                  [=]
```

### 3.3 Table-Driven Disassembler Design
SCOPE shares the **exact same instruction descriptor tables** used by MUZZLE's encoder (`x86_64_opcodes.inc` / `aarch64_opcodes.inc` / `spirv_opcodes.inc`). Every encoding test in MUZZLE performs an immediate **encode → SCOPE decode round-trip assertion**, guaranteeing encoder and disassembler never silently drift out of sync.
