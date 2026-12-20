/* A V4 program built without Clang (B3), as one tool:

       freak_lb_build <triple> <level> <module.ll> <program> [object...]
       freak_lb_build --print-link <triple> <level> <module.ll> <program> [object...]

   The module's LLVM text becomes <program>.module.o in process (the bridge,
   as freak_lb_text_driver does). That object and the given objects (freak's
   packaged runtime objects) are then linked into <program> by LLD in process
   (freak_lld_shim), with freak's own link command: the C version of
   tools/link_plan.py. tests/v4_link_plan.py checks that both write the same
   line (--print-link prints it and does nothing else).

   Linux glibc (x86-64 and arm64) only so far: a PIE against the system glibc
   (its start files from libc6-dev / glibc-devel), with compiler-rt's
   crtbegin/crtend and builtins taken from the compiler-rt/ directory next to
   this program, or from $FREAK_LB_COMPILER_RT. $FREAK_LB_SYSROOT (default
   "/") roots the system library search, for tests.

   This is the CI-only build of `freak build --v4` without Clang (decided
   2026-12-19); it is not shipped yet.

   Exit status 0 on success; 1 with a "freak-lb-build: <stage>: ..." line on
   stderr when a step fails; 2 on bad usage. */
#include "freak_llvm_bridge.h"
#include "freak_lld_shim.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

/* One Linux glibc target: ABI facts of the platform (the same values GCC's
   and Clang's drivers carry), matching link_plan.ELF_TARGETS. */
typedef struct {
    const char *machine;            /* the triple's first component */
    const char *emulation;          /* LLD's -m name */
    const char *dynamic_linker;     /* PT_INTERP, glibc's loader */
    const char *multiarch;          /* Debian/Ubuntu lib/<multiarch>/ */
} elf_target;

static const elf_target ELF_TARGETS[] = {
    {"x86_64", "elf_x86_64", "/lib64/ld-linux-x86-64.so.2", "x86_64-linux-gnu"},
    {"aarch64", "aarch64linux", "/lib/ld-linux-aarch64.so.1", "aarch64-linux-gnu"},
    {"arm64", "aarch64linux", "/lib/ld-linux-aarch64.so.1", "aarch64-linux-gnu"},
};

/* A link line never needs more than this many arguments plus the objects:
   20 fixed ones, six search directories, start/end files and libraries. */
#define FIXED_LINK_ARGS 40
#define MAX_DIRS 6
#define PATH_CAP 4096

static int fail(const char *stage, const char *message) {
    fprintf(stderr, "freak-lb-build: %s: %s\n", stage, message);
    return 1;
}

static int is_dir(const char *path) {
    struct stat info;
    return stat(path, &info) == 0 && S_ISDIR(info.st_mode);
}

static int is_file(const char *path) {
    struct stat info;
    return stat(path, &info) == 0 && S_ISREG(info.st_mode);
}

static char *join(const char *left, const char *right) {
    size_t a = strlen(left), b = strlen(right);
    int slash = a > 0 && left[a - 1] != '/';
    char *out = malloc(a + slash + b + 1);
    if (!out) return NULL;
    memcpy(out, left, a);
    if (slash) out[a] = '/';
    memcpy(out + a + slash, right, b + 1);
    return out;
}

static const elf_target *target_for(const char *triple) {
    size_t length = strcspn(triple, "-");
    for (size_t i = 0; i < sizeof ELF_TARGETS / sizeof ELF_TARGETS[0]; i++)
        if (strlen(ELF_TARGETS[i].machine) == length && strncmp(triple, ELF_TARGETS[i].machine, length) == 0)
            return &ELF_TARGETS[i];
    return NULL;
}

/* The system library directories in GCC's order (multiarch, lib64, lib),
   only those that exist, each real directory once. */
