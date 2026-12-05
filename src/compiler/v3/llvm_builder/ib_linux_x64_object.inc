/*
 * Shared, opt-in Linux x86-64 ELF object writer for compiler-produced textual
 * LLVM and native standalone IRBuilder. The input is trusted compiler output,
 * not a public IR compiler. The caller owns staging and final admission.
 */
#include <llvm-c/IRReader.h>

#include <errno.h>
#include <unistd.h>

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
    ib2_init_targets();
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
    if (!ib2_optimize_module(module, machine, optimization, route) || ib2.error[0]) goto done;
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
