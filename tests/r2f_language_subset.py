#!/usr/bin/env python3
"""End-to-end tests for the expanded standalone R2F ABI-1 language subset."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
EXP = ROOT / "freakc/runtime/experimental"
TARGET = "x86_64-unknown-linux-gnu"
GCC = "/usr/bin/gcc"

LANG_FK = """extern task r2f_ext_tag(p: opaque_const_ptr, n: int) -> int

task r2f_arith_add(a: int, b: int) -> int { give back a + b }
task r2f_arith_sub(a: int, b: int) -> int { give back a - b }
task r2f_arith_mul(a: int, b: int) -> int { give back a * b }
task r2f_arith_div(a: int, b: int) -> int { give back a / b }
task r2f_arith_mod(a: int, b: int) -> int { give back a % b }
task r2f_arith_neg(a: int) -> int { give back -a }
task r2f_arith_bnot(a: int) -> int { give back ~a }
task r2f_arith_min() -> int { give back -9223372036854775808 }

task r2f_bool_check(a: int, b: int) -> int {
    pilot acc = 0
    if (b != 0) and ((a / b) > 2) { acc += 1 }
    if (b == 0) or ((a % b) == 0) { acc += 2 }
    if not (a < b) { acc += 4 }
    if (a == b) == (not (a != b)) { acc += 8 }
    if (a >= b) and true { acc += 16 }
    if (a <= b) and false { acc += 32 }
    give back acc
}

task r2f_classify(x: int) -> int {
    if x < 0 {
        give back -1
    } else if x == 0 {
        give back 0
    } else if x <= 10 {
        give back 1
    } else {
        give back 2
    }
}

task r2f_locals_and_loops(n: int) -> int {
    fixed pilot start: int = 1
    grounded pilot bonus = 5
    pilot mut sum = start - start
    {
        pilot tmp = 3
        tmp ^= 1
        sum += tmp
    }
    pilot i = 0
    repeat while i < n {
        i += 1
        if i == 3 { continue }
        if i == 8 { break }
        sum += i
    }
    pilot u = 0
    repeat until u >= 4 {
        u += 1
        sum += u * 10
    }
    repeat n times with k {
        if k == 2 { continue }
        sum += k * 100
    }
    pilot cnt = 0
    repeat 5 times {
        cnt += 1
    }
    sum += cnt + bonus
    sum -= 2
    sum *= 2
    sum /= 2
    give back sum
}

task r2f_call_entry(p: opaque_const_ptr, x: int) -> int {
    r2f_noop_helper(x)
    pilot a = r2f_fwd_helper(p, x + 1)
    pilot b = r2f_math_helper(a, x)
    give back b + r2f_math_helper(1, 2)
}

task r2f_noop_helper(x: int) -> int {
    give back x + 7
}

task r2f_fwd_helper(p: opaque_const_ptr, n: int) -> int {
    give back r2f_ext_tag(p, n) + r2f_math_helper(n, 3)
}

task r2f_math_helper(a: int, b: int) -> int {
    give back a * 2 + b
}
"""

PROVIDER_FK = """task r2f_ext_tag(p: opaque_const_ptr, n: int) -> int {
    give back n + 10
}
"""

LANG_HARNESS_C = r"""
#include <stdint.h>
#include <stdio.h>

extern int64_t r2f_arith_add(int64_t, int64_t);
extern int64_t r2f_arith_sub(int64_t, int64_t);
extern int64_t r2f_arith_mul(int64_t, int64_t);
extern int64_t r2f_arith_div(int64_t, int64_t);
extern int64_t r2f_arith_mod(int64_t, int64_t);
extern int64_t r2f_arith_neg(int64_t);
extern int64_t r2f_arith_bnot(int64_t);
extern int64_t r2f_arith_min(void);
extern int64_t r2f_bool_check(int64_t, int64_t);
extern int64_t r2f_classify(int64_t);
extern int64_t r2f_locals_and_loops(int64_t);
extern int64_t r2f_call_entry(const void *, int64_t);

static int64_t oracle_loops(int64_t n) {
    int64_t sum = 2;
    int64_t i = 0;
    while (i < n) {
        i += 1;
        if (i == 3) continue;
        if (i == 8) break;
        sum += i;
    }
    int64_t u = 0;
    while (!(u >= 4)) { u += 1; sum += u * 10; }
    for (int64_t k = 0; k < n; k++) {
        if (k == 2) continue;
        sum += k * 100;
    }
    sum += 10;
    sum -= 2;
    return sum;
}

