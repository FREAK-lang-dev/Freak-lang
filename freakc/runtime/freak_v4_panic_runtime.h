#pragma once

#include <stdint.h>

/* Compiler-private explicit panic=abort prerequisite, not the default unwind
   implementation or a foreign C ABI for FREAK words. Message is borrowed live
   owned W2 storage. Writes exactly PANIC: , its sized UTF-8 bytes, and newline
   to stderr, flushes, then aborts the process. Empty and embedded NUL are valid.
   Does not drop/clone the message, unwind, run deferred work, or invoke atexit.
   Invalid private owners/metadata use the existing named word-panic contract. */
_Noreturn void freak_v4_panic_abort(int64_t message);

/* Default panic=unwind for programs with no catch, eventually, sorties or
   user destructors, where unwinding has nothing observable to run: writes the
   same PANIC: report, flushes every output stream, and ends the process with
   status 101 without atexit handlers. No frames are unwound, so no unwind
   crosses a foreign boundary. Landing pads replace this with those features. */
#define FREAK_V4_PANIC_EXIT_STATUS 101
_Noreturn void freak_v4_panic_unwind(int64_t message);

/* A program names its panic policy once, before any FREAK code runs: status
   101 for unwind, 0 for abort. Arithmetic, conversion and word failures are
   found inside the runtime and then end the process like any other panic. */
void freak_v4_panic_policy(int32_t status);

/* Panic sites. The build tool turns them on; codegen then hands every failure
   the place in the source that caused it, and the report shows that line. Both
   values come from one call on the failure path, so a passing check pays for
   nothing. `line` is a static text of four newline-separated fields: file,
   line number, task name and the source line. `place` is the one-based byte
   column times 2^20 plus the byte length of the span. A NULL line reports the
   message and the values without a place. */
#define FREAK_V4_PANIC_PLACE_SPAN_BITS 20
void freak_v4_panic_at(const char *line, int64_t place);

/* The values behind the failure about to be reported. The first argument of
   freak_v4_panic_ints is one of these; codegen writes the same numbers
   (v4_codegen_llvm_site_values_*). */
enum {
    FREAK_V4_PANIC_ADD = 1,
    FREAK_V4_PANIC_SUB = 2,
    FREAK_V4_PANIC_MUL = 3,
    FREAK_V4_PANIC_DIV = 4,
    FREAK_V4_PANIC_MOD = 5,
    FREAK_V4_PANIC_NEG = 6,
    FREAK_V4_PANIC_CONVERT = 7,
    FREAK_V4_PANIC_KEY = 8,
    /* Added to any of the above when the operands are uint. */
    FREAK_V4_PANIC_UNSIGNED = 16
};
void freak_v4_panic_ints(int64_t what, int64_t lhs, int64_t rhs);
void freak_v4_panic_num(double value);
void freak_v4_panic_key_word(int64_t key);

/* Index and empty-pop failures under each panic policy. */
_Noreturn void freak_v4_panic_index_abort(const char *line, int64_t place, int64_t index, int64_t length);
_Noreturn void freak_v4_panic_index_unwind(const char *line, int64_t place, int64_t index, int64_t length);
_Noreturn void freak_v4_panic_pop_abort(const char *line, int64_t place);
_Noreturn void freak_v4_panic_pop_unwind(const char *line, int64_t place);

/* Names the place of the word operation that follows (char_at, slice,
   substring, chr). Those check their bounds inside the runtime. */
void freak_v4_panic_word_at(const char *line, int64_t place);
