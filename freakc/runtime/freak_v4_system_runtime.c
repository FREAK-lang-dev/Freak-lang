#ifndef _WIN32
#define _POSIX_C_SOURCE 200809L
#endif

#include "freak_v4_system_runtime.h"
#include "freak_v4_word_runtime.h"
#include "freak_runtime.h"

#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <fcntl.h>
#ifdef _WIN32
#include <windows.h>
#include <shellapi.h>
#include <io.h>
#else
#include <unistd.h>
#endif

typedef struct {
    char *bytes;
    size_t length;
} freak_v4_argument;

static freak_v4_argument *freak_v4_arguments = NULL;
static size_t freak_v4_argument_count = 0;
static bool freak_v4_arguments_cleanup_registered = false;

static _Noreturn void freak_v4_system_fail(const char *reason) {
    fprintf(stderr, "FREAK: V4 system runtime: %s\n", reason);
    fflush(stderr);
    if (freak_v4_word_fail_exit) freak_v4_word_fail_exit();
    exit(1);
}

/* Strict UTF-8 scalar validation, including U+0000 as ordinary sized data.
   This adapter needs a boolean result so invalid files become Err, not panic. */
static bool freak_v4_system_utf8_valid(const char *bytes, size_t length) {
    const unsigned char *data = (const unsigned char *)bytes;
    size_t offset = 0;
    while (offset < length) {
        unsigned char first = data[offset++];
        if (first <= 0x7f) continue;
        if (first >= 0xc2 && first <= 0xdf) {
            if (length - offset < 1 || data[offset] < 0x80 ||
                    data[offset] > 0xbf) return false;
            offset += 1;
        } else if (first >= 0xe0 && first <= 0xef) {
            if (length - offset < 2) return false;
            unsigned char second = data[offset], third = data[offset + 1];
            if (third < 0x80 || third > 0xbf ||
                    (first == 0xe0 ? second < 0xa0 || second > 0xbf :
                     first == 0xed ? second < 0x80 || second > 0x9f :
                     second < 0x80 || second > 0xbf)) return false;
            offset += 2;
        } else if (first >= 0xf0 && first <= 0xf4) {
            if (length - offset < 3) return false;
            unsigned char second = data[offset], third = data[offset + 1];
            unsigned char fourth = data[offset + 2];
            if (third < 0x80 || third > 0xbf || fourth < 0x80 ||
                    fourth > 0xbf ||
                    (first == 0xf0 ? second < 0x90 || second > 0xbf :
                     first == 0xf4 ? second < 0x80 || second > 0x8f :
                     second < 0x80 || second > 0xbf)) return false;
            offset += 3;
        } else {
            return false;
        }
    }
    return true;
}

static void freak_v4_arguments_free(freak_v4_argument *arguments, size_t count) {
    for (size_t index = 0; index < count; ++index) free(arguments[index].bytes);
    free(arguments);
}

void freak_v4_process_shutdown_args(void) {
    freak_v4_arguments_free(freak_v4_arguments, freak_v4_argument_count);
    freak_v4_arguments = NULL;
    freak_v4_argument_count = 0;
}

void freak_v4_process_setup_args(int64_t argc, int64_t argv) {
    if (argc < 0 || argc > INT_MAX || (argc > 0 && !argv))
        freak_v4_system_fail("invalid argument vector");
    size_t count = (size_t)argc;
#ifdef _WIN32
    int wide_count = 0;
    LPWSTR *wide = CommandLineToArgvW(GetCommandLineW(), &wide_count);
    if (!wide || wide_count <= 0) {
        if (wide) LocalFree(wide);
        freak_v4_system_fail("could not decode Unicode argument vector");
    }
    count = (size_t)wide_count;
#endif
    if (count > SIZE_MAX / sizeof(freak_v4_argument)) {
#ifdef _WIN32
        LocalFree(wide);
#endif
        freak_v4_system_fail("argument vector size overflow");
    }
    freak_v4_argument *staged = count ?
        (freak_v4_argument *)malloc(count * sizeof(*staged)) : NULL;
    const char *failure = NULL;
    if (count && !staged) failure = "argument snapshot allocation failed";
    if (staged) memset(staged, 0, count * sizeof(*staged));
    size_t completed = 0;
    for (; completed < count && !failure; ++completed) {
#ifdef _WIN32
        int length = WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS,
                wide[completed], -1, NULL, 0, NULL, NULL);
        if (length <= 0) { failure = "argument is not valid Unicode"; break; }
        char *copy = (char *)malloc((size_t)length);
        if (!copy) { failure = "argument snapshot allocation failed"; break; }
        int written = WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS,
                wide[completed], -1, copy, length, NULL, NULL);
        if (written != length) {
            free(copy);
            failure = "could not convert Unicode argument";
            break;
        }
        staged[completed].bytes = copy;
        staged[completed].length = (size_t)length - 1;
#else
        const char *argument = ((char **)(uintptr_t)argv)[completed];
        if (!argument) { failure = "invalid argument vector"; break; }
        size_t length = strlen(argument);
        if (length >= SIZE_MAX || length > (size_t)INT64_MAX) {
            failure = "argument size overflow"; break;
        }
        if (!freak_v4_system_utf8_valid(argument, length)) {
            failure = "argument is not valid UTF-8"; break;
        }
        char *copy = (char *)malloc(length + 1);
        if (!copy) { failure = "argument snapshot allocation failed"; break; }
        memcpy(copy, argument, length + 1);
        staged[completed].bytes = copy;
        staged[completed].length = length;
#endif
    }
#ifdef _WIN32
    LocalFree(wide);
#endif
    if (failure) {
        freak_v4_arguments_free(staged, completed);
        freak_v4_system_fail(failure);
    }
    if (!freak_v4_arguments_cleanup_registered) {
        if (atexit(freak_v4_process_shutdown_args) != 0) {
            freak_v4_arguments_free(staged, count);
            freak_v4_system_fail("could not register argument cleanup");
        }
        freak_v4_arguments_cleanup_registered = true;
    }
    freak_v4_process_shutdown_args();
    freak_v4_arguments = staged;
    freak_v4_argument_count = count;
}

int64_t freak_v4_process_args_count(void) {
    return (int64_t)freak_v4_argument_count;
}

int64_t freak_v4_process_arg(int64_t index) {
    if (index < 0 || (uint64_t)index >= freak_v4_argument_count)
        return freak_v4_word_from_bytes(0, 0);
    const freak_v4_argument *argument = &freak_v4_arguments[(size_t)index];
    return freak_v4_word_from_bytes((int64_t)(uintptr_t)argument->bytes,
                                   (int64_t)argument->length);
}

void freak_v4_process_arg_checked(int64_t index, int64_t *out_is_ok,
                                  int64_t *out_payload) {
    if (!out_is_ok || !out_payload || out_is_ok == out_payload)
        freak_v4_system_fail("invalid checked argument result slots");
    /* The immutable snapshot has no entry before setup or after shutdown.
       Admit the signed index before any snapshot access, including extremes. */
    int64_t owner;
    int64_t is_ok;
    if (index < 0 || (uint64_t)index >= freak_v4_argument_count) {
        const char message[] = "process argument index is out of range";
        owner = freak_v4_word_from_bytes((int64_t)(uintptr_t)message,
                                         (int64_t)(sizeof(message) - 1));
        is_ok = 0;
    } else {
        owner = freak_v4_process_arg(index);
        is_ok = 1;
    }
    *out_payload = owner;
    *out_is_ok = is_ok;
}

static void freak_v4_fs_error(int64_t *tag, int64_t *payload, const char *message) {
    int64_t owner = freak_v4_word_from_bytes((int64_t)(uintptr_t)message,
                                           (int64_t)strlen(message));
    *payload = owner;
    *tag = 0;
}

static void freak_v4_fs_close_descriptor(int descriptor) {
#ifdef _WIN32
    _close(descriptor);
#else
    close(descriptor);
#endif
}

