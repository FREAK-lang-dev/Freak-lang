#!/usr/bin/env python3
"""Exercise the V3.5 small-word slab, int-word cache, 4x array growth,
512 KiB compiler output staging buffer, and SHA-256 parity under strict
ownership and concat audits (-std=c11 -Werror).
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

PROGRAM = r'''
#include "freak_runtime.h"
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

extern int64_t freak_compiler_output_begin(freak_word path);
extern void freak_compiler_output_append(freak_word text);
extern int64_t freak_compiler_output_finish(void);

static void test_slab_and_refcount(void) {
    /* Exercise all 4 slab classes (<=24, <=56, <=120, <=248) plus malloc fallback (>248). */
    const size_t sizes[] = { 1, 12, 23, 24, 25, 55, 56, 119, 120, 247, 248, 249, 512 };
    for (size_t i = 0; i < sizeof(sizes) / sizeof(sizes[0]); i++) {
        size_t n = sizes[i];
        char* raw = (char*)malloc(n + 1);
        assert(raw != NULL);
        memset(raw, (int)('a' + (i % 26)), n);
        raw[n] = '\0';
        freak_word lit = freak_word_lit(raw);
        freak_word w = freak_word_concat(lit, freak_word_lit("!"));
        freak_word c1 = freak_word_clone(w);
        freak_word c2 = freak_word_clone(c1);
        assert(freak_word_eq(w, c1));
        assert(freak_word_eq(c1, c2));
        /* Self-assign with cloned RHS (matching emit_c: x = x) must preserve content and balance rc. */
        freak_word_replace_owned(&c1, freak_word_clone(c1));
        assert(c1.length == n + 1 && c1.data[n] == '!');
        /* Appending to a shared slab word must COW without mutating sibling clones. */
        freak_word_append_owned(&c1, freak_word_lit("?"), false);
        assert(c1.length == n + 2 && c1.data[n + 1] == '?');
        assert(c2.length == n + 1 && c2.data[n] == '!');
        /* Consuming self-concat on shared slab clones (same pointer, both released). */
        freak_word s1 = freak_word_clone(c2);
        freak_word s2 = freak_word_clone(c2);
        freak_word doubled = freak_word_concat_consuming(s1, s2, true, true);
        assert(doubled.length == (n + 1) * 2);
        assert(memcmp(doubled.data, c2.data, n + 1) == 0);
        assert(memcmp(doubled.data + n + 1, c2.data, n + 1) == 0);
        freak_word_release_owned(&doubled);
        freak_word_release_owned(&c1);
        freak_word_release_owned(&c2);
        freak_word_release_owned(&w);
        free(raw);
    }

    /* Exercise LLVM take on shared slab word (must copy so LLVM owner is unique). */
    freak_word shared = freak_word_concat(freak_word_lit("shared_"), freak_word_lit("slab"));
    freak_word keep = freak_word_clone(shared);
    int64_t llvm_handle = freak_llvm_word_take(shared);
    freak_word_release_owned(&keep);
    freak_llvm_word_release_assigned(llvm_handle, 0);
}

static void test_int_word_cache(void) {
    const int64_t vals[] = { 0, 1, 7, 42, 999, 12345, 65535, 65536, -1, -99999 };
    for (size_t i = 0; i < sizeof(vals) / sizeof(vals[0]); i++) {
        int64_t v = vals[i];
        freak_word w = freak_word_from_int(v);
        assert(freak_word_to_int(w) == v);
        if (v >= 0 && v < 65536) {
            assert(!w.heap);
            /* Substring of cached int word must decode its sliced digits, not the full slot! */
            if (v == 12345) {
                freak_word sub = freak_word_substring(w, 0, 2);
                assert(freak_word_to_int(sub) == 12);
                freak_word_release_owned(&sub);
            }
        }
        freak_word_release_owned(&w);
    }
}

static void test_array_growth_and_push_owned(void) {
    int64_t arr = freak_array_new();
    for (int64_t i = 0; i < 2048; i++) {
        freak_word w = freak_word_from_int(i);
        freak_array_push_owned(arr, w);
    }
    assert(freak_array_len(arr) == 2048);
    assert(freak_word_to_int(freak_array_get(arr, 0)) == 0);
    assert(freak_word_to_int(freak_array_get(arr, 1024)) == 1024);
    assert(freak_word_to_int(freak_array_get(arr, 2047)) == 2047);
    freak_array_release(arr);
}

static void test_compiler_output_buffer(const char* out_path) {
    assert(freak_compiler_output_begin(freak_word_lit(out_path)) == 1);
    /* Write >1 MiB across small appends and one large >512 KiB append. */
    for (int i = 0; i < 40000; i++) {
        freak_compiler_output_append(freak_word_lit("line_payload_0123456789\n"));
    }
    size_t big_len = 600 * 1024;
    char* big = (char*)malloc(big_len + 1);
    assert(big != NULL);
    memset(big, 'Z', big_len);
    big[big_len] = '\0';
    freak_word big_w = freak_word_own(big, big_len);
    freak_compiler_output_append(big_w);
    freak_word_release_owned(&big_w);
    assert(freak_compiler_output_finish() == 1);
}

static void test_sha256_sizes(void) {
    const size_t lens[] = { 0, 1, 64, 4095, 4096, 4097, 65536 };
    for (size_t i = 0; i < sizeof(lens) / sizeof(lens[0]); i++) {
        size_t n = lens[i];
        int64_t bb = freak_byte_buffer_new();
        for (size_t j = 0; j < n; j++) {
            freak_byte_buffer_write_byte(bb, (int64_t)((j * 31 + 7) & 0xFF));
        }
        freak_word digest = freak_fs_sha256_bytes(bb);
        printf("SHA:%zu:%s\n", n, freak_word_to_cstr(digest));
        freak_word_release_owned(&digest);
        freak_byte_buffer_release(bb);
    }
}

int main(int argc, char** argv) {
    assert(argc == 2);
    test_slab_and_refcount();
    test_int_word_cache();
    test_array_growth_and_push_owned();
    test_compiler_output_buffer(argv[1]);
    test_sha256_sizes();
    puts("WORD_SLAB_RUNTIME_OK");
    return 0;
}
'''


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--clang", default=os.environ.get("FREAK_CLANG") or shutil.which("clang"))
    parser.add_argument("--sanitize", action="store_true")
    args = parser.parse_args()
    if not args.clang:
        raise SystemExit("clang is required")
    repo = Path(__file__).resolve().parents[1]

    with tempfile.TemporaryDirectory(prefix="freak-v35-word-slab-") as tmp:
        work = Path(tmp)
        src = work / "word_slab_test.c"
        src.write_text(PROGRAM, encoding="utf-8")

        for mode, extra in [
            ("ownership", ["-DFREAK_RUNTIME_OWNERSHIP_AUDIT", "-DFREAK_C_RUNTIME_OWNERSHIP_AUDIT"]),
            ("ownership-concat", ["-DFREAK_RUNTIME_OWNERSHIP_AUDIT", "-DFREAK_C_RUNTIME_OWNERSHIP_AUDIT", "-DFREAK_WORD_CONCAT_AUDIT"]),
        ]:
            binary = work / (f"test_{mode}.exe" if os.name == "nt" else f"test_{mode}")
            cmd = [
                args.clang, "-std=c11", "-O2", "-Werror", "-Wno-deprecated-declarations",
                *extra,
                "-I", str(repo / "freakc/runtime"),
                str(src), str(repo / "freakc/runtime/freak_runtime.c"),
                "-o", str(binary),
            ]
            if args.sanitize:
                cmd += ["-fsanitize=address,undefined", "-g"]
            cmd += ["-lws2_32"] if os.name == "nt" else ["-lm"]
            subprocess.run(cmd, check=True, timeout=120)

            out_file = work / f"compiler_out_{mode}.txt"
            res = subprocess.run([str(binary), str(out_file)], check=True, capture_output=True, text=True, timeout=60)
            assert "WORD_SLAB_RUNTIME_OK" in res.stdout, res.stdout

            # Verify exact buffered compiler output contents (40000 * 24 + 600 KiB)
            expected_bytes = (b"line_payload_0123456789\n" * 40000) + (b"Z" * (600 * 1024))
            actual_bytes = out_file.read_bytes()
            assert actual_bytes == expected_bytes, f"{mode}: buffered output mismatch ({len(actual_bytes)} vs {len(expected_bytes)})"

            # Verify SHA-256 digests against Python hashlib across small and >=4 KiB CNG sizes
            for line in res.stdout.splitlines():
                if line.startswith("SHA:"):
                    _, slen, got_hex = line.split(":")
                    n = int(slen)
                    payload = bytes(((j * 31 + 7) & 0xFF) for j in range(n))
                    exp_hex = hashlib.sha256(payload).hexdigest()
                    assert got_hex == exp_hex, f"{mode}: SHA-256 mismatch for len={n}: {got_hex} != {exp_hex}"

    print("PASS: v3_v35_runtime_word_slab (ownership + concat audits, buffered output, SHA-256 parity)")


if __name__ == "__main__":
    main()
