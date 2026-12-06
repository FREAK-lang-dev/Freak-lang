/* FREAK V4 platform layer for wasm32-unknown-wasip1.
 *
 * The V4 core runtime needs a small C library: an allocator, the mem and str
 * functions, stdio output with a printf subset, exit/atexit and argument
 * access. This
 * file provides exactly that on WASI preview 1 imports, with no wasi-libc and
 * no host sysroot, so a FREAK program links into one self-contained module
 * that runs under any WASI host (Node, wasmtime, wasmer) and in browsers
 * through a small WASI shim.
 *
 * Behaviour follows glibc where programs can see it: stdout is buffered and
 * flushed by exit() and fflush(), stderr is unbuffered, _Exit() and abort()
 * drop buffered output, and %g prints the correctly rounded shortest form
 * (six significant digits, round-half-even on the exact binary value).
 *
 * Files go through WASI preopens (the directories the host grants, such as
 * wasmtime --dir or the Node runner's --dir): a path resolves against the
 * preopen with the longest matching prefix, a relative path against the "."
 * preopen. A path no preopen covers fails with ENOTCAPABLE, so fs::read
 * reports an error instead of trapping. Files open for reading only, the one
 * mode the V4 runtime uses. getenv reads the WASI environment, clock_gettime
 * and time read WASI clocks, and getentropy reads random_get (Web lane W4). */
#include <stddef.h>
#include <stdint.h>
#include <stdarg.h>
#include <stdbool.h>
#include <limits.h>
#include "include/stdio.h"
#include "include/stdlib.h"
#include "include/string.h"
#include "include/fcntl.h"
#include "include/unistd.h"
#include "include/errno.h"
#include "include/sys/stat.h"
#include "include/time.h"

typedef struct { const void *buf; size_t len; } freak_pal_ciovec;
#define FREAK_WASI(name) __attribute__((import_module("wasi_snapshot_preview1"), import_name(#name)))
FREAK_WASI(fd_write) int freak_wasi_fd_write(int fd, const freak_pal_ciovec *iovs, size_t count, size_t *written);
FREAK_WASI(proc_exit) _Noreturn void freak_wasi_proc_exit(int code);
FREAK_WASI(args_sizes_get) int freak_wasi_args_sizes_get(size_t *argc, size_t *bytes);
FREAK_WASI(args_get) int freak_wasi_args_get(char **argv, char *buffer);
FREAK_WASI(environ_sizes_get) int freak_wasi_environ_sizes_get(size_t *count, size_t *bytes);
FREAK_WASI(environ_get) int freak_wasi_environ_get(char **environ, char *buffer);
FREAK_WASI(clock_time_get) int freak_wasi_clock_time_get(uint32_t clock, uint64_t precision, uint64_t *time);
FREAK_WASI(random_get) int freak_wasi_random_get(void *buf, size_t len);
typedef struct { uint8_t tag; uint32_t name_len; } freak_pal_prestat;
typedef struct { uint8_t filetype; uint16_t flags; uint64_t rights_base, rights_inheriting; } freak_pal_fdstat;
typedef struct { uint64_t dev, ino; uint8_t filetype; uint64_t nlink, size, atim, mtim, ctim; } freak_pal_filestat;
typedef struct { void *buf; size_t len; } freak_pal_iovec;
_Static_assert(sizeof(freak_pal_prestat) == 8, "WASI prestat layout");
_Static_assert(sizeof(freak_pal_fdstat) == 24, "WASI fdstat layout");
_Static_assert(sizeof(freak_pal_filestat) == 64 && offsetof(freak_pal_filestat, size) == 32, "WASI filestat layout");
FREAK_WASI(fd_prestat_get) int freak_wasi_fd_prestat_get(int fd, freak_pal_prestat *out);
FREAK_WASI(fd_prestat_dir_name) int freak_wasi_fd_prestat_dir_name(int fd, char *path, size_t len);
FREAK_WASI(fd_fdstat_get) int freak_wasi_fd_fdstat_get(int fd, freak_pal_fdstat *out);
FREAK_WASI(fd_filestat_get) int freak_wasi_fd_filestat_get(int fd, freak_pal_filestat *out);
FREAK_WASI(path_open) int freak_wasi_path_open(int dirfd, uint32_t lookup, const char *path, size_t path_len,
                                               uint32_t oflags, uint64_t rights_base, uint64_t rights_inheriting,
                                               uint32_t fdflags, int *fd);
FREAK_WASI(fd_read) int freak_wasi_fd_read(int fd, const freak_pal_iovec *iovs, size_t count, size_t *nread);
FREAK_WASI(fd_seek) int freak_wasi_fd_seek(int fd, int64_t offset, uint32_t whence, uint64_t *position);
FREAK_WASI(fd_close) int freak_wasi_fd_close(int fd);

int freak_pal_errno;

/* ---- memory ------------------------------------------------------------ */

void *memcpy(void *dst, const void *src, size_t n) {
    unsigned char *d = dst;
    const unsigned char *s = src;
    while (n--) *d++ = *s++;
    return dst;
}

void *memmove(void *dst, const void *src, size_t n) {
    unsigned char *d = dst;
    const unsigned char *s = src;
    if (d < s) {
        while (n--) *d++ = *s++;
    } else {
        d += n;
        s += n;
        while (n--) *--d = *--s;
    }
    return dst;
}

void *memset(void *dst, int c, size_t n) {
    unsigned char *d = dst;
    while (n--) *d++ = (unsigned char)c;
    return dst;
}

int memcmp(const void *x, const void *y, size_t n) {
    const unsigned char *a = x, *b = y;
    for (; n; n--, a++, b++) {
        if (*a != *b) return *a - *b;
    }
    return 0;
}

void *memchr(const void *s, int c, size_t n) {
    const unsigned char *p = s;
    for (; n; n--, p++) {
        if (*p == (unsigned char)c) return (void *)p;
    }
    return NULL;
}

size_t strlen(const char *s) {
    const char *p = s;
    while (*p) p++;
    return (size_t)(p - s);
}

int strcmp(const char *a, const char *b) {
    while (*a && *a == *b) a++, b++;
    return (unsigned char)*a - (unsigned char)*b;
}

int strncmp(const char *a, const char *b, size_t n) {
    for (; n; n--, a++, b++) {
        if (*a != *b || !*a) return (unsigned char)*a - (unsigned char)*b;
    }
    return 0;
}

char *strerror(int code) {
    (void)code;
    return "WASI error";
}

