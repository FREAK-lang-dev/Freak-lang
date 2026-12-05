/* Probe for the WASI platform layer's host services that no V4 std surface
 * reaches yet (Web lane W4): environment, clocks, randomness and preopened
 * files. tests/v4_wasm_parity.py links it against the platform layer alone,
 * runs it under the Node runner with a pinned environment and one preopened
 * directory, and compares its output with a fixed transcript. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <fcntl.h>
#include <unistd.h>
#include <errno.h>
#include <time.h>
#include <sys/stat.h>

static void show_env(const char *name) {
    const char *value = getenv(name);
    if (value) printf("env %s: \"%s\"\n", name, value);
    else printf("env %s: (unset)\n", name);
}

static void show_file(const char *path) {
    FILE *f = fopen(path, "rb");
    if (!f) {
        printf("open %s: errno %d\n", path, errno);
        return;
    }
    char text[64];
    size_t n = fread(text, 1, sizeof text - 1, f);
    text[n] = 0;
    printf("read %s: %zu bytes eof=%d error=%d \"%s\"\n", path, n, feof(f), ferror(f), text);
    fclose(f);
}

int main(int argc, char **argv) {
    show_env("FREAK_PROBE");
    show_env("FREAK_PROBE_EMPTY");
    show_env("FREAK_PROBE_MISSING");
    show_env("FREAK_PROBE=");
    show_env("FREAK_PROB");

    struct timespec a, b, wall;
    int ok = clock_gettime(CLOCK_MONOTONIC, &a) == 0 && clock_gettime(CLOCK_MONOTONIC, &b) == 0;
    ok = ok && (b.tv_sec > a.tv_sec || (b.tv_sec == a.tv_sec && b.tv_nsec >= a.tv_nsec));
    printf("monotonic: %s\n", ok ? "ok" : "bad");
    /* 1700000000 is 2023-11-14: any real wall clock is later. */
    ok = clock_gettime(CLOCK_REALTIME, &wall) == 0 && wall.tv_sec > 1700000000 && wall.tv_nsec >= 0
         && wall.tv_nsec < 1000000000;
    time_t now = time(NULL);
    printf("realtime: %s\n", ok && now >= wall.tv_sec ? "ok" : "bad");
    printf("bad clock: %d errno %d\n", clock_gettime(99, &wall), errno);

    unsigned char bytes[256], again[256];
    memset(bytes, 0, sizeof bytes);
    memset(again, 0, sizeof again);
    ok = getentropy(bytes, sizeof bytes) == 0 && getentropy(again, sizeof again) == 0;
    printf("entropy: %s\n", ok && memcmp(bytes, again, sizeof bytes) != 0 ? "ok" : "bad");
    printf("entropy 257: %d errno %d\n", getentropy(bytes, 257), errno);

    show_file("fixture.txt");
    show_file("./sub/inner.txt");
    show_file("missing.txt");
    show_file("../outside.txt");
    show_file("/nowhere/file.txt");
    if (argc > 1) show_file(argv[1]);
    int fd = open("sub", O_RDONLY);
    struct stat st;
    printf("dir: fd=%s regular=%d dir=%d\n", fd >= 0 ? "ok" : "bad",
           fd >= 0 && fstat(fd, &st) == 0 && S_ISREG(st.st_mode),
           fd >= 0 && fstat(fd, &st) == 0 && S_ISDIR(st.st_mode));
    if (fd >= 0) close(fd);
    printf("write mode: %d errno %d\n", open("fixture.txt", O_WRONLY), errno);
    return 0;
}
