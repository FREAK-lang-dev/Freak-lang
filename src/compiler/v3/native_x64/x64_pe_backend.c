/*
 * FREAK V3.5 direct in-process baseline x86-64 + PE32+ O0 backend.
 *
 * Security & correctness invariants:
 * - Requires an independently supplied SHA-256 pin for the exact .sym bytes.
 *   The pinned manifest binds the executable digest, API, and symbol RVAs.
 * - Rejects symlinks/reparse points on base PE and .sym files.
 * - Verifies PE32+ base has DYNAMIC_BASE, HIGH_ENTROPY_VA, NX_COMPAT, zero
 *   RWX sections, header space for 3 sections, and exact 8-byte NOP trampoline.
 * - Emits 100% baseline x86-64 + SSE2 RIP-relative PIC machine code into
 *   RX .ftext, R .frdata, and RW .fdata sections (zero RWX, zero new .reloc).
 * - Preserves full FREAK semantics: Win64 ABI stack alignment + >4KB probing,
 *   hardware-OF checked arithmetic + exact __freak_int_fail diagnostics,
 *   IEEE-754 NaN-aware fcmp, general phi2 (including critical edges), and
 *   atomic handle-pinned PE publication.
 * - Any unsupported construct (FFI, UI, unresolved symbol) sets X64PE_FALLBACK
 *   so the CLI falls back transparently to LLVM IRBuilder + linker.
 */
#if defined(_WIN32) && defined(__x86_64__)

#include "x64_pe_backend.h"

#define WIN32_LEAN_AND_MEAN
#include <windows.h>

#include <errno.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* Bounded base PE / .sym limits (Rule #13 named constants). */
#define X64_BASE_SYM_MAX_BYTES   (4u * 1024u * 1024u)   /* 4 MiB cap on base .sym manifest */
#define X64_BASE_PE_MAX_BYTES    (32u * 1024u * 1024u)  /* 32 MiB cap on base runtime PE */
#define X64_MAX_SECTION_BYTES    0x3FFFFFFFu            /* 1 GiB per-section bound preventing uint32 wrap */
#define X64_PE_MAX_BASE_SECTIONS 90u                    /* Windows loader caps total sections at 96 (+3 appended) */
#define X64_PE_MIN_OPT_HDR_SIZE  96u                    /* PE32+ Optional Header bytes read through DllCharacteristics */
#define X64_PE_MIN_SEC_ALIGN     0x1000u                /* Standard Win64 4 KiB page alignment */
#define X64_PE_MIN_FILE_ALIGN    0x200u                 /* Standard PE32+ 512-byte sector alignment */

/* ------------------------------------------------------------------ */
/* CNG SHA-256 dynamic loader (zero extra link libs)                  */
/* ------------------------------------------------------------------ */

typedef LONG NTSTATUS_X64;
typedef void *BCRYPT_ALG_HANDLE_X64;
typedef void *BCRYPT_HASH_HANDLE_X64;

typedef NTSTATUS_X64 (WINAPI *fn_BCryptOpenAlgorithmProvider)(
    BCRYPT_ALG_HANDLE_X64 *, LPCWSTR, LPCWSTR, ULONG);
typedef NTSTATUS_X64 (WINAPI *fn_BCryptCloseAlgorithmProvider)(
    BCRYPT_ALG_HANDLE_X64, ULONG);
typedef NTSTATUS_X64 (WINAPI *fn_BCryptCreateHash)(
    BCRYPT_ALG_HANDLE_X64, BCRYPT_HASH_HANDLE_X64 *, PUCHAR, ULONG, PUCHAR, ULONG, ULONG);
typedef NTSTATUS_X64 (WINAPI *fn_BCryptHashData)(
    BCRYPT_HASH_HANDLE_X64, PUCHAR, ULONG, ULONG);
typedef NTSTATUS_X64 (WINAPI *fn_BCryptFinishHash)(
    BCRYPT_HASH_HANDLE_X64, PUCHAR, ULONG, ULONG);
typedef NTSTATUS_X64 (WINAPI *fn_BCryptDestroyHash)(
    BCRYPT_HASH_HANDLE_X64);

static struct {
    int init;
    BCRYPT_ALG_HANDLE_X64 alg;
    fn_BCryptCreateHash create_hash;
    fn_BCryptHashData hash_data;
    fn_BCryptFinishHash finish_hash;
    fn_BCryptDestroyHash destroy_hash;
} x64_cng;

static int x64_sha256_bytes(const uint8_t *data, size_t len, uint8_t out[32]) {
    if (!x64_cng.init) {
        x64_cng.init = -1;
        HMODULE mod = LoadLibraryW(L"bcrypt.dll");
        if (!mod) return 0;
        fn_BCryptOpenAlgorithmProvider open_alg =
            (fn_BCryptOpenAlgorithmProvider)(void *)GetProcAddress(mod, "BCryptOpenAlgorithmProvider");
        x64_cng.create_hash = (fn_BCryptCreateHash)(void *)GetProcAddress(mod, "BCryptCreateHash");
        x64_cng.hash_data = (fn_BCryptHashData)(void *)GetProcAddress(mod, "BCryptHashData");
        x64_cng.finish_hash = (fn_BCryptFinishHash)(void *)GetProcAddress(mod, "BCryptFinishHash");
        x64_cng.destroy_hash = (fn_BCryptDestroyHash)(void *)GetProcAddress(mod, "BCryptDestroyHash");
        if (!open_alg || !x64_cng.create_hash || !x64_cng.hash_data ||
            !x64_cng.finish_hash || !x64_cng.destroy_hash) return 0;
        if (open_alg(&x64_cng.alg, L"SHA256", NULL, 0) < 0) return 0;
        x64_cng.init = 1;
    }
    if (x64_cng.init != 1) return 0;
    BCRYPT_HASH_HANDLE_X64 h = NULL;
    if (x64_cng.create_hash(x64_cng.alg, &h, NULL, 0, NULL, 0, 0) < 0) return 0;
    size_t off = 0;
    int ok = 1;
    while (off < len) {
        ULONG chunk = (len - off > 0x40000000u) ? 0x40000000u : (ULONG)(len - off);
        if (x64_cng.hash_data(h, (PUCHAR)(data + off), chunk, 0) < 0) { ok = 0; break; }
        off += chunk;
    }
    if (ok && x64_cng.finish_hash(h, out, 32, 0) < 0) ok = 0;
    x64_cng.destroy_hash(h);
    return ok;
}

static int x64_ct_equal(const uint8_t *a, const uint8_t *b, size_t n) {
    uint8_t diff = 0;
    for (size_t i = 0; i < n; i++) diff |= (uint8_t)(a[i] ^ b[i]);
    return diff == 0;
}

static int x64_parse_hex32(const char *hex, uint8_t out[32]) {
    if (strlen(hex) != 64) return 0;
    for (int i = 0; i < 32; i++) {
        int hi = 0, lo = 0;
        char c0 = hex[i * 2], c1 = hex[i * 2 + 1];
        if (c0 >= '0' && c0 <= '9') hi = c0 - '0';
        else if (c0 >= 'a' && c0 <= 'f') hi = c0 - 'a' + 10;
        else if (c0 >= 'A' && c0 <= 'F') hi = c0 - 'A' + 10;
        else return 0;
        if (c1 >= '0' && c1 <= '9') lo = c1 - '0';
        else if (c1 >= 'a' && c1 <= 'f') lo = c1 - 'a' + 10;
        else if (c1 >= 'A' && c1 <= 'F') lo = c1 - 'A' + 10;
        else return 0;
        out[i] = (uint8_t)((hi << 4) | lo);
    }
    return 1;
}

/* Safe regular-file read rejecting symlinks & reparse points. */
static wchar_t *x64_utf8_to_wide(const char *s) {
    int n = MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, s, -1, NULL, 0);
    if (n <= 0) return NULL;
    wchar_t *w = (wchar_t *)malloc((size_t)n * sizeof(wchar_t));
    if (!w) return NULL;
    if (MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, s, -1, w, n) != n) {
        free(w);
        return NULL;
    }
    return w;
}

static uint8_t *x64_read_regular_file(const char *path, size_t *out_len, size_t max_bytes) {
    wchar_t *wpath = x64_utf8_to_wide(path);
    if (!wpath) return NULL;
    HANDLE h = CreateFileW(
        wpath, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_DELETE, NULL,
        OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL | FILE_FLAG_OPEN_REPARSE_POINT, NULL);
    free(wpath);
    if (h == INVALID_HANDLE_VALUE) return NULL;
    BY_HANDLE_FILE_INFORMATION info;
    if (!GetFileInformationByHandle(h, &info) ||
        (info.dwFileAttributes & (FILE_ATTRIBUTE_DIRECTORY | FILE_ATTRIBUTE_REPARSE_POINT))) {
        CloseHandle(h);
        return NULL;
    }
    uint64_t sz = ((uint64_t)info.nFileSizeHigh << 32) | (uint64_t)info.nFileSizeLow;
    if (sz == 0 || sz > max_bytes) { CloseHandle(h); return NULL; }
    uint8_t *buf = (uint8_t *)malloc((size_t)sz + 1);
    if (!buf) { CloseHandle(h); return NULL; }
    size_t got = 0;
    while (got < (size_t)sz) {
        DWORD want = (sz - got > 0x40000000u) ? 0x40000000u : (DWORD)(sz - got);
        DWORD rd = 0;
        if (!ReadFile(h, buf + got, want, &rd, NULL) || rd == 0) {
            free(buf);
            CloseHandle(h);
            return NULL;
        }
        got += rd;
    }
    CloseHandle(h);
    buf[got] = 0;
    *out_len = got;
    return buf;
}

/* ------------------------------------------------------------------ */
/* Hash table & growing byte buffer                                   */
/* ------------------------------------------------------------------ */

static uint64_t x64_hash_str(const char *s, size_t len) {
    uint64_t h = 1469598103934665603ULL;
    for (size_t i = 0; i < len; i++) {
        h ^= (unsigned char)s[i];
        h *= 1099511628211ULL;
    }
    return h;
}

typedef struct x64_ht_entry {
    char *key;
    uint32_t len;
    int64_t val;
    struct x64_ht_entry *next;
} x64_ht_entry;

typedef struct {
    x64_ht_entry **buckets;
    size_t nbuckets;
    size_t count;
} x64_ht;

static void x64_ht_clear(x64_ht *t) {
    if (!t->buckets) return;
    for (size_t i = 0; i < t->nbuckets; i++) {
        x64_ht_entry *e = t->buckets[i];
        while (e) { x64_ht_entry *n = e->next; free(e->key); free(e); e = n; }
        t->buckets[i] = NULL;
    }
    t->count = 0;
}

static void x64_ht_free(x64_ht *t) {
    x64_ht_clear(t);
    free(t->buckets);
    t->buckets = NULL;
    t->nbuckets = 0;
}

static void x64_ht_grow(x64_ht *t) {
    size_t next = t->nbuckets ? t->nbuckets * 2 : 256;
    x64_ht_entry **nb = (x64_ht_entry **)calloc(next, sizeof(*nb));
    if (!nb) { fprintf(stderr, "freak: out of memory in x64pe\n"); exit(70); }
    for (size_t i = 0; i < t->nbuckets; i++) {
        x64_ht_entry *e = t->buckets[i];
        while (e) {
            x64_ht_entry *nx = e->next;
            size_t slot = (size_t)(x64_hash_str(e->key, e->len) & (next - 1));
            e->next = nb[slot];
            nb[slot] = e;
            e = nx;
        }
    }
    free(t->buckets);
    t->buckets = nb;
    t->nbuckets = next;
}

static int x64_ht_get(const x64_ht *t, const char *key, int64_t *out) {
    if (!t->buckets) return 0;
    size_t len = strlen(key);
    size_t slot = (size_t)(x64_hash_str(key, len) & (t->nbuckets - 1));
    for (x64_ht_entry *e = t->buckets[slot]; e; e = e->next) {
        if (e->len == len && memcmp(e->key, key, len) == 0) {
            if (out) *out = e->val;
            return 1;
        }
    }
    return 0;
}

static void x64_ht_put(x64_ht *t, const char *key, int64_t val) {
    if (t->count * 2 >= t->nbuckets) x64_ht_grow(t);
    size_t len = strlen(key);
    size_t slot = (size_t)(x64_hash_str(key, len) & (t->nbuckets - 1));
    for (x64_ht_entry *e = t->buckets[slot]; e; e = e->next) {
        if (e->len == len && memcmp(e->key, key, len) == 0) { e->val = val; return; }
    }
    x64_ht_entry *e = (x64_ht_entry *)malloc(sizeof(*e));
    char *k = (char *)malloc(len + 1);
    if (!e || !k) { fprintf(stderr, "freak: out of memory in x64pe\n"); exit(70); }
    memcpy(k, key, len + 1);
    e->key = k;
    e->len = (uint32_t)len;
    e->val = val;
    e->next = t->buckets[slot];
    t->buckets[slot] = e;
    t->count++;
}

typedef struct {
    uint8_t *data;
    size_t len;
    size_t cap;
} x64_buf;

static void x64_buf_free(x64_buf *b) {
    free(b->data);
    b->data = NULL;
    b->len = 0;
    b->cap = 0;
}

static void x64_buf_reserve(x64_buf *b, size_t extra) {
    if (b->len + extra <= b->cap) return;
    size_t ncap = b->cap ? b->cap * 2 : 4096;
    while (ncap < b->len + extra) ncap *= 2;
    uint8_t *nd = (uint8_t *)realloc(b->data, ncap);
    if (!nd) { fprintf(stderr, "freak: out of memory in x64pe\n"); exit(70); }
    b->data = nd;
    b->cap = ncap;
}

static void x64_buf_put(x64_buf *b, const void *src, size_t n) {
    x64_buf_reserve(b, n);
    memcpy(b->data + b->len, src, n);
    b->len += n;
}

static void x64_emit1(x64_buf *b, uint8_t v) {
    x64_buf_reserve(b, 1);
    b->data[b->len++] = v;
}

static void x64_emit2(x64_buf *b, uint8_t a, uint8_t c) {
    x64_buf_reserve(b, 2);
    b->data[b->len++] = a;
    b->data[b->len++] = c;
}

static void x64_emit3(x64_buf *b, uint8_t a, uint8_t c, uint8_t d) {
    x64_buf_reserve(b, 3);
    b->data[b->len++] = a;
    b->data[b->len++] = c;
    b->data[b->len++] = d;
}

static void x64_emit4(x64_buf *b, uint8_t a, uint8_t c, uint8_t d, uint8_t e) {
    x64_buf_reserve(b, 4);
    b->data[b->len++] = a;
    b->data[b->len++] = c;
    b->data[b->len++] = d;
    b->data[b->len++] = e;
}

