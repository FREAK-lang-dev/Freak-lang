/*
 * Operation Uncoupling Phase 2, review-only. Included by ib_bridge.c only
 * in the static Linux x86-64 experimental build. This is not a public
 * LLVM file compiler: the caller passes its own freshly emitted shadow IR
 * and a new object path inside an owned staging directory.
 */
#include <llvm-c/IRReader.h>

#include <errno.h>
#include <unistd.h>

static int ib2_text_path_valid(freak_word path) {
    return path.length != 0 && path.data != NULL &&
           memchr(path.data, 0, path.length) == NULL;
}

static void ib2_text_diagnostic(LLVMDiagnosticInfoRef diagnostic, void *unused) {
    (void)unused;
    LLVMDiagnosticSeverity severity = LLVMGetDiagInfoSeverity(diagnostic);
    if (severity != LLVMDSError && severity != LLVMDSWarning) return;
    char *text = LLVMGetDiagInfoDescription(diagnostic);
    ib2_fail("Embedded LLVM text: %s", text ? text : "LLVM diagnostic");
    if (text) LLVMDisposeMessage(text);
}

/* Emit to a private intermediate and publish a complete file without replacing
 * an existing path. The caller owns staging, cleanup and crash recovery. */
static int ib2_text_write_object(const char *path, LLVMMemoryBufferRef bytes) {
    const unsigned char expected_elf_prefix[] = {
        0x7f, 'E', 'L', 'F', 2, 1, 1  /* ELF64, little endian, v1 */
    };
    const char *data = LLVMGetBufferStart(bytes);
    size_t size = LLVMGetBufferSize(bytes);
    if (size < 64 || memcmp(data, expected_elf_prefix, sizeof(expected_elf_prefix)) ||
        (unsigned char)data[16] != 1 || data[17] != 0 ||   /* ET_REL */
        (unsigned char)data[18] != 62 || data[19] != 0) { /* EM_X86_64 */
        ib2_fail("Embedded LLVM text: expected a native ELF64 x86-64 relocatable object");
        return 0;
    }

    static const char suffix[] = ".emit.XXXXXX";
    size_t path_len = strlen(path);
    char *temp = path_len <= SIZE_MAX - sizeof(suffix) ? malloc(path_len + sizeof(suffix)) : NULL;
    if (!temp) { ib2_fail("Embedded LLVM text: cannot allocate temporary path"); return 0; }
    memcpy(temp, path, path_len);
    memcpy(temp + path_len, suffix, sizeof(suffix));

    int fd = mkstemp(temp);
    if (fd < 0) {
        ib2_fail("Embedded LLVM text: cannot create object staging file: %s", strerror(errno));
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
            ib2_fail("Embedded LLVM text: cannot finish staged object: %s",
                     written == 0 ? "short write" : strerror(errno));
            break;
        }
        data += written;
        size -= (size_t)written;
    }
    if (close(fd) != 0) ib2_fail("Embedded LLVM text: cannot close staged object: %s", strerror(errno));
    if (!ib2.error[0]) {
        if (link(temp, path) != 0) {
            ib2_fail("Embedded LLVM text: cannot publish new object %s: %s", path, strerror(errno));
        } else {
            ok = 1;
        }
    }
    if (unlink(temp) != 0 && !ok) {
        ib2_fail("Embedded LLVM text: cannot remove failed object staging file: %s", strerror(errno));
    }
    free(temp);
    return ok;
}

