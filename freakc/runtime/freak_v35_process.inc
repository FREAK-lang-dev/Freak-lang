/* Included once by freak_runtime.c, after its owned words and byte buffers.
   A command is a sequential owner of a child process group/job and its pipes. */
#define FREAK_COMMAND_DOMAIN UINT64_C(0xa000000000000000)
#define FREAK_COMMAND_DOMAIN_MASK UINT64_C(0xf000000000000000)
#define FREAK_COMMAND_GENERATION_MAX UINT32_C(0x0fffffff)

#ifndef _WIN32
#include <sys/mman.h>
#include <sys/stat.h>
#include <sys/ioctl.h>
#include <termios.h>
#if defined(__linux__)
#include <sys/prctl.h>
#endif
#define FREAK_COMMAND_FAMILY_CAPACITY 4096u
#define FREAK_COMMAND_FAMILY_MAGIC UINT64_C(0x465245414b434d44)
#define FREAK_COMMAND_FAMILY_ENV "FREAK_INTERNAL_COMMAND_FAMILY"
typedef struct {
    uint64_t token, parent;
    pid_t group;
    uint32_t depth;
    bool active, cancelled;
} freak_command_family_member;
typedef struct {
    uint64_t magic;
    uint32_t generation;
    freak_command_family_member members[FREAK_COMMAND_FAMILY_CAPACITY];
} freak_command_family;
#endif

typedef struct {
    unsigned char *data;
    size_t length, capacity, limit;
} freak_command_capture;

typedef struct {
    char **argv;
    size_t argc, argv_capacity;
    char *cwd;
    char **env_names, **env_values;
    size_t env_count;
    uint32_t generation;
    bool in_use, child_live, inherited;
    int status;
    int64_t exit_code, signal_number;
    uint64_t deadline_ms;
    char error[256];
    freak_command_capture output, errors;
    /* stdin pipe (command_stdin_pipe): bytes queued by command_write wait in
       stdin_queue from stdin_sent on, and go out without blocking whenever
       the command is serviced. */
    bool stdin_wanted, stdin_close_asked, stdin_broken;
    unsigned char *stdin_queue;
    size_t stdin_sent, stdin_length, stdin_capacity;
    /* command_pty: the child runs on a terminal of pty_columns x pty_rows;
       its stdout and stderr both arrive in output, stdin_write types. */
    bool pty;
    int pty_columns, pty_rows;
#ifdef _WIN32
    HANDLE process, job, stdout_read, stderr_read, stdin_write;
    void *pseudo_console;
#else
    int stdin_write;
    pid_t pid;
    pid_t terminal_owner;
    pid_t guardian_pid;
    bool guardian_live;
    int guardian_write;
    int stdout_read, stderr_read;
    int family_fd;
    freak_command_family *family;
    uint64_t family_token, family_parent;
#endif
} freak_command_record;

static freak_command_record *freak_commands = NULL;
static size_t freak_commands_count = 0;
static size_t freak_commands_capacity = 0;
static size_t freak_commands_live = 0;
static size_t freak_commands_children = 0;
static bool freak_commands_cleanup_registered = false;
#ifdef _WIN32
static wchar_t *freak_command_wide(const char *text);
#endif

static _Noreturn void freak_command_fail(const char *message) {
    fprintf(stderr, "FREAK: process command: %s\n", message);
    exit(1);
}

static void *freak_command_allocate(size_t count, size_t width) {
    if (width && count > SIZE_MAX / width) freak_command_fail("allocation size overflow");
    void *memory = calloc(count ? count : 1, width ? width : 1);
    if (!memory) freak_command_fail("out of memory");
    return memory;
}

static char *freak_command_copy(freak_word value, bool allow_empty) {
    if ((!allow_empty && !value.length) || value.length >= SIZE_MAX ||
            (value.length && (!value.data || memchr(value.data, 0, value.length))))
        freak_command_fail("empty or NUL-containing OS argument");
    if (!freak_system_utf8_valid(value.data, value.length))
        freak_command_fail("OS argument is not valid UTF-8");
    char *copy = freak_command_allocate(value.length + 1, 1);
    if (value.length) memcpy(copy, value.data, value.length);
    return copy;
}

static freak_command_record *freak_command_require(int64_t ticket) {
    uint64_t bits = (uint64_t)ticket;
    uint32_t slot = (uint32_t)bits;
    uint32_t generation = (uint32_t)((bits >> 32) & FREAK_COMMAND_GENERATION_MAX);
    if ((bits & FREAK_COMMAND_DOMAIN_MASK) != FREAK_COMMAND_DOMAIN || !slot ||
            (size_t)slot > freak_commands_count)
        freak_command_fail("invalid or stale command ticket");
    freak_command_record *command = &freak_commands[slot - 1];
    if (!command->in_use || command->generation != generation)
        freak_command_fail("invalid or stale command ticket");
    return command;
}

static void freak_command_configurable(freak_command_record *command) {
    if (command->status != FREAK_COMMAND_READY)
        freak_command_fail("command was already launched");
}

static uint64_t freak_command_now_ms(void) {
    return (uint64_t)freak_time_monotonic_ns() / UINT64_C(1000000);
}

static void freak_command_native_stop(freak_command_record *command);
static void freak_command_wait_record(freak_command_record *command);

static void freak_command_cleanup(void) {
    for (size_t index = 0; index < freak_commands_count; index++) {
        freak_command_record *command = &freak_commands[index];
        if (command->in_use && (command->child_live
#ifndef _WIN32
                || command->guardian_live
#endif
                )) {
            command->status = FREAK_COMMAND_CANCELLED;
            freak_command_native_stop(command);
            freak_command_wait_record(command);
        }
    }
#if defined(FREAK_RUNTIME_OWNERSHIP_AUDIT) || defined(FREAK_C_RUNTIME_OWNERSHIP_AUDIT)
    if (freak_commands_live) {
        fprintf(stderr, "FREAK: ownership audit found %llu live process command(s)\n",
                (unsigned long long)freak_commands_live);
        _Exit(1);
    }
#endif
}

int64_t freak_process_command_new(freak_word executable) {
    char *name = freak_command_copy(executable, false);
    if (!freak_commands_cleanup_registered) {
        if (atexit(freak_command_cleanup) != 0) freak_command_fail("cannot register child cleanup");
        freak_commands_cleanup_registered = true;
    }
    size_t slot = 0;
    while (slot < freak_commands_count && (freak_commands[slot].in_use ||
            freak_commands[slot].generation == FREAK_COMMAND_GENERATION_MAX)) slot++;
    if (slot == freak_commands_count) {
        if (slot >= UINT32_MAX - 1) freak_command_fail("command ticket table exhausted");
        if (slot == freak_commands_capacity) {
            size_t capacity = freak_commands_capacity ? freak_commands_capacity * 2 : 16;
            if (capacity < freak_commands_capacity || capacity > SIZE_MAX / sizeof(*freak_commands))
                freak_command_fail("command table size overflow");
            freak_command_record *grown = realloc(freak_commands, capacity * sizeof(*grown));
            if (!grown) freak_command_fail("out of memory growing command table");
            memset(grown + freak_commands_capacity, 0,
                    (capacity - freak_commands_capacity) * sizeof(*grown));
            freak_commands = grown;
            freak_commands_capacity = capacity;
        }
        freak_commands_count++;
    }
    freak_command_record *command = &freak_commands[slot];
    uint32_t generation = command->generation + 1;
    memset(command, 0, sizeof(*command));
    command->generation = generation;
    command->in_use = true;
    command->exit_code = -1;
    command->argv_capacity = 4;
    command->argv = freak_command_allocate(command->argv_capacity, sizeof(char *));
    command->argv[0] = name;
    command->argc = 1;
#ifndef _WIN32
    command->stdout_read = command->stderr_read = command->family_fd = command->guardian_write = -1;
    command->stdin_write = -1;
#endif
    freak_commands_live++;
    return (int64_t)(FREAK_COMMAND_DOMAIN | ((uint64_t)generation << 32) | (slot + 1));
}

void freak_process_command_arg(int64_t ticket, freak_word argument) {
    freak_command_record *command = freak_command_require(ticket);
    freak_command_configurable(command);
    if (command->argc >= 65535) freak_command_fail("too many command arguments");
    if (command->argc + 1 == command->argv_capacity) {
        size_t capacity = command->argv_capacity * 2;
        char **grown = realloc(command->argv, capacity * sizeof(char *));
        if (!grown) freak_command_fail("out of memory growing argument vector");
        command->argv = grown;
        command->argv_capacity = capacity;
    }
    command->argv[command->argc++] = freak_command_copy(argument, true);
    command->argv[command->argc] = NULL;
}

void freak_process_command_cwd(int64_t ticket, freak_word directory) {
    freak_command_record *command = freak_command_require(ticket);
    freak_command_configurable(command);
    char *copy = freak_command_copy(directory, false);
    free(command->cwd);
    command->cwd = copy;
}

static void freak_command_override(int64_t ticket, freak_word name, const freak_word *value) {
    freak_command_record *command = freak_command_require(ticket);
    freak_command_configurable(command);
    char *key = freak_command_copy(name, false);
    char *text = value ? freak_command_copy(*value, true) : NULL;
    if (strchr(key, '=')) freak_command_fail("environment name contains '='");
    for (size_t index = 0; index < command->env_count; index++) {
#ifdef _WIN32
        wchar_t *old_name = freak_command_wide(command->env_names[index]);
        wchar_t *new_name = freak_command_wide(key);
        bool same = CompareStringOrdinal(old_name, -1, new_name, -1, TRUE) == CSTR_EQUAL;
        free(old_name); free(new_name);
#else
        bool same = strcmp(command->env_names[index], key) == 0;
#endif
        if (same) {
            free(key);
            free(command->env_values[index]);
            command->env_values[index] = text;
            return;
        }
    }
    if (command->env_count >= 65535) freak_command_fail("too many environment overrides");
    size_t count = command->env_count + 1;
    char **names = realloc(command->env_names, count * sizeof(char *));
    if (!names) freak_command_fail("out of memory growing environment");
    command->env_names = names;
    char **values = realloc(command->env_values, count * sizeof(char *));
    if (!values) freak_command_fail("out of memory growing environment");
    command->env_values = values;
    command->env_names[command->env_count] = key;
    command->env_values[command->env_count++] = text;
}

void freak_process_command_env(int64_t ticket, freak_word name, freak_word value) {
    freak_command_override(ticket, name, &value);
}
void freak_process_command_unset_env(int64_t ticket, freak_word name) {
    freak_command_override(ticket, name, NULL);
}

static void freak_command_set_error(freak_command_record *command, const char *reason) {
    snprintf(command->error, sizeof(command->error), "%s", reason);
}

