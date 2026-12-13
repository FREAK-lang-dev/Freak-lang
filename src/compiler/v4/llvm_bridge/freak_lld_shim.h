/* LLD in process for the V4 backend lane (B3).
 *
 * A narrow C++ shim, because LLD has no C API: one call runs one link with
 * the LLD driver that argv[0] names, as the standalone tools do:
 *   "ld.lld" (ELF), "ld64.lld" (Mach-O), "lld-link" (COFF), "wasm-ld" (wasm).
 * No C++ exception crosses the boundary (LLVM is built without them), and
 * every failure is a non-zero result with LLD's messages in *messages.
 */
#ifndef FREAK_LLD_SHIM_H
#define FREAK_LLD_SHIM_H

#ifdef __cplusplus
extern "C" {
#endif

/* Results besides LLD's own exit code (0 on success, 1 when the link failed). */
#define FREAK_LLD_E_FLAVOR (-2) /* argv[0] names no linked LLD driver */
#define FREAK_LLD_E_SPENT  (-3) /* an earlier link crashed; LLD cannot run again in this process */
#define FREAK_LLD_E_ARGS   (-4) /* argc < 1 or argv is null */

/* Runs one link. On return *messages (if messages is not null) is a
 * NUL-terminated copy of everything LLD printed, stdout first, owned by the
 * caller and released with freak_lld_free; it may be empty. */
int freak_lld_link(int argc, const char *const *argv, char **messages);

void freak_lld_free(char *messages);

#ifdef __cplusplus
}
#endif

#endif
