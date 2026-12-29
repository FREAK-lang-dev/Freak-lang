#pragma once

/*
 * FREAK Lite Runtime — C runtime support for the FREAK->C transpiler.
 *
 * Every emitted .c file includes this header.  The implementation lives in
 * freak_runtime.c which must be compiled and linked alongside the generated
 * code.
 */

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

/* ------------------------------------------------------------------ */
/*  Runtime bootstrap globals                                         */
/* ------------------------------------------------------------------ */

/* Populated by generated main() before freak_main() runs. */
extern int freak_argc;
extern char** freak_argv;

/* Enable ANSI escape sequences on Windows (no-op on other platforms). */
void freak_enable_ansi(void);

/* ------------------------------------------------------------------ */
/*  word type (UTF-8 string)                                          */
/* ------------------------------------------------------------------ */

typedef struct {
    const char* data;
    size_t length;       /* byte length   */
    size_t char_count;   /* codepoint count (== length for ASCII) */
    bool   heap;         /* runtime-owned; release only through word APIs */
    bool   borrowed;     /* heap is false, but another binding owns the bytes:
                            freak_word_clone copies them, unlike a literal's.
                            Sits in tail padding, so the struct size is unchanged. */
} freak_word;

/* Command line arguments */
int64_t freak_args_count(void);
freak_word freak_arg(int64_t index);

#define FREAK_WORD_EMPTY { 0 }

/* V3 typed containers. Scalars occupy one 64-bit slot, including num bits.
   Reads borrow; push/set clone words and retain shapes. Release each owned
   handle once; retain before copying a handle into another owning binding.
   Legacy array_* remains the compiler's independent word-container ABI. */
enum { FREAK_V3_INT = 0, FREAK_V3_NUM = 1, FREAK_V3_WORD = 2,
       FREAK_V3_SHAPE = 3, FREAK_V3_C_WORD = 4, FREAK_V3_BOOL = 5 };
int64_t freak_v3_array_new(int64_t kind);
int64_t freak_v3_array_with_capacity(int64_t kind, int64_t capacity);
int64_t freak_v3_array_filled(int64_t kind, int64_t count, int64_t value);
void freak_v3_array_push(int64_t handle, int64_t value);
/* Experimental typed list helpers, bool slots are exactly 0 or 1. */
void freak_v3_array_push_bool(int64_t handle, int64_t value);
int64_t freak_v3_array_bool_next(int64_t handle, int64_t index);
/* Compiler-only monotone boolean reduction, returns a bounded count. */
int64_t freak_v3_array_bool_count(int64_t handle, int64_t wanted);
/* Compiler-only: retained scalar handle, no mutation/calls while view is live. */
int64_t freak_v3_array_scalar_ro_view(int64_t handle, int64_t expected_kind, int64_t out_length);
int64_t freak_v3_array_get(int64_t handle, int64_t index);
void freak_v3_array_set(int64_t handle, int64_t index, int64_t value);
int64_t freak_v3_array_len(int64_t handle);
int64_t freak_v3_array_capacity(int64_t handle);
void freak_v3_array_reserve(int64_t handle, int64_t min_capacity);
void freak_v3_array_clear(int64_t handle);
int64_t freak_v3_array_pop(int64_t handle);
int64_t freak_v3_array_retain(int64_t handle);
void freak_v3_array_release(int64_t handle);
void freak_v3_array_push_word(int64_t handle, freak_word value);
freak_word freak_v3_array_get_word(int64_t handle, int64_t index);
void freak_v3_array_set_word(int64_t handle, int64_t index, freak_word value);
freak_word freak_v3_array_pop_word(int64_t handle);
/* Indexing with a source site (static text from the V3.5 emitters) so an
   out-of-bounds failure names the file, line, column, task and collection.
   The site is only read when the access fails. */
int64_t freak_v3_array_get_at(int64_t handle, int64_t index, int64_t site);
/* Private scalar foreach bridge, with compiler-owned output slot. */
int64_t freak_v3_array_scalar_next(int64_t handle, int64_t index, int64_t out_slot);
void freak_v3_array_set_at(int64_t handle, int64_t index, int64_t value, int64_t site);
freak_word freak_v3_array_get_word_at(int64_t handle, int64_t index, int64_t site);
void freak_v3_array_set_word_at(int64_t handle, int64_t index, freak_word value, int64_t site);
int64_t freak_v3_array_filled_word(int64_t count, freak_word value);
int64_t freak_v3_array_equals(int64_t left, int64_t right);
int64_t freak_v3_array_contains(int64_t handle, int64_t value);
int64_t freak_v3_array_contains_word(int64_t handle, freak_word value);
/* Scan a list of shapes by a numeric field slot and retain the winner. */
int64_t freak_v3_array_extremum_by(int64_t handle, int64_t field_index, int64_t want_max);
freak_word freak_v3_array_join(int64_t handle, freak_word separator, int64_t tag);
int64_t freak_llvm_v3_array_join(int64_t handle, int64_t separator, int64_t tag);
int64_t freak_word_split(freak_word value, freak_word separator);
int64_t freak_llvm_v3_word_split(int64_t value, int64_t separator);
int64_t freak_v3_num_bits(double value);
double freak_v3_bits_num(int64_t value);
int64_t freak_v3_shape_new(int64_t fields);
void freak_v3_shape_init(int64_t handle, int64_t index, int64_t kind, int64_t value);
void freak_v3_shape_init_run(int64_t handle, int64_t start, int64_t kinds, int64_t count,
        int64_t v0, int64_t v1, int64_t v2, int64_t v3,
        int64_t v4, int64_t v5, int64_t v6, int64_t v7);
int64_t freak_v3_shape_get(int64_t handle, int64_t index);
void freak_v3_shape_set(int64_t handle, int64_t index, int64_t value);
int64_t freak_v3_shape_take(int64_t handle, int64_t index);
void freak_v3_shape_set_owned(int64_t handle, int64_t index, int64_t value);
int64_t freak_v3_shape_retain(int64_t handle);
void freak_v3_shape_release(int64_t handle);
void freak_v3_shape_init_word(int64_t handle, int64_t index, freak_word value);
freak_word freak_v3_shape_get_word(int64_t handle, int64_t index);
void freak_v3_shape_set_word(int64_t handle, int64_t index, freak_word value);
/* Deterministic ownership oracles; counts exclude retained registry capacity. */
int64_t freak_v3_live_arrays(void);
int64_t freak_v3_live_shapes(void);
int64_t freak_v3_live_words(void);

/* Construct from a C string literal (no copy, points into rodata). */
freak_word freak_word_lit(const char* s);
static inline freak_word freak_word_lit_sized(const char* s, size_t len) {
    freak_word w;
    w.data = s;
    w.length = len;
    w.char_count = len;
    w.heap = false;
    w.borrowed = false;
    return w;
}
/* A read-only view of another binding's word for the length of one call.
   Releasing the view is a no-op; cloning it copies the bytes, so nothing the
   callee keeps can outlive the owner. */
static inline freak_word freak_word_borrow(freak_word w) {
    w.borrowed = w.heap || w.borrowed;
    w.heap = false;
    return w;
}
#if (defined(__GNUC__) || defined(__clang__)) && !defined(FREAK_RUNTIME_IMPL)
/* Testing the length here, not inside an inline function, lets the front end
   fold a string literal's strlen even at -O0. Anything else is evaluated once,
   by the out-of-line function. */
#define freak_word_lit(s) \
    (__builtin_constant_p(__builtin_strlen(s)) \
        ? freak_word_lit_sized((s), __builtin_strlen(s)) : (freak_word_lit)(s))
#endif

/* Construct from a heap-allocated buffer (takes ownership). */
freak_word freak_word_own(char* s, size_t len);

/* Private representation bridge: the LLVM ABI remains an integer pointer.
   Runtime-owned values retain their byte length in the existing registry;
   unknown foreign pointers keep the legacy NUL-terminated interpretation. */
int64_t freak_llvm_word_adopt(int64_t pointer);
/* Adopts a heap buffer with at least length + 1 bytes and a final terminator.
   Embedded terminators are data. A repeated adoption must preserve length;
   invalid lengths/conflicting metadata are fatal, like allocation failure. */
int64_t freak_llvm_word_adopt_sized(int64_t pointer, size_t length);
size_t freak_llvm_word_size(int64_t pointer);
/* Checked private bridge for V4: inspect registry metadata without dereferencing
   unknown or consumed pointers. Returns 1 and writes length only for a live
   owned value; otherwise returns 0 and leaves the output unchanged. */
int64_t freak_llvm_word_owned_size(int64_t pointer, size_t* length);
/* How a registered word's bytes are stored, and so what releasing it frees. */
enum {
    FREAK_LLVM_WORD_BUFFER = 0, /* its own allocation (freak_word_buf_free_raw) */
    FREAK_LLVM_WORD_INLINE = 1, /* in the same block as its record */
    FREAK_LLVM_WORD_STATIC = 2  /* constant program data: never freed or written */
};
/* One registry record per owned word. Private to the runtime: V4's word
   runtime reads it to answer length, count and sharing with one lookup. */
typedef struct freak_llvm_owned_word {
    void* pointer;
    size_t length;
    size_t capacity;
    /* Cached scalar count, valid while scalar_length == length. */
    size_t scalar_length;
    size_t scalar_count;
    /* Owners sharing this immutable allocation (bootstrap word copies). */
    size_t refs;
    struct freak_llvm_owned_word* next;
    int storage;
} freak_llvm_owned_word;
/* The registry: 2^(64 - shift) chains, or NULL before the first word. Written
   only by freak_runtime.c. */
extern freak_llvm_owned_word** freak_llvm_owned_buckets;
extern unsigned freak_llvm_owned_shift;
/* Experimental tiny-word arena: one aligned machine-word payload, including
   its terminator. The ordinary hash registry remains the fallback. */
#define FREAK_LLVM_TINY_WORD_BYTES 8u
typedef struct freak_llvm_tiny_word {
    freak_llvm_owned_word record;
    char bytes[FREAK_LLVM_TINY_WORD_BYTES];
} freak_llvm_tiny_word;
extern unsigned char* freak_llvm_tiny_base;
extern size_t freak_llvm_tiny_used_bytes;
static inline freak_llvm_owned_word* freak_llvm_tiny_lookup(const void* data) {
    if (!freak_llvm_tiny_base || !data) return NULL;
    uintptr_t offset = (uintptr_t)data - (uintptr_t)freak_llvm_tiny_base;
    const size_t payload = offsetof(freak_llvm_tiny_word, bytes);
    if (offset >= freak_llvm_tiny_used_bytes || offset < payload ||
            (offset - payload) % sizeof(freak_llvm_tiny_word) != 0) return NULL;
    freak_llvm_tiny_word* block = (freak_llvm_tiny_word*)(freak_llvm_tiny_base + offset - payload);
    return block->record.pointer == data ? &block->record : NULL;
}

/* Fibonacci hashing: the multiplier is 2^64 divided by the golden ratio, and
   the top bits of the product spread neighbouring allocations. */
static inline size_t freak_llvm_owned_bucket(const void* pointer, unsigned shift) {
    return (size_t)(((uint64_t)(uintptr_t)pointer * UINT64_C(0x9E3779B97F4A7C15)) >> shift);
}
/* The live record of a word, or NULL for unknown and consumed pointers
   (which are never dereferenced). Every V4 word operation starts with this
   lookup, so it is inline. */