static void freak_command_capture_append(freak_command_record *command,
        freak_command_capture *capture, const unsigned char *bytes, size_t length) {
    size_t accepted = length;
    if (accepted > capture->limit - capture->length) accepted = capture->limit - capture->length;
    if (accepted) {
        size_t needed = capture->length + accepted;
        if (needed > capture->capacity) {
            size_t capacity = capture->capacity ? capture->capacity : 4096;
            if (capacity > capture->limit) capacity = capture->limit;
            while (capacity < needed) {
                if (capacity > capture->limit / 2) { capacity = capture->limit; break; }
                capacity *= 2;
            }
            unsigned char *grown = realloc(capture->data, capacity);
            if (!grown) freak_command_fail("out of memory capturing child output");
            capture->data = grown;
            capture->capacity = capacity;
        }
        memcpy(capture->data + capture->length, bytes, accepted);
        capture->length += accepted;
    }
    if (accepted != length && (command->status == FREAK_COMMAND_RUNNING ||
            command->status == FREAK_COMMAND_EXITED || command->status == FREAK_COMMAND_SIGNALED)) {
        command->status = FREAK_COMMAND_OUTPUT_LIMIT;
        freak_command_set_error(command, "child output limit exceeded");
        freak_command_native_stop(command);
    }
}

#ifndef _WIN32
extern char **environ;

static void freak_command_close_pipe(int *descriptor) {
    if (*descriptor >= 0) close(*descriptor);
    *descriptor = -1;
}

/* write() to a pipe whose reader is gone raises SIGPIPE, which would end
   the whole program. Block it around the write and swallow one we caused. */
static ssize_t freak_command_write_quietly(int descriptor, const unsigned char *data, size_t length) {
    sigset_t blocked, previous, pending;
    sigemptyset(&blocked); sigaddset(&blocked, SIGPIPE);
    if (sigprocmask(SIG_BLOCK, &blocked, &previous) != 0) return -1;
    sigpending(&pending);
    bool was_pending = sigismember(&pending, SIGPIPE) == 1;
    ssize_t written;
    do { written = write(descriptor, data, length); } while (written < 0 && errno == EINTR);
    int saved = errno;
    if (written < 0 && saved == EPIPE && !was_pending) {
        sigpending(&pending);
        int taken = 0;
        if (sigismember(&pending, SIGPIPE) == 1) (void)sigwait(&blocked, &taken);
    }
    (void)sigprocmask(SIG_SETMASK, &previous, NULL);
    errno = saved;
    return written;
}

static void freak_command_stdin_drop(freak_command_record *command) {
    freak_command_close_pipe(&command->stdin_write);
    command->stdin_sent = command->stdin_length = 0;
}

static void freak_command_stdin_flush(freak_command_record *command) {
    if (command->stdin_write < 0) return;
    while (command->stdin_sent < command->stdin_length) {
        ssize_t count = freak_command_write_quietly(command->stdin_write, command->stdin_queue + command->stdin_sent,
                command->stdin_length - command->stdin_sent);
        if (count > 0) { command->stdin_sent += (size_t)count; continue; }
        if (count < 0 && (errno == EAGAIN || errno == EWOULDBLOCK)) break;
        /* EPIPE and friends: the child closed its stdin or exited. */
        command->stdin_broken = true;
        freak_command_stdin_drop(command);
        return;
    }
    if (command->stdin_close_asked && command->stdin_sent == command->stdin_length)
        freak_command_close_pipe(&command->stdin_write);
}

/* Sends what it can; once the child is gone nobody will read the rest. */
static void freak_command_stdin_service(freak_command_record *command) {
    if (command->stdin_write < 0) return;
    freak_command_stdin_flush(command);
    if (!command->child_live) freak_command_stdin_drop(command);
}

static bool freak_command_pipe(int descriptors[2]) {
    if (pipe(descriptors) != 0) return false;
    /* Private descriptors must survive dup2 of child stdio even when the
       application launched us with one or more standard descriptors closed. */
    for (int i = 0; i < 2; i++) {
        if (descriptors[i] >= 3) continue;
        int replacement = fcntl(descriptors[i], F_DUPFD, 3);
        if (replacement < 0) {
            int saved = errno; close(descriptors[0]); close(descriptors[1]);
            descriptors[0] = descriptors[1] = -1; errno = saved; return false;
        }
        close(descriptors[i]); descriptors[i] = replacement;
    }
    if (fcntl(descriptors[0], F_SETFD, FD_CLOEXEC) < 0 ||
            fcntl(descriptors[1], F_SETFD, FD_CLOEXEC) < 0) {
        int saved = errno;
        close(descriptors[0]); close(descriptors[1]);
        descriptors[0] = descriptors[1] = -1;
        errno = saved;
        return false;
    }
    return true;
}

/* The private inherited descriptor identifies API-created descendants. This
   registry is process-local ownership metadata, not a filesystem path or a
   caller-provided PID. Record locks prevent concurrent fork/reap/cancellation.
   No lock is held while waiting for a child or running application code. */
static bool freak_command_family_lock(freak_command_record *command) {
    struct flock lock = {0}; lock.l_type = F_WRLCK; lock.l_whence = SEEK_SET;
    int result;
    do { result = fcntl(command->family_fd, F_SETLKW, &lock); } while (result < 0 && errno == EINTR);
    return result == 0;
}
static void freak_command_family_unlock(freak_command_record *command) {
    struct flock lock = {0}; lock.l_type = F_UNLCK; lock.l_whence = SEEK_SET;
    if (fcntl(command->family_fd, F_SETLK, &lock) < 0) freak_command_fail("cannot unlock command family");
}
static freak_command_family_member *freak_command_family_find(freak_command_family *family, uint64_t token) {
    uint32_t slot = (uint32_t)token;
    if (!slot || slot > FREAK_COMMAND_FAMILY_CAPACITY) return NULL;
    freak_command_family_member *member = &family->members[slot - 1];
    return member->token == token ? member : NULL;
}
static void freak_command_family_close(freak_command_record *command) {
    if (command->family) munmap(command->family, sizeof(*command->family));
    command->family = NULL;
    freak_command_close_pipe(&command->family_fd);
}
static bool freak_command_family_prepare(freak_command_record *command) {
    int inherited_fd = -1; uint64_t inherited_token = 0;
    freak_process_environment_acquire();
    const char *value = getenv(FREAK_COMMAND_FAMILY_ENV);
    if (value) {
        char *end; errno = 0;
        long descriptor = strtol(value, &end, 10);
        if (!errno && descriptor >= 3 && descriptor <= INT_MAX && *end == ':') {
            const char *token_start = end + 1;
            unsigned long long token = strtoull(token_start, &end, 10);
            if (!errno && token_start != end && !*end && token && token <= INT64_MAX) {
                inherited_fd = (int)descriptor; inherited_token = (uint64_t)token;
            }
        }
    }
    freak_process_environment_release();
    if (inherited_fd >= 0) {
        struct stat metadata;
        if (fstat(inherited_fd, &metadata) == 0 && S_ISREG(metadata.st_mode) &&
                metadata.st_uid == getuid() && (metadata.st_mode & 0777) == 0600 && metadata.st_nlink == 0 &&
                metadata.st_size == (off_t)sizeof(freak_command_family)) {
            int descriptor = fcntl(inherited_fd, F_DUPFD, 3);
            if (descriptor < 0) return false;
            freak_command_family *family = mmap(NULL, sizeof(*family), PROT_READ | PROT_WRITE, MAP_SHARED, descriptor, 0);
            if (family == MAP_FAILED) { close(descriptor); return false; }
            command->family_fd = descriptor; command->family = family;
            if (!freak_command_family_lock(command)) { freak_command_family_close(command); return false; }
            freak_command_family_member *parent = freak_command_family_find(family, inherited_token);
            bool recognized = family->magic == FREAK_COMMAND_FAMILY_MAGIC &&
                    (!parent || !parent->active || parent->cancelled || parent->group == getpgrp());
            if (recognized) command->family_parent = inherited_token;
            freak_command_family_unlock(command);
            if (recognized) {
                if (fcntl(descriptor, F_SETFD, FD_CLOEXEC) < 0 ||
                        fcntl(inherited_fd, F_SETFD, FD_CLOEXEC) < 0) { freak_command_family_close(command); return false; }
                return true;
            }
            freak_command_family_close(command);
        }
    }
    char path[] = "/tmp/freak-command-family-XXXXXX";
    int descriptor = mkstemp(path);
    if (descriptor < 0) return false;
    if (descriptor < 3) {
        int replacement = fcntl(descriptor, F_DUPFD, 3);
        int saved = errno; close(descriptor); descriptor = replacement;
        if (descriptor < 0) { (void)unlink(path); errno = saved; return false; }
    }
    if (unlink(path) < 0 || fcntl(descriptor, F_SETFD, FD_CLOEXEC) < 0 ||
            ftruncate(descriptor, (off_t)sizeof(freak_command_family)) < 0) {
        int saved = errno; close(descriptor); errno = saved; return false;
    }
    freak_command_family *family = mmap(NULL, sizeof(*family), PROT_READ | PROT_WRITE, MAP_SHARED, descriptor, 0);
    if (family == MAP_FAILED) { int saved = errno; close(descriptor); errno = saved; return false; }
    family->magic = FREAK_COMMAND_FAMILY_MAGIC;
    command->family_fd = descriptor; command->family = family; return true;
}
/* Returns with the lock held. Registration is published before exec can run
   another FREAK API; cancelled ancestors prevent a late spawn from escaping. */
static bool freak_command_family_reserve(freak_command_record *command) {
    if (!freak_command_family_lock(command)) return false;
    freak_command_family *family = command->family;
    freak_command_family_member *parent = freak_command_family_find(family, command->family_parent);
    if (command->family_parent && (!parent || !parent->active || parent->cancelled)) {
        command->status = FREAK_COMMAND_CANCELLED;
        freak_command_set_error(command, "ancestor command was cancelled");
        freak_command_family_unlock(command); return false;
    }
    size_t slot = 0;
    while (slot < FREAK_COMMAND_FAMILY_CAPACITY && family->members[slot].active) slot++;
    if (slot == FREAK_COMMAND_FAMILY_CAPACITY || family->generation == INT32_MAX || (parent && parent->depth >= 128)) {
        errno = EOVERFLOW; freak_command_family_unlock(command); return false;
    }
    uint64_t token = ((uint64_t)++family->generation << 32) | (slot + 1);
    family->members[slot] = (freak_command_family_member){token, command->family_parent, 0,
            parent ? parent->depth + 1 : 0, true, false};
    command->family_token = token; return true;
}
static bool freak_command_family_descendant(freak_command_family *family,
        freak_command_family_member *member, uint64_t ancestor) {
    for (unsigned depth = 0; member && depth <= 128; depth++) {
        if (member->token == ancestor) return true;
        member = freak_command_family_find(family, member->parent);
    }
    return false;
}
static void freak_command_family_stop_locked(freak_command_record *command) {
    freak_command_family *family = command->family;
    if (!family || !command->family_token) return;
    /* Descendants die before their reaper ancestors. Each group leader remains
       present until its slot is retired under this same process-scoped lock.
       A guardian holds the group identity even if a leader's parent dies;
       signalling never follows identity retirement or guesses a recycled PID. */
    for (int depth = 128; depth >= 0; depth--) {
        for (size_t i = 0; i < FREAK_COMMAND_FAMILY_CAPACITY; i++) {
            freak_command_family_member *member = &family->members[i];
            if (!member->active || member->depth != (uint32_t)depth ||
                    !freak_command_family_descendant(family, member, command->family_token)) continue;
            member->cancelled = true;
            member->active = false;
            if (member->group > 0) (void)kill(-member->group, SIGKILL);
        }
    }
}
static void freak_command_family_forget_locked(freak_command_record *command) {
    freak_command_family_member *member = freak_command_family_find(command->family, command->family_token);
    if (member) { member->active = false; member->cancelled = true; }
}
/* Capture descriptors in the parent, before fork. The guardian must not keep
   application sockets, stream writers, or another job's owner pipe alive. */
