#ifdef _WIN32
/* FileIdInfo preserves the full 128-bit held-file identity. LLVM-MinGW's
   default targets Windows 7, which hides that Windows 8 SDK interface. */
#ifndef _WIN32_WINNT
#define _WIN32_WINNT 0x0602
#elif _WIN32_WINNT < 0x0602
#error "FREAK checked filesystem requires _WIN32_WINNT >= 0x0602 (Windows 8)"
#endif
#endif
#ifdef __APPLE__
/* Checked directory walks require Darwin's real no-follow and BSD locking
   interfaces even when the shared runtime also requests POSIX declarations. */
#define _DARWIN_C_SOURCE 1
#endif
#ifndef _WIN32
#ifndef _POSIX_C_SOURCE
#define _POSIX_C_SOURCE 200809L
#endif
#ifndef _DEFAULT_SOURCE
#define _DEFAULT_SOURCE 1
#endif
#endif

#define FREAK_RUNTIME_IMPL 1
#include "freak_runtime.h"

/* Amalgamated consumers may have included the public header before the
 * implementation. Its include guard then leaves the consumer fast-path
 * macros active, so clear those aliases before defining the ABI symbols.
 * Keep this list in sync with the FREAK_RUNTIME_IMPL guards in the header. */
#undef freak_word_lit
#undef freak_word_replace_owned
#undef freak_word_release_owned
#undef freak_word_eq
#undef freak_word_length
#undef freak_word_starts_with
#undef freak_word_ends_with
#undef freak_word_byte_at
#undef freak_array_get
#undef freak_array_get_int
#undef freak_word_char_at
#undef freak_array_len

#include <inttypes.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <stdatomic.h>
#include <string.h>
#include <errno.h>
#include <limits.h>
#include <time.h>
#include <wchar.h>
#include <math.h>
#include <sys/stat.h>
#include <fcntl.h>
#if !defined(_WIN32) && !defined(__wasm__)
#include <sys/mman.h>
#endif

#ifdef _WIN32
#include <winsock2.h>
#include <ws2tcpip.h>
#pragma comment(lib, "ws2_32.lib")
#include <windows.h>
#include <corecrt_startup.h>
#include <io.h>
#include <direct.h>
#else
#include <sys/time.h>
#include <sys/wait.h>
#include <unistd.h>
#include <dirent.h>
#include <poll.h>
#include <signal.h>
#define _strdup strdup
#endif
#ifdef __APPLE__
#include <mach-o/dyld.h>
#endif

static int64_t freak_normalize_process_status(int status) {
#ifdef _WIN32
    return (int64_t)status;
#else
    if (status == -1) return -1;
    if (WIFEXITED(status)) return (int64_t)WEXITSTATUS(status);
    if (WIFSIGNALED(status)) return (int64_t)(128 + WTERMSIG(status));
    return (int64_t)status;
#endif
}

/* runtime bootstrap globals (set by generated main) */
int freak_argc = 0;
char** freak_argv = NULL;

#ifdef _WIN32
/* Generated C seeds still assign the narrow CRT argv directly. Decode the
   UCRT's own wide argument vector at first access, preserving its quote and
   wildcard rules. CRT-like borrowed views remain valid through exit callbacks;
   the bounded, reachable snapshot is reclaimed by the OS at process teardown. */
static INIT_ONCE freak_args_windows_once = INIT_ONCE_STATIC_INIT;
static char **freak_args_windows_snapshot = NULL;
static int freak_args_windows_count = 0;

static void freak_args_windows_free(char **arguments, int count) {
    if (!arguments) return;
    for (int i = 0; i < count; ++i) free(arguments[i]);
    free(arguments);
}

static _Noreturn void freak_args_windows_fail(char **staged, int count,
                                             const char *reason) {
    freak_args_windows_free(staged, count);
    fprintf(stderr, "FREAK: %s\n", reason);
    fflush(stderr);
    /* This initializer has not published a usable argument snapshot. User
       exit callbacks could reenter INIT_ONCE and wait on this same thread. */
    _Exit(1);
}

static BOOL CALLBACK freak_args_windows_initialize(PINIT_ONCE once, PVOID parameter,
                                                   PVOID *context) {
    (void)once; (void)parameter; (void)context;
    if (_configure_wide_argv(_crt_argv_unexpanded_arguments) != 0)
        freak_args_windows_fail(NULL, 0, "could not decode Unicode argument vector");
    int count = __argc;
    wchar_t **wide = __wargv;
    if (count < 1 || !wide || (size_t)count > SIZE_MAX / sizeof(char *) - 1)
        freak_args_windows_fail(NULL, 0, "invalid Unicode argument vector");
    char **staged = calloc((size_t)count + 1, sizeof(char *));
    if (!staged) freak_args_windows_fail(NULL, 0, "out of memory decoding arguments");
    for (int i = 0; i < count; ++i) {
        int length = wide[i] ? WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS,
            wide[i], -1, NULL, 0, NULL, NULL) : 0;
        if (length < 1)
            freak_args_windows_fail(staged, count, "argument is not valid Unicode");
        staged[i] = malloc((size_t)length);
        if (!staged[i])
            freak_args_windows_fail(staged, count, "out of memory decoding arguments");
        if (WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, wide[i], -1,
                               staged[i], length, NULL, NULL) != length)
            freak_args_windows_fail(staged, count, "could not encode Unicode argument");
    }
    freak_args_windows_snapshot = staged;
    freak_args_windows_count = count;
    freak_argc = freak_args_windows_count;
    freak_argv = freak_args_windows_snapshot;
    return TRUE;
}

static void freak_args_windows_prepare(void) {
    if (!InitOnceExecuteOnce(&freak_args_windows_once,
                            freak_args_windows_initialize, NULL, NULL))
        freak_args_windows_fail(NULL, 0, "could not initialize Unicode arguments");
}
#endif

int64_t freak_args_count(void) {
#ifdef _WIN32
    freak_args_windows_prepare();
#endif
    return (int64_t)freak_argc;
}

freak_word freak_arg(int64_t index) {
#ifdef _WIN32
    freak_args_windows_prepare();
#endif
    if (index < 0 || index >= freak_argc) {
        freak_panic(freak_word_lit("Argument index out of bounds"));
    }
    return freak_word_lit(freak_argv[index]);
}

bool freak_process_platform_is_windows(void) {
#ifdef _WIN32
    return true;
#else
    return false;
#endif
}

bool freak_process_stdout_is_terminal(void) {
#ifdef _WIN32
    int descriptor=_fileno(stdout);
    if (descriptor < 0) return false;
    intptr_t raw=_get_osfhandle(descriptor);
    if (raw == -1 || raw == -2) return false;
    DWORD mode=0;
    return GetConsoleMode((HANDLE)raw,&mode) != 0;
#else
    return isatty(fileno(stdout)) != 0;
#endif
}

freak_word freak_process_platform_name(void) {
#ifdef _WIN32
    return freak_word_lit("windows");
#elif defined(__APPLE__)
    return freak_word_lit("macos");
#elif defined(__linux__)
    return freak_word_lit("linux");
#else
    return freak_word_lit("unknown");
#endif
}

freak_word freak_process_executable_path(void) {
#ifdef _WIN32
    DWORD capacity = 256;
    while (capacity <= 1048576) {
        wchar_t *wide = malloc((size_t)capacity * sizeof(*wide));
        if (!wide) freak_panic(freak_word_lit("out of memory resolving executable"));
        DWORD length = GetModuleFileNameW(NULL, wide, capacity);
        if (length && length < capacity) {
            int bytes = WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, wide,
                    (int)length, NULL, 0, NULL, NULL);
            if (!bytes) { free(wide); return freak_word_lit(""); }
            char *path = malloc((size_t)bytes + 1);
            if (!path) { free(wide); freak_panic(freak_word_lit("out of memory resolving executable")); }
            if (WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, wide,
                    (int)length, path, bytes, NULL, NULL) != bytes) {
                free(path); free(wide); return freak_word_lit("");
            }
            free(wide); path[bytes] = '\0';
            return freak_word_own(path, (size_t)bytes);
        }
        free(wide);
        if (!length) return freak_word_lit("");
        capacity *= 2;
    }
    return freak_word_lit("");
#elif defined(__APPLE__)
    uint32_t capacity = 0;
    (void)_NSGetExecutablePath(NULL, &capacity);
    if (!capacity || capacity > 1048576) return freak_word_lit("");
    char *path = malloc(capacity);
    if (!path) freak_panic(freak_word_lit("out of memory resolving executable"));
    if (_NSGetExecutablePath(path, &capacity) != 0) { free(path); return freak_word_lit(""); }
    char *resolved = realpath(path, NULL);
    free(path);
    if (!resolved) return freak_word_lit("");
    return freak_word_own(resolved, strlen(resolved));
#elif defined(__linux__)
    size_t capacity = 256;
    while (capacity <= 1048576) {
        char *path = malloc(capacity + 1);
        if (!path) freak_panic(freak_word_lit("out of memory resolving executable"));
        ssize_t length = readlink("/proc/self/exe", path, capacity);
        if (length >= 0 && (size_t)length < capacity) {
            path[length] = '\0';
            return freak_word_own(path, (size_t)length);
        }
        free(path);
        if (length < 0) return freak_word_lit("");
        capacity *= 2;
    }
    return freak_word_lit("");
#else
    return freak_word_lit("");
#endif
}

/* ------------------------------------------------------------------ */
/*  word helpers                                                      */
/* ------------------------------------------------------------------ */

#ifdef FREAK_WORD_CONCAT_AUDIT
static size_t freak_concat_audit_concat_calls = 0;
static size_t freak_concat_audit_append_calls = 0;
static size_t freak_concat_audit_allocations = 0;
static size_t freak_concat_audit_growths = 0;
static size_t freak_concat_audit_copied_bytes = 0;
static bool freak_concat_audit_registered = false;

/**
 * Reports string concatenation audit statistics at process exit.
 */
static void freak_concat_audit_at_exit(void) {
    fprintf(stderr,
            "FREAK concat audit: concat_calls=%llu append_calls=%llu allocations=%llu growths=%llu copied_bytes=%llu\n",
            (unsigned long long)freak_concat_audit_concat_calls,
            (unsigned long long)freak_concat_audit_append_calls,
            (unsigned long long)freak_concat_audit_allocations,
            (unsigned long long)freak_concat_audit_growths,
            (unsigned long long)freak_concat_audit_copied_bytes);
}

/**
 * Registers the concatenation audit cleanup handler.
 *
 * Terminates the process if the handler cannot be registered.
 */
static void freak_concat_audit_ensure_registered(void) {
    if (freak_concat_audit_registered) return;
    if (atexit(freak_concat_audit_at_exit) != 0) {
        fprintf(stderr, "FREAK: could not register concat audit\n");
        exit(1);
    }
    freak_concat_audit_registered = true;
}

static void freak_concat_audit_concat(size_t copied_bytes) {
    freak_concat_audit_ensure_registered();
    freak_concat_audit_concat_calls += 1;
    freak_concat_audit_allocations += 1;
    freak_concat_audit_copied_bytes += copied_bytes;
}

static void freak_concat_audit_append(size_t copied_bytes) {
    freak_concat_audit_ensure_registered();
    freak_concat_audit_append_calls += 1;
    freak_concat_audit_copied_bytes += copied_bytes;
}

/**
 * Records concatenation growth, allocation, and copied-byte audit counts.
 */
static void freak_concat_audit_growth(size_t copied_bytes, bool allocated) {
    freak_concat_audit_growths += 1;
    if (allocated) freak_concat_audit_allocations += 1;
    freak_concat_audit_copied_bytes += copied_bytes;
}
#else
static void freak_concat_audit_concat(size_t copied_bytes) { (void)copied_bytes; }
static void freak_concat_audit_append(size_t copied_bytes) { (void)copied_bytes; }
static void freak_concat_audit_growth(size_t copied_bytes, bool allocated) {
    (void)copied_bytes;
    (void)allocated;
}
#endif

/* Capacity is an implementation detail: freak_word's public layout remains
   unchanged. Only buffers produced by the append helper enter this registry,
   and every freeing path removes them before the address can be reused. */
typedef struct freak_c_append_buffer {
    void* pointer;
    size_t capacity;
    struct freak_c_append_buffer* next;
} freak_c_append_buffer;

static freak_c_append_buffer** freak_c_append_buckets = NULL;
static size_t freak_c_append_bucket_count = 0;
static size_t freak_c_append_count = 0;
/* Cap retained append-tracking spare nodes to bound peak idle memory,
 * matching FREAK_LLVM_OWNED_SPARE_MAX (4096). */
#define FREAK_C_APPEND_SPARE_MAX 4096u
static freak_c_append_buffer* freak_c_append_free_list = NULL;
static size_t freak_c_append_free_count = 0;

static size_t freak_c_append_bucket(void* pointer, size_t bucket_count) {
    uint64_t value = (uint64_t)(uintptr_t)pointer;
    value ^= value >> 33;
    value *= UINT64_C(0xff51afd7ed558ccd);
    value ^= value >> 33;
    return (size_t)(value & (uint64_t)(bucket_count - 1));
}

/**
 * Resizes the concatenation append-buffer registry and reassigns registered buffers to the new buckets.
 *
 * @param new_bucket_count Number of buckets in the resized registry.
 */
static void freak_c_append_resize(size_t new_bucket_count) {
    freak_c_append_buffer** resized = (freak_c_append_buffer**)calloc(
        new_bucket_count, sizeof(*resized));
    if (!resized) {
        fprintf(stderr, "FREAK: out of memory growing concat capacity registry\n");
        exit(1);
    }
    for (size_t bucket = 0; bucket < freak_c_append_bucket_count; bucket++) {
        freak_c_append_buffer* current = freak_c_append_buckets[bucket];
        while (current) {
            freak_c_append_buffer* next = current->next;
            size_t target = freak_c_append_bucket(current->pointer, new_bucket_count);
            current->next = resized[target];
            resized[target] = current;
            current = next;
        }
    }
    free(freak_c_append_buckets);
    freak_c_append_buckets = resized;
    freak_c_append_bucket_count = new_bucket_count;
}

/**
 * Ensures that the append-tracking table has capacity for another entry.
 */
static void freak_c_append_ensure_capacity(void) {
    if (freak_c_append_bucket_count == 0) {
        freak_c_append_resize(64);
    } else if ((freak_c_append_count + 1) * 4 >= freak_c_append_bucket_count * 3) {
        freak_c_append_resize(freak_c_append_bucket_count * 2);
    }
}

/**
 * Finds the append-buffer record associated with a pointer.
 *
 * @param pointer Pointer to the append buffer.
 * @return The associated append-buffer record, or NULL if no record exists.
 */
static freak_c_append_buffer* freak_c_append_find(void* pointer) {
    if (!pointer || freak_c_append_bucket_count == 0) return NULL;
    size_t bucket = freak_c_append_bucket(pointer, freak_c_append_bucket_count);
    freak_c_append_buffer* current = freak_c_append_buckets[bucket];
    while (current) {
        if (current->pointer == pointer) return current;
        current = current->next;
    }
    return NULL;
}

/**
 * Records an append buffer and its capacity for capacity tracking.
 *
 * @param pointer Buffer pointer to track.
 * @param capacity Buffer capacity in bytes.
 * @return The newly created tracking record.
 */
static freak_c_append_buffer* freak_c_append_track(void* pointer, size_t capacity) {
    freak_c_append_ensure_capacity();
    freak_c_append_buffer* tracked = freak_c_append_free_list;
    if (tracked) {
        freak_c_append_free_list = tracked->next;
        freak_c_append_free_count -= 1;
    } else {
        tracked = (freak_c_append_buffer*)malloc(sizeof(*tracked));
        if (!tracked) {
            fprintf(stderr, "FREAK: out of memory tracking concat capacity\n");
            exit(1);
        }
    }
    size_t bucket = freak_c_append_bucket(pointer, freak_c_append_bucket_count);
    tracked->pointer = pointer;
    tracked->capacity = capacity;
    tracked->next = freak_c_append_buckets[bucket];
    freak_c_append_buckets[bucket] = tracked;
    freak_c_append_count += 1;
    return tracked;
}

/**
 * Updates the tracked pointer and its registry placement.
 *
 * @param tracked Append buffer whose pointer is being updated.
 * @param pointer New pointer value to track.
 */
static void freak_c_append_repoint(freak_c_append_buffer* tracked, void* pointer) {
    if (!tracked || tracked->pointer == pointer) return;
    size_t old_bucket = freak_c_append_bucket(tracked->pointer, freak_c_append_bucket_count);
    freak_c_append_buffer** link = &freak_c_append_buckets[old_bucket];
    while (*link && *link != tracked) link = &(*link)->next;
    if (*link == tracked) *link = tracked->next;
    tracked->pointer = pointer;
    size_t new_bucket = freak_c_append_bucket(pointer, freak_c_append_bucket_count);
    tracked->next = freak_c_append_buckets[new_bucket];
    freak_c_append_buckets[new_bucket] = tracked;
}

/**
 * Removes an append buffer from tracking.
 *
 * @param pointer Buffer pointer to remove from the tracking registry.
 */
static void freak_c_append_untrack(void* pointer) {
    if (!pointer || freak_c_append_bucket_count == 0) return;
    size_t bucket = freak_c_append_bucket(pointer, freak_c_append_bucket_count);
    freak_c_append_buffer** link = &freak_c_append_buckets[bucket];
    while (*link) {
        freak_c_append_buffer* tracked = *link;
        if (tracked->pointer == pointer) {
            *link = tracked->next;
            if (freak_c_append_free_count < FREAK_C_APPEND_SPARE_MAX) {
                tracked->next = freak_c_append_free_list;
                freak_c_append_free_list = tracked;
                freak_c_append_free_count += 1;
            } else {
                free(tracked);
            }
            freak_c_append_count -= 1;
            return;
        }
        link = &tracked->next;
    }
}

/**
 * Calculates a buffer capacity that accommodates the required size.
 * @param required Minimum capacity needed.
 * @returns A capacity greater than or equal to required.
 */
static size_t freak_word_append_capacity(size_t required) {
    size_t capacity = 16;
    while (capacity < required) {
        if (capacity > SIZE_MAX / 2) return required;
        capacity *= 2;
    }
    return capacity;
}

/**
 * Calculates the allocation size required to concatenate two strings.
 *
 * @param left_length Length of the left string.
 * @param right_length Length of the right string.
 * @param operation Operation name used in the overflow diagnostic.
 * @return Combined string length including the null terminator.
 */
static size_t freak_word_concat_required(
        size_t left_length, size_t right_length, const char* operation) {
    if (left_length == SIZE_MAX || right_length > SIZE_MAX - 1 - left_length) {
        fprintf(stderr, "FREAK: %s size overflow\n", operation);
        exit(1);
    }
    return left_length + right_length + 1;
}

#ifdef FREAK_WORD_FOUNDATION_AUDIT
static size_t freak_word_foundation_repeat_calls = 0;
static size_t freak_word_foundation_repeat_allocations = 0;
static size_t freak_word_foundation_repeat_copied_bytes = 0;
static size_t freak_word_foundation_builder_creations = 0;
static size_t freak_word_foundation_builder_allocations = 0;
static size_t freak_word_foundation_builder_growths = 0;
static size_t freak_word_foundation_builder_copied_bytes = 0;
static size_t freak_word_foundation_builder_finishes = 0;
static size_t freak_word_foundation_builder_discards = 0;
static size_t freak_word_foundation_byte_buffer_creations = 0;
static size_t freak_word_foundation_byte_buffer_allocations = 0;
static size_t freak_word_foundation_byte_buffer_growths = 0;
static size_t freak_word_foundation_byte_buffer_copied_bytes = 0;
static size_t freak_word_foundation_byte_buffer_releases = 0;
static bool freak_word_foundation_byte_buffer_used = false;
static bool freak_word_foundation_audit_registered = false;
static bool freak_word_foundation_audit_emitted = false;

static void freak_word_foundation_audit_emit(void) {
    if (freak_word_foundation_audit_emitted) return;
    freak_word_foundation_audit_emitted = true;
    fprintf(stderr,
            "FREAK_RUNTIME_STATS {\"schema\":\"freak-v3-runtime-stats-v1\",\"source\":\"freak-v3-runtime\",\"counters\":{\"word_repeat_calls\":%llu,\"word_repeat_allocations\":%llu,\"word_repeat_copied_bytes\":%llu,\"word_builder_creations\":%llu,\"word_builder_allocations\":%llu,\"word_builder_growths\":%llu,\"word_builder_copied_bytes\":%llu,\"word_builder_finishes\":%llu,\"word_builder_discards\":%llu",
            (unsigned long long)freak_word_foundation_repeat_calls,
            (unsigned long long)freak_word_foundation_repeat_allocations,
            (unsigned long long)freak_word_foundation_repeat_copied_bytes,
            (unsigned long long)freak_word_foundation_builder_creations,
            (unsigned long long)freak_word_foundation_builder_allocations,
            (unsigned long long)freak_word_foundation_builder_growths,
            (unsigned long long)freak_word_foundation_builder_copied_bytes,
            (unsigned long long)freak_word_foundation_builder_finishes,
            (unsigned long long)freak_word_foundation_builder_discards);
    if (freak_word_foundation_byte_buffer_used) {
        fprintf(stderr,
                ",\"byte_buffer_creations\":%llu,\"byte_buffer_allocations\":%llu,\"byte_buffer_growths\":%llu,\"byte_buffer_copied_bytes\":%llu,\"byte_buffer_releases\":%llu",
                (unsigned long long)freak_word_foundation_byte_buffer_creations,
                (unsigned long long)freak_word_foundation_byte_buffer_allocations,
                (unsigned long long)freak_word_foundation_byte_buffer_growths,
                (unsigned long long)freak_word_foundation_byte_buffer_copied_bytes,
                (unsigned long long)freak_word_foundation_byte_buffer_releases);
    }
    fprintf(stderr, "}}\n");
    fflush(stderr);
}

static void freak_word_foundation_audit_at_exit(void) {
    freak_word_foundation_audit_emit();
}

static void freak_word_foundation_audit_ensure_registered(void) {
    if (freak_word_foundation_audit_registered) return;
    if (atexit(freak_word_foundation_audit_at_exit) != 0) {
        fprintf(stderr, "FREAK: could not register word foundation audit\n");
        exit(1);
    }
    freak_word_foundation_audit_registered = true;
}

static void freak_word_foundation_audit_repeat(size_t copied_bytes) {
    freak_word_foundation_audit_ensure_registered();
    freak_word_foundation_repeat_calls += 1;
    if (copied_bytes > 0) freak_word_foundation_repeat_allocations += 1;
    freak_word_foundation_repeat_copied_bytes += copied_bytes;
}

static void freak_word_foundation_audit_builder_create(void) {
    freak_word_foundation_audit_ensure_registered();
    freak_word_foundation_builder_creations += 1;
}

static void freak_word_foundation_audit_builder_allocation(
        size_t copied_bytes, bool growth) {
    freak_word_foundation_builder_allocations += 1;
    if (growth) freak_word_foundation_builder_growths += 1;
    freak_word_foundation_builder_copied_bytes += copied_bytes;
}

static void freak_word_foundation_audit_builder_append(size_t copied_bytes) {
    freak_word_foundation_builder_copied_bytes += copied_bytes;
}

static void freak_word_foundation_audit_builder_finish(void) {
    freak_word_foundation_builder_finishes += 1;
}

static void freak_word_foundation_audit_builder_discard(void) {
    freak_word_foundation_builder_discards += 1;
}

static void freak_word_foundation_audit_byte_buffer_create(void) {
    freak_word_foundation_audit_ensure_registered();
    freak_word_foundation_byte_buffer_used = true;
    freak_word_foundation_byte_buffer_creations += 1;
}

static void freak_word_foundation_audit_byte_buffer_allocation(
        size_t copied_bytes, bool growth) {
    freak_word_foundation_byte_buffer_allocations += 1;
    if (growth) freak_word_foundation_byte_buffer_growths += 1;
    freak_word_foundation_byte_buffer_copied_bytes += copied_bytes;
}

static void freak_word_foundation_audit_byte_buffer_copy(size_t copied_bytes) {
    freak_word_foundation_byte_buffer_copied_bytes += copied_bytes;
}

static void freak_word_foundation_audit_byte_buffer_release(void) {
    freak_word_foundation_byte_buffer_releases += 1;
}
#else
static void freak_word_foundation_audit_emit(void) {}
static void freak_word_foundation_audit_repeat(size_t copied_bytes) {
    (void)copied_bytes;
}
static void freak_word_foundation_audit_builder_create(void) {}
static void freak_word_foundation_audit_builder_allocation(
        size_t copied_bytes, bool growth) {
    (void)copied_bytes;
    (void)growth;
}
static void freak_word_foundation_audit_builder_append(size_t copied_bytes) {
    (void)copied_bytes;
}
static void freak_word_foundation_audit_builder_finish(void) {}
static void freak_word_foundation_audit_builder_discard(void) {}
static void freak_word_foundation_audit_byte_buffer_create(void) {}
static void freak_word_foundation_audit_byte_buffer_allocation(
        size_t copied_bytes, bool growth) {
    (void)copied_bytes;
    (void)growth;
}
static void freak_word_foundation_audit_byte_buffer_copy(size_t copied_bytes) {
    (void)copied_bytes;
}
static void freak_word_foundation_audit_byte_buffer_release(void) {}
#endif

#ifdef FREAK_C_RUNTIME_OWNERSHIP_AUDIT
static size_t freak_c_owned_word_count = 0;
static bool freak_c_ownership_audit_registered = false;
static atomic_flag freak_c_ownership_audit_lock = ATOMIC_FLAG_INIT;

static void freak_c_ownership_audit_lock_acquire(void) {
    while (atomic_flag_test_and_set_explicit(
            &freak_c_ownership_audit_lock, memory_order_acquire)) {
    }
}

static void freak_c_ownership_audit_lock_release(void) {
    atomic_flag_clear_explicit(&freak_c_ownership_audit_lock, memory_order_release);
}

/**
 * Reports unreleased C-owned word allocations at process exit and terminates
 * with status 87 when any remain.
 */
static void freak_c_ownership_audit_at_exit(void) {
    freak_c_ownership_audit_lock_acquire();
    size_t outstanding = freak_c_owned_word_count;
    freak_c_ownership_audit_lock_release();
    if (outstanding != 0) {
        freak_word_foundation_audit_emit();
        fprintf(stderr,
                "FREAK: C ownership audit found %llu unreleased word allocation(s)\n",
                (unsigned long long)outstanding);
        fflush(stderr);
        _Exit(87);
    }
}

static void freak_c_ownership_audit_acquire(void) {
    freak_c_ownership_audit_lock_acquire();
    if (!freak_c_ownership_audit_registered) {
        if (atexit(freak_c_ownership_audit_at_exit) != 0) {
            freak_c_ownership_audit_lock_release();
            fprintf(stderr, "FREAK: could not register C ownership audit\n");
            exit(1);
        }
        freak_c_ownership_audit_registered = true;
    }
    freak_c_owned_word_count += 1;
    freak_c_ownership_audit_lock_release();
}

/**
 * Records release of a C-owned word; fails if no allocation is tracked.
 */
static void freak_c_ownership_audit_release(void) {
    freak_c_ownership_audit_lock_acquire();
    if (freak_c_owned_word_count == 0) {
        freak_c_ownership_audit_lock_release();
        freak_word_foundation_audit_emit();
        fprintf(stderr, "FREAK: C ownership audit observed an untracked release\n");
        fflush(stderr);
        _Exit(88);
    }
    freak_c_owned_word_count -= 1;
    freak_c_ownership_audit_lock_release();
}
#else
static void freak_c_ownership_audit_acquire(void) {}
static void freak_c_ownership_audit_release(void) {}
#endif

/**
 * Creates a non-owning word from a null-terminated string literal.
 * @param s Null-terminated string to represent.
 * @returns A word referencing `s` without taking ownership.
 */
freak_word freak_word_lit(const char* s) {
    size_t len = strlen(s);
    freak_word w;
    w.data       = s;
    w.length     = len;
    w.char_count = len;   /* ASCII assumption for now */
    w.heap       = false;
    w.borrowed   = false;
    return w;
}

/**
 * Creates an owned word from a character buffer.
 * @param s Character buffer to associate with the word.
 * @param len Number of bytes in the character buffer.
 * @return An owned word containing the buffer and its length.
 */
freak_word freak_word_own(char* s, size_t len) {
    freak_word w;
    w.data       = s;
    w.length     = len;
    w.char_count = len;
    w.heap       = true;
    w.borrowed   = false;
    freak_c_ownership_audit_acquire();
    return w;
}

/*
 * 4-class unique-ownership small-word slab allocator in one contiguous virtual
 * reservation on 64-bit native hosts (falls back cleanly to malloc on 32-bit,
 * WASI/wasm32, AddressSanitizer builds, or if reservation fails).
 *
 * Preserves unique-pointer ownership across C/LLVM runtime APIs, strict-aliasing
 * safety (memcpy freelist links), and C11 atomic thread-safety.
 *
 * Named slab layout constants (all derived together; update the class table
 * below if any size class or reservation changes):
 * - FREAK_SLAB_CLASS_COUNT (4): power-of-two block classes 32B/64B/128B/256B.
 *   Each block holds full payload + NUL (no header overhead) and is >= sizeof(void*)
 *   so free blocks store intrusive freelist links via memcpy.
 * - FREAK_SLAB_C0..C3_BYTES (32/16/16/16 MiB = 80 MiB total virtual space):
 *   sized so self-hosting (741 KB source, ~250K live AST/token small words)
 *   stays inside one O(1) range check without exhausting small-word classes;
 *   only touched pages are committed (256 KiB Windows commit step).
 */
#if defined(__SANITIZE_ADDRESS__)
#define FREAK_SLAB_ASAN_ACTIVE 1
#elif defined(__has_feature)
#if __has_feature(address_sanitizer)
#define FREAK_SLAB_ASAN_ACTIVE 1
#endif
#endif

#if !defined(_WIN32) && !defined(__wasm__)
#if defined(MAP_ANONYMOUS)
#define FREAK_SLAB_MAP_ANON MAP_ANONYMOUS
#elif defined(MAP_ANON)
#define FREAK_SLAB_MAP_ANON MAP_ANON
#elif defined(__linux__) && (defined(__x86_64__) || defined(__aarch64__) || defined(__riscv))
/* _POSIX_C_SOURCE 200809L (e.g. when pre-defined by callers before including
 * freak_runtime.c) hides MAP_ANONYMOUS/MAP_ANON in glibc/musl. 0x20 matches
 * Linux's asm-generic/mman-common.h on x86_64/aarch64/riscv (same as
 * freak_v35_oni.inc). */
#define FREAK_SLAB_MAP_ANON 0x20
#endif
#endif

#define FREAK_SLAB_CLASS_COUNT 4
#define FREAK_SLAB_MAX_BLOCK 256u
#define FREAK_SLAB_MAX_PAYLOAD FREAK_SLAB_MAX_BLOCK
#define FREAK_SLAB_C0_BYTES (32u * 1024u * 1024u)
#define FREAK_SLAB_C1_BYTES (16u * 1024u * 1024u)
#define FREAK_SLAB_C2_BYTES (16u * 1024u * 1024u)
#define FREAK_SLAB_C3_BYTES (16u * 1024u * 1024u)
#define FREAK_SLAB_C0_END   (FREAK_SLAB_C0_BYTES)
#define FREAK_SLAB_C1_END   (FREAK_SLAB_C0_END + FREAK_SLAB_C1_BYTES)
#define FREAK_SLAB_C2_END   (FREAK_SLAB_C1_END + FREAK_SLAB_C2_BYTES)
#define FREAK_SLAB_TOTAL    (FREAK_SLAB_C2_END + FREAK_SLAB_C3_BYTES)
#define FREAK_SLAB_COMMIT_STEP (256u * 1024u)

static atomic_flag freak_slab_lock = ATOMIC_FLAG_INIT;
static _Atomic(uintptr_t) freak_slab_base_addr = 0;
static _Atomic(int) freak_slab_state = 0; /* 0=uninit, 1=ready, -1=disabled */
static unsigned char* freak_slab_base = NULL;
static void* freak_slab_free[FREAK_SLAB_CLASS_COUNT] = { NULL, NULL, NULL, NULL };
static size_t freak_slab_bump[FREAK_SLAB_CLASS_COUNT] = { 0, 0, 0, 0 };
static size_t freak_slab_committed[FREAK_SLAB_CLASS_COUNT] = { 0, 0, 0, 0 };
static const size_t freak_slab_start_off[FREAK_SLAB_CLASS_COUNT] = { 0, FREAK_SLAB_C0_END, FREAK_SLAB_C1_END, FREAK_SLAB_C2_END };
static const size_t freak_slab_limit_sz[FREAK_SLAB_CLASS_COUNT]  = { FREAK_SLAB_C0_BYTES, FREAK_SLAB_C1_BYTES, FREAK_SLAB_C2_BYTES, FREAK_SLAB_C3_BYTES };
static const size_t freak_slab_block_sz[FREAK_SLAB_CLASS_COUNT]  = { 32, 64, 128, FREAK_SLAB_MAX_BLOCK };

static inline void freak_slab_acquire(void) {
    while (atomic_flag_test_and_set_explicit(&freak_slab_lock, memory_order_acquire)) {
    }
}

static inline void freak_slab_release(void) {
    atomic_flag_clear_explicit(&freak_slab_lock, memory_order_release);
}

static void freak_slab_init_locked(void) {
    if (atomic_load_explicit(&freak_slab_state, memory_order_relaxed) != 0) return;
#if !defined(__wasm__) && !defined(FREAK_SLAB_ASAN_ACTIVE) && (UINTPTR_MAX > 0xFFFFFFFFu)
#ifdef _WIN32
    void* mem = VirtualAlloc(NULL, FREAK_SLAB_TOTAL, MEM_RESERVE, PAGE_NOACCESS);
    if (mem) {
        freak_slab_base = (unsigned char*)mem;
        atomic_store_explicit(&freak_slab_base_addr, (uintptr_t)mem, memory_order_release);
        atomic_store_explicit(&freak_slab_state, 1, memory_order_release);
        return;
    }
#elif defined(FREAK_SLAB_MAP_ANON)
    void* mem = mmap(NULL, FREAK_SLAB_TOTAL, PROT_READ | PROT_WRITE, MAP_PRIVATE | FREAK_SLAB_MAP_ANON, -1, 0);
    if (mem && mem != MAP_FAILED) {
        freak_slab_base = (unsigned char*)mem;
        for (int c = 0; c < FREAK_SLAB_CLASS_COUNT; c++) freak_slab_committed[c] = freak_slab_limit_sz[c];
        atomic_store_explicit(&freak_slab_base_addr, (uintptr_t)mem, memory_order_release);
        atomic_store_explicit(&freak_slab_state, 1, memory_order_release);
        return;
    }
#endif
#endif
    atomic_store_explicit(&freak_slab_state, -1, memory_order_release);
}

static inline bool freak_word_buf_is_slab(const void* ptr) {
    uintptr_t base = atomic_load_explicit(&freak_slab_base_addr, memory_order_acquire);
    return base != 0 && (((uintptr_t)ptr - base) < (uintptr_t)FREAK_SLAB_TOTAL);
}

static inline char* freak_word_buf_alloc(size_t size) {
    if (size <= FREAK_SLAB_MAX_PAYLOAD) {
        int state = atomic_load_explicit(&freak_slab_state, memory_order_acquire);
        if (state == 0) {
            freak_slab_acquire();
            freak_slab_init_locked();
            state = atomic_load_explicit(&freak_slab_state, memory_order_relaxed);
            freak_slab_release();
        }
        if (state == 1) {
            int cls = (size <= freak_slab_block_sz[0]) ? 0
                    : (size <= freak_slab_block_sz[1] ? 1
                    : (size <= freak_slab_block_sz[2] ? 2 : 3));
            freak_slab_acquire();
            void* head = freak_slab_free[cls];
            if (head) {
                void* next = NULL;
                memcpy(&next, head, sizeof(next));
                freak_slab_free[cls] = next;
                freak_slab_release();
                return (char*)head;
            }
            size_t bsz = freak_slab_block_sz[cls];
            size_t next_bump = freak_slab_bump[cls] + bsz;
            if (next_bump <= freak_slab_limit_sz[cls]) {
                if (next_bump > freak_slab_committed[cls]) {
#ifdef _WIN32
                    size_t step = FREAK_SLAB_COMMIT_STEP;
                    if (freak_slab_committed[cls] + step > freak_slab_limit_sz[cls]) {
                        step = freak_slab_limit_sz[cls] - freak_slab_committed[cls];
                    }
                    if (!VirtualAlloc(freak_slab_base + freak_slab_start_off[cls] + freak_slab_committed[cls],
                                      step, MEM_COMMIT, PAGE_READWRITE)) {
                        freak_slab_release();
                        return (char*)malloc(size ? size : 1);
                    }
                    freak_slab_committed[cls] += step;
#endif
                }
                unsigned char* blk = freak_slab_base + freak_slab_start_off[cls] + freak_slab_bump[cls];
                freak_slab_bump[cls] = next_bump;
                freak_slab_release();
                return (char*)blk;
            }
            freak_slab_release();
        }
    }
    return (char*)malloc(size ? size : 1);
}

static inline void freak_word_buf_free_raw(void* ptr) {
    if (!ptr) return;
    uintptr_t base = atomic_load_explicit(&freak_slab_base_addr, memory_order_acquire);
    if (base != 0) {
        uintptr_t off = (uintptr_t)ptr - base;
        if (off < (uintptr_t)FREAK_SLAB_TOTAL) {
            int cls = (off < FREAK_SLAB_C0_END) ? 0 : (off < FREAK_SLAB_C1_END ? 1 : (off < FREAK_SLAB_C2_END ? 2 : 3));
            freak_slab_acquire();
            void* next = freak_slab_free[cls];
            memcpy(ptr, &next, sizeof(next));
            freak_slab_free[cls] = ptr;
            freak_slab_release();
            return;
        }
    }
    free(ptr);
}

static inline void freak_word_buf_free(void* ptr) {
    if (!ptr) return;
    uintptr_t base = atomic_load_explicit(&freak_slab_base_addr, memory_order_acquire);
    if (base != 0) {
        uintptr_t off = (uintptr_t)ptr - base;
        if (off < (uintptr_t)FREAK_SLAB_TOTAL) {
            int cls = (off < FREAK_SLAB_C0_END) ? 0 : (off < FREAK_SLAB_C1_END ? 1 : (off < FREAK_SLAB_C2_END ? 2 : 3));
            freak_slab_acquire();
            void* next = freak_slab_free[cls];
            memcpy(ptr, &next, sizeof(next));
            freak_slab_free[cls] = ptr;
            freak_slab_release();
            return;
        }
    }
    if (freak_c_append_count != 0) freak_c_append_untrack(ptr);
    free(ptr);
}

/**
 * Concatenates two words into a newly allocated owned word.
 *
 * @param a The first word.
 * @param b The second word.
 * @return A word containing the contents of `a` followed by `b`.
 */
freak_word freak_word_concat(freak_word a, freak_word b) {
    size_t required = freak_word_concat_required(
        a.length, b.length, "word concatenation");
    size_t total = required - 1;
    freak_concat_audit_concat(total);
    char* buf = freak_word_buf_alloc(required);
    if (!buf) { fprintf(stderr, "FREAK: out of memory\n"); exit(1); }
    memcpy(buf, a.data, a.length);
    memcpy(buf + a.length, b.data, b.length);
    buf[total] = '\0';
    return freak_word_own(buf, total);
}

static char* freak_word_repeat_bytes(
        const char* pattern, size_t pattern_length, int64_t count, size_t* length_out) {
    *length_out = 0;
    if (count <= 0 || pattern_length == 0) {
        freak_word_foundation_audit_repeat(0);
        return NULL;
    }
    uint64_t repeat_count = (uint64_t)count;
    size_t size_limit = SIZE_MAX - 1;
    if (size_limit > (size_t)INT64_MAX) size_limit = (size_t)INT64_MAX;
    if (repeat_count > (uint64_t)(size_limit / pattern_length)) {
        fprintf(stderr, "FREAK: word repetition size overflow\n");
        exit(1);
    }
    size_t total = pattern_length * (size_t)repeat_count;
    char* buffer = (char*)malloc(total + 1);
    if (!buffer) {
        fprintf(stderr, "FREAK: out of memory repeating word\n");
        exit(1);
    }
    if (pattern_length == 1) {
        memset(buffer, (unsigned char)pattern[0], total);
    } else {
        memcpy(buffer, pattern, pattern_length);
        size_t filled = pattern_length;
        while (filled < total) {
            size_t copied = filled;
            if (copied > total - filled) copied = total - filled;
            memcpy(buffer + filled, buffer, copied);
            filled += copied;
        }
    }
    buffer[total] = '\0';
    *length_out = total;
    freak_word_foundation_audit_repeat(total);
    return buffer;
}

freak_word freak_word_repeated(freak_word pattern, int64_t count) {
    if (pattern.length > 0 && !pattern.data) {
        fprintf(stderr, "FREAK: word repetition received invalid word data\n");
        exit(1);
    }
    size_t length = 0;
    char* buffer = freak_word_repeat_bytes(
        pattern.data ? pattern.data : "", pattern.length, count, &length);
    if (!buffer) return freak_word_lit("");
    return freak_word_own(buffer, length);
}

/**
 * Appends a word to an owned word and updates the destination in place.
 *
 * @param slot Destination word to extend; if NULL, the suffix is discarded.
 * @param suffix Word to append.
 * @param release_suffix Whether to release the suffix after appending.
 */
void freak_word_append_owned(freak_word* slot, freak_word suffix, bool release_suffix) {
    if (!slot) {
        if (release_suffix) freak_word_release_owned(&suffix);
        return;
    }
    size_t old_length = slot->length;
    size_t required = freak_word_concat_required(
        old_length, suffix.length, "word append");
    size_t total = required - 1;
    bool same_input = slot->data && slot->data == suffix.data;
    /* A borrowed slot may view a caller's growable buffer: never grow that. */
    freak_c_append_buffer* tracked =
        slot->borrowed ? NULL : freak_c_append_find((void*)slot->data);
    freak_concat_audit_append(suffix.length);

    if (!tracked) {
        size_t capacity = freak_word_append_capacity(required);
        char* buffer = (char*)malloc(capacity);
        if (!buffer) { fprintf(stderr, "FREAK: out of memory\n"); exit(1); }
        if (old_length > 0) memcpy(buffer, slot->data, old_length);
        if (suffix.length > 0) memcpy(buffer + old_length, suffix.data, suffix.length);
        buffer[total] = '\0';
        freak_concat_audit_growth(old_length, true);
        freak_word replacement = freak_word_own(buffer, total);
        freak_c_append_track(buffer, capacity);
        freak_word_replace_owned(slot, replacement);
        if (release_suffix && !same_input) freak_word_release_owned(&suffix);
        return;
    }

    char* buffer = (char*)slot->data;
    const char* suffix_data = suffix.data;
    bool suffix_in_buffer = false;
    size_t suffix_offset = 0;
    if (buffer && suffix_data) {
        uintptr_t start = (uintptr_t)buffer;
        uintptr_t source = (uintptr_t)suffix_data;
        if (source >= start && source - start <= old_length) {
            suffix_in_buffer = true;
            suffix_offset = (size_t)(source - start);
        }
    }

    if (required > tracked->capacity) {
        size_t capacity = freak_word_append_capacity(required);
#ifdef FREAK_WORD_CONCAT_FORCE_MOVE
        char* grown = (char*)malloc(capacity);
        if (grown && old_length > 0) memcpy(grown, buffer, old_length);
        if (grown) free(buffer);
#else
        char* grown = (char*)realloc(buffer, capacity);
#endif
        if (!grown) { fprintf(stderr, "FREAK: out of memory\n"); exit(1); }
        buffer = grown;
        freak_c_append_repoint(tracked, buffer);
        tracked->capacity = capacity;
        slot->data = buffer;
        if (suffix_in_buffer) suffix_data = buffer + suffix_offset;
        freak_concat_audit_growth(old_length, true);
    }

    if (suffix.length > 0) memmove(buffer + old_length, suffix_data, suffix.length);
    buffer[total] = '\0';
    slot->length = total;
    slot->char_count = total;
    slot->heap = true;
    if (release_suffix && !same_input) freak_word_release_owned(&suffix);
}

/**
 * Concatenates two words and releases owned inputs according to the supplied flags.
 * @param a First word.
 * @param b Second word.
 * @param release_a Whether to release the first word after use.
 * @param release_b Whether to release the second word after use.
 * @return The concatenated word.
 */
freak_word freak_word_concat_consuming(freak_word a, freak_word b, bool release_a, bool release_b) {
    if (release_a) {
        freak_word_append_owned(&a, b, release_b);
        return a;
    }
    freak_word result = freak_word_concat(a, b);
    if (release_b) freak_word_release_owned(&b);
    return result;
}

freak_word freak_word_clone(freak_word source) {
    if ((!source.heap && !source.borrowed) || !source.data) return source;
    char* buf = freak_word_buf_alloc(source.length + 1);
    if (!buf) { fprintf(stderr, "FREAK: out of memory\n"); exit(1); }
    memcpy(buf, source.data, source.length);
    buf[source.length] = '\0';
    freak_c_ownership_audit_acquire();
    source.data = buf;
    source.heap = true;
    source.borrowed = false;
    return source;
}

/* Ticket-owned strings are not literals: their storage may be cleared, moved,
   or released independently of the returned word. Always copy these bytes,
   including empty strings, into the caller's normal owned-word lifetime. */
static freak_word freak_word_copy_cstr(const char* source) {
    size_t length = strlen(source);
    size_t size = freak_word_concat_required(length, 0, "word copy");
    char* copy = freak_word_buf_alloc(size);
    if (!copy) { fprintf(stderr, "FREAK: out of memory\n"); exit(1); }
    memcpy(copy, source, size);
    return freak_word_own(copy, length);
}

/**
 * Replaces a word with an owned replacement, releasing the previous buffer when necessary.
 * @param slot Word to update.
 * @param replacement Word to assign.
 */
void freak_word_replace_owned(freak_word* slot, freak_word replacement) {
    if (!slot) return;
    if (slot->heap && slot->data && slot->data != replacement.data) {
        freak_word_buf_free((void*)slot->data);
        freak_c_ownership_audit_release();
    }
    *slot = replacement;
}

/**
 * Releases the heap-owned data in a word and resets it to an empty value.
 * @param slot Word to release.
 */
void freak_word_release_heap_data(const char* data) {
    freak_word_buf_free((void*)data);
    freak_c_ownership_audit_release();
}

void freak_word_release_owned(freak_word* slot) {
    if (!slot) return;
    if (slot->heap && slot->data) {
        freak_word_release_heap_data(slot->data);
    }
    *slot = (freak_word)FREAK_WORD_EMPTY;
}

bool freak_word_eq(freak_word a, freak_word b) {
    if (a.length != b.length) return false;
    if (a.data == b.data || a.length == 0) return true;
    return memcmp(a.data, b.data, a.length) == 0;
}

const char* freak_word_to_cstr(freak_word w) {
    /* Literals are NUL-terminated by the compiler; heap strings are
       NUL-terminated by freak_word_own / freak_interpolate. */
    return w.data;
}

/* ------------------------------------------------------------------ */
/*  Conversions to word                                               */
/* ------------------------------------------------------------------ */

freak_word freak_word_from_int(int64_t n) {
    char* buf = freak_word_buf_alloc(32);
    if (!buf) { fprintf(stderr, "FREAK: out of memory\n"); exit(1); }
    /* Same text as "%lld", without the printf machinery. */
    char digits[24];
    int count = 0;
    uint64_t magnitude = n < 0 ? (uint64_t)0 - (uint64_t)n : (uint64_t)n;
    do {
        digits[count++] = (char)('0' + (int)(magnitude % 10));
        magnitude /= 10;
    } while (magnitude != 0);
    int len = 0;
    if (n < 0) buf[len++] = '-';
    while (count > 0) buf[len++] = digits[--count];
    buf[len] = '\0';
    return freak_word_own(buf, (size_t)len);
}

freak_word freak_word_from_double(double n) {
    char* buf = (char*)malloc(64);
    if (!buf) { fprintf(stderr, "FREAK: out of memory\n"); exit(1); }
    int len = snprintf(buf, 64, "%g", n);
    if (len < 0) len = 0;
    return freak_word_own(buf, (size_t)len);
}

freak_word freak_word_from_bool(bool b) {
    return freak_word_lit(b ? "true" : "false");
}

freak_word freak_char_to_word(int64_t code) {
    char* buf = (char*)malloc(5);
    if (!buf) { fprintf(stderr, "FREAK: out of memory\n"); exit(1); }
    size_t len = 0;
    /* Not a Unicode scalar value: U+FFFD, the replacement character. */
    if (code < 0 || code > 0x10FFFF || (code >= 0xD800 && code <= 0xDFFF)) code = 0xFFFD;
    uint32_t c = (uint32_t)code;
    if (c <= 0x7F) {
        buf[0] = (char)c; len = 1;
    } else if (c <= 0x7FF) {
        buf[0] = (char)(0xC0 | (c >> 6));
        buf[1] = (char)(0x80 | (c & 0x3F));
        len = 2;
    } else if (c <= 0xFFFF) {
        buf[0] = (char)(0xE0 | (c >> 12));
        buf[1] = (char)(0x80 | ((c >> 6) & 0x3F));
        buf[2] = (char)(0x80 | (c & 0x3F));
        len = 3;
    } else {
        buf[0] = (char)(0xF0 | (c >> 18));
        buf[1] = (char)(0x80 | ((c >> 12) & 0x3F));
        buf[2] = (char)(0x80 | ((c >> 6) & 0x3F));
        buf[3] = (char)(0x80 | (c & 0x3F));
        len = 4;
    }
    buf[len] = '\0';
    return freak_word_own(buf, len);
}

/* ------------------------------------------------------------------ */
/*  Interpolation                                                     */
/* ------------------------------------------------------------------ */

freak_word freak_interpolate(const char* fmt, ...) {
    va_list args, args_copy;
    va_start(args, fmt);
    va_copy(args_copy, args);

    /* First pass: determine required size. */
    int needed = vsnprintf(NULL, 0, fmt, args);
    va_end(args);

    if (needed < 0) {
        va_end(args_copy);
        return freak_word_lit("");
    }

    char* buf = (char*)malloc((size_t)needed + 1);
    if (!buf) { fprintf(stderr, "FREAK: out of memory\n"); exit(1); }

    vsnprintf(buf, (size_t)needed + 1, fmt, args_copy);
    va_end(args_copy);

    return freak_word_own(buf, (size_t)needed);
}

/* ------------------------------------------------------------------ */
/*  I/O                                                               */
/* ------------------------------------------------------------------ */

#ifdef _WIN32
static void freak_write_stream_utf8(FILE* stream, HANDLE handle, const char* data, size_t len, bool newline) {
    DWORD mode = 0;
    if (!handle || handle == INVALID_HANDLE_VALUE || !GetConsoleMode(handle, &mode)) {
        if (len > 0) {
            fwrite(data, 1, len, stream);
        }
        if (newline) {
            fputc('\n', stream);
        }
        fflush(stream);
        return;
    }

    int src_len = (int)len;
    int wide_len = MultiByteToWideChar(CP_UTF8, 0, data, src_len, NULL, 0);
    if (wide_len <= 0) {
        if (len > 0) {
            fwrite(data, 1, len, stream);
        }
        if (newline) {
            fputc('\n', stream);
        }
        fflush(stream);
        return;
    }

    int total_wide_len = wide_len + (newline ? 1 : 0);
    wchar_t* wide_buf = (wchar_t*)malloc((size_t)total_wide_len * sizeof(wchar_t));
    if (!wide_buf) {
        fprintf(stderr, "FREAK: out of memory\n");
        exit(1);
    }

    MultiByteToWideChar(CP_UTF8, 0, data, src_len, wide_buf, wide_len);
    if (newline) {
        wide_buf[wide_len] = L'\n';
    }

    DWORD written = 0;
    WriteConsoleW(handle, wide_buf, (DWORD)total_wide_len, &written, NULL);
    free(wide_buf);
    fflush(stream);
}
#else
static void freak_write_stream_utf8(FILE* stream, const char* data, size_t len, bool newline) {
    if (len > 0) {
        fwrite(data, 1, len, stream);
    }
    if (newline) {
        fputc('\n', stream);
    }
    fflush(stream);
}
#endif

static int freak_say_to_stderr = 0;
void freak_r2f_set_say_stderr(int64_t enabled) { freak_say_to_stderr = enabled ? 1 : 0; }

void freak_say(freak_word msg) {
    if (freak_say_to_stderr) { freak_say_err(msg); return; }
#ifdef _WIN32
    freak_write_stream_utf8(stdout, GetStdHandle(STD_OUTPUT_HANDLE), msg.data, msg.length, true);
#else
    freak_write_stream_utf8(stdout, msg.data, msg.length, true);
#endif
}

void freak_say_err(freak_word msg) {
#ifdef _WIN32
    freak_write_stream_utf8(stderr, GetStdHandle(STD_ERROR_HANDLE), msg.data, msg.length, true);
#else
    freak_write_stream_utf8(stderr, msg.data, msg.length, true);
#endif
}

void freak_io_write(freak_word msg) {
#ifdef _WIN32
    freak_write_stream_utf8(stdout, GetStdHandle(STD_OUTPUT_HANDLE), msg.data, msg.length, false);
#else
    freak_write_stream_utf8(stdout, msg.data, msg.length, false);
#endif
    fflush(stdout);
}

void freak_io_write_err(freak_word msg) {
#ifdef _WIN32
    freak_write_stream_utf8(stderr, GetStdHandle(STD_ERROR_HANDLE), msg.data, msg.length, false);
#else
    freak_write_stream_utf8(stderr, msg.data, msg.length, false);
#endif
}

void freak_llvm_say_err(int64_t msg) {
    if (!msg) { freak_say_err(freak_word_lit("")); return; }
    freak_say_err(freak_llvm_word_view(msg));
}

void freak_llvm_io_write(int64_t msg) {
    if (!msg) return;
    freak_io_write(freak_llvm_word_view(msg));
}

void freak_llvm_io_write_err(int64_t msg) {
    if (!msg) return;
    freak_io_write_err(freak_llvm_word_view(msg));
}

freak_word freak_ask(freak_word prompt) {
    /* Print the prompt (no newline). */
#ifdef _WIN32
    freak_write_stream_utf8(stdout, GetStdHandle(STD_OUTPUT_HANDLE), prompt.data, prompt.length, false);
#else
    freak_write_stream_utf8(stdout, prompt.data, prompt.length, false);
#endif

    char* line = NULL;
    size_t cap  = 0;
    size_t len  = 0;
    int    ch;
    while ((ch = fgetc(stdin)) != EOF && ch != '\n') {
        if (len + 1 >= cap) {
            cap = cap ? cap * 2 : 128;
            line = (char*)realloc(line, cap);
            if (!line) { fprintf(stderr, "FREAK: out of memory\n"); exit(1); }
        }
        line[len++] = (char)ch;
    }
    if (!line) {
        line = (char*)malloc(1);
        if (!line) { fprintf(stderr, "FREAK: out of memory\n"); exit(1); }
    }
    line[len] = '\0';
    return freak_word_own(line, len);
}

/* ------------------------------------------------------------------ */
/*  Panic                                                             */
/* ------------------------------------------------------------------ */

_Noreturn void freak_panic(freak_word msg) {
    fprintf(stderr, "PANIC: ");
    fwrite(msg.data, 1, msg.length, stderr);
    fputc('\n', stderr);
    exit(1);
}

static _Noreturn void freak_int_fail(const char *reason, const char *operation) {
    fprintf(stderr,"FREAK: integer %s in %s\n",reason,operation);
    exit(1);
}

_Noreturn void __freak_int_fail(const char *reason, const char *operation) {
    freak_int_fail(reason, operation);
}

int64_t freak_int_add_checked(int64_t a, int64_t b) {
    if ((b > 0 && a > INT64_MAX - b) || (b < 0 && a < INT64_MIN - b))
        freak_int_fail("overflow","addition");
    return a + b;
}
int64_t freak_int_sub_checked(int64_t a, int64_t b) {
    if ((b > 0 && a < INT64_MIN + b) || (b < 0 && a > INT64_MAX + b))
        freak_int_fail("overflow","subtraction");
    return a - b;
}
int64_t freak_int_mul_checked(int64_t a, int64_t b) {
    /* Every admission division has a nonzero divisor and cannot be MIN/-1. */
    if ((a > 0 && ((b > 0 && a > INT64_MAX / b) || (b < 0 && b < INT64_MIN / a))) ||
        (a < 0 && ((b > 0 && a < INT64_MIN / b) || (b < 0 && a < INT64_MAX / b))))
        freak_int_fail("overflow","multiplication");
    return a * b;
}
int64_t freak_int_div_checked(int64_t a, int64_t b) {
    if (b == 0) freak_int_fail("division by zero","division");
    if (a == INT64_MIN && b == -1) freak_int_fail("overflow","division");
    return a / b;
}
int64_t freak_int_rem_checked(int64_t a, int64_t b) {
    if (b == 0) freak_int_fail("division by zero","remainder");
    if (a == INT64_MIN && b == -1) freak_int_fail("overflow","remainder");
    return a % b;
}
int64_t freak_int_neg_checked(int64_t value) {
    if (value == INT64_MIN) freak_int_fail("overflow","negation");
    return -value;
}

int64_t freak_num_to_int_checked(double value) {
    /* INT64_MAX rounds to 2^63 as a double; the upper limit is exclusive. */
    if (!isfinite(value) || value < -0x1p63 || value >= 0x1p63) {
        fprintf(stderr, "FREAK: num to int conversion out of range\n");
        exit(1);
    }
    return (int64_t)value;
}

/* ------------------------------------------------------------------ */
/*  std::fs — file I/O                                                */
/* ------------------------------------------------------------------ */

#ifdef _WIN32
/* Consume a decoded filename. Keep ordinary short and explicitly qualified
   caller spellings intact; only a long ordinary absolute result needs the
   extended namespace. GetFullPathNameW resolves names without opening them,
   so caller-selected source links retain the CRT's existing follow behavior. */
static wchar_t *freak_fs_windows_filename(wchar_t *name) {
    if (!name) return NULL;
    if (wcsncmp(name, L"\\\\?\\", 4) == 0 || wcsncmp(name, L"\\\\.\\", 4) == 0)
        return name;
    wchar_t short_absolute[MAX_PATH];
    DWORD count = GetFullPathNameW(name, MAX_PATH, short_absolute, NULL);
    if (count && count < MAX_PATH && wcslen(name) < MAX_PATH) return name;
    if (!count || count > 32768) {
        free(name); errno = count ? ENAMETOOLONG : EINVAL; return NULL;
    }
    DWORD capacity = count < MAX_PATH ? count + 1 : count;
    wchar_t *absolute = malloc((size_t)capacity * sizeof(*absolute));
    if (!absolute) { free(name); errno = ENOMEM; return NULL; }
    DWORD written = GetFullPathNameW(name, capacity, absolute, NULL);
    free(name);
    if (!written || written >= capacity) { free(absolute); errno = EINVAL; return NULL; }
    for (wchar_t *cursor = absolute; *cursor; ++cursor)
        if (*cursor == L'/') *cursor = L'\\';
    if (wcsncmp(absolute, L"\\\\?\\", 4) == 0) return absolute;
    const wchar_t *tail = absolute;
    const wchar_t *prefix = L"\\\\?\\";
    if (absolute[0] == L'\\' && absolute[1] == L'\\') {
        prefix = L"\\\\?\\UNC\\"; tail += 2;
    } else if (!absolute[0] || absolute[1] != L':' || absolute[2] != L'\\') {
        free(absolute); errno = EINVAL; return NULL;
    }
    size_t prefix_length = wcslen(prefix), length = wcslen(tail);
    if (length > 32766 - prefix_length) { free(absolute); errno = ENAMETOOLONG; return NULL; }
    wchar_t *extended = malloc((prefix_length + length + 1) * sizeof(*extended));
    if (!extended) { free(absolute); errno = ENOMEM; return NULL; }
    memcpy(extended, prefix, prefix_length * sizeof(*extended));
    memcpy(extended + prefix_length, tail, (length + 1) * sizeof(*extended));
    free(absolute);
    return extended;
}
#endif

freak_word freak_fs_read(freak_word path) {
    freak_result_word_word result = freak_fs_read_checked(path);
    if (!result.is_ok) {
        fprintf(stderr,"FREAK: cannot read complete file: %.*s\n",
                (int)result.data.err_val.length,result.data.err_val.data);
        exit(1);
    }
    return result.data.ok_val;
}

static freak_result_word_word freak_fs_read_checked_error(const char* message) {
    freak_result_word_word result = { .is_ok = false };
    result.data.err_val = freak_word_lit(message);
    return result;
}

freak_result_word_word freak_fs_read_checked(freak_word path) {
    if (!path.data || path.length == 0)
        return freak_fs_read_checked_error("source path is empty");
    if (path.length == SIZE_MAX || memchr(path.data, '\0', path.length))
        return freak_fs_read_checked_error("source path contains NUL");
    char* name = (char*)malloc(path.length + 1);
    if (!name) return freak_fs_read_checked_error("source path allocation failed");
    memcpy(name, path.data, path.length);
    name[path.length] = '\0';
#ifdef _WIN32
    int wide_count = MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, name, -1, NULL, 0);
    wchar_t *wide_name = wide_count ? malloc((size_t)wide_count * sizeof(*wide_name)) : NULL;
    int descriptor = -1;
    if (wide_name && MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, name, -1, wide_name, wide_count)) {
        wide_name = freak_fs_windows_filename(wide_name);
        if (wide_name) descriptor = _wopen(wide_name, _O_RDONLY | _O_BINARY);
    }
    free(wide_name);
#else
    /* Nonblocking open lets us reject a FIFO before it can wait for a writer. */
    int descriptor = open(name, O_RDONLY | O_NONBLOCK);
#endif
    free(name);
    if (descriptor < 0) return freak_fs_read_checked_error("cannot open file for reading");
#ifdef _WIN32
    struct _stat64 metadata;
    bool regular = _fstat64(descriptor, &metadata) == 0 &&
                   (metadata.st_mode & _S_IFMT) == _S_IFREG;
#else
    struct stat metadata;
    bool regular = fstat(descriptor, &metadata) == 0 && S_ISREG(metadata.st_mode);
#endif
    if (!regular) {
#ifdef _WIN32
        _close(descriptor);
#else
        close(descriptor);
#endif
        return freak_fs_read_checked_error("source path is not a readable regular file");
    }
#ifdef _WIN32
    FILE* file = _fdopen(descriptor, "rb");
#else
    FILE* file = fdopen(descriptor, "rb");
#endif
    if (!file) {
#ifdef _WIN32
        _close(descriptor);
#else
        close(descriptor);
#endif
        return freak_fs_read_checked_error("could not open source stream");
    }
    /* _fstat64 on Windows avoids the 32-bit long used by ftell on LLP64. */
    if (metadata.st_size < 0 || (uintmax_t)metadata.st_size >= SIZE_MAX) {
        fclose(file);
        return freak_fs_read_checked_error("could not measure source file");
    }
    if (fseek(file, 0, SEEK_SET) != 0) {
        fclose(file);
        return freak_fs_read_checked_error("could not seek source file");
    }
    size_t length = (size_t)metadata.st_size;
    char* contents = (char*)malloc(length + 1);
    if (!contents) {
        fclose(file);
        return freak_fs_read_checked_error("source contents allocation failed");
    }
    size_t count = fread(contents, 1, length, file);
    bool complete = count == length && !ferror(file);
    if (complete) complete = fgetc(file) == EOF && !ferror(file);
    int closed = fclose(file);
    if (!complete || closed != 0) {
        free(contents);
        return freak_fs_read_checked_error("could not read complete source file");
    }
    contents[length] = '\0';
    freak_result_word_word result = { .is_ok = true };
    result.data.ok_val = freak_word_own(contents, length);
    return result;
}

static bool freak_system_utf8_valid(const char* text, size_t length);

int64_t freak_fs_fopen_checked(freak_word path, freak_word mode) {
    if (!path.data || !path.length || path.length >= SIZE_MAX ||
        memchr(path.data, 0, path.length) || !mode.data || !mode.length ||
        mode.length >= SIZE_MAX || memchr(mode.data, 0, mode.length) ||
        !freak_system_utf8_valid(path.data, path.length) ||
        !freak_system_utf8_valid(mode.data, mode.length)) {
        errno = EINVAL;
        return 0;
    }
    char *name = malloc(path.length + 1);
    char *flags = malloc(mode.length + 1);
    if (!name || !flags) { free(name); free(flags); errno = ENOMEM; return 0; }
    memcpy(name, path.data, path.length); name[path.length] = 0;
    memcpy(flags, mode.data, mode.length); flags[mode.length] = 0;
    FILE *stream = NULL;
#ifdef _WIN32
    if (path.length <= INT_MAX && mode.length <= INT_MAX) {
        int n = MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, name, -1, NULL, 0);
        int m = MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, flags, -1, NULL, 0);
        wchar_t *wide_name = n ? malloc((size_t)n * sizeof(*wide_name)) : NULL;
        wchar_t *wide_flags = m ? malloc((size_t)m * sizeof(*wide_flags)) : NULL;
        if (wide_name && wide_flags &&
            MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, name, -1, wide_name, n) &&
            MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, flags, -1, wide_flags, m)) {
            wide_name = freak_fs_windows_filename(wide_name);
            if (wide_name) stream = _wfopen(wide_name, wide_flags);
        }
        else errno = EINVAL;
        free(wide_name); free(wide_flags);
    } else errno = EINVAL;
#else
    stream = fopen(name, flags);
#endif
    int saved_errno = errno;
    free(name); free(flags); errno = saved_errno;
    return (int64_t)(intptr_t)stream;
}

void freak_fs_write(freak_word path, freak_word content) {
    const char* p = freak_word_to_cstr(path);
    FILE* f = (FILE*)(intptr_t)freak_fs_fopen_checked(path, freak_word_lit("wb"));
    if (!f) {
        fprintf(stderr, "FREAK: cannot write file '%s': %s\n", p, strerror(errno));
        exit(1);
    }
    bool complete = fwrite(content.data, 1, content.length, f) == content.length && !ferror(f);
    if (fclose(f) != 0) complete = false;
    if (!complete) {
        fprintf(stderr,"FREAK: could not complete file write '%s'\n",p);
        exit(1);
    }
}

void freak_fs_append(freak_word path, freak_word content) {
    const char* p = freak_word_to_cstr(path);
    FILE* f = (FILE*)(intptr_t)freak_fs_fopen_checked(path, freak_word_lit("ab"));
    if (!f) {
        fprintf(stderr, "FREAK: cannot append file '%s': %s\n", p, strerror(errno));
        exit(1);
    }
    bool complete = fwrite(content.data, 1, content.length, f) == content.length && !ferror(f);
    if (fclose(f) != 0) complete = false;
    if (!complete) {
        fprintf(stderr,"FREAK: could not complete file write '%s'\n",p);
        exit(1);
    }
}

/**
 * Checks whether a filesystem path exists.
 *
 * @param path Path to check.
 * @return `true` if the path exists, `false` otherwise.
 */
bool freak_fs_exists(freak_word path) {
    if (!path.data || !path.length || path.length == SIZE_MAX || memchr(path.data,0,path.length) ||
        !freak_system_utf8_valid(path.data,path.length)) return false;
#ifdef _WIN32
    if (path.length > INT_MAX) return false;
    int count=MultiByteToWideChar(CP_UTF8,MB_ERR_INVALID_CHARS,path.data,(int)path.length,NULL,0);
    if (!count) return false;
    wchar_t *wide=malloc(((size_t)count+1)*sizeof(wchar_t));
    if (!wide) return false;
    bool exists=false;
    if (MultiByteToWideChar(CP_UTF8,MB_ERR_INVALID_CHARS,path.data,(int)path.length,wide,count) == count) {
        wide[count]=0; wide=freak_fs_windows_filename(wide);
        if (wide) exists=_waccess(wide,0) == 0;
    }
    free(wide); return exists;
#else
    char *name=malloc(path.length+1); if (!name) return false;
    memcpy(name,path.data,path.length); name[path.length]=0;
    bool exists=access(name,F_OK) == 0; free(name); return exists;
#endif
}

/**
 * Checks whether a filesystem path exists.
 * Universal-ABI bridge for the pure-FREAK LLVM runtime. access/_access also
 * recognizes directories, preserving fail-closed stale-artifact checks.
 * @param path Borrowed sized LLVM word (or a null-terminated literal).
 * @return 1 if the path exists, 0 otherwise.
 */
int64_t freak_path_exists(int64_t path) {
    return freak_fs_exists(freak_llvm_word_view(path)) ? 1 : 0;
}

/**
 * Deletes the file at the specified path.
 *
 * @param path Path of the file to delete.
 * @return true if removed or already absent; false on another removal error.
 */
bool freak_fs_delete(freak_word path) {
    if (!path.data || !path.length || path.length == SIZE_MAX || memchr(path.data,0,path.length) ||
        !freak_system_utf8_valid(path.data,path.length)) return false;
#ifdef _WIN32
    if (path.length > INT_MAX) return false;
    int count=MultiByteToWideChar(CP_UTF8,MB_ERR_INVALID_CHARS,path.data,(int)path.length,NULL,0);
    if (!count) return false;
    wchar_t *wide=malloc(((size_t)count+1)*sizeof(wchar_t));if (!wide) return false;
    if (MultiByteToWideChar(CP_UTF8,MB_ERR_INVALID_CHARS,path.data,(int)path.length,wide,count) != count) { free(wide); return false; }
    wide[count]=0;
    wide=freak_fs_windows_filename(wide); if (!wide) return false;
    int result=_wunlink(wide); /* file-only: never consume an artifact directory */
    int error=errno; free(wide); errno=error;
#else
    char *name=malloc(path.length+1);if (!name) return false;
    memcpy(name,path.data,path.length);name[path.length]=0;
    int result=unlink(name); /* file-only: never consume an artifact directory */
    int error=errno;free(name);errno=error;
#endif
    return result == 0 || errno == ENOENT;
}

/* Aliases without freak_ prefix — the self-hosted compiler's generic
   call handler emits fs_append/fs_exists/fs_delete (no prefix) for
   builtins it doesn't explicitly know about. */
void fs_append(freak_word path, freak_word content) { freak_fs_append(path, content); }
bool fs_exists(freak_word path) { return freak_fs_exists(path); }
bool fs_delete(freak_word path) { return freak_fs_delete(path); }

void freak_fs_make_dir(freak_word path) {
    const char* p = freak_word_to_cstr(path);
#ifdef _WIN32
    _mkdir(p);
#else
    mkdir(p, 0777);
#endif
}

freak_word freak_fs_list_dir(freak_word path) {
    const char* p = freak_word_to_cstr(path);
    freak_word result = freak_word_lit("");
#ifdef _WIN32
    WIN32_FIND_DATAA fd;
    char search_path[1024];
    snprintf(search_path, sizeof(search_path), "%s\\*", p);
    HANDLE hFind = FindFirstFileA(search_path, &fd);
    if (hFind != INVALID_HANDLE_VALUE) {
        do {
            if (strcmp(fd.cFileName, ".") != 0 && strcmp(fd.cFileName, "..") != 0) {
                if (result.length > 0) freak_word_replace_owned(&result, freak_word_concat(result, freak_word_lit("|")));
                freak_word_replace_owned(&result, freak_word_concat(result, freak_word_lit(fd.cFileName)));
            }
        } while (FindNextFileA(hFind, &fd));
        FindClose(hFind);
    }
#else
    DIR* dir = opendir(p);
    if (dir) {
        struct dirent* ent;
        while ((ent = readdir(dir)) != NULL) {
            if (strcmp(ent->d_name, ".") != 0 && strcmp(ent->d_name, "..") != 0) {
                if (result.length > 0) freak_word_replace_owned(&result, freak_word_concat(result, freak_word_lit("|")));
                freak_word_replace_owned(&result, freak_word_concat(result, freak_word_lit(ent->d_name)));
            }
        }
        closedir(dir);
    }
#endif
    return result;
}

/* ------------------------------------------------------------------ */
/*  Numeric helpers                                                   */
/* ------------------------------------------------------------------ */

int64_t freak_abs_int(int64_t x) {
    return x < 0 ? -x : x;
}

double freak_abs_double(double x) {
    return x < 0.0 ? -x : x;
}

int64_t freak_clamp_int(int64_t x, int64_t lo, int64_t hi) {
    if (x < lo) return lo;
    if (x > hi) return hi;
    return x;
}

double freak_clamp_double(double x, double lo, double hi) {
    if (x < lo) return lo;
    if (x > hi) return hi;
    return x;
}

int64_t freak_pow_int(int64_t base, int64_t exp) {
    int64_t result = 1;
    if (exp < 0) return 0;  /* integer pow with neg exp → 0 */
    while (exp > 0) {
        if (exp & 1) result *= base;
        base *= base;
        exp >>= 1;
    }
    return result;
}

/* ------------------------------------------------------------------ */
/*  std::time                                                         */
/* ------------------------------------------------------------------ */

/* oni hooks (freak_v35_oni.inc): inside an oni, blocking calls park it. */
static bool freak_oni_hooked(void);
static int freak_oni_wait_socket(uint64_t socket, bool for_write, int64_t timeout_ms);
static bool freak_oni_must_stop(void);
static void freak_oni_sleep(int64_t ms);
static void freak_oni_socket_closing(uint64_t socket);
static void freak_oni_spend(void);
static void freak_oni_after_fork(void);
static int64_t freak_oni_self(void);
static bool freak_oni_kick(int64_t slot);
static bool freak_oni_cut_by_cancel(void);
/* Bumped on every oni::poll; the hook runs first (the HTTP server sends the
   output it held back for pipelined responses before the parade waits). */
static uint64_t freak_oni_poll_epoch;
static void (*freak_oni_poll_hook)(void);

static _Noreturn void freak_system_runtime_fail(const char* message) {
    fprintf(stderr, "FREAK: %s\n", message);
    exit(1);
}

static bool freak_system_utf8_valid(const char* text, size_t length) {
    const uint8_t* data = (const uint8_t*)text;
    size_t i = 0;
    while (i < length) {
        uint8_t first = data[i++];
        if (first <= 0x7f) continue;
        if (first >= 0xc2 && first <= 0xdf) {
            if (i >= length || data[i] < 0x80 || data[i] > 0xbf) return false;
            i += 1;
            continue;
        }
        if (first >= 0xe0 && first <= 0xef) {
            if (i + 1 >= length) return false;
            uint8_t second = data[i];
            uint8_t third = data[i + 1];
            if (third < 0x80 || third > 0xbf) return false;
            if (first == 0xe0) {
                if (second < 0xa0 || second > 0xbf) return false;
            } else if (first == 0xed) {
                if (second < 0x80 || second > 0x9f) return false;
            } else if (second < 0x80 || second > 0xbf) {
                return false;
            }
            i += 2;
            continue;
        }
        if (first >= 0xf0 && first <= 0xf4) {
            if (i + 2 >= length) return false;
            uint8_t second = data[i];
            uint8_t third = data[i + 1];
            uint8_t fourth = data[i + 2];
            if (third < 0x80 || third > 0xbf || fourth < 0x80 || fourth > 0xbf) {
                return false;
            }
            if (first == 0xf0) {
                if (second < 0x90 || second > 0xbf) return false;
            } else if (first == 0xf4) {
                if (second < 0x80 || second > 0x8f) return false;
            } else if (second < 0x80 || second > 0xbf) {
                return false;
            }
            i += 3;
            continue;
        }
        return false;
    }
    return true;
}

/* The C environment APIs expose process-global storage. Serialize every
   runtime read/copy and write so a returned snapshot can never alias a buffer
   being replaced by another FREAK runtime call. */
static atomic_flag freak_process_environment_lock = ATOMIC_FLAG_INIT;

/* Test-only barriers let a probe stop after acquiring the environment value
   and before copying it, while a writer is poised to acquire the same lock. */
#ifdef FREAK_SYSTEM_RUNTIME_TEST_HOOKS
extern void freak_system_test_snapshot_hook(void);
extern void freak_system_test_writer_hook(void);
#else
#define freak_system_test_snapshot_hook() ((void)0)
#define freak_system_test_writer_hook() ((void)0)
#endif

static void freak_process_environment_acquire(void) {
    while (atomic_flag_test_and_set_explicit(
            &freak_process_environment_lock, memory_order_acquire)) {
    }
}

static void freak_process_environment_release(void) {
    atomic_flag_clear_explicit(
        &freak_process_environment_lock, memory_order_release);
}

static void freak_process_validate_env_name(freak_word name) {
    if (name.length == SIZE_MAX) {
        freak_system_runtime_fail("environment variable name is too large");
    }
    if (name.length == 0 || !name.data ||
            memchr(name.data, '\0', name.length) != NULL ||
            memchr(name.data, '=', name.length) != NULL) {
        freak_system_runtime_fail("invalid environment variable name");
    }
    if (!freak_system_utf8_valid(name.data, name.length)) {
        freak_system_runtime_fail("environment variable name is not valid UTF-8");
    }
}

static void freak_process_validate_env_value(freak_word value) {
    if (value.length == SIZE_MAX) {
        freak_system_runtime_fail("environment variable is too large");
    }
    if ((value.length > 0 && !value.data) ||
            (value.data && memchr(value.data, '\0', value.length) != NULL)) {
        freak_system_runtime_fail("invalid environment variable value");
    }
    if (!freak_system_utf8_valid(
            value.data ? value.data : "", value.length)) {
        freak_system_runtime_fail("environment variable value is not valid UTF-8");
    }
}

#ifndef _WIN32
static char* freak_system_copy_c_string(
        freak_word value, const char* failure_message) {
    if (value.length == SIZE_MAX) freak_system_runtime_fail(failure_message);
    char* copy = (char*)malloc(value.length + 1);
    if (!copy) freak_system_runtime_fail(failure_message);
    if (value.length > 0) memcpy(copy, value.data, value.length);
    copy[value.length] = '\0';
    return copy;
}
#endif

/* Compute floor(numerator * 1e9 / denominator) without ever forming the
   potentially overflowing product.  QPC's remainder is smaller than its
   frequency, so the quotient stays below one billion throughout. */
static uint64_t freak_fraction_to_nanoseconds(
        uint64_t numerator, uint64_t denominator) {
    uint64_t quotient = 0;
    uint64_t remainder = 0;
    const uint64_t multiplier = UINT64_C(1000000000);
    for (int bit = 29; bit >= 0; bit -= 1) {
        if (remainder >= denominator - remainder) {
            remainder -= denominator - remainder;
            quotient = quotient * 2 + 1;
        } else {
            remainder *= 2;
            quotient *= 2;
        }
        if ((multiplier & (UINT64_C(1) << bit)) != 0) {
            if (remainder >= denominator - numerator) {
                remainder -= denominator - numerator;
                quotient += 1;
            } else {
                remainder += numerator;
            }
        }
    }
    return quotient;
}

/* Keep conversion separate from sampling so all boundary inputs can be
   exercised without changing the host clock. These are private, not ABI. */
static int64_t freak_time_from_filetime(uint64_t time_100ns) {
    /* Convert from 100ns intervals since Jan 1, 1601 to ms since Jan 1, 1970 */
    if (time_100ns < UINT64_C(116444736000000000)) {
        freak_system_runtime_fail("wall clock predates the Unix epoch");
    }
    uint64_t epoch_ms =
        (time_100ns - UINT64_C(116444736000000000)) / UINT64_C(10000);
    if (epoch_ms > (uint64_t)INT64_MAX) {
        freak_system_runtime_fail("wall clock milliseconds overflow int");
    }
    return (int64_t)epoch_ms;
}

static int64_t freak_time_from_counter(int64_t counter, int64_t frequency) {
    if (frequency <= 0 || counter < 0) {
        freak_system_runtime_fail("cannot read the monotonic clock");
    }
    uint64_t raw = (uint64_t)counter;
    uint64_t per_second = (uint64_t)frequency;
    uint64_t seconds = raw / per_second;
    uint64_t remainder = raw % per_second;
    if (seconds > (uint64_t)INT64_MAX / UINT64_C(1000000000)) {
        freak_system_runtime_fail("monotonic nanoseconds overflow int");
    }
    uint64_t result = seconds * UINT64_C(1000000000) +
        freak_fraction_to_nanoseconds(remainder, per_second);
    if (result > (uint64_t)INT64_MAX) {
        freak_system_runtime_fail("monotonic nanoseconds overflow int");
    }
    return (int64_t)result;
}

static int64_t freak_time_from_timespec(int64_t seconds_raw, int64_t nanos, bool wall) {
    if (wall && seconds_raw < 0) {
        freak_system_runtime_fail("wall clock predates the Unix epoch");
    }
    if (seconds_raw < 0 || nanos < 0 || nanos >= INT64_C(1000000000)) {
        freak_system_runtime_fail(wall ? "invalid wall clock value" :
                                  "invalid monotonic clock value");
    }
    uint64_t scale = wall ? UINT64_C(1000) : UINT64_C(1000000000);
    const char* overflow = wall ? "wall clock milliseconds overflow int" :
                                 "monotonic nanoseconds overflow int";
    uint64_t seconds = (uint64_t)seconds_raw;
    if (seconds > (uint64_t)INT64_MAX / scale) {
        freak_system_runtime_fail(overflow);
    }
    uint64_t units = seconds * scale;
    uint64_t fraction = wall ? (uint64_t)nanos / UINT64_C(1000000) : (uint64_t)nanos;
    if (units > (uint64_t)INT64_MAX - fraction) {
        freak_system_runtime_fail(overflow);
    }
    return (int64_t)(units + fraction);
}

int64_t freak_time_now_ms(void) {
#ifdef _WIN32
    FILETIME ft;
    GetSystemTimeAsFileTime(&ft);
    return freak_time_from_filetime(
        ((uint64_t)ft.dwHighDateTime << 32) | ft.dwLowDateTime);
#else
    struct timespec ts;
    if (clock_gettime(CLOCK_REALTIME, &ts) != 0) {
        freak_system_runtime_fail("cannot read the wall clock");
    }
    return freak_time_from_timespec(ts.tv_sec, ts.tv_nsec, true);
#endif
}

int64_t freak_time_monotonic_ns(void) {
#ifdef _WIN32
    LARGE_INTEGER frequency;
    LARGE_INTEGER counter;
    if (!QueryPerformanceFrequency(&frequency) || !QueryPerformanceCounter(&counter)) {
        freak_system_runtime_fail("cannot read the monotonic clock");
    }
    return freak_time_from_counter(counter.QuadPart, frequency.QuadPart);
#else
    struct timespec ts;
    if (clock_gettime(CLOCK_MONOTONIC, &ts) != 0) {
        freak_system_runtime_fail("cannot read the monotonic clock");
    }
    return freak_time_from_timespec(ts.tv_sec, ts.tv_nsec, false);
#endif
}

void freak_time_sleep(int64_t ms) {
    if (freak_oni_hooked()) { freak_oni_sleep(ms); return; }
    if (ms <= 0) return;
#ifdef _WIN32
    Sleep((DWORD)ms);
#else
    struct timespec ts;
    ts.tv_sec = ms / 1000;
    ts.tv_nsec = (ms % 1000) * 1000000;
    nanosleep(&ts, NULL);
#endif
}

/* ------------------------------------------------------------------ */
/*  std::math                                                         */
/* ------------------------------------------------------------------ */

double freak_math_sin(double x) { return sin(x); }
double freak_math_cos(double x) { return cos(x); }
double freak_math_tan(double x) { return tan(x); }
double freak_math_sqrt(double x) { return sqrt(x); }
double freak_math_pow(double base, double exp) { return pow(base, exp); }
double freak_math_floor(double x) { return floor(x); }
double freak_math_ceil(double x) { return ceil(x); }

int64_t freak_math_random_int(int64_t min_val, int64_t max_val) {
    if (min_val >= max_val) return min_val;
    /* Basic rand() is not great, but sufficient for standard lib default */
    int64_t r = rand();
    return min_val + (r % (max_val - min_val));
}

double freak_math_random_float(void) {
    return (double)rand() / (double)RAND_MAX;
}

/* ------------------------------------------------------------------ */
/*  std::random — the operating system's secure generator             */
/* ------------------------------------------------------------------ */

/* 64 bits from the OS CSPRNG: BCryptGenRandom on Windows, arc4random_buf
   on Apple, getrandom (or /dev/urandom where it is missing) elsewhere.
   There is no weak fallback: if the OS refuses, the program stops. */
#if defined(_WIN32)
/* BCryptGenRandom is looked up at run time, so programs need no bcrypt
   import library on either the MSVC or the MinGW toolchain. */
typedef LONG (WINAPI *freak_bcrypt_gen_random_fn)(void *, unsigned char *, ULONG, ULONG);
#define FREAK_BCRYPT_USE_SYSTEM_PREFERRED_RNG 0x00000002
#elif defined(__linux__) && defined(__has_include)
#if __has_include(<sys/random.h>)
#include <sys/random.h>
#define FREAK_HAVE_GETRANDOM 1
#endif
#endif

/* Zero `length` bytes at `data` so the compiler cannot drop the stores as
   dead, even right before free(): the memset goes through a volatile
   function pointer (a call the optimizer cannot see into) and, on GCC and
   Clang, a memory barrier that marks the bytes as read afterwards. Windows
   uses SecureZeroMemory, which documents the same guarantee. For secrets
   (keys, seeds, random bytes); plain memset is fine everywhere else. */
static void *(*const volatile freak_secure_memset)(void *, int, size_t) = memset;

static void freak_secure_wipe(void *data, size_t length) {
    if (!data || length == 0) return;
#if defined(_WIN32)
    SecureZeroMemory(data, length);
#else
    freak_secure_memset(data, 0, length);
#if defined(__GNUC__) || defined(__clang__)
    __asm__ __volatile__("" : : "r"(data) : "memory");
#endif
#endif
}

static void freak_os_random_fail(const char* why) {
    fprintf(stderr, "FREAK: the operating system's secure random source failed (%s)\n", why);
    exit(1);
}

static void freak_os_random_bytes(uint8_t* out, size_t length) {
#if defined(_WIN32)
    static freak_bcrypt_gen_random_fn gen_random = NULL;
    if (!gen_random) {
        HMODULE bcrypt = LoadLibraryW(L"bcrypt.dll");
        if (bcrypt) gen_random = (freak_bcrypt_gen_random_fn)(void *)GetProcAddress(bcrypt, "BCryptGenRandom");
        if (!gen_random) freak_os_random_fail("bcrypt.dll");
    }
    while (length > 0) {
        ULONG take = length > 0x40000000u ? 0x40000000u : (ULONG)length;
        if (gen_random(NULL, out, take, FREAK_BCRYPT_USE_SYSTEM_PREFERRED_RNG) < 0)
            freak_os_random_fail("BCryptGenRandom");
        out += take;
        length -= take;
    }
#elif defined(__APPLE__)
    arc4random_buf(out, length);
#else
    size_t got = 0;
#if defined(FREAK_HAVE_GETRANDOM)
    while (got < length) {
        ssize_t n = getrandom(out + got, length - got, 0);
        if (n > 0) { got += (size_t)n; continue; }
        if (n < 0 && errno == EINTR) continue;
        if (n < 0 && errno == ENOSYS) break;
        freak_os_random_fail("getrandom");
    }
#endif
    if (got < length) {
        int fd = open("/dev/urandom", O_RDONLY);
        if (fd < 0) freak_os_random_fail("/dev/urandom");
        while (got < length) {
            ssize_t n = read(fd, out + got, length - got);
            if (n > 0) { got += (size_t)n; continue; }
            if (n < 0 && errno == EINTR) continue;
            close(fd);
            freak_os_random_fail("/dev/urandom");
        }
        close(fd);
    }
#endif
}

int64_t freak_os_random_u64(void) {
    uint8_t bytes[8];
    freak_os_random_bytes(bytes, sizeof(bytes));
    int64_t value = 0;
    memcpy(&value, bytes, sizeof(value));
    return value;
}

/* ------------------------------------------------------------------ */
/*  String methods                                                    */
/* ------------------------------------------------------------------ */

#include <ctype.h>

int64_t freak_word_length(freak_word w) {
    return (int64_t)w.char_count;
}

freak_word freak_word_to_upper(freak_word w) {
    char* buf = freak_word_buf_alloc(w.length + 1);
    if (!buf) { fprintf(stderr, "FREAK: out of memory\n"); exit(1); }
    for (size_t i = 0; i < w.length; i++) {
        buf[i] = (char)toupper((unsigned char)w.data[i]);
    }
    buf[w.length] = '\0';
    return freak_word_own(buf, w.length);
}

freak_word freak_word_to_lower(freak_word w) {
    char* buf = freak_word_buf_alloc(w.length + 1);
    if (!buf) { fprintf(stderr, "FREAK: out of memory\n"); exit(1); }
    for (size_t i = 0; i < w.length; i++) {
        buf[i] = (char)tolower((unsigned char)w.data[i]);
    }
    buf[w.length] = '\0';
    return freak_word_own(buf, w.length);
}

/* Offset of the first needle at or after `from`, or SIZE_MAX. memchr finds
   candidate first bytes, so a scan costs about one pass over the haystack. */
static size_t freak_word_find_from(const char* hay, size_t hay_length,
                                   const char* needle, size_t needle_length, size_t from) {
    if (needle_length == 0) return from <= hay_length ? from : SIZE_MAX;
    if (needle_length > hay_length) return SIZE_MAX;
    size_t last = hay_length - needle_length;
    while (from <= last) {
        const char* hit = (const char*)memchr(hay + from, (unsigned char)needle[0], last - from + 1);
        if (!hit) return SIZE_MAX;
        size_t at = (size_t)(hit - hay);
        if (needle_length == 1 || memcmp(hit + 1, needle + 1, needle_length - 1) == 0) return at;
        from = at + 1;
    }
    return SIZE_MAX;
}

bool freak_word_contains(freak_word haystack, freak_word needle) {
    if (needle.length == 0) return true;
    return freak_word_find_from(haystack.data, haystack.length, needle.data, needle.length, 0) != SIZE_MAX;
}

bool freak_word_starts_with(freak_word w, freak_word prefix) {
    if (prefix.length > w.length) return false;
    return memcmp(w.data, prefix.data, prefix.length) == 0;
}

bool freak_word_ends_with(freak_word w, freak_word suffix) {
    if (suffix.length > w.length) return false;
    return memcmp(w.data + w.length - suffix.length, suffix.data, suffix.length) == 0;
}

freak_word freak_word_trim(freak_word w) {
    size_t start = 0;
    while (start < w.length && isspace((unsigned char)w.data[start])) start++;
    size_t end = w.length;
    while (end > start && isspace((unsigned char)w.data[end - 1])) end--;
    size_t new_len = end - start;
    char* buf = freak_word_buf_alloc(new_len + 1);
    if (!buf) { fprintf(stderr, "FREAK: out of memory\n"); exit(1); }
    memcpy(buf, w.data + start, new_len);
    buf[new_len] = '\0';
    return freak_word_own(buf, new_len);
}

freak_word freak_word_replace(freak_word w, freak_word old_s, freak_word new_s) {
    /* Method results are owned values. Even an identity replacement must not
       alias a parameter which the generated callee epilogue will release. */
    if (old_s.length == 0) return freak_word_clone(w);
    if (w.length < old_s.length) {
        char* buf = freak_word_buf_alloc(w.length + 1);
        if (!buf) { fprintf(stderr, "FREAK: out of memory\n"); exit(1); }
        memcpy(buf, w.data, w.length);
        buf[w.length] = '\0';
        return freak_word_own(buf, w.length);
    }
    /* Count occurrences */
    size_t count = 0;
    for (size_t at = freak_word_find_from(w.data, w.length, old_s.data, old_s.length, 0);
         at != SIZE_MAX;
         at = freak_word_find_from(w.data, w.length, old_s.data, old_s.length, at + old_s.length)) {
        count++;
    }
    if (count == 0) {
        char* buf = freak_word_buf_alloc(w.length + 1);
        if (!buf) { fprintf(stderr, "FREAK: out of memory\n"); exit(1); }
        memcpy(buf, w.data, w.length);
        buf[w.length] = '\0';
        return freak_word_own(buf, w.length);
    }
    size_t new_len = w.length;
    if (new_s.length >= old_s.length) {
        size_t growth = new_s.length - old_s.length;
        if (growth > 0 && count > (SIZE_MAX - w.length) / growth) {
            fprintf(stderr, "FREAK: word replacement size overflow\n");
            exit(1);
        }
        new_len = w.length + count * growth;
    } else {
        size_t shrink = old_s.length - new_s.length;
        new_len = w.length - count * shrink;
    }
    if (new_len == SIZE_MAX) {
        fprintf(stderr, "FREAK: word replacement size overflow\n");
        exit(1);
    }
    char* buf = freak_word_buf_alloc(new_len + 1);
    if (!buf) { fprintf(stderr, "FREAK: out of memory\n"); exit(1); }
    size_t j = 0, i = 0;
    for (size_t at = freak_word_find_from(w.data, w.length, old_s.data, old_s.length, 0);
         at != SIZE_MAX;
         at = freak_word_find_from(w.data, w.length, old_s.data, old_s.length, i)) {
        memcpy(buf + j, w.data + i, at - i);
        j += at - i;
        memcpy(buf + j, new_s.data, new_s.length);
        j += new_s.length;
        i = at + old_s.length;
    }
    memcpy(buf + j, w.data + i, w.length - i);
    buf[new_len] = '\0';
    return freak_word_own(buf, new_len);
}

/* Every one-byte word, NUL-terminated, so reading a character allocates
   nothing. */
#define FREAK_BYTE_WORD(n) { (char)(unsigned char)(n), '\0' }
#define FREAK_BYTE_WORDS_4(n) \
    FREAK_BYTE_WORD(n), FREAK_BYTE_WORD((n) + 1), FREAK_BYTE_WORD((n) + 2), FREAK_BYTE_WORD((n) + 3)
#define FREAK_BYTE_WORDS_16(n) \
    FREAK_BYTE_WORDS_4(n), FREAK_BYTE_WORDS_4((n) + 4), FREAK_BYTE_WORDS_4((n) + 8), FREAK_BYTE_WORDS_4((n) + 12)
#define FREAK_BYTE_WORDS_64(n) \
    FREAK_BYTE_WORDS_16(n), FREAK_BYTE_WORDS_16((n) + 16), FREAK_BYTE_WORDS_16((n) + 32), FREAK_BYTE_WORDS_16((n) + 48)
const char freak_word_byte_words[256][2] = {
    FREAK_BYTE_WORDS_64(0), FREAK_BYTE_WORDS_64(64), FREAK_BYTE_WORDS_64(128), FREAK_BYTE_WORDS_64(192)
};

static const char* freak_word_byte_literal(unsigned char value) {
    return freak_word_byte_words[value];
}

freak_word freak_word_char_at(freak_word w, int64_t index) {
    if (index < 0 || (size_t)index >= w.length) {
        return freak_word_lit("");
    }
    freak_word out;
    out.data = freak_word_byte_literal((unsigned char)w.data[index]);
    out.length = 1;
    out.char_count = 1;
    out.heap = false;
    out.borrowed = false;
    return out;
}

freak_word freak_word_index_checked(freak_word w, int64_t index) {
    if (index < 0 || (uint64_t)index >= w.length || !w.data) {
        const char *reason = "FREAK: word index out of range";
        if (!w.data && w.length != 0) {
            fprintf(stderr, "%s: byte index %" PRId64 ", byte length %zu (word data unavailable)\n",
                    reason, index, w.length);
        } else if (w.length == 0) {
            fprintf(stderr, "%s: byte index %" PRId64 ", empty word (no valid byte indexes)\n",
                    reason, index);
        } else {
            fprintf(stderr, "%s: byte index %" PRId64 ", byte length %zu (valid indexes: 0 through %zu)\n",
                    reason, index, w.length, w.length - 1);
        }
        exit(1);
    }
    char *byte = (char *)malloc(2);
    if (!byte) freak_panic(freak_word_lit("out of memory indexing word"));
    byte[0] = w.data[index];
    byte[1] = '\0';
    return freak_word_own(byte, 1);
}

static int64_t freak_stable_checksum_bytes(const unsigned char* data, size_t len) {
    uint64_t hash = UINT64_C(14695981039346656037);
    for (size_t i = 0; i < len; i++) {
        hash ^= (uint64_t)data[i];
        hash *= UINT64_C(1099511628211);
    }
    return (int64_t)(hash & UINT64_C(0x7fffffffffffffff));
}

/* Bootstrap word.byte_length(): the UTF-8 byte count, which V1's length()
   also returns. V4 bootstrap length() counts scalars, so byte sizes use this. */
int64_t freak_word_byte_length(freak_word w) {
    return (int64_t)w.length;
}

int64_t freak_word_byte_at(freak_word w, int64_t index) {
    if (!w.data || index < 0 || (uint64_t)index >= w.length) return -1;
    return (int64_t)(unsigned char)w.data[index];
}

int64_t freak_word_code(freak_word w) {
    if (!w.data || w.length == 0) return -1;
    const unsigned char *s = (const unsigned char *)w.data;
    unsigned char b0 = s[0];
    if (b0 < 0x80) return b0;
    size_t need;
    int64_t cp, min;
    if ((b0 & 0xE0) == 0xC0) { need = 1; cp = b0 & 0x1F; min = 0x80; }
    else if ((b0 & 0xF0) == 0xE0) { need = 2; cp = b0 & 0x0F; min = 0x800; }
    else if ((b0 & 0xF8) == 0xF0) { need = 3; cp = b0 & 0x07; min = 0x10000; }
    else return -1;
    if (w.length < need + 1) return -1;
    for (size_t i = 1; i <= need; i++) {
        if ((s[i] & 0xC0) != 0x80) return -1;
        cp = (cp << 6) | (s[i] & 0x3F);
    }
    if (cp < min || cp > 0x10FFFF || (cp >= 0xD800 && cp <= 0xDFFF)) return -1;
    return cp;
}

int64_t freak_word_checksum(freak_word w) {
    if (!w.data || w.length == 0) {
        return freak_stable_checksum_bytes((const unsigned char*)"", 0);
    }
    return freak_stable_checksum_bytes((const unsigned char*)w.data, w.length);
}

static freak_word freak_word_copy_range(freak_word w, size_t start, size_t end) {
    if (!w.data || start >= end || start >= w.length) {
        return freak_word_lit_sized("", 0);
    }
    if (end > w.length) end = w.length;
    size_t len = end - start;
    if (len == 1) {
        freak_word out;
        out.data = freak_word_byte_literal((unsigned char)w.data[start]);
        out.length = 1;
        out.char_count = 1;
        out.heap = false;
        out.borrowed = false;
        return out;
    }
    char* buf = freak_word_buf_alloc(len + 1);
    if (!buf) { fprintf(stderr, "FREAK: out of memory\n"); exit(1); }
    memcpy(buf, w.data + start, len);
    buf[len] = '\0';
    return freak_word_own(buf, len);
}

freak_word freak_word_snapshot_escape(freak_word w) {
    if (!w.data || w.length == 0) return freak_word_lit("");

    size_t escaped_len = w.length;
    for (size_t i = 0; i < w.length; i++) {
        char ch = w.data[i];
        if (ch == '%' || ch == '|' || ch == '\n' || ch == '\r') {
            if (escaped_len > SIZE_MAX - 2) {
                fprintf(stderr, "FREAK: snapshot escape overflow\n");
                exit(1);
            }
            escaped_len += 2;
        }
    }

    char* buf = (char*)malloc(escaped_len + 1);
    if (!buf) { fprintf(stderr, "FREAK: out of memory\n"); exit(1); }
    size_t out = 0;
    for (size_t i = 0; i < w.length; i++) {
        const char* encoded = NULL;
        switch (w.data[i]) {
            case '%': encoded = "%25"; break;
            case '|': encoded = "%7C"; break;
            case '\n': encoded = "%0A"; break;
            case '\r': encoded = "%0D"; break;
            default: break;
        }
        if (encoded) {
            memcpy(buf + out, encoded, 3);
            out += 3;
        } else {
            buf[out++] = w.data[i];
        }
    }
    buf[out] = '\0';
    return freak_word_own(buf, out);
}

freak_word freak_word_snapshot_unescape(freak_word w) {
    if (!w.data || w.length == 0) return freak_word_lit("");

    char* buf = (char*)malloc(w.length + 1);
    if (!buf) { fprintf(stderr, "FREAK: out of memory\n"); exit(1); }
    size_t out = 0;
    size_t i = 0;
    while (i < w.length) {
        if (w.data[i] == '%' && i + 2 < w.length) {
            const char* code = w.data + i;
            if (code[1] == '2' && code[2] == '5') {
                buf[out++] = '%';
                i += 3;
                continue;
            }
            if (code[1] == '7' && code[2] == 'C') {
                buf[out++] = '|';
                i += 3;
                continue;
            }
            if (code[1] == '0' && code[2] == 'A') {
                buf[out++] = '\n';
                i += 3;
                continue;
            }
            if (code[1] == '0' && code[2] == 'D') {
                buf[out++] = '\r';
                i += 3;
                continue;
            }
        }
        buf[out++] = w.data[i++];
    }
    buf[out] = '\0';
    return freak_word_own(buf, out);
}

int64_t freak_word_snapshot_line_count(freak_word w) {
    if (!w.data || w.length == 0) return 0;
    int64_t count = 1;
    for (size_t i = 0; i < w.length; i++) {
        if (w.data[i] == '\n') count++;
    }
    return count;
}

freak_word freak_word_snapshot_line(freak_word w, int64_t wanted) {
    if (!w.data || wanted < 0) return freak_word_lit("");
    int64_t line = 0;
    size_t start = 0;
    for (size_t i = 0; i < w.length; i++) {
        if (w.data[i] == '\n') {
            if (line == wanted) return freak_word_copy_range(w, start, i);
            line++;
            start = i + 1;
        }
    }
    if (line == wanted) return freak_word_copy_range(w, start, w.length);
    return freak_word_lit("");
}

int64_t freak_word_snapshot_field_count(freak_word w) {
    if (!w.data || w.length == 0) return 0;
    int64_t count = 1;
    for (size_t i = 0; i < w.length; i++) {
        if (w.data[i] == '|') count++;
    }
    return count;
}

freak_word freak_word_snapshot_field_raw(freak_word w, int64_t wanted) {
    if (!w.data || wanted < 0) return freak_word_lit("");
    int64_t field = 0;
    size_t start = 0;
    for (size_t i = 0; i < w.length; i++) {
        if (w.data[i] == '|') {
            if (field == wanted) return freak_word_copy_range(w, start, i);
            field++;
            start = i + 1;
        }
    }
    if (field == wanted) return freak_word_copy_range(w, start, w.length);
    return freak_word_lit("");
}

freak_word freak_word_substring(freak_word w, int64_t start, int64_t len) {
    if (start < 0 || (size_t)start >= w.length || len <= 0) {
        return freak_word_lit_sized("", 0);
    }
    if ((size_t)(start + len) > w.length) {
        len = (int64_t)(w.length - (size_t)start);
    }
    if (len == 1) {
        freak_word out;
        out.data = freak_word_byte_literal((unsigned char)w.data[start]);
        out.length = 1;
        out.char_count = 1;
        out.heap = false;
        out.borrowed = false;
        return out;
    }
    char* buf = freak_word_buf_alloc((size_t)len + 1);
    if (!buf) { fprintf(stderr, "FREAK: out of memory\n"); exit(1); }
    memcpy(buf, w.data + start, (size_t)len);
    buf[len] = '\0';
    return freak_word_own(buf, (size_t)len);
}

int64_t freak_word_to_int(freak_word w) {
    const char* text = w.data;
    if (text) {
        const char* p = text;
        int negative = 0;
        if (*p == '-') { negative = 1; p++; }
        if (*p >= '0' && *p <= '9') {
            uint64_t value = 0;
            int digits = 0;
            while (*p >= '0' && *p <= '9' && digits < 20) {
                value = value * 10 + (uint64_t)(*p - '0');
                p++;
                digits++;
            }
            if (digits <= 19 && !(*p >= '0' && *p <= '9')) {
                if (!negative && value <= (uint64_t)INT64_MAX) return (int64_t)value;
                if (negative && value <= (uint64_t)INT64_MAX + 1u) return (int64_t)((uint64_t)0 - value);
            }
        }
    }
    return strtoll(w.data, NULL, 10);
}

static int64_t freak_parse_status_value = FREAK_PARSE_STATUS_OK;

static void freak_parse_fail(int64_t code) {
    /* Sticky like ByteBuffer status: the first failure wins until cleared. */
    if (freak_parse_status_value == FREAK_PARSE_STATUS_OK) {
        freak_parse_status_value = code;
    }
}

int64_t freak_parse_status(void) {
    return freak_parse_status_value;
}

void freak_parse_clear_status(void) {
    freak_parse_status_value = FREAK_PARSE_STATUS_OK;
}

int64_t freak_word_parse_int(freak_word w) {
    const char* text = w.data ? w.data : "";
    size_t length = w.data ? w.length : 0;
    size_t i = 0;
    bool negative = false;
    if (i < length && (text[i] == '+' || text[i] == '-')) {
        negative = (text[i] == '-');
        i += 1;
    }
    if (i >= length) {
        /* Empty input or sign-only text. */
        freak_parse_fail(FREAK_PARSE_STATUS_INVALID);
        return 0;
    }
    uint64_t acc = 0;
    uint64_t limit = negative ? ((uint64_t)INT64_MAX + 1u) : (uint64_t)INT64_MAX;
    size_t digits = 0;
    for (; i < length; i += 1) {
        char c = text[i];
        if (c < '0' || c > '9') {
            freak_parse_fail(FREAK_PARSE_STATUS_INVALID);
            return 0;
        }
        unsigned digit = (unsigned)(c - '0');
        if (acc > (limit - digit) / 10u) {
            freak_parse_fail(FREAK_PARSE_STATUS_OUT_OF_RANGE);
            return 0;
        }
        acc = acc * 10u + digit;
        digits += 1;
    }
    if (digits == 0) {
        freak_parse_fail(FREAK_PARSE_STATUS_INVALID);
        return 0;
    }
    if (negative) {
        if (acc == (uint64_t)INT64_MAX + 1u) return INT64_MIN;
        return -(int64_t)acc;
    }
    return (int64_t)acc;
}

double freak_word_parse_num(freak_word w) {
    const char* text = w.data ? w.data : "";
    size_t length = w.data ? w.length : 0;
    size_t i = 0;
    if (i < length && (text[i] == '+' || text[i] == '-')) i += 1;
    size_t int_digits = 0;
    while (i < length && text[i] >= '0' && text[i] <= '9') { i += 1; int_digits += 1; }
    size_t frac_digits = 0;
    if (i < length && text[i] == '.') {
        i += 1;
        while (i < length && text[i] >= '0' && text[i] <= '9') { i += 1; frac_digits += 1; }
    }
    if (int_digits == 0 && frac_digits == 0) {
        freak_parse_fail(FREAK_PARSE_STATUS_INVALID);
        return 0.0;
    }
    if (i < length && (text[i] == 'e' || text[i] == 'E')) {
        size_t j = i + 1;
        if (j < length && (text[j] == '+' || text[j] == '-')) j += 1;
        size_t exp_digits = 0;
        while (j < length && text[j] >= '0' && text[j] <= '9') { j += 1; exp_digits += 1; }
        if (exp_digits == 0) {
            freak_parse_fail(FREAK_PARSE_STATUS_INVALID);
            return 0.0;
        }
        i = j;
    }
    if (i != length) {
        freak_parse_fail(FREAK_PARSE_STATUS_INVALID);
        return 0.0;
    }
    /* The strict scan above already rejected whitespace, junk suffixes, and
       embedded NULs, so a bounded copy converts exactly what was checked. */
    char* buf = (char*)malloc(length + 1);
    if (!buf) { fprintf(stderr, "FREAK: out of memory\n"); exit(1); }
    if (length > 0) memcpy(buf, text, length);
    buf[length] = '\0';
    errno = 0;
    char* end = NULL;
    double value = strtod(buf, &end);
    bool converted = (end != buf && *end == '\0');
    int convert_errno = errno;
    free(buf);
    if (!converted) {
        freak_parse_fail(FREAK_PARSE_STATUS_INVALID);
        return 0.0;
    }
    if (convert_errno == ERANGE) {
        freak_parse_fail(FREAK_PARSE_STATUS_OUT_OF_RANGE);
        return 0.0;
    }
    return value;
}

int64_t freak_word_compare(freak_word a, freak_word b) {
    size_t shared = a.length < b.length ? a.length : b.length;
    int r = shared ? memcmp(a.data, b.data, shared) : 0;
    if (r < 0) return -1;
    if (r > 0) return 1;
    if (a.length < b.length) return -1;
    if (a.length > b.length) return 1;
    return 0;
}

double freak_word_to_num(freak_word w) {
    return strtod(w.data, NULL);
}

/**
 * Parses a word as a floating-point number.
 *
 * @param w Word containing the numeric representation.
 * @return The parsed floating-point value.
 */
double freak_parse_num(freak_word w) {
    return strtod(w.data, NULL);
}

/**
 * Formats a floating-point number as a heap-owned word.
 * @param n Number to format.
 * @return The formatted number.
 */
freak_word freak_num_to_fixed(double n, int64_t digits) {
    if (digits < 0) digits = 0;
    if (digits > 20) digits = 20;
    int len = snprintf(NULL, 0, "%.*f", (int)digits, n);
    if (len < 0) len = 0;
    char* buf = (char*)malloc((size_t)len + 1);
    if (!buf) { fprintf(stderr, "FREAK: out of memory\n"); exit(1); }
    snprintf(buf, (size_t)len + 1, "%.*f", (int)digits, n);
    return freak_word_own(buf, (size_t)len);
}

freak_word freak_format_num(double n) {
    char* buf = (char*)malloc(64);
    if (!buf) { fprintf(stderr, "FREAK: out of memory\n"); exit(1); }
    int len = snprintf(buf, 64, "%.10g", n);
    if (len < 0) len = 0;
    return freak_word_own(buf, (size_t)len);
}

/* ------------------------------------------------------------------ */
/*  std::process                                                      */
/* ------------------------------------------------------------------ */

freak_process_output freak_process_run(freak_word cmd, void* args) {
    (void)args;
    freak_process_output out;
    const char* cmd_str = freak_word_to_cstr(cmd);

    /* Capture stdout via popen */
    #ifdef _WIN32
    FILE* fp = _popen(cmd_str, "r");
    #else
    FILE* fp = popen(cmd_str, "r");
    #endif

    if (!fp) {
        out.out = freak_word_lit("");
        out.err = freak_word_lit("Failed to execute command");
        out.exit_code = -1;
        out.success = false;
        return out;
    }

    /* Read all output */
    size_t cap = 4096;
    size_t len = 0;
    char* buf = (char*)malloc(cap);
    size_t n;
    while ((n = fread(buf + len, 1, cap - len - 1, fp)) > 0) {
        len += n;
        if (len + 1 >= cap) {
            cap *= 2;
            buf = (char*)realloc(buf, cap);
        }
    }
    buf[len] = '\0';

    #ifdef _WIN32
    int status = _pclose(fp);
    #else
    int status = pclose(fp);
    #endif

    out.out = freak_word_own(buf, len);
    out.err = freak_word_lit("");
    out.exit_code = freak_normalize_process_status(status);
    out.success = (out.exit_code == 0);
    return out;
}

/* Simple exec: run command, return exit code */
int64_t freak_process_exec(freak_word cmd) {
    const char* cmd_str = freak_word_to_cstr(cmd);
    return freak_normalize_process_status(system(cmd_str));
}

/* Exec and capture stdout */
freak_word freak_process_exec_capture(freak_word cmd) {
    freak_process_output r = freak_process_run(cmd, NULL);
    return r.out;
}

freak_process_handle freak_process_spawn(freak_word cmd, void* args) {
    (void)cmd;
    (void)args;
    freak_process_handle h;
    h.pid = 0;
    return h;
}

uint64_t freak_process_pid(void) {
#if defined(_WIN32)
    return (uint64_t)GetCurrentProcessId();
#else
    return (uint64_t)getpid();
#endif
}

void freak_process_exit(int64_t code) {
    exit((int)code);
}

freak_word freak_process_input(void) {
    return freak_ask(freak_word_lit(""));
}

#ifdef _WIN32
static wchar_t* freak_process_environment_to_wide(freak_word value) {
    if (value.length > INT_MAX) {
        freak_system_runtime_fail("environment variable is too large");
    }
    int chars = value.length == 0 ? 0 : MultiByteToWideChar(
        CP_UTF8, MB_ERR_INVALID_CHARS, value.data, (int)value.length, NULL, 0);
    if (value.length > 0 && chars <= 0) {
        freak_system_runtime_fail("environment variable is not valid UTF-8");
    }
    if ((size_t)chars >= SIZE_MAX / sizeof(wchar_t)) {
        freak_system_runtime_fail("environment variable is too large");
    }
    wchar_t* wide = (wchar_t*)malloc(
        ((size_t)chars + 1) * sizeof(wchar_t));
    if (!wide) {
        freak_system_runtime_fail("out of memory converting environment variable");
    }
    if (chars > 0) {
        MultiByteToWideChar(
            CP_UTF8, MB_ERR_INVALID_CHARS, value.data, (int)value.length,
            wide, chars);
    }
    wide[chars] = L'\0';
    return wide;
}
#endif

static bool freak_process_environment_snapshot(
        freak_word name, freak_word* snapshot) {
    freak_process_validate_env_name(name);
    *snapshot = freak_word_lit("");
#ifdef _WIN32
    wchar_t* wide_name = freak_process_environment_to_wide(name);
    freak_process_environment_acquire();
    for (;;) {
        SetLastError(ERROR_SUCCESS);
        DWORD required = GetEnvironmentVariableW(wide_name, NULL, 0);
        if (required == 0) {
            DWORD error = GetLastError();
            freak_process_environment_release();
            free(wide_name);
            if (error == ERROR_SUCCESS) return true;
            if (error == ERROR_ENVVAR_NOT_FOUND) return false;
            freak_system_runtime_fail("cannot read environment variable");
        }
        if ((size_t)required > SIZE_MAX / sizeof(wchar_t)) {
            freak_system_runtime_fail("environment variable is too large");
        }
        wchar_t* wide_value = (wchar_t*)malloc((size_t)required * sizeof(wchar_t));
        if (!wide_value) {
            freak_system_runtime_fail("out of memory reading environment variable");
        }
        SetLastError(ERROR_SUCCESS);
        DWORD copied = GetEnvironmentVariableW(wide_name, wide_value, required);
        if (copied >= required) {
            free(wide_value);
            continue;
        }
        if (copied == 0 && GetLastError() != ERROR_SUCCESS) {
            DWORD error = GetLastError();
            free(wide_value);
            freak_process_environment_release();
            free(wide_name);
            if (error == ERROR_ENVVAR_NOT_FOUND) return false;
            freak_system_runtime_fail("cannot read environment variable");
        }
        if (copied == 0) {
            free(wide_value);
            freak_process_environment_release();
            free(wide_name);
            return true;
        }
        if (copied > (DWORD)INT_MAX) {
            free(wide_value);
            freak_system_runtime_fail("environment variable is too large");
        }
        freak_system_test_snapshot_hook();
        int utf8_bytes = WideCharToMultiByte(
            CP_UTF8, WC_ERR_INVALID_CHARS, wide_value, (int)copied,
            NULL, 0, NULL, NULL);
        if (utf8_bytes <= 0) {
            free(wide_value);
            freak_system_runtime_fail("environment variable is not valid Unicode");
        }
        char* result = (char*)malloc((size_t)utf8_bytes + 1);
        if (!result) {
            free(wide_value);
            freak_system_runtime_fail("out of memory reading environment variable");
        }
        WideCharToMultiByte(
            CP_UTF8, WC_ERR_INVALID_CHARS, wide_value, (int)copied,
            result, utf8_bytes, NULL, NULL);
        free(wide_value);
        freak_process_environment_release();
        free(wide_name);
        result[utf8_bytes] = '\0';
        *snapshot = freak_word_own(result, (size_t)utf8_bytes);
        return true;
    }
#else
    char* name_copy = freak_system_copy_c_string(
        name, "out of memory reading environment variable");
    freak_process_environment_acquire();
    const char* value = getenv(name_copy);
    if (!value) {
        freak_process_environment_release();
        free(name_copy);
        return false;
    }
    freak_system_test_snapshot_hook();
    size_t length = strlen(value);
    if (!freak_system_utf8_valid(value, length)) {
        freak_system_runtime_fail("environment variable is not valid UTF-8");
    }
    if (length == 0) {
        freak_process_environment_release();
        free(name_copy);
        return true;
    }
    if (length == SIZE_MAX) {
        freak_system_runtime_fail("environment variable is too large");
    }
    char* copy = (char*)malloc(length + 1);
    if (!copy) freak_system_runtime_fail("out of memory reading environment variable");
    memcpy(copy, value, length + 1);
    freak_process_environment_release();
    free(name_copy);
    *snapshot = freak_word_own(copy, length);
    return true;
#endif
}

freak_maybe_word freak_process_env_var(freak_word name) {
    freak_maybe_word result;
    result.has_value = freak_process_environment_snapshot(name, &result.value);
    return result;
}

void freak_process_set_env(freak_word name, freak_word value) {
    freak_process_validate_env_name(name);
    freak_process_validate_env_value(value);
#ifdef _WIN32
    wchar_t* wide_name = freak_process_environment_to_wide(name);
    wchar_t* wide_value = freak_process_environment_to_wide(value);
    freak_system_test_writer_hook();
    freak_process_environment_acquire();
    BOOL set_result = SetEnvironmentVariableW(wide_name, wide_value);
    freak_process_environment_release();
    free(wide_name);
    free(wide_value);
    if (!set_result) freak_system_runtime_fail("cannot set environment variable");
#else
    char* name_copy = freak_system_copy_c_string(
        name, "out of memory setting environment variable");
    char* value_copy = freak_system_copy_c_string(
        value, "out of memory setting environment variable");
    freak_system_test_writer_hook();
    freak_process_environment_acquire();
    int set_result = setenv(name_copy, value_copy, 1);
    freak_process_environment_release();
    free(name_copy);
    free(value_copy);
    if (set_result != 0) {
        freak_system_runtime_fail("cannot set environment variable");
    }
#endif
}

freak_word freak_process_env(freak_word name) {
    freak_word result = FREAK_WORD_EMPTY;
    (void)freak_process_environment_snapshot(name, &result);
    return result;
}

void* freak_process_args(void) {
#ifdef _WIN32
    freak_args_windows_prepare();
#endif
    return (void*)freak_argv;
}

int64_t freak_process_wait(freak_process_handle p) {
    (void)p;
    return -1;
}

bool freak_process_kill(freak_process_handle p) {
    (void)p;
    return false;
}

/* ------------------------------------------------------------------ */
/*  std::thread                                                       */
/* ------------------------------------------------------------------ */

freak_thread_handle freak_thread_spawn(freak_closure f) {
    (void)f;
    freak_thread_handle h;
    h.id = 0;
    h.finished = true;
    return h;
}

uint64_t freak_thread_current_id(void) {
    return 0;
}

void freak_thread_yield_now(void) {
    /* Minimal stub: no scheduler hint available without platform APIs. */
}

uint64_t freak_thread_available_parallelism(void) {
    return 1;
}

bool freak_thread_join(freak_thread_handle h) {
    (void)h;
    return true;
}

uint64_t freak_thread_id(freak_thread_handle h) {
    return h.id;
}

bool freak_thread_is_finished(freak_thread_handle h) {
    return h.finished;
}

int64_t freak_atomic_int_load(freak_atomic_int* a) {
    return a ? a->value : 0;
}

void freak_atomic_int_store(freak_atomic_int* a, int64_t v) {
    if (a) a->value = v;
}

int64_t freak_atomic_int_fetch_add(freak_atomic_int* a, int64_t n) {
    if (!a) return 0;
    int64_t old = a->value;
    a->value += n;
    return old;
}

bool freak_atomic_int_compare_swap(freak_atomic_int* a, int64_t old_v, int64_t new_v) {
    if (!a) return false;
    if (a->value == old_v) {
        a->value = new_v;
        return true;
    }
    return false;
}

bool freak_atomic_bool_load(freak_atomic_bool* a) {
    return a ? a->value : false;
}

void freak_atomic_bool_store(freak_atomic_bool* a, bool v) {
    if (a) a->value = v;
}

bool freak_atomic_bool_flip(freak_atomic_bool* a) {
    if (!a) return false;
    a->value = !a->value;
    return a->value;
}

/* ------------------------------------------------------------------ */
/*  std::bytes                                                        */
/* ------------------------------------------------------------------ */

static void freak_bytes_ensure_capacity(freak_byte_buffer* b, size_t needed) {
    if (!b) return;
    if (b->capacity >= needed) return;
    size_t new_cap = b->capacity ? b->capacity : 16;
    while (new_cap < needed) new_cap *= 2;
    uint8_t* n = (uint8_t*)realloc(b->data, new_cap);
    if (!n) {
        fprintf(stderr, "FREAK: out of memory\n");
        exit(1);
    }
    b->data = n;
    b->capacity = new_cap;
}

freak_byte_buffer freak_bytes_new(void) {
    freak_byte_buffer b;
    b.data = NULL;
    b.length = 0;
    b.capacity = 0;
    b.cursor = 0;
    return b;
}

freak_byte_buffer freak_bytes_from(void* data) {
    (void)data;
    return freak_bytes_new();
}

void freak_bytes_write_byte(freak_byte_buffer* b, uint8_t v) {
    if (!b) return;
    freak_bytes_ensure_capacity(b, b->length + 1);
    b->data[b->length++] = v;
}

void freak_bytes_write_int(freak_byte_buffer* b, int64_t v) {
    if (!b) return;
    for (int i = 0; i < 8; i++) {
        freak_bytes_write_byte(b, (uint8_t)((uint64_t)v >> (i * 8)));
    }
}

void freak_bytes_write_int_be(freak_byte_buffer* b, int64_t v) {
    if (!b) return;
    for (int i = 7; i >= 0; i--) {
        freak_bytes_write_byte(b, (uint8_t)((uint64_t)v >> (i * 8)));
    }
}

void freak_bytes_write_word(freak_byte_buffer* b, freak_word s) {
    if (!b) return;
    freak_bytes_write_bytes(b, (const uint8_t*)s.data, s.length);
}

void freak_bytes_write_bytes(freak_byte_buffer* b, const uint8_t* data, size_t n) {
    if (!b || !data || n == 0) return;
    freak_bytes_ensure_capacity(b, b->length + n);
    memcpy(b->data + b->length, data, n);
    b->length += n;
}

freak_maybe_int freak_bytes_read_byte(freak_byte_buffer* b) {
    freak_maybe_int r;
    if (!b || b->cursor >= b->length) {
        r.has_value = false;
        r.value = 0;
        return r;
    }
    r.has_value = true;
    r.value = (int64_t)b->data[b->cursor++];
    return r;
}

freak_maybe_int freak_bytes_read_int(freak_byte_buffer* b) {
    freak_maybe_int r;
    if (!b || b->cursor + 8 > b->length) {
        r.has_value = false;
        r.value = 0;
        return r;
    }
    uint64_t acc = 0;
    for (int i = 0; i < 8; i++) {
        acc |= ((uint64_t)b->data[b->cursor++]) << (i * 8);
    }
    r.has_value = true;
    r.value = (int64_t)acc;
    return r;
}

freak_maybe_word freak_bytes_read_word(freak_byte_buffer* b, uint64_t len) {
    freak_maybe_word r;
    if (!b || b->cursor + (size_t)len > b->length) {
        r.has_value = false;
        r.value = freak_word_lit("");
        return r;
    }
    char* s = (char*)malloc((size_t)len + 1);
    if (!s) {
        fprintf(stderr, "FREAK: out of memory\n");
        exit(1);
    }
    memcpy(s, b->data + b->cursor, (size_t)len);
    s[len] = '\0';
    b->cursor += (size_t)len;
    r.has_value = true;
    r.value = freak_word_own(s, (size_t)len);
    return r;
}

void freak_bytes_seek(freak_byte_buffer* b, uint64_t pos) {
    if (!b) return;
    if (pos > b->length) pos = b->length;
    b->cursor = (size_t)pos;
}

uint64_t freak_bytes_position(const freak_byte_buffer* b) {
    return b ? (uint64_t)b->cursor : 0;
}

uint64_t freak_bytes_length(const freak_byte_buffer* b) {
    return b ? (uint64_t)b->length : 0;
}

void* freak_bytes_to_list(const freak_byte_buffer* b) {
    (void)b;
    return NULL;
}

freak_result_word_word freak_bytes_to_word(const freak_byte_buffer* b) {
    freak_result_word_word r;
    if (!b) {
        r.is_ok = false;
        r.data.err_val = freak_word_lit("null byte buffer");
        return r;
    }
    char* s = (char*)malloc(b->length + 1);
    if (!s) {
        fprintf(stderr, "FREAK: out of memory\n");
        exit(1);
    }
    memcpy(s, b->data, b->length);
    s[b->length] = '\0';
    r.is_ok = true;
    r.data.ok_val = freak_word_own(s, b->length);
    return r;
}

void freak_enable_ansi(void) {
#ifdef _WIN32
    /* Match the console code page to our UTF-8 string literals before writing banner art. */
    SetConsoleOutputCP(CP_UTF8);
    SetConsoleCP(CP_UTF8);

    HANDLE handles[2];
    handles[0] = GetStdHandle(STD_OUTPUT_HANDLE);
    handles[1] = GetStdHandle(STD_ERROR_HANDLE);

    for (int i = 0; i < 2; i++) {
        HANDLE h = handles[i];
        if (!h || h == INVALID_HANDLE_VALUE) {
            continue;
        }

        DWORD mode = 0;
        if (!GetConsoleMode(h, &mode)) {
            continue;
        }

        mode |= ENABLE_VIRTUAL_TERMINAL_PROCESSING;
        SetConsoleMode(h, mode);
    }
#endif
}

void freak_llvm_setup_args(int64_t argc, int64_t argv) {
    freak_enable_ansi();
#ifdef _WIN32
    (void)argc; (void)argv;
    freak_args_windows_prepare();
#else
    freak_argc = (int)argc;
    freak_argv = (char**)argv;
#endif
}

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

freak_llvm_owned_word** freak_llvm_owned_buckets = NULL;
unsigned freak_llvm_owned_shift = 0;
static size_t freak_llvm_owned_bucket_count = 0;
static size_t freak_llvm_owned_count = 0;
unsigned char* freak_llvm_tiny_base = NULL;
size_t freak_llvm_tiny_used_bytes = 0;
static size_t freak_llvm_tiny_live = 0;

/* The reserve is virtual, and chunks are faulted in on use. Only Linux
   x86-64 with the ordinary mmap/madvise ABI uses this pilot; sanitized builds
   retain the individually allocated reference path. One empty chunk stays
   warm; other empty chunks are discarded without exposing their addresses to
   unrelated allocations. The word ABI stays a plain pointer to bytes. */
#if defined(__linux__) && defined(__x86_64__) && defined(MADV_DONTNEED) && !defined(FREAK_SLAB_ASAN_ACTIVE)
#define FREAK_TINY_ARENA_ENABLED 1
#define FREAK_TINY_ARENA_BYTES (128u * 1024u * 1024u)
#define FREAK_TINY_CHUNK_SLOTS 512u /* nine 4 KiB pages for 72-byte LP64 blocks */
#define FREAK_TINY_CHUNK_BYTES (FREAK_TINY_CHUNK_SLOTS * sizeof(freak_llvm_tiny_word))
#define FREAK_TINY_CHUNKS (FREAK_TINY_ARENA_BYTES / FREAK_TINY_CHUNK_BYTES)
#define FREAK_TINY_NO_SLOT UINT16_MAX
typedef struct {
    uint16_t used, live, free_head;
    int32_t next;
} freak_tiny_chunk;
static freak_tiny_chunk freak_tiny_chunks[FREAK_TINY_CHUNKS];
static size_t freak_tiny_chunk_count;
static int32_t freak_tiny_available = -1;
static int32_t freak_tiny_cached_empty = -1;
static bool freak_tiny_unavailable;

static freak_llvm_tiny_word* freak_tiny_block(size_t chunk, size_t slot) {
    return (freak_llvm_tiny_word*)(freak_llvm_tiny_base + chunk * FREAK_TINY_CHUNK_BYTES) + slot;
}
static freak_llvm_owned_word* freak_tiny_allocate(size_t length) {
    if (!freak_llvm_tiny_base) {
        if (freak_tiny_unavailable) return NULL;
        long page = sysconf(_SC_PAGESIZE);
        if (page <= 0 || FREAK_TINY_CHUNK_BYTES % (size_t)page) {
            freak_tiny_unavailable = true;
            return NULL;
        }
        void* base = mmap(NULL, FREAK_TINY_CHUNKS * FREAK_TINY_CHUNK_BYTES,
                         PROT_READ | PROT_WRITE, MAP_PRIVATE | FREAK_SLAB_MAP_ANON, -1, 0);
        if (base == MAP_FAILED) {
            freak_tiny_unavailable = true;
            return NULL;
        }
        freak_llvm_tiny_base = (unsigned char*)base;
    }
    if (freak_tiny_available < 0) {
        if (freak_tiny_chunk_count >= FREAK_TINY_CHUNKS) return NULL;
        size_t i = freak_tiny_chunk_count++;
        freak_tiny_chunks[i].free_head = FREAK_TINY_NO_SLOT;
        freak_tiny_chunks[i].next = -1;
        freak_tiny_available = (int32_t)i;
        freak_llvm_tiny_used_bytes = freak_tiny_chunk_count * FREAK_TINY_CHUNK_BYTES;
    }
    size_t i = (size_t)freak_tiny_available;
    freak_tiny_chunk* chunk = &freak_tiny_chunks[i];
    if (freak_tiny_cached_empty == (int32_t)i) freak_tiny_cached_empty = -1;
    size_t slot;
    if (chunk->free_head != FREAK_TINY_NO_SLOT) {
        slot = chunk->free_head;
        /* Free slots keep only the next index in the otherwise dead length. */
        chunk->free_head = (uint16_t)freak_tiny_block(i, slot)->record.length;
    } else slot = chunk->used++;
    freak_llvm_tiny_word* block = freak_tiny_block(i, slot);
    freak_llvm_owned_word* record = &block->record;
    record->pointer = block->bytes;
    record->length = length;
    record->capacity = FREAK_LLVM_TINY_WORD_BYTES;
    record->scalar_length = SIZE_MAX;
    record->scalar_count = 0;
    record->refs = 1;
    record->storage = FREAK_LLVM_WORD_INLINE;
    record->next = NULL;
    if (++chunk->live == FREAK_TINY_CHUNK_SLOTS) {
        freak_tiny_available = chunk->next;
        chunk->next = -1;
    }
    freak_llvm_tiny_live++;
    freak_llvm_owned_count++;
    return record;
}
static void freak_tiny_release(freak_llvm_owned_word* record) {
    size_t offset = (size_t)((unsigned char*)record - freak_llvm_tiny_base);
    size_t i = offset / FREAK_TINY_CHUNK_BYTES;
    size_t slot = (offset % FREAK_TINY_CHUNK_BYTES) / sizeof(freak_llvm_tiny_word);
    freak_tiny_chunk* chunk = &freak_tiny_chunks[i];
    if (chunk->live == FREAK_TINY_CHUNK_SLOTS) {
        chunk->next = freak_tiny_available;
        freak_tiny_available = (int32_t)i;
    }
    record->pointer = NULL;
    record->refs = 0;
    record->length = chunk->free_head;
    chunk->free_head = (uint16_t)slot;
    if (--chunk->live == 0) {
        chunk->used = 0;
        chunk->free_head = FREAK_TINY_NO_SLOT;
        /* Discard the previous empty chunk, keeping exactly one warm.
           Registry probes into a discarded chunk see zeroed records. */
        if (freak_tiny_cached_empty >= 0) {
            size_t old = (size_t)freak_tiny_cached_empty;
            if (freak_tiny_chunks[old].live == 0) {
                (void)madvise(freak_llvm_tiny_base + old * FREAK_TINY_CHUNK_BYTES,
                              FREAK_TINY_CHUNK_BYTES, MADV_DONTNEED);
            }
        }
        freak_tiny_cached_empty = (int32_t)i;
    }
    freak_llvm_tiny_live--;
    freak_llvm_owned_count--;
}
#endif

/* Released registry records are kept for reuse: every owned word needs one,
   and a malloc/free pair per word showed up in request-heavy servers. */
static freak_llvm_owned_word* freak_llvm_owned_spare = NULL;
static size_t freak_llvm_owned_spare_count = 0;
#ifndef FREAK_LLVM_OWNED_SPARE_MAX
#define FREAK_LLVM_OWNED_SPARE_MAX 4096
#endif

static freak_llvm_owned_word* freak_llvm_owned_record_new(void) {
    freak_llvm_owned_word* record = freak_llvm_owned_spare;
    if (record) {
        freak_llvm_owned_spare = record->next;
        freak_llvm_owned_spare_count -= 1;
        return record;
    }
    return (freak_llvm_owned_word*)malloc(sizeof(*record));
}

static void freak_llvm_owned_record_free(freak_llvm_owned_word* record) {
    if (freak_llvm_owned_spare_count >= FREAK_LLVM_OWNED_SPARE_MAX) {
        free(record);
        return;
    }
    record->next = freak_llvm_owned_spare;
    freak_llvm_owned_spare = record;
    freak_llvm_owned_spare_count += 1;
}

/* Short words keep their bytes in the record's own block: one allocation, and
   the record and its bytes share a cache line. 40 bytes fit every int, the
   usual names and keys, and keep the block at 104 bytes on 64-bit targets.
   Sanitized builds always use separate buffers, so a stale read is reported. */
#define FREAK_LLVM_WORD_INLINE_BYTES 40
typedef struct freak_llvm_inline_word {
    freak_llvm_owned_word record;
    char bytes[FREAK_LLVM_WORD_INLINE_BYTES];
} freak_llvm_inline_word;
static freak_llvm_owned_word* freak_llvm_inline_spare = NULL;
static size_t freak_llvm_inline_spare_count = 0;
/* Released blocks kept for reuse, at most (about 1.7 MB). */
#define FREAK_LLVM_INLINE_SPARE_MAX 16384
/* Constant words in the registry: they live to process exit by design, so the
   ownership audit subtracts them. */
static size_t freak_llvm_static_count = 0;

/* Frees a record that already left the registry, with the bytes it owns. */
static void freak_llvm_owned_destroy(freak_llvm_owned_word* owned) {
    if (owned->storage == FREAK_LLVM_WORD_INLINE) {
        if (freak_llvm_inline_spare_count >= FREAK_LLVM_INLINE_SPARE_MAX) {
            free(owned);
            return;
        }
        owned->next = freak_llvm_inline_spare;
        freak_llvm_inline_spare = owned;
        freak_llvm_inline_spare_count += 1;
        return;
    }
    freak_word_buf_free_raw(owned->pointer);
    freak_llvm_owned_record_free(owned);
}

static bool freak_llvm_owned_resize(size_t new_bucket_count) {
    if (new_bucket_count > SIZE_MAX / sizeof(*freak_llvm_owned_buckets)) return false;
    freak_llvm_owned_word** resized = (freak_llvm_owned_word**)calloc(
        new_bucket_count, sizeof(*resized));
    if (!resized) return false;
    unsigned new_shift = 64;
    for (size_t left = new_bucket_count; left > 1; left /= 2) new_shift -= 1;
    for (size_t bucket = 0; bucket < freak_llvm_owned_bucket_count; bucket++) {
        freak_llvm_owned_word* current = freak_llvm_owned_buckets[bucket];
        while (current) {
            freak_llvm_owned_word* next = current->next;
            size_t target = freak_llvm_owned_bucket(current->pointer, new_shift);
            current->next = resized[target];
            resized[target] = current;
            current = next;
        }
    }
    free(freak_llvm_owned_buckets);
    freak_llvm_owned_buckets = resized;
    freak_llvm_owned_shift = new_shift;
    freak_llvm_owned_bucket_count = new_bucket_count;
    return true;
}

static bool freak_llvm_owned_ensure_capacity(void) {
    if (freak_llvm_owned_bucket_count == 0) {
        return freak_llvm_owned_resize(64);
    } else if (freak_llvm_owned_count - freak_llvm_tiny_live >= freak_llvm_owned_bucket_count - freak_llvm_owned_bucket_count / 4 - 1) {
        if (freak_llvm_owned_bucket_count > SIZE_MAX / 2) return false;
        return freak_llvm_owned_resize(freak_llvm_owned_bucket_count * 2);
    }
    return true;
}

/**
 * Finds the tracked LLVM-owned word associated with a pointer.
 * @param pointer Pointer to the tracked word data.
 * @param link_out Receives the link pointing to the matching registry entry, or NULL when no entry is found.
 * @return The matching owned-word record, or NULL if the pointer is not tracked.
 */
static freak_llvm_owned_word* freak_llvm_owned_find(
        void* pointer, freak_llvm_owned_word*** link_out) {
    if (link_out) *link_out = NULL;
    freak_llvm_owned_word* tiny = freak_llvm_tiny_lookup(pointer);
    if (tiny) return tiny;
    if (!pointer || freak_llvm_owned_bucket_count == 0) return NULL;
    size_t bucket = freak_llvm_owned_bucket(pointer, freak_llvm_owned_shift);
    freak_llvm_owned_word** link = &freak_llvm_owned_buckets[bucket];
    while (*link) {
        if ((*link)->pointer == pointer) {
            if (link_out) *link_out = link;
            return *link;
        }
        link = &(*link)->next;
    }
    return NULL;
}

/**
 * Updates an owned LLVM word's pointer and reindexes it in the ownership registry.
 *
 * @param owned Owned word entry to update.
 * @param old_link Optional registry link pointing to the entry's previous position.
 * @param pointer New pointer associated with the entry.
 */
static void freak_llvm_owned_repoint(
        freak_llvm_owned_word* owned,
        freak_llvm_owned_word** old_link,
        void* pointer) {
    if (!owned || owned->pointer == pointer) return;
    if (old_link && *old_link == owned) *old_link = owned->next;
    owned->pointer = pointer;
    size_t bucket = freak_llvm_owned_bucket(pointer, freak_llvm_owned_shift);
    owned->next = freak_llvm_owned_buckets[bucket];
    freak_llvm_owned_buckets[bucket] = owned;
}

#ifdef FREAK_RUNTIME_OWNERSHIP_AUDIT
static bool freak_llvm_ownership_audit_registered = false;

/**
 * Verifies that all LLVM-owned word allocations were released at process exit.
 *
 * Terminates the process with status 86 if unreleased allocations remain.
 */
static void freak_llvm_ownership_audit_at_exit(void) {
    if (freak_llvm_owned_count != freak_llvm_static_count) {
        freak_word_foundation_audit_emit();
        fprintf(stderr,
                "FREAK: LLVM ownership audit found %llu unreleased word allocation(s)\n",
                (unsigned long long)(freak_llvm_owned_count - freak_llvm_static_count));
        fflush(stderr);
        _Exit(86);
    }
}
#endif

/* Registers pointer (non-null, length already validated) in one bucket walk.
   Returns its record, the existing record when it is already registered with
   this length, or NULL on a length conflict or when memory runs out. */
static freak_llvm_owned_word* freak_llvm_owned_adopt_record(int64_t pointer, size_t length) {
#ifdef FREAK_RUNTIME_OWNERSHIP_AUDIT
    if (!freak_llvm_ownership_audit_registered) {
        if (atexit(freak_llvm_ownership_audit_at_exit) != 0) {
            fprintf(stderr, "FREAK: could not register LLVM ownership audit\n");
            exit(1);
        }
        freak_llvm_ownership_audit_registered = true;
    }
#endif
#ifdef FREAK_TINY_ARENA_ENABLED
    /* No external heap adoption may register any address in our reserved
       mapping, even in a chunk that has never been allocated. */
    if (freak_llvm_tiny_base &&
            (uintptr_t)pointer - (uintptr_t)freak_llvm_tiny_base < FREAK_TINY_CHUNKS * FREAK_TINY_CHUNK_BYTES) {
        freak_llvm_owned_word* tiny = freak_llvm_tiny_lookup((void*)(uintptr_t)pointer);
        return tiny && tiny->length == length ? tiny : NULL;
    }
#endif
    /* Grow first (at most one entry early) so one hash serves the lookup and
       the insertion. */
    if (!freak_llvm_owned_ensure_capacity()) {
        freak_llvm_owned_word* existing = freak_llvm_owned_find((void*)pointer, NULL);
        return existing && existing->length == length ? existing : NULL;
    }
    size_t bucket = freak_llvm_owned_bucket((void*)pointer, freak_llvm_owned_shift);
    for (freak_llvm_owned_word* existing = freak_llvm_owned_buckets[bucket]; existing; existing = existing->next) {
        if (existing->pointer == (void*)pointer) return existing->length == length ? existing : NULL;
    }
    freak_llvm_owned_word* owned = freak_llvm_owned_record_new();
    if (!owned) return NULL;
    owned->pointer = (void*)pointer;
    owned->length = length;
    owned->capacity = owned->length + 1;
    owned->scalar_length = SIZE_MAX;
    owned->scalar_count = 0;
    owned->refs = 1;
    owned->storage = FREAK_LLVM_WORD_BUFFER;
    owned->next = freak_llvm_owned_buckets[bucket];
    freak_llvm_owned_buckets[bucket] = owned;
    freak_llvm_owned_count += 1;
    return owned;
}

int64_t freak_llvm_word_try_adopt_sized(int64_t pointer, size_t length) {
    if (length > (size_t)INT64_MAX || length == SIZE_MAX || (!pointer && length)) return 0;
    if (!pointer) return pointer;
    return freak_llvm_owned_adopt_record(pointer, length) ? pointer : 0;
}

freak_llvm_owned_word* freak_llvm_word_record_alloc(size_t length, bool* untracked) {
    *untracked = false;
#ifdef FREAK_TINY_ARENA_ENABLED
    if (length < FREAK_LLVM_TINY_WORD_BYTES && freak_llvm_owned_bucket_count != 0) {
        freak_llvm_owned_word* tiny = freak_tiny_allocate(length);
        if (tiny) return tiny;
    }
#endif
#ifndef FREAK_SLAB_ASAN_ACTIVE
    if (length < FREAK_LLVM_WORD_INLINE_BYTES) {
        /* The first word goes through try_adopt_sized below, which also
           registers the ownership audit. */
        if (freak_llvm_owned_bucket_count != 0) {
            if (!freak_llvm_owned_ensure_capacity()) {
                *untracked = true;
                return NULL;
            }
            freak_llvm_owned_word* owned = freak_llvm_inline_spare;
            if (owned) {
                freak_llvm_inline_spare = owned->next;
                freak_llvm_inline_spare_count -= 1;
            } else {
                freak_llvm_inline_word* block = (freak_llvm_inline_word*)malloc(sizeof(*block));
                if (!block) return NULL;
                owned = &block->record;
                owned->pointer = block->bytes;
                owned->capacity = FREAK_LLVM_WORD_INLINE_BYTES;
                owned->storage = FREAK_LLVM_WORD_INLINE;
            }
            owned->length = length;
            owned->scalar_length = SIZE_MAX;
            owned->refs = 1;
            size_t bucket = freak_llvm_owned_bucket(owned->pointer, freak_llvm_owned_shift);
            owned->next = freak_llvm_owned_buckets[bucket];
            freak_llvm_owned_buckets[bucket] = owned;
            freak_llvm_owned_count += 1;
            return owned;
        }
    }
#endif
    if (length >= SIZE_MAX - 1) return NULL;
    char* buffer = (char*)malloc(length + 1);
    if (!buffer) return NULL;
    if (!freak_llvm_word_try_adopt_sized((int64_t)(uintptr_t)buffer, length)) {
        free(buffer);
        *untracked = true;
        return NULL;
    }
    return freak_llvm_owned_find(buffer, NULL);
}

freak_llvm_owned_word* freak_llvm_word_record_static(const char* data, size_t length, size_t scalar_count) {
    freak_llvm_owned_word* owned = freak_llvm_owned_find((void*)(uintptr_t)data, NULL);
    if (owned) return owned;
    if (!freak_llvm_word_try_adopt_sized((int64_t)(uintptr_t)data, length)) return NULL;
    owned = freak_llvm_owned_find((void*)(uintptr_t)data, NULL);
    owned->storage = FREAK_LLVM_WORD_STATIC;
    owned->scalar_length = length;
    owned->scalar_count = scalar_count;
    freak_llvm_static_count += 1;
    return owned;
}

freak_llvm_owned_word* freak_llvm_word_record_ascii(unsigned char byte) {
    return freak_llvm_word_record_static(freak_word_byte_literal(byte), 1, 1);
}

bool freak_llvm_word_record_append(freak_llvm_owned_word* owned, const char* bytes, size_t length) {
    size_t required = freak_word_concat_required(owned->length, length, "LLVM word append");
    if (required > owned->capacity) {
        size_t capacity = freak_word_append_capacity(required);
        freak_llvm_owned_word** link = NULL;
        (void)freak_llvm_owned_find(owned->pointer, &link);
        char* grown;
        if (freak_word_buf_is_slab(owned->pointer)) {
            grown = (char*)malloc(capacity);
            if (!grown) return false;
            memcpy(grown, owned->pointer, owned->length);
            freak_word_buf_free_raw(owned->pointer);
        } else {
            grown = (char*)realloc(owned->pointer, capacity);
            if (!grown) return false;
        }
        freak_llvm_owned_repoint(owned, link, grown);
        owned->capacity = capacity;
    }
    char* data = (char*)owned->pointer;
    if (length) memcpy(data + owned->length, bytes, length);
    owned->length = required - 1;
    data[owned->length] = '\0';
    return true;
}

int64_t freak_llvm_word_adopt_sized(int64_t pointer, size_t length) {
    if (length > (size_t)INT64_MAX || length == SIZE_MAX || (!pointer && length)) {
        fprintf(stderr, "FREAK: invalid owned word length\n");
        exit(1);
    }
    if (!pointer) return pointer;
    int64_t adopted = freak_llvm_word_try_adopt_sized(pointer, length);
    if (!adopted && freak_llvm_owned_find((void*)pointer, NULL)) {
        fprintf(stderr, "FREAK: conflicting owned word length\n");
        exit(1);
    }
    if (!adopted) {
        fprintf(stderr, "FREAK: out of memory tracking an owned word\n");
        exit(1);
    }
    return adopted;
}

int64_t freak_llvm_word_owned_size(int64_t pointer, size_t* length) {
    if (!pointer || !length) return 0;
    freak_llvm_owned_word* owned = freak_llvm_owned_find((void*)(uintptr_t)pointer, NULL);
    if (!owned) return 0;
    *length = owned->length;
    return 1;
}

int64_t freak_llvm_word_share(int64_t pointer) {
    if (!pointer) return 0;
    freak_llvm_owned_word* owned = freak_llvm_owned_find((void*)(uintptr_t)pointer, NULL);
    if (owned && owned->storage == FREAK_LLVM_WORD_STATIC) return pointer;
    if (!owned || owned->refs == SIZE_MAX) return 0;
    owned->refs += 1;
    return pointer;
}

int64_t freak_llvm_word_scalar_cache_get(int64_t pointer, size_t* count) {
    if (!pointer || !count) return 0;
    freak_llvm_owned_word* owned = freak_llvm_owned_find((void*)(uintptr_t)pointer, NULL);
    if (!owned || owned->scalar_length != owned->length) return 0;
    *count = owned->scalar_count;
    return 1;
}

void freak_llvm_word_scalar_cache_set(int64_t pointer, size_t count) {
    if (!pointer) return;
    freak_llvm_owned_word* owned = freak_llvm_owned_find((void*)(uintptr_t)pointer, NULL);
    if (!owned) return;
    owned->scalar_length = owned->length;
    owned->scalar_count = count;
}

size_t freak_llvm_word_size(int64_t pointer) {
    if (!pointer) return 0;
    freak_llvm_owned_word* owned = freak_llvm_owned_find((void*)pointer, NULL);
    if (owned) return owned->length;
    /* char_at returns a borrowed static byte word, including byte zero. */
    if ((const char*)pointer == freak_word_byte_literal(0)) return 1;
    return strlen((const char*)pointer);
}

freak_word freak_llvm_word_view(int64_t pointer) {
    size_t length = freak_llvm_word_size(pointer);
    freak_word value = {pointer ? (const char*)pointer : "", length, length, false, false};
    return value;
}

/**
 * Registers a null-terminated string pointer as an owned LLVM word.
 *
 * @param pointer Pointer to the string to register.
 * @return The registered pointer, or zero when `pointer` is zero.
 */
int64_t freak_llvm_word_adopt(int64_t pointer) {
    return freak_llvm_word_adopt_sized(pointer, freak_llvm_word_size(pointer));
}

int64_t freak_llvm_word_take(freak_word value) {
    if (value.borrowed) value = freak_word_clone(value);
    if (!value.heap) return (int64_t)(uintptr_t)value.data;
    /* Transfer bookkeeping, not bytes: there remains exactly one owner. */
    if (!freak_word_buf_is_slab(value.data)) freak_c_append_untrack((void*)value.data);
    freak_c_ownership_audit_release();
    return freak_llvm_word_adopt_sized((int64_t)(uintptr_t)value.data, value.length);
}

int64_t freak_llvm_word_clone(int64_t source) {
    const char* text = (const char*)source;
    if (!text) return 0;
    size_t length = freak_llvm_word_size(source);
    char* clone = (char*)malloc(length + 1);
    if (!clone) {
        fprintf(stderr, "FREAK: out of memory cloning a word\n");
        exit(1);
    }
    memcpy(clone, text, length + 1);
    return freak_llvm_word_adopt_sized((int64_t)clone, length);
}

/* Hand a word to a callee that takes ownership of its parameter. A tracked
   allocation is shared (one more reference, no byte copy); every in-place
   writer copies first when an allocation is shared. Untracked pointers keep
   the historical deep copy. */
int64_t freak_llvm_word_share_or_clone(int64_t source) {
    if (!source) return 0;
    int64_t shared = freak_llvm_word_share(source);
    if (shared) return shared;
    return freak_llvm_word_clone(source);
}

/**
 * Releases an adopted LLVM word when it is replaced by a different word.
 * Literal, static, foreign, and already-unregistered pointers are ignored.
 * @param previous Pointer to the word being replaced.
 * @param replacement Pointer to the replacement word.
 */
void freak_llvm_word_release_replaced(int64_t previous, int64_t replacement) {
    if (!previous || previous == replacement) return;
    /* Literal/static/foreign pointers are deliberately absent from this
       registry and therefore ignored. Only adopted allocations are freed. */
    (void)freak_llvm_word_release_owned(previous);
}

bool freak_llvm_word_release_owned(int64_t previous) {
#ifdef FREAK_TINY_ARENA_ENABLED
    freak_llvm_owned_word* tiny = freak_llvm_tiny_lookup((void*)(uintptr_t)previous);
    if (tiny) {
        if (tiny->refs > 1) tiny->refs--;
        else freak_tiny_release(tiny);
        return true;
    }
#endif
    if (freak_llvm_owned_bucket_count == 0) return false;
    size_t bucket = freak_llvm_owned_bucket((void*)previous, freak_llvm_owned_shift);
    freak_llvm_owned_word** link = &freak_llvm_owned_buckets[bucket];
    while (*link) {
        freak_llvm_owned_word* owned = *link;
        if (owned->pointer == (void*)previous) {
            if (owned->storage == FREAK_LLVM_WORD_STATIC) return true;
            if (owned->refs > 1) {
                owned->refs -= 1;
                return true;
            }
            *link = owned->next;
            freak_llvm_owned_destroy(owned);
            freak_llvm_owned_count -= 1;
            return true;
        }
        link = &owned->next;
    }
    return false;
}

/* Assignment drops the slot's previous owner. When the new value is the same
   shared allocation (for example `s = keep(s)`), the slot and the incoming
   value are two references to one buffer, so give up one of them. A single
   reference means the value was handed through and nothing is dropped. */
void freak_llvm_word_release_assigned(int64_t previous, int64_t replacement) {
    if (previous && previous == replacement) {
        freak_llvm_owned_word* owned = freak_llvm_owned_find((void*)(uintptr_t)previous, NULL);
        if (owned && owned->refs > 1) owned->refs -= 1;
        return;
    }
    freak_llvm_word_release_replaced(previous, replacement);
}

/**
 * Appends an LLVM-owned string to a previous string.
 * @param previous String to extend, or zero for an empty string.
 * @param suffix String to append, or zero for an empty string.
 * @param release_suffix Whether to release the suffix after appending.
 * @return Pointer to the resulting null-terminated string.
 */
int64_t freak_llvm_word_append_owned(int64_t previous, int64_t suffix, int64_t release_suffix) {
    const char* previous_text = previous ? (const char*)previous : "";
    const char* suffix_text = suffix ? (const char*)suffix : "";
    freak_llvm_owned_word** old_link = NULL;
    freak_llvm_owned_word* owned = freak_llvm_owned_find((void*)previous, &old_link);
    size_t old_length = owned ? owned->length : freak_llvm_word_size(previous);
    size_t suffix_length = freak_llvm_word_size(suffix);
    size_t required = freak_word_concat_required(
        old_length, suffix_length, "LLVM word append");
    size_t total = required - 1;
    bool same_input = previous && previous == suffix;
    bool suffix_in_buffer = false;
    size_t suffix_offset = 0;
    if (previous && suffix) {
        uintptr_t start = (uintptr_t)previous;
        uintptr_t source = (uintptr_t)suffix;
        if (source >= start && source - start <= old_length) {
            suffix_in_buffer = true;
            suffix_offset = (size_t)(source - start);
        }
    }
    freak_concat_audit_append(suffix_length);
    /* `s += keep(s)`: the owned suffix is a second reference to the same
       shared buffer, so both references must be given up below. */
    bool shared_same_input = same_input && release_suffix && owned && owned->refs > 1;
    /* A shared allocation is immutable: append into a fresh copy and give up
       this owner's share of the old one. */
    if (owned && owned->refs > 1) {
        owned->refs -= 1;
        owned = NULL;
    }
    /* V4 words with inline or constant bytes have no buffer to grow: append
       into a fresh one, and give up an inline word's only owner afterwards. */
    int64_t replaced_inline = 0;
    if (owned && owned->storage != FREAK_LLVM_WORD_BUFFER) {
        if (owned->storage == FREAK_LLVM_WORD_INLINE) replaced_inline = previous;
        owned = NULL;
    }

    if (!owned) {
        size_t capacity = freak_word_append_capacity(required);
        char* buffer = (char*)malloc(capacity);
        if (!buffer) { fprintf(stderr, "FREAK: out of memory\n"); exit(1); }
        if (old_length > 0) memcpy(buffer, previous_text, old_length);
        if (suffix_length > 0) memcpy(buffer + old_length, suffix_text, suffix_length);
        buffer[total] = '\0';
        freak_concat_audit_growth(old_length, true);
        int64_t result = freak_llvm_word_adopt_sized((int64_t)buffer, total);
        freak_llvm_owned_word* result_owned = freak_llvm_owned_find(buffer, NULL);
        if (result_owned) result_owned->capacity = capacity;
        if (release_suffix && (!same_input || shared_same_input)) {
            freak_llvm_word_release_replaced(suffix, 0);
        }
        freak_llvm_word_release_replaced(replaced_inline, 0);
        return result;
    }

    char* buffer = (char*)owned->pointer;
    if (required > owned->capacity) {
        size_t capacity = freak_word_append_capacity(required);
        char* grown;
#ifdef FREAK_WORD_CONCAT_FORCE_MOVE
        grown = (char*)malloc(capacity);
        if (grown && old_length > 0) memcpy(grown, buffer, old_length);
        if (grown) freak_word_buf_free_raw(buffer);
#else
        if (freak_word_buf_is_slab(buffer)) {
            grown = (char*)malloc(capacity);
            if (grown && old_length > 0) memcpy(grown, buffer, old_length);
            if (grown) freak_word_buf_free_raw(buffer);
        } else {
            grown = (char*)realloc(buffer, capacity);
        }
#endif
        if (!grown) { fprintf(stderr, "FREAK: out of memory\n"); exit(1); }
        buffer = grown;
        freak_llvm_owned_repoint(owned, old_link, buffer);
        owned->capacity = capacity;
        if (suffix_in_buffer) suffix_text = buffer + suffix_offset;
        freak_concat_audit_growth(old_length, true);
    }

    if (suffix_length > 0) memmove(buffer + old_length, suffix_text, suffix_length);
    buffer[total] = '\0';
    owned->length = total;
    if (release_suffix && !same_input) {
        freak_llvm_word_release_replaced(suffix, 0);
    }
    return (int64_t)buffer;
}

/**
 * Creates an owned LLVM word containing the decimal representation of an integer.
 *
 * @param n Integer to convert.
 * @return Owned word containing the decimal representation of `n`.
 */
int64_t freak_llvm_word_from_int(int64_t n) {
    /* Compute the exact length once, then use the existing LLVM inline
       registry allocation. The signed magnitude handles INT64_MIN. */
    char digits[24];
    size_t count = 0;
    uint64_t magnitude = n < 0 ? (uint64_t)0 - (uint64_t)n : (uint64_t)n;
    do {
        digits[count++] = (char)('0' + (int)(magnitude % 10));
        magnitude /= 10;
    } while (magnitude != 0);
    size_t len = count + (n < 0);
    bool untracked;
    freak_llvm_owned_word* owned = freak_llvm_word_record_alloc(len, &untracked);
    if (!owned) {
        fprintf(stderr, "%s\n", untracked ? "FREAK: out of memory tracking an owned word" : "FREAK: out of memory");
        exit(1);
    }
    char* buf = (char*)owned->pointer;
    size_t at = 0;
    if (n < 0) buf[at++] = '-';
    while (count > 0) buf[at++] = digits[--count];
    buf[len] = '\0';
    return (int64_t)(uintptr_t)buf;
}

int64_t freak_llvm_word_from_bool(int64_t b) {
    return (int64_t)(b ? "true" : "false");
}

/**
 * Concatenates two LLVM string values into a newly owned string.
 *
 * @param a First string value; null is treated as an empty string.
 * @param b Second string value; null is treated as an empty string.
 * @return Newly owned concatenation of the two strings.
 */
int64_t freak_llvm_word_concat(int64_t a, int64_t b) {
    const char* sa = (const char*)a;
    const char* sb = (const char*)b;
    if (!sa) sa = "";
    if (!sb) sb = "";
    size_t a_len = freak_llvm_word_size(a);
    size_t b_len = freak_llvm_word_size(b);
    size_t len = freak_word_concat_required(
        a_len, b_len, "LLVM word concatenation");
    freak_concat_audit_concat(a_len + b_len);
    char* buf = (char*)malloc(len);
    if (!buf) { fprintf(stderr, "FREAK: out of memory\n"); exit(1); }
    memcpy(buf, sa, a_len);
    memcpy(buf + a_len, sb, b_len);
    buf[a_len + b_len] = '\0';
    return freak_llvm_word_adopt_sized((int64_t)buf, a_len + b_len);
}

/* Concatenation whose result is appended to next (the first link of an
   a + b + c chain): the buffer gets headroom for the extra bytes the later
   links are expected to add, so they grow it in place. */
int64_t freak_llvm_word_concat_growable(int64_t a, int64_t b, int64_t extra) {
    const char* sa = (const char*)a;
    const char* sb = (const char*)b;
    if (!sa) sa = "";
    if (!sb) sb = "";
    size_t a_len = freak_llvm_word_size(a);
    size_t b_len = freak_llvm_word_size(b);
    size_t required = freak_word_concat_required(
        a_len, b_len, "LLVM word concatenation");
    freak_concat_audit_concat(a_len + b_len);
    size_t headroom = extra > 0 && extra <= 4096 ? (size_t)extra : 0;
    size_t capacity = freak_word_append_capacity(
        required <= SIZE_MAX - headroom ? required + headroom : required);
    char* buf = (char*)malloc(capacity);
    if (!buf) { fprintf(stderr, "FREAK: out of memory\n"); exit(1); }
    memcpy(buf, sa, a_len);
    memcpy(buf + a_len, sb, b_len);
    buf[a_len + b_len] = '\0';
    int64_t result = freak_llvm_word_adopt_sized((int64_t)buf, a_len + b_len);
    freak_llvm_owned_word* owned = freak_llvm_owned_find(buf, NULL);
    if (owned) owned->capacity = capacity;
    return result;
}

int64_t freak_llvm_word_repeated(int64_t pattern, int64_t count) {
    const char* text = pattern ? (const char*)pattern : "";
    size_t length = 0;
    char* buffer = freak_word_repeat_bytes(text, freak_llvm_word_size(pattern), count, &length);
    if (!buffer) return (int64_t)"";
    return freak_llvm_word_adopt_sized((int64_t)buffer, length);
}

static inline int64_t freak_llvm_word_eq_inline(int64_t a, int64_t b) {
    if (a == b) return 1;
    /* Different first bytes decide it without two registry lookups. A null
       word reads as "", whose first byte is the terminator. Most compares
       that share a first byte are equal, so the lengths decide the rest. */
    unsigned char fa = a ? *(const unsigned char*)a : 0;
    unsigned char fb = b ? *(const unsigned char*)b : 0;
    if (fa != fb) return 0;
    return freak_word_eq(freak_llvm_word_view(a), freak_llvm_word_view(b)) ? 1 : 0;
}

int64_t freak_llvm_word_eq(int64_t a, int64_t b) {
    return freak_llvm_word_eq_inline(a, b);
}

int64_t freak_llvm_word_neq(int64_t a, int64_t b) {
    return 1 - freak_llvm_word_eq_inline(a, b);
}

int64_t freak_llvm_word_length(int64_t a) {
    const char* sa = (const char*)a;
    if (!sa) return 0;
    return (int64_t)freak_llvm_word_size(a);
}

int64_t freak_llvm_word_byte_length(int64_t a) {
    if (!a) return 0;
    return (int64_t)freak_llvm_word_size(a);
}

int64_t freak_llvm_word_checksum(int64_t a) {
    const char* sa = (const char*)a;
    if (!sa) sa = "";
    return freak_stable_checksum_bytes((const unsigned char*)sa, freak_llvm_word_size(a));
}

int64_t freak_llvm_word_snapshot_escape(int64_t a) {
    return freak_llvm_word_take(freak_word_snapshot_escape(freak_llvm_word_view(a)));
}

int64_t freak_llvm_word_snapshot_unescape(int64_t a) {
    return freak_llvm_word_take(freak_word_snapshot_unescape(freak_llvm_word_view(a)));
}

int64_t freak_llvm_word_snapshot_line_count(int64_t a) {
    return freak_word_snapshot_line_count(freak_llvm_word_view(a));
}

int64_t freak_llvm_word_snapshot_line(int64_t a, int64_t wanted) {
    return freak_llvm_word_take(freak_word_snapshot_line(freak_llvm_word_view(a), wanted));
}

int64_t freak_llvm_word_snapshot_field_count(int64_t a) {
    return freak_word_snapshot_field_count(freak_llvm_word_view(a));
}

int64_t freak_llvm_word_snapshot_field_raw(int64_t a, int64_t wanted) {
    return freak_llvm_word_take(freak_word_snapshot_field_raw(freak_llvm_word_view(a), wanted));
}

int64_t freak_llvm_word_byte_at(int64_t a, int64_t idx) {
    if (!a) return -1;
    return freak_word_byte_at(freak_llvm_word_view(a), idx);
}

int64_t freak_llvm_word_code(int64_t a) {
    if (!a) return -1;
    return freak_word_code(freak_llvm_word_view(a));
}

int64_t freak_llvm_num_to_fixed(int64_t bits, int64_t digits) {
    double n;
    memcpy(&n, &bits, sizeof n);
    return freak_llvm_word_take(freak_num_to_fixed(n, digits));
}

int64_t freak_llvm_word_char_at(int64_t a, int64_t idx) {
    freak_word value = freak_word_char_at(freak_llvm_word_view(a), idx);
    return (int64_t)value.data;
}

int64_t freak_llvm_word_index_checked(int64_t word, int64_t index) {
    return freak_llvm_word_take(freak_word_index_checked(freak_llvm_word_view(word), index));
}

int64_t freak_llvm_process_executable_path(void) {
    return freak_llvm_word_take(freak_process_executable_path());
}

int64_t freak_llvm_word_substring(int64_t a, int64_t start, int64_t len) {
    return freak_llvm_word_take(freak_word_substring(freak_llvm_word_view(a), start, len));
}

int64_t freak_llvm_word_contains(int64_t a, int64_t b) {
    return freak_word_contains(freak_llvm_word_view(a), freak_llvm_word_view(b)) ? 1 : 0;
}

int64_t freak_llvm_word_starts_with(int64_t a, int64_t b) {
    return freak_word_starts_with(freak_llvm_word_view(a), freak_llvm_word_view(b)) ? 1 : 0;
}

int64_t freak_llvm_word_ends_with(int64_t a, int64_t b) {
    return freak_word_ends_with(freak_llvm_word_view(a), freak_llvm_word_view(b)) ? 1 : 0;
}

int64_t freak_llvm_word_to_upper(int64_t a) {
    return freak_llvm_word_take(freak_word_to_upper(freak_llvm_word_view(a)));
}

int64_t freak_llvm_word_to_lower(int64_t a) {
    return freak_llvm_word_take(freak_word_to_lower(freak_llvm_word_view(a)));
}

int64_t freak_llvm_word_trim(int64_t a) {
    return freak_llvm_word_take(freak_word_trim(freak_llvm_word_view(a)));
}

int64_t freak_llvm_word_replace(int64_t a, int64_t b, int64_t c) {
    if (freak_llvm_word_size(b) == 0) return freak_llvm_word_clone(a);
    return freak_llvm_word_take(freak_word_replace(
        freak_llvm_word_view(a), freak_llvm_word_view(b), freak_llvm_word_view(c)));
}

int64_t freak_llvm_word_to_int(int64_t a) {
    const char* sa = (const char*)a;
    if (!sa) return 0;
    return (int64_t)atoll(sa);
}

void freak_llvm_say(int64_t msg) {
    const char* s = (const char*)msg;
    if (!s) return;
#ifdef _WIN32
    freak_write_stream_utf8(stdout, GetStdHandle(STD_OUTPUT_HANDLE), s, freak_llvm_word_size(msg), true);
#else
    freak_write_stream_utf8(stdout, s, freak_llvm_word_size(msg), true);
#endif
}

void freak_llvm_print_str(int64_t msg) {
    const char* s = (const char*)msg;
    if (!s) return;
#ifdef _WIN32
    freak_write_stream_utf8(stdout, GetStdHandle(STD_OUTPUT_HANDLE), s, freak_llvm_word_size(msg), false);
#else
    freak_write_stream_utf8(stdout, s, freak_llvm_word_size(msg), false);
#endif
}

void freak_llvm_print_int(int64_t n) {
    char buf[32];
    int len = snprintf(buf, sizeof(buf), "%lld", (long long)n);
    if (len < 0) {
        return;
    }
#ifdef _WIN32
    freak_write_stream_utf8(stdout, GetStdHandle(STD_OUTPUT_HANDLE), buf, (size_t)len, false);
#else
    freak_write_stream_utf8(stdout, buf, (size_t)len, false);
#endif
}

void freak_llvm_print_newline(void) {
#ifdef _WIN32
    freak_write_stream_utf8(stdout, GetStdHandle(STD_OUTPUT_HANDLE), "", 0, true);
#else
    freak_write_stream_utf8(stdout, "", 0, true);
#endif
}

int64_t freak_llvm_ask(int64_t prompt) {
    return freak_llvm_word_take(freak_ask(freak_llvm_word_view(prompt)));
}

int64_t freak_process_args_count(void) {
#ifdef _WIN32
    freak_args_windows_prepare();
#endif
    return (int64_t)freak_argc;
}

freak_word freak_process_arg(int64_t index) {
#ifdef _WIN32
    freak_args_windows_prepare();
#endif
    if (index < 0 || index >= freak_argc) {
        return freak_word_lit("");
    }
    return freak_word_lit(freak_argv[index]);
}

int64_t freak_llvm_process_args_count(void) {
#ifdef _WIN32
    freak_args_windows_prepare();
#endif
    return (int64_t)freak_argc;
}

int64_t freak_llvm_process_arg(int64_t index) {
#ifdef _WIN32
    freak_args_windows_prepare();
#endif
    if (index < 0 || index >= freak_argc) {
        return freak_llvm_word_adopt((int64_t)_strdup(""));
    }
    return freak_llvm_word_adopt((int64_t)_strdup(freak_argv[index]));
}

void freak_llvm_process_exit(int64_t code) {
    exit((int)code);
}

/* ------------------------------------------------------------------ */
/*  Opaque word builders                                              */
/* ------------------------------------------------------------------ */

typedef struct {
    char* data;
    size_t length;
    size_t capacity;
    int64_t next_free;
    uint32_t generation;
    bool in_use;
} freak_word_builder_record;

static freak_word_builder_record* freak_word_builders = NULL;
static int64_t freak_word_builder_count = 0;
static int64_t freak_word_builder_table_capacity = 0;
static int64_t freak_word_builder_free_head = -1;
static size_t freak_word_builder_live_count = 0;

/* FREAK_HANDLE_DOMAIN_MASK, FREAK_HANDLE_GENERATION_MAX, and
   FREAK_ARRAY_HANDLE_DOMAIN are centralized in freak_runtime.h. */
#define FREAK_WORD_BUILDER_HANDLE_DOMAIN UINT64_C(0x2000000000000000)
#define FREAK_WORD_BUILDER_GENERATION_MAX FREAK_HANDLE_GENERATION_MAX

#if defined(FREAK_C_RUNTIME_OWNERSHIP_AUDIT) || defined(FREAK_RUNTIME_OWNERSHIP_AUDIT)
static bool freak_word_builder_ownership_audit_registered = false;

static void freak_word_builder_ownership_audit_at_exit(void) {
    if (freak_word_builder_live_count != 0) {
        freak_word_foundation_audit_emit();
        fprintf(stderr,
                "FREAK: word builder ownership audit found %llu live builder(s)\n",
                (unsigned long long)freak_word_builder_live_count);
        fflush(stderr);
        _Exit(89);
    }
}

static void freak_word_builder_ownership_audit_ensure_registered(void) {
    if (freak_word_builder_ownership_audit_registered) return;
    if (atexit(freak_word_builder_ownership_audit_at_exit) != 0) {
        fprintf(stderr, "FREAK: could not register word builder ownership audit\n");
        exit(1);
    }
    freak_word_builder_ownership_audit_registered = true;
}
#else
static void freak_word_builder_ownership_audit_ensure_registered(void) {}
#endif

static void freak_word_builder_fail(const char* message) {
    fprintf(stderr, "FREAK: %s\n", message);
    exit(1);
}

static int64_t freak_word_builder_make_handle(int64_t slot, uint32_t generation) {
    return (int64_t)(
        FREAK_WORD_BUILDER_HANDLE_DOMAIN |
        ((uint64_t)generation << 32) |
        (uint64_t)(uint32_t)slot);
}

static int64_t freak_word_builder_slot_for_handle(int64_t handle) {
    if (handle < 0) return -1;
    uint64_t raw = (uint64_t)handle;
    if ((raw & FREAK_HANDLE_DOMAIN_MASK) != FREAK_WORD_BUILDER_HANDLE_DOMAIN) {
        return -1;
    }
    int64_t slot = (int64_t)(uint32_t)(raw & UINT64_C(0xffffffff));
    uint32_t generation = (uint32_t)(raw >> 32) & FREAK_HANDLE_GENERATION_MAX;
    if (slot < 0 || slot >= freak_word_builder_count) return -1;
    freak_word_builder_record* builder = &freak_word_builders[slot];
    if (!builder->in_use || builder->generation != generation) return -1;
    return slot;
}

static freak_word_builder_record* freak_word_builder_require(
        int64_t handle, const char* operation) {
    int64_t slot = freak_word_builder_slot_for_handle(handle);
    if (slot < 0) {
        fprintf(stderr,
                "FREAK: invalid or stale word builder handle in %s\n",
                operation);
        exit(1);
    }
    return &freak_word_builders[slot];
}

static void freak_word_builder_reserve_handle(void) {
    if (freak_word_builder_count < freak_word_builder_table_capacity) return;
    int64_t old_capacity = freak_word_builder_table_capacity;
    if (old_capacity > INT64_MAX / 2) {
        freak_word_builder_fail("word builder handle table is too large");
    }
    int64_t new_capacity = old_capacity == 0 ? 64 : old_capacity * 2;
    if (new_capacity <= old_capacity ||
            (uint64_t)new_capacity > SIZE_MAX / sizeof(freak_word_builder_record)) {
        freak_word_builder_fail("word builder handle table is too large");
    }
    freak_word_builder_record* grown = (freak_word_builder_record*)realloc(
        freak_word_builders,
        (size_t)new_capacity * sizeof(freak_word_builder_record));
    if (!grown) {
        freak_word_builder_fail("out of memory growing word builder handle table");
    }
    memset(
        grown + old_capacity,
        0,
        (size_t)(new_capacity - old_capacity) * sizeof(freak_word_builder_record));
    freak_word_builders = grown;
    freak_word_builder_table_capacity = new_capacity;
}

static size_t freak_word_builder_checked_capacity(int64_t min_capacity) {
    if (min_capacity < 0) {
        freak_word_builder_fail("word builder capacity must be non-negative");
    }
    uint64_t requested = (uint64_t)min_capacity;
    if (requested > (uint64_t)(SIZE_MAX - 1)) {
        freak_word_builder_fail("word builder capacity overflow");
    }
    return (size_t)requested;
}

static void freak_word_builder_reserve_exact(
        freak_word_builder_record* builder, size_t min_capacity, bool growth) {
    if (min_capacity <= builder->capacity) return;
    char* grown = (char*)realloc(builder->data, min_capacity + 1);
    if (!grown) {
        freak_word_builder_fail("out of memory growing word builder");
    }
    if (!builder->data) grown[0] = '\0';
    freak_word_foundation_audit_builder_allocation(builder->length, growth);
    builder->data = grown;
    builder->capacity = min_capacity;
}

static size_t freak_word_builder_growth_capacity(
        size_t current_capacity, size_t required) {
    size_t capacity = current_capacity == 0 ? 16 : current_capacity;
    size_t size_limit = SIZE_MAX - 1;
    if (size_limit > (size_t)INT64_MAX) size_limit = (size_t)INT64_MAX;
    while (capacity < required) {
        if (capacity > size_limit / 2) return required;
        capacity *= 2;
    }
    return capacity;
}

static void freak_word_builder_ensure_append_capacity(
        freak_word_builder_record* builder, size_t appended) {
    size_t size_limit = SIZE_MAX - 1;
    if (size_limit > (size_t)INT64_MAX) size_limit = (size_t)INT64_MAX;
    if (builder->length > size_limit || appended > size_limit - builder->length) {
        freak_word_builder_fail("word builder size overflow");
    }
    size_t required = builder->length + appended;
    if (required <= builder->capacity) return;
    size_t capacity = freak_word_builder_growth_capacity(builder->capacity, required);
    freak_word_builder_reserve_exact(builder, capacity, true);
}

static int64_t freak_word_builder_create(int64_t min_capacity) {
    size_t capacity = freak_word_builder_checked_capacity(min_capacity);
    int64_t slot = freak_word_builder_free_head;
    if (slot >= 0) {
        freak_word_builder_free_head = freak_word_builders[slot].next_free;
        freak_word_builders[slot].generation += 1;
    } else {
        freak_word_builder_reserve_handle();
        slot = freak_word_builder_count++;
        if ((uint64_t)slot > UINT32_MAX) {
            freak_word_builder_fail("word builder handle table exhausted");
        }
        freak_word_builders[slot].generation = 1;
    }
    freak_word_builder_record* builder = &freak_word_builders[slot];
    builder->data = NULL;
    builder->length = 0;
    builder->capacity = 0;
    builder->next_free = -1;
    builder->in_use = true;
    freak_word_foundation_audit_builder_create();
    freak_word_builder_ownership_audit_ensure_registered();
    if (capacity > 0) freak_word_builder_reserve_exact(builder, capacity, false);
    freak_word_builder_live_count += 1;
    return freak_word_builder_make_handle(slot, builder->generation);
}

static void freak_word_builder_append_bytes(
        int64_t handle, const char* data, size_t length, const char* operation) {
    freak_word_builder_record* builder = freak_word_builder_require(handle, operation);
    if (length > 0 && !data) {
        freak_word_builder_fail("word builder append received invalid word data");
    }
    freak_word_builder_ensure_append_capacity(builder, length);
    if (length > 0) memcpy(builder->data + builder->length, data, length);
    builder->length += length;
    if (builder->data) builder->data[builder->length] = '\0';
    freak_word_foundation_audit_builder_append(length);
}

static void freak_word_builder_consume(int64_t slot) {
    freak_word_builder_record* builder = &freak_word_builders[slot];
    builder->data = NULL;
    builder->length = 0;
    builder->capacity = 0;
    builder->in_use = false;
    freak_word_builder_live_count -= 1;
    if (builder->generation >= FREAK_WORD_BUILDER_GENERATION_MAX) {
        builder->next_free = -1;
        return;
    }
    builder->next_free = freak_word_builder_free_head;
    freak_word_builder_free_head = slot;
}

static char* freak_word_builder_take(
        int64_t handle, size_t* length_out, const char* operation) {
    int64_t slot = freak_word_builder_slot_for_handle(handle);
    if (slot < 0) {
        fprintf(stderr,
                "FREAK: invalid or stale word builder handle in %s\n",
                operation);
        exit(1);
    }
    freak_word_builder_record* builder = &freak_word_builders[slot];
    char* data = builder->data;
    *length_out = builder->length;
    freak_word_builder_consume(slot);
    freak_word_foundation_audit_builder_finish();
    return data;
}

int64_t freak_word_builder_new(void) {
    return freak_word_builder_create(0);
}

int64_t freak_word_builder_with_capacity(int64_t min_capacity) {
    return freak_word_builder_create(min_capacity);
}

void freak_word_builder_reserve(int64_t handle, int64_t min_capacity) {
    freak_word_builder_record* builder = freak_word_builder_require(handle, "reserve");
    size_t capacity = freak_word_builder_checked_capacity(min_capacity);
    freak_word_builder_reserve_exact(builder, capacity, true);
}

int64_t freak_word_builder_capacity(int64_t handle) {
    freak_word_builder_record* builder = freak_word_builder_require(handle, "capacity");
    return (int64_t)builder->capacity;
}

int64_t freak_word_builder_length(int64_t handle) {
    freak_word_builder_record* builder = freak_word_builder_require(handle, "length");
    return (int64_t)builder->length;
}

void freak_word_builder_clear(int64_t handle) {
    freak_word_builder_record* builder = freak_word_builder_require(handle, "clear");
    builder->length = 0;
    if (builder->data) builder->data[0] = '\0';
}

void freak_word_builder_append(int64_t handle, freak_word value) {
    freak_word_builder_append_bytes(handle, value.data, value.length, "append");
}

void freak_word_builder_append_char(int64_t handle, int64_t scalar) {
    unsigned char encoded[4];
    size_t length = 0;
    if (scalar <= 0 || scalar > INT64_C(0x10ffff) ||
            (scalar >= INT64_C(0xd800) && scalar <= INT64_C(0xdfff))) {
        freak_word_builder_fail("word builder append_char requires a non-NUL Unicode scalar");
    }
    if (scalar <= INT64_C(0x7f)) {
        encoded[0] = (unsigned char)scalar;
        length = 1;
    } else if (scalar <= INT64_C(0x7ff)) {
        encoded[0] = (unsigned char)(UINT64_C(0xc0) | ((uint64_t)scalar >> 6));
        encoded[1] = (unsigned char)(UINT64_C(0x80) | ((uint64_t)scalar & UINT64_C(0x3f)));
        length = 2;
    } else if (scalar <= INT64_C(0xffff)) {
        encoded[0] = (unsigned char)(UINT64_C(0xe0) | ((uint64_t)scalar >> 12));
        encoded[1] = (unsigned char)(UINT64_C(0x80) | (((uint64_t)scalar >> 6) & UINT64_C(0x3f)));
        encoded[2] = (unsigned char)(UINT64_C(0x80) | ((uint64_t)scalar & UINT64_C(0x3f)));
        length = 3;
    } else {
        encoded[0] = (unsigned char)(UINT64_C(0xf0) | ((uint64_t)scalar >> 18));
        encoded[1] = (unsigned char)(UINT64_C(0x80) | (((uint64_t)scalar >> 12) & UINT64_C(0x3f)));
        encoded[2] = (unsigned char)(UINT64_C(0x80) | (((uint64_t)scalar >> 6) & UINT64_C(0x3f)));
        encoded[3] = (unsigned char)(UINT64_C(0x80) | ((uint64_t)scalar & UINT64_C(0x3f)));
        length = 4;
    }
    freak_word_builder_append_bytes(
        handle, (const char*)encoded, length, "append_char");
}

void freak_word_builder_append_int(int64_t handle, int64_t value) {
    char formatted[32];
    int length = snprintf(formatted, sizeof(formatted), "%lld", (long long)value);
    if (length < 0 || (size_t)length >= sizeof(formatted)) {
        freak_word_builder_fail("could not format integer for word builder");
    }
    freak_word_builder_append_bytes(
        handle, formatted, (size_t)length, "append_int");
}

freak_word freak_word_builder_finish(int64_t handle) {
    size_t length = 0;
    char* data = freak_word_builder_take(handle, &length, "finish");
    if (!data) return freak_word_lit("");
    return freak_word_own(data, length);
}

void freak_word_builder_discard(int64_t handle) {
    int64_t slot = freak_word_builder_slot_for_handle(handle);
    if (slot < 0) {
        fprintf(stderr,
                "FREAK: invalid or stale word builder handle in discard\n");
        exit(1);
    }
    free(freak_word_builders[slot].data);
    freak_word_builder_consume(slot);
    freak_word_foundation_audit_builder_discard();
}

int64_t freak_llvm_word_builder_new(void) {
    return freak_word_builder_new();
}

int64_t freak_llvm_word_builder_with_capacity(int64_t min_capacity) {
    return freak_word_builder_with_capacity(min_capacity);
}

void freak_llvm_word_builder_reserve(int64_t handle, int64_t min_capacity) {
    freak_word_builder_reserve(handle, min_capacity);
}

int64_t freak_llvm_word_builder_capacity(int64_t handle) {
    return freak_word_builder_capacity(handle);
}

int64_t freak_llvm_word_builder_length(int64_t handle) {
    return freak_word_builder_length(handle);
}

void freak_llvm_word_builder_clear(int64_t handle) {
    freak_word_builder_clear(handle);
}

void freak_llvm_word_builder_append(int64_t handle, int64_t value) {
    const char* text = value ? (const char*)value : "";
    freak_word_builder_append_bytes(handle, text, freak_llvm_word_size(value), "append");
}

void freak_llvm_word_builder_append_char(int64_t handle, int64_t scalar) {
    freak_word_builder_append_char(handle, scalar);
}

void freak_llvm_word_builder_append_int(int64_t handle, int64_t value) {
    freak_word_builder_append_int(handle, value);
}

int64_t freak_llvm_word_builder_finish(int64_t handle) {
    size_t length = 0;
    char* data = freak_word_builder_take(handle, &length, "finish");
    if (!data) return (int64_t)"";
    return freak_llvm_word_adopt_sized((int64_t)data, length);
}

void freak_llvm_word_builder_discard(int64_t handle) {
    freak_word_builder_discard(handle);
}

/* ------------------------------------------------------------------ */
/*  Opaque byte buffers                                               */
/* ------------------------------------------------------------------ */

enum {
    FREAK_BYTE_BUFFER_OK = FREAK_BYTE_BUFFER_STATUS_OK,
    FREAK_BYTE_BUFFER_OOB = FREAK_BYTE_BUFFER_STATUS_OOB,
    FREAK_BYTE_BUFFER_INVALID_ARGUMENT = FREAK_BYTE_BUFFER_STATUS_INVALID_ARGUMENT,
    FREAK_BYTE_BUFFER_INVALID_UTF8 = FREAK_BYTE_BUFFER_STATUS_INVALID_UTF8
};

typedef struct {
    uint8_t* data;
    size_t length;
    size_t capacity;
    size_t cursor;
    int64_t next_free;
    uint32_t generation;
    int status;
    bool in_use;
} freak_byte_buffer_record;

static freak_byte_buffer_record* freak_byte_buffers = NULL;
static int64_t freak_byte_buffer_count = 0;
static int64_t freak_byte_buffer_table_capacity = 0;
static int64_t freak_byte_buffer_free_head = -1;
static size_t freak_byte_buffer_live_count = 0;

#define FREAK_BYTE_BUFFER_DOMAIN_MASK UINT64_C(0xf000000000000000)
#define FREAK_BYTE_BUFFER_HANDLE_DOMAIN UINT64_C(0x8000000000000000)
#define FREAK_BYTE_BUFFER_GENERATION_MAX FREAK_HANDLE_GENERATION_MAX

#if defined(FREAK_C_RUNTIME_OWNERSHIP_AUDIT) || defined(FREAK_RUNTIME_OWNERSHIP_AUDIT)
static bool freak_byte_buffer_ownership_audit_registered = false;

static void freak_byte_buffer_ownership_audit_at_exit(void) {
    if (freak_byte_buffer_live_count != 0) {
        freak_word_foundation_audit_emit();
        fprintf(stderr,
                "FREAK: ByteBuffer ownership audit found %llu live buffer(s)\n",
                (unsigned long long)freak_byte_buffer_live_count);
        fflush(stderr);
        _Exit(90);
    }
}

static void freak_byte_buffer_ownership_audit_ensure_registered(void) {
    if (freak_byte_buffer_ownership_audit_registered) return;
    if (atexit(freak_byte_buffer_ownership_audit_at_exit) != 0) {
        fprintf(stderr, "FREAK: could not register ByteBuffer ownership audit\n");
        exit(1);
    }
    freak_byte_buffer_ownership_audit_registered = true;
}
#else
static void freak_byte_buffer_ownership_audit_ensure_registered(void) {}
#endif

static void freak_byte_buffer_fail(const char* message) {
    freak_word_foundation_audit_emit();
    fprintf(stderr, "FREAK: %s\n", message);
    exit(1);
}

static int64_t freak_byte_buffer_make_handle(int64_t slot, uint32_t generation) {
    return (int64_t)(
        FREAK_BYTE_BUFFER_HANDLE_DOMAIN |
        ((uint64_t)generation << 32) |
        (uint64_t)(uint32_t)slot);
}

static int64_t freak_byte_buffer_slot_for_handle(int64_t handle) {
    uint64_t raw = (uint64_t)handle;
    if ((raw & FREAK_BYTE_BUFFER_DOMAIN_MASK) != FREAK_BYTE_BUFFER_HANDLE_DOMAIN) {
        return -1;
    }
    int64_t slot = (int64_t)(uint32_t)(raw & UINT64_C(0xffffffff));
    if (slot >= freak_byte_buffer_count) return -1;
    freak_byte_buffer_record* buffer = &freak_byte_buffers[slot];
    /* The link field holds the exact live handle until release, and a
       nonnegative free-list link or -1 afterwards. Domain was checked above. */
    if (buffer->next_free != handle) return -1;
    return slot;
}

static freak_byte_buffer_record* freak_byte_buffer_require(
        int64_t handle, const char* operation) {
    int64_t slot = freak_byte_buffer_slot_for_handle(handle);
    if (slot < 0) {
        fprintf(stderr,
                "FREAK: invalid or stale ByteBuffer handle in %s\n",
                operation);
        exit(1);
    }
    return &freak_byte_buffers[slot];
}

const uint8_t* freak_byte_buffer_view(int64_t handle, int64_t* length) {
    freak_byte_buffer_record* buffer = freak_byte_buffer_require(handle, "byte view");
    if (length) *length = buffer->length > (size_t)INT64_MAX ? INT64_MAX : (int64_t)buffer->length;
    return buffer->data;
}

static void freak_byte_buffer_reserve_handle(void) {
    if (freak_byte_buffer_count < freak_byte_buffer_table_capacity) return;
    int64_t old_capacity = freak_byte_buffer_table_capacity;
    if (old_capacity > INT64_MAX / 2) {
        freak_byte_buffer_fail("ByteBuffer handle table is too large");
    }
    int64_t new_capacity = old_capacity == 0 ? 64 : old_capacity * 2;
    if (new_capacity <= old_capacity ||
            (uint64_t)new_capacity > SIZE_MAX / sizeof(freak_byte_buffer_record)) {
        freak_byte_buffer_fail("ByteBuffer handle table is too large");
    }
    freak_byte_buffer_record* grown = NULL;
#ifdef FREAK_BYTE_BUFFER_FORCE_TABLE_MOVE
    grown = (freak_byte_buffer_record*)malloc(
        (size_t)new_capacity * sizeof(freak_byte_buffer_record));
    if (grown && old_capacity > 0) {
        memcpy(
            grown,
            freak_byte_buffers,
            (size_t)old_capacity * sizeof(freak_byte_buffer_record));
        free(freak_byte_buffers);
    }
#else
    grown = (freak_byte_buffer_record*)realloc(
        freak_byte_buffers,
        (size_t)new_capacity * sizeof(freak_byte_buffer_record));
#endif
    if (!grown) {
        freak_byte_buffer_fail("out of memory growing ByteBuffer handle table");
    }
    memset(
        grown + old_capacity,
        0,
        (size_t)(new_capacity - old_capacity) * sizeof(freak_byte_buffer_record));
    freak_byte_buffers = grown;
    freak_byte_buffer_table_capacity = new_capacity;
}

static size_t freak_byte_buffer_size_limit(void) {
    size_t limit = SIZE_MAX;
    if (limit > (size_t)INT64_MAX) limit = (size_t)INT64_MAX;
    return limit;
}

static void freak_byte_buffer_reserve_exact(
        freak_byte_buffer_record* buffer, size_t min_capacity, bool growth) {
    if (min_capacity <= buffer->capacity) return;
    uint8_t* grown = (uint8_t*)realloc(buffer->data, min_capacity);
    if (!grown) freak_byte_buffer_fail("out of memory growing ByteBuffer");
    freak_word_foundation_audit_byte_buffer_allocation(buffer->length, growth);
    buffer->data = grown;
    buffer->capacity = min_capacity;
}

static size_t freak_byte_buffer_growth_capacity(size_t current, size_t required) {
    size_t capacity = current == 0 ? 16 : current;
    size_t limit = freak_byte_buffer_size_limit();
    while (capacity < required) {
        if (capacity > limit / 2) return required;
        capacity *= 2;
    }
    return capacity;
}

static bool freak_byte_buffer_ensure_append(
        freak_byte_buffer_record* buffer, size_t appended) {
    size_t limit = freak_byte_buffer_size_limit();
    if (buffer->length > limit || appended > limit - buffer->length) {
        buffer->status = FREAK_BYTE_BUFFER_INVALID_ARGUMENT;
        return false;
    }
    size_t required = buffer->length + appended;
    if (required > buffer->capacity) {
        freak_byte_buffer_reserve_exact(
            buffer,
            freak_byte_buffer_growth_capacity(buffer->capacity, required),
            true);
    }
    return true;
}

static int64_t freak_byte_buffer_create_with_status(
        int64_t min_capacity, int initial_status) {
    int64_t slot = freak_byte_buffer_free_head;
    if (slot >= 0) {
        freak_byte_buffer_free_head = freak_byte_buffers[slot].next_free;
        freak_byte_buffers[slot].generation += 1;
    } else {
        freak_byte_buffer_reserve_handle();
        slot = freak_byte_buffer_count++;
        if ((uint64_t)slot > UINT32_MAX) {
            freak_byte_buffer_fail("ByteBuffer handle table exhausted");
        }
        freak_byte_buffers[slot].generation = 1;
    }
    freak_byte_buffer_record* buffer = &freak_byte_buffers[slot];
    buffer->data = NULL;
    buffer->length = 0;
    buffer->capacity = 0;
    buffer->cursor = 0;
    buffer->next_free = freak_byte_buffer_make_handle(slot, buffer->generation);
    buffer->status = initial_status;
    buffer->in_use = true;
    freak_word_foundation_audit_byte_buffer_create();
    freak_byte_buffer_ownership_audit_ensure_registered();
    freak_byte_buffer_live_count += 1;
    if (min_capacity > 0) {
        freak_byte_buffer_reserve_exact(buffer, (size_t)min_capacity, false);
    }
    return freak_byte_buffer_make_handle(slot, buffer->generation);
}

static void freak_byte_buffer_append_bytes(
        freak_byte_buffer_record* buffer, const uint8_t* data, size_t length) {
    if (buffer->status != FREAK_BYTE_BUFFER_OK) return;
    if (length > 0 && !data) {
        buffer->status = FREAK_BYTE_BUFFER_INVALID_ARGUMENT;
        return;
    }
    if (!freak_byte_buffer_ensure_append(buffer, length)) return;
    if (length > 0) memcpy(buffer->data + buffer->length, data, length);
    buffer->length += length;
    freak_word_foundation_audit_byte_buffer_copy(length);
}

static bool freak_byte_buffer_utf8_valid(const uint8_t* data, size_t length) {
    size_t i = 0;
    while (i < length) {
        /* ASCII fast path: 32 bytes with no high bit and no NUL. */
        while (i + 32 <= length) {
            uint64_t c0, c1, c2, c3;
            memcpy(&c0, data + i, 8); memcpy(&c1, data + i + 8, 8);
            memcpy(&c2, data + i + 16, 8); memcpy(&c3, data + i + 24, 8);
            const uint64_t ones = UINT64_C(0x0101010101010101);
            const uint64_t highs = UINT64_C(0x8080808080808080);
            uint64_t high = (c0 | c1 | c2 | c3) & highs;
            uint64_t zero = ((c0 - ones) & ~c0) | ((c1 - ones) & ~c1) |
                            ((c2 - ones) & ~c2) | ((c3 - ones) & ~c3);
            if (high | (zero & highs)) break;
            i += 32;
        }
        /* Then eight bytes with no high bit and no NUL. */
        while (i + 8 <= length) {
            uint64_t chunk;
            memcpy(&chunk, data + i, 8);
            if ((chunk & UINT64_C(0x8080808080808080)) != 0) break;
            if (((chunk - UINT64_C(0x0101010101010101)) & ~chunk &
                    UINT64_C(0x8080808080808080)) != 0) break;
            i += 8;
        }
        if (i >= length) break;
        uint8_t first = data[i++];
        if (first == 0) return false;
        if (first <= 0x7f) continue;
        if (first >= 0xc2 && first <= 0xdf) {
            if (i >= length || data[i] < 0x80 || data[i] > 0xbf) return false;
            i += 1;
            continue;
        }
        if (first >= 0xe0 && first <= 0xef) {
            if (i + 1 >= length) return false;
            uint8_t second = data[i];
            uint8_t third = data[i + 1];
            if (third < 0x80 || third > 0xbf) return false;
            if (first == 0xe0) {
                if (second < 0xa0 || second > 0xbf) return false;
            } else if (first == 0xed) {
                if (second < 0x80 || second > 0x9f) return false;
            } else if (second < 0x80 || second > 0xbf) {
                return false;
            }
            i += 2;
            continue;
        }
        if (first >= 0xf0 && first <= 0xf4) {
            if (i + 2 >= length) return false;
            uint8_t second = data[i];
            uint8_t third = data[i + 1];
            uint8_t fourth = data[i + 2];
            if (third < 0x80 || third > 0xbf || fourth < 0x80 || fourth > 0xbf) {
                return false;
            }
            if (first == 0xf0) {
                if (second < 0x90 || second > 0xbf) return false;
            } else if (first == 0xf4) {
                if (second < 0x80 || second > 0x8f) return false;
            } else if (second < 0x80 || second > 0xbf) {
                return false;
            }
            i += 3;
            continue;
        }
        return false;
    }
    return true;
}

static freak_word freak_byte_buffer_word_from_bytes(
        freak_byte_buffer_record* buffer, const uint8_t* data, size_t length) {
    if (!freak_byte_buffer_utf8_valid(data, length)) {
        buffer->status = FREAK_BYTE_BUFFER_INVALID_UTF8;
        return freak_word_lit("");
    }
    if (length == 0) return freak_word_lit("");
    if (length == SIZE_MAX) freak_byte_buffer_fail("ByteBuffer word size overflow");
    char* copy = (char*)malloc(length + 1);
    if (!copy) freak_byte_buffer_fail("out of memory copying ByteBuffer word");
    memcpy(copy, data, length);
    copy[length] = '\0';
    return freak_word_own(copy, length);
}

freak_byte_buffer_handle freak_byte_buffer_new(void) {
    return freak_byte_buffer_create_with_status(0, FREAK_BYTE_BUFFER_OK);
}

freak_byte_buffer_handle freak_byte_buffer_with_capacity(int64_t min_capacity) {
    if (min_capacity < 0 || (uint64_t)min_capacity > freak_byte_buffer_size_limit()) {
        return freak_byte_buffer_create_with_status(
            0, FREAK_BYTE_BUFFER_INVALID_ARGUMENT);
    }
    return freak_byte_buffer_create_with_status(min_capacity, FREAK_BYTE_BUFFER_OK);
}

void freak_byte_buffer_release(freak_byte_buffer_handle handle) {
    int64_t slot = freak_byte_buffer_slot_for_handle(handle);
    if (slot < 0) {
        fprintf(stderr, "FREAK: invalid or stale ByteBuffer handle in release\n");
        exit(1);
    }
    freak_byte_buffer_record* buffer = &freak_byte_buffers[slot];
    free(buffer->data);
    buffer->data = NULL;
    buffer->length = 0;
    buffer->capacity = 0;
    buffer->cursor = 0;
    buffer->status = FREAK_BYTE_BUFFER_OK;
    buffer->in_use = false;
    freak_byte_buffer_live_count -= 1;
    freak_word_foundation_audit_byte_buffer_release();
    if (buffer->generation >= FREAK_BYTE_BUFFER_GENERATION_MAX) {
        buffer->next_free = -1;
        return;
    }
    buffer->next_free = freak_byte_buffer_free_head;
    freak_byte_buffer_free_head = slot;
}

int64_t freak_byte_buffer_status(freak_byte_buffer_handle handle) {
    return freak_byte_buffer_require(handle, "status")->status;
}

void freak_byte_buffer_clear_status(freak_byte_buffer_handle handle) {
    freak_byte_buffer_require(handle, "clear_status")->status = FREAK_BYTE_BUFFER_OK;
}

void freak_byte_buffer_reserve(freak_byte_buffer_handle handle, int64_t min_capacity) {
    freak_byte_buffer_record* buffer = freak_byte_buffer_require(handle, "reserve");
    if (buffer->status != FREAK_BYTE_BUFFER_OK) return;
    if (min_capacity < 0 || (uint64_t)min_capacity > freak_byte_buffer_size_limit()) {
        buffer->status = FREAK_BYTE_BUFFER_INVALID_ARGUMENT;
        return;
    }
    freak_byte_buffer_reserve_exact(buffer, (size_t)min_capacity, true);
}

int64_t freak_byte_buffer_capacity(freak_byte_buffer_handle handle) {
    return (int64_t)freak_byte_buffer_require(handle, "capacity")->capacity;
}

int64_t freak_byte_buffer_length(freak_byte_buffer_handle handle) {
    return (int64_t)freak_byte_buffer_require(handle, "length")->length;
}

int64_t freak_byte_buffer_position(freak_byte_buffer_handle handle) {
    return (int64_t)freak_byte_buffer_require(handle, "position")->cursor;
}

int64_t freak_byte_buffer_remaining(freak_byte_buffer_handle handle) {
    freak_byte_buffer_record* buffer = freak_byte_buffer_require(handle, "remaining");
    return (int64_t)(buffer->length - buffer->cursor);
}

void freak_byte_buffer_clear(freak_byte_buffer_handle handle) {
    freak_byte_buffer_record* buffer = freak_byte_buffer_require(handle, "clear");
    if (buffer->status != FREAK_BYTE_BUFFER_OK) return;
    buffer->length = 0;
    buffer->cursor = 0;
}

void freak_byte_buffer_truncate(freak_byte_buffer_handle handle, int64_t length) {
    freak_byte_buffer_record* buffer = freak_byte_buffer_require(handle, "truncate");
    if (buffer->status != FREAK_BYTE_BUFFER_OK) return;
    if (length < 0 || (uint64_t)length > freak_byte_buffer_size_limit()) {
        buffer->status = FREAK_BYTE_BUFFER_INVALID_ARGUMENT;
        return;
    }
    if ((uint64_t)length > (uint64_t)buffer->length) {
        buffer->status = FREAK_BYTE_BUFFER_OOB;
        return;
    }
    buffer->length = (size_t)length;
    if (buffer->cursor > buffer->length) buffer->cursor = buffer->length;
}

void freak_byte_buffer_seek(freak_byte_buffer_handle handle, int64_t position) {
    freak_byte_buffer_record* buffer = freak_byte_buffer_require(handle, "seek");
    if (buffer->status != FREAK_BYTE_BUFFER_OK) return;
    if (position < 0 || (uint64_t)position > freak_byte_buffer_size_limit()) {
        buffer->status = FREAK_BYTE_BUFFER_INVALID_ARGUMENT;
        return;
    }
    if ((uint64_t)position > (uint64_t)buffer->length) {
        buffer->status = FREAK_BYTE_BUFFER_OOB;
        return;
    }
    buffer->cursor = (size_t)position;
}

void freak_byte_buffer_write_byte(freak_byte_buffer_handle handle, int64_t value) {
    freak_byte_buffer_record* buffer = freak_byte_buffer_require(handle, "write_byte");
    if (buffer->status != FREAK_BYTE_BUFFER_OK) return;
    if (value < 0 || value > 255) {
        buffer->status = FREAK_BYTE_BUFFER_INVALID_ARGUMENT;
        return;
    }
    /* One byte with room left: store it in place. length < capacity, and
       capacity never passes the size limit, so the limit check in
       freak_byte_buffer_ensure_append can't fail here. */
    if (buffer->length < buffer->capacity) {
        buffer->data[buffer->length] = (uint8_t)value;
        buffer->length += 1;
        freak_word_foundation_audit_byte_buffer_copy(1);
        return;
    }
    uint8_t byte = (uint8_t)value;
    freak_byte_buffer_append_bytes(buffer, &byte, 1);
}

/* The experimental pack opts into this strong reference. The default C
   runtime neither defines nor requires the private FREAK runtime symbol. */
#ifdef FREAK_RUNTIME2FREAK_BYTEBUFFER
#if FREAK_RUNTIME2FREAK_BYTEBUFFER != 0 && FREAK_RUNTIME2FREAK_BYTEBUFFER != 1
#error "FREAK_RUNTIME2FREAK_BYTEBUFFER must be 0 or 1"
#endif
#if FREAK_RUNTIME2FREAK_BYTEBUFFER == 1
extern int64_t r2f_bb_bswap64(int64_t);
#endif
#endif

/* 8-byte loads and stores: one unaligned memcpy plus a byte swap when the
   wanted order isn't the host's, instead of a byte-at-a-time loop. */
static inline uint64_t freak_byte_buffer_swap64(uint64_t v) {
#if defined(FREAK_RUNTIME2FREAK_BYTEBUFFER) && FREAK_RUNTIME2FREAK_BYTEBUFFER == 1
    int64_t bits;
    memcpy(&bits, &v, sizeof(bits));
    bits = r2f_bb_bswap64(bits);
    memcpy(&v, &bits, sizeof(v));
    return v;
#elif defined(__GNUC__) || defined(__clang__)
    return __builtin_bswap64(v);
#else
    v = ((v & UINT64_C(0x00ff00ff00ff00ff)) << 8) | ((v >> 8) & UINT64_C(0x00ff00ff00ff00ff));
    v = ((v & UINT64_C(0x0000ffff0000ffff)) << 16) | ((v >> 16) & UINT64_C(0x0000ffff0000ffff));
    return (v << 32) | (v >> 32);
#endif
}

static inline bool freak_byte_buffer_host_big_endian(void) {
#if defined(__BYTE_ORDER__) && defined(__ORDER_BIG_ENDIAN__)
    return __BYTE_ORDER__ == __ORDER_BIG_ENDIAN__;
#else
    const uint16_t probe = 1;
    uint8_t first;
    memcpy(&first, &probe, 1);
    return first == 0;
#endif
}

static inline void freak_byte_buffer_write_integer(
        int64_t handle, int64_t value, bool big_endian, const char* operation) {
    freak_byte_buffer_record* buffer = freak_byte_buffer_require(handle, operation);
    if (buffer->status != FREAK_BYTE_BUFFER_OK) return;
    uint64_t raw = 0;
    memcpy(&raw, &value, sizeof(raw));
    if (big_endian != freak_byte_buffer_host_big_endian()) raw = freak_byte_buffer_swap64(raw);
    if (buffer->length + 8 <= buffer->capacity && buffer->length + 8 > buffer->length) {
        memcpy(buffer->data + buffer->length, &raw, sizeof(raw));
        buffer->length += 8;
        freak_word_foundation_audit_byte_buffer_copy(8);
        return;
    }
    uint8_t bytes[8];
    memcpy(bytes, &raw, sizeof(bytes));
    freak_byte_buffer_append_bytes(buffer, bytes, sizeof(bytes));
}

void freak_byte_buffer_write_int(freak_byte_buffer_handle handle, int64_t value) {
    freak_byte_buffer_write_integer(handle, value, false, "write_int");
}

void freak_byte_buffer_write_int_be(freak_byte_buffer_handle handle, int64_t value) {
    freak_byte_buffer_write_integer(handle, value, true, "write_int_be");
}

void freak_byte_buffer_write_word(freak_byte_buffer_handle handle, freak_word value) {
    freak_byte_buffer_record* buffer = freak_byte_buffer_require(handle, "write_word");
    freak_byte_buffer_append_bytes(buffer, (const uint8_t*)value.data, value.length);
}

void freak_byte_buffer_write_buffer(
        freak_byte_buffer_handle dst_handle, freak_byte_buffer_handle src_handle) {
    freak_byte_buffer_record* dst = freak_byte_buffer_require(dst_handle, "write_buffer");
    freak_byte_buffer_record* src = freak_byte_buffer_require(src_handle, "write_buffer");
    if (dst->status != FREAK_BYTE_BUFFER_OK) return;
    if (src->status != FREAK_BYTE_BUFFER_OK) {
        dst->status = src->status;
        return;
    }
    size_t n = src->length;
    if (n == 0) return;
    if (dst == src) {
        if (!freak_byte_buffer_ensure_append(dst, n)) return;
        memcpy(dst->data + dst->length, dst->data, n);
        dst->length += n;
        freak_word_foundation_audit_byte_buffer_copy(n);
        return;
    }
    freak_byte_buffer_append_bytes(dst, src->data, n);
}

int64_t freak_byte_buffer_read_byte(freak_byte_buffer_handle handle) {
    freak_byte_buffer_record* buffer = freak_byte_buffer_require(handle, "read_byte");
    if (buffer->status != FREAK_BYTE_BUFFER_OK) return 0;
    if (buffer->cursor >= buffer->length) {
        buffer->status = FREAK_BYTE_BUFFER_OOB;
        return 0;
    }
    return (int64_t)buffer->data[buffer->cursor++];
}

/* Indexed access (#467): read or patch byte `index` of the written bytes
   without moving the cursor. A negative index or a value outside 0..255 is
   INVALID_ARGUMENT, an index at or past length() is OOB; both are sticky and
   leave the bytes alone, and byte_at then gives back the neutral 0. */
int64_t freak_byte_buffer_byte_at(freak_byte_buffer_handle handle, int64_t index) {
    freak_byte_buffer_record* buffer = freak_byte_buffer_require(handle, "byte_at");
    if (buffer->status != FREAK_BYTE_BUFFER_OK) return 0;
    if (index < 0) {
        buffer->status = FREAK_BYTE_BUFFER_INVALID_ARGUMENT;
        return 0;
    }
    if ((uint64_t)index >= (uint64_t)buffer->length) {
        buffer->status = FREAK_BYTE_BUFFER_OOB;
        return 0;
    }
    return (int64_t)buffer->data[index];
}

void freak_byte_buffer_set_byte(freak_byte_buffer_handle handle, int64_t index, int64_t value) {
    freak_byte_buffer_record* buffer = freak_byte_buffer_require(handle, "set_byte");
    if (buffer->status != FREAK_BYTE_BUFFER_OK) return;
    if (index < 0 || value < 0 || value > 255) {
        buffer->status = FREAK_BYTE_BUFFER_INVALID_ARGUMENT;
        return;
    }
    if ((uint64_t)index >= (uint64_t)buffer->length) {
        buffer->status = FREAK_BYTE_BUFFER_OOB;
        return;
    }
    buffer->data[index] = (uint8_t)value;
}

static inline int64_t freak_byte_buffer_read_integer(
        int64_t handle, bool big_endian, const char* operation) {
    freak_byte_buffer_record* buffer = freak_byte_buffer_require(handle, operation);
    if (buffer->status != FREAK_BYTE_BUFFER_OK) return 0;
    if (buffer->cursor > buffer->length || buffer->length - buffer->cursor < 8) {
        buffer->status = FREAK_BYTE_BUFFER_OOB;
        return 0;
    }
    uint64_t raw = 0;
    memcpy(&raw, buffer->data + buffer->cursor, sizeof(raw));
    if (big_endian != freak_byte_buffer_host_big_endian()) raw = freak_byte_buffer_swap64(raw);
    buffer->cursor += 8;
    int64_t value = 0;
    memcpy(&value, &raw, sizeof(value));
    return value;
}

int64_t freak_byte_buffer_read_int(freak_byte_buffer_handle handle) {
    return freak_byte_buffer_read_integer(handle, false, "read_int");
}

int64_t freak_byte_buffer_read_int_be(freak_byte_buffer_handle handle) {
    return freak_byte_buffer_read_integer(handle, true, "read_int_be");
}

freak_word freak_byte_buffer_read_word(
        freak_byte_buffer_handle handle, int64_t length) {
    freak_byte_buffer_record* buffer = freak_byte_buffer_require(handle, "read_word");
    if (buffer->status != FREAK_BYTE_BUFFER_OK) return freak_word_lit("");
    if (length < 0 || (uint64_t)length > freak_byte_buffer_size_limit()) {
        buffer->status = FREAK_BYTE_BUFFER_INVALID_ARGUMENT;
        return freak_word_lit("");
    }
    size_t requested = (size_t)length;
    if (buffer->cursor > buffer->length || requested > buffer->length - buffer->cursor) {
        buffer->status = FREAK_BYTE_BUFFER_OOB;
        return freak_word_lit("");
    }
    freak_word result = freak_byte_buffer_word_from_bytes(
        buffer,
        requested > 0 ? buffer->data + buffer->cursor : NULL,
        requested);
    if (buffer->status == FREAK_BYTE_BUFFER_OK) buffer->cursor += requested;
    return result;
}

freak_byte_buffer_handle freak_byte_buffer_slice(
        freak_byte_buffer_handle handle, int64_t offset, int64_t length) {
    freak_byte_buffer_record* buffer = freak_byte_buffer_require(handle, "slice");
    if (buffer->status != FREAK_BYTE_BUFFER_OK) {
        return freak_byte_buffer_create_with_status(0, buffer->status);
    }
    if (offset < 0 || length < 0 ||
            (uint64_t)offset > freak_byte_buffer_size_limit() ||
            (uint64_t)length > freak_byte_buffer_size_limit()) {
        buffer->status = FREAK_BYTE_BUFFER_INVALID_ARGUMENT;
        return freak_byte_buffer_create_with_status(0, buffer->status);
    }
    size_t start = (size_t)offset;
    size_t count = (size_t)length;
    if (start > buffer->length || count > buffer->length - start) {
        buffer->status = FREAK_BYTE_BUFFER_OOB;
        return freak_byte_buffer_create_with_status(0, buffer->status);
    }
    int64_t result = freak_byte_buffer_create_with_status(length, FREAK_BYTE_BUFFER_OK);
    /* Creating the result may realloc the handle table. Re-resolve both
       records before dereferencing either table entry. */
    buffer = freak_byte_buffer_require(handle, "slice source");
    freak_byte_buffer_record* slice = freak_byte_buffer_require(result, "slice result");
    if (count > 0) memcpy(slice->data, buffer->data + start, count);
    slice->length = count;
    freak_word_foundation_audit_byte_buffer_copy(count);
    return result;
}

freak_word freak_byte_buffer_to_word(freak_byte_buffer_handle handle) {
    freak_byte_buffer_record* buffer = freak_byte_buffer_require(handle, "to_word");
    if (buffer->status != FREAK_BYTE_BUFFER_OK) return freak_word_lit("");
    return freak_byte_buffer_word_from_bytes(buffer, buffer->data, buffer->length);
}

int64_t freak_llvm_byte_buffer_new(void) { return freak_byte_buffer_new(); }
int64_t freak_llvm_byte_buffer_with_capacity(int64_t capacity) {
    return freak_byte_buffer_with_capacity(capacity);
}
void freak_llvm_byte_buffer_release(int64_t handle) { freak_byte_buffer_release(handle); }
int64_t freak_llvm_byte_buffer_status(int64_t handle) { return freak_byte_buffer_status(handle); }
void freak_llvm_byte_buffer_clear_status(int64_t handle) { freak_byte_buffer_clear_status(handle); }
void freak_llvm_byte_buffer_reserve(int64_t handle, int64_t capacity) {
    freak_byte_buffer_reserve(handle, capacity);
}
int64_t freak_llvm_byte_buffer_capacity(int64_t handle) { return freak_byte_buffer_capacity(handle); }
int64_t freak_llvm_byte_buffer_length(int64_t handle) { return freak_byte_buffer_length(handle); }
int64_t freak_llvm_byte_buffer_position(int64_t handle) { return freak_byte_buffer_position(handle); }
int64_t freak_llvm_byte_buffer_remaining(int64_t handle) { return freak_byte_buffer_remaining(handle); }
void freak_llvm_byte_buffer_clear(int64_t handle) { freak_byte_buffer_clear(handle); }
void freak_llvm_byte_buffer_truncate(int64_t handle, int64_t length) {
    freak_byte_buffer_truncate(handle, length);
}
void freak_llvm_byte_buffer_seek(int64_t handle, int64_t position) {
    freak_byte_buffer_seek(handle, position);
}
void freak_llvm_byte_buffer_write_byte(int64_t handle, int64_t value) {
    freak_byte_buffer_write_byte(handle, value);
}
void freak_llvm_byte_buffer_write_int(int64_t handle, int64_t value) {
    freak_byte_buffer_write_int(handle, value);
}
void freak_llvm_byte_buffer_write_int_be(int64_t handle, int64_t value) {
    freak_byte_buffer_write_int_be(handle, value);
}
void freak_llvm_byte_buffer_write_word(int64_t handle, int64_t value) {
    const char* text = value ? (const char*)value : "";
    freak_byte_buffer_record* buffer = freak_byte_buffer_require(handle, "write_word");
    freak_byte_buffer_append_bytes(buffer, (const uint8_t*)text, freak_llvm_word_size(value));
}
int64_t freak_llvm_byte_buffer_read_byte(int64_t handle) { return freak_byte_buffer_read_byte(handle); }
int64_t freak_llvm_byte_buffer_byte_at(int64_t handle, int64_t index) { return freak_byte_buffer_byte_at(handle, index); }
void freak_llvm_byte_buffer_set_byte(int64_t handle, int64_t index, int64_t value) {
    freak_byte_buffer_set_byte(handle, index, value);
}
int64_t freak_llvm_byte_buffer_read_int(int64_t handle) { return freak_byte_buffer_read_int(handle); }
int64_t freak_llvm_byte_buffer_read_int_be(int64_t handle) { return freak_byte_buffer_read_int_be(handle); }
int64_t freak_llvm_byte_buffer_read_word(int64_t handle, int64_t length) {
    /* A short validated slice can be copied directly into an owned LLVM
       inline record. All other cases retain the exact C reader. The source
       buffer is independent of the word registry and remains live throughout. */
    if (length > 0 && length < FREAK_LLVM_WORD_INLINE_BYTES) {
        freak_byte_buffer_record* buffer = freak_byte_buffer_require(handle, "read_word");
        size_t requested = (size_t)length;
        if (buffer->status == FREAK_BYTE_BUFFER_OK &&
                buffer->cursor <= buffer->length &&
                requested <= buffer->length - buffer->cursor) {
            const uint8_t* src = buffer->data + buffer->cursor;
            if (freak_byte_buffer_utf8_valid(src, requested)) {
                bool untracked;
                freak_llvm_owned_word* owned = freak_llvm_word_record_alloc(requested, &untracked);
                if (owned) {
                    char* dst = (char*)owned->pointer;
                    memcpy(dst, src, requested);
                    dst[requested] = '\0';
                    buffer->cursor += requested;
                    return (int64_t)(uintptr_t)dst;
                }
            }
        }
    }
    freak_word result = freak_byte_buffer_read_word(handle, length);
    return freak_llvm_word_take(result);
}
int64_t freak_llvm_byte_buffer_slice(int64_t handle, int64_t offset, int64_t length) {
    return freak_byte_buffer_slice(handle, offset, length);
}
int64_t freak_llvm_byte_buffer_to_word(int64_t handle) {
    freak_word result = freak_byte_buffer_to_word(handle);
    return freak_llvm_word_take(result);
}

/* ------------------------------------------------------------------ */
/*  Dynamic arrays (replaces pipe-delimited string "arrays")          */
/* ------------------------------------------------------------------ */

/* freak_dyn_array is declared in freak_runtime.h for inline array_get/len. */
freak_dyn_array* freak_arrays = NULL;
int64_t freak_array_count = 0;
static int64_t freak_array_capacity = 0;
static int64_t freak_array_free_head = -1;
static int64_t freak_array_live_count = 0;

#ifndef FREAK_ARRAY_LIVE_LIMIT
#define FREAK_ARRAY_LIVE_LIMIT 0
#endif

#define FREAK_ARRAY_GENERATION_MAX FREAK_HANDLE_GENERATION_MAX

static int64_t freak_array_make_handle(int64_t slot, uint32_t generation) {
    return (int64_t)(
        FREAK_ARRAY_HANDLE_DOMAIN |
        ((uint64_t)generation << 32) |
        (uint64_t)(uint32_t)slot);
}

static inline int64_t freak_array_slot_for_handle(int64_t handle) {
    if (handle < 0) return -1;
    uint64_t raw = (uint64_t)handle;
    if ((raw & FREAK_HANDLE_DOMAIN_MASK) != FREAK_ARRAY_HANDLE_DOMAIN) return -1;
    uint32_t slot = (uint32_t)(raw & UINT64_C(0xffffffff));
    uint32_t generation = (uint32_t)(raw >> 32) & FREAK_HANDLE_GENERATION_MAX;
    if ((int64_t)slot >= freak_array_count) return -1;
    freak_dyn_array* array = &freak_arrays[slot];
    if (!array->in_use || array->generation != generation) return -1;
    return (int64_t)slot;
}

static bool freak_array_reserve_handle(void) {
    if (freak_array_count < freak_array_capacity) {
        return true;
    }

    int64_t old_capacity = freak_array_capacity;
    if (old_capacity > INT64_MAX / 2) {
        return false;
    }
    int64_t new_capacity = old_capacity == 0 ? 256 : old_capacity * 2;
    if (new_capacity <= old_capacity || (uint64_t)new_capacity > SIZE_MAX / sizeof(freak_dyn_array)) {
        return false;
    }

    freak_dyn_array* grown = (freak_dyn_array*)realloc(
        freak_arrays,
        (size_t)new_capacity * sizeof(freak_dyn_array)
    );
    if (!grown) return false;

    memset(
        grown + old_capacity,
        0,
        (size_t)(new_capacity - old_capacity) * sizeof(freak_dyn_array)
    );
    freak_arrays = grown;
    freak_array_capacity = new_capacity;
    return true;
}

int64_t freak_array_new(void) {
    if (FREAK_ARRAY_LIVE_LIMIT > 0 && freak_array_live_count >= FREAK_ARRAY_LIVE_LIMIT) {
        return -1;
    }

    int64_t h = freak_array_free_head;
    if (h >= 0) {
        freak_array_free_head = freak_arrays[h].next_free;
        freak_arrays[h].generation += 1;
    } else {
        if (!freak_array_reserve_handle()) {
            fprintf(stderr, "FREAK: could not grow array handle table\n");
            exit(1);
        }
        h = freak_array_count++;
        if ((uint64_t)h > UINT32_MAX) {
            fprintf(stderr, "FREAK: array handle table exhausted\n");
            exit(1);
        }
        freak_arrays[h].generation = 1;
    }
    freak_arrays[h].length = 0;
    freak_arrays[h].capacity = 64;
    freak_arrays[h].next_free = -1;
    freak_arrays[h].in_use = true;
    freak_arrays[h].owns_elements = false;
    freak_arrays[h].ints = NULL;
    freak_arrays[h].ints_capacity = 0;
    freak_arrays[h].data = (freak_word*)malloc(64 * sizeof(freak_word));
    if (!freak_arrays[h].data) {
        fprintf(stderr, "FREAK: out of memory for array\n");
        exit(1);
    }
    freak_array_live_count += 1;
    return freak_array_make_handle(h, freak_arrays[h].generation);
}

int64_t freak_word_snapshot_lines(freak_word w) {
    if (FREAK_ARRAY_LIVE_LIMIT > 0 && freak_array_live_count >= FREAK_ARRAY_LIVE_LIMIT) return -1;
    if (freak_array_free_head < 0 &&
        ((uint64_t)freak_array_count > UINT32_MAX || !freak_array_reserve_handle())) return -1;
    size_t length = w.data ? w.length : 0;
    size_t count = length ? 1 : 0;
    for (size_t i = 0; i < length; ++i) {
        if (w.data[i] == '\n') {
            if (count == SIZE_MAX) return -1;
            ++count;
        }
    }
    size_t capacity = count ? count : 1;
    if (capacity > INT64_MAX || capacity > SIZE_MAX / sizeof(freak_word)) return -1;
    freak_word* lines = (freak_word*)malloc(capacity * sizeof(*lines));
    if (!lines) return -1;
    size_t used = 0, start = 0;
    for (size_t i = 0; count != 0; ++i) {
        if (i == length || w.data[i] == '\n') {
            size_t part_length = i - start;
            if (part_length == SIZE_MAX) goto fail;
            char* part = (char*)malloc(part_length + 1);
            if (!part) goto fail;
            if (part_length) memcpy(part, w.data + start, part_length);
            part[part_length] = '\0';
            lines[used++] = freak_word_own(part, part_length);
            if (i == length) break;
            start = i + 1;
        }
    }
    /* Publish only a complete array. No source pointers escape this function. */
    int64_t slot = freak_array_free_head;
    if (slot >= 0) {
        freak_array_free_head = freak_arrays[slot].next_free;
        freak_arrays[slot].generation += 1;
    } else {
        slot = freak_array_count++;
        freak_arrays[slot].generation = 1;
    }
    freak_arrays[slot].data = lines;
    freak_arrays[slot].length = (int64_t)used;
    freak_arrays[slot].capacity = (int64_t)capacity;
    freak_arrays[slot].next_free = -1;
    freak_arrays[slot].in_use = true;
    freak_arrays[slot].owns_elements = true;
    freak_arrays[slot].ints = NULL;
    freak_arrays[slot].ints_capacity = 0;
    freak_array_live_count += 1;
    return freak_array_make_handle(slot, freak_arrays[slot].generation);
fail:
    for (size_t i = 0; i < used; ++i) freak_word_release_owned(&lines[i]);
    free(lines);
    return -1;
}

static void freak_array_reserve_elements(freak_dyn_array* array) {
    int64_t old_capacity = array->capacity;
    if (old_capacity <= 0 || old_capacity > INT64_MAX / 2) {
        fprintf(stderr, "FREAK: array element capacity is too large\n");
        exit(1);
    }

    /* Grow 4x once an array reaches FREAK_ARRAY_FAST_GROW_THRESHOLD (256)
     * elements so large compiler AST/token arrays halve realloc copies while
     * keeping small arrays at 2x growth. Cap against both INT64_MAX and
     * SIZE_MAX/sizeof(freak_word) so 32-bit hosts fall back cleanly to 2x. */
    enum { FREAK_ARRAY_FAST_GROW_THRESHOLD = 256, FREAK_ARRAY_FAST_GROW_FACTOR = 4 };
    uint64_t max_elems = SIZE_MAX / sizeof(freak_word);
    if (max_elems > (uint64_t)INT64_MAX) max_elems = (uint64_t)INT64_MAX;
    int64_t new_capacity = (old_capacity >= FREAK_ARRAY_FAST_GROW_THRESHOLD &&
                            (uint64_t)old_capacity <= max_elems / FREAK_ARRAY_FAST_GROW_FACTOR)
        ? old_capacity * FREAK_ARRAY_FAST_GROW_FACTOR
        : old_capacity * 2;
    if (new_capacity <= old_capacity || (uint64_t)new_capacity > SIZE_MAX / sizeof(freak_word)) {
        fprintf(stderr, "FREAK: array element capacity is too large\n");
        exit(1);
    }

    freak_word* grown = (freak_word*)realloc(
        array->data,
        (size_t)new_capacity * sizeof(freak_word)
    );
    if (!grown) {
        fprintf(stderr, "FREAK: out of memory growing array\n");
        exit(1);
    }

    array->data = grown;
    array->capacity = new_capacity;
}

static void freak_array_push_transferred(int64_t handle, freak_word item) {
    int64_t slot = freak_array_slot_for_handle(handle);
    if (slot < 0) return;
    freak_dyn_array* a = &freak_arrays[slot];
    if (a->length >= a->capacity) {
        freak_array_reserve_elements(a);
    }
    a->data[a->length++] = item;
}

void freak_array_push(int64_t handle, freak_word item) {
    int64_t slot = freak_array_slot_for_handle(handle);
    if (slot < 0) return;
    /* Ordinary inputs are borrowed; snapshot arrays need an independent copy.
       Clone before growth so array_get aliases remain safe across realloc. */
    if (freak_arrays[slot].owns_elements) item = freak_word_clone(item);
    freak_array_push_transferred(handle, item);
}

void freak_array_push_owned(int64_t handle, freak_word item) {
    int64_t slot = freak_array_slot_for_handle(handle);
    if (slot < 0) {
        freak_word_release_owned(&item);
        return;
    }
    freak_dyn_array* a = &freak_arrays[slot];
    if (a->length >= a->capacity) {
        freak_array_reserve_elements(a);
    }
    a->data[a->length++] = item;
}

freak_word freak_array_get(int64_t handle, int64_t index) {
    int64_t slot = freak_array_slot_for_handle(handle);
    if (slot < 0) return freak_word_lit_sized("", 0);
    freak_dyn_array* a = &freak_arrays[slot];
    if ((uint64_t)index >= (uint64_t)a->length) return freak_word_lit_sized("", 0);
    return a->data[index];
}

int64_t freak_array_get_int(int64_t handle, int64_t index) {
    int64_t slot = freak_array_slot_for_handle(handle);
    if (slot < 0) return 0;
    freak_dyn_array* a = &freak_arrays[slot];
    if ((uint64_t)index >= (uint64_t)a->length) return 0;
    if (index >= a->ints_capacity) {
        /* Cover every current element at once. The element capacity already
           passed the SIZE_MAX check for a wider element type. */
        int64_t* grown = (int64_t*)realloc(a->ints, (size_t)a->capacity * sizeof(int64_t));
        if (!grown) return freak_word_to_int(a->data[index]);
        for (int64_t i = a->ints_capacity; i < a->capacity; ++i) grown[i] = FREAK_ARRAY_INT_UNKNOWN;
        a->ints = grown;
        a->ints_capacity = a->capacity;
    }
    if (a->ints[index] == FREAK_ARRAY_INT_UNKNOWN) a->ints[index] = freak_word_to_int(a->data[index]);
    return a->ints[index];
}

int64_t freak_array_len(int64_t handle) {
    int64_t slot = freak_array_slot_for_handle(handle);
    if (slot < 0) return 0;
    return freak_arrays[slot].length;
}

void freak_array_set(int64_t handle, int64_t index, freak_word item) {
    int64_t slot = freak_array_slot_for_handle(handle);
    if (slot < 0) return;
    freak_dyn_array* a = &freak_arrays[slot];
    if (index < 0 || index >= a->length) {
        fprintf(stderr, "FREAK: array_set index %lld out of bounds (len %lld)\n",
                (long long)index, (long long)a->length);
        exit(1);
    }
    if (index < a->ints_capacity) a->ints[index] = FREAK_ARRAY_INT_UNKNOWN;
    if (a->owns_elements) {
        /* Clone before releasing the old value, including same-array aliases. */
        freak_word_replace_owned(&a->data[index], freak_word_clone(item));
    } else {
        a->data[index] = item;
    }
}

void freak_array_set_owned(int64_t handle, int64_t index, freak_word item) {
    int64_t slot = freak_array_slot_for_handle(handle);
    if (slot < 0) {
        freak_word_release_owned(&item);
        return;
    }
    freak_dyn_array* a = &freak_arrays[slot];
    if (index < 0 || index >= a->length) {
        fprintf(stderr, "FREAK: array_set index %lld out of bounds (len %lld)\n",
                (long long)index, (long long)a->length);
        exit(1);
    }
    if (index < a->ints_capacity) a->ints[index] = FREAK_ARRAY_INT_UNKNOWN;
    freak_word_replace_owned(&a->data[index], item);
}

void freak_array_release(int64_t handle) {
    int64_t slot = freak_array_slot_for_handle(handle);
    if (slot < 0) return;
    freak_dyn_array* a = &freak_arrays[slot];
    if (a->owns_elements) {
        for (int64_t i = 0; i < a->length; ++i) freak_word_release_owned(&a->data[i]);
    }
    free(a->data);
    free(a->ints);
    a->data = NULL;
    a->ints = NULL;
    a->ints_capacity = 0;
    a->length = 0;
    a->capacity = 0;
    a->in_use = false;
    a->owns_elements = false;
    freak_array_live_count -= 1;
    if (a->generation >= FREAK_ARRAY_GENERATION_MAX) {
        a->next_free = -1;
        return;
    }
    a->next_free = freak_array_free_head;
    freak_array_free_head = slot;
}

void freak_array_release_owned(int64_t handle) {
    int64_t slot = freak_array_slot_for_handle(handle);
    if (slot < 0) return;
    freak_dyn_array* a = &freak_arrays[slot];
    if (!a->owns_elements) {
        for (int64_t i = 0; i < a->length; ++i) freak_word_release_owned(&a->data[i]);
    }
    freak_array_release(handle);
}

static freak_word freak_word_join_impl(int64_t handle, bool release_elements) {
    int64_t slot = freak_array_slot_for_handle(handle);
    if (slot < 0) {
        return freak_word_lit("");
    }

    freak_dyn_array* a = &freak_arrays[slot];
    size_t total = 0;
    for (int64_t index = 0; index < a->length; index++) {
        size_t part_length = a->data[index].length;
        if (part_length > SIZE_MAX - total - 1) {
            fprintf(stderr, "FREAK: joined word is too large\n");
            exit(1);
        }
        total += part_length;
    }

    char* joined = (char*)malloc(total + 1);
    if (!joined) {
        fprintf(stderr, "FREAK: out of memory joining words\n");
        exit(1);
    }

    size_t offset = 0;
    for (int64_t index = 0; index < a->length; index++) {
        freak_word part = a->data[index];
        if (part.length > 0) {
            memcpy(joined + offset, part.data, part.length);
            offset += part.length;
        }
    }
    joined[total] = '\0';
    freak_word result = freak_word_own(joined, total);
    if (release_elements) {
        freak_array_release_owned(handle);
    } else {
        freak_array_release(handle);
    }
    return result;
}

freak_word freak_word_join(int64_t handle) {
    return freak_word_join_impl(handle, false);
}

freak_word freak_word_join_owned(int64_t handle) {
    return freak_word_join_impl(handle, true);
}

/* ── TCP Socket primitives ─────────────────────────── */

#ifdef _WIN32
static int freak_wsa_inited = 0;
static void freak_wsa_init(void) {
    if (!freak_wsa_inited) {
        WSADATA wsa;
        WSAStartup(MAKEWORD(2,2), &wsa);
        freak_wsa_inited = 1;
    }
}
#else
#include <sys/socket.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <arpa/inet.h>
#include <netdb.h>
#endif

/* Managed TCP sockets ------------------------------------------------ */

enum {
    FREAK_TCP_SOCKET_OK = FREAK_TCP_SOCKET_STATUS_OK,
    FREAK_TCP_SOCKET_INVALID_ARGUMENT = FREAK_TCP_SOCKET_STATUS_INVALID_ARGUMENT,
    FREAK_TCP_SOCKET_RESOLVE_FAILED = FREAK_TCP_SOCKET_STATUS_RESOLVE_FAILED,
    FREAK_TCP_SOCKET_OPEN_FAILED = FREAK_TCP_SOCKET_STATUS_OPEN_FAILED,
    FREAK_TCP_SOCKET_CONNECT_FAILED = FREAK_TCP_SOCKET_STATUS_CONNECT_FAILED,
    FREAK_TCP_SOCKET_BIND_FAILED = FREAK_TCP_SOCKET_STATUS_BIND_FAILED,
    FREAK_TCP_SOCKET_LISTEN_FAILED = FREAK_TCP_SOCKET_STATUS_LISTEN_FAILED,
    FREAK_TCP_SOCKET_ACCEPT_FAILED = FREAK_TCP_SOCKET_STATUS_ACCEPT_FAILED,
    FREAK_TCP_SOCKET_IO_FAILED = FREAK_TCP_SOCKET_STATUS_IO_FAILED,
    FREAK_TCP_SOCKET_WRONG_ROLE = FREAK_TCP_SOCKET_STATUS_WRONG_ROLE,
    FREAK_TCP_SOCKET_TIMED_OUT = FREAK_TCP_SOCKET_STATUS_TIMED_OUT
};

enum {
    FREAK_TCP_SOCKET_ROLE_FAILED = 0,
    FREAK_TCP_SOCKET_ROLE_STREAM = 1,
    FREAK_TCP_SOCKET_ROLE_LISTENER = 2
};

#ifdef _WIN32
typedef SOCKET freak_native_socket;
#define FREAK_INVALID_NATIVE_SOCKET INVALID_SOCKET
#else
typedef int freak_native_socket;
#define FREAK_INVALID_NATIVE_SOCKET (-1)
#endif

typedef struct {
    freak_native_socket native_socket;
    int64_t next_free;
    uint32_t generation;
    int status;
    int role;
    bool eof;
    bool in_use;
    int64_t receive_timeout_ms; /* as set by set_timeout; 0 = none */
    int64_t send_timeout_ms;
} freak_tcp_socket_record;

static freak_tcp_socket_record* freak_tcp_sockets = NULL;
static int64_t freak_tcp_socket_count = 0;
static int64_t freak_tcp_socket_table_capacity = 0;
static int64_t freak_tcp_socket_free_head = -1;
static size_t freak_tcp_socket_live_count = 0;

#define FREAK_TCP_SOCKET_DOMAIN_MASK UINT64_C(0xf000000000000000)
#define FREAK_TCP_SOCKET_HANDLE_DOMAIN UINT64_C(0xc000000000000000)
#define FREAK_TCP_SOCKET_GENERATION_MAX FREAK_HANDLE_GENERATION_MAX

static void freak_tcp_socket_native_close(freak_native_socket socket_value) {
    if (socket_value == FREAK_INVALID_NATIVE_SOCKET) return;
    /* Oni parked on this socket wake up and see it gone; its poller
       registration is forgotten before the number can be reused. */
    freak_oni_socket_closing((uint64_t)socket_value);
#ifdef _WIN32
    closesocket(socket_value);
#else
    close(socket_value);
#endif
}

#if defined(FREAK_C_RUNTIME_OWNERSHIP_AUDIT) || defined(FREAK_RUNTIME_OWNERSHIP_AUDIT)
static bool freak_tcp_socket_ownership_audit_registered = false;

static void freak_tcp_socket_ownership_audit_at_exit(void) {
    if (freak_tcp_socket_live_count != 0) {
        freak_word_foundation_audit_emit();
        fprintf(stderr,
                "FREAK: TCP socket ownership audit found %llu live socket(s)\n",
                (unsigned long long)freak_tcp_socket_live_count);
        fflush(stderr);
        _Exit(89);
    }
}

static void freak_tcp_socket_ownership_audit_ensure_registered(void) {
    if (freak_tcp_socket_ownership_audit_registered) return;
    if (atexit(freak_tcp_socket_ownership_audit_at_exit) != 0) {
        fprintf(stderr, "FREAK: could not register TCP socket ownership audit\n");
        exit(1);
    }
    freak_tcp_socket_ownership_audit_registered = true;
}
#else
static void freak_tcp_socket_ownership_audit_ensure_registered(void) {}
#endif

static void freak_tcp_socket_fail(const char* message) {
    freak_word_foundation_audit_emit();
    fprintf(stderr, "FREAK: %s\n", message);
    exit(1);
}

static int64_t freak_tcp_socket_make_handle(int64_t slot, uint32_t generation) {
    return (int64_t)(
        FREAK_TCP_SOCKET_HANDLE_DOMAIN |
        ((uint64_t)generation << 32) |
        (uint64_t)(uint32_t)slot);
}

static int64_t freak_tcp_socket_slot_for_handle(int64_t handle) {
    uint64_t raw = (uint64_t)handle;
    if ((raw & FREAK_TCP_SOCKET_DOMAIN_MASK) != FREAK_TCP_SOCKET_HANDLE_DOMAIN) {
        return -1;
    }
    int64_t slot = (int64_t)(uint32_t)(raw & UINT64_C(0xffffffff));
    uint32_t generation =
        (uint32_t)(raw >> 32) & FREAK_TCP_SOCKET_GENERATION_MAX;
    if (slot < 0 || slot >= freak_tcp_socket_count) return -1;
    freak_tcp_socket_record* socket_record = &freak_tcp_sockets[slot];
    if (!socket_record->in_use || socket_record->generation != generation) return -1;
    return slot;
}

/* NULL when the handle is stale (for example, closed while an oni was parked on it). */
static freak_tcp_socket_record* freak_tcp_socket_lookup(int64_t handle) {
    int64_t slot = freak_tcp_socket_slot_for_handle(handle);
    return slot < 0 ? NULL : &freak_tcp_sockets[slot];
}

static freak_tcp_socket_record* freak_tcp_socket_require(
        int64_t handle, const char* operation) {
    int64_t slot = freak_tcp_socket_slot_for_handle(handle);
    if (slot < 0) {
        fprintf(stderr,
                "FREAK: invalid or stale TCP socket handle in %s\n",
                operation);
        exit(1);
    }
    return &freak_tcp_sockets[slot];
}

static void freak_tcp_socket_reserve_handle(void) {
    if (freak_tcp_socket_count < freak_tcp_socket_table_capacity) return;
    int64_t old_capacity = freak_tcp_socket_table_capacity;
    if (old_capacity > INT64_MAX / 2) {
        freak_tcp_socket_fail("TCP socket handle table is too large");
    }
    int64_t new_capacity = old_capacity == 0 ? 64 : old_capacity * 2;
    if (new_capacity <= old_capacity ||
            (uint64_t)new_capacity > SIZE_MAX / sizeof(freak_tcp_socket_record)) {
        freak_tcp_socket_fail("TCP socket handle table is too large");
    }
    freak_tcp_socket_record* grown = (freak_tcp_socket_record*)realloc(
        freak_tcp_sockets,
        (size_t)new_capacity * sizeof(freak_tcp_socket_record));
    if (!grown) freak_tcp_socket_fail("out of memory growing TCP socket handle table");
    memset(
        grown + old_capacity,
        0,
        (size_t)(new_capacity - old_capacity) * sizeof(freak_tcp_socket_record));
    freak_tcp_sockets = grown;
    freak_tcp_socket_table_capacity = new_capacity;
}

static int64_t freak_tcp_socket_create(int initial_status) {
    int64_t slot = freak_tcp_socket_free_head;
    if (slot >= 0) {
        freak_tcp_socket_free_head = freak_tcp_sockets[slot].next_free;
        freak_tcp_sockets[slot].generation += 1;
    } else {
        freak_tcp_socket_reserve_handle();
        slot = freak_tcp_socket_count++;
        if ((uint64_t)slot > UINT32_MAX) {
            freak_tcp_socket_fail("TCP socket handle table exhausted");
        }
        freak_tcp_sockets[slot].generation = 1;
    }
    freak_tcp_socket_record* socket_record = &freak_tcp_sockets[slot];
    socket_record->native_socket = FREAK_INVALID_NATIVE_SOCKET;
    socket_record->next_free = -1;
    socket_record->status = initial_status;
    socket_record->role = FREAK_TCP_SOCKET_ROLE_FAILED;
    socket_record->eof = false;
    socket_record->in_use = true;
    socket_record->receive_timeout_ms = 0;
    socket_record->send_timeout_ms = 0;
    freak_tcp_socket_ownership_audit_ensure_registered();
    freak_tcp_socket_live_count += 1;
    return freak_tcp_socket_make_handle(slot, socket_record->generation);
}

static void freak_tcp_socket_set_error(
        freak_tcp_socket_record* socket_record, int status) {
    if (socket_record->status == FREAK_TCP_SOCKET_OK) socket_record->status = status;
}

static char* freak_tcp_socket_host_copy(freak_word host) {
    if (host.length == SIZE_MAX) return NULL;
    if (host.length > 0 && !host.data) return NULL;
    if (host.length > 0 && memchr(host.data, '\0', host.length) != NULL) return NULL;
    char* copy = (char*)malloc(host.length + 1);
    if (!copy) freak_tcp_socket_fail("out of memory copying TCP host");
    if (host.length > 0) memcpy(copy, host.data, host.length);
    copy[host.length] = '\0';
    return copy;
}

static bool freak_tcp_socket_error_is_interrupted(void) {
#ifdef _WIN32
    return WSAGetLastError() == WSAEINTR;
#else
    return errno == EINTR;
#endif
}

static bool freak_tcp_socket_error_is_timeout(void) {
#ifdef _WIN32
    int error = WSAGetLastError();
    return error == WSAETIMEDOUT || error == WSAEWOULDBLOCK;
#else
    return errno == EAGAIN || errno == EWOULDBLOCK || errno == ETIMEDOUT;
#endif
}

static bool freak_tcp_socket_error_would_block(void) {
#ifdef _WIN32
    return WSAGetLastError() == WSAEWOULDBLOCK;
#else
    return errno == EAGAIN || errno == EWOULDBLOCK || errno == EINPROGRESS;
#endif
}

static void freak_tcp_socket_set_blocking(freak_native_socket socket_value, bool blocking) {
#ifdef _WIN32
    u_long mode = blocking ? 0 : 1;
    (void)ioctlsocket(socket_value, FIONBIO, &mode);
#else
    int flags = fcntl(socket_value, F_GETFL, 0);
    if (flags < 0) return;
    (void)fcntl(socket_value, F_SETFL, blocking ? (flags & ~O_NONBLOCK) : (flags | O_NONBLOCK));
#endif
}

/* One recv; nonblocking when an oni asks (MSG_DONTWAIT, or FIONBIO on Windows). */
static int freak_tcp_socket_recv_now(
        freak_native_socket socket_value, char* data, int count, bool nonblocking) {
#ifdef _WIN32
    if (!nonblocking) return recv(socket_value, data, count, 0);
    freak_tcp_socket_set_blocking(socket_value, false);
    int received = recv(socket_value, data, count, 0);
    int error = WSAGetLastError();
    freak_tcp_socket_set_blocking(socket_value, true);
    WSASetLastError(error);
    return received;
#else
    return (int)recv(socket_value, data, (size_t)count, nonblocking ? MSG_DONTWAIT : 0);
#endif
}

/* Inside an oni: park until the socket is ready. 1 ready; 0 the socket's
   own timeout passed (callers mark the socket timed out, as a blocking call
   would); -1 only this oni must stop (cancelled, curfew, socket closed), so
   the socket itself keeps its status for the other oni sharing it. */
static int freak_tcp_socket_oni_wait(
        freak_native_socket socket_value, bool for_write, int64_t timeout_ms) {
    return freak_oni_wait_socket((uint64_t)socket_value, for_write, timeout_ms);
}

static void freak_tcp_socket_configure_no_sigpipe(freak_native_socket socket_value) {
#if defined(SO_NOSIGPIPE)
    int enabled = 1;
    (void)setsockopt(
        socket_value, SOL_SOCKET, SO_NOSIGPIPE,
        (const char*)&enabled, (socklen_t)sizeof(enabled));
#else
    (void)socket_value;
#endif
}

/* Has a nonblocking connect finished? 1 connected, -1 failed, 0 still in
   progress. Winsock's getpeername succeeds while the handshake is still
   running, so Windows asks select: writable = connected, except = failed. */
static int freak_tcp_socket_connect_progress(freak_native_socket socket_value) {
#ifdef _WIN32
    fd_set writable;
    fd_set failed;
    FD_ZERO(&writable);
    FD_ZERO(&failed);
    FD_SET(socket_value, &writable);
    FD_SET(socket_value, &failed);
    struct timeval now = {0, 0};
    int ready = select(0, NULL, &writable, &failed, &now);
    if (ready == SOCKET_ERROR) return -1;
    if (FD_ISSET(socket_value, &failed)) return -1;
    if (FD_ISSET(socket_value, &writable)) return 1;
    return 0;
#else
    struct sockaddr_storage peer;
    socklen_t peer_length = (socklen_t)sizeof(peer);
    return getpeername(socket_value, (struct sockaddr*)&peer, &peer_length) == 0 ? 1 : 0;
#endif
}

/* Client streams send each request as soon as it is written, as libpq and
   Go's net package do: with Nagle on, a second small write waits for the
   peer's delayed ACK (about 40 ms on Linux) when the peer has nothing to
   answer yet, e.g. a pipelined batch before its Sync. */
static void freak_tcp_socket_configure_no_delay(freak_native_socket socket_value) {
#if defined(TCP_NODELAY)
    int enabled = 1;
    (void)setsockopt(
        socket_value, IPPROTO_TCP, TCP_NODELAY,
        (const char*)&enabled, (socklen_t)sizeof(enabled));
#else
    (void)socket_value;
#endif
}

static int freak_tcp_socket_send_flags(void) {
#ifdef MSG_NOSIGNAL
    return MSG_NOSIGNAL;
#else
    return 0;
#endif
}

freak_tcp_socket_handle freak_tcp_socket_connect(freak_word host, int64_t port) {
    int64_t handle = freak_tcp_socket_create(FREAK_TCP_SOCKET_OK);
    freak_tcp_socket_record* socket_record =
        freak_tcp_socket_require(handle, "connect result");
    if (port <= 0 || port > 65535 || host.length == 0) {
        socket_record->status = FREAK_TCP_SOCKET_INVALID_ARGUMENT;
        return handle;
    }
    char* host_text = freak_tcp_socket_host_copy(host);
    if (!host_text) {
        socket_record->status = FREAK_TCP_SOCKET_INVALID_ARGUMENT;
        return handle;
    }
#ifdef _WIN32
    freak_wsa_init();
#endif
    char port_text[16];
    snprintf(port_text, sizeof(port_text), "%lld", (long long)port);
    struct addrinfo hints;
    struct addrinfo* addresses = NULL;
    memset(&hints, 0, sizeof(hints));
    hints.ai_family = AF_UNSPEC;
    hints.ai_socktype = SOCK_STREAM;
    hints.ai_protocol = IPPROTO_TCP;
    if (getaddrinfo(host_text, port_text, &hints, &addresses) != 0) {
        free(host_text);
        socket_record->status = FREAK_TCP_SOCKET_RESOLVE_FAILED;
        return handle;
    }
    free(host_text);
    bool opened = false;
    bool stopped = false; /* the oni was cancelled or hit its curfew mid-connect */
    for (struct addrinfo* address = addresses; address && !stopped; address = address->ai_next) {
        freak_native_socket native_socket = socket(
            address->ai_family, address->ai_socktype, address->ai_protocol);
        if (native_socket == FREAK_INVALID_NATIVE_SOCKET) continue;
        opened = true;
        freak_tcp_socket_configure_no_sigpipe(native_socket);
        if (freak_oni_hooked()) {
            /* Inside an oni: connect without blocking the parade. */
            freak_tcp_socket_set_blocking(native_socket, false);
            bool connected =
                connect(native_socket, address->ai_addr, (int)address->ai_addrlen) == 0;
            if (!connected && freak_tcp_socket_error_would_block()) {
                /* An explicit wake can end the park early: only a peer
                   address proves the connection finished. */
#ifdef _WIN32
                /* WSAPoll before Windows 10 2004 never reports a refused
                   connect, so wait in slices and ask SO_ERROR each time. */
                const int64_t slice_ms = 100;
#else
                const int64_t slice_ms = 0;
#endif
                for (;;) {
                    int woke = freak_tcp_socket_oni_wait(native_socket, true, slice_ms);
                    if (woke < 0 || (woke == 0 && freak_oni_must_stop())) {
                        stopped = true; /* do not dial the next address */
                        break;
                    }
                    if (woke == 0 && slice_ms == 0) break;
                    int error = 0;
                    socklen_t error_length = (socklen_t)sizeof(error);
                    if (getsockopt(native_socket, SOL_SOCKET, SO_ERROR,
                                   (char*)&error, &error_length) != 0 || error != 0) break;
                    int progress = freak_tcp_socket_connect_progress(native_socket);
                    if (progress < 0) break;
                    if (progress > 0) {
                        connected = true;
                        break;
                    }
                }
            }
            freak_tcp_socket_set_blocking(native_socket, true);
            socket_record = freak_tcp_socket_require(handle, "connect result");
            if (connected) {
                freak_tcp_socket_configure_no_delay(native_socket);
                socket_record->native_socket = native_socket;
                socket_record->role = FREAK_TCP_SOCKET_ROLE_STREAM;
                break;
            }
            freak_tcp_socket_native_close(native_socket);
            continue;
        }
        if (connect(native_socket, address->ai_addr, (int)address->ai_addrlen) == 0) {
            freak_tcp_socket_configure_no_delay(native_socket);
            socket_record->native_socket = native_socket;
            socket_record->role = FREAK_TCP_SOCKET_ROLE_STREAM;
            break;
        }
        freak_tcp_socket_native_close(native_socket);
    }
    freeaddrinfo(addresses);
    if (socket_record->role != FREAK_TCP_SOCKET_ROLE_STREAM) {
        socket_record->status = opened
            ? FREAK_TCP_SOCKET_CONNECT_FAILED : FREAK_TCP_SOCKET_OPEN_FAILED;
    }
    return handle;
}

freak_tcp_socket_handle freak_tcp_socket_listen(
        freak_word host, int64_t port, int64_t backlog) {
    int64_t handle = freak_tcp_socket_create(FREAK_TCP_SOCKET_OK);
    freak_tcp_socket_record* socket_record =
        freak_tcp_socket_require(handle, "listen result");
    if (port < 0 || port > 65535 || backlog <= 0) {
        socket_record->status = FREAK_TCP_SOCKET_INVALID_ARGUMENT;
        return handle;
    }
    char* host_text = freak_tcp_socket_host_copy(host);
    if (!host_text) {
        socket_record->status = FREAK_TCP_SOCKET_INVALID_ARGUMENT;
        return handle;
    }
#ifdef _WIN32
    freak_wsa_init();
#endif
    char port_text[16];
    snprintf(port_text, sizeof(port_text), "%lld", (long long)port);
    struct addrinfo hints;
    struct addrinfo* addresses = NULL;
    memset(&hints, 0, sizeof(hints));
    hints.ai_family = AF_UNSPEC;
    hints.ai_socktype = SOCK_STREAM;
    hints.ai_protocol = IPPROTO_TCP;
    hints.ai_flags = AI_PASSIVE;
    const char* node = host.length == 0 ? NULL : host_text;
    if (getaddrinfo(node, port_text, &hints, &addresses) != 0) {
        free(host_text);
        socket_record->status = FREAK_TCP_SOCKET_RESOLVE_FAILED;
        return handle;
    }
    free(host_text);
    int native_backlog = backlog > SOMAXCONN ? SOMAXCONN : (int)backlog;
    bool opened = false;
    bool bound = false;
    for (struct addrinfo* address = addresses; address; address = address->ai_next) {
        freak_native_socket native_socket = socket(
            address->ai_family, address->ai_socktype, address->ai_protocol);
        if (native_socket == FREAK_INVALID_NATIVE_SOCKET) continue;
        opened = true;
#ifdef _WIN32
        int exclusive = 1;
        if (setsockopt(
                native_socket, SOL_SOCKET, SO_EXCLUSIVEADDRUSE,
                (const char*)&exclusive, (int)sizeof(exclusive)) != 0) {
            freak_tcp_socket_native_close(native_socket);
            continue;
        }
#else
        int reuse = 1;
        (void)setsockopt(
            native_socket, SOL_SOCKET, SO_REUSEADDR,
            (const char*)&reuse, (socklen_t)sizeof(reuse));
#endif
        freak_tcp_socket_configure_no_sigpipe(native_socket);
        if (bind(native_socket, address->ai_addr, (int)address->ai_addrlen) != 0) {
            freak_tcp_socket_native_close(native_socket);
            continue;
        }
        bound = true;
        if (listen(native_socket, native_backlog) != 0) {
            freak_tcp_socket_native_close(native_socket);
            continue;
        }
        socket_record->native_socket = native_socket;
        socket_record->role = FREAK_TCP_SOCKET_ROLE_LISTENER;
        break;
    }
    freeaddrinfo(addresses);
    if (socket_record->role != FREAK_TCP_SOCKET_ROLE_LISTENER) {
        socket_record->status = !opened
            ? FREAK_TCP_SOCKET_OPEN_FAILED
            : (!bound ? FREAK_TCP_SOCKET_BIND_FAILED : FREAK_TCP_SOCKET_LISTEN_FAILED);
    }
    return handle;
}

freak_tcp_socket_handle freak_tcp_socket_accept(freak_tcp_socket_handle listener) {
    freak_tcp_socket_record* listener_record =
        freak_tcp_socket_require(listener, "accept");
    if (listener_record->status != FREAK_TCP_SOCKET_OK) {
        return freak_tcp_socket_create(listener_record->status);
    }
    if (listener_record->role != FREAK_TCP_SOCKET_ROLE_LISTENER) {
        return freak_tcp_socket_create(FREAK_TCP_SOCKET_WRONG_ROLE);
    }
    freak_native_socket accepted;
    int oni_failure = 0;
    if (freak_oni_hooked()) {
        /* Inside an oni: try a nonblocking accept first and park only while
           nobody is waiting (edge-triggered epoll relies on this order).
           Fetch the record again after every park. */
        int64_t deadline = listener_record->receive_timeout_ms > 0
            ? freak_time_monotonic_ns() / 1000000 + listener_record->receive_timeout_ms : 0;
        for (;;) {
            freak_tcp_socket_set_blocking(listener_record->native_socket, false);
            do {
                accepted = accept(listener_record->native_socket, NULL, NULL);
            } while (accepted == FREAK_INVALID_NATIVE_SOCKET &&
                     freak_tcp_socket_error_is_interrupted());
            bool would_block = accepted == FREAK_INVALID_NATIVE_SOCKET &&
                freak_tcp_socket_error_would_block();
            /* classify now: restoring the mode may overwrite the error */
            if (accepted == FREAK_INVALID_NATIVE_SOCKET && !would_block) {
                oni_failure = freak_tcp_socket_error_is_timeout()
                    ? FREAK_TCP_SOCKET_TIMED_OUT : FREAK_TCP_SOCKET_ACCEPT_FAILED;
            }
            freak_tcp_socket_set_blocking(listener_record->native_socket, true);
            if (accepted != FREAK_INVALID_NATIVE_SOCKET) {
                /* BSD and Windows hand the nonblocking flag to the new socket */
                freak_tcp_socket_set_blocking(accepted, true);
                break;
            }
            if (!would_block) break;
            int64_t wait_ms = 0;
            if (deadline != 0) {
                wait_ms = deadline - freak_time_monotonic_ns() / 1000000;
                if (wait_ms <= 0) wait_ms = -1;
            }
            int ready = wait_ms >= 0 ? freak_tcp_socket_oni_wait(
                listener_record->native_socket, false, wait_ms) : 0;
            listener_record = freak_tcp_socket_lookup(listener);
            if (!listener_record) return freak_tcp_socket_create(FREAK_TCP_SOCKET_ACCEPT_FAILED);
            if (ready < 0) return freak_tcp_socket_create(FREAK_TCP_SOCKET_TIMED_OUT);
            if (ready == 0) {
                freak_tcp_socket_set_error(listener_record, FREAK_TCP_SOCKET_TIMED_OUT);
                return freak_tcp_socket_create(FREAK_TCP_SOCKET_TIMED_OUT);
            }
            if (listener_record->status != FREAK_TCP_SOCKET_OK) {
                return freak_tcp_socket_create(listener_record->status);
            }
        }
    } else do {
        accepted = accept(listener_record->native_socket, NULL, NULL);
    } while (accepted == FREAK_INVALID_NATIVE_SOCKET &&
             freak_tcp_socket_error_is_interrupted());
    if (accepted == FREAK_INVALID_NATIVE_SOCKET) {
        int status = oni_failure != 0 ? oni_failure
            : freak_tcp_socket_error_is_timeout()
            ? FREAK_TCP_SOCKET_TIMED_OUT : FREAK_TCP_SOCKET_ACCEPT_FAILED;
        freak_tcp_socket_set_error(listener_record, status);
        return freak_tcp_socket_create(status);
    }
    freak_tcp_socket_configure_no_sigpipe(accepted);
    int64_t result = freak_tcp_socket_create(FREAK_TCP_SOCKET_OK);
    freak_tcp_socket_record* result_record =
        freak_tcp_socket_require(result, "accept result");
    result_record->native_socket = accepted;
    result_record->role = FREAK_TCP_SOCKET_ROLE_STREAM;
    /* the accepted socket inherits the listener's kernel timeouts; mirror them */
    listener_record = freak_tcp_socket_lookup(listener);
    if (listener_record) {
        result_record->receive_timeout_ms = listener_record->receive_timeout_ms;
        result_record->send_timeout_ms = listener_record->send_timeout_ms;
    }
    freak_oni_spend();
    return result;
}

int64_t freak_tcp_socket_status(freak_tcp_socket_handle handle) {
    return freak_tcp_socket_require(handle, "status")->status;
}

bool freak_tcp_socket_eof(freak_tcp_socket_handle handle) {
    return freak_tcp_socket_require(handle, "eof")->eof;
}

int64_t freak_tcp_socket_local_port(freak_tcp_socket_handle handle) {
    freak_tcp_socket_record* socket_record =
        freak_tcp_socket_require(handle, "local_port");
    if (socket_record->status != FREAK_TCP_SOCKET_OK ||
            socket_record->native_socket == FREAK_INVALID_NATIVE_SOCKET) {
        return 0;
    }
    struct sockaddr_storage address;
    socklen_t address_length = (socklen_t)sizeof(address);
    if (getsockname(
            socket_record->native_socket,
            (struct sockaddr*)&address,
            &address_length) != 0) {
        freak_tcp_socket_set_error(socket_record, FREAK_TCP_SOCKET_IO_FAILED);
        return 0;
    }
    if (address.ss_family == AF_INET) {
        return (int64_t)ntohs(((struct sockaddr_in*)&address)->sin_port);
    }
    if (address.ss_family == AF_INET6) {
        return (int64_t)ntohs(((struct sockaddr_in6*)&address)->sin6_port);
    }
    freak_tcp_socket_set_error(socket_record, FREAK_TCP_SOCKET_IO_FAILED);
    return 0;
}

static bool freak_tcp_socket_validate_send(
        freak_tcp_socket_record* socket_record,
        freak_byte_buffer_handle source,
        int64_t offset,
        int64_t count,
        freak_byte_buffer_record** buffer_out) {
    if (socket_record->status != FREAK_TCP_SOCKET_OK) return false;
    if (socket_record->role != FREAK_TCP_SOCKET_ROLE_STREAM) {
        freak_tcp_socket_set_error(socket_record, FREAK_TCP_SOCKET_WRONG_ROLE);
        return false;
    }
    freak_byte_buffer_record* buffer =
        freak_byte_buffer_require(source, "TCP socket send source");
    if (buffer->status != FREAK_BYTE_BUFFER_OK || offset < 0 || count < 0 ||
            (uint64_t)offset > (uint64_t)buffer->length ||
            (uint64_t)count > (uint64_t)buffer->length - (uint64_t)offset) {
        freak_tcp_socket_set_error(socket_record, FREAK_TCP_SOCKET_INVALID_ARGUMENT);
        return false;
    }
    *buffer_out = buffer;
    return true;
}

static int64_t freak_tcp_socket_send_once(
        freak_tcp_socket_record* socket_record,
        const uint8_t* data,
        size_t count) {
    int chunk = count > (size_t)INT_MAX ? INT_MAX : (int)count;
    int sent;
    do {
        sent = send(
            socket_record->native_socket,
            (const char*)data,
            chunk,
            freak_tcp_socket_send_flags());
    } while (sent < 0 && freak_tcp_socket_error_is_interrupted());
    if (sent < 0) {
        freak_tcp_socket_set_error(
            socket_record,
            freak_tcp_socket_error_is_timeout()
                ? FREAK_TCP_SOCKET_TIMED_OUT : FREAK_TCP_SOCKET_IO_FAILED);
        return -1;
    }
    return (int64_t)sent;
}

/* Inside an oni: send without blocking the parade. Records are fetched
   again after every park, because other oni may grow the handle tables. */
static int64_t freak_tcp_socket_oni_send(
        freak_tcp_socket_handle handle,
        freak_byte_buffer_handle source,
        int64_t offset,
        int64_t count,
        bool all) {
    int64_t total = 0;
    int64_t deadline = 0;
    freak_tcp_socket_record* first = freak_tcp_socket_lookup(handle);
    if (!first) return 0;
    freak_byte_buffer_record* checked = NULL;
    /* same verdict as the blocking path, before the first try or any park */
    if (!freak_tcp_socket_validate_send(first, source, offset, count, &checked)) return 0;
    if (first->send_timeout_ms > 0) {
        deadline = freak_time_monotonic_ns() / 1000000 + first->send_timeout_ms;
    }
    while (total < count) {
        freak_tcp_socket_record* socket_record = freak_tcp_socket_lookup(handle);
        if (!socket_record) return total;
        freak_byte_buffer_record* buffer = NULL;
        if (!freak_tcp_socket_validate_send(
                socket_record, source, offset, count, &buffer)) return total;
        size_t remaining = (size_t)(count - total);
        int chunk = remaining > (size_t)INT_MAX ? INT_MAX : (int)remaining;
        const char* data = (const char*)buffer->data + (size_t)offset + (size_t)total;
        int sent;
#ifdef _WIN32
        freak_tcp_socket_set_blocking(socket_record->native_socket, false);
        sent = send(socket_record->native_socket, data, chunk, freak_tcp_socket_send_flags());
        bool would_block = sent < 0 && freak_tcp_socket_error_would_block();
        bool interrupted = sent < 0 && freak_tcp_socket_error_is_interrupted();
        bool timed_out = sent < 0 && !would_block && freak_tcp_socket_error_is_timeout();
        freak_tcp_socket_set_blocking(socket_record->native_socket, true);
#else
        sent = send(socket_record->native_socket, data, chunk,
                    freak_tcp_socket_send_flags() | MSG_DONTWAIT);
        bool would_block = sent < 0 && freak_tcp_socket_error_would_block();
        bool interrupted = sent < 0 && freak_tcp_socket_error_is_interrupted();
        bool timed_out = sent < 0 && !would_block && freak_tcp_socket_error_is_timeout();
#endif
        if (sent > 0) {
            total += sent;
            freak_oni_spend();
            if (!all) return total;
            continue;
        }
        if (sent == 0) return total;
        if (interrupted) continue;
        if (!would_block) {
            freak_tcp_socket_set_error(socket_record, timed_out
                ? FREAK_TCP_SOCKET_TIMED_OUT : FREAK_TCP_SOCKET_IO_FAILED);
            return total;
        }
        int64_t wait_ms = 0;
        if (deadline != 0) {
            wait_ms = deadline - freak_time_monotonic_ns() / 1000000;
            if (wait_ms <= 0) wait_ms = -1;
        }
        int ready = wait_ms >= 0 ? freak_tcp_socket_oni_wait(
            socket_record->native_socket, true, wait_ms) : 0;
        if (ready < 0) return total; /* stopped: the bytes already sent stay counted */
        if (ready == 0) {
            socket_record = freak_tcp_socket_lookup(handle);
            if (socket_record) freak_tcp_socket_set_error(socket_record, FREAK_TCP_SOCKET_TIMED_OUT);
            return total;
        }
    }
    return total;
}

int64_t freak_tcp_socket_send(
        freak_tcp_socket_handle handle,
        freak_byte_buffer_handle source,
        int64_t offset,
        int64_t count) {
    freak_tcp_socket_record* socket_record = freak_tcp_socket_require(handle, "send");
    if (freak_oni_hooked()) return freak_tcp_socket_oni_send(handle, source, offset, count, false);
    freak_byte_buffer_record* buffer = NULL;
    if (!freak_tcp_socket_validate_send(
            socket_record, source, offset, count, &buffer)) return 0;
    if (count == 0) return 0;
    int64_t sent = freak_tcp_socket_send_once(
        socket_record, buffer->data + (size_t)offset, (size_t)count);
    return sent < 0 ? 0 : sent;
}

int64_t freak_tcp_socket_send_all(
        freak_tcp_socket_handle handle,
        freak_byte_buffer_handle source,
        int64_t offset,
        int64_t count) {
    freak_tcp_socket_record* socket_record =
        freak_tcp_socket_require(handle, "send_all");
    if (freak_oni_hooked()) return freak_tcp_socket_oni_send(handle, source, offset, count, true);
    freak_byte_buffer_record* buffer = NULL;
    if (!freak_tcp_socket_validate_send(
            socket_record, source, offset, count, &buffer)) return 0;
    int64_t total = 0;
    while (total < count) {
        int64_t sent = freak_tcp_socket_send_once(
            socket_record,
            buffer->data + (size_t)offset + (size_t)total,
            (size_t)(count - total));
        if (sent <= 0) break;
        total += sent;
    }
    return total;
}

int64_t freak_tcp_socket_receive(
        freak_tcp_socket_handle handle,
        freak_byte_buffer_handle destination,
        int64_t max_bytes) {
    freak_tcp_socket_record* socket_record =
        freak_tcp_socket_require(handle, "receive");
    if (socket_record->status != FREAK_TCP_SOCKET_OK) return 0;
    if (socket_record->role != FREAK_TCP_SOCKET_ROLE_STREAM) {
        freak_tcp_socket_set_error(socket_record, FREAK_TCP_SOCKET_WRONG_ROLE);
        return 0;
    }
    if (max_bytes <= 0) {
        freak_tcp_socket_set_error(socket_record, FREAK_TCP_SOCKET_INVALID_ARGUMENT);
        return 0;
    }
    freak_byte_buffer_record* buffer =
        freak_byte_buffer_require(destination, "TCP socket receive destination");
    if (buffer->status != FREAK_BYTE_BUFFER_OK) {
        freak_tcp_socket_set_error(socket_record, FREAK_TCP_SOCKET_INVALID_ARGUMENT);
        return 0;
    }
    if (socket_record->eof) return 0;
    size_t requested = (uint64_t)max_bytes > (uint64_t)INT_MAX
        ? (size_t)INT_MAX : (size_t)max_bytes;
    if (!freak_byte_buffer_ensure_append(buffer, requested)) {
        freak_tcp_socket_set_error(socket_record, FREAK_TCP_SOCKET_INVALID_ARGUMENT);
        return 0;
    }
    int received;
    /* Inside an oni: read without blocking and park only when nothing is
       there (edge-triggered epoll relies on this order). The records can
       move while parked, so fetch them again before retrying. */
    bool oni_read = freak_oni_hooked();
    int64_t oni_deadline = 0;
    if (oni_read && socket_record->receive_timeout_ms > 0) {
        oni_deadline = freak_time_monotonic_ns() / 1000000 + socket_record->receive_timeout_ms;
    }
    for (;;) {
        do {
            received = freak_tcp_socket_recv_now(
                socket_record->native_socket,
                (char*)buffer->data + buffer->length,
                (int)requested,
                oni_read);
        } while (received < 0 && freak_tcp_socket_error_is_interrupted());
        if (!(oni_read && received < 0 && freak_tcp_socket_error_would_block())) break;
        int64_t wait_ms = 0;
        if (oni_deadline != 0) {
            wait_ms = oni_deadline - freak_time_monotonic_ns() / 1000000;
            if (wait_ms <= 0) wait_ms = -1;
        }
        int ready = wait_ms >= 0 ? freak_tcp_socket_oni_wait(
            socket_record->native_socket, false, wait_ms) : 0;
        socket_record = freak_tcp_socket_lookup(handle);
        if (!socket_record) return 0;
        if (ready < 0) return 0;
        if (ready == 0) {
            freak_tcp_socket_set_error(socket_record, FREAK_TCP_SOCKET_TIMED_OUT);
            return 0;
        }
        if (socket_record->status != FREAK_TCP_SOCKET_OK || socket_record->eof) return 0;
        buffer = freak_byte_buffer_require(destination, "TCP socket receive destination");
        if (buffer->status != FREAK_BYTE_BUFFER_OK ||
                !freak_byte_buffer_ensure_append(buffer, requested)) {
            freak_tcp_socket_set_error(socket_record, FREAK_TCP_SOCKET_INVALID_ARGUMENT);
            return 0;
        }
    }
    if (received == 0) {
        socket_record->eof = true;
        return 0;
    }
    if (received < 0) {
        freak_tcp_socket_set_error(
            socket_record,
            freak_tcp_socket_error_is_timeout()
                ? FREAK_TCP_SOCKET_TIMED_OUT : FREAK_TCP_SOCKET_IO_FAILED);
        return 0;
    }
    buffer->length += (size_t)received;
    freak_oni_spend(); /* records may move after this: nothing below touches them */
    return (int64_t)received;
}

void freak_tcp_socket_set_timeout(
        freak_tcp_socket_handle handle, int64_t receive_ms, int64_t send_ms) {
    freak_tcp_socket_record* socket_record =
        freak_tcp_socket_require(handle, "set_timeout");
    if (socket_record->status != FREAK_TCP_SOCKET_OK) return;
    if (socket_record->role == FREAK_TCP_SOCKET_ROLE_FAILED ||
            receive_ms < 0 || send_ms < 0 ||
            receive_ms > INT_MAX || send_ms > INT_MAX) {
        freak_tcp_socket_set_error(socket_record, FREAK_TCP_SOCKET_INVALID_ARGUMENT);
        return;
    }
#ifdef _WIN32
    DWORD receive_timeout = (DWORD)receive_ms;
    DWORD send_timeout = (DWORD)send_ms;
    int receive_result = setsockopt(
        socket_record->native_socket, SOL_SOCKET, SO_RCVTIMEO,
        (const char*)&receive_timeout, (int)sizeof(receive_timeout));
    int send_result = setsockopt(
        socket_record->native_socket, SOL_SOCKET, SO_SNDTIMEO,
        (const char*)&send_timeout, (int)sizeof(send_timeout));
#else
    struct timeval receive_timeout;
    receive_timeout.tv_sec = (time_t)(receive_ms / 1000);
    receive_timeout.tv_usec = (suseconds_t)((receive_ms % 1000) * 1000);
    struct timeval send_timeout;
    send_timeout.tv_sec = (time_t)(send_ms / 1000);
    send_timeout.tv_usec = (suseconds_t)((send_ms % 1000) * 1000);
    int receive_result = setsockopt(
        socket_record->native_socket, SOL_SOCKET, SO_RCVTIMEO,
        &receive_timeout, (socklen_t)sizeof(receive_timeout));
    int send_result = setsockopt(
        socket_record->native_socket, SOL_SOCKET, SO_SNDTIMEO,
        &send_timeout, (socklen_t)sizeof(send_timeout));
#endif
    if (receive_result != 0 || send_result != 0) {
        freak_tcp_socket_set_error(socket_record, FREAK_TCP_SOCKET_IO_FAILED);
        return;
    }
    socket_record->receive_timeout_ms = receive_ms;
    socket_record->send_timeout_ms = send_ms;
}

void freak_tcp_socket_close(freak_tcp_socket_handle handle) {
    int64_t slot = freak_tcp_socket_slot_for_handle(handle);
    if (slot < 0) {
        fprintf(stderr, "FREAK: invalid or stale TCP socket handle in close\n");
        exit(1);
    }
    freak_tcp_socket_record* socket_record = &freak_tcp_sockets[slot];
    freak_tcp_socket_native_close(socket_record->native_socket);
    socket_record->native_socket = FREAK_INVALID_NATIVE_SOCKET;
    socket_record->status = FREAK_TCP_SOCKET_OK;
    socket_record->role = FREAK_TCP_SOCKET_ROLE_FAILED;
    socket_record->eof = false;
    socket_record->in_use = false;
    freak_tcp_socket_live_count -= 1;
    if (socket_record->generation >= FREAK_TCP_SOCKET_GENERATION_MAX) {
        socket_record->next_free = -1;
        return;
    }
    socket_record->next_free = freak_tcp_socket_free_head;
    freak_tcp_socket_free_head = slot;
}

/* Preserve source Word lengths at the frozen integer-pointer ABI boundary.
 * Runtime-owned embedded NULs must reach host_copy's validation; only unknown
 * foreign pointers retain the historical C-string interpretation. */
int64_t freak_llvm_tcp_socket_connect(int64_t host, int64_t port) {
    return freak_tcp_socket_connect(freak_llvm_word_view(host), port);
}
int64_t freak_llvm_tcp_socket_listen(int64_t host, int64_t port, int64_t backlog) {
    return freak_tcp_socket_listen(
        freak_llvm_word_view(host), port, backlog);
}
int64_t freak_llvm_tcp_socket_accept(int64_t listener) {
    return freak_tcp_socket_accept(listener);
}
int64_t freak_llvm_tcp_socket_status(int64_t handle) {
    return freak_tcp_socket_status(handle);
}
int64_t freak_llvm_tcp_socket_eof(int64_t handle) {
    return freak_tcp_socket_eof(handle) ? 1 : 0;
}
int64_t freak_llvm_tcp_socket_local_port(int64_t handle) {
    return freak_tcp_socket_local_port(handle);
}
int64_t freak_llvm_tcp_socket_send(
        int64_t handle, int64_t source, int64_t offset, int64_t count) {
    return freak_tcp_socket_send(handle, source, offset, count);
}
int64_t freak_llvm_tcp_socket_send_all(
        int64_t handle, int64_t source, int64_t offset, int64_t count) {
    return freak_tcp_socket_send_all(handle, source, offset, count);
}
int64_t freak_llvm_tcp_socket_receive(
        int64_t handle, int64_t destination, int64_t max_bytes) {
    return freak_tcp_socket_receive(handle, destination, max_bytes);
}
void freak_llvm_tcp_socket_set_timeout(
        int64_t handle, int64_t receive_ms, int64_t send_ms) {
    freak_tcp_socket_set_timeout(handle, receive_ms, send_ms);
}
void freak_llvm_tcp_socket_close(int64_t handle) {
    freak_tcp_socket_close(handle);
}

int64_t freak_tcp_connect(freak_word host, int64_t port) {
#ifdef _WIN32
    freak_wsa_init();
    SOCKET sock = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
    if (sock == INVALID_SOCKET) return -1;
#else
    int sock = socket(AF_INET, SOCK_STREAM, 0);
    if (sock < 0) return -1;
#endif

    struct addrinfo hints, *res;
    memset(&hints, 0, sizeof(hints));
    hints.ai_family = AF_INET;
    hints.ai_socktype = SOCK_STREAM;
    char port_str[16];
    snprintf(port_str, 16, "%lld", (long long)port);
    if (getaddrinfo(host.data, port_str, &hints, &res) != 0) {
#ifdef _WIN32
        closesocket(sock);
#else
        close(sock);
#endif
        return -1;
    }
    int rc = connect((int)sock, res->ai_addr, (int)res->ai_addrlen);
    freeaddrinfo(res);
    if (rc != 0) {
#ifdef _WIN32
        closesocket(sock);
#else
        close(sock);
#endif
        return -1;
    }
    return (int64_t)sock;
}

int64_t freak_tcp_send(int64_t fd, freak_word data) {
    int len = (int)data.length;
#ifdef _WIN32
    return (int64_t)send((SOCKET)fd, data.data, len, 0);
#else
    return (int64_t)send((int)fd, data.data, len, 0);
#endif
}

freak_word freak_tcp_recv(int64_t fd, int64_t max_bytes) {
    int bufsz = (int)max_bytes;
    if (bufsz <= 0) bufsz = 4096;
    char* buf = malloc(bufsz + 1);
    if (!buf) return freak_word_lit("");
#ifdef _WIN32
    int n = recv((SOCKET)fd, buf, bufsz, 0);
#else
    int n = recv((int)fd, buf, bufsz, 0);
#endif
    if (n <= 0) { free(buf); return freak_word_lit(""); }
    buf[n] = '\0';
    return freak_word_own(buf, (size_t)n);
}

freak_word freak_tcp_recv_all(int64_t fd, int64_t max_bytes) {
    int bufsz = (int)max_bytes;
    if (bufsz <= 0) bufsz = 65536;
    char* buf = malloc(bufsz + 1);
    if (!buf) return freak_word_lit("");
    int total = 0;
    while (total < bufsz) {
#ifdef _WIN32
        int n = recv((SOCKET)fd, buf + total, bufsz - total, 0);
#else
        int n = recv((int)fd, buf + total, bufsz - total, 0);
#endif
        if (n <= 0) break;
        total += n;
    }
    buf[total] = '\0';
    return freak_word_own(buf, (size_t)total);
}

void freak_tcp_close(int64_t fd) {
#ifdef _WIN32
    closesocket((SOCKET)fd);
#else
    close((int)fd);
#endif
}

/* Typed V3 arrays and shapes use a separate generation-checked registry.
   Keeping the legacy compiler containers untouched is deliberate. */
typedef struct {
    int64_t *data;
    unsigned char *kinds;
    int64_t length, capacity, refs, next_free;
    /* The live handle (plus FREAK_V3_KEY_SHAPE for shapes); FREAK_V3_KEY_DEAD
       while the slot is free. One compare checks liveness, generation and
       container type together. */
    uint64_t key;
    uint64_t visit;
    /* Fields initialised with shape kind; kinds never change after init. */
    int64_t shape_fields;
    /* Bytes of the data allocation a free slot keeps for its next owner. */
    size_t spare_bytes;
    uint32_t generation;
    unsigned char kind;
    bool live, shape;
} freak_v3_container;
#define FREAK_V3_KEY_SHAPE (UINT64_C(1) << 63)
#define FREAK_V3_KEY_DEAD UINT64_MAX
/* A free slot keeps a data allocation up to this size for reuse. */
#define FREAK_V3_SPARE_MAX 1024
static freak_v3_container *freak_v3_objects;
static int64_t freak_v3_count, freak_v3_capacity, freak_v3_free = -1;
static int64_t freak_v3_arrays_live, freak_v3_shapes_live, freak_v3_words_live;
static uint64_t freak_v3_visit;

/* Handle checks run on every container access; keep the checks inline and
   the failure reports out of line. */
#if defined(__GNUC__) || defined(__clang__)
#define FREAK_V3_HOT static inline __attribute__((always_inline))
#define FREAK_V3_COLD __attribute__((noinline, cold, noreturn))
#else
#define FREAK_V3_HOT static inline
#define FREAK_V3_COLD
#endif
FREAK_V3_COLD static void freak_v3_fail(const char *message) {
    fprintf(stderr, "FREAK: %s\n", message);
    exit(1);
}
static void *freak_v3_alloc(size_t count, size_t size) {
    if (size && count > SIZE_MAX / size) freak_v3_fail("container capacity is too large");
    void *p = calloc(count ? count : 1, size);
    if (!p) freak_v3_fail("out of memory allocating container");
    return p;
}
FREAK_V3_HOT void freak_v3_kind(int64_t kind) {
    if ((uint64_t)kind > (uint64_t)FREAK_V3_C_WORD) freak_v3_fail("invalid array element kind");
}
/* Shape kind codes are unchanged. Only the list constructors admit the
   experimental compact boolean kind. Logical capacity remains in elements. */
FREAK_V3_HOT void freak_v3_list_kind(int64_t kind) {
    if ((uint64_t)kind > (uint64_t)FREAK_V3_BOOL) freak_v3_fail("invalid array element kind");
}
FREAK_V3_HOT bool freak_v3_scalar_kind(int64_t kind) {
    return kind <= FREAK_V3_NUM || kind == FREAK_V3_BOOL;
}
FREAK_V3_HOT size_t freak_v3_slot_bytes(int64_t kind) {
    return kind == FREAK_V3_BOOL ? sizeof(uint8_t) : sizeof(int64_t);
}
FREAK_V3_HOT uint8_t freak_v3_bool_value(int64_t value) {
    /* The language emits canonical booleans; never silently truncate a
       malformed native caller's value. */
    if ((uint64_t)value > 1) freak_v3_fail("invalid boolean list element");
    return (uint8_t)value;
}
FREAK_V3_HOT int64_t freak_v3_slot_get(freak_v3_container *p, int64_t i) {
    if (p->kind == FREAK_V3_BOOL) return ((const uint8_t*)p->data)[i];
    return p->data[i];
}

FREAK_V3_HOT freak_v3_container *freak_v3_object(int64_t handle, bool shape) {
    uint64_t raw = (uint64_t)handle;
    uint32_t slot = (uint32_t)raw;
    if (handle <= 0 || slot >= (uint64_t)freak_v3_count)
        freak_v3_fail("invalid or released container handle");
    freak_v3_container *p = &freak_v3_objects[slot];
    /* key == handle only while live with this generation and type. */
    if (p->key != (raw | (shape ? FREAK_V3_KEY_SHAPE : 0)))
        freak_v3_fail("invalid or released container handle");
    return p;
}
FREAK_V3_COLD static void freak_v3_index_fail(freak_v3_container *p, int64_t index) {
    fprintf(stderr, "FREAK: %s index %lld out of bounds (len %lld)\n",
            p->shape ? "shape field" : "array", (long long)index, (long long)p->length);
    exit(1);
}
FREAK_V3_HOT void freak_v3_index(freak_v3_container *p, int64_t index) {
    /* length is never negative, so one unsigned compare covers index < 0. */
    if ((uint64_t)index >= (uint64_t)p->length) freak_v3_index_fail(p, index);
}

/* Array index failures. `site` is the static text the V3.5 emitters build for
   each indexing expression: seven newline-separated fields (file, line, byte
   column, byte span, task, collection text, source line). It is read only
   here, on the failure path; a NULL site still reports index and length. */
typedef struct { const char *text; size_t length; } freak_v3_site_field;
enum { FREAK_V3_SITE_FILE, FREAK_V3_SITE_LINE, FREAK_V3_SITE_COLUMN, FREAK_V3_SITE_SPAN,
       FREAK_V3_SITE_TASK, FREAK_V3_SITE_SUBJECT, FREAK_V3_SITE_SOURCE, FREAK_V3_SITE_FIELDS };
static int64_t freak_v3_site_number(freak_v3_site_field field) {
    int64_t value = 0;
    for (size_t i = 0; i < field.length && field.text[i] >= '0' && field.text[i] <= '9' && value < 100000000; i++)
        value = value * 10 + (field.text[i] - '0');
    return value;
}
static size_t freak_v3_utf8_chars(const char *text, size_t length) {
    size_t chars = 0;
    for (size_t i = 0; i < length; i++) if (((unsigned char)text[i] & 0xC0) != 0x80) chars++;
    return chars;
}
static void freak_v3_site_put(freak_v3_site_field field) {
    if (field.length) fwrite(field.text, 1, field.length, stderr);
}
FREAK_V3_COLD static void freak_v3_array_index_fail_at(freak_v3_container *p, int64_t index, const char *site) {
    freak_v3_site_field f[FREAK_V3_SITE_FIELDS];
    memset(f, 0, sizeof f);
    if (site) {
        int field = 0;
        f[0].text = site;
        for (const char *c = site; *c && field < FREAK_V3_SITE_FIELDS; c++) {
            if (*c != '\n') { f[field].length++; continue; }
            if (++field < FREAK_V3_SITE_FIELDS) f[field].text = c + 1;
        }
    }
    fflush(stdout);
    fputs("Runtime error: array index out of bounds\n", stderr);
    int64_t line = freak_v3_site_number(f[FREAK_V3_SITE_LINE]);
    if (f[FREAK_V3_SITE_FILE].length && line > 0) {
        char gutter[24];
        int width = snprintf(gutter, sizeof gutter, "%lld", (long long)line);
        if (width < 1 || width >= (int)sizeof gutter) width = 1;
        freak_v3_site_field source = f[FREAK_V3_SITE_SOURCE];
        size_t column = (size_t)freak_v3_site_number(f[FREAK_V3_SITE_COLUMN]);
        size_t start = column > 0 ? column - 1 : 0;
        if (start > source.length) start = source.length;
        size_t span = (size_t)freak_v3_site_number(f[FREAK_V3_SITE_SPAN]);
        if (span > source.length - start) span = source.length - start;
        /* Columns arrive as bytes; report and underline characters. */
        size_t shown_column = source.length ? freak_v3_utf8_chars(source.text, start) + 1 : column;
        fprintf(stderr, "\n%*s--> ", width, "");
        freak_v3_site_put(f[FREAK_V3_SITE_FILE]);
        fprintf(stderr, ":%lld:%llu\n", (long long)line, (unsigned long long)(shown_column ? shown_column : 1));
        if (source.length) {
            size_t indent = 0;
            while (indent < start && (source.text[indent] == ' ' || source.text[indent] == '\t')) indent++;
            freak_v3_site_field shown = { source.text + indent, source.length - indent };
            fprintf(stderr, "%*s|\n%s | ", width + 1, "", gutter);
            freak_v3_site_put(shown);
            fprintf(stderr, "\n%*s| ", width + 1, "");
            for (size_t i = indent; i < start; i++) {
                unsigned char byte = (unsigned char)source.text[i];
                if ((byte & 0xC0) != 0x80) fputc(byte == '\t' ? '\t' : ' ', stderr);
            }
            size_t carets = freak_v3_utf8_chars(source.text + start, span);
            if (carets == 0) carets = 1;
            for (size_t i = 0; i < carets; i++) fputc('^', stderr);
            fprintf(stderr, "\n%*s|\n", width + 1, "");
        } else {
            fprintf(stderr, "%*s|\n", width + 1, "");
        }
        if (f[FREAK_V3_SITE_SUBJECT].length) {
            fprintf(stderr, "%*s= Array: ", width + 1, "");
            freak_v3_site_put(f[FREAK_V3_SITE_SUBJECT]);
            fputc('\n', stderr);
        }
        fprintf(stderr, "%*s= Index: %lld\n", width + 1, "", (long long)index);
        fprintf(stderr, "%*s= Length: %lld\n", width + 1, "", (long long)p->length);
        if (p->length > 0)
            fprintf(stderr, "%*s= Valid indices: 0..%lld\n", width + 1, "", (long long)(p->length - 1));
        else
            fprintf(stderr, "%*s= Valid indices: none (the array is empty)\n", width + 1, "");
        if (index < 0)
            fprintf(stderr, "%*s= Note: negative indices do not count from the end\n", width + 1, "");
        if (f[FREAK_V3_SITE_TASK].length) {
            fprintf(stderr, "%*s= Task: ", width + 1, "");
            freak_v3_site_put(f[FREAK_V3_SITE_TASK]);
            fputc('\n', stderr);
        }
    } else {
        fprintf(stderr, "  = Index: %lld\n  = Length: %lld\n", (long long)index, (long long)p->length);
        if (p->length > 0) fprintf(stderr, "  = Valid indices: 0..%lld\n", (long long)(p->length - 1));
        else fputs("  = Valid indices: none (the array is empty)\n", stderr);
        if (index < 0) fputs("  = Note: negative indices do not count from the end\n", stderr);
    }
    exit(1);
}
FREAK_V3_HOT void freak_v3_array_index(freak_v3_container *p, int64_t index, const char *site) {
    if ((uint64_t)index >= (uint64_t)p->length) freak_v3_array_index_fail_at(p, index, site);
}
static int64_t freak_v3_new_capacity(bool shape, int64_t kind, int64_t count, int64_t requested_capacity) {
    if (shape) freak_v3_kind(kind); else freak_v3_list_kind(kind);
    if (count < 0 || (uint64_t)count > SIZE_MAX / sizeof(int64_t))
        freak_v3_fail("container length is negative or too large");
    int64_t slot = freak_v3_free;
    if (slot < 0) {
        if ((uint64_t)freak_v3_count >= UINT32_MAX) freak_v3_fail("too many container handles");
        if (freak_v3_count == freak_v3_capacity) {
            int64_t cap = freak_v3_capacity ? freak_v3_capacity * 2 : 64;
            if ((uint64_t)cap > UINT32_MAX) cap = UINT32_MAX;
            if ((uint64_t)cap > SIZE_MAX / sizeof(freak_v3_container))
                freak_v3_fail("container registry is too large");
            void *grown = realloc(freak_v3_objects, (size_t)cap * sizeof(freak_v3_container));
            if (!grown) freak_v3_fail("out of memory growing container registry");
            freak_v3_objects = grown;
            memset(freak_v3_objects + freak_v3_capacity, 0,
                   (size_t)(cap - freak_v3_capacity) * sizeof(freak_v3_container));
            freak_v3_capacity = cap;
        }
        slot = freak_v3_count++;
    } else freak_v3_free = freak_v3_objects[slot].next_free;
    freak_v3_container *p = &freak_v3_objects[slot];
    p->generation++;
    p->shape = shape; p->kind = (unsigned char)kind; p->refs = 1; p->live = true;
    p->length = count; p->capacity = count ? count : 8;
    if (requested_capacity > p->capacity) p->capacity = requested_capacity;
    p->next_free = -1;
    p->shape_fields = 0;
    /* A shape's field kinds live in the same allocation, after its values. */
    size_t cells = (size_t)p->capacity;
    if (shape && cells > (SIZE_MAX - cells) / sizeof(int64_t))
        freak_v3_fail("container capacity is too large");
    size_t bytes = cells * freak_v3_slot_bytes(kind) + (shape ? cells : 0);
    if (p->data && p->spare_bytes >= bytes) {
        /* Reuse the allocation the free slot kept; zero it like calloc. */
        memset(p->data, 0, bytes);
    } else {
        free(p->data);
        p->data = freak_v3_alloc(bytes, 1);
        p->spare_bytes = 0;
    }
    int64_t handle = (int64_t)(((uint64_t)p->generation << 32) | (uint32_t)slot);
    p->key = (uint64_t)handle | (shape ? FREAK_V3_KEY_SHAPE : 0);
    if (shape) {
        p->kinds = (unsigned char *)(p->data + cells);
        memset(p->kinds, 255, (size_t)count);
        freak_v3_shapes_live++;
    } else {
        p->kinds = NULL;
        freak_v3_arrays_live++;
    }
    return handle;
}
static int64_t freak_v3_new(bool shape, int64_t kind, int64_t count) {
    return freak_v3_new_capacity(shape, kind, count, 0);
}
int64_t freak_v3_array_new(int64_t kind) { return freak_v3_new(false, kind, 0); }
int64_t freak_v3_shape_new(int64_t fields) { return freak_v3_new(true, 0, fields); }
FREAK_V3_HOT int64_t freak_v3_retain(int64_t handle, bool shape) {
    freak_v3_container *p = freak_v3_object(handle, shape);
    if (p->refs == INT64_MAX) freak_v3_fail("container reference count overflow");
    p->refs++;
    return handle;
}
int64_t freak_v3_array_retain(int64_t h) { return freak_v3_retain(h, false); }
int64_t freak_v3_shape_retain(int64_t h) { return freak_v3_retain(h, true); }
/* Every empty untracked word a container stores points here. Releases ignore
   untracked pointers and writers never grow one in place, so the slot needs
   no allocation of its own. */
static const char freak_v3_empty_word[1] = "";
/* Word copies are out of line; scalar and shape copies stay inline. */
static int64_t freak_v3_copy_slow(int64_t kind, int64_t value) {
    if (kind == FREAK_V3_WORD && value) {
        /* Tracked words are immutable while shared (writers copy first), so
           a container slot takes a reference instead of a byte copy. */
        int64_t shared = freak_llvm_word_share(value);
        if (shared) value = shared;
        else if (*(const char *)(intptr_t)value == '\0' &&
                 (const char *)(intptr_t)value != freak_word_byte_literal(0))
            value = (int64_t)(intptr_t)freak_v3_empty_word;
        else value = freak_llvm_word_clone(value);
        freak_v3_words_live++;
    } else if (kind == FREAK_V3_C_WORD && value) {
        freak_word *copy = freak_v3_alloc(1, sizeof(freak_word));
        *copy = freak_word_clone(*(freak_word *)(intptr_t)value);
        value = (int64_t)(intptr_t)copy;
        freak_v3_words_live++;
    } else if (kind == FREAK_V3_SHAPE && value) freak_v3_shape_retain(value);
    return value;
}
FREAK_V3_HOT int64_t freak_v3_copy(int64_t kind, int64_t value) {
    if (!value || kind == FREAK_V3_INT || kind == FREAK_V3_NUM) return value;
    if (kind == FREAK_V3_SHAPE) return freak_v3_retain(value, true);
    return freak_v3_copy_slow(kind, value);
}
static void freak_v3_drop_slow(int64_t kind, int64_t value) {
    if (kind == FREAK_V3_WORD && value) {
        freak_llvm_word_release_replaced(value, 0); freak_v3_words_live--;
    } else if (kind == FREAK_V3_C_WORD && value) {
        freak_word *p = (freak_word *)(intptr_t)value;
        freak_word_release_owned(p); free(p); freak_v3_words_live--;
    } else if (kind == FREAK_V3_SHAPE && value) freak_v3_shape_release(value);
}
static void freak_v3_destroy(int64_t handle);
FREAK_V3_HOT void freak_v3_release(int64_t handle, bool shape);
FREAK_V3_HOT void freak_v3_drop(int64_t kind, int64_t value) {
    if (!value || kind == FREAK_V3_INT || kind == FREAK_V3_NUM) return;
    if (kind == FREAK_V3_SHAPE) { freak_v3_release(value, true); return; }
    freak_v3_drop_slow(kind, value);
}
FREAK_V3_HOT void freak_v3_release(int64_t handle, bool shape) {
    /* A consumed compiler binding is cleared to zero before scope cleanup. */
    if (!handle) return;
    freak_v3_container *p = freak_v3_object(handle, shape);
    if (--p->refs) return;
    freak_v3_destroy(handle);
}
static void freak_v3_destroy(int64_t handle) {
    freak_v3_container *p;
    /* Iterative destruction also handles deeply nested owned shapes without
       depending on the native call-stack limit. The registry cannot grow. */
    int64_t local[64], *pending = local;
    size_t used = 1, capacity = 64;
    local[0] = (int64_t)(uint32_t)handle;
    while (used) {
        int64_t slot = pending[--used];
        p = &freak_v3_objects[slot];
        bool shape_object = p->shape;
        int64_t length = p->length;
        /* Scalar arrays have no owned elements to examine. */
        if (shape_object || !freak_v3_scalar_kind(p->kind))
        for (int64_t i = 0; i < length; i++) {
            int64_t value = p->data[i];
            if (!value) continue;
            int64_t kind = shape_object ? p->kinds[i] : p->kind;
            if (kind <= FREAK_V3_NUM) continue;
            if (kind == FREAK_V3_SHAPE) {
                freak_v3_container *child = freak_v3_object(value, true);
                if (--child->refs) continue;
                if (used == capacity) {
                    if (capacity > SIZE_MAX / sizeof(int64_t) / 2)
                        freak_v3_fail("shape destruction queue is too large");
                    capacity *= 2;
                    int64_t *grown = freak_v3_alloc(capacity, sizeof(int64_t));
                    memcpy(grown, pending, used * sizeof(int64_t));
                    if (pending != local) free(pending);
                    pending = grown;
                }
                pending[used++] = (int64_t)(uint32_t)value;
            } else freak_v3_drop(kind, value);
        }
        size_t bytes = (size_t)p->capacity * freak_v3_slot_bytes(p->kind) + (p->shape ? (size_t)p->capacity : 0);
        p->kinds = NULL; p->live = false; p->key = FREAK_V3_KEY_DEAD;
        p->length = p->capacity = 0; p->shape_fields = 0;
        if (p->shape) freak_v3_shapes_live--; else freak_v3_arrays_live--;
        /* Retire generations instead of wrapping stale handles into validity. */
        if (p->generation < UINT32_C(0x7fffffff)) {
            /* A small allocation stays with the free slot for its next owner. */
            if (bytes <= FREAK_V3_SPARE_MAX) p->spare_bytes = bytes;
            else { free(p->data); p->data = NULL; p->spare_bytes = 0; }
            p->next_free = freak_v3_free;
            freak_v3_free = slot;
        } else {
            free(p->data); p->data = NULL; p->spare_bytes = 0;
        }
    }
    if (pending != local) free(pending);
}
void freak_v3_array_release(int64_t h) { freak_v3_release(h, false); }
void freak_v3_shape_release(int64_t h) { freak_v3_release(h, true); }
int64_t freak_v3_array_len(int64_t h) { return freak_v3_object(h, false)->length; }
int64_t freak_v3_array_capacity(int64_t h) { return freak_v3_object(h, false)->capacity; }
void freak_v3_array_reserve(int64_t h, int64_t min_capacity) {
    freak_v3_container *p = freak_v3_object(h, false);
    if (min_capacity < 0 || (uint64_t)min_capacity > SIZE_MAX / sizeof(int64_t))
        freak_v3_fail("container length is negative or too large");
    if (min_capacity <= p->capacity) return;
    void *grown = realloc(p->data, (size_t)min_capacity * freak_v3_slot_bytes(p->kind));
    if (!grown) freak_v3_fail("out of memory growing array");
    p->data = grown; p->capacity = min_capacity;
}
int64_t freak_v3_array_with_capacity(int64_t kind, int64_t capacity) {
    freak_v3_list_kind(kind);
    if (capacity < 0 || (uint64_t)capacity > SIZE_MAX / sizeof(int64_t))
        freak_v3_fail("container length is negative or too large");
    return freak_v3_new_capacity(false, kind, 0, capacity);
}
void freak_v3_array_clear(int64_t h) {
    freak_v3_container *p = freak_v3_object(h, false);
    if (!freak_v3_scalar_kind(p->kind))
        for (int64_t i = 0; i < p->length; i++) freak_v3_drop(p->kind, p->data[i]);
    p->length = 0;
}
int64_t freak_v3_array_pop(int64_t h) {
    freak_v3_container *p = freak_v3_object(h, false);
    if (p->kind == FREAK_V3_C_WORD) freak_v3_fail("C word adapter used with a different element kind");
    if (p->length <= 0) freak_v3_index(p, 0);
    int64_t value = freak_v3_slot_get(p, --p->length);
    if (p->kind == FREAK_V3_WORD && value) freak_v3_words_live--;
    return value;
}
int64_t freak_v3_array_get(int64_t h, int64_t i) {
    freak_v3_container *p = freak_v3_object(h, false); freak_v3_array_index(p, i, NULL);
    return freak_v3_slot_get(p, i);
}
/* Private compiler/runtime iterator bridge: the output is a current
   compiler-owned scalar slot. The retained handle is qualified on every
   iteration, including after a body that might mutate the list. */
int64_t freak_v3_array_scalar_next(int64_t h, int64_t i, int64_t out_slot) {
    freak_v3_container *p = freak_v3_object(h, false);
    if (!freak_v3_scalar_kind(p->kind) || !out_slot) freak_v3_fail("invalid scalar list iterator");
    if (i < 0 || i >= p->length) return 0;
    *(int64_t*)(intptr_t)out_slot = freak_v3_slot_get(p, i);
    return 1;
}
/* -1 denotes iteration end, never an actual element. The current length
   and complete handle generation remain checked every time. */
/* Private compiler-only view. The emitted loop must hold a retained
   receiver and prove no calls, container writes, or cleanup within the
   lifetime of this view. The loop bound is the exact current element count.
   This does not grant public FFI access; mutable loops use checked_next. */
int64_t freak_v3_array_scalar_ro_view(int64_t h, int64_t expected_kind, int64_t out_length) {
    freak_v3_container *p = freak_v3_object(h, false);
    if (!freak_v3_scalar_kind(expected_kind) || p->kind != expected_kind || !out_length)
        freak_v3_fail("invalid read-only scalar list view");
    *(int64_t*)(intptr_t)out_length = p->length;
    return (int64_t)(intptr_t)p->data;
}
/* Count canonical byte booleans. A valid list's length is bounded by the
   existing element-limit check, so the sum of 0/1 bytes cannot overflow.
   The compiler separately checks the caller's accumulator addition. */
int64_t freak_v3_array_bool_count(int64_t h, int64_t wanted) {
    freak_v3_container *p = freak_v3_object(h, false);
    if (p->kind != FREAK_V3_BOOL) freak_v3_fail("invalid boolean list count");
    uint8_t want = freak_v3_bool_value(wanted);
    const uint8_t *bytes = (const uint8_t*)p->data;
    uint64_t count = 0;
    for (int64_t i = 0; i < p->length; i++) count += bytes[i];
    return want ? (int64_t)count : p->length - (int64_t)count;
}
int64_t freak_v3_array_bool_next(int64_t h, int64_t i) {
    freak_v3_container *p = freak_v3_object(h, false);
    if (p->kind != FREAK_V3_BOOL) freak_v3_fail("invalid boolean list iterator");
    if (i < 0 || i >= p->length) return -1;
    return ((const uint8_t*)p->data)[i];
}
int64_t freak_v3_array_get_at(int64_t h, int64_t i, int64_t site) {
    freak_v3_container *p = freak_v3_object(h, false);
    freak_v3_array_index(p, i, (const char *)(intptr_t)site);
    return freak_v3_slot_get(p, i);
}
__attribute__((noinline)) static void freak_v3_array_grow_for_push(freak_v3_container *p) {
    if (p->capacity > INT64_MAX / 2 || (uint64_t)p->capacity > SIZE_MAX / sizeof(int64_t) / 2)
        freak_v3_fail("array capacity is too large");
    int64_t cap = p->capacity * 2;
    void *grown = realloc(p->data, (size_t)cap * freak_v3_slot_bytes(p->kind));
    if (!grown) freak_v3_fail("out of memory growing array");
    p->data = grown; p->capacity = cap;
}
FREAK_V3_HOT void freak_v3_push_bool_slot(freak_v3_container* p, int64_t value) {
    uint8_t compact = freak_v3_bool_value(value);
    if (p->length == p->capacity) freak_v3_array_grow_for_push(p);
    ((uint8_t*)p->data)[p->length++] = compact;
}
void freak_v3_array_push_bool(int64_t h, int64_t value) {
    freak_v3_container *p = freak_v3_object(h, false);
    if (p->kind != FREAK_V3_BOOL) freak_v3_fail("invalid boolean list push");
    freak_v3_push_bool_slot(p, value);
}
void freak_v3_array_push(int64_t h, int64_t value) {
    freak_v3_container *p = freak_v3_object(h, false);
    if (p->kind == FREAK_V3_BOOL) { freak_v3_push_bool_slot(p, value); return; }
    if (p->length == p->capacity) freak_v3_array_grow_for_push(p);
    if (p->kind > FREAK_V3_NUM) value = freak_v3_copy(p->kind, value);
    p->data[p->length++] = value;
}
void freak_v3_array_set_at(int64_t h, int64_t i, int64_t value, int64_t site) {
    freak_v3_container *p = freak_v3_object(h, false);
    freak_v3_array_index(p, i, (const char *)(intptr_t)site);
    /* int and num elements own nothing: nothing to copy in or drop out. */
    if (p->kind == FREAK_V3_BOOL) { ((uint8_t*)p->data)[i] = freak_v3_bool_value(value); return; }
    if (p->kind == FREAK_V3_INT || p->kind == FREAK_V3_NUM) { p->data[i] = value; return; }
    int64_t copy = freak_v3_copy(p->kind, value);
    freak_v3_drop(p->kind, p->data[i]); p->data[i] = copy;
}
void freak_v3_array_set(int64_t h, int64_t i, int64_t value) { freak_v3_array_set_at(h, i, value, 0); }
int64_t freak_v3_array_filled(int64_t kind, int64_t count, int64_t value) {
    int64_t h = freak_v3_new(false, kind, count);
    freak_v3_container *p = freak_v3_object(h, false);
    if (kind == FREAK_V3_BOOL) {
        uint8_t compact = freak_v3_bool_value(value);
        memset(p->data, compact, (size_t)count);
    } else if (kind <= FREAK_V3_NUM) {
        for (int64_t i = 0; i < count; i++) p->data[i] = value;
    } else {
        for (int64_t i = 0; i < count; i++) p->data[i] = freak_v3_copy(kind, value);
    }
    return h;
}
/* Reject cycles before a shape takes ownership. Refcounts then reclaim every
   reachable owned field; traversal is confined to shape-valued mutation. */
static void freak_v3_no_cycle_walk(int64_t owner, int64_t value);
FREAK_V3_HOT void freak_v3_no_cycle(int64_t owner, int64_t value) {
    if (!value) return;
    freak_v3_container *root = freak_v3_object(value, true);
    if (value == owner) freak_v3_fail("cyclic owned shape assignment");
    /* A shape without shape fields reaches only itself. */
    if (root->shape_fields == 0) return;
    freak_v3_no_cycle_walk(owner, value);
}
static void freak_v3_no_cycle_walk(int64_t owner, int64_t value) {
    if (++freak_v3_visit == 0) {
        for (int64_t i = 0; i < freak_v3_count; i++) freak_v3_objects[i].visit = 0;
        freak_v3_visit = 1;
    }
    size_t used = 1, next = 0, capacity = 16;
    int64_t *seen = freak_v3_alloc(capacity, sizeof(int64_t)); seen[0] = value;
    freak_v3_object(value, true)->visit = freak_v3_visit;
    while (next < used) {
        int64_t current = seen[next++];
        if (current == owner) { free(seen); freak_v3_fail("cyclic owned shape assignment"); }
        freak_v3_container *p = freak_v3_object(current, true);
        for (int64_t i = 0; i < p->length; i++) {
            if (p->kinds[i] != FREAK_V3_SHAPE || !p->data[i]) continue;
            int64_t child = p->data[i];
            freak_v3_container *child_object = freak_v3_object(child, true);
            if (child_object->visit == freak_v3_visit) continue;
            child_object->visit = freak_v3_visit;
            /* A leaf shape reaches nothing further: compare, do not queue. */
            if (child_object->shape_fields == 0) {
                if (child == owner) { free(seen); freak_v3_fail("cyclic owned shape assignment"); }
                continue;
            }
            if (used == capacity) {
                if (capacity > SIZE_MAX / sizeof(int64_t) / 2) freak_v3_fail("shape graph is too large");
                capacity *= 2;
                void *grown = realloc(seen, capacity * sizeof(int64_t));
                if (!grown) freak_v3_fail("out of memory checking shape ownership");
                seen = grown;
            }
            seen[used++] = child;
        }
    }
    free(seen);
}
FREAK_V3_HOT freak_v3_container *freak_v3_field(int64_t h, int64_t i) {
    freak_v3_container *p = freak_v3_object(h, true); freak_v3_index(p, i);
    if (p->kinds[i] == 255) freak_v3_fail("uninitialized shape field");
    return p;
}
/* Owned-value halves of init and set. The scalar paths stay leaf code. */
__attribute__((noinline)) static void freak_v3_shape_init_owned(
        freak_v3_container *p, int64_t h, int64_t i, int64_t kind, int64_t value) {
    if (kind == FREAK_V3_SHAPE) { freak_v3_no_cycle(h, value); p->shape_fields++; }
    p->data[i] = freak_v3_copy(kind, value); p->kinds[i] = (unsigned char)kind;
}
void freak_v3_shape_init(int64_t h, int64_t i, int64_t kind, int64_t value) {
    freak_v3_kind(kind);
    freak_v3_container *p = freak_v3_object(h, true); freak_v3_index(p, i);
    if (p->kinds[i] != 255) freak_v3_fail("shape field initialized twice");
    if (kind <= FREAK_V3_NUM) { p->data[i] = value; p->kinds[i] = (unsigned char)kind; return; }
    freak_v3_shape_init_owned(p, h, i, kind, value);
}
/* Constructor runs: up to eight consecutive fields of one shape, with kind
   codes '0'..'4' in a terminated string. Every field keeps the checks of
   freak_v3_shape_init; the handle is validated once because nothing in a
   field initialisation can create or release a container slot. */
void freak_v3_shape_init_run(int64_t h, int64_t start, int64_t kinds, int64_t count,
        int64_t v0, int64_t v1, int64_t v2, int64_t v3,
        int64_t v4, int64_t v5, int64_t v6, int64_t v7) {
    int64_t values[8] = {v0, v1, v2, v3, v4, v5, v6, v7};
    if (!kinds || (uint64_t)count > 8) freak_v3_fail("invalid shape field run");
    const unsigned char *codes = (const unsigned char *)(intptr_t)kinds;
    freak_v3_container *p = freak_v3_object(h, true);
    for (int64_t j = 0; j < count; j++) {
        int64_t kind = (int64_t)codes[j] - '0';
        freak_v3_kind(kind);
        int64_t i = (int64_t)((uint64_t)start + (uint64_t)j);
        freak_v3_index(p, i);
        if (p->kinds[i] != 255) freak_v3_fail("shape field initialized twice");
        if (kind <= FREAK_V3_NUM) { p->data[i] = values[j]; p->kinds[i] = (unsigned char)kind; }
        else freak_v3_shape_init_owned(p, h, i, kind, values[j]);
    }
}
int64_t freak_v3_shape_get(int64_t h, int64_t i) { return freak_v3_field(h, i)->data[i]; }
__attribute__((noinline)) static void freak_v3_shape_set_owned_kind(
        freak_v3_container *p, int64_t h, int64_t i, int64_t kind, int64_t value) {
    if (kind == FREAK_V3_SHAPE) freak_v3_no_cycle(h, value);
    int64_t copy = freak_v3_copy(kind, value);
    freak_v3_drop(kind, p->data[i]); p->data[i] = copy;
}
void freak_v3_shape_set(int64_t h, int64_t i, int64_t value) {
    freak_v3_container *p = freak_v3_field(h, i); int64_t kind = p->kinds[i];
    if (kind <= FREAK_V3_NUM) { p->data[i] = value; return; }
    freak_v3_shape_set_owned_kind(p, h, i, kind, value);
}
int64_t freak_v3_shape_take(int64_t h, int64_t i) {
    freak_v3_container *p = freak_v3_field(h, i); int64_t value = p->data[i]; p->data[i] = 0;
    if (value && (p->kinds[i] == FREAK_V3_WORD || p->kinds[i] == FREAK_V3_C_WORD)) freak_v3_words_live--;
    return value;
}
void freak_v3_shape_set_owned(int64_t h, int64_t i, int64_t value) {
    freak_v3_container *p = freak_v3_field(h, i); int64_t kind = p->kinds[i];
    if (kind == FREAK_V3_SHAPE) freak_v3_no_cycle(h, value);
    if (p->data[i] == value) {
        if (kind == FREAK_V3_SHAPE && value) freak_v3_shape_release(value);
        return;
    }
    freak_v3_drop(kind, p->data[i]); p->data[i] = value;
    if (value && (kind == FREAK_V3_WORD || kind == FREAK_V3_C_WORD)) freak_v3_words_live++;
}
static void freak_v3_word_kind(freak_v3_container *p, int64_t kind) {
    (void)p;
    if (kind != FREAK_V3_C_WORD) freak_v3_fail("C word adapter used with a different element kind");
}
void freak_v3_array_push_word(int64_t h, freak_word v) {
    freak_v3_container *p = freak_v3_object(h, false); freak_v3_word_kind(p, p->kind);
    freak_v3_array_push(h, (int64_t)(intptr_t)&v);
}
freak_word freak_v3_array_get_word_at(int64_t h, int64_t i, int64_t site) {
    freak_v3_container *p = freak_v3_object(h, false); freak_v3_word_kind(p, p->kind);
    int64_t v = freak_v3_array_get_at(h, i, site);
    freak_word result = v ? *(freak_word *)(intptr_t)v : freak_word_lit("");
    return result;
}
freak_word freak_v3_array_get_word(int64_t h, int64_t i) { return freak_v3_array_get_word_at(h, i, 0); }
void freak_v3_array_set_word_at(int64_t h, int64_t i, freak_word v, int64_t site) {
    freak_v3_container *p = freak_v3_object(h, false); freak_v3_word_kind(p, p->kind);
    freak_v3_array_set_at(h, i, (int64_t)(intptr_t)&v, site);
}
void freak_v3_array_set_word(int64_t h, int64_t i, freak_word v) { freak_v3_array_set_word_at(h, i, v, 0); }
freak_word freak_v3_array_pop_word(int64_t h) {
    freak_v3_container *p = freak_v3_object(h, false); freak_v3_word_kind(p, p->kind);
    if (p->length <= 0) freak_v3_index(p, 0);
    int64_t stored = p->data[--p->length];
    if (!stored) return freak_word_lit("");
    freak_word *wrapper = (freak_word *)(intptr_t)stored;
    freak_word result = *wrapper;
    free(wrapper);
    freak_v3_words_live--;
    return result;
}
int64_t freak_v3_array_filled_word(int64_t n, freak_word v) {
    return freak_v3_array_filled(FREAK_V3_C_WORD, n, (int64_t)(intptr_t)&v);
}
void freak_v3_shape_init_word(int64_t h, int64_t i, freak_word v) {
    freak_v3_shape_init(h, i, FREAK_V3_C_WORD, (int64_t)(intptr_t)&v);
}
freak_word freak_v3_shape_get_word(int64_t h, int64_t i) {
    freak_v3_container *p = freak_v3_field(h, i); freak_v3_word_kind(p, p->kinds[i]);
    int64_t v = p->data[i]; freak_word result = v ? *(freak_word *)(intptr_t)v : freak_word_lit("");
    return result;
}
void freak_v3_shape_set_word(int64_t h, int64_t i, freak_word v) {
    freak_v3_container *p = freak_v3_field(h, i); freak_v3_word_kind(p, p->kinds[i]);
    freak_v3_shape_set(h, i, (int64_t)(intptr_t)&v);
}
/* List == compares contents: same length and pairwise-equal elements.
   num elements compare as doubles (so NaN never equals itself); words compare
   bytes. Shape elements are rejected by the checker before lowering. */
int64_t freak_v3_array_equals(int64_t a, int64_t b) {
    freak_v3_container *p = freak_v3_object(a, false);
    freak_v3_container *q = freak_v3_object(b, false);
    if (p->kind != q->kind) freak_v3_fail("list comparison between different element kinds");
    if (p->kind == FREAK_V3_SHAPE) freak_v3_fail("list comparison of shape elements is not supported");
    if (p->length != q->length) return 0;
    if (p->kind == FREAK_V3_BOOL) return memcmp(p->data, q->data, (size_t)p->length) == 0;
    for (int64_t i = 0; i < p->length; i++) {
        int64_t x = p->data[i], y = q->data[i];
        if (p->kind == FREAK_V3_NUM) {
            double dx, dy;
            memcpy(&dx, &x, sizeof(dx)); memcpy(&dy, &y, sizeof(dy));
            if (!(dx == dy)) return 0;
        } else if (p->kind == FREAK_V3_WORD) {
            if (!freak_llvm_word_eq(x, y)) return 0;
        } else if (p->kind == FREAK_V3_C_WORD) {
            freak_word wx = x ? *(freak_word *)(intptr_t)x : freak_word_lit("");
            freak_word wy = y ? *(freak_word *)(intptr_t)y : freak_word_lit("");
            if (!freak_word_eq(wx, wy)) return 0;
        } else if (x != y) return 0;
    }
    return 1;
}
/* ---- List helpers: word.split, list.join, list.contains (V3.5) ---- */
static bool freak_v3_word_slot_eq(freak_v3_container *p, int64_t stored, int64_t wanted) {
    if (p->kind == FREAK_V3_WORD) return freak_llvm_word_eq(stored, wanted) != 0;
    freak_word a = stored ? *(freak_word *)(intptr_t)stored : freak_word_lit("");
    freak_word b = wanted ? *(freak_word *)(intptr_t)wanted : freak_word_lit("");
    return freak_word_eq(a, b);
}
/* `value` is a slot value: int/bool as is, num as bits, a word as an LLVM
   word pointer (LLVM lists) or a freak_word* (C lists). */
int64_t freak_v3_array_contains(int64_t h, int64_t value) {
    freak_v3_container *p = freak_v3_object(h, false);
    if (p->kind == FREAK_V3_SHAPE) freak_v3_fail("contains on a list of shapes is not supported");
    if (p->kind == FREAK_V3_BOOL) return memchr(p->data, freak_v3_bool_value(value), (size_t)p->length) != NULL;
    for (int64_t i = 0; i < p->length; i++) {
        int64_t x = p->data[i];
        if (p->kind == FREAK_V3_NUM) {
            double dx, dv;
            memcpy(&dx, &x, sizeof(dx)); memcpy(&dv, &value, sizeof(dv));
            if (dx == dv) return 1;
        } else if (p->kind == FREAK_V3_WORD || p->kind == FREAK_V3_C_WORD) {
            if (freak_v3_word_slot_eq(p, x, value)) return 1;
        } else if (x == value) return 1;
    }
    return 0;
}
int64_t freak_v3_array_contains_word(int64_t h, freak_word value) {
    freak_v3_container *p = freak_v3_object(h, false); freak_v3_word_kind(p, p->kind);
    return freak_v3_array_contains(h, (int64_t)(intptr_t)&value);
}

int64_t freak_v3_array_extremum_by(int64_t h, int64_t field_index, int64_t want_max) {
    freak_v3_container *list = freak_v3_object(h, false);
    if (list->kind != FREAK_V3_SHAPE) freak_v3_fail("min_by and max_by require a list of shapes");
    if (list->length == 0) {
        freak_v3_fail(want_max ? "max_by on an empty list" : "min_by on an empty list");
    }

    int64_t winner = list->data[0];
    freak_v3_container *first = freak_v3_field(winner, field_index);
    unsigned char kind = first->kinds[field_index];
    if (kind != FREAK_V3_INT && kind != FREAK_V3_NUM) freak_v3_fail("min_by and max_by require a numeric field");
    int64_t best = first->data[field_index];

    for (int64_t i = 1; i < list->length; i++) {
        freak_v3_container *shape = freak_v3_field(list->data[i], field_index);
        if (shape->kinds[field_index] != kind) freak_v3_fail("min_by or max_by field kind mismatch");
        int64_t candidate = shape->data[field_index];
        bool better;
        if (kind == FREAK_V3_NUM) {
            double key = freak_v3_bits_num(candidate);
            double best_key = freak_v3_bits_num(best);
            better = !isnan(key) && (isnan(best_key) || (want_max ? key > best_key : key < best_key));
        } else {
            better = want_max ? candidate > best : candidate < best;
        }
        if (better) {
            best = candidate;
            winner = list->data[i];
        }
    }
    return freak_v3_shape_retain(winner);
}

/* Separator bytes for one element; `tag` says how int-kind slots print
   (0 int, 1 num, 2 bool, 3 word). Returns an owned or literal C word. */
static freak_word freak_v3_join_piece(freak_v3_container *p, int64_t x, int64_t tag) {
    if (p->kind == FREAK_V3_WORD) return freak_llvm_word_view(x);
    if (p->kind == FREAK_V3_C_WORD) return x ? *(freak_word *)(intptr_t)x : freak_word_lit("");
    if (p->kind == FREAK_V3_NUM || tag == 1) {
        double d; memcpy(&d, &x, sizeof(d));
        return freak_format_num(d);
    }
    if (tag == 2 || p->kind == FREAK_V3_BOOL) return freak_word_lit(x ? "true" : "false");
    return freak_word_from_int(x);
}
static char *freak_v3_join_bytes(int64_t h, const char *sep, size_t sep_len, int64_t tag, size_t *out_len) {
    freak_v3_container *p = freak_v3_object(h, false);
    if (p->kind == FREAK_V3_SHAPE) freak_v3_fail("join on a list of shapes is not supported");
    bool owned_pieces = p->kind == FREAK_V3_INT || p->kind == FREAK_V3_NUM;
    size_t total = 0, capacity = 64;
    char *buffer = freak_v3_alloc(capacity, 1);
    for (int64_t i = 0; i < p->length; i++) {
        freak_word piece = freak_v3_join_piece(p, freak_v3_slot_get(p, i), tag);
        size_t need = piece.length + (i ? sep_len : 0);
        if (need > SIZE_MAX - total - 1) freak_v3_fail("joined word is too large");
        if (total + need + 1 > capacity) {
            while (total + need + 1 > capacity) {
                if (capacity > SIZE_MAX / 2) freak_v3_fail("joined word is too large");
                capacity *= 2;
            }
            char *grown = realloc(buffer, capacity);
            if (!grown) freak_v3_fail("out of memory joining a list");
            buffer = grown;
        }
        if (i && sep_len) { memcpy(buffer + total, sep, sep_len); total += sep_len; }
        if (piece.length) { memcpy(buffer + total, piece.data, piece.length); total += piece.length; }
        if (owned_pieces) freak_word_release_owned(&piece);
    }
    buffer[total] = '\0';
    *out_len = total;
    return buffer;
}
freak_word freak_v3_array_join(int64_t h, freak_word sep, int64_t tag) {
    size_t length = 0;
    char *bytes = freak_v3_join_bytes(h, sep.data ? sep.data : "", sep.length, tag, &length);
    return freak_word_own(bytes, length);
}
int64_t freak_llvm_v3_array_join(int64_t h, int64_t sep, int64_t tag) {
    freak_word separator = freak_llvm_word_view(sep);
    size_t length = 0;
    char *bytes = freak_v3_join_bytes(h, separator.data, separator.length, tag, &length);
    return freak_llvm_word_adopt_sized((int64_t)(intptr_t)bytes, length);
}
/* "a,b,,c".split(",") is ["a", "b", "", "c"]; "".split(",") is [""]. An
   empty separator does not split: the result holds the whole word. */
static int64_t freak_v3_split_bytes(const char *text, size_t length, const char *sep, size_t sep_len, bool llvm) {
    int64_t kind = llvm ? FREAK_V3_WORD : FREAK_V3_C_WORD;
    int64_t h = freak_v3_new(false, kind, 0);
    size_t start = 0, i = 0;
    for (;;) {
        bool at_end = i >= length || sep_len == 0 || i + sep_len > length;
        bool hit = !at_end && memcmp(text + i, sep, sep_len) == 0;
        if (!hit && !at_end) { i++; continue; }
        size_t end = hit ? i : length;
        size_t piece = end - start;
        char *copy = freak_v3_alloc(piece + 1, 1);
        if (piece) memcpy(copy, text + start, piece);
        copy[piece] = '\0';
        int64_t slot;
        if (llvm) slot = freak_llvm_word_adopt_sized((int64_t)(intptr_t)copy, piece);
        else {
            freak_word *wrapper = freak_v3_alloc(1, sizeof(freak_word));
            *wrapper = freak_word_own(copy, piece);
            slot = (int64_t)(intptr_t)wrapper;
        }
        freak_v3_container *p = freak_v3_object(h, false);
        if (p->length == p->capacity) freak_v3_array_reserve(h, p->capacity * 2);
        p = freak_v3_object(h, false);
        p->data[p->length++] = slot;
        freak_v3_words_live++;
        if (!hit) break;
        i += sep_len;
        start = i;
    }
    return h;
}
int64_t freak_word_split(freak_word w, freak_word sep) {
    return freak_v3_split_bytes(w.data ? w.data : "", w.length, sep.data ? sep.data : "", sep.length, false);
}
int64_t freak_llvm_v3_word_split(int64_t w, int64_t sep) {
    freak_word text = freak_llvm_word_view(w), separator = freak_llvm_word_view(sep);
    return freak_v3_split_bytes(text.data, text.length, separator.data, separator.length, true);
}
int64_t freak_v3_num_bits(double value) { int64_t bits; memcpy(&bits, &value, sizeof(bits)); return bits; }
double freak_v3_bits_num(int64_t value) { double number; memcpy(&number, &value, sizeof(number)); return number; }
int64_t freak_v3_live_arrays(void) { return freak_v3_arrays_live; }
int64_t freak_v3_live_shapes(void) { return freak_v3_shapes_live; }
int64_t freak_v3_live_words(void) { return freak_v3_words_live; }

/* Shares the word and ByteBuffer owners above; not a second runtime. */
#include "freak_v35_process.inc"
#include "freak_v35_fs.inc"

/* ------------------------------------------------------------------ */
/*  std::crypto floor: SHA-256, HMAC-SHA-256, PBKDF2-HMAC-SHA-256      */
/* ------------------------------------------------------------------ */

/* Byte-oriented primitives over ByteBuffer handles for protocol code
   (SCRAM logins, signed tokens). Results are appended to `out`; each call
   gives back 1, or 0 for a bad argument or a buffer already in a failed
   state (nothing is appended then). FIPS 180-4 / RFC 2104 / RFC 8018. */
typedef struct {
    uint32_t state[8];
    uint64_t length;
    unsigned char block[64];
    size_t used;
} freak_crypto_sha256_ctx;

static void freak_crypto_sha256_init(freak_crypto_sha256_ctx *ctx) {
    static const uint32_t initial[8] = {
        0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
        0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19
    };
    memcpy(ctx->state, initial, sizeof(initial));
    ctx->length = 0;
    ctx->used = 0;
}

static void freak_crypto_sha256_update(
        freak_crypto_sha256_ctx *ctx, const unsigned char *data, size_t length) {
    ctx->length += (uint64_t)length;
    if (ctx->used) {
        size_t take = 64 - ctx->used;
        if (take > length) take = length;
        memcpy(ctx->block + ctx->used, data, take);
        ctx->used += take; data += take; length -= take;
        if (ctx->used < 64) return;
        freak_fs_sha_block(ctx->state, ctx->block);
        ctx->used = 0;
    }
    while (length >= 64) { freak_fs_sha_block(ctx->state, data); data += 64; length -= 64; }
    if (length) { memcpy(ctx->block, data, length); ctx->used = length; }
}

static void freak_crypto_sha256_final(freak_crypto_sha256_ctx *ctx, unsigned char digest[32]) {
    uint64_t bits = ctx->length * 8;
    unsigned char pad[72] = {0x80};
    size_t pad_length = ctx->used < 56 ? 56 - ctx->used : 120 - ctx->used;
    for (unsigned i = 0; i < 8; i++) pad[pad_length + i] = (unsigned char)(bits >> (56 - 8 * i));
    uint64_t saved = ctx->length;
    freak_crypto_sha256_update(ctx, pad, pad_length + 8);
    ctx->length = saved;
    for (unsigned i = 0; i < 8; i++) {
        digest[i * 4] = (unsigned char)(ctx->state[i] >> 24);
        digest[i * 4 + 1] = (unsigned char)(ctx->state[i] >> 16);
        digest[i * 4 + 2] = (unsigned char)(ctx->state[i] >> 8);
        digest[i * 4 + 3] = (unsigned char)ctx->state[i];
    }
}

typedef struct { freak_crypto_sha256_ctx inner, outer; } freak_crypto_hmac_key;

static void freak_crypto_hmac_prepare(
        freak_crypto_hmac_key *key, const unsigned char *secret, size_t length) {
    unsigned char block[64] = {0};
    if (length > 64) {
        freak_crypto_sha256_ctx digest;
        freak_crypto_sha256_init(&digest);
        freak_crypto_sha256_update(&digest, secret, length);
        freak_crypto_sha256_final(&digest, block);
    } else if (length) {
        memcpy(block, secret, length);
    }
    unsigned char inner_pad[64], outer_pad[64];
    for (unsigned i = 0; i < 64; i++) {
        inner_pad[i] = (unsigned char)(block[i] ^ 0x36);
        outer_pad[i] = (unsigned char)(block[i] ^ 0x5c);
    }
    freak_crypto_sha256_init(&key->inner);
    freak_crypto_sha256_update(&key->inner, inner_pad, 64);
    freak_crypto_sha256_init(&key->outer);
    freak_crypto_sha256_update(&key->outer, outer_pad, 64);
}

static void freak_crypto_hmac(
        const freak_crypto_hmac_key *key, const unsigned char *message, size_t length,
        const unsigned char *more, size_t more_length, unsigned char mac[32]) {
    freak_crypto_sha256_ctx ctx = key->inner;
    freak_crypto_sha256_update(&ctx, message, length);
    if (more_length) freak_crypto_sha256_update(&ctx, more, more_length);
    unsigned char inner[32];
    freak_crypto_sha256_final(&ctx, inner);
    ctx = key->outer;
    freak_crypto_sha256_update(&ctx, inner, 32);
    freak_crypto_sha256_final(&ctx, mac);
}

static freak_byte_buffer_record *freak_crypto_input(int64_t handle, const char *operation) {
    freak_byte_buffer_record *buffer = freak_byte_buffer_require(handle, operation);
    return buffer->status == FREAK_BYTE_BUFFER_OK ? buffer : NULL;
}

static const unsigned char *freak_crypto_bytes(freak_byte_buffer_record *buffer) {
    static const unsigned char empty[1] = {0};
    return buffer->length ? buffer->data : empty;
}

int64_t freak_crypto_sha256(int64_t data, int64_t out) {
    freak_byte_buffer_record *input = freak_crypto_input(data, "crypto_sha256");
    freak_byte_buffer_record *output = freak_crypto_input(out, "crypto_sha256");
    if (!input || !output) return 0;
    freak_crypto_sha256_ctx ctx;
    unsigned char digest[32];
    freak_crypto_sha256_init(&ctx);
    freak_crypto_sha256_update(&ctx, freak_crypto_bytes(input), input->length);
    freak_crypto_sha256_final(&ctx, digest);
    freak_byte_buffer_append_bytes(output, digest, 32);
    return output->status == FREAK_BYTE_BUFFER_OK ? 1 : 0;
}

int64_t freak_crypto_hmac_sha256(int64_t key, int64_t message, int64_t out) {
    freak_byte_buffer_record *secret = freak_crypto_input(key, "crypto_hmac_sha256");
    freak_byte_buffer_record *input = freak_crypto_input(message, "crypto_hmac_sha256");
    freak_byte_buffer_record *output = freak_crypto_input(out, "crypto_hmac_sha256");
    if (!secret || !input || !output) return 0;
    freak_crypto_hmac_key prepared;
    unsigned char mac[32];
    freak_crypto_hmac_prepare(&prepared, freak_crypto_bytes(secret), secret->length);
    freak_crypto_hmac(&prepared, freak_crypto_bytes(input), input->length, NULL, 0, mac);
    freak_byte_buffer_append_bytes(output, mac, 32);
    return output->status == FREAK_BYTE_BUFFER_OK ? 1 : 0;
}

/* PBKDF2 with HMAC-SHA-256: `length` derived bytes (1 to 1 MiB) after
   `rounds` iterations (1 to 100,000,000). */
int64_t freak_crypto_pbkdf2_sha256(
        int64_t password, int64_t salt, int64_t rounds, int64_t length, int64_t out) {
    freak_byte_buffer_record *secret = freak_crypto_input(password, "crypto_pbkdf2_sha256");
    freak_byte_buffer_record *seasoning = freak_crypto_input(salt, "crypto_pbkdf2_sha256");
    freak_byte_buffer_record *output = freak_crypto_input(out, "crypto_pbkdf2_sha256");
    if (!secret || !seasoning || !output) return 0;
    if (rounds < 1 || rounds > 100000000 || length < 1 || length > 1048576) return 0;
    freak_crypto_hmac_key prepared;
    freak_crypto_hmac_prepare(&prepared, freak_crypto_bytes(secret), secret->length);
    /* the salt may be the output buffer itself: copy it before appending */
    size_t salt_length = seasoning->length;
    unsigned char *salt_copy = (unsigned char *)malloc(salt_length ? salt_length : 1);
    if (!salt_copy) freak_byte_buffer_fail("out of memory deriving a key");
    if (salt_length) memcpy(salt_copy, seasoning->data, salt_length);
    int64_t left = length;
    for (uint32_t block = 1; left > 0; block++) {
        unsigned char counter[4] = {
            (unsigned char)(block >> 24), (unsigned char)(block >> 16),
            (unsigned char)(block >> 8), (unsigned char)block
        };
        unsigned char u[32], t[32];
        freak_crypto_hmac(&prepared, salt_copy, salt_length, counter, 4, u);
        memcpy(t, u, 32);
        for (int64_t round = 1; round < rounds; round++) {
            freak_crypto_hmac(&prepared, u, 32, NULL, 0, u);
            for (unsigned i = 0; i < 32; i++) t[i] ^= u[i];
        }
        size_t take = left < 32 ? (size_t)left : 32;
        freak_byte_buffer_append_bytes(output, t, take);
        left -= (int64_t)take;
    }
    memset(&prepared, 0, sizeof(prepared));
    free(salt_copy);
    return output->status == FREAK_BYTE_BUFFER_OK ? 1 : 0;
}

/* `count` bytes (0 to 1 MiB) from the OS secure generator, appended. */
int64_t freak_os_random_fill(int64_t out, int64_t count) {
    freak_byte_buffer_record *output = freak_crypto_input(out, "random_secure_fill");
    if (!output || count < 0 || count > 1048576) return 0;
    unsigned char chunk[256];
    while (count > 0) {
        size_t take = count < 256 ? (size_t)count : 256;
        freak_os_random_bytes(chunk, take);
        freak_byte_buffer_append_bytes(output, chunk, take);
        count -= (int64_t)take;
    }
    freak_secure_wipe(chunk, sizeof(chunk));
    return output->status == FREAK_BYTE_BUFFER_OK ? 1 : 0;
}

/* Zero every byte a ByteBuffer holds (its whole capacity, not just its
   length) with freak_secure_wipe, then empty it (length and read position
   0). The status is kept, and a failed buffer is wiped too: a secret must
   be destroyable whatever happened to it. Bytes a buffer left behind when it
   grew (realloc) are out of reach; size secret buffers up front. */
int64_t freak_crypto_wipe(int64_t buffer) {
    freak_byte_buffer_record *record = freak_byte_buffer_require(buffer, "crypto_wipe");
    freak_secure_wipe(record->data, record->capacity);
    record->length = 0;
    record->cursor = 0;
    return 1;
}

/* ------------------------------------------------------------------ */
/*  Bridge for the optional TLS unit (freak_tls.c)                     */
/* ------------------------------------------------------------------ */

/* Filled in by freak_tls.c at start-up when a program links std::tls. */
const freak_tls_c_api *freak_tls_api = NULL;

/* The OS socket behind a live TCP stream handle. False, never a stop, for a
   stale, closed, failed or listening handle: TLS turns that into an error. */
bool freak_tls_bridge_socket(int64_t tcp_handle, uintptr_t *native_socket) {
    int64_t slot = freak_tcp_socket_slot_for_handle(tcp_handle);
    if (slot < 0) return false;
    freak_tcp_socket_record *record = &freak_tcp_sockets[slot];
    if (record->status != FREAK_TCP_SOCKET_OK ||
            record->role != FREAK_TCP_SOCKET_ROLE_STREAM ||
            record->native_socket == FREAK_INVALID_NATIVE_SOCKET) return false;
    *native_socket = (uintptr_t)record->native_socket;
    return true;
}

/* A read-only view of a ByteBuffer, or NULL when its status isn't 0. */
const unsigned char *freak_tls_bridge_bytes(int64_t buffer, size_t *length) {
    freak_byte_buffer_record *record = freak_byte_buffer_require(buffer, "tls");
    if (record->status != FREAK_BYTE_BUFFER_OK) return NULL;
    static const unsigned char empty[1] = {0};
    *length = record->length;
    return record->length ? record->data : empty;
}

bool freak_tls_bridge_append(int64_t buffer, const unsigned char *data, size_t length) {
    freak_byte_buffer_record *record = freak_byte_buffer_require(buffer, "tls");
    freak_byte_buffer_append_bytes(record, data, length);
    return record->status == FREAK_BYTE_BUFFER_OK;
}

/* Room for `count` more bytes at the end of a buffer (NULL if it can't
   grow); freak_tls_bridge_commit then keeps the bytes actually written. */
unsigned char *freak_tls_bridge_reserve(int64_t buffer, size_t count) {
    freak_byte_buffer_record *record = freak_byte_buffer_require(buffer, "tls");
    if (record->status != FREAK_BYTE_BUFFER_OK) return NULL;
    if (!freak_byte_buffer_ensure_append(record, count)) return NULL;
    return record->data + record->length;
}

void freak_tls_bridge_commit(int64_t buffer, size_t count) {
    freak_byte_buffer_record *record = freak_byte_buffer_require(buffer, "tls");
    if (count > record->capacity - record->length) {
        freak_byte_buffer_fail("TLS committed more bytes than it reserved");
    }
    record->length += count;
    freak_word_foundation_audit_byte_buffer_copy(count);
}

void freak_tls_bridge_random(unsigned char *out, size_t length) {
    freak_os_random_bytes(out, length);
}
#include "freak_v35_json.inc"
#include "freak_v35_http.inc"
#include "freak_v35_oni.inc"

/* ------------------------------------------------------------------ */
/* IRBuilder bridge stubs (freak_ib2_*)                               */
/*                                                                    */
/* The V3.5 LLVM emitter can lower straight into an in-process LLVM   */
/* module through src/compiler/v3/llvm_builder/ib_bridge.c. Builds    */
/* that link the real bridge define FREAK_IB2_LINKED; every other     */
/* build of the compiler sources links these stubs, reports the       */
/* builder as unavailable and keeps the textual .ll path.             */
/* ------------------------------------------------------------------ */
#ifndef FREAK_IB2_LINKED
int64_t freak_ib2_bind(freak_word l) { (void)l; return 0; }
int64_t freak_ib2_available(void) { return 0; }
freak_word freak_ib2_version(void) { return freak_word_lit(""); }
int64_t freak_ib2_open(freak_word m, freak_word f, freak_word d) { (void)m; (void)f; (void)d; return 0; }
freak_word freak_ib2_error(void) { return freak_word_lit("this freak was built without the LLVM IRBuilder"); }
int64_t freak_ib2_close(void) { return 0; }
int64_t freak_ib2_finish(freak_word o, int64_t k, freak_word t, int64_t opt) { (void)o; (void)k; (void)t; (void)opt; return 0; }
int64_t freak_ib2_declare(freak_word n, int64_t v, int64_t p) { (void)n; (void)v; (void)p; return 0; }
int64_t freak_ib2_declare_support(int64_t k) { (void)k; return 0; }
int64_t freak_ib2_global(freak_word n) { (void)n; return 0; }
int64_t freak_ib2_string(freak_word n, freak_word t) { (void)n; (void)t; return 0; }
int64_t freak_ib2_string_raw(freak_word n, freak_word t) { (void)n; (void)t; return 0; }
int64_t freak_ib2_string_lit(freak_word n, freak_word t) { (void)n; (void)t; return 0; }
int64_t freak_ib2_begin_function(freak_word s, int64_t r, int64_t p, freak_word d, int64_t l) { (void)s; (void)r; (void)p; (void)d; (void)l; return 0; }
int64_t freak_ib2_end_function(void) { return 0; }
int64_t freak_ib2_label(freak_word n) { (void)n; return 0; }
int64_t freak_ib2_set_line(int64_t l) { (void)l; return 0; }
int64_t freak_ib2_call(freak_word r, freak_word c, freak_word a, int64_t v) { (void)r; (void)c; (void)a; (void)v; return 0; }
int64_t freak_ib2_call1(freak_word r, freak_word c, freak_word a0, int64_t v) { (void)r; (void)c; (void)a0; (void)v; return 0; }
int64_t freak_ib2_call2(freak_word r, freak_word c, freak_word a0, freak_word a1, int64_t v) { (void)r; (void)c; (void)a0; (void)a1; (void)v; return 0; }
int64_t freak_ib2_call3(freak_word r, freak_word c, freak_word a0, freak_word a1, freak_word a2, int64_t v) { (void)r; (void)c; (void)a0; (void)a1; (void)a2; (void)v; return 0; }
int64_t freak_ib2_load(freak_word r, freak_word p) { (void)r; (void)p; return 0; }
int64_t freak_ib2_store(freak_word v, freak_word p) { (void)v; (void)p; return 0; }
int64_t freak_ib2_alloca(freak_word r) { (void)r; return 0; }
int64_t freak_ib2_int(freak_word r, freak_word o, freak_word a, freak_word b) { (void)r; (void)o; (void)a; (void)b; return 0; }
int64_t freak_ib2_icmp(freak_word r, freak_word o, freak_word a, freak_word b) { (void)r; (void)o; (void)a; (void)b; return 0; }
int64_t freak_ib2_fcmp(freak_word r, freak_word o, freak_word a, freak_word b) { (void)r; (void)o; (void)a; (void)b; return 0; }
int64_t freak_ib2_float(freak_word r, freak_word o, freak_word a, freak_word b) { (void)r; (void)o; (void)a; (void)b; return 0; }
int64_t freak_ib2_cast(freak_word r, freak_word k, freak_word v) { (void)r; (void)k; (void)v; return 0; }
int64_t freak_ib2_and1(freak_word r, freak_word a, freak_word b) { (void)r; (void)a; (void)b; return 0; }
int64_t freak_ib2_string_pointer(freak_word r, freak_word g) { (void)r; (void)g; return 0; }
int64_t freak_ib2_br(freak_word l) { (void)l; return 0; }
int64_t freak_ib2_cond_br(freak_word c, freak_word t, freak_word e, int64_t cold) { (void)c; (void)t; (void)e; (void)cold; return 0; }
int64_t freak_ib2_phi2(freak_word r, freak_word a, freak_word ab, freak_word b, freak_word bb) { (void)r; (void)a; (void)ab; (void)b; (void)bb; return 0; }
int64_t freak_ib2_overflow(freak_word r, freak_word o, freak_word a, freak_word b) { (void)r; (void)o; (void)a; (void)b; return 0; }
int64_t freak_ib2_extract(freak_word r, freak_word p, int64_t i) { (void)r; (void)p; (void)i; return 0; }
int64_t freak_ib2_ret(freak_word v) { (void)v; return 0; }
int64_t freak_ib2_ret_void(void) { return 0; }
int64_t freak_ib2_ret_i32(freak_word v) { (void)v; return 0; }
int64_t freak_ib2_unreachable(void) { return 0; }
int64_t freak_ib2_integer_failure(freak_word e) { (void)e; return 0; }
int64_t freak_ib2_declare_typed(freak_word s, freak_word r, freak_word p) { (void)s; (void)r; (void)p; return 0; }
int64_t freak_ib2_global_pointer(freak_word n) { (void)n; return 0; }
int64_t freak_ib2_begin_function_typed(freak_word s, freak_word r, freak_word p) { (void)s; (void)r; (void)p; return 0; }
int64_t freak_ib2_call_typed(freak_word d, freak_word c, freak_word r, freak_word a) { (void)d; (void)c; (void)r; (void)a; return 0; }
int64_t freak_ib2_convert(freak_word d, freak_word o, freak_word f, freak_word v, freak_word t) { (void)d; (void)o; (void)f; (void)v; (void)t; return 0; }
int64_t freak_ib2_ret_typed(freak_word t, freak_word v) { (void)t; (void)v; return 0; }
#endif

/* The standalone object bridge is an explicit static Linux x86-64 opt-in,
 * even when a normal application IRBuilder is linked on this platform. */
#ifndef FREAK_IB2_EMBEDDED_OBJECT
int64_t freak_ib2_r2f_available(void) { return 0; }
int64_t freak_ib2_r2f_open(void) { return 0; }
int64_t freak_ib2_r2f_begin_export(freak_word s, freak_word p) { (void)s; (void)p; return 0; }
int64_t freak_ib2_r2f_finish(freak_byte_buffer_handle o, freak_word t, int64_t n) { (void)o; (void)t; (void)n; return 0; }
int64_t freak_ib2_emit_text_word(freak_word i, freak_byte_buffer_handle o, freak_word t, int64_t n) { (void)i; (void)o; (void)t; (void)n; return 0; }
int64_t freak_ib2_emit_text_object(freak_word i, freak_word o, freak_word t, int64_t n) { (void)i; (void)o; (void)t; (void)n; return 0; }
int64_t freak_ib2_r2f_batch_reset(void) { return 0; }
int64_t freak_ib2_r2f_batch_detach(int64_t slot) { (void)slot; return 0; }
int64_t freak_ib2_r2f_batch_set_text(int64_t slot, freak_word ir_text) { (void)slot; (void)ir_text; return 0; }
int64_t freak_ib2_r2f_batch_emit(int64_t count, int64_t opt) { (void)count; (void)opt; return 0; }
int64_t freak_ib2_r2f_batch_take(int64_t slot, unsigned char **out_bytes, size_t *out_len) { (void)slot; if (out_bytes) *out_bytes = NULL; if (out_len) *out_len = 0; return 0; }
#endif

#include "freak_r2f_native.inc"

/* ===================================================================
 * Native FFI (bible section 16): dynamic loading and std::ffi helpers.
 *
 * extern [C, load="name"] members call freak_ffi_lazy() on first use. It
 * opens the library (searching next to the executable first, then the
 * platform loader's normal search), resolves the symbol and caches it in
 * the member's private slot. Failure is fatal and names the library.
 * =================================================================== */
#ifdef _WIN32
typedef HMODULE freak_ffi_handle;
#else
#include <dlfcn.h>
typedef void *freak_ffi_handle;
#endif

static char freak_ffi_error_text[1024];

static void freak_ffi_set_error(const char *prefix, const char *name) {
#ifdef _WIN32
    DWORD code = GetLastError();
    char detail[512] = {0};
    if (!FormatMessageA(FORMAT_MESSAGE_FROM_SYSTEM | FORMAT_MESSAGE_IGNORE_INSERTS, NULL, code,
            0, detail, (DWORD)sizeof(detail), NULL)) {
        snprintf(detail, sizeof(detail), "Windows error %lu", (unsigned long)code);
    }
    size_t n = strlen(detail);
    while (n > 0 && (detail[n - 1] == '\n' || detail[n - 1] == '\r' || detail[n - 1] == ' ')) detail[--n] = '\0';
    snprintf(freak_ffi_error_text, sizeof(freak_ffi_error_text), "%s '%s': %s", prefix, name, detail);
#else
    const char *detail = dlerror();
    snprintf(freak_ffi_error_text, sizeof(freak_ffi_error_text), "%s '%s': %s", prefix, name,
             detail ? detail : "unknown loader error");
#endif
}

static freak_ffi_handle freak_ffi_open_exact(const char *path) {
#ifdef _WIN32
    int wide_len = MultiByteToWideChar(CP_UTF8, 0, path, -1, NULL, 0);
    if (wide_len <= 0) return LoadLibraryA(path);
    wchar_t *wide = (wchar_t *)malloc((size_t)wide_len * sizeof(wchar_t));
    if (!wide) return NULL;
    MultiByteToWideChar(CP_UTF8, 0, path, -1, wide, wide_len);
    /* LoadLibrary documents backslashes only. */
    for (wchar_t *c = wide; *c; c++) if (*c == L'/') *c = L'\\';
    HMODULE handle = LoadLibraryW(wide);
    free(wide);
    return handle;
#else
    return dlopen(path, RTLD_NOW | RTLD_LOCAL);
#endif
}

static int freak_ffi_has_separator(const char *name) {
    return strchr(name, '/') != NULL || strchr(name, '\\') != NULL;
}

static int freak_ffi_has_library_suffix(const char *name) {
    return strstr(name, ".so") != NULL || strstr(name, ".dll") != NULL ||
           strstr(name, ".dylib") != NULL || strstr(name, ".DLL") != NULL;
}

static int freak_ffi_is_absolute(const char *name) {
    if (name[0] == '/' || name[0] == '\\') return 1;
    return ((name[0] >= 'A' && name[0] <= 'Z') || (name[0] >= 'a' && name[0] <= 'z')) && name[1] == ':';
}

/* Tries `candidate` next to the executable, then through the system loader. */
static freak_ffi_handle freak_ffi_open_candidate(const char *candidate, const char *exe_dir) {
    char joined[4096];
    freak_ffi_handle handle = NULL;
    if (exe_dir && exe_dir[0] && !freak_ffi_is_absolute(candidate)) {
        const char *leaf = candidate;
        if (leaf[0] == '.' && (leaf[1] == '/' || leaf[1] == '\\')) leaf += 2;
#ifdef _WIN32
        snprintf(joined, sizeof(joined), "%s\\%s", exe_dir, leaf);
#else
        snprintf(joined, sizeof(joined), "%s/%s", exe_dir, leaf);
#endif
        handle = freak_ffi_open_exact(joined);
        if (handle) return handle;
    }
    return freak_ffi_open_exact(candidate);
}

static freak_ffi_handle freak_ffi_open_named(const char *name) {
    if (!name || !name[0]) {
        snprintf(freak_ffi_error_text, sizeof(freak_ffi_error_text), "empty library name");
        return NULL;
    }
    char exe_dir[4096] = {0};
    freak_word exe = freak_process_executable_path();
    if (exe.length > 0 && exe.length < sizeof(exe_dir)) {
        memcpy(exe_dir, exe.data, exe.length);
        exe_dir[exe.length] = '\0';
        char *slash = strrchr(exe_dir, '/');
        char *back = strrchr(exe_dir, '\\');
        if (back && (!slash || back > slash)) slash = back;
        if (slash) *slash = '\0'; else exe_dir[0] = '\0';
    }
    freak_word_release_owned(&exe);
    freak_ffi_handle handle = NULL;
    if (freak_ffi_has_separator(name) || freak_ffi_has_library_suffix(name)) {
        handle = freak_ffi_open_candidate(name, exe_dir);
        if (!handle) freak_ffi_set_error("could not load library", name);
        return handle;
    }
    char candidate[1024];
#if defined(_WIN32)
    const char *patterns[] = {"%s.dll", "lib%s.dll", NULL};
#elif defined(__APPLE__)
    const char *patterns[] = {"lib%s.dylib", "%s.dylib", "lib%s.so", NULL};
#else
    const char *patterns[] = {"lib%s.so", "%s.so", NULL};
#endif
    for (int i = 0; patterns[i]; i++) {
        snprintf(candidate, sizeof(candidate), patterns[i], name);
        handle = freak_ffi_open_candidate(candidate, exe_dir);
        if (handle) return handle;
    }
    /* Report the first, most conventional spelling. */
    snprintf(candidate, sizeof(candidate), patterns[0], name);
    (void)freak_ffi_open_exact(candidate);
    freak_ffi_set_error("could not load library", name);
    return NULL;
}

static void *freak_ffi_lookup(freak_ffi_handle handle, const char *symbol) {
#ifdef _WIN32
    return (void *)GetProcAddress(handle, symbol);
#else
    dlerror();
    return dlsym(handle, symbol);
#endif
}

void *freak_ffi_lazy(const char *library, const char *symbol, void **cache) {
    void *resolved = __atomic_load_n(cache, __ATOMIC_ACQUIRE);
    if (resolved) return resolved;
    freak_ffi_handle handle = freak_ffi_open_named(library);
    if (!handle) {
        fflush(stdout);
        fprintf(stderr, "FFI: %s\n", freak_ffi_error_text);
        exit(1);
    }
    resolved = freak_ffi_lookup(handle, symbol);
    if (!resolved) {
        freak_ffi_set_error("could not find symbol", symbol);
        fflush(stdout);
        fprintf(stderr, "FFI: %s in library '%s'\n", freak_ffi_error_text, library);
        exit(1);
    }
    __atomic_store_n(cache, resolved, __ATOMIC_RELEASE);
    return resolved;
}

/* std::ffi: C strings and raw memory. Addresses travel as FREAK ints. */
int64_t freak_ffi_cstring(freak_word text) {
    char *copy = (char *)malloc(text.length + 1);
    if (!copy) freak_panic(freak_word_lit("out of memory in ffi::cstring"));
    if (text.length) memcpy(copy, text.data, text.length);
    copy[text.length] = '\0';
    return (int64_t)(intptr_t)copy;
}

freak_word freak_ffi_from_cstring(int64_t pointer) {
    const char *text = (const char *)(intptr_t)pointer;
    if (!text) return freak_word_lit("");
    size_t length = strlen(text);
    char *copy = (char *)malloc(length + 1);
    if (!copy) freak_panic(freak_word_lit("out of memory in ffi::from_cstring"));
    memcpy(copy, text, length + 1);
    return freak_word_own(copy, length);
}

int64_t freak_ffi_alloc(int64_t size) {
    if (size < 0) freak_panic(freak_word_lit("ffi::alloc size must not be negative"));
    void *memory = calloc(1, size ? (size_t)size : 1);
    if (!memory) freak_panic(freak_word_lit("out of memory in ffi::alloc"));
    return (int64_t)(intptr_t)memory;
}

void freak_ffi_free(int64_t pointer) { free((void *)(intptr_t)pointer); }

#define FREAK_FFI_ACCESS(SUFFIX, CTYPE) \
    int64_t freak_ffi_read_##SUFFIX(int64_t p) { CTYPE v; memcpy(&v, (const void *)(intptr_t)p, sizeof v); return (int64_t)v; } \
    void freak_ffi_write_##SUFFIX(int64_t p, int64_t value) { CTYPE v = (CTYPE)value; memcpy((void *)(intptr_t)p, &v, sizeof v); }
FREAK_FFI_ACCESS(i8, int8_t)
FREAK_FFI_ACCESS(u8, uint8_t)
FREAK_FFI_ACCESS(i16, int16_t)
FREAK_FFI_ACCESS(u16, uint16_t)
FREAK_FFI_ACCESS(i32, int32_t)
FREAK_FFI_ACCESS(u32, uint32_t)
FREAK_FFI_ACCESS(i64, int64_t)
#undef FREAK_FFI_ACCESS

double freak_ffi_read_f64(int64_t p) { double v; memcpy(&v, (const void *)(intptr_t)p, sizeof v); return v; }
double freak_ffi_read_f32(int64_t p) { float v; memcpy(&v, (const void *)(intptr_t)p, sizeof v); return (double)v; }
void freak_ffi_write_f64(int64_t p, double value) { memcpy((void *)(intptr_t)p, &value, sizeof value); }
void freak_ffi_write_f32(int64_t p, double value) { float v = (float)value; memcpy((void *)(intptr_t)p, &v, sizeof v); }

/* Manual loading: ffi::open / ffi::symbol / ffi::close / ffi::last_error. */
int64_t freak_ffi_open(freak_word name) {
    char path[4096];
    if (name.length >= sizeof(path)) { snprintf(freak_ffi_error_text, sizeof(freak_ffi_error_text), "library name too long"); return 0; }
    memcpy(path, name.data, name.length);
    path[name.length] = '\0';
    freak_ffi_error_text[0] = '\0';
    return (int64_t)(intptr_t)freak_ffi_open_named(path);
}

int64_t freak_ffi_symbol(int64_t library, freak_word name) {
    char symbol[1024];
    if (!library) { snprintf(freak_ffi_error_text, sizeof(freak_ffi_error_text), "ffi::symbol needs an open library"); return 0; }
    if (name.length >= sizeof(symbol)) { snprintf(freak_ffi_error_text, sizeof(freak_ffi_error_text), "symbol name too long"); return 0; }
    memcpy(symbol, name.data, name.length);
    symbol[name.length] = '\0';
    void *found = freak_ffi_lookup((freak_ffi_handle)(intptr_t)library, symbol);
    if (!found) freak_ffi_set_error("could not find symbol", symbol);
    return (int64_t)(intptr_t)found;
}

void freak_ffi_close(int64_t library) {
    if (!library) return;
#ifdef _WIN32
    FreeLibrary((HMODULE)(intptr_t)library);
#else
    dlclose((void *)(intptr_t)library);
#endif
}

freak_word freak_ffi_last_error(void) {
    size_t length = strlen(freak_ffi_error_text);
    char *copy = (char *)malloc(length + 1);
    if (!copy) freak_panic(freak_word_lit("out of memory in ffi::last_error"));
    memcpy(copy, freak_ffi_error_text, length + 1);
    return freak_word_own(copy, length);
}

/* LLVM-backend carriers: words are i64 handles and num travels as bits. */
int64_t freak_llvm_ffi_cstring(int64_t text) { return freak_ffi_cstring(freak_llvm_word_view(text)); }
int64_t freak_llvm_ffi_from_cstring(int64_t pointer) { return freak_llvm_word_take(freak_ffi_from_cstring(pointer)); }
int64_t freak_llvm_ffi_open(int64_t name) { return freak_ffi_open(freak_llvm_word_view(name)); }
int64_t freak_llvm_ffi_symbol(int64_t library, int64_t name) { return freak_ffi_symbol(library, freak_llvm_word_view(name)); }
int64_t freak_llvm_ffi_last_error(void) { return freak_llvm_word_take(freak_ffi_last_error()); }
int64_t freak_llvm_ffi_read_f64(int64_t p) { double v = freak_ffi_read_f64(p); int64_t bits; memcpy(&bits, &v, sizeof bits); return bits; }
int64_t freak_llvm_ffi_read_f32(int64_t p) { double v = freak_ffi_read_f32(p); int64_t bits; memcpy(&bits, &v, sizeof bits); return bits; }
void freak_llvm_ffi_write_f64(int64_t p, int64_t bits) { double v; memcpy(&v, &bits, sizeof v); freak_ffi_write_f64(p, v); }
void freak_llvm_ffi_write_f32(int64_t p, int64_t bits) { double v; memcpy(&v, &bits, sizeof v); freak_ffi_write_f32(p, v); }