static inline freak_llvm_owned_word* freak_llvm_word_record(int64_t pointer) {
    void* data = (void*)(uintptr_t)pointer;
    freak_llvm_owned_word* tiny = freak_llvm_tiny_lookup(data);
    if (tiny) return tiny;
    if (!data || !freak_llvm_owned_buckets) return NULL;
    freak_llvm_owned_word* owned = freak_llvm_owned_buckets[freak_llvm_owned_bucket(data, freak_llvm_owned_shift)];
    while (owned && owned->pointer != data) owned = owned->next;
    return owned;
}
/* Gives up one owner; the last one frees the word. False when the pointer is
   not a live owned word. */
bool freak_llvm_word_release_owned(int64_t pointer);
/* A fresh one-owner word with room for length bytes and the terminator. The
   caller writes both, then the scalar cache. NULL when out of memory;
   *untracked then says whether the registry, not the storage, was refused. */
freak_llvm_owned_word* freak_llvm_word_record_alloc(size_t length, bool* untracked);
/* Registers constant bytes (with a terminator) as a word that every owner
   shares: dropping it frees nothing, and appending to it copies it first.
   Registering it again answers the same record. NULL when out of memory. */
freak_llvm_owned_word* freak_llvm_word_record_static(const char* data, size_t length, size_t scalar_count);
/* Appends bytes to a buffer word with one owner, growing its storage
   geometrically. The bytes must not lie inside the word. False, with the word
   unchanged, when out of memory. The word's pointer may change. */
bool freak_llvm_word_record_append(freak_llvm_owned_word* owned, const char* bytes, size_t length);
/* The runtime's constant one-byte word for an ASCII byte. */
freak_llvm_owned_word* freak_llvm_word_record_ascii(unsigned char byte);
/* Scalar-count cache for owned words; V4 length/char_at stay O(1) on reuse. */
int64_t freak_llvm_word_scalar_cache_get(int64_t pointer, size_t* count);
void freak_llvm_word_scalar_cache_set(int64_t pointer, size_t count);
/* Adds an owner to an immutable owned word; 0 when it is not owned. */
int64_t freak_llvm_word_share(int64_t pointer);
int64_t freak_llvm_word_share_or_clone(int64_t source);
void freak_llvm_word_release_assigned(int64_t previous, int64_t replacement);
freak_word freak_llvm_word_view(int64_t pointer);
/* Consumes the C owner bookkeeping when heap=true; borrowed results must be
   C strings or the runtime's static char_at byte words. */
int64_t freak_llvm_word_take(freak_word value);

/* Concatenate two words — allocates. */
freak_word freak_word_concat(freak_word a, freak_word b);
freak_word freak_word_concat_consuming(freak_word a, freak_word b, bool release_a, bool release_b);

/* Repeat the complete byte sequence count times. Nonempty output uses one
   checked exact allocation; count <= 0 and empty input return empty. */
freak_word freak_word_repeated(freak_word pattern, int64_t count);
int64_t freak_llvm_word_repeated(int64_t pattern, int64_t count);

/* Compiler-internal self-replacement fast path. Appends into a private
   geometrically grown buffer without changing freak_word's public layout. */
void freak_word_append_owned(freak_word* slot, freak_word suffix, bool release_suffix);

/* Copy an existing word binding. Heap words receive independent ownership;
   literals remain shared immutable storage. */
freak_word freak_word_clone(freak_word source);
/* Return value for a word param: an owned word moves out, a borrowed view is
 * copied because its owner may release the buffer after the call. */
static inline freak_word freak_word_return_param(freak_word w) {
    return w.borrowed ? freak_word_clone(w) : w;
}

/* Evaluate the replacement first, then release the previous owned buffer.
   Pointer equality keeps direct self-assignment safe. */
void freak_word_replace_owned(freak_word* slot, freak_word replacement);

/* Release a word binding and reset its slot to the all-zero FREAK_WORD_EMPTY
   sentinel, distinct from a live empty word. Use this/replacement APIs rather
   than direct free(): the runtime tracks allocation and append metadata. */
void freak_word_release_owned(freak_word* slot);

void freak_word_release_heap_data(const char* data);

/* freak_word_replace_owned and freak_word_release_owned stay out of line on
   purpose. Generated programs call them at almost every scope exit (about 950
   sites in hello world's C), and inlining them there made Clang spend about
   0.6 s more on every C-backend build without making the compiler measurably
   faster. Revisit only with a C build-time benchmark next to the runtime one. */

/* Opaque generation-checked word builders. Handles are ordinary V3 int
   values; finish and discard consume the handle and invalidate every alias. */
int64_t freak_word_builder_new(void);
int64_t freak_word_builder_with_capacity(int64_t min_capacity);
void freak_word_builder_reserve(int64_t handle, int64_t min_capacity);
int64_t freak_word_builder_capacity(int64_t handle);
int64_t freak_word_builder_length(int64_t handle);
void freak_word_builder_clear(int64_t handle);
void freak_word_builder_append(int64_t handle, freak_word value);
void freak_word_builder_append_char(int64_t handle, int64_t scalar);
void freak_word_builder_append_int(int64_t handle, int64_t value);
freak_word freak_word_builder_finish(int64_t handle);
void freak_word_builder_discard(int64_t handle);

int64_t freak_llvm_word_builder_new(void);
int64_t freak_llvm_word_builder_with_capacity(int64_t min_capacity);
void freak_llvm_word_builder_reserve(int64_t handle, int64_t min_capacity);
int64_t freak_llvm_word_builder_capacity(int64_t handle);
int64_t freak_llvm_word_builder_length(int64_t handle);
void freak_llvm_word_builder_clear(int64_t handle);
void freak_llvm_word_builder_append(int64_t handle, int64_t value);
void freak_llvm_word_builder_append_char(int64_t handle, int64_t scalar);
void freak_llvm_word_builder_append_int(int64_t handle, int64_t value);
int64_t freak_llvm_word_builder_finish(int64_t handle);
void freak_llvm_word_builder_discard(int64_t handle);

/* Opaque generation-checked byte buffers.  The sign-bit handle domain keeps
   buffers disjoint from arrays and word builders.  release consumes a handle;
   bounds, argument, and UTF-8 failures are sticky until clear_status. */
typedef int64_t freak_byte_buffer_handle;

#define FREAK_BYTE_BUFFER_STATUS_OK 0
#define FREAK_BYTE_BUFFER_STATUS_OOB 1
#define FREAK_BYTE_BUFFER_STATUS_INVALID_ARGUMENT 2
#define FREAK_BYTE_BUFFER_STATUS_INVALID_UTF8 3

freak_byte_buffer_handle freak_byte_buffer_new(void);
freak_byte_buffer_handle freak_byte_buffer_with_capacity(int64_t min_capacity);
void freak_byte_buffer_release(freak_byte_buffer_handle handle);
int64_t freak_byte_buffer_status(freak_byte_buffer_handle handle);
void freak_byte_buffer_clear_status(freak_byte_buffer_handle handle);
void freak_byte_buffer_reserve(freak_byte_buffer_handle handle, int64_t min_capacity);
int64_t freak_byte_buffer_capacity(freak_byte_buffer_handle handle);
int64_t freak_byte_buffer_length(freak_byte_buffer_handle handle);
int64_t freak_byte_buffer_position(freak_byte_buffer_handle handle);
int64_t freak_byte_buffer_remaining(freak_byte_buffer_handle handle);
void freak_byte_buffer_clear(freak_byte_buffer_handle handle);
void freak_byte_buffer_truncate(freak_byte_buffer_handle handle, int64_t length);
void freak_byte_buffer_seek(freak_byte_buffer_handle handle, int64_t position);
void freak_byte_buffer_write_byte(freak_byte_buffer_handle handle, int64_t value);
void freak_byte_buffer_write_int(freak_byte_buffer_handle handle, int64_t value);
void freak_byte_buffer_write_int_be(freak_byte_buffer_handle handle, int64_t value);
void freak_byte_buffer_write_word(freak_byte_buffer_handle handle, freak_word value);
void freak_byte_buffer_write_buffer(freak_byte_buffer_handle dst_handle, freak_byte_buffer_handle src_handle);
int64_t freak_byte_buffer_read_byte(freak_byte_buffer_handle handle);
int64_t freak_byte_buffer_byte_at(freak_byte_buffer_handle handle, int64_t index);
void freak_byte_buffer_set_byte(freak_byte_buffer_handle handle, int64_t index, int64_t value);
int64_t freak_byte_buffer_read_int(freak_byte_buffer_handle handle);
int64_t freak_byte_buffer_read_int_be(freak_byte_buffer_handle handle);
freak_word freak_byte_buffer_read_word(freak_byte_buffer_handle handle, int64_t length);
freak_byte_buffer_handle freak_byte_buffer_slice(
    freak_byte_buffer_handle handle, int64_t offset, int64_t length);
freak_word freak_byte_buffer_to_word(freak_byte_buffer_handle handle);

int64_t freak_llvm_byte_buffer_new(void);
int64_t freak_llvm_byte_buffer_with_capacity(int64_t min_capacity);
void freak_llvm_byte_buffer_release(int64_t handle);
int64_t freak_llvm_byte_buffer_status(int64_t handle);
void freak_llvm_byte_buffer_clear_status(int64_t handle);
void freak_llvm_byte_buffer_reserve(int64_t handle, int64_t min_capacity);
int64_t freak_llvm_byte_buffer_capacity(int64_t handle);
int64_t freak_llvm_byte_buffer_length(int64_t handle);
int64_t freak_llvm_byte_buffer_position(int64_t handle);
int64_t freak_llvm_byte_buffer_remaining(int64_t handle);
void freak_llvm_byte_buffer_clear(int64_t handle);
void freak_llvm_byte_buffer_truncate(int64_t handle, int64_t length);
void freak_llvm_byte_buffer_seek(int64_t handle, int64_t position);
void freak_llvm_byte_buffer_write_byte(int64_t handle, int64_t value);
void freak_llvm_byte_buffer_write_int(int64_t handle, int64_t value);
void freak_llvm_byte_buffer_write_int_be(int64_t handle, int64_t value);
void freak_llvm_byte_buffer_write_word(int64_t handle, int64_t value);
int64_t freak_llvm_byte_buffer_read_byte(int64_t handle);
int64_t freak_llvm_byte_buffer_byte_at(int64_t handle, int64_t index);
void freak_llvm_byte_buffer_set_byte(int64_t handle, int64_t index, int64_t value);
int64_t freak_llvm_byte_buffer_read_int(int64_t handle);
int64_t freak_llvm_byte_buffer_read_int_be(int64_t handle);
int64_t freak_llvm_byte_buffer_read_word(int64_t handle, int64_t length);
int64_t freak_llvm_byte_buffer_slice(int64_t handle, int64_t offset, int64_t length);
int64_t freak_llvm_byte_buffer_to_word(int64_t handle);

/* Managed TCP sockets. Handles are generation checked and occupy a domain
   disjoint from arrays, word builders, and ByteBuffer. Constructor failures
   still return owned live handles so callers can inspect status then close. */
typedef int64_t freak_tcp_socket_handle;

