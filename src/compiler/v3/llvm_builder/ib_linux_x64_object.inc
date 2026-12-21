/*
 * Shared, opt-in Linux x86-64 ELF object writer for compiler-produced textual
 * LLVM and native standalone IRBuilder. The input is trusted compiler output,
 * not a public IR compiler. The caller owns staging and final admission.
 */
#include <llvm-c/IRReader.h>

#include <errno.h>
#include <pthread.h>
#include <stdatomic.h>
#include <unistd.h>

static pthread_once_t ib2_x86_once = PTHREAD_ONCE_INIT;

static void ib2_x86_init_fn(void) {
    LLVMInitializeX86TargetInfo();
    LLVMInitializeX86Target();
    LLVMInitializeX86TargetMC();
    LLVMInitializeX86AsmPrinter();
}

static void ib2_init_x86_only(void) {
    pthread_once(&ib2_x86_once, ib2_x86_init_fn);
}

static const char qualified_triple[] = "x86_64-unknown-linux-gnu";
static const char qualified_spec[] = "x86_64-unknown-linux-gnu;x86-64;;pic";
static const char standalone_source[] = "freak-runtime-abi-1";
static const char text_route[] = "Embedded LLVM text";
static const char native_route[] = "Standalone native IRBuilder";

static int ib2_object_path_valid(freak_word path) {
    return path.length != 0 && path.data != NULL &&
           memchr(path.data, 0, path.length) == NULL;
}

static void ib2_object_diagnostic(LLVMDiagnosticInfoRef diagnostic, void *opaque_route) {
    const char *route = opaque_route;
    LLVMDiagnosticSeverity severity = LLVMGetDiagInfoSeverity(diagnostic);
    if (severity != LLVMDSError && severity != LLVMDSWarning) return;
    char *text = LLVMGetDiagInfoDescription(diagnostic);
    ib2_fail("%s: %s", route, text ? text : "LLVM diagnostic");
    if (text) LLVMDisposeMessage(text);
}

static int ib2_object_bytes_valid(LLVMMemoryBufferRef bytes, const char *route) {
    const unsigned char expected_elf_prefix[] = {
        0x7f, 'E', 'L', 'F', 2, 1, 1  /* ELF64, little endian, v1 */
    };
    const char *data = LLVMGetBufferStart(bytes);
    size_t size = LLVMGetBufferSize(bytes);
    if (size < 64 || memcmp(data, expected_elf_prefix, sizeof(expected_elf_prefix)) ||
        (unsigned char)data[16] != 1 || data[17] != 0 ||   /* ET_REL */
        (unsigned char)data[18] != 62 || data[19] != 0) { /* EM_X86_64 */
        ib2_fail("%s: expected a native ELF64 x86-64 relocatable object", route);
        return 0;
    }
    return 1;
}

/* Hand the complete object to the caller's empty buffer. The standalone
 * compiler then writes it through its held staging-directory handle, so no
 * pathname inside the stage is ever resolved here. */
static int ib2_buffer_object(freak_byte_buffer_handle sink, LLVMMemoryBufferRef bytes, const char *route) {
    if (!ib2_object_bytes_valid(bytes, route)) return 0;
    if (freak_byte_buffer_length(sink) != 0) {
        ib2_fail("%s: object buffer must start empty", route);
        return 0;
    }
    size_t size = LLVMGetBufferSize(bytes);
    freak_word view = { LLVMGetBufferStart(bytes), size, size, false };
    freak_byte_buffer_write_word(sink, view);
    if (freak_byte_buffer_length(sink) != (int64_t)size) {
        ib2_fail("%s: cannot buffer the complete object", route);
        return 0;
    }
    return 1;
}

/* Emit to a private intermediate and publish a complete file without replacing
 * an existing path. The caller owns staging, cleanup and crash recovery. */
