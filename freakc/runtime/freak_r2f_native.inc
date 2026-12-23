/* Native Linux x86-64 in-process standalone ABI-1 driver, ELF64 admission,
 * deterministic GNU archive writer, and atomic no-clobber publisher.
 * Mirrors freakc/runtime/runtime2freak/{runtime_library.py,admit.py} verbatim
 * so outputs and JSON receipts remain byte-for-byte identical. */

#if defined(__linux__) && defined(__x86_64__) && !defined(__wasm__)

#include <spawn.h>
#include <sys/utsname.h>

extern int64_t freak_ib2_r2f_available(void);
extern freak_word freak_ib2_error(void);
extern int64_t freak_ib2_r2f_batch_reset(void);
extern int64_t freak_ib2_r2f_batch_detach(int64_t slot);
extern int64_t freak_ib2_r2f_batch_set_text(int64_t slot, freak_word ir_text);
extern int64_t freak_ib2_r2f_batch_emit(int64_t count, int64_t opt);
extern int64_t freak_ib2_r2f_batch_take(int64_t slot, unsigned char **out_bytes, size_t *out_len);

/* ABI-1 admission profile. admit.py (target, schemas, object/archive/module
 * and symbol limits) and runtime_library.py (source and facts limits) are the
 * authority; this C driver cannot import them, so each value is pinned here
 * and NativeDriverLimitTests in tests/r2f_runtime_admission.py fails if a
 * copy drifts. Change the Python authority first, then these lines. */
#define R2F_TARGET "x86_64-unknown-linux-gnu"
#define R2F_PLAN_SCHEMA "runtime2freak-r1.5-plan-v1"
#define R2F_RECEIPT_SCHEMA "runtime2freak-r1.5-receipt-v1"
#define R2F_FACTS_HEADER "FREAK-RUNTIME-LIBRARY-ABI-1"
#define R2F_C_COMPILER "/usr/bin/gcc"
#define R2F_SOURCE_LIMIT ((size_t)128u * 1024u)
#define R2F_FACTS_LIMIT ((size_t)32u * 1024u)
#define R2F_MAX_OBJECT ((size_t)1u << 20)
#define R2F_MAX_ARCHIVE ((size_t)8u << 20)
#define R2F_MAX_MODULES 32
#define R2F_MAX_SYMBOLS_PER_ROLE 32
#define R2F_MAX_SYMBOL_LEN 80
#define R2F_MAX_MODULE_LEN 12
#define R2F_MAX_ABI_LEN 100
#define R2F_MAX_SECTIONS 128
#define R2F_MAX_SYMS 512
#define R2F_MAX_RELAS 2048
#define R2F_CHILD_TIMEOUT_MS 100000
#define R2F_CHILD_OUTPUT_LIMIT ((size_t)64u * 1024u)

typedef struct {
    char name[R2F_MAX_SYMBOL_LEN + 1];
    char abi[R2F_MAX_ABI_LEN + 1];
    int provider_idx;
} r2f_sym_decl;

typedef struct {
    char mod_name[R2F_MAX_MODULE_LEN + 1];
    char fk_name[R2F_MAX_MODULE_LEN + 4];
    char obj_name[R2F_MAX_MODULE_LEN + 3];
    char *input_path;
    unsigned char *source;
    size_t source_len;
    unsigned char *code;
    size_t code_len;
    unsigned char *obj;
    size_t obj_len;
    char obj_sha256[65];
    r2f_sym_decl exports[R2F_MAX_SYMBOLS_PER_ROLE];
    size_t export_count;
    r2f_sym_decl imports[R2F_MAX_SYMBOLS_PER_ROLE];
    size_t import_count;
    unsigned char deps[R2F_MAX_MODULES];
    unsigned char actual_deps[R2F_MAX_MODULES];
    int facts_set;
    int code_set;
} r2f_module;

typedef struct {
    int active;
    char backend[16];
    int opt;
    int report;
    char *output_path;
    char *output_parent;
    char *output_base;
    int output_is_obj;
    char *llvm_driver_resolved;
    char *railgun_driver_resolved;
    r2f_module modules[R2F_MAX_MODULES];
    size_t module_count;
    char error[1024];
} r2f_session_state;

static r2f_session_state r2f_sess;

typedef struct {
    unsigned char *data;
    size_t len;
    size_t cap;
} r2f_buf;

static void r2f_buf_free(r2f_buf *b) {
    free(b->data);
    b->data = NULL;
    b->len = 0;
    b->cap = 0;
}

static int r2f_buf_reserve(r2f_buf *b, size_t extra) {
    if (extra > SIZE_MAX - b->len) return 0;
    size_t need = b->len + extra;
    if (need <= b->cap) return 1;
    size_t next = b->cap ? b->cap : 256u;
    while (next < need) {
        if (next > SIZE_MAX / 2u) { next = need; break; }
        next *= 2u;
    }
    unsigned char *grown = (unsigned char *)realloc(b->data, next);
    if (!grown) return 0;
    b->data = grown;
    b->cap = next;
    return 1;
}

static int r2f_buf_append(r2f_buf *b, const void *src, size_t n) {
    if (n == 0) return 1;
    if (!r2f_buf_reserve(b, n)) return 0;
    memcpy(b->data + b->len, src, n);
    b->len += n;
    return 1;
}

static int r2f_buf_append_str(r2f_buf *b, const char *s) {
    return r2f_buf_append(b, s, strlen(s));
}

static int r2f_buf_append_byte(r2f_buf *b, unsigned char c) {
    return r2f_buf_append(b, &c, 1);
}

static void r2f_set_err(const char *fmt, ...) {
    if (r2f_sess.error[0]) return;
    va_list args;
    va_start(args, fmt);
    vsnprintf(r2f_sess.error, sizeof(r2f_sess.error), fmt, args);
    va_end(args);
}

static void r2f_print_err(void) {
    if (r2f_sess.error[0]) {
        fprintf(stderr, "freak runtime compile: %s\n", r2f_sess.error);
    } else {
        fprintf(stderr, "freak runtime compile: failed\n");
    }
    fflush(stderr);
}

static void r2f_sha256_hex(const unsigned char *data, size_t len, char out_hex[65]) {
    static const char hex[] = "0123456789abcdef";
    freak_crypto_sha256_ctx ctx;
    unsigned char digest[32];
    freak_crypto_sha256_init(&ctx);
    freak_crypto_sha256_update(&ctx, data, len);
    freak_crypto_sha256_final(&ctx, digest);
    for (size_t i = 0; i < 32; i++) {
        out_hex[i * 2] = hex[(digest[i] >> 4) & 0xFu];
        out_hex[i * 2 + 1] = hex[digest[i] & 0xFu];
    }
    out_hex[64] = '\0';
}

static char *r2f_strdup_c(const char *s) {
    size_t n = strlen(s);
    char *copy = (char *)malloc(n + 1);
    if (!copy) return NULL;
    memcpy(copy, s, n + 1);
    return copy;
}

static const char *r2f_basename_c(const char *path) {
    const char *slash = strrchr(path, '/');
    return slash ? slash + 1 : path;
}

static int r2f_split_path(const char *path, char **out_parent, char **out_base) {
    const char *slash = strrchr(path, '/');
    if (!slash) {
        *out_parent = r2f_strdup_c(".");
        *out_base = r2f_strdup_c(path);
    } else if (slash == path) {
        *out_parent = r2f_strdup_c("/");
        *out_base = r2f_strdup_c(slash + 1);
    } else {
        size_t plen = (size_t)(slash - path);
        char *parent = (char *)malloc(plen + 1);
        if (!parent) return 0;
        memcpy(parent, path, plen);
        parent[plen] = '\0';
        *out_parent = parent;
        *out_base = r2f_strdup_c(slash + 1);
    }
    return *out_parent != NULL && *out_base != NULL;
}

static int r2f_ends_with(const char *s, const char *suffix) {
    size_t slen = strlen(s), suflen = strlen(suffix);
    return slen >= suflen && memcmp(s + slen - suflen, suffix, suflen) == 0;
}