#define FREAK_TCP_SOCKET_STATUS_OK 0
#define FREAK_TCP_SOCKET_STATUS_INVALID_ARGUMENT 1
#define FREAK_TCP_SOCKET_STATUS_RESOLVE_FAILED 2
#define FREAK_TCP_SOCKET_STATUS_OPEN_FAILED 3
#define FREAK_TCP_SOCKET_STATUS_CONNECT_FAILED 4
#define FREAK_TCP_SOCKET_STATUS_BIND_FAILED 5
#define FREAK_TCP_SOCKET_STATUS_LISTEN_FAILED 6
#define FREAK_TCP_SOCKET_STATUS_ACCEPT_FAILED 7
#define FREAK_TCP_SOCKET_STATUS_IO_FAILED 8
#define FREAK_TCP_SOCKET_STATUS_WRONG_ROLE 9
#define FREAK_TCP_SOCKET_STATUS_TIMED_OUT 10

freak_tcp_socket_handle freak_tcp_socket_connect(freak_word host, int64_t port);
freak_tcp_socket_handle freak_tcp_socket_listen(
    freak_word host, int64_t port, int64_t backlog);
freak_tcp_socket_handle freak_tcp_socket_accept(freak_tcp_socket_handle listener);
int64_t freak_tcp_socket_status(freak_tcp_socket_handle handle);
bool freak_tcp_socket_eof(freak_tcp_socket_handle handle);
int64_t freak_tcp_socket_local_port(freak_tcp_socket_handle handle);
int64_t freak_tcp_socket_send(
    freak_tcp_socket_handle handle, freak_byte_buffer_handle source,
    int64_t offset, int64_t count);
int64_t freak_tcp_socket_send_all(
    freak_tcp_socket_handle handle, freak_byte_buffer_handle source,
    int64_t offset, int64_t count);
int64_t freak_tcp_socket_receive(
    freak_tcp_socket_handle handle, freak_byte_buffer_handle destination,
    int64_t max_bytes);
void freak_tcp_socket_set_timeout(
    freak_tcp_socket_handle handle, int64_t receive_ms, int64_t send_ms);
void freak_tcp_socket_close(freak_tcp_socket_handle handle);

int64_t freak_llvm_tcp_socket_connect(int64_t host, int64_t port);
int64_t freak_llvm_tcp_socket_listen(int64_t host, int64_t port, int64_t backlog);
int64_t freak_llvm_tcp_socket_accept(int64_t listener);
int64_t freak_llvm_tcp_socket_status(int64_t handle);
int64_t freak_llvm_tcp_socket_eof(int64_t handle);
int64_t freak_llvm_tcp_socket_local_port(int64_t handle);
int64_t freak_llvm_tcp_socket_send(
    int64_t handle, int64_t source, int64_t offset, int64_t count);
int64_t freak_llvm_tcp_socket_send_all(
    int64_t handle, int64_t source, int64_t offset, int64_t count);
int64_t freak_llvm_tcp_socket_receive(
    int64_t handle, int64_t destination, int64_t max_bytes);
void freak_llvm_tcp_socket_set_timeout(
    int64_t handle, int64_t receive_ms, int64_t send_ms);
void freak_llvm_tcp_socket_close(int64_t handle);

/* std hook for hyakki: oni green tasks (freak_v35_oni.inc). */
int64_t freak_oni_summon(int64_t entry, int64_t returns_int, int64_t argument);
int64_t freak_oni_resume(int64_t handle);
int64_t freak_oni_next_ready(void);
void freak_oni_suspend(void);
bool freak_oni_suspend_for(int64_t timeout_ms);
void freak_oni_wake(int64_t handle);
void freak_oni_cancel(int64_t handle);
bool freak_oni_cancelled(void);
bool freak_oni_timed_out(void);
int64_t freak_oni_current(void);
int64_t freak_oni_state(int64_t handle);
int64_t freak_oni_returned(int64_t handle);
void freak_oni_release(int64_t handle);
void freak_oni_curfew(int64_t ms);
void freak_oni_stack_kib(int64_t kib);
int64_t freak_oni_live_count(void);
int64_t freak_oni_waiting(void);
int64_t freak_oni_ready_count(void);
int64_t freak_oni_poll(int64_t timeout_ms);
int64_t freak_llvm_oni_summon(int64_t entry, int64_t returns_int, int64_t argument);
int64_t freak_llvm_oni_resume(int64_t handle);
int64_t freak_llvm_oni_next_ready(void);
void freak_llvm_oni_suspend(void);
int64_t freak_llvm_oni_suspend_for(int64_t ms);
void freak_llvm_oni_wake(int64_t handle);
void freak_llvm_oni_cancel(int64_t handle);
int64_t freak_llvm_oni_cancelled(void);
int64_t freak_llvm_oni_timed_out(void);
int64_t freak_llvm_oni_current(void);
int64_t freak_llvm_oni_state(int64_t handle);
int64_t freak_llvm_oni_returned(int64_t handle);
void freak_llvm_oni_release(int64_t handle);
void freak_llvm_oni_curfew(int64_t ms);
void freak_llvm_oni_stack_kib(int64_t kib);
int64_t freak_llvm_oni_live(void);
int64_t freak_llvm_oni_waiting(void);
int64_t freak_llvm_oni_ready_count(void);
int64_t freak_llvm_oni_poll(int64_t timeout_ms);

/* Equality test (byte-wise). */
bool freak_word_eq(freak_word a, freak_word b);
#if (defined(__GNUC__) || defined(__clang__)) && !defined(FREAK_RUNTIME_IMPL)
static inline bool freak_word_eq_inline(freak_word a, freak_word b) {
    if (a.length != b.length) return false;
    if (a.data == b.data || a.length == 0) return true;
    /* Most comparisons are one character or differ in the first byte. */
    if (a.data[0] != b.data[0]) return false;
    return a.length == 1 || __builtin_memcmp(a.data, b.data, a.length) == 0;
}
#define freak_word_eq(a, b) freak_word_eq_inline((a), (b))
#endif

/* Get a NUL-terminated C string.  For literals this is the original
   pointer; for heap strings the data is already NUL-terminated. */
const char* freak_word_to_cstr(freak_word w);

/* Conversions to word. */
freak_word freak_word_from_int(int64_t n);
freak_word freak_word_from_double(double n);
freak_word freak_word_from_bool(bool b);
freak_word freak_char_to_word(int64_t code);

/* printf-style interpolation — returns a heap-allocated word. */
freak_word freak_interpolate(const char* fmt, ...);

/* ------------------------------------------------------------------ */
/*  I/O                                                               */
/* ------------------------------------------------------------------ */

/* Print word to stdout with trailing newline. */
void freak_say(freak_word msg);

/* Print word to stderr with trailing newline. */
void freak_say_err(freak_word msg);
/* io::write / io::write_err: no trailing newline; stdout is flushed so a
   prompt shows before input is read. */
void freak_io_write(freak_word msg);
void freak_io_write_err(freak_word msg);
void freak_llvm_say_err(int64_t msg);
void freak_llvm_io_write(int64_t msg);
void freak_llvm_io_write_err(int64_t msg);

/* Prompt on stdout, read a line from stdin, return as word. */
freak_word freak_ask(freak_word prompt);

/* ------------------------------------------------------------------ */
/*  Panic                                                             */
/* ------------------------------------------------------------------ */

/* Print message to stderr and exit(1). */
_Noreturn void freak_panic(freak_word msg);

/* Defined signed-integer arithmetic. Keep the legacy helper ABI for callers;
   generated C inlines the successful path and shares this cold diagnostic. */
#if defined(__GNUC__) || defined(__clang__)
__attribute__((cold, noreturn))
#endif
_Noreturn void __freak_int_fail(const char *reason, const char *operation);
int64_t freak_int_add_checked(int64_t a, int64_t b);
int64_t freak_int_sub_checked(int64_t a, int64_t b);
int64_t freak_int_mul_checked(int64_t a, int64_t b);
int64_t freak_int_div_checked(int64_t a, int64_t b);
int64_t freak_int_rem_checked(int64_t a, int64_t b);
int64_t freak_int_neg_checked(int64_t value);

#if defined(__GNUC__) || defined(__clang__)
#define FREAK_INT_INLINE static inline __attribute__((always_inline))
FREAK_INT_INLINE int64_t __freak_int_add_inline(int64_t a, int64_t b) {
    int64_t result;
    if (__builtin_add_overflow(a, b, &result)) __freak_int_fail("overflow", "addition");
    return result;
}
FREAK_INT_INLINE int64_t __freak_int_sub_inline(int64_t a, int64_t b) {
    int64_t result;
    if (__builtin_sub_overflow(a, b, &result)) __freak_int_fail("overflow", "subtraction");
    return result;
}
FREAK_INT_INLINE int64_t __freak_int_mul_inline(int64_t a, int64_t b) {
    int64_t result;
    if (__builtin_mul_overflow(a, b, &result)) __freak_int_fail("overflow", "multiplication");
    return result;
}
FREAK_INT_INLINE int64_t __freak_int_div_inline(int64_t a, int64_t b) {
    if (b == 0) __freak_int_fail("division by zero", "division");
    if (a == INT64_MIN && b == -1) __freak_int_fail("overflow", "division");
    return a / b;
}
FREAK_INT_INLINE int64_t __freak_int_rem_inline(int64_t a, int64_t b) {
    if (b == 0) __freak_int_fail("division by zero", "remainder");
    if (a == INT64_MIN && b == -1) __freak_int_fail("overflow", "remainder");
    return a % b;
}
FREAK_INT_INLINE int64_t __freak_int_neg_inline(int64_t value) {
    int64_t result;
    if (__builtin_sub_overflow((int64_t)0, value, &result)) __freak_int_fail("overflow", "negation");
    return result;
}
#undef FREAK_INT_INLINE
#else
#define __freak_int_add_inline freak_int_add_checked
#define __freak_int_sub_inline freak_int_sub_checked
#define __freak_int_mul_inline freak_int_mul_checked
#define __freak_int_div_inline freak_int_div_checked
#define __freak_int_rem_inline freak_int_rem_checked
#define __freak_int_neg_inline freak_int_neg_checked
#endif

/* ------------------------------------------------------------------ */
/*  std::fs — file I/O                                                */
/* ------------------------------------------------------------------ */

/* Read entire file contents as a word. Panics on failure. */
freak_word freak_fs_read(freak_word path);

/* Write word contents to a file. Panics on failure. */
void freak_fs_write(freak_word path, freak_word content);
/* Sized UTF-8 paths, including Windows native wide-file opening. */
int64_t freak_fs_fopen_checked(freak_word path, freak_word mode);

/* Append word contents to a file. Creates if not exists. Panics on failure. */
void freak_fs_append(freak_word path, freak_word content);

/* Aliases without freak_ prefix (self-hosted compiler compatibility) */
void fs_append(freak_word path, freak_word content);
bool fs_exists(freak_word path);
bool fs_delete(freak_word path);

bool freak_fs_exists(freak_word path);
int64_t freak_llvm_fs_read_native(int64_t path);
void freak_llvm_fs_write_native(int64_t path,int64_t content);
void freak_llvm_fs_append_native(int64_t path,int64_t content);
int64_t freak_llvm_fs_exists_native(int64_t path);
int64_t freak_llvm_fs_delete_native(int64_t path);
int64_t freak_path_exists(int64_t path);
bool freak_fs_delete(freak_word path);
void freak_fs_make_dir(freak_word path);
freak_word freak_fs_list_dir(freak_word path);

