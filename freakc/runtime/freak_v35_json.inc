#ifndef FREAK_V35_JSON_INCLUDED
#define FREAK_V35_JSON_INCLUDED 1
#if defined(__SSE2__) && (defined(__GNUC__) || defined(__clang__))
#include <emmintrin.h>
#define FREAK_JSON_SSE2 1
#endif
/* Strict, document-owned RFC 8259 JSON. Included after the ByteBuffer runtime.
   Profile: duplicate keys rejected; no BOM; byte offsets; exact numeric text.
   A document is a sequential owner (not a concurrent mutable object). */
#define FREAK_JSON_DOC_DOMAIN UINT64_C(0x6000000000000000)
#define FREAK_JSON_VIEW_DOMAIN UINT64_C(0x4000000000000000)
#define FREAK_JSON_DOMAIN_MASK UINT64_C(0xe000000000000000)
#define FREAK_JSON_GENERATION_MAX UINT32_C(0x1fffffff)
#define FREAK_JSON_INPUT_LIMIT (1024u * 1024u)
#define FREAK_JSON_DEPTH_LIMIT 128u
#define FREAK_JSON_NODE_LIMIT 65536u
#define FREAK_JSON_STRING_LIMIT (256u * 1024u)
#define FREAK_JSON_NUMBER_LIMIT 1024u
#define FREAK_JSON_OUTPUT_LIMIT (8u * 1024u * 1024u)

/* 16 bytes: key hashes are computed only for objects large enough to index. */
typedef struct {
    uint32_t child, key_length;
    unsigned char *key;
} freak_json_edge;
typedef struct {
    uint8_t kind, boolean;
    /* Small constructed child lists share the document arena. */
    bool arena_edges;
    uint32_t parent;
    /* Scalar and container payloads are mutually exclusive. Their tag is
       fixed at allocation; null/boolean use neither payload. Boundaries
       consult kind before interpreting the active union member. */
    union {
        struct { unsigned char *text; uint32_t text_length; };
        struct {
            /* capacity 0 with count > 0: parsed container. An array with NULL
               edges has implicit contiguous child indices; otherwise edges
               live in document chunks. Mutation materializes owned edges. */
            freak_json_edge *edges;
            uint32_t count, capacity;
            uint32_t *key_table;
            uint32_t key_capacity;
        };
    };
} freak_json_node;
/* String and number text lives in per-document chunks, freed with the document. */
typedef struct freak_json_chunk { struct freak_json_chunk *next; size_t used, capacity; } freak_json_chunk;
typedef struct {
    uint32_t generation, root;
    bool in_use;
    freak_json_node *nodes;
    size_t count, capacity, text_bytes, error_position;
    /* some node owns an edge array or a key table that dispose must free */
    bool node_heap;
    char error[160];
    freak_json_chunk *chunks;
} freak_json_document;
/* One node table and one chunk are kept from the last released document, so a
   server parsing request after request does not go back to the allocator. */
#define FREAK_JSON_SPARE_NODES 8192
#define FREAK_JSON_CHUNK_MAX ((size_t)65536)
static freak_json_node *freak_json_spare_nodes;
static size_t freak_json_spare_capacity;
static freak_json_chunk *freak_json_spare_chunk;
static freak_json_edge *freak_json_stack;
static size_t freak_json_stack_used, freak_json_stack_capacity;
static freak_json_document *freak_json_documents;
static size_t freak_json_document_slot_count, freak_json_document_capacity;
/* No vacant slot exists below the hint. A released slot lowers it; a new
   document advances it. This keeps lowest-vacant-slot semantics and the
   existing global generation sequence without rescanning the live prefix. */
static size_t freak_json_document_free_hint;
static uint32_t freak_json_generation;
static size_t freak_json_live_documents, freak_json_live_nodes;
static bool freak_json_cleanup_registered;