void freak_v4_fs_read(int64_t path, int64_t *out_is_ok, int64_t *out_payload) {
    if (!out_is_ok || !out_payload || out_is_ok == out_payload)
        freak_v4_system_fail("invalid filesystem result slots");
    *out_is_ok = 0;
    *out_payload = 0;
    /* Validate registry ownership before touching input bytes. The legacy size
       fallback accepts foreign C strings and must not authorize this ABI. */
    size_t length = 0;
    if (!freak_llvm_word_owned_size(path, &length))
        freak_v4_system_fail("filesystem path is not a live owned word");
    /* Registry membership alone does not make impossible byte counts safe to
       inspect. Admit the byte count before scanning or allocating a pathname. */
    if (length >= SIZE_MAX || (uintmax_t)length > (uintmax_t)INT64_MAX
#ifdef _WIN32
            || length > (size_t)INT_MAX
#endif
            ) {
        freak_v4_fs_error(out_is_ok, out_payload, "filesystem path size overflow");
        return;
    }
    const char *bytes = (const char *)(uintptr_t)path;
    const char *error = NULL;
    if (!length) error = "filesystem path is empty";
    else if (memchr(bytes, 0, length)) error = "filesystem path contains NUL";
    else if (!freak_v4_system_utf8_valid(bytes, length))
        error = "filesystem path is not valid UTF-8";
    int descriptor = -1;
    if (!error) {
#ifdef _WIN32
        int wide_length = !error ? MultiByteToWideChar(CP_UTF8,
                MB_ERR_INVALID_CHARS, bytes, (int)length, NULL, 0) : 0;
        if (!error && wide_length <= 0) error = "could not convert filesystem path";
        wchar_t *name = NULL;
        if (!error) {
            if ((size_t)wide_length > SIZE_MAX / sizeof(wchar_t) - 1)
                error = "filesystem path size overflow";
            else name = (wchar_t *)malloc(((size_t)wide_length + 1) * sizeof(wchar_t));
            if (!error && !name) error = "filesystem path allocation failed";
        }
        if (!error) {
            if (MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, bytes,
                    (int)length, name, wide_length) != wide_length) {
                error = "could not convert filesystem path";
            } else {
                name[wide_length] = 0;
                descriptor = _wopen(name, _O_RDONLY | _O_BINARY);
            }
        }
#else
        char *name = (char *)malloc(length + 1);
        if (!name) error = "filesystem path allocation failed";
        if (!error) {
            memcpy(name, bytes, length);
            name[length] = 0;
            descriptor = open(name, O_RDONLY | O_NONBLOCK);
        }
#endif
        free(name);
        if (!error && descriptor < 0) error = "could not open filesystem file";
    }
    if (error) {
        freak_v4_fs_error(out_is_ok, out_payload, error);
        return;
    }
#ifdef _WIN32
    struct _stat64 metadata;
    bool regular = _fstat64(descriptor, &metadata) == 0 &&
        (metadata.st_mode & _S_IFMT) == _S_IFREG;
#else
    struct stat metadata;
    bool regular = fstat(descriptor, &metadata) == 0 && S_ISREG(metadata.st_mode);
#endif
    if (!regular) {
        freak_v4_fs_close_descriptor(descriptor);
        freak_v4_fs_error(out_is_ok, out_payload,
                         "filesystem path is not a readable regular file");
        return;
    }
#ifdef _WIN32
    FILE *file = _fdopen(descriptor, "rb");
#else
    FILE *file = fdopen(descriptor, "rb");
#endif
    if (!file) {
        freak_v4_fs_close_descriptor(descriptor);
        freak_v4_fs_error(out_is_ok, out_payload, "could not open filesystem stream");
        return;
    }
    if (metadata.st_size < 0 ||
            (uintmax_t)metadata.st_size >= (uintmax_t)SIZE_MAX ||
            (uintmax_t)metadata.st_size > (uintmax_t)INT64_MAX) {
        error = "filesystem file size overflow";
    } else if (fseek(file, 0, SEEK_SET) != 0) {
        error = "could not seek filesystem file";
    }
    char *contents = NULL;
    size_t file_length = !error ? (size_t)metadata.st_size : 0;
    if (!error) {
        contents = (char *)malloc(file_length + 1);
        if (!contents) error = "filesystem contents allocation failed";
    }
    if (!error) {
        size_t count = fread(contents, 1, file_length, file);
        bool complete = count == file_length && !ferror(file);
        if (complete) complete = fgetc(file) == EOF && !ferror(file);
        if (!complete) error = "could not read complete filesystem file";
    }
    if (fclose(file) != 0 && !error) error = "could not close filesystem file";
    if (!error && !freak_v4_system_utf8_valid(contents, file_length))
        error = "filesystem file is not valid UTF-8";
    int64_t owner = 0;
    if (!error) {
        contents[file_length] = 0;
        owner = freak_llvm_word_try_adopt_sized((int64_t)(uintptr_t)contents, file_length);
        if (!owner) error = "filesystem contents ownership allocation failed";
    }
    if (error) {
        free(contents);
        freak_v4_fs_error(out_is_ok, out_payload, error);
        return;
    }
    *out_payload = owner;
    *out_is_ok = 1;
}

/* Bootstrap process::arg: V1 word semantics, "" when the index is out of range. */
int64_t freak_v4_process_arg_or_empty(int64_t index) {
    return freak_v4_process_arg(index);
}

/* Bootstrap fs::read: V1 word semantics, the file text or "" on failure. */
int64_t freak_v4_fs_read_or_empty(int64_t path) {
    int64_t is_ok = 0;
    int64_t payload = 0;
    freak_v4_fs_read(path, &is_ok, &payload);
    if (is_ok) return payload;
    freak_v4_word_drop(payload);
    return freak_v4_word_from_bytes(0, 0);
}

/* ---- V3.5 time::, process::, fs:: and math:: builtins ---- */
/* process::exit runs everywhere. The rest are native targets only: the
   wasm32 runtime has no V3 clock, file or libm layer, so a wasm program that
   calls them fails to link. */
#ifdef __wasm__
/* The WASI layer's exit() runs atexit handlers and ends the process. */
void freak_v4_process_exit(int64_t code) {
    fflush(stdout);
    fflush(stderr);
    exit((int)code);
}
#else
#include <math.h>

/* Each calls the freak_runtime.c function V3.5's LLVM wrapper calls, with
   the same checks, so this file still needs only freak_runtime.c. */

extern void freak_llvm_word_release_replaced(int64_t previous, int64_t replacement);
extern void freak_llvm_process_exit(int64_t code);

/* Copy a V3.5 word answer into a fresh V4 owner and release the answer when
   the registry owns it (static answers such as platform names are not). */
static int64_t freak_v4_system_adopt_llvm_word(int64_t answer) {
    if (!answer) return freak_v4_word_from_bytes(0, 0);
    /* A registry word becomes the V4 owner in place, with no second copy. */
    if (freak_v4_word_adopt_registered(answer)) return answer;
    size_t length = 0;
    int owned = freak_llvm_word_owned_size(answer, &length) != 0;
    if (!owned) length = freak_llvm_word_size(answer);
    int64_t result = freak_v4_word_from_bytes(answer, (int64_t)length);
    if (owned) freak_llvm_word_release_replaced(answer, 0);
    return result;
}

static int64_t freak_v4_system_adopt_v35_word(freak_word value) {
    return freak_v4_system_adopt_llvm_word(freak_llvm_word_take(value));
}

int64_t freak_v4_time_now_ms(void) { return freak_time_now_ms(); }
int64_t freak_v4_time_monotonic_ns(void) { return freak_time_monotonic_ns(); }
void freak_v4_time_sleep(int64_t milliseconds) { freak_time_sleep(milliseconds); }

int64_t freak_v4_process_pid(void) {
    uint64_t pid = freak_process_pid();
    if (pid > (uint64_t)INT64_MAX) {
        fprintf(stderr, "FREAK: process ID overflows int\n");
        exit(1);
    }
    return (int64_t)pid;
}

