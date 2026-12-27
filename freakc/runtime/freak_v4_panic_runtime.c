#include "freak_v4_panic_runtime.h"
#include "freak_v4_numeric_runtime.h"
#include "freak_v4_word_runtime.h"
#include "freak_runtime.h"

#include <inttypes.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif

static _Noreturn void freak_v4_panic_word_fail(const char *reason) {
    fprintf(stderr, "FREAK: V4 word panic: %s\n", reason);
    freak_v4_word_fail_end();
}

static void freak_v4_panic_begin_report(void) {
#ifdef _WIN32
    /* Binary mode preserves the sized payload instead of translating its
       newline bytes. */
    (void)_setmode(_fileno(stderr), _O_BINARY);
#endif
}

/* ---- Panic sites (freak_v4_panic_runtime.h) ---- */

/* The failure being reported: its place, then the values behind it. Codegen
   sets both on the failure path only. FREAK programs run on one thread. */
static struct {
    int named;
    const char *line;
    int64_t place;
    int64_t what, lhs, rhs;
    int has_num;
    double num;
    int64_t key;
} freak_v4_failure;

/* The word operation in progress. It is set before the call that may fail, so
   it is kept apart from the failure above and only word requests read it. */
static const char *freak_v4_word_line;
static int64_t freak_v4_word_place;

typedef struct { const char *text; size_t length; } freak_v4_site_field;
enum { FREAK_V4_SITE_FILE, FREAK_V4_SITE_LINE, FREAK_V4_SITE_TASK, FREAK_V4_SITE_SOURCE, FREAK_V4_SITE_FIELDS };

static void freak_v4_site_put(freak_v4_site_field field) {
    if (field.length) (void)fwrite(field.text, 1, field.length, stderr);
}

static size_t freak_v4_site_chars(const char *text, size_t length) {
    size_t chars = 0;
    for (size_t i = 0; i < length; i++) if (((unsigned char)text[i] & 0xC0) != 0x80) chars++;
    return chars;
}

/* The source text the caret line underlines. */
static freak_v4_site_field freak_v4_site_span(freak_v4_site_field source, int64_t place) {
    size_t column = (size_t)((uint64_t)place >> FREAK_V4_PANIC_PLACE_SPAN_BITS);
    size_t span = (size_t)((uint64_t)place & ((UINT64_C(1) << FREAK_V4_PANIC_PLACE_SPAN_BITS) - 1));
    size_t start = column > 0 ? column - 1 : 0;
    if (start > source.length) start = source.length;
    /* An expression over several lines is underlined on its first one. */
    if (span > source.length - start) span = source.length - start;
    return (freak_v4_site_field){ source.text + start, span };
}

/* What an indexing expression indexes: the text before its last top-level
   '['. Empty when the span is not one whole indexing expression. */
static freak_v4_site_field freak_v4_site_indexed(freak_v4_site_field span) {
    int depth = 0;
    if (span.length && span.text[span.length - 1] == ']')
        for (size_t i = span.length; i-- > 0;) {
            if (span.text[i] == ']') depth++;
            else if (span.text[i] == '[' && --depth == 0) return (freak_v4_site_field){ span.text, i };
        }
    return (freak_v4_site_field){ span.text, 0 };
}

/* What a method call is called on: the text before its last '.' outside
   brackets. */
static freak_v4_site_field freak_v4_site_receiver(freak_v4_site_field span) {
    int depth = 0;
    for (size_t i = span.length; i-- > 0;) {
        char c = span.text[i];
        if (c == ')' || c == ']') depth++;
        else if (c == '(' || c == '[') depth--;
        else if (c == '.' && depth == 0) return (freak_v4_site_field){ span.text, i };
    }
    return (freak_v4_site_field){ span.text, 0 };
}

/* Prints the place and the snippet, and answers how far the "= ..." lines
   that follow are indented. */