static _Noreturn void freak_json_fail(const char *message) {
    fprintf(stderr, "FREAK: JSON document: %s\n", message);
    exit(1);
}
static void *freak_json_allocate(size_t count, size_t width) {
    if (width && count > SIZE_MAX / width) freak_json_fail("allocation overflow");
    void *p = calloc(count ? count : 1, width ? width : 1);
    if (!p) freak_json_fail("out of memory");
    return p;
}
static void freak_json_error(freak_json_document *d, size_t pos, const char *error) {
    if (!d->error[0]) {
        snprintf(d->error, sizeof(d->error), "%s", error);
        d->error_position = pos;
    }
}
static freak_json_document *freak_json_require(int64_t ticket) {
    uint64_t bits = (uint64_t)ticket;
    uint32_t slot = (uint32_t)bits;
    uint32_t generation = (uint32_t)(bits >> 32) & FREAK_JSON_GENERATION_MAX;
    if ((bits & FREAK_JSON_DOMAIN_MASK) != FREAK_JSON_DOC_DOMAIN || !slot ||
            slot > freak_json_document_slot_count) freak_json_fail("invalid or stale document ticket");
    freak_json_document *d = &freak_json_documents[slot - 1];
    if (!d->in_use || d->generation != generation) freak_json_fail("invalid or stale document ticket");
    return d;
}
static uint32_t freak_json_index(freak_json_document *d, int64_t view) {
    uint64_t bits = (uint64_t)view;
    uint32_t index = (uint32_t)bits;
    if ((bits & FREAK_JSON_DOMAIN_MASK) != FREAK_JSON_VIEW_DOMAIN || !index ||
            index > d->count || ((bits >> 32) & FREAK_JSON_GENERATION_MAX) != d->generation)
        freak_json_fail("invalid, foreign, or stale node view");
    return index;
}
static int64_t freak_json_view(freak_json_document *d, uint32_t index) {
    if (!index) return 0;
    return (int64_t)(FREAK_JSON_VIEW_DOMAIN | ((uint64_t)d->generation << 32) | index);
}
static freak_json_node *freak_json_typed(freak_json_document *d, int64_t view, int kind) {
    freak_json_node *n = &d->nodes[freak_json_index(d, view) - 1];
    if (n->kind != kind) freak_json_fail("node has the wrong type");
    return n;
}
static void freak_json_dispose(freak_json_document *d) {
    for (size_t i = 0; d->node_heap && i < d->count; i++) {
        freak_json_node *n = &d->nodes[i];
        if (n->kind != 5 && n->kind != 6) continue;
        if (n->capacity && !n->arena_edges) free(n->edges);
        free(n->key_table);
    }
    if (d->capacity <= FREAK_JSON_SPARE_NODES && d->capacity > freak_json_spare_capacity) {
        free(freak_json_spare_nodes); freak_json_spare_nodes = d->nodes; freak_json_spare_capacity = d->capacity;
    } else free(d->nodes);
    for (freak_json_chunk *c = d->chunks, *next; c; c = next) {
        next = c->next;
        if (c->capacity <= FREAK_JSON_CHUNK_MAX &&
                (!freak_json_spare_chunk || c->capacity > freak_json_spare_chunk->capacity)) {
            free(freak_json_spare_chunk); freak_json_spare_chunk = c;
        } else free(c);
    }
    freak_json_live_nodes -= d->count;
    freak_json_live_documents--;
    uint32_t generation = d->generation;
    size_t slot = (size_t)(d - freak_json_documents);
    memset(d, 0, sizeof(*d)); d->generation = generation;
    if (slot < freak_json_document_free_hint) freak_json_document_free_hint = slot;
}
static void freak_json_cleanup(void) {
#if defined(FREAK_RUNTIME_OWNERSHIP_AUDIT) || defined(FREAK_C_RUNTIME_OWNERSHIP_AUDIT)
    if (freak_json_live_documents) {
        fprintf(stderr, "FREAK: ownership audit found %llu live JSON document(s)\n",
                (unsigned long long)freak_json_live_documents);
        _Exit(1);
    }
#endif
    for (size_t i = 0; i < freak_json_document_slot_count; i++)
        if (freak_json_documents[i].in_use) freak_json_dispose(&freak_json_documents[i]);
    free(freak_json_documents);
    free(freak_json_spare_nodes); free(freak_json_spare_chunk);
    free(freak_json_stack); freak_json_stack = NULL; freak_json_stack_capacity = freak_json_stack_used = 0;
    freak_json_spare_nodes = NULL; freak_json_spare_chunk = NULL; freak_json_spare_capacity = 0;
}
int64_t freak_json_document_new(void) {
    if (freak_json_generation == FREAK_JSON_GENERATION_MAX) freak_json_fail("document generations exhausted");
    if (!freak_json_cleanup_registered) {
        if (atexit(freak_json_cleanup)) freak_json_fail("cannot register cleanup");
        freak_json_cleanup_registered = true;
    }
    size_t slot = freak_json_document_free_hint;
    while (slot < freak_json_document_slot_count && freak_json_documents[slot].in_use) slot++;
    if (slot == freak_json_document_slot_count) {
        if (slot >= UINT32_MAX - 1) freak_json_fail("document table exhausted");
        if (slot == freak_json_document_capacity) {
            size_t cap = freak_json_document_capacity ? freak_json_document_capacity * 2 : 16;
            if (cap > SIZE_MAX / sizeof(*freak_json_documents)) freak_json_fail("document table overflow");
            freak_json_document *grown = realloc(freak_json_documents, cap * sizeof(*grown));
            if (!grown) freak_json_fail("out of memory growing document table");
            memset(grown + freak_json_document_capacity, 0,
                    (cap - freak_json_document_capacity) * sizeof(*grown));
            freak_json_documents = grown; freak_json_document_capacity = cap;
        }
        freak_json_document_slot_count++;
    }
    freak_json_document_free_hint = slot + 1;
    freak_json_document *d = &freak_json_documents[slot];
    memset(d, 0, sizeof(*d)); d->in_use = true; d->generation = ++freak_json_generation;
    freak_json_live_documents++;
    return (int64_t)(FREAK_JSON_DOC_DOMAIN | ((uint64_t)d->generation << 32) | (slot + 1));
}
void freak_json_document_release(int64_t doc) { freak_json_dispose(freak_json_require(doc)); }
int64_t freak_json_document_ok(int64_t doc) { return !freak_json_require(doc)->error[0]; }
int64_t freak_json_document_error_position(int64_t doc) { return (int64_t)freak_json_require(doc)->error_position; }
freak_word freak_json_document_error(int64_t doc) { return freak_word_copy_cstr(freak_json_require(doc)->error); }
int64_t freak_json_document_root(int64_t doc) {
    freak_json_document *d = freak_json_require(doc); return freak_json_view(d, d->root);
}
static uint32_t freak_json_add_node(freak_json_document *d, int kind, size_t pos) {
    if (d->error[0]) return 0;
    if (d->count == FREAK_JSON_NODE_LIMIT) { freak_json_error(d, pos, "node limit exceeded"); return 0; }
    if (!d->capacity && freak_json_spare_nodes) {
        d->nodes = freak_json_spare_nodes; d->capacity = freak_json_spare_capacity;
        freak_json_spare_nodes = NULL; freak_json_spare_capacity = 0;
    }
    if (d->count == d->capacity) {
        /* Start small: built documents are often a handful of nodes, and a
           first table over the allocator's small-chunk cache sends every
           document through the slow allocation path. */
        size_t cap = d->capacity ? d->capacity * 2 : 4;
        freak_json_node *grown = realloc(d->nodes, cap * sizeof(*grown));
        if (!grown) freak_json_fail("out of memory growing nodes");
        d->nodes = grown; d->capacity = cap;
    }
    uint32_t index = (uint32_t)++d->count;
    memset(&d->nodes[index - 1], 0, sizeof(d->nodes[0]));
    d->nodes[index - 1].kind = kind; freak_json_live_nodes++; return index;
}
static bool freak_json_text_budget(freak_json_document *d, size_t length, size_t limit, size_t pos) {
    if (length > limit) { freak_json_error(d, pos, "string or number size limit exceeded"); return false; }
    if (length > FREAK_JSON_INPUT_LIMIT - d->text_bytes) {
        freak_json_error(d, pos, "document text budget exceeded"); return false;
    }
    d->text_bytes += length; return true;
}
static unsigned char *freak_json_reserve(freak_json_document *d, size_t size) {
    freak_json_chunk *c = d->chunks;
    if (!c || c->capacity - c->used < size) {
        freak_json_chunk *spare = freak_json_spare_chunk;
        if (spare && spare->capacity >= size) { c = spare; freak_json_spare_chunk = NULL; }
        else {
            size_t cap = c ? c->capacity * 2 : 256;
            if (cap > FREAK_JSON_CHUNK_MAX) cap = FREAK_JSON_CHUNK_MAX;
            if (cap < size) cap = size;
            c = malloc(sizeof(*c) + cap);
            if (!c) freak_json_fail("out of memory");
            c->capacity = cap;
        }
        c->used = 0; c->next = d->chunks; d->chunks = c;
    }
    return (unsigned char *)(c + 1) + c->used;
}
static unsigned char *freak_json_keep(freak_json_document *d, const unsigned char *data, size_t length) {
    unsigned char *copy = freak_json_reserve(d, length + 1);
    if (length) memcpy(copy, data, length); copy[length] = 0; d->chunks->used += length + 1; return copy;
}
static unsigned char *freak_json_copy(const unsigned char *data, size_t length) {
    /* Every payload byte is overwritten by the copy. Only its terminator
       needs initialization; preserve the independent owned buffer. */
    unsigned char *copy = malloc(length + 1);
    if (!copy) freak_json_fail("out of memory");
    if (length) memcpy(copy, data, length); copy[length] = 0; return copy;
}
static uint64_t freak_json_hash(const unsigned char *data, size_t length) {
    uint64_t h = UINT64_C(14695981039346656037);
    for (size_t i = 0; i < length; i++) h = (h ^ data[i]) * UINT64_C(1099511628211);
    return h;
}
static size_t freak_json_key_find(const freak_json_edge *edges, size_t count, const uint32_t *table,
        size_t table_capacity, const unsigned char *key, size_t length, uint64_t hash) {
    if (!table_capacity) {
        for (size_t i = 0; i < count; i++) {
            const freak_json_edge *e = &edges[i];
            if (e->key_length == length && (!length || !memcmp(e->key, key, length))) return i;
        }
        return SIZE_MAX;
    }
    size_t slot = (size_t)hash & (table_capacity - 1);
    while (table[slot]) {
        size_t index = table[slot] - 1;
        const freak_json_edge *e = &edges[index];
        if (e->key_length == length && (!length || !memcmp(e->key, key, length))) return index;
        slot = (slot + 1) & (table_capacity - 1);
    }
    return SIZE_MAX;
}
static void freak_json_key_put(freak_json_node *n, uint64_t hash, size_t index) {
    size_t slot = (size_t)hash & (n->key_capacity - 1);
    while (n->key_table[slot]) slot = (slot + 1) & (n->key_capacity - 1);
    n->key_table[slot] = (uint32_t)index + 1;
}
static void freak_json_key_grow(freak_json_node *n, const freak_json_edge *edges, size_t count) {
    size_t cap = n->key_capacity ? n->key_capacity * 2 : 32;
    free(n->key_table);
    n->key_table = freak_json_allocate(cap, sizeof(*n->key_table)); n->key_capacity = cap;
    for (size_t i = 0; i < count; i++) freak_json_key_put(n, freak_json_hash(edges[i].key, edges[i].key_length), i);
}
static bool freak_json_attach(freak_json_document *d, uint32_t parent, uint32_t child,
        unsigned char *key, size_t length, size_t pos) {
    freak_json_node *n = &d->nodes[parent - 1];
    /* One computed hash serves duplicate detection and insertion, even if
       the table resizes between them. Small objects still never hash. */
    bool hashed = n->kind == 6 && n->key_capacity;
    uint64_t hash = hashed ? freak_json_hash(key, length) : 0;
    if (n->kind == 6 && freak_json_key_find(n->edges, n->count, n->key_table, n->key_capacity, key, length, hash) != SIZE_MAX) {
        freak_json_error(d, pos, "duplicate object key"); return false;
    }
    /* The existing dense representation also works for constructed
       arrays when the next child is exactly the next implicit index.
       Any noncontiguous attachment uses the normal materialization
       path. Ownership and all attachment checks have already passed. */
    if (n->kind == 5 && !n->edges && !n->capacity &&
            child == parent + 1 + n->count) {
        n->count++;
        d->nodes[child - 1].parent = parent;
        return true;
    }
    if (n->count >= n->capacity) {
        size_t cap = n->count ? n->count * 2 : 4;
        freak_json_edge *grown;
        if (!n->count && !n->capacity) {
            /* The initial four edges have the same lifetime as the
               document. Consume aligned arena bytes instead of a separate
               malloc/free pair for every small constructed container. */
            size_t alignment = _Alignof(freak_json_edge);
            freak_json_reserve(d, cap * sizeof(*grown) + alignment - 1);
            d->chunks->used = (d->chunks->used + alignment - 1) & ~(alignment - 1);
            grown = (freak_json_edge *)((unsigned char *)(d->chunks + 1) + d->chunks->used);
            d->chunks->used += cap * sizeof(*grown);
            n->arena_edges = true;
        } else {
            grown = realloc(n->capacity && !n->arena_edges ? n->edges : NULL, cap * sizeof(*grown));
            if (!grown) freak_json_fail("out of memory growing child list");
            if ((!n->capacity || n->arena_edges) && n->count) {
                if (n->edges) memcpy(grown, n->edges, n->count * sizeof(*grown));
                else {
                    /* The implicit representation is used only by arrays. */
                    for (uint32_t i = 0; i < n->count; i++)
                        grown[i] = (freak_json_edge){parent + 1 + i, 0, NULL};
                }
            }
            n->arena_edges = false; d->node_heap = true;
        }
        n->edges = grown; n->capacity = cap;
    }
    if (n->kind == 6 && n->count >= 8 && (n->count + 1) * 2 >= n->key_capacity) { freak_json_key_grow(n, n->edges, n->count); d->node_heap = true; }
    size_t index = n->count++;
    n->edges[index] = (freak_json_edge){child, (uint32_t)length, key};
    if (n->kind == 6 && n->key_capacity) freak_json_key_put(n, hashed ? hash : freak_json_hash(key, length), index);
    d->nodes[child - 1].parent = parent; return true;
}
/* Children of the containers still being parsed, innermost last. Kept between
   parses; a closed container copies its range into the document. */