static int *freak_command_open_descriptors(size_t *count) {
    DIR *directory = opendir("/dev/fd");
    if (!directory) directory = opendir("/proc/self/fd");
    if (!directory) return NULL;
    int excluded = dirfd(directory);
    size_t capacity = 32; *count = 0;
    int *descriptors = freak_command_allocate(capacity, sizeof(*descriptors));
    struct dirent *entry;
    for (;;) {
        errno = 0; entry = readdir(directory);
        if (!entry) {
            int failure = errno;
            if (failure) { free(descriptors); closedir(directory); errno = failure; return NULL; }
            break;
        }
        char *end; errno = 0; long descriptor = strtol(entry->d_name, &end, 10);
        if (errno || end == entry->d_name || *end || descriptor < 0 || descriptor > INT_MAX || descriptor == excluded) continue;
        if (*count == capacity) {
            if (capacity >= 1048576) { free(descriptors); closedir(directory); errno = EOVERFLOW; return NULL; }
            capacity *= 2;
            int *grown = realloc(descriptors, capacity * sizeof(*grown));
            if (!grown) freak_command_fail("out of memory enumerating child descriptors");
            descriptors = grown;
        }
        descriptors[(*count)++] = (int)descriptor;
    }
    int saved = errno; closedir(directory); errno = saved;
    return descriptors;
}
static _Noreturn void freak_command_guardian(freak_command_record *command,
        int owner_read, const int *descriptors, size_t count) {
    if (setpgid(0, command->pid) < 0) _exit(127);
    for (size_t i = 0; i < count; i++) {
        int fd = descriptors[i];
        if (fd != owner_read && fd != command->family_fd) close(fd);
    }
    unsigned char ignored;
    for (;;) {
        ssize_t received = read(owner_read, &ignored, 1);
        if (received < 0 && errno == EINTR) continue;
        if (received <= 0) break;
    }
    /* EOF also handles abrupt SIGTERM/SIGKILL of the owning FREAK process.
       Retirement precedes signalling because this process belongs to the
       final group being killed; the kernel releases its record lock at exit. */
    if (freak_command_family_lock(command)) {
        freak_command_family_stop_locked(command);
        freak_command_family_unlock(command);
    }
    /* The guardian itself pins this exact group even if an external reaper
       consumed the leader. Generic non-API children are still group-owned. */
    (void)kill(-getpgrp(), SIGKILL);
    _exit(0);
}
static char **freak_command_environment(freak_command_record *command) {
    freak_process_environment_acquire();
    size_t count = 0;
    while (environ[count]) count++;
    char **result = freak_command_allocate(count + command->env_count + 2, sizeof(char *));
    size_t used = 0;
    for (size_t index = 0; index < count; index++) {
        bool overridden = strncmp(environ[index], FREAK_COMMAND_FAMILY_ENV "=", sizeof(FREAK_COMMAND_FAMILY_ENV)) == 0;
        for (size_t key = 0; key < command->env_count; key++) {
            size_t length = strlen(command->env_names[key]);
            if (strncmp(environ[index], command->env_names[key], length) == 0 &&
                    environ[index][length] == '=') { overridden = true; break; }
        }
        if (!overridden) {
            /* Inherited POSIX environment storage can contain arbitrary bytes;
               preserve it without treating it as a new FREAK text argument. */
            size_t length = strlen(environ[index]);
            result[used] = freak_command_allocate(length + 1, 1);
            memcpy(result[used++], environ[index], length + 1);
        }
    }
    freak_process_environment_release();
    for (size_t key = 0; key < command->env_count; key++) {
        if (!command->env_values[key] || !strcmp(command->env_names[key], FREAK_COMMAND_FAMILY_ENV)) continue;
        size_t names = strlen(command->env_names[key]), values = strlen(command->env_values[key]);
        if (values > SIZE_MAX - names - 2) freak_command_fail("environment size overflow");
        char *entry = freak_command_allocate(names + values + 2, 1);
        memcpy(entry, command->env_names[key], names);
        entry[names] = '=';
        memcpy(entry + names + 1, command->env_values[key], values);
        result[used++] = entry;
    }
    char private_entry[128];
    snprintf(private_entry, sizeof(private_entry), FREAK_COMMAND_FAMILY_ENV "=%d:%llu",
            command->family_fd, (unsigned long long)command->family_token);
    result[used] = freak_command_copy(freak_word_lit(private_entry), true);
    return result;
}

static void freak_command_free_environment(char **environment) {
    if (!environment) return;
    for (size_t index = 0; environment[index]; index++) free(environment[index]);
    free(environment);
}

static char **freak_command_executables(freak_command_record *command, char **environment) {
    if (strchr(command->argv[0], '/')) {
        char **targets = freak_command_allocate(2, sizeof(char *));
        targets[0] = freak_command_copy(freak_word_lit(command->argv[0]), false);
        return targets;
    }
    const char *path = "/bin:/usr/bin";
    for (size_t index = 0; environment[index]; index++)
        if (strncmp(environment[index], "PATH=", 5) == 0) path = environment[index] + 5;
    size_t count = 1;
    for (const char *cursor = path; *cursor; cursor++) if (*cursor == ':') count++;
    char **targets = freak_command_allocate(count + 1, sizeof(char *));
    const char *cursor = path;
    for (size_t index = 0; index < count; index++) {
        const char *end = strchr(cursor, ':');
        size_t directory = end ? (size_t)(end - cursor) : strlen(cursor);
        size_t name = strlen(command->argv[0]);
        if (directory > SIZE_MAX - name - 2) freak_command_fail("executable search path overflow");
        targets[index] = freak_command_allocate(directory + name + 2, 1);
        if (directory) {
            memcpy(targets[index], cursor, directory);
            targets[index][directory++] = '/';
        }
        memcpy(targets[index] + directory, command->argv[0], name);
        cursor = end ? end + 1 : cursor + strlen(cursor);
    }
    return targets;
}

static void freak_command_native_stop(freak_command_record *command) {
    if ((command->child_live || command->guardian_live) && command->family) {
        if (!freak_command_family_lock(command)) freak_command_fail("cannot lock command family for cancellation");
        freak_command_family_stop_locked(command);
        freak_command_family_unlock(command);
    }
}

static bool freak_command_terminal_set(pid_t foreground) {
    sigset_t blocked, previous;
    sigemptyset(&blocked);
    sigaddset(&blocked, SIGTTOU);
    if (sigprocmask(SIG_BLOCK, &blocked, &previous) != 0) return false;
    int result = tcsetpgrp(STDIN_FILENO, foreground);
    int saved = errno;
    (void)sigprocmask(SIG_SETMASK, &previous, NULL);
    errno = saved;
    return result == 0;
}

static void freak_command_terminal_restore(freak_command_record *command) {
    if (command->terminal_owner) {
        if (!freak_command_terminal_set(command->terminal_owner)) {
            command->status = FREAK_COMMAND_IO_ERROR;
            freak_command_set_error(command, "could not restore terminal foreground ownership");
        }
        command->terminal_owner = 0;
    }
}

/* A terminal's program lives in a session of its own, outside the group the
   runtime stops. When we stopped the owner (cancel, timeout, output limit,
   I/O error), closing our side of the terminal hangs that session up;
   waiting for its output to go quiet could wait forever. */
static bool freak_command_pty_abandoned(freak_command_record *command) {
    return command->pty && command->status != FREAK_COMMAND_EXITED &&
            command->status != FREAK_COMMAND_SIGNALED;
}

static void freak_command_drain(freak_command_record *command, int *descriptor,
        freak_command_capture *capture) {
    unsigned char bytes[4096];
    /* Bound each turn so a flooding stdout cannot starve stderr/deadlines. */
    for (int turn = 0; *descriptor >= 0 && turn < 16; turn++) {
        ssize_t count = read(*descriptor, bytes, sizeof(bytes));
        if (count > 0) freak_command_capture_append(command, capture, bytes, (size_t)count);
        else if (count == 0) freak_command_close_pipe(descriptor);
        else if (errno == EINTR) continue;
        else if (errno == EAGAIN || errno == EWOULDBLOCK) break;
        /* Linux reports a terminal whose every child side closed as EIO */
        else if (errno == EIO && command->pty) freak_command_close_pipe(descriptor);
        else {
            freak_command_close_pipe(descriptor);
            if (command->status == FREAK_COMMAND_RUNNING) {
                command->status = FREAK_COMMAND_IO_ERROR;
                freak_command_set_error(command, "could not read child output");
                freak_command_native_stop(command);
            }
        }
    }
}