static int ib2_write_object(const char *path, LLVMMemoryBufferRef bytes, const char *route) {
    if (!ib2_object_bytes_valid(bytes, route)) return 0;
    const char *data = LLVMGetBufferStart(bytes);
    size_t size = LLVMGetBufferSize(bytes);

    static const char suffix[] = ".emit.XXXXXX";
    size_t path_len = strlen(path);
    char *temp = path_len <= SIZE_MAX - sizeof(suffix) ? malloc(path_len + sizeof(suffix)) : NULL;
    if (!temp) { ib2_fail("%s: cannot allocate temporary path", route); return 0; }
    memcpy(temp, path, path_len);
    memcpy(temp + path_len, suffix, sizeof(suffix));

    int fd = mkstemp(temp);
    if (fd < 0) {
        ib2_fail("%s: cannot create object staging file: %s", route, strerror(errno));
        free(temp);
        return 0;
    }
    int ok = 0;
    while (size != 0) {
        /* Stay within ssize_t and avoid a large individual write. */
        size_t chunk = size > (1u << 20) ? (1u << 20) : size;
        ssize_t written = write(fd, data, chunk);
        if (written < 0 && errno == EINTR) continue;
        if (written <= 0) {
            ib2_fail("%s: cannot finish staged object: %s",
                     route, written == 0 ? "short write" : strerror(errno));
            break;
        }
        data += written;
        size -= (size_t)written;
    }
    if (close(fd) != 0) ib2_fail("%s: cannot close staged object: %s", route, strerror(errno));
    if (!ib2.error[0]) {
        if (link(temp, path) != 0) {
            ib2_fail("%s: cannot publish new object %s: %s", route, path, strerror(errno));
        } else {
            ok = 1;
        }
    }
    if (unlink(temp) != 0 && !ok) {
        ib2_fail("%s: cannot remove failed object staging file: %s", route, strerror(errno));
    }
    free(temp);
    return ok;
}

/* Standalone-only optimizer: LLVM 22's default<O2>/default<O3> aliases
 * unconditionally overwrite PTO.LoopVectorization and PTO.SLPVectorization
 * to true, emitting .rodata.cst16 constant pools outside the closed ABI-1
 * ELF64 profile. Run default<O1> (which leaves vectorization disabled) plus
 * explicit scalar O2/O3 passes while keeping full O2/O3 TargetMachine codegen. */
static const char *ib2_r2f_opt_pipeline(int64_t optimization) {
    if (optimization >= 3) {
        return "default<O1>,function(aggressive-instcombine,gvn,jump-threading,correlated-propagation,dse,adce,simplifycfg,loop-unroll,instcombine,simplifycfg)";
    }
    return "default<O1>,function(gvn,jump-threading,correlated-propagation,dse,adce,simplifycfg,loop-unroll,instcombine,simplifycfg)";
}

static LLVMPassBuilderOptionsRef ib2_r2f_pass_options(int64_t optimization) {
    LLVMPassBuilderOptionsRef options = LLVMCreatePassBuilderOptions();
    LLVMPassBuilderOptionsSetLoopInterleaving(options, 0);
    LLVMPassBuilderOptionsSetLoopVectorization(options, 0);
    LLVMPassBuilderOptionsSetSLPVectorization(options, 0);
    if (optimization >= 3) {
        LLVMPassBuilderOptionsSetInlinerThreshold(options, 275);
    }
    return options;
}

static int ib2_r2f_optimize_module(LLVMModuleRef module, LLVMTargetMachineRef tm,
                                   int64_t optimization, const char *route) {
    if (optimization == 0) return 1;
    LLVMPassBuilderOptionsRef options = ib2_r2f_pass_options(optimization);
    LLVMErrorRef err = LLVMRunPasses(module, ib2_r2f_opt_pipeline(optimization), tm, options);
    LLVMDisposePassBuilderOptions(options);
    if (!err) return 1;
    char *text = LLVMGetErrorMessage(err);
    ib2_fail("%s: optimization failed: %s", route, text);
    LLVMDisposeErrorMessage(text);
    return 0;
}

/* Pin the same target, PIC policy, optimizer and object writer for both
 * producers. This entry point never consults host CPU features or a driver.
 * A sink of 0 publishes to `output`; otherwise the object goes to that
 * ByteBuffer and `output` is ignored. Live ByteBuffer handles are never 0. */