static bool freak_json_push(freak_json_document *d, uint32_t parent, size_t base, uint32_t child,
        unsigned char *key, size_t length, size_t pos) {
    freak_json_node *n = &d->nodes[parent - 1];
    size_t count = freak_json_stack_used - base;
    if (freak_json_stack_used == freak_json_stack_capacity) {
        size_t cap = freak_json_stack_capacity ? freak_json_stack_capacity * 2 : 256;
        freak_json_edge *grown = realloc(freak_json_stack, cap * sizeof(*grown));
        if (!grown) freak_json_fail("out of memory growing child list");
        freak_json_stack = grown; freak_json_stack_capacity = cap;
    }
    bool hashed = n->kind == 6 && n->key_capacity;
    uint64_t hash = hashed ? freak_json_hash(key, length) : 0;
    if (n->kind == 6 && freak_json_key_find(freak_json_stack + base, count, n->key_table, n->key_capacity, key, length, hash) != SIZE_MAX) {
        freak_json_error(d, pos, "duplicate object key"); return false;
    }
    if (n->kind == 6 && count >= 8 && (count + 1) * 2 >= n->key_capacity) { freak_json_key_grow(n, freak_json_stack + base, count); d->node_heap = true; }
    freak_json_edge *e = &freak_json_stack[freak_json_stack_used++];
    *e = (freak_json_edge){child, (uint32_t)length, key};
    if (n->kind == 6 && n->key_capacity) freak_json_key_put(n, hashed ? hash : freak_json_hash(key, length), count);
    d->nodes[child - 1].parent = parent; return true;
}
static void freak_json_close(freak_json_document *d, uint32_t index, size_t base) {
    size_t count = freak_json_stack_used - base;
    if (count) {
        freak_json_reserve(d, count * sizeof(freak_json_edge) + 8);
        d->chunks->used = (d->chunks->used + 7) & ~(size_t)7;
        freak_json_edge *edges = (freak_json_edge *)((unsigned char *)(d->chunks + 1) + d->chunks->used);
        memcpy(edges, freak_json_stack + base, count * sizeof(*edges));
        d->chunks->used += count * sizeof(*edges);
        d->nodes[index - 1].edges = edges; d->nodes[index - 1].count = count;
    }
    freak_json_stack_used = base;
}
/* Parser state is stack-local, never shared between documents. */
typedef struct { freak_json_document *doc; unsigned char *data; size_t length, pos; } freak_json_parser;
static void freak_json_space(freak_json_parser *p) {
    while (p->pos < p->length && (p->data[p->pos] == ' ' || p->data[p->pos] == '\t' ||
            p->data[p->pos] == '\n' || p->data[p->pos] == '\r')) p->pos++;
}
static int freak_json_hex(unsigned char ch) {
    if (ch >= '0' && ch <= '9') return ch - '0';
    if (ch >= 'a' && ch <= 'f') return ch - 'a' + 10;
    if (ch >= 'A' && ch <= 'F') return ch - 'A' + 10;
    return -1;
}
static bool freak_json_hex4(freak_json_parser *p, uint32_t *code) {
    if (p->length - p->pos < 4) { freak_json_error(p->doc, p->pos, "incomplete Unicode escape"); return false; }
    *code = 0;
    for (size_t i = 0; i < 4; i++) {
        int digit = freak_json_hex(p->data[p->pos]);
        if (digit < 0) { freak_json_error(p->doc, p->pos, "invalid Unicode escape"); return false; }
        *code = (*code << 4) | (unsigned)digit; p->pos++;
    }
    return true;
}
/* First '"', '\\' or control byte at or after s. The buffer ends in at least
   16 zero bytes, so the scan stops there without a bounds check. */
