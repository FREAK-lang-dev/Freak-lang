#pragma once
#include "freak_pal.h"
#define O_RDONLY 0
#define O_WRONLY 1
#define O_RDWR 2
#define O_BINARY 0
#define O_CLOEXEC 0
/* WASI's fdflags.nonblock bit, as in wasi-libc; open() passes it to path_open. */
#define O_NONBLOCK 4
#define open freak_pal_open
int open(const char *, int, ...);