int64_t freak_ib2_emit_text_object(freak_word input, freak_word output,
                                  freak_word target_spec, int64_t optimization) {
    const char *qualified_triple = "x86_64-unknown-linux-gnu";
    const char *qualified_spec = "x86_64-unknown-linux-gnu;x86-64;;pic";
    static const char emitter_marker[] = "; FREAK LLVM IR Generator (v3)\n";
    if (ib2.open) { ib2_fail("Embedded LLVM text: native builder session still open"); return 0; }
    ib2.error[0] = 0;
    if (optimization != 0 && optimization != 2 && optimization != 3) {
        ib2_fail("Embedded LLVM text: only O0, O2 and O3 are qualified");
        return 0;
    }
    if (!ib2_text_path_valid(target_spec) || strcmp(ib2_cstr(target_spec), qualified_spec) != 0) {
        ib2_fail("Embedded LLVM text: unsupported target descriptor");
        return 0;
    }
    if (!ib2_text_path_valid(input) || !ib2_text_path_valid(output)) {
        ib2_fail("Embedded LLVM text: input and output paths must be nonempty and NUL-free");
        return 0;
    }

    const char *in_path = ib2_cstr(input);
    const char *out_path = ib2_cstr(output);
    LLVMContextRef context = LLVMContextCreate();
    LLVMModuleRef module = NULL;
    LLVMMemoryBufferRef ir = NULL, object = NULL;
    LLVMTargetMachineRef machine = NULL;
    LLVMTargetDataRef layout = NULL;
    char *message = NULL, *expected_layout = NULL;
    int ok = 0;

    LLVMContextSetDiagnosticHandler(context, ib2_text_diagnostic, NULL);
    if (LLVMCreateMemoryBufferWithContentsOfFile(in_path, &ir, &message)) {
        ib2_fail("Embedded LLVM text: cannot read IR: %s", message ? message : in_path);
        goto done;
    }
    /* Reject bitcode and obvious accidental misuse. This marker is not a
     * security control or proof of provenance. Never pass external IR here. */
    if (LLVMGetBufferSize(ir) < sizeof(emitter_marker) - 1 ||
        memcmp(LLVMGetBufferStart(ir), emitter_marker, sizeof(emitter_marker) - 1) != 0) {
        ib2_fail("Embedded LLVM text: expected compiler-produced V3.5 textual IR");
        goto done;
    }
    if (LLVMParseIRInContext2(context, ir, &module, &message)) {
        ib2_fail("Embedded LLVM text: parse failed: %s", message ? message : "no detail");
        goto done;
    }
    if (ib2.error[0]) goto done;

    const char *explicit_triple = LLVMGetTarget(module);
    if (explicit_triple[0] && strcmp(explicit_triple, qualified_triple)) {
        ib2_fail("Embedded LLVM text: IR target triple '%s' conflicts with '%s'",
                 explicit_triple, qualified_triple);
        goto done;
    }
    size_t asm_len = 0;
    LLVMGetModuleInlineAsm(module, &asm_len);
    if (asm_len != 0) {
        ib2_fail("Embedded LLVM text: module inline assembly is outside the qualified profile");
        goto done;
    }

    /* Use the same target initialization and codegen optimization mapping as
     * native IRBuilder; unlike its general driver, this route has no defaults,
     * host probing, arbitrary code model, CPU/feature or relocation overrides. */
    ib2_init_targets();
    LLVMTargetRef target = NULL;
    if (LLVMGetTargetFromTriple(qualified_triple, &target, &message)) {
        ib2_fail("Embedded LLVM text: no LLVM target for %s: %s", qualified_triple, message ? message : "");
        goto done;
    }
    machine = LLVMCreateTargetMachine(target, qualified_triple, "x86-64", "",
                                      ib2_codegen_level(optimization), LLVMRelocPIC,
                                      LLVMCodeModelDefault);
    if (!machine) {
        ib2_fail("Embedded LLVM text: cannot create qualified LLVM target machine");
        goto done;
    }
    layout = LLVMCreateTargetDataLayout(machine);
    expected_layout = LLVMCopyStringRepOfTargetData(layout);
    const char *explicit_layout = LLVMGetDataLayoutStr(module);
    if (explicit_layout[0] && strcmp(explicit_layout, expected_layout)) {
        ib2_fail("Embedded LLVM text: IR data layout '%s' conflicts with '%s'",
                 explicit_layout, expected_layout);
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
            ib2_fail("Embedded LLVM text: IR target override '%s' is outside the qualified profile", name);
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
                ib2_fail("Embedded LLVM text: IR function attribute '%s' is outside the qualified profile", key);
                goto done;
            }
        }
    }
    if (!ib2_verify_module(module, "Embedded LLVM text")) goto done;
    if (!ib2_optimize_module(module, machine, optimization, "Embedded LLVM text") || ib2.error[0]) goto done;
    if (optimization != 0 && !ib2_verify_module(module, "Embedded LLVM text after optimization")) goto done;
    if (LLVMTargetMachineEmitToMemoryBuffer(machine, module, LLVMObjectFile, &message, &object)) {
        ib2_fail("Embedded LLVM text: object emission failed: %s", message ? message : "no detail");
        goto done;
    }
    if (ib2.error[0]) goto done;
    ok = ib2_text_write_object(out_path, object);

done:
    if (message) LLVMDisposeMessage(message);
    if (expected_layout) LLVMDisposeMessage(expected_layout);
    if (object) LLVMDisposeMemoryBuffer(object);
    if (layout) LLVMDisposeTargetData(layout);
    if (machine) LLVMDisposeTargetMachine(machine);
    if (module) LLVMDisposeModule(module);
    if (ir) LLVMDisposeMemoryBuffer(ir);
    LLVMContextDispose(context);
    return ok;
}
