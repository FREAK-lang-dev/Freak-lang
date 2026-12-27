#pragma once

#include <stddef.h>
#include <stdint.h>

/* Compiler-private native V4 ABI. A word is an i64 data pointer whose exact
   byte length is recorded in the existing owned-word registry. This is not a
   public C ABI for FREAK word and never authorizes arbitrary foreign pointers.

   Word-returning operations allocate a fresh, independently owned value,
   including empty words and boolean conversions. In a compiled program (after
   freak_v4_word_trust_storage or freak_v4_word_v1_mode) copies of a word share
   its allocation with one more owner, and one-byte ASCII results are constant
   words. Literals always are. Each owner is dropped once; the bytes are freed when
   the last owner drops, and appending to a shared word copies it first.
   Inputs are borrowed except drop, which consumes an owner. The compiler
   implements single-owner moves; clone and v1_share are the only operations
   that duplicate ownership. Zero is a consumed
   cleanup sentinel: drop(0) is legal, but observations require a live word.

   Ordinary native word values are constructed through this API. Legacy V3
   byte operations and their borrowed C-string compatibility are unchanged. */

/* Copies exactly byte_length bytes, without reading a source terminator.
   UTF-8 must encode Unicode scalars; embedded U+0000 is valid. The source need
   only remain valid during the call. Null with zero length constructs empty.
   Invalid UTF-8, lengths, indexes, and ranges cause a named panic-abort. */
int64_t freak_v4_word_adopt_registered(int64_t value);
int64_t freak_v4_word_from_bytes(int64_t data, int64_t byte_length);
/* A word operation that was asked for something outside the word. */
typedef enum {
    FREAK_V4_WORD_CHAR_AT,
    FREAK_V4_WORD_SLICE,
    FREAK_V4_WORD_SUBSTRING,
    FREAK_V4_WORD_CHR
} freak_v4_word_request;
/* Called after such a failure's one-line message and before the abort, with
   the request's own numbers and the word's length in characters (0 for chr).
   NULL unless the operation named its place (freak_v4_panic_word_at). */
extern void (*freak_v4_word_fail_details)(freak_v4_word_request request, int64_t first, int64_t second, int64_t length);
/* Ends the process after a failed word operation has been reported, the way
   the program's panic policy says. NULL (a runtime linked without a V4
   program) aborts. */
extern void (*freak_v4_word_fail_exit)(void);
_Noreturn void freak_v4_word_fail_end(void);
/* The word for a literal: constant program data of exactly byte_length bytes
   plus a terminator, which must stay mapped for the whole run. The first
   evaluation checks and registers it; later ones answer the same storage
   without copying. Every use is still one owner that is dropped once. */
int64_t freak_v4_word_literal(int64_t data, int64_t byte_length);
int64_t freak_v4_word_clone(int64_t value);
int64_t freak_v4_word_concat(int64_t left, int64_t right);
/* concat that also consumes left (exactly concat, then drop(left)). A left
   operand with one owner grows in place, so building a word piece by piece
   is linear. right is borrowed, and may be the same word. */
int64_t freak_v4_word_append(int64_t left, int64_t right);
/* append for `global = global + right`: left is one owner of the word read
   from the global before right was evaluated. When the global still holds that
   word and nobody else owns it, the global's owner is given up too (its slot
   becomes 0), so the word can grow in place. The caller then stores the
   result, dropping whatever the slot still holds. */
int64_t freak_v4_word_append_global(int64_t slot, int64_t left, int64_t right);
int64_t freak_v4_word_equal(int64_t left, int64_t right);
void freak_v4_word_say(int64_t value);
void freak_v4_word_say_err(int64_t value);
void freak_v4_word_drop(int64_t value);

int64_t freak_v4_word_from_int(int64_t value);
/* The same owner, or 0 when memory runs out. */
int64_t freak_v4_word_try_from_int(int64_t value);
/* The text of freak_v4_word_from_int, written into the caller's buffer: 19
   digits and a sign always fit. Answers where it starts; no terminator. */
#define FREAK_V4_INT_TEXT_BYTES 24
const char* freak_v4_word_int_text(int64_t value, char buffer[FREAK_V4_INT_TEXT_BYTES], size_t* length);
int64_t freak_v4_word_from_bool(int64_t value);
int64_t freak_v4_word_from_num(double value);
/* Legacy lenient word_to_int alias, not the bible maybe<int> method. */
int64_t freak_v4_word_to_int(int64_t value);

/* Private checked integer parsing prerequisite, not a public FREAK maybe ABI.
   Borrows a live sized UTF-8 owner without allocation or parse-status mutation.
   An optional ASCII sign followed by one or more decimal digits must consume
   the entire byte input and fit int64_t; leading zeros are valid. Success writes
   tag 1 and the integer. Invalid text (including NUL) or range writes tag 0 and
   zero. Required nonnull output pointers designate distinct writable slots.
   Invalid private slots, owners, UTF-8 or metadata cause a named panic-abort.
   The lenient word_to_int and V3 sticky checked-parser APIs are unchanged. */
void freak_v4_word_parse_int_checked(int64_t value, int64_t* out_is_some,
                                     int64_t* out_value);
