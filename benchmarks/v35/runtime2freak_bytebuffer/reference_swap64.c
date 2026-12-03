/* External C microbenchmark control only; never used by the app/runtime lane. */
#include <stdint.h>
#include <string.h>

int64_t r2f_bb_bswap64(int64_t value) {
    uint64_t bits;
    memcpy(&bits, &value, sizeof(bits));
    bits = __builtin_bswap64(bits);
    memcpy(&value, &bits, sizeof(value));
    return value;
}