static int ib2_emit_qualified_object(LLVMModuleRef module, freak_word output,
                                     freak_byte_buffer_handle sink,
                                     freak_word target_spec, int64_t optimization,
                                     const char *route) {
    if (optimization != 0 && optimization != 2 && optimization != 3) {
        ib2_fail("%s: only O0, O2 and O3 are qualified", route);
        return 0;
    }
    if (!ib2_object_path_valid(target_spec) || strcmp(ib2_cstr(target_spec), qualified_spec) != 0) {
        ib2_fail("%s: unsupported target descriptor", route);
        return 0;
    }
    if (!sink && !ib2_object_path_valid(output)) {
        ib2_fail("%s: output path must be nonempty and NUL-free", route);
        return 0;
    }

    const char *out_path = sink ? NULL : ib2_cstr(output);
    LLVMTargetMachineRef machine = NULL;
    LLVMTargetDataRef layout = NULL;
    LLVMMemoryBufferRef object = NULL;
    char *message = NULL, *expected_layout = NULL;
    int ok = 0;
    LLVMContextSetDiagnosticHandler(LLVMGetModuleContext(module), ib2_object_diagnostic, (void *)route);

    const char *explicit_triple = LLVMGetTarget(module);
    if (explicit_triple[0] && strcmp(explicit_triple, qualified_triple)) {
        ib2_fail("%s: IR target triple '%s' conflicts with '%s'",
                 route, explicit_triple, qualified_triple);
        goto done;
    }
    size_t asm_len = 0;
    LLVMGetModuleInlineAsm(module, &asm_len);
    if (asm_len != 0) {
        ib2_fail("%s: module inline assembly is outside the qualified profile", route);
        goto done;
    }

    /* Use the same target initialization and codegen optimization mapping as
     * native IRBuilder; unlike its general driver, this route has no defaults,
     * host probing, arbitrary code model, CPU/feature or relocation overrides. */
    ib2_init_x86_only();
    LLVMTargetRef target = NULL;
    if (LLVMGetTargetFromTriple(qualified_triple, &target, &message)) {
        ib2_fail("%s: no LLVM target for %s: %s", route, qualified_triple, message ? message : "");
        goto done;
    }
    machine = LLVMCreateTargetMachine(target, qualified_triple, "x86-64", "",
                                      ib2_codegen_level(optimization), LLVMRelocPIC,
                                      LLVMCodeModelDefault);
    if (!machine) {
        ib2_fail("%s: cannot create qualified LLVM target machine", route);
        goto done;
    }
    layout = LLVMCreateTargetDataLayout(machine);
    expected_layout = LLVMCopyStringRepOfTargetData(layout);
    const char *explicit_layout = LLVMGetDataLayoutStr(module);
    if (explicit_layout[0] && strcmp(explicit_layout, expected_layout)) {
        ib2_fail("%s: IR data layout '%s' conflicts with '%s'",
                 route, explicit_layout, expected_layout);
        goto done;
    }
    if (!explicit_triple[0]) LLVMSetTarget(module, qualified_triple);
    if (!explicit_layout[0]) LLVMSetModuleDataLayout(module, layout);

    static const char *const incompatible_flags[] = {
        "PIC Level", "PIE Level", "Code Model", "Large Data Threshold",
    };
    for (size_t i = 0; i < sizeof(incompatible_flags) / sizeof(*incompatible_flags); i++) {
        const char *name = incompatible_flags[i];
        if (LLVMGetModuleFlag(module, name, strlen(name))) {
            ib2_fail("%s: IR target override '%s' is outside the qualified profile", route, name);
            goto done;
        }
    }
    static const char *const incompatible_attributes[] = {
        "target-cpu", "target-features", "tune-cpu",
    };
    for (LLVMValueRef fn = LLVMGetFirstFunction(module); fn; fn = LLVMGetNextFunction(fn)) {
        for (size_t i = 0; i < sizeof(incompatible_attributes) / sizeof(*incompatible_attributes); i++) {
            const char *key = incompatible_attributes[i];
            if (LLVMGetStringAttributeAtIndex(fn, LLVMAttributeFunctionIndex, key, (unsigned)strlen(key))) {
                ib2_fail("%s: IR function attribute '%s' is outside the qualified profile", route, key);
                goto done;
            }
        }
    }
    if (!ib2_verify_module(module, route)) goto done;
    if (!ib2_r2f_optimize_module(module, machine, optimization, route) || ib2.error[0]) goto done;
    if (optimization != 0 && !ib2_verify_module(module, route)) goto done;
    if (LLVMTargetMachineEmitToMemoryBuffer(machine, module, LLVMObjectFile, &message, &object)) {
        ib2_fail("%s: object emission failed: %s", route, message ? message : "no detail");
        goto done;
    }
    if (ib2.error[0]) goto done;
    ok = sink ? ib2_buffer_object(sink, object, route) : ib2_write_object(out_path, object, route);

done:
    if (message) LLVMDisposeMessage(message);
    if (expected_layout) LLVMDisposeMessage(expected_layout);
    if (object) LLVMDisposeMemoryBuffer(object);
    if (layout) LLVMDisposeTargetData(layout);
    if (machine) LLVMDisposeTargetMachine(machine);
    return ok;
}

