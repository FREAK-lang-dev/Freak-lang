#!/usr/bin/env python3
"""Verify the V3.5 small-word slab, unique ownership, empty-word safety,
512 KiB compiler output staging, and SHA-256 parity under strict ownership
and concatenation audits."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


C_PROBE = r"""
#include "freak_runtime.h"
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

extern int64_t freak_compiler_output_begin(freak_word path);
extern void freak_compiler_output_append(freak_word text);
extern int64_t freak_compiler_output_finish(void);
extern int64_t freak_llvm_word_append_owned(int64_t previous, int64_t suffix, int64_t release_suffix);

static int lit_side_effect_calls = 0;
static const char* lit_side_effect_helper(void) {
    lit_side_effect_calls++;
    return "evaluated-once";
}

static void check_slab_and_ownership(void) {
    /* Verify all 4 slab classes (32, 64, 128, 256) plus heap fallback (>256). */
    static const size_t lengths[] = { 1, 7, 24, 31, 32, 56, 63, 64, 120, 127, 128, 248, 255, 256, 512 };
    for (size_t idx = 0; idx < sizeof(lengths) / sizeof(lengths[0]); idx++) {
        size_t len = lengths[idx];
        char* raw = (char*)malloc(len + 1);
        assert(raw != NULL);
        memset(raw, (int)('a' + (idx % 26)), len);
        raw[len] = '\0';
        freak_word lit = freak_word_lit(raw);
        freak_word w = freak_word_concat(lit, freak_word_lit(""));
        assert(w.heap && w.length == len && memcmp(w.data, raw, len) == 0);

        /* Unique-pointer ownership: clones must hold distinct storage. */
        freak_word c1 = freak_word_clone(w);
        freak_word c2 = freak_word_clone(c1);
        assert(c1.heap && c2.heap);
        assert(c1.data != w.data && c2.data != c1.data && c2.data != w.data);
        assert(freak_word_eq(w, c1) && freak_word_eq(c1, c2));

        /* Direct self-assignment with a live sibling clone must never UAF or double-free. */
        freak_word_replace_owned(&c1, c1);
        assert(c1.heap && freak_word_eq(c1, c2));

        /* Owned replacement with a fresh clone frees old slot cleanly. */
        freak_word_replace_owned(&c1, freak_word_clone(c1));
        assert(c1.heap && freak_word_eq(c1, c2));

        /* Single-ref self-concat and self-append must never double-free. */
        freak_word self_cat = freak_word_concat(freak_word_lit("x"), freak_word_lit("y"));
        freak_word self_cat_out = freak_word_concat_consuming(self_cat, self_cat, true, true);
        assert(self_cat_out.length == 4 && memcmp(self_cat_out.data, "xyxy", 4) == 0);
        freak_word_release_owned(&self_cat_out);

        freak_word self_app = freak_word_concat(freak_word_lit("p"), freak_word_lit("q"));
        freak_word_append_owned(&self_app, self_app, true);
        assert(self_app.length == 4 && memcmp(self_app.data, "pqpq", 4) == 0);
        freak_word_release_owned(&self_app);

        /* Identity replace("", ...) must return a distinct owned pointer (no borrow cleanup leak). */
        freak_word rep = freak_word_replace(w, freak_word_lit(""), freak_word_lit("z"));
        assert(rep.heap && rep.data != w.data && freak_word_eq(rep, w));
        freak_word_release_owned(&rep);

        /* Transfer owned word to LLVM registry and grow via append (slab -> realloc promotion). */
        int64_t taken = freak_llvm_word_take(c2);
        int64_t grown = freak_llvm_word_append_owned(taken, (int64_t)(uintptr_t)"-llvm-suffix", 0);
        assert(grown != 0);
        freak_word view = freak_llvm_word_view(grown);
        assert(view.length == len + 12);
        assert(memcmp(view.data, raw, len) == 0);
        assert(memcmp((const char*)view.data + len, "-llvm-suffix", 12) == 0);
        freak_llvm_word_release_assigned(grown, 0);

        freak_word_release_owned(&w);
        freak_word_release_owned(&c1);
        free(raw);
    }

#if defined(__SANITIZE_ADDRESS__)
#define FREAK_PROBE_ASAN 1
#elif defined(__has_feature)
#if __has_feature(address_sanitizer)
#define FREAK_PROBE_ASAN 1
#endif
#endif
#if !defined(__wasm__) && !defined(FREAK_PROBE_ASAN) && (UINTPTR_MAX > 0xFFFFFFFFu)
    /* Prove the slab freelist is actually active (not silently disabled) on 64-bit native hosts:
       allocating, releasing, and re-allocating a class-0 small word must reuse the exact slot. */
    freak_word probe1 = freak_word_concat(freak_word_lit("slab-"), freak_word_lit("active"));
    const char* addr1 = probe1.data;
    freak_word_release_owned(&probe1);
    freak_word probe2 = freak_word_concat(freak_word_lit("slab-"), freak_word_lit("reused"));
    assert(probe2.data == addr1);
    freak_word_release_owned(&probe2);
#endif

    /* Test slab class-3 exhaustion (>16 MiB / 256B = 65536 blocks) falls back cleanly to malloc. */
    enum { EXHAUST_COUNT = 65600 };
    freak_word* hold = (freak_word*)malloc(sizeof(freak_word) * EXHAUST_COUNT);
    assert(hold != NULL);
    char big200[201];
    memset(big200, 'm', 200);
    big200[200] = '\0';
    freak_word src200 = freak_word_lit(big200);
    for (int i = 0; i < EXHAUST_COUNT; i++) {
        hold[i] = freak_word_concat(src200, freak_word_lit("!"));
        assert(hold[i].heap && hold[i].length == 201);
    }
    for (int i = 0; i < EXHAUST_COUNT; i++) {
        freak_word_release_owned(&hold[i]);
    }
    free(hold);
}

