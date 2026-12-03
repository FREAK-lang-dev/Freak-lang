#ifndef R2F_POINTER_ABI_H
#define R2F_POINTER_ABI_H

#include <stdint.h>

int64_t r2f_native_observe(const void *other, int64_t hi, int64_t lo, int64_t mask,
                           int64_t guard, const void *anchor);
int64_t r2f_native_tag(const void *pointer);
int64_t r2f_pointer_dispatch(int64_t hi, const void *anchor, int64_t mask,
                            int64_t guard, int64_t lo, const void *other);
int64_t r2f_pointer_dispatch_tag(const void *pointer);
int64_t r2f_pointer_constant(const void *pointer);

#endif