/* ------------------------------------------------------------------ */
/*  Numeric helpers                                                   */
/* ------------------------------------------------------------------ */

int64_t freak_abs_int(int64_t x);
double  freak_abs_double(double x);
int64_t freak_clamp_int(int64_t x, int64_t lo, int64_t hi);
double  freak_clamp_double(double x, double lo, double hi);
int64_t freak_pow_int(int64_t base, int64_t exp);

/* ------------------------------------------------------------------ */
/*  std::time                                                         */
/* ------------------------------------------------------------------ */

int64_t freak_time_now_ms(void);
int64_t freak_time_monotonic_ns(void);
void    freak_time_sleep(int64_t ms);
void    freak_llvm_time_sleep(int64_t ms);

/* ------------------------------------------------------------------ */
/*  std::math                                                         */
/* ------------------------------------------------------------------ */

double  freak_math_sin(double x);
double  freak_math_cos(double x);
double  freak_math_tan(double x);
double  freak_math_sqrt(double x);
double  freak_math_pow(double base, double exp);
double  freak_math_floor(double x);
double  freak_math_ceil(double x);
int64_t freak_math_random_int(int64_t min_val, int64_t max_val);
double  freak_math_random_float(void);
int64_t freak_os_random_u64(void);
int64_t freak_os_random_fill(int64_t out, int64_t count);
int64_t freak_crypto_wipe(int64_t buffer);
int64_t freak_crypto_sha256(int64_t data, int64_t out);
int64_t freak_crypto_hmac_sha256(int64_t key, int64_t message, int64_t out);
int64_t freak_crypto_pbkdf2_sha256(int64_t password, int64_t salt, int64_t rounds, int64_t length, int64_t out);

/* ------------------------------------------------------------------ */
/*  std::tls (optional runtime unit)                                  */
/* ------------------------------------------------------------------ */

/* TLS lives in freak_tls.c (+ the vendored mbedTLS units), which the CLI
   compiles and links only into programs that `use std::tls`. The rest of the
   runtime reaches it through `freak_tls_api`, which that unit fills in at
   start-up; it stays NULL in programs built without TLS.

   Result codes shared by the C and FREAK-level calls: a byte count (> 0),
   0 (handshake done / peer closed the connection), or one of these. */
#define FREAK_TLS_WANT_READ  (-1)
#define FREAK_TLS_WANT_WRITE (-2)
#define FREAK_TLS_CLOSED     (-3)
#define FREAK_TLS_FAILED     (-4)
#define FREAK_TLS_TIMED_OUT  (-5)

typedef struct freak_tls_config freak_tls_config;
typedef struct freak_tls_conn freak_tls_conn;

typedef struct {
    int version; /* 1 */
    /* The server config behind a std::tls config handle, or NULL. Borrowed:
       keep the handle alive until conn_new returns. Each connection made
       from it then holds its own reference until conn_free. */
    freak_tls_config *(*server_config)(int64_t config_handle);
    /* A server-side connection on a non-blocking socket the caller owns. */
    freak_tls_conn *(*conn_new)(freak_tls_config *config, uintptr_t native_socket);
    int (*conn_handshake)(freak_tls_conn *conn);
    int (*conn_read)(freak_tls_conn *conn, unsigned char *out, size_t count);
    /* Bytes accepted (encrypted and queued), or WANT_WRITE when the previous
       output still waits for the socket; call conn_flush when writable. */
    int (*conn_write)(freak_tls_conn *conn, const unsigned char *data, size_t count);
    int (*conn_flush)(freak_tls_conn *conn);
    bool (*conn_wants_write)(freak_tls_conn *conn);
    size_t (*conn_pending)(freak_tls_conn *conn);
    int (*conn_close)(freak_tls_conn *conn);
    void (*conn_free)(freak_tls_conn *conn);
    const char *(*conn_error)(freak_tls_conn *conn);
    const char *(*conn_alpn)(freak_tls_conn *conn);
} freak_tls_c_api;

extern const freak_tls_c_api *freak_tls_api;

/* What freak_tls.c needs from the core runtime. Not for user code. */
bool freak_tls_bridge_socket(int64_t tcp_handle, uintptr_t *native_socket);
const unsigned char *freak_tls_bridge_bytes(int64_t buffer, size_t *length);
bool freak_tls_bridge_append(int64_t buffer, const unsigned char *data, size_t length);
unsigned char *freak_tls_bridge_reserve(int64_t buffer, size_t count);
void freak_tls_bridge_commit(int64_t buffer, size_t count);
void freak_tls_bridge_random(unsigned char *out, size_t length);

int64_t freak_tls_client_config_new(int64_t alpn, int64_t verify_mode, int64_t ca_pem);
int64_t freak_tls_server_config_new(int64_t cert_pem, int64_t key_pem, int64_t alpn);
void    freak_tls_config_release(int64_t config);
int64_t freak_tls_client_new(int64_t config, int64_t tcp, int64_t host);
int64_t freak_tls_server_new(int64_t config, int64_t tcp);
void    freak_tls_set_nonblocking(int64_t session, int64_t on);
int64_t freak_tls_handshake(int64_t session);
int64_t freak_tls_send(int64_t session, int64_t data, int64_t offset, int64_t count);
int64_t freak_tls_flush(int64_t session);
int64_t freak_tls_receive(int64_t session, int64_t out, int64_t max_bytes);
int64_t freak_tls_pending(int64_t session);
int64_t freak_tls_close_notify(int64_t session);
void    freak_tls_release(int64_t session);
int64_t freak_tls_status(int64_t session);
int64_t freak_tls_verified(int64_t session);
int64_t freak_tls_info(int64_t session, int64_t what, int64_t out);
int64_t freak_tls_last_error(int64_t out);
int64_t freak_tls_closed_cleanly(int64_t session);
int64_t freak_tls_live_sessions(void);

/* ------------------------------------------------------------------ */
/*  Closures                                                          */
/* ------------------------------------------------------------------ */

/* A closure is a function pointer + captured environment pointer.
   The emitter generates typed wrapper structs per closure signature,
   but the generic form is used for storage/passing. */
typedef struct {
    void* fn;    /* pointer to the generated static function */
    void* env;   /* pointer to the generated capture struct  */
} freak_closure;

/* ------------------------------------------------------------------ */
/*  Maybe<T> and Result<T,E> generator macros                         */
/* ------------------------------------------------------------------ */

/* Generate a maybe type for a given C type.
   Usage: FREAK_MAYBE_DECL(int64_t, int)
   Produces: typedef struct { bool has_value; int64_t value; } freak_maybe_int; */
#define FREAK_MAYBE_DECL(CType, Suffix) \
    typedef struct { \
        bool has_value; \
        CType value; \
    } freak_maybe_##Suffix

/* Generate a result type for given ok/err C types.
   Usage: FREAK_RESULT_DECL(int64_t, freak_word, int_word)
   Produces: typedef struct { bool is_ok; union { int64_t ok_val; freak_word err_val; } data; } freak_result_int_word; */
#define FREAK_RESULT_DECL(OkType, ErrType, Suffix) \
    typedef struct { \
        bool is_ok; \
        union { OkType ok_val; ErrType err_val; } data; \
    } freak_result_##Suffix

/* Pre-generated common maybe types */
FREAK_MAYBE_DECL(int64_t,    int);
FREAK_MAYBE_DECL(double,     num);
FREAK_MAYBE_DECL(freak_word, word);
FREAK_MAYBE_DECL(bool,       bool);

/* Pre-generated common result types (error is always freak_word) */
FREAK_RESULT_DECL(int64_t,    freak_word, int_word);
FREAK_RESULT_DECL(double,     freak_word, num_word);
FREAK_RESULT_DECL(freak_word, freak_word, word_word);
FREAK_RESULT_DECL(bool,       freak_word, bool_word);

/* Bootstrap checked source loading: empty regular files are ok(""). Errors
   return err without printing or exiting. This additive helper leaves the
   legacy freak_fs_read word/panic ABI unchanged. */
freak_result_word_word freak_fs_read_checked(freak_word path);

/* V3.5 checked filesystem result tickets. Ordinary I/O failures are owned
   results without stdout/stderr noise. Text reads require NUL-free UTF-8;
   binary reads/writes use ByteBuffer. Getter words/buffers are independent
   owners; release invalidates every alias of the result ticket. Stat and
   directory inventory do not follow the final symlink/reparse point. Strict
   public reads have a 64 MiB limit; read_source_ticket preserves the separate
   compiler-source helper contract. Writes fsync a sibling before publication,
   preserve existing POSIX permission bits, and synchronize parent directories
   on POSIX. A synchronization error can follow visible publication and is
   reported distinctly. rename_new_checked never replaces a destination; an
   unsupported atomic no-replace primitive fails explicitly. */
int64_t freak_fs_read_ticket(freak_word path);
int64_t freak_fs_read_bytes_ticket(freak_word path);
int64_t freak_fs_read_source_ticket(freak_word path);
int64_t freak_fs_write_checked(freak_word path, freak_word contents);
int64_t freak_fs_write_bytes_checked(freak_word path, int64_t contents);
int64_t freak_fs_append_checked(freak_word path, freak_word contents);
int64_t freak_fs_rename_checked(freak_word source, freak_word destination);
int64_t freak_fs_rename_new_checked(freak_word source, freak_word destination);
int64_t freak_fs_mkdir_checked(freak_word path);
int64_t freak_fs_remove_checked(freak_word path);
int64_t freak_fs_rmdir_checked(freak_word path);
int64_t freak_fs_exclusive_create(freak_word path, freak_word contents);
int64_t freak_fs_temp_dir(freak_word parent, freak_word prefix);
int64_t freak_fs_canonical_path(freak_word path);
int64_t freak_fs_stat_checked(freak_word path);
int64_t freak_fs_list_dir_checked(freak_word path);
bool freak_fs_result_ok(int64_t ticket);
freak_word freak_fs_result_word(int64_t ticket);
freak_word freak_fs_result_error(int64_t ticket);
int64_t freak_fs_result_bytes(int64_t ticket);
int64_t freak_fs_result_kind(int64_t ticket);
int64_t freak_fs_result_size(int64_t ticket);
int64_t freak_fs_result_mode(int64_t ticket);
int64_t freak_fs_result_modified_ms(int64_t ticket);
int64_t freak_fs_result_changed_ms(int64_t ticket);
int64_t freak_fs_result_executable(int64_t ticket);
int64_t freak_fs_result_count(int64_t ticket);
freak_word freak_fs_result_entry(int64_t ticket, int64_t index);
void freak_fs_result_release(int64_t ticket);
int64_t freak_fs_result_live(void);
int64_t freak_fs_watch_ticket(freak_word path, bool recursive);
int64_t freak_fs_watch_poll(int64_t ticket);
int64_t freak_fs_watch_kind(int64_t ticket, int64_t index);
freak_word freak_fs_sha256_bytes(int64_t buffer);

