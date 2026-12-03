/* Compile normally (no link wrapping, audit instrumentation or LTO). */
#define _POSIX_C_SOURCE 200809L
#include "freak_runtime.h"

#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

enum { ITEMS = 8192, ROUNDS = 3072, MEMORY_ITEMS = 2 * 1024 * 1024,
       CALLS = 32 * 1024 * 1024 };

static uint64_t ticks(void) {
    struct timespec value;
    if (clock_gettime(CLOCK_MONOTONIC, &value) != 0) exit(2);
    return (uint64_t)value.tv_sec * UINT64_C(1000000000) + (uint64_t)value.tv_nsec;
}

#ifdef MEASURE_BYTEBUFFER
static unsigned long peak_rss_kib(void) {
    FILE *status = fopen("/proc/self/status", "r");
    if (status == NULL) return 0;
    char line[256];
    unsigned long peak = 0;
    while (fgets(line, sizeof(line), status)) {
        if (sscanf(line, "VmHWM: %lu kB", &peak) == 1) break;
    }
    fclose(status);
    return peak;
}

/* Instantiate the same transfer loop for each byte order, with direct calls
   to the separate-TU public runtime APIs, as in actual linked consumers. */
#define DEFINE_TRANSFER(name, write_value, read_value)                        \
    static uint64_t name(freak_byte_buffer_handle b, unsigned items,           \
                         unsigned rounds) {                                   \
        uint64_t pattern = UINT64_C(0x0123456789abcdef), checksum = 0;           \
        for (unsigned j = 0; j < rounds; ++j) {                                 \
            freak_byte_buffer_clear(b);                                        \
            freak_byte_buffer_write_byte(b, 0xA7);                              \
            for (unsigned k = 0; k < items; ++k) {                              \
                pattern = pattern * UINT64_C(6364136223846793005) + 1;          \
                int64_t value;                                                  \
                memcpy(&value, &pattern, sizeof(value));                        \
                write_value(b, value);                                          \
            }                                                                   \
            freak_byte_buffer_seek(b, 1);                                       \
            for (unsigned k = 0; k < items; ++k) checksum += (uint64_t)read_value(b); \
        }                                                                       \
        return checksum;                                                        \
    }

DEFINE_TRANSFER(transfer_le, freak_byte_buffer_write_int, freak_byte_buffer_read_int)
DEFINE_TRANSFER(transfer_be, freak_byte_buffer_write_int_be, freak_byte_buffer_read_int_be)
#undef DEFINE_TRANSFER

static void compare(int use_big_endian, unsigned items, unsigned rounds) {
    const freak_byte_buffer_handle b = freak_byte_buffer_with_capacity(8 * items + 1);
    uint64_t begin = ticks();
    uint64_t checksum = use_big_endian ? transfer_be(b, items, rounds) : transfer_le(b, items, rounds);
    uint64_t elapsed = ticks() - begin;
    if (freak_byte_buffer_status(b) != FREAK_BYTE_BUFFER_STATUS_OK ||
        freak_byte_buffer_remaining(b) != 0) exit(3);
    const unsigned long peak = peak_rss_kib();
    freak_byte_buffer_release(b);
    printf("%s %.6f %016" PRIx64 " %lu\n", use_big_endian ? "BE" : "LE",
           (double)elapsed / (2.0 * rounds * items), checksum, peak);
}

int main(int argc, char **argv) {
    if (argc != 2) return 1;
    if (strcmp(argv[1], "le") == 0) compare(0, ITEMS, ROUNDS);
    else if (strcmp(argv[1], "be") == 0) compare(1, ITEMS, ROUNDS);
    else if (strcmp(argv[1], "memory") == 0) compare(1, MEMORY_ITEMS, 1);
    else return 1;
    return 0;
}
#else
#ifdef LEAF_INLINE_CONTROL
static inline int64_t call_leaf(int64_t value) {
    uint64_t bits;
    memcpy(&bits, &value, sizeof(bits));
    bits = __builtin_bswap64(bits);
    memcpy(&value, &bits, sizeof(value));
    return value;
}
#else
extern int64_t r2f_bb_bswap64(int64_t);
#define call_leaf r2f_bb_bswap64
#endif

int main(void) {
    /* Same dependent computation across variants. With no LTO, the C and
       FREAK external controls have identical call-site assumptions. The
       inline C control is deliberately NOT forced to pay that boundary. */
    uint64_t pattern = UINT64_C(0x0123456789abcdef);
    uint64_t begin = ticks();
    for (unsigned i = 0; i < CALLS; ++i) {
        pattern ^= UINT64_C(0xcadb5eeef1230000) + i;
        int64_t value;
        memcpy(&value, &pattern, sizeof(value));
        value = call_leaf(value);
        memcpy(&pattern, &value, sizeof(pattern));
    }
    uint64_t elapsed = ticks() - begin;
    printf("LEAF %.6f %016" PRIx64 "\n", (double)elapsed / CALLS, pattern);
    return 0;
}
#endif
