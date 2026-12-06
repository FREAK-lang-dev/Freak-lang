/* The in-process route for codegen's text modules (B2), as a small tool:

       freak_lb_text_driver <module.ll> <triple> <level> <object> [asan]

   Parses the module LLVM text into a bridge session for <triple>, verifies
   it, runs default<O<level>> (level 0..3, or s / z for Os / Oz) and writes
   the target's object file. No Clang is involved. With asan it then runs
   AddressSanitizer's pass, as clang -fsanitize=address does at the end of
   its pipeline (only functions marked sanitize_address are instrumented).
   llvm_inprocess_gate.py compares what this produces with the text route
   (Clang compiling the same .ll) program by program.

   Exit status 0 on success; 1 with one "freak-lb-driver: <stage>: code <n>:
   <message>" line on stderr when a bridge call fails; 2 on bad usage. */
#include "freak_llvm_bridge.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int report(int64_t session, const char* stage, int64_t code) {
    size_t length = 0;
    const char* text = freak_lb_error_text(session, &length);
    fprintf(stderr, "freak-lb-driver: %s: code %lld: %.*s\n", stage, (long long)code, (int)length, text ? text : "");
    return 1;
}

static char* read_all(const char* path, size_t* length) {
    FILE* file = fopen(path, "rb");
    if (!file) return NULL;
    size_t capacity = 1 << 16, used = 0;
    char* bytes = malloc(capacity);
    while (bytes) {
        size_t got = fread(bytes + used, 1, capacity - used, file);
        used += got;
        if (used < capacity) break;
        char* grown = realloc(bytes, capacity * 2);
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

int main(int argc, char** argv) {
    int asan = argc == 6 && strcmp(argv[5], "asan") == 0;
    if (argc != 5 && !asan) {
        fprintf(stderr, "usage: freak_lb_text_driver <module.ll> <triple> <0|1|2|3|s|z> <object> [asan]\n");
        return 2;
    }
    const char* level_text = argv[3];
    int64_t level;
    if (strlen(level_text) != 1) level = -1;
    else if (level_text[0] >= '0' && level_text[0] <= '3') level = level_text[0] - '0';
    else if (level_text[0] == 's') level = FREAK_LB_OPT_S;
    else if (level_text[0] == 'z') level = FREAK_LB_OPT_Z;
    else level = -1;
    if (level < 0) {
        fprintf(stderr, "freak-lb-driver: level must be 0, 1, 2, 3, s or z\n");
        return 2;
    }
    size_t text_len = 0;
    char* text = read_all(argv[1], &text_len);
    if (!text) {
        fprintf(stderr, "freak-lb-driver: could not read %s\n", argv[1]);
        return 1;
    }
    /* The size levels generate code as O2 does (Clang's -Os and -Oz too). */
    int64_t codegen = level <= 3 ? level : 2;
    const char* name = "freak_v4_module";
    int64_t session = freak_lb_session_new(argv[2], strlen(argv[2]), name, strlen(name), codegen);
    if (session <= 0) { free(text); return report(0, "session", session); }
    int status = 0;
    int64_t code = freak_lb_module_from_text(session, text, text_len);
    free(text);
    if (code) status = report(session, "parse", code);
    if (!status && (code = freak_lb_optimize(session, level)) != 0) status = report(session, "optimize", code);
    if (!status && asan && (code = freak_lb_instrument(session, FREAK_LB_ASAN)) != 0)
        status = report(session, "instrument", code);
    if (!status && (code = freak_lb_emit(session, FREAK_LB_OBJECT, argv[4], strlen(argv[4]))) != 0)
        status = report(session, "emit", code);
    freak_lb_session_release(session);
    return status;
}