static int freak_v4_site_print(const char *line, int64_t place, freak_v4_site_field *span, freak_v4_site_field *task) {
    freak_v4_site_field f[FREAK_V4_SITE_FIELDS];
    memset(f, 0, sizeof f);
    memset(span, 0, sizeof *span);
    memset(task, 0, sizeof *task);
    if (!line) return 2;
    int field = 0;
    f[0].text = line;
    for (const char *c = line; *c; c++) {
        /* The source line is last and holds no newline. */
        if (*c != '\n' || field == FREAK_V4_SITE_FIELDS - 1) { f[field].length++; continue; }
        f[++field].text = c + 1;
    }
    freak_v4_site_field source = f[FREAK_V4_SITE_SOURCE];
    int width = (int)f[FREAK_V4_SITE_LINE].length;
    *span = freak_v4_site_span(source, place);
    *task = f[FREAK_V4_SITE_TASK];
    size_t start = (size_t)(span->text - source.text);
    /* Columns arrive as bytes; report and underline characters. */
    size_t column = freak_v4_site_chars(source.text, start) + 1;
    fprintf(stderr, "\n%*s--> ", width, "");
    freak_v4_site_put(f[FREAK_V4_SITE_FILE]);
    fputc(':', stderr);
    freak_v4_site_put(f[FREAK_V4_SITE_LINE]);
    fprintf(stderr, ":%llu\n%*s|\n", (unsigned long long)column, width + 1, "");
    freak_v4_site_put(f[FREAK_V4_SITE_LINE]);
    fputs(" | ", stderr);
    freak_v4_site_put(source);
    fprintf(stderr, "\n%*s| ", width + 1, "");
    for (size_t i = 0; i < start; i++) {
        unsigned char byte = (unsigned char)source.text[i];
        if ((byte & 0xC0) != 0x80) fputc(byte == '\t' ? '\t' : ' ', stderr);
    }
    size_t carets = freak_v4_site_chars(span->text, span->length);
    for (size_t i = 0; i < (carets ? carets : 1); i++) fputc('^', stderr);
    fprintf(stderr, "\n%*s|\n", width + 1, "");
    return width + 1;
}

static void freak_v4_site_label(int indent, const char *label) {
    fprintf(stderr, "%*s= %s: ", indent, "", label);
}
static void freak_v4_site_field_line(int indent, const char *label, freak_v4_site_field field) {
    if (!field.length) return;
    freak_v4_site_label(indent, label);
    freak_v4_site_put(field);
    fputc('\n', stderr);
}
static void freak_v4_site_int_line(int indent, const char *label, int64_t value) {
    freak_v4_site_label(indent, label);
    fprintf(stderr, "%" PRId64 "\n", value);
}
static void freak_v4_site_text_line(int indent, const char *label, const char *text) {
    freak_v4_site_label(indent, label);
    fprintf(stderr, "%s\n", text);
}

static void freak_v4_index_details(int indent, freak_v4_site_field indexed, int64_t index, int64_t length) {
    freak_v4_site_field_line(indent, "Array", indexed);
    freak_v4_site_int_line(indent, "Index", index);
    freak_v4_site_int_line(indent, "Length", length);
    if (length > 0) {
        freak_v4_site_label(indent, "Valid indices");
        fprintf(stderr, "0..%" PRId64 "\n", length - 1);
    } else {
        freak_v4_site_text_line(indent, "Valid indices", "none (the array is empty)");
    }
    if (index < 0) freak_v4_site_text_line(indent, "Note", "negative indices do not count from the end");
}