int main(void) {
    if (r2f_arith_add(INT64_MAX, 1) != INT64_MIN) return 1;
    if (r2f_arith_sub(INT64_MIN, 1) != INT64_MAX) return 2;
    if (r2f_arith_mul(INT64_MAX, 2) != -2) return 3;
    if (r2f_arith_div(7, 0) != 0 || r2f_arith_mod(7, 0) != 0) return 4;
    if (r2f_arith_div(INT64_MIN, -1) != INT64_MIN || r2f_arith_mod(INT64_MIN, -1) != 0) return 5;
    if (r2f_arith_div(-7, 2) != -3 || r2f_arith_mod(-7, 2) != -1) return 6;
    if (r2f_arith_neg(INT64_MIN) != INT64_MIN || r2f_arith_neg(42) != -42) return 7;
    if (r2f_arith_bnot(0) != -1 || r2f_arith_bnot(0x55) != ~INT64_C(0x55)) return 8;
    if (r2f_arith_min() != INT64_MIN) return 9;
    if (r2f_bool_check(10, 0) != (2 + 4 + 8 + 16)) return 10;
    if (r2f_bool_check(9, 3) != (1 + 2 + 4 + 8 + 16)) return 11;
    if (r2f_bool_check(2, 5) != 8) return 12;
    if (r2f_classify(-9) != -1 || r2f_classify(0) != 0 || r2f_classify(10) != 1 || r2f_classify(11) != 2) return 13;
    if (r2f_locals_and_loops(-5) != oracle_loops(-5)) return 14;
    if (r2f_locals_and_loops(0) != oracle_loops(0)) return 15;
    if (r2f_locals_and_loops(5) != oracle_loops(5)) return 16;
    if (r2f_locals_and_loops(12) != oracle_loops(12)) return 17;
    const char c = 7;
    if (r2f_call_entry(&c, 0) != 36 || r2f_call_entry(0, 5) != 71) return 18;
    puts("R2F_LANG_OK");
    return 0;
}
"""

EXP_ORACLE_C = r"""
#include <stdint.h>
#include <stdio.h>

extern int64_t r2f_bb_bswap64(int64_t);
extern int64_t r2f_bucket_mix64(int64_t);
extern int64_t r2f_fnv1a_step(int64_t, int64_t);
extern int64_t r2f_append_capacity(int64_t, int64_t);
extern int64_t r2f_int64_decimal_len(int64_t);
extern int64_t r2f_clamp_i64(int64_t, int64_t, int64_t);
extern int64_t r2f_sha256_rotr32(int64_t, int64_t);
extern int64_t r2f_sha256_ch(int64_t, int64_t, int64_t);
extern int64_t r2f_sha256_maj(int64_t, int64_t, int64_t);
extern int64_t r2f_sha256_sigma0(int64_t);
extern int64_t r2f_sha256_sigma1(int64_t);
extern int64_t r2f_utf8_is_scalar(int64_t);
extern int64_t r2f_utf8_encoded_len(int64_t);
extern int64_t r2f_utf8_encode_packed(int64_t);
extern int64_t r2f_ascii_upper(int64_t);
extern int64_t r2f_ascii_lower(int64_t);
extern int64_t r2f_ascii_isspace(int64_t);

static uint64_t ref_mix64(uint64_t z) {
    z = (z ^ (z >> 30)) * UINT64_C(0xbf58476d1ce4e5b9);
    z = (z ^ (z >> 27)) * UINT64_C(0x94d049bb133111eb);
    return z ^ (z >> 31);
}
static uint32_t rotr32(uint32_t x, uint32_t n) {
    n &= 31u;
    return n == 0 ? x : (x >> n) | (x << (32u - n));
}
static int64_t ref_dec_len(int64_t v) {
    char buf[32];
    return (int64_t)snprintf(buf, sizeof(buf), "%lld", (long long)v);
}

