# RAILGUN, first shot

RAILGUN is FREAK's own backend: no LLVM between V4 codegen and the machine.
This directory holds its first shot, written in FREAK and compiled by V4:

- `railgun.fk` reads the module V4 codegen emits for x86-64 and writes
  x86-64 assembly (Intel syntax): System V AMD64 for Linux modules, Win64
  (RECOIL: arguments by position, shadow space, SEH unwind directives,
  page probes) for Windows modules. With `-o` it writes the object itself
  (MUZZLE, its own encoder: no assembler), ELF64 or COFF. With `--fuse`
  RAILGUN links Linux programs itself (FUSE, below); elsewhere the system
  linker still finishes the job. The design notes are at the top of the
  file.
- `muzzle.fk` is MUZZLE: the x86-64 encoder (branch relaxation included)
  and the ELF64 and COFF relocatable writers (COFF with the .xdata/.pdata
  unwind data built from the SEH directives). build_v4 flattens it after
  `railgun.fk` into one program.
- `rgir.fk` is rgir, RAILGUN's own IR (bible doc 02): scalar SSA with block
  arguments in flat arenas, read from and printed back to its `.rgir` text
  form, and the CONDENSER verifier (codes E001-E012, dominance by CHK +
  Euler tour).
- `slamfire.fk` is SLAMFIRE's first cut: rgir straight to MUZZLE
  instructions (no assembly text), one frame slot per value, SysV calls.
- `rgir_import.fk` turns the LLVM text module into rgir (`--import`):
  aggregates split into scalar leaves (an aggregate return becomes a hidden
  first `ptr` parameter), phis become block parameters, `select` becomes
  branchless masking, overflow intrinsics become the op plus an `ovf` flag (`ovf.sadd`,
  `ovf.umul`, ...: does op(a, b) overflow),
  narrow zeroext values travel as i32, and memset/memcpy calls go to libc.
  Anything it does not know fails loudly; nothing goes back to LLVM.
- `condenser.fk` is CONDENSER's hashing (bible doc 02 section 4): BLAKE3
  in plain FREAK and the alpha-normalized per-function stream (values and
  blocks renumbered in RPO, slots on first reference, constants as raw
  bits, symbols by name + signature), digested to 128 bits. Renamed values
  and blocks, another block order, unreachable blocks and unused slots
  leave the hash alone; anything that changes what the function computes
  changes it. The same file holds CONDENSER's linear passes
  (`--condense`, bible doc 02 section 6): copy elision, integer constant
  folding with the local identities (x*2^k -> shl, udiv/urem by 2^k ->
  lshr/and, x+0, x-x, ...), constant branches, trivial block parameters,
  single-edge block merging, dead code and dead block parameters, and a
  loop-contiguous block layout. Before those passes it inlines: a
  `fn inline` function (the importer marks LLVM's `alwaysinline`, which
  V4 puts on its overflow-checked int helpers) is kept once condensed,
  and every later call to it is replaced by a copy of its body, the
  arguments standing in for its parameters. The result is verified again; folds that
  would overflow FREAK's own i64 math, divide by zero or over-shift are
  left for run time. Float folding comes later.
