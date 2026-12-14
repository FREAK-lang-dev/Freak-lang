/*
 * MAGNETO block liveness kernel (Master Bible v4, doc 04 section 3.2):
 * the bitset fixed point
 *
 *     out(b) = in(s0) | in(s1)          (b's successors, at most two)
 *     in(b)  = use(b) | (out(b) & ~def(b))
 *
 * swept over the blocks backward until no in set changes. With AVX2
 * each step handles four 64-bit words (vmovdqu / vpor / vpandn) and
 * folds the changed bits into one register (vpxor + vpor), tested once
 * per sweep (vptest). CPUs without AVX2 (or an OS that doesn't save the
 * YMM state) run the same loop one word at a time; mg_k_avx2 reports
 * which path ran.
 *
 * Sets hold MAGNETO's candidate values 63 to a word, the layout of
 * magneto.fk's bitsets: candidate c is bit c % 63 of word c / 63. Rows
 * are padded to a multiple of four words so every row starts 32-byte
 * aligned. The sets live here, in .bss, not in RAILGUN's int heap.
 *
 * Entry points (C ABI; System V, or Win64 through the shims below):
 *   int    mg_k_begin(int blocks, int words)  0, or 1 when past capacity
 *   void   mg_k_use(int block, int c)          c read (upward-exposed)
 *   void   mg_k_def(int block, int c)          c defined (kills earlier uses)
 *   void   mg_k_edge(int from, int to)         a successor edge
 *   int    mg_k_solve(void)                    sweeps until stable; their count
 *   size_t mg_k_out(int block, int word)       a live-out word after solving
 *   int    mg_k_avx2(void)                     1 when the AVX2 path runs
 *   void   mg_k_force_scalar(int on)           tests: run the word-at-a-time path
 *
 * Blocks are MAGNETO's layout positions. Uses and definitions are given
 * walking each block backward, as magneto.fk does.
 */

        .intel_syntax noprefix

/* Capacity: MAGNETO's MG_BITSET_BUDGET is 262144 cells (blocks * 63-bit
 * words); padding to four words at most quadruples that, so each set
 * holds 1048576 words (8 MiB of .bss, untouched pages cost nothing). */
#define MGK_CAP_WORDS  1048576
#define MGK_MAX_BLOCKS 262144

#ifdef __ELF__
#define FUNC(name) .globl name; .type name, @function; name:
#else
#define FUNC(name) .globl name; name:
#endif

/* Win64 passes arguments in rcx, rdx, r8, r9 and keeps rdi, rsi; the
 * bodies use the System V registers, so each entry saves those two. */
#ifdef _WIN32
#define ENTRY(name, body) FUNC(name) push rdi; push rsi; sub rsp, 8; mov rdi, rcx; mov rsi, rdx; mov rdx, r8; mov rcx, r9; call body; add rsp, 8; pop rsi; pop rdi; ret
#else
#define ENTRY(name, body) FUNC(name) jmp body
#endif

        .text

ENTRY(mg_k_begin, mgk_begin)
ENTRY(mg_k_use, mgk_use)
ENTRY(mg_k_def, mgk_def)
ENTRY(mg_k_edge, mgk_edge)
ENTRY(mg_k_solve, mgk_solve)
ENTRY(mg_k_out, mgk_out)
ENTRY(mg_k_avx2, mgk_avx2)
ENTRY(mg_k_force_scalar, mgk_force_scalar)

/* ---- void mgk_force_scalar(int on): 0 pins the scalar path, else the
 * CPU check runs again ---- */
mgk_force_scalar:
        mov     eax, -1
        test    edi, edi
        jz      1f
        xor     eax, eax
1:      mov     dword ptr [rip + mgk_has_avx2], eax
        ret

/* ---- int mgk_begin(int blocks /edi/, int words /esi/) ---- */
mgk_begin:
        movsxd  r8, edi                 /* blocks */
        movsxd  r9, esi                 /* words */
        mov     eax, 1
        test    r8, r8
        js      1f
        test    r9, r9
        js      1f
        cmp     r8, MGK_MAX_BLOCKS
        ja      1f
        add     r9, 3
        and     r9, -4                  /* padded row */
        mov     r10, r8
        imul    r10, r9                 /* cells per set */
        cmp     r10, MGK_CAP_WORDS
        ja      1f
        mov     dword ptr [rip + mgk_nb], r8d
        mov     dword ptr [rip + mgk_pw], r9d
        xor     eax, eax
        lea     rdi, [rip + mgk_use_set]
        mov     rcx, r10
        rep stosq
        lea     rdi, [rip + mgk_def_set]
        mov     rcx, r10
        rep stosq
        lea     rdi, [rip + mgk_in_set]
        mov     rcx, r10
        rep stosq
        lea     rdi, [rip + mgk_out_set]
        mov     rcx, r10
        rep stosq
        lea     rdi, [rip + mgk_succ]
        lea     rcx, [r8 + r8]
        mov     eax, -1
        rep stosd
        xor     eax, eax