void freak_v4_process_exit(int64_t code) {
    fflush(stdout);
    fflush(stderr);
    freak_llvm_process_exit(code);
}

int64_t freak_v4_process_platform_name(void) {
    return freak_v4_system_adopt_v35_word(freak_process_platform_name());
}

int64_t freak_v4_process_env(int64_t name) {
    return freak_v4_system_adopt_v35_word(freak_process_env(freak_llvm_word_view(name)));
}

void freak_v4_fs_write(int64_t path, int64_t content) {
    freak_fs_write(freak_llvm_word_view(path), freak_llvm_word_view(content));
}

void freak_v4_fs_append(int64_t path, int64_t content) {
    freak_fs_append(freak_llvm_word_view(path), freak_llvm_word_view(content));
}

int64_t freak_v4_fs_exists(int64_t path) { return freak_fs_exists(freak_llvm_word_view(path)) ? 1 : 0; }
int64_t freak_v4_fs_delete(int64_t path) { return freak_fs_delete(freak_llvm_word_view(path)) ? 1 : 0; }

/* V3.5's directory and shell builtins. Word arguments are live V4 words,
   which keep a NUL after their bytes like V3.5's, so the shell and the
   directory calls see the same C string V3.5's LLVM wrappers pass. */
int64_t freak_v4_fs_list_dir(int64_t path) {
    return freak_v4_system_adopt_v35_word(freak_fs_list_dir(freak_llvm_word_view(path)));
}
void freak_v4_fs_make_dir(int64_t path) { freak_fs_make_dir(freak_llvm_word_view(path)); }
int64_t freak_v4_process_exec(int64_t command) {
    fflush(stdout);
    fflush(stderr);
    return freak_process_exec(freak_llvm_word_view(command));
}
int64_t freak_v4_process_exec_capture(int64_t command) {
    fflush(stdout);
    fflush(stderr);
    return freak_v4_system_adopt_v35_word(freak_process_exec_capture(freak_llvm_word_view(command)));
}
void freak_v4_process_set_env(int64_t name, int64_t value) {
    freak_process_set_env(freak_llvm_word_view(name), freak_llvm_word_view(value));
}
int64_t freak_v4_process_input(void) {
    fflush(stdout);
    fflush(stderr);
    return freak_v4_system_adopt_v35_word(freak_process_input());
}
int64_t freak_v4_ask(int64_t prompt) {
    return freak_v4_system_adopt_v35_word(freak_ask(freak_llvm_word_view(prompt)));
}
int64_t freak_v4_process_executable_path(void) {
    return freak_v4_system_adopt_v35_word(freak_process_executable_path());
}
int64_t freak_v4_process_stdout_is_terminal(void) { return freak_process_stdout_is_terminal() ? 1 : 0; }
int64_t freak_v4_process_platform_is_windows(void) { return freak_process_platform_is_windows() ? 1 : 0; }

/* V3.5's command tickets: the generation-checked table in freak_runtime.c,
   whose checks end the program with V3.5's messages on a stale ticket. */
int64_t freak_v4_process_command_new(int64_t executable) {
    return freak_process_command_new(freak_llvm_word_view(executable));
}
void freak_v4_process_command_arg(int64_t ticket, int64_t argument) {
    freak_process_command_arg(ticket, freak_llvm_word_view(argument));
}
void freak_v4_process_command_cwd(int64_t ticket, int64_t directory) {
    freak_process_command_cwd(ticket, freak_llvm_word_view(directory));
}
void freak_v4_process_command_env(int64_t ticket, int64_t name, int64_t value) {
    freak_process_command_env(ticket, freak_llvm_word_view(name), freak_llvm_word_view(value));
}
void freak_v4_process_command_unset_env(int64_t ticket, int64_t name) {
    freak_process_command_unset_env(ticket, freak_llvm_word_view(name));
}
int64_t freak_v4_process_command_spawn(int64_t ticket, int64_t timeout_ms, int64_t stdout_limit, int64_t stderr_limit) {
    return freak_process_command_spawn(ticket, timeout_ms, stdout_limit, stderr_limit);
}
int64_t freak_v4_process_command_run(int64_t ticket, int64_t timeout_ms, int64_t stdout_limit, int64_t stderr_limit) {
    return freak_process_command_run(ticket, timeout_ms, stdout_limit, stderr_limit);
}
/* Inherited children write to the same handles: flush what we printed. */
int64_t freak_v4_process_command_spawn_inherit(int64_t ticket, int64_t timeout_ms) {
    fflush(stdout);
    fflush(stderr);
    return freak_process_command_spawn_inherit(ticket, timeout_ms);
}
int64_t freak_v4_process_command_run_inherit(int64_t ticket, int64_t timeout_ms) {
    fflush(stdout);
    fflush(stderr);
    return freak_process_command_run_inherit(ticket, timeout_ms);
}
int64_t freak_v4_process_command_wait(int64_t ticket) { return freak_process_command_wait(ticket); }
int64_t freak_v4_process_command_poll(int64_t ticket) { return freak_process_command_poll(ticket); }
void freak_v4_process_command_terminate(int64_t ticket) { freak_process_command_terminate(ticket); }
int64_t freak_v4_process_command_status(int64_t ticket) { return freak_process_command_status(ticket); }
int64_t freak_v4_process_command_exit_code(int64_t ticket) { return freak_process_command_exit_code(ticket); }
int64_t freak_v4_process_command_signal(int64_t ticket) { return freak_process_command_signal(ticket); }
int64_t freak_v4_process_command_error(int64_t ticket) {
    return freak_v4_system_adopt_v35_word(freak_process_command_error(ticket));
}
int64_t freak_v4_process_command_stdout(int64_t ticket) {
    return freak_v4_system_adopt_v35_word(freak_process_command_stdout(ticket));
}
int64_t freak_v4_process_command_stderr(int64_t ticket) {
    return freak_v4_system_adopt_v35_word(freak_process_command_stderr(ticket));
}
int64_t freak_v4_process_command_stdout_bytes(int64_t ticket) { return freak_process_command_stdout_bytes(ticket); }
int64_t freak_v4_process_command_stderr_bytes(int64_t ticket) { return freak_process_command_stderr_bytes(ticket); }
void freak_v4_process_command_release(int64_t ticket) { freak_process_command_release(ticket); }
void freak_v4_process_command_stdin_pipe(int64_t ticket) { freak_process_command_stdin_pipe(ticket); }
int64_t freak_v4_process_command_write(int64_t ticket, int64_t text) {
    return freak_process_command_write(ticket, freak_llvm_word_view(text));
}
int64_t freak_v4_process_command_stdin_pending(int64_t ticket) { return freak_process_command_stdin_pending(ticket); }
void freak_v4_process_command_close_stdin(int64_t ticket) { freak_process_command_close_stdin(ticket); }

/* V3.5's checked file system surface: result handles and directory tickets
   are ints into V3.5's generation-checked tables in freak_runtime.c; word
   arguments are lent (a0, a1, ... follow V3.5's parameter order), word
   answers are fresh owners and bool answers 1 or 0. */