static void x64_emit_u32(x64_buf *b, uint32_t v) {
    x64_buf_put(b, &v, 4);
}

static void x64_emit_u64(x64_buf *b, uint64_t v) {
    x64_buf_put(b, &v, 8);
}

static void x64_patch_i32(x64_buf *b, size_t off, int32_t v) {
    memcpy(b->data + off, &v, 4);
}

static uint32_t x64_align_up(uint32_t v, uint32_t a) {
    return (v + a - 1u) & ~(a - 1u);
}

/* ------------------------------------------------------------------ */
/* Authenticated Runtime Base PE State                                */
/* ------------------------------------------------------------------ */

#define X64_BASE_SYM_BUCKETS 2048u /* power of 2, >2x ~900 base runtime symbols */

typedef struct {
    const char *name;
    uint32_t len;
    uint32_t rva;
} x64_base_sym_slot;

static struct {
    int active;
    uint8_t *pe_bytes;
    size_t pe_len;
    uint8_t *sym_buf;
    x64_base_sym_slot *sym_slots;
    uint32_t sym_mask;
    uint32_t sym_count;
    uint32_t entry_slot_rva;
    uint32_t entry_slot_file_off;
    char error[1024];
} x64_base;

static void x64_base_unload(void) {
    free(x64_base.pe_bytes);
    x64_base.pe_bytes = NULL;
    x64_base.pe_len = 0;
    free(x64_base.sym_buf);
    x64_base.sym_buf = NULL;
    free(x64_base.sym_slots);
    x64_base.sym_slots = NULL;
    x64_base.sym_mask = 0;
    x64_base.sym_count = 0;
    x64_base.entry_slot_rva = 0;
    x64_base.entry_slot_file_off = 0;
    x64_base.active = 0;
}

static int x64_base_sym_put(const char *name, uint32_t len, uint32_t rva) {
    if (x64_base.sym_count + 1u >= x64_base.sym_mask) return 0;
    uint32_t idx = (uint32_t)x64_hash_str(name, len) & x64_base.sym_mask;
    for (;;) {
        x64_base_sym_slot *s = &x64_base.sym_slots[idx];
        if (!s->name) {
            s->name = name;
            s->len = len;
            s->rva = rva;
            x64_base.sym_count++;
            return 1;
        }
        if (s->len == len && memcmp(s->name, name, len) == 0) {
            s->rva = rva;
            return 1;
        }
        idx = (idx + 1u) & x64_base.sym_mask;
    }
}

static int x64_base_sym_get(const char *name, uint32_t *out_rva) {
    if (!x64_base.sym_slots) return 0;
    uint32_t len = (uint32_t)strlen(name);
    uint32_t idx = (uint32_t)x64_hash_str(name, len) & x64_base.sym_mask;
    for (;;) {
        const x64_base_sym_slot *s = &x64_base.sym_slots[idx];
        if (!s->name) return 0;
        if (s->len == len && memcmp(s->name, name, len) == 0) {
            *out_rva = s->rva;
            return 1;
        }
        idx = (idx + 1u) & x64_base.sym_mask;
    }
}

static int x64_is_pow2_u32(uint32_t v) {
    return v != 0 && (v & (v - 1u)) == 0;
}

static int x64_verify_base_pe(const uint8_t *pe, size_t len, uint32_t slot_rva, uint32_t slot_off) {
    if (len < 0x100 || pe[0] != 'M' || pe[1] != 'Z') return 0;
    uint32_t pe_off = 0;
    memcpy(&pe_off, pe + 0x3C, 4);
    if ((size_t)pe_off > len || len - (size_t)pe_off < 24u + X64_PE_MIN_OPT_HDR_SIZE) return 0;
    if (memcmp(pe + pe_off, "PE\0\0", 4) != 0) return 0;
    uint16_t machine = 0, num_sec = 0, opt_sz = 0, opt_magic = 0, dll_chars = 0;
    memcpy(&machine, pe + pe_off + 4, 2);
    memcpy(&num_sec, pe + pe_off + 6, 2);
    memcpy(&opt_sz, pe + pe_off + 20, 2);
    memcpy(&opt_magic, pe + pe_off + 24, 2);
    if (machine != 0x8664 || opt_magic != 0x020B) return 0;
    if (opt_sz < X64_PE_MIN_OPT_HDR_SIZE || num_sec == 0 || num_sec > X64_PE_MAX_BASE_SECTIONS) return 0;
    if ((size_t)pe_off + 24u + (size_t)opt_sz > len) return 0;
    size_t sec_tbl = (size_t)pe_off + 24u + (size_t)opt_sz;
    if (len - sec_tbl < ((size_t)num_sec + 3u) * 40u) return 0;
    uint32_t sec_align = 0, file_align = 0, size_of_hdrs = 0;
    memcpy(&sec_align, pe + pe_off + 24 + 32, 4);
    memcpy(&file_align, pe + pe_off + 24 + 36, 4);
    memcpy(&size_of_hdrs, pe + pe_off + 24 + 60, 4);
    if (!x64_is_pow2_u32(sec_align) || sec_align < X64_PE_MIN_SEC_ALIGN) return 0;
    if (!x64_is_pow2_u32(file_align) || file_align < X64_PE_MIN_FILE_ALIGN) return 0;
    memcpy(&dll_chars, pe + pe_off + 24 + 70, 2);
    /* Require HIGH_ENTROPY_VA (0x20) | DYNAMIC_BASE (0x40) | NX_COMPAT (0x100). */
    if ((dll_chars & 0x0160u) != 0x0160u) return 0;
    if (sec_tbl + ((size_t)num_sec + 3u) * 40u > (size_t)size_of_hdrs || (size_t)size_of_hdrs > len) return 0;
    int slot_in_rx_sec = 0;
    for (uint16_t i = 0; i < num_sec; i++) {
        const uint8_t *sh = pe + sec_tbl + (size_t)i * 40u;
        uint32_t vsz = 0, vrva = 0, rsz = 0, roff = 0, chars = 0;
        memcpy(&vsz, sh + 8, 4);
        memcpy(&vrva, sh + 12, 4);
        memcpy(&rsz, sh + 16, 4);
        memcpy(&roff, sh + 20, 4);
        memcpy(&chars, sh + 36, 4);
        /* Reject any RWX section. */
        if ((chars & 0x80000000u) && (chars & 0x20000000u)) return 0;
        /* Verify entry trampoline sits inside an executable read-only section. */
        if ((chars & 0x20000000u) && !(chars & 0x80000000u) && rsz >= 8u &&
            slot_rva >= vrva && (uint64_t)(slot_rva - vrva) + 8u <= (uint64_t)rsz &&
            (uint64_t)roff + (uint64_t)(slot_rva - vrva) == (uint64_t)slot_off) {
            slot_in_rx_sec = 1;
        }
    }
    if (!slot_in_rx_sec) return 0;
    if ((size_t)slot_off + 8u > len) return 0;
    for (int i = 0; i < 8; i++) {
        if (pe[slot_off + i] != 0x90) return 0;
    }
    return 1;
}

static int x64_parse_hex_u32(const char *s, uint32_t *out) {
    if (!s || !s[0]) return 0;
    errno = 0;
    char *end = NULL;
    unsigned long long v = strtoull(s, &end, 16);
    if (errno != 0 || !end || *end != '\0' || v == 0 || v > 0xFFFFFFFFull) return 0;
    *out = (uint32_t)v;
    return 1;
}

int64_t x64pe_bind(const char *runtime_dir, const char *runtime_api) {
    x64_base_unload();
    x64_base.error[0] = '\0';
    if (!runtime_dir || !runtime_dir[0] || !runtime_api || !runtime_api[0]) return 0;

    char pe_path[2048], sym_path[2048];
    int pn = snprintf(pe_path, sizeof(pe_path), "%s/freak_rt_noui_base.exe", runtime_dir);
    int sn = snprintf(sym_path, sizeof(sym_path), "%s/freak_rt_noui_base.sym", runtime_dir);
    if (pn < 0 || (size_t)pn >= sizeof(pe_path) || sn < 0 || (size_t)sn >= sizeof(sym_path)) return 0;

    /* This pin must come from the trusted producer/operator, not the pair
     * being checked. No pin means the optional backend is ineligible. */
    const char *pin = getenv("FREAK_X64PE_MANIFEST_SHA256");
    uint8_t expected_sym_sha[32], actual_sym_sha[32];
    if (!pin || !x64_parse_hex32(pin, expected_sym_sha)) return 0;

    size_t sym_len = 0;
    uint8_t *sym_buf = x64_read_regular_file(sym_path, &sym_len, X64_BASE_SYM_MAX_BYTES);
    if (!sym_buf) return 0;
    if (!x64_sha256_bytes(sym_buf, sym_len, actual_sym_sha) ||
        !x64_ct_equal(actual_sym_sha, expected_sym_sha, sizeof(expected_sym_sha)) ||
        memchr(sym_buf, 0, sym_len) != NULL) {
        free(sym_buf);
        return 0;
    }

    /* Count symbol lines quickly to size the flat open-addressed table once. */
    uint32_t sym_lines = 0;
    for (size_t i = 0; i < sym_len; i++) {
        if (sym_buf[i] == '\n') sym_lines++;
    }
    uint32_t nbuckets = X64_BASE_SYM_BUCKETS;
    while (nbuckets < sym_lines * 2u + 16u && nbuckets < (1u << 24)) nbuckets *= 2u;
    x64_base.sym_buf = sym_buf;
    x64_base.sym_slots = (x64_base_sym_slot *)calloc(nbuckets, sizeof(x64_base_sym_slot));
    if (!x64_base.sym_slots) { x64_base_unload(); return 0; }
    x64_base.sym_mask = nbuckets - 1u;

    char *p = (char *)sym_buf;
    int saw_header = 0, api_ok = 0, sha_ok = 0;
    uint8_t expected_sha[32];
    uint32_t slot_rva = 0, slot_off = 0;

    while (*p) {
        char *eol = p;
        while (*eol && *eol != '\n' && *eol != '\r') eol++;
        char saved = *eol;
        *eol = '\0';
        if (!saw_header) {
            if (strcmp(p, "FREAK-RT-BASE-V1") != 0) { x64_base_unload(); return 0; }
            saw_header = 1;
        } else if (strncmp(p, "sym ", 4) == 0) {
            char *name = p + 4;
            char *sp = strchr(name, ' ');
            uint32_t rva = 0;
            if (!sp || sp == name || !x64_parse_hex_u32(sp + 1, &rva)) { x64_base_unload(); return 0; }
            *sp = '\0';
            if (!x64_base_sym_put(name, (uint32_t)(sp - name), rva)) { x64_base_unload(); return 0; }
        } else if (strncmp(p, "runtime_api ", 12) == 0) {
            if (api_ok || strcmp(p + 12, runtime_api) != 0) { x64_base_unload(); return 0; }
            api_ok = 1;
        } else if (strncmp(p, "base_sha256 ", 12) == 0) {
            if (sha_ok || !x64_parse_hex32(p + 12, expected_sha)) { x64_base_unload(); return 0; }
            sha_ok = 1;
        } else if (strncmp(p, "entry_slot_rva ", 15) == 0) {
            if (slot_rva != 0 || !x64_parse_hex_u32(p + 15, &slot_rva)) { x64_base_unload(); return 0; }
        } else if (strncmp(p, "entry_slot_file_off ", 20) == 0) {
            if (slot_off != 0 || !x64_parse_hex_u32(p + 20, &slot_off)) { x64_base_unload(); return 0; }
        } else {
            /* Fail closed on any unrecognized manifest line. */
            x64_base_unload();
            return 0;
        }
        p = eol;
        if (saved) {
            p++;
            while (*p == '\r' || *p == '\n') p++;
        }
    }

    if (!saw_header || !api_ok || !sha_ok || slot_rva == 0 || slot_off == 0) {
        x64_base_unload();
        return 0;
    }

    size_t pe_len = 0;
    uint8_t *pe_buf = x64_read_regular_file(pe_path, &pe_len, X64_BASE_PE_MAX_BYTES);
    if (!pe_buf) { x64_base_unload(); return 0; }

    uint8_t actual_sha[32];
    if (!x64_sha256_bytes(pe_buf, pe_len, actual_sha) ||
        !x64_ct_equal(actual_sha, expected_sha, 32) ||
        !x64_verify_base_pe(pe_buf, pe_len, slot_rva, slot_off)) {
        free(pe_buf);
        x64_base_unload();
        return 0;
    }

    x64_base.pe_bytes = pe_buf;
    x64_base.pe_len = pe_len;
    x64_base.entry_slot_rva = slot_rva;
    x64_base.entry_slot_file_off = slot_off;
    x64_base.active = 1;
    return 1;
}

void x64pe_unbind(void) {
    x64_base.active = 0;
}

int x64pe_is_active(void) {
    return x64_base.active && x64_base.pe_bytes != NULL;
}

/* ------------------------------------------------------------------ */
/* Module & Per-Function IR State                                     */
/* ------------------------------------------------------------------ */

enum {
    SYM_KIND_FUNC = 1,
    SYM_KIND_STR  = 2,
    SYM_KIND_GLOB = 3,
    SYM_KIND_BASE = 4,
};

typedef struct {
    char *name;
    int kind;
    uint32_t offset; /* offset within .ftext / .frdata / .fdata, or RVA for BASE */
    int defined;
} x64_sym;

enum {
    RELOC_CALL_REL32 = 1, /* target is function RVA */
    RELOC_RIP_DISP32 = 2, /* target is any symbol RVA (disp32 at end of insn) */
};

typedef struct {
    uint32_t patch_off; /* offset in .ftext of 4-byte disp */
    int sym_id;
    int kind;
} x64_reloc;

enum {
    OPND_NONE = 0,
    OPND_VAL,     /* per-function SSA value ID */
    OPND_CONST,   /* 64-bit integer or double bit pattern */
    OPND_SYM,     /* module symbol ID (@global, @.str.N, @func) */
};

typedef struct {
    uint8_t kind;
    int32_t id;
    uint64_t imm;
} x64_opnd;

enum {
    VK_UNDEF = 0,
    VK_SLOT,       /* normal 8-byte stack slot [rbp - off] */
    VK_ALLOCA,     /* stack variable at [rbp - off]; value is its address */
    VK_PAIR,       /* overflow pair: [rbp - off] = val, [rbp - off - 8] = ovf */
    VK_GLOBAL_PTR, /* alias to module symbol sym_id */
};

typedef struct {
    uint8_t kind;
    int32_t slot_off; /* positive offset below rbp */
    int32_t sym_id;
} x64_val;