/* Size-class allocator. Each block carries an 8-byte header holding its
   class; class c serves blocks of 16 << c bytes (header included) and keeps
   freed blocks on its own list. Linear memory only grows. */
extern unsigned char __heap_base;
static uintptr_t freak_pal_heap_next;
static uint64_t freak_pal_heap_end; /* 4 GiB of linear memory must not wrap to 0 */
static void *freak_pal_free_lists[28];
#define FREAK_PAL_CLASSES 28 /* largest block: 16 << 27 = 2 GiB */

static void *freak_pal_grab(size_t n) {
    if (!freak_pal_heap_next) {
        freak_pal_heap_next = (uintptr_t)&__heap_base;
        freak_pal_heap_end = (uint64_t)__builtin_wasm_memory_size(0) * 65536u;
    }
    freak_pal_heap_next = (freak_pal_heap_next + 15) & ~(uintptr_t)15;
    if (n > UINTPTR_MAX - freak_pal_heap_next) return NULL;
    while ((uint64_t)freak_pal_heap_next + n > freak_pal_heap_end) {
        size_t pages = (size_t)(((uint64_t)freak_pal_heap_next + n - freak_pal_heap_end + 65535) / 65536);
        if (__builtin_wasm_memory_grow(0, pages) == (size_t)-1) return NULL;
        freak_pal_heap_end += (uint64_t)pages * 65536u;
    }
    void *block = (void *)freak_pal_heap_next;
    freak_pal_heap_next += n;
    return block;
}

static int freak_pal_class_of(size_t n) {
    if (n > ((size_t)16 << (FREAK_PAL_CLASSES - 1)) - 8) return -1;
    int c = 0;
    size_t size = 16;
    while (size < n + 8) {
        size <<= 1;
        c++;
    }
    return c;
}

static size_t freak_pal_capacity(void *p) {
    return ((size_t)16 << *((uint64_t *)p - 1)) - 8;
}

void *malloc(size_t n) {
    int c = freak_pal_class_of(n);
    if (c < 0) return NULL;
    uint64_t *header = freak_pal_free_lists[c];
    if (header) {
        freak_pal_free_lists[c] = *(void **)(header + 1);
    } else {
        header = freak_pal_grab((size_t)16 << c);
        if (!header) return NULL;
    }
    *header = (uint64_t)c;
    return header + 1;
}

void free(void *p) {
    if (!p) return;
    uint64_t *header = (uint64_t *)p - 1;
    int c = (int)*header;
    *(void **)p = freak_pal_free_lists[c];
    freak_pal_free_lists[c] = header;
}

void *calloc(size_t count, size_t size) {
    if (size && count > SIZE_MAX / size) return NULL;
    size_t n = count * size;
    void *p = malloc(n);
    if (p) memset(p, 0, n);
    return p;
}

void *realloc(void *p, size_t n) {
    if (!p) return malloc(n);
    size_t capacity = freak_pal_capacity(p);
    if (n <= capacity) return p;
    void *grown = malloc(n);
    if (!grown) return NULL;
    memcpy(grown, p, capacity);
    free(p);
    return grown;
}

char *strdup(const char *s) {
    size_t n = strlen(s) + 1;
    char *copy = malloc(n);
    if (copy) memcpy(copy, s, n);
    return copy;
}

/* ---- output ------------------------------------------------------------ */

/* Output streams buffer in place; streams from fdopen/fopen read straight
   through fd_read, unbuffered, and carry their own error and end flags. */
struct FILE {
    int fd;
    bool buffered;
    bool failed;
    bool at_end;
    size_t used;
    char buffer[4096];
};
static FILE freak_pal_out_file = {1, true, false, false, 0, {0}};
static FILE freak_pal_err_file = {2, false, false, false, 0, {0}};
static FILE freak_pal_in_file = {0, false, false, false, 0, {0}};
FILE *freak_pal_stdout = &freak_pal_out_file;
FILE *freak_pal_stderr = &freak_pal_err_file;
FILE *freak_pal_stdin = &freak_pal_in_file;

static void freak_pal_write_fd(int fd, const char *s, size_t n) {
    freak_pal_ciovec vec = {s, n};
    while (n) {
        size_t written = 0;
        if (freak_wasi_fd_write(fd, &vec, 1, &written) != 0 || written == 0) return;
        vec.buf = (const char *)vec.buf + written;
        vec.len -= written;
        n -= written;
    }
}

int fflush(FILE *f) {
    if (!f) f = freak_pal_stdout;
    if (f->used) {
        freak_pal_write_fd(f->fd, f->buffer, f->used);
        f->used = 0;
    }
    return 0;
}

static void freak_pal_put(FILE *f, const char *s, size_t n) {
    if (!f->buffered) {
        freak_pal_write_fd(f->fd, s, n);
        return;
    }
    if (f->used + n > sizeof f->buffer) {
        fflush(f);
        if (n > sizeof f->buffer) {
            freak_pal_write_fd(f->fd, s, n);
            return;
        }
    }
    memcpy(f->buffer + f->used, s, n);
    f->used += n;
}

size_t fwrite(const void *p, size_t size, size_t count, FILE *f) {
    if (size && count) freak_pal_put(f, p, size * count);
    return count;
}

int fputs(const char *s, FILE *f) {
    freak_pal_put(f, s, strlen(s));
    return 0;
}

int fputc(int c, FILE *f) {
    char ch = (char)c;
    freak_pal_put(f, &ch, 1);
    return (unsigned char)c;
}

int putchar(int c) { return fputc(c, freak_pal_stdout); }

int puts(const char *s) {
    fputs(s, freak_pal_stdout);
    return fputc('\n', freak_pal_stdout);
}

/* ---- formatting -------------------------------------------------------- */

typedef struct { char *buf; size_t cap, len; } freak_pal_sink;

static void freak_pal_emit(freak_pal_sink *k, const char *s, size_t n) {
    for (size_t i = 0; i < n; i++, k->len++) {
        if (k->len + 1 < k->cap) k->buf[k->len] = s[i];
    }
}

static void freak_pal_pad(freak_pal_sink *k, char c, int count) {
    while (count-- > 0) freak_pal_emit(k, &c, 1);
}

/* Exact decimal expansion of a finite positive double: digits[0..len) times
   10^exponent. A double is mant * 2^e; for e < 0 that is mant * 5^-e / 10^-e,
   so the digits of one big integer are exact. 90 limbs hold 5^1074 * 2^53. */