static inline const unsigned char *freak_json_scan(const unsigned char *s, unsigned *high) {
#ifdef FREAK_JSON_SSE2
    const __m128i quote = _mm_set1_epi8('"'), slash = _mm_set1_epi8('\\'), control = _mm_set1_epi8(0x1f);
    for (;;) {
        __m128i v = _mm_loadu_si128((const __m128i *)s);
        __m128i stop = _mm_or_si128(_mm_or_si128(_mm_cmpeq_epi8(v, quote), _mm_cmpeq_epi8(v, slash)),
                                    _mm_cmpeq_epi8(_mm_min_epu8(v, control), v));
        unsigned mask = (unsigned)_mm_movemask_epi8(stop), top = (unsigned)_mm_movemask_epi8(v);
        if (mask) {
            unsigned at = (unsigned)__builtin_ctz(mask);
            *high |= top & ((1u << at) - 1u);
            return s + at;
        }
        *high |= top; s += 16;
    }
#else
    while (*s != '"' && *s != '\\' && *s >= 0x20) { *high |= *s & 0x80u; s++; }
    return s;
#endif
}
static unsigned char *freak_json_parse_string(freak_json_parser *p, size_t *length) {
    /* Common case: no escapes, so the text is a slice of the document's copy.
       Anything else, errors included, takes the strict loop below. */
    {
        unsigned high = 0;
        const unsigned char *text = p->data + p->pos + 1, *end = freak_json_scan(text, &high);
        size_t used = (size_t)(end - text);
        if ((size_t)(end - p->data) < p->length && *end == '"' && used <= FREAK_JSON_STRING_LIMIT) {
            size_t start = p->pos;
            p->pos = (size_t)(end - p->data) + 1;
            if (high && !freak_system_utf8_valid((const char *)text, used)) {
                freak_json_error(p->doc, start, "string is not valid UTF-8"); return NULL;
            }
            if (!freak_json_text_budget(p->doc, used, FREAK_JSON_STRING_LIMIT, start)) return NULL;
            *length = used; return (unsigned char *)text;
        }
    }
    size_t start = p->pos++;
    /* The parser owns a private, padded copy. Decoding cannot expand the
       encoded token, so the write cursor never passes the read cursor.
       Keep the same strict byte offsets; no NUL terminator is required
       for internal text slices. Never modify caller-owned storage. */
    unsigned char *text = p->data + p->pos;
    size_t cap = FREAK_JSON_STRING_LIMIT, used = 0;
    unsigned decoded_high = 0;
    while (p->pos < p->length) {
        /* Copy ordinary bytes in runs, leaving quotes, backslashes and
           control bytes to the strict decoder below. The source copy has
           the same 16-byte padding used by freak_json_scan above. */
        unsigned high = 0;
        const unsigned char *from = p->data + p->pos;
        const unsigned char *stop = freak_json_scan(from, &high);
        size_t span = (size_t)(stop - from);
        if (span > cap - used) {
            freak_json_error(p->doc, p->pos + cap - used, "string size limit exceeded"); break;
        }
        if (span) {
            if (text + used != from) memmove(text + used, from, span);
            decoded_high |= high;
            used += span; p->pos += span;
            if (p->pos == p->length) break;
        }
        size_t char_pos = p->pos;
        unsigned char ch = p->data[p->pos++];
        if (ch == '"') {
            if (decoded_high && !freak_system_utf8_valid((const char *)text, used)) {
                freak_json_error(p->doc, start, "string is not valid UTF-8"); break;
            }
            if (!freak_json_text_budget(p->doc, used, FREAK_JSON_STRING_LIMIT, start)) break;
            *length = used; return text;
        }
        if (ch < 0x20) { freak_json_error(p->doc, char_pos, "unescaped control byte in string"); break; }
        unsigned char encoded[4]; size_t n = 1; encoded[0] = ch;
        if (ch == '\\') {
            if (p->pos == p->length) { freak_json_error(p->doc, p->pos, "incomplete escape"); break; }
            ch = p->data[p->pos++];
            switch (ch) {
                case '"': case '\\': case '/': encoded[0] = ch; break;
                case 'b': encoded[0] = '\b'; break;
                case 'f': encoded[0] = '\f'; break;
                case 'n': encoded[0] = '\n'; break;
                case 'r': encoded[0] = '\r'; break;
                case 't': encoded[0] = '\t'; break;
                case 'u': {
                    uint32_t code;
                    if (!freak_json_hex4(p, &code)) goto failed;
                    if (code >= 0xd800 && code <= 0xdbff) {
                        if (p->length - p->pos < 2 || p->data[p->pos] != '\\' || p->data[p->pos + 1] != 'u') {
                            freak_json_error(p->doc, p->pos, "high surrogate needs a paired low surrogate"); goto failed;
                        }
                        p->pos += 2; uint32_t low;
                        if (!freak_json_hex4(p, &low)) goto failed;
                        if (low < 0xdc00 || low > 0xdfff) {
                            freak_json_error(p->doc, p->pos - 4, "invalid paired low surrogate"); goto failed;
                        }
                        code = 0x10000 + ((code - 0xd800) << 10) + low - 0xdc00;
                    } else if (code >= 0xdc00 && code <= 0xdfff) {
                        freak_json_error(p->doc, p->pos - 4, "unpaired low surrogate"); goto failed;
                    }
                    if (code < 0x80) encoded[0] = (unsigned char)code;
                    else if (code < 0x800) { n = 2; encoded[0] = 0xc0 | (code >> 6); encoded[1] = 0x80 | (code & 63); }
                    else if (code < 0x10000) { n = 3; encoded[0] = 0xe0 | (code >> 12); encoded[1] = 0x80 | ((code >> 6) & 63); encoded[2] = 0x80 | (code & 63); }
                    else { n = 4; encoded[0] = 0xf0 | (code >> 18); encoded[1] = 0x80 | ((code >> 12) & 63); encoded[2] = 0x80 | ((code >> 6) & 63); encoded[3] = 0x80 | (code & 63); }
                    break;
                }
                default: freak_json_error(p->doc, p->pos - 1, "invalid string escape"); goto failed;
            }
        }
        if (n > cap - used) { freak_json_error(p->doc, char_pos, "string size limit exceeded"); break; }
        decoded_high |= n > 1 || (encoded[0] & 0x80u);
        memcpy(text + used, encoded, n); used += n;
    }
    if (!p->doc->error[0]) freak_json_error(p->doc, p->pos, "unterminated string");
failed:
    return NULL;
}
static bool freak_json_digit(unsigned char ch) { return ch >= '0' && ch <= '9'; }
/* Only the parser's owned input has the zero-padded tail. Constructors pass
   false and retain their exact bounded scan. One grammar, two safe bounds. */