static int ib2_parse_text_object(LLVMMemoryBufferRef ir, freak_word output,
                                 freak_byte_buffer_handle sink,
                                 freak_word target_spec, int64_t optimization) {
    static const char emitter_marker[] = "; FREAK LLVM IR Generator (v3)\n";
    /* Reject bitcode and obvious accidental misuse; the marker is not a
     * provenance or safety check. Never expose this to user-supplied IR. */
    if (LLVMGetBufferSize(ir) < sizeof(emitter_marker) - 1 ||
        memcmp(LLVMGetBufferStart(ir), emitter_marker, sizeof(emitter_marker) - 1) != 0) {
        ib2_fail("%s: expected compiler-produced V3.5 textual IR", text_route);
        return 0;
    }

    LLVMContextRef context = LLVMContextCreate();
    LLVMContextSetDiagnosticHandler(context, ib2_object_diagnostic, (void *)text_route);
    LLVMModuleRef module = NULL;
    char *message = NULL;
    int ok = 0;
    if (LLVMParseIRInContext2(context, ir, &module, &message)) {
        ib2_fail("%s: parse failed: %s", text_route, message ? message : "no detail");
    } else if (!ib2.error[0]) {
        ok = ib2_emit_qualified_object(module, output, sink, target_spec, optimization, text_route);
    }
    if (message) LLVMDisposeMessage(message);
    if (module) LLVMDisposeModule(module);
    LLVMContextDispose(context);
    return ok;
}

static int ib2_text_begin(void) {
    if (ib2.open) { ib2_fail("%s: native builder session still open", text_route); return 0; }
    ib2.error[0] = 0;
    return 1;
}

/* The application text lane can supply its privately staged shadow .ll; the
 * standalone compiler instead passes its fresh in-memory text directly. */
int64_t freak_ib2_emit_text_object(freak_word input, freak_word output,
                                  freak_word target_spec, int64_t optimization) {
    if (!ib2_text_begin()) return 0;
    if (!ib2_object_path_valid(input)) {
        ib2_fail("%s: input path must be nonempty and NUL-free", text_route);
        return 0;
    }
    LLVMMemoryBufferRef ir = NULL;
    char *message = NULL;
    if (LLVMCreateMemoryBufferWithContentsOfFile(ib2_cstr(input), &ir, &message)) {
        ib2_fail("%s: cannot read IR: %s", text_route, message ? message : "no detail");
        if (message) LLVMDisposeMessage(message);
        return 0;
    }
    int ok = ib2_parse_text_object(ir, output, 0, target_spec, optimization);
    LLVMDisposeMemoryBuffer(ir);
    return ok;
}

/* Standalone: the object lands in `sink`, never at a path. */
int64_t freak_ib2_emit_text_word(freak_word input, freak_byte_buffer_handle sink,
                                freak_word target_spec, int64_t optimization) {
    if (!ib2_text_begin()) return 0;
    if (!input.data || !input.length || memchr(input.data, 0, input.length)) {
        ib2_fail("%s: invalid compiler-produced text buffer", text_route);
        return 0;
    }
    LLVMMemoryBufferRef ir =
        LLVMCreateMemoryBufferWithMemoryRangeCopy(input.data, input.length, standalone_source);
    int ok = sink ? ib2_parse_text_object(ir, freak_word_lit(""), sink, target_spec, optimization) : 0;
    if (!sink) ib2_fail("%s: missing object buffer", text_route);
    LLVMDisposeMemoryBuffer(ir);
    return ok;
}

int64_t freak_ib2_r2f_available(void) { return 1; }

int64_t freak_ib2_r2f_open(void) {
    if (ib2.open) { ib2_fail("%s: native builder session still open", native_route); return 0; }
    ib2_open_module(freak_word_lit(standalone_source));
    ib2.standalone = 1;
    LLVMSetSourceFileName(ib2.module, standalone_source, sizeof(standalone_source) - 1);
    /* Standalone has no startup, runtime declarations or path/debug metadata. */
    return 1;
}

int64_t freak_ib2_r2f_begin_export(freak_word symbol, freak_word params) {
    if (ib2_failed()) return 0;
    if (!ib2.standalone) { ib2_fail("%s: expected a standalone module", native_route); return 0; }
    return ib2_begin_function_typed(symbol, freak_word_lit("i64"), params, LLVMExternalLinkage);
}