#define FREAK_PAL_LIMBS 90
typedef struct { uint32_t limb[FREAK_PAL_LIMBS]; int used; } freak_pal_big;

static void freak_pal_big_mul_small(freak_pal_big *b, uint32_t factor) {
    uint64_t carry = 0;
    for (int i = 0; i < b->used; i++) {
        uint64_t v = (uint64_t)b->limb[i] * factor + carry;
        b->limb[i] = (uint32_t)v;
        carry = v >> 32;
    }
    if (carry && b->used < FREAK_PAL_LIMBS) b->limb[b->used++] = (uint32_t)carry;
}

static uint32_t freak_pal_big_div_small(freak_pal_big *b, uint32_t divisor) {
    uint64_t rem = 0;
    for (int i = b->used - 1; i >= 0; i--) {
        uint64_t cur = (rem << 32) | b->limb[i];
        b->limb[i] = (uint32_t)(cur / divisor);
        rem = cur % divisor;
    }
    while (b->used > 0 && b->limb[b->used - 1] == 0) b->used--;
    return (uint32_t)rem;
}

static int freak_pal_exact_digits(double v, char *digits, int *exponent) {
    union { double d; uint64_t u; } bits = {v};
    int raw_exp = (int)((bits.u >> 52) & 0x7ff);
    uint64_t mant = bits.u & 0xfffffffffffffull;
    int e2;
    if (raw_exp == 0) {
        e2 = -1074;
    } else {
        mant |= 1ull << 52;
        e2 = raw_exp - 1075;
    }
    freak_pal_big big = {{0}, 0};
    big.limb[0] = (uint32_t)mant;
    big.limb[1] = (uint32_t)(mant >> 32);
    big.used = big.limb[1] ? 2 : 1;
    *exponent = 0;
    if (e2 >= 0) {
        for (int i = 0; i < e2; i++) freak_pal_big_mul_small(&big, 2);
    } else {
        for (int i = 0; i < -e2; i++) freak_pal_big_mul_small(&big, 5);
        *exponent = e2;
    }
    char reversed[800];
    int count = 0;
    while (big.used > 0) {
        uint32_t chunk = freak_pal_big_div_small(&big, 1000000000u);
        for (int i = 0; i < 9; i++) {
            reversed[count++] = (char)('0' + chunk % 10);
            chunk /= 10;
        }
    }
    while (count > 1 && reversed[count - 1] == '0') count--;
    for (int i = 0; i < count; i++) digits[i] = reversed[count - 1 - i];
    return count;
}

static void freak_pal_emit_g(freak_pal_sink *k, double v) {
    union { double d; uint64_t u; } bits = {v};
    bool negative = (bits.u >> 63) != 0;
    if (v != v) {
        freak_pal_emit(k, negative ? "-nan" : "nan", negative ? 4 : 3);
        return;
    }
    if (negative) {
        freak_pal_emit(k, "-", 1);
        v = -v;
    }
    if (v > 1.7976931348623157e308) {
        freak_pal_emit(k, "inf", 3);
        return;
    }
    if (v == 0) {
        freak_pal_emit(k, "0", 1);
        return;
    }
    enum { P = 6 };
    char digits[800];
    int exponent = 0;
    int count = freak_pal_exact_digits(v, digits, &exponent);
    int x = count - 1 + exponent; /* decimal exponent of the leading digit */
    char kept[P + 1];
    for (int i = 0; i < P; i++) kept[i] = i < count ? digits[i] : '0';
    if (count > P) {
        bool up = digits[P] > '5';
        if (digits[P] == '5') {
            bool rest = false;
            for (int i = P + 1; i < count; i++) {
                if (digits[i] != '0') rest = true;
            }
            up = rest || ((kept[P - 1] - '0') & 1);
        }
        if (up) {
            int i = P - 1;
            while (i >= 0 && kept[i] == '9') kept[i--] = '0';
            if (i < 0) {
                kept[0] = '1';
                x += 1;
            } else {
                kept[i] += 1;
            }
        }
    }
    int last = P - 1;
    while (last > 0 && kept[last] == '0') last--;
    if (x < -4 || x >= P) {
        freak_pal_emit(k, kept, 1);
        if (last > 0) {
            freak_pal_emit(k, ".", 1);
            freak_pal_emit(k, kept + 1, (size_t)last);
        }
        freak_pal_emit(k, x < 0 ? "e-" : "e+", 2);
        int ax = x < 0 ? -x : x;
        char exp_digits[4];
        int n = 0;
        do {
            exp_digits[n++] = (char)('0' + ax % 10);
            ax /= 10;
        } while (ax);
        if (n < 2) exp_digits[n++] = '0';
        while (n) freak_pal_emit(k, &exp_digits[--n], 1);
    } else if (x >= 0) {
        freak_pal_emit(k, kept, (size_t)x + 1);
        if (last > x) {
            freak_pal_emit(k, ".", 1);
            freak_pal_emit(k, kept + x + 1, (size_t)(last - x));
        }
    } else {
        freak_pal_emit(k, "0.", 2);
        for (int i = -1; i > x; i--) freak_pal_emit(k, "0", 1);
        freak_pal_emit(k, kept, (size_t)last + 1);
    }
}

/* %.Nf: the exact binary value, rounded half to even at N places, as
   glibc prints it (num.to_fixed). out holds at least 400 bytes. */
static size_t freak_pal_format_f(char *out, double v, int p) {
    union { double d; uint64_t u; } bits = {v};
    size_t len = 0;
    if (v != v) {
        memcpy(out, (bits.u >> 63) ? "-nan" : "nan", (bits.u >> 63) ? 4 : 3);
        return (bits.u >> 63) ? 4 : 3;
    }
    if (bits.u >> 63) {
        out[len++] = '-';
        v = -v;
    }
    if (v > 1.7976931348623157e308) {
        memcpy(out + len, "inf", 3);
        return len + 3;
    }
    if (p < 0) p = 6;
    if (p > 40) p = 40;
    char digits[800];
    int exponent = 0;
    int count = v == 0 ? 0 : freak_pal_exact_digits(v, digits, &exponent);
    /* digits[i] has place value 10^(lead - i). */
    int lead = count - 1 + exponent;
    int top = count > 0 && lead > 0 ? lead : 0;
    int n = top + p + 1;
    char fixed[352];
    fixed[0] = '0';
    for (int j = 0; j < n; j++) {
        int i = lead - (top - j);
        fixed[j + 1] = i >= 0 && i < count ? digits[i] : '0';
    }
    int next = lead + p + 1;
    char rd = next >= 0 && next < count ? digits[next] : '0';
    bool rest = false;
    for (int i = next + 1; i < count; i++) {
        if (i >= 0 && digits[i] != '0') rest = true;
    }
    bool up = rd > '5' || (rd == '5' && (rest || ((fixed[n] - '0') & 1)));
    int start = 1;
    if (up) {
        int j = n;
        while (j >= 1 && fixed[j] == '9') fixed[j--] = '0';
        if (j >= 1) fixed[j] += 1;
        else { fixed[0] = '1'; start = 0; }
    }
    for (int j = start; j <= top + 1; j++) out[len++] = fixed[j];
    if (p > 0) {
        out[len++] = '.';
        for (int j = top + 2; j <= n; j++) out[len++] = fixed[j];
    }
    return len;
}