static void check_empty_words_and_int_conversions(void) {
    /* Live empty values must be safe C strings, unlike a released slot. */
    freak_word empty_sub = freak_word_substring(freak_word_lit("abc"), 0, 0);
    assert(empty_sub.data != NULL && empty_sub.length == 0);
    assert(freak_word_to_int(empty_sub) == 0);
    assert(freak_word_to_num(empty_sub) == 0.0);
    assert(strcmp(freak_word_to_cstr(empty_sub), "") == 0);
    freak_word cat_empty = freak_word_concat(empty_sub, freak_word_lit("ok"));
    assert(freak_word_eq(cat_empty, freak_word_lit("ok")));
    freak_word_release_owned(&cat_empty);

    int64_t arr = freak_array_new();
    freak_word oob = (freak_array_get)(arr, -1);
    assert(oob.data != NULL && oob.length == 0 && strcmp(freak_word_to_cstr(oob), "") == 0);
    freak_word oob_inline = freak_array_get(arr, 999);
    assert(oob_inline.data != NULL && oob_inline.length == 0);

    freak_word rel = freak_word_concat(freak_word_lit("a"), freak_word_lit("b"));
    (freak_word_release_owned)(&rel);
    assert(rel.data == NULL && !rel.heap && rel.length == 0 && rel.char_count == 0);

    freak_word inline_rel = freak_word_concat(freak_word_lit("a"), freak_word_lit("b"));
    freak_word_release_owned(&inline_rel);
    assert(inline_rel.data == NULL && !inline_rel.heap && inline_rel.length == 0 && inline_rel.char_count == 0);

    /* freak_word_lit must evaluate its argument strictly once. */
    lit_side_effect_calls = 0;
    freak_word once = freak_word_lit(lit_side_effect_helper());
    assert(lit_side_effect_calls == 1 && freak_word_eq(once, freak_word_lit("evaluated-once")));

    /* freak_word_from_int must keep heap=true (preserving C ownership-audit control contracts)
       and round-trip cleanly across edge integers. */
    static const int64_t vals[] = { 0, 1, 7, 123, 1234, 65535, 65536, -1, -42, INT64_MAX, INT64_MIN };
    for (size_t i = 0; i < sizeof(vals) / sizeof(vals[0]); i++) {
        freak_word iw = freak_word_from_int(vals[i]);
        assert(iw.heap);
        assert(freak_word_to_int(iw) == vals[i]);
        freak_word_release_owned(&iw);
    }

    /* Exercise 4x dynamic array growth past 256 elements. */
    for (int64_t i = 0; i < 1200; i++) {
        freak_array_push_owned(arr, freak_word_from_int(i));
    }
    assert(freak_array_len(arr) == 1200);
    assert(freak_word_to_int(freak_array_get(arr, 0)) == 0);
    assert(freak_word_to_int(freak_array_get(arr, 1199)) == 1199);
    for (int64_t i = 0; i < 1200; i++) {
        freak_word elem = freak_array_get(arr, i);
        freak_word_release_owned(&elem);
    }
    freak_array_release(arr);
}