enum {
    OP_LABEL = 1,
    OP_ALLOCA,
    OP_LOAD,
    OP_STORE,
    OP_INT,
    OP_ICMP,
    OP_FLOAT,
    OP_FCMP,
    OP_CAST,
    OP_AND1,
    OP_STR_PTR,
    OP_CALL,
    OP_BR,
    OP_COND_BR,
    OP_OVERFLOW,
    OP_EXTRACT,
    OP_RET,
    OP_RET_VOID,
    OP_RET_I32,
    OP_UNREACHABLE,
};

typedef struct {
    uint8_t kind;
    uint8_t sub;    /* sub-opcode / predicate / index / returns_void */
    int32_t dest;   /* SSA val id, or -1 */
    x64_opnd a;
    x64_opnd b;
    int32_t bb0;
    int32_t bb1;
    int32_t callee_sym;
    uint32_t arg_start;
    uint32_t arg_count;
} x64_op;

typedef struct {
    int32_t from_bb;
    int32_t to_bb;
    int32_t dest_val;
    x64_opnd src;
} x64_phi_copy;

typedef struct {
    int32_t from_bb;
    int32_t reason_sym;
    int32_t op_sym;
    int32_t stub_bb_or_off;
} x64_fail_edge;

typedef struct {
    int32_t code_off;
    int placed;
} x64_bb;

typedef struct {
    uint32_t patch_off;
    int32_t target_bb;
} x64_br_fixup;

static struct {
    int open;
    int failed;
    char error[1024];

    x64_buf ftext;
    x64_buf frdata;
    uint32_t fdata_size;

    x64_sym *syms;
    size_t nsyms, cap_syms;
    x64_ht sym_map;

    x64_reloc *relocs;
    size_t nrelocs, cap_relocs;

    /* Per-function state */
    int in_fn;
    int fn_sym_id;
    int fn_returns;
    int fn_params;
    int fn_terminated;
    int fn_cur_bb;

    x64_val *vals;
    size_t nvals, cap_vals;
    x64_ht val_map;

    x64_bb *bbs;
    size_t nbbs, cap_bbs;
    x64_ht bb_map;

    x64_op *ops;
    size_t nops, cap_ops;

    x64_opnd *call_args;
    size_t ncall_args, cap_call_args;

    x64_phi_copy *phis;
    size_t nphis, cap_phis;

    x64_fail_edge *fail_edges;
    size_t nfail_edges, cap_fail_edges;
    int32_t fail_bb_id;
} xm;

static void xm_fail(int is_fallback, const char *fmt, ...) {
    if (xm.failed) return;
    xm.failed = 1;
    size_t pre = 0;
    if (is_fallback) {
        memcpy(xm.error, "X64PE_FALLBACK: ", 16);
        pre = 16;
    }
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(xm.error + pre, sizeof(xm.error) - pre, fmt, ap);
    va_end(ap);
}

const char *x64pe_error(void) {
    return xm.error[0] ? xm.error : x64_base.error;
}

static char *xm_cstr(freak_word w) {
    static char *slots[8];
    static size_t sizes[8];
    static int next;
    int i = next;
    next = (next + 1) & 7;
    size_t need = w.length + 1;
    if (sizes[i] < need) {
        size_t sz = need < 256 ? 256 : need * 2;
        char *g = (char *)realloc(slots[i], sz);
        if (!g) { fprintf(stderr, "freak: out of memory in x64pe\n"); exit(70); }
        slots[i] = g;
        sizes[i] = sz;
    }
    if (w.length) memcpy(slots[i], w.data, w.length);
    slots[i][w.length] = '\0';
    return slots[i];
}

static const char *xm_bare(const char *s) {
    return (s[0] == '%' || s[0] == '@') ? s + 1 : s;
}

static int32_t xm_sym_intern(const char *raw_name) {
    const char *name = xm_bare(raw_name);
    int64_t idx = 0;
    if (x64_ht_get(&xm.sym_map, name, &idx)) return (int32_t)idx;
    if (xm.nsyms == xm.cap_syms) {
        size_t nc = xm.cap_syms ? xm.cap_syms * 2 : 256;
        xm.syms = (x64_sym *)realloc(xm.syms, nc * sizeof(*xm.syms));
        if (!xm.syms) { fprintf(stderr, "freak: out of memory in x64pe\n"); exit(70); }
        xm.cap_syms = nc;
    }
    int32_t id = (int32_t)xm.nsyms++;
    x64_sym *s = &xm.syms[id];
    s->name = strdup(name);
    s->kind = 0;
    s->offset = 0;
    s->defined = 0;
    x64_ht_put(&xm.sym_map, name, id);
    return id;
}

static void xm_add_reloc(uint32_t patch_off, int sym_id, int kind) {
    if (xm.nrelocs == xm.cap_relocs) {
        size_t nc = xm.cap_relocs ? xm.cap_relocs * 2 : 256;
        xm.relocs = (x64_reloc *)realloc(xm.relocs, nc * sizeof(*xm.relocs));
        if (!xm.relocs) { fprintf(stderr, "freak: out of memory in x64pe\n"); exit(70); }
        xm.cap_relocs = nc;
    }
    xm.relocs[xm.nrelocs].patch_off = patch_off;
    xm.relocs[xm.nrelocs].sym_id = sym_id;
    xm.relocs[xm.nrelocs].kind = kind;
    xm.nrelocs++;
}

static int32_t xm_val_intern(const char *raw_name) {
    const char *name = xm_bare(raw_name);
    int64_t idx = 0;
    if (x64_ht_get(&xm.val_map, name, &idx)) return (int32_t)idx;
    if (xm.nvals == xm.cap_vals) {
        size_t nc = xm.cap_vals ? xm.cap_vals * 2 : 256;
        xm.vals = (x64_val *)realloc(xm.vals, nc * sizeof(*xm.vals));
        if (!xm.vals) { fprintf(stderr, "freak: out of memory in x64pe\n"); exit(70); }
        xm.cap_vals = nc;
    }
    int32_t id = (int32_t)xm.nvals++;
    xm.vals[id].kind = VK_UNDEF;
    xm.vals[id].slot_off = 0;
    xm.vals[id].sym_id = -1;
    x64_ht_put(&xm.val_map, name, id);
    return id;
}

static int32_t xm_bb_intern(const char *raw_name) {
    const char *name = xm_bare(raw_name);
    int64_t idx = 0;
    if (x64_ht_get(&xm.bb_map, name, &idx)) return (int32_t)idx;
    if (xm.nbbs == xm.cap_bbs) {
        size_t nc = xm.cap_bbs ? xm.cap_bbs * 2 : 64;
        xm.bbs = (x64_bb *)realloc(xm.bbs, nc * sizeof(*xm.bbs));
        if (!xm.bbs) { fprintf(stderr, "freak: out of memory in x64pe\n"); exit(70); }
        xm.cap_bbs = nc;
    }
    int32_t id = (int32_t)xm.nbbs++;
    xm.bbs[id].code_off = -1;
    xm.bbs[id].placed = 0;
    x64_ht_put(&xm.bb_map, name, id);
    return id;
}

static x64_op *xm_push_op(uint8_t kind) {
    if (xm.nops == xm.cap_ops) {
        size_t nc = xm.cap_ops ? xm.cap_ops * 2 : 256;
        xm.ops = (x64_op *)realloc(xm.ops, nc * sizeof(*xm.ops));
        if (!xm.ops) { fprintf(stderr, "freak: out of memory in x64pe\n"); exit(70); }
        xm.cap_ops = nc;
    }
    x64_op *op = &xm.ops[xm.nops++];
    memset(op, 0, sizeof(*op));
    op->kind = kind;
    op->dest = -1;
    op->bb0 = -1;
    op->bb1 = -1;
    op->callee_sym = -1;
    return op;
}

static void xm_push_arg(x64_opnd arg) {
    if (xm.ncall_args == xm.cap_call_args) {
        size_t nc = xm.cap_call_args ? xm.cap_call_args * 2 : 256;
        xm.call_args = (x64_opnd *)realloc(xm.call_args, nc * sizeof(*xm.call_args));
        if (!xm.call_args) { fprintf(stderr, "freak: out of memory in x64pe\n"); exit(70); }
        xm.cap_call_args = nc;
    }
    xm.call_args[xm.ncall_args++] = arg;
}

static x64_opnd xm_parse_opnd(const char *s, int expect_float) {
    x64_opnd o;
    memset(&o, 0, sizeof(o));
    if (!s || !s[0]) return o;
    if (s[0] == '%') {
        o.kind = OPND_VAL;
        o.id = xm_val_intern(s);
        return o;
    }
    if (s[0] == '@') {
        o.kind = OPND_SYM;
        o.id = xm_sym_intern(s);
        return o;
    }
    if (strncmp(s, "getelementptr inbounds (", 24) == 0) {
        const char *at = strstr(s, "* @");
        if (at) {
            at += 2;
            char gname[512];
            size_t n = 0;
            while (at[n] && at[n] != ',' && n + 1 < sizeof(gname)) { gname[n] = at[n]; n++; }
            gname[n] = '\0';
            o.kind = OPND_SYM;
            o.id = xm_sym_intern(gname);
            return o;
        }
    }
    o.kind = OPND_CONST;
    if (strcmp(s, "true") == 0) { o.imm = 1; return o; }
    if (strcmp(s, "false") == 0 || strcmp(s, "null") == 0 ||
        strcmp(s, "undef") == 0 || strcmp(s, "poison") == 0) { o.imm = 0; return o; }
    if (expect_float) {
        if (s[0] == '0' && (s[1] == 'x' || s[1] == 'X')) {
            char *end = NULL;
            errno = 0;
            o.imm = strtoull(s + 2, &end, 16);
            if (errno == 0 && end != s + 2 && !*end) return o;
        } else {
            char *end = NULL;
            double d = strtod(s, &end);
            if (end != s && !*end) { memcpy(&o.imm, &d, 8); return o; }
        }
    } else {
        char *end = NULL;
        errno = 0;
        long long v = strtoll(s, &end, 10);
        if (errno == 0 && end != s && !*end) { o.imm = (uint64_t)v; return o; }
        /* Handle unsigned 64-bit decimal literals (> INT64_MAX) cleanly. */
        if (s[0] != '-') {
            errno = 0;
            unsigned long long uv = strtoull(s, &end, 10);
            if (errno == 0 && end != s && !*end) { o.imm = (uint64_t)uv; return o; }
        }
        /* Fallback: LLVM hex double or hex bit pattern passed to an i64 slot */
        if (s[0] == '0' && (s[1] == 'x' || s[1] == 'X')) {
            errno = 0;
            o.imm = strtoull(s + 2, &end, 16);
            if (errno == 0 && end != s + 2 && !*end) return o;
        }
    }
    xm_fail(1, "unparsed operand '%s'", s);
    return o;
}

static void xm_reset_function(void) {
    xm.in_fn = 0;
    xm.fn_sym_id = -1;
    xm.fn_returns = 0;
    xm.fn_params = 0;
    xm.fn_terminated = 0;
    xm.fn_cur_bb = -1;
    xm.nvals = 0;
    x64_ht_clear(&xm.val_map);
    xm.nbbs = 0;
    x64_ht_clear(&xm.bb_map);
    xm.nops = 0;
    xm.ncall_args = 0;
    xm.nphis = 0;
    xm.nfail_edges = 0;
    xm.fail_bb_id = -1;
}

static void xm_dispose(void) {
    xm_reset_function();
    x64_buf_free(&xm.ftext);
    x64_buf_free(&xm.frdata);
    xm.fdata_size = 0;
    for (size_t i = 0; i < xm.nsyms; i++) free(xm.syms[i].name);
    free(xm.syms); xm.syms = NULL; xm.nsyms = xm.cap_syms = 0;
    x64_ht_free(&xm.sym_map);
    free(xm.relocs); xm.relocs = NULL; xm.nrelocs = xm.cap_relocs = 0;
    free(xm.vals); xm.vals = NULL; xm.nvals = xm.cap_vals = 0;
    x64_ht_free(&xm.val_map);
    free(xm.bbs); xm.bbs = NULL; xm.nbbs = xm.cap_bbs = 0;
    x64_ht_free(&xm.bb_map);
    free(xm.ops); xm.ops = NULL; xm.nops = xm.cap_ops = 0;
    free(xm.call_args); xm.call_args = NULL; xm.ncall_args = xm.cap_call_args = 0;
    free(xm.phis); xm.phis = NULL; xm.nphis = xm.cap_phis = 0;
    free(xm.fail_edges); xm.fail_edges = NULL; xm.nfail_edges = xm.cap_fail_edges = 0;
    xm.open = 0;
}

static void xm_define_string_bytes(const char *bare_name, const void *bytes, size_t len) {
    int32_t sid = xm_sym_intern(bare_name);
    if (xm.syms[sid].defined) return;
    uint32_t off = (uint32_t)xm.frdata.len;
    x64_buf_put(&xm.frdata, bytes, len);
    x64_emit1(&xm.frdata, 0);
    xm.syms[sid].kind = SYM_KIND_STR;
    xm.syms[sid].offset = off;
    xm.syms[sid].defined = 1;
}

/* ------------------------------------------------------------------ */
/* x86-64 Machine Code Emission Helpers                               */
/* ------------------------------------------------------------------ */

enum {
    R_RAX = 0, R_RCX = 1, R_RDX = 2, R_RBX = 3,
    R_RSP = 4, R_RBP = 5, R_RSI = 6, R_RDI = 7,
    R_R8  = 8, R_R9  = 9, R_R10 = 10, R_R11 = 11,
};

static void emit_mov_r_imm64(x64_buf *b, int reg, uint64_t imm) {
    if (imm == 0) {
        if (reg < 8) x64_emit2(b, 0x31, (uint8_t)(0xC0 | (reg << 3) | reg));
        else x64_emit3(b, 0x45, 0x31, (uint8_t)(0xC0 | ((reg & 7) << 3) | (reg & 7)));
        return;
    }
    int64_t simm = (int64_t)imm;
    if (simm >= -2147483648LL && simm <= 2147483647LL) {
        x64_emit3(b, reg < 8 ? 0x48 : 0x49, 0xC7, (uint8_t)(0xC0 + (reg & 7)));
        x64_emit_u32(b, (uint32_t)(int32_t)simm);
        return;
    }
    x64_emit2(b, reg < 8 ? 0x48 : 0x49, (uint8_t)(0xB8 + (reg & 7)));
    x64_emit_u64(b, imm);
}

static void emit_mov_r_rbp(x64_buf *b, int reg, int32_t disp) {
    x64_emit3(b, reg < 8 ? 0x48 : 0x4C, 0x8B, (uint8_t)(0x85 | ((reg & 7) << 3)));
    x64_emit_u32(b, (uint32_t)disp);
}