1:      ret

/* rax = row address of block edi in set rdx; r8 = word, rcx = bit of
 * candidate esi. Clobbers rax, rcx, rdx, r8, r9. */
mgk_cell:
        mov     r9, rdx
        movsxd  rax, edi
        movsxd  r8, dword ptr [rip + mgk_pw]
        imul    rax, r8
        lea     rax, [r9 + rax*8]
        mov     r9, rax
        mov     eax, esi
        xor     edx, edx
        mov     ecx, 63
        div     ecx                     /* eax = word, edx = bit */
        mov     r8d, eax
        mov     ecx, edx
        lea     rax, [r9 + r8*8]
        ret

/* ---- void mgk_use(int block, int c) ---- */
mgk_use:
        lea     rdx, [rip + mgk_use_set]
        call    mgk_cell
        mov     edx, 1
        shl     rdx, cl
        or      qword ptr [rax], rdx
        ret

/* ---- void mgk_def(int block, int c): def |= c, use &= ~c ---- */
mgk_def:
        lea     rdx, [rip + mgk_def_set]
        call    mgk_cell
        mov     edx, 1
        shl     rdx, cl
        or      qword ptr [rax], rdx
        lea     r9, [rip + mgk_def_set]
        sub     rax, r9
        lea     r9, [rip + mgk_use_set]
        not     rdx
        and     qword ptr [r9 + rax], rdx
        ret

/* ---- void mgk_edge(int from, int to) ---- */
mgk_edge:
        movsxd  rax, edi
        lea     rdx, [rip + mgk_succ]
        lea     rdx, [rdx + rax*8]
        cmp     dword ptr [rdx], -1
        jne     1f
        mov     dword ptr [rdx], esi
        ret
1:      mov     dword ptr [rdx + 4], esi
        ret

/* ---- size_t mgk_out(int block, int word) ---- */
mgk_out:
        movsxd  rax, edi
        movsxd  rcx, dword ptr [rip + mgk_pw]
        imul    rax, rcx
        movsxd  rcx, esi
        add     rax, rcx
        lea     rdx, [rip + mgk_out_set]
        mov     rax, qword ptr [rdx + rax*8]
        ret

/* ---- int mgk_avx2(void): AVX2 instructions and OS-saved YMM state ---- */
mgk_avx2:
        mov     eax, dword ptr [rip + mgk_has_avx2]
        test    eax, eax
        js      1f
        ret
1:      push    rbx                     /* cpuid writes ebx */
        xor     r8d, r8d
        xor     eax, eax
        cpuid
        cmp     eax, 7
        jb      2f
        mov     eax, 1
        xor     ecx, ecx
        cpuid
        bt      ecx, 27                 /* OSXSAVE */
        jnc     2f
        bt      ecx, 28                 /* AVX */
        jnc     2f
        xor     ecx, ecx
        xgetbv
        and     eax, 6                  /* XMM and YMM state */
        cmp     eax, 6
        jne     2f
        mov     eax, 7
        xor     ecx, ecx
        cpuid
        bt      ebx, 5                  /* AVX2 */
        jnc     2f
        mov     r8d, 1
2:      mov     dword ptr [rip + mgk_has_avx2], r8d
        mov     eax, r8d
        pop     rbx
        ret

/* ---- int mgk_solve(void) ----
 * rsi = in set, rdi = out set, r10 = use set, r11 = def set,
 * r9 = row bytes, r8 = block, rdx = row offset, ecx = sweeps. */
mgk_solve:
        call    mgk_avx2
        push    rax
        lea     rsi, [rip + mgk_in_set]
        lea     rdi, [rip + mgk_out_set]
        lea     r10, [rip + mgk_use_set]
        lea     r11, [rip + mgk_def_set]
        movsxd  r9, dword ptr [rip + mgk_pw]
        shl     r9, 3
        xor     ecx, ecx
        pop     rax
        test    eax, eax
        jz      .Lscalar_sweep