int main(void) {
    const int64_t vals[] = {0, 1, -1, 9, 10, -9, -10, 123456789, -123456789, INT64_MAX, INT64_MIN, (int64_t)0x0123456789abcdefULL};
    for (size_t i = 0; i < sizeof(vals) / sizeof(vals[0]); i++) {
        int64_t v = vals[i];
        if ((uint64_t)r2f_bb_bswap64(v) != __builtin_bswap64((uint64_t)v)) return 1;
        if ((uint64_t)r2f_bucket_mix64(v) != ref_mix64((uint64_t)v)) return 2;
        if (r2f_int64_decimal_len(v) != ref_dec_len(v)) return 3;
        if ((uint64_t)r2f_fnv1a_step(v, (int64_t)i * 37) != (((uint64_t)v ^ (uint64_t)((i * 37) & 255)) * UINT64_C(0x100000001b3))) return 4;
    }
    if (r2f_append_capacity(0, 1) != 16 || r2f_append_capacity(16, 16) != 16 || r2f_append_capacity(16, 17) != 32) return 5;
    if (r2f_append_capacity(16, 1000) != 1024 || r2f_append_capacity(16, INT64_MAX) != INT64_MAX) return 6;
    if (r2f_clamp_i64(5, 0, 10) != 5 || r2f_clamp_i64(-3, 0, 10) != 0 || r2f_clamp_i64(20, 0, 10) != 10 || r2f_clamp_i64(5, 10, 0) != 10) return 7;
    const uint32_t sx[] = {0u, 1u, 0x6a09e667u, 0xbb67ae85u, 0x3c6ef372u, 0xffffffffu};
    for (size_t i = 0; i < sizeof(sx) / sizeof(sx[0]); i++) {
        uint32_t x = sx[i], y = sx[(i + 1) % 6], z = sx[(i + 2) % 6];
        for (int n = 0; n <= 32; n += 7) {
            if ((uint32_t)r2f_sha256_rotr32(x, n) != rotr32(x, (uint32_t)n)) return 8;
        }
        if ((uint32_t)r2f_sha256_ch(x, y, z) != ((x & y) ^ (~x & z))) return 9;
        if ((uint32_t)r2f_sha256_maj(x, y, z) != ((x & y) ^ (x & z) ^ (y & z))) return 10;
        if ((uint32_t)r2f_sha256_sigma0(x) != (rotr32(x, 2) ^ rotr32(x, 13) ^ rotr32(x, 22))) return 11;
        if ((uint32_t)r2f_sha256_sigma1(x) != (rotr32(x, 6) ^ rotr32(x, 11) ^ rotr32(x, 25))) return 12;
    }
    const int64_t cps[] = {-1, 0, 0x41, 0x7f, 0x80, 0x7ff, 0x800, 0xd7ff, 0xd800, 0xdfff, 0xe000, 0xffff, 0x10000, 0x10ffff, 0x110000};
    const int64_t lens[] = {0, 1, 1, 1, 2, 2, 3, 3, 0, 0, 3, 3, 4, 4, 0};
    for (size_t i = 0; i < sizeof(cps) / sizeof(cps[0]); i++) {
        int64_t cp = cps[i];
        int64_t valid = lens[i] > 0;
        if (r2f_utf8_is_scalar(cp) != valid || r2f_utf8_encoded_len(cp) != lens[i]) return 13;
        int64_t packed = r2f_utf8_encode_packed(cp);
        if (!valid) { if (packed != -1) return 14; }
        else if (cp == 0x41 && packed != 0x41) return 15;
        else if (cp == 0x80 && packed != 0x80c2) return 16;
        else if (cp == 0x800 && packed != 0x80a0e0) return 17;
        else if (cp == 0x10000 && packed != 0x808090f0) return 18;
        else if (cp == 0x10ffff && packed != 0xbfbf8ff4) return 19;
    }
    for (int b = 0; b < 256; b++) {
        int up = (b >= 'a' && b <= 'z') ? (b - 32) : b;
        int lo = (b >= 'A' && b <= 'Z') ? (b + 32) : b;
        int sp = (b == ' ' || b == '\t' || b == '\n' || b == '\v' || b == '\f' || b == '\r') ? 1 : 0;
        if (r2f_ascii_upper(b) != up || r2f_ascii_lower(b) != lo || r2f_ascii_isspace(b) != sp) return 20;
    }
    puts("R2F_EXP_OK");
    return 0;
}
"""

NEGATIVES = {
    "bool-true": ("task r2f_b() -> int { give back true }", "must return an int expression"),
    "cmp-ret": ("task r2f_b(a: int, b: int) -> int { give back a == b }", "must return an int expression"),
    "not-ret": ("task r2f_b() -> int { give back not true }", "must return an int expression"),
    "and-ret": ("task r2f_b(a: int, b: int) -> int { give back (a < b) and (b > 0) }", "must return an int expression"),
    "mixed-eq": ("task r2f_b() -> int { give back 1 == true }", "must return an int expression"),
    "int-and": ("task r2f_b(a: int, b: int) -> int { give back a and b }", "must return an int expression"),
    "ptr-eq": ("task r2f_b(p: opaque_const_ptr) -> int { give back p == p }", "must return an int expression"),
    "assign-param": ("task r2f_b(x: int) -> int { x = 1; give back x }", "cannot assign to standalone runtime parameter"),
    "assign-fixed": ("task r2f_b() -> int { fixed pilot x = 1; x = 2; give back x }", "cannot assign to immutable local"),
    "assign-grounded": ("task r2f_b() -> int { grounded pilot x = 1; x = 2; give back x }", "cannot assign to immutable local"),
    "ptr-local": ("task r2f_b(p: opaque_const_ptr) -> int { pilot q = p; give back 0 }", "local storage"),
    "ptr-shadow-arg": (
        "extern task r2f_t(p: opaque_const_ptr) -> int\n"
        "task r2f_b(p: opaque_const_ptr) -> int { { pilot p = 1; give back r2f_t(p) } }",
        "opaque_const_ptr parameter",
    ),
    "dup-local": ("task r2f_b() -> int { pilot x = 1; pilot x = 2; give back x }", "duplicate standalone runtime local"),
    "no-return": ("task r2f_b() -> int { pilot x = 1 }", "every control-flow path"),
    "bool-compound": ("task r2f_b() -> int { pilot b = true; b += 1; give back 0 }", "requires int operands"),
    "type-mismatch": ("task r2f_b() -> int { pilot x: int = true; give back 0 }", "initializer type mismatch"),
    "break-outside": ("task r2f_b() -> int { break; give back 0 }", "enclosing repeat loop"),
    "cont-outside": ("task r2f_b() -> int { continue; give back 0 }", "enclosing repeat loop"),
    "if-int-cond": ("task r2f_b(x: int) -> int { if x { give back 1 } give back 0 }", "if condition must be a bool"),
    "while-int-cond": ("task r2f_b(x: int) -> int { repeat while x { break } give back 0 }", "while condition must be a bool"),
    "until-int-cond": ("task r2f_b(x: int) -> int { repeat until x { break } give back 0 }", "until condition must be a bool"),
    "times-bool-count": ("task r2f_b() -> int { repeat true times { break } give back 0 }", "repeat count must be an int"),
    "assign-binder": ("task r2f_b() -> int { repeat 3 times with i { i = 1 } give back 0 }", "cannot assign to immutable local"),
    "one-branch-ret": ("task r2f_b(x: int) -> int { if x > 0 { give back 1 } }", "every control-flow path"),
    "self-rec": ("task r2f_a(x: int) -> int { give back r2f_a(x - 1) }", "standalone runtime module call cycle"),
    "mutual-rec": (
        "task r2f_a(x: int) -> int { give back r2f_b(x) }\n"
        "task r2f_b(x: int) -> int { give back r2f_a(x) }",
        "standalone runtime module call cycle",
    ),
    "bad-stmt-expr": ("task r2f_a(x: int) -> int { x + 1; give back x }", "must be direct calls"),
    "ptr-int-helper": (
        "task r2f_id(x: int) -> int { give back x }\n"
        "task r2f_a(p: opaque_const_ptr) -> int { give back r2f_id(p) }",
        "must be an int parameter or pure int expression",
    ),
}

SC_CALLS_FK = """extern task r2f_sc_bump(x: int) -> int