static void emit_mov_rbp_r(x64_buf *b, int32_t disp, int reg) {
    x64_emit3(b, reg < 8 ? 0x48 : 0x4C, 0x89, (uint8_t)(0x85 | ((reg & 7) << 3)));
    x64_emit_u32(b, (uint32_t)disp);
}

static void emit_lea_r_rbp(x64_buf *b, int reg, int32_t disp) {
    x64_emit3(b, reg < 8 ? 0x48 : 0x4C, 0x8D, (uint8_t)(0x85 | ((reg & 7) << 3)));
    x64_emit_u32(b, (uint32_t)disp);
}

static void emit_lea_r_sym(x64_buf *b, int reg, int sym_id) {
    x64_emit3(b, reg < 8 ? 0x48 : 0x4C, 0x8D, (uint8_t)(0x05 | ((reg & 7) << 3)));
    uint32_t off = (uint32_t)b->len;
    x64_emit_u32(b, 0);
    xm_add_reloc(off, sym_id, RELOC_RIP_DISP32);
}

static void emit_mov_r_sym_mem(x64_buf *b, int reg, int sym_id) {
    x64_emit3(b, reg < 8 ? 0x48 : 0x4C, 0x8B, (uint8_t)(0x05 | ((reg & 7) << 3)));
    uint32_t off = (uint32_t)b->len;
    x64_emit_u32(b, 0);
    xm_add_reloc(off, sym_id, RELOC_RIP_DISP32);
}

static void emit_mov_sym_mem_r(x64_buf *b, int sym_id, int reg) {
    x64_emit3(b, reg < 8 ? 0x48 : 0x4C, 0x89, (uint8_t)(0x05 | ((reg & 7) << 3)));
    uint32_t off = (uint32_t)b->len;
    x64_emit_u32(b, 0);
    xm_add_reloc(off, sym_id, RELOC_RIP_DISP32);
}

static void emit_call_sym(x64_buf *b, int sym_id) {
    x64_emit1(b, 0xE8);
    uint32_t off = (uint32_t)b->len;
    x64_emit_u32(b, 0);
    xm_add_reloc(off, sym_id, RELOC_CALL_REL32);
}

static void emit_load_opnd(x64_buf *b, int reg, x64_opnd o) {
    if (o.kind == OPND_CONST) {
        emit_mov_r_imm64(b, reg, o.imm);
    } else if (o.kind == OPND_SYM) {
        emit_lea_r_sym(b, reg, o.id);
    } else if (o.kind == OPND_VAL) {
        x64_val *v = &xm.vals[o.id];
        if (v->kind == VK_SLOT) {
            emit_mov_r_rbp(b, reg, -v->slot_off);
        } else if (v->kind == VK_ALLOCA) {
            emit_lea_r_rbp(b, reg, -v->slot_off);
        } else if (v->kind == VK_GLOBAL_PTR) {
            emit_lea_r_sym(b, reg, v->sym_id);
        } else {
            xm_fail(1, "use of undefined SSA value id %d", o.id);
        }
    } else {
        emit_mov_r_imm64(b, reg, 0);
    }
}

static void emit_store_val(x64_buf *b, int32_t val_id, int reg) {
    if (val_id < 0) return;
    emit_mov_rbp_r(b, -xm.vals[val_id].slot_off, reg);
}

/* ------------------------------------------------------------------ */
/* Per-Function Lowering -> Baseline x86-64 Machine Code              */
/* ------------------------------------------------------------------ */

static int xm_count_edge_phis(int32_t from_bb, int32_t to_bb) {
    int c = 0;
    for (size_t i = 0; i < xm.nphis; i++) {
        if (xm.phis[i].from_bb == from_bb && xm.phis[i].to_bb == to_bb) c++;
    }
    return c;
}

static int32_t xm_find_fail_edge(int32_t from_bb) {
    for (size_t i = 0; i < xm.nfail_edges; i++) {
        if (xm.fail_edges[i].from_bb == from_bb) return (int32_t)i;
    }
    return -1;
}

static void emit_edge_phis(x64_buf *b, int32_t from_bb, int32_t to_bb, int32_t scratch_base) {
    int n = xm_count_edge_phis(from_bb, to_bb);
    if (n == 0) return;
    if (n == 1) {
        for (size_t i = 0; i < xm.nphis; i++) {
            if (xm.phis[i].from_bb == from_bb && xm.phis[i].to_bb == to_bb) {
                emit_load_opnd(b, R_RAX, xm.phis[i].src);
                emit_store_val(b, xm.phis[i].dest_val, R_RAX);
                return;
            }
        }
    }
    int k = 0;
    for (size_t i = 0; i < xm.nphis; i++) {
        if (xm.phis[i].from_bb == from_bb && xm.phis[i].to_bb == to_bb) {
            emit_load_opnd(b, R_RAX, xm.phis[i].src);
            emit_mov_rbp_r(b, -(scratch_base + k * 8), R_RAX);
            k++;
        }
    }
    k = 0;
    for (size_t i = 0; i < xm.nphis; i++) {
        if (xm.phis[i].from_bb == from_bb && xm.phis[i].to_bb == to_bb) {
            emit_mov_r_rbp(b, R_RAX, -(scratch_base + k * 8));
            emit_store_val(b, xm.phis[i].dest_val, R_RAX);
            k++;
        }
    }
}

static void emit_epilogue(x64_buf *b) {
    x64_emit3(b, 0x48, 0x89, 0xEC); /* mov rsp, rbp */
    x64_emit1(b, 0x5D);             /* pop rbp */
    x64_emit1(b, 0xC3);             /* ret */
}

typedef struct {
    int32_t from_bb;
    int32_t to_bb;
    int is_fail_edge;
    int32_t fail_edge_idx;
    uint32_t branch_patch_off; /* 4-byte rel32 in cond_br/br */
} x64_trampoline;

