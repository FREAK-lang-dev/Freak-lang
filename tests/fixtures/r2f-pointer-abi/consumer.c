#include "abi.h"
#include <stdio.h>

/* Independent native provider and client, no FREAK metadata/header/runtime.
 * Addresses are compared, never converted, retained by a callee, or read.
 * Using two different live objects catches null/non-null-only substitutes. */
static const unsigned char marker_a = 0xa5;
static const unsigned char marker_b = 0x5a;

int64_t r2f_native_tag(const void *pointer) {
    if (pointer == NULL) return 7;
    if (pointer == &marker_a) return 97;
    if (pointer == &marker_b) return 193;
    return -1;
}

int64_t r2f_native_observe(const void *other, int64_t hi, int64_t lo, int64_t mask,
                           int64_t guard, const void *anchor) {
    if (hi != INT64_MAX || lo != INT64_MIN || mask != -256 ||
        guard != INT64_C(0x1020304050607080)) return -99;
    return r2f_native_tag(other) * 1000 + r2f_native_tag(anchor);
}

int main(void) {
    const void *const input[] = { NULL, &marker_a, &marker_b };
    const int64_t expected[] = { 7, 97, 193 };
    for (size_t i = 0; i < sizeof(input) / sizeof(*input); ++i) {
        if (r2f_pointer_dispatch_tag(input[i]) != expected[i] ||
            r2f_pointer_constant(input[i]) != 42) return 1;
        for (size_t j = 0; j < sizeof(input) / sizeof(*input); ++j) {
            if (r2f_pointer_dispatch(INT64_MAX, input[i], -1, INT64_C(0x1020304050607080),
                                     INT64_MIN, input[j]) != expected[j] * 1000 + expected[i])
                return 2;
        }
    }
    puts("R2F pointer ABI passed: NULL and two live addresses, all ordered pairs, mixed i64 slots");
    return 0;
}
