/* LLD in process as a command (B3): freak_lb_link_driver <ld.lld|ld64.lld|lld-link|wasm-ld> <args...>
 * runs one link through freak_lld_shim and prints LLD's messages to stderr.
 * The gates use it in place of the external linker to compare the two. */
#include "freak_lld_shim.h"

#include <stdio.h>

int main(int argc, char **argv) {
    char *messages = NULL;
    int code;
    if (argc < 2) {
        fprintf(stderr, "usage: freak_lb_link_driver <ld.lld|ld64.lld|lld-link|wasm-ld> [linker arguments...]\n");
        return 2;
    }
    code = freak_lld_link(argc - 1, (const char *const *)(argv + 1), &messages);
    if (messages != NULL) {
        fputs(messages, stderr);
        freak_lld_free(messages);
    }
    return code == 0 ? 0 : (code > 0 ? code : 3);
}
