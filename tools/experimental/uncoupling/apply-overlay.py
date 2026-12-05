#!/usr/bin/env python3
"""Add the opt-in textual LLVM entry point to a fresh copy of the pinned bridge."""
from pathlib import Path
import sys

here = Path(__file__).resolve().parent
bridge = Path(sys.argv[1]) / "src/compiler/v3/llvm_builder/ib_bridge.c"
text = bridge.read_text(encoding="utf-8")
if "FREAK_IB2_PHASE2_TEXT" in text:
    raise SystemExit("phase2 text overlay: bridge already patched")

def replace_once(before: str, after: str) -> None:
    global text
    if text.count(before) != 1:
        raise SystemExit("phase2 text overlay: source differs from the reviewed bridge")
    text = text.replace(before, after, 1)

replace_once(
    "/* kind 0 = object file, 1 = textual IR, 2 = bitcode. */",
    """static LLVMCodeGenOptLevel ib2_codegen_level(int64_t optimization) {
    return optimization == 0 ? LLVMCodeGenLevelNone
         : optimization == 1 ? LLVMCodeGenLevelLess
         : optimization == 2 ? LLVMCodeGenLevelDefault
                             : LLVMCodeGenLevelAggressive;
}

static int ib2_verify_module(LLVMModuleRef module, const char *route) {
    char *message = NULL;
    int bad = LLVMVerifyModule(module, LLVMReturnStatusAction, &message);
    if (bad) ib2_fail("%s: module failed verification: %s", route, message ? message : "(no detail)");
    if (message) LLVMDisposeMessage(message);
    return !bad;
}

static int ib2_optimize_module(LLVMModuleRef module, LLVMTargetMachineRef tm,
                               int64_t optimization, const char *route) {
    if (optimization == 0) return 1;
    char pipeline[32];
    snprintf(pipeline, sizeof(pipeline), "default<O%lld>", (long long)optimization);
    LLVMPassBuilderOptionsRef options = LLVMCreatePassBuilderOptions();
    LLVMErrorRef err = LLVMRunPasses(module, pipeline, tm, options);
    LLVMDisposePassBuilderOptions(options);
    if (!err) return 1;
    char *text = LLVMGetErrorMessage(err);
    ib2_fail("%s: optimization failed: %s", route, text);
    LLVMDisposeErrorMessage(text);
    return 0;
}

#ifdef FREAK_IB2_PHASE2_TEXT
#if !defined(__linux__) || !defined(__x86_64__) || defined(FREAK_IB2_DYNAMIC)
#error "Phase 2 textual LLVM proof requires static Linux x86-64 LLVM"
#endif
#include "ib_phase2_text.inc"
#endif

/* kind 0 = object file, 1 = textual IR, 2 = bitcode. */""",
)
replace_once(
    """    if (LLVMVerifyModule(ib2.module, LLVMReturnStatusAction, &message)) {
        ib2_fail("IRBuilder: module failed verification: %s", message ? message : "(no detail)");
        goto done;
    }
    if (message) { LLVMDisposeMessage(message); message = NULL; }
""",
    """    if (!ib2_verify_module(ib2.module, "IRBuilder")) goto done;
""",
)
replace_once(
    """    LLVMCodeGenOptLevel level = optimization == 0 ? LLVMCodeGenLevelNone
                              : optimization == 1 ? LLVMCodeGenLevelLess
                              : optimization == 2 ? LLVMCodeGenLevelDefault
                              : LLVMCodeGenLevelAggressive;
""",
    """    LLVMCodeGenOptLevel level = ib2_codegen_level(optimization);
""",
)
replace_once(
    """    if (optimization > 0) {
        char pipeline[32];
        snprintf(pipeline, sizeof(pipeline), "default<O%lld>", (long long)optimization);
        LLVMPassBuilderOptionsRef options = LLVMCreatePassBuilderOptions();
        LLVMErrorRef err = LLVMRunPasses(ib2.module, pipeline, tm, options);
        LLVMDisposePassBuilderOptions(options);
        if (err) {
            char *text = LLVMGetErrorMessage(err);
            ib2_fail("IRBuilder: optimization failed: %s", text);
            LLVMDisposeErrorMessage(text);
            goto done;
        }
    }
""",
    """    if (!ib2_optimize_module(ib2.module, tm, optimization, "IRBuilder")) goto done;
""",
)
include = bridge.with_name("ib_phase2_text.inc")
if include.exists():
    raise SystemExit("phase2 text overlay: include already exists")
include.write_bytes((here / include.name).read_bytes())
bridge.write_text(text, encoding="utf-8")