/* The place, values and advice of a failure other than an index. */
static void freak_v4_failure_details(void) {
    static const char signs[] = " +-*/%";
    freak_v4_site_field span, task;
    if (!freak_v4_failure.named) return;
    int indent = freak_v4_site_print(freak_v4_failure.line, freak_v4_failure.place, &span, &task);
    int64_t what = freak_v4_failure.what & ~(int64_t)FREAK_V4_PANIC_UNSIGNED;
    int is_unsigned = (freak_v4_failure.what & FREAK_V4_PANIC_UNSIGNED) != 0;
    int64_t lhs = freak_v4_failure.lhs, rhs = freak_v4_failure.rhs;
    if (what >= FREAK_V4_PANIC_ADD && what <= FREAK_V4_PANIC_MOD) {
        freak_v4_site_label(indent, "Values");
        if (is_unsigned) fprintf(stderr, "%" PRIu64 " %c %" PRIu64 "\n", (uint64_t)lhs, signs[what], (uint64_t)rhs);
        else fprintf(stderr, "%" PRId64 " %c %" PRId64 "\n", lhs, signs[what], rhs);
        if (what >= FREAK_V4_PANIC_DIV && rhs == 0)
            freak_v4_site_text_line(indent, "Help", "check that the right side is not 0 first");
    } else if (what == FREAK_V4_PANIC_NEG || what == FREAK_V4_PANIC_CONVERT) {
        freak_v4_site_label(indent, "Value");
        if (is_unsigned) fprintf(stderr, "%" PRIu64 "\n", (uint64_t)lhs);
        else fprintf(stderr, "%" PRId64 "\n", lhs);
    } else if (freak_v4_failure.has_num) {
        freak_v4_site_label(indent, "Value");
        fprintf(stderr, "%g\n", freak_v4_failure.num);
    } else if (freak_v4_failure.key) {
        size_t length = 0;
        if (freak_llvm_word_owned_size(freak_v4_failure.key, &length))
            freak_v4_site_field_line(indent, "Key", (freak_v4_site_field){ (const char *)(uintptr_t)freak_v4_failure.key, length });
    }
    if (what == FREAK_V4_PANIC_KEY) freak_v4_site_int_line(indent, "Key", lhs);
    if (freak_v4_failure.key || what == FREAK_V4_PANIC_KEY) {
        freak_v4_site_field_line(indent, "Map", freak_v4_site_indexed(span));
        freak_v4_site_text_line(indent, "Help", "get(key) answers nobody for a missing key instead of panicking");
    }
    freak_v4_site_field_line(indent, "Task", task);
    (void)fflush(stderr);
}

void freak_v4_panic_at(const char *line, int64_t place) {
    memset(&freak_v4_failure, 0, sizeof freak_v4_failure);
    freak_v4_failure.named = 1;
    freak_v4_failure.line = line;
    freak_v4_failure.place = place;
    freak_v4_numeric_fail_details = freak_v4_failure_details;
    /* What the program already said comes before the report. */
    (void)fflush(stdout);
}
void freak_v4_panic_ints(int64_t what, int64_t lhs, int64_t rhs) {
    freak_v4_failure.what = what;
    freak_v4_failure.lhs = lhs;
    freak_v4_failure.rhs = rhs;
}
void freak_v4_panic_num(double value) {
    freak_v4_failure.has_num = 1;
    freak_v4_failure.num = value;
}
void freak_v4_panic_key_word(int64_t key) { freak_v4_failure.key = key; }

static void freak_v4_word_details(freak_v4_word_request request, int64_t first, int64_t second, int64_t length) {
    freak_v4_site_field span, task;
    (void)fflush(stdout);
    int indent = freak_v4_site_print(freak_v4_word_line, freak_v4_word_place, &span, &task);
    if (request == FREAK_V4_WORD_CHR) {
        freak_v4_site_int_line(indent, "Code", first);
        freak_v4_site_field_line(indent, "Task", task);
        return;
    }
    freak_v4_site_field_line(indent, "Word", freak_v4_site_receiver(span));
    if (request == FREAK_V4_WORD_CHAR_AT) {
        freak_v4_site_int_line(indent, "Index", first);
    } else {
        freak_v4_site_int_line(indent, "Start", first);
        freak_v4_site_int_line(indent, request == FREAK_V4_WORD_SLICE ? "End" : "Count", second);
    }
    freak_v4_site_int_line(indent, "Length", length);
    if (request == FREAK_V4_WORD_CHAR_AT && length > 0) {
        freak_v4_site_label(indent, "Valid indices");
        fprintf(stderr, "0..%" PRId64 "\n", length - 1);
    }
    if (request == FREAK_V4_WORD_SUBSTRING)
        freak_v4_site_text_line(indent, "Help", "substring takes a start and a count, and both must stay inside the word");
    freak_v4_site_field_line(indent, "Task", task);
}

void freak_v4_panic_word_at(const char *line, int64_t place) {
    freak_v4_word_line = line;
    freak_v4_word_place = place;
    freak_v4_word_fail_details = freak_v4_word_details;
}

