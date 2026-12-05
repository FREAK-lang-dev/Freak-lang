#pragma once
#include "freak_pal.h"
typedef int64_t time_t;
typedef uint32_t clockid_t;
struct timespec { time_t tv_sec; long tv_nsec; };
/* WASI clock ids. */
#define CLOCK_REALTIME 0
#define CLOCK_MONOTONIC 1
#define clock_gettime freak_pal_clock_gettime
#define time freak_pal_time
int clock_gettime(clockid_t, struct timespec *);
time_t time(time_t *);