int64_t freak_ib2_r2f_finish(freak_byte_buffer_handle sink, freak_word target_spec, int64_t optimization) {
    int ok = 0;
    if (!sink) {
        ib2_fail("%s: missing object buffer", native_route);
    } else if (!ib2_failed() && ib2.standalone && ib2.function == NULL) {
        ok = ib2_emit_qualified_object(ib2.module, freak_word_lit(""), sink, target_spec, optimization, native_route);
    } else {
        ib2_fail("%s: expected a completed standalone module", native_route);
    }
    ib2_dispose();
    return ok;
}

/* ------------------------------------------------------------------ */
/* Parallel multi-threaded batch object emitter (Linux x86-64 R2F)    */
/* ------------------------------------------------------------------ */

#define IB2_R2F_MAX_BATCH 32

typedef struct {
    const char *route;
    char error[2048];
} ib2_mt_diag;

static void ib2_mt_fail(ib2_mt_diag *diag, const char *fmt, ...) {
    if (diag->error[0]) return;
    va_list args;
    va_start(args, fmt);
    vsnprintf(diag->error, sizeof(diag->error), fmt, args);
    va_end(args);
}

static void ib2_mt_diagnostic(LLVMDiagnosticInfoRef diagnostic, void *opaque) {
    ib2_mt_diag *diag = (ib2_mt_diag *)opaque;
    LLVMDiagnosticSeverity severity = LLVMGetDiagInfoSeverity(diagnostic);
    if (severity != LLVMDSError && severity != LLVMDSWarning) return;
    char *text = LLVMGetDiagInfoDescription(diagnostic);
    ib2_mt_fail(diag, "%s: %s", diag->route, text ? text : "LLVM diagnostic");
    if (text) LLVMDisposeMessage(text);
}

static int ib2_mt_bytes_valid(LLVMMemoryBufferRef bytes, ib2_mt_diag *diag) {
    static const unsigned char expected_elf_prefix[] = {
        0x7f, 'E', 'L', 'F', 2, 1, 1
    };
    const char *data = LLVMGetBufferStart(bytes);
    size_t size = LLVMGetBufferSize(bytes);
    if (size < 64 || memcmp(data, expected_elf_prefix, sizeof(expected_elf_prefix)) ||
        (unsigned char)data[16] != 1 || data[17] != 0 ||
        (unsigned char)data[18] != 62 || data[19] != 0) {
        ib2_mt_fail(diag, "%s: expected a native ELF64 x86-64 relocatable object", diag->route);
        return 0;
    }
    return 1;
}

static int ib2_mt_verify_module(LLVMModuleRef module, ib2_mt_diag *diag) {
    char *message = NULL;
    int bad = LLVMVerifyModule(module, LLVMReturnStatusAction, &message);
    if (bad) ib2_mt_fail(diag, "%s: module failed verification: %s", diag->route, message ? message : "(no detail)");
    if (message) LLVMDisposeMessage(message);
    return !bad;
}

static int ib2_mt_optimize_module(LLVMModuleRef module, LLVMTargetMachineRef tm,
                                  int64_t optimization, ib2_mt_diag *diag) {
    if (optimization == 0) return 1;
    LLVMPassBuilderOptionsRef options = ib2_r2f_pass_options(optimization);
    LLVMErrorRef err = LLVMRunPasses(module, ib2_r2f_opt_pipeline(optimization), tm, options);
    LLVMDisposePassBuilderOptions(options);
    if (!err) return 1;
    char *text = LLVMGetErrorMessage(err);
    ib2_mt_fail(diag, "%s: optimization failed: %s", diag->route, text);
    LLVMDisposeErrorMessage(text);
    return 0;
}