int64_t freak_v4_fs_result_bytes(int64_t a0) { return freak_fs_result_bytes(a0); }
int64_t freak_v4_fs_set_mode_relative_checked(int64_t a0, int64_t a1, int64_t a2) { return freak_fs_set_mode_relative_checked(a0, freak_llvm_word_view(a1), a2); }
int64_t freak_v4_fs_rename_relative_new_checked(int64_t a0, int64_t a1, int64_t a2, int64_t a3) { return freak_fs_rename_relative_new_checked(a0, freak_llvm_word_view(a1), a2, freak_llvm_word_view(a3)); }
int64_t freak_v4_fs_rename_relative_new_from_workspace_checked(int64_t a0, int64_t a1, int64_t a2, int64_t a3) { return freak_fs_rename_relative_new_from_workspace_checked(a0, freak_llvm_word_view(a1), a2, freak_llvm_word_view(a3)); }
int64_t freak_v4_fs_rename_relative_new_into_workspace_checked(int64_t a0, int64_t a1, int64_t a2, int64_t a3) { return freak_fs_rename_relative_new_into_workspace_checked(a0, freak_llvm_word_view(a1), a2, freak_llvm_word_view(a3)); }
int64_t freak_v4_fs_directory_identity_ticket(int64_t a0) { return freak_fs_directory_identity_ticket(a0); }
int64_t freak_v4_fs_open_dir_ticket(int64_t a0) { return freak_fs_open_dir_ticket(freak_llvm_word_view(a0)); }
int64_t freak_v4_fs_read_bytes_limit_ticket(int64_t a0, int64_t a1) { return freak_fs_read_bytes_limit_ticket(freak_llvm_word_view(a0), a1); }
int64_t freak_v4_fs_read_relative_ticket(int64_t a0, int64_t a1) { return freak_fs_read_relative_ticket(a0, freak_llvm_word_view(a1)); }
/* V3.5 source reads keep any bytes (the compiler-source helper contract),
   but a V4 word holds valid UTF-8 only, so result_word would panic on a
   successful source read of, say, 0xff. V4 restriction: such a read is
   answered by the strict text read instead, which fails with V3.5's own
   "not NUL-free UTF-8; use binary I/O" error, so result_ok and the getters
   agree. Only the failing path reads the file a second time. */
static int64_t freak_v4_fs_source_ticket_utf8(int64_t ticket) {
    if (!freak_fs_result_ok(ticket)) return 1;
    freak_word text = freak_fs_result_word(ticket);
    int valid = freak_v4_system_utf8_valid(text.data, text.length);
    freak_word_release_owned(&text);
    return valid;
}
int64_t freak_v4_fs_read_source_relative_ticket(int64_t a0, int64_t a1) {
    int64_t ticket = freak_fs_read_source_relative_ticket(a0, freak_llvm_word_view(a1));
    if (freak_v4_fs_source_ticket_utf8(ticket)) return ticket;
    freak_fs_result_release(ticket);
    return freak_fs_read_relative_ticket(a0, freak_llvm_word_view(a1));
}
int64_t freak_v4_fs_read_relative_bytes_ticket(int64_t a0, int64_t a1) { return freak_fs_read_relative_bytes_ticket(a0, freak_llvm_word_view(a1)); }
int64_t freak_v4_fs_read_relative_bytes_limit_ticket(int64_t a0, int64_t a1, int64_t a2) { return freak_fs_read_relative_bytes_limit_ticket(a0, freak_llvm_word_view(a1), a2); }
int64_t freak_v4_fs_write_relative_bytes_checked(int64_t a0, int64_t a1, int64_t a2) { return freak_fs_write_relative_bytes_checked(a0, freak_llvm_word_view(a1), a2); }
int64_t freak_v4_fs_remove_temp_dir_checked(int64_t a0) { return freak_fs_remove_temp_dir_checked(a0); }
int64_t freak_v4_fs_publish_temp_dir_checked(int64_t a0, int64_t a1, int64_t a2) { return freak_fs_publish_temp_dir_checked(a0, a1, freak_llvm_word_view(a2)); }
int64_t freak_v4_fs_result_completed(int64_t a0) { return freak_fs_result_completed(a0) ? 1 : 0; }
int64_t freak_v4_fs_lock_dir_ticket(int64_t a0, int64_t a1) { return freak_fs_lock_dir_ticket(a0, freak_llvm_word_view(a1)); }
int64_t freak_v4_fs_private_dir_checked(int64_t a0) { return freak_fs_private_dir_checked(a0); }
int64_t freak_v4_fs_lock_dir_new_ticket(int64_t a0, int64_t a1) { return freak_fs_lock_dir_new_ticket(a0, freak_llvm_word_view(a1)); }
int64_t freak_v4_fs_abort_new_lock_checked(int64_t a0) { return freak_fs_abort_new_lock_checked(a0); }
int64_t freak_v4_fs_temp_dir_ticket(int64_t a0, int64_t a1) { return freak_fs_temp_dir_ticket(a0, freak_llvm_word_view(a1)); }
int64_t freak_v4_fs_remove_relative_file_checked(int64_t a0, int64_t a1) { return freak_fs_remove_relative_file_checked(a0, freak_llvm_word_view(a1)); }
int64_t freak_v4_fs_mkdir_relative_checked(int64_t a0, int64_t a1) { return freak_fs_mkdir_relative_checked(a0, freak_llvm_word_view(a1)); }
int64_t freak_v4_fs_open_relative_dir_ticket(int64_t a0, int64_t a1) { return freak_fs_open_relative_dir_ticket(a0, freak_llvm_word_view(a1)); }
int64_t freak_v4_fs_list_dir_ticket(int64_t a0) { return freak_fs_list_dir_ticket(a0); }
int64_t freak_v4_fs_result_missing(int64_t a0) { return freak_fs_result_missing(a0) ? 1 : 0; }
int64_t freak_v4_fs_directory_path_ticket(int64_t a0) { return freak_fs_directory_path_ticket(a0); }
int64_t freak_v4_fs_rename_new_checked(int64_t a0, int64_t a1) { return freak_fs_rename_new_checked(freak_llvm_word_view(a0), freak_llvm_word_view(a1)); }
int64_t freak_v4_fs_read_ticket(int64_t a0) { return freak_fs_read_ticket(freak_llvm_word_view(a0)); }
int64_t freak_v4_fs_read_bytes_ticket(int64_t a0) { return freak_fs_read_bytes_ticket(freak_llvm_word_view(a0)); }
int64_t freak_v4_fs_read_source_ticket(int64_t a0) {
    int64_t ticket = freak_fs_read_source_ticket(freak_llvm_word_view(a0));
    if (freak_v4_fs_source_ticket_utf8(ticket)) return ticket;
    freak_fs_result_release(ticket);
    return freak_fs_read_ticket(freak_llvm_word_view(a0));
}
int64_t freak_v4_fs_write_checked(int64_t a0, int64_t a1) { return freak_fs_write_checked(freak_llvm_word_view(a0), freak_llvm_word_view(a1)); }
int64_t freak_v4_fs_write_bytes_checked(int64_t a0, int64_t a1) { return freak_fs_write_bytes_checked(freak_llvm_word_view(a0), a1); }
int64_t freak_v4_fs_append_checked(int64_t a0, int64_t a1) { return freak_fs_append_checked(freak_llvm_word_view(a0), freak_llvm_word_view(a1)); }
int64_t freak_v4_fs_rename_checked(int64_t a0, int64_t a1) { return freak_fs_rename_checked(freak_llvm_word_view(a0), freak_llvm_word_view(a1)); }
int64_t freak_v4_fs_mkdir_checked(int64_t a0) { return freak_fs_mkdir_checked(freak_llvm_word_view(a0)); }
int64_t freak_v4_fs_remove_checked(int64_t a0) { return freak_fs_remove_checked(freak_llvm_word_view(a0)); }
int64_t freak_v4_fs_rmdir_checked(int64_t a0) { return freak_fs_rmdir_checked(freak_llvm_word_view(a0)); }
int64_t freak_v4_fs_exclusive_create(int64_t a0, int64_t a1) { return freak_fs_exclusive_create(freak_llvm_word_view(a0), freak_llvm_word_view(a1)); }
int64_t freak_v4_fs_temp_dir(int64_t a0, int64_t a1) { return freak_fs_temp_dir(freak_llvm_word_view(a0), freak_llvm_word_view(a1)); }
int64_t freak_v4_fs_canonical_path(int64_t a0) { return freak_fs_canonical_path(freak_llvm_word_view(a0)); }
int64_t freak_v4_fs_stat_checked(int64_t a0) { return freak_fs_stat_checked(freak_llvm_word_view(a0)); }
int64_t freak_v4_fs_list_dir_checked(int64_t a0) { return freak_fs_list_dir_checked(freak_llvm_word_view(a0)); }
int64_t freak_v4_fs_result_ok(int64_t a0) { return freak_fs_result_ok(a0) ? 1 : 0; }
int64_t freak_v4_fs_result_word(int64_t a0) { return freak_v4_system_adopt_v35_word(freak_fs_result_word(a0)); }
int64_t freak_v4_fs_result_error(int64_t a0) { return freak_v4_system_adopt_v35_word(freak_fs_result_error(a0)); }
int64_t freak_v4_fs_result_kind(int64_t a0) { return freak_fs_result_kind(a0); }
int64_t freak_v4_fs_result_size(int64_t a0) { return freak_fs_result_size(a0); }
int64_t freak_v4_fs_result_mode(int64_t a0) { return freak_fs_result_mode(a0); }
int64_t freak_v4_fs_result_modified_ms(int64_t a0) { return freak_fs_result_modified_ms(a0); }
int64_t freak_v4_fs_result_changed_ms(int64_t a0) { return freak_fs_result_changed_ms(a0); }
int64_t freak_v4_fs_result_executable(int64_t a0) { return freak_fs_result_executable(a0); }
int64_t freak_v4_fs_result_count(int64_t a0) { return freak_fs_result_count(a0); }
int64_t freak_v4_fs_result_entry(int64_t a0, int64_t a1) { return freak_v4_system_adopt_v35_word(freak_fs_result_entry(a0, a1)); }
void freak_v4_fs_result_release(int64_t a0) { freak_fs_result_release(a0); }
int64_t freak_v4_fs_sha256_bytes(int64_t a0) { return freak_v4_system_adopt_v35_word(freak_fs_sha256_bytes(a0)); }

