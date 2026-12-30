category: perf
---
V4 now computes short MIR column digests without a temporary array, so
borrow-check validation keeps reading these columns even when no scratch
array handles remain.