/* printf subset used by the runtime: flags - 0, width, precision, length
   hh h l ll z j t, conversions d i u x X c s p f g %. */
int vsnprintf(char *buf, size_t cap, const char *f, va_list ap) {
    freak_pal_sink k = {buf, cap, 0};
    for (; *f; f++) {
        if (*f != '%') {
            freak_pal_emit(&k, f, 1);
            continue;
        }
        f++;
        bool left = false, zero = false;
        for (;; f++) {
            if (*f == '-') left = true;
            else if (*f == '0') zero = true;
            else if (*f != '+' && *f != ' ' && *f != '#') break;
        }
        int width = 0;
        if (*f == '*') {
            width = va_arg(ap, int);
            f++;
        } else {
            while (*f >= '0' && *f <= '9') width = width * 10 + (*f++ - '0');
        }
        int precision = -1;
        if (*f == '.') {
            f++;
            precision = 0;
            if (*f == '*') {
                precision = va_arg(ap, int);
                f++;
            } else {
                while (*f >= '0' && *f <= '9') precision = precision * 10 + (*f++ - '0');
            }
        }
        int longs = 0;
        bool wide = false;
        while (*f == 'l') { longs++; f++; }
        while (*f == 'h') f++;
        /* size_t and ptrdiff_t are 32-bit here; intmax_t is 64-bit. */
        if (*f == 'j') { wide = true; f++; }
        else if (*f == 'z' || *f == 't') f++;
        char text[48];
        char ftext[400];
        const char *out = text;
        size_t len = 0;
        bool numeric = false;
        switch (*f) {
        case 'd': case 'i': {
            long long value = (longs >= 2 || wide) ? va_arg(ap, long long) : longs ? va_arg(ap, long) : va_arg(ap, int);
            unsigned long long mag = value < 0 ? 0ull - (unsigned long long)value : (unsigned long long)value;
            char rev[24];
            int n = 0;
            do { rev[n++] = (char)('0' + mag % 10); mag /= 10; } while (mag);
            if (value < 0) text[len++] = '-';
            while (n) text[len++] = rev[--n];
            numeric = true;
            break;
        }
        case 'u': case 'x': case 'X': case 'p': {
            unsigned long long value;
            if (*f == 'p') value = (uintptr_t)va_arg(ap, void *);
            else value = (longs >= 2 || wide) ? va_arg(ap, unsigned long long) : longs ? va_arg(ap, unsigned long) : va_arg(ap, unsigned);
            unsigned base = *f == 'u' ? 10 : 16;
            const char *alphabet = *f == 'X' ? "0123456789ABCDEF" : "0123456789abcdef";
            char rev[24];
            int n = 0;
            do { rev[n++] = alphabet[value % base]; value /= base; } while (value);
            if (*f == 'p') { text[len++] = '0'; text[len++] = 'x'; }
            while (n) text[len++] = rev[--n];
            numeric = true;
            break;
        }
        case 'c':
            text[0] = (char)va_arg(ap, int);
            len = 1;
            break;
        case 's':
            out = va_arg(ap, const char *);
            if (!out) out = "(null)";
            len = strlen(out);
            if (precision >= 0 && (size_t)precision < len) len = (size_t)precision;
            break;
        case 'f':
            out = ftext;
            len = freak_pal_format_f(ftext, va_arg(ap, double), precision);
            numeric = true;
            break;
        case 'g': {
            freak_pal_sink inner = {text, sizeof text, 0};
            freak_pal_emit_g(&inner, va_arg(ap, double));
            len = inner.len < sizeof text ? inner.len : sizeof text - 1;
            break;
        }
        case '%':
            text[0] = '%';
            len = 1;
            break;
        default:
            text[0] = '%';
            text[1] = '?';
            len = 2;
            break;
        }
        int padding = width > (int)len ? width - (int)len : 0;
        if (!left) {
            if (zero && numeric && len && out[0] == '-') {
                freak_pal_emit(&k, "-", 1);
                freak_pal_pad(&k, '0', padding);
                freak_pal_emit(&k, out + 1, len - 1);
                continue;
            }
            freak_pal_pad(&k, zero && numeric ? '0' : ' ', padding);
        }
        freak_pal_emit(&k, out, len);
        if (left) freak_pal_pad(&k, ' ', padding);
        if (!*f) break;
    }
    if (cap) buf[k.len < cap ? k.len : cap - 1] = 0;
    return (int)k.len;
}

int snprintf(char *b, size_t n, const char *f, ...) {
    va_list ap;
    va_start(ap, f);
    int r = vsnprintf(b, n, f, ap);
    va_end(ap);
    return r;
}

int vfprintf(FILE *fp, const char *f, va_list ap) {
    char small[1024];
    va_list copy;
    va_copy(copy, ap);
    int n = vsnprintf(small, sizeof small, f, copy);
    va_end(copy);
    if (n < 0) return n;
    if ((size_t)n < sizeof small) {
        freak_pal_put(fp, small, (size_t)n);
        return n;
    }
    char *large = malloc((size_t)n + 1);
    if (!large) {
        freak_pal_put(fp, small, sizeof small - 1);
        return n;
    }
    vsnprintf(large, (size_t)n + 1, f, ap);
    freak_pal_put(fp, large, (size_t)n);
    free(large);
    return n;
}

int fprintf(FILE *fp, const char *f, ...) {
    va_list ap;
    va_start(ap, f);
    int r = vfprintf(fp, f, ap);
    va_end(ap);
    return r;
}