/* V3.5's TCP calls: the legacy socket-number calls and the managed,
   generation-checked tcp::socket_* handles in freak_runtime.c. Words are
   lent (hosts, data), received words are fresh owners, eof answers 1 or 0;
   payloads of the managed calls are ByteBuffer handles. */
int64_t freak_v4_tcp_connect(int64_t host, int64_t port) { return freak_tcp_connect(freak_llvm_word_view(host), port); }
int64_t freak_v4_tcp_send(int64_t socket, int64_t data) { return freak_tcp_send(socket, freak_llvm_word_view(data)); }

/* V3.5's legacy tcp::recv / recv_all answer raw bytes, but a V4 word holds
   UTF-8 only and TCP may split a scalar across receives. So each socket
   keeps the incomplete scalar that ends a receive (at most 3 bytes) and
   puts it in front of the next receive on that socket. A receive that
   completes nothing yet receives again, asking only for the bytes that
   finish the held scalar, so a word can run up to 3 bytes over max_bytes.
   V3.5 answers "" (or a short recv_all) for EOF and for a receive error
   alike, so held bytes are never given up there: a later receive can still
   finish the scalar, and tcp::close drops them. Bytes that can never be
   UTF-8 read as U+FFFD. Binary data belongs on the managed tcp::socket_*
   calls (ByteBuffer). */
#define FREAK_V4_TCP_PENDING_MAX 3
typedef struct {
    int64_t socket;
    size_t length;
    unsigned char bytes[FREAK_V4_TCP_PENDING_MAX];
} freak_v4_tcp_pending;
static freak_v4_tcp_pending *freak_v4_tcp_pending_slots = NULL;
static size_t freak_v4_tcp_pending_count = 0;

static freak_v4_tcp_pending *freak_v4_tcp_pending_find(int64_t socket) {
    for (size_t at = 0; at < freak_v4_tcp_pending_count; at++)
        if (freak_v4_tcp_pending_slots[at].socket == socket) return &freak_v4_tcp_pending_slots[at];
    return NULL;
}
static void freak_v4_tcp_pending_forget(int64_t socket) {
    freak_v4_tcp_pending *slot = freak_v4_tcp_pending_find(socket);
    if (!slot) return;
    *slot = freak_v4_tcp_pending_slots[--freak_v4_tcp_pending_count];
    if (!freak_v4_tcp_pending_count) {
        free(freak_v4_tcp_pending_slots);
        freak_v4_tcp_pending_slots = NULL;
    }
}
static void freak_v4_tcp_pending_keep(int64_t socket, const unsigned char *bytes, size_t length) {
    freak_v4_tcp_pending_forget(socket);
    if (!length) return;
    freak_v4_tcp_pending *grown = realloc(freak_v4_tcp_pending_slots,
        (freak_v4_tcp_pending_count + 1) * sizeof(freak_v4_tcp_pending));
    if (!grown) { fputs("FREAK: out of memory keeping a partial TCP scalar\n", stderr); abort(); }
    freak_v4_tcp_pending_slots = grown;
    freak_v4_tcp_pending *slot = &grown[freak_v4_tcp_pending_count++];
    slot->socket = socket;
    slot->length = length;
    memcpy(slot->bytes, bytes, length);
}

/* Width of the UTF-8 scalar at offset: 1 to 4, 0 when the bytes can never
   be UTF-8, -1 when the data ends inside a scalar that could still be. */
static int freak_v4_tcp_scalar_width(const unsigned char *data, size_t length, size_t offset) {
    unsigned char first = data[offset], low = 0x80, high = 0xbf;
    size_t follow;
    if (first < 0x80) return 1;
    if (first >= 0xc2 && first <= 0xdf) follow = 1;
    else if (first >= 0xe0 && first <= 0xef) {
        follow = 2;
        if (first == 0xe0) low = 0xa0;
        if (first == 0xed) high = 0x9f;
    } else if (first >= 0xf0 && first <= 0xf4) {
        follow = 3;
        if (first == 0xf0) low = 0x90;
        if (first == 0xf4) high = 0x8f;
    } else return 0;
    for (size_t at = 1; at <= follow; at++) {
        if (offset + at >= length) return -1;
        unsigned char next = data[offset + at];
        if (at == 1 ? (next < low || next > high) : (next < 0x80 || next > 0xbf)) return 0;
    }
    return (int)follow + 1;
}

/* Decode pending + received bytes into a fresh V4 word, keeping an
   incomplete final scalar for the next receive on the socket. */
static int64_t freak_v4_tcp_word(int64_t socket, freak_word received) {
    freak_v4_tcp_pending *pending = freak_v4_tcp_pending_find(socket);
    size_t held = pending ? pending->length : 0;
    size_t length = held + received.length;
    unsigned char *joined = malloc(length ? length : 1);
    unsigned char *out = malloc(length * 3 + 1);
    if (!joined || !out) { fputs("FREAK: out of memory receiving TCP text\n", stderr); abort(); }
    if (held) memcpy(joined, pending->bytes, held);
    if (received.length) memcpy(joined + held, received.data, received.length);
    size_t offset = 0, written = 0;
    while (offset < length) {
        int width = freak_v4_tcp_scalar_width(joined, length, offset);
        if (width < 0) break;
        if (width == 0) {
            out[written++] = 0xef; out[written++] = 0xbf; out[written++] = 0xbd;
            offset += 1;
            continue;
        }
        memcpy(out + written, joined + offset, (size_t)width);
        written += (size_t)width;
        offset += (size_t)width;
    }
    freak_v4_tcp_pending_keep(socket, joined + offset, length - offset);
    int64_t answer = freak_v4_word_from_bytes((int64_t)(uintptr_t)out, (int64_t)written);
    free(joined);
    free(out);
    return answer;
}

/* Bytes still missing from the scalar a socket holds (0 when none). */
static int64_t freak_v4_tcp_pending_missing(int64_t socket) {
    freak_v4_tcp_pending *pending = freak_v4_tcp_pending_find(socket);
    if (!pending || !pending->length) return 0;
    unsigned char first = pending->bytes[0];
    size_t width = first >= 0xf0 ? 4 : first >= 0xe0 ? 3 : 2;
    return (int64_t)(width - pending->length);
}