int64_t x64pe_end_function(void) {
    if (xm.failed) return 0;
    if (!xm.in_fn) { xm_fail(0, "end_function without function"); return 0; }

    /* Verify all referenced blocks (except integer.fail if lowered via edges) were placed. */
    for (size_t i = 0; i < xm.nbbs; i++) {
        if (!xm.bbs[i].placed && (int32_t)i != xm.fail_bb_id) {
            xm_fail(1, "unplaced basic block %zu", i);
            xm_reset_function();
            return 0;
        }
    }

    /* 1. Assign stack slots [rbp - off] to all SSA values & compute max outgoing call args. */
    int32_t local_bytes = 0;
    for (size_t i = 0; i < xm.nvals; i++) {
        if (xm.vals[i].kind == VK_SLOT || xm.vals[i].kind == VK_ALLOCA) {
            local_bytes += 8;
            xm.vals[i].slot_off = local_bytes;
        } else if (xm.vals[i].kind == VK_PAIR) {
            local_bytes += 16;
            xm.vals[i].slot_off = local_bytes - 8; /* val at -slot_off, ovf at -(slot_off+8) */
        }
    }
    /* Compute max simultaneous phi copies on any single edge for parallel-copy scratch. */
    int max_edge_phis = 0;
    for (size_t i = 0; i < xm.nphis; i++) {
        int c = xm_count_edge_phis(xm.phis[i].from_bb, xm.phis[i].to_bb);
        if (c > max_edge_phis) max_edge_phis = c;
    }
    int32_t phi_scratch_base = local_bytes + 8;
    if (max_edge_phis > 1) local_bytes += max_edge_phis * 8;

    uint32_t max_call_args = 0;
    for (size_t i = 0; i < xm.nops; i++) {
        if (xm.ops[i].kind == OP_CALL && xm.ops[i].arg_count > max_call_args) {
            max_call_args = xm.ops[i].arg_count;
        }
    }
    uint32_t out_area = 32; /* Win64 mandatory shadow space */
    if (max_call_args > 4) out_area += (max_call_args - 4) * 8;
    uint32_t frame_size = x64_align_up((uint32_t)local_bytes + out_area, 16);

    /* Align function entry to 16 bytes in .ftext. */
    while (xm.ftext.len & 15) x64_emit1(&xm.ftext, 0xCC);
    xm.syms[xm.fn_sym_id].kind = SYM_KIND_FUNC;
    xm.syms[xm.fn_sym_id].offset = (uint32_t)xm.ftext.len;
    xm.syms[xm.fn_sym_id].defined = 1;

    x64_buf *b = &xm.ftext;

    /* 2. Win64 prologue (+ inline guard-page probing when frame_size >= 4096). */
    x64_emit1(b, 0x55);             /* push rbp */
    x64_emit3(b, 0x48, 0x89, 0xE5); /* mov rbp, rsp */
    if (frame_size >= 4096) {
        x64_emit1(b, 0xB8); x64_emit_u32(b, frame_size); /* mov eax, frame_size */
        size_t loop_pos = b->len;
        x64_emit1(b, 0x3D); x64_emit_u32(b, 4096);       /* cmp eax, 4096 */
        x64_emit2(b, 0x76, 0x00);                        /* jbe done */
        size_t jbe_disp = b->len - 1;
        x64_emit3(b, 0x48, 0x81, 0xEC); x64_emit_u32(b, 4096); /* sub rsp, 4096 */
        x64_emit3(b, 0x85, 0x04, 0x24);                  /* test [rsp], eax */
        x64_emit1(b, 0x2D); x64_emit_u32(b, 4096);       /* sub eax, 4096 */
        x64_emit2(b, 0xEB, (uint8_t)((int8_t)((int)loop_pos - (int)(b->len + 2))));
        b->data[jbe_disp] = (uint8_t)(b->len - (jbe_disp + 1));
        x64_emit3(b, 0x48, 0x29, 0xC4);                  /* sub rsp, rax */
        x64_emit3(b, 0x85, 0x04, 0x24);                  /* test [rsp], eax */
    } else if (frame_size > 0) {
        x64_emit3(b, 0x48, 0x81, 0xEC);
        x64_emit_u32(b, frame_size);
    }

    /* 3. Save incoming parameters into their SSA stack slots. */
    static const int win64_arg_regs[4] = { R_RCX, R_RDX, R_R8, R_R9 };
    if (xm.fn_returns == 2) {
        /* main(i32 %argc, ptr %argv) */
        int64_t argc_id = -1, argv_id = -1;
        if (x64_ht_get(&xm.val_map, "argc", &argc_id)) {
            x64_emit3(b, 0x48, 0x63, 0xC1); /* movsxd rax, ecx */
            emit_store_val(b, (int32_t)argc_id, R_RAX);
        }
        if (x64_ht_get(&xm.val_map, "argv", &argv_id)) {
            emit_store_val(b, (int32_t)argv_id, R_RDX);
        }
    } else {
        for (int p = 0; p < xm.fn_params; p++) {
            char pname[64];
            snprintf(pname, sizeof(pname), "parameter.input.%d", p);
            int64_t vid = -1;
            if (!x64_ht_get(&xm.val_map, pname, &vid)) continue;
            if (p < 4) {
                emit_store_val(b, (int32_t)vid, win64_arg_regs[p]);
            } else {
                int32_t caller_off = 48 + (p - 4) * 8;
                emit_mov_r_rbp(b, R_RAX, caller_off);
                emit_store_val(b, (int32_t)vid, R_RAX);
            }
        }
    }

    /* 4. Emit instructions for all basic blocks. */
    x64_br_fixup *fixups = NULL;
    size_t nfix = 0, cap_fix = 0;
    x64_trampoline *tramps = NULL;
    size_t ntramps = 0, cap_tramps = 0;

    int32_t cur_bb = -1;
    for (size_t i = 0; i < xm.nops && !xm.failed; i++) {
        x64_op *op = &xm.ops[i];
        switch (op->kind) {
        case OP_LABEL:
            cur_bb = op->bb0;
            xm.bbs[cur_bb].code_off = (int32_t)b->len;
            break;

        case OP_ALLOCA:
        case OP_STR_PTR:
            /* Represented directly in x64_val (VK_ALLOCA / VK_GLOBAL_PTR). */
            break;

        case OP_LOAD:
            if (op->a.kind == OPND_VAL && xm.vals[op->a.id].kind == VK_ALLOCA) {
                emit_mov_r_rbp(b, R_RAX, -xm.vals[op->a.id].slot_off);
            } else if (op->a.kind == OPND_SYM) {
                emit_mov_r_sym_mem(b, R_RAX, op->a.id);
            } else {
                emit_load_opnd(b, R_R10, op->a);
                x64_emit3(b, 0x49, 0x8B, 0x02); /* mov rax, [r10] */
            }
            emit_store_val(b, op->dest, R_RAX);
            break;

        case OP_STORE:
            emit_load_opnd(b, R_RAX, op->a);
            if (op->b.kind == OPND_VAL && xm.vals[op->b.id].kind == VK_ALLOCA) {
                emit_mov_rbp_r(b, -xm.vals[op->b.id].slot_off, R_RAX);
            } else if (op->b.kind == OPND_SYM) {
                emit_mov_sym_mem_r(b, op->b.id, R_RAX);
            } else {
                emit_load_opnd(b, R_R10, op->b);
                x64_emit3(b, 0x49, 0x89, 0x02); /* mov [r10], rax */
            }
            break;

        case OP_INT:
            emit_load_opnd(b, R_RAX, op->a);
            emit_load_opnd(b, R_RCX, op->b);
            switch (op->sub) {
            case 0: x64_emit3(b, 0x48, 0x01, 0xC8); break; /* add rax, rcx */
            case 1: x64_emit3(b, 0x48, 0x29, 0xC8); break; /* sub rax, rcx */
            case 2: x64_emit4(b, 0x48, 0x0F, 0xAF, 0xC1); break; /* imul rax, rcx */
            case 3: x64_emit2(b, 0x48, 0x99); x64_emit3(b, 0x48, 0xF7, 0xF9); break; /* sdiv */
            case 4: x64_emit2(b, 0x48, 0x99); x64_emit3(b, 0x48, 0xF7, 0xF9); x64_emit3(b, 0x48, 0x89, 0xD0); break; /* srem */
            case 5: x64_emit2(b, 0x31, 0xD2); x64_emit3(b, 0x48, 0xF7, 0xF1); break; /* udiv */
            case 6: x64_emit2(b, 0x31, 0xD2); x64_emit3(b, 0x48, 0xF7, 0xF1); x64_emit3(b, 0x48, 0x89, 0xD0); break; /* urem */
            case 7: x64_emit3(b, 0x48, 0x21, 0xC8); break; /* and */
            case 8: x64_emit3(b, 0x48, 0x09, 0xC8); break; /* or */
            case 9: x64_emit3(b, 0x48, 0x31, 0xC8); break; /* xor */
            case 10: x64_emit3(b, 0x48, 0xD3, 0xE0); break; /* shl rax, cl */
            case 11: x64_emit3(b, 0x48, 0xD3, 0xF8); break; /* sar rax, cl */
            case 12: x64_emit3(b, 0x48, 0xD3, 0xE8); break; /* shr rax, cl */
            }
            emit_store_val(b, op->dest, R_RAX);
            break;

        case OP_ICMP: {
            static const uint8_t cc_map[10] = {
                0x94, /* eq */  0x95, /* ne */  0x9C, /* slt */ 0x9E, /* sle */ 0x9F, /* sgt */
                0x9D, /* sge */ 0x92, /* ult */ 0x96, /* ule */ 0x97, /* ugt */ 0x93, /* uge */
            };
            emit_load_opnd(b, R_RAX, op->a);
            emit_load_opnd(b, R_RCX, op->b);
            x64_emit3(b, 0x48, 0x39, 0xC8); /* cmp rax, rcx */
            x64_emit3(b, 0x0F, cc_map[op->sub], 0xC0); /* setcc al */
            x64_emit3(b, 0x0F, 0xB6, 0xC0); /* movzx eax, al */
            emit_store_val(b, op->dest, R_RAX);
            break;
        }

        case OP_FLOAT:
            emit_load_opnd(b, R_RAX, op->a);
            emit_load_opnd(b, R_RCX, op->b);
            x64_emit4(b, 0x66, 0x48, 0x0F, 0x6E); x64_emit1(b, 0xC0); /* movq xmm0, rax */
            x64_emit4(b, 0x66, 0x48, 0x0F, 0x6E); x64_emit1(b, 0xC9); /* movq xmm1, rcx */
            if (op->sub == 0) x64_emit4(b, 0xF2, 0x0F, 0x58, 0xC1); /* addsd */
            else if (op->sub == 1) x64_emit4(b, 0xF2, 0x0F, 0x5C, 0xC1); /* subsd */
            else if (op->sub == 2) x64_emit4(b, 0xF2, 0x0F, 0x59, 0xC1); /* mulsd */
            else if (op->sub == 3) x64_emit4(b, 0xF2, 0x0F, 0x5E, 0xC1); /* divsd */
            else if (op->sub == 4) {
                int32_t fmod_sym = xm_sym_intern("fmod");
                emit_call_sym(b, fmod_sym);
            }
            x64_emit4(b, 0x66, 0x48, 0x0F, 0x7E); x64_emit1(b, 0xC0); /* movq rax, xmm0 */
            emit_store_val(b, op->dest, R_RAX);
            break;

        case OP_FCMP:
            emit_load_opnd(b, R_RAX, op->a);
            emit_load_opnd(b, R_RCX, op->b);
            x64_emit4(b, 0x66, 0x48, 0x0F, 0x6E); x64_emit1(b, 0xC0); /* movq xmm0, rax */
            x64_emit4(b, 0x66, 0x48, 0x0F, 0x6E); x64_emit1(b, 0xC9); /* movq xmm1, rcx */
            switch (op->sub) {
            case 0: emit_mov_r_imm64(b, R_RAX, 0); break; /* false */
            case 15: emit_mov_r_imm64(b, R_RAX, 1); break; /* true */
            case 1: /* oeq */
                x64_emit4(b, 0x66, 0x0F, 0x2E, 0xC1);
                x64_emit3(b, 0x0F, 0x94, 0xC0); x64_emit3(b, 0x0F, 0x9B, 0xC1);
                x64_emit2(b, 0x20, 0xC8); x64_emit3(b, 0x0F, 0xB6, 0xC0); break;
            case 2: /* ogt */
                x64_emit4(b, 0x66, 0x0F, 0x2E, 0xC1);
                x64_emit3(b, 0x0F, 0x97, 0xC0); x64_emit3(b, 0x0F, 0xB6, 0xC0); break;
            case 3: /* oge */
                x64_emit4(b, 0x66, 0x0F, 0x2E, 0xC1);
                x64_emit3(b, 0x0F, 0x93, 0xC0); x64_emit3(b, 0x0F, 0xB6, 0xC0); break;
            case 4: /* olt: ucomisd xmm1, xmm0; seta al */
                x64_emit4(b, 0x66, 0x0F, 0x2E, 0xC8);
                x64_emit3(b, 0x0F, 0x97, 0xC0); x64_emit3(b, 0x0F, 0xB6, 0xC0); break;
            case 5: /* ole: ucomisd xmm1, xmm0; setae al */
                x64_emit4(b, 0x66, 0x0F, 0x2E, 0xC8);
                x64_emit3(b, 0x0F, 0x93, 0xC0); x64_emit3(b, 0x0F, 0xB6, 0xC0); break;
            case 6: /* one */
                x64_emit4(b, 0x66, 0x0F, 0x2E, 0xC1);
                x64_emit3(b, 0x0F, 0x95, 0xC0); x64_emit3(b, 0x0F, 0x9B, 0xC1);
                x64_emit2(b, 0x20, 0xC8); x64_emit3(b, 0x0F, 0xB6, 0xC0); break;
            case 7: /* ord */
                x64_emit4(b, 0x66, 0x0F, 0x2E, 0xC1);
                x64_emit3(b, 0x0F, 0x9B, 0xC0); x64_emit3(b, 0x0F, 0xB6, 0xC0); break;
            case 8: /* uno */
                x64_emit4(b, 0x66, 0x0F, 0x2E, 0xC1);
                x64_emit3(b, 0x0F, 0x9A, 0xC0); x64_emit3(b, 0x0F, 0xB6, 0xC0); break;
            case 9: /* ueq */
                x64_emit4(b, 0x66, 0x0F, 0x2E, 0xC1);
                x64_emit3(b, 0x0F, 0x94, 0xC0); x64_emit3(b, 0x0F, 0xB6, 0xC0); break;
            case 10: /* ugt */
                x64_emit4(b, 0x66, 0x0F, 0x2E, 0xC1);
                x64_emit3(b, 0x0F, 0x97, 0xC0); x64_emit3(b, 0x0F, 0x9A, 0xC1);
                x64_emit2(b, 0x08, 0xC8); x64_emit3(b, 0x0F, 0xB6, 0xC0); break;
            case 11: /* uge */
                x64_emit4(b, 0x66, 0x0F, 0x2E, 0xC1);
                x64_emit3(b, 0x0F, 0x93, 0xC0); x64_emit3(b, 0x0F, 0x9A, 0xC1);
                x64_emit2(b, 0x08, 0xC8); x64_emit3(b, 0x0F, 0xB6, 0xC0); break;
            case 12: /* ult */
                x64_emit4(b, 0x66, 0x0F, 0x2E, 0xC1);
                x64_emit3(b, 0x0F, 0x92, 0xC0); x64_emit3(b, 0x0F, 0xB6, 0xC0); break;
            case 13: /* ule */
                x64_emit4(b, 0x66, 0x0F, 0x2E, 0xC1);
                x64_emit3(b, 0x0F, 0x96, 0xC0); x64_emit3(b, 0x0F, 0xB6, 0xC0); break;
            case 14: /* une */
                x64_emit4(b, 0x66, 0x0F, 0x2E, 0xC1);
                x64_emit3(b, 0x0F, 0x95, 0xC0); x64_emit3(b, 0x0F, 0x9A, 0xC1);
                x64_emit2(b, 0x08, 0xC8); x64_emit3(b, 0x0F, 0xB6, 0xC0); break;
            }
            emit_store_val(b, op->dest, R_RAX);
            break;

        case OP_CAST:
            emit_load_opnd(b, R_RAX, op->a);
            if (op->sub == 0) { /* zext1 */
                x64_emit3(b, 0x83, 0xE0, 0x01); /* and eax, 1 */
            } else if (op->sub == 3) { /* sitofp */
                x64_emit4(b, 0xF2, 0x48, 0x0F, 0x2A); x64_emit1(b, 0xC0); /* cvtsi2sd xmm0, rax */
                x64_emit4(b, 0x66, 0x48, 0x0F, 0x7E); x64_emit1(b, 0xC0); /* movq rax, xmm0 */
            } else if (op->sub == 5) { /* sext32 */
                x64_emit3(b, 0x48, 0x63, 0xC0); /* movsxd rax, eax */
            }
            /* i2d (1), d2i (2), ptrtoint (4) are bit-identical 64-bit moves. */
            emit_store_val(b, op->dest, R_RAX);
            break;

        case OP_AND1:
            emit_load_opnd(b, R_RAX, op->a);
            emit_load_opnd(b, R_RCX, op->b);
            x64_emit3(b, 0x48, 0x21, 0xC8); /* and rax, rcx */
            x64_emit3(b, 0x83, 0xE0, 0x01); /* and eax, 1 */
            emit_store_val(b, op->dest, R_RAX);
            break;

        case OP_CALL: {
            for (uint32_t k = 4; k < op->arg_count; k++) {
                emit_load_opnd(b, R_RAX, xm.call_args[op->arg_start + k]);
                x64_emit4(b, 0x48, 0x89, 0x84, 0x24);
                x64_emit_u32(b, 32u + (k - 4u) * 8u);
            }
            uint32_t reg_n = op->arg_count < 4 ? op->arg_count : 4;
            for (uint32_t k = 0; k < reg_n; k++) {
                emit_load_opnd(b, win64_arg_regs[k], xm.call_args[op->arg_start + k]);
            }
            emit_call_sym(b, op->callee_sym);
            if (!op->sub && op->dest >= 0) {
                emit_store_val(b, op->dest, R_RAX);
            }
            break;
        }

        case OP_OVERFLOW:
            emit_load_opnd(b, R_RAX, op->a);
            emit_load_opnd(b, R_RCX, op->b);
            if (op->sub == 0) x64_emit3(b, 0x48, 0x01, 0xC8);       /* add rax, rcx */
            else if (op->sub == 1) x64_emit3(b, 0x48, 0x29, 0xC8);  /* sub rax, rcx */
            else x64_emit4(b, 0x48, 0x0F, 0xAF, 0xC1);              /* imul rax, rcx */
            x64_emit3(b, 0x0F, 0x90, 0xC1);                         /* seto cl */
            x64_emit3(b, 0x0F, 0xB6, 0xC9);                         /* movzx ecx, cl */
            emit_mov_rbp_r(b, -xm.vals[op->dest].slot_off, R_RAX);
            emit_mov_rbp_r(b, -(xm.vals[op->dest].slot_off + 8), R_RCX);
            break;

        case OP_EXTRACT: {
            int32_t base_off = xm.vals[op->a.id].slot_off;
            emit_mov_r_rbp(b, R_RAX, op->sub == 0 ? -base_off : -(base_off + 8));
            emit_store_val(b, op->dest, R_RAX);
            break;
        }

        case OP_BR: {
            int32_t target = op->bb0;
            if (target == xm.fail_bb_id) {
                int32_t fe = xm_find_fail_edge(cur_bb);
                if (fe >= 0) {
                    x64_emit1(b, 0xE9);
                    uint32_t po = (uint32_t)b->len;
                    x64_emit_u32(b, 0);
                    if (ntramps == cap_tramps) {
                        size_t grown_cap = cap_tramps ? cap_tramps * 2 : 16;
                        x64_trampoline *grown = (x64_trampoline *)realloc(tramps, grown_cap * sizeof(*tramps));
                        if (!grown) { xm_fail(1, "out of memory growing tramps"); goto branch_cleanup; }
                        tramps = grown;
                        cap_tramps = grown_cap;
                    }
                    tramps[ntramps++] = (x64_trampoline){ cur_bb, target, 1, fe, po };
                    break;
                }
            }
            emit_edge_phis(b, cur_bb, target, phi_scratch_base);
            x64_emit1(b, 0xE9);
            uint32_t po = (uint32_t)b->len;
            x64_emit_u32(b, 0);
            if (nfix == cap_fix) {
                size_t grown_cap = cap_fix ? cap_fix * 2 : 64;
                x64_br_fixup *grown = (x64_br_fixup *)realloc(fixups, grown_cap * sizeof(*fixups));
                if (!grown) { xm_fail(1, "out of memory growing fixups"); goto branch_cleanup; }
                fixups = grown;
                cap_fix = grown_cap;
            }
            fixups[nfix++] = (x64_br_fixup){ po, target };
            break;
        }

        case OP_COND_BR: {
            emit_load_opnd(b, R_RAX, op->a);
            x64_emit2(b, 0xA8, 0x01); /* test al, 1 */
            /* jnz then_bb */
            x64_emit2(b, 0x0F, 0x85);
            uint32_t then_po = (uint32_t)b->len;
            x64_emit_u32(b, 0);
            int then_fail = (op->bb0 == xm.fail_bb_id) ? xm_find_fail_edge(cur_bb) : -1;
            if (then_fail >= 0 || xm_count_edge_phis(cur_bb, op->bb0) > 0) {
                if (ntramps == cap_tramps) {
                    size_t grown_cap = cap_tramps ? cap_tramps * 2 : 16;
                    x64_trampoline *grown = (x64_trampoline *)realloc(tramps, grown_cap * sizeof(*tramps));
                    if (!grown) { xm_fail(1, "out of memory growing tramps"); goto branch_cleanup; }
                    tramps = grown;
                    cap_tramps = grown_cap;
                }
                tramps[ntramps++] = (x64_trampoline){ cur_bb, op->bb0, then_fail >= 0, then_fail, then_po };
            } else {
                if (nfix == cap_fix) {
                    size_t grown_cap = cap_fix ? cap_fix * 2 : 64;
                    x64_br_fixup *grown = (x64_br_fixup *)realloc(fixups, grown_cap * sizeof(*fixups));
                    if (!grown) { xm_fail(1, "out of memory growing fixups"); goto branch_cleanup; }
                    fixups = grown;
                    cap_fix = grown_cap;
                }
                fixups[nfix++] = (x64_br_fixup){ then_po, op->bb0 };
            }
            /* else_bb fallthrough jump */
            int else_fail = (op->bb1 == xm.fail_bb_id) ? xm_find_fail_edge(cur_bb) : -1;
            if (else_fail >= 0) {
                x64_emit1(b, 0xE9);
                uint32_t else_po = (uint32_t)b->len;
                x64_emit_u32(b, 0);
                if (ntramps == cap_tramps) {
                    size_t grown_cap = cap_tramps ? cap_tramps * 2 : 16;
                    x64_trampoline *grown = (x64_trampoline *)realloc(tramps, grown_cap * sizeof(*tramps));
                    if (!grown) { xm_fail(1, "out of memory growing tramps"); goto branch_cleanup; }
                    tramps = grown;
                    cap_tramps = grown_cap;
                }
                tramps[ntramps++] = (x64_trampoline){ cur_bb, op->bb1, 1, else_fail, else_po };
            } else {
                emit_edge_phis(b, cur_bb, op->bb1, phi_scratch_base);
                x64_emit1(b, 0xE9);
                uint32_t else_po = (uint32_t)b->len;
                x64_emit_u32(b, 0);
                if (nfix == cap_fix) {
                    size_t grown_cap = cap_fix ? cap_fix * 2 : 64;
                    x64_br_fixup *grown = (x64_br_fixup *)realloc(fixups, grown_cap * sizeof(*fixups));
                    if (!grown) { xm_fail(1, "out of memory growing fixups"); goto branch_cleanup; }
                    fixups = grown;
                    cap_fix = grown_cap;
                }
                fixups[nfix++] = (x64_br_fixup){ else_po, op->bb1 };
            }
            break;
        }

        case OP_RET:
            emit_load_opnd(b, R_RAX, op->a);
            emit_epilogue(b);
            break;

        case OP_RET_VOID:
            emit_epilogue(b);
            break;

        case OP_RET_I32:
            if (op->a.kind == OPND_NONE) emit_mov_r_imm64(b, R_RAX, 0);
            else emit_load_opnd(b, R_RAX, op->a);
            emit_epilogue(b);
            break;

        case OP_UNREACHABLE:
            x64_emit2(b, 0x0F, 0x0B); /* ud2 */
            break;
        }
    }

    /* 5. Emit cold trampolines (critical-edge phi copies and integer_failure thunks). */
    int32_t int_fail_sym = xm.nfail_edges > 0 ? xm_sym_intern("__freak_int_fail") : -1;
    for (size_t i = 0; i < ntramps && !xm.failed; i++) {
        x64_trampoline *t = &tramps[i];
        int32_t disp = (int32_t)((int64_t)b->len - (int64_t)(t->branch_patch_off + 4));
        x64_patch_i32(b, t->branch_patch_off, disp);
        if (t->is_fail_edge) {
            x64_fail_edge *fe = &xm.fail_edges[t->fail_edge_idx];
            emit_lea_r_sym(b, R_RCX, fe->reason_sym);
            emit_lea_r_sym(b, R_RDX, fe->op_sym);
            emit_call_sym(b, int_fail_sym);
            x64_emit2(b, 0x0F, 0x0B); /* ud2 */
        } else {
            emit_edge_phis(b, t->from_bb, t->to_bb, phi_scratch_base);
            x64_emit1(b, 0xE9);
            uint32_t po = (uint32_t)b->len;
            x64_emit_u32(b, 0);
            if (nfix == cap_fix) {
                size_t grown_cap = cap_fix ? cap_fix * 2 : 64;
                x64_br_fixup *grown = (x64_br_fixup *)realloc(fixups, grown_cap * sizeof(*fixups));
                if (!grown) { xm_fail(1, "out of memory growing fixups"); goto branch_cleanup; }
                fixups = grown;
                cap_fix = grown_cap;
            }
            fixups[nfix++] = (x64_br_fixup){ po, t->to_bb };
        }
    }

    /* 6. Patch intra-function branch offsets. */
    for (size_t i = 0; i < nfix && !xm.failed; i++) {
        int32_t target_off = xm.bbs[fixups[i].target_bb].code_off;
        if (target_off < 0) { xm_fail(1, "branch to unplaced block"); break; }
        int32_t disp = (int32_t)((int64_t)target_off - (int64_t)(fixups[i].patch_off + 4));
        x64_patch_i32(b, fixups[i].patch_off, disp);
    }

branch_cleanup:
    free(fixups);
    free(tramps);
    xm_reset_function();
    return xm.failed ? 0 : 1;
}