int64_t freak_llvm_fs_read_ticket(int64_t path);
int64_t freak_llvm_fs_read_bytes_ticket(int64_t path);
int64_t freak_llvm_fs_read_source_ticket(int64_t path);
int64_t freak_llvm_fs_write_checked(int64_t path, int64_t contents);
int64_t freak_llvm_fs_write_bytes_checked(int64_t path, int64_t contents);
int64_t freak_llvm_fs_append_checked(int64_t path, int64_t contents);
int64_t freak_llvm_fs_rename_checked(int64_t source, int64_t destination);
int64_t freak_llvm_fs_rename_new_checked(int64_t source, int64_t destination);
int64_t freak_llvm_fs_mkdir_checked(int64_t path);
int64_t freak_llvm_fs_remove_checked(int64_t path);
int64_t freak_llvm_fs_rmdir_checked(int64_t path);
int64_t freak_llvm_fs_exclusive_create(int64_t path, int64_t contents);
int64_t freak_llvm_fs_temp_dir(int64_t parent, int64_t prefix);
int64_t freak_llvm_fs_canonical_path(int64_t path);
int64_t freak_llvm_fs_stat_checked(int64_t path);
int64_t freak_llvm_fs_list_dir_checked(int64_t path);
int64_t freak_llvm_fs_result_ok(int64_t ticket);
int64_t freak_llvm_fs_result_word(int64_t ticket);
int64_t freak_llvm_fs_result_error(int64_t ticket);
int64_t freak_llvm_fs_result_bytes(int64_t ticket);
int64_t freak_llvm_fs_result_kind(int64_t ticket);
int64_t freak_llvm_fs_result_size(int64_t ticket);
int64_t freak_llvm_fs_result_modified_ms(int64_t ticket);
int64_t freak_llvm_fs_result_changed_ms(int64_t ticket);
int64_t freak_llvm_fs_result_executable(int64_t ticket);
int64_t freak_llvm_fs_result_mode(int64_t ticket);
int64_t freak_llvm_fs_result_count(int64_t ticket);
int64_t freak_llvm_fs_result_entry(int64_t ticket, int64_t index);
void freak_llvm_fs_result_release(int64_t ticket);
int64_t freak_llvm_fs_watch_ticket(int64_t path, int64_t recursive);
int64_t freak_llvm_fs_watch_poll(int64_t ticket);
int64_t freak_llvm_fs_watch_kind(int64_t ticket, int64_t index);
int64_t freak_llvm_fs_sha256_bytes(int64_t buffer);

/* ------------------------------------------------------------------ */
/*  String methods                                                    */
/* ------------------------------------------------------------------ */

/* Length in characters (codepoints). */
int64_t freak_word_length(freak_word w);
#if (defined(__GNUC__) || defined(__clang__)) && !defined(FREAK_RUNTIME_IMPL)
static inline int64_t freak_word_length_inline(freak_word w) { return (int64_t)w.char_count; }
#define freak_word_length(w) freak_word_length_inline((w))
#endif

/* Case conversion — allocates new word. */
freak_word freak_word_to_upper(freak_word w);
freak_word freak_word_to_lower(freak_word w);

/* Substring tests. */
bool freak_word_contains(freak_word haystack, freak_word needle);
bool freak_word_starts_with(freak_word w, freak_word prefix);
bool freak_word_ends_with(freak_word w, freak_word suffix);
#if (defined(__GNUC__) || defined(__clang__)) && !defined(FREAK_RUNTIME_IMPL)
static inline bool freak_word_starts_with_inline(freak_word w, freak_word prefix) {
    if (prefix.length > w.length) return false;
    return prefix.length == 0 || __builtin_memcmp(w.data, prefix.data, prefix.length) == 0;
}
static inline bool freak_word_ends_with_inline(freak_word w, freak_word suffix) {
    if (suffix.length > w.length) return false;
    return suffix.length == 0 || __builtin_memcmp(w.data + w.length - suffix.length, suffix.data, suffix.length) == 0;
}
#define freak_word_starts_with(w, p) freak_word_starts_with_inline((w), (p))
#define freak_word_ends_with(w, s) freak_word_ends_with_inline((w), (s))
#endif

/* Trim whitespace from both ends — allocates. */
freak_word freak_word_trim(freak_word w);

/* Replace all occurrences of old with new — allocates. */
freak_word freak_word_replace(freak_word w, freak_word old_s, freak_word new_s);

/* Get character at index (0-based) as a single-char word. */
freak_word freak_word_char_at(freak_word w, int64_t index);
#if (defined(__GNUC__) || defined(__clang__)) && !defined(FREAK_RUNTIME_IMPL)
extern const char freak_word_byte_words[256][2];
static inline freak_word freak_word_char_at_inline(freak_word w, int64_t index) {
    if (index < 0 || (uint64_t)index >= w.length) return freak_word_lit_sized("", 0);
    return freak_word_lit_sized(freak_word_byte_words[(unsigned char)w.data[index]], 1);
}
#define freak_word_char_at(w, i) freak_word_char_at_inline((w), (i))
#endif
/* Bracket indexing is checked and returns an independent sized byte-word. */
freak_word freak_word_index_checked(freak_word w, int64_t index);
int64_t freak_llvm_word_index_checked(int64_t word, int64_t index);
int64_t freak_num_to_int_checked(double value);
int64_t freak_ferror(int64_t file);
/* Native image location, independent of argv[0] and the current directory.
   Returns an empty word if the host cannot provide a location. */
freak_word freak_process_executable_path(void);
bool freak_process_platform_is_windows(void);
bool freak_process_stdout_is_terminal(void);
int64_t freak_llvm_process_stdout_is_terminal(void);
freak_word freak_process_platform_name(void);
int64_t freak_llvm_process_platform_name(void);
int64_t freak_llvm_process_executable_path(void);

/* Stable, allocation-free FNV-1a checksum for persisted compiler data. */
int64_t freak_word_checksum(freak_word w);
/* text.byte_at(i): the byte at byte index i (0-255), or -1 outside the word. */
int64_t freak_word_byte_at(freak_word w, int64_t index);
#if (defined(__GNUC__) || defined(__clang__)) && !defined(FREAK_RUNTIME_IMPL)
static inline int64_t freak_word_byte_at_inline(freak_word w, int64_t index) {
    if (!w.data || index < 0 || (uint64_t)index >= w.length) return -1;
    return (int64_t)(unsigned char)w.data[index];
}
#define freak_word_byte_at(w, i) freak_word_byte_at_inline((w), (i))
#endif
/* ch.code(): the Unicode scalar value of the first character, or -1 when the
   word is empty or does not start with valid UTF-8. chr(code) is its inverse. */
int64_t freak_word_code(freak_word w);
/* n.to_fixed(digits): n with exactly `digits` decimals (0-20), rounded. */
freak_word freak_num_to_fixed(double n, int64_t digits);
int64_t freak_llvm_num_to_fixed(int64_t bits, int64_t digits);
int64_t freak_word_byte_length(freak_word w);

/* Linear-time wire-format helpers used by compiler snapshots. Each returned
   word is produced with at most one allocation. */
freak_word freak_word_snapshot_escape(freak_word w);
freak_word freak_word_snapshot_unescape(freak_word w);
int64_t freak_word_snapshot_line_count(freak_word w);
/* Owned word-array handle, or -1 on allocation/handle exhaustion. Empty input
   has no records; LF separates records, preserving blank/trailing lines and CR.
   Source is borrowed. C snapshot arrays carry an element-ownership marker:
   both ordinary and owned release free their elements exactly once, ordinary
   push/set clone borrowed inputs, and owned push/set transfer inputs. This also
   supports the Python bootstrap's ordinary array_release lowering. LLVM uses
   its existing owned-array release lowering. */
int64_t freak_word_snapshot_lines(freak_word w);
int64_t freak_llvm_word_snapshot_lines(int64_t source);
/* Internal bridge: known-length adoption; failure leaves ownership unchanged.
   A fresh pointer remains caller-owned; conflicting duplicate metadata returns
   zero without releasing/changing an already registered owner. */
int64_t freak_llvm_word_try_adopt_sized(int64_t pointer, size_t length);
freak_word freak_word_snapshot_line(freak_word w, int64_t wanted);
int64_t freak_word_snapshot_field_count(freak_word w);
freak_word freak_word_snapshot_field_raw(freak_word w, int64_t wanted);

/* Get a substring from start (inclusive) with given length. */
freak_word freak_word_substring(freak_word w, int64_t start, int64_t len);

/* Conversions from word to number. */
int64_t freak_word_to_int(freak_word w);
int64_t freak_word_compare(freak_word a, freak_word b);
int64_t freak_llvm_word_compare(int64_t left,int64_t right);
double  freak_word_to_num(freak_word w);
double  freak_parse_num(freak_word w);
freak_word freak_format_num(double n);

/* Checked word parsing. Strict full-input conversions with a sticky status
   channel mirroring the ByteBuffer status/clear_status contract: a failure
   keeps the first code until parse_clear_status runs; success leaves the
   channel unchanged. Legacy to_int/to_num/parse_num stay lenient. Empty
   input, sign-only text, invalid digits, junk suffixes (including
   whitespace), malformed exponents, and out-of-range magnitudes fail.
   parse_int accepts optional sign plus decimal digits; parse_num accepts
   optional sign, digits with an optional fraction, and an optional decimal
   exponent. Success leaves the status channel unchanged, so it reads
   FREAK_PARSE_STATUS_OK (0) only when no earlier failure is still pending. */
#define FREAK_PARSE_STATUS_OK 0
#define FREAK_PARSE_STATUS_INVALID 1
#define FREAK_PARSE_STATUS_OUT_OF_RANGE 2
int64_t freak_parse_status(void);
void freak_parse_clear_status(void);
int64_t freak_word_parse_int(freak_word w);
double freak_word_parse_num(freak_word w);
int64_t freak_llvm_word_parse_int(int64_t source);
int64_t freak_llvm_word_parse_num(int64_t source);

/* ------------------------------------------------------------------ */
/*  std::process                                                      */
/* ------------------------------------------------------------------ */

typedef struct {
    freak_word out;
    freak_word err;
    int64_t exit_code;
    bool success;
} freak_process_output;

typedef struct {
    uint64_t pid;
} freak_process_handle;

/* run/spawn/process metadata */
freak_process_output freak_process_run(freak_word cmd, void* args /* TODO: list<word> */);
freak_process_handle freak_process_spawn(freak_word cmd, void* args /* TODO: list<word> */);
uint64_t freak_process_pid(void);
void freak_process_exit(int64_t code);
freak_word freak_process_input(void);
/* Environment reads snapshot process-global storage. A present nonempty value
   is independently runtime-owned in both the direct and Maybe forms. */
freak_maybe_word freak_process_env_var(freak_word name);
void freak_process_set_env(freak_word name, freak_word val);
freak_word freak_process_env(freak_word name);
void* freak_process_args(void); /* TODO: list<word> */
int64_t freak_process_args_count(void);
freak_word freak_process_arg(int64_t index);

/* LLVM universal-ABI bridges for the scalar V3 system surface. */
int64_t freak_llvm_time_now_ms(void);
int64_t freak_llvm_time_monotonic_ns(void);
int64_t freak_llvm_process_pid(void);
int64_t freak_llvm_process_env(int64_t name);
void freak_llvm_process_set_env(int64_t name, int64_t value);

/* Simple command execution */
int64_t freak_process_exec(freak_word cmd);
freak_word freak_process_exec_capture(freak_word cmd);

/* process handle methods */
int64_t freak_process_wait(freak_process_handle p);
bool freak_process_kill(freak_process_handle p);

