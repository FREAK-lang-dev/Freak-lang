/*
 * FREAK V3.5 direct in-process baseline x86-64 + PE32+ O0 backend.
 *
 * Plugs directly into the existing freak_ib2_* sink for native Windows x86-64
 * --O0 builds (no LLVM-C.dll load, no clang/lld subprocesses). Requires a
 * caller-pinned manifest binding the runtime base PE and its symbols; verifies
 * both via Windows CNG SHA-256 before use. Emits RIP-relative PIC into RX .ftext, R
 * .frdata, and RW .fdata sections (zero RWX), and falls back transparently to
 * LLVM IRBuilder + linker on any unsupported construct (FFI, UI, O1+, LTO,
 * cross, source runtime, or tampered/missing base PE).
 */
#ifndef FREAK_X64_PE_BACKEND_H
#define FREAK_X64_PE_BACKEND_H

#include "freak_runtime.h"
#include <stdint.h>

#if defined(_WIN32) && defined(__x86_64__)
#define FREAK_HAS_X64_PE 1

int64_t x64pe_bind(const char *runtime_dir, const char *runtime_api);
void x64pe_unbind(void);
int x64pe_is_active(void);
const char *x64pe_error(void);

int64_t x64pe_open(freak_word module_name, freak_word source_file, freak_word source_dir);
int64_t x64pe_close(void);
int64_t x64pe_declare(freak_word name, int64_t returns_void, int64_t parameters);
int64_t x64pe_declare_support(int64_t kind);
int64_t x64pe_global(freak_word name);
int64_t x64pe_string(freak_word name, freak_word text);
int64_t x64pe_string_raw(freak_word name, freak_word text);
int64_t x64pe_string_lit(freak_word name, freak_word text);

int64_t x64pe_begin_function(freak_word symbol, int64_t returns, int64_t parameters,
                             freak_word debug_name, int64_t line);
int64_t x64pe_end_function(void);
int64_t x64pe_label(freak_word name);
int64_t x64pe_set_line(int64_t line);

int64_t x64pe_call(freak_word dest, freak_word callee, freak_word arguments, int64_t returns_void);
int64_t x64pe_call1(freak_word dest, freak_word callee, freak_word arg0, int64_t returns_void);
int64_t x64pe_call2(freak_word dest, freak_word callee, freak_word arg0, freak_word arg1, int64_t returns_void);
int64_t x64pe_call3(freak_word dest, freak_word callee, freak_word arg0, freak_word arg1, freak_word arg2, int64_t returns_void);
int64_t x64pe_load(freak_word dest, freak_word pointer);
int64_t x64pe_store(freak_word value, freak_word pointer);
int64_t x64pe_alloca(freak_word dest);
int64_t x64pe_int(freak_word dest, freak_word operation, freak_word left, freak_word right);
int64_t x64pe_icmp(freak_word dest, freak_word predicate, freak_word left, freak_word right);
int64_t x64pe_fcmp(freak_word dest, freak_word predicate, freak_word left, freak_word right);
int64_t x64pe_float(freak_word dest, freak_word operation, freak_word left, freak_word right);
int64_t x64pe_cast(freak_word dest, freak_word kind, freak_word value);
int64_t x64pe_and1(freak_word dest, freak_word left, freak_word right);
int64_t x64pe_string_pointer(freak_word dest, freak_word global_name);
int64_t x64pe_br(freak_word label);
int64_t x64pe_cond_br(freak_word condition, freak_word then_label, freak_word else_label, int64_t cold);
int64_t x64pe_phi2(freak_word dest, freak_word first, freak_word first_block,
                   freak_word second, freak_word second_block);
int64_t x64pe_overflow(freak_word dest, freak_word operation, freak_word left, freak_word right);
int64_t x64pe_extract(freak_word dest, freak_word pair, int64_t index);
int64_t x64pe_ret(freak_word value);
int64_t x64pe_ret_void(void);
int64_t x64pe_ret_i32(freak_word value);
int64_t x64pe_unreachable(void);
int64_t x64pe_integer_failure(freak_word edges);
int64_t x64pe_unsupported(const char *reason);

int64_t x64pe_finish(freak_word output);

#endif /* _WIN32 && __x86_64__ */
#endif /* FREAK_X64_PE_BACKEND_H */