task r2f_sc_test(x: int) -> int {
    r2f_sc_bump(x)
    if (x != 0) and (r2f_sc_bump(999) > 0) {
        if not ((x == 5) or (r2f_sc_bump(888) > 0)) {
            give back -1
        }
    }
    give back x + 10
}
"""

SC_HARNESS_C = r"""
#include <stdint.h>
#include <stdio.h>
static int64_t g_calls = 0;
int64_t r2f_sc_bump(int64_t x) { g_calls++; return x + 1; }
extern int64_t r2f_sc_test(int64_t);
int main(void) {
    g_calls = 0;
    if (r2f_sc_test(0) != 10 || g_calls != 1) return 1;
    g_calls = 0;
    if (r2f_sc_test(5) != 15 || g_calls != 2) return 2;
    puts("R2F_SC_OK");
    return 0;
}
"""

# C leaves argument and operand order unspecified; the standalone C output
# must still evaluate stateful calls left to right, like the LLVM path.
ORDER_FK = """extern task r2f_ord_next(x: int) -> int
extern task r2f_ord_pair(a: int, b: int) -> int

task r2f_ord_test(x: int) -> int {
    pilot a = r2f_ord_pair(r2f_ord_next(1), r2f_ord_next(2))
    pilot b = r2f_ord_next(3) - r2f_ord_next(4)
    give back a * 100 + b + x
}
"""

ORDER_HARNESS_C = r"""
#include <stdint.h>
#include <stdio.h>
static int64_t g_seq = 0;
int64_t r2f_ord_next(int64_t x) { g_seq = g_seq * 10 + x; return x; }
int64_t r2f_ord_pair(int64_t a, int64_t b) { return a * 10 + b; }
extern int64_t r2f_ord_test(int64_t);
int main(void) {
    if (r2f_ord_test(0) != 1199) return 1;
    if (g_seq != 1234) return 2;
    puts("R2F_ORDER_OK");
    return 0;
}
"""

# Each task calls the previous one twice: forcing every intra-module call
# inline would expand this 15-task DAG exponentially.
DAG_FK = """task r2f_dag0(x: int) -> int {
    give back x + 1
}