- `magneto.fk` is MAGNETO, the register allocator (bible doc 04,
  `--magneto`): block liveness as use/def bitsets solved to a fixed point
  by the AVX2 kernel `kernels/magneto_liveness.S` (four words a step, a
  word at a time without AVX2; `kernels/magneto_liveness_test.c` checks
  both paths against a plain solver), live
  ranges with holes weighted by loop depth (CONDENSER's loop finder), and
  linear scan of integer values into rsi, rdi, r8-r10 and the
  callee-saved rbx and r12-r15 (a value live across a call takes only a
  callee-saved one, unless every call it crosses is cold, in a block that
  cannot reach a ret, like a panic message's: then it may take a
  caller-saved one, stored before and reloaded after each of those calls,
  so the hot path saves no callee-saved register; parameters and call
  arguments hint at their argument registers) and of floating-point values into xmm8-xmm15 (caller-saved:
  a float live across calls takes one only when its uses outweigh a
  store before and a reload after each call, SLAMFIRE's split points).
  The lighter range goes back to its frame slot; only values without a
  general-purpose register get one. Block-edge copies,
  call arguments and incoming parameters are parallel moves, resolved by the
  Rideau-Serpette-Leroy Windmill with r11 as scratch and an emergency frame
  slot for stack-to-stack cycles (an indirect callee goes through r10).
  With MAGNETO on, SLAMFIRE
  rematerializes imm32 constants and stack slot addresses at each use
  (immediate operands, `[rbp - offset]` loads and stores) instead of
  keeping them, builds results in their register, jumps on the flags of
  an icmp or ovf whose only use is the next cond_br (an ovf right after
  its add/sub/mul reads that op's own flags: jo/jc), compares against 0
  with `test`, divides by constants without idiv (shifts for 2^k, a
  multiply-high otherwise), folds a single-use ptr_add (and a shl by 1..3
  feeding it) into the next load or store as `[base + index * scale]`,
  builds an add, sub or ptr_add into a new register (and a mul by 3, 5
  or 9 anywhere) with one `lea`, and falls through to the next block. `--windmill-test` checks random
  move sets on a symbolic machine. Splitting a partly fitting interval at the
  point its register runs out is still to come.
- `apfsds.fk` is APFSDS, the `--release` tier (CONDENSER + APFSDS +
  MAGNETO). Inside CONDENSER, after inlining, mem2reg promotes every
  stack slot that is only loaded and stored whole at one type to SSA
  values: block parameters at the iterated dominance frontier of its
  stores, renamed along the dominator tree (a load before any store reads
  zero). V4's checked runtime division (`freak_v4_int_div/mod`,
  `freak_v4_uint_div/mod`) by a constant other than 0 and -1 becomes a
  plain sdiv/srem (udiv/urem), and SLAMFIRE divides by 2^k with a shift.
  After folding, GVN numbers pure instructions along the dominator tree:
  a repeat (commuted operands too) in a dominated block shares the first
  result. Last, LICM moves loop-invariant arithmetic, casts, constants
  and addresses (nothing that can trap or read memory, no compares) into
  the loop's preheader, inner loops first.
- `fuse.fk` is FUSE, RAILGUN's own linker (bible doc 07), ELF64 first:
  `railgun --fuse -o prog a.o b.o ...` reads MUZZLE's object and the V4
  runtime objects and writes a dynamically linked Linux executable with no
  ld, lld or Clang driver. It resolves symbols with the bible's
  strong/weak/undefined table (two strong definitions are an error;
  `-z muldefs` keeps the first, as ld does), imports whatever is still undefined
  from libc.so.6 and libm.so.6 (read for their exports and symbol
  versions: an unknown name is an undefined-symbol error at link time, and
  every import asks for its default version, as ld does), and writes the synthetic pieces itself:
  `_start` (handing `main` to `__libc_start_main`), one `jmp [rip + got]`
  PLT stub per imported function, GOT slots bound at load time
  (BIND_NOW, no lazy resolver), `.dynamic`, `.hash`, `.dynsym`,
  `.rela.dyn`, and the libc_nonshared.a shims (`atexit`, `at_quick_exit`,
  `pthread_atfork`) with `__dso_handle`. Three PT_LOAD segments (R, RX,
  RW) at 0x400000, every section's relocations patched in offset order.
  It needs glibc 2.34 or later (`_start` relies on `__libc_start_main`
  running `.init_array`), and it refuses a group- or world-writable output
  directory because it marks the program executable there.
  Archives, GC-sections, common symbols, TLS, copy relocations and PE32+
  come next; each refuses loudly today.
- `rgir_tests/` holds rgir programs (each names its expected exit status
  or stdout), `bad/` modules the verifier must refuse with a given code,
  `hash/` functions named `<group>__<variant>` for the hash checks, and
  `condense/` programs with their pinned CONDENSER output.

```
railgun module.ll > module.s          # assembly text
railgun module.ll -o module.o         # MUZZLE: the object, encoded by RAILGUN
railgun --rgir f.rgir --print         # read rgir, print it back
railgun --rgir f.rgir --verify        # CONDENSER verifier: "rgir-verify: ok" or RAILGUN-FAIL E0xx
railgun --rgir f.rgir -o f.o          # SLAMFIRE + MUZZLE: the object from rgir
railgun --rgir f.rgir --hash          # CONDENSER: "<function> <128-bit BLAKE3 hex>" per function
railgun --rgir f.rgir --condense      # CONDENSER's passes, printed as rgir (add -o f.o for the object)
railgun --import module.ll --condense -o f.o   # LLVM text -> rgir -> CONDENSER -> SLAMFIRE -> MUZZLE
railgun --import module.ll --condense --magneto -o f.o   # ... with MAGNETO's registers (also for --rgir)
railgun --import module.ll --release -o f.o   # APFSDS: CONDENSER + mem2reg + MAGNETO (also for --rgir)
railgun --windmill-test <cases> <seed>   # MAGNETO: random parallel moves through the Windmill
railgun --blake3 <len>...             # BLAKE3-256 of the official test-vector input of each length
railgun --import module.ll            # the module as rgir text
railgun --import module.ll -o f.o     # LLVM text -> rgir -> SLAMFIRE -> MUZZLE
railgun --fuse -o prog f.o runtime/*.o   # FUSE: link a Linux executable, no system linker
```
- `railgun_gate.py` is its differential gate (CI: "RAILGUN gate" job in v4-ci.yml).

## What the gate checks

1. V4 builds RAILGUN from `railgun.fk`, `muzzle.fk`, `rgir.fk`, `slamfire.fk`,
   `rgir_import.fk`, `condenser.fk`, `magneto.fk` and `apfsds.fk`.
2. RAILGUN builds itself: the V4-built RAILGUN turns RAILGUN's own module
   into assembly, that links into a second RAILGUN, and the second one must
   write the same assembly byte for byte (a fixed point).
3. RAILGUN builds the V3.5 compiler: Clang turns V3.5's C (the compiler
   the V4 bootstrap starts from) into LLVM text at -O0, RAILGUN writes the
   assembly, and the result must compile V3.5's own source to the same C
   and LLVM text as the reference V3.5 compiler.
4. Every example in `src/compiler/v4/examples` (the same set as
   `llvm_module_gate.py`) is compiled by V4 to its module, then built
   twice: Clang -O0 on the module, and the self-built RAILGUN plus the
   assembler. Both programs link against the same runtime objects and must
   give the same exit status, stdout and stderr.
5. MUZZLE: for RAILGUN's own module, the V3.5 compiler and every example,
   `railgun -o` writes the object, and the linked result must load exactly
   the same bytes (every SHF_ALLOC section) as the Clang-assembled route.
   Clang's assembler is the oracle for each instruction MUZZLE encodes.
   The self-built RAILGUN must write the same object as the V4-built one.
6. rgir: every program in `rgir_tests/` prints back byte for byte, and
   SLAMFIRE's object links and runs to the exit status or stdout the file
   names, plain, with `--condense` (CONDENSER's printed result must
   verify), with `--magneto`, with both and with `--release`; every program in `rgir_tests/condense/` condenses to exactly
   its `.condensed.rgir`; every file in `rgir_tests/bad/` fails `--verify`
   with its code.
   CONDENSER's hashing: `--blake3` reproduces the official BLAKE3 test
   vectors, every alpha-equivalent variant in `rgir_tests/hash/` hashes
   like its base and every `diff_*` one does not, and one digest is pinned
   so a change to the stream format is deliberate.
   MAGNETO's Windmill: 2000 random parallel-move sets (GPRs, XMM
   registers, stack slots, cycles of every mix) must leave every destination holding its
   source and nothing else clobbered.