/* One legacy receive: words come back whole; while only held bytes came
   in, receive again for just the missing bytes of the held scalar. */
static int64_t freak_v4_tcp_receive_text(int64_t socket, int64_t max_bytes, int all) {
    int64_t ask = max_bytes;
    for (;;) {
        freak_word received = all ? freak_tcp_recv_all(socket, ask) : freak_tcp_recv(socket, ask);
        if (received.length == 0) {
            freak_word_release_owned(&received);
            return freak_v4_word_from_bytes((int64_t)(uintptr_t)"", 0);
        }
        int64_t answer = freak_v4_tcp_word(socket, received);
        freak_word_release_owned(&received);
        if (freak_v4_word_byte_length(answer) > 0) return answer;
        freak_v4_word_drop(answer);
        ask = freak_v4_tcp_pending_missing(socket);
    }
}

int64_t freak_v4_tcp_recv(int64_t socket, int64_t max_bytes) { return freak_v4_tcp_receive_text(socket, max_bytes, 0); }
int64_t freak_v4_tcp_recv_all(int64_t socket, int64_t max_bytes) { return freak_v4_tcp_receive_text(socket, max_bytes, 1); }
void freak_v4_tcp_close(int64_t socket) {
    freak_v4_tcp_pending_forget(socket);
    freak_tcp_close(socket);
}
int64_t freak_v4_tcp_socket_connect(int64_t host, int64_t port) { return freak_tcp_socket_connect(freak_llvm_word_view(host), port); }
int64_t freak_v4_tcp_socket_listen(int64_t host, int64_t port, int64_t backlog) { return freak_tcp_socket_listen(freak_llvm_word_view(host), port, backlog); }
int64_t freak_v4_tcp_socket_accept(int64_t listener) { return freak_tcp_socket_accept(listener); }
int64_t freak_v4_tcp_socket_status(int64_t handle) { return freak_tcp_socket_status(handle); }
int64_t freak_v4_tcp_socket_eof(int64_t handle) { return freak_tcp_socket_eof(handle) ? 1 : 0; }
int64_t freak_v4_tcp_socket_local_port(int64_t handle) { return freak_tcp_socket_local_port(handle); }
int64_t freak_v4_tcp_socket_send(int64_t handle, int64_t source, int64_t offset, int64_t count) { return freak_tcp_socket_send(handle, source, offset, count); }
int64_t freak_v4_tcp_socket_send_all(int64_t handle, int64_t source, int64_t offset, int64_t count) { return freak_tcp_socket_send_all(handle, source, offset, count); }
int64_t freak_v4_tcp_socket_receive(int64_t handle, int64_t destination, int64_t max_bytes) { return freak_tcp_socket_receive(handle, destination, max_bytes); }
void freak_v4_tcp_socket_set_timeout(int64_t handle, int64_t receive_ms, int64_t send_ms) { freak_tcp_socket_set_timeout(handle, receive_ms, send_ms); }
void freak_v4_tcp_socket_close(int64_t handle) { freak_tcp_socket_close(handle); }

/* V3.5's json_document:: builtins (std::json_document) over the strict
   document table in freak_runtime.c: documents and nodes are int tickets,
   words are lent, and word answers (errors, number text, strings, the
   serialized document) are strict UTF-8 already and become fresh V4
   owners; ByteBuffer arguments are lent and ByteBuffer answers are fresh
   owners, as in V3.5's LLVM wrappers (freak_v35_json.inc). */
int64_t freak_v4_json_document_new(void) { return freak_json_document_new(); }
int64_t freak_v4_json_document_parse(int64_t a0) { return freak_json_document_parse(freak_llvm_word_view(a0)); }
int64_t freak_v4_json_document_parse_bytes(int64_t a0) { return freak_json_document_parse_bytes(a0); }
int64_t freak_v4_json_document_ok(int64_t a0) { return freak_json_document_ok(a0); }
int64_t freak_v4_json_document_error(int64_t a0) { return freak_v4_system_adopt_v35_word(freak_json_document_error(a0)); }
int64_t freak_v4_json_document_error_position(int64_t a0) { return freak_json_document_error_position(a0); }
int64_t freak_v4_json_document_root(int64_t a0) { return freak_json_document_root(a0); }
int64_t freak_v4_json_document_set_root(int64_t a0, int64_t a1) { return freak_json_document_set_root(a0, a1); }
void freak_v4_json_document_release(int64_t a0) { freak_json_document_release(a0); }
int64_t freak_v4_json_document_kind(int64_t a0, int64_t a1) { return freak_json_document_kind(a0, a1); }
int64_t freak_v4_json_document_count(int64_t a0, int64_t a1) { return freak_json_document_count(a0, a1); }
int64_t freak_v4_json_document_array_get(int64_t a0, int64_t a1, int64_t a2) { return freak_json_document_array_get(a0, a1, a2); }
int64_t freak_v4_json_document_object_get(int64_t a0, int64_t a1, int64_t a2) { return freak_json_document_object_get(a0, a1, freak_llvm_word_view(a2)); }
int64_t freak_v4_json_document_object_get_bytes(int64_t a0, int64_t a1, int64_t a2) { return freak_json_document_object_get_bytes(a0, a1, a2); }
int64_t freak_v4_json_document_object_key_bytes(int64_t a0, int64_t a1, int64_t a2) { return freak_json_document_object_key_bytes(a0, a1, a2); }
int64_t freak_v4_json_document_bool_value(int64_t a0, int64_t a1) { return freak_json_document_bool_value(a0, a1); }
extern int64_t freak_llvm_json_document_number_text(int64_t doc, int64_t node);
int64_t freak_v4_json_document_number_text(int64_t a0, int64_t a1) { return freak_v4_system_adopt_llvm_word(freak_llvm_json_document_number_text(a0, a1)); }
extern int64_t freak_llvm_json_document_string_word(int64_t doc, int64_t node);
int64_t freak_v4_json_document_string_word(int64_t a0, int64_t a1) { return freak_v4_system_adopt_llvm_word(freak_llvm_json_document_string_word(a0, a1)); }
int64_t freak_v4_json_document_string_bytes(int64_t a0, int64_t a1) { return freak_json_document_string_bytes(a0, a1); }
int64_t freak_v4_json_document_make_null(int64_t a0) { return freak_json_document_make_null(a0); }
int64_t freak_v4_json_document_make_bool(int64_t a0, int64_t a1) { return freak_json_document_make_bool(a0, a1); }
int64_t freak_v4_json_document_make_number(int64_t a0, int64_t a1) { return freak_json_document_make_number(a0, freak_llvm_word_view(a1)); }
int64_t freak_v4_json_document_make_string(int64_t a0, int64_t a1) { return freak_json_document_make_string(a0, freak_llvm_word_view(a1)); }
int64_t freak_v4_json_document_make_string_bytes(int64_t a0, int64_t a1) { return freak_json_document_make_string_bytes(a0, a1); }
int64_t freak_v4_json_document_make_array(int64_t a0) { return freak_json_document_make_array(a0); }
int64_t freak_v4_json_document_make_object(int64_t a0) { return freak_json_document_make_object(a0); }
int64_t freak_v4_json_document_array_append(int64_t a0, int64_t a1, int64_t a2) { return freak_json_document_array_append(a0, a1, a2); }
int64_t freak_v4_json_document_object_insert(int64_t a0, int64_t a1, int64_t a2, int64_t a3) { return freak_json_document_object_insert(a0, a1, freak_llvm_word_view(a2), a3); }
int64_t freak_v4_json_document_object_insert_bytes(int64_t a0, int64_t a1, int64_t a2, int64_t a3) { return freak_json_document_object_insert_bytes(a0, a1, a2, a3); }
int64_t freak_v4_json_document_serialize_word(int64_t a0) { return freak_v4_system_adopt_v35_word(freak_json_document_serialize_word(a0)); }
int64_t freak_v4_json_document_serialize_bytes(int64_t a0) { return freak_json_document_serialize_bytes(a0); }