task r2f_dag1(x: int) -> int {
    give back r2f_dag0(x) + r2f_dag0(x + 1)
}

task r2f_dag2(x: int) -> int {
    give back r2f_dag1(x) + r2f_dag1(x + 1)
}

task r2f_dag3(x: int) -> int {
    give back r2f_dag2(x) + r2f_dag2(x + 1)
}

task r2f_dag4(x: int) -> int {
    give back r2f_dag3(x) + r2f_dag3(x + 1)
}

task r2f_dag5(x: int) -> int {
    give back r2f_dag4(x) + r2f_dag4(x + 1)
}

task r2f_dag6(x: int) -> int {
    give back r2f_dag5(x) + r2f_dag5(x + 1)
}

task r2f_dag7(x: int) -> int {
    give back r2f_dag6(x) + r2f_dag6(x + 1)
}

task r2f_dag8(x: int) -> int {
    give back r2f_dag7(x) + r2f_dag7(x + 1)
}

task r2f_dag9(x: int) -> int {
    give back r2f_dag8(x) + r2f_dag8(x + 1)
}

task r2f_dag10(x: int) -> int {
    give back r2f_dag9(x) + r2f_dag9(x + 1)
}

task r2f_dag11(x: int) -> int {
    give back r2f_dag10(x) + r2f_dag10(x + 1)
}

task r2f_dag12(x: int) -> int {
    give back r2f_dag11(x) + r2f_dag11(x + 1)
}

task r2f_dag13(x: int) -> int {
    give back r2f_dag12(x) + r2f_dag12(x + 1)
}