static void freak_command_service_record(freak_command_record *command,bool blocking) {
    freak_command_stdin_service(command);
    while (command->child_live || command->guardian_live || command->stdout_read >= 0 || command->stderr_read >= 0) {
        freak_command_stdin_service(command);
        freak_command_drain(command, &command->stdout_read, &command->output);
        freak_command_drain(command, &command->stderr_read, &command->errors);
        if (command->child_live) {
            int status = 0;
            pid_t waited = 0;
            if (!freak_command_family_lock(command)) freak_command_fail("cannot lock command family for reaping");
            siginfo_t observation; memset(&observation, 0, sizeof(observation));
            int observed = waitid(P_PID, (id_t)command->pid, &observation, WEXITED | WNOHANG | WNOWAIT);
            if (observed == 0 && observation.si_pid == command->pid) {
                freak_command_family_stop_locked(command);
                do { waited = waitpid(command->pid, &status, WNOHANG); } while (waited < 0 && errno == EINTR);
                freak_command_family_forget_locked(command);
            } else if (observed < 0 && errno != EINTR) {
                /* An external reaper consumed the owner. Its numeric PID is
                   no longer an identity that this runtime may signal. */
                waited = -1; freak_command_family_forget_locked(command);
                freak_command_close_pipe(&command->guardian_write);
            }
            int wait_error = errno;
            freak_command_family_unlock(command);
            errno = wait_error;
            if (waited == command->pid) {
                command->child_live = false;
                freak_commands_children--;
                if (command->status == FREAK_COMMAND_RUNNING) {
                    if (WIFEXITED(status)) {
                        command->status = FREAK_COMMAND_EXITED;
                        command->exit_code = WEXITSTATUS(status);
                    } else if (WIFSIGNALED(status)) {
                        command->status = FREAK_COMMAND_SIGNALED;
                        command->signal_number = WTERMSIG(status);
                        freak_command_set_error(command, "child terminated by signal");
                    }
                }
                freak_command_terminal_restore(command);
            } else if (waited < 0 && errno != EINTR) {
                command->child_live = false;
                freak_commands_children--;
                command->status = FREAK_COMMAND_IO_ERROR;
                freak_command_set_error(command, "could not reap child process");
                freak_command_terminal_restore(command);
            }
        }
        if (command->guardian_live) {
            int status;
            pid_t guardian = waitpid(command->guardian_pid, &status, WNOHANG);
            if (guardian == command->guardian_pid || (guardian < 0 && errno == ECHILD)) {
                command->guardian_live = false; freak_commands_children--;
                freak_command_close_pipe(&command->guardian_write);
            }
        }
        if (!command->child_live && !command->guardian_live && command->stdout_read < 0 && command->stderr_read < 0) break;
        if (!command->child_live) {
            /* All direct-child output is now in the pipes. Close an inherited
               writer held by a detached daemon instead of waiting forever.
               Drain buffered data in bounded turns before closing. */
            size_t out_before = command->output.length, err_before = command->errors.length;
            freak_command_drain(command, &command->stdout_read, &command->output);
            freak_command_drain(command, &command->stderr_read, &command->errors);
            if (out_before == command->output.length || freak_command_pty_abandoned(command))
                freak_command_close_pipe(&command->stdout_read);
            if (err_before == command->errors.length) freak_command_close_pipe(&command->stderr_read);
            if (!blocking) return;
            if (!command->guardian_live) continue;
        }
        if (command->status == FREAK_COMMAND_RUNNING && command->deadline_ms &&
                freak_command_now_ms() >= command->deadline_ms) {
            command->status = FREAK_COMMAND_TIMED_OUT;
            freak_command_set_error(command, "child process timed out");
            freak_command_native_stop(command);
        }
        if (!blocking) return;
        /* Also wake when a full stdin pipe has room again (poll skips -1). */
        int waiting_input = command->stdin_sent < command->stdin_length ? command->stdin_write : -1;
        struct pollfd descriptors[3] = {
            {command->stdout_read, POLLIN | POLLHUP, 0},
            {command->stderr_read, POLLIN | POLLHUP, 0},
            {waiting_input, POLLOUT, 0}
        };
        int delay = 10;
        if (poll(descriptors, 3, delay) < 0 && errno != EINTR) {
            command->status = FREAK_COMMAND_IO_ERROR;
            freak_command_set_error(command, "could not poll child output");
            freak_command_native_stop(command);
            freak_command_close_pipe(&command->stdout_read);
            freak_command_close_pipe(&command->stderr_read);
        }
    }
}

static void freak_command_wait_record(freak_command_record *command) {
    freak_command_service_record(command,true);
}

enum freak_command_launch_stage {
    FREAK_COMMAND_LAUNCH_SETPGID = 1,
    FREAK_COMMAND_LAUNCH_FAMILY_FD,
    FREAK_COMMAND_LAUNCH_CHDIR,
    FREAK_COMMAND_LAUNCH_TERMINAL,
    FREAK_COMMAND_LAUNCH_STDOUT,
    FREAK_COMMAND_LAUNCH_STDERR,
    FREAK_COMMAND_LAUNCH_EXECVE,
    FREAK_COMMAND_LAUNCH_GUARDIAN_READY,
    FREAK_COMMAND_LAUNCH_STDIN,
    FREAK_COMMAND_LAUNCH_PTY
};
typedef struct {
    int32_t error;
    uint32_t stage;
} freak_command_launch_failure;
_Static_assert(sizeof(freak_command_launch_failure) == 8, "fixed POSIX launch-error record");

static const char *freak_command_launch_stage_name(uint32_t stage) {
    switch (stage) {
        case FREAK_COMMAND_LAUNCH_SETPGID: return "setpgid";
        case FREAK_COMMAND_LAUNCH_FAMILY_FD: return "family-fd";
        case FREAK_COMMAND_LAUNCH_CHDIR: return "chdir";
        case FREAK_COMMAND_LAUNCH_TERMINAL: return "terminal";
        case FREAK_COMMAND_LAUNCH_PTY: return "pty";
        case FREAK_COMMAND_LAUNCH_STDOUT: return "stdout";
        case FREAK_COMMAND_LAUNCH_STDERR: return "stderr";
        case FREAK_COMMAND_LAUNCH_EXECVE: return "execve";
        case FREAK_COMMAND_LAUNCH_GUARDIAN_READY: return "guardian-ready";
        case FREAK_COMMAND_LAUNCH_STDIN: return "stdin";
        default: return NULL;
    }
}

/* Opens a pseudo-terminal: pair[0] is our side (non-blocking), pair[1] the
   side the child gets as its controlling terminal. Both close on exec. */
static bool freak_command_pty_open(freak_command_record *command, int pair[2]) {
#if defined(__linux__)
    int controller = open("/dev/ptmx", O_RDWR | O_NOCTTY | O_CLOEXEC);
    if (controller < 0) return false;
    int unlock = 0; unsigned int number = 0;
    char name[64];
    if (ioctl(controller, TIOCSPTLCK, &unlock) != 0 || ioctl(controller, TIOCGPTN, &number) != 0) {
        int saved = errno; close(controller); errno = saved; return false;
    }
    snprintf(name, sizeof(name), "/dev/pts/%u", number);
#else
    int controller = posix_openpt(O_RDWR | O_NOCTTY);
    if (controller < 0) return false;
    const char *found = grantpt(controller) == 0 && unlockpt(controller) == 0 ? ptsname(controller) : NULL;
    if (!found || strlen(found) >= 64) {
        int saved = found ? ENAMETOOLONG : errno; close(controller); errno = saved; return false;
    }
    char name[64];
    memcpy(name, found, strlen(found) + 1);
#endif
    int terminal = open(name, O_RDWR | O_NOCTTY);
    if (terminal < 0) { int saved = errno; close(controller); errno = saved; return false; }
    pair[0] = controller; pair[1] = terminal;
    for (int i = 0; i < 2; i++) {
        /* keep clear of 0-2, which the child's terminal is about to take */
        if (pair[i] < 3) {
            int moved = fcntl(pair[i], F_DUPFD, 3);
            if (moved < 0) goto failed;
            close(pair[i]); pair[i] = moved;
        }
        if (fcntl(pair[i], F_SETFD, FD_CLOEXEC) < 0) goto failed;
    }
    if (fcntl(pair[0], F_SETFL, O_NONBLOCK) < 0) goto failed;
    struct winsize size;
    memset(&size, 0, sizeof(size));
    size.ws_col = (unsigned short)command->pty_columns; size.ws_row = (unsigned short)command->pty_rows;
    if (ioctl(pair[0], TIOCSWINSZ, &size) != 0) goto failed;
    return true;
failed:;
    int saved = errno;
    close(pair[0]); close(pair[1]); pair[0] = pair[1] = -1;
    errno = saved;
    return false;
}

/* The forked owner of a terminal child. The program itself runs in a session
   of its own (a terminal needs a session leader), so this process stays in
   the command's group as the thing the runtime waits for and stops: it
   holds nothing open, waits for the program and exits the same way. */
static _Noreturn void freak_command_pty_owner(pid_t program, const int *descriptors, size_t count) {
    for (size_t i = 0; i < count; i++) close(descriptors[i]);
    int status = 0;
    pid_t waited;
    do { waited = waitpid(program, &status, 0); } while (waited < 0 && errno == EINTR);
    if (waited == program && WIFSIGNALED(status)) {
        int number = WTERMSIG(status);
        sigset_t only; sigemptyset(&only); sigaddset(&only, number);
        signal(number, SIG_DFL);
        sigprocmask(SIG_UNBLOCK, &only, NULL);
        kill(getpid(), number);
    }
    _exit(waited == program && WIFEXITED(status) ? WEXITSTATUS(status) : 127);
}

/* In the program's process: a new session whose controlling terminal is
   terminal, on stdin, stdout and stderr. Returns 0 or an errno. */
static int freak_command_pty_attach(int terminal, pid_t owner) {
    if (setsid() < 0) return errno;
    if (ioctl(terminal, TIOCSCTTY, 0) < 0) return errno;
    for (int target = 0; target < 3; target++)
        if (dup2(terminal, target) < 0) return errno;
    close(terminal);
#if defined(__linux__)
    /* the owner stopped (cancelled): hang the program up like a closed
       terminal window would */
    if (prctl(PR_SET_PDEATHSIG, SIGHUP) != 0) return errno;
    if (getppid() != owner) return ECHILD;
#else
    (void)owner;
#endif
    return 0;
}