/* A V3.5 word answer that may hold bytes a V4 word cannot (an HTTP header
   value may carry obs-text, 0x80 to 0xff): each byte that does not start a
   whole UTF-8 scalar reads as U+FFFD, as for the legacy TCP receives. The
   raw bytes stay available through the ByteBuffer calls. */
static int64_t freak_v4_system_adopt_v35_text(freak_word value) {
    int64_t answer = freak_llvm_word_take(value);
    if (!answer) return freak_v4_word_from_bytes(0, 0);
    size_t length = 0;
    int owned = freak_llvm_word_owned_size(answer, &length) != 0;
    if (!owned) length = freak_llvm_word_size(answer);
    const unsigned char *data = (const unsigned char *)(uintptr_t)answer;
    if (owned) {
        /* Text that is already valid UTF-8 needs no replacement pass: the
           registry word becomes the V4 owner as it is. */
        size_t at = 0;
        while (at < length) {
            if (data[at] < 0x80) { at++; continue; }
            int width = freak_v4_tcp_scalar_width(data, length, at);
            if (width <= 0) break;
            at += (size_t)width;
        }
        if (at == length && freak_v4_word_adopt_registered(answer)) return answer;
    }
    unsigned char *out = malloc(length * 3 + 1);
    if (!out) { fputs("FREAK: out of memory adopting V3.5 text\n", stderr); abort(); }
    size_t offset = 0, written = 0;
    while (offset < length) {
        int width = freak_v4_tcp_scalar_width(data, length, offset);
        if (width <= 0) {
            out[written++] = 0xef; out[written++] = 0xbf; out[written++] = 0xbd;
            offset += 1;
            continue;
        }
        memcpy(out + written, data + offset, (size_t)width);
        written += (size_t)width;
        offset += (size_t)width;
    }
    int64_t result = freak_v4_word_from_bytes((int64_t)(uintptr_t)out, (int64_t)written);
    free(out);
    if (owned) freak_llvm_word_release_replaced(answer, 0);
    return result;
}

/* V3.5's http_server:: builtins (std::http_server) over the server and
   request tables in freak_runtime.c (llhttp and the event loop): servers
   and requests are int tickets, words and ByteBuffers are lent
   (send_bytes too: its caller keeps release responsibility), request words
   are fresh V4 owners (see freak_v4_system_adopt_v35_text) and request
   ByteBuffers fresh owners, as in V3.5's LLVM wrappers
   (freak_v35_http.inc). */
int64_t freak_v4_http_server_open(int64_t a0) { return freak_http_server_open(a0); }
int64_t freak_v4_http_server_bind(int64_t a0, int64_t a1, int64_t a2) { return freak_http_server_bind(freak_llvm_word_view(a0), a1, a2); }
int64_t freak_v4_http_server_status(int64_t a0) { return freak_http_server_status(a0); }
int64_t freak_v4_http_server_error(int64_t a0) { return freak_v4_system_adopt_v35_text(freak_http_server_error(a0)); }
int64_t freak_v4_http_server_local_port(int64_t a0) { return freak_http_server_local_port(a0); }
void freak_v4_http_server_set_limits(int64_t a0, int64_t a1, int64_t a2, int64_t a3, int64_t a4) { freak_http_server_set_limits(a0, a1, a2, a3, a4); }
void freak_v4_http_server_set_timeouts(int64_t a0, int64_t a1, int64_t a2, int64_t a3) { freak_http_server_set_timeouts(a0, a1, a2, a3); }
void freak_v4_http_server_set_chunk_limits(int64_t a0, int64_t a1, int64_t a2) { freak_http_server_set_chunk_limits(a0, a1, a2); }
void freak_v4_http_server_set_keep_alive(int64_t a0, int64_t a1, int64_t a2) { freak_http_server_set_keep_alive(a0, a1, a2); }
void freak_v4_http_server_set_max_connections(int64_t a0, int64_t a1) { freak_http_server_set_max_connections(a0, a1); }
void freak_v4_http_server_set_workers(int64_t a0, int64_t a1) { freak_http_server_set_workers(a0, a1); }
int64_t freak_v4_http_server_worker_index(int64_t a0) { return freak_http_server_worker_index(a0); }
void freak_v4_http_server_stop(int64_t a0) { freak_http_server_stop(a0); }
void freak_v4_http_server_close(int64_t a0) { freak_http_server_close(a0); }
int64_t freak_v4_http_server_next_request(int64_t a0) { return freak_http_server_next_request(a0); }
int64_t freak_v4_http_server_request_status(int64_t a0) { return freak_http_server_request_status(a0); }
int64_t freak_v4_http_server_request_error(int64_t a0) { return freak_v4_system_adopt_v35_text(freak_http_server_request_error(a0)); }
int64_t freak_v4_http_server_request_method(int64_t a0) { return freak_v4_system_adopt_v35_text(freak_http_server_request_method(a0)); }
int64_t freak_v4_http_server_request_peer_ip(int64_t a0) { return freak_v4_system_adopt_v35_text(freak_http_server_request_peer_ip(a0)); }
int64_t freak_v4_http_server_request_peer_port(int64_t a0) { return freak_http_server_request_peer_port(a0); }
int64_t freak_v4_http_server_request_target(int64_t a0) { return freak_v4_system_adopt_v35_text(freak_http_server_request_target(a0)); }
int64_t freak_v4_http_server_request_path(int64_t a0) { return freak_v4_system_adopt_v35_text(freak_http_server_request_path(a0)); }
int64_t freak_v4_http_server_request_query(int64_t a0) { return freak_v4_system_adopt_v35_text(freak_http_server_request_query(a0)); }
int64_t freak_v4_http_server_request_header_count(int64_t a0) { return freak_http_server_request_header_count(a0); }
int64_t freak_v4_http_server_request_header_name(int64_t a0, int64_t a1) { return freak_v4_system_adopt_v35_text(freak_http_server_request_header_name(a0, a1)); }
int64_t freak_v4_http_server_request_header_value(int64_t a0, int64_t a1) { return freak_v4_system_adopt_v35_text(freak_http_server_request_header_value(a0, a1)); }
int64_t freak_v4_http_server_request_header_value_bytes(int64_t a0, int64_t a1) { return freak_http_server_request_header_value_bytes(a0, a1); }
int64_t freak_v4_http_server_request_header_is_trailer(int64_t a0, int64_t a1) { return freak_http_server_request_header_is_trailer(a0, a1); }
int64_t freak_v4_http_server_request_header_find(int64_t a0, int64_t a1, int64_t a2) { return freak_http_server_request_header_find(a0, freak_llvm_word_view(a1), a2); }
int64_t freak_v4_http_server_request_body(int64_t a0) { return freak_http_server_request_body(a0); }
int64_t freak_v4_http_server_response_status(int64_t a0, int64_t a1) { return freak_http_server_response_status(a0, a1); }
int64_t freak_v4_http_server_response_header(int64_t a0, int64_t a1, int64_t a2) { return freak_http_server_response_header(a0, freak_llvm_word_view(a1), freak_llvm_word_view(a2)); }
int64_t freak_v4_http_server_send_bytes(int64_t a0, int64_t a1) { return freak_http_server_send_bytes(a0, a1); }
int64_t freak_v4_http_server_send_file(int64_t a0, int64_t a1) { return freak_http_server_send_file(a0, freak_llvm_word_view(a1)); }
int64_t freak_v4_http_server_send_text(int64_t a0, int64_t a1) { return freak_http_server_send_text(a0, freak_llvm_word_view(a1)); }
void freak_v4_http_server_request_release(int64_t a0) { freak_http_server_request_release(a0); }
int64_t freak_v4_http_server_live_servers(void) { return freak_http_server_live_servers(); }
int64_t freak_v4_http_server_live_requests(void) { return freak_http_server_live_requests(); }
int64_t freak_v4_http_server_live_sockets(void) { return freak_http_server_live_sockets(); }
int64_t freak_v4_http_server_retained_bytes(void) { return freak_http_server_retained_bytes(); }