/* V3.5 shell-free command tickets. Configure once, then spawn/wait or run.
   timeout_ms == 0 disables the deadline. Capture limits count raw bytes per
   stream. wait drains one command; poll performs one bounded nonblocking
   service tick. A scheduler must poll every live command so their pipes and
   absolute spawn-time deadlines progress. Poll/status report RUNNING until
   captures are drained and the direct child reaped. Inherited variants preserve
   the caller's standard handles. Release cancels and reaps a running tree.
   All getters borrow the ticket; word/ByteBuffer getters return fresh owners.
   Tickets are generation checked and cannot be substituted for other handles.
   APIs are sequential; concurrent mutation of one ticket is unsupported. */
enum {
    FREAK_COMMAND_READY = 0, FREAK_COMMAND_RUNNING = 1,
    FREAK_COMMAND_EXITED = 2, FREAK_COMMAND_SPAWN_FAILED = 3,
    FREAK_COMMAND_SIGNALED = 4, FREAK_COMMAND_TIMED_OUT = 5,
    FREAK_COMMAND_OUTPUT_LIMIT = 6, FREAK_COMMAND_CANCELLED = 7,
    FREAK_COMMAND_IO_ERROR = 8
};
int64_t freak_process_command_new(freak_word executable);
void freak_process_command_arg(int64_t ticket, freak_word argument);
void freak_process_command_cwd(int64_t ticket, freak_word directory);
void freak_process_command_env(int64_t ticket, freak_word name, freak_word value);
void freak_process_command_unset_env(int64_t ticket, freak_word name);
int64_t freak_process_command_spawn(int64_t ticket, int64_t timeout_ms,
                                    int64_t stdout_limit, int64_t stderr_limit);
int64_t freak_process_command_run(int64_t ticket, int64_t timeout_ms,
                                  int64_t stdout_limit, int64_t stderr_limit);
int64_t freak_process_command_spawn_inherit(int64_t ticket, int64_t timeout_ms);
int64_t freak_process_command_run_inherit(int64_t ticket, int64_t timeout_ms);
int64_t freak_process_command_wait(int64_t ticket);
int64_t freak_process_command_poll(int64_t ticket);
void freak_process_command_terminate(int64_t ticket);
int64_t freak_process_command_status(int64_t ticket);
int64_t freak_process_command_exit_code(int64_t ticket);
int64_t freak_process_command_signal(int64_t ticket);
freak_word freak_process_command_error(int64_t ticket);
freak_word freak_process_command_stdout(int64_t ticket);
freak_word freak_process_command_stderr(int64_t ticket);
int64_t freak_process_command_stdout_bytes(int64_t ticket);
int64_t freak_process_command_stderr_bytes(int64_t ticket);
void freak_process_command_release(int64_t ticket);
void freak_process_command_stdin_pipe(int64_t ticket);
int64_t freak_process_command_write(int64_t ticket, freak_word text);
int64_t freak_process_command_stdin_pending(int64_t ticket);
void freak_process_command_close_stdin(int64_t ticket);
int64_t freak_process_command_live(void);
int64_t freak_process_command_children(void);
int64_t freak_process_command_retained_bytes(void);

int64_t freak_llvm_process_command_new(int64_t executable);
void freak_llvm_process_command_arg(int64_t ticket, int64_t argument);
void freak_llvm_process_command_cwd(int64_t ticket, int64_t directory);
void freak_llvm_process_command_env(int64_t ticket, int64_t name, int64_t value);
void freak_llvm_process_command_unset_env(int64_t ticket, int64_t name);
int64_t freak_llvm_process_command_spawn(int64_t ticket, int64_t timeout_ms,
                                         int64_t stdout_limit, int64_t stderr_limit);
int64_t freak_llvm_process_command_run(int64_t ticket, int64_t timeout_ms,
                                       int64_t stdout_limit, int64_t stderr_limit);
int64_t freak_llvm_process_command_spawn_inherit(int64_t ticket, int64_t timeout_ms);
int64_t freak_llvm_process_command_run_inherit(int64_t ticket, int64_t timeout_ms);
int64_t freak_llvm_process_command_wait(int64_t ticket);
int64_t freak_llvm_process_command_poll(int64_t ticket);
void freak_llvm_process_command_terminate(int64_t ticket);
int64_t freak_llvm_process_command_status(int64_t ticket);
int64_t freak_llvm_process_command_exit_code(int64_t ticket);
int64_t freak_llvm_process_command_signal(int64_t ticket);
int64_t freak_llvm_process_command_error(int64_t ticket);
int64_t freak_llvm_process_command_stdout(int64_t ticket);
int64_t freak_llvm_process_command_stderr(int64_t ticket);
int64_t freak_llvm_process_command_stdout_bytes(int64_t ticket);
int64_t freak_llvm_process_command_stderr_bytes(int64_t ticket);
void freak_llvm_process_command_release(int64_t ticket);
void freak_llvm_process_command_stdin_pipe(int64_t ticket);
int64_t freak_llvm_process_command_write(int64_t ticket, int64_t text);
int64_t freak_llvm_process_command_stdin_pending(int64_t ticket);
void freak_llvm_process_command_close_stdin(int64_t ticket);

/* ------------------------------------------------------------------ */
/*  std::thread                                                       */
/* ------------------------------------------------------------------ */

typedef struct {
    uint64_t id;
    bool finished;
} freak_thread_handle;

/* raw thread primitives */
freak_thread_handle freak_thread_spawn(freak_closure f);
uint64_t freak_thread_current_id(void);
void freak_thread_yield_now(void);
uint64_t freak_thread_available_parallelism(void);

/* thread handle methods */
bool freak_thread_join(freak_thread_handle h);
uint64_t freak_thread_id(freak_thread_handle h);
bool freak_thread_is_finished(freak_thread_handle h);

/* simple atomics */
typedef struct { volatile int64_t value; } freak_atomic_int;
typedef struct { volatile bool value; } freak_atomic_bool;

int64_t freak_atomic_int_load(freak_atomic_int* a);
void freak_atomic_int_store(freak_atomic_int* a, int64_t v);
int64_t freak_atomic_int_fetch_add(freak_atomic_int* a, int64_t n);
bool freak_atomic_int_compare_swap(freak_atomic_int* a, int64_t old_v, int64_t new_v);

bool freak_atomic_bool_load(freak_atomic_bool* a);
void freak_atomic_bool_store(freak_atomic_bool* a, bool v);
bool freak_atomic_bool_flip(freak_atomic_bool* a);

/* ------------------------------------------------------------------ */
/*  std::bytes                                                        */
/* ------------------------------------------------------------------ */

typedef struct {
    uint8_t* data;
    size_t length;
    size_t capacity;
    size_t cursor;
} freak_byte_buffer;

freak_byte_buffer freak_bytes_new(void);
freak_byte_buffer freak_bytes_from(void* data /* TODO: list<tiny> */);

void freak_bytes_write_byte(freak_byte_buffer* b, uint8_t v);
void freak_bytes_write_int(freak_byte_buffer* b, int64_t v);
void freak_bytes_write_int_be(freak_byte_buffer* b, int64_t v);
void freak_bytes_write_word(freak_byte_buffer* b, freak_word s);
void freak_bytes_write_bytes(freak_byte_buffer* b, const uint8_t* data, size_t n);

freak_maybe_int freak_bytes_read_byte(freak_byte_buffer* b);
freak_maybe_int freak_bytes_read_int(freak_byte_buffer* b);
freak_maybe_word freak_bytes_read_word(freak_byte_buffer* b, uint64_t len);

void freak_bytes_seek(freak_byte_buffer* b, uint64_t pos);
uint64_t freak_bytes_position(const freak_byte_buffer* b);
uint64_t freak_bytes_length(const freak_byte_buffer* b);

void* freak_bytes_to_list(const freak_byte_buffer* b); /* TODO: list<tiny> */
freak_result_word_word freak_bytes_to_word(const freak_byte_buffer* b);

/* ------------------------------------------------------------------ */
/*  Dynamic arrays (replaces pipe-delimited string "arrays")          */
/* ------------------------------------------------------------------ */

/* Creates a new dynamic array, returns a handle (int64_t). */
int64_t freak_array_new(void);

/* Push a word onto the array. Ordinary push borrows, except snapshot-created
   arrays clone the input. Owned push always transfers ownership. */
void freak_array_push(int64_t handle, freak_word item);
void freak_array_push_owned(int64_t handle, freak_word item);

/*
 * Shared handle-domain ABI bit layout (authoritative definition used by both
 * freak_runtime.c and inline array fast paths below):
 * - Top 4 bits select the handle domain (0x0 = dynamic array).
 * - Bits 32..59 hold the 28-bit generation counter (FREAK_HANDLE_GENERATION_MAX).
 * - Low 32 bits hold the table slot index.
 * Change these only together with handle encoding/decoding in freak_runtime.c.
 */
#define FREAK_HANDLE_DOMAIN_MASK UINT64_C(0xf000000000000000)
#define FREAK_HANDLE_GENERATION_MAX UINT32_C(0x0fffffff)
#define FREAK_ARRAY_HANDLE_DOMAIN UINT64_C(0x0000000000000000)

typedef struct {
    freak_word* data;
    int64_t length;
    int64_t capacity;
    int64_t next_free;
    uint32_t generation;
    bool in_use;
    bool owns_elements; /* snapshot_lines arrays also own through ordinary C APIs */
    /* Parsed values of elements read through freak_array_get_int, filled on
       first read. FREAK_ARRAY_INT_UNKNOWN marks a slot not parsed yet; every
       element write must reset its slot. NULL until the first integer read. */
    int64_t* ints;
    int64_t ints_capacity;
} freak_dyn_array;

/* INT64_MIN + 1 is a legal value; an element holding it is simply parsed on
   every read. INT64_MIN stays free of special meaning (strtoll saturates to it). */
#define FREAK_ARRAY_INT_UNKNOWN (INT64_MIN + 1)

extern freak_dyn_array* freak_arrays;
extern int64_t freak_array_count;

/* Get item at index (0-based). Returns empty word if out of bounds. */
freak_word freak_array_get(int64_t handle, int64_t index);

/* Get current length of the array. */
int64_t freak_array_len(int64_t handle);

/* freak_word_to_int(freak_array_get(handle, index)) without parsing the
   element's digits on every read. */
int64_t freak_array_get_int(int64_t handle, int64_t index);