static bool freak_command_posix_spawn(freak_command_record *command) {
    int output[2] = {-1, -1}, errors[2] = {-1, -1}, execution[2] = {-1, -1}, guardian[2] = {-1, -1};
    int startup[2] = {-1, -1}, input[2] = {-1, -1}, terminal[2] = {-1, -1};
    int *descriptors = NULL; size_t descriptor_count = 0;
    char **environment = NULL, **executables = NULL;
    bool family_locked = false;
    if (!freak_command_family_prepare(command)) goto failed;
    if (command->inherited && isatty(STDIN_FILENO)) {
        pid_t owner = tcgetpgrp(STDIN_FILENO);
        if (owner >= 0 && owner != getpgrp()) {
            errno = EPERM;
            goto failed;
        }
        if (owner >= 0) command->terminal_owner = owner;
    }
    bool piped = !command->inherited && !command->pty;
    if ((piped && (!freak_command_pipe(output) || !freak_command_pipe(errors))) ||
            !freak_command_pipe(execution) || !freak_command_pipe(guardian) ||
            !freak_command_pipe(startup)) goto failed;
    if (piped && (fcntl(output[0], F_SETFL, O_NONBLOCK) < 0 ||
            fcntl(errors[0], F_SETFL, O_NONBLOCK) < 0)) goto failed;
    /* Made before the descriptor list, so the guardian closes our writer and
       the child sees EOF once we close it. */
    if (command->stdin_wanted && !command->pty &&
            (!freak_command_pipe(input) || fcntl(input[1], F_SETFL, O_NONBLOCK) < 0))
        goto failed;
    /* A terminal: we read its output and type into it through one controller
       (input[1] is a second descriptor for it, so closing stdin stays apart). */
    if (command->pty && (!freak_command_pty_open(command, terminal) ||
            (input[1] = fcntl(terminal[0], F_DUPFD_CLOEXEC, 3)) < 0)) goto failed;
    descriptors = freak_command_open_descriptors(&descriptor_count);
    if (!descriptors) goto failed;
    if (!freak_command_family_reserve(command)) goto failed;
    family_locked = true;
    environment = freak_command_environment(command);
    executables = freak_command_executables(command, environment);
    pid_t pid = fork();
    if (pid < 0) goto failed;
    if (pid == 0) {
        close(execution[0]);
        close(startup[1]);
        int failure = 0;
        uint32_t stage = FREAK_COMMAND_LAUNCH_GUARDIAN_READY;
        /* Keep the primary alive and pre-exec until the parent has established
           its process group and a guardian that pins that group's identity.
           Closing the owner before readiness yields EOF, never permission to
           execute application code without a guardian. */
        unsigned char ready = 0;
        ssize_t received;
        do { received = read(startup[0], &ready, 1); } while (received < 0 && errno == EINTR);
        if (received != 1 || ready != 1) failure = received < 0 ? errno : EIO;
        close(startup[0]);
        if (!failure) {
            stage = FREAK_COMMAND_LAUNCH_SETPGID;
            if (setpgid(0, 0) != 0) failure = errno;
        }
        if (!failure) {
            stage = FREAK_COMMAND_LAUNCH_FAMILY_FD;
            if (fcntl(command->family_fd, F_SETFD, 0) < 0) failure = errno;
        }
        if (!failure && command->cwd) {
            stage = FREAK_COMMAND_LAUNCH_CHDIR;
            if (chdir(command->cwd) != 0) failure = errno;
        }
        if (!failure && command->terminal_owner) {
            stage = FREAK_COMMAND_LAUNCH_TERMINAL;
            if (!freak_command_terminal_set(getpid())) failure = errno;
        }
        if (command->pty) {
            close(terminal[0]); close(input[1]);
            if (!failure) {
                stage = FREAK_COMMAND_LAUNCH_PTY;
                pid_t owner = getpid();
                pid_t program = fork();
                if (program < 0) failure = errno;
                else if (program > 0) freak_command_pty_owner(program, descriptors, descriptor_count);
                else failure = freak_command_pty_attach(terminal[1], owner);
            }
        } else if (!command->inherited) {
            close(output[0]); close(errors[0]);
            if (!failure) {
                stage = FREAK_COMMAND_LAUNCH_STDOUT;
                if (dup2(output[1], STDOUT_FILENO) < 0) failure = errno;
            }
            if (!failure) {
                stage = FREAK_COMMAND_LAUNCH_STDERR;
                if (dup2(errors[1], STDERR_FILENO) < 0) failure = errno;
            }
            close(output[1]); close(errors[1]);
            if (input[0] >= 0) {
                close(input[1]);
                if (!failure) {
                    stage = FREAK_COMMAND_LAUNCH_STDIN;
                    if (dup2(input[0], STDIN_FILENO) < 0) failure = errno;
                }
                close(input[0]);
            }
        }
        if (!failure) {
            /* execve never falls back to /bin/sh on ENOEXEC. All strings and
               PATH candidates are allocated in the parent before fork. */
            int denied = 0;
            stage = FREAK_COMMAND_LAUNCH_EXECVE;
            for (size_t target = 0; executables[target]; target++) {
                execve(executables[target], command->argv, environment);
                failure = errno;
                if (failure == EACCES) { denied = EACCES; continue; }
                if (failure != ENOENT && failure != ENOTDIR) break;
            }
            if ((failure == ENOENT || failure == ENOTDIR) && denied) failure = denied;
        }
        freak_command_launch_failure record = {failure, stage};
        ssize_t sent;
        do { sent = write(execution[1], &record, sizeof(record)); } while (sent < 0 && errno == EINTR);
        _exit(127);
    }
    command->pid = pid;
    command->child_live = true;
    freak_commands_children++;
    if (setpgid(pid, pid) < 0) {
        int failure = errno;
        /* No group exists yet. Closing readiness makes the pre-exec child
           abort via EOF while our execution reader still admits its small
           failure record. An external reaper may already have consumed it;
           never signal an unguarded numeric PID that could have been reused. */
        freak_command_close_pipe(&startup[0]);
        freak_command_close_pipe(&startup[1]);
        while (waitpid(pid, NULL, 0) < 0 && errno == EINTR) {}
        command->child_live = false; freak_commands_children--; errno = failure;
        goto failed;
    }
    freak_command_family_member *member = freak_command_family_find(command->family, command->family_token);
    member->group = pid;
    pid_t guardian_pid = fork();
    if (guardian_pid == 0) freak_command_guardian(command, guardian[0], descriptors, descriptor_count);
    if (guardian_pid < 0 || setpgid(guardian_pid, pid) < 0) {
        int failure = errno;
        /* The blocked primary still pins the group while cancellation runs.
           EOF must not let it exit and be externally reaped before signalling.
           A not-yet-joined guardian receives owner EOF and exits or cancels its
           own group; never signal its unguarded numeric PID after join fails. */
        freak_command_family_stop_locked(command);
        freak_command_close_pipe(&startup[0]);
        freak_command_close_pipe(&startup[1]);
        freak_command_close_pipe(&guardian[0]);
        freak_command_close_pipe(&guardian[1]);
        freak_command_family_unlock(command); family_locked = false;
        while (waitpid(pid, NULL, 0) < 0 && errno == EINTR) {}
        if (guardian_pid > 0) while (waitpid(guardian_pid, NULL, 0) < 0 && errno == EINTR) {}
        command->child_live = false; freak_commands_children--; errno = failure;
        goto failed;
    }
    command->guardian_pid = guardian_pid; command->guardian_live = true; freak_commands_children++;
    /* Retain our read endpoint through this bounded one-byte write. Even if
       the primary was killed or rejected readiness, the pipe still has a
       reader, so releasing it cannot deliver SIGPIPE to the owning process. */
    unsigned char ready = 1;
    ssize_t sent;
    do { sent = write(startup[1], &ready, 1); } while (sent < 0 && errno == EINTR);
    if (sent != 1) {
        int failure = sent < 0 ? errno : EIO;
        freak_command_family_stop_locked(command);
        freak_command_close_pipe(&startup[0]);
        freak_command_close_pipe(&startup[1]);
        freak_command_family_unlock(command); family_locked = false;
        while (waitpid(pid, NULL, 0) < 0 && errno == EINTR) {}
        while (waitpid(guardian_pid, NULL, 0) < 0 && errno == EINTR) {}
        command->child_live = false; command->guardian_live = false;
        freak_commands_children -= 2; errno = failure;
        goto failed;
    }
    freak_command_close_pipe(&startup[0]);
    freak_command_close_pipe(&startup[1]);
    command->guardian_write = guardian[1]; guardian[1] = -1;
    freak_command_close_pipe(&guardian[0]);
    free(descriptors); descriptors = NULL;
    freak_command_family_unlock(command); family_locked = false;
    freak_command_close_pipe(&execution[1]);
    freak_command_close_pipe(&output[1]);
    freak_command_close_pipe(&errors[1]);
    command->stdout_read = output[0]; output[0] = -1;
    command->stderr_read = errors[0]; errors[0] = -1;
    if (command->pty) {
        freak_command_close_pipe(&terminal[1]);
        command->stdout_read = terminal[0]; terminal[0] = -1;
    }
    freak_command_close_pipe(&input[0]);
    command->stdin_write = input[1]; input[1] = -1;
    /* CLOEXEC makes EOF unambiguous: a successfully launched child may still
       exit 127. A failed child writes one fixed record, smaller than PIPE_BUF.
       The extra byte rejects an oversized read without accepting its prefix. */
    unsigned char message[sizeof(freak_command_launch_failure) + 1];
    ssize_t received;
    while (true) {
        struct pollfd handshake = {execution[0], POLLIN | POLLHUP, 0};
        int ready = poll(&handshake, 1, 10);
        if (ready > 0) {
            do { received = read(execution[0], message, sizeof(message)); } while (received < 0 && errno == EINTR);
            break;
        }
        if (ready < 0 && errno != EINTR) { received = -1; break; }
        if (command->deadline_ms && freak_command_now_ms() >= command->deadline_ms) {
            command->status = FREAK_COMMAND_TIMED_OUT;
            freak_command_set_error(command, "executable launch timed out");
            freak_command_native_stop(command);
            received = 0;
            break;
        }
    }
    freak_command_close_pipe(&execution[0]);
    freak_command_free_environment(environment);
    freak_command_free_environment(executables);
    if (command->status == FREAK_COMMAND_TIMED_OUT) {
        freak_command_wait_record(command);
        return false;
    }
    if (received != 0) {
        command->status = FREAK_COMMAND_SPAWN_FAILED;
        freak_command_launch_failure record = {0};
        if (received == sizeof(record)) memcpy(&record, message, sizeof(record));
        const char *stage = freak_command_launch_stage_name(record.stage);
        if (received == sizeof(record) && record.error > 0 && stage) {
            snprintf(command->error, sizeof(command->error),
                    "could not launch executable: %s (stage=%s, errno=%d)",
                    strerror(record.error), stage, (int)record.error);
        } else freak_command_set_error(command, "could not launch executable: exec status pipe failed");
        freak_command_native_stop(command);
        freak_command_wait_record(command);
        return false;
    }
    return true;
failed:
    free(descriptors);
    if (family_locked) { freak_command_family_forget_locked(command); freak_command_family_unlock(command); }
    if (command->status == FREAK_COMMAND_CANCELLED) {
        freak_command_free_environment(environment); freak_command_free_environment(executables);
        for (int index = 0; index < 2; index++) {
            freak_command_close_pipe(&output[index]); freak_command_close_pipe(&errors[index]); freak_command_close_pipe(&execution[index]); freak_command_close_pipe(&guardian[index]);
            freak_command_close_pipe(&startup[index]); freak_command_close_pipe(&input[index]);
            freak_command_close_pipe(&terminal[index]);
        }
        freak_command_family_close(command); freak_command_terminal_restore(command); return false;
    }
    command->status = FREAK_COMMAND_SPAWN_FAILED;
    snprintf(command->error, sizeof(command->error), "could not create child process: %s", strerror(errno));
    freak_command_free_environment(environment);
    freak_command_free_environment(executables);
    for (int index = 0; index < 2; index++) {
        freak_command_close_pipe(&output[index]);
        freak_command_close_pipe(&errors[index]);
        freak_command_close_pipe(&execution[index]); freak_command_close_pipe(&guardian[index]);
        freak_command_close_pipe(&startup[index]); freak_command_close_pipe(&input[index]);
        freak_command_close_pipe(&terminal[index]);
    }
    freak_command_family_close(command);
    freak_command_terminal_restore(command);
    return false;
}

#else
static wchar_t *freak_command_wide(const char *text) {
    size_t length = strlen(text);
    if (length > INT_MAX) freak_command_fail("Windows OS argument is too large");
    int count = MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, text, (int)length, NULL, 0);
    if (length && count <= 0) freak_command_fail("cannot convert Windows OS argument");
    wchar_t *result = freak_command_allocate((size_t)count + 1, sizeof(wchar_t));
    if (count && MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, text, (int)length,
            result, count) != count) freak_command_fail("cannot convert Windows OS argument");
    return result;
}