static void check_compiler_output(const char* out_path, const char* bad_path) {
    /* Exact 512 KiB boundary + multi-chunk >1 MiB write. */
    assert(freak_compiler_output_begin(freak_word_lit(out_path)) == 1);
    char exact_half_mb[65536];
    memset(exact_half_mb, 'K', sizeof(exact_half_mb));
    freak_word block64k = { exact_half_mb, sizeof(exact_half_mb), sizeof(exact_half_mb), false, false };
    for (int i = 0; i < 8; i++) freak_compiler_output_append(block64k); /* exact 512 KiB */
    freak_compiler_output_append(freak_word_lit(""));
    for (int i = 0; i < 10; i++) freak_compiler_output_append(block64k); /* +640 KiB = 1152 KiB */
    assert(freak_compiler_output_finish() == 1);

    /* Sequence reuse + empty output check on a second write to the same file. */
    assert(freak_compiler_output_begin(freak_word_lit(out_path)) == 1);
    assert(freak_compiler_output_finish() == 1);

    /* Restore expected payload for Python byte check. */
    assert(freak_compiler_output_begin(freak_word_lit(out_path)) == 1);
    for (int i = 0; i < 18; i++) freak_compiler_output_append(block64k);
    assert(freak_compiler_output_finish() == 1);

    /* Opening in a nonexistent directory must fail cleanly and allow reuse afterwards. */
    assert(freak_compiler_output_begin(freak_word_lit(bad_path)) == 0);
}

static void check_sha256_vector(size_t len, const char* expected_hex) {
    int64_t bb = freak_byte_buffer_new();
    for (size_t i = 0; i < len; i++) {
        freak_byte_buffer_write_byte(bb, (int64_t)((i * 31u + 7u) & 0xFFu));
    }
    freak_word digest = freak_fs_sha256_bytes(bb);
    assert(digest.length == 64);
    if (memcmp(digest.data, expected_hex, 64) != 0) {
        fprintf(stderr, "SHA-256 mismatch for len=%zu: got=%s exp=%s\n", len, digest.data, expected_hex);
        exit(2);
    }
    freak_word_release_owned(&digest);
    freak_byte_buffer_release(bb);
}