/* ------------------------------------------------------------------ */
/* ib2 Sink Implementation                                            */
/* ------------------------------------------------------------------ */

int64_t x64pe_open(freak_word module_name, freak_word source_file, freak_word source_dir) {
    (void)module_name; (void)source_file; (void)source_dir;
    xm_dispose();
    xm.failed = 0;
    xm.error[0] = '\0';
    xm.open = 1;
    return 1;
}

int64_t x64pe_close(void) {
    xm_dispose();
    return 1;
}

int64_t x64pe_declare(freak_word name, int64_t returns_void, int64_t parameters) {
    (void)returns_void; (void)parameters;
    if (xm.failed || !xm.open) return 0;
    xm_sym_intern(xm_cstr(name));
    return 1;
}

int64_t x64pe_declare_support(int64_t kind) {
    if (xm.failed || !xm.open) return 0;
    if (kind == 1) {
        xm_sym_intern("__freak_int_fail");
        static const char *messages[][2] = {
            { "__freak_int_overflow", "overflow" },
            { "__freak_int_division_by_zero", "division by zero" },
            { "__freak_int_addition", "addition" },
            { "__freak_int_subtraction", "subtraction" },
            { "__freak_int_multiplication", "multiplication" },
            { "__freak_int_division", "division" },
            { "__freak_int_remainder", "remainder" },
            { "__freak_int_negation", "negation" },
        };
        for (size_t i = 0; i < sizeof(messages) / sizeof(messages[0]); i++) {
            xm_define_string_bytes(messages[i][0], messages[i][1], strlen(messages[i][1]));
        }
        return 1;
    }
    if (kind == 2) {
        xm_sym_intern("puts");
        xm_sym_intern("printf");
        xm_sym_intern("strlen");
        return 1;
    }
    if (kind == 3) {
        int32_t sid = xm_sym_intern("__freak_drop_result");
        if (!xm.syms[sid].defined) {
            int32_t rel = xm_sym_intern("freak_llvm_fs_result_release");
            while (xm.ftext.len & 15) x64_emit1(&xm.ftext, 0xCC);
            xm.syms[sid].kind = SYM_KIND_FUNC;
            xm.syms[sid].offset = (uint32_t)xm.ftext.len;
            xm.syms[sid].defined = 1;
            /* test rcx, rcx; jz done; sub rsp, 40; call release; add rsp, 40; done: ret */
            x64_emit3(&xm.ftext, 0x48, 0x85, 0xC9);
            x64_emit2(&xm.ftext, 0x74, 0x0D);
            x64_emit4(&xm.ftext, 0x48, 0x83, 0xEC, 0x28);
            emit_call_sym(&xm.ftext, rel);
            x64_emit4(&xm.ftext, 0x48, 0x83, 0xC4, 0x28);
            x64_emit1(&xm.ftext, 0xC3);
        }
        return 1;
    }
    xm_fail(1, "unknown support kind %lld", (long long)kind);
    return 0;
}

int64_t x64pe_global(freak_word name) {
    if (xm.failed || !xm.open) return 0;
    int32_t sid = xm_sym_intern(xm_cstr(name));
    if (xm.syms[sid].defined) return 1;
    xm.syms[sid].kind = SYM_KIND_GLOB;
    xm.syms[sid].offset = xm.fdata_size;
    xm.syms[sid].defined = 1;
    xm.fdata_size += 8;
    return 1;
}

int64_t x64pe_string(freak_word name, freak_word text) {
    if (xm.failed || !xm.open) return 0;
    const char *bare = xm_bare(xm_cstr(name));
    const unsigned char *src = (const unsigned char *)text.data;
    size_t n = text.length;
    char stack_buf[512];
    char *bytes = n + 1 <= sizeof(stack_buf) ? stack_buf : (char *)malloc(n + 1);
    if (!bytes) { fprintf(stderr, "freak: out of memory in x64pe\n"); exit(70); }
    size_t out = 0;
    for (size_t i = 0; i < n; i++) {
        if (src[i] == '\\' && i + 2 < n) {
            char hex[3] = { (char)src[i + 1], (char)src[i + 2], 0 };
            char *end = NULL;
            long v = strtol(hex, &end, 16);
            if (end == hex + 2) { bytes[out++] = (char)v; i += 2; continue; }
        }
        bytes[out++] = (char)src[i];
    }
    xm_define_string_bytes(bare, bytes, out);
    if (bytes != stack_buf) free(bytes);
    return 1;
}

int64_t x64pe_string_raw(freak_word name, freak_word text) {
    if (xm.failed || !xm.open) return 0;
    xm_define_string_bytes(xm_bare(xm_cstr(name)), text.data ? text.data : "", text.length);
    return 1;
}

int64_t x64pe_string_lit(freak_word name, freak_word text) {
    if (xm.failed || !xm.open) return 0;
    const char *bare = xm_bare(xm_cstr(name));
    const unsigned char *src = (const unsigned char *)text.data;
    size_t n = text.length;
    char stack_buf[512];
    char *bytes = n + 1 <= sizeof(stack_buf) ? stack_buf : (char *)malloc(n + 1);
    if (!bytes) { fprintf(stderr, "freak: out of memory in x64pe\n"); exit(70); }
    size_t out = 0;
    for (size_t i = 0; i < n; i++) {
        if (src[i] == '\\' && i + 3 < n && src[i + 1] == 'x') {
            char hex[3] = { (char)src[i + 2], (char)src[i + 3], 0 };
            char *end = NULL;
            long v = strtol(hex, &end, 16);
            if (end == hex + 2) { bytes[out++] = (char)v; i += 3; continue; }
        }
        bytes[out++] = (char)src[i];
    }
    xm_define_string_bytes(bare, bytes, out);
    if (bytes != stack_buf) free(bytes);
    return 1;
}

int64_t x64pe_begin_function(freak_word symbol, int64_t returns, int64_t parameters,
                             freak_word debug_name, int64_t line) {
    (void)debug_name; (void)line;
    if (xm.failed || !xm.open) return 0;
    xm_reset_function();
    xm.in_fn = 1;
    xm.fn_sym_id = xm_sym_intern(xm_cstr(symbol));
    xm.fn_returns = (int)returns;
    xm.fn_params = (int)parameters;
    xm.fn_terminated = 0;
    xm.fn_cur_bb = -1;
    if (returns == 2) {
        int32_t a = xm_val_intern("%argc");
        int32_t b = xm_val_intern("%argv");
        xm.vals[a].kind = VK_SLOT;
        xm.vals[b].kind = VK_SLOT;
    } else {
        for (int64_t i = 0; i < parameters; i++) {
            char pn[64];
            snprintf(pn, sizeof(pn), "%%parameter.input.%lld", (long long)i);
            int32_t id = xm_val_intern(pn);
            xm.vals[id].kind = VK_SLOT;
        }
    }
    return 1;
}

int64_t x64pe_label(freak_word name) {
    if (xm.failed || !xm.in_fn) return 0;
    int32_t bb = xm_bb_intern(xm_cstr(name));
    xm.bbs[bb].placed = 1;
    xm.fn_cur_bb = bb;
    xm.fn_terminated = 0;
    x64_op *op = xm_push_op(OP_LABEL);
    op->bb0 = bb;
    return 1;
}

int64_t x64pe_set_line(int64_t line) {
    (void)line;
    return xm.failed ? 0 : 1;
}

static int xm_ready_for_insn(void) {
    if (xm.failed || !xm.in_fn || xm.fn_cur_bb < 0) return 0;
    if (xm.fn_terminated) return -1; /* dead code after terminator: ignore */
    return 1;
}

static int32_t xm_define_slot(const char *dest_str, uint8_t kind) {
    if (!dest_str || !dest_str[0]) return -1;
    int32_t id = xm_val_intern(dest_str);
    xm.vals[id].kind = kind;
    return id;
}

int64_t x64pe_alloca(freak_word dest) {
    int r = xm_ready_for_insn();
    if (r <= 0) return r == 0 ? 0 : 1;
    xm_define_slot(xm_cstr(dest), VK_ALLOCA);
    return 1;
}

int64_t x64pe_load(freak_word dest, freak_word pointer) {
    int r = xm_ready_for_insn();
    if (r <= 0) return r == 0 ? 0 : 1;
    x64_op *op = xm_push_op(OP_LOAD);
    op->dest = xm_define_slot(xm_cstr(dest), VK_SLOT);
    op->a = xm_parse_opnd(xm_cstr(pointer), 0);
    return xm.failed ? 0 : 1;
}

int64_t x64pe_store(freak_word value, freak_word pointer) {
    int r = xm_ready_for_insn();
    if (r <= 0) return r == 0 ? 0 : 1;
    x64_op *op = xm_push_op(OP_STORE);
    op->a = xm_parse_opnd(xm_cstr(value), 0);
    op->b = xm_parse_opnd(xm_cstr(pointer), 0);
    return xm.failed ? 0 : 1;
}

int64_t x64pe_int(freak_word dest, freak_word operation, freak_word left, freak_word right) {
    int r = xm_ready_for_insn();
    if (r <= 0) return r == 0 ? 0 : 1;
    const char *ops = xm_cstr(operation);
    uint8_t sub = 255;
    if (strcmp(ops, "add") == 0) sub = 0;
    else if (strcmp(ops, "sub") == 0) sub = 1;
    else if (strcmp(ops, "mul") == 0) sub = 2;
    else if (strcmp(ops, "sdiv") == 0) sub = 3;
    else if (strcmp(ops, "srem") == 0) sub = 4;
    else if (strcmp(ops, "udiv") == 0) sub = 5;
    else if (strcmp(ops, "urem") == 0) sub = 6;
    else if (strcmp(ops, "and") == 0) sub = 7;
    else if (strcmp(ops, "or") == 0) sub = 8;
    else if (strcmp(ops, "xor") == 0) sub = 9;
    else if (strcmp(ops, "shl") == 0) sub = 10;
    else if (strcmp(ops, "ashr") == 0) sub = 11;
    else if (strcmp(ops, "lshr") == 0) sub = 12;
    else { xm_fail(1, "unknown int op '%s'", ops); return 0; }
    x64_op *op = xm_push_op(OP_INT);
    op->sub = sub;
    op->dest = xm_define_slot(xm_cstr(dest), VK_SLOT);
    op->a = xm_parse_opnd(xm_cstr(left), 0);
    op->b = xm_parse_opnd(xm_cstr(right), 0);
    return xm.failed ? 0 : 1;
}