static int ib2_emit_module_with_tm(LLVMModuleRef module, LLVMTargetMachineRef machine,
                                   LLVMTargetDataRef layout, const char *expected_layout,
                                   int64_t optimization, ib2_mt_diag *diag,
                                   unsigned char **out_bytes, size_t *out_len) {
    LLVMMemoryBufferRef object = NULL;
    char *message = NULL;
    int ok = 0;

    LLVMContextSetDiagnosticHandler(LLVMGetModuleContext(module), ib2_mt_diagnostic, diag);

    const char *explicit_triple = LLVMGetTarget(module);
    if (explicit_triple[0] && strcmp(explicit_triple, qualified_triple)) {
        ib2_mt_fail(diag, "%s: IR target triple '%s' conflicts with '%s'",
                    diag->route, explicit_triple, qualified_triple);
        goto done;
    }
    size_t asm_len = 0;
    LLVMGetModuleInlineAsm(module, &asm_len);
    if (asm_len != 0) {
        ib2_mt_fail(diag, "%s: module inline assembly is outside the qualified profile", diag->route);
        goto done;
    }
    const char *explicit_layout = LLVMGetDataLayoutStr(module);
    if (explicit_layout[0] && strcmp(explicit_layout, expected_layout)) {
        ib2_mt_fail(diag, "%s: IR data layout '%s' conflicts with '%s'",
                    diag->route, explicit_layout, expected_layout);
        goto done;
    }
    if (!explicit_triple[0]) LLVMSetTarget(module, qualified_triple);
    if (!explicit_layout[0]) LLVMSetModuleDataLayout(module, layout);

    static const char *const incompatible_flags[] = {
        "PIC Level", "PIE Level", "Code Model", "Large Data Threshold",
    };
    for (size_t i = 0; i < sizeof(incompatible_flags) / sizeof(*incompatible_flags); i++) {
        const char *name = incompatible_flags[i];
        if (LLVMGetModuleFlag(module, name, strlen(name))) {
            ib2_mt_fail(diag, "%s: IR target override '%s' is outside the qualified profile", diag->route, name);
            goto done;
        }
    }
    static const char *const incompatible_attributes[] = {
        "target-cpu", "target-features", "tune-cpu",
    };
    for (LLVMValueRef fn = LLVMGetFirstFunction(module); fn; fn = LLVMGetNextFunction(fn)) {
        for (size_t i = 0; i < sizeof(incompatible_attributes) / sizeof(*incompatible_attributes); i++) {
            const char *key = incompatible_attributes[i];
            if (LLVMGetStringAttributeAtIndex(fn, LLVMAttributeFunctionIndex, key, (unsigned)strlen(key))) {
                ib2_mt_fail(diag, "%s: IR function attribute '%s' is outside the qualified profile", diag->route, key);
                goto done;
            }
        }
    }
    if (!ib2_mt_verify_module(module, diag)) goto done;
    if (!ib2_mt_optimize_module(module, machine, optimization, diag) || diag->error[0]) goto done;
    if (optimization != 0 && !ib2_mt_verify_module(module, diag)) goto done;
    if (LLVMTargetMachineEmitToMemoryBuffer(machine, module, LLVMObjectFile, &message, &object)) {
        ib2_mt_fail(diag, "%s: object emission failed: %s", diag->route, message ? message : "no detail");
        goto done;
    }
    if (diag->error[0]) goto done;
    if (!ib2_mt_bytes_valid(object, diag)) goto done;

    size_t size = LLVMGetBufferSize(object);
    unsigned char *copy = (unsigned char *)malloc(size);
    if (!copy) {
        ib2_mt_fail(diag, "%s: out of memory buffering object", diag->route);
        goto done;
    }
    memcpy(copy, LLVMGetBufferStart(object), size);
    *out_bytes = copy;
    *out_len = size;
    ok = 1;

done:
    if (message) LLVMDisposeMessage(message);
    if (object) LLVMDisposeMemoryBuffer(object);
    return ok;
}

typedef struct {
    int used;
    int is_text;
    LLVMContextRef ctx;
    LLVMModuleRef mod;
    char *ir_text;
    size_t ir_len;
    unsigned char *obj_bytes;
    size_t obj_len;
    int ok;
    char error[2048];
} ib2_r2f_batch_job;

static struct {
    ib2_r2f_batch_job jobs[IB2_R2F_MAX_BATCH];
} ib2_r2f_batch;

int64_t freak_ib2_r2f_batch_reset(void) {
    for (int i = 0; i < IB2_R2F_MAX_BATCH; i++) {
        ib2_r2f_batch_job *j = &ib2_r2f_batch.jobs[i];
        if (j->mod) LLVMDisposeModule(j->mod);
        if (j->ctx) LLVMContextDispose(j->ctx);
        free(j->ir_text);
        free(j->obj_bytes);
        memset(j, 0, sizeof(*j));
    }
    return 1;
}

static void ib2_r2f_clear_job(ib2_r2f_batch_job *j) {
    if (j->mod) LLVMDisposeModule(j->mod);
    if (j->ctx) LLVMContextDispose(j->ctx);
    free(j->ir_text);
    free(j->obj_bytes);
    memset(j, 0, sizeof(*j));
}