task r2f_dag14(x: int) -> int {
    give back r2f_dag13(x) + r2f_dag13(x + 1)
}
"""

DAG_HARNESS_C = r"""
#include <stdint.h>
#include <stdio.h>
extern int64_t r2f_dag14(int64_t);
int main(void) {
    /* f14(0) = 2^14 * 1 + 14 * 2^13 */
    if (r2f_dag14(0) != 131072) return 1;
    puts("R2F_DAG_OK");
    return 0;
}
"""


def run(cmd, cwd, *, expect=None):
    cmd = [str(x) for x in cmd]
    proc = subprocess.run(cmd, cwd=cwd, stdin=subprocess.DEVNULL, text=True, capture_output=True, timeout=100, check=False)
    if expect is None:
        assert proc.returncode == 0, (cmd, proc.stdout, proc.stderr)
    else:
        assert proc.returncode != 0 and expect in (proc.stdout + proc.stderr), (cmd, expect, proc.stdout, proc.stderr)
    return proc.stdout


def install_payload(parent: Path, compiler: Path) -> Path:
    home = parent / "home"
    exe = home / "bin/freak"
    exe.parent.mkdir(parents=True)
    shutil.copy2(compiler, exe)
    manifest = ROOT / "packaging/distribution-files.manifest"
    for line in manifest.read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            src, dst = line.split("|")
            target = home / dst
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / src, target)
    return exe


def test_subset(root: Path, cli: Path, driver: str, backend: str, opt: str) -> None:
    work = root / f"lang-{backend}-{opt}"
    work.mkdir()
    (work / "provider.fk").write_text(PROVIDER_FK, encoding="ascii")
    (work / "lang.fk").write_text(LANG_FK, encoding="ascii")
    (work / "harness.c").write_text(LANG_HARNESS_C, encoding="ascii")
    cmd = [cli, "runtime", "compile", "--backend", backend, f"-O{opt}", "-o", "liblang.a", "provider.fk", "lang.fk"]
    if backend == "llvm-text":
        cmd += ["--llvm-driver", driver]
    run(cmd, work)
    run([GCC, "-std=c11", "-O2", "-Werror", "-Wall", "harness.c", "liblang.a", "-o", "harness"], work)
    assert "R2F_LANG_OK" in run([work / "harness"], work)
    print(f"lang {backend} -O{opt}: OK", flush=True)


def test_call_dag(root: Path, cli: Path, opt: str) -> None:
    work = root / f"dag-c-{opt}"
    work.mkdir()
    (work / "dag.fk").write_text(DAG_FK, encoding="ascii")
    (work / "h.c").write_text(DAG_HARNESS_C, encoding="ascii")
    run([cli, "runtime", "compile", "--backend", "c", f"-O{opt}", "-o", "dag.o", "dag.fk"], work)
    run([GCC, "-std=c11", "-O2", "-Werror", "-Wall", "h.c", "dag.o", "-o", "h"], work)
    assert "R2F_DAG_OK" in run([work / "h"], work)
    print(f"call DAG c -O{opt}: OK", flush=True)


def test_experimental(root: Path, cli: Path, driver: str, backend: str, opt: str) -> None:
    digests = []
    for rep in (0, 1):
        work = root / f"exp-{backend}-{opt}-{rep}"
        work.mkdir()
        shutil.copyfile(EXP / "bytebuffer_swap64.fk", work / "bytebuffer.fk")
        shutil.copyfile(EXP / "scalar_ops.fk", work / "scalar_ops.fk")
        shutil.copyfile(EXP / "utf8_scalar.fk", work / "utf8_scalar.fk")
        (work / "oracle.c").write_text(EXP_ORACLE_C, encoding="ascii")
        srcs = ["bytebuffer.fk", "scalar_ops.fk", "utf8_scalar.fk"]
        if rep == 1:
            srcs.reverse()
        cmd = [cli, "runtime", "compile", "--report", "--backend", backend, f"-O{opt}", "-o", "libexp.a", *srcs]
        if backend == "llvm-text":
            cmd += ["--llvm-driver", driver]
        report = json.loads(run(cmd, work))
        archive = (work / "libexp.a").read_bytes()
        digests.append((hashlib.sha256(archive).hexdigest(), report))
        if rep == 0:
            run([GCC, "-std=c11", "-O2", "-Werror", "-Wall", "oracle.c", "libexp.a", "-o", "oracle"], work)
            assert "R2F_EXP_OK" in run([work / "oracle"], work)
    assert digests[0] == digests[1], (backend, opt, "non-reproducible archive or report")
    print(f"exp {backend} -O{opt}: OK (reproducible {digests[0][0][:12]})", flush=True)


def test_short_circuit_calls(root: Path, compiler: Path, driver: str) -> None:
    sys.path.insert(0, str(ROOT / "freakc/runtime/runtime2freak"))
    import admit  # noqa: E402

    for backend in ("c", "llvm"):
        work = root / f"sc-{backend}"
        work.mkdir()
        (work / "sc.fk").write_text(SC_CALLS_FK, encoding="ascii")
        (work / "h.c").write_text(SC_HARNESS_C, encoding="ascii")
        run([compiler, "sc.fk", f"--{backend}", "--runtime-library-r15", "--strict-borrow", f"--target={TARGET}"], work)
        ext = "c" if backend == "c" else "ll"
        emitted = work / f"sc.fk.r2f-emit/sc.fk.{ext}"
        if backend == "c":
            run([GCC, "-std=c11", "-O0", "-fPIC", "-fno-stack-protector", "-fcf-protection=none", "-Wall", "-Werror",
                 "-c", emitted, "-o", "sc.o"], work)
        else:
            run([driver, f"--target={TARGET}", "-O0", "-fPIC", "-fno-stack-protector", "-fno-addrsig", "-Werror",
                 "-c", emitted, "-o", "sc.o"], work)
        exports, imports = admit.elf_symbols((work / "sc.o").read_bytes())
        assert exports == {"r2f_sc_test"} and imports == {"r2f_sc_bump"}, (exports, imports)
        run([GCC, "-std=c11", "-O2", "-Werror", "-Wall", "h.c", "sc.o", "-o", "h"], work)
        assert "R2F_SC_OK" in run([work / "h"], work)
        print(f"short-circuit call skip {backend}: OK", flush=True)


def test_call_order(root: Path, compiler: Path, driver: str) -> None:
    for backend in ("c", "llvm"):
        for opt in ("0", "2"):
            work = root / f"order-{backend}-O{opt}"
            work.mkdir()
            (work / "ord.fk").write_text(ORDER_FK, encoding="ascii")
            (work / "h.c").write_text(ORDER_HARNESS_C, encoding="ascii")
            run([compiler, "ord.fk", f"--{backend}", "--runtime-library-r15", "--strict-borrow", f"--target={TARGET}"], work)
            ext = "c" if backend == "c" else "ll"
            emitted = work / f"ord.fk.r2f-emit/ord.fk.{ext}"
            if backend == "c":
                run([GCC, "-std=c11", f"-O{opt}", "-fPIC", "-fno-stack-protector", "-fcf-protection=none", "-Wall", "-Werror",
                     "-c", emitted, "-o", "ord.o"], work)
            else:
                run([driver, f"--target={TARGET}", f"-O{opt}", "-fPIC", "-fno-stack-protector", "-fno-addrsig", "-Werror",
                     "-c", emitted, "-o", "ord.o"], work)
            run([GCC, "-std=c11", "-O2", "-Werror", "-Wall", "h.c", "ord.o", "-o", "h"], work)
            assert "R2F_ORDER_OK" in run([work / "h"], work)
            print(f"call operand order {backend} -O{opt}: OK", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", required=True, type=Path)
    parser.add_argument("--llvm-driver", required=True)
    parser.add_argument("--embedded", action="store_true")
    parser.add_argument("--compiler", type=Path)
    args = parser.parse_args()
    driver = str(Path(shutil.which(args.llvm_driver) or args.llvm_driver).resolve(strict=True))
    backends = ("c", "llvm-text", "llvm", "irbuilder") if args.embedded else ("c", "llvm-text")
    with tempfile.TemporaryDirectory(prefix="r2f-subset-") as tmp:
        root = Path(tmp)
        cli = install_payload(root, args.cli.resolve(strict=True))
        for backend in backends:
            for opt in ("0", "2", "3"):
                test_subset(root, cli, driver, backend, opt)
                test_experimental(root, cli, driver, backend, opt)
        for opt in ("0", "2", "3"):
            test_call_dag(root, cli, opt)
        for name, (src, expected) in NEGATIVES.items():
            work = root / f"neg-{name}"
            work.mkdir()
            (work / "bad.fk").write_text(src + "\n", encoding="ascii")
            out = work / "bad.o"
            run([cli, "runtime", "compile", "--backend", "c", "-o", out, "bad.fk"], work, expect=expected)
            assert not out.exists(), name
        print(f"negatives: {len(NEGATIVES)} refusals verified with no publication", flush=True)
        if args.compiler is not None:
            test_short_circuit_calls(root, args.compiler.resolve(strict=True), driver)
            test_call_order(root, args.compiler.resolve(strict=True), driver)


if __name__ == "__main__":
    main()