static void freak_v4_index_report(const char *line, int64_t place, int64_t index, int64_t length) {
    freak_v4_site_field span, task;
    freak_v4_panic_begin_report();
    (void)fflush(stdout);
    fprintf(stderr, "PANIC: index %" PRId64 " out of bounds (len %" PRId64 ")\n", index, length);
    int indent = freak_v4_site_print(line, place, &span, &task);
    freak_v4_index_details(indent, freak_v4_site_indexed(span), index, length);
    freak_v4_site_field_line(indent, "Task", task);
    (void)fflush(stderr);
}

static void freak_v4_pop_report(const char *line, int64_t place) {
    freak_v4_site_field span, task;
    freak_v4_panic_begin_report();
    (void)fflush(stdout);
    fputs("PANIC: pop from an empty list\n", stderr);
    int indent = freak_v4_site_print(line, place, &span, &task);
    freak_v4_site_field_line(indent, "List", freak_v4_site_receiver(span));
    freak_v4_site_text_line(indent, "Help", "check that length() is above 0 before pop()");
    freak_v4_site_field_line(indent, "Task", task);
    (void)fflush(stderr);
}

static void freak_v4_panic_report(int64_t message) {
    freak_v4_panic_begin_report();
    if (!message) freak_v4_panic_word_fail("word value has been consumed");
    size_t length = 0;
    if (!freak_llvm_word_owned_size(message, &length))
        freak_v4_panic_word_fail("word value is not live owned storage");
    /* Registry membership never permits impossible sizes or the legacy
       unknown-pointer/strlen fallback. Check metadata before a pointer read. */
    if (length >= SIZE_MAX || (uintmax_t)length > (uintmax_t)INT64_MAX)
        freak_v4_panic_word_fail("byte length overflow");
    /* Keep the established strict UTF-8 scalar contract, including U+0000.
       Validation borrows the word and performs no ownership transfer. */
    (void)freak_v4_word_length(message);
    (void)fwrite("PANIC: ", 1, 7, stderr);
    if (length) (void)fwrite((const void *)(uintptr_t)message, 1, length, stderr);
    (void)fputc('\n', stderr);
    freak_v4_failure_details();
    (void)fflush(stderr);
}

static void freak_v4_panic_begin_abort(void) {
#ifdef _WIN32
    /* Abort is intentional, deterministic and noninteractive. Set before the
       report, which itself aborts on a message that is not a live word. */
    _set_abort_behavior(0, _WRITE_ABORT_MSG | _CALL_REPORTFAULT);
#endif
}

static _Noreturn void freak_v4_panic_end_unwind(void) {
    /* The main sortie ends as panicked. Output written before the panic is
       kept; atexit handlers and leak checks do not run, as with abort. */
    (void)fflush(NULL);
    _Exit(FREAK_V4_PANIC_EXIT_STATUS);
}

static void freak_v4_panic_end_abort(void) {
    freak_v4_panic_begin_abort();
    abort();
}

void freak_v4_panic_policy(int32_t status) {
    void (*end)(void) = status == FREAK_V4_PANIC_EXIT_STATUS ? freak_v4_panic_end_unwind : freak_v4_panic_end_abort;
    freak_v4_numeric_fail_exit = end;
    freak_v4_word_fail_exit = end;
}

_Noreturn void freak_v4_panic_abort(int64_t message) {
    freak_v4_panic_begin_abort();
    freak_v4_panic_report(message);
    abort();
}

_Noreturn void freak_v4_panic_unwind(int64_t message) {
    freak_v4_panic_report(message);
    freak_v4_panic_end_unwind();
}

_Noreturn void freak_v4_panic_index_abort(const char *line, int64_t place, int64_t index, int64_t length) {
    freak_v4_panic_begin_abort();
    freak_v4_index_report(line, place, index, length);
    abort();
}

_Noreturn void freak_v4_panic_index_unwind(const char *line, int64_t place, int64_t index, int64_t length) {
    freak_v4_index_report(line, place, index, length);
    freak_v4_panic_end_unwind();
}

_Noreturn void freak_v4_panic_pop_abort(const char *line, int64_t place) {
    freak_v4_panic_begin_abort();
    freak_v4_pop_report(line, place);
    abort();
}

_Noreturn void freak_v4_panic_pop_unwind(const char *line, int64_t place) {
    freak_v4_pop_report(line, place);
    freak_v4_panic_end_unwind();
}