/* The num counterpart (word.to_num()): V3.5's parse_num grammar, that is an
   optional sign, decimal digits with an optional point (at least one digit in
   all) and an optional exponent, over the entire byte input. Text whose value
   overflows to infinity writes tag 0 and zero, like invalid text; a value too
   small for a num rounds toward zero. Same slot and owner rules as above. */
void freak_v4_word_parse_num_checked(int64_t value, int64_t* out_is_some,
                                     double* out_value);

/* Count Unicode scalars, not grapheme clusters or UTF-8 bytes. */
int64_t freak_v4_word_length(int64_t value);
int64_t freak_v4_word_bytes(int64_t value);
int64_t freak_v4_word_char_at(int64_t value, int64_t scalar_index);
/* slice uses scalar [start,end); substring uses scalar (start,count). */
int64_t freak_v4_word_slice(int64_t value, int64_t start, int64_t end);
int64_t freak_v4_word_substring(int64_t value, int64_t start, int64_t count);
/* Bootstrap-mode V1 indexing: out-of-range gives "", substring clamps. */
int64_t freak_v4_word_v1_char_at(int64_t value, int64_t scalar_index);
int64_t freak_v4_word_v1_substring(int64_t value, int64_t start, int64_t count);
/* Program entry: nothing but this runtime writes word storage from here on, so
   scalar counts are cached and copies share. v1_mode is the bootstrap-mode
   spelling of the same promise. */
void freak_v4_word_trust_storage(void);
void freak_v4_word_v1_mode(void);
/* Bootstrap-mode copy: one more owner of the same allocation (see above). */
int64_t freak_v4_word_v1_share(int64_t value);
/* For the compiler arrays: one more owner to store in a cell, or 0 when the
   store has to copy the bytes (storage is not trusted). */
int64_t freak_v4_word_store_share(int64_t value);
int64_t freak_v4_word_starts_with(int64_t value, int64_t prefix);
int64_t freak_v4_word_ends_with(int64_t value, int64_t suffix);
int64_t freak_v4_word_contains(int64_t value, int64_t needle);
/* V3.5 word surface used by the standard library. compare is V3.5's
   freak_word_compare: memcmp over the shared bytes, then the shorter word
   first; it answers -1, 0 or 1 and backs `<`, `<=`, `>` and `>=` on words.
   trim drops leading and trailing ASCII whitespace (space, \t \n \v \f \r).
   replace substitutes every non-overlapping occurrence, left to right; an
   empty pattern gives back a copy. repeated gives back count copies of the
   pattern; an empty pattern or a count <= 0 gives back "". Inputs borrow;
   word results are fresh owners. */
int64_t freak_v4_word_compare(int64_t left, int64_t right);
int64_t freak_v4_word_trim(int64_t value);
int64_t freak_v4_word_replace(int64_t value, int64_t pattern, int64_t replacement);
int64_t freak_v4_word_repeated(int64_t pattern, int64_t count);

/* V3.5's word.split(sep) and List.join(sep). split_count says how many
   pieces a split has (never 0; an empty separator does not split), and
   split_into writes that many fresh owned words to `out`. join_list prints
   `count` packed elements, as to_word() prints each, with the separator
   between them; `kind` is 0 int, 1 num, 2 bool (one byte), 3 word. Inputs
   borrow. */
int64_t freak_v4_word_split_count(int64_t value, int64_t separator);
void freak_v4_word_split_into(int64_t value, int64_t separator, int64_t* out, int64_t count);
int64_t freak_v4_word_join_list(const void* items, int64_t count, int64_t separator, int64_t kind);

/* Snapshot payload helpers (tier 2 bootstrap builtins). Inputs borrow; word
   results are fresh owners. Fields split on '|', lines on LF; both bytes are
   ASCII, so every piece of valid UTF-8 stays valid. Escape maps % | LF CR to
   %25 %7C %0A %0D; unescape reverses exactly those four codes. Empty input
   has zero lines and zero fields; a missing line or field is an empty word. */
int64_t freak_v4_word_snapshot_escape(int64_t value);
int64_t freak_v4_word_snapshot_unescape(int64_t value);
int64_t freak_v4_word_snapshot_line_count(int64_t value);
int64_t freak_v4_word_snapshot_line(int64_t value, int64_t wanted);
int64_t freak_v4_word_snapshot_field_count(int64_t value);
int64_t freak_v4_word_snapshot_field_raw(int64_t value, int64_t wanted);
int64_t freak_v4_word_checksum(int64_t value);
int64_t freak_v4_word_byte_length(int64_t value);
int64_t freak_v4_word_chr(int64_t code);
double freak_v4_word_to_num(int64_t value);
/* V3.5 0.16.1 helpers available to every V4 program. */
int64_t freak_v4_word_byte_at(int64_t value, int64_t index);
int64_t freak_v4_word_code(int64_t value);
int64_t freak_v4_word_from_code(int64_t code);
int64_t freak_v4_word_to_fixed(double value, int64_t digits);
void freak_v4_word_io_write(int64_t value);
void freak_v4_word_io_write_err(int64_t value);

/* Unicode casing requires pinned tables and contextual mappings. No to_lower
   entry is provided by this owned-storage slice. */