int printf(const char *f, ...) {
    va_list ap;
    va_start(ap, f);
    int r = vfprintf(freak_pal_stdout, f, ap);
    va_end(ap);
    return r;
}

/* ---- numbers ----------------------------------------------------------- */

long long strtoll(const char *s, char **end, int base) {
    (void)base;
    const char *p = s;
    while (*p == ' ' || *p == '\t' || *p == '\n' || *p == '\r' || *p == '\f' || *p == '\v') p++;
    bool negative = false;
    if (*p == '-' || *p == '+') negative = *p++ == '-';
    const char *digits = p;
    unsigned long long value = 0;
    bool overflow = false;
    unsigned long long limit = negative ? (unsigned long long)INT64_MAX + 1u : (unsigned long long)INT64_MAX;
    while (*p >= '0' && *p <= '9') {
        unsigned digit = (unsigned)(*p++ - '0');
        if (value > (limit - digit) / 10) overflow = true;
        else value = value * 10 + digit;
    }
    if (end) *end = (char *)(p == digits ? s : p);
    if (p == digits) return 0;
    if (overflow) {
        freak_pal_errno = 68; /* ERANGE */
        return negative ? INT64_MIN : INT64_MAX;
    }
    return negative ? (long long)(0ull - value) : (long long)value;
}

long long atoll(const char *s) { return strtoll(s, NULL, 10); }

/* strtod for the bootstrap word_to_num path, correctly rounded like glibc:
   the decimal digits become an exact ratio of big integers N / D, 64
   quotient bits plus a sticky remainder come from binary long division, and
   one round-half-even step (at the subnormal position when needed) gives the
   double. Up to 800 significant digits are kept; a dropped nonzero tail
   becomes a final sticky digit, which cannot change a decision that 800
   digits leave open. Decimal, hexadecimal (0x...p...), inf/infinity and nan
   are accepted. */
#define FREAK_PAL_SLIMBS 192
typedef struct { uint32_t limb[FREAK_PAL_SLIMBS]; int used; } freak_pal_sbig;

static void freak_pal_sbig_mul_add(freak_pal_sbig *b, uint32_t factor, uint32_t add) {
    uint64_t carry = add;
    for (int i = 0; i < b->used; i++) {
        uint64_t v = (uint64_t)b->limb[i] * factor + carry;
        b->limb[i] = (uint32_t)v;
        carry = v >> 32;
    }
    if (carry && b->used < FREAK_PAL_SLIMBS) b->limb[b->used++] = (uint32_t)carry;
}

static int freak_pal_sbig_bits(const freak_pal_sbig *b) {
    if (b->used == 0) return 0;
    return (b->used - 1) * 32 + (32 - __builtin_clz(b->limb[b->used - 1]));
}

static void freak_pal_sbig_shl(freak_pal_sbig *b, int bits) {
    if (b->used == 0 || bits <= 0) return;
    int words = bits / 32, rest = bits % 32;
    int used = b->used + words + 1;
    if (used > FREAK_PAL_SLIMBS) used = FREAK_PAL_SLIMBS;
    for (int i = used - 1; i >= 0; i--) {
        int src = i - words;
        uint32_t hi = src >= 0 && src < b->used ? b->limb[src] : 0;
        uint32_t lo = src - 1 >= 0 && src - 1 < b->used ? b->limb[src - 1] : 0;
        b->limb[i] = rest ? (hi << rest) | (lo >> (32 - rest)) : hi;
    }
    b->used = used;
    while (b->used > 0 && b->limb[b->used - 1] == 0) b->used--;
}

static int freak_pal_sbig_cmp(const freak_pal_sbig *a, const freak_pal_sbig *b) {
    if (a->used != b->used) return a->used < b->used ? -1 : 1;
    for (int i = a->used - 1; i >= 0; i--)
        if (a->limb[i] != b->limb[i]) return a->limb[i] < b->limb[i] ? -1 : 1;
    return 0;
}

static void freak_pal_sbig_sub(freak_pal_sbig *a, const freak_pal_sbig *b) {
    int64_t borrow = 0;
    for (int i = 0; i < a->used; i++) {
        int64_t v = (int64_t)a->limb[i] - (i < b->used ? b->limb[i] : 0) - borrow;
        borrow = v < 0;
        a->limb[i] = (uint32_t)(v + (borrow << 32));
    }
    while (a->used > 0 && a->limb[a->used - 1] == 0) a->used--;
}

static double freak_pal_from_bits(uint64_t bits) {
    double d;
    memcpy(&d, &bits, sizeof d);
    return d;
}

static bool freak_pal_word_at(const char *p, const char *word) {
    for (; *word; p++, word++)
        if ((*p | 0x20) != *word) return false;
    return true;
}

/* q has its top bit set: the value is q * 2^(exp2 - 63), with sticky set
   when nonzero bits lie below q. Keep 53 bits, fewer below the normal range
   (biased exponent 1 is 2^-1022), rounding half to even. */
static double freak_pal_round(uint64_t sign, uint64_t q, int exp2, bool sticky) {
    if (exp2 > 1024) { freak_pal_errno = 68; return freak_pal_from_bits(sign | 0x7ff0000000000000ull); }
    int keep = 53;
    if (exp2 < -1022) keep = exp2 < -1200 ? -1 : 53 - (-1022 - exp2);
    if (keep < 0) { freak_pal_errno = 68; return freak_pal_from_bits(sign); }
    int drop = 64 - keep;
    uint64_t mant = drop >= 64 ? 0 : q >> drop;
    uint64_t rest = drop >= 64 ? q : q & ((1ull << drop) - 1);
    uint64_t half = 1ull << (drop - 1);
    if (rest > half || (rest == half && (sticky || (mant & 1)))) mant++;
    if (keep == 53) {
        if (mant >> 53) { mant >>= 1; exp2++; }
        if (exp2 > 1023) { freak_pal_errno = 68; return freak_pal_from_bits(sign | 0x7ff0000000000000ull); }
        return freak_pal_from_bits(sign | ((uint64_t)(exp2 + 1023) << 52) | (mant & ((1ull << 52) - 1)));
    }
    /* Subnormal (a carry into bit 52 is exactly the smallest normal). */
    if (mant == 0) freak_pal_errno = 68;
    return freak_pal_from_bits(sign | mant);
}

/* An optional exponent after the mantissa (marker e or p), added to scale.
   The sum is clamped well outside the double range, so a huge exponent can
   still cancel a long run of fraction digits. */