static inline size_t freak_json_number_end(const unsigned char *data, size_t length, size_t start, bool padded) {
    size_t i = start;
    if (i < length && data[i] == '-') i++;
    if (i == length) return start;
    if (data[i] == '0') i++;
    else if (data[i] >= '1' && data[i] <= '9') { do i++; while ((padded || i < length) && freak_json_digit(data[i])); }
    else return start;
    if (i < length && data[i] == '.') {
        i++; size_t digits = i;
        while ((padded || i < length) && freak_json_digit(data[i])) i++;
        if (i == digits) return start;
    }
    if (i < length && (data[i] == 'e' || data[i] == 'E')) {
        i++; if (i < length && (data[i] == '+' || data[i] == '-')) i++;
        size_t digits = i; while ((padded || i < length) && freak_json_digit(data[i])) i++;
        if (i == digits) return start;
    }
    return i;
}
static inline uint32_t freak_json_parse_number(freak_json_parser *p, size_t start) {
    size_t end = freak_json_number_end(p->data, p->length, start, true);
    if (end == start) { freak_json_error(p->doc, start, "invalid JSON number grammar"); return 0; }
    if (!freak_json_text_budget(p->doc, end - start, FREAK_JSON_NUMBER_LIMIT, start)) return 0;
    uint32_t index = freak_json_add_node(p->doc, 3, start); if (!index) return 0;
    p->doc->nodes[index - 1].text = (unsigned char *)p->data + start;
    p->doc->nodes[index - 1].text_length = end - start; p->pos = end; return index;
}
static uint32_t freak_json_parse_value(freak_json_parser *p, unsigned depth) {
    if (depth > FREAK_JSON_DEPTH_LIMIT) { freak_json_error(p->doc, p->pos, "nesting depth limit exceeded"); return 0; }
    freak_json_space(p); size_t start = p->pos;
    if (start == p->length) { freak_json_error(p->doc, start, "expected JSON value"); return 0; }
    unsigned char ch = p->data[p->pos];
    if (ch == '"') {
        size_t length; unsigned char *text = freak_json_parse_string(p, &length);
        if (!text) return 0;
        uint32_t index = freak_json_add_node(p->doc, 4, start);
        if (!index) return 0;
        p->doc->nodes[index - 1].text = text; p->doc->nodes[index - 1].text_length = length; return index;
    }
    if (ch == '[' || ch == '{') {
        int kind = ch == '[' ? 5 : 6; unsigned char close = ch == '[' ? ']' : '}';
        uint32_t index = freak_json_add_node(p->doc, kind, start); if (!index) return 0;
        size_t base = freak_json_stack_used;
        /* Flat parsed arrays need no edge array. Keep indices implicit until
           a nested child creates a gap, then materialize the prefix. */
        bool dense = kind == 5;
        uint32_t dense_count = 0;
        p->pos++; freak_json_space(p);
        if (p->pos < p->length && p->data[p->pos] == close) { p->pos++; return index; }
        for (;;) {
            unsigned char *key = NULL; size_t key_length = 0, key_pos = p->pos;
            if (kind == 6) {
                if (p->pos == p->length || p->data[p->pos] != '"') {
                    freak_json_error(p->doc, p->pos, "expected quoted object key"); return 0;
                }
                key = freak_json_parse_string(p, &key_length); if (!key) return 0;
                freak_json_space(p);
                if (p->pos == p->length || p->data[p->pos] != ':') {
                    freak_json_error(p->doc, p->pos, "expected colon after object key"); return 0;
                }
                p->pos++;
            }
            /* The array loop has already consumed whitespace and checked the
               closing delimiter. Dispatch numbers directly to the same
               checked implementation, with the original depth gate. */
            uint32_t child;
            if (kind == 5 && depth < FREAK_JSON_DEPTH_LIMIT && p->pos < p->length &&
                (p->data[p->pos] == '-' || freak_json_digit(p->data[p->pos])))
                child = freak_json_parse_number(p, p->pos);
            else child = freak_json_parse_value(p, depth + 1);
            if (!child) return 0;
            if (dense && child == index + 1 + dense_count) {
                p->doc->nodes[child - 1].parent = index;
                dense_count++;
            } else {
                if (dense) {
                    for (uint32_t i = 0; i < dense_count; i++)
                        if (!freak_json_push(p->doc, index, base, index + 1 + i, NULL, 0, key_pos)) return 0;
                    dense = false;
                }
                if (!freak_json_push(p->doc, index, base, child, key, key_length, key_pos)) return 0;
            }
            freak_json_space(p);
            if (p->pos == p->length) { freak_json_error(p->doc, p->pos, "unterminated container"); return 0; }
            if (p->data[p->pos] == close) {
                p->pos++;
                if (dense) p->doc->nodes[index - 1].count = dense_count;
                else freak_json_close(p->doc, index, base);
                return index;
            }
            if (p->data[p->pos] != ',') { freak_json_error(p->doc, p->pos, "expected comma or container end"); return 0; }
            p->pos++; freak_json_space(p);
        }
    }
    if (ch == 'n' || ch == 't' || ch == 'f') {
        /* The padded buffer makes a fixed-width compare safe at the end. */
        size_t length = ch == 'f' ? 5 : 4;
        bool match = ch == 'n' ? !memcmp(p->data + start, "null", 4)
                   : ch == 't' ? !memcmp(p->data + start, "true", 4) : !memcmp(p->data + start, "false", 5);
        if (p->length - p->pos < length || !match) {
            freak_json_error(p->doc, p->pos, "invalid JSON literal"); return 0;
        }
        p->pos += length; uint32_t index = freak_json_add_node(p->doc, ch == 'n' ? 1 : 2, start);
        if (index) p->doc->nodes[index - 1].boolean = ch == 't'; return index;
    }
    if (ch == '-' || freak_json_digit(ch)) return freak_json_parse_number(p, start);
    freak_json_error(p->doc, start, "expected JSON value"); return 0;
}
static int64_t freak_json_parse(const unsigned char *data, size_t length) {
    int64_t ticket = freak_json_document_new(); freak_json_document *d = freak_json_require(ticket);
    if (length > FREAK_JSON_INPUT_LIMIT) { freak_json_error(d, 0, "input size limit exceeded"); return ticket; }
    if (length && !data) freak_json_fail("invalid input storage");
    unsigned char *copy = freak_json_reserve(d, length + 16);
    if (length) memcpy(copy, data, length);
    memset(copy + length, 0, 16); d->chunks->used += length + 16;
    freak_json_parser parser = {d, copy, length, 0};
    freak_json_stack_used = 0;
    uint32_t root = freak_json_parse_value(&parser, 1); freak_json_space(&parser);
    if (!d->error[0] && parser.pos != length) freak_json_error(d, parser.pos, "trailing junk after JSON value");
    if (!d->error[0]) d->root = root; return ticket;
}
int64_t freak_json_document_parse(freak_word source) { return freak_json_parse((const unsigned char *)source.data, source.length); }
int64_t freak_json_document_parse_bytes(int64_t bytes) {
    freak_byte_buffer_record *b = freak_byte_buffer_require(bytes, "JSON parse");
    return freak_json_parse(b->data, b->length);
}
int64_t freak_json_document_kind(int64_t doc, int64_t node) {
    freak_json_document *d = freak_json_require(doc);
    return node ? d->nodes[freak_json_index(d, node) - 1].kind : 0;
}
int64_t freak_json_document_count(int64_t doc, int64_t node) {
    freak_json_document *d = freak_json_require(doc); freak_json_node *n = &d->nodes[freak_json_index(d, node) - 1];
    if (n->kind != 5 && n->kind != 6) freak_json_fail("count requires array or object"); return (int64_t)n->count;
}
int64_t freak_json_document_array_get(int64_t doc, int64_t node, int64_t index) {
    freak_json_document *d = freak_json_require(doc); freak_json_node *n = freak_json_typed(d, node, 5);
    if (index < 0 || (uint64_t)index >= n->count) return 0;
    uint32_t parent = (uint32_t)(n - d->nodes) + 1;
    return freak_json_view(d, n->edges ? n->edges[index].child : parent + 1 + (uint32_t)index);
}
int64_t freak_json_document_object_get(int64_t doc, int64_t node, freak_word key) {
    freak_json_document *d = freak_json_require(doc); freak_json_node *n = freak_json_typed(d, node, 6);
    uint64_t hash = n->key_capacity ? freak_json_hash((const unsigned char *)key.data, key.length) : 0;
    size_t i = freak_json_key_find(n->edges, n->count, n->key_table, n->key_capacity, (const unsigned char *)key.data, key.length, hash);
    return i == SIZE_MAX ? 0 : freak_json_view(d, n->edges[i].child);
}
int64_t freak_json_document_object_get_bytes(int64_t doc, int64_t node, int64_t key) {
    freak_byte_buffer_record *b = freak_byte_buffer_require(key, "JSON object lookup");
    freak_word view = {(char *)b->data, b->length, b->length, false};
    return freak_json_document_object_get(doc, node, view);
}
static int64_t freak_json_bytes(const unsigned char *data, size_t length) {
    int64_t ticket = freak_byte_buffer_with_capacity((int64_t)length);
    freak_byte_buffer_record *b = freak_byte_buffer_require(ticket, "JSON output");
    if (length) memcpy(b->data, data, length); b->length = length; return ticket;
}
int64_t freak_json_document_object_key_bytes(int64_t doc, int64_t node, int64_t index) {
    freak_json_document *d = freak_json_require(doc); freak_json_node *n = freak_json_typed(d, node, 6);
    if (index < 0 || (uint64_t)index >= n->count) freak_json_fail("object key index is out of bounds");
    return freak_json_bytes(n->edges[index].key, n->edges[index].key_length);
}
int64_t freak_json_document_bool_value(int64_t doc, int64_t node) { return freak_json_typed(freak_json_require(doc), node, 2)->boolean; }
static freak_word freak_json_text_word(freak_json_node *n) {
    if (n->text_length && memchr(n->text, 0, n->text_length)) freak_json_fail("NUL-containing string requires string_bytes");
    return freak_word_own((char *)freak_json_copy(n->text, n->text_length), n->text_length);
}
freak_word freak_json_document_number_text(int64_t doc, int64_t node) { return freak_json_text_word(freak_json_typed(freak_json_require(doc), node, 3)); }
freak_word freak_json_document_string_word(int64_t doc, int64_t node) { return freak_json_text_word(freak_json_typed(freak_json_require(doc), node, 4)); }
int64_t freak_json_document_string_bytes(int64_t doc, int64_t node) {
    freak_json_node *n = freak_json_typed(freak_json_require(doc), node, 4); return freak_json_bytes(n->text, n->text_length);
}
int64_t freak_json_document_make_null(int64_t doc) { freak_json_document *d = freak_json_require(doc); return freak_json_view(d, freak_json_add_node(d, 1, 0)); }
int64_t freak_json_document_make_bool(int64_t doc, int64_t value) {
    freak_json_document *d = freak_json_require(doc);
    if (value != 0 && value != 1) { freak_json_error(d, 0, "boolean constructor requires zero or one"); return 0; }
    uint32_t index = freak_json_add_node(d, 2, 0); if (index) d->nodes[index - 1].boolean = (int)value; return freak_json_view(d, index);
}
static int64_t freak_json_make_text(int64_t doc, const unsigned char *data, size_t length, int kind) {
    freak_json_document *d = freak_json_require(doc); if (d->error[0]) return 0;
    if (kind == 3 && (!length || freak_json_number_end(data, length, 0, false) != length)) {
        freak_json_error(d, 0, "invalid JSON number grammar"); return 0;
    }
    if (kind == 4 && !freak_system_utf8_valid((const char *)data, length)) {
        freak_json_error(d, 0, "string is not valid UTF-8"); return 0;
    }
    if (!freak_json_text_budget(d, length, kind == 3 ? FREAK_JSON_NUMBER_LIMIT : FREAK_JSON_STRING_LIMIT, 0)) return 0;
    uint32_t index = freak_json_add_node(d, kind, 0); if (!index) return 0;
    d->nodes[index - 1].text = freak_json_keep(d, data, length); d->nodes[index - 1].text_length = length; return freak_json_view(d, index);
}
int64_t freak_json_document_make_number(int64_t doc, freak_word text) { return freak_json_make_text(doc, (const unsigned char *)text.data, text.length, 3); }
int64_t freak_json_document_make_string(int64_t doc, freak_word text) { return freak_json_make_text(doc, (const unsigned char *)text.data, text.length, 4); }
int64_t freak_json_document_make_string_bytes(int64_t doc, int64_t bytes) {
    freak_byte_buffer_record *b = freak_byte_buffer_require(bytes, "JSON string constructor"); return freak_json_make_text(doc, b->data, b->length, 4);
}
int64_t freak_json_document_make_array(int64_t doc) { freak_json_document *d = freak_json_require(doc); return freak_json_view(d, freak_json_add_node(d, 5, 0)); }
int64_t freak_json_document_make_object(int64_t doc) { freak_json_document *d = freak_json_require(doc); return freak_json_view(d, freak_json_add_node(d, 6, 0)); }
static unsigned freak_json_height(freak_json_document *d, uint32_t index) {
    freak_json_node *n = &d->nodes[index - 1]; unsigned height = 1;
    if (n->kind != 5 && n->kind != 6) return height;
    for (uint32_t i = 0; i < n->count; i++) {
        unsigned child = 1 + freak_json_height(d, n->edges ? n->edges[i].child : index + 1 + i);
        if (child > height) height = child;
    }
    return height;
}
static bool freak_json_attachable(freak_json_document *d, uint32_t parent, uint32_t child) {
    if (d->error[0]) return false;
    if (d->nodes[child - 1].parent || d->root == child) {
        freak_json_error(d, 0, "child is already attached or is the root"); return false;
    }
    unsigned depth = 0;
    for (uint32_t i = parent; i; i = d->nodes[i - 1].parent) {
        if (i == child) { freak_json_error(d, 0, "construction would create a cycle"); return false; }
        depth++;
    }
    if (depth + freak_json_height(d, child) > FREAK_JSON_DEPTH_LIMIT) {
        freak_json_error(d, 0, "nesting depth limit exceeded"); return false;
    }
    return true;
}
int64_t freak_json_document_set_root(int64_t doc, int64_t node) {
    freak_json_document *d = freak_json_require(doc); uint32_t index = freak_json_index(d, node);
    if (d->error[0]) return 0;
    if (d->nodes[index - 1].parent) { freak_json_error(d, 0, "root must be an unattached node"); return 0; }
    d->root = index; return 1;
}
int64_t freak_json_document_array_append(int64_t doc, int64_t array, int64_t child) {
    freak_json_document *d = freak_json_require(doc); freak_json_typed(d, array, 5);
    uint32_t parent = freak_json_index(d, array), index = freak_json_index(d, child);
    if (!freak_json_attachable(d, parent, index)) return 0;
    return freak_json_attach(d, parent, index, NULL, 0, 0);
}
static int64_t freak_json_insert(int64_t doc, int64_t object, const unsigned char *key, size_t length, int64_t child) {
    freak_json_document *d = freak_json_require(doc); freak_json_typed(d, object, 6);
    uint32_t parent = freak_json_index(d, object), index = freak_json_index(d, child);
    if (!freak_json_attachable(d, parent, index)) return 0;
    if (!freak_system_utf8_valid((const char *)key, length)) { freak_json_error(d, 0, "object key is not valid UTF-8"); return 0; }
    if (!freak_json_text_budget(d, length, FREAK_JSON_STRING_LIMIT, 0)) return 0;
    return freak_json_attach(d, parent, index, freak_json_keep(d, key, length), length, 0);
}
int64_t freak_json_document_object_insert(int64_t doc, int64_t object, freak_word key, int64_t child) { return freak_json_insert(doc, object, (const unsigned char *)key.data, key.length, child); }
int64_t freak_json_document_object_insert_bytes(int64_t doc, int64_t object, int64_t key, int64_t child) {
    freak_byte_buffer_record *b = freak_byte_buffer_require(key, "JSON object key"); return freak_json_insert(doc, object, b->data, b->length, child);
}
/* Serializer uses bounded storage and emits escapes; it never asks callers to
   prepare quoted/escaped text. Numeric lexemes are emitted without conversion. */