static wchar_t *freak_command_windows_line(freak_command_record *command) {
    size_t capacity = 1;
    wchar_t **arguments = freak_command_allocate(command->argc, sizeof(wchar_t *));
    for (size_t index = 0; index < command->argc; index++) {
        arguments[index] = freak_command_wide(command->argv[index]);
        size_t length = wcslen(arguments[index]);
        if (length > (SIZE_MAX - capacity - 4) / 2) freak_command_fail("command line size overflow");
        capacity += length * 2 + 4;
    }
    wchar_t *line = freak_command_allocate(capacity, sizeof(wchar_t));
    size_t used = 0;
    for (size_t index = 0; index < command->argc; index++) {
        if (index) line[used++] = L' ';
        line[used++] = L'"';
        const wchar_t *cursor = arguments[index];
        while (*cursor) {
            size_t slashes = 0;
            while (*cursor == L'\\') { slashes++; cursor++; }
            size_t escaped = (*cursor == L'"' || !*cursor) ? slashes * 2 : slashes;
            for (size_t slash = 0; slash < escaped; slash++) line[used++] = L'\\';
            if (*cursor == L'"') line[used++] = L'\\';
            if (*cursor) line[used++] = *cursor++;
        }
        line[used++] = L'"';
        free(arguments[index]);
    }
    free(arguments);
    if (used >= 32767) { free(line); return NULL; }
    return line;
}

static int freak_command_environment_compare(const void *left, const void *right) {
    const wchar_t *a = *(const wchar_t * const *)left, *b = *(const wchar_t * const *)right;
    int order = CompareStringOrdinal(a, -1, b, -1, TRUE);
    return order == CSTR_LESS_THAN ? -1 : order == CSTR_GREATER_THAN ? 1 : 0;
}

static wchar_t *freak_command_windows_environment(freak_command_record *command) {
    freak_process_environment_acquire();
    wchar_t *snapshot = GetEnvironmentStringsW();
    if (!snapshot) { freak_process_environment_release(); return NULL; }
    size_t inherited_count = 0;
    for (wchar_t *entry = snapshot; *entry; entry += wcslen(entry) + 1) inherited_count++;
    wchar_t **entries = freak_command_allocate(inherited_count + command->env_count + 1, sizeof(wchar_t *));
    wchar_t **names = freak_command_allocate(command->env_count, sizeof(wchar_t *));
    for (size_t index = 0; index < command->env_count; index++) names[index] = freak_command_wide(command->env_names[index]);
    size_t count = 0, total = 1;
    for (wchar_t *entry = snapshot; *entry; entry += wcslen(entry) + 1) {
        bool overridden = false;
        for (size_t index = 0; index < command->env_count; index++) {
            size_t size = wcslen(names[index]);
            if (_wcsnicmp(entry, names[index], size) == 0 && entry[size] == L'=') { overridden = true; break; }
        }
        if (!overridden) {
            size_t size = wcslen(entry) + 1;
            entries[count] = freak_command_allocate(size, sizeof(wchar_t));
            memcpy(entries[count++], entry, size * sizeof(wchar_t));
            total += size;
        }
    }
    FreeEnvironmentStringsW(snapshot);
    freak_process_environment_release();
    for (size_t index = 0; index < command->env_count; index++) {
        if (!command->env_values[index]) { free(names[index]); continue; }
        wchar_t *value = freak_command_wide(command->env_values[index]);
        size_t n = wcslen(names[index]), v = wcslen(value);
        entries[count] = freak_command_allocate(n + v + 2, sizeof(wchar_t));
        memcpy(entries[count], names[index], n * sizeof(wchar_t));
        entries[count][n] = L'=';
        memcpy(entries[count] + n + 1, value, (v + 1) * sizeof(wchar_t));
        total += n + v + 2;
        count++;
        free(names[index]); free(value);
    }
    free(names);
    qsort(entries, count, sizeof(wchar_t *), freak_command_environment_compare);
    wchar_t *block = freak_command_allocate(total + 1, sizeof(wchar_t));
    size_t used = 0;
    for (size_t index = 0; index < count; index++) {
        size_t size = wcslen(entries[index]) + 1;
        memcpy(block + used, entries[index], size * sizeof(wchar_t));
        used += size;
        free(entries[index]);
    }
    free(entries);
    return block;
}

static void freak_command_close_handle(HANDLE *handle) {
    if (*handle && *handle != INVALID_HANDLE_VALUE) CloseHandle(*handle);
    *handle = NULL;
}

/* ConPTY (Windows 10 1809+) is looked up at run time so the runtime still
   loads on older systems; there command_pty fails the spawn with a reason. */
#ifndef PROC_THREAD_ATTRIBUTE_PSEUDOCONSOLE
#define PROC_THREAD_ATTRIBUTE_PSEUDOCONSOLE 0x00020016
#endif
typedef HRESULT (WINAPI *freak_command_create_console_fn)(COORD, HANDLE, HANDLE, DWORD, void **);
typedef HRESULT (WINAPI *freak_command_resize_console_fn)(void *, COORD);
typedef void (WINAPI *freak_command_close_console_fn)(void *);
/* (returned as a generic function pointer, which callers cast to the
   function's real type) */
typedef void (*freak_command_console_any_fn)(void);
static freak_command_console_any_fn freak_command_console_function(const char *name) {
    HMODULE kernel = GetModuleHandleW(L"kernel32.dll");
    return kernel ? (freak_command_console_any_fn)(void (*)(void))GetProcAddress(kernel, name) : NULL;
}
static DWORD WINAPI freak_command_console_closer(LPVOID console) {
    freak_command_close_console_fn close_console =
            (freak_command_close_console_fn)freak_command_console_function("ClosePseudoConsole");
    if (close_console) close_console(console);
    return 0;
}
/* Closing a pseudo console can wait until its last output is read, so the
   runtime closes it on a thread of its own while polls keep draining; once
   our reading end is gone (release) it returns at once and closes inline. */
static void freak_command_console_close(freak_command_record *command, bool reader_open) {
    if (!command->pseudo_console) return;
    void *console = command->pseudo_console;
    command->pseudo_console = NULL;
    if (reader_open) {
        HANDLE thread = CreateThread(NULL, 0, freak_command_console_closer, console, 0, NULL);
        if (thread) { CloseHandle(thread); return; }
    }
    (void)freak_command_console_closer(console);
}

static void freak_command_stdin_drop(freak_command_record *command) {
    freak_command_close_handle(&command->stdin_write);
    command->stdin_sent = command->stdin_length = 0;
}

/* The write end is in PIPE_NOWAIT mode: WriteFile takes what fits and
   reports 0 bytes when the pipe is full. */
static void freak_command_stdin_flush(freak_command_record *command) {
    if (!command->stdin_write) return;
    while (command->stdin_sent < command->stdin_length) {
        size_t left = command->stdin_length - command->stdin_sent;
        DWORD wanted = left > 65536 ? 65536 : (DWORD)left, count = 0;
        if (!WriteFile(command->stdin_write, command->stdin_queue + command->stdin_sent, wanted, &count, NULL)) {
            /* ERROR_NO_DATA / ERROR_BROKEN_PIPE: the child closed its stdin. */
            command->stdin_broken = true;
            freak_command_stdin_drop(command);
            return;
        }
        if (!count) break;
        command->stdin_sent += count;
    }
    if (command->stdin_close_asked && command->stdin_sent == command->stdin_length)
        freak_command_close_handle(&command->stdin_write);
}

static void freak_command_stdin_service(freak_command_record *command) {
    if (!command->stdin_write) return;
    freak_command_stdin_flush(command);
    if (!command->child_live) freak_command_stdin_drop(command);
}

static void freak_command_native_stop(freak_command_record *command) {
    if (command->child_live && command->job) (void)TerminateJobObject(command->job, 1);
}

static void freak_command_drain(freak_command_record *command, HANDLE *pipe,
        freak_command_capture *capture) {
    unsigned char bytes[4096];
    for (int turn = 0; *pipe && turn < 16; turn++) {
        DWORD available = 0, count = 0;
        if (!PeekNamedPipe(*pipe, NULL, 0, NULL, &available, NULL)) {
            DWORD error = GetLastError();
            freak_command_close_handle(pipe);
            if (error != ERROR_BROKEN_PIPE && command->status == FREAK_COMMAND_RUNNING) {
                command->status = FREAK_COMMAND_IO_ERROR;
                freak_command_set_error(command, "could not inspect child output pipe");
                freak_command_native_stop(command);
            }
            break;
        }
        if (!available) break;
        DWORD wanted = available < sizeof(bytes) ? available : (DWORD)sizeof(bytes);
        if (!ReadFile(*pipe, bytes, wanted, &count, NULL)) {
            DWORD error = GetLastError();
            freak_command_close_handle(pipe);
            if (error != ERROR_BROKEN_PIPE && command->status == FREAK_COMMAND_RUNNING) {
                command->status = FREAK_COMMAND_IO_ERROR;
                freak_command_set_error(command, "could not read child output");
                freak_command_native_stop(command);
            }
            break;
        }
        if (count) freak_command_capture_append(command, capture, bytes, count);
    }
}

static void freak_command_service_record(freak_command_record *command,bool blocking) {
    freak_command_stdin_service(command);
    while (command->child_live || command->stdout_read || command->stderr_read) {
        freak_command_stdin_service(command);
        freak_command_drain(command, &command->stdout_read, &command->output);
        freak_command_drain(command, &command->stderr_read, &command->errors);
        if (command->child_live) {
            DWORD state = WaitForSingleObject(command->process, 0);
            if (state == WAIT_OBJECT_0) {
                DWORD code = 0;
                if (!GetExitCodeProcess(command->process, &code)) {
                    command->status = FREAK_COMMAND_IO_ERROR;
                    freak_command_set_error(command, "could not read child exit status");
                } else if (command->status == FREAK_COMMAND_RUNNING) {
                    command->status = FREAK_COMMAND_EXITED;
                    command->exit_code = (int64_t)code;
                }
                (void)TerminateJobObject(command->job, 1);
                command->child_live = false;
                freak_commands_children--;
                freak_command_close_handle(&command->process);
                freak_command_close_handle(&command->job);
                /* its output pipe only ends once the console is closed */
                freak_command_console_close(command, command->stdout_read != NULL);
            } else if (state == WAIT_FAILED) {
                command->status = FREAK_COMMAND_IO_ERROR;
                freak_command_set_error(command, "could not wait for child process");
                freak_command_native_stop(command);
            }
        }
        if (!command->child_live && !command->stdout_read && !command->stderr_read) break;
        if (!command->child_live) {
            size_t out_before = command->output.length, err_before = command->errors.length;
            freak_command_drain(command,&command->stdout_read,&command->output);
            freak_command_drain(command,&command->stderr_read,&command->errors);
            if (out_before == command->output.length) freak_command_close_handle(&command->stdout_read);
            if (err_before == command->errors.length) freak_command_close_handle(&command->stderr_read);
            if (!blocking) return;
            continue;
        }
        if (command->status == FREAK_COMMAND_RUNNING && command->deadline_ms &&
                freak_command_now_ms() >= command->deadline_ms) {
            command->status = FREAK_COMMAND_TIMED_OUT;
            freak_command_set_error(command, "child process timed out");
            freak_command_native_stop(command);
        }
        if (!blocking) return;
        Sleep(10);
    }
}
static void freak_command_wait_record(freak_command_record *command) {
    freak_command_service_record(command,true);
}