static const char *freak_pal_exponent(const char *p, char marker, int *scale) {
    if ((*p | 0x20) != marker) return p;
    const char *q = p + 1;
    bool minus = false;
    if (*q == '-' || *q == '+') minus = *q++ == '-';
    if (*q < '0' || *q > '9') return p;
    int64_t e = 0;
    while (*q >= '0' && *q <= '9') { if (e < 1000000000000ll) e = e * 10 + (*q - '0'); q++; }
    int64_t total = (int64_t)*scale + (minus ? -e : e);
    if (total > 1000000) total = 1000000;
    if (total < -1000000) total = -1000000;
    *scale = (int)total;
    return q;
}

static int freak_pal_hex_digit(char c) {
    if (c >= '0' && c <= '9') return c - '0';
    if ((c | 0x20) >= 'a' && (c | 0x20) <= 'f') return (c | 0x20) - 'a' + 10;
    return -1;
}

/* 0x mantissa (at least one hex digit) and an optional binary exponent. */
static double freak_pal_strtod_hex(const char *p, uint64_t sign, char **end) {
    uint64_t mant = 0;
    int bexp = 0;
    bool sticky = false;
    for (bool fraction = false;; p++) {
        if (*p == '.' && !fraction) { fraction = true; continue; }
        int digit = freak_pal_hex_digit(*p);
        if (digit < 0) break;
        if (mant >> 60) {
            if (digit) sticky = true;
            if (!fraction) bexp += 4;
        } else {
            mant = mant * 16 + (uint64_t)digit;
            if (fraction) bexp -= 4;
        }
    }
    p = freak_pal_exponent(p, 'p', &bexp);
    if (end) *end = (char *)p;
    if (mant == 0) return freak_pal_from_bits(sign);
    int lz = __builtin_clzll(mant);
    return freak_pal_round(sign, mant << lz, bexp + 63 - lz, sticky);
}

double strtod(const char *s, char **end) {
    const char *p = s;
    while (*p == ' ' || *p == '\t' || *p == '\n' || *p == '\r' || *p == '\f' || *p == '\v') p++;
    bool negative = false;
    if (*p == '-' || *p == '+') negative = *p++ == '-';
    uint64_t sign = negative ? 1ull << 63 : 0;
    if (freak_pal_word_at(p, "inf")) {
        p += freak_pal_word_at(p, "infinity") ? 8 : 3;
        if (end) *end = (char *)p;
        return freak_pal_from_bits(sign | 0x7ff0000000000000ull);
    }
    if (freak_pal_word_at(p, "nan")) {
        if (end) *end = (char *)p + 3;
        return freak_pal_from_bits(sign | 0x7ff8000000000000ull);
    }
    if (p[0] == '0' && (p[1] | 0x20) == 'x' &&
        (freak_pal_hex_digit(p[2]) >= 0 || (p[2] == '.' && freak_pal_hex_digit(p[3]) >= 0)))
        return freak_pal_strtod_hex(p + 2, sign, end);
    static freak_pal_sbig num, den;
    num.used = 0;
    int kept = 0, scale = 0;
    bool any = false, dropped = false;
    for (bool fraction = false;; p++) {
        if (*p == '.' && !fraction) { fraction = true; continue; }
        if (*p < '0' || *p > '9') break;
        any = true;
        int digit = *p - '0';
        if (kept == 0 && digit == 0) { if (fraction) scale--; continue; }
        if (kept < 800) {
            freak_pal_sbig_mul_add(&num, 10, (uint32_t)digit);
            kept++;
            if (fraction) scale--;
        } else {
            if (digit) dropped = true;
            if (!fraction) scale++;
        }
    }
    /* No conversion: +0 like glibc, whatever sign came before. */
    if (!any) { if (end) *end = (char *)s; return 0.0; }
    p = freak_pal_exponent(p, 'e', &scale);
    if (end) *end = (char *)p;
    if (dropped) { freak_pal_sbig_mul_add(&num, 10, 1); scale--; }
    if (num.used == 0) return freak_pal_from_bits(sign);
    int magnitude = kept + (dropped ? 1 : 0) + scale; /* value < 10^magnitude */
    if (magnitude > 310) { freak_pal_errno = 68; return freak_pal_from_bits(sign | 0x7ff0000000000000ull); }
    if (magnitude < -330) { freak_pal_errno = 68; return freak_pal_from_bits(sign); }
    den.limb[0] = 1;
    den.used = 1;
    for (int i = 0; i < scale; i++) freak_pal_sbig_mul_add(&num, 10, 0);
    for (int i = 0; i < -scale; i++) freak_pal_sbig_mul_add(&den, 10, 0);
    /* Align so den <= num < 2 * den; then value = (num / den) * 2^exp2. */
    int exp2 = freak_pal_sbig_bits(&num) - freak_pal_sbig_bits(&den);
    if (exp2 > 0) freak_pal_sbig_shl(&den, exp2); else freak_pal_sbig_shl(&num, -exp2);
    if (freak_pal_sbig_cmp(&num, &den) < 0) { freak_pal_sbig_shl(&num, 1); exp2--; }
    uint64_t q = 0;
    for (int i = 0; i < 64; i++) {
        q <<= 1;
        if (freak_pal_sbig_cmp(&num, &den) >= 0) { freak_pal_sbig_sub(&num, &den); q |= 1; }
        freak_pal_sbig_shl(&num, 1);
    }
    return freak_pal_round(sign, q, exp2, num.used != 0);
}

/* The WASI environment, read once on first use: "NAME=value" strings. */
static char **freak_pal_environ;
static size_t freak_pal_environ_count;
static bool freak_pal_environ_loaded;

char *getenv(const char *name) {
    if (!freak_pal_environ_loaded) {
        freak_pal_environ_loaded = true;
        size_t count = 0, bytes = 0;
        if (freak_wasi_environ_sizes_get(&count, &bytes) == 0 && count) {
            char **list = malloc((count + 1) * sizeof(char *));
            char *strings = malloc(bytes ? bytes : 1);
            if (list && strings && freak_wasi_environ_get(list, strings) == 0) {
                freak_pal_environ = list;
                freak_pal_environ_count = count;
            } else {
                free(list);
                free(strings);
            }
        }
    }
    size_t length = strlen(name);
    if (!length) return NULL;
    for (size_t i = 0; i < length; i++) if (name[i] == '=') return NULL;
    for (size_t i = 0; i < freak_pal_environ_count; i++) {
        const char *entry = freak_pal_environ[i];
        if (strncmp(entry, name, length) == 0 && entry[length] == '=') return (char *)entry + length + 1;
    }
    return NULL;
}

