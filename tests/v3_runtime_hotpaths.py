#!/usr/bin/env python3
"""Stress, concurrency, slab metadata, and ownership tests for runtime hot paths."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HARNESS_C = r'''
#include "freak_runtime.h"
#include <assert.h>
#include <limits.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#ifdef _WIN32
#include <windows.h>
#else
#include <pthread.h>
#endif

extern int64_t freak_llvm_word_from_int(int64_t);
extern int64_t freak_llvm_word_to_int(int64_t);
extern int64_t freak_llvm_word_concat(int64_t, int64_t);
extern int64_t freak_llvm_word_clone(int64_t);
extern int64_t freak_llvm_word_eq(int64_t, int64_t);
extern int64_t freak_llvm_word_append_owned(int64_t, int64_t, int64_t);
extern void freak_llvm_word_release_replaced(int64_t, int64_t);
extern int64_t freak_llvm_word_try_adopt_sized(int64_t, size_t);
extern int64_t freak_llvm_word_from_num(int64_t);
extern int64_t freak_llvm_format_num(int64_t);
extern int64_t freak_llvm_char_to_word(int64_t);
extern int64_t freak_llvm_array_new(void);
extern void freak_llvm_array_push(int64_t, int64_t);
extern int64_t freak_llvm_word_join_owned(int64_t);

static int64_t double_bits(double d) {
    int64_t bits;
    memcpy(&bits, &d, sizeof(bits));
    return bits;
}

static void check_uncommitted_and_foreign_pointers(void) {
    /* Allocate a C-owned slab word BEFORE any LLVM slab adopt so Windows
       exercises the uncommitted metadata page high-water guard. */
    freak_word c_only = freak_word_from_int(42);
    assert(c_only.heap && c_only.length == 2);
    size_t len = 999;
    size_t sc = 999;
    char stack_buf[32] = "stack_local";
    assert(freak_llvm_word_owned_size((int64_t)(uintptr_t)c_only.data, &len) == 0);
    assert(len == 999);
    assert(freak_llvm_word_share((int64_t)(uintptr_t)c_only.data) == 0);
    assert(freak_llvm_word_scalar_cache_get((int64_t)(uintptr_t)c_only.data, &sc) == 0);
    freak_llvm_word_release_replaced((int64_t)(uintptr_t)c_only.data, 0);
    assert(strcmp(c_only.data, "42") == 0);

    assert(freak_llvm_word_owned_size(0, &len) == 0);
    assert(freak_llvm_word_owned_size((int64_t)(uintptr_t)"literal", &len) == 0);
    assert(freak_llvm_word_owned_size((int64_t)(uintptr_t)stack_buf, &len) == 0);
    assert(freak_llvm_word_share((int64_t)(uintptr_t)"literal") == 0);
    freak_llvm_word_release_replaced((int64_t)(uintptr_t)"literal", 0);
    freak_llvm_word_release_replaced((int64_t)(uintptr_t)stack_buf, 0);
    freak_llvm_word_release_replaced(0, 0);
    freak_word_release_owned(&c_only);
}

static void check_slab_meta_and_promotion(void) {
    static const size_t sizes[] = {0, 1, 31, 32, 63, 64, 127, 128, 255, 256, 300, 4096};
    for (size_t i = 0; i < sizeof(sizes) / sizeof(sizes[0]); i++) {
        size_t n = sizes[i];
        char* buf = freak_word_buf_alloc_bytes(n + 1);
        assert(buf != NULL);
        if (n > 0) memset(buf, (int)('a' + (i % 26)), n);
        buf[n] = '\0';
        int64_t w = freak_llvm_word_adopt_sized((int64_t)(uintptr_t)buf, n);
        assert(w == (int64_t)(uintptr_t)buf);
        assert(freak_llvm_word_try_adopt_sized(w, n) == w);
        assert(freak_llvm_word_try_adopt_sized(w, n + 1) == 0);
        size_t got = SIZE_MAX;
        assert(freak_llvm_word_owned_size(w, &got) == 1 && got == n);
        assert(freak_llvm_word_size(w) == n);
        /* Interior pointers into a live slab/heap word must never look owned. */
        if (n >= 2) {
            size_t interior_len = 777;
            assert(freak_llvm_word_owned_size(w + 1, &interior_len) == 0);
            assert(interior_len == 777);
            assert(freak_llvm_word_share(w + 1) == 0);
            freak_llvm_word_release_replaced(w + 1, 0);
        }
        if (n >= 20) {
            size_t interior_len = 888;
            assert(freak_llvm_word_owned_size(w + 16, &interior_len) == 0);
            assert(interior_len == 888);
        }
        size_t sc = 0;
        assert(freak_llvm_word_scalar_cache_get(w, &sc) == 0);
        freak_llvm_word_scalar_cache_set(w, n);
        assert(freak_llvm_word_scalar_cache_get(w, &sc) == 1 && sc == n);
        assert(freak_llvm_word_share(w) == w);
        freak_llvm_word_release_assigned(w, w);
        assert(freak_llvm_word_owned_size(w, &got) == 1 && got == n);
        freak_llvm_word_release_assigned(w, 0);
        assert(freak_llvm_word_owned_size(w, &got) == 0);
    }

    /* Slab-to-heap append promotion across 32B -> >64B -> >256B -> >4096B. */
    int64_t s = freak_llvm_word_concat((int64_t)(uintptr_t)"seed", (int64_t)(uintptr_t)"_0123");
    size_t expected_len = 9;
    static const size_t growths[] = {60, 260, 4100};
    for (size_t g = 0; g < sizeof(growths) / sizeof(growths[0]); g++) {
        size_t add = growths[g];
        char* chunk = freak_word_buf_alloc_bytes(add + 1);
        memset(chunk, 'x', add);
        chunk[add] = '\0';
        int64_t suffix = freak_llvm_word_adopt_sized((int64_t)(uintptr_t)chunk, add);
        s = freak_llvm_word_append_owned(s, suffix, 1);
        expected_len += add;
        size_t got = 0;
        assert(freak_llvm_word_owned_size(s, &got) == 1 && got == expected_len);
    }
    /* Self-append and shared-ref CoW append. */
    int64_t self = freak_llvm_word_concat((int64_t)(uintptr_t)"ab", (int64_t)(uintptr_t)"cd");
    self = freak_llvm_word_append_owned(self, self, 0);
    assert(freak_llvm_word_size(self) == 8 && strcmp((const char*)(uintptr_t)self, "abcdabcd") == 0);
    int64_t shared = freak_llvm_word_share(self);
    assert(shared == self);
    int64_t cow = freak_llvm_word_append_owned(shared, (int64_t)(uintptr_t)"_xy", 0);
    assert(cow != self);
    assert(strcmp((const char*)(uintptr_t)self, "abcdabcd") == 0);
    assert(strcmp((const char*)(uintptr_t)cow, "abcdabcd_xy") == 0);
    assert(freak_llvm_word_eq(self, self) == 1);
    assert(freak_llvm_word_eq(0, 0) == 1);
    assert(freak_llvm_word_eq(self, cow) == 0);
    freak_llvm_word_release_replaced(cow, 0);
    freak_llvm_word_release_replaced(self, 0);
    freak_llvm_word_release_replaced(s, 0);
}

static void check_integers(void) {
    static const int64_t vals[] = {
        0, 1, -1, 9, 10, 99, 100, 999, 1000, 9999, -9999,
        123456789012345LL, -123456789012345LL, INT64_MAX, INT64_MIN
    };
    for (size_t i = 0; i < sizeof(vals) / sizeof(vals[0]); i++) {
        int64_t v = vals[i];
        char expected[32];
        snprintf(expected, sizeof(expected), "%lld", (long long)v);
        size_t elen = strlen(expected);

        freak_word cw = freak_word_from_int(v);
        assert(cw.heap && cw.length == elen && strcmp(cw.data, expected) == 0);
        freak_word_release_owned(&cw);

        int64_t lw = freak_llvm_word_from_int(v);
        size_t got = 0;
        assert(freak_llvm_word_owned_size(lw, &got) == 1 && got == elen);
        assert(strcmp((const char*)(uintptr_t)lw, expected) == 0);
        assert(freak_llvm_word_to_int(lw) == v);
        freak_llvm_word_release_replaced(lw, 0);

        int64_t b = freak_word_builder_new();
        freak_word_builder_append_int(b, v);
        freak_word bw = freak_word_builder_finish(b);
        assert(bw.length == elen && strcmp(bw.data, expected) == 0);
        freak_word_release_owned(&bw);
    }
    assert(freak_llvm_word_to_int((int64_t)(uintptr_t)"  +42") == 42);
    assert(freak_llvm_word_to_int((int64_t)(uintptr_t)"  -7") == -7);
    assert(freak_llvm_word_to_int(0) == 0);
}

static void check_ascii_nums_chars_and_joins(void) {
    freak_word raw = freak_word_lit(" \t\n\v\f\rAbC-\xc3\xa9-z! \r\n\t ");
    freak_word trimmed = freak_word_trim(raw);
    freak_word upper = freak_word_to_upper(trimmed);
    freak_word lower = freak_word_to_lower(upper);
    assert(strcmp(trimmed.data, "AbC-\xc3\xa9-z!") == 0);
    assert(strcmp(upper.data, "ABC-\xc3\xa9-Z!") == 0);
    assert(strcmp(lower.data, "abc-\xc3\xa9-z!") == 0);
    freak_word_release_owned(&lower);
    freak_word_release_owned(&upper);
    freak_word_release_owned(&trimmed);

    const char embedded[] = {'a', '\0', 'Z', ' '};
    freak_word ew = {embedded, 4, 4, false};
    freak_word eu = freak_word_to_upper(ew);
    freak_word el = freak_word_to_lower(ew);
    assert(eu.length == 4 && eu.data[0] == 'A' && eu.data[1] == '\0' && eu.data[2] == 'Z');
    assert(el.length == 4 && el.data[0] == 'a' && el.data[1] == '\0' && el.data[2] == 'z');
    freak_word_release_owned(&el);
    freak_word_release_owned(&eu);

    /* num_to_fixed >128B fallback */
    freak_word big_fixed = freak_num_to_fixed(1e300, 2);
    assert(big_fixed.length > 256);
    freak_word_release_owned(&big_fixed);

    freak_word fn = freak_format_num(3.14159265);
    int64_t lfn = freak_llvm_format_num(double_bits(3.14159265));
    int64_t lwn = freak_llvm_word_from_num(double_bits(-1234.5));
    assert(strcmp(fn.data, (const char*)(uintptr_t)lfn) == 0);
    assert(strcmp((const char*)(uintptr_t)lwn, "-1234.5") == 0);
    freak_llvm_word_release_replaced(lwn, 0);
    freak_llvm_word_release_replaced(lfn, 0);
    freak_word_release_owned(&fn);

    freak_word ishort = freak_interpolate("n=%d s=%s", 7, "ok");
    assert(strcmp(ishort.data, "n=7 s=ok") == 0);
    freak_word_release_owned(&ishort);
    char big_arg[300];
    memset(big_arg, 'q', 299);
    big_arg[299] = '\0';
    freak_word ilong = freak_interpolate("prefix:%s:suffix", big_arg);
    assert(ilong.length == 299 + 14);
    freak_word_release_owned(&ilong);

    freak_word c0 = freak_char_to_word(0);
    freak_word c1 = freak_char_to_word('A');
    freak_word c2 = freak_char_to_word(0xE9);
    freak_word c3 = freak_char_to_word(0x2603);
    freak_word c4 = freak_char_to_word(0x1F600);
    freak_word csur = freak_char_to_word(0xD800);
    assert(c0.length == 1 && c0.data[0] == '\0');
    assert(c1.length == 1 && c1.data[0] == 'A');
    assert(c2.length == 2 && c3.length == 3 && c4.length == 4);
    assert(csur.length == 3 && (unsigned char)csur.data[0] == 0xEF && (unsigned char)csur.data[1] == 0xBF && (unsigned char)csur.data[2] == 0xBD);
    freak_word_release_owned(&csur);
    freak_word_release_owned(&c4);
    freak_word_release_owned(&c3);
    freak_word_release_owned(&c2);
    freak_word_release_owned(&c1);
    freak_word_release_owned(&c0);

    int64_t lcsur = freak_llvm_char_to_word(0xD800);
    assert(freak_llvm_word_size(lcsur) == 3);
    freak_llvm_word_release_replaced(lcsur, 0);

    /* llvm_word_join_owned: <=64 stack cache and >64 dynamic cache */
    static const int64_t counts[2] = {5, 100};
    for (int ci = 0; ci < 2; ci++) {
        int64_t arr = freak_llvm_array_new();
        for (int64_t k = 0; k < counts[ci]; k++) {
            freak_llvm_array_push(arr, freak_llvm_word_from_int(k % 10));
        }
        int64_t joined = freak_llvm_word_join_owned(arr);
        assert(freak_llvm_word_size(joined) == (size_t)counts[ci]);
        freak_llvm_word_release_replaced(joined, 0);
    }

    /* List<int>, List<bool>, List<num> stack-formatted join */
    int64_t li = freak_v3_array_new(FREAK_V3_INT);
    freak_v3_array_push(li, -5);
    freak_v3_array_push(li, 0);
    freak_v3_array_push(li, 42);
    freak_word lj = freak_v3_array_join(li, freak_word_lit(","), 0);
    assert(strcmp(lj.data, "-5,0,42") == 0);
    freak_word_release_owned(&lj);
    freak_word lb = freak_v3_array_join(li, freak_word_lit("|"), 2);
    assert(strcmp(lb.data, "true|false|true") == 0);
    freak_word_release_owned(&lb);
    freak_v3_array_release(li);

    int64_t ln = freak_v3_array_new(FREAK_V3_NUM);
    freak_v3_array_push(ln, double_bits(1.5));
    freak_v3_array_push(ln, double_bits(-2.25));
    freak_word lnj = freak_v3_array_join(ln, freak_word_lit(";"), 1);
    assert(strcmp(lnj.data, "1.5;-2.25") == 0);
    freak_word_release_owned(&lnj);
    freak_v3_array_release(ln);
}

#define STRESS_THREADS 4
#define STRESS_ITERS 20000
#define HANDOFF_ITEMS 256

static freak_word handoff_words[STRESS_THREADS][HANDOFF_ITEMS];

static void thread_stress_body(int tid) {
    static const size_t lens[4] = {12, 48, 96, 200};
    for (int i = 0; i < STRESS_ITERS; i++) {
        size_t n = lens[(i + tid) & 3];
        char* buf = freak_word_buf_alloc_bytes(n + 1);
        assert(buf != NULL);
        char tag = (char)('0' + ((tid + i) & 7));
        memset(buf, tag, n);
        buf[n] = '\0';
        freak_word w = freak_word_own(buf, n);
        assert(w.data[0] == tag && w.data[n - 1] == tag);
        freak_word_release_owned(&w);
    }
    for (int i = 0; i < HANDOFF_ITEMS; i++) {
        handoff_words[tid][i] = freak_word_from_int((int64_t)tid * 100000 + i);
    }
}

#ifdef _WIN32
static DWORD WINAPI stress_proc(LPVOID arg) {
    thread_stress_body((int)(intptr_t)arg);
    return 0;
}
#else
static void* stress_proc(void* arg) {
    thread_stress_body((int)(intptr_t)arg);
    return NULL;
}
#endif

static void check_multithreaded_tls_slab(void) {
#ifdef _WIN32
    HANDLE threads[STRESS_THREADS];
    for (int t = 0; t < STRESS_THREADS; t++) {
        threads[t] = CreateThread(NULL, 0, stress_proc, (LPVOID)(intptr_t)t, 0, NULL);
        assert(threads[t] != NULL);
    }
    for (int t = 0; t < STRESS_THREADS; t++) {
        assert(WaitForSingleObject(threads[t], INFINITE) == WAIT_OBJECT_0);
        CloseHandle(threads[t]);
    }
#else
    pthread_t threads[STRESS_THREADS];
    for (int t = 0; t < STRESS_THREADS; t++) {
        assert(pthread_create(&threads[t], NULL, stress_proc, (void*)(intptr_t)t) == 0);
    }
    for (int t = 0; t < STRESS_THREADS; t++) {
        assert(pthread_join(threads[t], NULL) == 0);
    }
#endif
    /* Cross-thread release on the main thread verifies handoff safety. */
    for (int t = 0; t < STRESS_THREADS; t++) {
        for (int i = 0; i < HANDOFF_ITEMS; i++) {
            char expected[32];
            snprintf(expected, sizeof(expected), "%lld", (long long)((int64_t)t * 100000 + i));
            assert(strcmp(handoff_words[t][i].data, expected) == 0);
            freak_word_release_owned(&handoff_words[t][i]);
        }
    }
}

int main(int argc, char** argv) {
    if (argc > 1 && strcmp(argv[1], "leak-llvm") == 0) {
        (void)freak_llvm_word_from_int(123);
        return 0;
    }
    if (argc > 1 && strcmp(argv[1], "leak-c") == 0) {
        (void)freak_word_from_int(456);
        return 0;
    }
    check_uncommitted_and_foreign_pointers();
    check_slab_meta_and_promotion();
    check_integers();
    check_ascii_nums_chars_and_joins();
    check_multithreaded_tls_slab();
    puts("RUNTIME_HOTPATHS_OK");
    return 0;
}
'''

E2E_FK = r'''
task main() {
    pilot mut total: int = 0
    pilot mut i: int = 0
    repeat until i >= 2000 {
        pilot s: word = word_from_int(i)
        pilot t: word = ("x_" + s).to_upper().trim()
        total = total + t.length() + word_to_int(s)
        i = i + 1
    }
    say word_from_int(total)
}
'''


def run_checked(cmd: list[str], env: dict[str, str], expected_rc: int = 0, label: str = "") -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=180)
    if proc.returncode != expected_rc:
        raise AssertionError(
            f"{label or cmd} exited {proc.returncode} (expected {expected_rc})\n"
            f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
        )
    return proc


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("freak", nargs="?", type=Path)
    ap.add_argument("--runtime-root", type=Path)
    args = ap.parse_args()

    repo = Path(__file__).resolve().parents[1]
    rt = (args.runtime_root or (repo / "freakc/runtime")).resolve()
    clang = os.environ.get("FREAK_CLANG") or shutil.which("clang")
    if not clang:
        raise RuntimeError("clang is required")
    suffix = ".exe" if sys.platform == "win32" else ""
    base_libs = ["-lws2_32"] if sys.platform == "win32" else ["-lm", "-pthread"]
    audits = ["-DFREAK_RUNTIME_OWNERSHIP_AUDIT=1", "-DFREAK_C_RUNTIME_OWNERSHIP_AUDIT=1"]

    env = os.environ.copy()
    if sys.platform == "win32":
        env["PATH"] = str(Path(clang).parent) + os.pathsep + env.get("PATH", "")
    else:
        env.setdefault("ASAN_OPTIONS", "detect_leaks=0")
        env.setdefault("UBSAN_OPTIONS", "print_stacktrace=1:halt_on_error=1")

    modes: list[tuple[str, list[str]]] = [
        ("slab-opt", ["-O2", *audits] + ([] if sys.platform == "win32" else ["-fsanitize=undefined", "-fno-omit-frame-pointer"])),
    ]
    if sys.platform != "win32":
        modes.append(("asan-ubsan", ["-O1", "-fsanitize=address,undefined", "-fno-omit-frame-pointer", *audits]))

    with tempfile.TemporaryDirectory(prefix="freak-hotpaths-") as tmp:
        root = Path(tmp)
        harness = root / "hotpaths.c"
        harness.write_text(HARNESS_C, encoding="utf-8")

        for mode_name, flags in modes:
            exe = root / f"hotpaths_{mode_name}{suffix}"
            run_checked(
                [clang, *flags, f"-I{rt}", str(harness), str(rt / "freak_runtime.c"), str(rt / "freak_llvm_runtime.c"), *base_libs, "-o", str(exe)],
                env, 0, f"compile {mode_name}",
            )
            res = run_checked([str(exe)], env, 0, f"run {mode_name}")
            assert "RUNTIME_HOTPATHS_OK" in res.stdout.splitlines(), res.stdout + res.stderr
            run_checked([str(exe), "leak-llvm"], env, 86, f"leak-llvm {mode_name}")
            run_checked([str(exe), "leak-c"], env, 87, f"leak-c {mode_name}")
            print(f"PASS hotpaths {mode_name} (main + leak-llvm=86 + leak-c=87)", flush=True)

        if args.freak:
            freak = args.freak.resolve()
            env_fk = env.copy()
            if (freak.parent.parent / "runtime").is_dir():
                env_fk["FREAK_HOME"] = str(freak.parent.parent)
            else:
                env_fk.setdefault("FREAK_HOME", str(repo))
            expected_total = sum(len(f"X_{i}") + i for i in range(2000))
            for backend in ("c", "llvm"):
                bdir = root / f"fk_{backend}"
                bdir.mkdir()
                fk = bdir / "hot.fk"
                fk.write_text(E2E_FK, encoding="utf-8")
                out_bin = bdir / f"hot{suffix}"
                proc = subprocess.run(
                    [str(freak), "build", str(fk), f"--{backend}", "--O2"],
                    cwd=bdir, env=env_fk, capture_output=True, text=True, timeout=180,
                )
                assert proc.returncode == 0, proc.stdout + proc.stderr
                out_run = run_checked([str(out_bin)], env_fk, 0, f"run {backend}")
                assert out_run.stdout.strip() == str(expected_total), (backend, out_run.stdout, expected_total)
                print(f"PASS hotpaths e2e {backend}: {expected_total}", flush=True)

    print("V3 runtime hot-paths: PASS", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