static int glibc_dirs(const char *sysroot, const elf_target *target, char **dirs) {
    char multi_usr[256], multi_lib[256];
    snprintf(multi_usr, sizeof multi_usr, "usr/lib/%s", target->multiarch);
    snprintf(multi_lib, sizeof multi_lib, "lib/%s", target->multiarch);
    const char *candidates[MAX_DIRS] = {multi_usr, multi_lib, "usr/lib64", "lib64", "usr/lib", "lib"};
    char *real[MAX_DIRS];
    int count = 0;
    for (int i = 0; i < MAX_DIRS; i++) {
        char *path = join(sysroot, candidates[i]);
        if (!path) continue;
        char *resolved = is_dir(path) ? realpath(path, NULL) : NULL;
        int seen = 0;
        for (int j = 0; resolved && j < count; j++) seen |= strcmp(real[j], resolved) == 0;
        if (resolved && !seen) {
            real[count] = resolved;
            dirs[count++] = path;
        } else {
            free(resolved);
            free(path);
        }
    }
    for (int j = 0; j < count; j++) free(real[j]);
    return count;
}

static char *find_glibc_file(const char *name, char **dirs, int count) {
    for (int i = 0; i < count; i++) {
        char *path = join(dirs[i], name);
        if (path && is_file(path)) return path;
        free(path);
    }
    fprintf(stderr, "freak-lb-build: link plan: %s not found in the system library directories: install the C "
                    "library's development files (libc6-dev on Debian and Ubuntu, glibc-devel on Fedora and SUSE)\n",
            name);
    return NULL;
}

/* compiler-rt's pieces: $FREAK_LB_COMPILER_RT, else compiler-rt/ next to this program. */
static char *compiler_rt_dir(void) {
    const char *env = getenv("FREAK_LB_COMPILER_RT");
    if (env && *env) return strdup(env);
    char self[PATH_CAP];
    ssize_t length = readlink("/proc/self/exe", self, sizeof self - 1);
    if (length <= 0) return NULL;
    self[length] = '\0';
    char *slash = strrchr(self, '/');
    if (!slash) return NULL;
    *slash = '\0';
    return join(self, "compiler-rt");
}

static char *read_all(const char *path, size_t *length) {
    FILE *file = fopen(path, "rb");
    if (!file) return NULL;
    size_t capacity = 1 << 16, used = 0;
    char *bytes = malloc(capacity);
    while (bytes) {
        size_t got = fread(bytes + used, 1, capacity - used, file);
        used += got;
        if (used < capacity) break;
        char *grown = realloc(bytes, capacity * 2);
        if (!grown) { free(bytes); bytes = NULL; break; }
        bytes = grown;
        capacity *= 2;
    }
    int failed = ferror(file);
    fclose(file);
    if (failed) { free(bytes); return NULL; }
    *length = used;
    return bytes;
}

static int compile_module(const char *triple, int64_t level, const char *module_path, const char *object) {
    size_t text_len = 0;
    char *text = read_all(module_path, &text_len);
    if (!text) return fail("read", module_path);
    /* The size levels generate code as O2 does (Clang's -Os and -Oz too). */
    int64_t codegen = level <= 3 ? level : 2;
    const char *name = "freak_v4_module";
    int64_t session = freak_lb_session_new(triple, strlen(triple), name, strlen(name), codegen);
    if (session <= 0) { free(text); return fail("session", "the bridge could not start a session for this triple"); }
    const char *stage = NULL;
    int64_t code = freak_lb_module_from_text(session, text, text_len);
    free(text);
    if (code) stage = "parse";
    if (!stage && freak_lb_optimize(session, level) != 0) stage = "optimize";
    if (!stage && freak_lb_emit(session, FREAK_LB_OBJECT, object, strlen(object)) != 0) stage = "emit";
    if (stage) {
        size_t length = 0;
        const char *message = freak_lb_error_text(session, &length);
        fprintf(stderr, "freak-lb-build: %s: %.*s\n", stage, (int)length, message ? message : "");
    }
    freak_lb_session_release(session);
    return stage ? 1 : 0;
}

static int64_t parse_level(const char *text) {
    if (strlen(text) != 1) return -1;
    if (text[0] >= '0' && text[0] <= '3') return text[0] - '0';
    if (text[0] == 's') return FREAK_LB_OPT_S;
    if (text[0] == 'z') return FREAK_LB_OPT_Z;
    return -1;
}

