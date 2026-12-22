/* Test library for tests/v3_ffi.py: C code that calls back into FREAK
 * through @extern_callback tasks, and hands out C function pointers. */
#include <stddef.h>
#include <stdint.h>

#ifdef _WIN32
#define CB_API __declspec(dllexport)
#else
#define CB_API __attribute__((visibility("default")))
#endif

typedef int (*cb_binary)(int, int);

CB_API int cb_apply(cb_binary f, int a, int b) { return f(a, b); }

/* An event loop in miniature: the callback gets its state back as a pointer. */
CB_API int cb_pump(int (*on_event)(void *user, unsigned int message, uintptr_t wparam, intptr_t lparam),
                   void *user, int count) {
    int handled = 0;
    for (int i = 0; i < count; i++) handled += on_event(user, 0x100u + (unsigned)i, (uintptr_t)i * 2, -(intptr_t)i);
    return handled;
}

/* A registration struct holding the callback, like WNDCLASSEXW. */
typedef struct {
    unsigned int size;
    unsigned int style;
    int (*proc)(int);
    void *extra;
} cb_class;
CB_API int cb_dispatch(const cb_class *k, int message) { return k->proc(message) + (int)k->style; }

/* Every narrow width (plain char in ASCII: its signedness is the platform's), in and out. `long long` additions make the C compiler
 * use the full register, so a result that was not extended shows. */
CB_API int64_t cb_widths(char (*ch)(char), unsigned char (*u8)(unsigned char),
                         short (*s16)(short), unsigned short (*u16)(unsigned short),
                         _Bool (*flag)(_Bool), unsigned int (*u32)(unsigned int)) {
    int64_t sum = ch(65);
    sum = sum * 1000 + u8(250);
    sum = sum * 1000 + s16(-300);
    sum = sum * 100000 + u16(65535);
    sum = sum * 10 + flag(0);
    return sum + (int64_t)u32(4000000000u);
}
CB_API double cb_floats(float (*f)(float), double (*d)(double, int)) { return f(1.5f) + d(0.25, 3); }

/* More arguments than any register convention has. */
CB_API double cb_many(double (*f)(int, double, int64_t, float, int, double, int64_t, float, int, int, double, double)) {
    return f(1, 2.0, 3, 4.0f, 5, 6.0, 7, 8.0f, 9, 10, 11.0, 12.0);
}

static int cb_sub(int a, int b) { return a - b; }
static int cb_mul(int a, int b) { return a * b; }
CB_API cb_binary cb_pick(int which) { return which == 0 ? cb_sub : cb_mul; }
CB_API int cb_is_sub(cb_binary f) { return f == cb_sub; }

CB_API void cb_notify(void (*f)(void)) { f(); f(); }
CB_API const char *cb_name(const char *(*f)(const char *), const char *s) { return f(s); }