typedef struct { unsigned char *data; size_t length, capacity; freak_json_document *doc; } freak_json_output;
static unsigned char *freak_json_output_reserve(freak_json_output *out, size_t length) {
    if (length > FREAK_JSON_OUTPUT_LIMIT - out->length) { freak_json_error(out->doc, 0, "serialized output limit exceeded"); return NULL; }
    size_t wanted = out->length + length;
    if (wanted > out->capacity) {
        size_t cap = out->capacity ? out->capacity : 128;
        while (cap < wanted) cap *= 2;
        unsigned char *grown = realloc(out->data, cap);
        if (!grown) freak_json_fail("out of memory serializing JSON"); out->data = grown; out->capacity = cap;
    }
    return out->data + out->length;
}
static bool freak_json_emit(freak_json_output *out, const unsigned char *data, size_t length) {
    if (!length) return true;
    unsigned char *dest = freak_json_output_reserve(out, length);
    if (!dest) return false;
    memcpy(dest, data, length); out->length += length; return true;
}
static bool freak_json_emit_char(freak_json_output *out, unsigned char ch) {
    unsigned char *dest = freak_json_output_reserve(out, 1);
    if (!dest) return false;
    *dest = ch; out->length++; return true;
}
/* Serialized text may be constructed, not a padded input slice. Only load
   complete 16-byte windows, then scan the exact tail. UTF-8 bytes >= 0x80
   do not require escaping here; admission already validated them. */