#if (defined(__GNUC__) || defined(__clang__)) && !defined(FREAK_RUNTIME_IMPL)
static inline int64_t freak_array_get_int_inline(int64_t handle, int64_t index) {
    uint64_t raw = (uint64_t)handle;
    if ((raw & FREAK_HANDLE_DOMAIN_MASK) == FREAK_ARRAY_HANDLE_DOMAIN) {
        uint32_t slot = (uint32_t)(raw & UINT64_C(0xffffffff));
        if ((int64_t)slot < freak_array_count) {
            freak_dyn_array* a = &freak_arrays[slot];
            if (a->in_use && a->generation == (uint32_t)(raw >> 32) &&
                (uint64_t)index < (uint64_t)a->length && index < a->ints_capacity) {
                int64_t value = a->ints[index];
                if (value != FREAK_ARRAY_INT_UNKNOWN) return value;
            }
        }
    }
    return (freak_array_get_int)(handle, index);
}
static inline freak_word freak_array_get_inline(int64_t handle, int64_t index) {
    if (handle >= 0) {
        uint64_t raw = (uint64_t)handle;
        if ((raw & FREAK_HANDLE_DOMAIN_MASK) == FREAK_ARRAY_HANDLE_DOMAIN) {
            uint32_t slot = (uint32_t)(raw & UINT64_C(0xffffffff));
            uint32_t generation = (uint32_t)(raw >> 32) & FREAK_HANDLE_GENERATION_MAX;
            if ((int64_t)slot < freak_array_count) {
                freak_dyn_array* a = &freak_arrays[slot];
                if (a->in_use && a->generation == generation && (uint64_t)index < (uint64_t)a->length) {
                    return a->data[index];
                }
            }
        }
    }
    freak_word empty = { "", 0, 0, false, false };
    return empty;
}
static inline int64_t freak_array_len_inline(int64_t handle) {
    if (handle >= 0) {
        uint64_t raw = (uint64_t)handle;
        if ((raw & FREAK_HANDLE_DOMAIN_MASK) == FREAK_ARRAY_HANDLE_DOMAIN) {
            uint32_t slot = (uint32_t)(raw & UINT64_C(0xffffffff));
            uint32_t generation = (uint32_t)(raw >> 32) & FREAK_HANDLE_GENERATION_MAX;
            if ((int64_t)slot < freak_array_count) {
                freak_dyn_array* a = &freak_arrays[slot];
                if (a->in_use && a->generation == generation) {
                    return a->length;
                }
            }
        }
    }
    return 0;
}
#define freak_array_get(h, idx) freak_array_get_inline((h), (idx))
#define freak_array_get_int(h, idx) freak_array_get_int_inline((h), (idx))
#define freak_array_len(h) freak_array_len_inline((h))
#endif

/* Set item at index. Panics if out of bounds. Ordinary set borrows, except
   snapshot-created arrays clone the input and release the replaced element.
   Owned set always transfers ownership and releases the replaced element. */
void freak_array_set(int64_t handle, int64_t index, freak_word item);
void freak_array_set_owned(int64_t handle, int64_t index, freak_word item);

/* Release an array slot so a later array_new call can reuse it with a new
   generation-tagged handle. Stale handles remain invalid. Ordinary release
   frees elements only for snapshot-created arrays; owned release always does. */
void freak_array_release(int64_t handle);
void freak_array_release_owned(int64_t handle);

/* Join every word in an array with one allocation and release the handle. */
freak_word freak_word_join(int64_t handle);
freak_word freak_word_join_owned(int64_t handle);

/* ------------------------------------------------------------------ */
/*  TCP Socket primitives                                             */
/* ------------------------------------------------------------------ */

int64_t freak_tcp_connect(freak_word host, int64_t port);
int64_t freak_tcp_send(int64_t fd, freak_word data);
freak_word freak_tcp_recv(int64_t fd, int64_t max_bytes);
freak_word freak_tcp_recv_all(int64_t fd, int64_t max_bytes);
void freak_tcp_close(int64_t fd);

/* ------------------------------------------------------------------ */
/*  UI Runtime Subsystem (std::ui)                                    */
/*  Implemented in freakc/runtime/ui/win32_backend.c (Windows)        */
/* ------------------------------------------------------------------ */

/* Legacy LLVM backend aliases — only declare when not already defined as macros */
#ifndef freak_llvm_ui_create_native
int64_t freak_llvm_ui_create_native(int64_t title_word, int64_t width, int64_t height);
int64_t freak_llvm_ui_poll_events(int64_t handle);
void freak_llvm_ui_begin_frame(int64_t handle);
void freak_llvm_ui_end_frame(int64_t handle);
void freak_llvm_ui_clear(int64_t handle, int64_t r, int64_t g, int64_t b, int64_t a);
void freak_llvm_ui_fill_rect(int64_t handle, int64_t x, int64_t y, int64_t w, int64_t h, int64_t r, int64_t g, int64_t b, int64_t a);
#endif

/* Phase MA: Window lifecycle (accept freak_word for string params) */
int64_t freak_ui_create_window_word(freak_word title, int64_t width, int64_t height, int64_t resizable);
void    freak_ui_show_window(int64_t handle);
void    freak_ui_set_title_word(int64_t handle, freak_word title);
int64_t freak_ui_window_should_close(int64_t handle);
void    freak_ui_destroy_window(int64_t handle);

/* Phase MA: Event loop */
int64_t freak_ui_poll_events(int64_t handle);
int64_t freak_ui_event_kind(int64_t index);
int64_t freak_ui_event_key(int64_t index);
int64_t freak_ui_event_pressed(int64_t index);
int64_t freak_ui_event_repeat(int64_t index);
int64_t freak_ui_event_character(int64_t index);
int64_t freak_ui_event_mouse_x(int64_t index);
int64_t freak_ui_event_mouse_y(int64_t index);
int64_t freak_ui_event_button(int64_t index);
int64_t freak_ui_event_scroll_dy(int64_t index);
int64_t freak_ui_event_width(int64_t index);
int64_t freak_ui_event_height(int64_t index);
int64_t freak_ui_event_gained(int64_t index);

/* Phase MA: Frame control */
void freak_ui_begin_frame(int64_t handle);
void freak_ui_end_frame(int64_t handle);
void freak_ui_set_clip(int64_t handle, int64_t x, int64_t y, int64_t width, int64_t height);
void freak_ui_reset_clip(int64_t handle);
void freak_llvm_ui_set_clip(int64_t handle, int64_t x, int64_t y, int64_t width, int64_t height);
void freak_llvm_ui_reset_clip(int64_t handle);

/* Phase MA: Drawing */
void freak_ui_clear(int64_t handle, int64_t r, int64_t g, int64_t b, int64_t a);
void freak_ui_fill_rect(int64_t handle, int64_t x, int64_t y, int64_t w, int64_t h,
                        int64_t r, int64_t g, int64_t b, int64_t a);
void freak_ui_stroke_rect(int64_t handle, int64_t x, int64_t y, int64_t w, int64_t h,
                          int64_t r, int64_t g, int64_t b, int64_t a, int64_t thickness);
void freak_ui_fill_circle(int64_t handle, int64_t cx, int64_t cy, int64_t radius,
                          int64_t r, int64_t g, int64_t b, int64_t a);
void freak_ui_draw_line(int64_t handle, int64_t x1, int64_t y1, int64_t x2, int64_t y2,
                        int64_t r, int64_t g, int64_t b, int64_t a, int64_t thickness);
int64_t freak_ui_draw_text_word(int64_t handle, freak_word text, int64_t x, int64_t y,
                                int64_t r, int64_t g, int64_t b, int64_t font_size,
                                int64_t bold, int64_t italic);
int64_t freak_ui_get_width(int64_t handle);
int64_t freak_ui_get_height(int64_t handle);
int64_t freak_ui_measure_text_word(freak_word text, int64_t font_size, int64_t bold, int64_t italic);
/* ui::draw_pixels(window, x, y, width, height, pixels: ByteBuffer) */
void freak_ui_draw_pixels_buffer(int64_t handle, int64_t x, int64_t y, int64_t width, int64_t height,
                                 int64_t pixels);
void freak_llvm_ui_draw_pixels(int64_t handle, int64_t x, int64_t y, int64_t width, int64_t height,
                               int64_t pixels);
/* ui::move_pixels(window, x, y, width, height, dx, dy) */
void freak_ui_move_pixels(int64_t handle, int64_t x, int64_t y, int64_t width, int64_t height,
                          int64_t dx, int64_t dy);
void freak_llvm_ui_move_pixels(int64_t handle, int64_t x, int64_t y, int64_t width, int64_t height,
                               int64_t dx, int64_t dy);
/* Borrow a ByteBuffer's bytes (valid until the buffer is next written or
   released). Exits like every other ByteBuffer call on a stale handle. */
const uint8_t* freak_byte_buffer_view(int64_t handle, int64_t* length);

/* Strict document-scoped JSON. Node views borrow their document owner. */
int64_t freak_json_document_new(void);
int64_t freak_json_document_parse(freak_word source);
int64_t freak_json_document_parse_bytes(int64_t source);
int64_t freak_json_document_ok(int64_t doc);
freak_word freak_json_document_error(int64_t doc);
int64_t freak_json_document_error_position(int64_t doc);
int64_t freak_json_document_root(int64_t doc);
int64_t freak_json_document_set_root(int64_t doc, int64_t node);
void freak_json_document_release(int64_t doc);
int64_t freak_json_document_kind(int64_t doc, int64_t node);
int64_t freak_json_document_count(int64_t doc, int64_t node);
int64_t freak_json_document_array_get(int64_t doc, int64_t node, int64_t index);
int64_t freak_json_document_object_get(int64_t doc, int64_t node, freak_word key);
int64_t freak_json_document_object_get_bytes(int64_t doc, int64_t node, int64_t key);
int64_t freak_json_document_object_key_bytes(int64_t doc, int64_t node, int64_t index);
int64_t freak_json_document_bool_value(int64_t doc, int64_t node);
freak_word freak_json_document_number_text(int64_t doc, int64_t node);
freak_word freak_json_document_string_word(int64_t doc, int64_t node);
int64_t freak_json_document_string_bytes(int64_t doc, int64_t node);
int64_t freak_json_document_make_null(int64_t doc);
int64_t freak_json_document_make_bool(int64_t doc, int64_t value);
int64_t freak_json_document_make_number(int64_t doc, freak_word value);
int64_t freak_json_document_make_string(int64_t doc, freak_word value);
int64_t freak_json_document_make_string_bytes(int64_t doc, int64_t value);
int64_t freak_json_document_make_array(int64_t doc);
int64_t freak_json_document_make_object(int64_t doc);
int64_t freak_json_document_array_append(int64_t doc, int64_t array, int64_t child);
int64_t freak_json_document_object_insert(int64_t doc, int64_t object, freak_word key, int64_t child);
int64_t freak_json_document_object_insert_bytes(int64_t doc, int64_t object, int64_t key, int64_t child);
freak_word freak_json_document_serialize_word(int64_t doc);
int64_t freak_json_document_serialize_bytes(int64_t doc);