.Lavx_sweep:
        inc     ecx
        vpxor   ymm5, ymm5, ymm5        /* changed bits */
        movsxd  r8, dword ptr [rip + mgk_nb]
.Lavx_block:
        dec     r8
        js      .Lavx_done
        mov     rdx, r8
        imul    rdx, r9
        push    rcx
        lea     rax, [rip + mgk_succ]
        movsxd  rcx, dword ptr [rax + r8*8]       /* s0 */
        movsxd  rax, dword ptr [rax + r8*8 + 4]   /* s1 */
        imul    rcx, r9
        imul    rax, r9
        push    rbx                     /* only here: a word cursor */
        xor     ebx, ebx
.Lavx_word:
        cmp     rbx, r9
        jae     .Lavx_row_done
        vpxor   ymm0, ymm0, ymm0
        test    rcx, rcx
        js      3f
        vpor    ymm0, ymm0, ymmword ptr [rsi + rcx]
3:      test    rax, rax
        js      4f
        vpor    ymm0, ymm0, ymmword ptr [rsi + rax]
4:      vmovdqu ymmword ptr [rdi + rdx], ymm0
        vmovdqu ymm1, ymmword ptr [r11 + rdx]
        vpandn  ymm1, ymm1, ymm0        /* out & ~def */
        vpor    ymm1, ymm1, ymmword ptr [r10 + rdx]
        vpxor   ymm2, ymm1, ymmword ptr [rsi + rdx]
        vpor    ymm5, ymm5, ymm2
        vmovdqu ymmword ptr [rsi + rdx], ymm1
        add     rdx, 32
        add     rbx, 32
        test    rcx, rcx
        js      5f
        add     rcx, 32
5:      test    rax, rax
        js      .Lavx_word
        add     rax, 32
        jmp     .Lavx_word
.Lavx_row_done:
        pop     rbx
        pop     rcx
        jmp     .Lavx_block
.Lavx_done:
        vptest  ymm5, ymm5
        jnz     .Lavx_sweep
        vzeroupper
        mov     eax, ecx
        ret

.Lscalar_sweep:
        inc     ecx
        push    rcx
        push    rbx
        xor     ebx, ebx                /* changed bits */
        movsxd  r8, dword ptr [rip + mgk_nb]
.Lsc_block:
        dec     r8
        js      .Lsc_done
        mov     rdx, r8
        imul    rdx, r9
        lea     rax, [rip + mgk_succ]
        movsxd  rcx, dword ptr [rax + r8*8]
        movsxd  rax, dword ptr [rax + r8*8 + 4]
        imul    rcx, r9
        imul    rax, r9
        push    r12
        push    r13
        push    r14
        xor     r12d, r12d              /* byte cursor in the row */
.Lsc_word:
        cmp     r12, r9
        jae     .Lsc_row_done
        xor     r13d, r13d
        test    rcx, rcx
        js      6f
        or      r13, qword ptr [rsi + rcx]
        add     rcx, 8
6:      test    rax, rax
        js      7f
        or      r13, qword ptr [rsi + rax]
        add     rax, 8
7:      mov     qword ptr [rdi + rdx], r13
        mov     r14, qword ptr [r11 + rdx]
        not     r14
        and     r13, r14                /* out & ~def */
        or      r13, qword ptr [r10 + rdx]
        mov     r14, qword ptr [rsi + rdx]
        xor     r14, r13
        or      rbx, r14
        mov     qword ptr [rsi + rdx], r13
        add     rdx, 8
        add     r12, 8
        jmp     .Lsc_word
.Lsc_row_done:
        pop     r14
        pop     r13
        pop     r12
        jmp     .Lsc_block
.Lsc_done:
        test    rbx, rbx
        pop     rbx
        pop     rcx
        jnz     .Lscalar_sweep
        mov     eax, ecx
        ret

        .bss
        .p2align 5
mgk_use_set:    .zero MGK_CAP_WORDS * 8
mgk_def_set:    .zero MGK_CAP_WORDS * 8
mgk_in_set:     .zero MGK_CAP_WORDS * 8
mgk_out_set:    .zero MGK_CAP_WORDS * 8
mgk_succ:       .zero MGK_MAX_BLOCKS * 8

        .data
        .p2align 2
mgk_nb:         .long 0
mgk_pw:         .long 0
mgk_has_avx2:   .long -1

#ifdef __ELF__
        .section .note.GNU-stack,"",@progbits
#endif