static int r2f_valid_module_stem(const char *stem, size_t len) {
    if (len < 1 || len > R2F_MAX_MODULE_LEN) return 0;
    if (!(stem[0] >= 'a' && stem[0] <= 'z')) return 0;
    for (size_t i = 1; i < len; i++) {
        unsigned char c = (unsigned char)stem[i];
        if (!((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_')) return 0;
    }
    return 1;
}

static int r2f_valid_symbol_name(const char *name, size_t len) {
    if (len < 1 || len > R2F_MAX_SYMBOL_LEN) return 0;
    unsigned char c0 = (unsigned char)name[0];
    if (!((c0 >= 'A' && c0 <= 'Z') || (c0 >= 'a' && c0 <= 'z') || c0 == '_')) return 0;
    for (size_t i = 1; i < len; i++) {
        unsigned char c = (unsigned char)name[i];
        if (!((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_')) return 0;
    }
    return 1;
}

static int r2f_external_symbol(const char *name) {
    static const char *const startup_names[] = {
        "main", "_start", "_init", "_fini", "__libc_start_main",
        "__freak_user_main", "freak_llvm_setup_args", "freak_enable_ansi",
    };
    static const char *const startup_prefixes[] = {
        "__freak_generated_", "_GLOBAL__sub_", "__cxa_",
    };
    if (!r2f_valid_symbol_name(name, strlen(name))) return 0;
    for (size_t i = 0; i < sizeof(startup_names) / sizeof(*startup_names); i++) {
        if (strcmp(name, startup_names[i]) == 0) return 0;
    }
    for (size_t i = 0; i < sizeof(startup_prefixes) / sizeof(*startup_prefixes); i++) {
        if (strncmp(name, startup_prefixes[i], strlen(startup_prefixes[i])) == 0) return 0;
    }
    return 1;
}

static int r2f_is_linux_x86_64(void) {
    struct utsname u;
    if (uname(&u) != 0) return 0;
    return strcmp(u.sysname, "Linux") == 0 && strcmp(u.machine, "x86_64") == 0;
}

static int r2f_bounded_bytes(const char *path, size_t limit, unsigned char **out_data, size_t *out_len) {
    const char *base = r2f_basename_c(path);
    int fd = open(path, O_RDONLY | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK);
    if (fd < 0) {
        r2f_set_err("%s: %s", base, strerror(errno));
        return 0;
    }
    struct stat a, b;
    if (fstat(fd, &a) != 0) {
        r2f_set_err("%s: %s", base, strerror(errno));
        close(fd);
        return 0;
    }
    if (!S_ISREG(a.st_mode) || a.st_size <= 0 || (uint64_t)a.st_size > (uint64_t)limit) {
        r2f_set_err("%s: expected a bounded regular file", base);
        close(fd);
        return 0;
    }
    size_t want = (size_t)a.st_size;
    unsigned char *buf = (unsigned char *)malloc(want + 1);
    if (!buf) {
        r2f_set_err("out of memory reading %s", base);
        close(fd);
        return 0;
    }
    size_t got = 0;
    while (got < want + 1) {
        ssize_t n = read(fd, buf + got, want + 1 - got);
        if (n < 0 && errno == EINTR) continue;
        if (n < 0) {
            r2f_set_err("%s: %s", base, strerror(errno));
            free(buf);
            close(fd);
            return 0;
        }
        if (n == 0) break;
        got += (size_t)n;
    }
    int stat_ok = (fstat(fd, &b) == 0);
    close(fd);
    if (!stat_ok || got != want ||
        a.st_dev != b.st_dev || a.st_ino != b.st_ino || a.st_size != b.st_size ||
        a.st_mtim.tv_sec != b.st_mtim.tv_sec || a.st_mtim.tv_nsec != b.st_mtim.tv_nsec ||
        a.st_ctim.tv_sec != b.st_ctim.tv_sec || a.st_ctim.tv_nsec != b.st_ctim.tv_nsec) {
        r2f_set_err("%s: file changed while reading", base);
        free(buf);
        return 0;
    }
    buf[want] = '\0';
    *out_data = buf;
    *out_len = want;
    return 1;
}

static int r2f_cmp_module_ptr(const void *a, const void *b) {
    const r2f_module *ma = (const r2f_module *)a;
    const r2f_module *mb = (const r2f_module *)b;
    return strcmp(ma->obj_name, mb->obj_name);
}

static int r2f_cmp_sym_decl(const void *a, const void *b) {
    const r2f_sym_decl *sa = (const r2f_sym_decl *)a;
    const r2f_sym_decl *sb = (const r2f_sym_decl *)b;
    return strcmp(sa->name, sb->name);
}

static void r2f_session_clear(void) {
    for (size_t i = 0; i < r2f_sess.module_count; i++) {
        free(r2f_sess.modules[i].input_path);
        free(r2f_sess.modules[i].source);
        free(r2f_sess.modules[i].code);
        free(r2f_sess.modules[i].obj);
    }
    free(r2f_sess.output_path);
    free(r2f_sess.output_parent);
    free(r2f_sess.output_base);
    free(r2f_sess.llvm_driver_resolved);
    free(r2f_sess.railgun_driver_resolved);
    memset(&r2f_sess, 0, sizeof(r2f_sess));
}

static void r2f_print_help(void) {
    fputs(
        "usage: freak runtime compile [-h] -o OUTPUT\n"
        "                             [--backend {c,llvm-text,railgun,llvm,irbuilder}]\n"
        "                             [--llvm-driver CLANG] [--railgun-driver RAILGUN]\n"
        "                             [-O0 | -O2 | -O3] [--report]\n"
        "                             INPUT.fk [INPUT.fk ...]\n"
        "\n"
        "Build a checked standalone Linux x86-64 object or static library (ABI-1).\n"
        "\n"
        "positional arguments:\n"
        "  INPUT.fk              source stem: 1-12 lowercase ASCII letters, digits or\n"
        "                        underscore, starting with a letter\n"
        "\n"
        "options:\n"
        "  -h, --help            show this help message and exit\n"
        "  -o, --output OUTPUT   new .o or .a path\n"
        "  --backend {c,llvm-text,railgun,llvm,irbuilder}\n"
        "                        C via /usr/bin/gcc (default); llvm-text via explicit\n"
        "                        Clang; railgun via explicit RAILGUN; llvm and\n"
        "                        irbuilder via opt-in embedded LLVM\n"
        "  --llvm-driver CLANG   absolute Clang path (required for llvm-text; no PATH\n"
        "                        fallback)\n"
        "  --railgun-driver RAILGUN\n"
        "                        absolute RAILGUN path (required for railgun; no PATH\n"
        "                        fallback)\n"
        "  -O0                   optimization level\n"
        "  -O2                   optimization level (default)\n"
        "  -O3                   optimization level\n"
        "  --report              print the ABI plan and admission receipt as JSON\n",
        stdout);
    fflush(stdout);
}

static int r2f_match_opt_value(int *idx, const char *arg, const char *long_name, const char **out_val) {
    size_t n = strlen(long_name);
    if (strcmp(arg, long_name) == 0) {
        if (*idx + 1 >= freak_argc) {
            r2f_set_err("argument %s: expected one argument", long_name);
            return -1;
        }
        *idx += 1;
        *out_val = freak_argv[*idx];
        return 1;
    }
    if (strncmp(arg, long_name, n) == 0 && arg[n] == '=') {
        *out_val = arg + n + 1;
        return 1;
    }
    return 0;
}

static int r2f_check_executable(const char *path) {
    struct stat st;
    return stat(path, &st) == 0 && S_ISREG(st.st_mode) && access(path, X_OK) == 0;
}

int64_t freak_r2f_session_begin(void) {
    r2f_session_clear();
    const char *output = NULL;
    const char *backend = "c";
    const char *llvm_driver = NULL;
    const char *railgun_driver = NULL;
    const char *sources[R2F_MAX_MODULES];
    size_t source_count = 0;
    int opt = 2;
    int opt_seen = 0;
    int report = 0;
    int stop_opts = 0;

    for (int i = 3; i < freak_argc; i++) {
        const char *arg = freak_argv[i];
        if (!stop_opts && (strcmp(arg, "-h") == 0 || strcmp(arg, "--help") == 0)) {
            r2f_print_help();
            return 0;
        }
    }

    for (int i = 3; i < freak_argc; i++) {
        const char *arg = freak_argv[i];
        if (!stop_opts && strcmp(arg, "--") == 0) {
            stop_opts = 1;
            continue;
        }
        if (!stop_opts && arg[0] == '-' && arg[1] != '\0') {
            const char *val = NULL;
            int m;
            if (strcmp(arg, "-o") == 0) {
                if (i + 1 >= freak_argc) {
                    r2f_set_err("argument -o/--output: expected one argument");
                    goto fail;
                }
                output = freak_argv[++i];
                continue;
            }
            /* argparse accepts the joined spelling -otag.o as well. */
            if (arg[1] == 'o' && arg[2] != '\0') {
                output = arg + 2;
                continue;
            }
            if ((m = r2f_match_opt_value(&i, arg, "--output", &val)) != 0) {
                if (m < 0) goto fail;
                output = val;
                continue;
            }
            if ((m = r2f_match_opt_value(&i, arg, "--backend", &val)) != 0) {
                if (m < 0) goto fail;
                if (strcmp(val, "c") != 0 && strcmp(val, "llvm-text") != 0 &&
                    strcmp(val, "railgun") != 0 &&
                    strcmp(val, "llvm") != 0 && strcmp(val, "irbuilder") != 0) {
                    r2f_set_err("argument --backend: invalid choice: '%s' (choose from 'c', 'llvm-text', 'railgun', 'llvm', 'irbuilder')", val);
                    goto fail;
                }
                backend = val;
                continue;
            }
            if ((m = r2f_match_opt_value(&i, arg, "--llvm-driver", &val)) != 0) {
                if (m < 0) goto fail;
                llvm_driver = val;
                continue;
            }
            if ((m = r2f_match_opt_value(&i, arg, "--railgun-driver", &val)) != 0) {
                if (m < 0) goto fail;
                railgun_driver = val;
                continue;
            }
            if (strcmp(arg, "-O0") == 0 || strcmp(arg, "-O2") == 0 || strcmp(arg, "-O3") == 0) {
                int chosen = arg[2] - '0';
                if (opt_seen && opt != chosen) {
                    r2f_set_err("argument -O%d: not allowed with argument -O%d", chosen, opt);
                    goto fail;
                }
                opt = chosen;
                opt_seen = 1;
                continue;
            }
            if (strcmp(arg, "--report") == 0) {
                report = 1;
                continue;
            }
            r2f_set_err("unrecognized arguments: %s", arg);
            goto fail;
        }
        if (source_count >= R2F_MAX_MODULES) {
            r2f_set_err("expected 1..32 canonical module names");
            goto fail;
        }
        sources[source_count++] = arg;
    }

    if (!output || !output[0]) {
        r2f_set_err("the following arguments are required: -o/--output");
        goto fail;
    }
    if (source_count == 0) {
        r2f_set_err("the following arguments are required: INPUT.fk");
        goto fail;
    }
    if (!r2f_is_linux_x86_64()) {
        r2f_set_err("standalone runtime compilation supports Linux x86-64 only");
        goto fail;
    }
    if ((strcmp(backend, "llvm-text") == 0) != (llvm_driver != NULL)) {
        r2f_set_err("--backend llvm-text requires --llvm-driver /absolute/path/to/clang; other backends do not use it");
        goto fail;
    }
    if ((strcmp(backend, "railgun") == 0) != (railgun_driver != NULL)) {
        r2f_set_err("--backend railgun requires --railgun-driver /absolute/path/to/railgun; other backends do not use it");
        goto fail;
    }
    if (strcmp(backend, "c") == 0 && !r2f_check_executable(R2F_C_COMPILER)) {
        r2f_set_err("the C backend requires the system GCC at /usr/bin/gcc (and its assembler)");
        goto fail;
    }
    int is_obj = r2f_ends_with(output, ".o");
    int is_ar = r2f_ends_with(output, ".a");
    if (!is_obj && !is_ar) {
        r2f_set_err("output must be an archive (.a) or standalone object (.o)");
        goto fail;
    }
    if (is_obj && source_count != 1) {
        r2f_set_err("standalone object output needs exactly one module");
        goto fail;
    }
    if (llvm_driver != NULL) {
        if (llvm_driver[0] != '/' || !r2f_check_executable(llvm_driver)) {
            r2f_set_err("--llvm-driver must be an absolute path to a trusted executable Clang");
            goto fail;
        }
        char *resolved = realpath(llvm_driver, NULL);
        if (!resolved) {
            r2f_set_err("--llvm-driver: %s", strerror(errno));
            goto fail;
        }
        r2f_sess.llvm_driver_resolved = resolved;
    }
    if (railgun_driver != NULL) {
        if (railgun_driver[0] != '/' || !r2f_check_executable(railgun_driver)) {
            r2f_set_err("--railgun-driver must be an absolute path to a trusted executable RAILGUN");
            goto fail;
        }
        char *resolved = realpath(railgun_driver, NULL);
        if (!resolved) {
            r2f_set_err("--railgun-driver: %s", strerror(errno));
            goto fail;
        }
        r2f_sess.railgun_driver_resolved = resolved;
    }

    r2f_sess.output_path = r2f_strdup_c(output);
    if (!r2f_sess.output_path || !r2f_split_path(output, &r2f_sess.output_parent, &r2f_sess.output_base)) {
        r2f_set_err("out of memory");
        goto fail;
    }
    r2f_sess.output_is_obj = is_obj;
    snprintf(r2f_sess.backend, sizeof(r2f_sess.backend), "%s", backend);
    r2f_sess.opt = opt;
    r2f_sess.report = report;

    for (size_t i = 0; i < source_count; i++) {
        const char *path = sources[i];
        const char *base = r2f_basename_c(path);
        if (!r2f_ends_with(base, ".fk")) {
            r2f_set_err("%s: expected a unique canonical module name ending in .fk", base);
            goto fail;
        }
        size_t stem_len = strlen(base) - 3;
        if (!r2f_valid_module_stem(base, stem_len)) {
            r2f_set_err("%s: expected a unique canonical module name ending in .fk", base);
            goto fail;
        }
        for (size_t j = 0; j < r2f_sess.module_count; j++) {
            if (strlen(r2f_sess.modules[j].mod_name) == stem_len &&
                memcmp(r2f_sess.modules[j].mod_name, base, stem_len) == 0) {
                r2f_set_err("%s: expected a unique canonical module name ending in .fk", base);
                goto fail;
            }
        }
        r2f_module *m = &r2f_sess.modules[r2f_sess.module_count++];
        memcpy(m->mod_name, base, stem_len);
        m->mod_name[stem_len] = '\0';
        memcpy(m->fk_name, base, stem_len);
        memcpy(m->fk_name + stem_len, ".fk", 4);
        memcpy(m->obj_name, base, stem_len);
        memcpy(m->obj_name + stem_len, ".o", 3);
        m->input_path = r2f_strdup_c(path);
        if (!m->input_path) {
            r2f_set_err("out of memory");
            goto fail;
        }
    }

    qsort(r2f_sess.modules, r2f_sess.module_count, sizeof(r2f_module), r2f_cmp_module_ptr);

    for (size_t i = 0; i < r2f_sess.module_count; i++) {
        r2f_module *m = &r2f_sess.modules[i];
        if (!r2f_bounded_bytes(m->input_path, R2F_SOURCE_LIMIT, &m->source, &m->source_len)) {
            goto fail;
        }
    }

    r2f_sess.active = 1;
    return 1;

fail:
    r2f_print_err();
    r2f_session_clear();
    return 2;
}

void freak_r2f_session_abort(void) {
    freak_ib2_r2f_batch_reset();
    r2f_session_clear();
}

int64_t freak_r2f_module_count(void) {
    return r2f_sess.active ? (int64_t)r2f_sess.module_count : 0;
}

freak_word freak_r2f_backend(void) {
    return r2f_sess.active ? freak_word_lit(r2f_sess.backend) : freak_word_lit("");
}

int64_t freak_r2f_opt(void) {
    return r2f_sess.active ? (int64_t)r2f_sess.opt : 2;
}

freak_word freak_r2f_module_filename(int64_t i) {
    if (!r2f_sess.active || i < 0 || (size_t)i >= r2f_sess.module_count) return freak_word_lit("");
    const char *s = r2f_sess.modules[i].fk_name;
    freak_word w = { s, strlen(s), strlen(s), false };
    return w;
}

freak_word freak_r2f_module_source(int64_t i) {
    if (!r2f_sess.active || i < 0 || (size_t)i >= r2f_sess.module_count) return freak_word_lit("");
    r2f_module *m = &r2f_sess.modules[i];
    freak_word w = { (const char *)m->source, m->source_len, m->source_len, false };
    return w;
}

int64_t freak_r2f_set_module_facts(int64_t i, freak_word facts) {
    if (!r2f_sess.active || i < 0 || (size_t)i >= r2f_sess.module_count) return 0;
    if (!facts.data || facts.length == 0 || facts.length > R2F_FACTS_LIMIT) {
        r2f_set_err("invalid compiler ABI facts size");
        r2f_print_err();
        return 0;
    }
    for (size_t k = 0; k < facts.length; k++) {
        if ((unsigned char)facts.data[k] >= 0x80u || facts.data[k] == '\0') {
            r2f_set_err("compiler ABI facts are not ASCII");
            r2f_print_err();
            return 0;
        }
    }
    if (facts.data[facts.length - 1] != '\n') {
        r2f_set_err("invalid compiler ABI facts header, count, or termination");
        r2f_print_err();
        return 0;
    }
    char *copy = (char *)malloc(facts.length + 1);
    if (!copy) {
        r2f_set_err("out of memory");
        r2f_print_err();
        return 0;
    }
    memcpy(copy, facts.data, facts.length);
    copy[facts.length] = '\0';

    r2f_module *m = &r2f_sess.modules[i];
    m->export_count = 0;
    m->import_count = 0;

    char *p = copy;
    char *nl = strchr(p, '\n');
    if (!nl || (size_t)(nl - p) != strlen(R2F_FACTS_HEADER) || memcmp(p, R2F_FACTS_HEADER, strlen(R2F_FACTS_HEADER)) != 0) {
        free(copy);
        r2f_set_err("invalid compiler ABI facts header, count, or termination");
        r2f_print_err();
        return 0;
    }
    p = nl + 1;
    size_t row_count = 0;
    while (*p != '\0') {
        nl = strchr(p, '\n');
        if (!nl) {
            free(copy);
            r2f_set_err("invalid compiler ABI facts header, count, or termination");
            r2f_print_err();
            return 0;
        }
        *nl = '\0';
        row_count++;
        if (row_count > 64) {
            free(copy);
            r2f_set_err("invalid compiler ABI facts header, count, or termination");
            r2f_print_err();
            return 0;
        }
        char *f1 = strchr(p, '|');
        char *f2 = f1 ? strchr(f1 + 1, '|') : NULL;
        char *f3 = f2 ? strchr(f2 + 1, '|') : NULL;
        if (!f1 || !f2 || !f3 || strchr(f3 + 1, '|') != NULL) {
            free(copy);
            r2f_set_err("invalid compiler ABI fact record");
            r2f_print_err();
            return 0;
        }
        *f1 = '\0'; *f2 = '\0'; *f3 = '\0';
        const char *direction = p;
        const char *symbol = f1 + 1;
        const char *ret = f2 + 1;
        char *raw_args = f3 + 1;
        int is_export = (strcmp(direction, "export") == 0);
        int is_import = (strcmp(direction, "import") == 0);
        if ((!is_export && !is_import) || !r2f_valid_symbol_name(symbol, strlen(symbol))) {
            r2f_set_err("invalid or duplicate ABI symbol: %s", symbol);
            free(copy);
            r2f_print_err();
            return 0;
        }
        for (size_t e = 0; e < m->export_count; e++) {
            if (strcmp(m->exports[e].name, symbol) == 0) {
                r2f_set_err("invalid or duplicate ABI symbol: %s", symbol);
                free(copy);
                r2f_print_err();
                return 0;
            }
        }
        for (size_t im = 0; im < m->import_count; im++) {
            if (strcmp(m->imports[im].name, symbol) == 0) {
                r2f_set_err("invalid or duplicate ABI symbol: %s", symbol);
                free(copy);
                r2f_print_err();
                return 0;
            }
        }
        if (strcmp(ret, "i64") != 0) {
            r2f_set_err("unsupported ABI fact for %s", symbol);
            free(copy);
            r2f_print_err();
            return 0;
        }
        char abi[R2F_MAX_ABI_LEN + 1];
        size_t pos = 0;
        pos += (size_t)snprintf(abi + pos, sizeof(abi) - pos, "i64(");
        size_t arg_count = 0;
        if (*raw_args != '\0') {
            char *ap = raw_args;
            for (;;) {
                char *comma = strchr(ap, ',');
                if (comma) *comma = '\0';
                const char *mapped = NULL;
                if (strcmp(ap, "i64") == 0) mapped = "i64";
                else if (strcmp(ap, "opaque_const_ptr") == 0) mapped = "opaque-const*";
                if (!mapped || arg_count >= 6) {
                    r2f_set_err("unsupported ABI fact for %s", symbol);
                    free(copy);
                    r2f_print_err();
                    return 0;
                }
                if (arg_count > 0 && pos + 1 < sizeof(abi)) abi[pos++] = ',';
                size_t mlen = strlen(mapped);
                if (pos + mlen >= sizeof(abi)) {
                    r2f_set_err("unsupported ABI fact for %s", symbol);
                    free(copy);
                    r2f_print_err();
                    return 0;
                }
                memcpy(abi + pos, mapped, mlen);
                pos += mlen;
                arg_count++;
                if (!comma) break;
                ap = comma + 1;
            }
        }
        if (pos + 2 > sizeof(abi)) {
            r2f_set_err("unsupported ABI fact for %s", symbol);
            free(copy);
            r2f_print_err();
            return 0;
        }
        abi[pos++] = ')';
        abi[pos] = '\0';

        if (is_export) {
            if (m->export_count >= R2F_MAX_SYMBOLS_PER_ROLE) {
                r2f_set_err("%s: malformed exports or imports", m->obj_name);
                free(copy);
                r2f_print_err();
                return 0;
            }
            r2f_sym_decl *d = &m->exports[m->export_count++];
            snprintf(d->name, sizeof(d->name), "%s", symbol);
            snprintf(d->abi, sizeof(d->abi), "%s", abi);
            d->provider_idx = (int)i;
        } else {
            if (m->import_count >= R2F_MAX_SYMBOLS_PER_ROLE) {
                r2f_set_err("%s: malformed exports or imports", m->obj_name);
                free(copy);
                r2f_print_err();
                return 0;
            }
            r2f_sym_decl *d = &m->imports[m->import_count++];
            snprintf(d->name, sizeof(d->name), "%s", symbol);
            snprintf(d->abi, sizeof(d->abi), "%s", abi);
            d->provider_idx = -1;
        }
        p = nl + 1;
    }
    free(copy);
    if (m->export_count == 0) {
        r2f_set_err("runtime module needs an explicit export");
        r2f_print_err();
        return 0;
    }
    qsort(m->exports, m->export_count, sizeof(r2f_sym_decl), r2f_cmp_sym_decl);
    qsort(m->imports, m->import_count, sizeof(r2f_sym_decl), r2f_cmp_sym_decl);
    m->facts_set = 1;
    return 1;
}

int64_t freak_r2f_set_module_code(int64_t i, freak_word code) {
    if (!r2f_sess.active || i < 0 || (size_t)i >= r2f_sess.module_count) return 0;
    if (!code.data || code.length == 0) {
        r2f_set_err("standalone runtime output could not be emitted");
        r2f_print_err();
        return 0;
    }
    r2f_module *m = &r2f_sess.modules[i];
    free(m->code);
    m->code = (unsigned char *)malloc(code.length + 1);
    if (!m->code) {
        r2f_set_err("out of memory");
        r2f_print_err();
        return 0;
    }
    memcpy(m->code, code.data, code.length);
    m->code[code.length] = '\0';
    m->code_len = code.length;
    m->code_set = 1;
    return 1;
}

/* ---------- Plan validation & DFS cycle detection ---------- */

static int r2f_find_provider(const char *symbol, int *out_mod, const char **out_abi) {
    for (size_t i = 0; i < r2f_sess.module_count; i++) {
        const r2f_module *m = &r2f_sess.modules[i];
        for (size_t e = 0; e < m->export_count; e++) {
            if (strcmp(m->exports[e].name, symbol) == 0) {
                if (out_mod) *out_mod = (int)i;
                if (out_abi) *out_abi = m->exports[e].abi;
                return 1;
            }
        }
    }
    return 0;
}

static int r2f_acyclic_walk(int node, int use_actual, unsigned char *visited, int *stack, int depth) {
    for (int s = 0; s < depth; s++) {
        if (stack[s] == node) {
            char msg[512];
            size_t pos = (size_t)snprintf(msg, sizeof(msg), "runtime dependency cycle: ");
            for (int k = s; k < depth && pos + 20 < sizeof(msg); k++) {
                pos += (size_t)snprintf(msg + pos, sizeof(msg) - pos, "%s -> ", r2f_sess.modules[stack[k]].obj_name);
            }
            snprintf(msg + pos, sizeof(msg) - pos, "%s", r2f_sess.modules[node].obj_name);
            r2f_set_err("%s", msg);
            return 0;
        }
    }
    if (visited[node]) return 1;
    stack[depth] = node;
    const unsigned char *adj = use_actual ? r2f_sess.modules[node].actual_deps : r2f_sess.modules[node].deps;
    for (size_t d = 0; d < r2f_sess.module_count; d++) {
        if (adj[d]) {
            if (!r2f_acyclic_walk((int)d, use_actual, visited, stack, depth + 1)) return 0;
        }
    }
    visited[node] = 1;
    return 1;
}

static int r2f_check_acyclic(int use_actual) {
    unsigned char visited[R2F_MAX_MODULES] = {0};
    int stack[R2F_MAX_MODULES + 1];
    for (size_t i = 0; i < r2f_sess.module_count; i++) {
        if (!r2f_acyclic_walk((int)i, use_actual, visited, stack, 0)) return 0;
    }
    return 1;
}

static int r2f_preflight_plan(void) {
    for (size_t i = 0; i < r2f_sess.module_count; i++) {
        r2f_module *m = &r2f_sess.modules[i];
        if (!m->facts_set || m->export_count == 0) {
            r2f_set_err("%s: malformed exports or imports", m->obj_name);
            return 0;
        }
        memset(m->deps, 0, sizeof(m->deps));
        for (size_t e = 0; e < m->export_count; e++) {
            const char *sym = m->exports[e].name;
            if (!r2f_external_symbol(sym)) {
                r2f_set_err("%s: forbidden export or unsupported ABI: '%s'", m->obj_name, sym);
                return 0;
            }
            for (size_t prev = 0; prev < i; prev++) {
                const r2f_module *pm = &r2f_sess.modules[prev];
                for (size_t pe = 0; pe < pm->export_count; pe++) {
                    if (strcmp(pm->exports[pe].name, sym) == 0) {
                        r2f_set_err("duplicate export: %s", sym);
                        return 0;
                    }
                }
            }
        }
    }
    for (size_t i = 0; i < r2f_sess.module_count; i++) {
        r2f_module *m = &r2f_sess.modules[i];
        for (size_t im = 0; im < m->import_count; im++) {
            const char *sym = m->imports[im].name;
            if (!r2f_external_symbol(sym)) {
                r2f_set_err("%s: invalid import provider or ABI: '%s'", m->obj_name, sym);
                return 0;
            }
            int prov_idx = -1;
            const char *prov_abi = NULL;
            if (!r2f_find_provider(sym, &prov_idx, &prov_abi)) {
                r2f_set_err("unresolved declared import: %s", sym);
                return 0;
            }
            if (strcmp(prov_abi, m->imports[im].abi) != 0) {
                r2f_set_err("ABI mismatch: %s -> %s:%s", m->obj_name, r2f_sess.modules[prov_idx].obj_name, sym);
                return 0;
            }
            m->imports[im].provider_idx = prov_idx;
            m->deps[prov_idx] = 1;
        }
    }
    if (!r2f_check_acyclic(0)) return 0;
    if (r2f_sess.output_is_obj && (r2f_sess.module_count != 1 || r2f_sess.modules[0].import_count != 0)) {
        r2f_set_err("standalone object publication needs one self-contained module");
        return 0;
    }
    struct stat st;
    if (lstat(r2f_sess.output_path, &st) == 0) {
        r2f_set_err("output already exists: %s", r2f_sess.output_base);
        return 0;
    }
    return 1;
}

/* ---------- Parallel external driver pool (c / llvm-text / railgun) ---------- */

typedef struct {
    int active;
    int slot;
    pid_t pid;
    int pipe_fd;
    int64_t start_ms;
    r2f_buf output;
} r2f_child;

static int64_t r2f_now_ms(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (int64_t)ts.tv_sec * 1000 + (int64_t)(ts.tv_nsec / 1000000);
}

static int r2f_write_all_new(const char *path, const unsigned char *data, size_t len) {
    int fd = open(path, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, 0600);
    if (fd < 0) {
        r2f_set_err("%s: %s", r2f_basename_c(path), strerror(errno));
        return 0;
    }
    size_t off = 0;
    while (off < len) {
        size_t chunk = len - off > (1u << 20) ? (1u << 20) : (len - off);
        ssize_t w = write(fd, data + off, chunk);
        if (w < 0 && errno == EINTR) continue;
        if (w <= 0) {
            r2f_set_err("%s: %s", r2f_basename_c(path), w == 0 ? "short write" : strerror(errno));
            close(fd);
            return 0;
        }
        off += (size_t)w;
    }
    if (close(fd) != 0) {
        r2f_set_err("%s: %s", r2f_basename_c(path), strerror(errno));
        return 0;
    }
    return 1;
}

static void r2f_drain_child_pipe(r2f_child *ch) {
    if (ch->pipe_fd < 0) return;
    unsigned char tmp[4096];
    for (;;) {
        ssize_t n = read(ch->pipe_fd, tmp, sizeof(tmp));
        if (n > 0) {
            if (ch->output.len < R2F_CHILD_OUTPUT_LIMIT) {
                size_t keep = (size_t)n;
                if (keep > R2F_CHILD_OUTPUT_LIMIT - ch->output.len) keep = R2F_CHILD_OUTPUT_LIMIT - ch->output.len;
                r2f_buf_append(&ch->output, tmp, keep);
            }
            continue;
        }
        if (n == 0) {
            close(ch->pipe_fd);
            ch->pipe_fd = -1;
            return;
        }
        if (errno == EINTR) continue;
        if (errno == EAGAIN || errno == EWOULDBLOCK) return;
        close(ch->pipe_fd);
        ch->pipe_fd = -1;
        return;
    }
}

static int r2f_run_external_pool(void) {
    int is_c = (strcmp(r2f_sess.backend, "c") == 0);
    int is_railgun = (strcmp(r2f_sess.backend, "railgun") == 0);
    const char *tool = is_c ? R2F_C_COMPILER :
                       (is_railgun ? r2f_sess.railgun_driver_resolved : r2f_sess.llvm_driver_resolved);
    const char *tool_name = r2f_basename_c(tool);
    const char *code_ext = is_c ? ".c" : ".ll";
    const char *base_tmp = getenv("TMPDIR");
    if (!base_tmp || !base_tmp[0]) base_tmp = "/tmp";
    /* Resolve a relative TMPDIR the way Python's tempfile does (abspath), so
     * a directory such as "-scratch" never reaches the compiler as an option. */
    char abs_tmp[4096];
    if (base_tmp[0] != '/') {
        char cwd[4096];
        if (!getcwd(cwd, sizeof(cwd))) {
            r2f_set_err("cannot resolve TMPDIR: %s", strerror(errno));
            return 0;
        }
        if (strlen(cwd) + 1 + strlen(base_tmp) + 1 > sizeof(abs_tmp)) {
            r2f_set_err("TMPDIR path is too long");
            return 0;
        }
        snprintf(abs_tmp, sizeof(abs_tmp), "%s/%s", cwd, base_tmp);
        base_tmp = abs_tmp;
    }
    size_t btlen = strlen(base_tmp);
    char work_tmpl[4096];
    if (btlen + 32 >= sizeof(work_tmpl)) {
        r2f_set_err("TMPDIR path is too long");
        return 0;
    }
    snprintf(work_tmpl, sizeof(work_tmpl), "%s%sfreak-r2f-native-XXXXXX",
             base_tmp, base_tmp[btlen - 1] == '/' ? "" : "/");
    if (!mkdtemp(work_tmpl)) {
        r2f_set_err("cannot create private build directory: %s", strerror(errno));
        return 0;
    }
    char home_dir[4128];
    snprintf(home_dir, sizeof(home_dir), "%s/home", work_tmpl);
    if (mkdir(home_dir, 0700) != 0) {
        r2f_set_err("cannot create private home directory: %s", strerror(errno));
        rmdir(work_tmpl);
        return 0;
    }

    char env_home[4160], env_tmp[4160];
    snprintf(env_home, sizeof(env_home), "HOME=%s", home_dir);
    snprintf(env_tmp, sizeof(env_tmp), "TMPDIR=%s", work_tmpl);
    char *envp[] = {
        "PATH=/usr/bin:/bin",
        "LANG=C",
        "LC_ALL=C",
        env_home,
        env_tmp,
        "SOURCE_DATE_EPOCH=0",
        "NO_COLOR=1",
        NULL
    };

    char opt_flag[8];
    snprintf(opt_flag, sizeof(opt_flag), "-O%d", r2f_sess.opt);

    char in_paths[R2F_MAX_MODULES][4160];
    char out_paths[R2F_MAX_MODULES][4160];
    memset(in_paths, 0, sizeof(in_paths));
    memset(out_paths, 0, sizeof(out_paths));

    int ok = 1;
    size_t n = r2f_sess.module_count;
    for (size_t i = 0; i < n; i++) {
        r2f_module *m = &r2f_sess.modules[i];
        if (!m->code_set) {
            r2f_set_err("%s: missing emitted code", m->mod_name);
            ok = 0;
            break;
        }
        snprintf(in_paths[i], sizeof(in_paths[i]), "%s/%s%s", work_tmpl, m->fk_name, code_ext);
        snprintf(out_paths[i], sizeof(out_paths[i]), "%s/%s", work_tmpl, m->obj_name);
        if (!r2f_write_all_new(in_paths[i], m->code, m->code_len)) {
            ok = 0;
            break;
        }
    }

    if (ok) {
        long ncpu = sysconf(_SC_NPROCESSORS_ONLN);
        if (ncpu < 1) ncpu = 1;
        size_t max_jobs = (size_t)ncpu < n ? (size_t)ncpu : n;
        if (max_jobs > R2F_MAX_MODULES) max_jobs = R2F_MAX_MODULES;

        r2f_child pool[R2F_MAX_MODULES];
        memset(pool, 0, sizeof(pool));
        for (size_t j = 0; j < max_jobs; j++) pool[j].pipe_fd = -1;

        size_t next = 0, running = 0;
        int failed = 0;
        char first_err[1024] = {0};

        while ((next < n && !failed) || running > 0) {
            while (next < n && !failed && running < max_jobs) {
                size_t pslot = 0;
                while (pool[pslot].active) pslot++;
                int fds[2];
                if (pipe(fds) != 0) {
                    failed = 1;
                    snprintf(first_err, sizeof(first_err), "pipe failed: %s", strerror(errno));
                    break;
                }
                int rflags = fcntl(fds[0], F_GETFL, 0);
                if (rflags >= 0) fcntl(fds[0], F_SETFL, rflags | O_NONBLOCK);
                fcntl(fds[0], F_SETFD, FD_CLOEXEC);
                fcntl(fds[1], F_SETFD, FD_CLOEXEC);

                posix_spawn_file_actions_t fa;
                posix_spawn_file_actions_init(&fa);
                posix_spawn_file_actions_addopen(&fa, STDIN_FILENO, "/dev/null", O_RDONLY, 0);
                posix_spawn_file_actions_adddup2(&fa, fds[1], STDOUT_FILENO);
                posix_spawn_file_actions_adddup2(&fa, fds[1], STDERR_FILENO);
                posix_spawn_file_actions_addclose(&fa, fds[0]);
                posix_spawn_file_actions_addclose(&fa, fds[1]);

                char *argv[28];
                int a = 0;
                argv[a++] = (char *)tool;
                if (is_c) {
                    argv[a++] = "-m64";
                    argv[a++] = "-march=x86-64";
                    argv[a++] = "-mtune=generic";
                    argv[a++] = "-std=c11";
                    argv[a++] = opt_flag;
                    argv[a++] = "-g0";
                    argv[a++] = "-fPIC";
                    argv[a++] = "-fno-lto";
                    argv[a++] = "-fcf-protection=none";
                    argv[a++] = "-fno-stack-protector";
                    argv[a++] = "-fno-asynchronous-unwind-tables";
                    argv[a++] = "-fno-unwind-tables";
                    argv[a++] = "-fno-ident";
                    argv[a++] = "-fno-tree-vectorize";
                    argv[a++] = "-c";
                    argv[a++] = in_paths[next];
                    argv[a++] = "-o";
                    argv[a++] = out_paths[next];
                } else if (is_railgun) {
                    argv[a++] = "--import";
                    argv[a++] = in_paths[next];
                    if (r2f_sess.opt != 0) argv[a++] = "--release";
                    argv[a++] = "-o";
                    argv[a++] = out_paths[next];
                } else {
                    argv[a++] = "--target=" R2F_TARGET;
                    argv[a++] = opt_flag;
                    argv[a++] = "-g0";
                    argv[a++] = "-fPIC";
                    argv[a++] = "-fno-stack-protector";
                    argv[a++] = "-fno-asynchronous-unwind-tables";
                    argv[a++] = "-fno-unwind-tables";
                    argv[a++] = "-fno-addrsig";
                    argv[a++] = "-fno-vectorize";
                    argv[a++] = "-fno-slp-vectorize";
                    argv[a++] = "-c";
                    argv[a++] = in_paths[next];
                    argv[a++] = "-o";
                    argv[a++] = out_paths[next];
                }
                argv[a] = NULL;

                pid_t pid = -1;
                int rc = posix_spawn(&pid, tool, &fa, NULL, argv, envp);
                posix_spawn_file_actions_destroy(&fa);
                close(fds[1]);
                if (rc != 0) {
                    close(fds[0]);
                    failed = 1;
                    snprintf(first_err, sizeof(first_err), "cannot launch %s: %s", tool_name, strerror(rc));
                    break;
                }
                pool[pslot].active = 1;
                pool[pslot].slot = (int)next;
                pool[pslot].pid = pid;
                pool[pslot].pipe_fd = fds[0];
                pool[pslot].start_ms = r2f_now_ms();
                pool[pslot].output.data = NULL;
                pool[pslot].output.len = 0;
                pool[pslot].output.cap = 0;
                next++;
                running++;
            }

            if (running == 0) break;

            struct pollfd pfds[R2F_MAX_MODULES];
            size_t pmap[R2F_MAX_MODULES];
            nfds_t nfds = 0;
            for (size_t j = 0; j < max_jobs; j++) {
                if (pool[j].active && pool[j].pipe_fd >= 0) {
                    pfds[nfds].fd = pool[j].pipe_fd;
                    pfds[nfds].events = POLLIN | POLLHUP | POLLERR;
                    pfds[nfds].revents = 0;
                    pmap[nfds] = j;
                    nfds++;
                }
            }
            if (nfds > 0) {
                (void)poll(pfds, nfds, 25);
                for (nfds_t k = 0; k < nfds; k++) {
                    if (pfds[k].revents) r2f_drain_child_pipe(&pool[pmap[k]]);
                }
            }
            int64_t now = r2f_now_ms();
            for (size_t j = 0; j < max_jobs; j++) {
                if (!pool[j].active) continue;
                int status = 0;
                pid_t w = waitpid(pool[j].pid, &status, WNOHANG);
                if (w == 0) {
                    if (now - pool[j].start_ms > R2F_CHILD_TIMEOUT_MS) {
                        kill(pool[j].pid, SIGKILL);
                        waitpid(pool[j].pid, &status, 0);
                        w = pool[j].pid;
                        if (!failed) {
                            failed = 1;
                            snprintf(first_err, sizeof(first_err), "%s timed out", tool_name);
                        }
                    } else {
                        continue;
                    }
                }
                r2f_drain_child_pipe(&pool[j]);
                if (pool[j].pipe_fd >= 0) {
                    close(pool[j].pipe_fd);
                    pool[j].pipe_fd = -1;
                }
                if (w > 0 && !failed) {
                    int exit_code = WIFEXITED(status) ? WEXITSTATUS(status) : (WIFSIGNALED(status) ? 128 + WTERMSIG(status) : 1);
                    if (exit_code != 0) {
                        failed = 1;
                        r2f_buf_append_byte(&pool[j].output, 0);
                        const char *msg = pool[j].output.data ? (const char *)pool[j].output.data : "";
                        size_t mlen = strlen(msg);
                        while (mlen > 0 && (msg[mlen - 1] == '\n' || msg[mlen - 1] == '\r' || msg[mlen - 1] == ' ')) mlen--;
                        if (mlen > 800) msg += (mlen - 800);
                        snprintf(first_err, sizeof(first_err), "%s exited %d: %.800s", tool_name, exit_code, msg);
                    }
                }
                r2f_buf_free(&pool[j].output);
                pool[j].active = 0;
                running--;
            }
        }
        if (failed) {
            r2f_set_err("%s", first_err[0] ? first_err : "external compiler failed");
            ok = 0;
        }
    }

    if (ok) {
        for (size_t i = 0; i < n; i++) {
            r2f_module *m = &r2f_sess.modules[i];
            if (!r2f_bounded_bytes(out_paths[i], R2F_MAX_OBJECT, &m->obj, &m->obj_len)) {
                ok = 0;
                break;
            }
        }
    }

    for (size_t i = 0; i < n; i++) {
        if (in_paths[i][0]) unlink(in_paths[i]);
        if (out_paths[i][0]) unlink(out_paths[i]);
    }
    rmdir(home_dir);
    rmdir(work_tmpl);
    return ok;
}

/* ---------- Closed-profile ELF64 admission (verbatim port of admit.py) ---------- */

static uint16_t r2f_rd16(const unsigned char *p) {
    return (uint16_t)((uint16_t)p[0] | ((uint16_t)p[1] << 8));
}
static uint32_t r2f_rd32(const unsigned char *p) {
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}
static uint64_t r2f_rd64(const unsigned char *p) {
    return (uint64_t)r2f_rd32(p) | ((uint64_t)r2f_rd32(p + 4) << 32);
}
static int64_t r2f_rdi64(const unsigned char *p) {
    uint64_t u = r2f_rd64(p);
    int64_t s;
    memcpy(&s, &u, sizeof(s));
    return s;
}
static void r2f_wr32be(unsigned char *p, uint32_t v) {
    p[0] = (unsigned char)(v >> 24);
    p[1] = (unsigned char)(v >> 16);
    p[2] = (unsigned char)(v >> 8);
    p[3] = (unsigned char)v;
}

typedef struct {
    uint64_t start;
    uint64_t end;
} r2f_range;

static int r2f_cmp_range(const void *a, const void *b) {
    const r2f_range *ra = (const r2f_range *)a;
    const r2f_range *rb = (const r2f_range *)b;
    if (ra->start < rb->start) return -1;
    if (ra->start > rb->start) return 1;
    if (ra->end < rb->end) return -1;
    if (ra->end > rb->end) return 1;
    return 0;
}

typedef struct {
    const char *name;
    uint32_t kind;
    uint64_t flags;
    uint64_t offset;
    uint64_t size;
    uint32_t link;
    uint32_t info;
    uint64_t align;
    uint64_t stride;
} r2f_elf_sec;

typedef struct {
    const char *name;
    uint16_t section;
    unsigned char binding;
    unsigned char kind;
} r2f_elf_sym;

static int r2f_ascii_str(const unsigned char *table, size_t table_len, uint32_t off, const char **out, const char *obj) {
    if (off >= table_len) {
        r2f_set_err("%s: ELF string offset out of range", obj);
        return 0;
    }
    size_t max_scan = table_len - off;
    if (max_scan > 1024) max_scan = 1024;
    const unsigned char *end = (const unsigned char *)memchr(table + off, 0, max_scan);
    if (!end) {
        r2f_set_err("%s: unterminated or oversized ELF name", obj);
        return 0;
    }
    for (const unsigned char *c = table + off; c < end; c++) {
        if (*c >= 0x80u) {
            r2f_set_err("%s: non-ASCII object/archive name", obj);
            return 0;
        }
    }
    *out = (const char *)(table + off);
    return 1;
}

static int r2f_check_strtab(const unsigned char *data, size_t len, uint64_t off, uint64_t size, const char *obj) {
    if (size < 1 || off > len || size > len - off) {
        r2f_set_err("%s: invalid ELF string table", obj);
        return 0;
    }
    if (data[off] != 0 || data[off + size - 1] != 0) {
        r2f_set_err("%s: invalid ELF string table", obj);
        return 0;
    }
    return 1;
}

static int r2f_allowed_section(const r2f_elf_sec *s) {
    int plain = (s->link == 0 && s->info == 0 && s->stride == 0);
    if (strcmp(s->name, ".text") == 0) return s->kind == 1 && s->flags == 6 && s->size > 0 && plain;
    if (strcmp(s->name, ".eh_frame") == 0) return (s->kind == 1 || s->kind == 0x70000001u) && s->flags == 2 && s->size > 0 && plain;
    if (strcmp(s->name, ".data") == 0) return s->kind == 1 && s->flags == 3 && s->size == 0 && plain;
    if (strcmp(s->name, ".bss") == 0) return s->kind == 8 && s->flags == 3 && s->size == 0 && plain;
    if (strcmp(s->name, ".note.GNU-stack") == 0) return s->kind == 1 && s->flags == 0 && s->size == 0 && plain;
    if (strcmp(s->name, ".symtab") == 0) return s->kind == 2 && s->flags == 0;
    if (strcmp(s->name, ".strtab") == 0 || strcmp(s->name, ".shstrtab") == 0) return s->kind == 3 && s->flags == 0 && plain;
    if (strcmp(s->name, ".comment") == 0) return s->kind == 1 && ((s->flags == 0 && s->stride == 0) || (s->flags == 0x30 && s->stride == 1)) && s->link == 0 && s->info == 0;
    if (strcmp(s->name, ".llvm_addrsig") == 0) return s->kind == 0x6FFF4C03u && s->flags == 0x80000000u && s->size == 0 && s->info == 0 && s->stride == 0;
    if (strncmp(s->name, ".debug_", 7) == 0) return s->kind == 1 && ((s->flags == 0 && s->stride == 0) || (s->flags == 0x30 && s->stride == 1)) && s->link == 0 && s->info == 0;
    if (strcmp(s->name, ".rela.text") == 0 || strcmp(s->name, ".rela.eh_frame") == 0 || strncmp(s->name, ".rela.debug_", 12) == 0) return s->kind == 4 && s->flags == 0x40;
    return 0;
}

static int r2f_admit_single_elf(const unsigned char *data, size_t len, const char *obj_name,
                                char actual_exports[R2F_MAX_SYMBOLS_PER_ROLE][R2F_MAX_SYMBOL_LEN + 1], size_t *out_exp_count,
                                char actual_imports[R2F_MAX_SYMBOLS_PER_ROLE][R2F_MAX_SYMBOL_LEN + 1], size_t *out_imp_count) {
    static const unsigned char elf_magic[7] = { 0x7f, 'E', 'L', 'F', 2, 1, 1 };
    static const unsigned char zeros8[8] = { 0 };
    *out_exp_count = 0;
    *out_imp_count = 0;
    if (len < 64 || len > R2F_MAX_OBJECT || memcmp(data, elf_magic, 7) != 0 ||
        (data[7] != 0 && data[7] != 3) || memcmp(data + 8, zeros8, 8) != 0) {
        r2f_set_err("%s: expected bounded Linux/SysV little-endian ELF64", obj_name);
        return 0;
    }
    uint16_t e_type = r2f_rd16(data + 16);
    uint16_t e_machine = r2f_rd16(data + 18);
    uint32_t e_version = r2f_rd32(data + 20);
    uint64_t e_entry = r2f_rd64(data + 24);
    uint64_t e_phoff = r2f_rd64(data + 32);
    uint64_t e_shoff = r2f_rd64(data + 40);
    uint32_t e_flags = r2f_rd32(data + 48);
    uint16_t e_ehsize = r2f_rd16(data + 52);
    uint16_t e_phentsize = r2f_rd16(data + 54);
    uint16_t e_phnum = r2f_rd16(data + 56);
    uint16_t e_shentsize = r2f_rd16(data + 58);
    uint16_t e_shnum = r2f_rd16(data + 60);
    uint16_t e_shstrndx = r2f_rd16(data + 62);
    if (e_type != 1 || e_machine != 62 || e_version != 1 || e_entry != 0 || e_phoff != 0 ||
        e_flags != 0 || e_ehsize != 64 || e_phentsize != 0 || e_phnum != 0 || e_shentsize != 64) {
        r2f_set_err("%s: expected x86-64 relocatable object with no entrypoint or program headers", obj_name);
        return 0;
    }
    if (e_shstrndx == 0 || e_shstrndx >= e_shnum || e_shnum > R2F_MAX_SECTIONS ||
        (e_shoff % 8) != 0 || e_shoff < 64 || (uint64_t)e_shnum * 64u > len || e_shoff > len - (uint64_t)e_shnum * 64u) {
        r2f_set_err("%s: invalid ELF section table", obj_name);
        return 0;
    }

    r2f_elf_sec secs[R2F_MAX_SECTIONS];
    r2f_range occ[R2F_MAX_SECTIONS + 2];
    size_t occ_n = 0;
    occ[occ_n++] = (r2f_range){ 0, 64 };
    occ[occ_n++] = (r2f_range){ e_shoff, e_shoff + (uint64_t)e_shnum * 64u };

    const unsigned char *sh0 = data + e_shoff;
    for (int z = 0; z < 64; z++) {
        if (sh0[z] != 0) {
            r2f_set_err("%s: invalid ELF null section", obj_name);
            return 0;
        }
    }
    memset(&secs[0], 0, sizeof(secs[0]));
    secs[0].name = "";

    for (uint16_t i = 1; i < e_shnum; i++) {
        const unsigned char *row = data + e_shoff + (uint64_t)i * 64u;
        uint32_t kind = r2f_rd32(row + 4);
        uint64_t flags = r2f_rd64(row + 8);
        uint64_t addr = r2f_rd64(row + 16);
        uint64_t offset = r2f_rd64(row + 24);
        uint64_t size = r2f_rd64(row + 32);
        uint32_t link = r2f_rd32(row + 40);
        uint32_t info = r2f_rd32(row + 44);
        uint64_t align = r2f_rd64(row + 48);
        uint64_t stride = r2f_rd64(row + 56);
        if (addr != 0 || offset < 64 || offset > len || link >= e_shnum ||
            (align != 0 && (align & (align - 1)) != 0) ||
            (kind != 8 && size > len - offset)) {
            r2f_set_err("%s: invalid ELF section range or attributes", obj_name);
            return 0;
        }
        if (kind != 8 && size > 0) {
            occ[occ_n++] = (r2f_range){ offset, offset + size };
        }
        secs[i].kind = kind;
        secs[i].flags = flags;
        secs[i].offset = offset;
        secs[i].size = size;
        secs[i].link = link;
        secs[i].info = info;
        secs[i].align = align;
        secs[i].stride = stride;
    }
    qsort(occ, occ_n, sizeof(r2f_range), r2f_cmp_range);
    for (size_t i = 1; i < occ_n; i++) {
        if (occ[i - 1].end > occ[i].start) {
            r2f_set_err("%s: overlapping ELF sections/headers", obj_name);
            return 0;
        }
    }
    if (secs[e_shstrndx].kind != 3 || !r2f_check_strtab(data, len, secs[e_shstrndx].offset, secs[e_shstrndx].size, obj_name)) {
        return 0;
    }
    const unsigned char *shnames = data + secs[e_shstrndx].offset;
    size_t shnames_len = (size_t)secs[e_shstrndx].size;
    int has_text = 0, has_symtab = 0, has_stack = 0;
    int symidx = -1;
    for (uint16_t i = 1; i < e_shnum; i++) {
        uint32_t name_off = r2f_rd32(data + e_shoff + (uint64_t)i * 64u);
        if (!r2f_ascii_str(shnames, shnames_len, name_off, &secs[i].name, obj_name)) return 0;
        for (uint16_t prev = 0; prev < i; prev++) {
            if (strcmp(secs[prev].name, secs[i].name) == 0) {
                r2f_set_err("%s: duplicate ELF section name", obj_name);
                return 0;
            }
        }
        if (!r2f_allowed_section(&secs[i])) {
            r2f_set_err("%s: forbidden or unsupported ELF section: '%s'", obj_name, secs[i].name);
            return 0;
        }
        if (strcmp(secs[i].name, ".text") == 0) has_text = 1;
        if (strcmp(secs[i].name, ".symtab") == 0) { has_symtab = 1; symidx = (int)i; }
        if (strcmp(secs[i].name, ".note.GNU-stack") == 0) has_stack = 1;
    }
    if (strcmp(secs[e_shstrndx].name, ".strtab") != 0 && strcmp(secs[e_shstrndx].name, ".shstrtab") != 0) {
        r2f_set_err("%s: unexpected ELF section-name table", obj_name);
        return 0;
    }
    if (!has_text || !has_symtab || !has_stack) {
        r2f_set_err("%s: missing code, symbol table or non-executable stack note", obj_name);
        return 0;
    }

    const r2f_elf_sec *symsec = &secs[symidx];
    size_t sym_count = (size_t)(symsec->size / 24u);
    if (symsec->stride != 24 || (symsec->size % 24) != 0 || symsec->info == 0 ||
        symsec->info >= sym_count || sym_count > R2F_MAX_SYMS ||
        strcmp(secs[symsec->link].name, ".strtab") != 0) {
        r2f_set_err("%s: invalid ELF symbol table", obj_name);
        return 0;
    }
    const r2f_elf_sec *strsec = &secs[symsec->link];
    if (!r2f_check_strtab(data, len, strsec->offset, strsec->size, obj_name)) return 0;
    const unsigned char *strtab = data + strsec->offset;
    size_t strtab_len = (size_t)strsec->size;

    r2f_elf_sym syms[R2F_MAX_SYMS];
    r2f_range intervals[R2F_MAX_SYMS];
    size_t interval_n = 0;

    for (size_t i = 0; i < sym_count; i++) {
        const unsigned char *rec = data + symsec->offset + i * 24u;
        uint32_t st_name = r2f_rd32(rec);
        unsigned char st_info = rec[4];
        unsigned char st_other = rec[5];
        uint16_t st_shndx = r2f_rd16(rec + 6);
        uint64_t st_value = r2f_rd64(rec + 8);
        uint64_t st_size = r2f_rd64(rec + 16);
        const char *sname = NULL;
        if (!r2f_ascii_str(strtab, strtab_len, st_name, &sname, obj_name)) return 0;
        unsigned char binding = st_info >> 4;
        unsigned char kind = st_info & 0xFu;
        syms[i] = (r2f_elf_sym){ sname, st_shndx, binding, kind };
        if (st_other != 0 || ((binding == 0) != (i < symsec->info))) {
            r2f_set_err("%s: non-default ELF visibility or invalid local symbol boundary", obj_name);
            return 0;
        }
        if (i == 0) {
            for (int z = 0; z < 24; z++) {
                if (rec[z] != 0) {
                    r2f_set_err("%s: invalid ELF null symbol", obj_name);
                    return 0;
                }
            }
        } else if (binding == 0) {
            int ok_sec = (kind == 3 && sname[0] == '\0' && st_shndx > 0 && st_shndx < e_shnum);
            int ok_file = (kind == 4 && sname[0] != '\0' && st_shndx == 0xFFF1u);
            if (st_size != 0 || st_value != 0 || (!ok_sec && !ok_file)) {
                r2f_set_err("%s: unexpected ELF local non-metadata symbol: '%s'", obj_name, sname);
                return 0;
            }
        } else {
            if (binding != 1 || !r2f_external_symbol(sname)) {
                r2f_set_err("%s: forbidden ELF global symbol: '%s'", obj_name, sname);
                return 0;
            }
            for (size_t e = 0; e < *out_exp_count; e++) {
                if (strcmp(actual_exports[e], sname) == 0) {
                    r2f_set_err("%s: duplicate ELF symbol: %s", obj_name, sname);
                    return 0;
                }
            }
            for (size_t im = 0; im < *out_imp_count; im++) {
                if (strcmp(actual_imports[im], sname) == 0) {
                    r2f_set_err("%s: duplicate ELF symbol: %s", obj_name, sname);
                    return 0;
                }
            }
            if (st_shndx == 0) {
                if ((kind != 0 && kind != 2) || st_value != 0 || st_size != 0) {
                    r2f_set_err("%s: non-function ELF import: %s", obj_name, sname);
                    return 0;
                }
                if (*out_imp_count >= R2F_MAX_SYMBOLS_PER_ROLE) {
                    r2f_set_err("%s: too many ELF imports", obj_name);
                    return 0;
                }
                snprintf(actual_imports[(*out_imp_count)++], R2F_MAX_SYMBOL_LEN + 1, "%s", sname);
            } else {
                if (kind != 2 || st_shndx >= e_shnum || strcmp(secs[st_shndx].name, ".text") != 0 ||
                    st_size == 0 || st_value > secs[st_shndx].size || st_size > secs[st_shndx].size - st_value) {
                    r2f_set_err("%s: non-function ELF export: %s", obj_name, sname);
                    return 0;
                }
                if (*out_exp_count >= R2F_MAX_SYMBOLS_PER_ROLE) {
                    r2f_set_err("%s: too many ELF exports", obj_name);
                    return 0;
                }
                intervals[interval_n++] = (r2f_range){ st_value, st_value + st_size };
                snprintf(actual_exports[(*out_exp_count)++], R2F_MAX_SYMBOL_LEN + 1, "%s", sname);
            }
        }
    }
    qsort(intervals, interval_n, sizeof(r2f_range), r2f_cmp_range);
    for (size_t i = 1; i < interval_n; i++) {
        if (intervals[i - 1].end > intervals[i].start) {
            r2f_set_err("%s: overlapping ELF export spans", obj_name);
            return 0;
        }
    }

    unsigned char ref_imp[R2F_MAX_SYMBOLS_PER_ROLE] = {0};
    for (uint16_t si = 1; si < e_shnum; si++) {
        const r2f_elf_sec *rel = &secs[si];
        if (strcmp(rel->name, ".llvm_addrsig") == 0) {
            if (rel->link != 0 && rel->link != (uint32_t)symidx) {
                r2f_set_err("%s: invalid LLVM address-significance symbol table", obj_name);
                return 0;
            }
        }
        if (rel->kind != 4) continue;
        if (rel->stride != 24 || rel->size == 0 || rel->size > (uint64_t)R2F_MAX_RELAS * 24u ||
            (rel->size % 24) != 0 || rel->link != (uint32_t)symidx || rel->info == 0 || rel->info >= e_shnum) {
            r2f_set_err("%s: invalid ELF relocation table", obj_name);
            return 0;
        }
        const r2f_elf_sec *target = &secs[rel->info];
        if (strncmp(rel->name, ".rela", 5) != 0 || strcmp(rel->name + 5, target->name) != 0) {
            r2f_set_err("%s: ELF relocation section has the wrong target", obj_name);
            return 0;
        }
        size_t rc = (size_t)(rel->size / 24u);
        r2f_range rr[R2F_MAX_RELAS];
        for (size_t ri = 0; ri < rc; ri++) {
            const unsigned char *rec = data + rel->offset + ri * 24u;
            uint64_t r_off = r2f_rd64(rec);
            uint64_t r_info = r2f_rd64(rec + 8);
            int64_t r_addend = r2f_rdi64(rec + 16);
            uint64_t sidx = r_info >> 32;
            uint32_t rkind = (uint32_t)(r_info & 0xFFFFFFFFu);
            uint64_t width = (rkind == 1) ? 8 : (rkind == 2 || rkind == 4 || rkind == 10 || rkind == 11) ? 4 : 0;
            if (sidx == 0 || sidx >= sym_count || width == 0 || width > target->size || r_off > target->size - width) {
                r2f_set_err("%s: unsupported or out-of-range ELF relocation", obj_name);
                return 0;
            }
            rr[ri] = (r2f_range){ r_off, r_off + width };
            const r2f_elf_sym *sym = &syms[sidx];
            if (strcmp(target->name, ".text") == 0) {
                int is_imp = (sym->section == 0);
                int is_intra = (sym->section == rel->info && sym->kind == 2);
                int in_span = 0;
                for (size_t k = 0; k < interval_n; k++) {
                    if (intervals[k].start < r_off && r_off + width <= intervals[k].end) { in_span = 1; break; }
                }
                unsigned char op = r_off > 0 ? data[target->offset + r_off - 1] : 0;
                if (sym->binding != 1 || (!is_imp && !is_intra) || (rkind != 2 && rkind != 4) ||
                    r_addend != -4 || !in_span || (op != 0xE8u && op != 0xE9u)) {
                    r2f_set_err("%s: unexpected ELF code relocation: need a direct function import or intra-module export", obj_name);
                    return 0;
                }
                if (is_imp) {
                    for (size_t im = 0; im < *out_imp_count; im++) {
                        if (strcmp(actual_imports[im], sym->name) == 0) { ref_imp[im] = 1; break; }
                    }
                }
            } else if (strcmp(target->name, ".eh_frame") == 0) {
                if (sym->binding != 0 || sym->kind != 3 || rkind != 2 || sym->section >= e_shnum ||
                    strcmp(secs[sym->section].name, ".text") != 0 || r_addend < 0 ||
                    (uint64_t)r_addend >= secs[sym->section].size) {
                    r2f_set_err("%s: unexpected ELF unwind reference", obj_name);
                    return 0;
                }
            } else {
                if (strncmp(target->name, ".debug_", 7) != 0 || sym->binding != 0 || sym->kind != 3 ||
                    (rkind != 1 && rkind != 2 && rkind != 10 && rkind != 11)) {
                    r2f_set_err("%s: ELF debug reference must point to a local section", obj_name);
                    return 0;
                }
            }
        }
        qsort(rr, rc, sizeof(r2f_range), r2f_cmp_range);
        for (size_t ri = 1; ri < rc; ri++) {
            if (rr[ri - 1].end > rr[ri].start) {
                r2f_set_err("%s: overlapping ELF relocations", obj_name);
                return 0;
            }
        }
    }
    for (size_t im = 0; im < *out_imp_count; im++) {
        if (!ref_imp[im]) {
            r2f_set_err("%s: ELF undefined symbols must exactly match direct code relocations", obj_name);
            return 0;
        }
    }
    return 1;
}

static int r2f_cmp_cstr_slot(const void *a, const void *b) {
    return strcmp((const char *)a, (const char *)b);
}

static int r2f_check_all_objects(void) {
    size_t total = 0;
    char actual_exp[R2F_MAX_MODULES][R2F_MAX_SYMBOLS_PER_ROLE][R2F_MAX_SYMBOL_LEN + 1];
    size_t actual_exp_n[R2F_MAX_MODULES];
    char actual_imp[R2F_MAX_MODULES][R2F_MAX_SYMBOLS_PER_ROLE][R2F_MAX_SYMBOL_LEN + 1];
    size_t actual_imp_n[R2F_MAX_MODULES];

    for (size_t i = 0; i < r2f_sess.module_count; i++) {
        r2f_module *m = &r2f_sess.modules[i];
        if (!m->obj || m->obj_len > R2F_MAX_OBJECT || m->obj_len > R2F_MAX_ARCHIVE - total) {
            r2f_set_err("runtime object set is too large");
            return 0;
        }
        total += m->obj_len;
        if (!r2f_admit_single_elf(m->obj, m->obj_len, m->obj_name,
                                  actual_exp[i], &actual_exp_n[i],
                                  actual_imp[i], &actual_imp_n[i])) {
            return 0;
        }
        qsort(actual_exp[i], actual_exp_n[i], R2F_MAX_SYMBOL_LEN + 1, r2f_cmp_cstr_slot);
        qsort(actual_imp[i], actual_imp_n[i], R2F_MAX_SYMBOL_LEN + 1, r2f_cmp_cstr_slot);
        for (size_t e = 0; e < actual_exp_n[i]; e++) {
            for (size_t prev = 0; prev < i; prev++) {
                for (size_t pe = 0; pe < actual_exp_n[prev]; pe++) {
                    if (strcmp(actual_exp[prev][pe], actual_exp[i][e]) == 0) {
                        r2f_set_err("duplicate actual ELF export: %s", actual_exp[i][e]);
                        return 0;
                    }
                }
            }
        }
        r2f_sha256_hex(m->obj, m->obj_len, m->obj_sha256);
    }

    for (size_t i = 0; i < r2f_sess.module_count; i++) {
        r2f_module *m = &r2f_sess.modules[i];
        memset(m->actual_deps, 0, sizeof(m->actual_deps));
        for (size_t im = 0; im < actual_imp_n[i]; im++) {
            int found = -1;
            for (size_t p = 0; p < r2f_sess.module_count; p++) {
                for (size_t pe = 0; pe < actual_exp_n[p]; pe++) {
                    if (strcmp(actual_exp[p][pe], actual_imp[i][im]) == 0) { found = (int)p; break; }
                }
                if (found >= 0) break;
            }
            if (found < 0) {
                r2f_set_err("%s: unresolved actual ELF imports: %s", m->obj_name, actual_imp[i][im]);
                return 0;
            }
            m->actual_deps[found] = 1;
        }
    }
    if (!r2f_check_acyclic(1)) return 0;

    for (size_t i = 0; i < r2f_sess.module_count; i++) {
        r2f_module *m = &r2f_sess.modules[i];
        if (actual_exp_n[i] != m->export_count) {
            r2f_set_err("%s: exports differ", m->obj_name);
            return 0;
        }
        for (size_t e = 0; e < m->export_count; e++) {
            if (strcmp(actual_exp[i][e], m->exports[e].name) != 0) {
                r2f_set_err("%s: exports differ", m->obj_name);
                return 0;
            }
        }
        /* Every actual ELF import must already be declared. Declared imports
         * removed by dead-branch folding or optimization are pruned so the
         * effective plan matches runtime_library.py verbatim. */
        for (size_t a = 0; a < actual_imp_n[i]; a++) {
            int declared = 0;
            for (size_t im = 0; im < m->import_count; im++) {
                if (strcmp(actual_imp[i][a], m->imports[im].name) == 0) { declared = 1; break; }
            }
            if (!declared) {
                r2f_set_err("%s: imports differ", m->obj_name);
                return 0;
            }
        }
        size_t kept = 0;
        memset(m->deps, 0, sizeof(m->deps));
        for (size_t im = 0; im < m->import_count; im++) {
            int used = 0;
            for (size_t a = 0; a < actual_imp_n[i]; a++) {
                if (strcmp(actual_imp[i][a], m->imports[im].name) == 0) { used = 1; break; }
            }
            if (used) {
                if (kept != im) m->imports[kept] = m->imports[im];
                m->deps[m->imports[kept].provider_idx] = 1;
                kept++;
            }
        }
        m->import_count = kept;
        if (actual_imp_n[i] != m->import_count) {
            r2f_set_err("%s: imports differ", m->obj_name);
            return 0;
        }
        for (size_t im = 0; im < m->import_count; im++) {
            if (strcmp(actual_imp[i][im], m->imports[im].name) != 0) {
                r2f_set_err("%s: imports differ", m->obj_name);
                return 0;
            }
        }
        if (memcmp(m->actual_deps, m->deps, r2f_sess.module_count) != 0) {
            r2f_set_err("actual dependency graph differs from plan");
            return 0;
        }
    }
    return 1;
}

/* ---------- Deterministic GNU archive writer & verifier ---------- */

static void r2f_format_ar_header(char hdr[60], const char *name, const char *mode, size_t size) {
    memset(hdr, ' ', 60);
    size_t nlen = strlen(name);
    memcpy(hdr, name, nlen);
    hdr[16] = '0';
    hdr[28] = '0';
    hdr[34] = '0';
    memcpy(hdr + 40, mode, strlen(mode));
    char sz[16];
    int slen = snprintf(sz, sizeof(sz), "%zu", size);
    memcpy(hdr + 48, sz, (size_t)slen);
    hdr[58] = '`';
    hdr[59] = '\n';
}

static int r2f_build_archive(r2f_buf *out) {
    r2f_buf strings = {0};
    uint32_t total_syms = 0;
    for (size_t i = 0; i < r2f_sess.module_count; i++) {
        const r2f_module *m = &r2f_sess.modules[i];
        for (size_t e = 0; e < m->export_count; e++) {
            if (!r2f_buf_append(&strings, m->exports[e].name, strlen(m->exports[e].name) + 1)) {
                r2f_buf_free(&strings);
                r2f_set_err("out of memory");
                return 0;
            }
            total_syms++;
        }
    }
    size_t index_size = 4u + 4u * (size_t)total_syms + strings.len;
    if (index_size % 2u) {
        if (!r2f_buf_append_byte(&strings, 0)) {
            r2f_buf_free(&strings);
            r2f_set_err("out of memory");
            return 0;
        }
        index_size++;
    }
    uint64_t pos = 8u + 60u + (uint64_t)index_size;
    uint32_t offsets[R2F_MAX_MODULES * R2F_MAX_SYMBOLS_PER_ROLE];
    size_t oi = 0;
    for (size_t i = 0; i < r2f_sess.module_count; i++) {
        const r2f_module *m = &r2f_sess.modules[i];
        for (size_t e = 0; e < m->export_count; e++) offsets[oi++] = (uint32_t)pos;
        pos += 60u + m->obj_len + (m->obj_len % 2u);
    }
    if (pos > R2F_MAX_ARCHIVE) {
        r2f_buf_free(&strings);
        r2f_set_err("runtime archive is too large");
        return 0;
    }
    char hdr[60];
    unsigned char idx_be[4];
    r2f_buf_reserve(out, (size_t)pos);
    int ok = r2f_buf_append(out, "!<arch>\n", 8);
    r2f_format_ar_header(hdr, "/", "0", index_size);
    ok = ok && r2f_buf_append(out, hdr, 60);
    r2f_wr32be(idx_be, total_syms);
    ok = ok && r2f_buf_append(out, idx_be, 4);
    for (size_t k = 0; k < oi; k++) {
        r2f_wr32be(idx_be, offsets[k]);
        ok = ok && r2f_buf_append(out, idx_be, 4);
    }
    ok = ok && r2f_buf_append(out, strings.data, strings.len);
    for (size_t i = 0; i < r2f_sess.module_count && ok; i++) {
        const r2f_module *m = &r2f_sess.modules[i];
        char mname[32];
        snprintf(mname, sizeof(mname), "%s/", m->obj_name);
        r2f_format_ar_header(hdr, mname, "644", m->obj_len);
        ok = ok && r2f_buf_append(out, hdr, 60);
        ok = ok && r2f_buf_append(out, m->obj, m->obj_len);
        if (m->obj_len % 2u) ok = ok && r2f_buf_append_byte(out, '\n');
    }
    r2f_buf_free(&strings);
    if (!ok) r2f_set_err("out of memory");
    return ok;
}

static int r2f_verify_archive(const unsigned char *data, size_t len) {
    if (len < 8 || len > R2F_MAX_ARCHIVE || memcmp(data, "!<arch>\n", 8) != 0) {
        r2f_set_err("need a bounded GNU regular static archive");
        return 0;
    }
    size_t total_syms = 0;
    for (size_t i = 0; i < r2f_sess.module_count; i++) total_syms += r2f_sess.modules[i].export_count;
    size_t pos = 8;
    size_t member_idx = 0;
    const unsigned char *idx_body = NULL;
    size_t idx_len = 0;
    size_t member_offsets[R2F_MAX_MODULES] = {0};

    while (pos < len) {
        if (len - pos < 60) {
            r2f_set_err("truncated archive member header");
            return 0;
        }
        const unsigned char *hdr = data + pos;
        if (hdr[58] != '`' || hdr[59] != '\n' ||
            memcmp(hdr + 16, "0           ", 12) != 0 ||
            memcmp(hdr + 28, "0     ", 6) != 0 ||
            memcmp(hdr + 34, "0     ", 6) != 0) {
            r2f_set_err("non-deterministic or invalid GNU archive header");
            return 0;
        }
        char szbuf[11];
        memcpy(szbuf, hdr + 48, 10);
        szbuf[10] = '\0';
        size_t sl = 10;
        while (sl > 0 && szbuf[sl - 1] == ' ') szbuf[--sl] = '\0';
        if (sl == 0) {
            r2f_set_err("non-deterministic or invalid GNU archive header");
            return 0;
        }
        for (size_t k = 0; k < sl; k++) {
            if (szbuf[k] < '0' || szbuf[k] > '9') {
                r2f_set_err("non-deterministic or invalid GNU archive header");
                return 0;
            }
        }
        size_t msize = (size_t)strtoull(szbuf, NULL, 10);
        size_t start = pos + 60;
        if (msize > len - start) {
            r2f_set_err("archive member out of range");
            return 0;
        }
        size_t end = start + msize;
        char namebuf[17];
        memcpy(namebuf, hdr, 16);
        namebuf[16] = '\0';
        size_t nl = 16;
        while (nl > 0 && namebuf[nl - 1] == ' ') namebuf[--nl] = '\0';

        if (pos == 8) {
            uint32_t be_n = 0;
            if (msize >= 4u) {
                be_n = ((uint32_t)data[start] << 24) | ((uint32_t)data[start + 1] << 16) |
                       ((uint32_t)data[start + 2] << 8) | (uint32_t)data[start + 3];
            }
            if (strcmp(namebuf, "/") != 0 || memcmp(hdr + 40, "0       ", 8) != 0 ||
                msize < 4u + total_syms * 4u || be_n != (uint32_t)total_syms) {
                r2f_set_err("invalid GNU archive symbol index");
                return 0;
            }
            idx_body = data + start;
            idx_len = msize;
        } else {
            if (member_idx >= r2f_sess.module_count || nl < 2 || namebuf[nl - 1] != '/' ||
                memcmp(hdr + 40, "644     ", 8) != 0) {
                r2f_set_err("invalid GNU archive member form");
                return 0;
            }
            namebuf[nl - 1] = '\0';
            const r2f_module *m = &r2f_sess.modules[member_idx];
            if (strcmp(namebuf, m->obj_name) != 0 || msize != m->obj_len ||
                memcmp(data + start, m->obj, msize) != 0) {
                r2f_set_err("unexpected, duplicate or changed archive member");
                return 0;
            }
            member_offsets[member_idx++] = pos;
        }
        if (end % 2u) {
            if (end >= len || data[end] != '\n') {
                r2f_set_err("invalid GNU archive member pad");
                return 0;
            }
            pos = end + 1;
        } else {
            pos = end;
        }
    }
    if (pos != len || member_idx != r2f_sess.module_count || !idx_body) {
        r2f_set_err("archive member order or set differs from plan");
        return 0;
    }
    size_t sp = 4u + total_syms * 4u;
    size_t sym_pos = 0;
    for (size_t i = 0; i < r2f_sess.module_count; i++) {
        const r2f_module *m = &r2f_sess.modules[i];
        for (size_t e = 0; e < m->export_count; e++) {
            uint32_t off = ((uint32_t)idx_body[4 + sym_pos * 4] << 24) |
                           ((uint32_t)idx_body[5 + sym_pos * 4] << 16) |
                           ((uint32_t)idx_body[6 + sym_pos * 4] << 8) |
                           (uint32_t)idx_body[7 + sym_pos * 4];
            size_t slen = strlen(m->exports[e].name);
            if (sp + slen >= idx_len || memcmp(idx_body + sp, m->exports[e].name, slen + 1) != 0 ||
                off != (uint32_t)member_offsets[i]) {
                r2f_set_err("GNU archive symbol index routes to the wrong member");
                return 0;
            }
            sp += slen + 1;
            sym_pos++;
        }
    }
    while (sp < idx_len) {
        if (idx_body[sp++] != 0) {
            r2f_set_err("invalid GNU archive index names");
            return 0;
        }
    }
    return 1;
}

/* ---------- Atomic no-clobber publication ---------- */

static int r2f_publish_bytes(const unsigned char *payload, size_t payload_len, size_t limit,
                             int is_archive, char out_sha256[65]) {
    size_t plen = strlen(r2f_sess.output_parent);
    char stage[4128];
    if (plen + 24 >= sizeof(stage)) {
        r2f_set_err("output path is too long");
        return 0;
    }
    snprintf(stage, sizeof(stage), "%s%s.r2f-stage-XXXXXX",
             r2f_sess.output_parent, r2f_sess.output_parent[plen - 1] == '/' ? "" : "/");
    if (!mkdtemp(stage)) {
        r2f_set_err("cannot create staging directory: %s", strerror(errno));
        return 0;
    }
    char candidate[4160];
    snprintf(candidate, sizeof(candidate), "%s/candidate", stage);
    int ok = 0;
    int fd = open(candidate, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, 0666);
    if (fd < 0) {
        r2f_set_err("cannot create candidate: %s", strerror(errno));
        rmdir(stage);
        return 0;
    }
    size_t off = 0;
    while (off < payload_len) {
        size_t chunk = payload_len - off > (1u << 20) ? (1u << 20) : (payload_len - off);
        ssize_t w = write(fd, payload + off, chunk);
        if (w < 0 && errno == EINTR) continue;
        if (w <= 0) {
            r2f_set_err("write failed: %s", w == 0 ? "short write" : strerror(errno));
            close(fd);
            goto cleanup;
        }
        off += (size_t)w;
    }
    if (fsync(fd) != 0) {
        r2f_set_err("fsync failed: %s", strerror(errno));
        close(fd);
        goto cleanup;
    }
    if (close(fd) != 0) {
        r2f_set_err("close failed: %s", strerror(errno));
        goto cleanup;
    }
    unsigned char *staged = NULL;
    size_t staged_len = 0;
    if (!r2f_bounded_bytes(candidate, limit, &staged, &staged_len)) goto cleanup;
    if (is_archive) {
        if (!r2f_verify_archive(staged, staged_len)) { free(staged); goto cleanup; }
    } else {
        if (staged_len != payload_len || memcmp(staged, payload, payload_len) != 0) {
            r2f_set_err("staged standalone object changed after admission");
            free(staged);
            goto cleanup;
        }
    }
    r2f_sha256_hex(staged, staged_len, out_sha256);
    free(staged);
    if (linkat(AT_FDCWD, candidate, AT_FDCWD, r2f_sess.output_path, 0) != 0) {
        if (errno == EEXIST) {
            r2f_set_err("output already exists: %s", r2f_sess.output_base);
        } else {
            r2f_set_err("link failed: %s", strerror(errno));
        }
        goto cleanup;
    }
    ok = 1;
cleanup:
    unlink(candidate);
    rmdir(stage);
    return ok;
}

/* ---------- Exact deterministic JSON report ---------- */

static int r2f_format_plan_json(r2f_buf *out) {
    int ok = r2f_buf_append_str(out, "{\"modules\":[");
    for (size_t i = 0; i < r2f_sess.module_count && ok; i++) {
        const r2f_module *m = &r2f_sess.modules[i];
        if (i > 0) ok = ok && r2f_buf_append_byte(out, ',');
        ok = ok && r2f_buf_append_str(out, "{\"exports\":{");
        for (size_t e = 0; e < m->export_count && ok; e++) {
            if (e > 0) ok = ok && r2f_buf_append_byte(out, ',');
            ok = ok && r2f_buf_append_byte(out, '"') &&
                 r2f_buf_append_str(out, m->exports[e].name) &&
                 r2f_buf_append_str(out, "\":\"") &&
                 r2f_buf_append_str(out, m->exports[e].abi) &&
                 r2f_buf_append_byte(out, '"');
        }
        ok = ok && r2f_buf_append_str(out, "},\"imports\":{");
        for (size_t im = 0; im < m->import_count && ok; im++) {
            if (im > 0) ok = ok && r2f_buf_append_byte(out, ',');
            const char *prov = r2f_sess.modules[m->imports[im].provider_idx].obj_name;
            ok = ok && r2f_buf_append_byte(out, '"') &&
                 r2f_buf_append_str(out, m->imports[im].name) &&
                 r2f_buf_append_str(out, "\":{\"abi\":\"") &&
                 r2f_buf_append_str(out, m->imports[im].abi) &&
                 r2f_buf_append_str(out, "\",\"provider\":\"") &&
                 r2f_buf_append_str(out, prov) &&
                 r2f_buf_append_str(out, "\"}");
        }
        ok = ok && r2f_buf_append_str(out, "},\"object\":\"") &&
             r2f_buf_append_str(out, m->obj_name) &&
             r2f_buf_append_str(out, "\"}");
    }
    ok = ok && r2f_buf_append_str(out, "],\"schema\":\"" R2F_PLAN_SCHEMA "\",\"target\":\"" R2F_TARGET "\"}");
    return ok;
}

static int r2f_print_report(const r2f_buf *plan_json, const char plan_sha[65], const char out_sha[65]) {
    r2f_buf out = {0};
    int ok = r2f_buf_append_str(&out, "{\"plan\":") &&
             r2f_buf_append(&out, plan_json->data, plan_json->len) &&
             r2f_buf_append_str(&out, ",\"receipt\":{\"") &&
             r2f_buf_append_str(&out, r2f_sess.output_is_obj ? "object_sha256" : "archive_sha256") &&
             r2f_buf_append_str(&out, "\":\"") &&
             r2f_buf_append_str(&out, out_sha) &&
             r2f_buf_append_str(&out, "\",\"objects\":[");
    for (size_t i = 0; i < r2f_sess.module_count && ok; i++) {
        const r2f_module *m = &r2f_sess.modules[i];
        if (i > 0) ok = ok && r2f_buf_append_byte(&out, ',');
        ok = ok && r2f_buf_append_str(&out, "{\"dependencies\":[");
        size_t dc = 0;
        for (size_t d = 0; d < r2f_sess.module_count && ok; d++) {
            if (!m->actual_deps[d]) continue;
            if (dc > 0) ok = ok && r2f_buf_append_byte(&out, ',');
            ok = ok && r2f_buf_append_byte(&out, '"') &&
                 r2f_buf_append_str(&out, r2f_sess.modules[d].obj_name) &&
                 r2f_buf_append_byte(&out, '"');
            dc++;
        }
        ok = ok && r2f_buf_append_str(&out, "],\"object\":\"") &&
             r2f_buf_append_str(&out, m->obj_name) &&
             r2f_buf_append_str(&out, "\",\"sha256\":\"") &&
             r2f_buf_append_str(&out, m->obj_sha256) &&
             r2f_buf_append_str(&out, "\"}");
    }
    ok = ok && r2f_buf_append_str(&out, "],\"plan_sha256\":\"") &&
         r2f_buf_append_str(&out, plan_sha) &&
         r2f_buf_append_str(&out, "\",\"schema\":\"" R2F_RECEIPT_SCHEMA "\",\"target\":\"" R2F_TARGET "\"}}\n");
    if (!ok) {
        r2f_set_err("out of memory formatting report");
    } else if (fwrite(out.data, 1, out.len, stdout) != out.len || fflush(stdout) != 0) {
        /* The artifact is already published; only the receipt was lost. */
        r2f_set_err("cannot write report: %s", strerror(errno));
        ok = 0;
    }
    r2f_buf_free(&out);
    return ok;
}

int64_t freak_r2f_execute_and_publish(void) {
    if (!r2f_sess.active) return 2;
    r2f_buf archive = {0};
    r2f_buf plan_json = {0};
    char plan_sha[65] = {0};
    char out_sha[65] = {0};

    if (!r2f_preflight_plan()) goto fail;

    int embedded = (strcmp(r2f_sess.backend, "llvm") == 0 || strcmp(r2f_sess.backend, "irbuilder") == 0);
    if (embedded) {
        if (freak_ib2_r2f_available() == 0) {
            r2f_set_err("standalone embedded LLVM is unavailable in this compiler build");
            goto fail;
        }
        if (freak_ib2_r2f_batch_emit((int64_t)r2f_sess.module_count, (int64_t)r2f_sess.opt) != 1) {
            freak_word err = freak_ib2_error();
            r2f_set_err("standalone LLVM object emission failed: %.*s", (int)err.length, err.data ? err.data : "");
            freak_ib2_r2f_batch_reset();
            goto fail;
        }
        for (size_t i = 0; i < r2f_sess.module_count; i++) {
            unsigned char *bytes = NULL;
            size_t blen = 0;
            if (freak_ib2_r2f_batch_take((int64_t)i, &bytes, &blen) != 1 || !bytes || blen == 0) {
                r2f_set_err("standalone LLVM object emission produced no output");
                freak_ib2_r2f_batch_reset();
                goto fail;
            }
            r2f_sess.modules[i].obj = bytes;
            r2f_sess.modules[i].obj_len = blen;
        }
        freak_ib2_r2f_batch_reset();
    } else {
        if (!r2f_run_external_pool()) goto fail;
    }

    if (!r2f_check_all_objects()) goto fail;

    if (r2f_sess.output_is_obj) {
        if (!r2f_publish_bytes(r2f_sess.modules[0].obj, r2f_sess.modules[0].obj_len,
                               R2F_MAX_OBJECT, 0, out_sha)) {
            goto fail;
        }
    } else {
        if (!r2f_build_archive(&archive)) goto fail;
        if (!r2f_publish_bytes(archive.data, archive.len, R2F_MAX_ARCHIVE, 1, out_sha)) goto fail;
    }

    if (r2f_sess.report) {
        if (!r2f_format_plan_json(&plan_json)) {
            r2f_set_err("out of memory formatting report");
            goto fail;
        }
        r2f_sha256_hex(plan_json.data, plan_json.len, plan_sha);
        if (!r2f_print_report(&plan_json, plan_sha, out_sha)) goto fail;
    } else {
        fprintf(stdout, "Published %s\n", r2f_sess.output_path);
        fflush(stdout);
    }

    r2f_buf_free(&plan_json);
    r2f_buf_free(&archive);
    r2f_session_clear();
    return 0;

fail:
    r2f_buf_free(&plan_json);
    r2f_buf_free(&archive);
    freak_ib2_r2f_batch_reset();
    r2f_print_err();
    r2f_session_clear();
    return 2;
}

#else

int64_t freak_r2f_session_begin(void) { return 2; }
void freak_r2f_session_abort(void) {}
int64_t freak_r2f_module_count(void) { return 0; }
freak_word freak_r2f_backend(void) { return freak_word_lit(""); }
int64_t freak_r2f_opt(void) { return 2; }
freak_word freak_r2f_module_filename(int64_t i) { (void)i; return freak_word_lit(""); }
freak_word freak_r2f_module_source(int64_t i) { (void)i; return freak_word_lit(""); }
int64_t freak_r2f_set_module_facts(int64_t i, freak_word facts) { (void)i; (void)facts; return 0; }
int64_t freak_r2f_set_module_code(int64_t i, freak_word code) { (void)i; (void)code; return 0; }
int64_t freak_r2f_execute_and_publish(void) { return 2; }

#endif