7. The rgir route: every example's module goes through `--import`, the
   rgir text prints back byte for byte, SLAMFIRE writes the object (once
   straight, once after CONDENSER, once after CONDENSER + MAGNETO), and
   every program must behave exactly like the Clang -O0 one. RAILGUN's own module
   goes the same way into a third RAILGUN, which must write the same
   assembly, the same rgir, the same SLAMFIRE object and the same function
   hashes as the others; a fourth RAILGUN, built from the condensed rgir
   with MAGNETO's registers, must write the same assembly, condensed rgir
   and CONDENSER + MAGNETO object. APFSDS: every example also runs
   through `--release`, and a RAILGUN built with `--release` must write
   the same assembly and the same `--release` object of its own rgir.
8. Win64: every example's Windows module, and RAILGUN's own, goes through
   RAILGUN's Win64 assembly (Clang assembles it for x86_64-w64-windows-gnu)
   and MUZZLE's COFF object; both must hold the same sections, bytes,
   relocations, symbols and unwind data. On a Windows host the gate runs
   the examples themselves as Win64 programs (steps 2, 4 and 5 with COFF
   objects; rgir and V3.5 are System V only so far and say so).
9. FUSE (Linux): every example's MUZZLE object, with the runtime objects,
   is linked by `railgun --fuse` and must behave exactly like the LLVM
   route. RAILGUN's own MUZZLE object linked by FUSE must write the same
   assembly for its own module, and the self-built RAILGUN's FUSE must
   write the same executable, byte for byte.

```
python -B -u src/compiler/v4/railgun/railgun_gate.py            # everything
python -B -u src/compiler/v4/railgun/railgun_gate.py --only hello_world.fk
RAILGUN_GATE_KEEP=1 ...   # keep build/v4_smoke/railgun_gate/<example>/ (module, .s, .o, the programs)
python -B -u src/compiler/v4/railgun/railgun_bench.py           # before/after timings (AGENTS.md)
```

On hosts other than x86-64 Linux and x86-64 Windows the gate reports that
it has nothing to compare and passes; AArch64 is a later slice.

## Where this sits in the RAILGUN plan

This is slice 0 and the first shot of the RAILGUN Master Bible v4 (`bible/`),
built the quickest way: the LLVM text front is still how V4 code reaches
RAILGUN (`--import` turns it into rgir inside RAILGUN; V4 writing rgir
directly comes next), MAGNETO's first cut behind `--magneto` (otherwise
every SSA value has a frame slot), single threaded. Work follows
`RAILGUN_CHECKLIST.html` in order: the pre-slice-2 hotfixes, then rgir as the
direct input (instead of LLVM text), MUZZLE (x86-64 encoding into ELF64 is
in, and COFF with Win64 unwind data), RECOIL's Win64 ABI, CONDENSER and MAGNETO
(slice 2), then the APFSDS (`--release`) tier (slice 3, in progress:
mem2reg, GVN, LICM, constant division, overflow checks on the flags,
indexed addressing and LEA arithmetic are in). `AGENTS.md` has the rules for working here.