int64_t x64pe_icmp(freak_word dest, freak_word predicate, freak_word left, freak_word right) {
    int r = xm_ready_for_insn();
    if (r <= 0) return r == 0 ? 0 : 1;
    const char *p = xm_cstr(predicate);
    uint8_t sub = 255;
    if (strcmp(p, "eq") == 0) sub = 0;
    else if (strcmp(p, "ne") == 0) sub = 1;
    else if (strcmp(p, "slt") == 0) sub = 2;
    else if (strcmp(p, "sle") == 0) sub = 3;
    else if (strcmp(p, "sgt") == 0) sub = 4;
    else if (strcmp(p, "sge") == 0) sub = 5;
    else if (strcmp(p, "ult") == 0) sub = 6;
    else if (strcmp(p, "ule") == 0) sub = 7;
    else if (strcmp(p, "ugt") == 0) sub = 8;
    else if (strcmp(p, "uge") == 0) sub = 9;
    else { xm_fail(1, "unknown icmp '%s'", p); return 0; }
    x64_op *op = xm_push_op(OP_ICMP);
    op->sub = sub;
    op->dest = xm_define_slot(xm_cstr(dest), VK_SLOT);
    op->a = xm_parse_opnd(xm_cstr(left), 0);
    op->b = xm_parse_opnd(xm_cstr(right), 0);
    return xm.failed ? 0 : 1;
}

int64_t x64pe_float(freak_word dest, freak_word operation, freak_word left, freak_word right) {
    int r = xm_ready_for_insn();
    if (r <= 0) return r == 0 ? 0 : 1;
    const char *ops = xm_cstr(operation);
    uint8_t sub = 255;
    if (strcmp(ops, "fadd") == 0) sub = 0;
    else if (strcmp(ops, "fsub") == 0) sub = 1;
    else if (strcmp(ops, "fmul") == 0) sub = 2;
    else if (strcmp(ops, "fdiv") == 0) sub = 3;
    else if (strcmp(ops, "frem") == 0) sub = 4;
    else { xm_fail(1, "unknown float op '%s'", ops); return 0; }
    x64_op *op = xm_push_op(OP_FLOAT);
    op->sub = sub;
    op->dest = xm_define_slot(xm_cstr(dest), VK_SLOT);
    op->a = xm_parse_opnd(xm_cstr(left), 1);
    op->b = xm_parse_opnd(xm_cstr(right), 1);
    return xm.failed ? 0 : 1;
}

int64_t x64pe_fcmp(freak_word dest, freak_word predicate, freak_word left, freak_word right) {
    int r = xm_ready_for_insn();
    if (r <= 0) return r == 0 ? 0 : 1;
    const char *p = xm_cstr(predicate);
    static const char *names[16] = {
        "false", "oeq", "ogt", "oge", "olt", "ole", "one", "ord",
        "uno",   "ueq", "ugt", "uge", "ult", "ule", "une", "true",
    };
    uint8_t sub = 255;
    for (uint8_t i = 0; i < 16; i++) {
        if (strcmp(p, names[i]) == 0) { sub = i; break; }
    }
    if (sub == 255) { xm_fail(1, "unknown fcmp '%s'", p); return 0; }
    x64_op *op = xm_push_op(OP_FCMP);
    op->sub = sub;
    op->dest = xm_define_slot(xm_cstr(dest), VK_SLOT);
    op->a = xm_parse_opnd(xm_cstr(left), 1);
    op->b = xm_parse_opnd(xm_cstr(right), 1);
    return xm.failed ? 0 : 1;
}

int64_t x64pe_cast(freak_word dest, freak_word kind, freak_word value) {
    int r = xm_ready_for_insn();
    if (r <= 0) return r == 0 ? 0 : 1;
    const char *k = xm_cstr(kind);
    uint8_t sub = 255;
    int is_flt = 0;
    if (strcmp(k, "zext1") == 0) sub = 0;
    else if (strcmp(k, "i2d") == 0) sub = 1;
    else if (strcmp(k, "d2i") == 0) { sub = 2; is_flt = 1; }
    else if (strcmp(k, "sitofp") == 0) sub = 3;
    else if (strcmp(k, "ptrtoint") == 0) sub = 4;
    else if (strcmp(k, "sext32") == 0) sub = 5;
    else { xm_fail(1, "unknown cast '%s'", k); return 0; }
    x64_op *op = xm_push_op(OP_CAST);
    op->sub = sub;
    op->dest = xm_define_slot(xm_cstr(dest), VK_SLOT);
    op->a = xm_parse_opnd(xm_cstr(value), is_flt);
    return xm.failed ? 0 : 1;
}

int64_t x64pe_and1(freak_word dest, freak_word left, freak_word right) {
    int r = xm_ready_for_insn();
    if (r <= 0) return r == 0 ? 0 : 1;
    x64_op *op = xm_push_op(OP_AND1);
    op->dest = xm_define_slot(xm_cstr(dest), VK_SLOT);
    op->a = xm_parse_opnd(xm_cstr(left), 0);
    op->b = xm_parse_opnd(xm_cstr(right), 0);
    return xm.failed ? 0 : 1;
}

int64_t x64pe_string_pointer(freak_word dest, freak_word global_name) {
    int r = xm_ready_for_insn();
    if (r <= 0) return r == 0 ? 0 : 1;
    int32_t id = xm_define_slot(xm_cstr(dest), VK_GLOBAL_PTR);
    xm.vals[id].sym_id = xm_sym_intern(xm_cstr(global_name));
    return 1;
}

static int64_t x64pe_call_common(const char *dest_s, const char *callee_s,
                                 const x64_opnd *args, uint32_t argc, int64_t returns_void) {
    x64_op *op = xm_push_op(OP_CALL);
    op->sub = returns_void ? 1 : 0;
    op->callee_sym = xm_sym_intern(callee_s);
    op->arg_start = (uint32_t)xm.ncall_args;
    op->arg_count = argc;
    for (uint32_t i = 0; i < argc; i++) xm_push_arg(args[i]);
    if (!returns_void && dest_s && dest_s[0]) {
        op->dest = xm_define_slot(dest_s, VK_SLOT);
    }
    return xm.failed ? 0 : 1;
}

int64_t x64pe_call(freak_word dest, freak_word callee, freak_word arguments, int64_t returns_void) {
    int r = xm_ready_for_insn();
    if (r <= 0) return r == 0 ? 0 : 1;
    const char *dest_s = xm_cstr(dest);
    const char *callee_s = xm_cstr(callee);
    const char *list = xm_cstr(arguments);
    size_t len = strlen(list);
    char stack_copy[512];
    char *copy = len + 1 <= sizeof(stack_copy) ? stack_copy : (char *)malloc(len + 1);
    if (!copy) { fprintf(stderr, "freak: out of memory in x64pe\n"); exit(70); }
    memcpy(copy, list, len + 1);

    x64_opnd stack_args[16];
    uint32_t cap = 16, argc = 0;
    x64_opnd *args = stack_args;
    char *start = copy;
    for (char *c = copy; *c; c++) {
        if (*c != '|') continue;
        *c = '\0';
        if (argc == cap) {
            uint32_t grown_cap = cap * 2;
            x64_opnd *na = (x64_opnd *)malloc(grown_cap * sizeof(*na));
            if (!na) {
                if (args != stack_args) free(args);
                if (copy != stack_copy) free(copy);
                xm_fail(1, "out of memory growing call arguments");
                return 0;
            }
            cap = grown_cap;
            memcpy(na, args, argc * sizeof(*na));
            if (args != stack_args) free(args);
            args = na;
        }
        args[argc++] = xm_parse_opnd(start, 0);
        start = c + 1;
    }
    int64_t ret = x64pe_call_common(dest_s, callee_s, args, argc, returns_void);
    if (args != stack_args) free(args);
    if (copy != stack_copy) free(copy);
    return ret;
}

int64_t x64pe_call1(freak_word dest, freak_word callee, freak_word arg0, int64_t returns_void) {
    int r = xm_ready_for_insn();
    if (r <= 0) return r == 0 ? 0 : 1;
    x64_opnd a[1] = { xm_parse_opnd(xm_cstr(arg0), 0) };
    return x64pe_call_common(xm_cstr(dest), xm_cstr(callee), a, 1, returns_void);
}

int64_t x64pe_call2(freak_word dest, freak_word callee, freak_word arg0, freak_word arg1, int64_t returns_void) {
    int r = xm_ready_for_insn();
    if (r <= 0) return r == 0 ? 0 : 1;
    x64_opnd a[2] = { xm_parse_opnd(xm_cstr(arg0), 0), xm_parse_opnd(xm_cstr(arg1), 0) };
    return x64pe_call_common(xm_cstr(dest), xm_cstr(callee), a, 2, returns_void);
}

int64_t x64pe_call3(freak_word dest, freak_word callee, freak_word arg0, freak_word arg1, freak_word arg2, int64_t returns_void) {
    int r = xm_ready_for_insn();
    if (r <= 0) return r == 0 ? 0 : 1;
    x64_opnd a[3] = {
        xm_parse_opnd(xm_cstr(arg0), 0),
        xm_parse_opnd(xm_cstr(arg1), 0),
        xm_parse_opnd(xm_cstr(arg2), 0),
    };
    return x64pe_call_common(xm_cstr(dest), xm_cstr(callee), a, 3, returns_void);
}

int64_t x64pe_br(freak_word label) {
    int r = xm_ready_for_insn();
    if (r <= 0) return r == 0 ? 0 : 1;
    x64_op *op = xm_push_op(OP_BR);
    op->bb0 = xm_bb_intern(xm_cstr(label));
    xm.fn_terminated = 1;
    return 1;
}

int64_t x64pe_cond_br(freak_word condition, freak_word then_label, freak_word else_label, int64_t cold) {
    (void)cold;
    int r = xm_ready_for_insn();
    if (r <= 0) return r == 0 ? 0 : 1;
    x64_op *op = xm_push_op(OP_COND_BR);
    op->a = xm_parse_opnd(xm_cstr(condition), 0);
    op->bb0 = xm_bb_intern(xm_cstr(then_label));
    op->bb1 = xm_bb_intern(xm_cstr(else_label));
    xm.fn_terminated = 1;
    return xm.failed ? 0 : 1;
}

static void xm_add_phi(int32_t from_bb, int32_t to_bb, int32_t dest_val, x64_opnd src) {
    if (xm.nphis == xm.cap_phis) {
        size_t nc = xm.cap_phis ? xm.cap_phis * 2 : 32;
        xm.phis = (x64_phi_copy *)realloc(xm.phis, nc * sizeof(*xm.phis));
        if (!xm.phis) { fprintf(stderr, "freak: out of memory in x64pe\n"); exit(70); }
        xm.cap_phis = nc;
    }
    xm.phis[xm.nphis++] = (x64_phi_copy){ from_bb, to_bb, dest_val, src };
}

int64_t x64pe_phi2(freak_word dest, freak_word first, freak_word first_block,
                   freak_word second, freak_word second_block) {
    int r = xm_ready_for_insn();
    if (r <= 0) return r == 0 ? 0 : 1;
    int32_t dest_id = xm_define_slot(xm_cstr(dest), VK_SLOT);
    x64_opnd v1 = xm_parse_opnd(xm_cstr(first), 0);
    int32_t b1 = xm_bb_intern(xm_cstr(first_block));
    x64_opnd v2 = xm_parse_opnd(xm_cstr(second), 0);
    int32_t b2 = xm_bb_intern(xm_cstr(second_block));
    xm_add_phi(b1, xm.fn_cur_bb, dest_id, v1);
    xm_add_phi(b2, xm.fn_cur_bb, dest_id, v2);
    return xm.failed ? 0 : 1;
}

int64_t x64pe_overflow(freak_word dest, freak_word operation, freak_word left, freak_word right) {
    int r = xm_ready_for_insn();
    if (r <= 0) return r == 0 ? 0 : 1;
    const char *ops = xm_cstr(operation);
    uint8_t sub = 255;
    if (strcmp(ops, "add") == 0) sub = 0;
    else if (strcmp(ops, "sub") == 0) sub = 1;
    else if (strcmp(ops, "mul") == 0) sub = 2;
    else { xm_fail(1, "unknown overflow op '%s'", ops); return 0; }
    x64_op *op = xm_push_op(OP_OVERFLOW);
    op->sub = sub;
    op->dest = xm_define_slot(xm_cstr(dest), VK_PAIR);
    op->a = xm_parse_opnd(xm_cstr(left), 0);
    op->b = xm_parse_opnd(xm_cstr(right), 0);
    return xm.failed ? 0 : 1;
}

int64_t x64pe_extract(freak_word dest, freak_word pair, int64_t index) {
    int r = xm_ready_for_insn();
    if (r <= 0) return r == 0 ? 0 : 1;
    if (index != 0 && index != 1) { xm_fail(1, "invalid extract index %lld", (long long)index); return 0; }
    x64_op *op = xm_push_op(OP_EXTRACT);
    op->sub = (uint8_t)index;
    op->dest = xm_define_slot(xm_cstr(dest), VK_SLOT);
    op->a = xm_parse_opnd(xm_cstr(pair), 0);
    return xm.failed ? 0 : 1;
}

int64_t x64pe_ret(freak_word value) {
    int r = xm_ready_for_insn();
    if (r <= 0) return r == 0 ? 0 : 1;
    x64_op *op = xm_push_op(OP_RET);
    op->a = xm_parse_opnd(xm_cstr(value), 0);
    xm.fn_terminated = 1;
    return xm.failed ? 0 : 1;
}

int64_t x64pe_ret_void(void) {
    int r = xm_ready_for_insn();
    if (r <= 0) return r == 0 ? 0 : 1;
    xm_push_op(OP_RET_VOID);
    xm.fn_terminated = 1;
    return 1;
}

int64_t x64pe_ret_i32(freak_word value) {
    int r = xm_ready_for_insn();
    if (r <= 0) return r == 0 ? 0 : 1;
    const char *v = xm_cstr(value);
    x64_op *op = xm_push_op(OP_RET_I32);
    if (v[0]) op->a = xm_parse_opnd(v, 0);
    xm.fn_terminated = 1;
    return xm.failed ? 0 : 1;
}

int64_t x64pe_unreachable(void) {
    int r = xm_ready_for_insn();
    if (r <= 0) return r == 0 ? 0 : 1;
    xm_push_op(OP_UNREACHABLE);
    xm.fn_terminated = 1;
    return 1;
}