static inline size_t freak_json_quote_escape_at(const unsigned char *text, size_t length, size_t i) {
#ifdef FREAK_JSON_SSE2
    const __m128i quote = _mm_set1_epi8('"'), slash = _mm_set1_epi8('\\'), control = _mm_set1_epi8(0x1f);
    while (length - i >= 16) {
        __m128i v = _mm_loadu_si128((const __m128i *)(const void *)(text+i));
        __m128i stop = _mm_or_si128(_mm_or_si128(_mm_cmpeq_epi8(v, quote), _mm_cmpeq_epi8(v, slash)),
                                  _mm_cmpeq_epi8(_mm_min_epu8(v, control), v));
        unsigned mask = (unsigned)_mm_movemask_epi8(stop);
        if (mask) return i + (unsigned)__builtin_ctz(mask);
        i += 16;
    }
#endif
    while (i < length && text[i] >= 0x20 && text[i] != '"' && text[i] != '\\') i++;
    return i;
}
static bool freak_json_quote(freak_json_output *out, const unsigned char *text, size_t length) {
    static const unsigned char hex[] = "0123456789abcdef";
    size_t i = freak_json_quote_escape_at(text, length, 0);
    if (i == length) {
        /* Common unescaped token: one bound/reserve, not three. */
        unsigned char *dest = freak_json_output_reserve(out, length + 2);
        if (!dest) return false;
        dest[0] = '"'; if (length) memcpy(dest + 1, text, length); dest[length + 1] = '"';
        out->length += length + 2; return true;
    }
    if (!freak_json_emit_char(out, '"')) return false;
    size_t start = 0;
    while (i < length) {
        unsigned char ch = text[i];
        if (!freak_json_emit(out, text + start, i - start)) return false;
        if (ch == '"' || ch == '\\') {
            unsigned char escaped[2] = {'\\', ch}; if (!freak_json_emit(out, escaped, 2)) return false;
        } else {
            unsigned char escaped[6] = {'\\', 'u', '0', '0', hex[ch >> 4], hex[ch & 15]};
            if (!freak_json_emit(out, escaped, 6)) return false;
        }
        start = i + 1; i = freak_json_quote_escape_at(text, length, start);
    }
    return freak_json_emit(out, text + start, length - start) && freak_json_emit_char(out, '"');
}
static bool freak_json_serialize_node(freak_json_output *out, uint32_t index) {
    freak_json_node *n = &out->doc->nodes[index - 1];
    if (n->kind == 1) return freak_json_emit(out, (const unsigned char *)"null", 4);
    if (n->kind == 2) return freak_json_emit(out, (const unsigned char *)(n->boolean ? "true" : "false"), n->boolean ? 4 : 5);
    if (n->kind == 3) return freak_json_emit(out, n->text, n->text_length);
    if (n->kind == 4) return freak_json_quote(out, n->text, n->text_length);
    if (!freak_json_emit_char(out, n->kind == 5 ? '[' : '{')) return false;
    for (size_t i = 0; i < n->count; i++) {
        if (i && !freak_json_emit_char(out, ',')) return false;
        if (n->kind == 6 && (!freak_json_quote(out, n->edges[i].key, n->edges[i].key_length) || !freak_json_emit_char(out, ':'))) return false;
        if (!freak_json_serialize_node(out, n->edges ? n->edges[i].child : index + 1 + (uint32_t)i)) return false;
    }
    return freak_json_emit_char(out, n->kind == 5 ? ']' : '}');
}
static freak_json_output freak_json_serialize(int64_t doc) {
    freak_json_document *d = freak_json_require(doc); freak_json_output out = {NULL, 0, 0, d};
    if (d->error[0]) freak_json_fail("cannot serialize a failed document");
    if (!d->root) freak_json_fail("document has no root");
    if (!freak_json_serialize_node(&out, d->root)) { free(out.data); freak_json_fail("serialized output limit exceeded"); }
    return out;
}
/* Transfer the serializer's private allocation, after requesting the same
   exact observable capacity as the former copy. realloc may itself move the
   allocation; the fast path removes the unconditional second allocation and
   memcpy. If shrinking fails the prior copying path remains available. */