static HANDLE freak_command_inherited_handle(DWORD standard) {
    HANDLE source = GetStdHandle(standard), result = NULL;
    if (source && source != INVALID_HANDLE_VALUE && DuplicateHandle(GetCurrentProcess(), source,
            GetCurrentProcess(), &result, 0, TRUE, DUPLICATE_SAME_ACCESS)) return result;
    SECURITY_ATTRIBUTES attributes = {sizeof(attributes), NULL, TRUE};
    return CreateFileW(L"NUL", standard == STD_INPUT_HANDLE ? GENERIC_READ : GENERIC_WRITE,
            FILE_SHARE_READ | FILE_SHARE_WRITE, &attributes, OPEN_EXISTING, 0, NULL);
}

static bool freak_command_windows_spawn(freak_command_record *command) {
    SECURITY_ATTRIBUTES security = {sizeof(security), NULL, TRUE};
    STARTUPINFOEXW startup;
    PROCESS_INFORMATION child;
    memset(&startup, 0, sizeof(startup)); memset(&child, 0, sizeof(child));
    startup.StartupInfo.cb = sizeof(startup);
    startup.StartupInfo.dwFlags = STARTF_USESTDHANDLES;
    HANDLE output_write = NULL, error_write = NULL, input = NULL;
    HANDLE console_input = NULL, console_output = NULL;
    SIZE_T attributes_size = 0;
    bool attributes_initialized = false;
    wchar_t *executable = freak_command_wide(command->argv[0]);
    wchar_t *line = freak_command_windows_line(command);
    wchar_t *cwd = command->cwd ? freak_command_wide(command->cwd) : NULL;
    wchar_t *environment = freak_command_windows_environment(command);
    DWORD failure = ERROR_NOT_ENOUGH_MEMORY;
    if (!line || !environment) goto failed;
    if (command->pty) {
        /* The child gets a pseudo console; conhost reads console_input and
           writes the screen to console_output. Our ends aren't inherited. */
        freak_command_create_console_fn create_console =
                (freak_command_create_console_fn)freak_command_console_function("CreatePseudoConsole");
        DWORD mode = PIPE_READMODE_BYTE | PIPE_NOWAIT;
        if (!create_console) { failure = ERROR_CALL_NOT_IMPLEMENTED; goto failed; }
        if (!CreatePipe(&console_input, &command->stdin_write, NULL, 0) ||
                !SetNamedPipeHandleState(command->stdin_write, &mode, NULL, NULL) ||
                !CreatePipe(&command->stdout_read, &console_output, NULL, 0)) goto native_failed;
        COORD size = {(SHORT)command->pty_columns, (SHORT)command->pty_rows};
        HRESULT made = create_console(size, console_input, console_output, 0, &command->pseudo_console);
        if (FAILED(made)) { command->pseudo_console = NULL; failure = (DWORD)made; goto failed; }
        /* Without STARTF_USESTDHANDLES a child could pick up our own
           redirected standard handles instead of the console's. */
        startup.StartupInfo.hStdInput = startup.StartupInfo.hStdOutput =
                startup.StartupInfo.hStdError = INVALID_HANDLE_VALUE;
        InitializeProcThreadAttributeList(NULL, 1, 0, &attributes_size);
        startup.lpAttributeList = freak_command_allocate(attributes_size, 1);
        if (!InitializeProcThreadAttributeList(startup.lpAttributeList, 1, 0, &attributes_size)) goto native_failed;
        attributes_initialized = true;
        if (!UpdateProcThreadAttribute(startup.lpAttributeList, 0, PROC_THREAD_ATTRIBUTE_PSEUDOCONSOLE,
                command->pseudo_console, sizeof(command->pseudo_console), NULL, NULL)) goto native_failed;
    } else if (command->stdin_wanted) {
        DWORD mode = PIPE_READMODE_BYTE | PIPE_NOWAIT;
        if (!CreatePipe(&input, &command->stdin_write, &security, 65536) ||
                !SetHandleInformation(command->stdin_write, HANDLE_FLAG_INHERIT, 0) ||
                !SetNamedPipeHandleState(command->stdin_write, &mode, NULL, NULL)) goto native_failed;
    } else {
        input = freak_command_inherited_handle(STD_INPUT_HANDLE);
        if (!input || input == INVALID_HANDLE_VALUE) goto native_failed;
    }
    if (command->pty) {
        /* set up above */
    } else if (command->inherited) {
        output_write = freak_command_inherited_handle(STD_OUTPUT_HANDLE);
        error_write = freak_command_inherited_handle(STD_ERROR_HANDLE);
        if (!output_write || output_write == INVALID_HANDLE_VALUE ||
                !error_write || error_write == INVALID_HANDLE_VALUE) goto native_failed;
    } else {
        if (!CreatePipe(&command->stdout_read, &output_write, &security, 0) ||
                !CreatePipe(&command->stderr_read, &error_write, &security, 0) ||
                !SetHandleInformation(command->stdout_read, HANDLE_FLAG_INHERIT, 0) ||
                !SetHandleInformation(command->stderr_read, HANDLE_FLAG_INHERIT, 0)) goto native_failed;
    }
    HANDLE inherited[3] = {input, output_write, error_write};
    if (!command->pty) {
        startup.StartupInfo.hStdInput = input;
        startup.StartupInfo.hStdOutput = output_write;
        startup.StartupInfo.hStdError = error_write;
        InitializeProcThreadAttributeList(NULL, 1, 0, &attributes_size);
        startup.lpAttributeList = freak_command_allocate(attributes_size, 1);
        if (!InitializeProcThreadAttributeList(startup.lpAttributeList, 1, 0, &attributes_size)) goto native_failed;
        attributes_initialized = true;
        if (!UpdateProcThreadAttribute(startup.lpAttributeList, 0, PROC_THREAD_ATTRIBUTE_HANDLE_LIST,
                inherited, sizeof(inherited), NULL, NULL)) goto native_failed;
    }
    command->job = CreateJobObjectW(NULL, NULL);
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION job;
    memset(&job, 0, sizeof(job));
    job.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
    if (!command->job || !SetInformationJobObject(command->job, JobObjectExtendedLimitInformation,
            &job, sizeof(job))) goto native_failed;
    /* A GUI program (no console of its own) starting a console program would
       flash a new console window up for every child; keep it hidden. */
    /* (a pseudo console child must not get CREATE_NO_WINDOW: that gives it
       a hidden console of its own instead) */
    DWORD console_flag = GetConsoleWindow() || command->pty ? 0 : CREATE_NO_WINDOW;
    if (!CreateProcessW(executable, line, NULL, NULL, command->pty ? FALSE : TRUE,
            CREATE_SUSPENDED | CREATE_UNICODE_ENVIRONMENT | EXTENDED_STARTUPINFO_PRESENT | console_flag,
            environment, cwd, &startup.StartupInfo, &child)) goto native_failed;
    if (!AssignProcessToJobObject(command->job, child.hProcess) || ResumeThread(child.hThread) == (DWORD)-1) {
        failure = GetLastError();
        TerminateProcess(child.hProcess, 1);
        WaitForSingleObject(child.hProcess, INFINITE);
        CloseHandle(child.hThread); CloseHandle(child.hProcess);
        goto failed;
    }
    CloseHandle(child.hThread);
    command->process = child.hProcess;
    command->child_live = true;
    freak_commands_children++;
    DeleteProcThreadAttributeList(startup.lpAttributeList);
    free(startup.lpAttributeList);
    freak_command_close_handle(&input);
    freak_command_close_handle(&output_write);
    freak_command_close_handle(&error_write);
    /* conhost holds its own copies; ours would keep the pipes from ending */
    freak_command_close_handle(&console_input);
    freak_command_close_handle(&console_output);
    free(executable); free(line); free(cwd); free(environment);
    return true;
native_failed:
    failure = GetLastError();
failed:
    if (startup.lpAttributeList) {
        if (attributes_initialized) DeleteProcThreadAttributeList(startup.lpAttributeList);
        free(startup.lpAttributeList);
    }
    freak_command_close_handle(&input);
    freak_command_close_handle(&output_write);
    freak_command_close_handle(&error_write);
    freak_command_close_handle(&command->stdout_read);
    freak_command_close_handle(&command->stderr_read);
    freak_command_close_handle(&command->stdin_write);
    freak_command_close_handle(&command->job);
    freak_command_close_handle(&console_input);
    freak_command_close_handle(&console_output);
    freak_command_console_close(command, false);
    free(executable); free(line); free(cwd); free(environment);
    command->status = FREAK_COMMAND_SPAWN_FAILED;
    if (command->pty && failure == ERROR_CALL_NOT_IMPLEMENTED)
        freak_command_set_error(command, "terminals (ConPTY) need Windows 10 version 1809 or later");
    else snprintf(command->error, sizeof(command->error), "could not launch executable (Windows error %lu)",
            (unsigned long)failure);
    return false;
}
#endif

static int64_t freak_command_spawn_mode(int64_t ticket, int64_t timeout_ms,
        int64_t stdout_limit, int64_t stderr_limit, bool inherited) {
    freak_command_record *command = freak_command_require(ticket);
    freak_command_configurable(command);
    if (timeout_ms < 0 || stdout_limit < 0 || stderr_limit < 0 ||
            (uint64_t)stdout_limit > SIZE_MAX || (uint64_t)stderr_limit > SIZE_MAX)
        freak_command_fail("negative or oversized process limit");
    command->output.limit = (size_t)stdout_limit;
    command->errors.limit = (size_t)stderr_limit;
    if (inherited && command->pty)
        freak_command_fail("command_pty needs command_spawn, not the inherit form");
    if (inherited && command->stdin_wanted)
        freak_command_fail("command_stdin_pipe needs command_spawn, not the inherit form");
    command->inherited = inherited;
    command->deadline_ms = timeout_ms ? freak_command_now_ms() + (uint64_t)timeout_ms : 0;
    command->status = FREAK_COMMAND_RUNNING;
#ifdef _WIN32
    (void)freak_command_windows_spawn(command);
#else
    (void)freak_command_posix_spawn(command);
#endif
    freak_command_stdin_flush(command);
    return command->status;
}

int64_t freak_process_command_spawn(int64_t ticket, int64_t timeout_ms,
        int64_t stdout_limit, int64_t stderr_limit) {
    return freak_command_spawn_mode(ticket, timeout_ms, stdout_limit, stderr_limit, false);
}
int64_t freak_process_command_spawn_inherit(int64_t ticket, int64_t timeout_ms) {
    return freak_command_spawn_mode(ticket, timeout_ms, 0, 0, true);
}

/* Most bytes command_write keeps waiting for a child that isn't reading. */
#define FREAK_COMMAND_STDIN_LIMIT ((size_t)64 << 20)

/* Largest terminal side command_pty and command_resize take (Windows keeps
   console sizes in 16-bit signed coordinates). */
#define FREAK_COMMAND_PTY_MAX_SIDE 32767

/* Before spawn: run the child on a pseudo-terminal (POSIX pty or Windows
   ConPTY) of columns x rows. Its stdout and stderr both come through
   command_stdout(_bytes); command_write types into it (stdin is the
   terminal, so command_stdin_pipe is implied). */