int64_t x64pe_integer_failure(freak_word edges) {
    if (xm.failed || !xm.in_fn) return 0;
    xm.fail_bb_id = xm_bb_intern("integer.fail");
    xm.bbs[xm.fail_bb_id].placed = 1;
    char *copy = strdup(xm_cstr(edges));
    if (!copy) { fprintf(stderr, "freak: out of memory in x64pe\n"); exit(70); }
    char *cur = copy;
    while (*cur) {
        while (*cur == '|') cur++;
        if (!*cur) break;
        char *end = strchr(cur, '|');
        if (end) *end = '\0';
        char *a = strchr(cur, ';');
        char *b = a ? strchr(a + 1, ';') : NULL;
        if (!a || !b) { xm_fail(1, "malformed integer failure edge"); break; }
        *a = '\0'; *b = '\0';
        char rname[128], oname[128];
        snprintf(rname, sizeof(rname), "__freak_int_%s", a + 1);
        snprintf(oname, sizeof(oname), "__freak_int_%s", b + 1);
        if (xm.nfail_edges == xm.cap_fail_edges) {
            size_t nc = xm.cap_fail_edges ? xm.cap_fail_edges * 2 : 16;
            xm.fail_edges = (x64_fail_edge *)realloc(xm.fail_edges, nc * sizeof(*xm.fail_edges));
            if (!xm.fail_edges) { fprintf(stderr, "freak: out of memory in x64pe\n"); exit(70); }
            xm.cap_fail_edges = nc;
        }
        xm.fail_edges[xm.nfail_edges++] = (x64_fail_edge){
            xm_bb_intern(cur),
            xm_sym_intern(rname),
            xm_sym_intern(oname),
            -1
        };
        if (!end) break;
        cur = end + 1;
    }
    free(copy);
    return xm.failed ? 0 : 1;
}

int64_t x64pe_unsupported(const char *reason) {
    xm_fail(1, "%s", reason ? reason : "unsupported IR operation");
    return 0;
}

/* ------------------------------------------------------------------ */
/* PE32+ Assembly & Atomic Publication                                */
/* ------------------------------------------------------------------ */

static int x64_publish_exe_atomic(const char *out_path, const uint8_t *buf, size_t len) {
    /* Extract parent dir and leaf for handle-pinned exclusive temp + atomic rename. */
    const char *sep = strrchr(out_path, '\\');
    const char *fsep = strrchr(out_path, '/');
    if (fsep && (!sep || fsep > sep)) sep = fsep;
    char dir[2048];
    if (!sep) {
        strcpy(dir, ".");
    } else if (sep == out_path) {
        strcpy(dir, "\\");
    } else if (sep - out_path == 2 && out_path[1] == ':') {
        memcpy(dir, out_path, 3); dir[3] = '\0';
    } else {
        size_t dlen = (size_t)(sep - out_path);
        if (dlen >= sizeof(dir)) return 0;
        memcpy(dir, out_path, dlen); dir[dlen] = '\0';
    }

    static uint32_t seq = 0;
    DWORD pid = GetCurrentProcessId();
    char tmp_path[2200];
    HANDLE h = INVALID_HANDLE_VALUE;
    for (int attempt = 0; attempt < 64; attempt++) {
        uint32_t tag = ++seq ^ (GetTickCount() << 8) ^ (uint32_t)attempt;
        int tn = snprintf(tmp_path, sizeof(tmp_path), "%s\\.freak-pe-%lu-%08x.tmp", dir, (unsigned long)pid, tag);
        if (tn < 0 || (size_t)tn >= sizeof(tmp_path)) return 0;
        wchar_t *wtmp = x64_utf8_to_wide(tmp_path);
        if (!wtmp) return 0;
        h = CreateFileW(
            wtmp, GENERIC_WRITE | DELETE, 0, NULL, CREATE_NEW,
            FILE_ATTRIBUTE_NORMAL | FILE_FLAG_OPEN_REPARSE_POINT, NULL);
        free(wtmp);
        if (h != INVALID_HANDLE_VALUE) break;
        if (GetLastError() != ERROR_FILE_EXISTS && GetLastError() != ERROR_ALREADY_EXISTS) return 0;
    }
    if (h == INVALID_HANDLE_VALUE) return 0;

    size_t off = 0;
    int ok = 1;
    while (off < len) {
        DWORD chunk = (len - off > 0x40000000u) ? 0x40000000u : (DWORD)(len - off);
        DWORD wr = 0;
        if (!WriteFile(h, buf + off, chunk, &wr, NULL) || wr != chunk) { ok = 0; break; }
        off += wr;
    }

    if (ok) {
        /* Handle-pinned rename directly from the exclusive temp handle. */
        wchar_t *wdst_raw = x64_utf8_to_wide(out_path);
        if (!wdst_raw) {
            ok = 0;
        } else {
            DWORD full_n = GetFullPathNameW(wdst_raw, 0, NULL, NULL);
            wchar_t *wdst = full_n > 0 ? (wchar_t *)malloc(((size_t)full_n + 1) * sizeof(wchar_t)) : NULL;
            if (!wdst || GetFullPathNameW(wdst_raw, full_n, wdst, NULL) == 0) {
                free(wdst);
                wdst = wdst_raw;
                wdst_raw = NULL;
            }
            size_t wbytes = wcslen(wdst) * sizeof(wchar_t);
            size_t info_sz = sizeof(FILE_RENAME_INFO) + wbytes + sizeof(wchar_t);
            FILE_RENAME_INFO *ri = (FILE_RENAME_INFO *)calloc(1, info_sz);
            if (!ri) {
                ok = 0;
            } else {
                ri->ReplaceIfExists = TRUE;
                ri->RootDirectory = NULL;
                ri->FileNameLength = (DWORD)wbytes;
                memcpy(ri->FileName, wdst, wbytes + sizeof(wchar_t));
                if (!SetFileInformationByHandle(h, FileRenameInfo, ri, (DWORD)info_sz)) {
                    ok = 0;
                }
                free(ri);
            }
            free(wdst);
            free(wdst_raw);
        }
    }

    if (!ok) {
        FILE_DISPOSITION_INFO di;
        di.DeleteFile = TRUE;
        SetFileInformationByHandle(h, FileDispositionInfo, &di, sizeof(di));
    }
    CloseHandle(h);
    return ok;
}

int64_t x64pe_finish(freak_word output) {
    if (!x64pe_is_active()) { xm_fail(1, "base PE not bound"); xm_dispose(); return 0; }
    if (xm.failed || !xm.open) { xm_dispose(); return 0; }

    /* Verify entry function @main exists. */
    int64_t main_sid = -1;
    if (!x64_ht_get(&xm.sym_map, "main", &main_sid) || !xm.syms[main_sid].defined) {
        xm_fail(1, "missing @main definition");
        xm_dispose();
        return 0;
    }

    /* Inspect base PE geometry. */
    const uint8_t *base = x64_base.pe_bytes;
    size_t base_len = x64_base.pe_len;
    uint32_t pe_off = 0, sec_align = 0, file_align = 0;
    uint16_t num_sec = 0, opt_sz = 0;
    memcpy(&pe_off, base + 0x3C, 4);
    memcpy(&num_sec, base + pe_off + 6, 2);
    memcpy(&opt_sz, base + pe_off + 20, 2);
    memcpy(&sec_align, base + pe_off + 24 + 32, 4);
    memcpy(&file_align, base + pe_off + 24 + 36, 4);
    size_t sec_tbl = pe_off + 24 + opt_sz;

    /* Find highest RVA end and highest raw file end across existing base sections. */
    uint32_t max_rva = 0, max_raw = (uint32_t)base_len;
    for (uint16_t i = 0; i < num_sec; i++) {
        uint32_t vsz = 0, vrva = 0, rsz = 0, roff = 0;
        const uint8_t *sh = base + sec_tbl + (size_t)i * 40;
        memcpy(&vsz, sh + 8, 4);
        memcpy(&vrva, sh + 12, 4);
        memcpy(&rsz, sh + 16, 4);
        memcpy(&roff, sh + 20, 4);
        uint32_t vend = vrva + (vsz > rsz ? vsz : rsz);
        uint32_t rend = roff + rsz;
        if (vend > max_rva) max_rva = vend;
        if (rend > max_raw) max_raw = rend;
    }

    /* Ensure non-empty sections (Windows loader dislikes 0-byte VirtualSize). */
    if (xm.ftext.len == 0) x64_emit1(&xm.ftext, 0xC3);
    if (xm.frdata.len == 0) x64_emit1(&xm.frdata, 0x00);
    if (xm.fdata_size == 0) xm.fdata_size = 8;

    if (xm.ftext.len > X64_MAX_SECTION_BYTES || xm.frdata.len > X64_MAX_SECTION_BYTES ||
        xm.fdata_size > X64_MAX_SECTION_BYTES) {
        xm_fail(1, "user section size exceeds PE32+ direct-emit bound");
        xm_dispose();
        return 0;
    }

    uint32_t ftext_vsz  = (uint32_t)xm.ftext.len;
    uint32_t ftext_rsz  = x64_align_up(ftext_vsz, file_align);
    uint32_t ftext_rva  = x64_align_up(max_rva, sec_align);
    uint32_t ftext_raw  = x64_align_up(max_raw, file_align);

    uint32_t frdata_vsz = (uint32_t)xm.frdata.len;
    uint32_t frdata_rsz = x64_align_up(frdata_vsz, file_align);
    uint32_t frdata_rva = x64_align_up(ftext_rva + ftext_vsz, sec_align);
    uint32_t frdata_raw = ftext_raw + ftext_rsz;

    uint32_t fdata_vsz  = xm.fdata_size;
    uint32_t fdata_rsz  = x64_align_up(fdata_vsz, file_align);
    uint32_t fdata_rva  = x64_align_up(frdata_rva + frdata_vsz, sec_align);
    uint32_t fdata_raw  = frdata_raw + frdata_rsz;

    uint32_t new_size_of_image = x64_align_up(fdata_rva + fdata_vsz, sec_align);
    size_t total_file_len = (size_t)fdata_raw + (size_t)fdata_rsz;
    if (ftext_rva < max_rva || frdata_rva <= ftext_rva || fdata_rva <= frdata_rva ||
        new_size_of_image <= fdata_rva || total_file_len < base_len) {
        xm_fail(1, "PE32+ layout address/size overflow");
        xm_dispose();
        return 0;
    }

    /* Resolve every relocation in .ftext against user sections & authenticated base .sym. */
    for (size_t i = 0; i < xm.nrelocs; i++) {
        x64_reloc *r = &xm.relocs[i];
        x64_sym *s = &xm.syms[r->sym_id];
        uint32_t target_rva = 0;
        if (s->defined) {
            if (s->kind == SYM_KIND_FUNC) target_rva = ftext_rva + s->offset;
            else if (s->kind == SYM_KIND_STR) target_rva = frdata_rva + s->offset;
            else if (s->kind == SYM_KIND_GLOB) target_rva = fdata_rva + s->offset;
        } else {
            uint32_t brva = 0;
            if (!x64_base_sym_get(s->name, &brva)) {
                xm_fail(1, "unresolved symbol @%s", s->name);
                xm_dispose();
                return 0;
            }
            target_rva = brva;
        }
        int64_t next_rip = (int64_t)ftext_rva + (int64_t)r->patch_off + 4;
        int64_t disp = (int64_t)target_rva - next_rip;
        if (disp < -2147483648LL || disp > 2147483647LL) {
            xm_fail(1, "rel32 overflow for @%s", s->name);
            xm_dispose();
            return 0;
        }
        x64_patch_i32(&xm.ftext, r->patch_off, (int32_t)disp);
    }

    /* Assemble the complete standalone PE32+ image in memory. */
    uint8_t *out_pe = (uint8_t *)malloc(total_file_len);
    if (!out_pe) { xm_fail(0, "out of memory assembling PE"); xm_dispose(); return 0; }
    memcpy(out_pe, base, base_len);
    if (total_file_len > base_len) {
        memset(out_pe + base_len, 0, total_file_len - base_len);
    }

    /* Patch 5-byte `jmp rel32` into the verified 8-byte NOP trampoline in .text. */
    uint32_t main_rva = ftext_rva + xm.syms[main_sid].offset;
    int64_t jmp_disp = (int64_t)main_rva - ((int64_t)x64_base.entry_slot_rva + 5);
    if (jmp_disp < -2147483648LL || jmp_disp > 2147483647LL) {
        free(out_pe);
        xm_fail(1, "entry trampoline rel32 overflow");
        xm_dispose();
        return 0;
    }
    out_pe[x64_base.entry_slot_file_off] = 0xE9;
    int32_t jmp_disp32 = (int32_t)jmp_disp;
    memcpy(out_pe + x64_base.entry_slot_file_off + 1, &jmp_disp32, 4);

    /* Copy .ftext (RX), .frdata (R), and .fdata (RW, zero-initialized by calloc). */
    memcpy(out_pe + ftext_raw, xm.ftext.data, xm.ftext.len);
    memcpy(out_pe + frdata_raw, xm.frdata.data, xm.frdata.len);

    /* Append the 3 new IMAGE_SECTION_HEADER entries (zero RWX). */
    struct {
        const char *name;
        uint32_t vsz, rva, rsz, raw, chars;
    } new_secs[3] = {
        { ".ftext",  ftext_vsz,  ftext_rva,  ftext_rsz,  ftext_raw,  0x60000020u }, /* CODE | EXEC | READ */
        { ".frdata", frdata_vsz, frdata_rva, frdata_rsz, frdata_raw, 0x40000040u }, /* IDATA | READ */
        { ".fdata",  fdata_vsz,  fdata_rva,  fdata_rsz,  fdata_raw,  0xC0000040u }, /* IDATA | READ | WRITE */
    };
    for (int i = 0; i < 3; i++) {
        uint8_t *sh = out_pe + sec_tbl + (size_t)(num_sec + i) * 40;
        memset(sh, 0, 40);
        memcpy(sh, new_secs[i].name, strlen(new_secs[i].name));
        memcpy(sh + 8,  &new_secs[i].vsz, 4);
        memcpy(sh + 12, &new_secs[i].rva, 4);
        memcpy(sh + 16, &new_secs[i].rsz, 4);
        memcpy(sh + 20, &new_secs[i].raw, 4);
        memcpy(sh + 36, &new_secs[i].chars, 4);
    }

    /* Update PE headers: NumberOfSections, SizeOfCode, SizeOfImage, CheckSum=0. */
    uint16_t new_num_sec = (uint16_t)(num_sec + 3);
    memcpy(out_pe + pe_off + 6, &new_num_sec, 2);
    uint32_t old_code_sz = 0;
    memcpy(&old_code_sz, out_pe + pe_off + 24 + 4, 4);
    uint32_t new_code_sz = old_code_sz + ftext_rsz;
    memcpy(out_pe + pe_off + 24 + 4, &new_code_sz, 4);
    memcpy(out_pe + pe_off + 24 + 56, &new_size_of_image, 4);
    uint32_t zero_csum = 0;
    memcpy(out_pe + pe_off + 24 + 64, &zero_csum, 4);

    const char *out_path = xm_cstr(output);
    int published = x64_publish_exe_atomic(out_path, out_pe, total_file_len);
    free(out_pe);
    xm_dispose();
    if (!published) {
        xm_fail(0, "could not atomically publish PE '%s'", out_path);
        return 0;
    }
    return 1;
}

#endif /* _WIN32 && __x86_64__ */