int64_t freak_ib2_r2f_batch_detach(int64_t slot) {
    if (slot < 0 || slot >= IB2_R2F_MAX_BATCH) {
        ib2_fail("%s: batch slot out of range", native_route);
        ib2_dispose();
        return 0;
    }
    if (ib2_failed() || !ib2.standalone || ib2.function != NULL) {
        ib2_fail("%s: expected a completed standalone module", native_route);
        ib2_dispose();
        return 0;
    }
    ib2_r2f_batch_job *j = &ib2_r2f_batch.jobs[slot];
    ib2_r2f_clear_job(j);
    j->used = 1;
    j->is_text = 0;
    j->ctx = ib2.context;
    j->mod = ib2.module;

    ib2_table_clear(&ib2.values);
    ib2_table_clear(&ib2.blocks);
    if (ib2.builder) LLVMDisposeBuilder(ib2.builder);
    ib2.di = NULL;
    ib2.builder = NULL;
    ib2.module = NULL;
    ib2.context = NULL;
    ib2.function = NULL;
    ib2.di_scope = NULL;
    ib2.open = 0;
    ib2.standalone = 0;
    return 1;
}

int64_t freak_ib2_r2f_batch_set_text(int64_t slot, freak_word ir_text) {
    static const char emitter_marker[] = "; FREAK LLVM IR Generator (v3)\n";
    if (slot < 0 || slot >= IB2_R2F_MAX_BATCH) {
        ib2_fail("%s: batch slot out of range", text_route);
        return 0;
    }
    if (!ir_text.data || !ir_text.length || memchr(ir_text.data, 0, ir_text.length)) {
        ib2_fail("%s: invalid compiler-produced text buffer", text_route);
        return 0;
    }
    if (ir_text.length < sizeof(emitter_marker) - 1 ||
        memcmp(ir_text.data, emitter_marker, sizeof(emitter_marker) - 1) != 0) {
        ib2_fail("%s: expected compiler-produced V3.5 textual IR", text_route);
        return 0;
    }
    char *copy = (char *)malloc(ir_text.length + 1);
    if (!copy) {
        ib2_fail("%s: out of memory copying IR text", text_route);
        return 0;
    }
    memcpy(copy, ir_text.data, ir_text.length);
    copy[ir_text.length] = '\0';

    ib2_r2f_batch_job *j = &ib2_r2f_batch.jobs[slot];
    ib2_r2f_clear_job(j);
    j->used = 1;
    j->is_text = 1;
    j->ir_text = copy;
    j->ir_len = ir_text.length;
    return 1;
}

typedef struct {
    LLVMTargetRef target;
    int64_t opt;
    int count;
    atomic_int next_slot;
} ib2_r2f_pool_state;