/* Directory anchors and owned staging results; scalar LLVM adapters share owners. */
int64_t freak_fs_open_dir_ticket(freak_word);
int64_t freak_fs_read_bytes_limit_ticket(freak_word,int64_t);
int64_t freak_fs_read_relative_ticket(int64_t,freak_word);
int64_t freak_fs_read_source_relative_ticket(int64_t,freak_word);
int64_t freak_fs_read_relative_bytes_ticket(int64_t,freak_word);
int64_t freak_fs_read_relative_bytes_limit_ticket(int64_t,freak_word,int64_t);
int64_t freak_fs_write_relative_bytes_checked(int64_t,freak_word,int64_t);
int64_t freak_fs_set_mode_relative_checked(int64_t,freak_word,int64_t);
int64_t freak_fs_rename_relative_new_checked(int64_t,freak_word,int64_t,freak_word);
int64_t freak_fs_rename_relative_new_from_workspace_checked(int64_t,freak_word,int64_t,freak_word);
int64_t freak_fs_rename_relative_new_into_workspace_checked(int64_t,freak_word,int64_t,freak_word);
int64_t freak_fs_remove_temp_dir_checked(int64_t);
int64_t freak_fs_publish_temp_dir_checked(int64_t,int64_t,freak_word);
bool freak_fs_result_completed(int64_t);
int64_t freak_fs_lock_dir_ticket(int64_t,freak_word);
int64_t freak_fs_private_dir_checked(int64_t);
int64_t freak_fs_lock_dir_new_ticket(int64_t,freak_word);
int64_t freak_fs_abort_new_lock_checked(int64_t);
int64_t freak_fs_temp_dir_ticket(int64_t,freak_word);
int64_t freak_fs_remove_relative_file_checked(int64_t,freak_word);
int64_t freak_fs_mkdir_relative_checked(int64_t,freak_word);
int64_t freak_fs_open_relative_dir_ticket(int64_t,freak_word);
int64_t freak_fs_list_dir_ticket(int64_t);
bool freak_fs_result_missing(int64_t);
int64_t freak_fs_directory_path_ticket(int64_t);
int64_t freak_fs_directory_identity_ticket(int64_t);
int64_t freak_llvm_fs_open_dir_ticket(int64_t);
int64_t freak_llvm_fs_read_bytes_limit_ticket(int64_t,int64_t);
int64_t freak_llvm_fs_read_relative_ticket(int64_t,int64_t);
int64_t freak_llvm_fs_read_source_relative_ticket(int64_t,int64_t);
int64_t freak_llvm_fs_read_relative_bytes_ticket(int64_t,int64_t);
int64_t freak_llvm_fs_read_relative_bytes_limit_ticket(int64_t,int64_t,int64_t);
int64_t freak_llvm_fs_write_relative_bytes_checked(int64_t,int64_t,int64_t);
int64_t freak_llvm_fs_set_mode_relative_checked(int64_t,int64_t,int64_t);
int64_t freak_llvm_fs_rename_relative_new_checked(int64_t,int64_t,int64_t,int64_t);
int64_t freak_llvm_fs_rename_relative_new_from_workspace_checked(int64_t,int64_t,int64_t,int64_t);
int64_t freak_llvm_fs_rename_relative_new_into_workspace_checked(int64_t,int64_t,int64_t,int64_t);
int64_t freak_llvm_fs_remove_temp_dir_checked(int64_t);
int64_t freak_llvm_fs_publish_temp_dir_checked(int64_t,int64_t,int64_t);
int64_t freak_llvm_fs_result_completed(int64_t);
int64_t freak_llvm_fs_lock_dir_ticket(int64_t,int64_t);
int64_t freak_llvm_fs_private_dir_checked(int64_t);
int64_t freak_llvm_fs_lock_dir_new_ticket(int64_t,int64_t);
int64_t freak_llvm_fs_abort_new_lock_checked(int64_t);
int64_t freak_llvm_fs_temp_dir_ticket(int64_t,int64_t);
int64_t freak_llvm_fs_remove_relative_file_checked(int64_t,int64_t);
int64_t freak_llvm_fs_mkdir_relative_checked(int64_t,int64_t);
int64_t freak_llvm_fs_open_relative_dir_ticket(int64_t,int64_t);
int64_t freak_llvm_fs_list_dir_ticket(int64_t);
int64_t freak_llvm_fs_result_missing(int64_t);
int64_t freak_llvm_fs_directory_path_ticket(int64_t);
int64_t freak_llvm_fs_directory_identity_ticket(int64_t);

/* HTTP floor scalar ABI; getter words and ByteBuffers are independent owners. */
int64_t freak_http_server_open(int64_t port);
int64_t freak_llvm_http_server_open(int64_t port);
int64_t freak_http_server_bind(freak_word address, int64_t port, int64_t allow_non_loopback);
int64_t freak_llvm_http_server_bind(int64_t address, int64_t port, int64_t allow_non_loopback);
int64_t freak_http_server_status(int64_t server);
int64_t freak_llvm_http_server_status(int64_t server);
freak_word freak_http_server_error(int64_t server);
int64_t freak_llvm_http_server_error(int64_t server);
int64_t freak_http_server_local_port(int64_t server);
int64_t freak_llvm_http_server_local_port(int64_t server);
void freak_http_server_set_limits(int64_t server, int64_t line_bytes, int64_t header_bytes, int64_t header_count, int64_t body_bytes);
void freak_llvm_http_server_set_limits(int64_t server, int64_t line_bytes, int64_t header_bytes, int64_t header_count, int64_t body_bytes);
void freak_http_server_set_timeouts(int64_t server, int64_t header_ms, int64_t body_ms, int64_t idle_ms);
void freak_llvm_http_server_set_timeouts(int64_t server, int64_t header_ms, int64_t body_ms, int64_t idle_ms);
void freak_http_server_set_chunk_limits(int64_t server, int64_t chunk_metadata_bytes, int64_t trailer_bytes);
void freak_llvm_http_server_set_chunk_limits(int64_t server, int64_t chunk_metadata_bytes, int64_t trailer_bytes);
void freak_http_server_set_keep_alive(int64_t server, int64_t idle_ms, int64_t max_requests);
void freak_llvm_http_server_set_keep_alive(int64_t server, int64_t idle_ms, int64_t max_requests);
void freak_http_server_set_max_connections(int64_t server, int64_t count);
void freak_llvm_http_server_set_max_connections(int64_t server, int64_t count);
void freak_http_server_set_workers(int64_t server, int64_t count);
void freak_llvm_http_server_set_workers(int64_t server, int64_t count);
int64_t freak_http_server_worker_index(int64_t server);
int64_t freak_llvm_http_server_worker_index(int64_t server);
void freak_http_server_stop(int64_t server);
void freak_llvm_http_server_stop(int64_t server);
void freak_http_server_close(int64_t server);
void freak_llvm_http_server_close(int64_t server);
int64_t freak_http_server_next_request(int64_t server);
int64_t freak_llvm_http_server_next_request(int64_t server);
int64_t freak_http_server_request_status(int64_t request);
int64_t freak_http_server_request_gone(int64_t request);
int64_t freak_llvm_http_server_request_status(int64_t request);
freak_word freak_http_server_request_error(int64_t request);
int64_t freak_llvm_http_server_request_error(int64_t request);
freak_word freak_http_server_request_method(int64_t request);
int64_t freak_llvm_http_server_request_method(int64_t request);
freak_word freak_http_server_request_peer_ip(int64_t request);
int64_t freak_llvm_http_server_request_peer_ip(int64_t request);
int64_t freak_http_server_request_peer_port(int64_t request);
int64_t freak_llvm_http_server_request_peer_port(int64_t request);
freak_word freak_http_server_request_target(int64_t request);
int64_t freak_llvm_http_server_request_target(int64_t request);
freak_word freak_http_server_request_path(int64_t request);
int64_t freak_llvm_http_server_request_path(int64_t request);
freak_word freak_http_server_request_query(int64_t request);
int64_t freak_llvm_http_server_request_query(int64_t request);
int64_t freak_http_server_request_header_count(int64_t request);
int64_t freak_llvm_http_server_request_header_count(int64_t request);
freak_word freak_http_server_request_header_name(int64_t request, int64_t index);
int64_t freak_llvm_http_server_request_header_name(int64_t request, int64_t index);
freak_word freak_http_server_request_header_value(int64_t request, int64_t index);
int64_t freak_llvm_http_server_request_header_value(int64_t request, int64_t index);
int64_t freak_http_server_request_header_value_bytes(int64_t request, int64_t index);
int64_t freak_llvm_http_server_request_header_value_bytes(int64_t request, int64_t index);
int64_t freak_http_server_request_header_is_trailer(int64_t request, int64_t index);
int64_t freak_llvm_http_server_request_header_is_trailer(int64_t request, int64_t index);
int64_t freak_http_server_request_header_find(int64_t request, freak_word name, int64_t start);
int64_t freak_llvm_http_server_request_header_find(int64_t request, int64_t name, int64_t start);
int64_t freak_http_server_request_body(int64_t request);
int64_t freak_llvm_http_server_request_body(int64_t request);
int64_t freak_http_server_response_status(int64_t request, int64_t status);
int64_t freak_llvm_http_server_response_status(int64_t request, int64_t status);
int64_t freak_http_server_response_header(int64_t request, freak_word name, freak_word value);
int64_t freak_llvm_http_server_response_header(int64_t request, int64_t name, int64_t value);
int64_t freak_http_server_send_bytes(int64_t request, int64_t body);
int64_t freak_llvm_http_server_send_bytes(int64_t request, int64_t body);
int64_t freak_http_server_send_file(int64_t request, freak_word path);
int64_t freak_llvm_http_server_send_file(int64_t request, int64_t path);
int64_t freak_http_server_send_text(int64_t request, freak_word body);
int64_t freak_llvm_http_server_send_text(int64_t request, int64_t body);
void freak_http_server_request_release(int64_t request);
void freak_llvm_http_server_request_release(int64_t request);
int64_t freak_http_server_live_servers(void);
int64_t freak_llvm_http_server_live_servers(void);
int64_t freak_http_server_live_requests(void);
int64_t freak_llvm_http_server_live_requests(void);
int64_t freak_http_server_live_sockets(void);
int64_t freak_http_server_live_connections(void);
int64_t freak_llvm_http_server_live_sockets(void);
int64_t freak_http_server_retained_bytes(void);
int64_t freak_llvm_http_server_retained_bytes(void);

/* Native FFI (bible section 16) */
void *freak_ffi_lazy(const char *library, const char *symbol, void **cache);
int64_t freak_ffi_cstring(freak_word text);
freak_word freak_ffi_from_cstring(int64_t pointer);
int64_t freak_ffi_alloc(int64_t size);
void freak_ffi_free(int64_t pointer);
int64_t freak_ffi_read_i8(int64_t p);  void freak_ffi_write_i8(int64_t p, int64_t value);
int64_t freak_ffi_read_u8(int64_t p);  void freak_ffi_write_u8(int64_t p, int64_t value);
int64_t freak_ffi_read_i16(int64_t p); void freak_ffi_write_i16(int64_t p, int64_t value);
int64_t freak_ffi_read_u16(int64_t p); void freak_ffi_write_u16(int64_t p, int64_t value);
int64_t freak_ffi_read_i32(int64_t p); void freak_ffi_write_i32(int64_t p, int64_t value);
int64_t freak_ffi_read_u32(int64_t p); void freak_ffi_write_u32(int64_t p, int64_t value);
int64_t freak_ffi_read_i64(int64_t p); void freak_ffi_write_i64(int64_t p, int64_t value);
double freak_ffi_read_f64(int64_t p);  void freak_ffi_write_f64(int64_t p, double value);
double freak_ffi_read_f32(int64_t p);  void freak_ffi_write_f32(int64_t p, double value);
int64_t freak_ffi_open(freak_word name);
int64_t freak_ffi_symbol(int64_t library, freak_word name);
void freak_ffi_close(int64_t library);
freak_word freak_ffi_last_error(void);
int64_t freak_llvm_ffi_cstring(int64_t text);
int64_t freak_llvm_ffi_from_cstring(int64_t pointer);
int64_t freak_llvm_ffi_open(int64_t name);
int64_t freak_llvm_ffi_symbol(int64_t library, int64_t name);
int64_t freak_llvm_ffi_last_error(void);
int64_t freak_llvm_ffi_read_f64(int64_t p);
int64_t freak_llvm_ffi_read_f32(int64_t p);
void freak_llvm_ffi_write_f64(int64_t p, int64_t bits);
void freak_llvm_ffi_write_f32(int64_t p, int64_t bits);