int64_t freak_json_document_serialize_bytes(int64_t doc) {
    freak_json_output out = freak_json_serialize(doc);
    unsigned char *data = out.capacity == out.length ? out.data : realloc(out.data, out.length);
    if (!data) { int64_t bytes = freak_json_bytes(out.data, out.length); free(out.data); return bytes; }
    int64_t bytes = freak_byte_buffer_create_with_status(0, FREAK_BYTE_BUFFER_OK);
    freak_byte_buffer_record *b = freak_byte_buffer_require(bytes, "JSON serialize output");
    b->data = data; b->length = b->capacity = out.length;
    freak_word_foundation_audit_byte_buffer_allocation(0, false);
    return bytes;
}
freak_word freak_json_document_serialize_word(int64_t doc) {
    freak_json_output out = freak_json_serialize(doc);
    /* The existing bound leaves room for the terminator. Keep independent
       ownership and the same exact-sized allocation contract. */
    size_t size = out.length + 1;
    unsigned char *data = out.capacity == size ? out.data : realloc(out.data, size);
    if (!data) { freak_word result = freak_word_own((char *)freak_json_copy(out.data, out.length), out.length); free(out.data); return result; }
    data[out.length] = 0;
    return freak_word_own((char *)data, out.length);
}
/* Scalar LLVM ABI adapters share the same document ownership model. */
#define FREAK_JSON_WRAP0(name) int64_t freak_llvm_json_document_##name(void) { return freak_json_document_##name(); }
#define FREAK_JSON_WRAP1(name) int64_t freak_llvm_json_document_##name(int64_t a) { return freak_json_document_##name(a); }
#define FREAK_JSON_WRAP2(name) int64_t freak_llvm_json_document_##name(int64_t a,int64_t b) { return freak_json_document_##name(a,b); }
#define FREAK_JSON_WRAP3(name) int64_t freak_llvm_json_document_##name(int64_t a,int64_t b,int64_t c) { return freak_json_document_##name(a,b,c); }
#define FREAK_JSON_WORD1(name) int64_t freak_llvm_json_document_##name(int64_t a) { return freak_llvm_word_take(freak_json_document_##name(a)); }
#define FREAK_JSON_WORD2(name) int64_t freak_llvm_json_document_##name(int64_t a,int64_t b) { return freak_llvm_word_take(freak_json_document_##name(a,b)); }
/* number_text and string_word for compiled programs: the registry record and
   the bytes are made in one step instead of a C word that is then adopted. */
static int64_t freak_json_llvm_text(freak_json_node *n) {
    size_t length = n->text_length;
    if (length && memchr(n->text, 0, length)) freak_json_fail("NUL-containing string requires string_bytes");
    bool untracked;
    freak_llvm_owned_word *owned = freak_llvm_word_record_alloc(length, &untracked);
    if (!owned) freak_json_fail("out of memory");
    if (length) memcpy(owned->pointer, n->text, length);
    ((char *)owned->pointer)[length] = 0;
    return (int64_t)(uintptr_t)owned->pointer;
}
int64_t freak_llvm_json_document_number_text(int64_t doc,int64_t node) { return freak_json_llvm_text(freak_json_typed(freak_json_require(doc), node, 3)); }
int64_t freak_llvm_json_document_string_word(int64_t doc,int64_t node) { return freak_json_llvm_text(freak_json_typed(freak_json_require(doc), node, 4)); }
FREAK_JSON_WRAP0(new)
FREAK_JSON_WRAP1(parse_bytes) FREAK_JSON_WRAP1(ok) FREAK_JSON_WRAP1(error_position) FREAK_JSON_WRAP1(root)
FREAK_JSON_WRAP2(set_root) FREAK_JSON_WRAP2(kind) FREAK_JSON_WRAP2(count) FREAK_JSON_WRAP3(array_get)
FREAK_JSON_WRAP3(object_get_bytes) FREAK_JSON_WRAP3(object_key_bytes) FREAK_JSON_WRAP2(bool_value) FREAK_JSON_WRAP2(string_bytes)
FREAK_JSON_WRAP1(make_null) FREAK_JSON_WRAP2(make_bool) FREAK_JSON_WRAP2(make_string_bytes)
FREAK_JSON_WRAP1(make_array) FREAK_JSON_WRAP1(make_object) FREAK_JSON_WRAP3(array_append) FREAK_JSON_WRAP1(serialize_bytes)
FREAK_JSON_WORD1(error) FREAK_JSON_WORD1(serialize_word)
int64_t freak_llvm_json_document_parse(int64_t source) { return freak_json_document_parse(freak_llvm_word_view(source)); }
int64_t freak_llvm_json_document_object_get(int64_t doc,int64_t node,int64_t key) { return freak_json_document_object_get(doc,node,freak_llvm_word_view(key)); }
int64_t freak_llvm_json_document_make_number(int64_t doc,int64_t text) { return freak_json_document_make_number(doc,freak_llvm_word_view(text)); }
int64_t freak_llvm_json_document_make_string(int64_t doc,int64_t text) { return freak_json_document_make_string(doc,freak_llvm_word_view(text)); }
int64_t freak_llvm_json_document_object_insert(int64_t doc,int64_t node,int64_t key,int64_t child) { return freak_json_document_object_insert(doc,node,freak_llvm_word_view(key),child); }
int64_t freak_llvm_json_document_object_insert_bytes(int64_t doc,int64_t node,int64_t key,int64_t child) { return freak_json_document_object_insert_bytes(doc,node,key,child); }
void freak_llvm_json_document_release(int64_t doc) { freak_json_document_release(doc); }
#undef FREAK_JSON_WRAP0
#undef FREAK_JSON_WRAP1
#undef FREAK_JSON_WRAP2
#undef FREAK_JSON_WRAP3
#undef FREAK_JSON_WORD1
#undef FREAK_JSON_WORD2

#endif /* FREAK_V35_JSON_INCLUDED */