static void *ib2_r2f_worker(void *arg) {
    ib2_r2f_pool_state *st = (ib2_r2f_pool_state *)arg;
    LLVMTargetMachineRef machine = LLVMCreateTargetMachine(
        st->target, qualified_triple, "x86-64", "",
        ib2_codegen_level(st->opt), LLVMRelocPIC, LLVMCodeModelDefault);
    LLVMTargetDataRef layout = machine ? LLVMCreateTargetDataLayout(machine) : NULL;
    char *expected_layout = layout ? LLVMCopyStringRepOfTargetData(layout) : NULL;

    for (;;) {
        int idx = atomic_fetch_add(&st->next_slot, 1);
        if (idx >= st->count) break;
        ib2_r2f_batch_job *j = &ib2_r2f_batch.jobs[idx];
        ib2_mt_diag diag;
        diag.route = j->is_text ? text_route : native_route;
        diag.error[0] = '\0';

        if (!j->used) {
            ib2_mt_fail(&diag, "%s: missing batch job at slot %d", diag.route, idx);
        } else if (!machine || !layout || !expected_layout) {
            ib2_mt_fail(&diag, "%s: cannot create qualified LLVM target machine", diag.route);
        } else if (j->is_text) {
            LLVMContextRef ctx = LLVMContextCreate();
            LLVMContextSetDiagnosticHandler(ctx, ib2_mt_diagnostic, &diag);
            LLVMMemoryBufferRef ir = LLVMCreateMemoryBufferWithMemoryRangeCopy(
                j->ir_text, j->ir_len, standalone_source);
            free(j->ir_text);
            j->ir_text = NULL;
            j->ir_len = 0;
            LLVMModuleRef mod = NULL;
            char *msg = NULL;
            if (LLVMParseIRInContext2(ctx, ir, &mod, &msg)) {
                ib2_mt_fail(&diag, "%s: parse failed: %s", text_route, msg ? msg : "no detail");
            } else if (!diag.error[0]) {
                j->ok = ib2_emit_module_with_tm(mod, machine, layout, expected_layout,
                                                st->opt, &diag, &j->obj_bytes, &j->obj_len);
            }
            if (msg) LLVMDisposeMessage(msg);
            if (mod) LLVMDisposeModule(mod);
            LLVMContextDispose(ctx);
            LLVMDisposeMemoryBuffer(ir);
        } else {
            j->ok = ib2_emit_module_with_tm(j->mod, machine, layout, expected_layout,
                                            st->opt, &diag, &j->obj_bytes, &j->obj_len);
            if (j->mod) { LLVMDisposeModule(j->mod); j->mod = NULL; }
            if (j->ctx) { LLVMContextDispose(j->ctx); j->ctx = NULL; }
        }
        if (!j->ok) {
            if (!diag.error[0]) ib2_mt_fail(&diag, "%s: object emission failed", diag.route);
            memcpy(j->error, diag.error, sizeof(j->error));
        }
    }

    if (expected_layout) LLVMDisposeMessage(expected_layout);
    if (layout) LLVMDisposeTargetData(layout);
    if (machine) LLVMDisposeTargetMachine(machine);
    return NULL;
}

int64_t freak_ib2_r2f_batch_emit(int64_t count, int64_t optimization) {
    ib2.error[0] = '\0';
    if (count < 1 || count > IB2_R2F_MAX_BATCH) {
        ib2_fail("%s: invalid batch size", native_route);
        return 0;
    }
    if (optimization != 0 && optimization != 2 && optimization != 3) {
        ib2_fail("%s: only O0, O2 and O3 are qualified", native_route);
        return 0;
    }
    ib2_init_x86_only();
    LLVMTargetRef target = NULL;
    char *message = NULL;
    if (LLVMGetTargetFromTriple(qualified_triple, &target, &message)) {
        ib2_fail("%s: no LLVM target for %s: %s", native_route, qualified_triple, message ? message : "");
        if (message) LLVMDisposeMessage(message);
        return 0;
    }
    if (message) LLVMDisposeMessage(message);

    long ncpu = sysconf(_SC_NPROCESSORS_ONLN);
    if (ncpu < 1) ncpu = 1;
    int workers = (int)ncpu;
    if (workers > IB2_R2F_MAX_BATCH) workers = IB2_R2F_MAX_BATCH;
    if (workers > (int)count) workers = (int)count;

    ib2_r2f_pool_state st;
    st.target = target;
    st.opt = optimization;
    st.count = (int)count;
    atomic_init(&st.next_slot, 0);

    pthread_t threads[IB2_R2F_MAX_BATCH];
    int spawned = 0;
    for (int t = 1; t < workers; t++) {
        if (pthread_create(&threads[spawned], NULL, ib2_r2f_worker, &st) == 0) {
            spawned++;
        } else {
            break;
        }
    }
    ib2_r2f_worker(&st);
    for (int t = 0; t < spawned; t++) {
        pthread_join(threads[t], NULL);
    }

    for (int i = 0; i < (int)count; i++) {
        if (!ib2_r2f_batch.jobs[i].ok) {
            ib2_fail("%s", ib2_r2f_batch.jobs[i].error[0] ? ib2_r2f_batch.jobs[i].error : "object emission failed");
            return 0;
        }
    }
    return 1;
}

int64_t freak_ib2_r2f_batch_take(int64_t slot, unsigned char **out_bytes, size_t *out_len) {
    if (out_bytes) *out_bytes = NULL;
    if (out_len) *out_len = 0;
    if (slot < 0 || slot >= IB2_R2F_MAX_BATCH) return 0;
    ib2_r2f_batch_job *j = &ib2_r2f_batch.jobs[slot];
    if (!j->ok || !j->obj_bytes || j->obj_len == 0) return 0;
    if (out_bytes) *out_bytes = j->obj_bytes;
    if (out_len) *out_len = j->obj_len;
    j->obj_bytes = NULL;
    j->obj_len = 0;
    return 1;
}
