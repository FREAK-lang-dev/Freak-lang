/* Standalone C consumer of the real ByteBuffer API. No generated app or shim. */
#include "freak_runtime.h"

#include <assert.h>
#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

static unsigned swap_calls;
#ifdef CHECK_FREAK_PROVIDER
/* Test-only link wrapping counts operations, then invokes the actual leaf. */
extern int64_t __real_r2f_bb_bswap64(int64_t);
int64_t __wrap_r2f_bb_bswap64(int64_t value) {
    ++swap_calls;
    return __real_r2f_bb_bswap64(value);
}
#define EXPECT_SWAP_CALLS(n) assert(swap_calls == (n))
#else
#define EXPECT_SWAP_CALLS(n) assert(swap_calls == 0)
#endif

static int64_t from_bits(uint64_t bits) {
    int64_t value;
    memcpy(&value, &bits, sizeof(value));
    return value;
}

static void check_case(uint64_t bits, unsigned ordinal) {
    /* Independent unsigned byte oracle, not encode/decode round-trip only. */
    unsigned low_first[8];
    for (unsigned i = 0; i < 8; ++i) low_first[i] = (bits >> (i * 8)) & 255;
    const int64_t value = from_bits(bits);
    const unsigned before = ordinal * 2;
    (void)before;
    EXPECT_SWAP_CALLS(before);
    freak_byte_buffer_handle writer = freak_byte_buffer_with_capacity(2);
    freak_byte_buffer_write_byte(writer, 167);
    freak_byte_buffer_write_int(writer, value);
    EXPECT_SWAP_CALLS(before);
    freak_byte_buffer_write_int_be(writer, value);
    EXPECT_SWAP_CALLS(before + 1);
    assert(freak_byte_buffer_length(writer) == 17);
    assert(freak_byte_buffer_capacity(writer) == 32);
    assert(freak_byte_buffer_position(writer) == 0);
    assert(freak_byte_buffer_read_byte(writer) == 167);
    for (int i = 0; i < 8; ++i) assert(freak_byte_buffer_read_byte(writer) == low_first[i]);
    for (int i = 7; i >= 0; --i) assert(freak_byte_buffer_read_byte(writer) == low_first[i]);
    assert(freak_byte_buffer_position(writer) == 17);
    assert(freak_byte_buffer_remaining(writer) == 0);
    assert(freak_byte_buffer_status(writer) == FREAK_BYTE_BUFFER_STATUS_OK);
    freak_byte_buffer_release(writer);

    freak_byte_buffer_handle reader = freak_byte_buffer_with_capacity(18);
    freak_byte_buffer_write_byte(reader, 167);
    for (int i = 0; i < 8; ++i) freak_byte_buffer_write_byte(reader, low_first[i]);
    for (int i = 7; i >= 0; --i) freak_byte_buffer_write_byte(reader, low_first[i]);
    freak_byte_buffer_write_byte(reader, 94);
    freak_byte_buffer_seek(reader, 1);
    assert(freak_byte_buffer_read_int(reader) == value);
    EXPECT_SWAP_CALLS(before + 1);
    assert(freak_byte_buffer_position(reader) == 9);
    assert(freak_byte_buffer_read_int_be(reader) == value);
    EXPECT_SWAP_CALLS(before + 2);
    assert(freak_byte_buffer_position(reader) == 17);
    assert(freak_byte_buffer_remaining(reader) == 1);
    assert(freak_byte_buffer_status(reader) == FREAK_BYTE_BUFFER_STATUS_OK);

    assert(freak_byte_buffer_read_int_be(reader) == 0);
    assert(freak_byte_buffer_status(reader) == FREAK_BYTE_BUFFER_STATUS_OOB);
    freak_byte_buffer_write_int(reader, 5);
    freak_byte_buffer_write_int_be(reader, 5);
    freak_byte_buffer_seek(reader, 0);
    assert(freak_byte_buffer_read_int(reader) == 0);
    assert(freak_byte_buffer_read_int_be(reader) == 0);
    assert(freak_byte_buffer_read_byte(reader) == 0);
    assert(freak_byte_buffer_length(reader) == 18);
    assert(freak_byte_buffer_position(reader) == 17);
    assert(freak_byte_buffer_remaining(reader) == 1);
    assert(freak_byte_buffer_status(reader) == FREAK_BYTE_BUFFER_STATUS_OOB);
    EXPECT_SWAP_CALLS(before + 2);
    freak_byte_buffer_clear_status(reader);
    assert(freak_byte_buffer_status(reader) == FREAK_BYTE_BUFFER_STATUS_OK);
    assert(freak_byte_buffer_read_byte(reader) == 94);
    assert(freak_byte_buffer_position(reader) == 18);
    assert(freak_byte_buffer_remaining(reader) == 0);
    freak_byte_buffer_release(reader);
}

int main(void) {
    /* R1.5 qualification targets little-endian Linux x86-64 only. */
    const uint16_t endian = 1;
    unsigned char first;
    memcpy(&first, &endian, 1);
    assert(first == 1);
    static const uint64_t edges[] = {
        UINT64_C(0), UINT64_C(1), UINT64_MAX,
        UINT64_C(0x0123456789abcdef), UINT64_C(0xfedcba9876543210),
        UINT64_C(0x7fffffffffffffff), UINT64_C(0x8000000000000000),
        UINT64_C(0x8080808080808080), UINT64_C(0x0001020304050607),
        UINT64_C(0x0000000000000080),
    };
    unsigned cases = 0;
    for (unsigned i = 0; i < sizeof(edges) / sizeof(*edges); ++i) check_case(edges[i], cases++);
    for (unsigned i = 0; i < 64; ++i) check_case(UINT64_C(1) << i, cases++);
    uint64_t seed = UINT64_C(0x0ad5b17ecafe003f);
    for (unsigned i = 0; i < 4096; ++i) {
        seed = seed * UINT64_C(6364136223846793005) + UINT64_C(1442695040888963407);
        check_case(seed, cases++);
    }
#ifdef CHECK_FREAK_PROVIDER
    printf("cases=%u swap_calls=%u\n", cases, swap_calls);
#else
    printf("cases=%u\n", cases);
#endif
    return 0;
}