void freak_process_command_pty(int64_t ticket, int64_t columns, int64_t rows) {
    freak_command_record *command = freak_command_require(ticket);
    freak_command_configurable(command);
    if (columns < 1 || rows < 1 || columns > FREAK_COMMAND_PTY_MAX_SIDE || rows > FREAK_COMMAND_PTY_MAX_SIDE)
        freak_command_fail("terminal size must be 1 to 32767 columns and rows");
    command->pty = true;
    command->pty_columns = (int)columns; command->pty_rows = (int)rows;
    command->stdin_wanted = true;
}

/* Tells a terminal child its window is now columns x rows (it gets SIGWINCH
   on POSIX). 0 done, -1 the command has no terminal, -2 it has ended. Before
   spawn it just changes the starting size. */
int64_t freak_process_command_resize(int64_t ticket, int64_t columns, int64_t rows) {
    freak_command_record *command = freak_command_require(ticket);
    if (columns < 1 || rows < 1 || columns > FREAK_COMMAND_PTY_MAX_SIDE || rows > FREAK_COMMAND_PTY_MAX_SIDE)
        freak_command_fail("terminal size must be 1 to 32767 columns and rows");
    if (!command->pty) return -1;
    command->pty_columns = (int)columns; command->pty_rows = (int)rows;
    if (command->status == FREAK_COMMAND_READY) return 0;
#ifdef _WIN32
    freak_command_resize_console_fn resize_console =
            (freak_command_resize_console_fn)freak_command_console_function("ResizePseudoConsole");
    if (!command->pseudo_console || !resize_console) return -2;
    COORD size = {(SHORT)columns, (SHORT)rows};
    return SUCCEEDED(resize_console(command->pseudo_console, size)) ? 0 : -2;
#else
    if (command->stdout_read < 0) return -2;
    struct winsize size;
    memset(&size, 0, sizeof(size));
    size.ws_col = (unsigned short)columns; size.ws_row = (unsigned short)rows;
    return ioctl(command->stdout_read, TIOCSWINSZ, &size) == 0 ? 0 : -2;
#endif
}

/* Before spawn: give the child a pipe for stdin instead of ours. */
void freak_process_command_stdin_pipe(int64_t ticket) {
    freak_command_record *command = freak_command_require(ticket);
    freak_command_configurable(command);
    command->stdin_wanted = true;
}

/* Queues text for the child's stdin and sends what the pipe takes now; the
   rest goes out as the command is polled. Works before spawn too.
   0 queued, -1 no stdin pipe was asked for, -2 stdin is closed (asked to
   close, or the child closed it or exited), -3 more than 64 MiB waiting. */
int64_t freak_process_command_write(int64_t ticket, freak_word text) {
    freak_command_record *command = freak_command_require(ticket);
    if (!command->stdin_wanted) return -1;
    if (command->stdin_close_asked || command->stdin_broken) return -2;
    if (command->status != FREAK_COMMAND_READY &&
#ifdef _WIN32
            !command->stdin_write
#else
            command->stdin_write < 0
#endif
            ) return -2;
    size_t length = (size_t)text.length;
    if (!length) return 0;
    if (command->stdin_sent && command->stdin_sent == command->stdin_length)
        command->stdin_sent = command->stdin_length = 0;
    size_t waiting = command->stdin_length - command->stdin_sent;
    if (length > FREAK_COMMAND_STDIN_LIMIT - waiting) return -3;
    if (command->stdin_sent) {
        /* move the unsent tail to the front before growing */
        memmove(command->stdin_queue, command->stdin_queue + command->stdin_sent, waiting);
        command->stdin_sent = 0;
        command->stdin_length = waiting;
    }
    if (command->stdin_length + length > command->stdin_capacity) {
        size_t capacity = command->stdin_capacity ? command->stdin_capacity : 4096;
        while (capacity < command->stdin_length + length) capacity *= 2;
        unsigned char *grown = realloc(command->stdin_queue, capacity);
        if (!grown) freak_command_fail("out of memory queueing child stdin");
        command->stdin_queue = grown;
        command->stdin_capacity = capacity;
    }
    memcpy(command->stdin_queue + command->stdin_length, text.data, length);
    command->stdin_length += length;
    freak_command_stdin_flush(command);
    /* this very write may be the one that finds the child closed stdin */
    return command->stdin_broken ? -2 : 0;
}

/* Bytes written with command_write that the child hasn't been sent yet. */
int64_t freak_process_command_stdin_pending(int64_t ticket) {
    freak_command_record *command = freak_command_require(ticket);
    return (int64_t)(command->stdin_length - command->stdin_sent);
}

/* Closes the child's stdin (it reads end-of-file) once queued bytes are
   sent. */
void freak_process_command_close_stdin(int64_t ticket) {
    freak_command_record *command = freak_command_require(ticket);
    command->stdin_close_asked = true;
    freak_command_stdin_flush(command);
}
static bool freak_command_pending(freak_command_record *command) {
#ifdef _WIN32
    return command->child_live || command->stdout_read || command->stderr_read;
#else
    return command->child_live || command->guardian_live || command->stdout_read >= 0 || command->stderr_read >= 0;
#endif
}
int64_t freak_process_command_poll(int64_t ticket) {
    freak_command_record *command = freak_command_require(ticket);
    freak_command_service_record(command,false);
    /* A terminal result promises fully drained captures and reaped children. */
    return freak_command_pending(command) ? FREAK_COMMAND_RUNNING : command->status;
}
int64_t freak_process_command_wait(int64_t ticket) {
    freak_command_record *command = freak_command_require(ticket);
    freak_command_wait_record(command);
    return command->status;
}
int64_t freak_process_command_run(int64_t ticket, int64_t timeout_ms,
        int64_t stdout_limit, int64_t stderr_limit) {
    freak_process_command_spawn(ticket, timeout_ms, stdout_limit, stderr_limit);
    return freak_process_command_wait(ticket);
}
int64_t freak_process_command_run_inherit(int64_t ticket, int64_t timeout_ms) {
    freak_process_command_spawn_inherit(ticket, timeout_ms);
    return freak_process_command_wait(ticket);
}
void freak_process_command_terminate(int64_t ticket) {
    freak_command_record *command = freak_command_require(ticket);
    if (command->child_live) {
        command->status = FREAK_COMMAND_CANCELLED;
        freak_command_set_error(command, "child process cancelled");
        freak_command_native_stop(command);
    }
    /* Poll may have reaped a child while bounded capture work still remains.
       Finish that work even when there is no longer a live child to cancel. */
    freak_command_wait_record(command);
}
int64_t freak_process_command_status(int64_t ticket) {
    freak_command_record *command = freak_command_require(ticket);
    return freak_command_pending(command) ? FREAK_COMMAND_RUNNING : command->status;
}
int64_t freak_process_command_exit_code(int64_t ticket) { return freak_command_require(ticket)->exit_code; }
int64_t freak_process_command_signal(int64_t ticket) { return freak_command_require(ticket)->signal_number; }
freak_word freak_process_command_error(int64_t ticket) {
    return freak_word_copy_cstr(freak_command_require(ticket)->error);
}
static freak_word freak_command_text(freak_command_capture *capture) {
    if (!freak_byte_buffer_utf8_valid(capture->data, capture->length))
        freak_command_fail("captured output is not NUL-free UTF-8; use the bytes getter");
    char *copy = freak_command_allocate(capture->length + 1, 1);
    if (capture->length) memcpy(copy, capture->data, capture->length);
    return freak_word_own(copy, capture->length);
}
freak_word freak_process_command_stdout(int64_t ticket) { return freak_command_text(&freak_command_require(ticket)->output); }
freak_word freak_process_command_stderr(int64_t ticket) { return freak_command_text(&freak_command_require(ticket)->errors); }
static int64_t freak_command_bytes(freak_command_capture *capture) {
    int64_t buffer = freak_byte_buffer_with_capacity((int64_t)capture->length);
    freak_byte_buffer_record *record = freak_byte_buffer_require(buffer, "process output");
    if (capture->length) memcpy(record->data, capture->data, capture->length);
    record->length = capture->length;
    return buffer;
}
int64_t freak_process_command_stdout_bytes(int64_t ticket) { return freak_command_bytes(&freak_command_require(ticket)->output); }
int64_t freak_process_command_stderr_bytes(int64_t ticket) { return freak_command_bytes(&freak_command_require(ticket)->errors); }
/* The captured bytes so far, which then leave the capture: a long-running
   child (a terminal) never reaches its output limit as long as the caller
   keeps taking. */
static int64_t freak_command_take(freak_command_capture *capture) {
    int64_t buffer = freak_command_bytes(capture);
    capture->length = 0;
    return buffer;
}
int64_t freak_process_command_take_stdout_bytes(int64_t ticket) { return freak_command_take(&freak_command_require(ticket)->output); }
int64_t freak_process_command_take_stderr_bytes(int64_t ticket) { return freak_command_take(&freak_command_require(ticket)->errors); }
void freak_process_command_release(int64_t ticket) {
    freak_command_record *command = freak_command_require(ticket);
    freak_process_command_terminate(ticket);
#ifndef _WIN32
    freak_command_close_pipe(&command->guardian_write);
    freak_command_family_close(command);
#else
    freak_command_close_handle(&command->stdout_read);
    freak_command_console_close(command, false);
#endif
    for (size_t index = 0; index < command->argc; index++) free(command->argv[index]);
    for (size_t index = 0; index < command->env_count; index++) {
        free(command->env_names[index]); free(command->env_values[index]);
    }
    free(command->argv); free(command->cwd);
    free(command->env_names); free(command->env_values);
    free(command->output.data); free(command->errors.data);
    freak_command_stdin_drop(command);
    free(command->stdin_queue);
    command->stdin_queue = NULL;
    command->argv = NULL; command->cwd = NULL;
    command->env_names = command->env_values = NULL;
    command->output.data = command->errors.data = NULL;
    command->in_use = false;
    freak_commands_live--;
}
int64_t freak_process_command_live(void) { return (int64_t)freak_commands_live; }
int64_t freak_process_command_children(void) { return (int64_t)freak_commands_children; }
int64_t freak_process_command_retained_bytes(void) {
    uint64_t total = 0;
    for (size_t index = 0; index < freak_commands_count; index++) {
        freak_command_record *command = &freak_commands[index];
        if (!command->in_use) continue;
        total += command->output.capacity + command->errors.capacity + command->stdin_capacity;
        total += command->argv_capacity * sizeof(char *) + command->env_count * 2 * sizeof(char *);
        for (size_t arg = 0; arg < command->argc; arg++) total += strlen(command->argv[arg]) + 1;
        for (size_t env = 0; env < command->env_count; env++)
            total += strlen(command->env_names[env]) +
                     (command->env_values[env] ? strlen(command->env_values[env]) : 0) + 2;
        if (command->cwd) total += strlen(command->cwd) + 1;
    }
    if (total > INT64_MAX) freak_command_fail("retained byte count overflow");
    return (int64_t)total;
}