int main(int argc, char **argv) {
    int print = argc > 1 && strcmp(argv[1], "--print-link") == 0;
    int first = print ? 2 : 1;
    if (argc - first < 4) {
        fprintf(stderr, "usage: freak_lb_build [--print-link] <triple> <0|1|2|3|s|z> <module.ll> <program> [object...]\n");
        return 2;
    }
    const char *triple = argv[first], *module_path = argv[first + 2], *program = argv[first + 3];
    int64_t level = parse_level(argv[first + 1]);
    if (level < 0) return fprintf(stderr, "freak-lb-build: level must be 0, 1, 2, 3, s or z\n"), 2;
    const elf_target *target = target_for(triple);
    if (!target || !strstr(triple, "-linux-gnu"))
        return fail("link plan", "freak's own link plan covers Linux glibc on x86-64 and arm64 so far");
    int objects = argc - (first + 4);

    char *module_object = malloc(strlen(program) + sizeof ".module.o");
    if (!module_object) return fail("memory", "out of memory");
    sprintf(module_object, "%s.module.o", program);

    const char *sysroot_env = getenv("FREAK_LB_SYSROOT");
    const char *sysroot = sysroot_env && *sysroot_env ? sysroot_env : "/";
    char *dirs[MAX_DIRS];
    int dir_count = glibc_dirs(sysroot, target, dirs);
    char *rt = compiler_rt_dir();
    if (!rt) return fail("link plan", "cannot locate compiler-rt (set FREAK_LB_COMPILER_RT)");
    char *crtbegin = join(rt, "clang_rt.crtbegin.o"), *crtend = join(rt, "clang_rt.crtend.o");
    char *builtins = join(rt, "libclang_rt.builtins.a");
    if (!crtbegin || !crtend || !builtins) return fail("memory", "out of memory");
    if (!is_file(crtbegin) || !is_file(crtend) || !is_file(builtins))
        return fail("link plan", "compiler-rt's crtbegin, crtend or builtins is missing from the compiler-rt directory");
    char *scrt1 = find_glibc_file("Scrt1.o", dirs, dir_count);
    char *crti = find_glibc_file("crti.o", dirs, dir_count);
    char *crtn = find_glibc_file("crtn.o", dirs, dir_count);
    if (!scrt1 || !crti || !crtn) return 1;

    /* The same line as link_plan.elf_link_arguments, in the same order. */
    const char **line = calloc((size_t)(FIXED_LINK_ARGS + objects), sizeof *line);
    char **search = calloc(MAX_DIRS, sizeof *search);
    if (!line || !search) return fail("memory", "out of memory");
    int n = 0;
    const char *head[] = {"ld.lld", "-z", "relro", "--hash-style=gnu", "--build-id", "--eh-frame-hdr", "-m",
                          target->emulation, "-pie", "-dynamic-linker", target->dynamic_linker, "-o", program};
    for (size_t i = 0; i < sizeof head / sizeof head[0]; i++) line[n++] = head[i];
    line[n++] = scrt1;
    line[n++] = crti;
    line[n++] = crtbegin;
    for (int i = 0; i < dir_count; i++) {
        search[i] = malloc(strlen(dirs[i]) + 3);
        if (!search[i]) return fail("memory", "out of memory");
        sprintf(search[i], "-L%s", dirs[i]);
        line[n++] = search[i];
    }
    line[n++] = module_object;
    for (int i = 0; i < objects; i++) line[n++] = argv[first + 4 + i];
    const char *tail[] = {"-lm", "-z", "muldefs", builtins, "-lc", builtins, crtend, crtn};
    for (size_t i = 0; i < sizeof tail / sizeof tail[0]; i++) line[n++] = tail[i];

    if (print) {
        for (int i = 0; i < n; i++) printf("%s%s", i ? " " : "", line[i]);
        printf("\n");
        return 0;
    }
    if (compile_module(triple, level, module_path, module_object) != 0) return 1;
    char *messages = NULL;
    int code = freak_lld_link(n, line, &messages);
    if (messages) {
        fputs(messages, stderr);
        freak_lld_free(messages);
    }
    remove(module_object);
    if (code != 0) return fail("link", "LLD refused the link (its messages are above)");
    return 0;
}