int main(int argc, char** argv) {
    assert(argc >= 4);
    check_slab_and_ownership();
    check_empty_words_and_int_conversions();
    check_compiler_output(argv[1], argv[2]);
    for (int i = 3; i + 1 < argc; i += 2) {
        size_t len = (size_t)strtoull(argv[i], NULL, 10);
        check_sha256_vector(len, argv[i + 1]);
    }
    printf("RUNTIME_WORD_SLAB_OK\n");
    return 0;
}
"""


def find_clang() -> str:
    for candidate in ("clang", "clang.exe"):
        found = shutil.which(candidate)
        if found:
            return found
    raise RuntimeError("clang not found on PATH")


def main() -> None:
    repo = Path(__file__).resolve().parents[1]
    runtime = repo / "freakc" / "runtime"
    clang = find_clang()
    sha_lengths = [0, 1, 55, 56, 64, 4095, 4096, 4097, 16384, 65536]
    sha_args: list[str] = []
    for length in sha_lengths:
        payload = bytes((i * 31 + 7) & 0xFF for i in range(length))
        sha_args.extend([str(length), hashlib.sha256(payload).hexdigest()])

    with tempfile.TemporaryDirectory(prefix="freak-word-slab-") as td:
        work = Path(td)
        probe_c = work / "probe.c"
        probe_c.write_text(C_PROBE, encoding="utf-8")
        modes = [
            ("ownership-audit", ["-DFREAK_C_RUNTIME_OWNERSHIP_AUDIT=1", "-DFREAK_RUNTIME_OWNERSHIP_AUDIT=1"]),
            ("concat-and-ownership-audit", [
                "-DFREAK_C_RUNTIME_OWNERSHIP_AUDIT=1",
                "-DFREAK_RUNTIME_OWNERSHIP_AUDIT=1",
                "-DFREAK_WORD_CONCAT_AUDIT=1",
            ]),
        ]
        for label, extra_defs in modes:
            exe = work / f"probe_{label}{'.exe' if os.name == 'nt' else ''}"
            out_file = work / f"emit_{label}.txt"
            bad_file = work / "no-such-dir" / "emit.txt"
            probe_obj = work / f"probe_{label}.o"
            rt_obj = work / f"rt_{label}.o"
            c_probe = [
                clang, "-c", "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror",
                "-Wno-unused-function", f"-I{runtime}", *extra_defs,
                str(probe_c), "-o", str(probe_obj),
            ]
            c_rt = [
                clang, "-c", "-std=c11", "-O2",
                "-Werror=implicit-function-declaration",
                "-Werror=pointer-to-int-cast",
                "-Werror=int-to-pointer-cast",
                "-Werror=incompatible-pointer-types",
                f"-I{runtime}", *extra_defs,
                str(runtime / "freak_runtime.c"), "-o", str(rt_obj),
            ]
            c_link = [clang, str(probe_obj), str(rt_obj), "-o", str(exe)]
            if os.name == "nt":
                c_link.append("-lws2_32")
            else:
                c_link.append("-lm")
            for step_name, cmd in (("probe", c_probe), ("runtime", c_rt), ("link", c_link)):
                res = subprocess.run(cmd, capture_output=True, text=True)
                assert res.returncode == 0, f"{label} {step_name} failed:\n{res.stdout}\n{res.stderr}"
            run = subprocess.run([str(exe), str(out_file), str(bad_file), *sha_args], capture_output=True, text=True)
            assert run.returncode == 0 and "RUNTIME_WORD_SLAB_OK" in run.stdout, (
                f"{label} run failed (rc={run.returncode}):\n{run.stdout}\n{run.stderr}"
            )
            emitted = out_file.read_bytes()
            expected = b"K" * (18 * 65536)
            assert emitted == expected, f"{label} compiler output mismatch: {len(emitted)} vs {len(expected)}"
            print(f"PASS {label}")

        # Verify linker --wrap=freak_word_clone still intercepts calls (v3_v4_word_call_borrowing contract).
        if sys.platform.startswith("linux"):
            wrap_c = work / "wrap.c"
            wrap_c.write_text(
                '#include "freak_runtime.h"\n'
                '#include <assert.h>\n'
                'static int wrapped_calls = 0;\n'
                'freak_word __real_freak_word_clone(freak_word s);\n'
                'freak_word __wrap_freak_word_clone(freak_word s) {\n'
                '    wrapped_calls++; return __real_freak_word_clone(s);\n'
                '}\n'
                'int main(void) {\n'
                '    freak_word a = freak_word_concat(freak_word_lit("a"), freak_word_lit("b"));\n'
                '    freak_word b = freak_word_clone(a);\n'
                '    assert(wrapped_calls == 1 && b.data != a.data);\n'
                '    freak_word_release_owned(&a); freak_word_release_owned(&b);\n'
                '    return 0;\n'
                '}\n',
                encoding="utf-8",
            )
            wrap_exe = work / "wrap_probe"
            cmd = [clang, "-std=c11", "-O2", f"-I{runtime}", str(wrap_c), str(runtime / "freak_runtime.c"),
                   "-Wl,--wrap=freak_word_clone", "-lm", "-o", str(wrap_exe)]
            res = subprocess.run(cmd, capture_output=True, text=True)
            assert res.returncode == 0, f"wrap compile failed:\n{res.stdout}\n{res.stderr}"
            run = subprocess.run([str(wrap_exe)], capture_output=True, text=True)
            assert run.returncode == 0, f"wrap run failed:\n{run.stdout}\n{run.stderr}"
            print("PASS wrap-freak_word_clone")

    print("V3.5 runtime word slab & staged output: PASS")


if __name__ == "__main__":
    main()