/* ---- clocks and randomness --------------------------------------------- */

int clock_gettime(clockid_t clock, struct timespec *out) {
    uint64_t ns = 0;
    int code = freak_wasi_clock_time_get((uint32_t)clock, 1, &ns);
    if (code != 0) {
        freak_pal_errno = code;
        return -1;
    }
    out->tv_sec = (time_t)(ns / 1000000000u);
    out->tv_nsec = (long)(ns % 1000000000u);
    return 0;
}

time_t time(time_t *out) {
    struct timespec now;
    time_t seconds = clock_gettime(CLOCK_REALTIME, &now) == 0 ? now.tv_sec : (time_t)-1;
    if (out) *out = seconds;
    return seconds;
}

/* POSIX caps one getentropy call at 256 bytes (GETENTROPY_MAX) and fails
   larger requests with EIO; glibc and wasi-libc do the same. */
#define FREAK_PAL_GETENTROPY_MAX 256
int getentropy(void *buf, size_t len) {
    if (len > FREAK_PAL_GETENTROPY_MAX) {
        freak_pal_errno = EIO;
        return -1;
    }
    int code = len ? freak_wasi_random_get(buf, len) : 0;
    if (code != 0) {
        freak_pal_errno = code;
        return -1;
    }
    return 0;
}

/* ---- process ----------------------------------------------------------- */

static void (*freak_pal_exit_fns[32])(void);
static int freak_pal_exit_count;

int atexit(void (*fn)(void)) {
    if (freak_pal_exit_count == 32) return -1;
    freak_pal_exit_fns[freak_pal_exit_count++] = fn;
    return 0;
}

_Noreturn void _Exit(int code) { freak_wasi_proc_exit(code); }

_Noreturn void exit(int code) {
    while (freak_pal_exit_count) freak_pal_exit_fns[--freak_pal_exit_count]();
    fflush(freak_pal_stdout);
    freak_wasi_proc_exit(code);
}

/* A trap, like SIGABRT: buffered stdout is dropped and the host reports it. */
_Noreturn void abort(void) { __builtin_trap(); }

extern int freak_pal_user_main(int, char **) __asm__("main");

__attribute__((export_name("_start"))) void _start(void) {
    size_t argc = 0, bytes = 0;
    if (freak_wasi_args_sizes_get(&argc, &bytes) != 0) argc = bytes = 0;
    char **argv = malloc((argc + 1) * sizeof(char *));
    char *strings = malloc(bytes ? bytes : 1);
    if (!argv || !strings) _Exit(70);
    if (argc && freak_wasi_args_get(argv, strings) != 0) argc = 0;
    argv[argc] = NULL;
    exit(freak_pal_user_main((int)argc, argv));
}

/* ---- files: WASI preopens --------------------------------------------- */

/* WASI filetype and rights bits (wasi_snapshot_preview1). */
#define FREAK_WASI_FILETYPE_DIRECTORY 3
#define FREAK_WASI_FILETYPE_REGULAR_FILE 4
#define FREAK_WASI_LOOKUP_SYMLINK_FOLLOW 1
#define FREAK_WASI_PREOPEN_DIR 0
/* fdflags.nonblock: without it a FIFO with no writer blocks path_open, and
   fs::read never reaches its "not a regular file" check. */
#define FREAK_WASI_FDFLAG_NONBLOCK 4
/* fd_datasync, fd_write, fd_allocate, fd_filestat_set_size. */
#define FREAK_WASI_WRITE_RIGHTS ((1ull << 0) | (1ull << 6) | (1ull << 8) | (1ull << 22))

typedef struct { int fd; char *name; size_t length; } freak_pal_preopen;
static freak_pal_preopen *freak_pal_preopens;
static size_t freak_pal_preopen_count;
static bool freak_pal_preopens_loaded;

/* Hosts number preopened directories from fd 3 up with no gaps. Names are
   kept without "./" prefixes or trailing slashes, so "." becomes "". */
static void freak_pal_load_preopens(void) {
    if (freak_pal_preopens_loaded) return;
    freak_pal_preopens_loaded = true;
    for (int fd = 3;; fd++) {
        freak_pal_prestat stat;
        if (freak_wasi_fd_prestat_get(fd, &stat) != 0) break;
        if (stat.tag != FREAK_WASI_PREOPEN_DIR) continue;
        char *name = malloc((size_t)stat.name_len + 1);
        freak_pal_preopen *grown = realloc(freak_pal_preopens, (freak_pal_preopen_count + 1) * sizeof *grown);
        if (!name || !grown) {
            free(name);
            if (grown) freak_pal_preopens = grown;
            break;
        }
        freak_pal_preopens = grown;
        if (freak_wasi_fd_prestat_dir_name(fd, name, stat.name_len) != 0) {
            free(name);
            continue;
        }
        size_t length = stat.name_len;
        while (length && name[length - 1] == '\0') length--;
        while (length > 1 && name[length - 1] == '/') length--;
        char *start = name;
        while (length >= 2 && start[0] == '.' && start[1] == '/') { start += 2; length -= 2; }
        if (length == 1 && start[0] == '.') length = 0;
        memmove(name, start, length);
        name[length] = '\0';
        freak_pal_preopens[freak_pal_preopen_count++] = (freak_pal_preopen){fd, name, length};
    }
}

/* The preopen whose name is the longest whole-component prefix of path, and
   the rest of the path below it ("." for the directory itself). Absolute
   paths only match absolute preopens and relative paths relative ones. */
static int freak_pal_resolve(const char *path, const char **rest) {
    while (path[0] == '.' && path[1] == '/') {
        path += 2;
        while (*path == '/') path++;
    }
    if (path[0] == '.' && path[1] == '\0') path++;
    bool absolute = path[0] == '/';
    int best = -1;
    size_t best_length = 0;
    for (size_t i = 0; i < freak_pal_preopen_count; i++) {
        const freak_pal_preopen *p = &freak_pal_preopens[i];
        if ((p->length && p->name[0] == '/') != absolute) continue;
        size_t n = p->length;
        bool matches;
        if (n == 0 || (n == 1 && p->name[0] == '/')) matches = true; /* "." or "/" */
        else matches = strncmp(path, p->name, n) == 0 && (path[n] == '/' || path[n] == '\0');
        if (matches && (best < 0 || n > best_length)) {
            best = p->fd;
            best_length = n;
        }
    }
    if (best < 0) return -1;
    const char *below = path + best_length;
    while (*below == '/') below++;
    *rest = *below ? below : ".";
    return best;
}