/* V3.5's oni:: green tasks over the scheduler in freak_runtime.c
   (freak_v35_oni.inc). Its records keep the entry as an integer beside a
   flag for whether it gives back an int. */
int64_t freak_v4_oni_summon(void (*entry)(int64_t), int64_t argument) { return freak_oni_summon((int64_t)(intptr_t)entry, 0, argument); }
int64_t freak_v4_oni_summon_int(int64_t (*entry)(int64_t), int64_t argument) { return freak_oni_summon((int64_t)(intptr_t)entry, 1, argument); }
int64_t freak_v4_oni_resume(int64_t a0) { return freak_llvm_oni_resume(a0); }
int64_t freak_v4_oni_next_ready(void) { return freak_llvm_oni_next_ready(); }
int64_t freak_v4_oni_poll(int64_t a0) { return freak_llvm_oni_poll(a0); }
void freak_v4_oni_suspend(void) { freak_llvm_oni_suspend(); }
int64_t freak_v4_oni_suspend_for(int64_t a0) { return freak_llvm_oni_suspend_for(a0); }
void freak_v4_oni_wake(int64_t a0) { freak_llvm_oni_wake(a0); }
void freak_v4_oni_cancel(int64_t a0) { freak_llvm_oni_cancel(a0); }
int64_t freak_v4_oni_cancelled(void) { return freak_llvm_oni_cancelled(); }
int64_t freak_v4_oni_timed_out(void) { return freak_llvm_oni_timed_out(); }
void freak_v4_oni_curfew(int64_t a0) { freak_llvm_oni_curfew(a0); }
int64_t freak_v4_oni_current(void) { return freak_llvm_oni_current(); }
int64_t freak_v4_oni_state(int64_t a0) { return freak_llvm_oni_state(a0); }
int64_t freak_v4_oni_returned(int64_t a0) { return freak_llvm_oni_returned(a0); }
void freak_v4_oni_release(int64_t a0) { freak_llvm_oni_release(a0); }
void freak_v4_oni_stack_kib(int64_t a0) { freak_llvm_oni_stack_kib(a0); }
int64_t freak_v4_oni_live(void) { return freak_llvm_oni_live(); }
int64_t freak_v4_oni_waiting(void) { return freak_llvm_oni_waiting(); }
int64_t freak_v4_oni_ready_count(void) { return freak_llvm_oni_ready_count(); }

int64_t freak_v4_word_builder_new(void) { return freak_word_builder_new(); }
int64_t freak_v4_word_builder_with_capacity(int64_t capacity) { return freak_word_builder_with_capacity(capacity); }
void freak_v4_word_builder_reserve(int64_t builder, int64_t capacity) { freak_word_builder_reserve(builder, capacity); }
int64_t freak_v4_word_builder_capacity(int64_t builder) { return freak_word_builder_capacity(builder); }
int64_t freak_v4_word_builder_length(int64_t builder) { return freak_word_builder_length(builder); }
void freak_v4_word_builder_clear(int64_t builder) { freak_word_builder_clear(builder); }
void freak_v4_word_builder_append(int64_t builder, int64_t value) {
    freak_word_builder_append(builder, freak_llvm_word_view(value));
}
void freak_v4_word_builder_append_char(int64_t builder, int64_t scalar) { freak_word_builder_append_char(builder, scalar); }
void freak_v4_word_builder_append_int(int64_t builder, int64_t value) { freak_word_builder_append_int(builder, value); }
int64_t freak_v4_word_builder_finish(int64_t builder) {
    return freak_v4_system_adopt_v35_word(freak_word_builder_finish(builder));
}
void freak_v4_word_builder_discard(int64_t builder) { freak_word_builder_discard(builder); }

int64_t freak_v4_byte_buffer_new(void) { return freak_byte_buffer_new(); }
int64_t freak_v4_byte_buffer_with_capacity(int64_t capacity) { return freak_byte_buffer_with_capacity(capacity); }
void freak_v4_byte_buffer_release(int64_t buffer) { freak_byte_buffer_release(buffer); }
int64_t freak_v4_byte_buffer_status(int64_t buffer) { return freak_byte_buffer_status(buffer); }
void freak_v4_byte_buffer_clear_status(int64_t buffer) { freak_byte_buffer_clear_status(buffer); }
void freak_v4_byte_buffer_reserve(int64_t buffer, int64_t capacity) { freak_byte_buffer_reserve(buffer, capacity); }
int64_t freak_v4_byte_buffer_capacity(int64_t buffer) { return freak_byte_buffer_capacity(buffer); }
int64_t freak_v4_byte_buffer_length(int64_t buffer) { return freak_byte_buffer_length(buffer); }
int64_t freak_v4_byte_buffer_position(int64_t buffer) { return freak_byte_buffer_position(buffer); }
int64_t freak_v4_byte_buffer_remaining(int64_t buffer) { return freak_byte_buffer_remaining(buffer); }
void freak_v4_byte_buffer_clear(int64_t buffer) { freak_byte_buffer_clear(buffer); }
void freak_v4_byte_buffer_truncate(int64_t buffer, int64_t length) { freak_byte_buffer_truncate(buffer, length); }
void freak_v4_byte_buffer_seek(int64_t buffer, int64_t position) { freak_byte_buffer_seek(buffer, position); }
void freak_v4_byte_buffer_write_byte(int64_t buffer, int64_t value) { freak_byte_buffer_write_byte(buffer, value); }
void freak_v4_byte_buffer_write_int(int64_t buffer, int64_t value) { freak_byte_buffer_write_int(buffer, value); }
void freak_v4_byte_buffer_write_int_be(int64_t buffer, int64_t value) { freak_byte_buffer_write_int_be(buffer, value); }
void freak_v4_byte_buffer_write_word(int64_t buffer, int64_t value) {
    freak_byte_buffer_write_word(buffer, freak_llvm_word_view(value));
}
int64_t freak_v4_byte_buffer_read_byte(int64_t buffer) { return freak_byte_buffer_read_byte(buffer); }
int64_t freak_v4_byte_buffer_read_int(int64_t buffer) { return freak_byte_buffer_read_int(buffer); }
int64_t freak_v4_byte_buffer_read_int_be(int64_t buffer) { return freak_byte_buffer_read_int_be(buffer); }
int64_t freak_v4_byte_buffer_read_word(int64_t buffer, int64_t length) {
    return freak_v4_system_adopt_v35_word(freak_byte_buffer_read_word(buffer, length));
}
int64_t freak_v4_byte_buffer_byte_at(int64_t buffer, int64_t index) { return freak_byte_buffer_byte_at(buffer, index); }
void freak_v4_byte_buffer_set_byte(int64_t buffer, int64_t index, int64_t value) {
    freak_byte_buffer_set_byte(buffer, index, value);
}
int64_t freak_v4_byte_buffer_slice(int64_t buffer, int64_t offset, int64_t length) {
    return freak_byte_buffer_slice(buffer, offset, length);
}
int64_t freak_v4_byte_buffer_to_word(int64_t buffer) {
    return freak_v4_system_adopt_v35_word(freak_byte_buffer_to_word(buffer));
}

double freak_v4_math_sqrt(double value) { return sqrt(value); }
double freak_v4_math_pow(double base, double exponent) { return pow(base, exponent); }
double freak_v4_math_sin(double value) { return sin(value); }
double freak_v4_math_cos(double value) { return cos(value); }
double freak_v4_math_tan(double value) { return tan(value); }
double freak_v4_math_floor(double value) { return floor(value); }
double freak_v4_math_ceil(double value) { return ceil(value); }

#endif /* __wasm__ */