int open(const char *path, int flags, ...) {
    if ((flags & 3) != O_RDONLY) {
        freak_pal_errno = EINVAL;
        return -1;
    }
    freak_pal_load_preopens();
    const char *rest = NULL;
    int dir = freak_pal_resolve(path, &rest);
    if (dir < 0) {
        freak_pal_errno = ENOTCAPABLE;
        return -1;
    }
    /* Ask for every right the directory passes on except the writing ones,
       as wasi-libc does for O_RDONLY: hosts open a file for writing when
       they are asked for, and a directory then fails with EISDIR. */
    freak_pal_fdstat dir_stat;
    int code = freak_wasi_fd_fdstat_get(dir, &dir_stat);
    int fd = -1;
    if (code == 0)
        code = freak_wasi_path_open(dir, FREAK_WASI_LOOKUP_SYMLINK_FOLLOW, rest, strlen(rest), 0,
                                    dir_stat.rights_inheriting & ~FREAK_WASI_WRITE_RIGHTS,
                                    dir_stat.rights_inheriting,
                                    (flags & O_NONBLOCK) ? FREAK_WASI_FDFLAG_NONBLOCK : 0, &fd);
    if (code != 0) {
        freak_pal_errno = code;
        return -1;
    }
    return fd;
}

ssize_t read(int fd, void *buf, size_t n) {
    freak_pal_iovec vec = {buf, n};
    size_t got = 0;
    int code = freak_wasi_fd_read(fd, &vec, 1, &got);
    if (code != 0) {
        freak_pal_errno = code;
        return -1;
    }
    return (ssize_t)got;
}

int close(int fd) {
    int code = freak_wasi_fd_close(fd);
    if (code != 0) {
        freak_pal_errno = code;
        return -1;
    }
    return 0;
}

int fstat(int fd, struct stat *st) {
    freak_pal_filestat info;
    int code = freak_wasi_fd_filestat_get(fd, &info);
    if (code != 0) {
        freak_pal_errno = code;
        return -1;
    }
    st->st_size = info.size > (uint64_t)INT64_MAX ? INT64_MAX : (int64_t)info.size;
    st->st_mode = info.filetype == FREAK_WASI_FILETYPE_REGULAR_FILE ? S_IFREG
                : info.filetype == FREAK_WASI_FILETYPE_DIRECTORY ? S_IFDIR : 0;
    return 0;
}

static bool freak_pal_read_mode(const char *mode) {
    return mode && mode[0] == 'r' && (mode[1] == '\0' || (mode[1] == 'b' && mode[2] == '\0'));
}

FILE *fdopen(int fd, const char *mode) {
    if (fd < 0 || !freak_pal_read_mode(mode)) {
        freak_pal_errno = EINVAL;
        return NULL;
    }
    FILE *f = malloc(sizeof *f);
    if (!f) {
        freak_pal_errno = ENOMEM;
        return NULL;
    }
    f->fd = fd;
    f->buffered = false;
    f->failed = false;
    f->at_end = false;
    f->used = 0;
    return f;
}

FILE *fopen(const char *path, const char *mode) {
    if (!freak_pal_read_mode(mode)) {
        freak_pal_errno = EINVAL;
        return NULL;
    }
    int fd = open(path, O_RDONLY);
    if (fd < 0) return NULL;
    FILE *f = fdopen(fd, mode);
    if (!f) close(fd);
    return f;
}

size_t fread(void *b, size_t s, size_t n, FILE *f) {
    if (!s || !n) return 0;
    if (n > SIZE_MAX / s) {
        f->failed = true;
        return 0;
    }
    size_t want = s * n, got = 0;
    while (got < want) {
        ssize_t step = read(f->fd, (char *)b + got, want - got);
        if (step < 0) {
            if (freak_pal_errno == EINTR) continue;
            f->failed = true;
            break;
        }
        if (step == 0) {
            f->at_end = true;
            break;
        }
        got += (size_t)step;
    }
    return got / s;
}

int fgetc(FILE *f) {
    unsigned char c;
    return fread(&c, 1, 1, f) == 1 ? c : EOF;
}

int fseek(FILE *f, long offset, int whence) {
    if (f->buffered) fflush(f);
    uint64_t position = 0;
    int code = freak_wasi_fd_seek(f->fd, offset, (uint32_t)whence, &position);
    if (code != 0) {
        freak_pal_errno = code;
        return -1;
    }
    f->at_end = false;
    return 0;
}

long ftell(FILE *f) {
    uint64_t position = 0;
    int code = freak_wasi_fd_seek(f->fd, 0, SEEK_CUR, &position);
    if (code != 0) {
        freak_pal_errno = code;
        return -1;
    }
    if (position > (uint64_t)LONG_MAX) {
        freak_pal_errno = EOVERFLOW;
        return -1;
    }
    return (long)(position + (f->buffered ? f->used : 0));
}

int ferror(FILE *f) { return f->failed; }
int feof(FILE *f) { return f->at_end; }

int fclose(FILE *f) {
    if (f == freak_pal_stdout || f == freak_pal_stderr || f == freak_pal_stdin) return fflush(f);
    int result = close(f->fd);
    free(f);
    return result;
}

/* ---- compiler-rt ------------------------------------------------------- */

/* i64 overflow checks lower to a 128-bit multiply on wasm32. */
typedef __int128 freak_pal_ti;
freak_pal_ti __multi3(freak_pal_ti a, freak_pal_ti b) {
    uint64_t al = (uint64_t)a, ah = (uint64_t)(a >> 64), bl = (uint64_t)b, bh = (uint64_t)(b >> 64);
    uint64_t a0 = al & 0xffffffffu, a1 = al >> 32, b0 = bl & 0xffffffffu, b1 = bl >> 32;
    uint64_t p00 = a0 * b0, p01 = a0 * b1, p10 = a1 * b0, p11 = a1 * b1;
    uint64_t mid = (p00 >> 32) + (p01 & 0xffffffffu) + (p10 & 0xffffffffu);
    uint64_t lo = (p00 & 0xffffffffu) | (mid << 32);
    uint64_t hi = p11 + (p01 >> 32) + (p10 >> 32) + (mid >> 32) + al * bh + ah * bl;
    return (freak_pal_ti)(((unsigned __int128)hi << 64) | lo);
}
